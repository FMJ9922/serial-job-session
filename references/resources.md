# 暂停期间交还与重新取得资源

短暂停留沿用 pause 和 release_pause。默认一直持有资源。仅当暂停卡确实影响其他工作，且宿主能核实原批次已经停止，才考虑交还。此能力不结束进程、不修改业务文件、不代替操作系统文件锁。

## 适用范围

仅限已开工的顶层 doing 任务，无未结束子任务，有直接作用于该任务的有效暂停。暂停可以有多条，交还时不删除任何一条。全局暂停或停派、正在执行的子树、待验收任务不支持交还。一次交还整个资源集合、写入范围和并行名额，不修改合同 paths、tools、resources。

用 `python scripts/sjs.py preflight --instance PATH --task-id a` 读取 revision、instance_id、tasks.a.ownership.epoch。任务的 contract_version 和暂停版本见 context。旧任务首次交还前的代次由实例、任务和初次开工时刻计算。后续代次绑定重获事件。只从当前查询取值，不用普通进度版本猜测。

## 1. 确认现场

项目须阻止原批次继续派发，确认执行者、相关进程和异步写入停止，隔离迟到结果，核实所有外部操作结局，恢复临时修改或封存现场，并记录实际输入摘要。仅核对本批次归属。超时、无代码差异、日志沉默都不能证明结束。未明确结果时保留占用。真实授权不允许其他操作时，即使资源可用也不能开工。

## 2. 提交交还回执

项目适配器在 config.workspace 内、实例目录外写入最多 64 KiB 的 UTF-8 JSON。文件名使用工作区相对路径，digest 为文件原始字节的小写 SHA-256。不要写凭据和原始日志。下面的占位符需按真实记录替换。schema 见 schemas/resource-receipt.schema.json。CLI 在写入锁内读取并核对摘要、身份和当前修订，将必要事实记入事件。重放不依赖原件仍在。evidence 是实际现场记录的引用，编排者负责核验内容。

```json
{
  "instance_id": "<实例>", "revision": 41, "task_id": "a",
  "contract_version": 1, "expected_epoch": "<当前代次>",
  "pause_id": "hold-a", "pause_version": 39,
  "execution": "stopped", "pending_writes": 0, "external_settled": true,
  "input_digest": "<当前输入 SHA-256>", "evidence": "receipts/stop-a.log"
}
```

只有确实未启动过的批次可用 never_started。通过 apply 提交下列单项 operation。外层 command_id、expected_revision、actor 使用原有协议。必须使用实际授权的主控身份。工作流可用 policy.confirm 额外要求确认 yield_resources、reacquire_resources。

```json
{
  "op": "yield_resources", "task_id": "a", "contract_version": 1,
  "expected_epoch": "<当前代次>", "pause_id": "hold-a", "pause_version": 39,
  "receipt": {"ref": "receipts/yield-a.json", "digest": "<文件 SHA-256>"}
}
```

写入后读 outcomes 和新修订。ownership.state 为 yielded 时，其他任务才可申请。原卡保持暂停。暂停条件满足后仍需按原授权逐项 release_pause。全部解除也不会恢复资源。已交还期间仅允许安全记录、控制和按原权限终止，不能推进候选、签收、嵌套或新增子任务。

## 3. 重新核对并申请

从新预检读取 yield_ref、epoch 和 input_digest。先排除资源忙、暂停及权限问题。项目重算当前输入，改动时列出受影响的合同检查 ID 并说明复核结论。输入不变可省略 change_review 和 affected_checks。输入变化且确实无检查受影响时显式给空数组和判断依据。

```json
{
  "instance_id": "<实例>", "revision": 47, "task_id": "a",
  "contract_version": 1, "expected_epoch": "<原代次>", "yield_ref": 42,
  "previous_input_digest": "<交还时输入 SHA-256>",
  "input_digest": "<当前输入 SHA-256>", "evidence": "receipts/inputs-a.log",
  "change_review": "<实际变更、影响与复测安排>", "affected_checks": ["works"]
}
```

```json
{
  "op": "reacquire_resources", "task_id": "a", "contract_version": 1,
  "expected_epoch": "<原代次>", "yield_ref": 42,
  "input_review": {"ref": "receipts/resume-a.json", "digest": "<文件 SHA-256>"}
}
```

可先用 preflight --task-id a --input - 只传含 input_review 的对象。若需实际确认可同时给 approval。无复核回执时，其他条件通过也只会显示 INPUT_REVIEW_REQUIRED。重新申请独立提交，重新检查开工权限、原 start 确认项、预算和冲突，不新增任务数或重试，不抢占其他任务。新修订使旧回执失效，应重新对账。相同 command_id 原样重试仍按原有幂等规则返回。

成功后从 outcomes 读取新的 ownership.epoch。后续针对本卡的执行操作（包括 progress、report、assess、accept 和向本卡 create 子任务）带 expected_epoch。与原代次绑定的执行者不得改填新值。暂停、解除、风险标记和失效角色仍使用各自控制规则。旧批次结果只作历史线索。输入复核不替代验收，仍需覆盖所有必验项。

## 兼容与回退

首次交还后快照封装标记为 sjs-state/v6+resources。当前工具读取后仍提供 v6 逻辑状态。旧工具拒绝缓存并在重放新事件时停止。不可用旧工具重绑或覆盖实例，不删除事件回退。升级前保留旧实例和工具，优先用隔离样本验证。未发生交还的实例保留原有事件语义，方法变动按既有规则显式重绑。
