#!/usr/bin/env python3
"""The single daily CLI for serial-job-session v6 (Python 3.11+, stdlib)."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import uuid
from pathlib import Path

import sjs_store as store
from sjs_config import SJSError, require


def emit(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("init", "migrate", "context", "context-budget", "reviewer-check", "preflight", "start", "apply", "handoff", "check", "rebuild", "recover", "stats", "sync"))
    parser.add_argument("--instance")
    parser.add_argument("--target", help="New v6 instance path for migrate")
    parser.add_argument("--route-key")
    parser.add_argument("--workspace")
    parser.add_argument("--input", help="JSON file or - for stdin")
    parser.add_argument("--task-id")
    parser.add_argument("--command-id")
    parser.add_argument("--expected-revision", type=int)
    parser.add_argument("--actor", default="orchestrator")
    parser.add_argument("--human", action="store_true", help="Use only for an actual human instruction, not agent self-approval")
    parser.add_argument("--role", default="orchestrator")
    parser.add_argument("--view", choices=("full", "recovery", "summary"),
                        help="context/handoff projection (default: recovery)")
    parser.add_argument("--pointer", help="Return one value from full context using an RFC 6901 JSON Pointer")
    parser.add_argument("--keys-only", action="store_true", help="Return only the selected object's keys")
    parser.add_argument("--domain")
    parser.add_argument("--host-session")
    parser.add_argument("--thread-id", help="Codex thread id for context-budget")
    parser.add_argument("--state-db", help="Read-only Codex state database override")
    parser.add_argument("--history-db", help="Read-only Codex thread history database override")
    parser.add_argument("--codex-home", help="Codex home directory override")
    parser.add_argument("--model", help="Model slug used for context metadata")
    parser.add_argument("--context-limit", type=int, help="Context window size in tokens")
    parser.add_argument("--effective-percent", type=int, help="Usable context percentage")
    parser.add_argument("--overhead-tokens", type=int, default=0, help="Known system/tool prompt overhead")
    parser.add_argument("--reserve-tokens", type=int, default=16384, help="Output and safety reserve")
    parser.add_argument("--task-output-tokens", type=int, default=8192, help="Expected subagent output tokens")
    parser.add_argument("--task-tool-tokens", type=int, default=0, help="Expected tool-result tokens")
    parser.add_argument("--target-utilization-percent", type=int, default=75)
    parser.add_argument("--acceptable-min-percent", type=int, default=50)
    parser.add_argument("--acceptable-max-percent", type=int, default=100)
    parser.add_argument("--task-group")
    parser.add_argument("--since", type=int)
    parser.add_argument("--max-chars", type=int)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--break-stale-lock", action="store_true")
    parser.add_argument("--append-library", action="store_true")
    parser.add_argument("--event", choices=("probe", "provision", "bind", "flush"), default="flush")
    args = parser.parse_args(argv)
    try:
        if args.view is not None or args.pointer is not None or args.keys_only:
            require(args.command in {"context", "handoff"}, "CONTEXT_OPTIONS_REQUIRE_READ_COMMAND")
        require(not args.keys_only or args.pointer is not None, "KEYS_REQUIRE_POINTER")
        request = None
        if args.input:
            request = json.loads(sys.stdin.read()) if args.input == "-" else store.read_json(args.input)
            require(isinstance(request, dict), "INPUT_OBJECT_REQUIRED")
        if args.command == "context-budget":
            require(args.thread_id, "CONTEXT_THREAD_ID_REQUIRED")
            state = None
            if args.instance or args.route_key:
                root = Path(args.instance).resolve() if args.instance else store.resolve_route(args.route_key, args.workspace)
                state = store.load_snapshot(root)
                require(state["config"]["modules"]["context_budget"], "CONTEXT_BUDGET_DISABLED")
            import sjs_context_budget
            task_text = ""
            task_output_tokens = args.task_output_tokens
            task_tool_tokens = args.task_tool_tokens
            target_utilization_percent = args.target_utilization_percent
            acceptable_min_percent = args.acceptable_min_percent
            acceptable_max_percent = args.acceptable_max_percent
            task_group = args.task_group
            recent_tasks = None
            if isinstance(request, dict):
                task_text = request.get("task_text", request.get("taskText", ""))
                require(isinstance(task_text, str), "CONTEXT_TASK_TEXT_INVALID")
                task_output_tokens = request.get("task_output_tokens", request.get("taskOutputTokens", task_output_tokens))
                task_tool_tokens = request.get("task_tool_tokens", request.get("taskToolTokens", task_tool_tokens))
                target_utilization_percent = request.get("target_utilization_percent", request.get("targetUtilizationPercent", target_utilization_percent))
                acceptable_min_percent = request.get("acceptable_min_percent", request.get("acceptableMinPercent", acceptable_min_percent))
                acceptable_max_percent = request.get("acceptable_max_percent", request.get("acceptableMaxPercent", acceptable_max_percent))
                require(all(isinstance(value, int) and value >= 0 for value in (
                    task_output_tokens, task_tool_tokens, target_utilization_percent,
                    acceptable_min_percent, acceptable_max_percent)),
                        "CONTEXT_TOKEN_VALUE_INVALID")
                recent_tasks = request.get("recent_tasks", request.get("recentTasks"))
                require(recent_tasks is None or isinstance(recent_tasks, list), "CONTEXT_RECENT_TASKS_INVALID")
                task_group = request.get("task_group", request.get("taskGroup", args.task_group))
                require(task_group is None or isinstance(task_group, str), "CONTEXT_TASK_GROUP_INVALID")
            else:
                task_tool_tokens = args.task_tool_tokens
                task_group = args.task_group
            if recent_tasks is None and state is not None:
                recent_tasks = sjs_context_budget.task_samples_from_state(state)
            recent_tasks = recent_tasks or []
            result = sjs_context_budget.estimate_context_budget(
                thread_id=args.thread_id,
                state_db=args.state_db,
                history_db=args.history_db,
                codex_home=args.codex_home,
                model=args.model,
                context_limit=args.context_limit,
                effective_percent=args.effective_percent,
                overhead_tokens=args.overhead_tokens,
                reserve_tokens=args.reserve_tokens,
                task_text=task_text,
                task_output_tokens=task_output_tokens,
                task_tool_tokens=task_tool_tokens,
                target_utilization_percent=target_utilization_percent,
                acceptable_min_percent=acceptable_min_percent,
                acceptable_max_percent=acceptable_max_percent,
                recent_tasks=recent_tasks,
                task_group=task_group,
            )
        else:
            require(args.instance or args.route_key, "INSTANCE_REQUIRED")
            root = Path(args.instance).resolve() if args.instance else store.resolve_route(args.route_key, args.workspace)
        if args.command == "context-budget":
            pass
        elif args.command == "migrate":
            from sjs_migrate import migrate
            require(args.target, "MIGRATION_TARGET_REQUIRED")
            result = migrate(root, args.target, request or {}, dry_run=args.dry_run)
        elif args.command == "init":
            require(args.instance and request is not None, "INSTANCE_AND_CONFIG_REQUIRED")
            result = store.initialize(root, request, dry_run=args.dry_run)
        elif args.command == "apply":
            require(request is not None, "INPUT_REQUIRED")
            result = store.apply_command(root, request)
        elif args.command == "preflight":
            from sjs_preflight import preflight
            state = store.load_snapshot(root, verify_template=False)
            require(args.expected_revision is None or args.expected_revision == state["revision"], "REVISION_CONFLICT")
            require(not request or set(request) <= {"approval", "input_review"}, "INVALID_PREFLIGHT_INPUT")
            result = preflight(state, root=root, task_id=args.task_id,
                               actor={"id": args.actor, "kind": "human" if args.human else "agent"},
                               approval=(request or {}).get("approval"), input_review=(request or {}).get("input_review"))
        elif args.command == "reviewer-check":
            from sjs_review import reviewer_check
            require(request is not None, "INPUT_REQUIRED")
            result = reviewer_check(store.load_snapshot(root), request)
        elif args.command in {"context", "handoff"}:
            from sjs_context import build_context, project_pointer
            view = args.view or ("full" if args.pointer is not None else "recovery")
            if args.command == "handoff" and view == "full":
                require(args.task_id is not None, "TASK_ID_REQUIRED")
            require(args.pointer is None or view == "full", "POINTER_REQUIRES_FULL_VIEW")
            state = store.load_snapshot(root, verify_template=False)
            result = build_context(state, task_id=args.task_id, role=args.role, domain=args.domain,
                                   host_session=args.host_session, since=args.since, max_chars=args.max_chars,
                                   handoff=args.command == "handoff", view=view, root=root)
            if args.pointer is not None:
                result = project_pointer(result, args.pointer, keys_only=args.keys_only)
        elif args.command == "start":
            require(args.task_id is not None, "TASK_ID_REQUIRED")
            state = store.load_snapshot(root)
            result = store.apply_command(root, {"command_id": args.command_id or uuid.uuid4().hex,
                       "expected_revision": state["revision"] if args.expected_revision is None else args.expected_revision,
                       "actor": {"id": args.actor, "kind": "human" if args.human else "agent"},
                       "operations": [{"op": "start", "task_id": args.task_id}]})
        elif args.command == "check":
            result = store.check_instance(root)
        elif args.command == "rebuild":
            state = store.rebuild(root, persist=not args.dry_run)
            result = {"ok": True, "revision": state["revision"], "tasks": len(state["tasks"]), "dry_run": args.dry_run}
        elif args.command == "recover":
            result = store.recover(root, dry_run=args.dry_run, break_stale=args.break_stale_lock)
        elif args.command == "stats":
            state = store.load_snapshot(root)
            require(state["config"]["modules"]["estimates"], "ESTIMATES_DISABLED")
            import sjs_estimates
            result = sjs_estimates.stats(root, state, append_library=args.append_library, dry_run=args.dry_run)
        else:
            state = store.load_snapshot(root)
            require(state["config"]["modules"]["feishu"], "FEISHU_DISABLED")
            import sjs_feishu
            result = sjs_feishu.sync(root, event=args.event, dry_run=args.dry_run)
        emit(result)
        return 0 if result.get("ok", True) else 1
    except SJSError as exc:
        emit({"ok": False, "error": exc.code, "message": str(exc), "details": exc.details})
        return 1
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as exc:
        emit({"ok": False, "error": "INVALID_INPUT_OR_STORAGE", "message": str(exc)})
        return 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
