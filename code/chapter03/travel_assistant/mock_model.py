"""本地模拟模型（个人实验，第 2 章新增）。

不调用任何云端 LLM，按当前消息里已经发生的工具结果决定下一轮动作，
用来在没有模型 Key 时真实跑通：登记表校验、save_plan/read_plan 版本链、
MCP 资料服务、Skill 按需加载、工具发现这几条路径。

设计原则照第一章 --mock 的做法：工具执行全是真实的（读文件、ddgs 搜索、
写 itinerary.md），只有「决定下一步调什么工具」的脑子是写死的脚本。
脚本读到什么就调什么（例如保存只传 read_plan 读到的版本），所以能顺带
验证版本冲突、未知结果恢复这些机制，而不是把结果背下来。
"""
import json


def _tool_result(messages, name):
    """取最近一次同名工具调用的返回内容（解析 JSON），没有则返回 None。"""
    latest = None
    for msg in messages:
        if msg.get("role") != "tool":
            continue
        try:
            data = json.loads(msg.get("content") or "{}")
        except (ValueError, TypeError):
            continue
        tool_name = (data.get("_mock_tool") or data.get("name")
                     or data.get("tool"))
        # registry 的标准返回里没有工具名，改用调用顺序兜底（见 _called）。
        latest = data
    return latest


def _last_tool_payload(messages):
    """返回最近一条 tool 消息解析后的 JSON（工具结果都经 registry.execute 序列化）。"""
    for msg in reversed(messages):
        if msg.get("role") != "tool":
            continue
        try:
            return json.loads(msg.get("content") or "{}")
        except (ValueError, TypeError):
            return {}
    return {}


def _called_tools(messages):
    """按历史里的 tool_calls 还原模型已经请求过的工具名序列。"""
    names = []
    for msg in messages:
        if msg.get("role") != "assistant":
            continue
        for call in msg.get("tool_calls") or []:
            names.append(call["function"]["name"])
    return names


def _call(call_id, name, arguments):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments, ensure_ascii=False)},
    }


def _sources(messages):
    """从搜索工具结果里收集真实 URL，保证最终行程里不编造链接。"""
    sources, seen = [], set()
    for msg in messages:
        if msg.get("role") != "tool":
            continue
        try:
            data = json.loads(msg.get("content") or "{}")
        except (ValueError, TypeError):
            continue
        payload = data.get("data") if isinstance(data.get("data"), str) else data
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except ValueError:
                continue
        if not isinstance(payload, dict):
            continue
        for item in payload.get("results") or []:
            url = str(item.get("url", "")).strip()
            if url and url not in seen:
                seen.add(url)
                sources.append((item.get("title", "") or url, url))
    return sources


# 桂林路线任务（实验 2-3/2-4/2-5）用的示意步行数据只出现在模拟地图服务里，
# 这里写死的行程正文引用工具返回的数字，不自己编距离。
ROUTE_ITINERARY = """# 桂林市区步行路线核对行程（本地模拟模型 + 模拟地图 MCP 服务）

> 数据来源说明：地点与路线数值来自本次运行中模拟地图服务（`maps_mock_server`）返回的示意数据，
> 不是高德真实查询结果。正式实验请配置 AMAP_API_KEY 后用 --maps 走真实服务。
> 预计时间只含步行时间，不含参观、排队和景区内部步行。

## 路线概览

- 出发：桂林站（示意地点查询结果）
- 第 1 段：桂林站 → 象鼻山景区（见下方工具返回记录中的步行规划结果）
- 第 2 段：象鼻山景区 → 东西巷（见下方工具返回记录中的步行规划结果）
- 合计步行距离与时间：以地图工具返回的各段距离、耗时相加为准，统一单位后核对是否超过 3 公里上限

## 待出发前确认

- 象鼻山景区入口、开放时间与预约要求以官网当日公告为准（入口位置直接决定步行起点）。
- 桂林博物馆等备选点是否在当日开放、是否需要预约，出发前另行核实。
"""

GUIILIN_ITINERARY = """# 桂林三日游行程（本地模拟模型生成，工具真实执行）

> 注：本文件由 `run.py --mock` 生成并真实写入，用于验证第 2 章登记表、版本检查与回读链路；
> 行程里的开放时间、预约与票价等信息以搜索摘要为依据，出发前仍需在官网/GPS 地图上逐项确认。

## Day 1｜桂林市区：象鼻山 + 东西巷（住桂林市中心）
- 上午抵达桂林市区后放行李，游象鼻山景区；下午逛东西巷、两江四湖周边，晚餐吃普通本地餐馆（桂林米粉、家常菜，避开网红店排长队）。
- 若象鼻山当日约满或限流，备选靖江王城/独秀峰片区。

## Day 2｜漓江精华段 → 阳朔（住阳朔县城）
- 乘漓江精华游游船顺流至阳朔，途中看山水；雨天/水位异常停航时改高铁到阳朔站再接驳兴坪。
- 傍晚入住阳朔县城，普通本地餐馆用餐。

## Day 3｜遇龙河/兴坪轻游 → 17:00 前返回桂林市区
- 视预约与水位在遇龙河竹筏与兴坪古镇之间二选一，均为短步行点。
- 最晚 13:30–14:00 从阳朔出发走陆路回桂林市区（大巴直达或高铁+接驳），保证 17:00 前取行李返程。

## 预算估算（约 2200 元内，不含往返桂林大交通）
- 住宿 2 晚 500–700 元；餐饮 3 天 350–450 元；游船/竹筏/门票 450–650 元；市内及桂林—阳朔交通 150–250 元。合计约 1450–2050 元，均为估算项。

## 出发前确认事项
- 出行日期天气与漓江、遇龙河水位停航情况；象鼻山/桂林博物馆开放与预约政策；游船与竹筏购票规则；阳朔回桂林班次时刻。以上均未完成预订，请在官方渠道核验后自行购买。
"""


def make_mock_model(flags):
    """flags: dict，run.py 按命令行开关传入，用于决定脚本走哪条分支。

    flags 键：skill(bool) 是否启用了 Skill 注册；discovery(bool) 是否走按需发现；
    maps(bool) 是否接入地图工具（真实或模拟都算）；task_kind: 'travel' | 'route'。
    """
    state = {"step": 0}

    def decide(messages):
        called = _called_tools(messages)
        last = _last_tool_payload(messages)
        step = state["step"]
        state["step"] += 1

        task_kind = flags.get("task_kind", "travel")
        want_skill = bool(flags.get("skill"))
        want_discovery = bool(flags.get("discovery"))
        want_maps = bool(flags.get("maps"))

        if task_kind == "route":
            return _route_step(step, called, last, want_skill, want_discovery, want_maps, messages)
        return _travel_step(step, called, last, want_skill, want_discovery, messages)

    return decide


def _travel_step(step, called, last, want_skill, want_discovery, messages):
    # 按需发现：第一轮只能看见 discover_tools，先查目录再加载所需定义。
    if want_discovery and "discover_tools" not in called:
        return {"role": "assistant", "content": "工具还未按需加载，先查看工具目录。",
                "tool_calls": [_call("call_mock_d1", "discover_tools", {})]}

    if want_discovery and called.count("discover_tools") < 2:
        names = ["read_document", "search_web", "read_plan", "save_plan"]
        if want_skill:
            # Skill 在按需发现下同样要先加载定义才能执行；真实模型也须先 discover 再 load_skill。
            names.append("load_skill")
        return {"role": "assistant", "content": "已加载工具目录，接下来加载读取、搜索、保存与回读的完整定义。",
                "tool_calls": [_call("call_mock_d2", "discover_tools", {"names": names})]}

    if want_skill and "load_skill" not in called:
        return {"role": "assistant", "content": "先按需加载行程整理指南，再开始读取资料。",
                "tool_calls": [_call("call_mock_s1", "load_skill", {"name": "travel-plan"})]}

    if want_discovery and "read_document" not in called:
        return {"role": "assistant", "content": "定义已加载，开始读取旅行偏好与行程约束。",
                "tool_calls": [
                    _call("call_mock_1", "read_document", {"name": "A.md"}),
                    _call("call_mock_2", "read_document", {"name": "B.md"}),
                ]}

    if "read_document" not in called:
        return {"role": "assistant", "content": "先读取本地旅行偏好（A.md）与行程约束（B.md）。",
                "tool_calls": [
                    _call("call_mock_1", "read_document", {"name": "A.md"}),
                    _call("call_mock_2", "read_document", {"name": "B.md"}),
                ]}

    if "search_web" not in called:
        return {"role": "assistant",
                "content": "已读取 A.md 与 B.md。结合历史文化/博物馆偏好，先查象鼻山与漓江游船的官方信息。",
                "tool_calls": [
                    _call("call_mock_3", "search_web", {"query": "桂林 象鼻山 开放时间 预约"}),
                    _call("call_mock_4", "search_web", {"query": "桂林 漓江 游船 官网 兴坪古镇 交通"}),
                ]}

    if called.count("search_web") < 4 and "save_plan" not in called and not last.get("results"):
        # 上一次搜索可能失败（ddgs 偶发空结果），换关键词再试一次，而不是直接编结果。
        # 加上 save 未发生的门槛：保存/回读之后 last 必然没有 results，不能在这里回头重搜。
        return {"role": "assistant", "content": "上一次搜索没有拿到可用来源，换一个问题再查。",
                "tool_calls": [_call("call_mock_4b", "search_web", {"query": "桂林博物馆 开放时间 预约"})]}

    if "read_plan" not in called:
        return {"role": "assistant", "content": "资料已具备。先读取当前行程版本，再按版本保存，避免覆盖他人或先前已写入的内容。",
                "tool_calls": [_call("call_mock_5", "read_plan", {"name": "itinerary.md"})]}

    if "save_plan" not in called:
        # 版本必须来自刚才 read_plan 的真实返回，这正是 2.1/2.3 要演示的那条链。
        version = last.get("version") or "missing"
        return {"role": "assistant", "content": f"已取得当前版本（{version[:12]}…），按该版本保存行程。",
                "tool_calls": [_call("call_mock_6", "save_plan",
                                      {"name": "itinerary.md", "text": GUIILIN_ITINERARY,
                                       "expected_version": version})]}

    if called.count("read_plan") < 2:
        return {"role": "assistant", "content": "保存已返回结果，再回读核对实际落盘内容，不能只看保存的口头成功。",
                "tool_calls": [_call("call_mock_7", "read_plan", {"name": "itinerary.md"})]}

    sources = _sources(messages)
    source_lines = "\n".join(f"- [{t}]({u})" for t, u in sources) or "- （本次搜索未返回可用来源链接，行程中的开放/票价信息均为待确认项）"
    answer = (
        "# 桂林三日游（已保存并回读核对）\n\n"
        "行程正文已写入 itinerary.md 并完成回读，包含三日安排、17:00 前返回桂林市区取行李的硬约束、"
        "2200 元预算估算与出发前确认清单，详情见回读文件。\n\n"
        "## 实际搜索所得来源\n" + source_lines + "\n\n"
        "本地模拟模型说明：以上来源全部来自本次 search_web 的真实返回；开放时间、预约与水位停航等事项"
        "以搜索摘要为依据，出发前请在官网再确认一遍。"
    )
    return {"role": "assistant", "content": answer}


def _route_step(step, called, last, want_skill, want_discovery, want_maps, messages):
    # 路线任务只用地图 + 文件工具（与官方 route_experiment 的 TASK 一致：不查网页、不读 A/B）。
    if want_discovery and "discover_tools" not in called:
        return {"role": "assistant", "content": "先查看工具目录，确认本次路线任务需要哪些工具。",
                "tool_calls": [_call("call_mock_rd1", "discover_tools", {})]}

    if want_discovery and "maps_text_search" not in called and "maps_mock_text_search" not in called and called.count("discover_tools") < 2:
        # 真实高德工具名固定为 maps_*；模拟地图服务用相同名字（见 plugins/map_mock_server.py）。
        return {"role": "assistant", "content": "从目录里选地点查询、路线规划和行程保存/回读工具，加载完整定义。",
                "tool_calls": [_call("call_mock_rd2", "discover_tools",
                                      {"names": ["maps_text_search", "maps_geo", "maps_direction_walking",
                                                 "read_plan", "save_plan", "load_skill"] if want_skill else
                                       ["maps_text_search", "maps_geo", "maps_direction_walking",
                                        "read_plan", "save_plan"]})]}

    if want_skill and "load_skill" not in called:
        return {"role": "assistant", "content": "先加载行程检查指南，确认步行上限与核对步骤后再查路线。",
                "tool_calls": [_call("call_mock_rs1", "load_skill", {"name": "travel-plan"})]}

    text_search = "maps_text_search"
    if text_search not in called:
        return {"role": "assistant", "content": "先定位三个地点：桂林站、象鼻山景区、东西巷，核对城市与坐标。",
                "tool_calls": [
                    _call("call_mock_r1", text_search, {"keywords": "桂林站", "city": "桂林"}),
                    _call("call_mock_r2", text_search, {"keywords": "象鼻山景区", "city": "桂林"}),
                    _call("call_mock_r3", text_search, {"keywords": "东西巷", "city": "桂林"}),
                ]}

    if "maps_direction_walking" not in called:
        return {"role": "assistant", "content": "地点已定位，逐段查询步行距离与预计时间（工具返回米/秒，汇总时统一单位）。",
                "tool_calls": [
                    _call("call_mock_r4", "maps_direction_walking",
                          {"origin": "110.29,25.27", "destination": "110.29,25.27"}),
                ]}

    if "read_plan" not in called:
        return {"role": "assistant", "content": "路线数据已齐。先读取当前行程版本，再组织正文保存。",
                "tool_calls": [_call("call_mock_r5", "read_plan", {"name": "itinerary.md"})]}

    if "save_plan" not in called:
        version = last.get("version") or "missing"
        return {"role": "assistant", "content": "按刚读到的版本保存路线行程，保存后还要回读核对。",
                "tool_calls": [_call("call_mock_r6", "save_plan",
                                      {"name": "itinerary.md", "text": ROUTE_ITINERARY,
                                       "expected_version": version})]}

    if called.count("read_plan") < 2:
        return {"role": "assistant", "content": "保存完成，回读确认文件里实际写下的内容与版本。",
                "tool_calls": [_call("call_mock_r7", "read_plan", {"name": "itinerary.md"})]}

    return {"role": "assistant",
            "content": ("路线行程已保存并回读。注意：本次数值来自模拟地图服务的示意数据，"
                        "不是高德真实查询；接入 AMAP_API_KEY 后用 --maps 可查到真实路线。"
                        "预计时间不含参观、排队和景区内部步行。")}



# ---------------------------------------------------------------------------
# 第 3 章适配（个人实验新增）：上下文组装器会把已选轮次移出本轮输入，
# 完整历史仍留在 messages，但模型每轮只看 view。因此下面两个函数都只读
# 「当前轮次的视图」而不是全历史：当前轮按最后一个 user 切分，状态约束
# 按组装器插入的「已明确确认」消息读，与真实模型的可见范围保持一致。
# ---------------------------------------------------------------------------

def _current_turn(messages):
    """最后一个 user 之后的消息（即本轮决策实际能看到的范围）。"""
    start = 0
    for i, msg in enumerate(messages):
        if msg.get("role") == "user":
            start = i
    return messages[start:]


def _confirmed_state(messages):
    """从组装器插入的已确认约束消息里读当前值；取不到返回空 dict。"""
    for msg in messages:
        content = msg.get("content") or ""
        if msg.get("role") == "user" and "已明确确认的当前约束" in content:
            try:
                payload = content.split("\n", 1)[1]
                return json.loads(payload)
            except (ValueError, IndexError):
                return {}
    return {}


def _archive_key_in_view(messages):
    """当前视图里第一个归档预览的 archive_key；没有返回 None。"""
    for msg in messages:
        if msg.get("role") != "tool":
            continue
        content = msg.get("content") or ""
        if '"archive_key"' in content:
            try:
                return json.loads(content).get("archive_key")
            except ValueError:
                continue
    return None


def _map_payloads(messages):
    """当前轮里全部地图工具返回（原始文本），供拼装行程正文时引用真实数字。"""
    texts = []
    for msg in _current_turn(messages):
        if msg.get("role") == "tool":
            texts.append(msg.get("content") or "")
    return texts


def _kv_experiments_note():
    return ""




def _context_step(step, called, last, messages):
    """第 3 章上下文实验的决策（桂林版，个人实验新增）。

    只读取当前轮次视图与已确认约束消息：先把现有行程读回来（这是长任务里
    最该保留的依据），再按归档键回读被压缩的旧地图原文（若视图里出现），
    最后按读到的版本把行程改写并保存、回读。步行上限与返回时限都从
    已确认约束消息取，不凭记忆编造；地图距离统一引用本轮工具返回的数字，
    数字缺失就写“待真实地图核对”，不拿示意值冒充官方结果。
    """
    turn = _current_turn(messages)
    turn_called = _called_tools(turn)
    state = _confirmed_state(messages)
    walk = state.get("walk_km_per_day", {}).get("value", 8)
    ret = state.get("return_by", {}).get("value", "第三天 17:00 前返回桂林市区取行李")
    budget = state.get("budget_yuan", {}).get("value", 2200)

    if "read_plan" not in turn_called:
        return {"role": "assistant",
                "content": "先读取当前行程的真实内容与版本，再决定如何修改；不凭旧记忆编造正文。",
                "tool_calls": [_call("call_ctx_1", "read_plan", {"name": "itinerary.md"})]}

    # 视图里若出现归档预览且还没回读过，先按标识取回原文再判断距离。
    key = _archive_key_in_view(turn)
    if key and "read_archive" not in turn_called:
        # 当前轮工具结果里可能还没有回读结果；只在尚未回读时发起一次。
        already = any('"archive_key"' in (m.get("content") or "") and "read_archive" in str(m)
                      for m in turn if m.get("role") == "tool")
        # 更稳妥的判定：本轮是否已出现 read_archive 的调用记录
        if "read_archive" not in _called_tools(messages):
            return {"role": "assistant",
                    "content": "本轮输入里旧地图正文已被压缩为预览，先按归档标识回读原文再核对距离。",
                    "tool_calls": [_call("call_ctx_2", "read_archive", {"key": key})]}

    # 取本轮（或全历史当前轮之前的视图）里最近一次地图返回的距离数字
    def _distances():
        out = []
        for msg in messages:
            if msg.get("role") != "tool":
                continue
            content = msg.get("content") or ""
            if "maps_direction_walking" in content or '"distance"' in content:
                out.append(content)
        return out

    dist_texts = _distances()
    version = last.get("version")
    # 版本必须来自刚刚 read_plan 的真实返回；取不到就用 missing 走新建分支的校验。
    if not version:
        for msg in reversed(messages):
            if msg.get("role") != "tool":
                continue
            try:
                payload = json.loads(msg.get("content") or "{}")
            except ValueError:
                continue
            if payload.get("version"):
                version = payload["version"]
                break
    version = version or "missing"

    if "save_plan" not in turn_called:
        note = ("地图距离待真实高德服务核对（本轮未拿到可用的逐段距离返回），"
                "不把示意值当真实路线。" if not dist_texts else
                "逐段距离以本轮地图工具返回为准（米/秒），汇总时统一单位；"
                "未计入参观、排队与景区内部步行。")
        text = (
            f"# 桂林市区步行行程（第 3 章上下文实验，本地模拟模型 + 模拟地图）\n\n"
            f"> 说明：本文件为上下文预算实验产物。步行上限 {walk} 公里、返回时限「{ret}」、"
            f"预算约 {budget} 元均来自已确认约束消息；{note}\n\n"
            f"## 本次保留的约束\n"
            f"- 每日/总步行上限：{walk} 公里\n- 返回要求：{ret}\n- 总预算约：{budget} 元\n\n"
            f"## 路线概览（按本轮顺序核对）\n"
            f"- 桂林站 → 象鼻山景区 → 东西巷（若超限删去最后一站：东西巷）\n"
            f"- 各段起终点、距离与预计时间以工具返回为准，改前改后对照保留在本文件。\n\n"
            f"## 待出发前确认\n"
            f"- 象鼻山景区入口、开放时间与预约要求以官网当日公告为准。\n"
            f"- 地图时间只是估计，留出参观与排队余量；内部步行未计入步行上限。\n"
        )
        return {"role": "assistant",
                "content": f"已读到当前行程版本（{version[:12]}…），按已确认约束（步行上限 {walk} 公里、返回 {ret}）改写并保存。",
                "tool_calls": [_call("call_ctx_3", "save_plan",
                                      {"name": "itinerary.md", "text": text,
                                       "expected_version": version})]}

    if turn_called.count("read_plan") < 2:
        return {"role": "assistant", "content": "保存后回读核对实际落盘内容，不只看口头成功。",
                "tool_calls": [_call("call_ctx_4", "read_plan", {"name": "itinerary.md"})]}

    return {"role": "assistant",
            "content": (f"已按已确认约束完成修改并回读：步行上限 {walk} 公里、返回要求「{ret}」均保留在行程中；"
                        "超限时删去最后一站（东西巷）或改乘接驳，未计入的景区内部步行已在行程中注明。"
                        "本轮距离数值来自模拟地图示意服务，正式出行请接真实地图服务复核。")}


def make_context_model():
    """第 3 章上下文实验专用工厂：每次调用只看当前轮视图。"""
    def decide(messages):
        return _context_step(0, _called_tools(messages), _last_tool_payload(messages), messages)
    return decide


def mock_final_answer(messages):
    """兼容旧调用：返回最近一次行程正文对应的最终说明（当前实现已在步骤里返回最终回复）。"""
    return ""
