# 第 1 章实验：旅行助手（桂林三日游 · 免 Key 搜索版）

对照《从零开始设计智能体》（How-Agentic）第 1 章 1.3 节实现的最小 Agent Loop，做了两处改动：

- 将行程约束（`documents/B.md`）与任务提示改为桂林三日游；
- 将原版 Tavily 搜索替换为免 API Key 的 `ddgs` 搜索，并增加 `--mock` 本地模拟模型模式，方便无模型 Key 时直接验证工具执行和消息回填循环。

- 课程原文：https://datawhalechina.github.io/how-agentic/zh/
- 许可协议：CC BY-NC-SA 4.0

## 目录结构

```text
code/chapter01/
├── .env.example          # 复制为 .env 后填三项模型配置（不提交仓库）
├── .python-version       # 3.13
├── .gitignore
├── requirements.txt      # python-dotenv + ddgs
├── README.md
└── travel_assistant/
    ├── main.py           # 核心实现（支持正常模式和 --mock 模式）
    └── documents/
        ├── A.md          # 旅行偏好
        └── B.md          # 桂林三日游约束
```

## 环境准备（macOS）

```bash
cd code/chapter01
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## 运行方式

### 1. 接入大模型运行

复制 `.env.example` 为 `.env`，填写三项模型配置（需支持 Chat Completions 的 `tools` / `tool_calls`，不再需要 `TAVILY_API_KEY`）：

```bash
cp .env.example .env
python -X utf8 travel_assistant/main.py
```

### 2. 无模型 Key 本地模拟运行

保留真实的本地文件读取与联网搜索，仅用本地模拟模型驱动 `agent_loop`：

```bash
python -X utf8 travel_assistant/main.py --mock
```

运行后会在 `travel_assistant/runs/<时间戳>/` 下生成 `answer.md`（最终行程）和 `messages.json`（完整消息轨迹）。单次运行上限为 6 次模型调用、8 次工具执行、最多 4 次搜索。
