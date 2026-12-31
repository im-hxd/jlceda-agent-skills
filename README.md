# PCB CLI Skill · 嘉立创 EDA 专业版

本仓库提供六个中文 Skill，可供支持 `SKILL.md` 的 AI 工具使用。绘图依赖 EasyBoard 和嘉立创 EDA 专业版内置 CLI。适用于 MCU 控制板、传感器板、电源及接口小板，支持从需求生成整板，也可以只处理原理图、布局、布线或网表审查。

[AI 安装](#让-ai-帮你安装) · [默认设计规则](#默认设计规则) · [EBX 增强程序](#ebx-增强程序) · [按任务调用](#按任务调用) · [评审与交付](#评审与交付) · [手动安装与更新](#安装与更新) · [工程约束](skills/easyboard/references/engineering-rules.md) · [规格格式](skills/easyboard/references/spec-format.md) · [布线案例](skills/easyboard/references/routing-cases.md)

> 感谢 [@gjjjjjjjjjy](https://github.com/gjjjjjjjjjy) 开源 [EasyBoard](https://github.com/gjjjjjjjjjy/easyboard)，以及 EasyEDA 团队提供的 [CLI Skill](https://github.com/easyeda/easyeda-cli-skill) 和 [原理图审查工具](https://github.com/easyeda/easyeda-schematic-review-skill)。本仓库由 [@im-hxd](https://github.com/im-hxd) 维护，主要定制了选型、排版、布局布线和独立评审规则。

## 让 AI 帮你安装

复制下面这段话，发给你正在用的 AI 助手。

```text
请为我当前使用的 AI 工具安装 https://github.com/im-hxd/pcb_cli_skill 里的 6 个 Skill。

先确认当前工具支持的 Skill 格式、安装方式和作用范围。优先安装到当前用户，无法确定目标工具时先问我。
如果你不能操作本机，或工具不支持直接安装，请给出适合我当前环境的手动步骤或按需读取 SKILL.md 的方法。

能直接安装时，从 main 分支的 skills/ 安装全部 6 个目录，保留脚本、参考文件和相对路径。
同名且内容相同的跳过。有差异时先说明，经我确认后再备份替换。不要改动其他 Skill 或 EDA 工程。

完成后告诉我安装位置、识别结果和重新加载方法，给一个调用示例。无法验证的请标明。
从安装后的稳定目录运行 python <easyboard目录>/scripts/ebx_gate.py install，为当前用户的 easyboard 命令启用 EBX，保留原版备份。只处理本用户的 EasyBoard 启动器，不动共享环境。已接管同一份 Skill 时仅核验。
在当前 AI 实际使用的终端运行同一脚本的 status 和 easyboard ebx doctor，报告命令路径、EBX 路径、解释器、上游模块和恢复方法。路径不一致或未接管时说明原因，不能宣称已启用。不要为验证安装而创建或修改 EDA 工程。
检查绘图所需的 EasyBoard 和嘉立创 EDA 专业版 CLI，以及离线网表审查所需的 Node.js 18+。
以上必需依赖缺失时给出安装建议。
另检查可选的 ngspice。已有可用版本就复用。缺少时让我选择安装或跳过，跳过不影响绘图。选安装时从官方发行包或系统包管理器安装，确保 EasyBoard 能找到控制台程序，并用临时电路验证，报告结果。
```

### 可选安装 ngspice

没有 ngspice 时，构建自动估算已知支路的电阻压降、LED 电流和 LDO 功耗，并记录假设与未核项目。`easyboard sim` 离线估算需提供 `--parts` 和同版 `--symbols`，未实际仿真会返回非零。

用于直流工作点仿真。运行 `easyboard ebx doctor` 查看 EasyBoard 实际找到的程序。缺少时仍可画图，报告应标明跳过仿真。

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

## 默认设计规则

**未指定层数时，普通低密度新板优先用两层。** 两层无法满足器件扇出、供电或回流要求时，按实际需求增加层数并说明原因。已有板保留已确认的层数和层用途。

| [PCB 层数](skills/easyboard/references/hardware/multilayer.md) | 设计规则 |
| --- | --- |
| 两层 | 顶层优先走线，底层尽量保留连续地铜。检查关键线下方的回流路径。 |
| 四层 | 默认自上而下为 `TOP / GND / PWR / BOTTOM`。L2 保持连续地，L3 按实际电源网和馈电点铺铜。底层关键线避开电源分割。 |
| 六层、八层 | 仅在密度、供电或信号完整性有明确需求时采用。逐层指定用途，核对信号参考面和换层回流。 |

在 `spec.json` 中用 `board.layers` 指定铜层数，在 [EBX 工单](skills/easyboard/references/ebx.md#铜层和自主布线)中指定物理层序、网络和覆铜区域。保存重开后逐层核对实铜，尤其要确认四层板的 L3 接入了目标电源网。

| 环节 | 主要约束 |
| --- | --- |
| [选型](skills/easyboard/references/engineering-rules.md#选型) | 优先成熟、通用的国产方案。贴片阻容优先英制 0603，核对降额和有效容量。立创库用于核对料号、符号和封装，自购优先淘宝，嘉立创贴装另核库别及库存。 |
| [原理图](skills/easyboard/references/layout-rules.md#原理图排版六项规范) | A4 横向单页紧凑分区优先。密脚电源符号按组避让，必要时阶梯引出。先排电源入口、保护和转换，再沿输入、调理、主控、输出分区。统一蓝灰标题栏、编号和标注，同区相邻同网地脚优先共用短地线。先调整分组和换行，仍拥挤再按功能拆成多张 A4。 |
| [PCB 布局](skills/easyboard/references/layout-rules.md#放置顺序与复核) | 默认紧凑布局。无固定尺寸用 `board.auto: true`，比较合格方案的面积和飞线长度。固定板框保持原尺寸。先定结构和接口，再放密脚器件及关键外围。重复通道核对针序和极性，兼顾热源、测温位置、探针及返修空间。 |
| [PCB 布线](skills/easyboard/references/routing-guide.md#普通-mcu-板布线偏好) | 统一用 EBX 自主布线，直线优先，转向用 45° 倒角。先布电源和关键回路，再分组补齐普通网络。受阻时定位未连端点和通道，禁止回退到整板自动布线。 |

## EBX 增强程序

六个 Skill 共用 [EBX](skills/easyboard/scripts/ebx.py)。**启用一次，之后直接说设计需求即可。** Gemini、Claude、Codex 或普通终端只要调用同一个 `easyboard`，都会经过 [EBX 命令入口](skills/easyboard/scripts/ebx_cli.py)。上游 EasyBoard 继续负责器件库、工程管理和原生接口。

### 紧凑排版、叠层与自主布线

| 阶段 | 默认行为与验收 |
| --- | --- |
| 原理图 | A4 横向单页优先。尝试独立电容转向、分区组合与二维空位回填，避开标题栏。放不下才按功能分页。保存后用 `easyboard ebx text PROJECT.eprj3 text.json` 查位号、型号、引脚和网络标签。文字框按原生坐标估算，疑点对照逐页 PNG 复核。 |
| 物理叠层 | 依次核对物理层序、角色和实际填铜。有规格时在 `route / apply / stack / verify` 均带 `--spec spec.json`。按板厂型号比对铜厚、介质和总厚，也支持自定义材料与介电常数。指定参数冲突会拦截写入，缺目标报待核，不改压合设置。 |
| 自主布线 | 整单共享 `nodes` 节点额度和 `seconds` 时限，复杂连接可按需使用剩余预算。保留 45° 寻路、反向重试和共线去重。受阻时看 `diagnostics` 和 `remaining`。未完成不写板，不回退整板自动布线。用 `minAnnularMil` 指定最小孔环，回读查通孔类型、钻径、外径与孔环。 |
| 丝印与 DRC | 空白布线起步默认规划顶面位号，分批时末批填 `"silk":"auto"`。已有铜线、局部修线或手排位号用 `"silk":"preserve"`。写后保存重开并复核 DRC，混装板底面另查。 |
| 异常恢复 | 导入超时先确认原会话已安全结束，用 `easyboard ebx recover PROJECT.eprj3 BOARD recovery.json` 可见回读，避免重复导入。 |

**原生四层板兼容**　嘉立创 EDA 专业版中，介质层 361 与内铜层 15 可能共用 `zIndex=1001`。EBX 在完整层序可确认时按介质在前解析并提示，其他重复层序仍会拦截。板厂型号、逐层厚度及材料参数的校验保持不变。离线布通后仍须带同版规格核验叠层。[四层板回归测试](tests/test_four_layer.py)覆盖层序冲突、压合参数不符、49 条连接共享预算和超时。

升级后重新抓取快照、生成工单计划并复审。六个入口共用[工程规则](skills/easyboard/references/engineering-rules.md#六个入口共用规则)，保留每轮电气预审与写后独立复审。EBX 对上游接口做兼容性检查，不覆盖 EasyBoard 源码。[工单字段、比较容差与适用范围](skills/easyboard/references/ebx.md#工单与保存后复核) · [专项回归用例](tests/test_delivery.py)

### 固定分区样式与模型看图

新建原理图或获准整页重排时，EBX 统一绘制蓝灰细框、浅蓝灰标题带、深蓝底白字编号、加粗功能名和右对齐副标题。跨页连续编号，备注在左下角留位。上游 EasyBoard 保持原样，局部改图不会强制重排。

`blocks` 只需原有的 `name` 和 `refs`。右侧默认取主器件型号或本区电源网名。可用 `mainRef` 指定本区的主器件，或直接提供核实过的 `subtitle`。`notes` 只填有依据的设计说明。

```json
{"name":"输入保护与双路供电","refs":["J1","F1","D3","D4"],"subtitle":"12 V / USB VBUS","notes":["D3、D4 隔离两路输入，防止倒灌"]}
```

**排完图后，当前 AI 需亲自查看每页原生 PNG。** 构建完成后在运行目录读取 `ebx-plan.json` 和 `ebx-visual.json`。先看整页，再放大检查标题、备注、引脚和标签。逐页填写观察记录，通过后运行 `easyboard ebx audit ebx-plan.json --visual ebx-visual.json`。图片变更后重新复核。没有视觉工具时保持待核，程序不会自动代签或调用外部视觉服务。[复核流程](skills/easyboard/references/ebx.md#分区和视觉复核) · [离线样式测试](tests/test_zone_style.py)

### 一次启用与恢复

先安装上游和六个 Skill。以下命令在**实际安装的 skills 目录的上一级**执行。CC Switch 用户可在 `~/.cc-switch` 下执行。不要绑定临时下载目录。使用 Python 3.10+，Windows 生成入口需要带 pip 的 Python。

```sh
python skills/easyboard/scripts/ebx_gate.py install
python skills/easyboard/scripts/ebx_gate.py status
easyboard ebx doctor
```

看到 `[EBX] 命令入口已启用` 和预期脚本路径即接管成功。安装器备份当前用户的 Python 控制台启动文件并校验 SHA-256，试运行通过后切换入口。保留上游源码、包和解释器，不改 PATH。可用 `--entry` 指定实际启动文件，用 `--python` 指定 EasyBoard 解释器。遇到符号链接请核对链接目标，只接管自己管理的启动文件。

| 常用命令 | 接管后的行为 |
| --- | --- |
| `easyboard build spec.json --decide agent`、`plan-pages` | 用 EBX 排版和检查。整板构建只到布局。仅布局用 `--stage layout`，不重排原理图。 |
| `easyboard plan` | 只比较摆位。原版 `--stage all` 也会限制为 placement。 |
| `easyboard route before.json job.json patch.json` | 调用 EBX 离线规划，按工单核对叠层。写铜另走 `easyboard ebx apply ... --write`。 |
| `build --stage route`、`reroute` | 在启动编辑器前拒绝，返回非零并提示准备快照和工单。 |
| `easyboard sim` 和构建内仿真 | 按同版符号核对双脚 LED 的 A/K。外部输入需要显式写 `netProps.IN1.simVoltageV`，源内阻可用 `simResistanceOhm` 指定。 |
| 查料、审查、网表等 | 保留上游解析和输出。增强命令见 `easyboard ebx --help`。 |

**范围与恢复**　接管对使用该启动文件的所有调用者生效。另一个环境的同名命令、`python -m easyboard`、直接调用 Python API 或 EDA 原生 CLI 均不经过此入口。仅复制 Skill 不会改动命令。移动或删除 Skill 前，运行 `python skills/easyboard/scripts/ebx_gate.py uninstall` 恢复原启动器。重装上游后先查 `status`，若原版覆盖入口，再运行 `install`。安装或回读异常时保留备份和错误信息。

[运行命令、工单示例与能力边界](skills/easyboard/references/ebx.md) · [离线回归用例](tests/test_ebx.py) · [紧凑排版、布局及仿真测试](tests/test_compact.py)

`build` 会执行上游工程写入，整板模式停在布局阶段。铜线与覆铜按 `snapshot → route → apply --write → verify` 单独处理。已有错误覆铜不会被静默覆盖。图面估算、候选路径和 DRC 仍需结合真实渲染、平面连续性、时序及载流复核。整板交付前核实实际铜层、未连、DRC 和独立复审结果。

## 按任务调用

按工具支持的方式选择下表中的 Skill，或直接描述任务。若工具只能读取文件，可将仓库加入工作区，并参考这个例子。

> 请读取 `skills/easyboard-layout/SKILL.md` 和它引用的布局规则，根据我提供的 PCB 分层截图检查去耦电容和回流路径。只列问题和需要补充的资料。

| 入口 | 示例 |
| --- | --- |
| [`easyboard`](skills/easyboard/SKILL.md) | 设计一块双层 RS-485 转接板，USB-C 仅供电，3.3 V UART，120 Ω 终端可选，预留收发方向控制。 |
| [`easyboard-schematic`](skills/easyboard-schematic/SKILL.md) | 只改电源输入保护，保留位号和 A4 分区，列出待同步到 PCB 的变更。 |
| [`easyboard-layout`](skills/easyboard-layout/SKILL.md) | 锁定板框、安装孔和接插件，优化两路采样前端，检查端子操作空间。 |
| [`easyboard-route`](skills/easyboard-route/SKILL.md) | 保留摆位和其余手工铜，只调整 U3 的反馈线，复核 SW 节点及回流。 |
| [`easyeda-cli`](skills/easyeda-cli/SKILL.md) | 检查本机 CLI 版本，列出指定工程的板和图页，不写入。 |
| [`easyeda-schematic-review`](skills/easyeda-schematic-review/SKILL.md) | 离线审查 `design.enet`，重点核对供电、启动脚和接口电平。完整检查，只汇报关键问题和证据缺口。 |

**修改已有工程时**，请指明工程、板名、目标位号或网络，以及需要保留的对象。写入前保留可恢复的版本，保存后回读实际差异。

- 只改原理图时保留原图框，列出待同步到 PCB 的变化。只做布局时停在布局阶段。只做布线时保留板框和器件位置。
- 局部改线不调用全网 `reroute` 或整阶段 `build`。没有 `spec.json` 时，可用原生工程和变更清单核对。工具无法限定写入范围时，先说明影响并暂停相关写入。
- `--relayout` 可能清除手工走线、过孔和覆铜，仅用于已授权的整板或布局重排。

## 评审与交付

**默认简报，检查深度按风险决定。** 例如，只改一个反馈电阻，也要核算输出电压和下游器件余量。要求“只说重点”不会减少检查项或独立评审角色。

| [评审等级](skills/easyboard/references/engineering-rules.md#分级评审) | 典型场景 | 核查内容 |
| --- | --- | --- |
| 常规 | 成熟电路、排版、一般布局布线 | 完成本阶段全部适用检查，核对实际图页、网表、布局或最终铜层及相应规则。 |
| 专项 | 电源转换、工业接口、关键换料、余量不明 | 追加手册核对与最坏工况计算，追查受影响的上下游和相邻网络。 |
| 深度 | 高压、大电流、高热、高速、精密模拟、安全相关设计 | 进一步核查故障状态、跨模块影响和验证缺口。 |

专项和深度评审的关键设计应能回答六个问题。依据是什么？最坏工况是什么？允许限值是多少？实际设计值是多少？还剩多少余量？哪些结论需要实测？

### 设计写入与独立复审

整板、单阶段、原生 CLI 局改和返修遵循同一流程。每轮写入前由电气子 Agent 预审。保存并回读后，电气和验证子 Agent 分别复审同版证据，涉及 PCB 时再由 PCB 子 Agent 核查实物布局或铜层。发现缺陷后按原工况复核修订结果。

宿主无法派遣子 Agent 时，主 Agent 按缺失角色逐项自查，标明原因和**待独立评审**。项目要求独立签核时，未完成签核不得放行。

### 只读网表审查

默认使用 `--mode standard --full`，逐包完成工程审查，续跑时保留 `--full`。离线 `.enet` 也能做工程分析。明确要求规则快查、只统计数量或限制 AI 读取时，使用 `--mode quick` 或 `--no-ai`。报告注明实际覆盖的图页、网络和未核实项。

网表审查、PCB DRC 和样机实测分别给出结论。打样文件按需导出，核对同版 Gerber、钻孔及适用的 BOM、贴片坐标和不装件。不会自动提交订单。

[评审分工](skills/easyboard/references/design-review.md) · [首版打样检查](skills/easyboard/references/first-board.md) · [关键回路复核](skills/easyboard/references/physical-review.md) · [硬件参考索引](skills/easyboard/references/hardware/index.md)

## 安装与更新

- **设计与绘图**　安装带 CLI 的嘉立创 EDA 专业版，按 [EasyBoard 上游说明](https://github.com/gjjjjjjjjjy/easyboard#快速上手) 安装命令行程序，确保 AI 助手能在运行环境中调用 `easyboard`。同名 Skill 使用本仓库版本。
- **离线网表审查**　需要 Node.js 18+ 和嘉立创格式的 `.enet` 文件。
- **手动安装**　按当前工具的说明导入 `skills/` 下的六个 Skill。支持目录安装时，将六个子目录并列放入工具指定的用户级或项目级技能目录，保留各自的 `SKILL.md`、脚本和参考文件。重新加载后检查技能列表，再按[一次启用与恢复](#一次启用与恢复)接管命令。
- **Codex 示例**　安装到 `$CODEX_HOME/skills/`，默认是 `~/.codex/skills/`。重启 Codex 后新建会话，用 `$easyboard` 等名称调用。

<details>
<summary>Codex 首次安装 · Windows PowerShell（需要 Git，遇到同名目录时停止）</summary>

```powershell
& {
    $ErrorActionPreference = "Stop"
    git clone https://github.com/im-hxd/pcb_cli_skill.git
    if ($LASTEXITCODE -ne 0) { throw "克隆失败，请检查网络或已有目录" }
    $homeDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
    $dest = Join-Path $homeDir 'skills'
    $names = 'easyboard','easyboard-schematic','easyboard-layout','easyboard-route','easyeda-cli','easyeda-schematic-review'
    $entries = foreach ($name in $names) {
        $entry = Get-Item -LiteralPath (Join-Path '.\pcb_cli_skill\skills' $name) -ErrorAction Stop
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

**更新**　日常绘图只做本地环境检测。需要更新时，在仓库目录执行 `git pull --ff-only`，对比并备份本地定制后，同步更新六个 Skill 并重新加载，避免入口和共享规则版本不一致。上游工具若重装了同名 Skill，请确认实际加载的版本。

**兼容性**　本仓库包含 Skill 文档和独立增强程序，不分发 EasyBoard 后端。升级后先运行 EBX 的 `doctor`，再用安装了 EasyBoard 的解释器在仓库根目录运行 `python -m unittest discover -s tests`。`schematic.sheetSize`、图形样式和局部编辑能力取决于所装版本，交付以保存后的图框、网表及 PCB 回读为准。

## 许可

[Apache License 2.0](LICENSE) · [上游来源与改动声明](NOTICE.md)
