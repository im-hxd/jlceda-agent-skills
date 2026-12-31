---
name: easyboard-layout
description: 在嘉立创 EDA 专业版中单独做 PCB 布局、摆放器件、调整板框或重排已有 PCB，保留原理图并电气评审。
---

# PCB 布局

先读[六个入口共用规则](../easyboard/references/engineering-rules.md#六个入口共用规则)，只执行本次任务涉及的阶段。

**[EBX 增强流程](../easyboard/references/ebx.md)**　布置前按用户要求记录自顶向下层用途与参考面，为电源分区、过孔和跨层回流留空间。回读层数及物理顺序。只做布局时不调用布线或写铜，未铺铜的层标为待实现。

从同版原理图和 PCB 取得板名、器件与网络，有同版 `spec.json` 时一并核对。按 [布局规则](../easyboard/references/layout-rules.md) 确定机械边界、插拔空间、关键回路和分区，按结构定位、关键回路、其余器件的顺序离线试排，默认采用[紧凑布局](../easyboard/references/ebx.md#紧凑摆位)，无固定尺寸时用 `board.auto: true`。固定板框内优化回路和通道，保留指定外形与坐标。确需整阶段重排时，向用户说明将清除旧板框、布线、过孔、覆铜以及其中的手工内容，取得授权后才追加 `--relayout`。

实际布局遵守[工程约束](../easyboard/references/engineering-rules.md)的“PCB 布局”“CLI 与验收”。按[放置顺序](../easyboard/references/layout-rules.md#放置顺序与复核)先锁定结构和参考面，再排密脚区和关键回路。核对重复通道脚序、散热与维修空间，最后优化紧凑度和丝印。仅维护规则时不执行布局流程。 按[相关实例](../easyboard/references/routing-cases.md)在摆位时预留接口泄放、换流与独立采样路径。

默认简报，完成全部适用检查。常规摆位核对极性、净空和回路。电源、接口或热源位置改变时专项查受影响路径。高压、大电流、高速、精密模拟等风险路径按[分级评审](../easyboard/references/engineering-rules.md#分级评审)深入核查。只读相关章节，按实际影响扩大范围。

下文整阶段重建步骤仅在输入齐备且允许重建本阶段时适用。局部修改先确认命令的实际写入范围，不能限定时改用可控的局部操作，缺少该能力时说明限制。保留锁定器件、结构基准和无关器件的位置。复核受影响的装配空间、关键回路、相邻走线和参考面。

交付布局前按[自主布线](../easyboard/references/routing-guide.md#先规划再落铜)检查关键通道。用真实脚序、线宽线距、过孔和障碍判断密脚区能否扇出，核对总线两端、时钟、串阻与回流。若受阻，比较可移动器件的方向与相对位置，标明瓶颈网络和建议出口。未经授权不移动固定件、扩大板框或提前写铜。

## 本阶段执行

新板或新手任务只看[首版检查](../easyboard/references/first-board.md#设计时检查)中与当前阶段有关的内容。核对实物插接方向、外壳净空、焊接与下载器操作空间。用通俗语言说明完成范围和遗漏风险，无需从头重走整板流程。

1. 按[共用规则](../easyboard/SKILL.md#规则)和[流程](../easyboard/references/board-workflow.md#流程)第 1 步定位工程，只执行本阶段。已有工程按实际路径与板名核实目标，使用规格时填写 `project.name` 和 `project.board`。重试复用原工程。先查同版资料。缺规格时不得猜造或重建，能从原生工程取得等效证据时可按授权用 [CLI](../easyeda-cli/SKILL.md) 局改，跳过第 3 步的整阶段构建，仍执行第 2、4 步。
2. 按共用规则派遣写前电气子 Agent 预审，收齐意见并解决确认缺陷。
3. 仅对已有工程的指定板执行。重排已有布局另须取得清除授权并追加 `--relayout`。用 `easyboard ebx doctor` 核对入口。允许整阶段重建时用 `easyboard build spec.json --stage layout --target modify --decide agent`。上游需要改变时列出证据，只改用户指定的阶段。
4. 按共用规则回读验收，派遣电气、PCB、验证子 Agent 分别复审同版产物。

核对同步后的位号和料号、实读位置、板框、极性、相邻接插件实体和操作空间、晶振与负载电容、去耦与电源回路。涉及相应回路时按 [专项复核](../easyboard/references/physical-review.md) 记录可检查项。交付尺寸、布局预览、约束和待布线清单。保持原理图原样，到布局结束。单阶段不自动发版。 按 [EBX](../easyboard/references/ebx.md) 核实物理叠层，未铺铜时区分尚缺填铜与压合参数异常。

<!-- Modified for im-hxd/jlceda-agent-skills. See NOTICE.md for upstream credits and changes. -->
