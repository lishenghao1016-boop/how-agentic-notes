# 实验 5-4：摘要与原始记录能否互补（完整会话与批量对照）

请先按[单题实验指南](TEACHING.md)完成一次读取与回答。以下内容用于自行准备材料、扩大问题范围和排查失败情况，不是首次运行的前置步骤。

将长历史压缩为一份摘要后，部分对象、日期与例外细节可能丢失。本实验保持摘要不变，区分两种补救方式：让模型再次检查自己的答案，以及让模型取得新的原始记录后再作答。

## 学习路线

| 步骤 | 本实验要做什么 |
|---|---|
| [准备与运行](TEACHING.md) | 先查看摘要，再看取回的原文 |
| [修改与观察](#回读实际做了什么) | 区分多想一次与补充新依据 |
| [结果与解释](#结果怎样判断) | 核对回答所用的原文与查询 |

先按[实验指南](TEACHING.md)基于已有摘要让自己的模型提出查询并生成新回答，比较“多检查一次”与“补充新依据”。历史与摘要由[统一资源包](../MATERIALS.md)提供，下方完整流程用于重新生成摘要或扩大问题范围。

安装依赖并配置模型后，先运行一道问题：

```bash
uv run --locked python read_case.py --run --output results/my_drinks
uv run --locked python read_case.py --run --neighbors 0 --output results/my_direct_hits
```

每条命令最多发起四次新请求，依次为仅摘要回答、生成草稿与查询、检查草稿、回读后回答。运行后打开各自目录的 `RESULTS.md` 对比结果。摘要保持固定，本次不产生重新生成摘要的费用。由于查询会重新生成，两次运行的差异不能全部归因于邻居扩展。去掉 `--run` 参数时，程序只重建历史材料并生成 `cases.md`，输入改变后不会沿用旧答案。首次获取分词表需要联网。

## 安装

阅读材料中的两段会话来自固定版本的 [LoCoMo](https://github.com/snap-research/locomo)，数据遵循 CC BY-NC 4.0 许可协议，许可证副本见 [LOCOMO-LICENSE.txt](LOCOMO-LICENSE.txt)。会话、原问答与生成摘要均保留记录时的内容，生成摘要的来源审阅与用量在 RESULTS 中单独列出。

本目录使用独立环境，推荐 Python 3.13，也支持 3.12：

```powershell
uv sync --locked --python 3.13
```

普通 pip 安装方式如下：

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
```

在 macOS 或 Linux 系统中，请将 `.venv/Scripts/python.exe` 替换为 `.venv/bin/python`。运行自己的模型实验前，将本目录 `.env.example` 复制为 `.env`，填写模型 ID、服务地址和 API Key，例如从 [DeepSeek 开放平台](https://platform.deepseek.com/)创建密钥。本实验无需 GPU、嵌入服务或向量数据库。

## 先生成不看问题的摘要

```powershell
.venv/Scripts/python.exe prepare.py
.venv/Scripts/python.exe summary.py
```

本实验与实验 5-1 使用同一份固定 LoCoMo 开发切片，包含两段完整历史和六道预先选定的问题。`prepare.py` 和 `reading.py` 沿用其数据与词项基线实现，但本目录不依赖另一个实验的虚拟环境。已有原始数据时会执行本地校验，缺失时下载固定提交并核对 SHA-256，且不读取测试会话的问题选题。

默认执行只打印计划，真实调用需执行：

```powershell
.venv/Scripts/python.exe summary.py --run --output runs/my_summaries
.venv/Scripts/python.exe inspect_summary.py runs/my_summaries --output results/my_summary_sources.json
```

每段会话只请求一次摘要，最多两次请求，按顺序执行且无自动重试。一旦发生 API 错误或无法识别的响应结构，程序立即停止后续派发。不允许反复生成摘要再挑选最利于答题的版本。

中断后先查看恢复计划，再继续执行尚未开始的任务：

```powershell
.venv/Scripts/python.exe resume_summary.py runs/my_summaries
.venv/Scripts/python.exe resume_summary.py runs/my_summaries --run --output runs/my_recovery
```

已有成功或失败记录的任务默认不会重新运行。只有在需要补发连接超时等传输失败时，才附加 `--retry-transport-errors`。每次尝试会另存至新目录并保留原记录。该选项不会重新生成格式错误、超长或内容不理想的摘要。继续恢复时应使用最近一次的恢复目录，程序会自动核对并追溯此前的尝试。

恢复请求会在解析响应之前记录 HTTP 状态、响应长度和摘要值，用于区分服务返回异常与解析异常。未收到响应时则记录传输错误。所有记录均不保存认证头或模型隐藏推理内容。

摘要模型只看到完整历史，看不到这六道问题、参考答案或评分来源。它输出最多 24 条带来源 ID 的事实，规范化 JSON 按 `cl100k_base` 估算不超过 1200 token，请求输出上限为 4096 token。两者分别约束记忆容量与模型生成长度，属于不同预算。超长、截断或无效格式会单独记录，不会静默截短。

`ready_for_source_review` 只表示结构与引用 ID 格式合格，并不证明摘要内容忠实。例如原文写的是 Paris，摘要写成 Rome 却引用了同一个真实 ID，格式检查仍可能通过。`inspect_summary.py` 会把每条摘要事实与所引原文并排列出，留下待填写的核对项，不会自动判定事实正确。存在错误的摘要也应保留。若人工修订，应另存新版本并注明修改内容。

## 为什么需要四个条件

四组条件共用同一份冻结摘要和同一个回答模型。

- **仅摘要**：直接回答，观察压缩后的信息是否足够。
- **摘要 + 回读**：先提出草稿和最多两条搜索查询，再读取原始消息，最后回答。
- **摘要 + 自检**：复用回读组的同一份草稿，第二次回答时不提供新的原文。
- **摘要 + 标注原文**：直接补入标注来源，检查提供必要记录后模型能否作答。该组使用了评价侧信息，仅用于诊断。

回读与自检共享第一次模型输出。两份最终请求使用相同的指令、问题、摘要和草稿，仅 `original_records` 不同。如果查询为空或未取到记录，两份最终请求将完全相同，此时不能把答案波动解释为证据收益。

计划在六道题上独立重复两次。每个题次实际需要五次调用：直接摘要一次、共享草稿一次、两条分支各一次、标注原文诊断一次，共 60 次回答阶段调用，另加两次摘要生成。若按每种方法单独部署核算费用，回读和自检各自包含两次调用。而在真实总账中共享草稿只计一次，不能把重复归属后的用量误当作实际总消耗。

这仍不是严格等 token 成本的比较，因为回读组获得了更多原文，最终输入通常更长。报告应同时列出取得的来源、实际调用数与 token 用量，不能仅凭第二次回答更好就断定方法有效。

## 回读实际做了什么

`protocol.py` 将回读拆分为三个可检查的步骤：解析最多两条短查询，每条使用 BM25 查找前三个正分消息，再以命中消息为中心补入同一会话中的前后各一条。来源编号仅用于定位，不参与词项索引。

候选消息去重后逐条装入，并按时间顺序呈现。完整最终输入的估算上限为 4096 token，遇到放不下的记录即停止，不切割原文。`searches`、`candidate_ids`、`selected_ids` 和首次超限记录均会保留，便于定位问题是查询未命中还是预算未装下。

这里采用的是应用层 JSON 查询与本地检索回写，并非原生 Function Calling，也不是完整的 MemGPT 复现。测试中的微型历史仅用于校验协议，正式结论必须来自固定长会话及真实模型调用。

## 结果怎样判断

先核对摘要保留了哪些事实，再在运行回答前为固定问题标记“摘要足够”“需要原文”或“存在歧义”。不得根据模型答对或答错事后调整分组。如果某个分组没有题目，报告中保留为空即可。

当回读优于自检时，查看新增来源是否补齐了必要条件。当标注原文有效而回读无效时，检查查询与检索环节。当两者都无效时，再检查回答端与问题标注。引用 ID 存在不等于事实受支持，词项 F1 也不代表语义正确率。原数据中的相对日期和日常活动歧义仍单独列出。

## 完成来源审阅，再运行回答

取得两段可用摘要后，生成审阅文件。下面以 `runs/my_summaries` 表示保存摘要的目录，若此前使用过恢复入口，请替换为最近一次恢复目录：

```powershell
.venv/Scripts/python.exe review.py runs/my_summaries --output runs/review.json
```

在 `review.json` 中填写审阅人与时间。逐条阅读 `source_records`，为每条事实填写 `supported`（`true` 或 `false`）和依据说明 `review_note`，切勿修改模型写出的事实。即使发现摘要错误也应保留原文，因为这正是后续回读可能需要纠正的问题。

随后为六道固定问题填写 `group` 和 `note`。其中 `summary_sufficient` 表示摘要已保留答题所需事实，`needs_original` 表示必须回查遗漏的原始记录，`ambiguous` 表示问题或来源的解释存在歧义。判断依据写在 `note` 中，此阶段尚不运行回答模型。

```powershell
.venv/Scripts/python.exe qa.py prepare runs/my_summaries --review runs/review.json --output runs/my_qa
.venv/Scripts/python.exe qa.py execute runs/my_qa
.venv/Scripts/python.exe qa.py execute runs/my_qa --run
.venv/Scripts/python.exe analyze_qa.py runs/my_qa --output results/my_qa.json
```

`prepare` 会核对事实与来源未被改写，并冻结摘要、分组、数据、程序和依赖。`execute` 默认只显示计划，添加 `--run` 后才发起 API 请求。启动前可以核对计划中的最多 60 次回答请求，摘要生成调用另行计算。

每个题次只生成一份草稿，由回读和自检两组共享，两组的执行顺序在题目和重复轮次间交替。当草稿无效时，两条分支均记为无法执行，不编造默认草稿，但仅摘要和标注原文两组仍可独立执行。发生传输错误时程序会停止派发，再次执行同一命令只继续未开始的步骤，已有失败不会自动重发。如果某次尝试已建立目录却缺少完整记录，程序会停止运行，需先检查该次请求是否已执行。

`analyze_qa.py` 同时输出四条件逐题结果、完整的回读与自检配对、原文覆盖情况以及返回用量。回答引用的原文会单列供核对，`source_supported` 默认留空，不能把引用编号有效当作内容正确。这些供审阅的原文不代表模型当时看到了全文，例如仅摘要组看到的只是摘要中的事实及来源编号。模型实际看到的内容以保存的请求为准。

分析器支持处理未完成的批次，并明确保留 `pending` 状态和失败记录。复查自己的新批次时，程序会重建输入并核对请求及评分，已有案例则通过 `read_case.py` 读取。改变输入后不能直接沿用历史回答，每次分析结果也应写入新文件。

## 逐题检查输入与回答

批次停止后，可以直接查看某道题的某次重复，不调用 API：

```powershell
.venv/Scripts/python.exe -X utf8 inspect_case.py runs/my_qa conv-48-q19 --repeat 1 --show-records
```

输出先列出四种条件与共享草稿，再列出查询命中、标注来源覆盖、首次预算排除以及回读请求实际携带的原文。去掉 `--show-records` 可精简输出。题号取自本批次 `plan.json`，查看第二次重复时使用 `--repeat 2`。

排查时先定位遗漏发生在哪一层：查询未命中、预算未装入，还是回答未正确使用已取得的来源。随后对照原文，核对回答中的对象、时间和限定关系。来源覆盖只对预先标注的 ID 计数，词项 F1 只衡量文字重合，两者都不等同于语义正确率。总用量按实际请求求和，共享草稿只计一次。服务失败的用量记为未知，未执行的步骤保留 `pending`。

该命令会先核对冻结输入、请求和评分再展示结果，并拒绝读取仍在运行中的批次，避免把尚未写完的文件误作完整证据。它默认使用当前目录的分析代码。若代码已发生协议变化，请按上一节方式使用该批次冻结的分析入口。

## 单独补发服务失败

原始计划全部结束后，可以安排一次有界补发。先冻结补发清单，再查看计划，输出目录放在原批次同级位置：

```powershell
.venv/Scripts/python.exe recover_qa.py prepare runs/my_qa --output runs/my_qa_transport_recovery
.venv/Scripts/python.exe recover_qa.py execute runs/my_qa_transport_recovery
.venv/Scripts/python.exe recover_qa.py execute runs/my_qa_transport_recovery --run
.venv/Scripts/python.exe recover_qa.py analyze runs/my_qa_transport_recovery --output results/my_qa_recovery.json
```

补发清单只包含可重试的传输或 HTTP 错误，以及由此导致缺少草稿的分支。成功答案、无效格式和内容质量问题不纳入补发。每个清单步骤至多发送一次，最大调用数在准备阶段固定。中断后再次执行相同 `execute` 命令，只继续该补发批次中尚未开始的步骤，不重复本轮已失败的请求。

已有请求逐字复用原请求体，模型、服务地址、Python 版本和依赖均保持一致。若原草稿请求失败，须等草稿补发成功后再生成两条分支，两组共用这份新草稿，不能借用另一次重复的草稿。程序会校验原批次的全部 JSON 记录及补发代码，不会改写原目录。

补发分析中的每一行都保留 `original_status`，并以 `source` 区分原结果和补发结果。原始调用与新增调用的返回用量分开统计，缺失用量仍记为未知。比较答案时应明确交代哪些请求经过补发并保留原始失败率，不能把原批与补发合并称为一次无失败运行。程序仅负责重建记录与评分，答案是否受来源支持仍需逐题阅读原文确认。

## 查看已有结果

已有记录包含两份各 24 条事实的摘要，以及六道题、两次重复的问答比较。部分请求遇到了服务失败，原始尝试与单独补发的结果已分别保留。

建议先阅读[结果概览](READING_RESULTS.md)，理解来源覆盖、词项 F1 和调用用量各自反映什么。具体输入与回答可按实验指南查阅随附材料，自己的运行结果则查看程序打印的输出目录。

## 数据来源

沿用 [LoCoMo](https://github.com/snap-research/locomo) 固定提交 `3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376`。数据采用 CC BY-NC 4.0 许可协议，许可证副本见 [LOCOMO-LICENSE.txt](LOCOMO-LICENSE.txt)。生成数据、真实密钥与运行原文均不纳入版本控制，可按固定来源和命令恢复。
