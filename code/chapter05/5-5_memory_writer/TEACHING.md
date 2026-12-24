# 训练并接入记忆整理模型

本实验调整的是 Feya 整理用户输入的方式。聊天模型、候选确认、原文回查和版本保存仍沿用原有实现。完成后，你可以输入同一句新要求，对照训练前后留下的记忆，再通过后续问题检验效果。

## 1. 看清输入与目标

按[环境准备](ENVIRONMENT.md)安装依赖并下载底模，然后执行：

```bash
python run.py prepare
python run.py check-data
```

`check-data` 会读取刚生成的数据，显示各集合的对话数、轮次数与新增事实数量，同时检查领域是否跨集合重复，以及目标候选是否保留了来源和既有偏好。该命令不调用模型，便于在比较模型前先排除材料问题。

打开 `data/train.jsonl` 中的一段对话，重点关注三个字段：已有安排 `initial`、新消息 `text` 和目标候选 `target`。只修改工作日的读书时长时，周末安排、阅读时段和书籍类型仍然有效。尚未决定的新想法应另存为 `pending`，不能覆盖正式安排。

`newfacts_train.jsonl` 补充了首次出现的资料与多属性整理的样本。如果只训练“修改旧记忆”，模型可能擅长修订却漏掉新用户第一次提供的信息。两类输入都需要检查。

以上材料均由教材构造。对话划分、样本相关性和允许的正确解释见[数据说明](DATA.md)。候选的 `quote` 必须来自当前原话，但摘录正确并不自动代表概括准确。

## 2. 找到值得训练的缺口

先运行未经微调的小模型，再检查少量示例提示是否已经够用：

```bash
python run.py baseline --backend local --model models/base --output runs/base-dev
python run.py baseline --backend local --model models/base --fewshot --output runs/fewshot-dev
python run.py baseline --backend rule --output runs/rule-dev
```

四个提示示例固定取自训练材料，不得从开发集或测试集答案中挑选。规则组仅作为保守的文字保存参考，主要的训练结论仍来自同一底模的对照。

如需比较当前 API 整理器，可在本机配置凭据后运行：

```bash
python run.py baseline --backend api --output runs/api-dev
```

每条消息最多调用一次，不自动重试，也不切换至其他服务。先查看 `summary.json` 中哪些环节未通过，再将 `predictions.jsonl` 中的输入、输出与已有记忆并排核对。不要仅凭总分就决定开始训练，因为候选格式错误、漏掉旧条件、误写第三方资料分别对应不同的改进方向。

## 3. 用正确候选进行微调

```bash
python run.py train --model models/base --output runs/writer
```

阅读 `train.py` 时，建议重点理解三个环节：使用聊天模板拼接输入与目标、将输入部分的标签设为 `-100` 以仅计算输出损失，以及为冻结的底模加入 LoRA 参数。训练的目的不是把个人资料写入模型权重，而是让模型学会整理资料的方法。

训练默认最多运行 180 个优化步，每 60 步在开发集上实际生成候选。达到预设通过条件或连续两次检查未见改善时自动停止。`best/` 保存按开发集选出的适配器，`training.jsonl` 记录损失与耗时。请勿依据测试成绩回头挑选检查点。

训练较快结束并不一定意味着失败。应核查模型见过多少不同样本、开发集还残留哪些错误，以及效果能否迁移至未见过的表达。如果模型已经满足要求，就没有必要为了拉长训练时间而继续更新。

## 4. 检查单步、连续使用与新表达

```bash
python run.py evaluate --backend local --model models/base --adapter runs/writer/best --split test --output runs/trained-test
python run.py evaluate --backend local --model models/base --adapter runs/writer/best --split test --rollout --output runs/trained-rollout
python run.py transfer --model models/base --adapter runs/writer/best --newfacts test --output runs/newfacts-test
```

第一项检查使用正确的前序记忆，第二项使用模型自身的前序输出。连续五轮全部通过，才计为一段完整对话通过。新资料检查采用另外的字段与表达。去掉 `--adapter` 参数即可在相同输入上测试未微调底模。

还可以运行不带 `--newfacts` 参数的 `transfer`，观察 12 条自由表达。由于参考开发阶段已经查看过这组材料，它属于回归检查，不再作为第二轮训练的盲测。

评分脚本只覆盖明确定义的事实与条件。查看失败案例时，应核实是否存在合理的同义表达。若需要修订评价规则，应对所有模型应用同一套规则并保留原始输出。如果模型只在训练模板上有所进步，应限定其适用范围或补充数据，而不能宣称通用记忆能力已经提高。

## 5. 在 Feya 中体验

使用自行训练的模型时，适配器路径为 `runs/writer/best`。如果已按[环境准备](ENVIRONMENT.md#先体验已训练模型)下载发布的适配器，请将下方命令中的适配器路径替换为 `models/writer`。两种路径加载的是同一个底模。

在 GPU 所在机器上设置自定的本机服务口令，然后启动整理服务：

```bash
export FEYA_WRITER_TOKEN='<你的本机服务口令>'
python run.py serve --model models/base --adapter runs/writer/best
```

打开另一个终端进入 `feya` 目录，沿用其自身的 Python 环境。在 Linux 下执行：

```bash
export FEYA_WRITER_TOKEN='<与整理服务相同的口令>'
export FEYA_WRITER_URL='http://127.0.0.1:18791/v1'
python app.py --open-browser
```

在 Windows PowerShell 中，先设置 `$env:FEYA_WRITER_TOKEN='…'` 与 `$env:FEYA_WRITER_URL='http://127.0.0.1:18791/v1'`，再启动 Feya。若 GPU 位于远程主机，请先按环境指南建立 SSH 隧道。

进入**观察室**，展开“训练前后，Feya 会怎样整理同一句话？”。先使用已有读书安排修改工作日的要求，检查两列保存后的记忆。随后改写消息，测试“还没决定”这类表达，或选择自己的当前记忆。所有结果均来自实时模型调用。

接着展开“再看看下一次回答”，输入“周末读多久，什么时候读？”。两组将使用相同的聊天 API，且仅读取各自保存后的记忆，不会将当前原话重新作为答案提示。比较过程运行在隔离副本中，不会改动你自己的记忆抽屉。

确认适用后，在**设置 → 记忆整理器**中选择“本地 · 训练后”，回到正常对话。首次体验建议保持自动保存关闭，逐条确认候选，再切换会话提问检验。普通聊天中的本地整理若发生失败，页面会直接提示，不会静默调用 API 补做。

## 6. 迁移到自己的助手

建议从一个具体需求入手，例如项目交付要求、阅读安排或用户对回复形式的偏好。准备涵盖首次提出、局部修改、正式确认和无须保存的几段完整对话，并明确哪些旧条件必须保留。沿着 `Engine.extract → Store.propose → Store.decide` 检查候选如何真正进入助手。

评估对比时，应同时记录遗漏、错误覆盖、来源与范围，以及输入 token、外部调用和本地资源开销。减少 API 调用并不等于零成本。涉及日期生效、撤销和历史查询的安排仍应走实验 5-2 的时间事件接口，不能由普通候选绕过确认。
