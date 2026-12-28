---
name: serial-job-session
description: >-
  串行任务会话 v6。用于用户明确点名 serial-job-session、route_key：意图或已绑定的长期工作流。
  主 Agent 掌握方向与独立验收，执行 Agent 连续实施。按授权自主推进，按需恢复、迁移和启用扩展。普通对话不自动创建工作流。
disable-model-invocation: true
metadata:
  author: 沈劢
  contact: shenmai@taiyouxi.cn
  license: MIT
---

# 串行任务会话 v6

入口是 `python scripts/sjs.py`。只定位用户指定的实例或口令。主 Agent 是控制日志的唯一写入者。用户决定目标、预算、授权、禁区和停点。

## 从当前目标出发

1. **恢复。** 用 `context --instance PATH` 或 `handoff --route-key KEY` 查停点、暂停、风险、当前成果和缺口。多张活动叶卡先选 ID。实施、派工和验收前用 `--view full --task-id ID` 核对最新指令、合同、依赖和有效权限。有冲突时追溯原件。历史进度不能证明新候选已通过。
2. **建卡。** 一张卡交付一个可独立验收的结果。写清目标、必验项、范围和停止条件。调查、编译、调试、测试和整理证据通常在同一卡内完成。建卡时按[任务看板记录](references/runtime.md#任务看板记录)登记难度和可解释的预计工时。独立成果需要单独权责或依赖时才用[嵌套](references/nesting.md)。新项目先按[治理](references/governance.md)预览，v5 只读并按[迁移说明](INSTALL.md)另建副本。
3. **开工。** 日常选卡可直接用 `context --view summary`，先读摘要的 preflight，按需用 `preflight --instance PATH` 查占用者和竞争关系。预检不预留资源。暂停默认继续占用，只有项目核实实际停止后才可按[资源交还](references/resources.md)整体交还，解除暂停后仍须重新取得并绑定新代次。 在授权范围内自主推进。主 Agent 判断可行性和路线，优先让同一执行者连续实施。双方主要在开工、方向变化和交付时交接。宿主已知实际选定的型号时，随派工记录。主 Agent 可以等待。按[角色规则](references/agents.md)复用会话，按需增援。
4. **纠偏。** 同一根因反复失败、调查不再缩小范围、准备引入长期依赖或大规模重写、证据冲突时，主 Agent 复核方向。不按固定时间开审。新增阻塞前查明条件来源、适用阶段、最小证据、可撤销范围。先尝试获准的等效短路径。已有合同、权限及用户停点持续生效。
5. **验收。** 执行者交付候选、环境、原始证据和实际贡献者。主 Agent 先用 [reviewer-check](references/review.md) 核对自身资格，合格则独立核实目标、路线和结果。参与实现、身份不明或必须回避时换合格主体。逐项核查当版证据后才可 `accept`。不得用自评、旧画面或状态码代替实际结果。
6. **续接。** 先看 `outcomes` 和 [向人类汇报的设置](references/reporting.md)。未通过的决定不得写成已执行。已验收证据失效时用 `flag_risk` 标记，由主 Agent 决定是否暂停或局部复验。真实[暂停](references/pauses.md)必须遵守。需要人工时，登记要他做的事和恢复条件。确认已满足且收到有效解除授权后，按原范围及时解除暂停。外部操作结果未知时先对账。失败不放行依赖，保留成果和剩余义务。

## 按需读取

- [命令与账本](references/runtime.md)涵盖追加写入、版本冲突、恢复及风险处置。[可选约束](references/constraints.md)控制方向和参数上限。
- [飞书同步](references/feishu.md)、[工作量估分与计时](references/estimates.md)、[上下文余量](references/context-budget.md)各自独立。未启用不询问、不加载、不探活。
- 实例只保存参数、日志和可重建的状态。不得覆盖原始证据、伪造授权、静默重绑或自动重算完整性基线。维护技能时先备份源码，再按[贡献指南](CONTRIBUTING.md)验证和更新基线。
