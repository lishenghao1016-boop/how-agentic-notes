"""第 4 章边界核验（个人实验新增，不调用模型）。

覆盖正文里提到但实验主流程没单独演示的几条规则：
- memory 修订冲突、撤回不复活旧值、补录按生效时间而非写入顺序、范围隔离；
- 本轮临时状态覆盖已存偏好但不回写数据库；
- 资料源文件改动后 read_source 拒绝旧版本、refresh_evidence 把旧工具结果标记为失效。
"""
import json
from pathlib import Path
import shutil
import tempfile

from context import Archive, ContextBuilder, TaskState
from knowledge import register_knowledge, refresh_evidence, search
from registry import ToolRegistry
from memory import build_with_memory, confirm, current


def main():
    checks = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = root / "memory.sqlite"
        # 1) 写入顺序与生效时间：第 2 天的 5 公里先写入，第 3 天补录第 1 天的 8 公里。
        confirm(path, "u1", "hangzhou", "walk_km_per_day", 5, "第2天改为5公里",
                expected_revision=0, valid_from="2026-12-02T09:00:00+08:00")
        confirm(path, "u1", "hangzhou", "walk_km_per_day", 8, "第3天补录第1天",
                expected_revision=1, valid_from="2026-12-01T09:00:00+08:00")
        cur = current(path, "u1", "hangzhou", at="2026-12-03T09:00:00+08:00")
        checks["backfill_effective_time"] = {
            "value": cur["walk_km_per_day"]["value"],
            "revision": cur["walk_km_per_day"]["revision"],
            "pass": cur["walk_km_per_day"]["value"] == 5,
        }
        # 2) 修订冲突：拿着旧版本号确认应失败，且不写入。
        try:
            confirm(path, "u1", "hangzhou", "walk_km_per_day", 2, "旧版本确认",
                    expected_revision=1, valid_from="2026-12-03T10:00:00+08:00")
            checks["revision_conflict"] = {"pass": False}
        except ValueError as exc:
            checks["revision_conflict"] = {"error": str(exc), "pass": True}
        # 3) 撤回：追加 None，普通查询不返回，旧值不复活；include_retracted 可见标记。
        confirm(path, "u1", "hangzhou", "walk_km_per_day", None, "用户撤回",
                expected_revision=2, valid_from="2026-12-03T11:00:00+08:00")
        plain = current(path, "u1", "hangzhou", at="2026-12-03T12:00:00+08:00")
        marked = current(path, "u1", "hangzhou", include_retracted=True, at="2026-12-03T12:00:00+08:00")
        checks["retraction"] = {
            "current_has_field": "walk_km_per_day" in plain,
            "retracted_value": marked["walk_km_per_day"]["value"],
            "pass": "walk_km_per_day" not in plain and marked["walk_km_per_day"]["value"] is None,
        }
        # 4) 范围隔离。
        checks["scope_isolation"] = {
            "other_trip": current(path, "u1", "hiking"),
            "other_user": current(path, "u2", "hangzhou"),
            "pass": current(path, "u1", "hiking") == {} and current(path, "u2", "hangzhou") == {},
        }
        # 5) 本轮临时状态覆盖记忆但不回写；撤回标记仍注入状态。
        confirm(path, "u1", "hangzhou", "travel_interests", ["茶文化"], "喜欢茶文化",
                expected_revision=0, valid_from="2026-12-01T09:00:00+08:00")
        state = TaskState()
        state.confirm("walk_km_per_day", 8, "/walk 8 本轮临时")
        builder = ContextBuilder(state, Archive(root / "archive"))
        view, _ = build_with_memory(builder, [{"role": "user", "content": "按当前偏好推荐"}], [],
                                    path, "u1", "hangzhou", at="2026-12-03T12:00:00+08:00")
        merged = json.loads(view[0]["content"].split("\n", 1)[1])
        stored = current(path, "u1", "hangzhou", include_retracted=True, at="2026-12-03T12:00:00+08:00")
        checks["temporary_override_not_saved"] = {
            "view_walk": merged["walk_km_per_day"]["value"],
            "view_interest": merged["travel_interests"]["value"],
            "stored_walk": stored["walk_km_per_day"]["value"],
            "pass": merged["walk_km_per_day"]["value"] == 8
                    and merged["travel_interests"]["value"] == ["茶文化"]
                    and stored["walk_km_per_day"]["value"] is None,
        }
        # 6) 资料改动：旧版本 read_source 拒绝，旧工具结果在输入副本里被标为失效。
        kdir = root / "knowledge"
        kdir.mkdir()
        doc = kdir / "guide.md"
        doc.write_text("# 指南\n\n东站有两个地铁站：火车东站站（1、4号线）和火车东站（东广场）站（6、19号线）。", encoding="utf-8")
        registry = ToolRegistry()
        register_knowledge(registry, kdir)
        hits = search(kdir, "火车东站 地铁", limit=1)
        hit = hits[0]
        old_read = registry.execute({"id": "r1", "type": "function", "function": {
            "name": "read_source", "arguments": json.dumps({"name": hit["name"], "version": hit["version"], "start": hit["start"], "end": hit["end"]})}})
        history = [
            {"role": "user", "content": "杭州东站地铁怎么走"},
            {"role": "assistant", "content": None, "tool_calls": [{"id": "r1", "type": "function", "function": {"name": "read_source", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "r1", "content": old_read},
            {"role": "assistant", "content": "已查到两个地铁站。"},
        ]
        doc.write_text("# 指南\n\n东站已改名，线路有调整。", encoding="utf-8")
        refreshed = refresh_evidence(history, kdir)
        after = json.loads(refreshed[2]["content"])
        stale_read = registry.execute({"id": "r2", "type": "function", "function": {
            "name": "read_source", "arguments": json.dumps({"name": hit["name"], "version": hit["version"], "start": hit["start"], "end": hit["end"]})}})
        checks["evidence_refresh"] = {
            "refreshed_error": after.get("error"),
            "old_history_kept": "火车东站站" in history[2]["content"],
            "stale_read_error": json.loads(stale_read).get("error"),
            "pass": after.get("error") == "source_changed"
                    and "火车东站站" in history[2]["content"]
                    and json.loads(stale_read).get("error") == "source_changed",
        }
    print(json.dumps(checks, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
