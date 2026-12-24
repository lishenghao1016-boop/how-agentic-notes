"""在训练前检查已有数据的划分与目标候选，不调用模型。"""
import json

from common import apply, grade, load
from prepare_newfacts import data as load_newfacts
from transfer_cases import check as check_newfact


def check_data():
    seen_ids = set()
    seen_domains = set()
    counts = {}
    failures = []
    for split in ("train", "dev", "test"):
        stories = load(split)
        domains = {story["domain"] for story in stories}
        if domains & seen_domains:
            failures.append({"split": split, "reason": "活动领域跨集合重复"})
        seen_domains.update(domains)
        turns = 0
        for story in stories:
            if story["id"] in seen_ids:
                failures.append({"id": story["id"], "reason": "对话编号重复"})
            seen_ids.add(story["id"])
            memory = story["initial"]
            for turn_index, turn in enumerate(story["turns"]):
                # 逐轮使用目标候选更新记忆，检查下一轮面对的真实输入。
                result = grade(json.dumps(turn["target"], ensure_ascii=False),
                               story, turn, memory)
                if not result["passed"]:
                    failures.append({"id": story["id"], "turn": turn_index,
                                     "reason": "目标候选未通过内容与来源检查"})
                memory = apply(memory, turn["target"]["items"])
                turns += 1
            if not any(item["key"] == "reply_style" for item in memory):
                failures.append({"id": story["id"], "reason": "无关的既有偏好被覆盖"})

        newfacts = load_newfacts(split)
        for row in newfacts:
            if row["id"] in seen_ids:
                failures.append({"id": row["id"], "reason": "样本编号重复"})
            seen_ids.add(row["id"])
            if not check_newfact(row, json.dumps(row["target"], ensure_ascii=False))["passed"]:
                failures.append({"id": row["id"], "reason": "新增事实的目标候选不符合标注要求"})
        counts[split] = {"conversations": len(stories), "turns": turns,
                         "domains": len(domains), "new_facts": len(newfacts)}
    return {"counts": counts, "failures": failures, "model_called": False}


if __name__ == "__main__":
    report = check_data()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(1 if report["failures"] else 0)
