---
name: easyboard-route
description: 在嘉立创 EDA 专业版中按已有布局自主规划并绘制关键走线、局部修线、铺铜、处理自动布线超时及检查实际铜线，保留原理图、板框和器件位置并电气评审。
---

# PCB 布线

**[EBX 增强流程](../easyboard/references/ebx.md)**　确认 `easyboard ebx doctor` 的路径，先 `easyboard ebx snapshot` 取实际焊盘，按指定物理层序和关键路径生成工单，用 `easyboard route before.json job.json patch.json` 离线规划，按授权 `apply` 并回读复核。工单未布通或已有层用途冲突时禁止退回整板自动布线。仅按实际授权范围写铜。

**优先自主布关键网络。** 第一轮和返修都先执行[自主布线](../easyboard/references/routing-guide.md#自主布线)。先从真实焊盘规划关键网络和回流，核对脚本直连，缺口用原生 CLI 按组落铜。普通网络按剩余端点分组交给 EBX，保留已有铜线。发生超时、取消或未连时先按[故障处理](../easyboard/references/routing-guide.md#超时和未布通)接续，不重复原作业。

读取原理图和已布局 PCB，有同版 `spec.json` 时一并核对。核对板名、叠层、焊盘网络、原有走线和需保留的对象。EBX 仅新增铜并重铺。需要删除或替换已有铜时另核授权与范围。按 [布线指南](../easyboard/references/routing-guide.md) 从接口、芯片和手册识别差分对、时钟、晶振与大电流路径，先安排关键通道。

实际布线遵守[工程约束](../easyboard/references/engineering-rules.md)的“PCB 布线”“CLI 与验收”。先核实际叠层、网络类和回流通道，布后查全链、狭颈、换层和最终覆铜。仅维护规则时不执行布线流程。 涉及 USB、Flash、ESD、Buck 或分流器时，只读[对应布线案例](../easyboard/references/routing-cases.md)的小节。

普通板按[普通 MCU 板布线偏好](../easyboard/references/routing-guide.md#普通-mcu-板布线偏好)执行。默认简报，完成全部适用检查。优先好焊、短直、少折返、回流连续。风格建议不单独触发重布。普通网络核连通、间距和回流。供电、叠层或参考面改变时专项复核。仅对实际涉及的高速、高压、大电流或精密采样等关键路径按[分级评审](../easyboard/references/engineering-rules.md#分级评审)深入核查。

下文整阶段重建步骤仅在输入齐备且允许重建本阶段时适用。局部修改先确认命令的实际写入范围，不能限定时改用可控的局部操作，缺少该能力时说明限制。仅改局部时禁用全网 `reroute` 和整阶段 `build`。保留无关走线和规则。核对受影响网络的完整路径、回流与相邻耦合。覆铜更新若影响其他区域，按实际变化扩大复核范围。

## 本阶段执行

新板或新手任务只看[首版检查](../easyboard/references/first-board.md#设计时检查)中与当前阶段有关的内容。检查最远负载、回流、实际覆铜和调试测点。用通俗语言说明完成范围和遗漏风险，无需从头重走整板流程。

1. 按[共用规则](../easyboard/SKILL.md#规则)和[流程](../easyboard/references/board-workflow.md#流程)第 1 步定位工程，只执行本阶段。已有工程按实际路径与板名核实目标，使用规格时填写 `project.name` 和 `project.board`。重试复用原工程。先查同版资料。缺规格时不得猜造或重建，能从原生工程取得等效证据时可按授权用 [CLI](../easyeda-cli/SKILL.md) 局改，跳过第 3 步的整阶段构建，仍执行第 2、4 步。
2. 每轮设计写入前按[独立评审](../easyboard/references/design-review.md)派遣只读电气子 Agent 预审。使用规格时运行 `easyboard review --spec spec.json --read-symbols`。无规格的原生局改按同文准备等效证据。确认缺陷先处理，派遣受限时按同文补查并标明缺口。
3. 仅对已有布局的指定板执行，禁止 `--relayout` 或 `--no-route`。原理图与焊盘网络不一致时先报告上游缺陷。接管入口拒绝 `build --stage route` 和 `reroute`。遇到拦截应按工单继续，禁止换入口绕过或静默改用原生自动布线。上游需要改变时列出证据，只改用户指定的阶段。
4. 写入后按[阶段验收](../easyboard/references/engineering-rules.md#cli-与验收)核对已保存的原始产物。摘要仅用于定位，有运行目录时可用 `easyboard review <本次运行目录> --spec spec.json` 辅助核对。自动派遣电气、PCB、验证子 Agent 分别复审同版原始证据，收齐意见并处理确认缺陷。缺少角色时按同文补查，标明「待独立评审」。局部修订覆盖所有受影响项，范围不清时扩大检查。简报结果、路径、异常和验证缺口，不逐件列通过项。

涉及相应回路时按 [专项复核](../easyboard/references/physical-review.md) 从最终铜线复量 USB 两种插向整链、差分参考面和换层回流、晶振与载流回路，检查短台阶和直角。报告 DRC、未连接和检查范围，关键或异常网络补充实际线宽线距及相关仿真缺口。位置或连线需要改变时列出上游问题。保持布局和原理图原样，到布线结束。单阶段不自动发版。

<!-- Modified for im-hxd/pcb_cli_skill. See NOTICE.md for upstream credits and changes. -->
