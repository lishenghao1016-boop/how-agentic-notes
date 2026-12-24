# 六条消息怎样变成一份可读取的记忆

James 提议开发一款宠物应用，随后补充了遛狗与照料功能，最后说明用户可以填写宠物的偏好和需要。本练习选取原始对话 `conv-47` 中连续的 D1:11 到 D1:16 六条消息，观察这三层信息如何进入笔记，并最终回答“这个应用打算怎样体现独特性”。

六条消息保留双方的提问与回应，原文和日期均不改写。这是一段完整的话题片段，既不是整段会话，也不是随机抽样，因此不能据此报告论文准确率。问题取自数据集原题 q69，其依据 D1:16 位于所选材料中。参考答案仅供最终核对，不会进入写入或回答请求。

## 1. 安装后先看计划

按 [README](README.md#安装与准备) 选择 uv 或 pip 安装依赖、下载并校验资产，再按本目录 `.env.example` 填写自己的模型配置。本实验使用真实 CPU 嵌入模型，无需 GPU，请勿跳过模型资产准备。

在本目录执行以下命令，其中 `--model` 须与 `.env` 中的 `LLM_MODEL_ID` 保持一致：

```powershell
.venv/Scripts/python.exe -X utf8 nonthinking_adapter.py prepare work/my_topic --model 你的模型ID
.venv/Scripts/python.exe -X utf8 nonthinking_adapter.py execute work/my_topic
```

在 Linux 或 macOS 系统中请使用 `.venv/bin/python`。上述两条命令不调用聊天模型。打开 `lesson_plan.json`、`memory/records.json` 和 `qa/questions.json`，先预测最后一条消息会补充哪份笔记。

这一路径显式采用 `json_object` 输出模式，再在本地按原 JSON Schema 校验笔记。合法 JSON 并不等于字段合格，一旦校验失败即停止提交。输出协议写入 `output_protocol.json` 并与建库和问答计划绑定，不能在同一批次中途更换输出方式。原有 `prepare_topic.py` 与 `session_adapter.py` 的服务端 Schema 协议继续保留，旧批次不迁移也不覆盖。支持 JSON 模式的服务均可使用此入口，DeepSeek 官方 Chat Completions 的配置见 [JSON 输出文档](https://api-docs.deepseek.com/zh-cn/guides/json_mode/)。

此处还显式发送 `thinking={"type":"disabled"}`，并记录在独立的 `inference_protocol.json` 中。此前实测曾在推理阶段耗尽输出额度，导致最终 JSON 被截断。关闭推理属于另一组实验条件，不能将旧失败覆盖为成功。该字段的适用说明见 [DeepSeek 推理模式文档](https://api-docs.deepseek.com/guides/thinking_mode/)。如果所用服务仅支持 JSON 模式，可使用 `json_output_adapter.py` 的同名步骤，它不会发送该推理开关。

正常流程共包含 14 次调用：六条消息各执行一次笔记分析与一次演化判断，最后一题各执行一次查询生成与回答。建库阶段遇到失败会立即停止。只有明确的传输错误才允许检查后手动续跑一次，全部阶段的总上限为 26 次尝试。需要区分，额度上限不等于已消耗次数。

本入口从一开始即声明一种接口适配：仅将连接数组中规范的十进制字符串转换为实际邻居的整数编号，然后再次执行 Schema 校验。例如 `"1"` 可以转换，而 `"01"`、越界编号及其他格式缺陷仍会判为失败。原始响应保持不变，转换记录另行保存，未发生转换时也会记录为空列表。这种转换仅处理编号的表示形式，超出范围的错误仍由检查程序拒绝。它不会替模型选择邻居或改写笔记，也不等同于未经适配的原论文协议。

## 2. 逐条写入

```powershell
.venv/Scripts/python.exe -X utf8 nonthinking_adapter.py execute work/my_topic --run
```

先查看终端输出的 `written`、`failed_record` 与 `construction_complete`。只有全部六条都完成提交，才能进入下一步。若出现失败，请先查看并保留该条的 `trials/*/result.json` 与 `stages/*/*/transport_result.json`。如需修改材料或输出额度，应另建实验目录，以便区分配置影响。

分别在 `memory/notes/0003/` 查看 D1:14 的处理过程，在 `0005/` 查看 D1:16 的处理过程。

- `trials/00/before.json` 与 `after.json`：对照同一笔记 ID 的 `context`、`keywords`、`tags` 和 `links`，区分新增笔记与修改旧笔记。
- `stages/evolution/00/response.json`：查看模型提出了什么更新，再与 `after.json` 核对，不能把提议直接当作已执行结果。
- `after.json` 的 `retrieval_corpus`：旧笔记的说明发生变化后，用于检索的文本是否同步更新？原版实现按演化计数重建索引，两者未必同步。
- `commit.json` 与 `checkpoint/`：只有依次完成生成、演化和持久化保存，才算写入成功。

如果某条记录发生过恢复，请查看其对应的最新 `trials/` 编号，并对比两次请求和重放事件。没有发生演化同样属于有效观察，此时应检查新笔记是否保留了补充信息，以及回答是否通过新笔记取得了它。

## 3. 回答一题，再反查依据

```powershell
.venv/Scripts/python.exe -X utf8 nonthinking_adapter.py bind work/my_topic
.venv/Scripts/python.exe -X utf8 nonthinking_adapter.py answer work/my_topic --run
.venv/Scripts/python.exe -X utf8 observe_topic.py work/my_topic --output results/my_topic_review.json
```

绑定检查要求全部六条原文均存在于最终检查点中，并逐条核对内容、时间和提交顺序，缺少任何一条都不能跳过。问答阶段的查询生成与回答各自仅允许一次请求，失败记录会保留，不重复采样直至成功。

打开 `results/my_topic_review.json`，依次核查实际查询、来源出现次数、回答与参考依据，完整读取文本保存在 `qa/answers/conv-47-q69-r1/retrieval.json`。检查系统是否检索到了“宠物偏好与需要”，以及回答是否把开发计划误写成已经上线的功能。即使回答正确，也要分辨依据来自新笔记本身，还是来自旧笔记的更新。当前实现会一并读取多份记忆，当两者同时出现时，不能断言答案仅来源于其中之一。

单题运行通过说明这段材料的写入、保存、读取和回答链路已经接通，但不能证明演化机制优于不演化。要研究后一个问题，必须固定消息、查询和预算，与不更新旧笔记的条件进行对照，并保留实际读取文本。同时对比笔记正文与保存的索引文本，可以区分内容变化与索引更新。

## 4. 解释自己的观察

选取一次具体的笔记变化，说明新消息增加了什么内容、旧笔记被如何改写，以及查询时实际读到了哪些信息，再检查回答是否采纳了这些依据。笔记被更新、材料被取回与回答正确是三个独立的观察维度。

统计费用时应分别核算写入阶段与回答阶段的实际调用，缺失用量需单独说明。六条消息上的观察结果用于理解工作机制，不能直接外推至长周期交互。

## 5. 先读一份已经完成的记录

先按[本章材料准备](../../MATERIALS.md)解压统一资源包，再在本目录执行以下命令。该命令仅读取已有的真实记录，不调用模型 API：

```powershell
.venv/Scripts/python.exe -X utf8 observe_topic.py ../../../../resources/chapter05/extensions/amem/recorded_cases/official_pet_topic_literal_20261009_v1 --output results/my_record_review.json
```

在这份记录中，D1:16 将“宠物偏好与需要”补充进了五条旧笔记的说明与标签，但它们的索引文本和向量行均未变化，演化计数为 5。最终读取结果既包含 D1:16 原文，也包含更新后的旧笔记，模型回答了个性化功能。由此可以确认这段材料的处理链路可用，但不能据此证明更新旧笔记提升了问答质量。查看 `retrieved_source_occurrences` 还会发现有三条来源重复出现，值得在更大规模材料上进一步考察读取开销。

这份记录额外处理了一个明确的接口表示问题：原始完整响应将邻居编号写成了 `memory index:3`。原检查程序拒绝该格式并保存了失败记录。独立的 `literal_index_adapter.py` 仅接受这种确切格式或规范十进制字符串，并校验编号属于输入邻居。它会拒绝 `memory index:03`、空格变体、未知编号及其他字段错误，既不修改原始响应，也不请求模型重新作答。

遇到同类情况时，先核查原始响应，再在新目录中声明适配并执行回放：

```powershell
.venv/Scripts/python.exe -X utf8 literal_index_adapter.py prepare work/my_topic_literal --source work/my_topic
.venv/Scripts/python.exe -X utf8 literal_index_adapter.py execute work/my_topic_literal
.venv/Scripts/python.exe -X utf8 literal_index_adapter.py execute work/my_topic_literal --run
.venv/Scripts/python.exe -X utf8 literal_index_adapter.py bind work/my_topic_literal
.venv/Scripts/python.exe -X utf8 literal_index_adapter.py answer work/my_topic_literal --run
.venv/Scripts/python.exe -X utf8 observe_topic.py work/my_topic_literal --output results/my_literal_review.json
```

准备与预览步骤不调用 API。实际执行会在核对每份请求后复用原响应。若原批次只有部分阶段返回结果，后续未完成阶段仍会发起新请求。本次示例中已有十二份完整响应，回放新增请求为零，问答阶段新增两次请求，切勿把复制后的调用回执重复计为十二次新调用。

## 6. 更新旧笔记到底保留了什么

由于完整读取包含最后一条原文，单凭回答正确无法判断旧笔记更新是否发挥了作用。下面暂时从两组读取视图中同时移除 D1:16，仅保留相同的五条旧记录：一组采用 D1:16 到来前的说明与标签，另一组采用真实更新后的说明与标签。原文、笔记顺序、连接、索引文本、向量和查询均保持一致。

这是一项诊断性干预，目的是检验信息是否真正转移到了旧笔记中。它既不模拟自然归档，也不等同于重新运行一个全程不演化的系统。D1:16 原文及更新回执仍完整保存在实验档案中。

| 五条旧笔记的状态 | 实际回答 | 输入 token |
| --- | --- | ---: |
| 更新前 | 上下文没有说明怎样使应用独特 | 2236 |
| 吸收 D1:16 后 | personalization（个性化） | 2525 |

两次请求均完整返回，合计报告 4790 token，期间未重新生成查询或重建向量。旧说明中不包含独特性方案，模型如实保留未知。更新后的说明包含宠物偏好与需要，模型据此给出了“个性化”。需要指出，后一份答案未展开这两个具体字段，不能描述为完整复述了参考答案。五条旧笔记的检索顺序均为 `2, 3, 1, 4, 0`，差异仅发生在返回笔记的字段内容上。

更新后的输入长度也有所增加。这一小规模对照仅展示指定信息如何进入后续回答，不用于比较一般正确率，也不能证明更新机制在所有任务上都值得采用。进一步研究时，可以考察补充内容是否具备原文依据、保留了哪些限定条件，以及是否需要控制摘要长度与重复读取。

在本目录中准备自己的对照实验，再执行预览与运行：

```powershell
.venv/Scripts/python.exe -X utf8 metadata_transfer.py prepare work/my_transfer
.venv/Scripts/python.exe -X utf8 metadata_transfer.py execute work/my_transfer
.venv/Scripts/python.exe -X utf8 metadata_transfer.py execute work/my_transfer --run
```

前两步使用统一资源包中的真实检查点与本地 CPU 嵌入模型，不调用聊天 API。第三步最多发起两次回答请求，使用本目录 `.env` 中的官方 DeepSeek 配置，失败及格式错误均不重新采样。运行后可查看各组的 `state.json`、`retrieval.json`、`prepared_request.json` 和 `outcome.json`，两组请求中均不包含参考答案。已保存的实测数据见[诊断记录](https://huggingface.co/datasets/jjyaoao/how-agentic-resources/blob/b753bdced8fa886a51aded38bd24303e232b9192/resources/chapter05/extensions/amem/recorded_cases/metadata_transfer_20261009_v1/outcomes.json)，无需重新调用即可查阅。
