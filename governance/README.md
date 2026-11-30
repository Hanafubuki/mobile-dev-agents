# Governance: distribution, supply chain and run records

The pipeline's skills are instructions that agents execute with real tools. Whoever can change
them can change what the agents do in every repository that uses them. This folder covers how
to distribute them centrally, how to keep that distribution from becoming an unreviewed
supply-chain path, and how every run is recorded. Telemetry is in
[observability.md](observability.md).

Facts about Claude Code below were checked against the official docs on 2026-11-30
(code.claude.com: skills, hooks, plugins, managed settings, managed MCP, monitoring). Where a
behaviour is not documented, this page says so; test it before you rely on it.

## Distribution: a plugin marketplace, not an MCP server

The original idea was to serve the skills from an organizational MCP server instead of copying
them into each repository. **MCP servers cannot distribute skills.** They provide tools, prompts
(which can appear as commands) and resources; no skill location is fed by MCP. The supported way
to distribute skills centrally is a **Claude Code plugin** published through an **organization
plugin marketplace**, which managed settings can require on every machine.

| Mode | How | When |
| --- | --- | --- |
| Copy into the repo | Copy `.claude/` and `CLAUDE.md` (see the main README) | One project, or you want changes reviewed in that project's PRs |
| Org plugin | Build the plugin, push it to a plugin repo, list it in your marketplace, require it in managed settings | Many projects, one version controlled centrally |

An MCP server still has a place next to the plugin: org tools the roles call (design system,
ticket tracker, test devices). Treat it with the same controls (approved servers only, below).

### Build and publish the plugin

```sh
python3 .claude/scripts/build_plugin.py --version 1.2.0 --out dist
```

This writes `dist/mobile-dev-agents/` with `.claude-plugin/plugin.json`, `skills/`, the guard
and recorder hooks wired through `hooks/hooks.json` with `${CLAUDE_PLUGIN_ROOT}`, the report
script, and a `skills.lock.json` for exactly those files. Push the folder to a dedicated plugin
repository, tag it (`v1.2.0`), and list it in your marketplace repository's
`.claude-plugin/marketplace.json` pinned to that tag **and** its commit SHA
([example](marketplace.example.json)). Stack guides and the Project profile stay in each project.

Known gaps to test before rollout:

- Plugin skills are namespaced (`/mobile-dev-agents:cto`). The docs do not say whether a
  handoff that names another skill by its bare name (`be-architect`) resolves to the plugin
  skill. Run one task end to end and check every handoff in the run record.
- A project using the plugin must not also wire the hooks in `.claude/settings.json`, or
  every event is recorded twice.

### Require it on every machine

[managed-settings.example.json](managed-settings.example.json) is a starting point for
`managed-settings.json` (`/etc/claude-code/` on Linux, `/Library/Application Support/ClaudeCode/`
on macOS, `C:\Program Files\ClaudeCode\` on Windows). It:

- allows only your marketplace, pinned to a tag (`strictKnownMarketplaces`), registers it
  without auto-update (`extraKnownMarketplaces`), and force-enables the plugin
  (`enabledPlugins`);
- rejects `--plugin-dir` and similar side-loading (`disableSideloadFlags`) and ignores skills and
  hooks that do not come from plugins or managed settings (`strictPluginOnlyCustomization`).
  Drop that key if some projects still copy the skills in;
- allows only approved MCP servers (`allowManagedMcpServersOnly`, `allowedMcpServers` matched by
  `serverUrl` or `serverCommand`; a `serverName` match is not a security control);
- turns off `` !`command` `` shell execution inside non-managed skills
  (`disableSkillShellExecution`). The pipeline's skills do not use it;
- denies reading credential files, and exports telemetry (see observability.md).

## Supply-chain controls

| Control | Mechanism | Status |
| --- | --- | --- |
| Skills only from approved sources | `strictKnownMarketplaces` (plus `blockedMarketplaces`), `strictPluginOnlyCustomization`, `disableSideloadFlags` | Documented managed settings |
| MCP only from approved servers | `allowManagedMcpServersOnly`, `allowedMcpServers` / `deniedMcpServers`, or `managed-mcp.json` | Documented managed settings |
| Version pinning | Marketplace plugin source with `ref` (tag) and `sha`; marketplace allowlist entry with the same `ref` | Documented. The allowlist matches `ref`; matching on `sha` there is not documented |
| Content-hash pinning | `skills.lock.json`: SHA-256 of every file under `skills/`, `stacks/`, `hooks/` and `scripts/`, checked at every session start | This repo (`.claude/hooks/skill_lock.py`) |
| Command guard | `PreToolUse` hook on `Bash` with the rules in `guard-rules.json` | This repo (`.claude/hooks/guard_commands.py`) |
| Skill name and version per run | Run recorder writes the lock version and per-skill digests into each session's log; the run report puts them in `agent-run.md` | This repo |

### There is no `PreSkillShellCommand` hook

Claude Code has no hook by that name. The documented events include `PreToolUse`,
`PermissionRequest`, `PermissionDenied`, `PostToolUse`, `PostToolUseFailure`, `SubagentStart`,
`SubagentStop`, `SessionStart`, `SessionEnd`, `Stop`, model-switch and others. The equivalent
controls are:

- **`PreToolUse` with matcher `Bash`**: sees every shell command an agent asks to run and can
  block it (exit code 2, reason on stderr). This is what the guard uses.
- **`disableSkillShellExecution`**: stops a skill's `` !`command` `` lines from running when the
  skill loads. The docs do not say whether `PreToolUse` sees those commands, so disable them
  rather than relying on the hook.
- **Permission rules**: `deny` rules for files and commands, and `Skill(name)` rules to allow or
  deny individual skills.

### The command guard

[`guard-rules.json`](../.claude/hooks/guard-rules.json) rejects, by default:

| Rule | Blocks |
| --- | --- |
| `artisan-production` | any `artisan` with `--env=prod…`, `--force`, or `APP_ENV=prod…` |
| `artisan-destructive` | `db:wipe`, `migrate:fresh/reset/refresh/rollback` unless `--env=testing` |
| `composer-run-scripts` | `composer run`, `run-script`, `exec` |
| `composer-install-scripts` | `composer install/update/require/create-project` without `--no-scripts` |
| `credential-files` | `.env` files (not `.env.example`/`.env.testing`), `auth.json`, `.npmrc`, `.netrc`, SSH keys, `~/.ssh`, `~/.aws`, gcloud, kube, docker config |
| `credential-commands` | `printenv`, bare `env`, `gh auth token`, `gcloud auth print-*-token`, `aws configure get`, macOS keychain reads |
| `destructive-sql` | `DROP DATABASE/SCHEMA/TABLE`, `TRUNCATE`, unconditional `DELETE FROM`, `dropdb`, `FLUSHALL/FLUSHDB` |

Each rule is a regex with an optional `allow_if`. Add rules for your stack (for example `rails
db:drop`, `prisma migrate reset`, `eas submit`). A blocked command is logged as `GuardDenied`
and the agent is told to ask the user.

A regex over a shell string is a tripwire, not a sandbox: `eval`, scripts and encodings can get
around it. Pair it with permission `deny` rules, Claude Code's sandbox, test-only credentials and
no production network access from agent machines.

### Content-hash lock

```sh
python3 .claude/hooks/skill_lock.py generate --version 1.2.0   # after reviewing a change
python3 .claude/hooks/skill_lock.py verify                      # exit 1 on any difference
```

At session start the recorder verifies the lock and prints a warning into the session if any
file changed, is missing or is not locked; the CTO stops at intake until it is fixed. Run
`verify` in CI so a skill change cannot merge without a reviewed lock update. In plugin mode the
lock is generated by the build and checked inside `${CLAUDE_PLUGIN_ROOT}`.

## Agent-run record

Every session writes `.agent-runs/<session_id>.jsonl` (git-ignored) through the hooks in
`.claude/settings.json` (or the plugin's `hooks.json`). At each handoff the role turns its log
into a section of `agent-run.md` in the task folder:

```sh
python3 .claude/scripts/run_report.py .agent-runs/<session>.jsonl \
  --role be-developer --slice 2 \
  --artifact docs/tasks/<task>/be-slice-2-dev.md \
  --evidence "php artisan test --filter=Order: exit 0" \
  --decision "user chose soft delete for orders" \
  --append docs/tasks/<task>/agent-run.md
```

| Field | Source | Notes |
| --- | --- | --- |
| 1. Role and model | `--role`; model from `SessionStart` and model-switch hooks; subagent types from `SubagentStart` | Hooks report the model only at session start (when present) and on a switch |
| 2. Skill source, name, version | Lock status, version and per-skill SHA-256 from `SessionStart`; skills invoked from `Skill` tool calls and slash commands | Whether `PreToolUse` fires for the `Skill` tool is not documented; the role name and slash command are recorded either way |
| 3. Permissions and writable roots | Permission mode from hook input; `allow`/`ask`/`deny`, `defaultMode`, sandbox and `additionalDirectories` read from managed, user, project and local settings | **Declared**, not effective: Claude Code exposes no effective-permission API, and CLI flags are not visible |
| 4. Tools requested, approved, denied | `PreToolUse` (requested), `PostToolUse` / `PostToolUseFailure` (ran), `PermissionDenied` (auto mode), `GuardDenied` (guard) | A request with no result is listed as rejected at a prompt or interrupted, which hooks cannot tell apart |
| 5. Artifacts and test evidence | `--artifact`, `--evidence` from the role's report | The role's handoff file stays the full evidence |
| 6. Human decision points | `PermissionRequest` (a prompt was shown) and `--decision` for choices made in conversation | The prompt's answer is inferred from whether the tool ran |

Commands are truncated and common secret shapes (tokens, `password=`, bearer headers) are
redacted; tool output and prompts are never recorded, only the leading slash command.

## Test

```sh
python3 governance/self_test.py
```

Runs the guard against blocked and allowed commands, the recorder through a scripted session,
redaction, the report, and the lock against a tampered skill.
