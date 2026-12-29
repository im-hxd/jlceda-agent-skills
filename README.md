# PCB CLI Skill · 嘉立创 EDA 专业版

面向 Codex 的六个中文 Skill，基于 EasyBoard 和嘉立创 EDA 专业版内置 CLI。适用于 MCU 控制板、传感器板、电源及接口小板，支持从需求生成整板，也可以只处理原理图、布局、布线或网表审查。

[AI 安装](#让-ai-帮你安装) · [手动安装与更新](#安装与更新) · [工程约束](skills/easyboard/references/engineering-rules.md) · [规格格式](skills/easyboard/references/spec-format.md) · [布线案例](skills/easyboard/references/routing-cases.md)

> 感谢 [@gjjjjjjjjjy](https://github.com/gjjjjjjjjjy) 开源 [EasyBoard](https://github.com/gjjjjjjjjjy/easyboard)，以及 EasyEDA 团队提供的 [CLI Skill](https://github.com/easyeda/easyeda-cli-skill) 和 [原理图审查工具](https://github.com/easyeda/easyeda-schematic-review-skill)。本仓库由 [@im-hxd](https://github.com/im-hxd) 维护，主要定制了选型、排版、布局布线和独立评审规则。

## 让 AI 帮你安装

复制下面这段话，发给能操作你电脑的 Codex 或其他 AI 助手。

```text
请帮我把 https://github.com/im-hxd/pcb_cli_skill 里的 6 个 Skill 安装到本机 Codex。

从 main 分支下载仓库，把 skills/ 下的 6 个目录完整、并列地复制到 $CODEX_HOME/skills/。
如果没有设置 CODEX_HOME，就用 ~/.codex/skills/。保留各目录里的脚本和参考文件。
遇到同名 Skill，内容相同就跳过，有差异就先说明，等我确认后再备份并替换。不要改动其他 Skill。

安装后检查每个目录的 SKILL.md，告诉我安装位置、结果和如何加载。
顺便检查绘图用的 EasyBoard 和嘉立创 EDA 专业版 CLI，以及离线网表审查用的 Node.js 18+。
缺少依赖时给出安装建议即可，不要额外安装软件或修改 EDA 工程。
```

安装完成后，重启 Codex 并新建会话。依赖说明和手动安装步骤见[安装与更新](#安装与更新)。

## 按任务调用

在 Codex 中用 `$技能名` 指定入口。修改已有工程时，建议带上工程名、板名、目标位号或网络，以及需要保留的对象。

| 入口 | 示例 |
| --- | --- |
| [`$easyboard`](skills/easyboard/SKILL.md) | 设计一块双层 RS-485 转接板，USB-C 仅供电，3.3 V UART，120 Ω 终端可选，预留收发方向控制。 |
| [`$easyboard-schematic`](skills/easyboard-schematic/SKILL.md) | 只改电源输入保护，保留位号和 A4 分区，列出待同步到 PCB 的变更。 |
| [`$easyboard-layout`](skills/easyboard-layout/SKILL.md) | 锁定板框、安装孔和接插件，优化两路采样前端，检查端子操作空间。 |
| [`$easyboard-route`](skills/easyboard-route/SKILL.md) | 保留摆位和其余手工铜，只调整 U3 的反馈线，复核 SW 节点及回流。 |
| [`$easyeda-cli`](skills/easyeda-cli/SKILL.md) | 检查本机 CLI 版本，列出指定工程的板和图页，不写入。 |
| [`$easyeda-schematic-review`](skills/easyeda-schematic-review/SKILL.md) | 只读检查 `design.enet`，汇总严重问题数量和检查范围。 |

**已有工程**　先备份。EasyBoard 的 `--relayout` 可能清除手工走线、过孔和覆铜。局部修改应先确认命令的实际写入范围，无法限定时需说明影响。单阶段任务不自动推进后续阶段。

## 默认设计规则

| 环节 | 主要约束 |
| --- | --- |
| [选型](skills/easyboard/references/engineering-rules.md#选型) | 优先成熟、通用的国产方案。贴片阻容优先英制 0603，核对降额和有效容量。立创库用于核对料号、符号和封装，自购优先淘宝，嘉立创贴装另核库别及库存。 |
| [原理图](skills/easyboard/references/layout-rules.md#原理图排版六项规范) | A4 横向单页优先。先排电源入口、保护和转换，再沿输入、调理、主控、输出分区。统一蓝灰标题栏、编号和标注，同区相邻同网地脚优先共用短地线。 |
| [PCB 布局](skills/easyboard/references/layout-rules.md#放置顺序与复核) | 先定结构和接口，再放密脚器件及关键外围。重复通道核对针序和极性，兼顾热源、测温位置、探针及返修空间。 |
| [PCB 布线](skills/easyboard/references/routing-guide.md#普通-mcu-板布线偏好) | 优先短直和 45° 转角，细长焊盘沿长轴直出。核对去耦完整回路、电源瓶颈和铺铜后孔阵列对回流的影响。按具体网络启用阻抗、等长和端接约束。 |

## 评审与交付

实际设计每轮写入前由电气子 Agent 预审，写入后根据同版网表和实际铜层，由电气、验证及适用的 PCB 角色独立复审。默认精简汇报，局部改动只追受影响的路径。宿主不支持派遣时，注明待独立评审。

网表快查、PCB DRC 和样机验证分别给出结论。打样文件按需导出，核对同版 Gerber、钻孔及适用的 BOM、贴片坐标和不装件。不会自动提交订单。

[评审分工](skills/easyboard/references/design-review.md) · [首版打样检查](skills/easyboard/references/first-board.md) · [关键回路复核](skills/easyboard/references/physical-review.md) · [硬件参考索引](skills/easyboard/references/hardware/index.md)

## 安装与更新

- **设计与绘图**　安装带 CLI 的嘉立创 EDA 专业版，按 [EasyBoard 上游说明](https://github.com/gjjjjjjjjjy/easyboard#快速上手) 安装命令行程序，确保 Codex 会话能找到 `easyboard`。同名 Skill 使用本仓库版本。
- **离线网表审查**　需要 Node.js 18+ 和嘉立创格式的 `.enet` 文件。
- **安装目录**　将本仓库 `skills/` 下的六个目录并列复制到 `$CODEX_HOME/skills/`，默认是 `~/.codex/skills/`。重启 Codex 后新建会话。

<details>
<summary>Windows PowerShell 首次安装（需要 Git，遇到同名目录时停止）</summary>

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

**更新**　在仓库目录执行 `git pull --ff-only`，对比本地定制后重新复制相关 Skill。上游工具若重装了同名 Skill，请确认实际加载的版本。

**兼容性**　本仓库包含 Skill 文档和配套脚本，不含 EasyBoard Python 后端。`schematic.sheetSize`、图形样式和局部编辑能力取决于所装版本，交付以保存后的图框、网表及 PCB 回读为准。

## 许可

[Apache License 2.0](LICENSE) · [上游来源与改动声明](NOTICE.md)
