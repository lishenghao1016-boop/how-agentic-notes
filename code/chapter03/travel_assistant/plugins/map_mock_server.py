"""本地模拟地图 MCP 服务（个人实验新增）。

为什么需要它：官方实验 2-3~2-5 里的地图查询走高德真实 MCP 服务，需要申请
AMAP_API_KEY。本机没有 Key 时提供一个结构相同、数据明确标注为「示意」的
本地 MCP 服务：工具名与参数和 plugins/maps.py 期望的 maps_text_search /
maps_geo / maps_direction_walking / maps_search_detail 对齐，因此宿主侧的
登记与调用链路不用改，换 --maps（真实高德）时只换服务端进程。

数字来源：桂林市区几个常见点的示意坐标与步行距离，写死在下面，返回值里
带 "mock": true 和说明。任何正式引用都必须换成真实服务结果。
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mcp.server.fastmcp import FastMCP

server = FastMCP("guilin-maps-mock")

# 示意地点：坐标为桂林市区约略经纬度，只用于演示「先定位再规划」的链路。
_PLACES = [
    {"id": "mock_poi_1", "name": "桂林站", "city": "桂林", "address": "秀峰区站前路（示意）",
     "location": "110.2900,25.2700"},
    {"id": "mock_poi_2", "name": "象鼻山景区", "city": "桂林", "address": "秀峰区滨江路（示意）",
     "location": "110.2920,25.2730"},
    {"id": "mock_poi_3", "name": "东西巷", "city": "桂林", "address": "秀峰区正阳路（示意）",
     "location": "110.2880,25.2780"},
    {"id": "mock_poi_4", "name": "桂林博物馆", "city": "桂林", "address": "秀峰区西城路（示意）",
     "location": "110.2790,25.2850"},
]


def _wrap(data):
    return {"ok": True, "mock": True, "source": "本地模拟地图服务（示意数据）", "data": data}


@server.tool()
def maps_text_search(keywords: str, city: str = "") -> dict:
    """按关键词搜索地点，返回名称与坐标（模拟服务，数据为示意值）。"""
    hits = [
        {k: v for k, v in p.items() if k in ("id", "name", "city", "address", "location")}
        for p in _PLACES
        if keywords in p["name"] and (not city or city in p["city"])
    ]
    return _wrap({"pois": hits, "note": "模拟服务：命中为空不代表现实中不存在该地点。"})


@server.tool()
def maps_geo(address: str, city: str = "") -> dict:
    """将地址解析为经纬度坐标（模拟服务，数据为示意值）。"""
    for place in _PLACES:
        if address in place["name"] or place["name"] in address:
            return _wrap({"geocodes": [{"formatted_address": place["name"], "location": place["location"]}]})
    return _wrap({"geocodes": [], "note": "模拟服务未收录该地址，请换用已收录地点名重试。"})


@server.tool()
def maps_search_detail(id: str) -> dict:
    """按地点 ID 查询详情（模拟服务，数据为示意值）。"""
    for place in _PLACES:
        if place["id"] == id:
            return _wrap({"poi": place, "note": "模拟服务：详情为示意值。"})
    return {"ok": False, "mock": True, "error": "未找到该地点 ID（模拟服务）。"}


# 第 3 章个人实验改动（同第 2 章扩展）：按坐标对返回固定示意路段，
# 让「先定位再规划」在桂林站→象鼻山→东西巷这条顺序上能演算出三公里上限的取舍。
_SEGMENTS = {
    ("110.2900,25.2700", "110.2920,25.2730"): (1150, 940, "（示意步骤）沿站前路、滨江路步行至象鼻山景区南门。"),
    ("110.2920,25.2730", "110.2880,25.2780"): (1250, 1020, "（示意步骤）沿滨江路步行至正阳路口，再进入东西巷。"),
    ("110.2920,25.2730", "110.2790,25.2850"): (1850, 1480, "（示意步骤）沿西城路步行至桂林博物馆。"),
    ("110.2900,25.2700", "110.2880,25.2780"): (1350, 1100, "（示意步骤）经秀峰路步行至东西巷。"),
}


@server.tool()
def maps_direction_walking(origin: str, destination: str) -> dict:
    """查询两地步行路线，返回距离（米）与耗时（秒）（模拟服务，数据为示意值）。

    第 3 章起按坐标对返回固定桂林市区示意路段（见 _SEGMENTS），未知坐标对
    返回空路径而不是编造距离；真实路网计算请接入高德 --maps 后查询。
    """
    if not origin.strip() or not destination.strip():
        return {"ok": False, "mock": True, "error": "origin 与 destination 不能为空。"}
    hit = _SEGMENTS.get((origin.strip(), destination.strip()))
    if hit is None:
        return _wrap({"paths": [], "origin": origin, "destination": destination,
                      "note": "模拟服务未收录该坐标对的示意路段，请先查地点取得已收录坐标再规划。"})
    distance, duration, instruction = hit
    return _wrap({
        "paths": [{
            "distance": str(distance),
            "duration": str(duration),
            "steps": [{"instruction": instruction}],
            "note": f"模拟服务示意值：{distance} 米，不含参观、排队和景区内部步行；"
                    "真实距离请接入高德 --maps 后查询。",
        }],
        "origin": origin,
        "destination": destination,
    })


if __name__ == "__main__":
    server.run(transport="stdio")
