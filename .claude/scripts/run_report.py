"""Turn a session's hook log into an agent-run record section.

    python3 .claude/scripts/run_report.py .agent-runs/<session>.jsonl \
        --role be-developer --slice 2 --artifact docs/tasks/<task>/be-slice-2-dev.md \
        --evidence "php artisan test --filter=Order: exit 0" \
        --append docs/tasks/<task>/agent-run.md

Fields 1 to 4 and the hook-observed decision points come from the log. Produced
artifacts, test evidence and decisions made in conversation are passed by the role.
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path


def load(path):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def label(record):
    for key in ("skill", "command", "file_path", "path", "pattern", "url", "subagent_type"):
        if record.get(key):
            return f"{record['tool_name']}({record[key]})"
    return record.get("tool_name", "?")


def summarise(records):
    start = next((r for r in records if r["event"] == "SessionStart"), {})
    models = [start.get("model")] + [r.get("to_model") for r in records if r["event"] == "PostModelSwitch"]
    requested, ran, failed, denied, prompted = Counter(), Counter(), Counter(), [], []
    for record in records:
        event = record["event"]
        if event == "PreToolUse":
            requested[label(record)] += 1
        elif event == "PostToolUse":
            ran[label(record)] += 1
        elif event == "PostToolUseFailure":
            failed[label(record)] += 1
        elif event == "PermissionDenied":
            denied.append(f"{label(record)}: auto mode")
        elif event == "GuardDenied":
            denied.append(f"Bash({record.get('command')}): guard rule {record.get('rule')}")
        elif event == "PermissionRequest":
            prompted.append(f"{record['ts']} permission prompt for {label(record)}")
    not_run = requested - ran - failed
    return {
        "session": start.get("session_id"),
        "started": start.get("ts"),
        "ended": records[-1]["ts"] if records else None,
        "commit": start.get("git_commit"),
        "models": [m for m in dict.fromkeys(models) if m] or ["not reported by the hook"],
        "permission_mode": start.get("permission_mode"),
        "subagents": sorted({r.get("agent_type") for r in records if r["event"] == "SubagentStart"} - {None}),
        "skills": start.get("skills", {}),
        "slash_commands": [r["slash_command"] for r in records if r.get("slash_command")],
        "skills_invoked": [r["skill"] for r in records if r["event"] == "PreToolUse" and r.get("skill")],
        "permissions": start.get("declared_permissions", {}),
        "roots": start.get("declared_writable_roots", []),
        "requested": requested, "ran": ran, "failed": failed, "not_run": not_run,
        "denied": denied, "prompted": prompted,
    }


def bullet(items, empty="none"):
    return "\n".join(f"  - {item}" for item in items) if items else f"  - {empty}"


def render(summary, args):
    skills = summary["skills"]
    rules = []
    for scope, data in summary["permissions"].items():
        rules.append(f"{scope} ({data['file']}): mode {data.get('defaultMode') or 'default'}, "
                     f"allow {data['allow'] or '[]'}, ask {data['ask'] or '[]'}, deny {data['deny'] or '[]'}"
                     + (", skill shell disabled" if data.get("disableSkillShellExecution") else ""))
    counts = lambda counter: [f"{name} ×{n}" if n > 1 else name for name, n in counter.items()]
    lines = [
        f"## {args.role}" + (f", slice {args.slice}" if args.slice else "")
        + f" ({summary['started']} → {summary['ended']})",
        "",
        f"Session `{summary['session']}`, source commit `{summary['commit']}`.",
        "",
        "1. **Role and model**: " + f"{args.role}; model {', '.join(summary['models'])}"
        + (f"; subagents {', '.join(summary['subagents'])}" if summary["subagents"] else ""),
        f"2. **Skill source and version**: {skills.get('source', '?')} `{skills.get('root', '?')}`, "
        f"lock version {skills.get('version')}, lock status **{skills.get('status', 'unknown')}**"
        + (f" ({'; '.join(skills.get('problems', [])[:5])})" if skills.get("problems") else ""),
        bullet([f"{name}: sha256 {sha[:16]}" for name, sha in skills.get("skills", {}).items()
                if name in summary["skills_invoked"] or f"/{name}" in summary["slash_commands"]
                or name == args.role]),
        f"3. **Permissions (declared) and writable roots**: permission mode {summary['permission_mode']}",
        bullet(rules + [f"writable root: {root}" for root in summary["roots"]]),
        "4. **Tools**",
        "  - requested: " + (", ".join(counts(summary["requested"])) or "none"),
        "  - ran (approved): " + (", ".join(counts(summary["ran"])) or "none"),
        "  - failed after approval: " + (", ".join(counts(summary["failed"])) or "none"),
        "  - denied: " + ("; ".join(summary["denied"]) or "none"),
        "  - requested but not run (rejected at a prompt or interrupted): "
        + (", ".join(counts(summary["not_run"])) or "none"),
        "5. **Artifacts and test evidence**",
        bullet([f"artifact: {a}" for a in args.artifact] + [f"evidence: {e}" for e in args.evidence]),
        "6. **Human decision points**",
        bullet(summary["prompted"] + [f"decision: {d}" for d in args.decision]),
        "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("log")
    parser.add_argument("--role", required=True)
    parser.add_argument("--slice")
    parser.add_argument("--artifact", action="append", default=[])
    parser.add_argument("--evidence", action="append", default=[])
    parser.add_argument("--decision", action="append", default=[])
    parser.add_argument("--append", help="agent-run.md to append the section to")
    args = parser.parse_args()
    text = render(summarise(load(args.log)), args)
    if args.append:
        target = Path(args.append)
        header = "" if target.exists() else "# Agent run record\n\n"
        with target.open("a", encoding="utf-8") as handle:
            handle.write(header + text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
