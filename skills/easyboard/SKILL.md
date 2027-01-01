---
name: easyboard
description: >
  在嘉立创 EDA 专业版用 EasyBoard 按需求设计整板、选型并核对立创库、编写规格、执行原理图和 PCB 设计闭环及分级评审。只做单阶段时转对应入口。仅查料不建工程。
---

# EasyBoard · 整板设计与选型

只做用户指定的范围。查料读[选型](references/engineering-rules.md#选型)，不建工程。单阶段直接进入[原理图](../easyboard-schematic/SKILL.md)、[布局](../easyboard-layout/SKILL.md)或[布线](../easyboard-route/SKILL.md)。[编辑器操作](../easyeda-cli/SKILL.md)与[只读审图](../easyeda-schematic-review/SKILL.md)各有独立入口。

## 规则

首次设计写入前读[共用规则](references/engineering-rules.md#六个入口共用规则)与[工程保护](references/session.md)。保留写前电气子 Agent 预审和保存回读后的独立复审。每阶段只加载相关约束，同版证据复用。模型自行选择拓扑、分区、尺寸、摆位和走线策略，以可验证的结果判断方案。

## 整板交付

- 从使用条件推导电源、接口、负载、结构和关键风险。按[规格](references/spec-format.md)落实真实引脚、额定值和装配要求。初次打样按需查[检查表](references/first-board.md)与[硬件索引](references/hardware/index.md)。
- 新画或整阶段重排原理图，先用 `easyboard ebx preview spec.json draft-01` [试排](references/ebx.md#原理图)。主模型与写前电气子 Agent 分别逐页看 `map-*.png`，主模型按[预排复核](references/ebx.md#预排复核)填写 `draft-review.json`。不合理时标记退回，执行 `precheck` 并自主复核新方案，必要时调整 `blocks` 再排。默认 A4 横向 `zones`，仅明确要求每块一页才用 `pages`。
- 默认沿用已有空板，用 `easyboard build spec.json --stage board --preview draft-01`（用实际通过的目录），明确新建工程才加 `--target new-project`，经 [EBX](references/ebx.md) 完成原理图和摆位。已有工程按[流程](references/board-workflow.md#流程)定位原板，局改不重建。按[电气核验](references/ebx.md#原理图电气核验)处理网表差异、原理图 DRC 和警告。主模型逐页看原生 PNG，核对分页与实际布局，布局与写铜后按[原生导出](references/ebx.md#原生图像与会话)后台核图，不截桌面。完成[视觉验收](references/ebx.md#分区和视觉复核)后再写铜。
- 主动继续[布线与实铜验收](../easyboard-route/SKILL.md)。报告工程位置、实际完成范围、关键余量、未连、DRC、待核及样机验证项。未通过时保留最佳可复现方案并指出具体阻塞，不能称可投板。

<!-- Modified for im-hxd/jlceda-agent-skills. See NOTICE.md for upstream credits and changes. -->
