# 实验 5-1：历史重放与选择性读取（完整会话与批量对照）

请先按[单题实验指南](TEACHING.md)完成一次读取与回答。以下内容用于进一步准备自有材料、扩大问题范围和排查失败情况，不是首次运行的前置步骤。

面对跨越数月的聊天记录，最近十几句话、全部历史和按问题检索出的片段，会给回答带来哪些差别？本实验从公开长会话基准出发，检查证据先在哪一步丢失，以及模型是否正确使用了已经取得的材料。

## 学习路线

| 步骤 | 本实验要做什么 |
|---|---|
| [准备与运行](TEACHING.md) | 在同一预算下比较近期读取与问题检索 |
| [修改与观察](TEACHING.md#3-哪一步决定了一句话能否入选) | 沿选择函数区分排序、装入与回答 |
| [结果与解释](#怎样读结果) | 区分证据覆盖、回答和请求失败 |

先按[实验指南](TEACHING.md)安装依赖并配置模型，再运行 `uv run --locked python lesson.py --run --budget 1024 --output results/my_budget`。该命令最多发起两次请求，完成后打开输出目录中的 `RESULTS.md` 对照材料与回答。首次获取分词表需要联网。

## 认识 LoCoMo 的数据

[LoCoMo](https://snap-research.github.io/locomo/) 是一项长期会话测评基准。两个虚拟角色依据设定的身份和生活事件生成跨多次会话的对话，随后由人工核查和修订，并非采集自真实用户的聊天记录。公开的 `locomo10.json` 包含十段长对话。每份样本由一段历史以及围绕这段历史的一组问题和其他任务标注组成。本实验仅使用其中的问答任务。

阅读样本时，先区分三个部分。`conversation` 是需要保存和检索的历史记录，`qa[].question` 是历史建立后需要回答的问题，`qa[].answer` 与 `qa[].evidence` 则是用于检查结果的参考答案和来源标注。`category` 标明题型，不属于回答内容。单跳问题依赖某次会话，多跳问题需要组合不同会话中的信息，但单跳并不等同于只需一条消息。

下面节选 `conv-47` 中的一条消息和一道问题，展示原始字段。其余消息和问题未全部列出，因此这段节选不能独立构成完整的回答输入。英文正文、参考答案与证据编号均保留原值。

```json
{
  "sample_id": "conv-47",
  "conversation": {
    "session_21_date_time": "9:18 pm on 26 August, 2022",
    "session_21": [
      {
        "speaker": "James",
        "dia_id": "D21:17",
        "text": "Of course, there are also light beers!"
      }
    ]
  },
  "qa": [
    {
      "question": "What kind of beer does McGee's bar serve?",
      "answer": "Stout, lager",
      "evidence": ["D21:15", "D21:17", "D23:3"],
      "category": 1
    }
  ]
}
```

`evidence` 中的编号对应历史消息的 `dia_id`。例如 `D21:17` 指向第 21 次会话中的这条补充。它没有重述酒吧名，需要结合前文理解。编号有助于检查选择器是否取得了目标消息，但选择器本身不能提前看到标注来源。此外，参考答案可能没有穷尽原文中的全部信息，核对时应同时查看答案标注和来源原文。

`prepare.py` 会将各次会话按时间顺序展开到 `data/dev.json`。其中 `histories` 保存消息列表，字段包括 `id`、`speaker`、`date`、`text`，以及来自原数据图片描述的可选字段 `caption`。`questions` 保存所选问题及原始标注。这里的 `histories`、`questions` 和题目 ID（如 `conv-47-q45`）是本实验的整理格式，不属于 LoCoMo 的原始字段。原数据另包含摘要等派生材料，本实验未将其加入历史。

整体运行流程为：保存历史 → 收到问题 → 选择消息 → 根据选中消息回答 → 对照参考答案和来源检查。模型输入包含问题与所选历史，不包含 `answer`、`evidence` 或 `category`。评分程序则读取这些标注，分别检查证据覆盖和回答内容。六道题足以逐条观察读取问题，但不能代表完整 LoCoMo 基准上的总体效果。

## 数据与对照

数据来自 [LoCoMo](https://github.com/snap-research/locomo)，固定提交为 `3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376`。沿用本章的数据划分，只使用索引为 6 和 7 的两段开发会话，分别包含 689 条和 681 条消息。每段会话从预先准备的小规模题目集中选取最先出现的多跳、时间与单跳问题各一道，共六道题。每种条件独立回答两次，不将十二次回答视作十二道独立题目。

三种读取方式共用同一回答模板、模型与问题。

- `recent`：最后 16 条消息。
- `full`：整段会话，不作截断，保留日期、说话人和消息标识。
- `retrieved`：以问题为查询，使用 BM25 选取 16 条消息，再按原时间顺序排列。

检索阶段只接收问题和消息正文，不接收参考答案或标注证据。BM25 在 `reading.py` 中基于词频、逆文档频率和长度归一化实现，参数固定为 k₁=1.5、b=0.75。英文词项按小写字母与数字切分，移除文件中明确列出的停用词，不使用嵌入服务。它是便于检查的词项检索基线，不代表所有向量检索或记忆系统。

索引保留日期、说话人、正文与图片描述，消息编号仅用于引用和回查。已有结果包含两个索引版本：首轮还将编号纳入了检索，修正版已将其排除。阅读结果时应区分版本，版本差异及运行结果见[结果概览](READING_RESULTS.md)。

这是一组原始配置比较，三组的输入 token 数不同。近期组与检索组虽然消息条数相同，也不代表 token 预算一致。等预算比较需要单独开展实验，不能用本批次替代。记忆整理模型的训练设计见[实验 5-5](../5-5_memory_writer/README.md)。

## 安装与配置

在本目录执行以下命令，推荐 Python 3.13，也支持 3.12，无需 GPU。

```powershell
uv sync --locked --python 3.13
```

若使用普通 pip，可执行：

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
```

在 macOS 或 Linux 系统中，请将 `.venv/Scripts/python.exe` 替换为 `.venv/bin/python`。两种安装方式使用同一份锁定依赖。

运行自己的模型实验前，将本目录 `.env.example` 复制为 `.env`，填写 `LLM_BASE_URL`、`LLM_MODEL_ID` 和 `LLM_API_KEY`。例如，可以在 [DeepSeek 开放平台](https://platform.deepseek.com/)注册账号并创建密钥，模型 ID 按控制台显示填写。所选服务需要支持 Chat Completions 接口与长上下文输入。请勿将 API Key 写入代码或提交到仓库。

## 先准备，再运行

本目录已提供 `data/dev.json`，含两段完整历史及六道固定问题，可以直接查看计划：

```bash
uv run --locked python run.py
```

只有需要重新从原始数据构建材料时才运行 `prepare.py`。它优先读取上一级目录中已有的原始数据，缺失时下载固定版本，并校验 SHA-256。程序仅导出两段开发历史及六道题到 `data/dev.json`，不使用观察摘要、事件答案或测试会话。图片 URL 不会被访问，仅保留数据中的图片描述，并标明其来源为 caption。若目标数据已存在，程序会停止运行以避免覆盖。

默认执行 `run.py` 只会打印运行计划和证据覆盖情况，不调用 API。确认无误后执行：

```powershell
.venv/Scripts/python.exe run.py --run --output runs/my_reading_comparison
.venv/Scripts/python.exe analyze.py runs/my_reading_comparison --output results/my_reading_comparison.json
```

整批最多发起 36 个 HTTP 请求，默认并发数为 2，单次请求超时 180 秒，无自动重试，输出上限为 4096 token。按结果返回顺序连续出现两次 API 错误时，程序停止派发后续请求，并等待已在途的请求结束，后到的成功响应不会取消停止决定。两段完整历史按 `cl100k_base` 估算的最大输入约为 35608 token，这并非服务端分词器的精确计量。程序会对超过 60000 估算 token 的输入单独记录跳过，不会将截断后的内容标为完整历史。实际模型上下文窗口还需容纳输出部分，最终是否接受及实际用量以服务响应为准。

每次运行都会新建目录，保存当时的数据、源码、依赖版本与请求计划，供后续复查。文档中将这一步简称为“冻结”。程序不覆盖旧结果，也不自动重新运行失败题目。`job.json` 保存选中的消息 ID、排名和标注证据覆盖，`wire_request.json` 保存 SDK 实际发出的请求体，`response.json` 保存公开回答和用量，`result.json` 保存结束状态及解析结果。当前入口还会在解析前保存 `http_receipt.json`，记录状态码、字节数和响应体哈希。若发生解析失败，可据此排查，程序不保存原始错误正文。请求头、密钥和模型推理内容不会进入记录，未收到的响应会标记为缺失。

运行停止后，可以先查看部分结果，再继续执行尚未开始的任务：

```powershell
.venv/Scripts/python.exe analyze.py runs/my_reading_comparison --allow-partial --output results/my_reading_partial.json
.venv/Scripts/python.exe run.py --run --resume runs/my_reading_comparison
```

恢复运行时会检查冻结文件、请求计划、模型、服务地址以及 Python 和依赖版本。已完成与已失败的请求均保持原样，程序只执行 `pending_ids` 对应的未开始任务。部分分析会将未开始、结果不确定与实际失败分开统计，未开始的任务不计为答错。早期未冻结请求计划的运行目录不支持这种恢复方式。

强制结束进程可能留下 `.running` 标记，或产生只有请求而没有结果的目录。请先确认进程确已退出，再检查 `job.json`、`wire_request.json` 和已有响应。这些请求可能已经由服务端处理，不能直接删除目录并自动重发。正常停止会自动清除标记。遗留标记需在确认没有活动进程后人工清理，结果不确定的任务仍会阻止自动恢复。

三组默认统一使用流式请求，流式传输只改变响应接收方式，不删减历史或改变题目。客户端会检查完整回答与结束标记，并记录用量。只有在服务明确不支持流式请求时，才需在 `.env` 中设置 `LLM_STREAM=0`，该配置仅对新批次生效，旧批次恢复时继续沿用冻结的请求。返回 HTTP 200 但缺失答案正文仍会记为失败。

## 怎样读结果

完成原始配置比较后，可继续开展[相同输入预算下的对照](BUDGET.md)。该对照固定三档输入上限，比较近期读取与检索读取的表现。在调用模型前，可以先检查哪些来源进入了输入。

建议先预测一道题需要哪几段原文，再对比该题的三组输入。分析器会重建所有选择结果并核对实际请求，随后可依次检查以下三项内容。

1. **标注证据覆盖**：选中的 ID 是否包含数据标注的全部来源。命中其中一条不等于补齐多跳证据。
2. **回答与引用**：模型是否承认未知，引用是否确实出现在输入里，所引原文是否支持答案。
3. **运行与代价**：超时、截断和格式问题分别计数，输入 token 与总调用开销分别记录。

运行停止后，可以直接查看同一题三组的回答与证据：

```powershell
.venv/Scripts/python.exe -X utf8 inspect_case.py runs/my_reading_comparison conv-47-q120 --repeat 2
```

耳机题对应 `conv-47-q120`，次数题对应 `conv-48-q19`，活动题对应 `conv-48-q115`。输出会分别标明每条消息是否真正进入该组输入、是否属于数据标注以及是否被回答引用。展示未进入输入的标注来源仅用于排查原因，不会将其补入模型请求。添加 `--all-selected` 参数可查看全部选中消息，全文组的输出会较长。该命令先重建冻结输入和评分，拒绝读取仍在运行中的批次，且不调用模型。

`lexical_f1` 只是经过明确分词规则计算的答案词项重合度，不代表语义正确率，也不是原论文的官方评分。正确的日期改写或同义表达可能得分偏低，词项重合度高也不能保证推断正确。六道题的规模允许逐条回看原文，不应只看平均分。

组内均值的分母是该组成功解析的回答数。若出现网络失败，组间分母可能不同。`matched_question_repeats` 单列三组均完成且解析成功的同题同次记录，`matched_lexical_f1` 仅在这个交集上计算。两者都不会把超时记为答错，且仅有两次重复，不足以估计稳定的总体差异。

证据标注本身也需要核查。本次固定样本中的 `conv-48-q115` 将“晨跑后的日常活动”标为与亲友相处，但所引消息同时区分了新增晨跑安排与晚间亲友活动。处理此类情况时，应保留原问题、答案和来源，并单列歧义，不要在修改答案后仍声称采用原始判据。其他来源也可能提供等价证据，因此未覆盖全部标注 ID 并不必然意味着缺乏回答依据。

## 数据来源

LoCoMo: Adyasha Maharana, Dong-Ho Lee, Sergey Tulyakov, Mohit Bansal, Francesco Barbieri, Yuwei Fang. *Evaluating Very Long-Term Conversational Memory of LLM Agents*, ACL 2024. [项目与论文](https://github.com/snap-research/locomo)。数据遵循原仓库的 CC BY-NC 4.0 许可协议，许可证副本见 [LOCOMO-LICENSE.txt](LOCOMO-LICENSE.txt)。本目录仅作格式转换与开发题切片，不改写原始问答。一般生成的数据与新运行记录默认忽略。资源包中的 `chapter05/5-1_history_reading/recorded_cases/` 保存了两段开发历史和全部固定题次，保留了来源、许可证与真实失败记录，不包含测试会话。

批量运行结束后请检查 `state.json`：`completed` 表示所有请求均取得完整回答，`completed_with_errors` 表示所有请求均已处理但存在部分失败，`stopped_after_service_errors` 表示因连续服务错误触发停止。后两种状态会返回非零退出码，不能作为三种读取方式的完整效果比较。响应记录会保留已报告的用量，空答案不计为回答正确或错误。
