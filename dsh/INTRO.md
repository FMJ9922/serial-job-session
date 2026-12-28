简体中文 · [English](INTRO.en.md)　|　[项目主页](../README.md) · [npm](https://www.npmjs.com/package/dsh-serial-job-session)

# 串行任务会话 · DeepSeek Harness

**让 AI 编程助手在授权范围内自主推进长期工程，遇到阻碍时复核方向，跨会话恢复进度，并独立核验交付结果。**

在 DSH 中，插件注册 `serial-job-session` 技能，提供 `sjs` 工具和「串行任务」设置页。主 Agent 负责方向和验收，执行 Agent 围绕一个独立结果连续实施。项目记录保存在本地，新会话可按口令续接。

## 安装并检测环境

准备 Python 3.11+，无需 pip 包。选一个来源安装。使用 GitHub 时执行以下命令。

```bash
dsh plugin add github:FMJ9922/serial-job-session
```

开发时也可以用 `dsh plugin add <仓库绝对路径>` 加载本地目录。同名副本放在 `~/.dsh/skills` 或项目的 `.dsh/skills` 会遮蔽插件注册。首次安装后重启一次 Harness，在 **设置 → 串行任务 → 检测环境** 核对 Python、版本和 CLI 路径。

## 在项目会话中开始

> 使用 serial-job-session，口令为 preview。交付一个能显示样例列表的本地预览。只用 shell 处理 src 和 artifacts，改线或新增付费服务前先问我。发布前停下，禁止发布到生产环境。

宿主可以用下面这组 `sjs` 工具参数预览配置。相对路径从当前会话工作目录解析。`input` 是 JSON 对象，插件通过标准输入传给 CLI。

```json
{
  "command": "init",
  "instance": "preview-run",
  "dryRun": true,
  "input": {
    "goal": "Deliver a verified local preview",
    "route_key": "preview",
    "stop_at": "Stop before publishing",
    "authorization": {
      "paths": ["src", "artifacts"],
      "tools": ["shell"],
      "forbidden": ["Publish to production"],
      "must_confirm": ["Add paid services"]
    },
    "policy": {"reporting": "milestones", "confirm": ["apply_direction"]}
  }
}
```

1. **创建**　核对预览、真实授权及停点，确认无误后按原参数将 `dryRun` 设为 `false`。实例放在技能目录外。请避免将实例和 `.serial-job-session` 注册表提交到 Git。
2. **续接**　说「preview：继续预览」，或调用 `{"command":"context","instance":"preview-run"}`。先看风险、暂停和缺口，行动前带上 `view: "full"` 和实际 `taskId`。用 `apply` 的 [pause 与 release_pause](../references/pauses.md) 记录和解除暂停。
3. **纠偏**　反复失败或证据冲突时，主 Agent 复核路线。看 `outcomes` 中的决定，`allowed: false` 说明对应动作尚未获准。按 `reporting.notify` 和[汇报约定](../references/reporting.md)通知用户。
4. **验收**　用 [reviewer-check](../references/review.md) 核对 `eligible` 和 `reason`。宿主核实身份，参与实现者回避。评审者须逐项核验当前候选的原始证据。证据失效可用 `flag_risk` 标记，由主 Agent 判断复验范围。

## 设置页只管理工具参数

| 参数 | 实际生效顺序 |
| --- | --- |
| Python | 面板指定值优先，其次 `SJS_PYTHON`。均未设置时依次尝试 `python3`、`python`、`py`。 |
| 单次超时 | `SJS_TIMEOUT_MS` 优先。面板范围 1,000–600,000 毫秒，默认 120,000 毫秒。 |
| 额外 CLI 参数 | 每行一项，追加到每次调用。只适用某条命令的参数应在那次调用中传入。 |

保存后下一次调用生效。配置文件 `serial-job-session.json` 优先保存在 `DSH_PROFILE_DIR`，未指定时使用 `DSH_HOME`，再回退到 `~/.dsh`。项目授权、必验项和汇报频率随实例保存。手动运行 CLI 时，JSON 输入文件请用 UTF-8 无 BOM。

## 集成与升级

设置页面使用以下同源接口，POST 请求使用 JSON。

- `GET /serial-job-session/api/state`
- `POST /serial-job-session/api/settings`
- `POST /serial-job-session/api/probe`

[上下文余量](../references/context-budget.md)可按需使用 `context-budget` 估算指定 Codex 线程的剩余空间，需可读的本地历史。可传 `threadId`，或由宿主提供当前线程 ID。

6.1.0 新增只读 preflight 和[资源交还](../references/resources.md)，旧实例需要明确重绑。首次交还后不能降级旧工具。v5 需使用 `command: "migrate"`，提供 `instance`、`target` 和 `dryRun: true`。一次确认后通过 `input` 提交 `preview_id` 和真实 `approval`，生成独立副本。详见[安装与迁移](../INSTALL.md)及[命令参考](../references/runtime.md)。
