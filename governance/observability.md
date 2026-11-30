# Pipeline observability

Two sources, joined by the session id:

- **Claude Code OpenTelemetry**: cost, tokens, tool decisions and results, API errors, per
  session, with the skill, plugin, MCP server and agent names attached. Streams live to your
  collector.
- **The pipeline's own files**: `run.md` (stage, attempt, verdict, `BLOCKED`), `agent-run.md`
  (the six-field run record) and the hook logs in `.agent-runs/`. These carry what Claude Code
  does not know: which task, slice, gate and attempt a session belonged to.

## Turn on Claude Code telemetry

Set these in **managed settings** (`env`) or in the runner's shell. Telemetry variables in a
shared project `.claude/settings.json` are not applied, so a repository cannot turn its own
reporting on or off.

```sh
CLAUDE_CODE_ENABLE_TELEMETRY=1
OTEL_METRICS_EXPORTER=otlp
OTEL_LOGS_EXPORTER=otlp
OTEL_EXPORTER_OTLP_PROTOCOL=grpc
OTEL_EXPORTER_OTLP_ENDPOINT=https://otel-collector.your-org.example:4317
OTEL_LOG_TOOL_DETAILS=1          # real skill/tool names and tool parameters; see Privacy
OTEL_RESOURCE_ATTRIBUTES=service.name=mobile-dev-agents,pipeline.task=2026-11-30-login-backend
```

Set `pipeline.task` (and `pipeline.ticket`, `vcs.repository` or anything else you group by) per
run in the runner that starts the session, so every metric and event carries the task. Traces
(`OTEL_TRACES_EXPORTER`) are in beta.

## What Claude Code emits

| Signal | Name | Useful attributes |
| --- | --- | --- |
| Metric | `claude_code.cost.usage`, `claude_code.token.usage` | `model`, `skill.name`, `plugin.name`, `marketplace.name`, `mcp_server.name`, `agent.name` |
| Metric | `claude_code.session.count`, `claude_code.active_time.total`, `claude_code.commit.count`, `claude_code.pull_request.count`, `claude_code.lines_of_code.count`, `claude_code.code_edit_tool.decision` | `session.id` |
| Event | `claude_code.api_request` | `model`, `cost_usd`, input/output/cache tokens, `skill.name` |
| Event | `claude_code.api_error`, `claude_code.api_refusal` | `model`, `skill.name` |
| Event | `claude_code.tool_decision` | `tool_name`, `decision` (accept/reject), `source`, `permission_mode` |
| Event | `claude_code.tool_result` | `tool_name`, `success`, `duration_ms`, `decision_source` |
| Event | `claude_code.plugin_loaded`, `claude_code.plugin_installed` | plugin name and marketplace |

Every signal carries `session.id` (and `organization.id`, `user.account_uuid`); events also carry
`agent_id`, `parent_agent_id` and `prompt.id`. There is no skill **version** attribute: get it
from `plugin_loaded` in plugin mode, or from the lock version in the run record.

## Pipeline signals to derive

Join `session.id` with the session ids recorded in `agent-run.md`, and read `run.md` for stage
state. Useful views:

| Question | Signal |
| --- | --- |
| What does a task cost, per role? | `cost.usage` grouped by `pipeline.task` and `skill.name` |
| Where does time go? | Stage timestamps in `run.md`; `active_time.total` per session |
| How often do gates fail? | Tester, reviewer, verifier and acceptance verdicts in `run.md`, attempts per gate |
| Which tasks are stuck? | `BLOCKED` checkpoints in `run.md`, by reason |
| Are guards doing work? | `GuardDenied` lines in `.agent-runs/`, `tool_decision` with `decision=reject` |
| Are humans in the loop where expected? | `PermissionRequest` lines and `--decision` entries in `agent-run.md` |
| Is anything unpinned running? | Lock status other than `ok` in `agent-run.md`; `plugin_loaded` versions |
| Model drift | `model` on `api_request` per role over time |

Alert on: a lock status other than `ok`, a `BLOCKED` task older than a day, a gate on its last
repair attempt, cost per task above budget, and any `GuardDenied` for credentials.

## Privacy

- Leave `OTEL_LOG_USER_PROMPTS`, `OTEL_LOG_TOOL_CONTENT` and `OTEL_LOG_ASSISTANT_RESPONSES` off.
  Prompts, file contents and responses can contain customer data and secrets.
- `OTEL_LOG_TOOL_DETAILS=1` sends real skill and tool names and tool parameters (commands, file
  paths). It is needed for per-skill cost; send it only to a collector you control.
- The hook logs redact common secret shapes and truncate commands, but they are not a DLP tool.
  Keep `.agent-runs/` out of Git (it is ignored) and ship it with the same care as logs.
