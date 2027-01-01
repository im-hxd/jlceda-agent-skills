---
name: easyeda-cli
description: >-
  通过嘉立创 EDA 专业版 / EasyEDA Pro 的 lceda-pro 或 easyeda-pro CLI 检测客户端、查询 API、
  管理会话、按指定范围读写工程或导出网表、BOM、Gerber 等。适用于明确的编辑器操作和 Source API 任务。
  电路设计由 EasyBoard 对应阶段统筹，独立网表审查使用 easyeda-schematic-review。
---

# 嘉立创 EDA 专业版 CLI

优先经 [EBX 识别工程并后台连接](../easyboard/references/session.md)。独立 CLI 需连接先用 `easyboard ebx ready`。看图走[原生导出](../easyboard/references/ebx.md#原生图像与会话)，不置顶、不截桌面。

只执行请求涉及的操作。诊断、查询与导出保持只读。设计写入遵守[共用规则](../easyboard/references/engineering-rules.md#六个入口共用规则)及独立预审、复审，复用上层同轮检查。局改限定到已确认的对象，整页绘制和增量写铜走 [EBX](../easyboard/references/ebx.md)。不绕过审查、清板或回退自动布线。

- 首次调用前按[检测与会话](references/runtime.md)核对专业版可执行文件、运行模式、版本及目标归属。仅查所需的本机 `--help`、`doc api` 或 `doc format`，不擅自更新工具。
- 按[操作参考](references/cli-operations.md)选择具体接口。核对工程路径、板或页 UUID、写入范围和备份。只关闭自己创建的会话，不直接改同步中的工程文件。
- 核实命令及内部返回值。等待持久化，一致后回读真实对象和导出文件。使用 Source API 时核对[执行规则](references/runtime.md#execution-rules)。超时先查会话与实际保存状态，禁止盲目重放。

<!-- Modified for im-hxd/jlceda-agent-skills. See NOTICE.md for upstream credits and changes. -->
