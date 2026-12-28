# 暂停与解除

需要停止整个工作流或一条任务分支时，用 `apply` 追加 `pause`。下列示例是 `operations` 数组中的一项，外层命令格式见[运行协议](runtime.md)。省略 `task_id` 作用于工作流，指定它则作用于该任务和全部子孙任务。若提供 `scope`，必须分别为 `workflow` 或 `task`。

```json
{
  "op": "pause",
  "task_id": "export",
  "pause_id": "check-input-1",
  "reason": "外部导出已经提交，结果尚未确认",
  "source": "job-log/42",
  "resume_when": "查到该次导出的最终回执并核对输出"
}
```

`outcomes[].pause` 返回放置者、范围、原因、来源、恢复条件和 `version`。每次暂停使用实例内唯一的 ID。若编排器转述人类指令，还要带真实 `approval`。`block` 是简写，只需要 `task_id` 和 `reason`，自动生成 ID、命令来源及默认恢复条件。如果当前确实需要用户操作，填写可选的 `human_action`，用一句话说明用户要做什么。阶段性保留或延后执行的卡使用 `reason` 与 `resume_when` 记录边界。仅想留下备注时用 `progress`。

## 交接与对账

在 `context` 或 `handoff` 中指定任务，读取 `dispatch.hard_paused` 和 `dispatch.sources`。其中 `field` 为 `pause` 的每项都在 `value` 中保留完整暂停记录。菜单用 `pause_ids` 列出有效暂停，完整菜单同时返回 `ready: false` 和原因。两个视图都只读，`dispatch.allowed` 始终为假，表示查询本身不授权派工。即使没有硬暂停，仍应检查当前授权、依赖、策略和用户指令。

暂停不改写任务阶段和候选，也不撤销执行中的外部动作。宿主须停派并核实已发起动作的结果。在暂停范围内不能开工、提交候选、评估、验收、返工、关闭任务或绕过暂停新建子卡。越过暂停会报 `PAUSE_ACTIVE`，整条命令不提交。其他独立分支仍受并行数、资源和权限限制。暂停中的分支也不能被父任务收口或同级失败间接取消。

可以读取状态、检查日志、做安全诊断，用 `progress`、`knowledge`、`usage`、`timing` 或 `sync_receipt` 登记已完成的事实，也可失效过期角色。原有模块开关仍有效。飞书同步在工作流暂停时只允许探测或预检，任务暂停时跳过相应记录。先核对外部动作是否已完成，避免重复提交。

## 按原范围逐项解除

核实恢复条件后，使用暂停记录的原始 `version`，外层 `expected_revision` 则取最新实例版本。下面假设放置暂停时版本为 7。

```json
{
  "op": "release_pause",
  "task_id": "export",
  "pause_id": "check-input-1",
  "version": 7,
  "reason": "已核实导出成功且文件可读",
  "source": "receipts/42"
}
```

人类放置或经人类批准的暂停需要真实人类解除指令。agent 自主放置的暂停也可由同一主体解除，跨会话时由宿主提供稳定 `actor.principal_id`。系统只校验记录，宿主负责确认身份和恢复条件。其他 agent 擅自解除会报 `PAUSE_RELEASE_FORBIDDEN`。同一命令原样重试返回 `duplicate`，新命令重复解除报 `PAUSE_NOT_ACTIVE`，版本不符报 `STALE_PAUSE`。

解除一项后重读有效暂停，确认其他条件也满足再推进。`resume` 只处理失败策略引起的 `halted`。升级前的 `block`、`parameters.recovery_pause` 及进度文字按原语义保留，重放不会自动加锁。菜单以 `advisory: true` 提醒先核对此类信息，核实无阻后可按正常策略推进，无须为旧备注提交解除事件。仍然有效的暂停指令应由宿主核实后显式登记。

## 资源占用

暂停不释放资源。长期暂停的独立执行叶任务可在宿主核实已停止后显式[交还与重新取得资源](resources.md)。解除暂停只改变暂停记录，不能绕过资源交还状态。
