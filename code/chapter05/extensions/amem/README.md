# 关联笔记：从六条消息观察记忆更新

本练习对应第 5.2.2 节和第 5.3.3 节。James 逐步介绍一个宠物应用：先将六条消息整理成笔记，观察新消息如何连接并补充已有笔记，再检查这些变化能否为后续回答提供依据。

从[实验指南](TOPIC.md)开始，依次完成两项任务：

1. 连续保存六条消息，比较笔记正文、标签与连接，再回答一个相关问题。
2. 固定查询与原文，只比较旧笔记更新前后的说明，检查新信息是否被保留下来。

## 安装与准备

使用 Python 3.12 或 3.13，在本目录安装独立环境：

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install --require-hashes -r requirements.txt
.venv/Scripts/python.exe prepare_assets.py --download
.venv/Scripts/python.exe prepare_assets.py
```

在 macOS 或 Linux 系统中请使用 `.venv/bin/python`，也可使用 `uv sync --locked --python 3.13` 安装。首次准备会下载固定版本的上游代码和 CPU 嵌入模型，文件经校验通过后才会使用，全过程无需 GPU。

将 `.env.example` 复制为 `.env`，填入你的服务地址、模型与密钥。输出协议及服务参数请按实验指南配置。默认预览模式不发出模型请求，只有带 `--run` 的步骤才会实际调用。

## 开始观察

按[六条消息指南](TOPIC.md)逐步完成写入、查询与检查。如果希望先熟悉输出结构，可以直接查看指南中的已完成示例，读取已有记录不会重新调用模型。

接着按[笔记更新对照](TOPIC.md#6-更新旧笔记到底保留了什么)操作，在保持原文和查询不变的前提下，仅比较笔记说明的变化。示例的主要观察结论与适用范围见[结果说明](RESULTS.md)。

自行运行的记录请保存在新建的 `work/my-…` 或 `work/my_…` 目录中，不要覆盖随附示例。若检查失败，先阅读报错反馈并保留失败结果，再为修改后的尝试新建运行目录。

## 代码与来源

`nonthinking_adapter.py` 是指南中的模型调用入口，`prepare_topic.py` 负责组织六条消息，`observe_topic.py` 展示笔记与回答，`metadata_transfer.py` 实现旧笔记更新前后的对照。其余模块负责保存、校验与接口适配，可在需要调整对应机制时进一步阅读。

本练习采用 [A-MEM 论文实验仓库](https://github.com/WujiangXu/A-mem)固定提交 `0c8039f28fdcc08189a23c07a3437d9d2482f9c2` 中的原版 `memory_layer.py`。来源、文件校验值与许可证见 `assets.lock.json` 以及下载后的 `upstream/` 目录。接口类型转换和非思考模式均在指南中明确说明，不将经过适配的运行称作未经修改的论文复现。

六条消息仅用于理解写入、连接与更新机制，不构成完整基准，也不能据此对记忆系统进行排名。
