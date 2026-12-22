# 实验 3-3：KV 复用是否保持计算结果

模型在自回归生成下一个 token 时，复用历史计算得到的 KV 缓存，与每步从头重算完整序列有什么区别？本实验在本地 CPU 上运行真实小型语言模型，向两条计算路径喂入完全相同的后续 token，逐位对比词表得分（logits）误差与实测耗时。

## 运行

如果尚未安装 `uv`，先执行 `python -m pip install uv==0.12.23`。本目录的 `.python-version` 与 `uv.lock` 已锁定 Python 和依赖版本，以下命令会自动准备独立环境。

在本实验目录执行（首次运行需下载约 269 MB 的固定版本模型权重，不需要 API 密钥或 GPU）：

```bash
uv run --locked python assets.py prepare --model smollm2-135m
uv run --locked python experiment.py run --model smollm2-135m --split development
```

运行完成后，打开终端提示的 `experience.html`。先核查每一个解码位置是否全部通过数值容差检验，再对比两条路径的耗时差异。需要明确，KV 缓存复用的是同一前缀的中间计算，并不会让模型多获取任何额外信息。

## 改变一个条件

打开 `cases.json`，在 `development` 配置下适当调大 `prefix_tokens` 并重新运行。每次对照都会向两条路径输入相同的后续 token 序列，避免把不同采样分支的差异混入缓存对比。分析提速效果时，应将建立缓存的首次预填充耗时与单步解码耗时分开统计。

在小模型、短前缀与普通 CPU 调度环境下，单次计时容易出现波动，单次变快不足以代表稳定收益。关于数值容差定义、缓存张量形状、完整重算逻辑及多条件正式测量，请参阅[原理与核验](原理与核验.md)。

## 读代码

打开 [experiment.py](experiment.py)，先看 `forward` 中两条路径各自送入了哪些输入张量，再看 `compare` 如何逐项比对整组词表得分，最后看 `run` 如何锁定序列与位置编号并记录每步耗时。

## 对照正文中的测量

正文表 3-1 采用 128 与 512 两种前缀长度，各重复测量 3 次，每次预填充后再执行 8 步固定 token 解码。完整的[逐步测量与汇总](https://huggingface.co/datasets/jjyaoao/how-agentic-resources/blob/b753bdced8fa886a51aded38bd24303e232b9192/resources/chapter03/3-3_kv_reuse/recorded_cases/textbook-measurements.json)保留了每个位置数、词表得分误差与实测耗时，可供直接核对。

默认入门运行使用 24 个 token 前缀并重复 1 次，便于快速看清两条路径的差异。如需测试更长前缀，可修改 `cases.json` 中的前缀长度以及 `protocol.json` 中对应条件的重复次数（每组仍须保持相同后续 token）。不同硬件的绝对耗时各不相同，建议先核验数值等价性，再对比本机多次重复测量的趋势。
