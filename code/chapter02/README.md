# 第 2 章实验：工具与执行（桂林三日游 · 免 Key 模拟版）

对照《从零开始设计智能体》（How-Agentic）第 2 章，在第 1 章桂林旅行助手的基础上继续演进：
任务从「只会回话」推进到「会落盘、会核对」。本目录做了四处个人实验改动：

- 行程目标仍为桂林三日游，硬约束为第三天下午 17:00 前返回桂林市区取行李、总预算约 2200 元；
- 网页搜索改用免 API Key 的 `ddgs`（填了 `TAVILY_API_KEY` 时仍走官方 Tavily 路径）；
- 主程序增加 `--mock` 本地模拟模型：没有模型 Key 时，用写死脚本代替「下一步调哪个工具」的决策，
  但文件读取、联网搜索、地图 MCP 调用、行程写入与回读全部真实执行；
- 地图增加 `--mock-maps` 本地模拟 MCP 服务：工具名与真实高德服务一致，但返回明确标注为示意值的数据，
  只用于把「先定位、再规划、再保存回读」的链路跑通。正式使用请配置 `AMAP_API_KEY` 后走官方 `--maps`。

- 课程原文：https://datawhalechina.github.io/how-agentic/zh/
- 许可协议：CC BY-NC-SA 4.0

## 目录结构

```text
code/chapter02/
├── .python-version
├── README.md                 # 本文件（实验说明）
├── notes.md                  # 第 2 章学习笔记（原 notes/chapter02.md）
├── checkin.md                # 打卡稿（原 checkins/2026-12-18-chapter02-normal.md）
├── travel_assistant/         # 主程序（登记表、行程工具、Harness、MCP/Skill/发现入口）
│   ├── run.py                # 基础版入口，支持 --mock / --mcp / --skill / --discovery / --mock-maps / --maps
│   ├── route_experiment.py   # 路线实验入口（2-3 / 2-4 / 2-5），支持 --mock 与 --mock --check
│   ├── mock_model.py         # 本地模拟模型（仅替模型决策，工具真实执行）
│   ├── registry.py           # 工具登记表：说明、Schema 与执行函数同处登记
│   ├── plan_tools.py         # read_plan / save_plan：版本检查 + 临时文件替换
│   ├── harness.py            # assemble：同一套登记表内组合各插件
│   ├── plugins/
│   │   ├── mcp_bridge.py     # 本地资料 MCP 与模拟地图 MCP 的桥接与登记
│   │   ├── map_mock_server.py# 本地模拟地图服务（示意数据，勿当真实路线引用）
│   │   ├── maps.py           # 高德真实地图 MCP（需 AMAP_API_KEY）
│   │   ├── skill.py          # load_skill：先给用途，调用后才返回完整正文
│   │   └── discovery.py      # discover_tools：按需暴露工具定义
│   └── documents/            # A.md 旅行偏好、B.md 桂林三日游约束
├── 2-1_validation_update/    # 参数校验 vs 版本冲突（免模型）
├── 2-2_result_recovery/      # 反馈丢失后先回读再决策（免模型）
├── 2-3_mcp_connection/       # 经 MCP 查询路线并保存回读
├── 2-4_skill_adoption/       # 同任务对照：不加载 Skill vs 按需加载 Skill
└── 2-5_tool_visibility/      # 同任务对照：全量工具定义 vs 按需发现
```

## 环境准备（macOS）

本章主程序与五个实验共用 `travel_assistant/` 下的同一套锁定环境，不需要为每个实验重复安装。

```bash
cd code/chapter02/travel_assistant
uv sync --locked --extra mcp
```

实验 2-1、2-2 可直接用该虚拟环境解释器运行，无需模型密钥。后三项实验在模拟模式下也无需任何密钥；
真实模式才需要按下节配置 `.env`。

## 运行方式

### 1. 两个免模型实验（先跑这两个）

```bash
cd code/chapter02/2-1_validation_update
../travel_assistant/.venv/bin/python run_experiment.py
# 或官方入口：uv run --locked --project ../travel_assistant python run_experiment.py

cd ../2-2_result_recovery
../travel_assistant/.venv/bin/python run_experiment.py
```

- 2-1 依次验证：正文传数值被 Schema 拒绝且原文件不变；参数合法但版本过期被拒绝；重新读取并合并后保存成功，最终正文仍保留「16:00 前返程」。
- 2-2 故意丢掉一次保存的返回结果：第一次反馈像失败、原参数盲目重试撞上版本冲突、回读后才确认文件其实已经写入。

运行后各实验目录会生成 `experience.html`、`itinerary.md` 与 `result.json`，先看 `itinerary.md` 的真实落盘内容，再展开报告里的请求与反馈。

### 2. 旅行助手基础版（模拟模型，免 Key）

```bash
cd code/chapter02/travel_assistant
.venv/bin/python run.py --mock
```

运行轨迹为：读 A.md、B.md → 搜索桂林资料 → 读行程版本（首次应为 `missing`）→ 按版本保存 → 回读核对。
每次运行生成独立目录 `runs/<时间戳>/`，内含 `itinerary.md`、`answer.md`、`messages.json` 与逐轮 `requests.jsonl`。
回复里说「已保存」不能代替打开 `itinerary.md` 核对。

### 3. 组合能力（同一套循环内自由开关）

```bash
# 本地资料 MCP + Skill
.venv/bin/python run.py --mock --mcp --skill

# 模拟地图路线任务
.venv/bin/python run.py --mock --route-task --mock-maps

# 模拟地图 + Skill
.venv/bin/python run.py --mock --route-task --mock-maps --skill

# 按需发现（先给目录，再加载定义）
.venv/bin/python run.py --mock --mcp --skill --discovery
.venv/bin/python run.py --mock --route-task --mock-maps --skill --discovery
```

这几组只是开关不同，共用同一个 `agent_loop` 与同一份登记表：Skill 只提供方法文字，MCP 只替换或新增工具入口，
工具发现只控制「先向模型暴露哪些定义」，都不会各自再起一套循环。核查效果时要沿 `messages.json` 看实际工具请求，
不能只看启动参数或最终回复的措辞。

### 4. 路线实验官方入口（模拟模式）

```bash
cd code/chapter02/2-3_mcp_connection
../travel_assistant/.venv/bin/python run_experiment.py --mock --check   # 只连模拟地图查一个地点，不调模型
../travel_assistant/.venv/bin/python run_experiment.py --mock           # 定位三点 → 步行规划 → 保存 → 回读

cd ../2-4_skill_adoption
../travel_assistant/.venv/bin/python run_experiment.py --mock           # 对照：未加载 Skill vs 按需加载 Skill

cd ../2-5_tool_visibility
../travel_assistant/.venv/bin/python run_experiment.py --mock           # 对照：全量定义 vs 按需发现
```

每次运行会生成 `runs/<时间戳>/experience.html` 与分组子目录（`1/`、`2/`），先核对每组 `itinerary.md`，
再展开页面里的工具轨迹。模拟地图的坐标与步行数值均为示意值，`messages.json` 里能看到 `mock: true` 标记。

### 5. 真实模式（可选，需要自己准备密钥）

将 `.env.example` 复制为本目录 `.env`，填写模型地址、模型 ID 与 API 密钥；查真实路线时再填写高德 Web 服务的 `AMAP_API_KEY`（申请方式见同目录 `地图服务配置.md`）。搜索密钥 `TAVILY_API_KEY` 可留空，留空时走免 Key 的 `ddgs`。

```bash
cd code/chapter02/travel_assistant
# 基础版真实模型
uv run --locked python run.py
# 本地资料 MCP + Skill
uv run --locked --extra mcp python run.py --mcp --skill
# 高德真实地图（任务与地点以 --task 为准）
uv run --locked --extra mcp python run.py --maps --skill --task "查询桂林站、象鼻山、东西巷的步行路线，保存行程并回读"
```

真实地图的预计时间只含步行本身，不含参观、排队与景区内部步行；同名地点可能命中的是入口、停车场或隔壁门牌地址，保存前必须先核对城市与坐标。

## 本次实验记录

- 实验 2-1 已真实跑通：数值正文在参数校验阶段被拒绝；合法但过期的写入被版本校验拒绝；合并保存后正文保留 16:00 返程要求。
- 实验 2-2 已真实跑通：伪造「保存成功但反馈丢失」后，原参数重试触发版本冲突，回读确认目标正文已经落盘。
- 基础版、MCP+Skill、模拟地图、模拟地图+Skill、按需发现共六组组合均已生成行程文件与完整轨迹；其中 MCP+Skill 组有一次搜索失败，脚本换关键词重试后成功，来源链接只取真实搜索返回。
- 按需发现组首轮只暴露 `discover_tools` 一个定义，加载后才逐步开放业务工具；未先发现就执行 `load_skill` 会失败，这正是登记表「暴露」与「执行准入」要分开的原因。
- 模拟地图返回带 `mock: true` 标记，`answer.md` 与 `itinerary.md` 也注明是示意数据；这部分不能当作桂林真实步行距离引用。

## 密钥安全

`.env`、API Key 与地图 Key 只留本机，已被 `.gitignore` 排除，不得写入源码、笔记或提交到公开仓库。
`messages.json` 含本次输入资料与私人偏好原文，不建议直接公开分享。
