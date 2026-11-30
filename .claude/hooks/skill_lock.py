"""Content-hash lock for the pipeline's instructions and guards.

    python3 .claude/hooks/skill_lock.py generate --version 1.2.0
    python3 .claude/hooks/skill_lock.py verify

The lock records a SHA-256 for every file under skills/, stacks/, hooks/ and scripts/ (the
instructions the agents follow and the guards that constrain them), plus a digest
per skill. Inside an installed plugin it reads ${CLAUDE_PLUGIN_ROOT}; otherwise
the project's .claude/ folder.
"""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

LOCKED = ("skills", "stacks", "hooks", "scripts")
SKIP = {"__pycache__"}


def root():
    plugin = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if plugin:
        return Path(plugin)
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()) / ".claude"


def lock_file(base):
    return base / "skills.lock.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(base):
    files = {}
    for folder in LOCKED:
        for path in sorted((base / folder).rglob("*")):
            if path.is_file() and not SKIP.intersection(path.parts) and path.suffix != ".pyc":
                files[path.relative_to(base).as_posix()] = digest(path.read_bytes())
    skills = {}
    for skill in sorted((base / "skills").glob("*/SKILL.md")):
        prefix = skill.parent.relative_to(base).as_posix() + "/"
        joined = "".join(f"{name}:{sha}\n" for name, sha in files.items() if name.startswith(prefix))
        skills[skill.parent.name] = digest(joined.encode())
    return files, skills


def generate(version):
    base = root()
    files, skills = snapshot(base)
    lock = {"version": version, "skills": skills, "files": files}
    lock_file(base).write_text(json.dumps(lock, indent=2) + "\n")
    return lock


def verify():
    base = root()
    source = "plugin" if os.environ.get("CLAUDE_PLUGIN_ROOT") else "project"
    try:
        lock = json.loads(lock_file(base).read_text())
    except (OSError, ValueError):
        files, skills = snapshot(base) if (base / "skills").is_dir() else ({}, {})
        return {"status": "unlocked", "source": source, "root": str(base), "version": None,
                "skills": skills, "problems": ["no readable skills.lock.json"]}
    files, skills = snapshot(base)
    expected = lock.get("files", {})
    problems = [f"changed {name}" for name in expected if name in files and files[name] != expected[name]]
    problems += [f"missing {name}" for name in expected if name not in files]
    problems += [f"unlocked {name}" for name in files if name not in expected]
    return {"status": "ok" if not problems else "mismatch", "source": source, "root": str(base),
            "version": lock.get("version"), "skills": skills, "problems": problems}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate")
    gen.add_argument("--version", required=True)
    sub.add_parser("verify")
    args = parser.parse_args()
    if args.command == "generate":
        lock = generate(args.version)
        print(f"Locked {len(lock['files'])} files, {len(lock['skills'])} skills at {lock['version']}")
        return 0
    result = verify()
    print(json.dumps({key: result[key] for key in ("status", "version", "problems")}, indent=2))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
