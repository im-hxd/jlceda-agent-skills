# EBX 增强流程

六个 Skill 共用 [ebx.py](../scripts/ebx.py) 和同目录的 `ebxlib/`。命令里的 `ebx.py` 代表该脚本的实际路径。Python 3.10+，优先使用安装 EasyBoard 的解释器。脚本也会尝试从 PATH 的 easyboard 查找相邻 venv，其他安装方式用环境变量 `EBX_PYTHON` 指向对应 Python。运行 `python ebx.py doctor` 核对解释器、上游模块和命令路径。此命令不启动编辑器。上游升级后若接口不兼容，保留失败证据并修复适配，不静默退回默认排版或双地。

## 命令入口

绘图或布线前在当前执行环境检查一次 `easyboard ebx doctor`，确认输出含 `[EBX]` 和本套脚本路径。已启用时，下文的 `python ebx.py` 可换成 `easyboard ebx`，构建直接用 `easyboard build`，离线规划可用 `easyboard route`。同次任务各阶段复用检查结果。只查料、读网表或直接运行独立脚本无需切换入口。

- 安装任务从稳定的 Skill 目录执行 `python ebx_gate.py install`，再运行 `python ebx_gate.py status`。同一脚本的 `uninstall` 可恢复备份。指定非默认启动器时三个操作都带 `--entry 绝对路径`。更新上游或更换环境后复核实际入口。
- 命令未接管时直接用本目录 `python ebx.py doctor` 和下文独立命令。独立构建仅支持 board 和 schematic。仅布局若入口未就绪，暂停该写入。版本不兼容、脚本缺失或校验失败时报告原因，不得通过别的解释器、原版自动布线或裸 CLI 绕开检查。
- `easyboard plan` 仅输出摆位。整板 `build` 完成后按任务范围主动继续下列流程。遇到 `--stage route` 或 `reroute` 拦截时从实际工程取快照并编写工单，无需让用户记命令。缺少层用途或网络约束时先从现有需求和工程核实，不能猜测后写铜。

只读取所需阶段。已有局部修改不整页重排，也不清板。遵守[独立评审](design-review.md)，每轮设计写入前电气预审，保存后按影响范围独立复审。以下文件名按项目替换，输出路径用新名称。

## 原理图

1. 先核对 `spec.json`、符号及网表。默认显式写 `"schematic":{"layout":"zones","sheetSize":"A4"}`，`blocks` 按信号流排列。已有相同料号的几何时先离线比较分组方案。

```sh
python ebx.py plan spec.json runs/example/steps/07_symbol_geometry.json plan.json
python ebx.py audit plan.json
```

2. 新建或已获准整阶段重绘时用增强构建，示例为新工程，已有工程按授权改目标。仅画原理图用 `--stage schematic`。只改摆位沿用布局 Skill。保留固定模板、手工坐标或局部修改时改用限定范围的原生操作。

```sh
python ebx.py build spec.json --stage board --target new-project --decide agent
```

该命令仅在当前进程增强上游排版、摆位和建模，沿用上游符号、真实直连、写图和网表流程。按连线分组，密脚先预留出口，同侧联合试排、折线避让和有限回溯。试排独立两脚电容方向、区内换行和紧凑留白。按顺序优先放置，分页前限量搜索空间回填和分区组合，保留逻辑顺序与编号。找不到可用位置时分拆过宽分区或调整局部方向，不能缩字硬塞。对有重叠、穿件或缺失几何指标的计划返回非零。整板构建强制追加 `--no-route`，到布局暂停，后续另做布线和交付。上游构建可能在规划前创建工程或图页，失败后先核对实际状态。

3. 对本次运行目录内的实际 `schematic_plan.json` 和最终导出 PNG 进行复审。

```sh
python ebx.py visual schematic_plan.json schematic_png visual.json
python ebx.py audit schematic_plan.json --visual visual.json
```

`visual` 按 `-页名_` 匹配图片，写入路径、摘要和默认未通过的记录。文件名不匹配时，先在独立目录按该命名整理副本。逐页看全图和密脚、长网名、供电标志局部，核实位号、参数、标题与端点。按实际观察写每页 `notes`，通过才设 `ok=true`。图变更后重新取证。无视觉能力时记录待复核。程序检查覆盖范围、内容摘要与复审记录，无法判断复审意见是否正确。文字宽度按字符保守估算，实际字体、型号文本、垂直标签及标题带仍需看最终图。另核对逐脚网表及警告。

## 仿真与外部激励

`easyboard ebx doctor` 显示可选的 ngspice 路径。已安装时，构建和 `easyboard sim` 共用 EBX 仿真适配。离线复核使用同次运行的文件，按实际步骤编号替换路径。

```sh
easyboard sim spec.json --parts runs/example/steps/04_resolve_parts.json --symbols runs/example/steps/05_symbol_geometry.json --out sim-check
```

- 按原生符号识别 1、2 脚 LED 的阳极和阴极，仅调整仿真副本和驱动方向。缺失或歧义时报告未完成，检查符号与手册。
- 已知外接输入工况时，例如 `"netProps":{"IN1":{"kind":"signal","simVoltageV":3.3,"simResistanceOhm":25}}`。电压单位 V，源内阻单位 Ω，省略内阻默认 0.1 Ω。仅接插件信号网适用，禁止给已驱动节点重复加源。按驱动器实际能力设定，分工况使用不同的规格副本。
- `voltageV` 不会自动把信号变成电源。对外部驱动的 LED 明确设置激励并复核 `sim.cir` 方向与源、`sim.log` 工作点、`sim.md` 假设。上游 LED 电流检查按点亮工况执行，关断工况按目标漏电另核。无引擎、无模型或零检查项均不可称为通过。

## 紧凑摆位

新板未给尺寸时默认 `board.auto: true`，留边沿用 `board.marginMm`（默认 1.5 mm）。EBX 在上游紧凑候选外，比较无约束连接器同边及换边组合。按面积（mm²）加飞线长度（mm）择优，仅在检查通过时收紧板框取整余量。保留指定板边、间距、出线走廊和留边。固定板框不缩放，绝对坐标只配合固定板框。板框结果是候选，仍需检查实物外形、插拔、回流和实际布通情况。

缺少 ngspice 时构建仍自动做基础直流估算。`easyboard sim` 需同版 `--parts`，LED 要有 `--symbols`。结果含 `simulated=false`、假设和待核项。独立命令返回非零以避免误报仿真通过。只估算已知端电压的电阻、已知极性和 Vf 的单电阻 LED 支路，以及有负载电流的 LDO，不替代启动、温升及极限核算。

## 图面回读与超时恢复

- 保存后执行 `easyboard ebx text PROJECT.eprj3 text.json`，也可传单页 `.esch2`。按保存的属性位置、旋转、对齐、字号与符号实例变换估计位号、型号、引脚名与号、网络标签及备注的文字框。有疑点或缺定位返回非零。检查 `collisions` 和 `pending`，对照导出图核实，不能把估算框当实际字形。模板、镜像及自动定位尤其需要目检。
- `pcb_prepare`、`pcb_import` 或 `importChanges` 超时，先查原会话、运行日志、未保存状态和备份。个别无头会话可能卡住，不推定具体版本必现。原会话安全结束后用 `easyboard ebx recover PROJECT.eprj3 BOARD recovery.json` 在可见窗口回读，核位号、焊盘、网名及已有铜。已写入则从验证继续，部分写入先对照备份确定差异。只有确认没有生效才给原构建命令加 `--show` 重试，禁止并发或盲目重放。

## 铜层和自主布线

写入范围为本地工程内指定板的新增线、通孔、矩形覆铜，以及重铺、保存。旧铜不主动删除。重铺会影响全板，严格限定不能重铺时只离线规划。按工程实际要求写独立的 `job.json`，不要向上游规格添加它不认识的字段。

```json
{
  "layers": ["TOP", "GND", "PWR", "BOTTOM"],
  "ground": "GND",
  "powerNets": ["3V3", "VSYS"],
  "planes": [
    {"L": 2, "net": "GND"},
    {"L": 3, "net": "3V3", "rect": [20,20,980,1480]},
    {"L": 3, "net": "VSYS", "rect": [1020,20,1980,1480]}
  ],
  "grid": 5, "clearance": 8, "edge": 15, "via": [12,24],
  "seconds": 30, "nodes": 150000,
  "keepouts": [[100,100,200,200]],
  "links": [
    {"net":"VSYS", "pins":["J1.1","U2.1"], "plane":3, "width":32},
    {"net":"3V3", "pins":["U2.3","U1.2"], "plane":3, "width":20},
    {"net":"GND", "pins":["J1.2","U1.1"], "plane":2, "width":16},
    {"net":"RESET", "from":"U1.4", "to":"R1.1", "L":[1], "width":8}
  ]
}
```

示例假定 2000 × 1500 mil 矩形板和示例位号。用本项目实际坐标、源端和负载替换。尺寸全部为 mil，取编辑器绝对坐标，矩形为左下和右上。示例尺寸不构成制板规则。

- 按实物自顶向下填 `layers`，2/4/6/8 层，外层 TOP、BOTTOM，内层 GND、PWR 或 SIGNAL。L 从 1 起，与编辑器层 ID 区分。用户明确要求电源平面时，指定真实电源网和馈电点。专用平面须列出 `planes`，省略 rect 表示板框内缩 edge。不同分区留足间距，避免底层关键线跨分割。压合参数按下文单独核对。已有错误覆铜必须先在授权范围内单独处理。
- 先核原理图、摆位、规则和已存铜。新板逐一覆盖电源入口、地、负载、关键信号和普通网络。局改只列授权的未连端点。按 links 顺序求解。普通多端网络可用 `pins` 生成近邻树，指定拓扑用多条 from/to。plane 表示每个焊盘就近打孔连目标层，源和负载都要安排。已有接地孔和通孔焊盘先核实，避免重复打孔。默认只走外层，允许内层 SIGNAL 时用 L 数组明确限定。via 为钻孔、外径。线宽、载流、孔壁、间距、叠层与阻抗由设计者依据实际约束决定。
- 搜索采用八方向网格，惩罚转弯和换层。按焊盘外框、已有线、过孔及 keepouts 避让。网格需小于最窄焊盘。按实际板形用多个全层矩形覆盖槽孔、禁区、弧线、填充铜、天线和外框缺口。覆铜会受原生禁铺区约束，keepouts 仅供寻路。不能准确表示的结构、控阻差分、等长、盲埋孔和大电流过孔阵列使用专项规划及原生局改，不能当普通网络自动处理。

```sh
python ebx.py snapshot "path/to/demo.eprj3" Board1 before.json
python ebx.py route before.json job.json patch.json
python ebx.py apply "path/to/demo.eprj3" Board1 before.json job.json patch.json archive-01 --write
python ebx.py stack archive-01/saved.json job.json
python ebx.py verify archive-01/saved.json job.json patch.json
```

`snapshot` 打开本地工程读取原生快照。若客户端可能迁移工程且必须保留原件，先用同版副本。仅咨询或只读审查不进入写入步骤。

`route` 离线输出新增图元、已完成和剩余连接。整单共享 `nodes` 节点上限与 `seconds` 时限，按工单顺序按需使用。点对点受阻且还有预算时反向重试，重试不重置计数或时限，记录 `diagnostics` 内的障碍命中统计，继续列出其余未完成项。同网同层同宽共线段扣除重复区间。超时或存在剩余连接时禁止写入。先核对出口、障碍、顺序和层用途，再调整同一工单，禁止降低工艺间距碰运气。检查 patch、现有铜和预审意见后才可写入，离线成功仅代表所列任务找到了候选路径。

`apply` 只适用于独立工程目录和空闲会话，归档用工程外的新目录。先备份目录，再比对板、焊盘、铜线、过孔等快照与重新计算的计划，写入后保存并重新打开，检查层、线、孔和 DRC。写入非事务操作，失败可能已经保存，保留归档、先回读，禁止盲重试。已有同层同网覆铜不自动改形。stack 核对层角色及实际填铜网络，verify 还检查新增线宽、位置、通孔类型、钻径、外径、孔环及已整理的位号。二者不证明平面覆盖、无孤岛或通孔可靠连接。另查 inspect.json、实际铺铜轮廓、未连、参考面、孔径与回流。自定义平面不得套用上游双地的验收或发版假设。按实际需要补查底面丝印、缝合、导出及独立复审。

### 工单与保存后复核

- 原生四层快照中，介质层 361 和内铜层 15 可能共用 `zIndex=1001`。仅当铜与介质层 ID 依次可还原为 `1 / 361 / 15 / 362 / 16 / 363 / 2` 且没有其他重复序号时，按 361 在前解析并提示。该兼容处理不改工程、快照或目标参数。其他重复序号仍拦截。未带目标的离线布通不能作为指定压合结构的验收依据。

- 有同版规格时 `route`、`apply`、`stack`、`verify` 均追加 `--spec spec.json`，绑定铜层数和 `board.stackup`。无规格可在工单直接写 `"stackup":"JLC04161H-7628"` 等已收录型号。自定义用 `stackup.thicknessMm`、`stackup.layers`，从顶到底逐个列铜与介质，均写 `thicknessMm`，介质另写 `material`、`permittivity`。不含阻焊厚度合计与板厚差 0.05 mm 以内、逐层 0.001 mm、介电常数 0.01 是 EBX 回读比较容差，不能作为板厂生产公差。指定目标缺失或冲突停止写入。未指定项只报待核。程序不改压合参数，必须另核板厂下单设置。
- `minAnnularMil` 指定最小单边孔环，按实际工艺填。旧快照缺钻径或丝印时重新取快照。首轮无已有线孔默认整理顶面丝印，已有线孔默认保留。分批布线前几批和局部补线用 `"silk":"preserve"`，整板末批用 `"silk":"auto"`。自动整理仅适用顶面位号均可识别且有安全位置的板，审查 patch 后方可写入。底面、混装、锁定或手排需保留时使用 preserve 并单独复核。写铜、整理位号、保存重开、复核及 DRC 依次执行。失败按归档回读，禁止直接重写。
