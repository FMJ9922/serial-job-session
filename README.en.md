[简体中文](https://github.com/FMJ9922/serial-job-session/blob/main/README.md) · English　|　[GitHub](https://github.com/FMJ9922/serial-job-session) · [npm](https://www.npmjs.com/package/dsh-serial-job-session) · [Releases](https://github.com/FMJ9922/serial-job-session/releases)

# serial-job-session

**A workflow for AI coding agents to run long projects within agreed limits, correct course, resume across sessions, and verify results independently.**

Use it for refactors, migrations and batches of fixes that span multiple sessions. If yesterday’s build passed, the next person can still see that nobody has checked the sample data in a browser and that work must stop before publishing. Quick questions and one-off edits rarely need this workflow.

## Check what can start

Recovery includes a read-only dispatch summary. Run `python scripts/sjs.py preflight --instance PATH` to see owners and competing tasks. A pause retains ownership by default. An authorized controller may [yield and reacquire resources](references/resources.md) using verified host receipts. Releasing a pause never reclaims yielded resources. Method upgrades require an explicit template rebind.

## Start with one deliverable

After installing the skill, try this request in your coding assistant. Adjust the permissions to match your project.

> Use $serial-job-session with the route key preview. Deliver a local preview that displays the sample list in a browser. Use only the shell, within src and artifacts. Ask before switching approaches or adding a paid service. Report at milestones and stop before publishing. Never deploy to production.

**One card covers one independently verifiable result.** Investigation, implementation, self-checks and evidence collection all belong on the local preview card. In a new session, say **“preview：resume the local preview and tell me what remains unverified.”** The host must explicitly invoke the skill or forward `route_key：intent` requests.

| What happens | Who acts next |
| --- | --- |
| You specify the goal, budget and limits. | The lead checks feasibility and records two requirements. The build must pass and the browser must show the sample rows. |
| The build passes but the page is blank. | The executing agent saves the build log and investigates data loading. The display check stays open. |
| The same error recurs and a hosted service looks promising. | The lead revisits the cause and alternatives. This project requires your approval to change course or add a paid service. |
| The page works and the agent submits a candidate. | An eligible reviewer verifies the current build and the rendered page. Both checks need evidence before acceptance. Work stops before publishing. |

## How v6 divides the work

```mermaid
flowchart TD
    U["User · goal, permissions and stopping point"] --> L["Lead · choose the approach and keep the record"]
    L --> W["Executing agent · implement and test"]
    W -->|Repeated failures or conflicting evidence| L
    W -->|Current candidate and evidence| R["Lead or another eligible independent reviewer"]
    R -->|Identify unmet requirements| W
    R -->|All required checks pass| A["Accept and respect the stopping point"]
```

The same agent normally works through delivery. The lead revisits the approach when events warrant it and brings in help as needed. If the lead contributed to the implementation, another eligible reviewer must verify it. A new candidate requires a fresh review. If previously accepted evidence goes stale, `flag_risk` records the risk. The lead decides whether to rerun affected checks or [pause work](references/pauses.md).

## Choose an entry point

The runtime uses **Python 3.11+** and its standard library. Pick one integration or try the CLI on its own.

- **Skill hosts** — Place the repository in the host’s skills directory or reference [SKILL.md](SKILL.md) in your project rules. See [installation and version pinning](INSTALL.md).
- **DeepSeek Harness (DSH)** — Run the command below, restart the Harness once and check the environment in **Settings → Serial Jobs**. The plugin includes the skill, the `sjs` tool and a settings panel. See the [DSH guide](https://github.com/FMJ9922/serial-job-session/blob/main/dsh/INTRO.en.md).

```bash
dsh plugin add github:FMJ9922/serial-job-session
```

### Try one card with the CLI

Start in an empty directory. Check the installation and preview the [sample configuration](examples/autonomous.json). The dry run creates no instance.

```bash
git clone https://github.com/FMJ9922/serial-job-session.git
cd serial-job-session
python scripts/check_skill_integrity.py
python scripts/sjs.py init --instance ../demo-project/preview-run --input examples/autonomous.json --dry-run
```

Review the permissions and stopping point before creating the instance. This example stores the instance and route registry in `demo-project` alongside the skill directory. For real work, use your own project path and keep runtime records out of Git.

```bash
python scripts/sjs.py init --instance ../demo-project/preview-run --input examples/autonomous.json
python scripts/sjs.py context --instance ../demo-project/preview-run
```

Save the JSON below as `../demo-project/first-task.json` in UTF-8 without a BOM. This example assumes a new instance at revision 1. For real work use the revision returned by `context` and the actual actor’s identity.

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

Check `outcomes` in the `apply` response. The start decision here is `allowed: true` and the full view shows `task.status` as `doing`. Read-only `context` always returns `dispatch.allowed: false` because a query grants no dispatch permission. The host runs the build and browser checks. See the [CLI reference](references/runtime.md) and [independent review](references/review.md) for the remaining steps.

## Handoffs, updates and failures

- **Resume in layers.** `context` and `handoff` return a summary by default. Check stops, risks and outstanding work, then read the contract, permissions and dependencies with `--view full --task-id ID`. Follow evidence references to the originals. Use `check` to replay the append-only logs and `rebuild` to reconstruct the snapshot.
- **Choose when to hear from the agent.** v6 uses one execution mode, autonomous within your authorization. Set `policy.reporting` to `minimal`, `milestones` (default) or `detailed`. Approval and review requirements stay the same. [Reporting rules](references/reporting.md)
- **Control concurrency and retries.** `limits.max_parallel` defaults to 1. You can raise it for independent work with separate resources. The default allows three rework rounds after the first implementation. When exhausted, the workflow preserves the work and skips that branch. Tasks that depend on it remain blocked. [Governance](references/governance.md) · [Optional constraints](references/constraints.md)
- **Extend as needed.** [Agent reuse](references/agents.md) · [Nested tasks](references/nesting.md) · [Estimates and timing](references/estimates.md) · [Feishu sync](references/feishu.md) · [Context budget](references/context-budget.md)

### What the record establishes

The CLI checks declared scope, dependencies, versions, recorded reviewer eligibility and required results. The host schedules agents, runs tools, verifies identities and enforces instructions such as prohibitions and stopping points. Reviewers must inspect the underlying evidence. Path and tool lists provide no OS-level isolation, and the logs are not tamper-proof.

## Upgrading and contributing

**6.0.0 → 6.0.1** updates documentation, descriptions and release metadata. Standard v6 instances keep their existing binding. **v5 → v6** requires an offline preview of inherited settings and one explicit approval to create a separate copy. The original remains intact. Direct migration from v3/v4 is unsupported. [Migration and rollback](INSTALL.md)

[Changelog](CHANGELOG.md) · [Contributing and tests](CONTRIBUTING.md) · [Security](SECURITY.md)

[MIT](LICENSE) · Designed and implemented by [沈劢](CREDITS.md) · © 2026 北京钛核互动信息技术有限公司
