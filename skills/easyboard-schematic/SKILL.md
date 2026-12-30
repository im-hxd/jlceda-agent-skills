---
name: easyboard-schematic
description: 在嘉立创 EDA 专业版中单独设计、绘制或修改原理图，选型并电气评审。用户只要求原理图或只改电路时使用。
---

# 设计原理图

**[EBX 增强流程](../easyboard/references/ebx.md)**　新建或获准整页重排时使用 EBX 的 `build --stage schematic`。所有页都检查重叠和穿件，逐页看最终 PNG，放大密脚与长标签。失败时修订后重查，不能凭网表通过交付。局部修改不重排。

从需求列出供电、负载、接口与工作状态。按 [规格格式](../easyboard/references/spec-format.md) 选型、核脚、写网络和明确允许悬空的引脚，按信号路径分区。新工程使用明确的工程名，已有工程定位原板，沿用图页和位号。

新选或更换器件时按[选型规则](../easyboard/references/engineering-rules.md#选型)用立创库核对料号和封装，优先成熟通用的国产方案。自购优先淘宝，立创库存不作为绘图条件。满足电气和装配条件的贴片阻容先选 0603，嘉立创贴装时同封装优先基础库。模板中的非 0603 阻容需复核原因，未获授权时确认替代封装。用户指定的封装和料号优先，仍须通过适用性检查。

**原理图默认 A4 横向、单页紧凑分区。** 密脚先按组避让，拥挤时检查错排和标题栏左侧空间。 新设计和整页重绘无指定纸型或固定模板时，使用支持对应字段的 EasyBoard 后端须显式写入 `"schematic": {"layout": "zones", "sheetSize": "A4"}`。按电源入口与保护 → 电源转换，再按输入 → 调理 → 主控或处理 → 输出与负载填写 `blocks`，从左到右、从上到下排列，按[原理图排版六项规范](../easyboard/references/layout-rules.md#原理图排版六项规范)统一蓝灰标题带、中文标题层级、器件网格与留白、水平标签、局部公共地线及备注。先调整分组和换行，仍拥挤则按功能拆为多张 A4。不要自动换成 A3、A2 或缩字硬塞。用户明确指定的纸型和已有固定模板优先，局部修改保持原图页。

实际出图按[工程约束](../easyboard/references/engineering-rules.md)的“选型”“原理图”“CLI 与验收”执行。局部改动不得改纸型。核查跨页同名网络、未接脚和实际保存后的纸型。仅维护规则时不执行绘图流程。

默认简报，完成全部适用检查。常规排版核对可读性和连接不变。电源、接口、换料或余量不明时专项核算。高压、大电流、高速、精密模拟等风险路径按[分级评审](../easyboard/references/engineering-rules.md#分级评审)深入核查。只读相关章节，按实际影响扩大范围。

下文整阶段重建步骤仅在输入齐备且允许重建本阶段时适用。局部修改先确认命令的实际写入范围，不能限定时改用可控的局部操作，缺少该能力时说明限制。保留未涉及的图框、分区、位号和唯一 ID。核对改动引脚、同名网络、跨页端口及与 PCB 的映射。

分区过宽、分页过多、标题带或公共地线缺失时，按[原理图排版补充](../easyboard/references/layout-rules.md#原理图排版补充)先优化块内布局并核对可用原生接口。具备可靠能力且在授权范围内时主动补绘，最终以保存后的图页与逐脚网表验收。

## 本阶段执行

新板或新手任务只看[首版检查](../easyboard/references/first-board.md#设计时检查)中与当前阶段有关的内容。核实供电、实际线序、默认状态、首次下载和恢复方式。用通俗语言说明完成范围和遗漏风险，无需从头重走整板流程。

1. 按[共用规则](../easyboard/SKILL.md#规则)和[流程](../easyboard/references/board-workflow.md#流程)第 1 步定位工程，只执行本阶段。已有工程按实际路径与板名核实目标，使用规格时填写 `project.name` 和 `project.board`。重试复用原工程。先查同版资料。缺规格时不得猜造或重建，能从原生工程取得等效证据时可按授权用 [CLI](../easyeda-cli/SKILL.md) 局改，跳过第 3 步的整阶段构建，仍执行第 2、4 步。
2. 每轮设计写入前按[独立评审](../easyboard/references/design-review.md)派遣只读电气子 Agent 预审。使用规格时运行 `easyboard review --spec spec.json --read-symbols`。无规格的原生局改按同文准备等效证据。确认缺陷先处理，派遣受限时按同文补查并标明缺口。
3. 先用 `easyboard ebx doctor` 核对实际入口。新建用 `easyboard build spec.json --stage schematic --target new-project --decide agent`。已有板允许整阶段重建时改用 `--target modify`。上游需要改变时列出证据，只改用户指定的阶段。
4. 写入后按[阶段验收](../easyboard/references/engineering-rules.md#cli-与验收)核对已保存的原始产物。摘要仅用于定位，有运行目录时可用 `easyboard review <本次运行目录> --spec spec.json` 辅助核对。自动派遣电气、验证子 Agent 分别复审同版原始证据，收齐意见并处理确认缺陷。缺少角色时按同文补查，标明「待独立评审」。局部修订覆盖所有受影响项，范围不清时扩大检查。简报结果、路径、异常和验证缺口，不逐件列通过项。

新工程由编辑器配套建立空 PCB 文档。新建后用本次报告中实际板名填写 `project.board`，供后续原位调用。已有工程只更新原理图。对新建、重排及受影响的图页检查连线、网络名、方向、跨页接口和警告。交付图页、规格或原生变更清单、工程与板名、网表和电气结论。保持 PCB、叠层和下单文件原样，明确标出哪些变化尚待同步。单阶段不自动发版。

<!-- Modified for im-hxd/pcb_cli_skill. See NOTICE.md for upstream credits and changes. -->
