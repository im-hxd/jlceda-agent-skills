![JLCEDA Agent Skills · EasyBoard 与 EBX](docs/jlceda-agent-skills.svg)

# 嘉立创 EDA 专业版 AI 设计工具集

用自然语言描述电路需求，在本地完成器件选型、原理图、PCB 布局布线与工程审查。适用于 MCU 控制板、传感器板、电源和接口小板，也可以只修改已有工程中的一个回路。

[快速开始](#快速开始) · [工程与后台运行](#工程与后台运行) · [六个 Skill](#六个-skill) · [设计规则](#设计规则) · [布线与写入](#布线与写入) · [工程验收](#工程验收) · [安装与维护](#安装与维护) · [致谢](#致谢与许可)

| 组件 | 职责 |
| --- | --- |
| [6 个中文 Skill](skills/) | 根据任务选择设计阶段，执行工程约束，安排独立复审。 |
| [EBX](skills/easyboard/references/ebx.md) | 预排原理图分区，核对原生网表与 DRC，执行紧凑摆位、物理叠层核验和增量布线。 |
| [EasyBoard](https://github.com/gjjjjjjjjjy/easyboard) 与嘉立创 EDA 专业版 CLI | 解析器件库、管理原生工程、读写图元并导出网表和图纸。需另行安装。 |

**模型决定方案，EBX 执行和核验。** 六个入口按任务加载参考资料。模型可根据电路选择拓扑、模块顺序、器件位置和布线通道。用户指定的结构与层用途、器件额定值、工程保护、独立评审和保存后的工程回读始终保留。

## 快速开始

### 复制给 AI 安装

将下面的指令发给能操作本机终端的 AI 助手。支持 `SKILL.md` 的客户端可以直接加载六个入口。安装完成后，在同一终端用 `easyboard ebx doctor` 确认实际调用路径。

```text
请从 https://github.com/im-hxd/jlceda-agent-skills 安装六个 Skill 和 EBX，
供我当前使用的 AI 客户端调用。

1. 确认客户端的 Skill 目录和加载方式，优先安装到当前用户目录。
   检查 Python 3.10+、EasyBoard、嘉立创 EDA 专业版 CLI 和离线审图用的 Node.js 18+。
   缺少依赖时说明影响和安装方法。
2. 安装 main 分支 skills/ 下全部六个目录，保留脚本、参考文件和相对路径。
   同名且一致的跳过，有差异先说明并征得确认，再备份替换。不要改动其他 Skill 或 EDA 工程。
3. 用实际安装路径执行 python "<easyboard 技能目录>/scripts/ebx_gate.py" install。
   仅接管本用户的 easyboard 启动器，保留原版备份，不改共享环境。已接管同一份时只核验。
4. 在客户端实际使用的终端执行该脚本的 status 和 easyboard ebx doctor。
   核实六个 Skill、启动器、EBX 脚本、Python 和上游模块路径，说明重载及恢复方法。
   不要用新建或修改工程验证安装。
5. 用 doctor 列出的 EasyBoard Python 检查能否导入 PIL。原理图和整板构建需要 Pillow。
   若该用户环境缺少 Pillow，请安装到同一环境并再次检查。安装受限时说明哪些功能不可用。
6. 检查可选的 ngspice。已有则复用，缺少时让我选择安装或跳过。
   选择安装后用官方发行包或系统包管理器安装，并用临时电路验证。

若无法操作本机或客户端不支持 Skill 安装，请给出手动安装或读取方法。单列未验证项。
```

> [!IMPORTANT]
> **复制 Skill 和启用 EBX 是两个步骤。** 启用后，调用同一 `easyboard` 启动器的客户端都会经过 EBX。其他 Python 环境、`python -m easyboard`、直接调用 Python API 或 EDA 原生 CLI 不经过这个入口。[手动安装与恢复](#安装与维护)

### 第一个设计任务

```text
设计一块双层 RS-485 转接板。USB-C 仅供电，UART 电平 3.3 V，预留收发方向控制和可选的 120 Ω 终端。
先给出器件选型和接口定义，再画 A4 原理图。完成后逐页看图，核对网表，列出仍需实测的项目。本次停在原理图。
```

修改已有板时，说明**目标工程、允许修改的位号或网络、必须保留的对象**。同名工程或多板并存时补充路径和板名。例如「只调整 U3 的反馈回路，保留板框、器件位置和其余手工走线」。只想查问题时，明确写「只读审查」。

### 原理图常用命令

| 任务 | 命令 | 看什么 |
| --- | --- | --- |
| [写图前比较分区](#选型与原理图) | `easyboard ebx preview spec.json draft-01` | 图页数量、分区顺序和留白 |
| [检查预排记录或退回重排](#预排视觉复核) | `easyboard ebx precheck spec.json draft-01` | 检查主模型的逐页记录，退回时查看新候选 |
| [只读核验已有工程](#原理图电气核验) | `easyboard ebx check spec.json check-01` | 实际网表与规格的差异、原理图 DRC 明细 |
| [核对逐页看图记录](#原理图图面复核) | `easyboard ebx audit ebx-plan.json --visual ebx-visual.json` | 本次原生导出是否覆盖全部图页，记录是否对应同版图片 |

`preview` 和 `check` 在工程外使用新目录。`precheck` 读取已有预排目录。`audit` 在本次构建的运行目录中执行，先由主模型看完原图并填写复核记录。

## 工程与后台运行

**已有空工程可以直接沿用，无需提前打开嘉立创。** 以下行为适用于已经接管的 `easyboard` 入口与本地专业版工程。模型按任务调用，用户无需每次附带命令。

| 工作现场 | EBX 的处理 |
| --- | --- |
| 已在嘉立创创建工程和空板 | 按工程名定位，核对原理图和 PCB 的 UUID。省略 `--target` 时仅使用相应阶段为空的已有板。整板任务分两步完成原理图和布局，保留各自的记录。 |
| 同名工程、多个板或上次任务中断 | 用 `project.path` 指定现有 `.eprj3`，用 `project.board` 指定板。只在目标唯一且与绑定一致时继续。无法确定就停止，保留现场。 |
| 已有手工设计 | 局改只处理授权对象。明确允许整阶段改版才用 `--target modify`。清板重排另需 `--relayout` 授权。 |
| 确认要新建 | 新工程用 `--target new-project`，首次省略板名。已有工程内另加板用 `--stage board --target new-board`，指定空闲板名。找不到工程不会触发新建。 |

`build` 自动查找活动会话、规格目录、工作目录、运行记录和客户端默认工程目录中的同名目标。显式路径优先，支持相对规格文件的路径。上游构建要求 `工程名/工程名.eprj3` 目录结构。绑定保存在 `runs/.ebx-targets/`，续跑沿用相同的规格路径和 `--runs`。详见[目标与权限](skills/easyboard/references/session.md)。

```sh
easyboard ebx doctor            # 离线检查入口，不启动编辑器
easyboard ebx ready             # 可选，单独检查连接并按需启动
easyboard ebx target spec.json  # 可选，核对已有工程、板名及 UUID，不绘图
```

在线操作先检查连接。客户端未运行时尝试后台启动一次，等待约 90 秒。新开的工作会话默认隐藏，结束只关闭自己创建的临时会话。已打开的同路径用户会话可用于构建或导图，可能切换编辑器内部标签和缩放。独占快照、写铜和恢复要求目标工程空闲。登录、更新和系统权限仍可能弹窗。EBX 不会自动重启、切换全局模式或抢占其他任务的会话。

## 六个 Skill

可直接描述任务，也可按客户端支持的方式点名调用。只能读取文件的助手可以从下表对应的 `SKILL.md` 开始，按需读取相对路径引用的文档。

| 入口 | 使用场景 | 重点核对 |
| --- | --- | --- |
| [`easyboard`](skills/easyboard/SKILL.md) | 需求分析、选型、整板设计 | 电源预算、关键路径、各阶段交付物 |
| [`easyboard-schematic`](skills/easyboard-schematic/SKILL.md) | 新建或修改原理图 | 实际图页、器件引脚、网表及待同步变化 |
| [`easyboard-layout`](skills/easyboard-layout/SKILL.md) | 摆位、分区、板框优化 | 结构约束、接口方向、去耦和回流 |
| [`easyboard-route`](skills/easyboard-route/SKILL.md) | 关键网络布线、局部补线、覆铜 | 未连端点、实际铜层、过孔、丝印及 DRC |
| [`easyeda-cli`](skills/easyeda-cli/SKILL.md) | 环境诊断、原生操作、导出 | 客户端版本、工程身份、写入范围 |
| [`easyeda-schematic-review`](skills/easyeda-schematic-review/SKILL.md) | 只读审查 `.enet` 或本地工程 | 规则检查、工程分析和 HTML 报告 |

## 设计规则

### 选型与原理图

- **器件选型**　在满足电气和工艺要求的前提下，优先选成熟、通用且便于采购的国产方案。立创库用于核对 C 编号、符号和封装，自购默认按淘宝可检索的完整型号整理。贴片阻容优先英制 **0603**，结合耐压、功耗、降额和有效容量判断适用性。[选型规则](skills/easyboard/references/engineering-rules.md#选型)
- **图纸默认 A4 横向、单页紧凑分区。** 按电源和信号关系安排功能区，模块顺序由设计者决定。EBX 让高分区与相邻小分区对齐，均分重复支路间的留白。多页时比较连续功能分组，优先减少页数，再平衡各页内容并尽量减少跨页信号。仍拥挤时按功能拆成多张 A4，保留字号和必要标注。[排版规范](skills/easyboard/references/layout-rules.md#原理图排版六项规范)

#### 预排视觉复核

**升级提示**　原理图和整板构建现在必须传入 `--preview 已复核目录`，包括默认的 `easyboard build`。升级后请用当前版本重新生成预排图和复核表。仅做 PCB 布局、离线规划或只读检查不受影响。

1. **先预排。** 在工程外执行 `easyboard ebx preview spec.json draft-01`，通过嘉立创 CLI 读取[符号几何](https://prodocs.lceda.cn/cn/api/reference/pro-api.lib_symbol.html)。预排不写工程。
2. **模型看图。** 主模型和独立审查子 Agent 分别查看同一版 `map-*.png`，核对阅读顺序、分区留白、重复通道和合页机会。主模型汇总意见，在 `draft-review.json` 逐页填写 `notes`（本页位号或区名、观察及处理）和 `ok`（布尔值）。多页通过时在顶层 `pagination` 说明分页理由。
3. **不合理就退回。** 对应页填 `ok=false`，完成各页记录后执行 `easyboard ebx precheck spec.json draft-01`。退回时命令返回非零，在 `reflow/` 尝试生成不同的排列。新图仍须复核。若功能分组本身有问题或候选耗尽，模型调整 `blocks`，用 `easyboard ebx preview spec.json draft-02 --symbols draft-01/symbol_geometry.json` 重新预排。更换器件时重新读取符号。
4. **通过后写入。** 构建会自动核对记录、图像、规格与实际排版。以下命令适用于已授权绘制的空板，目录换成实际通过的那一轮。整板任务将 `schematic` 换为 `board`。

```sh
easyboard build spec.json --stage schematic --preview draft-01
```

EBX 重算排版并核对预排图像素、逐页记录和当前规格。独立审查由宿主派遣，程序无法证明模型实际看图或独立审查已发生。预排图只表示符号占位，最终文字、标签和接线仍须[逐页核对原生导出图](#原理图图面复核)。[预排复核细节](skills/easyboard/references/ebx.md#预排复核)

#### 分区与标题

`schematic.layout` 默认采用 `zones`。`pages` 会强制每个功能块独占一页。遇到这种规格，预排还会尝试合页，可行时将候选写入 `draft-01/zones/`，保留输入文件。采用合页方案时，将待绘规格中的 `schematic.layout` 改为 `zones` 后再预排。明确要求最多几页时可设 `schematic.maxPages`，超限即报错。`zoneFill` 显示各页分区外框占可用面积的比例，便于发现稀疏页。`schematic.zoneStyle` 只控制外观。两种风格均保留跨页编号、显式备注和逐页视觉复核。

| `zoneStyle` | 分区效果 |
| --- | --- |
| `plain` · 默认，可省略 | 黑色细框、无底色、单行编号和功能名。仅当填写 `subtitle` 时将其附在标题后。 |
| `bluegray` · 按需启用 | 浅蓝灰标题带、深蓝底白字编号、加粗功能名。右侧优先显示指定副标题，其次是主器件型号或本区电源网名。 |

<details>
<summary>展开查看蓝灰分区的规格片段</summary>

以下为 `spec.json` 的局部配置。将 `refs` 换成同一规格中的实际位号。使用 `mainRef` 指定区内主器件，或用 `subtitle` 明确副标题。`notes` 在左下角预留空间，只写有依据的设计说明。

```json
{
  "schematic": {
    "layout": "zones",
    "sheetSize": "A4",
    "zoneStyle": "bluegray"
  },
  "blocks": [
    {
      "name": "输入保护与双路供电",
      "refs": ["J1", "F1", "D3", "D4"],
      "subtitle": "12 V / USB VBUS",
      "notes": ["D3、D4 隔离两路输入，防止倒灌"]
    }
  ]
}
```

[规格格式](skills/easyboard/references/spec-format.md) · [分区与视觉复核](skills/easyboard/references/ebx.md#分区和视觉复核)

</details>

### PCB 布局与物理叠层

普通低密度新板优先 **两层**。先确定板框、安装孔和接口位置，再安排密脚器件与关键回路。允许自动定尺寸时，用 `board.auto` 比较合格方案的面积和飞线长度。已有工程保留确认过的结构约束和层用途。

| 铜层 | 默认安排 | 重点检查 |
| --- | --- | --- |
| 2 层 | 顶层优先走线，底层尽量保留连续地铜 | 关键线下方的回流路径、地铜狭颈 |
| 4 层 | `TOP / GND / PWR / BOTTOM` | L2 地平面连续，L3 实际接入目标电源网，底层关键线避开电源分割 |
| 6 / 8 层 | 按密度、供电和信号要求逐层指定 | 参考面、换层回流和实际压合结构 |

`board.layers` 指定铜层数，`board.stackup` 指定板厂叠层型号，`job.json` 指定层用途和覆铜网络。EBX 按目标比对铜厚、介质厚度及总厚，自定义工单还可核验材料和介电常数。指定参数冲突会拦截写入，缺少目标时报告待核。程序不会重写压合设置。

[布局顺序](skills/easyboard/references/layout-rules.md#放置顺序与复核) · [多层板设计](skills/easyboard/references/hardware/multilayer.md) · [关键回路复核](skills/easyboard/references/physical-review.md)

## 布线与写入

> [!WARNING]
> `easyboard build` 会写入工程。启用 EBX 后，整板构建停在 **PCB 布局**。布线另行规划和写入。`--relayout` 可能清除手工走线、过孔和覆铜，仅用于已明确授权的重排。

**读取快照 → 离线寻路 → 复审方案 → 写入并重开 → 核验实铜**

| 文件 | 用途 |
| --- | --- |
| `spec.json` | 设计规格，记录器件、网络、分区和板层要求。 |
| `before.json` | 指定板的原生快照，记录焊盘、现有走线、过孔和叠层。 |
| `job.json` | 本轮布线范围，指定端点、层用途、线宽、间距、禁区和覆铜。 |
| `patch.json` | EBX 输出的候选路径、未完成连接及受阻信息。 |
| `archive-01/` | 工程备份、写入记录、重开后的 `saved.json` 和 DRC 结果 `inspect.json`。 |

下面的示例适用于有同版规格的本地工程。先关闭占用工程的会话，在工程目录外运行，替换实际路径和板名。输出文件和归档目录使用新名称。

```sh
easyboard ebx snapshot "path/to/demo.eprj3" Board1 before.json
easyboard route before.json job.json patch.json --spec spec.json
```

按项目实际 DRC 设置间距，禁区仅有对象 ID 时另取边界。EBX 支持以下[工单参数](skills/easyboard/references/ebx.md#铜层和自主布线)。

| 需要解决的问题 | 处理方法 |
| --- | --- |
| 密脚或连接器出口受阻 | 在点对点连接中指定 `waypoints`，引导路径经过给定坐标和物理层。 |
| 工程对线、过孔、焊盘的净距要求不同 | 从实际规则填写 `rulesMil`。分类间距和基础间距取较大值，不能用板厂最小值替代工程规则。 |
| 先布的网络占满通道 | 允许改变顺序时设 `retryBlocked: true`。剩余预算内将受阻连接提前重试一次，仅保留改善的方案。 |

先查 `errors`、`remaining` 和 `diagnostics`。`outsideJob` 列出未纳入本轮任务的多端网焊盘，需与全板未连及实际铜层对照。整单共享节点与时间预算。存在未完成连接时禁止写入。`build --stage route` 和 `reroute` 已拦截，不回退到整板自动布线。

<details>
<summary>已完成方案复审并获准写入后，展开查看写入和验收命令</summary>

**旧版命令需要调整。** 整板写入需指定 `--spec` 和 `--review-dir`，把 `runs/example` 换成本次图页验收目录。仅改已有 PCB、未动原理图时，用 `--pcb-only` 替代 `--review-dir runs/example`。更新后请重新取快照。

`apply` 先核对写入范围，整板任务还会复查图页、规格和工程标识。备份工程后，整板任务会重新读取当前原理图的网表和 DRC，对照规格与 PCB 焊盘。写入前再比对实时快照、工单与重算计划。写入为增量操作，重铺可能影响全板。若禁止重铺，只做离线规划。

```sh
easyboard ebx apply "path/to/demo.eprj3" Board1 before.json job.json patch.json archive-01 --spec spec.json --review-dir runs/example --write
easyboard ebx stack archive-01/saved.json job.json --spec spec.json
easyboard ebx verify archive-01/saved.json job.json patch.json --spec spec.json
```

- 用 `minAnnularMil` 指定最小单边孔环。回读核对线宽、通孔类型、钻径、外径和孔环。
- 已有手排位号、局部修线或分批布线的前几批使用 `"silk": "preserve"`。末批可用 `"silk": "auto"` 整理顶面位号。混装板另查底面丝印。
- 原生四层板上，介质层 361 与内铜层 15 可能共用 `zIndex=1001`。仅在完整层序可确认时兼容此情况，厚度和材料仍按目标核对。
- 参考面连续性、控阻差分、等长、盲埋孔和大电流过孔阵列需专项复核。离线布通不能代替实铜、未连和 DRC 验收。

</details>

[工单示例](skills/easyboard/references/ebx.md#铜层和自主布线) · [参数与比较容差](skills/easyboard/references/ebx.md#工单与保存后复核) · [布线指南](skills/easyboard/references/routing-guide.md) · [工程案例](skills/easyboard/references/routing-cases.md)

## 工程验收

**默认简报，按风险加深检查。** 常规任务完成当前阶段全部适用检查。电源、工业接口、关键换料和余量不明的路径做专项核算。高压、大电流、高热、高速和精密模拟等场景进一步核查故障状态与跨模块影响。

对关键路径，记录设计依据、最坏工况、允许限值、实际设计值、剩余余量和需要样机验证的项目。

| 检查时点 | 谁来核查 | 交付证据 |
| --- | --- | --- |
| 每轮设计写入前 | 独立电气子 Agent | 规格或原生网表、符号引脚、修改范围和风险。涉及整页绘图时另看同版分区预览。 |
| 保存并回读后 | 电气、验证子 Agent 分别复审，涉及 PCB 时增加 PCB 角色 | 同版实际图页、网表、布局或实铜、DRC 和缺陷处理结果 |
| 出图后 | 当前主模型逐页看图 | 原生 PNG、逐页观察记录、未核实项 |

宿主无法派遣子 Agent 时，按缺失角色分别自查并标注 **待独立评审**。缺少视觉能力时保留 **待视觉复核**。需要独立签核的项目在签核完成前不得放行。

<details>
<summary>原理图电气核验、视觉复核与只读网表审查</summary>

### 原理图电气核验

构建时自动读取嘉立创原生网表和 [DRC 明细](https://prodocs.lceda.cn/cn/api/reference/pro-api.sch_drc.check_1.html)。如果手工改过连线，想单独复查现有工程与规格是否一致，可在工程外执行下面的命令。检查不会重画原理图，也不要求已经有 PCB。

```sh
easyboard ebx check spec.json check-01
# 有同版构建计划时，额外核对图中命名的信号
easyboard ebx check spec.json check-02 --plan runs/example/ebx-plan.json
```

查看新目录里的 `netlist.enet` 和 `ebx-electrical.json`。先看 `blockers`，引脚漏接、网络合并或拆分、同脚号连接状态冲突、料号不符等问题会阻止后续 PCB 操作。`netlist.connectivityOnly` 列出只核连通性、未核网名的网络。

再看 `drc.status` 和 `details`。即使 DRC 通过，也要单独确认网表与规格一致。

| `drc.status` | 含义与处理 |
| --- | --- |
| `clear` | 本轮原理图 DRC 无错误或警告。 |
| `review` | 有警告，允许继续，交付前逐项核实。 |
| `blocked` | 有错误，先修复再复查。 |
| `unknown` | 明细缺失或无法识别，恢复有效检查后再继续。 |

独立检查只覆盖原理图和规格。整板 `apply` 还要检查 PCB 的位号、料号、焊盘编号和实际接网。仅改既有 PCB 的 `--pcb-only` 不验收原理图，不能用于绕过整板检查。电路功能和选型合理性仍由独立评审确认。

### 原理图图面复核

在构建运行目录中，多页可先看 `overview-*.png`，再按 `ebx-visual.json` 逐页打开原生 PNG。先看图框与阅读顺序，再放大检查标题、备注、位号、密脚和网络标签。在每页 `notes` 记录该页的具体观察。多页图在首条 `pagination` 说明合并评估和保留分页的原因。确认可读才设 `ok=true`。图像变更后重新复核。

```sh
easyboard ebx text "path/to/demo.eprj3" text.json
easyboard ebx audit ebx-plan.json --visual ebx-visual.json
```

`text` 按原生文字锚点估算碰撞，`audit --visual` 要求计划包含原理图 UUID，并核对图页覆盖、记录与本轮导出图片摘要。离线 `draft.json`、预排图和多页总览均不能用于最终验收。程序无法证明模型看过图片，也无法约束另写脚本直接操作编辑器。缺视觉能力时标明待核，不得代填。

### 原生图像复核

原理图通过 [getPngFile](https://prodocs.lceda.cn/cn/api/reference/pro-api.sch_manufacturedata.getpngfile.html) 请求 4096 像素宽的 PNG，多页自动解包。布局完成和 `apply` 保存回读后，EBX 按[嘉立创 CLI 导图接口](https://prodocs.lceda.cn/cn/api/guide/cli.html)缩放到全图并读取目标 PCB 渲染区域，保存为 `pcb-native.png`。无需置顶窗口或截取桌面。渲染图只反映可见内容，内层、网络连通性和 DRC 另行核对。

主模型逐张打开原图。布局和写入目录中，在 `ebx-pcb-visual.json` 写入具体观察，合格后将对应条目的 `ok` 设为 `true`。只需重新取图时，可以把已有板的原理图和 PCB 导出到工程外的新目录，再填写两份视觉记录。

```sh
easyboard ebx audit-images archive-01
easyboard ebx export "path/to/demo.eprj3" Board1 views-01
# 实际看图并填写 views-01 中的 ebx-sch-visual.json 和 ebx-pcb-visual.json
easyboard ebx audit-images views-01
```

`audit-images` 核对文档 UUID、图片摘要和逐图记录。补导不能替代构建时的原理图 `audit`。图像缺失、模糊、宿主无视觉能力时，检查保持待核。导出失败先核对已保存内容，禁止为补图重复写入。

只审 `.enet` 时，从已安装的 `skills/` 上一级目录运行以下命令。将输出放在工程目录外。

```sh
node skills/easyeda-schematic-review/scripts/review.mjs run --source file --netlist design.enet --mode standard --full --out review-run
```

工程审查需按提示逐包复核并用 `--resume --full` 续跑，直至生成 `report.html`。仅在明确要求规则快查或限制 AI 读取时使用 `--mode quick` 或 `--no-ai`。网表无法证明 PCB 走线和装配正确。

</details>

[工程约束](skills/easyboard/references/engineering-rules.md) · [独立评审分工](skills/easyboard/references/design-review.md) · [首版打样检查](skills/easyboard/references/first-board.md) · [硬件参考索引](skills/easyboard/references/hardware/index.md)

## 安装与维护

| 使用范围 | 环境要求 |
| --- | --- |
| 设计与绘图 | Python 3.10+、[上游 EasyBoard](https://github.com/gjjjjjjjjjy/easyboard#快速上手)、带 CLI 的嘉立创 EDA 专业版。Windows 生成启动器建议使用带 pip 的 Python。 |
| 预排复核与写图 | 在 `easyboard ebx doctor` 显示的 Python 环境安装 Pillow。缺少时仍可用 `ebx plan` 离线估算坐标和导出已有工程的原生图页，但原理图和整板构建会被拦截。 |
| 离线网表审查 | Node.js 18+ 和嘉立创格式的 `.enet` 文件。 |
| 直流工作点仿真 | 可选安装 ngspice。缺少时仍可绘图。 |

### 手动安装

把 [`skills/`](skills/) 下六个子目录并列安装到客户端的固定技能目录，保留脚本、参考文件和相对路径。重新加载后确认六个入口均可识别。

<details>
<summary>Windows · 使用 PowerShell 首次安装到 Codex（需要 Git）</summary>

以下脚本仅复制六个 Skill，发现同名目录会在复制前停止。完成后，进入 `$CODEX_HOME` 对应目录（默认 `~/.codex`），继续执行下方的 EBX 启用命令。

```powershell
& {
    $ErrorActionPreference = "Stop"
    git clone https://github.com/im-hxd/jlceda-agent-skills.git
    if ($LASTEXITCODE -ne 0) { throw "克隆失败，请检查网络或已有目录" }
    $homeDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
    $dest = Join-Path $homeDir 'skills'
    $names = 'easyboard','easyboard-schematic','easyboard-layout','easyboard-route','easyeda-cli','easyeda-schematic-review'
    $entries = foreach ($name in $names) {
        $entry = Get-Item -LiteralPath (Join-Path '.\jlceda-agent-skills\skills' $name) -ErrorAction Stop
        if (!(Test-Path -LiteralPath (Join-Path $entry.FullName 'SKILL.md'))) {
            throw "文件不完整，请重新下载 $name"
        }
        $entry
    }
    foreach ($entry in $entries) {
        if (Test-Path -LiteralPath (Join-Path $dest $entry.Name)) {
            throw "已存在 $($entry.Name)，请先备份并处理版本冲突"
        }
    }
    New-Item -Path $dest -ItemType Directory -Force | Out-Null
    foreach ($entry in $entries) {
        Copy-Item -LiteralPath $entry.FullName -Destination $dest -Recurse -ErrorAction Stop
    }
}
```

</details>

**启用 EBX** 时，在实际安装的 `skills/` 目录的上一级运行以下命令。CC Switch 用户通常在 `~/.cc-switch` 执行。不要绑定临时下载目录。

```sh
python skills/easyboard/scripts/ebx_gate.py install
python skills/easyboard/scripts/ebx_gate.py status
easyboard ebx doctor
```

确认输出包含 `[EBX] 命令入口已启用`，并核对脚本、解释器、上游模块和 CLI 路径。安装器先备份启动器并核验 SHA-256，试运行成功后切换入口。上游源码、Python 包和 PATH 保持不变。

<details>
<summary>可选安装 ngspice</summary>

- Windows 从 [ngspice 官网](https://ngspice.sourceforge.io/download.html) 下载 64 位发行包，解压并保留完整目录。EasyBoard 可直接识别 `C:\Spice64\bin\ngspice_con.exe`。自定义目录可用下面的 PowerShell 命令，换成实际路径。
- macOS 用 `brew install ngspice`，Ubuntu / Debian 用 `sudo apt install ngspice`。安装后用 `ngspice -v` 检查版本。

```powershell
$exe = 'C:\Spice64\bin\ngspice_con.exe'
& $exe -v
if ($LASTEXITCODE -eq 0) {
    $env:EASYBOARD_NGSPICE = $exe
    [Environment]::SetEnvironmentVariable('EASYBOARD_NGSPICE', $exe, 'User')
    easyboard ebx doctor
}
```

已有终端或 AI 客户端可能需要重启才能读到新环境变量。用 `easyboard sim spec.json` 验证模型，离线方法见[仿真与外部激励](skills/easyboard/references/ebx.md#仿真与外部激励)。检查实际工作点、模型假设和未覆盖项目。仿真不能替代样机测量。

没有 ngspice 时，构建可估算已知支路的电阻压降、LED 电流及 LDO 功耗。离线 `easyboard sim` 需要同版 `--parts` 和 `--symbols`，只做估算时会返回非零并标记未仿真。

</details>

<details>
<summary>更新、恢复启动器与超时处理</summary>

- **更新六个 Skill**　仓库中执行 `git pull --ff-only`，对比并备份本地定制后同步六个目录，再重新加载。若上游更新覆盖启动器，先查 `status`，需要时重跑 `install`。
- **选择环境**　用 `--entry` 指定启动文件，`--python` 指定安装 EasyBoard 的解释器。只接管自己管理的启动器，安装、检查和卸载均指向同一入口。
- **恢复原版**　移动或删除 Skill 前，在原安装位置执行 `python skills/easyboard/scripts/ebx_gate.py uninstall`。保留备份，确认恢复成功。
- **导入超时**　先核对会话和归档。原会话安全结束后，用 `easyboard ebx recover "path/to/demo.eprj3" Board1 recovery.json` 回读。写入可能已经部分生效，禁止盲目重放。[恢复流程](skills/easyboard/references/ebx.md#图面回读与超时恢复)

</details>

### 开发与回归测试

在仓库根目录，用安装了 EasyBoard 的解释器执行 `python -m unittest discover -s tests`。离线用例覆盖[写图前复核与退回重排](tests/test_preflight.py)、[分区预排与合页](tests/test_pagination.py)、[电气核验与写铜拦截](tests/test_electrical.py)、[工程绑定、后台连接与原生导图](tests/test_runtime.py)、[密脚排版、视觉记录和引导布线](tests/test_flexible.py)、[排版与仿真](tests/test_compact.py)、[原理图样式](tests/test_zone_style.py)、[四层板与布线预算](tests/test_four_layer.py)、[写入验收](tests/test_delivery.py)和[启动器恢复](tests/test_ebx_gate.py)。编辑器中的实际渲染和实铜仍需用目标工程核实。

## 致谢与许可

感谢 [@gjjjjjjjjjy](https://github.com/gjjjjjjjjjy) 开源 [EasyBoard](https://github.com/gjjjjjjjjjy/easyboard)，感谢 EasyEDA 团队提供 [CLI Skill](https://github.com/easyeda/easyeda-cli-skill) 和[原理图审查工具](https://github.com/easyeda/easyeda-schematic-review-skill)。

本项目是由 [@im-hxd](https://github.com/im-hxd) 维护的社区定制版。仓库包含中文 Skill 和 EBX 增强程序，不分发 EasyBoard 后端及 EDA 客户端。

[Apache License 2.0](LICENSE) · [上游来源与改动声明](NOTICE.md)
