# PCB CLI Skill · 嘉立创 EDA 硬件设计

一组面向 Codex 的中文 Skill，覆盖器件选型、原理图、PCB 布局布线和设计审查。适合按阶段修改已有设计，也可以从需求开始做一块新板。

> **感谢 [@gjjjjjjjjjy](https://github.com/gjjjjjjjjjy) 开源 [EasyBoard](https://github.com/gjjjjjjjjjy/easyboard)。** 从选料、编写规格到调用编辑器并回读设计，原作者搭建的工作流是这套 Skill 的基础。也感谢 [EasyEDA 团队](https://github.com/easyeda) 提供 CLI 和原理图审查工具。欢迎访问上游项目，给原作者点一颗 ⭐。

本仓库由 [@im-hxd](https://github.com/im-hxd) 整理和定制，主要调整了工程约束、图纸排版和评审方式。项目由社区维护，与嘉立创官方无隶属关系。

## 第一次画板

[安装到 Codex](#安装到-codex) · [首版检查表](skills/easyboard/references/first-board.md) · [四套公开工程实例](skills/easyboard/references/routing-cases.md)

装好工具后，直接描述希望它做什么。下面这段可以复制到 Codex，替换成自己的用途。

> 用 EasyBoard 做一块桌面温湿度显示板。用手机充电头的 USB-C 口供电，不需要传数据。温湿度模块和小屏我已经买好了，可以发照片。我想自己焊，没有外壳尺寸限制。请帮我选容易买的主控，留好下载和调试接口。先指出会影响接线的问题，其他常规选择你来定。完成整板后告诉我怎么接、怎么烧录、第一次上电测哪里。

有指定外设时，提供正反面照片、完整型号或接线图即可。电机、灯带、继电器等负载还要说明供电和同时工作的数量。只想讨论方案就加一句“先别画图”。已有板子要小改时，说清要改哪一部分、哪些位置必须保留。

**看懂交付结果**

| 结果 | 你可以怎么用 |
| --- | --- |
| 本阶段完成 | 查看当前图纸或设计。若要下单，还需要检查实际生产文件。 |
| 暂缓打样 | 还有影响装配、供电或基本功能的缺陷或未知项。按报告中的位号和说明处理。 |
| 可安排首件打样 | 已检查本版整板和下单包。收到样板后，按给出的测点和预期范围验证，再决定是否扩大数量。 |

希望拿到打样文件时，请说明需要裸板还是代贴元件。裸板核对生产图和钻孔文件，贴装另核物料清单、贴片坐标和不装件。生成文件不会自动下单。

## 设计习惯

- **选料**　优先采用成熟、通用的国产方案。用立创库核对料号、符号和封装，自购默认优先淘宝，用户指定渠道优先。常规绘图不查实时价格和库存。选用嘉立创贴装时再考虑基础库和贴装库存。贴片阻容优先英制 0603（公制 1608），结合耐压、实际功耗、温度降额、直流偏压和装配条件判断。
- **原理图**　优先 A4 横向、单页中文分区。先放电源入口、保护和转换，再按输入 → 调理 → 主控 → 输出排列。拥挤时按功能拆成多张 A4。按[六项排版规范](skills/easyboard/references/layout-rules.md#原理图排版六项规范)统一蓝灰分区标题栏、标题层级、网格留白、水平标签、局部公共地线和备注。具体样式取决于绘图后端支持。
- **PCB**　普通低压板优先好焊、好调试。先固定接口，细长焊盘尽量直出，注意同网密脚和小阻容的热平衡。布线后核对实际回流、连通和设计规则检查（DRC）。外观建议不触发整板重布，高速约束按需启用。
- **独立评审**　整板、原理图、布局和布线每轮设计都自动派遣电气子 Agent 预审。写入并回读后，由电气和验证角色独立复审，涉及 PCB 时加派 PCB 角色。精简模式也保留该流程。宿主无法派遣时会注明待独立评审。[查看分工](skills/easyboard/references/design-review.md)
- **分级评审**　常规任务只报告结果和异常。电源、换料和工业接口专项核算。高压、大电流、高速和精密模拟等关键路径深入检查。只复用仍然有效的依据。

[工程约束与评审判据](skills/easyboard/references/engineering-rules.md) · [设计规格](skills/easyboard/references/spec-format.md) · [布局规则](skills/easyboard/references/layout-rules.md) · [布线指南](skills/easyboard/references/routing-guide.md)

## 选择入口

| Skill | 示例请求 |
| --- | --- |
| [easyboard](skills/easyboard/SKILL.md) | 给 3.3 V 传感器板选阻容，列出立创编号和封装，先不建工程。 |
| [easyboard-schematic](skills/easyboard-schematic/SKILL.md) | 只画 A4 原理图，按信号流分区，保留已有位号。 |
| [easyboard-layout](skills/easyboard-layout/SKILL.md) | 锁定接口和安装孔，只优化电源区的布局。 |
| [easyboard-route](skills/easyboard-route/SKILL.md) | 只调整按键和指示灯走线，保留其他走线和器件位置。 |
| [easyeda-cli](skills/easyeda-cli/SKILL.md) | 用本机嘉立创 EDA CLI 确认版本并列出目标工程中的板。 |
| [easyeda-schematic-review](skills/easyeda-schematic-review/SKILL.md) | 只读快查导出的 .enet 网表，报告异常和覆盖范围。 |

## 安装到 Codex

本仓库包含六个 Skill 及其配套脚本。使用前四个入口实际出图需要另装 [EasyBoard 命令行程序](https://github.com/gjjjjjjjjjy/easyboard#快速上手) 和带 CLI 的嘉立创 EDA 专业版，确保当前环境能找到 `easyboard`。离线审查导出的 `.enet` 需要 Node.js 18 或更高版本。仅读取工程规则可直接浏览 Markdown。

1. 如果已经安装了可用的 `easyboard`，可以沿用。新用户请先按上游说明准备命令行程序及 EDA 客户端，跳过上游同名 Skill 的安装。Windows 用户装好 Git 后，在空目录打开 PowerShell，一次粘贴下面的完整代码。若已有同名 Skill，脚本会在复制前停止。请先备份并确认要替换哪些目录。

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

2. 重新启动 Codex，新建会话。首次使用可以先说“请只检查 EasyBoard 命令和嘉立创 EDA 是否可用，不创建或修改工程”。若提示找不到 `easyboard`，先确认命令行程序所在环境对 Codex 可见。macOS 或 Linux 可将 `skills/` 下六个同级目录放入 `$CODEX_HOME/skills`，默认路径为 `~/.codex/skills`。保留目录之间的相对位置。
3. 更新上游工具后，检查同名 Skill 是否被覆盖。修改已有工程前先备份，整板重排或重布可能清除手工铜线。

**版本说明**　本仓库未打包本地定制的 EasyBoard Python 后端。支持 `schematic.sheetSize` 的版本可以显式指定 A4。上游 [`6221e12` 的排版实现](https://github.com/gjjjjjjjjjy/easyboard/blob/6221e1259ba8598bc1a2f08e512027e21e41c1b8/easyboard/design/sch_layout.py) 使用 A4 图框区域。遇到字段不兼容时，以安装版本支持的规格为准，核实最终图框、分区和导出结果。

## 常见问题

- **只装了 Skill，为什么画不出来？** Skill 提供规则和工具调用说明。实际绘图还依赖本机 EasyBoard 和嘉立创 EDA 客户端。先确认当前是否能找到两者，再检查目标板及会话。
- **我只有原理图，可以直接判断能不能打样吗？** 原理图能检查连接意图，不能确认 PCB 的实际焊盘、板框、孔位和布线。只读快查也不能覆盖这些项目。
- **怎么减少返工？** 从同一个工程继续，改版后核对本版位号、接口和生产文件。不要把旧版贴片坐标与新版板子混用。已有布局时明确哪些内容要锁定，避免无意整板重排。

## 评审范围与许可

规则快查只覆盖工具实际检查的项目。投板前仍需复核关键电路、封装引脚、板厂工艺和实物验证项。这个发布包未进行出图或板级验证。

采用 [Apache License 2.0](LICENSE)。上游来源、保留的许可证与改动范围见 [NOTICE.md](NOTICE.md)。
