from registry import ToolRegistry, object_schema, TEXT
from travel_tools import read_document

registry = ToolRegistry()
registry.add(
    "read_document",
    "按相对路径读取旅行资料目录中的 UTF-8 文件。",
    object_schema(name=TEXT),
    read_document,
)

print([item["function"]["name"] for item in registry.definitions()])

import json

# 手工构造同样格式的请求，先检查执行与反馈这一段。
call = {
    "id": "call_read_1",
    "type": "function",
    "function": {
        "name": "read_document",
        "arguments": json.dumps({"name": "A.md"}),
    },
}
messages = [{"role": "assistant", "content": None, "tool_calls": [call]}]
result = registry.execute(call)
messages.append({
    "role": "tool",
    "tool_call_id": call["id"],
    "content": result,
})
print(json.dumps(messages[-1], ensure_ascii=False, indent=2))

from datetime import datetime
from pathlib import Path
import uuid

from plan_tools import register_plan_tools

# 每次练习使用新目录，保留上次结果。
output = Path(__file__).resolve().parent / "runs" / (
    "practice-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
)
register_plan_tools(registry, output)

def invoke(tool_name, **arguments):
    request = {
        "id": "call_" + uuid.uuid4().hex,
        "type": "function",
        "function": {"name": tool_name, "arguments": json.dumps(arguments)},
    }
    return json.loads(registry.execute(request))

before = invoke("read_plan", name="itinerary.md")
text = "周六：上午参观，下午散步。\n周日：17:00 前返回龙翔桥。\n"
saved = invoke("save_plan", name="itinerary.md", text=text,
               expected_version=before["version"])
after = invoke("read_plan", name="itinerary.md")
print("保存成功：", saved["ok"])
print("回读与写入一致：", after["text"] == text)
print("文件位置：", output / "itinerary.md")
