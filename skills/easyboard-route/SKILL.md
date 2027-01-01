---
name: easyboard-route
description: 在嘉立创 EDA 专业版中按已有布局自主规划并绘制关键走线、局部修线、铺铜、处理自动布线超时及检查实际铜线，保留原理图、板框和器件位置并电气评审。
---

# PCB 增量布线

绑定[原工程](../easyboard/references/session.md)，在空闲工程后台执行。写铜后看归档中的 [PCB 原生图](../easyboard/references/ebx.md#原生图像与会话)，执行 `audit-images`，保留实铜和 DRC 核验。

执行[共用规则](../easyboard/references/engineering-rules.md#六个入口共用规则)和独立预审、复审。保留原理图、板框、摆位、叠层与既有铜。以真实端点、载流和回流为依据，模型决定网络先后、拓扑、通道与换层。只对确有要求的网络做专项约束。

- 先读[EBX 工单](../easyboard/references/ebx.md#铜层和自主布线)。从 `snapshot` 核对目标板、层序、实铜与障碍。禁区仅有 ID 时另取原生边界。查当前工程有效 DRC，将分类间距写入 `rulesMil`。仅列授权连接，明确平面、间距和保护对象。
- `easyboard route before.json job.json patch.json` 离线规划。密脚可指定 `waypoints` 引导通道。核对 `outsideJob` 和原生未连。受阻按端点与障碍换策略，顺序可调时可设 `retryBlocked: true`，禁止反复盲跑、放宽 DRC 或删失败项凑全通。不可用脚本绕过 EBX 写铜或回退整板自动布线。
- 完整工单通过并完成预审后才用 `easyboard ebx apply … --write`。整板附 `--spec spec.json --review-dir 本次构建目录`，写铜前[重核网表和原理图 DRC](../easyboard/references/ebx.md#原理图电气核验)，不得用 `--pcb-only` 绕过差异。只改已有 PCB 且未改原理图才用 `--pcb-only`。写入含重铺，禁止重铺时只规划。重开核对[原有及新增实铜](../easyboard/references/ebx.md#工单与保存后复核)、实际未连、丝印、DRC 和[关键回路](../easyboard/references/physical-review.md)。区分局部任务完成和整板可交付。

<!-- Modified for im-hxd/jlceda-agent-skills. See NOTICE.md for upstream credits and changes. -->
