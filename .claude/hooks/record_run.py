"""Hook for every pipeline event: append a redacted record to .agent-runs/<session>.jsonl.

Never blocks: always exits 0. On SessionStart it prints the log path and the
skill lock check so the session sees them as context.
"""

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runlog  # noqa: E402
import skill_lock  # noqa: E402

COMMON = ("session_id", "agent_id", "agent_type", "permission_mode")


def describe_tool(name, payload):
    payload = payload or {}
    if name == "Bash":
        return {"command": runlog.redact(payload.get("command", ""))}
    if name == "Skill":
        return {"skill": payload.get("skill") or payload.get("skill_name") or payload.get("name")}
    if name in ("Agent", "Task"):
        return {"subagent_type": payload.get("subagent_type"),
                "description": runlog.redact(payload.get("description", ""), 120)}
    for key in ("file_path", "notebook_path", "path", "pattern", "url"):
        if key in payload:
            return {key: runlog.redact(payload[key], 200)}
    return {}


def read_json(path):
    try:
        return json.loads(Path(path).expanduser().read_text())
    except (OSError, ValueError):
        return None


def declared_permissions():
    project = runlog.project_dir()
    sources = {
        "managed": ["/etc/claude-code/managed-settings.json",
                    "/Library/Application Support/ClaudeCode/managed-settings.json",
                    "C:/Program Files/ClaudeCode/managed-settings.json"],
        "user": ["~/.claude/settings.json"],
        "project": [project / ".claude/settings.json"],
        "local": [project / ".claude/settings.local.json"],
    }
    found, roots = {}, [str(project)]
    for scope, paths in sources.items():
        for path in paths:
            data = read_json(path)
            if not data:
                continue
            permissions = data.get("permissions", {})
            found[scope] = {
                "file": str(path),
                "allow": permissions.get("allow", []),
                "ask": permissions.get("ask", []),
                "deny": permissions.get("deny", []),
                "defaultMode": permissions.get("defaultMode"),
                "sandbox": data.get("sandbox"),
                "disableSkillShellExecution": data.get("disableSkillShellExecution"),
            }
            roots += permissions.get("additionalDirectories", [])
    return found, sorted(set(roots))


def git_commit():
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=runlog.project_dir(),
                              capture_output=True, text=True, timeout=5).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def session_start(event, record):
    permissions, roots = declared_permissions()
    lock = skill_lock.verify()
    record.update({
        "model": event.get("model"),
        "source": event.get("source"),
        "git_commit": git_commit(),
        "skills": lock,
        "declared_permissions": permissions,
        "declared_writable_roots": roots,
    })
    path = runlog.append(event.get("session_id"), record)
    print(f"Run log for this session: {path.relative_to(runlog.project_dir())}")
    if lock["status"] != "ok":
        print(f"WARNING: skill lock check is '{lock['status']}' ({', '.join(lock['problems'])}). "
              "Do not start pipeline work until the skills match .claude/skills.lock.json.")


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    name = event.get("hook_event_name", "unknown")
    record = {"event": name, **{key: event.get(key) for key in COMMON if event.get(key)}}
    try:
        if name == "SessionStart":
            session_start(event, record)
            return 0
        if "tool_name" in event:
            record["tool_name"] = event["tool_name"]
            record.update(describe_tool(event["tool_name"], event.get("tool_input")))
        if name == "UserPromptSubmit":
            prompt = (event.get("prompt") or "").strip()
            record["slash_command"] = prompt.split()[0] if prompt.startswith("/") else None
        if name in ("PreModelSwitch", "PostModelSwitch"):
            record.update(from_model=event.get("from_model"), to_model=event.get("to_model"))
        if name in ("Stop", "SessionEnd", "PostToolUseFailure"):
            for key in ("reason", "error"):
                if event.get(key):
                    record[key] = runlog.redact(event[key], 300)
        runlog.append(event.get("session_id"), record)
    except Exception as error:  # a recorder must never break the session
        print(f"run recorder: {error}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
