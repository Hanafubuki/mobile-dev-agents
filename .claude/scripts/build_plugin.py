"""Package the skills, guard and run recorder as a Claude Code plugin.

    python3 .claude/scripts/build_plugin.py --version 1.2.0 --out dist

Writes dist/mobile-dev-agents/ with .claude-plugin/plugin.json, skills/, hooks/
(hooks.json uses ${CLAUDE_PLUGIN_ROOT}), scripts/ and a skills.lock.json for the
packaged files. Push that folder to the plugin repository your marketplace pins.
Stack guides stay in each project (.claude/stacks/), next to its Project profile.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

NAME = "mobile-dev-agents"
SOURCE = Path(__file__).resolve().parent.parent
RECORDED = ("SessionStart", "UserPromptSubmit", "PreToolUse", "PermissionRequest",
            "PermissionDenied", "PostToolUse", "PostToolUseFailure", "SubagentStart",
            "SubagentStop", "PostModelSwitch", "Stop", "SessionEnd")


def hook(script):
    return {"type": "command", "command": f'python3 "${{CLAUDE_PLUGIN_ROOT}}/hooks/{script}"'}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", required=True)
    parser.add_argument("--out", default="dist")
    args = parser.parse_args()

    target = Path(args.out).resolve() / NAME
    if target.exists():
        shutil.rmtree(target)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for folder in ("skills", "hooks", "scripts"):
        shutil.copytree(SOURCE / folder, target / folder, ignore=ignore)

    hooks = {event: [{"hooks": [hook("record_run.py")]}] for event in RECORDED}
    hooks["PreToolUse"].insert(0, {"matcher": "Bash", "hooks": [hook("guard_commands.py")]})
    (target / "hooks" / "hooks.json").write_text(json.dumps({"hooks": hooks}, indent=2) + "\n")

    manifest = target / ".claude-plugin" / "plugin.json"
    manifest.parent.mkdir()
    manifest.write_text(json.dumps({
        "name": NAME,
        "version": args.version,
        "description": "CTO-led backend and mobile delivery pipeline with command guards and run records.",
        "author": {"name": "mobile-dev-agents"},
    }, indent=2) + "\n")

    env = {**os.environ, "CLAUDE_PLUGIN_ROOT": str(target)}
    subprocess.run([sys.executable, str(target / "hooks" / "skill_lock.py"), "generate",
                    "--version", args.version], env=env, check=True)
    print(f"Built {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
