---
name: easyboard-layout
description: 在嘉立创 EDA 专业版中单独做 PCB 布局、摆放器件、调整板框或重排已有 PCB，保留原理图并电气评审。
---

# PCB 布局

按[工程识别](../easyboard/references/session.md)沿用原板，后台布局后实际打开 [PCB 原生图](../easyboard/references/ebx.md#原生图像与会话)，记录观察并执行 `audit-images`。

遵循[共用规则](../easyboard/references/engineering-rules.md#六个入口共用规则)及独立评审。仅布局保留原理图、既定结构和层用途。先核对实际板、器件映射、锁定对象与[重排影响](../easyboard/references/session.md)。涉及清除已有铜、过孔或覆铜须明确授权。

- 以装配、回流、散热和出线空间评估[摆位](../easyboard/references/engineering-rules.md#pcb-布局)。无固定尺寸时可用 `board.auto` 与模型指定的布局提示。紧凑优先，检查用户要求的长宽和高度，不能仅凭面积或飞线评分确定方案。
- 局改限于授权对象。允许整阶段布局时用 `easyboard build spec.json --stage layout --target modify --decide agent`。已获清除授权的重新布局才追加 `--relayout`。
- 回读实际坐标、板框和[物理叠层](../easyboard/references/ebx.md#铜层和自主布线)，查看预览并独立核对方向、净空、关键回路与密脚出口。交付尺寸、预览、约束和待布线项，未铺铜与压合异常分开报告。到布局结束。

<!-- Modified for im-hxd/jlceda-agent-skills. See NOTICE.md for upstream credits and changes. -->
