# 独立复核与复验来源

派发验收前，先从 `context --view full --task-id ID` 取得当前合同、候选和身份记录。宿主确认真实审查主体后，运行 `reviewer-check --instance PATH --input review.json`，也可以用 `--input -` 读取标准输入。下面的任务 B 复用了任务 A 的成果。

```json
{
  "task_id": "B",
  "contract_version": 2,
  "candidate_version": "b3",
  "by": {"kind": "agent", "id": "session-7", "principal_id": "reviewer-2"},
  "reuse_from": [{"task_id": "A", "contract_version": 1, "candidate_version": "a2"}]
}
```

读取 `eligible` 和 `reason`。查询成功也可能返回 `eligible: false`。用 `revision`、`task_revision`、合同与候选版本核对依据，变更后重新查询。资格只说明身份、版本和换人要求是否满足。查询不写日志、不派工，仍须核对暂停、授权、用户指令及真实证据。

## 身份与换人

- `report.by` 和验收 `assessment.by` 使用实际主体的 `kind`（agent 或 human）与 `id`。验收评估必须显式给出 `by`。如果 `id` 是会变的句柄，同时提供跨会话稳定的 `principal_id`。沿用稳定 `id` 的宿主可以省略后者。身份不得留空或带首尾空白。
- `report.contributors` 列出其余实现者的稳定 ID。完整视图的 `task.contributors` 和 `task.reviewers` 是用于排除冲突的身份标识，包含已记录的句柄和稳定 ID，不能按条目数统计人数。默认独立复核策略排除本任务各轮及已声明复验来源的贡献者。两次返工后须避开历次驳回时的 reviewer。
- `assign_role` 要为 reviewer 明确绑定 `principal_id` 才能获得复用建议。旧句柄单独出现时，先让宿主重新确认身份。CLI 无法识别未申报的别名或验证主体真实性。

## 复验与拒绝原因

在 `report.reuse_from` 记录同一实例内实际复用的来源，每项提供任务 ID、合同版本与候选版本。没有复用时省略。候选版本用非空字符串或正整数，类型也要一致。系统按来源任务当前留存的候选核对，并保留其贡献者，包括已登记的上游贡献者。旧候选已被替换、来源不明或身份不全时，先核实并补齐依据。

查询自动检查候选已登记的来源。查询时额外传入的 `reuse_from` 只用于本次预检，需在验收 `assessment.reuse_from` 同样声明，不能用空数组替换既有约束。`assess` 和 `accept` 都会重新校验。已终结的任务保留历史结论，复验另建有明确义务和来源的新任务。

| reason | 处理 |
|---|---|
| `REVIEWER_IDENTITY_REQUIRED` | 补齐宿主核实的身份 |
| `REVIEWER_NOT_INDEPENDENT` / `FRESH_REVIEWER_REQUIRED` | 更换实际主体，改名或换句柄无效 |
| `STALE_CONTRACT` / `STALE_CANDIDATE` / `STALE_REUSE_SOURCE` | 重读当前合同和候选，核对消费的来源，必要时重新提交候选 |
| `NOT_AWAITING_ACCEPTANCE` / `TASK_NOT_ACTIVE` | 核对任务状态，返工后提交新版本，终态禁止原地补签 |
