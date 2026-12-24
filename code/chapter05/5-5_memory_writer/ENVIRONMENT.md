# 环境准备

训练与本地整理服务使用独立环境，Feya 的网页服务继续使用其原有依赖。如果本机已经能够运行 Feya，无需重新安装它的环境。

`requirements.txt` 固定了直接依赖，并自动读取 `constraints.txt` 中的间接依赖版本。以下 PyTorch 安装步骤同样沿用该约束，对应环境为 Linux x86_64、Python 3.12 与 CUDA 12.8。

## 训练环境

使用教程配套 AutoDL 镜像时，在教程根目录执行以下命令即可准备独立环境和模型：

```bash
how-agentic install-gpu writer
how-agentic models writer
how-agentic check-gpu writer
how-agentic run-gpu writer -- python train.py --help
```

底模位于 `/root/autodl-tmp/how-agentic-user/models/qwen3-4b`，已训练的适配器位于同级的 `writer` 目录。后续请在实验命令中使用这两个路径，并将新训练结果另存到数据盘。完整镜像入口见 [AutoDL 开始使用](../../../deployment/autodl/开始使用.md)。下面说明自行安装环境的方法。

参考运行环境为 Linux、Python 3.12 和单卡 NVIDIA H20 96GB。补充数据后的训练过程观察到约 41GiB 显存占用，无需多卡。该数值并非所有设备的最低配置保证，实际运行时仍须预留显存余量。显存较小的显卡可减小 `--batch-size` 并相应增大 `--accumulation`，随后复查峰值显存。在 Windows 系统上，建议通过 WSL2 使用该 GPU 环境。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -c constraints.txt torch==2.8.0 --index-url https://download.pytorch.org/whl/cu128
python -m pip install -r requirements.txt
python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

PyTorch 对应的 CUDA 版本须与显卡驱动兼容。如果在 AutoDL 上已有可用环境，请先核对版本，不要覆盖正在运行其他任务的环境。本实验的训练与推理均不需要 Docker。

```bash
python run.py download --source modelscope --output models/base
python run.py prepare
python run.py check-data
```

下载脚本固定官方模型版本 `cdbee75f17c01a7cc42f958dc650907174af0554`。上述命令使用文件校验值一致的 ModelScope 官方镜像，也可以将 `--source modelscope` 改为 `--source huggingface`。底模权重约 8.1GB，另需为适配器、依赖和输出目录预留磁盘空间。模型权重与运行目录不纳入源码仓库。实验数据由本地脚本构造，无需下载私人对话或填写 API 密钥。

## 先体验已训练模型

准备好底模后，可以直接下载本实验选出的 [Feya 记忆整理适配器](https://huggingface.co/jjyaoao/how-agentic-feya-memory-writer)：

```bash
python run.py download --trained --source modelscope --output models/writer
```

上述命令通过 [ModelScope 国内镜像](https://modelscope.cn/models/jjyaoao/how-agentic-feya-memory-writer)直连下载，无需登录或额外安装下载库。如果使用 Hugging Face，可将 `--source modelscope` 改为 `--source huggingface`。两处来源的文件 SHA-256 校验值相同，加载路径也一致。

适配器与分词器合计约 148 MB，必须与前文下载的底模配合加载，不能单独运行。下载器会按照 `trained_model.json` 中的固定提交和 SHA-256 校验文件。若网络中断，重新执行同一命令即可续传。底模与适配器应存放在不同目录中。

下载完成后，按[实验指南](TEACHING.md#5-在-feya-中体验)连接 Feya，并将服务命令中的 `--adapter runs/writer/best` 替换为 `--adapter models/writer`。此方式仍需设置本机服务口令，普通聊天与后续回答沿用 Feya 的聊天 API。若自行训练，则继续使用 `runs/writer/best`，两者接入同一套整理接口。

## API 对照

只有在运行 API 对照和 Feya 后续回答时才需要模型凭据。可以设置 `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY`，或向 `evaluate.py` 传入教材目录之外的 `--env-file`。该文件支持以上三项 `KEY=VALUE` 配置，内容不会被复制到结果目录中。API 对照默认采用关闭深度思考的 DeepSeek 兼容请求。

## 连接 Feya

本地整理服务与 Feya 共用同一个 `FEYA_WRITER_TOKEN`。这是你自行设定的本机访问口令，而非模型服务商的 API 密钥。服务默认仅监听 `127.0.0.1`。

当 GPU 位于 AutoDL 时，请在本机终端建立 SSH 隧道，并保持该终端处于运行状态：

```bash
ssh -N -L 18791:127.0.0.1:18791 -p <SSH端口> root@<服务器地址>
```

随后在本机运行 Feya，并将 `FEYA_WRITER_URL` 设置为 `http://127.0.0.1:18791/v1`。切勿将推理服务直接暴露到公网。完整启动命令与页面操作步骤见[实验指南](TEACHING.md)。
