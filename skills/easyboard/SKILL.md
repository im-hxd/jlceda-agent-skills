---
name: easyboard
description: >
  在嘉立创 EDA 专业版用 EasyBoard 按需求设计整板、选型并核对立创库、编写规格、执行原理图和 PCB 设计闭环及分级评审。只做单阶段时转对应入口。仅查料不建工程。
---

# EasyBoard（易板）

**[EBX 增强流程](references/ebx.md)**　设计任务首次构建前运行 `easyboard ebx doctor` 核对脚本路径。整板新建或获准重排时用已接管的 `easyboard build`。成功仅代表该构建阶段完成，核对图页和摆位后主动继续工单、布线和验收，不等用户另行提醒。入口失效按链接中的备用方式处理，禁止回退到上游自动布线。

**任务分工。** 用户指定的交付范围决定流程。整板由本入口统筹，各阶段标准同时适用，不重复建板。单阶段见下表。仅操作编辑器、查 API 或导出用 [easyeda-cli](../easyeda-cli/SKILL.md)，只读原理图或网表审查用 [easyeda-schematic-review](../easyeda-schematic-review/SKILL.md)。审查后要求修复时，先结束只读审查，再按授权范围修改并用新版证据复审。检查 PCB 应读取实际 PCB 数据，不能由网表审查代替。

**按任务范围执行。** 仅编写 Skill 或整理资料时只改文档，不启动 EDA、建工程、绘图、仿真、测试或发版。实际设计按阶段查阅[工程约束](references/engineering-rules.md)，只读相关小节。选型查“选型”，原理图查“原理图”，布局和布线查相应 PCB 小节。调用编辑器时同时遵守“CLI 与验收”。复用同版资料，避免无变化的重复运行。

**从使用场景开始。** 用户只描述用途也能开始。新板、首次打样或新手求助时按[第一次打样](references/first-board.md)把需求转为可检查的动作。只集中追问影响供电、接口、负载或安装的未知条件。能从资料确认的自行核实，常规工艺自行选择，结果用日常语言说明。默认普通低压板，风险按实际功能升级。

**芯片选型**　按[选型规则](references/engineering-rules.md#选型)优先成熟、通用、便于自购的国产方案。立创用于查料和匹配符号、封装，自购优先淘宝。常规出图不查实时价格库存，不因立创价高或缺货换料。

**贴片电阻、电容默认优先使用 0603（英制，公制 1608）。** 用户指定封装仍须核对适用性，冲突时暂停该项并说明。选型和替换时核对阻值或容量、耐压、功耗、直流偏压下的有效容量及焊盘尺寸。若 0603 无法满足实际电气或装配要求，说明原因并在未获授权时确认替代封装。局部修改保留范围外的现有器件。

**原理图默认 A4 横向、单页分区。** 新设计和整页重绘无指定纸型或固定模板时，使用支持对应字段的 EasyBoard 后端须显式写入 `"schematic": {"layout": "zones", "sheetSize": "A4"}`。按电源入口与保护 → 电源转换，再按输入 → 调理 → 主控或处理 → 输出与负载填写 `blocks`，从左到右、从上到下排列，按[原理图排版六项规范](references/layout-rules.md#原理图排版六项规范)绘制并复核中文功能分区。先调整分组和换行，仍拥挤则按功能拆为多张 A4。不要自动换成 A3、A2 或缩字硬塞。用户明确指定的纸型和已有固定模板优先，局部修改保持原图页。

**主动处理排版与布线。** 自动排版过疏、缺标题带或公共地线时，按[排版补充](references/layout-rules.md#原理图排版补充)核实原生接口能力。整板任务在首次构建前就按[自主布线](references/routing-guide.md#自主布线)确定关键路径和写入方式。优先落实关键铜，再将可安全隔离的普通连接交给引擎。超时先查实际板和失败网络，禁止无变化重跑。

**PCB 文字标识优先与器件同面。** 位号、极性、引脚和接口功能等标识尽量放在器件安装面对应的丝印层。布局时预留空间，交付前按 [SK6](references/layout-rules.md) 复核正反面。

**简报不减检查。** 常规工作完成[本阶段全部适用验收项](references/engineering-rules.md#cli-与验收)，电源、工业接口、器件替换或余量不明时专项核算。高压、大电流、高速、精密模拟和安全相关路径按[分级评审](references/engineering-rules.md#分级评审)深入核查。全面评审按用户指定范围执行。六问只用于相关关键路径，不逐件写报告。程序默认值、手册示例和项目验收限值分开。

仅选型、查询或只读检查不进入整板构建。只做单阶段时读取对应入口并在该阶段结束，后续整板步骤仅供参考。用户只说设计板子时执行整板流程。

| 用户要做的事 | Skill | build 参数 |
| --- | --- | --- |
| 设计板子 | `easyboard` | `easyboard build` 加 `--stage board`，然后独立布线 |
| 只画或修改原理图 | [easyboard-schematic](../easyboard-schematic/SKILL.md) | `--stage schematic` |
| 只放置器件和确定板框 | [easyboard-layout](../easyboard-layout/SKILL.md) | `--stage layout` |
| 沿用现有布局布线 | [easyboard-route](../easyboard-route/SKILL.md) | EBX 增量布线 |

**自动派遣子 Agent 独立评审。** 整板、原理图、布局、布线每轮设计均按[独立设计评审](references/design-review.md)执行。写入前收取电气预审意见，回读后由电气、验证及涉及 PCB 的角色复审。常规设计和每轮返修同样派遣，主 Agent 汇总后再交付。宿主无法派遣时按同文逐角色补查，列明「待独立评审」。单阶段完成不表示整板可发版。

> 第三方社区项目，基于嘉立创 EDA 专业版的官方 CLI，非嘉立创官方产品。

你负责理解需求、设计电路、选型、写规格，并用需求和器件资料核对电气设计。用 `easyboard` 执行适用步骤，超出脚本能力时按[原生 CLI](../easyeda-cli/SKILL.md)受控补绘和回读。
绘图和改板按[命令表](references/board-workflow.md)选用 EasyBoard 命令，按需读对应的原理图、网表或单个步骤文件。

**整板先查实物和关键回路。** 新设计先规划，复审已有板先用 [专项复核](references/physical-review.md) 和 `scripts/review_paths.py` 读原始产物。按接口、芯片和电源树分别列 USB 差分整链、每颗晶振的反馈与回流、大电流去回路径。逐个检查板边器件装配与操作空间。对照最终铜层和丝印量出关键位置，修复后逐项复测。

**自主迭代。** 先把用户的动作翻译成能在工程或实物上核对的结果。对照原始需求和最终产物核对变化。出现反例时，按[失败后的迭代与交接](references/design-review.md#失败后的迭代与交接)改版，并在同一条件下重试。电气功能、装配、外形和视觉可读性分别说明；必须实测的性能保留到样机。

**换料或复跑时，拿用户原话做一次反例。** 例如「另接 5 V，两口同时各供 500 mA」，就用外部 5.0 V 和两只同时接入的负载核对插口以及芯片引脚。提高到 5.2 V 得到的结果单独记录；5.0 V 未通过就继续改设计。换主控时一起核对它与外围是否配套，例如用新主控允许的晶振 ESR 和内部负载电容，对照实际晶振及实装电容。[高速接口与时钟的配套实例](references/hardware/signal-integrity.md)

## 按需执行

- [命令与流程](references/board-workflow.md)按标题或命令名定位。仅查料按“流程”第 2 步核实手册、C 编号和封装，不创建工程。查参数按命令表定位并核对本机帮助，失败再查“常见失败处理”对应条目。
- 新建或修改工程先读“流程”第 1 步及下方“规则”。整板执行第 1–4 步及“复核与交付”，各阶段同时按布局、布线和电气约束核对。单阶段沿用同版输入，只查涉及的规格、命令和验收步骤。改动或重建后核实际结果。
- 每轮写入前核对本次规格或原生变更清单与实际符号，已核实且输入未变的证据可复用。变更后先看同版摘要，再核对必要原始证据。按实际范围报告通过情况、异常和验证缺口，不贴整份日志，不重复输出工具报告。

## 硬件知识

按具体问题只查下表对应章节。主题不清或需要易错项速查时再看[硬件索引](references/hardware/index.md)。

| 场景 | 读 |
| --- | --- |
| 拓扑选择、Buck 公式、损耗与效率、死区、栅极电阻、反激气隙 | [power-conversion.md](references/hardware/power-conversion.md) |
| MOSFET、铝电解、陶瓷电容、电感、NTC、采样方案、降额比例 | [components.md](references/hardware/components.md) |
| 功率回路、驱动回路、采样电阻布局、示波器测量 | [layout-and-measurement.md](references/hardware/layout-and-measurement.md) |
| 传导 EMI、X / Y 电容、电气间隙与爬电距离、浪涌 | [emc-safety.md](references/hardware/emc-safety.md) |
| 量产前要做哪些验证、每项怎么判 | [validation.md](references/hardware/validation.md) |
| MCU / 物联网板：去耦取值、复位与启动脚、晶振、GPIO、I²C、UART / RS-485、USB 设备、ADC、ESD、无线模块、低功耗、下载调试、首次上电 | [iot-board.md](references/hardware/iot-board.md) |
| 现场接口：防反接、保险丝、热插拔、24 V 数字量输入、光耦与隔离、继电器与晶体管输出、4–20 mA、CAN、端子与屏蔽 | [field-io.md](references/hardware/field-io.md) |
| 电机与执行器：堵转电流、H 桥、PWM、衰减、泵升、限流、步进、BLDC、电磁阀 / 风扇 / 舵机 | [motor-drive.md](references/hardware/motor-drive.md) |
| 模拟前端：运放、偏置、滤波、比较器、电流检测、NTC / RTD / 热电偶、电桥 | [analog.md](references/hardware/analog.md) |
| 电池：充电、保护板、电源路径、一次电池、超级电容、电池电压检测 | [battery.md](references/hardware/battery.md) |
| 读数据手册：绝对最大值、典型 / 保证值、热参数、引脚表与裸焊盘、勘误、分销商参数、替换料 | [datasheet-reading.md](references/hardware/datasheet-reading.md) |
| 板级热设计：结温估算、铜面积、散热过孔、外壳内温升、热测量 | [thermal.md](references/hardware/thermal.md) |
| 可制造性与下单：封装、基础库 / 扩展库、钢网、丝印、坐标、拼板、测试点、BOM | [manufacturing.md](references/hardware/manufacturing.md) |
| 连接器怎么选：电源入口、调试下载、排针排母、传感器与电池线缆、额定值与装配（每类对应已核对料号） | [connectors.md](references/hardware/connectors.md) |
| 什么时候按高速处理：临界长度、回流、阻抗、端接、差分、串扰 | [signal-integrity.md](references/hardware/signal-integrity.md) |

用法：数值用 `easyboard calc` 算；专项和深度评审的关键结论标明适用条目编号（如 CMP-03）；标【经验】的比例要告诉用户这是经验值，公司规范不同时以规范为准；
标【未核实】的不当结论交付。涉及交流市电、隔离、千瓦级功率时，先向用户确认安规等级和认证目标，不用小板的默认做法硬套；
爬电 / 间隙等安规数值查标准表，不凭记忆写。`build` 摘要里 `derating` 报 error / warn 时，按它给出的条目编号读对应条目，换器件或改规格（例如同时满足正常不导通、残压和能量条件后再换 TVS），不要忽略；
逐项核对「跳过」的原因。缺 `netProps.currentMa` / `voltageV` 时按实际工况补齐再核对，无法取得的数据标明影响。

## 规则

- 在已授权范围内复用当前工作板。原位重试用 `--target modify`，仅当任务允许整板重排且确有必要时追加 `--relayout`。保护原有板、用户手工铜及锁定器件，只关闭自己打开的编辑器会话。
- **按修改范围选命令。** 下列整板操作仅在用户允许对应影响范围时适用。单阶段的目标和参数遵守[阶段限制](references/board-workflow.md#流程)，不得为绕过失败扩大到整板。 只改局部铜线时，在当前工作板调整受影响的线、过孔或覆铜。`build --target modify --relayout` 清理整板走线、过孔和覆铜，包含手工铜。`reroute` 保持摆位和参考地走线及地过孔，重布其他网络。原位 `build --target modify` 的布线阶段会重建覆铜。重建前按已有运行记录列清需要继续成立的去耦、差分和回流路径。需要全板重布时，先为这些回路和邻网留出通道，优先落地关键铜，再完成其余走线。
- 换料重建、重新排布或重铺铜后，从新板回读需要保留的局部铜结构。若设计指定晶振单点回流，从每颗负载电容的地端分别追到本版 MCU 的目标 VSS，涉及制造文件验收时再在本版 Gerber 副本中虚切汇合点，核对各地端到主地是否断开。即使板框、网络名相同，也要重新取焊盘与过孔坐标。发现旁路，在授权范围内修正、重铺并复查 DRC。仅在交付生产文件的范围内重新导出和复核，不自动发版。[制造图复核方法](references/routing-guide.md)
- 整板或原理图整阶段重建支持多页原理图（按规格的 layout 重新规划，器件可跨页移动）。整板流程报 `pcb_new_parts` 时原理图已完成：把列出的位号告诉用户，征得同意后加 `--relayout` 重跑（会清掉工作板原有的走线、过孔与覆铜后重排），或请用户在编辑器里摆好这些器件后再跑一次 modify。
- `build` 报运行模式不是半离线时（全离线会用过旧的离线器件库，符号和封装出错）：运行 `easyboard doctor --fix` 切到半离线后重试。
- 连不上编辑器、客户端打不开或没有窗口时：运行 `easyboard doctor --fix` 一次，再重试原命令；仍失败就把 doctor 的输出告诉用户并停止。客户端卡死需要重启时，先征得用户同意再运行 `easyboard doctor --restart`（会停止客户端）。
- 提示 PCB 未能加载时，请用户在其他窗口关闭该 PCB 标签页后重试。报 `PROJECT_BUSY`（工程正被另一个运行或来源不明的会话占用）时不要反复重试：
  先比对报告里的完整工程路径。不同工程可照常推进；同一工程由持有者保存并释放后再重试。独立宿主可能各有会话登记目录，来源不明的会话保留原状。
- 不要直接用编辑器命令行的 `session close` 关闭 EasyBoard 管理的会话（包括「先 session list 再全部关掉」的清理脚本）：它不知道会话属于哪个运行，
  会把另一个正在跑的运行的会话关掉，对方中途报 `SESSION_CLOSED`。清理只用 `easyboard doctor --fix`（只关运行已结束的遗留会话）。
  同一工程同一时间只跑一个 `build` / `modify`；中途报 `SESSION_CLOSED` 时先查是否有别的程序在跑同一工程，等它结束后重跑，不要去关它的会话。
- EasyBoard 操作期间也不要用编辑器命令行直接 `open --path` 打开工程查看结果：它开出的无头会话没有登记，不会自动关闭，之后的运行会报 `PROJECT_BUSY`（来源不明）或「PCB 未能加载」。看 PCB 用 `easyboard inspect`（只读，用完即关），看原理图 / 布线图读运行目录里的 `schematic_png/*.png`（单页为 `schematic.png`）、`pcb_routed.png` 与 `report.md`。
- 编辑器的恢复顺序：`easyboard doctor --fix`（启动客户端、新开窗口、关闭运行已结束的遗留会话）→ 客户端在跑却没有窗口（点程序坞图标没反应）时 `easyboard window` → 仍卡死，征得用户同意后 `easyboard doctor --restart`。`PROJECT_BUSY` 里写着「另一个 EasyBoard 运行正在用」时，那是正在跑的运行（提示里有它的命令与已运行时间），等它结束，不是遗留会话。
- 报 `ENV_BLOCKED` 时先读出受限资源和本次命令的运行环境。用户已授权本机 EDA 且宿主提供权限申请时，对原命令申请本机编辑器连接与目标工程所需的目录权限，再执行同一项检查。保留预检和共享会话保护。若授权被拒、系统隐私设置仍拦截或宿主没有申请入口，记录具体错误并继续离线设计，只将依赖该权限的步骤标为阻塞。
- 不编造料号、引脚号或测试结果；拿不准的参数标为待确认。

<!-- Modified for im-hxd/pcb_cli_skill. See NOTICE.md for upstream credits and changes. -->
