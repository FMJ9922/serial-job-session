[简体中文](INTRO.md) · English　|　[Project overview](../README.en.md) · [npm](https://www.npmjs.com/package/dsh-serial-job-session)

# Serial Job Session for DeepSeek Harness

**A workflow for AI coding agents to run long projects within agreed limits, correct course, resume across sessions, and verify results independently.**

The DSH plugin registers the `serial-job-session` skill, the `sjs` tool and a Serial Jobs settings panel. The lead chooses the approach and oversees acceptance. The executing agent works through one verifiable deliverable. A new session can resume from local records using the route key.

## Install and check the environment

Use Python 3.11+ with its standard library. Choose one installation source. To install from GitHub, run the following command.

```bash
dsh plugin add github:FMJ9922/serial-job-session
```

For development, use `dsh plugin add <absolute-repository-path>` to load a local checkout. A same-named copy under `~/.dsh/skills` or the project’s `.dsh/skills` shadows the plugin registration. Restart the Harness once after installation. Open **Settings → Serial Jobs → Check environment** to inspect the interpreter, version and CLI path.

## Start in a project session

> Use serial-job-session with the route key preview. Deliver a local preview showing the sample list. Use only the shell, within src and artifacts. Ask before changing course or adding a paid service. Stop before publishing and never deploy to production.

The host can preview the configuration with these `sjs` tool arguments. Relative paths resolve from the current session’s working directory. The plugin sends the `input` object to the CLI as JSON over standard input.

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

1. **Create.** Check the preview against your permissions and stopping point. Once confirmed, send the same request with `dryRun` set to `false`. Keep the instance outside the skill directory. Exclude the instance and `.serial-job-session` registry from Git.
2. **Resume.** Say “preview：continue the preview” or send `{"command":"context","instance":"preview-run"}`. Review risks, pauses and open checks. Before acting, supply `view: "full"` and the actual `taskId`. Record and lift pauses with [pause and release_pause](../references/pauses.md) through `apply`.
3. **Revisit the approach.** Repeated failures or conflicting evidence call for lead review. Inspect the decisions in `outcomes`. An action with `allowed: false` has yet to receive clearance. Follow `reporting.notify` and the [reporting rules](../references/reporting.md).
4. **Review.** Read `eligible` and `reason` from [reviewer-check](../references/review.md). The host verifies identity and contributors must recuse themselves. The reviewer checks original evidence for each requirement against the current candidate. If evidence expires, use `flag_risk` and let the lead choose what to recheck.

## Tool settings

| Setting | Effective value |
| --- | --- |
| Python | The panel takes priority over `SJS_PYTHON`. When neither is set, detection tries `python3`, `python` and `py` in order. |
| Call timeout | `SJS_TIMEOUT_MS` takes priority. The panel accepts 1,000–600,000 ms and defaults to 120,000 ms. |
| Extra CLI arguments | One per line, appended to every call. Pass command-specific arguments on the relevant call only. |

Changes apply on the next call. The file `serial-job-session.json` lives in `DSH_PROFILE_DIR`, falling back to `DSH_HOME` and then `~/.dsh`. Permissions, required checks and reporting preferences belong to the project instance. When running the CLI manually, save JSON inputs in UTF-8 without a BOM.

## Integration and upgrades

The panel uses these same-origin endpoints. POST bodies must be JSON.

- `GET /serial-job-session/api/state`
- `POST /serial-job-session/api/settings`
- `POST /serial-job-session/api/probe`

The optional [context budget](../references/context-budget.md) command `context-budget` estimates remaining space for a Codex thread from readable local history. Supply `threadId` or use the current thread ID provided by the host.

6.1.0 adds read-only preflight and [resource transfers](../references/resources.md). Review and explicitly rebind older instances. Older tools cannot read a ledger after its first yield. To preview a v5 migration, use `command: "migrate"` with `instance`, `target` and `dryRun: true`. After one confirmation, submit `preview_id` and a genuine `approval` via `input` to create a separate copy. See [installation and migration](../INSTALL.md) and the [CLI reference](../references/runtime.md).
