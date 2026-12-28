简体中文 · [English](https://github.com/FMJ9922/serial-job-session/blob/main/README.en.md)　|　[GitHub](https://github.com/FMJ9922/serial-job-session) · [npm](https://www.npmjs.com/package/dsh-serial-job-session) · [Releases](https://github.com/FMJ9922/serial-job-session/releases)

# serial-job-session · 串行任务会话

**让 AI 编程助手在授权范围内自主推进长期工程，遇到阻碍时复核方向，跨会话恢复进度，并独立核验交付结果。**

适合跨天的重构、迁移和批量修复。比如昨天构建通过了，今天换一个会话，接手的人仍然能看到「浏览器里还没验证样例数据」和「发布前停下」。一次性小改动和普通问答通常无需建卡。

## 先看能做什么

恢复摘要自动检查开工条件。用 `python scripts/sjs.py preflight --instance PATH` 查看占用者和竞争任务。预检不占资源。长时间暂停且宿主已确认停止时，可按[资源交还规则](references/resources.md)交还占用，保留暂停与验收责任。变更方法后，原实例需要按既有流程显式重绑。

## 从一个交付结果开始

把下面这段话发给已安装技能的编程助手。请按实际项目调整授权。

> 使用 $serial-job-session，口令设为 preview。交付一个能在本地浏览器显示样例列表的预览。只允许用 shell 处理 src 和 artifacts，换技术路线或引入付费服务前先问我。关键节点汇报，发布前停下，禁止发布到生产环境。

**一张卡对应一个能独立验收的结果。** 调查、实现、自检、整理证据都在「本地预览」这一张卡里完成。下次可以说 **「preview：继续上次的预览，告诉我还有什么没验证」**。宿主需要显式调用技能或支持转发 `route_key：意图`。

| 发生了什么 | 接下来谁做什么 |
| --- | --- |
| 用户给出目标、预算和边界 | 主 Agent 核对可行性，把构建成功、浏览器显示样例数据写成两个必验项。 |
| 构建通过，浏览器仍是空白 | 执行 Agent 保留构建日志，继续排查数据加载。页面显示仍待验证。 |
| 同一错误反复出现，准备改用托管服务 | 主 Agent 复核根因和替代路线。按本例的约定，改线或引入付费服务前需要用户批准。 |
| 页面已显示，执行者提交候选 | 合格的独立评审者核对当前构建和实际页面。两项都有证据并通过后才可验收，随后停在发布前。 |

## v6 怎样分工

```mermaid
flowchart TD
    U["用户 · 目标、授权和停点"] --> L["主 Agent · 选择路线，维护任务记录"]
    L --> W["执行 Agent · 连续实施与自检"]
    W -->|反复失败或证据冲突| L
    W -->|当前候选与原始证据| R["主 Agent 或其他合格的独立评审者"]
    R -->|指出未通过项| W
    R -->|全部必验项通过| A["验收并遵守用户停点"]
```

主 Agent 只在关键事件发生时复核方向，优先让同一执行者持续推进，按需增援。若主 Agent 参与了实现，就由其他合格主体验收。更换候选版本后重新核验。已验收的证据后来失效时，`flag_risk` 只标记风险，由主 Agent 判断是否需要局部复验或[暂停](references/pauses.md)。

## 选择接入方式

运行环境为 **Python 3.11+**，只用标准库。技能和 DSH 插件选一种即可，CLI 也能单独试用。

- **支持技能的宿主**　将仓库放到宿主的技能目录，或按项目规则引用 [SKILL.md](SKILL.md)。[安装与版本固定](INSTALL.md)
- **DeepSeek Harness（DSH）**　执行下方命令，首次安装后重启一次 Harness。在「设置 → 串行任务」检测环境。插件提供技能、`sjs` 工具和参数面板。[DSH 中文指南](https://github.com/FMJ9922/serial-job-session/blob/main/dsh/INTRO.md)

```bash
dsh plugin add github:FMJ9922/serial-job-session
```

### 用 CLI 试走一张卡

在空目录下执行。先检查安装，再预览[示例配置](examples/autonomous.json)。`--dry-run` 不创建实例。

```bash
git clone https://github.com/FMJ9922/serial-job-session.git
cd serial-job-session
python scripts/check_skill_integrity.py
python scripts/sjs.py init --instance ../demo-project/preview-run --input examples/autonomous.json --dry-run
```

核对授权与停点后再创建。示例在技能目录旁的 `demo-project` 中保存实例和口令注册表。实际使用时请换成自己的项目路径，并避免将运行记录提交到 Git。

```bash
python scripts/sjs.py init --instance ../demo-project/preview-run --input examples/autonomous.json
python scripts/sjs.py context --instance ../demo-project/preview-run
```

将下面的 JSON 保存为 `../demo-project/first-task.json`（UTF-8 无 BOM）。示例假设新实例的 `revision` 为 1，实际写入时以 `context` 返回的版本和真实操作者为准。

```json
{
  "command_id": "open-preview-1",
  "expected_revision": 1,
  "actor": {"id": "lead", "kind": "agent", "role": "orchestrator"},
  "operations": [
    {
      "op": "create", "task_id": "preview-1", "title": "Local preview",
      "paths": ["src", "artifacts"], "tools": ["shell"],
      "contract": {
        "goal": "Show the sample list in a local browser",
        "checks": [
          {"id": "build", "description": "The local build succeeds"},
          {"id": "list", "description": "The browser displays the sample rows"}
        ]
      }
    },
    {"op": "start", "task_id": "preview-1"}
  ]
}
```

```bash
python scripts/sjs.py apply --instance ../demo-project/preview-run --input ../demo-project/first-task.json
python scripts/sjs.py context --instance ../demo-project/preview-run --view full --task-id preview-1
```

检查 `apply` 返回的 `outcomes`。本例的开工决定为 `allowed: true`，完整视图显示 `task.status` 为 `doing`。只读的 `context` 始终返回 `dispatch.allowed: false`，因为查询本身不授予派工权限。构建与浏览器验证由宿主执行。后续提交候选和核验见[运行接口](references/runtime.md)与[独立评审](references/review.md)。

## 接手、汇报与失败处理

- **按需恢复**　`context` 和 `handoff` 默认返回摘要。先看停点、风险和缺口，再用 `--view full --task-id ID` 核对合同、授权和依赖，最后按引用查原件。追加式日志保留决策，`check` 可重放校验，`rebuild` 可重建快照。
- **按需汇报**　v6 只有授权内自主执行一种模式。`policy.reporting` 可选 `minimal`（极简）、`milestones`（默认，关键节点）或 `detailed`（详细）。频率不改变审批和验收要求。[汇报规则](references/reporting.md)
- **控制并行与返工**　`limits.max_parallel` 默认 1，资源互不冲突的独立工作可按配置并行。首次实现后默认最多返工 3 次。耗尽后默认保留成果并跳过失败分支，依赖它的任务仍不能开工。[治理规则](references/governance.md) · [可选约束](references/constraints.md)
- **按需扩展**　[角色复用](references/agents.md) · [嵌套任务](references/nesting.md) · [估分与计时](references/estimates.md) · [飞书同步](references/feishu.md) · [上下文余量](references/context-budget.md)

### 记录能证明什么

CLI 检查声明的任务范围、依赖、版本、评审资格记录和必验项。宿主负责调度 Agent、执行工具、核实真实身份、落实自然语言禁令和停点。证据引用需要评审者查验。路径与工具清单不提供系统级隔离，日志也不提供防篡改保证。

## 升级与维护

**6.0.0 → 6.0.1** 只更新介绍、指南和发布信息，标准 v6 实例可继续使用，无需重绑。**v5 → v6** 需先离线预览继承的配置，确认一次后显式迁移到独立副本，原实例保留。v3/v4 不支持直接迁移。[迁移与回退](INSTALL.md)

[版本记录](CHANGELOG.md) · [贡献与测试](CONTRIBUTING.md) · [安全反馈](SECURITY.md)

[MIT](LICENSE) · 主要设计与实现 [沈劢](CREDITS.md) · © 2026 北京钛核互动信息技术有限公司
