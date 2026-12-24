# 笔记形成与更新：示例观察

先按[六条消息指南](TOPIC.md)观察应用需求如何转化为笔记，再检查新消息是否改变了旧笔记的说明。

## 从消息到笔记

示例采用 James 关于宠物应用的六条消息。最后一条补充了“宠物偏好与需要”，模型将该信息加入了五条旧笔记的说明与标签。与此同时，旧笔记的索引文本和向量行并未同步改变，这表明说明内容更新与检索索引更新是两个需要分别核查的环节。

可以使用 `observe_topic.py` 阅读[随附示例](https://huggingface.co/datasets/jjyaoao/how-agentic-resources/tree/b753bdced8fa886a51aded38bd24303e232b9192/resources/chapter05/extensions/amem/recorded_cases/official_pet_topic_literal_20261009_v1)。该记录保存了实际请求、响应、笔记与回答，具体查看步骤见实验指南。

## 检查更新带来了什么

固定五条旧笔记的原文、顺序、连接、向量和查询，仅比较更新前后的说明与标签。两组读取视图中均不放入最后一条新消息：旧说明不包含个性化方案，更新后的说明则保留了宠物偏好与需要。两次回答的输入与输出见[示例结果](https://huggingface.co/datasets/jjyaoao/how-agentic-resources/blob/b753bdced8fa886a51aded38bd24303e232b9192/resources/chapter05/extensions/amem/recorded_cases/metadata_transfer_20261009_v1/outcomes.json)。

这一对照有助于检验新信息是否确实写入了旧笔记。它属于局部诊断，不能代表完整系统的平均收益。两组实际答案与解释边界见[笔记更新对照](TOPIC.md#6-更新旧笔记到底保留了什么)。

自行运行时，请先确认所用服务支持指南规定的输出协议，再核查笔记与引用，最后评估更新是否有益。代码运行通过、笔记发生变更与回答质量改善属于三个层面，需要分别观察。
