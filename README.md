简体中文 | [English](README.en.md)

# serial-job-session v6

让长期任务在授权范围内持续推进。主 Agent 管方向和独立验收，同一执行者从调查做到交付。以可独立验收的成果建卡，遇到证据冲突、反复失败或新增长期依赖才复核路线。

## 为谁而做

适合已经用 AI 做商业级工作，需要跨天、以周为单位持续交付的人：迭代开发、持续重构、系统迁移，以及需要多人或多个 agent 交接的长期工程。目标、领域知识与成功标准由人和团队提供；AI 按协议辅助拆解、编排、执行和评审。

在敏捷开发中，可以围绕一个迭代目标拆分有依赖、可独立验收的任务，并在新证据出现后调整路线。任务记录承接每次交接中的事实；已有的 Backlog、Sprint 和团队协作工具继续承担各自职责。

## 它着重守住什么

1. **验收标准在多轮尝试后仍然有效。** 每次评审绑定合同版本与候选版本；新候选不能沿用旧验收。必验项失败、未知或没有证据引用时，分数再高也不能通过。删改原有必验项需要记录真实人类批准，并使旧候选与评估失效。
2. **换会话、换执行者时有据可接。** 提议、执行中、候选、已验收和失败有不同状态。追加式记录保留历史，`context` / `handoff` 提供当前合同、依赖、反馈和下一步；接手不只依赖上一轮压缩出来的聊天摘要。
3. **路线可以调整，欠下的验收不能静默消失。** 方向评估先记录备选、依据和未知，再核对授权与必确认事项。任务重排时，编排者需要明确原有未完成义务由哪些合同承接；原失败保留，失败依赖不能当作已通过。
4. **用户明确边界。** 通过授权范围、停点和必确认事项约束自主执行。延期、返工和失败保留记录。默认在关键节点汇报。
5. **证据失效时标记风险。** 主 Agent 判断影响和复验范围。已生效的暂停仍须逐项解除。

### 一个具体例子

两周的系统迁移要求“保持原行为、通过回归测试、完成真实环境验证”。途中原方案行不通，AI 可以评估替代路线、调整任务顺序；“真实环境验证”仍须在后续合同中明确承接。若新候选只有单元测试通过，真实环境验证仍为 unknown，就不能把整项任务记为验收通过；换一个会话后，这个缺口仍在记录中。

### 与任务规划、多 agent 调度如何配合

规划工具帮助决定下一步做什么，调度工具负责调用模型和执行者；本协议重点维护长期执行中的目标、合同、版本、依赖、决策与交接记录。它可以和宿主已有的规划、协作工具一起使用。实际模型选择、agent 创建和工具执行由宿主提供；不要求固定的强弱模型组合。

这些是本项目的设计重点，并不声称是市场独有能力。对同样具备这些机制的工作流，使用成本与交付效果需要在真实任务中比较。

### 承诺的边界

- CLI 会检查版本、任务状态、依赖、记录中的 reviewer 身份及必验项结果；它不会自动证明证据真实、测试充分、验收标准正确，也不会自动验证重规划前后的语义覆盖。实际产物仍需测试、独立评审和领域判断。
- 授权与角色身份是来源记录，不是安全鉴权或操作系统沙箱；日志也不是防篡改审计系统。可靠性依赖宿主如实记录，并通过公开操作追加事件。
- 汇报、交接和验收义务承接包含 agent 应遵守的协议，不能保证每个宿主或模型都执行到位。经验沉淀也需要判断与维护，不承诺自动学习、零漂移或固定节省多少 token / 人工时间。

短小、一次性任务通常不需要这套流程；当反复交接、纠偏和核验已经成为负担时，它更值得使用。

## 开始

需要 Python 3.11+，只使用标准库。将仓库安装到宿主可发现的 skill 目录，运行测试：

```bash
python -m unittest discover -s scripts -p "test*.py"
python -m unittest discover -s Test/serial-job-session -p "test*.py"
python scripts/check_skill_integrity.py
```

从共享示例选择并修改参数，先预检，再创建。实例必须在 skill 外；下面的路径均是占位示例：

```bash
python scripts/sjs.py init --instance <project>/.cursor/workflows/demo --input examples/autonomous.json --dry-run
python scripts/sjs.py init --instance <project>/.cursor/workflows/demo --input examples/autonomous.json
python scripts/sjs.py context --view recovery --instance <project>/.cursor/workflows/demo
```

从[最小示例](examples/autonomous.json)开始，按实际需求调整授权路径、工具、停点和确认清单。CLI 校验结构化操作，宿主负责识别业务意图和执行边界。飞书、估分计时和上下文估算可独立启用。

标准口令为 `route_key：意图`，如 `界面优化：推进`。宿主必须显式加载本 skill 或转发口令；`disable-model-invocation: true` 的含义见 [安装说明](INSTALL.md)。

## v6 的暂停与复核

- `apply` 支持[暂停和逐项解除](references/pauses.md)。新 `block` 也会阻止开工和验收，旧日志保留原有语义。
- 派工前用 [`reviewer-check`](references/review.md) 查询复核资格。验收评估须显式记录 `by`，复用历史成果时用 `reuse_from` 固定来源版本。
- 在[工作流约束](references/constraints.md)中可选开启方向必须通过和逐级参数上限。默认决策和普通参数合并方式不变。

已有 v5 实例按[迁移说明](INSTALL.md)确认授权并创建副本。

## 在 DSH（DeepSeek Harness）中安装

本仓同时是一个 **DSH bundle**：安装后它把 `SKILL.md` 注册成名为 `serial-job-session` 的 skill（资源根仍是本仓目录），并新增 `sjs` 工具，在**当前会话工作目录**里调用 `scripts/sjs.py`。因此不需要再关心仓库绝对路径和 Python 解释器位置，`init / context / start / apply / check / recover` 等子命令都能直接调。

安装方式二选一（**不要同时用**）：

- 本地目录（开发、跟随本仓改动）：在 DSH 里执行 `dsh plugin add <本仓绝对路径>`，或让 agent 调 `plugin_manager` 的 `install_bundle`，target 填本仓绝对路径。
- 从 GitHub：`dsh plugin add github:FMJ9922/serial-job-session`。

安装后可以在插件页看到「串行任务会话」，新会话的 skill 目录出现 `serial-job-session`，`sjs` 工具可用；设置页会多一个**「串行任务」**页面用来调参数（见下）。依赖 Python 3.11+；`python` 不在 PATH 时用环境变量 `SJS_PYTHON` 指定解释器，`SJS_TIMEOUT_MS` 调整单次调用超时（默认 120000 ms）。

版本说明：从 5.2.0 起，`VERSION`（skill 协议）与 `package.json` 的 `version`（插件）统一为同一号。模板身份分两层：`integrity` 校验完整安装文件（含 `VERSION`），`method` 只跟踪方法文件；单纯升版本号不会让旧实例报 `TEMPLATE_CHANGED`，方法文件变化才需要按 INSTALL 的说明重绑定模板。

### 汇报节奏

`policy.reporting` 默认为 milestones，可选 minimal 或 detailed。CLI 的 `reporting.notify` 指示是否主动通知。汇报频率不影响用户审批、证据或可恢复记录。

DSH 安装与使用细节见 [dsh/INTRO.md](dsh/INTRO.md)（[English](dsh/INTRO.en.md)）。

### 参数面板（Web UI）

设置 → **串行任务**（`settings.section`）里可以改插件自己的运行参数，保存后下一次 `sjs` 调用立即生效，不需要重启 Harness：

| 参数 | 说明 |
|---|---|
| Python 解释器 | 留空为自动探测；优先顺序：`SJS_PYTHON` 环境变量 → 面板设置 → `python` / `python3` / `py`。 |
| 单次调用超时（毫秒） | 1000–600000；`SJS_TIMEOUT_MS` 环境变量优先。 |
| 额外 CLI 参数 | 每行一个，追加到每次 `sjs` 调用的命令行（例如 `--append-library`）。 |

面板还提供「检测环境」（探测解释器版本并验证 CLI 可启动）和只读信息（仓库目录、CLI 路径、skill 名、配置文件位置、版本、共享 `defaults.json` 摘要）。参数存放在 `$DSH_HOME`（默认 `~/.dsh`）下的 `serial-job-session.json`，由插件自己的 JSON 接口读写：`GET /serial-job-session/api/state`、`POST /serial-job-session/api/settings`、`POST /serial-job-session/api/probe`（仅同源、要求 JSON 请求体）。

授权和汇报在项目级配置，面板不覆盖实例合同。

两点与纯 skill 安装的差别：

1. **不要再把本仓复制/克隆到 `~/.dsh/skills` 或项目 `.dsh/skills`。** 同名时文件系统来源会遮蔽插件的注册（本机实测：先注册的文件系统副本盖住了插件注册，且它带 `disable-model-invocation: true`，结果模型侧看不到该 skill）。只保留一种安装方式。

手动跑 CLI 时，`--input` 的 JSON 请用 **UTF-8 无 BOM** 保存：Windows 记事本与 PowerShell 的 `Set-Content -Encoding utf8` 会加 BOM，CLI 会报 `Unexpected UTF-8 BOM`；更省事的是用 `--input -` 从 stdin 传入（插件里的 `sjs` 工具默认就这样）。

控制台代码页为 cp936 时，管道 stdin 会被 Python 按 GBK 解码，中文 payload 会炸出 `surrogates not allowed`。插件内的 `sjs` 工具已给 Python 子进程强制 `PYTHONUTF8=1` / `PYTHONIOENCODING=utf-8`，所以工具入口不受影响；如果你在 cp936 终端里手动用 `--input -`，请自己设这两个环境变量，或改用 `--input <utf8.json>`。
2. 入口只有一处：`dsh/index.js`（Host 半：skill、`sjs` 工具、参数文件与 JSON 接口）+ `dsh/client.js`（参数面板）+ `dsh/cordis.patch.yml`（插入 row）+ `dsh/locale/{en,zh}.json`、`dsh/icon.svg`（插件页信息）+ `dsh/plugin.test.mjs`（离线校验，`node --test dsh/plugin.test.mjs`）。`scripts/`、`references/`、`schemas/` 仍是唯一事实源，插件只是把它们接进 Harness。

插件注册**允许模型按需加载**（`invocation.modelInvocable: true`）。这偏离 `SKILL.md` 里给文件系统来源写的 `disable-model-invocation: true`，因为 Harness 的 skill 目录就是它按需加载的入口；条目描述已写明“仅在明确点名、`route_key：意图` 或已绑定工作流时使用，不是普通任务的默认框架”。

维护注意：`check_skill_integrity.py` 已把 `dsh/`、`node_modules/` 与根 `package.json` 从 skill 文本基线中排除，插件打包文件不计入母版完整性。

## 最小实例

```text
demo/
  run.json
  state.json
  records/
    tasks-000001.jsonl
    direction-000001.jsonl
```

run 是创建参数；tasks 与 direction 是追加式事实记录；state 是可删除重建的当前投影。证据 artifacts/ 和局部 overrides/ 按需创建，实例文件深度最多两层。子任务 ID 可包含 `/`，不会生成子目录。

默认每20张完成的顶层任务或512 KiB 封存任务分片；方向每20条或512 KiB 封存。阈值可配置，旧卡补丁追加到当前分片。日常上下文只读快照和新增记录，不扫描封存历史或证据。

## 接口与文档

`context` 和 `handoff` 默认先显示恢复摘要。使用 `--view full --task-id ID` 核对有效条款，`--pointer` 可读取单项。证据按引用核实。派工时可选用[上下文余量估算](references/context-budget.md)。

- [事件与命令示例、恢复](references/runtime.md)
- [汇报协议与模板](references/reporting.md)
- [创建与验收策略](references/governance.md)
- [角色复用](references/agents.md) · [嵌套](references/nesting.md)
- [估分计时](references/estimates.md) · [飞书镜像](references/feishu.md)
- [开发与测试](CONTRIBUTING.md) · [版本变化](CHANGELOG.md)

## 版本边界

v6 可以离线预览并显式迁移 v5。原实例保持只读，迁移生成独立副本。详见[安装与回退](INSTALL.md)。不支持 v3/v4。

MIT；作者沈劢，版权归北京钛核互动信息技术有限公司。见 [LICENSE](LICENSE)、[署名](CREDITS.md)。
