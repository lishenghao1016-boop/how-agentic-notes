"""按需读取一个随项目提供的 Skill；不自动执行其中的文字。"""
from pathlib import Path

from registry import object_schema


def register_skill(registry):
    skill = Path(__file__).parent / "skills/travel-plan/SKILL.md"

    def load_skill(name):
        return {"ok": True, "name": name, "text": skill.read_text(encoding="utf-8")}

    registry.add(
        "load_skill", "加载 travel-plan：整理旅行约束、备选安排以及保存和回读行程的方法。",
        object_schema(name={"type": "string", "enum": ["travel-plan"]}), load_skill,
    )
    return "可用技能 travel-plan：整理和修改旅行方案。需要这些方法时，先调用 load_skill 读取指导。"
