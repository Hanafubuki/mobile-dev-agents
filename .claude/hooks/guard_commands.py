"""PreToolUse hook: reject Bash commands that match guard-rules.json.

Exit code 2 blocks the tool call and shows stderr to Claude. Any other problem
(bad input, missing rules) fails closed for Bash so a broken guard is noticed.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runlog  # noqa: E402

RULES = Path(__file__).with_name("guard-rules.json")


def check(command, rules):
    for rule in rules:
        if re.search(rule["pattern"], command, re.IGNORECASE | re.MULTILINE):
            allow_if = rule.get("allow_if")
            if allow_if and re.search(allow_if, command, re.IGNORECASE):
                continue
            return rule
    return None


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        print("guard: could not read hook input", file=sys.stderr)
        return 2
    if event.get("tool_name") != "Bash":
        return 0
    command = (event.get("tool_input") or {}).get("command", "")
    try:
        rules = json.loads(RULES.read_text())["rules"]
    except (OSError, ValueError, KeyError) as error:
        print(f"guard: cannot load {RULES.name}: {error}", file=sys.stderr)
        return 2
    rule = check(command, rules)
    if rule is None:
        return 0
    runlog.append(event.get("session_id"), {
        "event": "GuardDenied",
        "agent_id": event.get("agent_id"),
        "agent_type": event.get("agent_type"),
        "tool_name": "Bash",
        "rule": rule["id"],
        "command": runlog.redact(command),
    })
    print(f"Blocked by guard rule '{rule['id']}': {rule['reason']} "
          "If this step is really needed, ask the user to run it.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
