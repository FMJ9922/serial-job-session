# 两种职责，按需增援

主 Agent 对用户负责，维护任务合同和唯一账本。核实需求、判断技术方向、分配资源、处理例外、选择验收人。默认不参与实现。在需要派审时先核对主 Agent 的实际身份和贡献记录，符合[独立资格](review.md)时直接复核。没有合格人员时保留待验收。

同一执行 Agent 连续负责原件调查、设计、实现、调试、回归和证据整理。在授权内提交。开工说明目标、允许范围、停点和所需证据。方向变化说明原假设、最小反例、替代方案和成本。交付说明候选、实际贡献者、结果、原件位置及缺口。面向用户的通知遵循[项目设置](reporting.md)。

`roles.json` 中的 assessor、reviewer、committer、recorder 是可复用职责。不要按职位常驻额外代理。仅在专业能力不足、独立性冲突、会话无法恢复或可并行的独立交付确有收益时增援。遵守宿主的派工权限。

## 会话与资源

用 `context --view full --task-id ID --role worker --domain ui --host-session SESSION` 获取职责、合同与复用建议。`assign_role` 保存 slot、role、domain、handle、host_session。由宿主确认句柄仍有效。跨重启、职责变化或误判时用 `invalidate_role` 记录原因，再用 `handoff` 恢复。不同会话名不能证明独立性。

默认串行写。增加 max_parallel 后，只有依赖已通过、写入范围不重叠且资源不冲突的叶卡可并行。共享编辑器和 Git 暂存区要登记为 resources。启用上下文估算后可按需参考[余量](context-budget.md)，普通派工不要求估分或上下文采样。
