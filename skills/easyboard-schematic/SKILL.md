---
name: easyboard-schematic
description: 在嘉立创 EDA 专业版中单独设计、绘制或修改原理图，选型并电气评审。用户只要求原理图或只改电路时使用。
---

# 原理图

按[共用规则](../easyboard/references/engineering-rules.md#六个入口共用规则)进行独立预审和复审。只改指定电路，保留未涉及图页、位号和对象 ID。已有工程先核身份，局改用[受控原生操作](../easyeda-cli/SKILL.md)，不重排或同步 PCB。

- 根据电路决定分区、阅读顺序、连接方式和适合的表达。按[原理图约束](../easyboard/references/engineering-rules.md#原理图)核实际符号与逐脚网表。默认 A4 横向 `zones`、普通标题，优先一页。仅用户明确要求每块独立成页时使用 `pages`。用户指定页数上限用 `schematic.maxPages`。
- 新画或整页重排前用 `easyboard ebx preview spec.json draft-01` [试排](../easyboard/references/ebx.md#原理图)。主模型与写前电气子 Agent 分别逐页看 `map-*.png`，主模型按[预排复核](../easyboard/references/ebx.md#预排复核)填写 `draft-review.json`。碎页、通道错行或阅读跳跃时退回，运行 `precheck` 后自主看新图，必要时调整 `blocks` 再排。不要改动电路来凑页数。
- 按[工程识别](../easyboard/references/session.md)复用原板，空图用 `easyboard build spec.json --stage schematic --preview draft-01`（用实际通过的目录）。明确新建工程才加 `--target new-project`。后台[原生导图](../easyboard/references/ebx.md#原生图像与会话)，禁止截桌面。允许整阶段重建才用 `--target modify`。排版失败先定位阻塞引脚或超宽分区，在 EBX 内修改方案。
- 保存后执行 `easyboard ebx text PROJECT.eprj3 text.json`。**当前主模型逐页打开最终 PNG**，放大查密脚、标签、接点及文字，复核留白与分页理由。按[视觉复核](../easyboard/references/ebx.md#分区和视觉复核)记录并验收。无图像能力明确待核。局改也要看受影响图页，按[电气核验](../easyboard/references/ebx.md#原理图电气核验)重取网表和 DRC。交付图页、电气结论和待同步变化。

<!-- Modified for im-hxd/jlceda-agent-skills. See NOTICE.md for upstream credits and changes. -->
