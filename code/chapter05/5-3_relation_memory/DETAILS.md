# 实验 5-3：关联是否帮助补齐证据（完整会话与批量对照）

所需外置材料与存放位置见[本章材料准备](../MATERIALS.md)，解压统一资源包后即可继续。

请先按[单题实验指南](TEACHING.md)完成一次读取与回答。以下内容用于自行准备材料、扩大问题范围和排查失败情况，不是首次运行的前置步骤。

James 说自己没用过“其他编程语言”，其中的“其他”必须结合前文才能理解。当直接检索已经找齐前文时，沿连接再读一条还有什么价值？本实验在相同容量下比较不同输入，观察连接补入了哪些证据，又挤出了哪些材料。

## 学习路线

| 步骤 | 本实验要做什么 |
|---|---|
| [准备与运行](TEACHING.md) | 先运行一个关联读取案例 |
| [修改与观察](TEACHING.md#继续改变一个条件) | 改变连接或读取条件，比较输入 |
| [结果与解释](TEACHING.md#4-用已有反例理解边界) | 查看补入与挤出的材料 |

实验沿用 [LoCoMo](https://github.com/snap-research/locomo) 的开发划分，固定提交为 `3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376`，保留索引 6 的完整会话（共 689 条记录）。题目选取所有来源可定位、至少标注两条证据的 category 1 问题，以及按原顺序出现的前八道单证据 category 4 问题，共 19 道多记录问题和 8 道单记录问题。缺少来源的题目另记在数据清单中，不补造原文，也不根据运行成绩筛选题目。这里的“多记录”按标注来源定义，不代表每道题都需要严格的多跳推理。

这是一项关联读取机制实验。它固定原文、自动建连后再比较读取过程，不包含 [A-MEM](https://github.com/agiresearch/A-mem) 完整的笔记生成、嵌入与内容演化流程，也不是该论文成绩的复现。公开数据包含生成的会话与图片描述，不能称为真实用户聊天。程序不下载图片，也不使用事件摘要或会话摘要。

请先按[实验指南](TEACHING.md)运行一道问题，用自己的模型比较内容检索与自动关联扩展，再调整每条起始记录最多带入的相关消息数（下文称“邻居名额”），观察输入与回答如何变化。单题入口直接使用已有自动图，最多发起两次新请求。后面的完整流程才会重新建图。

## 安装

在本目录执行以下命令。推荐 Python 3.13，也在 Python 3.12 上通过验证，无需显卡、向量数据库或嵌入 API。

```powershell
uv sync --locked --python 3.13
```

普通 pip 使用同一份锁定依赖：

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install --require-hashes -r requirements.txt
```

在 macOS 或 Linux 系统中，请将 `.venv/Scripts/python.exe` 替换为 `.venv/bin/python`。仅阅读案例不需要 API Key。只有在需要新增模型调用时，才将本目录 `.env.example` 复制为 `.env` 并填写三个模型配置。例如在 [DeepSeek 开放平台](https://platform.deepseek.com/)注册账号，在控制台创建 API Key，并按控制台信息填写模型 ID 与服务地址。接口需要支持 Chat Completions 文本调用，且模型应能按要求返回 JSON，程序不会自动切换模型。

## 先运行一个案例

```powershell
.venv/Scripts/python.exe lesson.py --run --output results/my_antecedent
.venv/Scripts/python.exe lesson.py --run --neighbors 0 --output results/my_no_neighbors
```

每条命令最多发起两次 API 请求，比较内容检索与自动关联图，其中第二条命令关闭了邻居扩展。运行后打开各自目录中的 `RESULTS.md`，查看本次输入与新回答。请求失败不会自动重试。若仅查看已有的五组案例，可去掉 `--run` 并指定 `--output results/recorded_case.json`。此时输出为单个 JSON 文件而非目录，输入改变后若无对应历史回答，程序会明确标为未运行。指南中的换边与标注连接仅用于诊断，单题 API 入口不调用标注连接组。

以下步骤用于另行构建自己的完整实验，保留完整会话与全部对照条件。准备与预览阶段不计费，只有显式传入 `--run` 时才会调用模型。

## 第一步：只看建连输入

```powershell
.venv/Scripts/python.exe run.py prepare-links runs/my_links
.venv/Scripts/python.exe run.py execute runs/my_links
```

这两条命令不调用模型。尚未配置 `.env` 时，可在准备命令后附加 `--model 你的模型ID`。准备程序优先读取本章已有的原始数据，否则下载固定版本并校验 SHA-256。

打开 `runs/my_links/inputs/links-000.json`。每条新记录会从较早记录中召回六个存在词项匹配的候选，再补充紧邻的前两条消息，去重后交给模型。BM25 仅索引正文和图片描述，不索引消息编号、统一附加的日期或说话人字段，但原日期与说话人仍会呈现在模型输入中。

每批包含八条新记录，完整会话共 87 批。模型为每条记录选择最多两条连接，或者选择不连接。请求仅包含原文与候选列表，问题、参考答案和标注来源均不进入建连请求。虽然候选限定为较早记录，但模型能够看到同批记录，因此这属于离线分批建索引，不能声称严格模拟了逐条在线写入。

建连输出上限默认为 8192 token，可在准备阶段通过 `--link-output-cap` 指定。它与回答阶段的 1024 输入上限分属不同预算。部分服务会将推理用量计入输出额度，遇到 `finish_reason` 为 `length` 且公开内容为空时，不能解释为模型选择了不连边。应先检查响应结束原因与用量，再决定是否另建新配置。后续问答阶段的输出上限为 4096 token，输入与输出同样分别记录。

运行前可以先作判断：一条新记录中的代词能否通过前两条消息得到解释？如果关键旧消息未进入候选，模型能否建立正确连接？后续保存的 `candidate_edges` 与最终 `edges` 可以将候选遗漏与建连判断分开排查。

也可以先执行完全不调用模型的候选诊断：

```powershell
.venv/Scripts/python.exe diagnose_candidates.py runs/my_links --output results/my_candidates.json
```

该命令在 512 和 1024 两档预算下比较内容检索、将全部候选直接视为连接以及按标注连接三种输入，记录各自的来源覆盖。第二种条件并非模型生成的图，也不是图质量上限，因为过多候选会竞争有限的邻居名额。该命令只读取冻结输入，允许在建连运行期间执行，不会读取尚未写完的响应。

## 第二步：自动建立关系

```powershell
.venv/Scripts/python.exe run.py execute runs/my_links --run
.venv/Scripts/python.exe run.py graph runs/my_links --output results/my_graph.json
```

只有传入 `--run` 才会真实调用 API。可以加上 `--limit 8` 先执行八个尚未开始的批次，随后再次针对同一目录执行以继续剩余批次。默认并发上限为 2，单次请求超时 180 秒，无自动重试。连续出现两次非完整响应后程序停止派发，并等待在途请求结束。已成功或已失败的批次都不会重新执行。

关系类型分为三类：同一实体或事件、同一事实更新、上下文延续。模型给出的关系类型和理由保存在图报告中，供逐条对照原文核查，类型标注本身不代表已经人工确认。读取阶段将连接视为双向访问路径，不把“存在连接”当作因果、等价或事实成立的证明。关系理由也不会作为新事实送入回答模型。

格式错误、越界候选、重复来源或遗漏来源都会导致整批关系无效，不能将其统计为“模型认为不需要关联”。失败批次涉及的来源单列为未解决记录，其余有效连接仍可构成一张不完整图。全部批次均尝试完成后，才允许准备正式回答。中途查看进展可使用 `graph --allow-partial`，报告会标明哪些批次尚未执行。

### 图变大以后，实际输入变了吗

可以保存两次图快照，比较同一批问题的读取过程。以下命令中只有 `execute --run` 会新增模型调用，其余均为本地分析：

```powershell
.venv/Scripts/python.exe run.py graph runs/my_links --allow-partial --output results/graph_before.json
.venv/Scripts/python.exe run.py execute runs/my_links --run --limit 8
.venv/Scripts/python.exe run.py graph runs/my_links --allow-partial --output results/graph_after.json
.venv/Scripts/python.exe compare_graphs.py runs/my_links --before results/graph_before.json --after results/graph_after.json --budget 1024 --output results/my_graph_growth.json
```

两次快照必须来自同一个冻结实验。程序会依据各自快照包含的原始响应重新建图，核对边、状态与用量，再采用相同的问题、起点规则和预算生成输入。后续追加的请求不会混入旧快照，已有报告也不会被覆盖。

打开比较结果，依次检查以下三个层次。

- `added_edges` 与 `removed_edges`：图结构增加或减少了哪些连接。
- `changed_selection_traces` 与 `changed_requests`：访问过程是否改变，最终提交给模型的请求是否改变。访问路径不同，最终选入的原文仍可能一致。
- `added_annotated_sources` 与 `removed_annotated_sources`：每道题补入或移出了哪些标注来源，不能只统计新增而忽略丢失。

`rows` 保留全部问题的两份完整输入与选择轨迹，包括未发生变化的题目。程序不会再次调用回答模型，也不把来源覆盖直接等同于答题准确率。即使请求完全相同，两次真实生成仍可能产生不同答案。已运行的[图增长对照](https://huggingface.co/datasets/jjyaoao/how-agentic-resources/blob/b753bdced8fa886a51aded38bd24303e232b9192/resources/chapter05/5-3_relation_memory/recorded_cases/full_results/graph_growth_05_to_08.json)可供逐项核查。

也可以结合[结果概览](READING_RESULTS.md)分析一次反直觉的现象：某条记录原本就在输入中，新增连接为什么仍会改变最终输入？可以先作推测，再查看相邻快照中 `conv-47-q34` 的 `selection_trace`，对照 `neighbor`、`ranked_fill` 与 `estimated_size_if_added`。最后在逐边撤除记录中确认去掉新增边后是否恢复了原有材料。这一分析只需使用已有记录，无需再次消耗 API。

## 第三步：保持预算，改变读取路径

```powershell
.venv/Scripts/python.exe run.py prepare-answers runs/my_answers --link-run runs/my_links
.venv/Scripts/python.exe run.py analyze runs/my_answers --output results/my_inputs.json
```

这一步仍不调用回答模型。27 道题在五种条件下各回答两次，共计划 270 个请求。五组共用同一回答模板、相同问题、相同 BM25 起点和 1024 个估算输入 token 的上限。

- **内容检索**：依次装入内容排名靠前的原文。
- **自动关联**：先装入相同的两条起始记录，再尝试从每个起点扩展最多两条邻居，最后按内容排名填充剩余预算。
- **删去一半连接**：按固定随机种子删除自动图中约一半的边，考察漏连的影响。
- **打乱连接**：交换边的端点并保持每个节点的度数不变，考察连接对象的影响。报告会记录实际替换数，打乱后的边不保证全部错误。
- **标注连接**：将同题标注的证据彼此相连。这一组显式使用了评价标签，仅作诊断用途，并非可部署的方法，也不保证能找到起点或装下全部证据。

各组均按原始时间顺序呈现选中的完整记录，执行去重且不截断单条文本。邻居按问题的内容排名排序，预算不足时跳过整条记录。这里控制的是相同上限而非强制等长，实际输入长度与记录数都会在报告中列出。token 数由 `cl100k_base` 估算，不等于服务端精确计量。

准备回答前，全部建连批次必须已完成尝试，但这不意味着每批都成功。`graph_build.json` 保留有效批数、失败原因和 `unresolved_source_records`，后者记录因格式或服务失败而未能得到关系判定的来源。后续比较针对的是实际取得的图，不能将这些缺边全部解释为模型认为没有关系，也不能把结果视为无故障条件下自动建连能力的估计。

打开 `results/my_inputs.json`，先查看 `coverage_before_generation`，确认每组有多少道题取得了全部标注来源，再查看单题的实际输入：

```powershell
.venv/Scripts/python.exe run.py inspect runs/my_answers --question conv-47-q9 --output results/dog_names_inputs.json
```

`selection_trace` 记录了每条原文被选中或被预算排除的原因，以及邻居由哪一起点引入。建议先阅读这些轨迹再看答案。标注证据覆盖不等同于语义正确率，因为数据标注可能并不完备，原文中也可能存在其他等价依据。

### 一条连接究竟改变了什么

选中了某条邻居，并不等于回答必然依赖那条边。可以使用已保存的图报告检查同一道题：

```powershell
.venv/Scripts/python.exe inspect_paths.py runs/my_links --graph results/my_graph.json --question conv-47-q9 --output results/dog_names_paths.json
```

报告先对照内容检索和自动关联，列出新增或移出输入的记录及标注来源，再对每条实际引入邻居的边单独撤除并重新读取。`one_edge_removals` 保存每次撤除后的完整输入与选择轨迹，不调用模型。如果目标记录仍然出现，可检查它是否通过另一条边或内容排序进入。如果移出了必要原文，则回查空出的预算被哪条记录占据。

这并非为了逐步删改出一条“理想图”，也不能替代正式的五条件实验。该检查只针对当前用于引入邻居的边，不证明其他边无用。可以指定 `--budget 512` 保存新报告以观察容量变化，但同样不能将读取覆盖直接等同于答案正确率。

图报告对应明确的快照：其所依赖的已有证据文件必须保持哈希不变，新增批次不会自动并入该图。部分图同样可用于检查，但报告会保留尚未开始的批次数，不能当作完整图的结论。

如果直接阅读 JSON 不够直观，可以生成一份逐步说明文档：

```powershell
.venv/Scripts/python.exe explain_case.py runs/my_links --graph results/my_graph.json --question conv-47-q71 --output results/pet_help.md
```

阅读时先看起始原文并推测缺少哪条依据，再展开新增和移出的记录，最后对照撤去一条边后的输入变化。程序会先核验数据与图快照，再生成 Markdown 和同名 JSON，不调用模型，也不修改图数据。即便输入完全没有变化，报告也会照常保留，避免只展示有效案例。本目录提供一份[宠物帮助题示例](results/case_readings_v2/conv-47-q71.md)。其余题目可按上述命令自行生成，完整的逐题数据位于资源包的 `chapter05/5-3_relation_memory/recorded_cases/full_results/case_readings_v2/`。

## 第四步：回答与逐题核对

```powershell
.venv/Scripts/python.exe run.py execute runs/my_answers --run
.venv/Scripts/python.exe run.py analyze runs/my_answers --output results/my_answers.json
.venv/Scripts/python.exe review_answers.py runs/my_answers --output results/my_answer_review.json
```

请将建图费用与回答费用分开核算。先逐题核对原文、回答和引用，再比较五组均完成的相同题目与重复轮次。服务失败与未开始的请求不计为答错，未知用量不记为零。程序提供词项 F1 作为诊断指标，但不将其称为答案正确率，也不把两次重复回答当作两道独立问题。

`my_answer_review.json` 按问题和重复轮次并排整理了五种条件。每组保留公开回答、实际输入原文、缺失的标注原文以及回答引用的可用原文。审阅时先检查是否未读到必要信息，再核对每项回答是否得到引用支持，特别留意人物、日期以及计划与已发生事件的区别。`semantic_review` 字段默认留空，供逐题核对后填写在独立审阅副本中。程序不会凭词项分数或引用编号自动判定语义正确。

`complete_response_pairs` 仅统计五组都完整返回的同题同轮对照，其中格式错误仍会保留，并在 `completed_with_invalid_format` 中单列。`unavailable_citations` 表示所引编号未出现在该条件的输入中，即使该编号存在于整份数据里，也不能算作可用引用。反过来，编号可用也不保证原文足以支持答案。当尚有未开始的请求时，入口默认拒绝生成最终报告。如需临时检查，可附加 `--allow-partial`，报告会明确保留待执行数量。

分析时重点区分四种情况：候选阶段就遗漏了关键记录，候选包含记录但模型未连对，关系补齐了某条证据却挤出了其他前提，以及证据已经齐全而模型仍出现误读。如果几组结果没有差别，也应排查是否起点本身已经足够、预算过宽，或扩展出的邻居与原内容排序重合，而不是只挑选支持改进的案例。

继续建图后，应先比较同一批问题实际选入的记录。新增连接未必会改变这些输入，此时边数增加不能当作读取改善，更不能当作回答提升。逐条核对模型给出的理由同样重要：例如两张图片描述都提到狗，并不足以确认它们指向同一只宠物。程序校验通过与关系具有事实依据属于两项不同的检查。

随后可以做一次有明确假设的调整：基于同一份已冻结的图，重新准备 `--budget 512` 的新回答目录，并事先预测哪道题会因哪条记录被移出而发生变化。请勿覆盖原批次，也不要在看过结果后修改参考答案。不同预算构成新的对照，不能用来替换原批次分数。

## 定位起点、邻居与容量

如果连标注连接组也无法读齐证据，不要急于增加模型调用，可以先运行独立诊断：

```powershell
.venv/Scripts/python.exe diagnose_access.py runs/my_links --output results/my_access.json
```

该脚本固定标注连接图，分别改变三项条件：两个起点中是否保证至少一个命中标注来源、每个起点最多取两条还是全部邻居、输入上限为 1024 还是 2048。共生成八种输入，每种均保留完整选择轨迹，且不调用 API。原配置分支会逐项核对正式选择器，以确保诊断代码没有改变原有规则。

这是一项在发现输入遗漏后开展的定位实验。图结构与强制起点均使用了评价标签，不能直接作为面向新问题的方法。它用于回答“如果某一步已经做对，剩下哪一步仍会阻碍读取”。其中的 19/19 表示在该诊断条件下标注来源已取齐，并非系统的答题得分。真实调用、原始读取条件和历史失败记录均不受影响。

## 邻居占了多少位置，挤掉了哪句前文

检索到“没有用过其他语言”后，还需要知道“其他”是相对于什么而言的。可以固定图、起点、内容排序和输入上限，仅改变每个起点的邻居名额，检查同一条原文是否仍能进入输入：

```powershell
.venv/Scripts/python.exe inspect_neighbor_budget.py runs/my_answers --question conv-47-q67 --record D1:8 --output results/my_neighbor_budget.json
```

该命令使用前文准备的完整五条件回答目录，不要求所有回答都已执行完毕。程序比较自动关联图和换边图在零、一、两个邻居名额下的共六组输入。零名额必须重现冻结的内容检索输入，两个名额必须重现原图对应的冻结输入，若不一致则立即停止。查看 `record_selection_trace`，可以判断目标记录是提前作为邻居进入，还是在内容补充阶段因超出预算被排除，随后可进一步查阅完整消息与选择轨迹。

这是针对已发现问题的输入诊断，不调用 API，也不会将旧答案套用到新输入上。已有[运行记录](https://huggingface.co/datasets/jjyaoao/how-agentic-resources/blob/b753bdced8fa886a51aded38bd24303e232b9192/resources/chapter05/5-3_relation_memory/recorded_cases/full_results/neighbor_budget_q67_v1.json)显示，当换边图的无关邻居占用空间后，D1:8 中包含 Python、C++ 的前文被移出，而 D1:10 中的“其他语言”仍然留在输入里。缺少前文会让原句难以被正确解释，具体回答表现仍需通过独立调用验证。

## 记录与代码

`dataset.py` 负责处理固定公开数据，`linking.py` 组织并校验建连过程，`retrieval.py` 实现内容排序、图干预与预算装配，`experiment.py` 负责冻结和执行两个阶段，`transport.py` 保存安全响应回执。实验目录中保留请求、实际发出的请求体、公开回答、解析状态、图边及来源，不保存请求头、密钥或模型隐藏推理内容。

`inspect_paths.py` 用于检查单题的路径与逐边撤除效果，`explain_case.py` 生成对应的说明页，`compare_graphs.py` 对比两张快照对全部问题的影响，`review_answers.py` 将问答结果与实际输入、引用和缺失来源整理在一起。以上入口均不调用 API。

若出现遗留的 `.running` 标记或没有终态结果的请求目录，请先检查原进程状态与响应回执。由于请求可能已经计费，程序拒绝自动重发。源码、数据、计划和环境在调用前均已冻结。若后续修改了代码，应新建实验目录，使旧记录保持原样。

已有案例可通过 `lesson.py` 核对实际输入与历史回答。修改参数重新组装输入后，只有请求完全一致时才会显示对应的历史回答。生成新回答时请使用新的输出目录。

### 响应为空时，先区分传输失败与输出截断

HTTP 错误、连接异常与 `finish_reason=length` 属于不同类型的问题。后者可能已经产生计费用量，却未能交付完整的 JSON，此时空内容不能视作“没有需要连接的记录”。应先查阅 `http_receipt.json`、`transport_result.json` 和筛选后的 `response.json`，不要直接把失败批次记为零条有效关系。

部分模型会将推理过程计入输出额度。调整额度前，请先按所用服务的文档核对返回状态与计费用量。修改请求配置后应使用新目录运行，并重新核查生成的关系是否有原文支持。完整返回 JSON 并不等同于建连正确。

已有结果及逐题解释见[结果概览](READING_RESULTS.md)。核查每一条连接时，都应回到其两端的原文确认关系是否成立。
