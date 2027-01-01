# 客户端与会话

## Detect the installation (required before using the editor CLI)

只改规则和文档时跳过。每次新会话首次调用原生 CLI 前运行本 Skill 的本地检测脚本，用实际 Skill 路径替换占位符。日常绘图跳过 Skill 更新查询，只有用户要求检查上游时才去掉跳过参数。禁止自动安装或覆盖本地定制。

- Windows 用 `powershell -NoProfile -ExecutionPolicy Bypass -File "<skill-dir>\scripts\detect-easyeda-cli.ps1" -SkipSkillCheck`。
- macOS 和 Linux 用 `bash "<skill-dir>/scripts/detect-easyeda-cli.sh" --skip-skill-check`。

读取 `ok`、`version`、`cliCapable`、`ambiguous`、`warnings` 和 `executable`。仅使用检测确认的专业版可执行文件绝对路径，后文命令名统一替换为此路径。已指定客户端或已确认归属的会话沿用该客户端。多版本且无法确认目标时才询问，禁止混用会话。未找到可用客户端或版本低于 4.1.70 时暂停相关调用，说明缺失条件。不自行下载、安装或升级。

### Confirm the running environment and run mode

File detection proves the client is installed, not that an editor is running.
Before acting on a project, probe the local bridge and read the run mode:

```bash
"<executable>" doctor
"<executable>" mode query

```

`doctor` returns the usual JSON envelope. Important fields under `value`:

| Field | Meaning |
| --- | --- |
| `endpoint` | Local endpoint id; never hardcode it |
| `connected` | `true` only while an editor window is running |
| `bridgeVersion` | Version of the running bridge; `null` when disconnected |
| `versionMatch` | Whether the CLI and bridge versions match |
| `resultChannel` | Implementation detail; usually `null` |

The detector's `--doctor` mode returns a normalized `doctor` object with
`ok`, `connected`, `endpoint`, `bridgeVersion`, and `raw` at its top level.

- `connected:false` → use `easyboard ebx ready` for a bounded background connection attempt. Keep sessions headless. Check login, version and permissions if the connection fails. Do not restart, switch mode or force a window to the foreground.
- `versionMatch:false` → ask the user to restart the editor; if it persists,
  upgrade the client so the CLI and bridge versions agree.
- A successful `doctor` does **not** mean a project is open. Use `session list`
  to see sessions, their `origin` (`cli`/`user`), and project paths.

`mode query` returns `{ "mode": "ONLINE" | "OFFLINE" | "HALF_OFFLINE" }`:

| Mode | Meaning |
| --- | --- |
| `ONLINE` | Online mode; cannot be switched to another mode |
| `HALF_OFFLINE` | Half-offline; online services may be available, local files are used |
| `OFFLINE` | Fully offline; assume no cloud/team services |

- `mode switch --target offline|half_offline` changes the mode immediately,
  globally for every window, and persists it to `config.json`. It does not
  restart the editor or reload windows; in-flight invocations keep running.
- `ONLINE` can be neither a switch target nor switched away from.
- The **browser edition** of EasyEDA has no CLI at all. The **desktop client**
  supports the CLI in all three run modes; do not confuse the browser edition
  with desktop ONLINE mode.
- To read the editor runtime version, use `eda.sys_Environment.getEditorCurrentVersion()`
  in an `invoke`; `mode query` is the authoritative source for the run mode and
  works without an open project or session.

### Editor runtime version and write scope

| What | How |
| --- | --- |
| CLI/client version | `--help` header (`EasyEDA Pro 4.1.x.abcdef01`), or the detector's `version` |
| Build id | The `version` file inside `installDir`, or the detector's `buildId` |
| Bridge version | `doctor` → `value.bridgeVersion`; check `versionMatch` at the same time |
| Editor runtime version | `eda.sys_Environment.getEditorCurrentVersion()` via `invoke` |

Inside a session, confirm the runtime version and (as a cross-check) the
environment flags:

```javascript
return {
  version: eda.sys_Environment.getEditorCurrentVersion(),
  isClient: eda.sys_Environment.isClient(),
  isHalfOfflineMode: eda.sys_Environment.isHalfOfflineMode()
};
```

- `isClient()` should be `true` for the desktop client; `false` indicates a
  browser/web environment.
- `isHalfOfflineMode()` is a runtime cross-check; when it is `true`, do not
  assume team libraries or cloud storage are available. `mode query` remains
  the authoritative run-mode source.
- Record the version; later command/API conclusions apply only to that version.

In half-offline/offline mode the client data directory is:

```text
%USERPROFILE%\Documents\EasyEDA-Pro      (Windows, international edition)
%USERPROFILE%\Documents\LCEDA-Pro        (Windows, mainland edition)
```

`config.json` in that directory lists project roots under `APP_PROJECT_DIR`.
The `SYS_FileSystem` APIs can read and write **only inside those roots and their
subdirectories**. Query them at runtime instead of hardcoding paths:

```javascript
return {
  projects: await eda.sys_FileSystem.getProjectsPaths(),
  eda: await eda.sys_FileSystem.getEdaPath(),
  libraries: await eda.sys_FileSystem.getLibrariesPaths()
};
```

- Write exports under `projects/<project>/`; confirm the target with the user
  before writing.
- `saveFileToFileSystem(uri, fileData, fileName?)`: the current help exposes
  three parameters. A `uri` ending in `/` means a directory (then `fileName`
  names the file); otherwise `uri` is the full file name and `fileName` is
  ignored. It returns a boolean; there is **no `force` parameter** in current
  builds — if overwrite matters, check the result and delete the existing file
  first. Older examples that pass a fourth `force` argument may not match the
  installed version.
- `.eprj3` is a folder project with **two-way sync**: editor saves land on disk
  immediately, and direct disk edits are reloaded by the editor. Always verify
  files on disk after saving.


## Hard facts

| Fact | Description |
| --- | --- |
| Product | Only the **desktop client** supports the CLI (v4.1.70+); the browser edition does not. Desktop ONLINE, HALF_OFFLINE, and OFFLINE modes all support it |
| Executable | The same binary starts the GUI and serves CLI commands |
| Bridge | Commands that act on an editor window talk to it through a local bridge; `--help`, `doctor`, `doc api`, `doc format` and `format validate` work without a running editor |
| Session | One editor window = one session. A command creates a session and returns its ID; later commands need that ID; close it when done |
| Response | Every command returns the same JSON envelope. **Check the top-level `ok` first**; on failure read `error` and adapt — never continue as if it succeeded |
| Source API | Prefer it for schematic data: it operates on project source data directly, does not need the target page open, and is much faster than canvas APIs. It is asynchronous — await the call **and** the matching wait barrier. PCB source is alpha; keep the canvas fallback |
| Source of truth | The installed version's `--help` output plus the built-in `doc api` / `doc format` commands. Online documentation may lag behind releases |
| Windows caveat | In Git Bash, `easyeda-pro` works directly and stdout is captured normally. PowerShell **cannot capture this program's stdout** (`$x = & easyeda-pro --help` is empty); use `\| Out-String` or `Start-Process -Wait -RedirectStandardOutput` instead. Prefer bash |
| Paths | Always use forward slashes: `C:/Users/...`. Backslashes are easily mangled by shells and JSON |

### Response envelope

Success:

```json
{ "ok": true, "value": {}, "logs": [], "durationMs": 12 }
```

Failure:

```json
{ "ok": false, "error": { "code": "<COMMAND_SPECIFIC_CODE>", "message": "..." } }
```

The error `code` is command-specific (for example `DOC_QUERY_FAILED`,
`INVALID_ARGS`, `REQUEST_TIMEOUT`, `VALIDATION_ERROR`); read the actual code
rather than assuming a fixed value.

Normally the top-level `ok` decides success or failure; `logs` and `durationMs`
are diagnostic. Two exceptions:

- For `invoke`, `ok:true` means the JavaScript **ran**, not that the operation
  inside it succeeded — inspect `value`.
- For `format validate`, the command can return top-level `ok:true` while
  `value.ok:false` when validation found errors. Inspect `value.ok` and
  `value.summary` there.

**Source methods return their own result object.** Inside the invoked code, a
Source call resolves to `{ ok: true, value: ... }` or
`{ ok: false, error: { code, message } }`. Check that inner `ok` and throw on
failure, so a business failure becomes a failed invocation:

```javascript
const res = await eda.sch_SourcePrimitiveWire.add({ /* options */ });
if (!res.ok) throw new Error(`${res.error.code}: ${res.error.message}`);
return res.value;
```

**面向首次使用者。** 优先用已有工程和用户提供的文件定位目标。执行前确认涉及的板和阶段，区分只读查询、局部修改和会清除原布局或手工铜的重建。工具报错先说明是否已写入、影响哪个文件和可恢复状态。用户只问安装或操作方法时不改工程。

## Read only the relevant operation

Use [CLI operation details](cli-operations.md) by heading. Read the applicable sections before the operation, using the installed client as the authority.

- **Core principle** and **Discover the editor API** for command, method or format lookup. Query the required names and fields only. Reuse verified help for identical calls within the same session and version. Refresh after a change, ambiguity or unexpected response.
- **Sessions, invocation and MCP** before opening a project, attaching to a session, invoking APIs or using MCP. Keep user sessions intact.
- **Prefer Source APIs** before reading or writing Source data. Confirm version gates, identity, addressing and persistence barriers. Await consistency before derived reads and confirm the active target for canvas operations.
- **Troubleshooting** only for the relevant symptom. Keep raw diagnostic evidence available and read only the relevant slice.

## Execution rules

1. **Discover from the installed client, never from memory or this file.** This
   skill may lag behind API changes; every command, option, argument, API
   signature, and format field must be confirmed from the installed version's
   `--help` or `doc` output. Record the version you are targeting.
2. **Check `ok` on every response.** On failure, read `error.code` and
   `error.message` and adapt; do not continue as if the step succeeded. For
   `invoke`, also inspect `value`: top-level `ok:true` only means the code ran.
   For Source APIs, check the method's own `ok` and throw on failure.
3. **Prefer Source APIs for schematic data**, then await the right barrier:
   `waitForPersistReady` before disk reads/handoff, `waitForAllDocsConsistent`
   before netlist/DRC/region reads. Do not assume a returned write is visible
   to the next read. PCB source is alpha; use canvas APIs unless it works.
4. **Verify artifacts on disk.** When a command claims to write files, confirm
   the files actually exist; for generated source, run `format validate`.
5. **Confirm values and write targets that require user decisions.** Project
   name, target directory, and build/export content must never be invented.
6. **Use forward slashes in paths**; quote paths that contain spaces.
7. **Write only inside the allowed project roots** returned by
   `SYS_FileSystem.getProjectsPaths()`; never write outside them.
8. **Announce long operations** to the user before running them, and raise
   `--timeout` for long `invoke` calls (maximum `86400000` ms).
9. **Close only sessions created directly by this CLI task** with `session close --session <id> --destroy`
   when done, so editor windows do not pile up. Never close or abort a session
   with `origin:user`. Leave EasyBoard-managed, borrowed and unidentified sessions untouched.
10. **GUI-only steps belong to the user.** If a step requires interaction with
    the client UI, stop and ask the user.
11. **Never run `stop`, `session abort`, or `activate` without an explicit user
    request.** `stop` shuts down the local service; `abort` can destroy unsaved
    edits.
12. **Never trust online docs or this skill for file-format fields.** Before
    reading or writing `.esch2` / `.epcb2` / `.epan2`, query
    `easyeda-pro doc format --class-name <type>` on the installed client; online
    documentation may not be updated in time.
13. **Use the detected executable and edition.** Examples here use
    `easyeda-pro`; for a `lceda-pro` installation, substitute that name verbatim.
    Never assume one edition exists, and never mix the two.
14. **PCB source is alpha.** Do not rely on `PCB_SourcePrimitiveComponent`
    without probing it at runtime; keep the canvas `PCB_Primitive*` path as the
    fallback.
15. **Plan schematic pages before creating them.** Follow [Schematic layout
    defaults](../../easyboard/references/engineering-rules.md#原理图) for both direct CLI and scripted drawing.

## Report when done

Default to a short outcome, artifact paths, verification limits and unresolved issues. State failed steps and session cleanup issues explicitly. Provide edition, executable, version, doctor and mode details, calls, barriers and shutdown status when requested, needed for diagnosis or material to the result. Do not repeat previously reported environment details.

<!-- Modified for im-hxd/jlceda-agent-skills. See NOTICE.md for upstream credits and changes. -->
