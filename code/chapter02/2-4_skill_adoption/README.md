# 实验 2-4：用 Skill 检查步行行程

本实验将同一个路线规划任务运行两次，唯一变量是是否提供步行检查 Skill，用于对照两份最终行程是否核对了 3 公里步行上限、保留了指定地点，并在超限时重新查询调整后的路线。

## 准备与运行

先按[地图服务配置](../travel_assistant/地图服务配置.md)填写模型服务与高德 Web 服务 Key，随后在本实验目录运行：

```bash
uv run --locked --project ../travel_assistant --extra mcp python run_experiment.py
```

运行完成后，打开终端提示的 `experience.html` 对比两组保存的行程，并展开查看各轮模型交互与工具依据。查询失败时程序会保留失败状态，不补入预设路线。

## 观察与修改

核查时先看两份最终行程文件，再展开工具调用记录定位 `load_skill` 与路线查询。需要区分“加载”与“采用”：`load_skill` 返回成功只证明模型读到了指南正文，是否真正遵循其中的核对步骤，必须结合实际查询记录与保存的路线来判断。两组结果未必存在差异，也并不必然保证提供 Skill 的一组表现更好。

你也可以修改 `plugins/skills/travel-plan/SKILL.md` 中的某一条检查规则，重新运行并观察产物变化。两组运行使用各自独立的输出目录，地图服务的返回数据可能随时间略有波动。

## 读代码

先阅读 `route_experiment.py`，确认两组如何共用同一套地图工具、任务与主循环，仅切换 Skill 开关。再打开 `plugins/skill.py`，查看其如何初始仅向系统消息提供用途摘要、待调用 `load_skill` 后再返回完整正文。最后顺着 `harness.py` 回到模型输入，追踪指导文本如何参与后续决策。

## 先看实际运行

如需先浏览已有对照案例，按[本章材料准备](../MATERIALS.md)解压资源包后，在本地打开 `resources/chapter02/2-4_skill_adoption/recorded_cases/experience.html`。两组均为真实模型运行记录，比较时请先确认两边查询的地点与路线是否一致，避免把不同地点定位造成的距离差异直接归因于 Skill 加载。
