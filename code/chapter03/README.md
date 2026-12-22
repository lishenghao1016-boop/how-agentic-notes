# 第 3 章：理解上下文

本章材料说明见[材料准备](MATERIALS.md)。

当旅行要求不断更新、历史交互越积越长时，哪些内容应当进入下一次模型调用，哪些可以压缩归档或暂时移出？建议从[旅行助手主案例](travel_assistant/README.md)起步：在第 2 章行动循环的基础上接入上下文组装器，查看每轮实际发给模型的消息视图，再动态调整旅行约束与输入预算。

实验 3-2 直接调用该助手的上下文模块，先生成多轮真实行程，再对比两种输入预算下的后续修改。实验 3-1、3-3 与 3-4 则分别独立观察分词编码、KV 缓存复用与跨请求前缀缓存，不另建一套业务助手。

## 安装与配置

主案例使用 `travel_assistant/` 下的独立锁定环境，请按其运行指南完成安装。实验 3-2 直接复用该环境。实验 3-1 与实验 3-3 使用各自目录下的锁定环境，实验 3-4 仅依赖 Python 标准库。已有 `.env` 时保留原有配置，补充缺失字段即可。

本地机制检查可直接运行。涉及真实模型调用的步骤，请按 `travel_assistant/.env.example` 填写服务地址、模型 ID 与 API 密钥。激活虚拟环境后的 Python 路径：macOS / Linux 为 `.venv/bin/python`，Windows 为 `.venv/Scripts/python.exe`。

## 随文实验

按正文中的实验编号进入对应目录，每个入口均列出了任务目标、运行命令与观察重点。

| 实验 | 目录 |
| --- | --- |
| [实验 3-1 文本长度与 token 长度](3-1_tokenization/README.md) | `3-1_tokenization/` |
| [实验 3-2 多轮行程中的压缩与恢复](3-2_context_recovery/README.md) | `3-2_context_recovery/` |
| [实验 3-3 KV 复用是否保持计算结果](3-3_kv_reuse/README.md) | `3-3_kv_reuse/` |
| [实验 3-4 共同前缀与实际缓存命中](3-4_prefix_cache/README.md) | `3-4_prefix_cache/` |

连续多轮修改行程的任务仍在 `travel_assistant/` 中完成。第 2 章的 MCP、Skill 与工具发现开关全部保留，本章新增的是每次模型调用前的输入组装与归档回读。

## 运行后先看哪里

四项实验运行后都会生成 `experience.html`：实验 3-1 查看分词切分与数量，实验 3-2 对照行程结果与实际输入，实验 3-3 核对词表得分误差与耗时，实验 3-4 查看服务端报告的缓存命中量。建议先看结果摘要，再展开核查原始输入与测量明细。结果展示页用于辅助解读，不替代本地实测。

## 从设计到代码

正文中的上下文组装机制对应 `travel_assistant/context.py`：`TaskState` 维护当前已确认要求，`ContextBuilder.build` 按预算筛选与组装输入，`compact` 与 `Archive` 负责长正文归档与回读。实验 3-2 直接调用这些核心类，其余三项实验分别单独检验分词、KV 复用与前缀缓存。


---

## 个人实验说明（桂林本地模拟版）

- 行程目标仍为桂林三日游，硬约束为每日步行上限、第三天 17:00 前返回桂林市区取行李、总预算约 2200 元；
- 网页搜索默认走免 Key 的 `ddgs`（填了 `TAVILY_API_KEY` 时仍走官方 Tavily 路径）；
- 主程序增加 `--mock` 本地模拟模型（决策脚本只读组装后的 `view`，工具执行与上下文组装真实运行）
  与 `--mock-maps` 本地模拟地图 MCP（示意数据带 `mock` 标记，不冒充真实路线）；
- 实验 3-2 的本地入口为 `3-2_context_recovery/run_experiment_mock.py`，实验 3-4 的本地核查为
  `3-4_prefix_cache/local_prefix_check.py`；官方真跑入口仍在 `run_experiment.py` / `experiment.py`，
  需要真实模型、高德或 DeepSeek Key 后按各自 README 运行。

- 本章学习笔记：[notes.md](notes.md)
- 打卡稿：[checkin.md](checkin.md)
