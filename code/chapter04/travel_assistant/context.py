"""从完整历史生成一次输入；保留当前轮、有效约束和完整工具交互。"""
import copy
import hashlib
import json
from pathlib import Path

import tiktoken

from registry import object_schema, TEXT


class ContextBudgetExceeded(ValueError):
    pass


class TaskState:
    def __init__(self):
        self.values = {}

    def confirm(self, field, value, source):
        # 只由用户确认入口调用；工具正文不经过这里。
        self.values[field] = {"value": value, "source": source}

    def message(self):
        return {"role": "user", "content": (
            "以下是用户已明确确认的当前约束，同一字段以此替代较早要求；"
            "未列出的要求仍按原任务。\n" + json.dumps(self.values, ensure_ascii=False)
        )}


class Archive:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def save(self, content):
        key = hashlib.sha256(content.encode("utf-8")).hexdigest()
        path = self.directory / (key + ".txt")
        if not path.exists():
            path.write_text(content, encoding="utf-8")
        return key

    def read(self, key):
        if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
            raise ValueError("无效的归档标识")
        path = self.directory / (key + ".txt")
        if not path.is_file():
            return {"ok": False, "error": "archive_not_found", "key": key}
        content = path.read_text(encoding="utf-8")
        if hashlib.sha256(content.encode("utf-8")).hexdigest() != key:
            return {"ok": False, "error": "archive_changed", "key": key}
        return {"ok": True, "key": key, "text": content}

    def register(self, registry):
        registry.add("read_archive", "按归档标识回读先前工具返回的完整内容。",
                     object_schema(key=TEXT), self.read)


def split_turns(messages):
    """以用户消息分轮；一轮中的工具请求和结果不得被拆开。"""
    system, turns, pending = [], [], set()
    for message in messages:
        role = message["role"]
        if role == "system":
            if turns:
                raise ValueError("系统消息应位于开头")
            system.append(message)
            continue
        if role == "user":
            if pending:
                raise ValueError("上一轮仍有未配对的工具请求")
            turns.append([])
        if not turns:
            raise ValueError("交互必须从用户消息开始")
        if role == "tool":
            call_id = message.get("tool_call_id")
            if call_id not in pending:
                raise ValueError("工具结果没有对应的请求")
            pending.remove(call_id)
        else:
            if pending:
                raise ValueError("工具请求尚未取得全部结果")
            calls = message.get("tool_calls") or []
            ids = [call["id"] for call in calls]
            if len(ids) != len(set(ids)) or any(not isinstance(i, str) or not i for i in ids):
                raise ValueError("调用标识缺失或重复")
            pending.update(ids)
        turns[-1].append(message)
    if pending:
        raise ValueError("工具请求尚未取得全部结果")
    return system, turns


class ContextBuilder:
    def __init__(self, state, archive, max_tokens=12000, reserve_tokens=3000):
        if not 0 <= reserve_tokens < max_tokens:
            raise ValueError("预留量必须小于总预算")
        self.state, self.archive = state, archive
        self.limit = max_tokens - reserve_tokens
        self.encoding = tiktoken.get_encoding("cl100k_base")

    def estimate(self, messages, tools):
        # 统一参考口径，包含工具定义；不是远端模型的精确 token 数。
        text = json.dumps({"messages": messages, "tools": tools}, ensure_ascii=False)
        return len(self.encoding.encode(text, disallowed_special=()))

    def compact(self, turn):
        result = copy.deepcopy(turn)
        for message in result:
            content = message.get("content")
            if message["role"] == "tool" and isinstance(content, str) and len(content) > 500:
                key = self.archive.save(content)
                message["content"] = json.dumps({
                    "archived": True, "preview": content[:200],
                    "archive_key": key, "read_with": "read_archive",
                }, ensure_ascii=False)
        return result

    def build(self, messages, tools):
        system, turns = split_turns(messages)
        if not turns:
            raise ValueError("缺少当前用户任务")
        state = [self.state.message()] if self.state.values else []
        required = system + state + turns[-1]
        if self.estimate(required, tools) > self.limit:
            raise ContextBudgetExceeded("当前任务、约束与新结果已超预算，停止提交。")
        selected = []
        for turn in reversed(turns[:-1]):
            candidate = self.compact(turn)
            trial = system + candidate + selected + state + turns[-1]
            if self.estimate(trial, tools) > self.limit:
                break
            selected = candidate + selected
        view = copy.deepcopy(system + selected + state + turns[-1])
        return view, {"estimated_tokens": self.estimate(view, tools),
                      "input_limit": self.limit, "history_messages": len(messages),
                      "input_messages": len(view)}
