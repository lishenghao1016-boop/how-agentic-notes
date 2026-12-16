# 第 1 章实验：旅行助手

自己动手复现课程 1.3 节的 Agent Loop。目录结构对应课程仓库 `code/chapter01/`，`main.py` 留成骨架，按正文顺序逐段实现。

- 课程原文：https://datawhalechina.github.io/how-agentic/zh/
- 完整对照版（只读）：课程仓库 `code/chapter01/travel_assistant/main.py`
- 许可：CC BY-NC-SA 4.0（`documents/A.md`、`B.md` 来自课程示例，可替换成自己的内容）

## 目录

```text
code/chapter01/
├── .env.example          # 复制为 .env 后填密钥（.env 不要外传）
├── .python-version       # 3.13
├── .gitignore
├── requirements.txt
├── README.md
└── travel_assistant/
    ├── main.py           # 骨架：按 1.3.1 → 1.3.3 填实现
    └── documents/
        ├── A.md          # 旅行偏好
        └── B.md          # 行程约束
```

`main.py` 的 `load_config` 从上一级（本章目录）读 `.env`，这对应课程里「`.env` 放在 `code/chapter01/`」的设计。

## 环境准备（macOS）

```bash
cd How-Agentic/code/chapter01
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## 配置

```bash
cp .env.example .env
# 编辑 .env，填 BOOK_BASE_URL / BOOK_API_KEY / BOOK_MODEL / TAVILY_API_KEY
```

模型服务需要支持 Chat Completions 的 `tools` / `tool_calls`（DeepSeek、阿里云百炼等兼容接口都可以）。Tavily 密钥在 https://app.tavily.com/ 获取。

## 运行

`main.py` 实现完成后，在本章目录执行：

```bash
python -X utf8 travel_assistant/main.py
```

每次运行会在 `travel_assistant/runs/<时间戳>/` 下生成：

- `answer.md`：最终旅行建议
- `messages.json`：完整消息过程，对照正文 1.3.4 节逐轮检查「前一步结果如何进入下一步判断」

## 实现顺序对照

| 正文小节 | 要写的东西 |
| --- | --- |
| 1.3.1 | 导入模块、`ROOT`、`load_config` |
| 1.3.2 | `read_document`、`search_web`、`TOOLS`、`TASK` / `SYSTEM`、`call_model`、`run_tool` |
| 1.3.3 | `agent_loop`、`main` |

## 提醒

- 密钥只放本机 `.env`，不进代码、笔记、打卡稿。
- 课程里的错误处理与调用上限不是装饰：`finish_reason` 校验、工具参数校验、搜索次数上限，建议一个都别省。
- 单次运行限额：6 次模型调用、8 次工具执行、最多 4 次搜索、模型超时 45 秒、搜索超时 30 秒。
