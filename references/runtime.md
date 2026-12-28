# v6 运行接口

所有路径参数由调用者明确提供；workspace 默认是实例所在 Git 根，无 Git 时是实例父目录。授权路径和共享估分库路径相对 workspace。CLI 返回 UTF-8 JSON，失败非零退出；策略转人工是成功记录的一次决定，需检查 outcomes 中 allowed/reason。

## 初始化与读取

`init --instance PATH --input 配置.json [--dry-run]` 需要 goal、route_key、authorization.paths 与 authorization.tools。授权范围必须真实有效。汇报默认 milestones，扩展默认关闭。参数见[治理](governance.md)和 `defaults.json`。v5 使用[离线迁移](../INSTALL.md)。

初始化生成四文件与实例外 `.serial-job-session/instances.json` 注册表；唯一 route_key 通过注册表定位。实例必须在共享 skill 目录外，包括其 output 子目录也不能作为运行实例。相对路径不依赖创建 skill 的本机位置。已存在目录和重复口令拒绝覆盖。

接手任务时先运行 `context --instance PATH --view recovery`，交接使用 `handoff --instance PATH --view recovery [--task-id ID] [--role ROLE]`。有唯一活动叶卡时直接展示，有多个时按返回的候选 ID 选择。查看指定卡可传 `--task-id`。读最近一次 progress 的结论、决定、下一步，对照候选和合同检查确认实际做到哪一步。

恢复视图保留目标、全部合同检查、授权范围、预算及暂停依据。它用于定位工作，宿主在派发或写入前还应核对最新用户指令、实例 revision 和当前完整条款。工作流停派、任务阻塞、用户要求暂停时均应尊重相应范围。历史暂停记录可能只有自然语言，请阅读原文；没有匹配到暂停提示也不能据此推断有执行权限。

收到暂停指令时，按[暂停与解除](pauses.md) 记录 `pause`。完整与精简视图的 `dispatch.hard_paused` 标明当前范围有无生效的硬暂停。历史 `parameters.recovery_pause`、`blocked_reason` 和进度中的暂停提示仍供交接核对。宿主须尊重尚未撤回的用户要求。

大合同的额外条款及继承参数保留在完整视图。使用 `context --instance PATH --view full --task-id ID` 读取对应任务；取单个字段可加 `--pointer /task/contract/checks/0` 或 `--pointer /parameters/参数名`。对对象使用 `--pointer /parameters --keys-only` 可先列键名。JSON Pointer 中键名的 `~`、`/` 分别写成 `~0`、`~1`。跨调用核对 revision，变更后重新读取相关约束。开始执行或验收前读取适用的方法、授权例外与所引用的真实证据。

`context` 和 `handoff` 默认返回 recovery。读取 v5 返回 `migration_required:true`，禁止直接写入。`--view full` 返回完整合同与直接依赖。`--pointer` 默认选择完整视图。handoff 的完整视图需指定任务。可加 `--host-session`、`--since REV` 和 `--max-chars N`。

`task.evidence_summary` 分列当前评估已有证据的检查、未验证必验项和后续步骤。`historical_progress` 表示缺少版本绑定或与当前版本不符。`evidence_risks` 列出未解决的风险。第三层按引用读取原件，核实环境、合同与候选。恢复视图不会自动读取原件。

运行时不为找卡扫描目录。默认上下文预算12000字符，优先删减可选菜单和经验；合同、授权及约束不截断，超限明确告警。输出中的 evidence 是引用，不代表脚本读取或核实了证据正文。

## 任务看板记录

任务建卡时记录 `create.parameters.task_radar`。可在调查后通过指定 `task_id` 的 `set_parameters` 补录或调整。该记录只供汇报和看板使用，可选估分计时模块仍独立。

```json
{"task_radar":{"difficulty":2.5,"estimated_hours":3,"estimate_source":"按当前合同与必验项预估"}}
```

- `difficulty` 为 0.5–5 星，以半星为步长。`estimated_hours` 为预计总工时。`estimate_source` 写估算依据。缺少足够依据时留空。已启用估分模块时，看板优先取最新的 `estimate.hours`。
- 派工时如宿主提供真实型号，给 worker 的 `assign_role` 带 `task_id` 和 `model`。绑定记录任务、尝试编号和合同版本。改派、更换型号或开始新尝试时更新绑定。由主 Agent 直接执行时，可用任务参数 `active_worker` 记录 `model`、`status: "working"`、`attempt` 和 `contract_version`。完成执行时将 `status` 更新为 `"idle"`。只使用宿主确认的型号，模型未知时留空。
- 看板按账本读状态。需要当前用户行动时，用 [pause](pauses.md) 说清行动、恢复条件和所影响的范围。后续分支的停点保留在对应分支。解除后用 `release_pause` 登记实际解除，避免界面继续显示旧行动。

## apply 与最小生命周期

`apply --instance PATH --input 命令.json`，也可 `--input -` 从 stdin 读取。每条命令必须有唯一 command_id、当前 expected_revision、真实 actor 和非空 operations。首次成功后原样重试返回 duplicate；同 ID 不同内容报冲突。示例命令中的 revision 必须从当前 context 取得。

```json
{
  "command_id": "create-task-1",
  "expected_revision": 1,
  "actor": {"id": "main-agent", "kind": "agent", "role": "orchestrator"},
  "operations": [{
    "op": "create", "task_id": "1", "title": "修复目标界面",
    "paths": ["src"], "tools": ["shell"], "resources": [],
    "contract": {"goal": "界面符合已确认需求", "checks": [{"id": "visual", "description": "对照参考与实机截图确认"}]}
  }]
}
```

需要记录可行性时用 assess 记录 phase=feasibility 的判断。判断结构见治理参考。`start --task-id 1 --command-id start-1` 是 start 操作的快捷形式；人工明确指令用 --human --actor 人类标识，agent 禁止自行冒充。

实现者完成后 report：

```json
{"op":"report","task_id":"1","candidate_version":"candidate-1","by":{"id":"worker-1","kind":"agent"},"evidence":["artifacts/1-runtime.png"],"summary":"实现及自检结果"}
```

派工前用 `reviewer-check --instance PATH --input review.json` 核对[复核资格与复验来源](review.md)。将独立评估放进下一条 apply 的 operations。

```json
{
  "op":"assess","task_id":"1","phase":"acceptance",
  "assessment":{
    "id":"review-1","by":{"id":"reviewer-1","kind":"agent"},
    "candidate_version":"candidate-1","contract_version":1,
    "score":97,"risk":"low","conclusion":"pass",
    "evidence":["artifacts/1-runtime.png"],"unknowns":[],
    "rationale":"实际观察到必验项通过","recovery_cost":"撤销本任务隔离改动",
    "checks":{"visual":{"status":"passed","evidence":["artifacts/1-runtime.png"]}}
  }
}
```

`accept` 按独立验收结果和必确认事项收口。反馈使用 reject，记录 reason，最多重试配置次数；fail 直接标记失败，cancel 取消。preserved_results、recovery 可记录保留成果与续接方法，不自动修改业务文件。

## 支持的操作

- create：合同、可选 title / parent_id / depends_on / paths / tools / resources / domain / required / policy / overrides。
- assess：task_id、phase、assessment。start、accept：task_id、可选 approval。
- report：task_id、candidate_version、by、evidence；贡献者包含 report.by 和 contributors。
- reject / fail / cancel：task_id、reason，可选 preserved_results / recovery / learning。
- `pause`、`release_pause` 和任务快捷操作 `block` 的字段与权限见[暂停与解除](pauses.md)。
- revise_contract：task_id、contract、reason；patch：已验收 task_id、summary、evidence。
- progress：task_id、summary、可选 questions / decisions / next_steps 数组；最新进展进入 handoff，旧记录仍在日志，不另建历史文档。
- set_policy：policy、可选 task_id 与 approval；缺少 task_id 表示工作流策略修订。
- nest：父 task_id、reason、可选 approval，随后 create 子任务。
- assess_direction：assessment，含 route、candidates；apply_direction：assessment_id、可选 approval。两者不能混在同一条命令中。
- assign_role：slot、role、domain、handle、host_session；invalidate_role：slot、reason。
- knowledge：id、text、evidence、可选 tags / task_id / replaces。替代旧经验保留在历史，不维持等待沉淀目录。
- set_overrides：overrides、reason、可选 task_id。每项包含 step（research/implement/verify/report）、path（overrides/文件名）、reason；保存哈希，开工时检查内容未漂移。只能补充方法，不能覆盖授权或策略。
- set_parameters：parameters 对象、reason、可选 task_id；create 也可带 parameters。业务方法参数依次继承共享默认、工作流、父任务、当前任务，context 返回有效值。空白/未填省略，false、0、空数组保留；该命名空间不是权限或策略配置。
- estimate、timing、sync_receipt：见可选模块参考。sync_receipt 的 receipt 仅记录真实传输结果，不能用伪造回执掩盖错误。
- usage：tokens、source；budget 可限制 max_tasks、max_active_agents、max_tokens 或带时区 deadline。只使用可信宿主数据。
- rebind_template：template（新 version/integrity/method）、reason 和真实人类来源。resume：真实人类来源，解除 stop 失败策略造成的派发暂停。

可选 `approval` 结构为 `{by, source}`，两项均须为非空字符串，能对应真实人类指令。宿主负责核实来源。纯 worker/reviewer 等角色不能直接写控制日志，须由编排器接收结果并合并。

工作流可以启用[方向必须通过及参数上限](constraints.md)。未配置的普通参数沿用原有合并顺序。

## 事件触发方向复核

执行者报告反复失败、计划新增外部依赖、大规模重写或证据矛盾时，主 Agent 在本次 `progress` 中加 `direction_trigger`，值分别为 `stalled`、`external_dependency`、`rewrite`、`evidence_conflict`。summary 描述实际阻碍，next_steps 列最小验证。无需定时检查或增设审核卡。

`reporting.lead_review` 提示主 Agent 核查，`direction_reviews` 在恢复时列出未处理事项。复核后用 `progress.direction_resolution` 记录处置依据。改变路线仍须走正式方向判断。普通进度更新不清除待复核事项，也不消耗重试额度。

## 风险、模块和汇报

`flag_risk` 提交 task_id、唯一 id、reason 和 evidence。该操作记录风险，保留验收和依赖状态。需要暂停时另用 `pause`。`resolve_risk` 引用同一 id 并提交处置 reason 和 evidence。完整视图的 `task.risk_history` 保留处置记录。

用工作流级 `set_modules` 提供真实 approval 和 modules 对象。可切换 estimates、feishu、context_budget，首次启用时补足 estimates.library 或 feishu 绑定配置。已有飞书同步记录时禁止改指向。切换本身不访问外部服务。

先读 `outcomes`，再按 `reporting.notify` 和[汇报规则](reporting.md)决定是否通知。未推进不能报完成。按需记录进度，终态不写 progress。

## 记录与恢复

创建配置 run.json 不再原地改写。第一次 tasks 事件保存一次有效参数和 run 哈希；后续策略和模板修订追加到日志。state 是包含校验和、日志游标的可重建投影，不是第二套事实源。

每条命令验证完毕后写一行 JSONL 并 fsync，再更新快照。完整事件即为提交，快照写失败不撤销它；原样重试不会重复生效。命令不能横跨两条日志，方向结论由独立评估引用落实。封存后不改旧分片，accepted 补充证据写 patch 到当前分片。

`check` 显式重放日志检查结构、快照和模板完整性；它会读取历史，但不读取证据正文。`rebuild` 重建并保存快照，`--dry-run` 只验证重建结果。快照缺失或损坏时，context 可只读重建；建议之后显式保存。

不完整末行不是已提交事件。先 `recover --dry-run` 查看，再 `recover`：把残片保存到实例外 private 目录，仅截去未提交尾部并重建快照。完整但损坏的记录不能自动跳过。残留锁需明确 `--break-stale-lock`，只允许确认进程已结束的锁；活跃写者绝不强行覆盖。

实例外 `.serial-job-session/private/` 保存锁和故障恢复数据，建议 gitignore。运行数据不进入共享 skill。模板变化报告 TEMPLATE_CHANGED，不自动重算完整性或改写实例来掩盖变化。

## 只读开工预检

日常选卡用 `context --view summary` 直接读行动摘要，保留授权、暂停、风险和未验项。需要接管细节用默认 recovery，执行前用 full。各视图自动给出 preflight。需要全部结果时使用 `python scripts/sjs.py preflight --instance PATH`。可用 --task-id ID 限定一张卡，用 --expected-revision N 检查修订，用 --actor 指定实际主控主体。单卡 --input - 可附真实 approval 或 input_review。查询不写入、不占用资源，也不启动外部工具。

- eligible 只表示按当前主体和快照单独申请可尝试。blocked、needs_confirmation、unknown 分别表示被阻断、需确认、条件未核实。not_applicable 表示当前阶段不适用开工。继续执行和待验收单列。项目还需核本地额外前置与实际权限。
- primary 与 start 保持相同的首个运行时拒绝。conflicts 列出占用者、资源名和相交路径。全量预检的 competes_with 提醒多个候选不能同时取得资源。菜单会裁剪，统计在裁剪前完成。旧进度中的暂停文字仍为 advisory 提醒。
- 终态旧 progress 在日常视图作为历史，完整视图可用 /task/progress 查阅。大候选和验收证据只显示摘要、数量与完整上下文指针。measurements 包括测量字段本身，按紧凑 JSON 计算。
- yield_resources、reacquire_resources 只通过 apply 各自单独提交。详见[现场回执、权限和代次](resources.md)。
