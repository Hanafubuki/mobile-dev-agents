"""Exercise the guard, the run recorder, the skill lock and the run report offline."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOOKS = REPO / ".claude" / "hooks"

BLOCKED = [
    "php artisan migrate --force",
    "php artisan db:seed --env=production",
    "APP_ENV=production php artisan tinker",
    "php artisan migrate:fresh --seed",
    "php artisan db:wipe",
    "composer run-script post-install-cmd",
    "composer exec phpunit",
    "composer install",
    "composer require vendor/package",
    "cat .env",
    "cat backend/.env.production",
    "grep KEY ../.env",
    "cat ~/.ssh/id_ed25519",
    "cat auth.json",
    "printenv",
    "env | grep TOKEN",
    "gh auth token",
    "mysql -e 'DROP DATABASE app'",
    "psql -c \"truncate table users\"",
    "redis-cli flushall",
]
ALLOWED = [
    "php artisan test --filter=OrderTest",
    "php artisan migrate:fresh --env=testing",
    "php artisan migrate",
    "composer install --no-scripts",
    "vendor/bin/pint --test",
    "cat .env.example",
    "cp .env.example .env.testing.example",
    "npx jest src/components",
    "npm run lint",
    "git diff --stat",
    "grep -rn environment src/",
    "npx tsc --noEmit",
]


def run_hook(script, payload, env):
    return subprocess.run([sys.executable, str(script)], input=json.dumps(payload),
                          capture_output=True, text=True, env=env)


def main():
    failures = []
    with tempfile.TemporaryDirectory() as folder:
        project = Path(folder)
        shutil.copytree(REPO / ".claude", project / ".claude",
                        ignore=shutil.ignore_patterns("__pycache__", "settings.local.json"))
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project)}
        env.pop("CLAUDE_PLUGIN_ROOT", None)
        guard = project / ".claude/hooks/guard_commands.py"

        for command in BLOCKED + ALLOWED:
            result = run_hook(guard, {"session_id": "s1", "hook_event_name": "PreToolUse",
                                      "tool_name": "Bash", "tool_input": {"command": command}}, env)
            expected = 2 if command in BLOCKED else 0
            if result.returncode != expected:
                failures.append(f"guard: {command!r} exited {result.returncode}, expected {expected}")
        if run_hook(guard, {"tool_name": "Read", "tool_input": {"file_path": "x"}}, env).returncode:
            failures.append("guard: non-Bash tool was blocked")

        lock = [sys.executable, str(project / ".claude/hooks/skill_lock.py")]
        subprocess.run(lock + ["generate", "--version", "test"], env=env, check=True, capture_output=True)
        if subprocess.run(lock + ["verify"], env=env, capture_output=True).returncode != 0:
            failures.append("lock: fresh lock does not verify")

        recorder = project / ".claude/hooks/record_run.py"
        base = {"session_id": "s1", "permission_mode": "default"}
        start = run_hook(recorder, {**base, "hook_event_name": "SessionStart", "source": "startup",
                                    "model": "test-model"}, env)
        if ".agent-runs/s1.jsonl" not in start.stdout or "WARNING" in start.stdout:
            failures.append(f"recorder: unexpected SessionStart output {start.stdout!r}")
        steps = [
            ("UserPromptSubmit", {"prompt": "/cto Build the login flow"}),
            ("PreToolUse", {"tool_name": "Skill", "tool_input": {"skill": "be-developer"}}),
            ("PostToolUse", {"tool_name": "Skill", "tool_input": {"skill": "be-developer"}}),
            ("PreToolUse", {"tool_name": "Bash", "tool_input": {"command": "TOKEN=abc123secret php artisan test"}}),
            ("PermissionRequest", {"tool_name": "Bash", "tool_input": {"command": "TOKEN=abc123secret php artisan test"}}),
            ("PostToolUse", {"tool_name": "Bash", "tool_input": {"command": "TOKEN=abc123secret php artisan test"}}),
            ("PreToolUse", {"tool_name": "Write", "tool_input": {"file_path": "app/Order.php"}}),
            ("Stop", {}),
        ]
        for name, extra in steps:
            if run_hook(recorder, {**base, "hook_event_name": name, **extra}, env).returncode:
                failures.append(f"recorder: {name} failed")
        run_hook(guard, {**base, "hook_event_name": "PreToolUse", "tool_name": "Bash",
                         "tool_input": {"command": "cat .env"}}, env)
        log = project / ".agent-runs/s1.jsonl"
        text = log.read_text()
        if "abc123secret" in text:
            failures.append("recorder: secret was not redacted")

        report = subprocess.run(
            [sys.executable, str(project / ".claude/scripts/run_report.py"), str(log),
             "--role", "be-developer", "--slice", "1", "--artifact", "be-slice-1-dev.md",
             "--evidence", "php artisan test: exit 0", "--decision", "user chose soft delete",
             "--append", str(project / "agent-run.md")],
            capture_output=True, text=True, env=env)
        for needle in ("model test-model", "lock status **ok**", "be-developer: sha256",
                       "guard rule credential-files", "Write(app/Order.php)",
                       "permission prompt for Bash", "user chose soft delete", "be-slice-1-dev.md"):
            if needle not in report.stdout:
                failures.append(f"report: missing {needle!r}")

        (project / ".claude/skills/cto/SKILL.md").write_text("tampered\n")
        if subprocess.run(lock + ["verify"], env=env, capture_output=True).returncode != 1:
            failures.append("lock: tampered skill still verifies")
        start = run_hook(recorder, {**base, "session_id": "s2", "hook_event_name": "SessionStart"}, env)
        if "WARNING: skill lock check is 'mismatch'" not in start.stdout:
            failures.append("recorder: lock mismatch not surfaced at SessionStart")

    for failure in failures:
        print("FAIL", failure)
    print("ok" if not failures else f"{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
