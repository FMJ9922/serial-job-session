# 可选的方向与参数约束

仅当工作流确实需要额外限制时，在创建配置的 `policy` 中启用以下任一项。已有实例可用省略 `task_id` 的 `set_policy` 启用。任务级 `policy` 不能修改这两项。未启用时，`full_ai` 仍可接受方向风险，普通参数仍按工作流、父任务、当前任务的顺序合并。

```json
{
  "policy": {
    "mode": "full_ai",
    "direction_must_pass": true,
    "capped_parameters": ["/render/samples"]
  },
  "parameters": {"render": {"samples": 8, "width": 800}}
}
```

## 方向必须通过

启用 `direction_must_pass` 后，`apply_direction` 先要求所引用的评估有明确的 `conclusion: "pass"` 和至少一条非空证据引用，再按当前决策模式处理。即使有人类批准，也须满足这两项。失败时保留原路线，`outcomes[].decision` 返回 `allowed: false` 和 `direction_not_passed` 或 `evidence_missing`。取得新证据后，用新的评估 ID 记录判断并引用它。

## 明确哪些数值是上限

`capped_parameters` 列出相对 `parameters` 根对象的 JSON Pointer，仅穿过对象键。键名里的 `/` 和 `~` 分别写为 `~1` 和 `~0`。工作流必须为每个路径提供有限的非负数，允许 0。任务省略时继承，显式值须小于或等于直属上级的有效上限。例如上例中父任务设成 4 后，子任务最多设为 4。未列入的 `width` 仍可独立调高。用布尔值、空值或字符串作上限，或用数组等替换中间对象，均无法绕过检查。

`create`、`set_parameters` 和启用上限的 `set_policy` 都会检查约束。收紧上级限制时，也检查已有下级的显式值。若报 `PARAMETER_CAP_EXCEEDED`，先核对错误里的 `task_id`、`pointer`、`ceiling` 和 `value`，从最深层开始收紧，再调整上级。可以按此顺序放在同一条命令中，任一步失败都不提交。

调高同一范围已设置的上限须有真实人类来源，仍不得超过上级。移除受限路径或关闭方向必过也须通过工作流 `set_policy` 记录真实人类批准。批准来源和宿主职责见[治理规则](governance.md)。

## 派工前核对

在完整视图中，`authorization` 和任务的 `paths`、`tools` 描述操作范围，`policy` 给出决策规则，`parameters` 返回合并后的方法参数。启用上限后，`parameter_constraints` 按路径列出有效 `ceiling` 和从工作流到当前任务的显式 `sources`。上例可用 `--view full --task-id ID --pointer /parameter_constraints/~1render~1samples` 单独读取。

这些检查约束已记录的路线决定与参数写入。宿主仍负责核验证据和人类来源、执行实际权限控制以及计量外部调用和费用。
