"""本地模拟模型（个人实验，第 4 章新增）。

4-2 与 4-3 官方需要生成模型 API。本机没有 Key 时，沿用前三章的做法：
只把「模型下一步调什么、回答怎么写」换成脚本，其余全部真实执行——
search_knowledge 真的做 BM25/向量检索，read_source 真的按版本和字符区间回读，
propose_memory 只提候选、用户确认后由 memory.py 写入 SQLite，build_with_memory
真的从数据库读取并合并进本轮输入。

脚本只读组装后的 view（当前轮 + 已确认约束消息），不读完整历史；回答里
引用的版本号、字符区间都从真实工具返回里取，不编造出处。
"""
import json


def _is_state(msg):
    content = msg.get("content") or ""
    return msg.get("role") == "user" and "已明确确认的当前约束" in content


def _last_user(messages):
    for msg in reversed(messages):
        if msg.get("role") == "user" and not _is_state(msg):
            return msg.get("content") or ""
    return ""


def _state(messages):
    for msg in messages:
        if _is_state(msg):
            try:
                return json.loads((msg.get("content") or "").split("\n", 1)[1])
            except (ValueError, IndexError):
                return {}
    return {}


def _current_turn(messages):
    start = 0
    for i, msg in enumerate(messages):
        if msg.get("role") == "user" and not _is_state(msg):
            start = i
    return messages[start:]


def _calls_and_results(turn):
    names, results, args_by_id = [], [], {}
    for msg in turn:
        for call in msg.get("tool_calls") or []:
            name = call["function"]["name"]
            names.append(name)
            try:
                args_by_id[call["id"]] = (name, json.loads(call["function"]["arguments"]))
            except ValueError:
                args_by_id[call["id"]] = (name, {})
        if msg.get("role") == "tool":
            name = args_by_id.get(msg.get("tool_call_id"), (None, {}))[0]
            try:
                data = json.loads(msg.get("content") or "{}")
            except ValueError:
                data = {}
            results.append((name, data))
    return names, results


def _call(call_id, name, arguments):
    return {"id": call_id, "type": "function",
            "function": {"name": name, "arguments": json.dumps(arguments, ensure_ascii=False)}}


def _search_query(user):
    if "东站" in user and ("安检" in user or "排队" in user or "明天" in user):
        return "杭州东站 安检口 排队 高峰"
    if "东站" in user or ("地铁" in user and "接人" in user):
        return "杭州东站 地铁 出口 站名"
    if "大运河" in user or "富义仓" in user or "拱宸桥" in user or "历史建筑" in user:
        return "杭州大运河 富义仓 拱宸桥 桥西历史街区"
    if "茶" in user or "龙井" in user:
        return "杭州 龙井村 茶文化 茶叶"
    if "江河" in user or "运河" in user:
        return "杭州 大运河 历史 建筑"
    return user[:80]


def _cite(result):
    return (f"{result.get('name')} · 版本 {str(result.get('version',''))[:12]}… · "
            f"字符 [{result.get('start')}, {result.get('end')})")


def _rag_answer(user, results):
    reads = [data for name, data in results if name == "read_source" and data.get("ok")]
    cite = "；".join(_cite(r) for r in reads[:2]) or "（本轮没有成功回读到原文）"
    joined = "\n".join(r.get("text", "") for r in reads)
    if "安检" in user or "排队" in user or "明天" in user:
        return ("不能确认明天哪个安检口开放、排队正好几分钟。本地指南只写到：进入候车大厅需要安检，"
                "共有四个安检口，夜间会改为特定安检口入站；高峰时段建议预留至少 20 分钟，站厅较大、"
                "从一端步行到另一端约 500 米。这些是一般性说明，不是明天的实时开放安排或精确排队时长；"
                "要确认只能看车站当天公告或现场信息。\n\n出处：" + cite + "（资料为维基导游 2025 年 3 月快照，不代表实时状态。）")
    if "东站" in user or "接人" in user or "地铁" in user:
        return ("第一次到杭州东站接人容易走错，是因为出站口和地铁站不止一处，指南写得很直接：\n"
                "1. 地下的出站口分为 A/B 口，接站需要先问清朋友从哪个口出站（两个检票口之间距离也较远）。\n"
                "2. 地铁有两个站：火车东站站（1 号线、4 号线）和火车东站（东广场）站（6 号线、19 号线）。"
                "如果朋友坐 1、4 号线，到的是火车东站站；坐 6、19 号线，到的是火车东站（东广场）站。\n"
                "3. 车站大厅很大，从一端步行到另一端约 500 米，地上地下多层，要预留找路时间。\n\n"
                "出处：" + cite + "（杭州指南为 2025 年 3 月更新快照，出行前请以当天车站公告为准。）")
    if "大运河" in user or "富义仓" in user or "拱宸桥" in user or "历史建筑" in user:
        return ("只按杭州指南的大运河部分：\n"
                "- 富义仓：江南运河杭州塘沿岸保存较完整的古代城市公共仓储建筑群，建于清光绪六年至十年（1880-1884），"
                "原有四排仓储式长房，现尚存三排 13 幢，基本格局尚存，卸货码头仍在。\n"
                "- 拱宸桥：始建于明崇祯四年（1631）、清光绪十一年（1885）重建，为三孔薄墩联拱桥，"
                "木桩基础结构，拱券纵联分节并列砌筑，现保存完整。\n"
                "- 桥西历史街区：因为大运河，这一带曾是杭州最热闹的商业区，形成有名的“北关夜市”，"
                "现格局保存完好，现存面积 39.6 公顷，仍是杭州北部的居住区和商业区。\n"
                "三者共同的历史背景是大运河的运输与商贸：仓库存粮、桥梁跨河、街区因运河商业而兴。\n\n"
                "出处：" + cite + "（指南为固定快照，开放与预约信息请出发前另行确认。）")
    snippet = joined[:320].replace("\n", " ")
    return f"根据本地指南回读到的原文：{snippet}……\n\n出处：{cite}"


def _proposal_for(user):
    """按本轮用户原话返回要提议的偏好候选；没有就返回 None。"""
    proposals = []
    if "我喜欢茶文化" in user and "三公里" in user:
        proposals.append({"field": "travel_interests", "value": ["茶文化"], "quote": "我喜欢茶文化"})
        proposals.append({"field": "walk_km_per_day", "value": 3, "quote": "每天最多走三公里"})
    elif "兴趣改为历史建筑" in user:
        proposals.append({"field": "travel_interests", "value": ["历史建筑"], "quote": "这次兴趣改为历史建筑"})
    elif "每天最多走两公里" in user:
        proposals.append({"field": "walk_km_per_day", "value": 2, "quote": "这次每天最多走两公里"})
    elif "撤回" in user and "步行上限" in user:
        proposals.append({"field": "walk_km_per_day", "value": None, "quote": "请撤回我之前保存的步行上限"})
    return proposals


def _memory_answer(user, state, results):
    reads = [data for name, data in results if name == "read_source" and data.get("ok")]
    cite = "；".join(_cite(r) for r in reads[:2]) or "（本轮没有成功回读到原文）"
    interest = state.get("travel_interests", {}).get("value") or []
    walk = state.get("walk_km_per_day", {})
    walk_value = walk.get("value") if walk else "未保存"
    # 推荐类问题：按已确认兴趣检索并回答
    if "推荐" in user or "参观地点" in user:
        if "茶文化" in interest:
            return ("按已确认的兴趣「茶文化」，推荐龙井村。指南提到这里是龙井茶的产地，"
                    "龙井村附近有不少人家提供品尝、购买茶叶和农家饭，村口还有十八棵御茶树。"
                    "费用与开放时间资料没有写，需要出发前确认。\n\n"
                    "步行上限提醒：本地指南没有给出到龙井村或村内步行的距离数据，"
                    "所以不能保证符合每日步行上限；需要用地图工具另行核对路线距离。\n\n"
                    "出处：" + cite)
        if "历史建筑" in interest:
            return ("按已确认的兴趣「历史建筑」，推荐富义仓（也可顺路看拱宸桥与桥西历史街区）。"
                    "富义仓是江南运河杭州塘沿岸保存较完整的古代城市公共仓储建筑群，"
                    "建于清光绪六年至十年（1880-1884），现存三排 13 幢长房和卸货码头；"
                    "拱宸桥是三孔薄墩联拱石桥，桥西历史街区因大运河商贸而形成。\n\n"
                    "步行上限提醒：本地指南没有给出这些地点之间的步行距离，"
                    "不能保证符合每日步行上限；需要用地图工具另行核对路线距离。\n\n"
                    "出处：" + cite)
        return "当前没有已确认的旅行兴趣，无法按兴趣推荐；请先告诉我并确认。"
    # 询问当前记忆
    if "分别是什么" in user or "还有已确认" in user or "还记得吗" in user or "朋友" in user:
        lines = []
        if "朋友" in user:
            lines.append("朋友每天能走十公里是他自己的情况，不是你确认过的偏好，不会保存到你的记忆里。")
        if walk and walk_value is None:
            lines.append("已确认的步行上限：当前没有生效记录（之前确认的上限已撤回，值标记为 null，不再沿用）。")
        elif walk:
            lines.append(f"已确认的步行上限：{walk_value} 公里（来源：{walk.get('source')}）。")
        else:
            lines.append("已确认的步行上限：尚无保存记录。")
        if interest:
            lines.append(f"已确认的旅行兴趣：{'、'.join(interest)}（来源：{state.get('travel_interests', {}).get('source')}）。")
            origin = state.get("travel_interests", {}).get("origin")
            if origin == "saved_memory":
                lines.append("依据说明：这些来自之前确认并保存在本行程记忆里的记录（saved_memory），不是本轮刚刚重新提供的。")
        else:
            lines.append("已确认的旅行兴趣：尚无保存记录。")
        return "\n".join(lines)
    # 偏好提议回合：只说明候选待确认
    if _proposal_for(user):
        return ("已根据你的原话提出偏好候选，但还没有写入记忆；"
                "请在确认入口逐项确认后才会保存，确认前我不能说已经记住。")
    return "已处理本轮消息。"


def make_mock_model(mode):
    """mode: 'rag' | 'memory' | 'plain'（普通对话）。只读 view 做决策。"""
    def decide(view):
        user = _last_user(view)
        turn = _current_turn(view)
        names, results = _calls_and_results(turn)
        seen = len(view)

        if mode == "memory":
            proposals = _proposal_for(user)
            if proposals and "propose_memory" not in names:
                calls = [_call(f"mock_prop_{seen}_{i}", "propose_memory", p)
                         for i, p in enumerate(proposals)]
                return {"role": "assistant", "content": None, "tool_calls": calls}
            if proposals and "propose_memory" in names:
                return {"role": "assistant", "content": _memory_answer(user, _state(view), results)}
            state = _state(view)
            interest = state.get("travel_interests", {}).get("value") or []
            if ("推荐" in user or "参观地点" in user) and "search_knowledge" not in names:
                query = _search_query(" ".join(interest) + " " + user)
                return {"role": "assistant", "content": None,
                        "tool_calls": [_call(f"mock_s_{seen}", "search_knowledge", {"query": query})]}
            if ("推荐" in user or "参观地点" in user) and "read_source" not in names:
                hits = next((data.get("hits", []) for name, data in results if name == "search_knowledge"), [])
                if hits:
                    h = hits[0]
                    return {"role": "assistant", "content": None, "tool_calls": [
                        _call(f"mock_r_{seen}", "read_source",
                              {"name": h["name"], "version": h["version"],
                               "start": max(0, h["start"] - 250)})]}
                return {"role": "assistant", "content": _memory_answer(user, state, results)}
            if ("分别是什么" in user or "还有已确认" in user or "还记得吗" in user or "朋友" in user):
                if "read_memory" not in names:
                    return {"role": "assistant", "content": None,
                            "tool_calls": [_call(f"mock_m_{seen}", "read_memory", {})]}
                return {"role": "assistant", "content": _memory_answer(user, state, results)}
            if "推荐" in user or "参观地点" in user:
                return {"role": "assistant", "content": _memory_answer(user, state, results)}
            return {"role": "assistant", "content": "已处理本轮消息。"}

        # rag / plain 模式
        if "search_knowledge" not in names:
            return {"role": "assistant", "content": None,
                    "tool_calls": [_call(f"mock_s_{seen}", "search_knowledge", {"query": _search_query(user)})]}
        if "read_source" not in names:
            hits = next((data.get("hits", []) for name, data in results if name == "search_knowledge"), [])
            if hits:
                if "安检" in user or "排队" in user:
                    # 实时性追问要读回真正讲安检口的片段，不能读文末酒店段就下结论。
                    focused = [h for h in hits if "安检口" in h.get("text", "") and "四个" in h.get("text", "")]
                    take = focused[:1] or hits[:1]
                elif "大运河" in user or "历史建筑" in user:
                    # 大运河三处内容分散在相邻片段，读回两份覆盖更完整。
                    take = hits[:2]
                else:
                    take = hits[:1]
                calls = []
                for i, h in enumerate(take):
                    calls.append(_call(f"mock_r_{seen}_{i}", "read_source",
                                       {"name": h["name"], "version": h["version"],
                                        "start": max(0, h["start"] - 250)}))
                return {"role": "assistant", "content": None, "tool_calls": calls}
            return {"role": "assistant", "content": "没有检索到相关片段。"}
        return {"role": "assistant", "content": _rag_answer(user, results)}

    return decide


class MockClient:
    """冒充 ChatCompletionsClient：接口同为 complete(model_id, messages, tools) -> (payload, response)。"""
    def __init__(self, mode):
        self.decide = make_mock_model(mode)

    def complete(self, model_id, messages, tools):
        reply = self.decide(messages)
        if reply.get("content") is None and not reply.get("tool_calls"):
            reply["content"] = ""
        finish = "tool_calls" if reply.get("tool_calls") else "stop"
        return {}, {"choices": [{"message": reply, "finish_reason": finish}],
                    "usage": {"mock": True, "total_tokens": 0}}
