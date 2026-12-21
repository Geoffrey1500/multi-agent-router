# Host settings

Read only the active runtime's section before the first dispatch. Follow actual
exposed tool schemas; shared routing rules do not make Codex, Cursor, or other
harnesses interchangeable.

## Codex

### Model and reasoning precedence

Honor an explicit user choice or workspace `AGENTS.md` policy first. Otherwise,
Codex resolves subagent settings in this order:

1. Custom agent file (`~/.codex/agents/*.toml` or `.codex/agents/*.toml`, where
   project files override user files and matching names override built-ins). A
   `model` or `model_reasoning_effort` set in the role file overrides
   `spawn_agent` arguments; if the role sets only `model`, Codex preserves the
   previously resolved effort, so check compatibility before dispatch.
2. Explicit `spawn_agent` arguments (`model`, `reasoning_effort`).
3. `[agents]` config (`agents.default_subagent_model`,
   `agents.default_subagent_reasoning_effort`).
4. Parent turn's `model` and `model_reasoning_effort` (or the selected model's
   default effort when `model` changes without an explicit effort).

### Codex default preference

Prefer the newest available stable **Sol** at **high** for an otherwise
unconfigured child. This is a routing preference, applied before spawning.
It never changes settings on disk.

1. Honor required user and project choices within runtime limits. If a role
   conflicts, use an equivalent compatible role or keep the work in the root.
   Respect role and configured subagent defaults when the user has not asked
   to override them. If either field is pinned, leave both to Codex unless
   an explicit request requires an override. An explicit request to inherit
   means omit both fields.
2. For an unpinned child, first check whether the live tool and instructions
   permit choosing a model and effort. If so, consult the current subagent
   model list (for example, `list_agent_models`) once per unchanged session.
   Use only exact listed IDs matching `^gpt-([0-9]+)(?:\.([0-9]+))?-sol$`
   with confirmed support for `high`. Rank by integer (major, minor), using
   zero for an omitted minor. Request the highest eligible listed ID as
   `model` together with `reasoning_effort="high"` in a fresh context.
3. If settings are unclear, overrides are restricted, the list is missing,
   or no pair qualifies, omit both fields and use native defaults. This
   fallback applies only to a preference. Never guess IDs, probe with test
   spawns, or silently relax an explicit requirement. If a required model
   cannot be used, explain the constraint and keep the work in the root.
   If a dispatch is denied, follow the [recovery rules](lifecycle.md).
   Distinguish a requested pair from a confirmed runtime selection.

Pass `fork_turns="none"` explicitly on `collaboration` `spawn_agent`: `fork_turns`
supports only `"none"` and `"all"` and **defaults to `"all"`** when omitted. On
`features.multi_agent` (v1), `fork_context` defaults to `false` when omitted
(do not pass `fork_context` on v2 or `fork_turns`/`task_name` on v1). Avoid
`fork_turns="all"` and `fork_context=true`: even where role or model overrides
still apply, full-history forks copy parent context noise and token cost.

### Permissions, sandboxing, and surfaces

Subagents inherit the parent turn's sandbox and approval policy. Setting
`sandbox_mode`, `approval_policy`, `model_provider`, or `mcp_servers` inside a
custom `.codex/agents/*.toml` file does not override the parent session. Narrow
a custom role's capabilities only through supported keys (`features.shell_tool =
false`, `features.apps = false`, `features.plugins = false`,
`features.memories = false`, `features.request_permissions_tool = false`,
`skills.config`, `skills.bundled.enabled = false`, or
`skills.include_instructions = false`). Never claim enforced read-only isolation
from role instructions or an ignored `sandbox_mode` key.

In non-interactive runs where fresh approval prompts cannot surface, any action
needing new approval fails immediately and returns to the parent. Hosted ChatGPT
Work subagents share parent tools without local `.codex/agents/*.toml` files or
local OS sandbox controls. Codex desktop Git worktrees (`--worktree`) isolate
separate chats, not sibling subagents within one session—parallel children in
the same chat share the parent working directory and Git index unless the root
creates and cleans up separate temporary `git worktree` paths for contending
builds or suites.

### Multi-agent tool surfaces

Codex exposes either stable `features.multi_agent` (v1) tools or `collaboration`
(`multi_agent_v2`) tools; inspect the active tool schema and do not mix v1 and
v2 parameters:

| Tool | Surface | Lifecycle use |
| --- | --- | --- |
| `spawn_agent` | v1 & v2 | Start a bounded child (`explorer`, `worker`, `default`, or an exposed custom `agent_type`) within `agents.max_concurrent_threads_per_session` (legacy `agents.max_threads`) and host depth limits. On v2 (`task_name` required), always set `fork_turns="none"` (omitting defaults to `"all"`), and instruct children not to spawn subagents because v2 exposes `collaboration` tools to children unless depth-capped. On v1, omit `fork_context` or set `fork_context=false`. |
| `send_input` | v1 | Only necessary facts during an active attempt. Never start a new turn. |
| `send_message` | v2 | Queue necessary in-flight facts on a running agent **without triggering a new turn**. Never use on an idle/completed child expecting a corrective turn, and never send courtesy/standby notes. |
| `followup_task` | v2 | Do not use. Spawn a fresh child for allowed correction. |
| `resume_agent` | v1 | Never reopen a child. |
| `wait_agent` / `list_agents` | v1 & v2 (`list_agents` v2) | Wait or inspect live status only after root work is exhausted and a child output is a real dependency. Batch waits instead of polling; an ordinary wait timeout is not failure. |
| `close_agent` | v1 | Close accepted or retired children (and open descendants) promptly; completed v1 children still occupy concurrency slots until closed. |
| `interrupt_agent` | v2 | Stops an active turn while leaving the child live for messages/follow-ups. Does not prove closure, freed capacity, or stopped child background jobs. |

## Cursor

Use `Task`, never Codex-only parameters such as `fork_turns` or
`reasoning_effort`. Put a self-contained mission in `prompt`, omitting `resume`
for every attempt. Always create a new Task for a permitted correction.

Roles and models live in Cursor subagent files (`~/.cursor/agents/`, or a
project's `.cursor/agents/`, which wins on a name clash), not in this skill.
Choose the `subagent_type` whose description in the current `Task` schema fits
the bounded mission. Prefer a matching custom role for general investigation or
implementation so its configured model and prompt apply; specialized built-ins
such as browser, CI, or docs agents fit their stated purpose. If nothing fits,
keep the slice in the root.

Omit `model` so the role's frontmatter applies; passing `model` on `Task`
overrides it. Pass `model` only when the user names one for that dispatch. The
task card shows the model that actually ran; Cursor may substitute a model when
plan or admin limits block the configured one. Report the substitution instead
of retrying.

Instruct children not to spawn agents, since Cursor does not enforce depth
limits. Use `readonly: true` in `.cursor/agents/*.md` frontmatter (or built-in
`explore`) when read-only enforcement is needed; prompt instructions alone do
not block edits. `Task`-only runtimes (whether exposed directly or via
`CallDynamicTool`) expose no close tool: completion is not confirmed slot
release. Rely on `run_in_background` completion wakeups rather than polling
transcript files or keeping a standby pool. Cursor parallel worktree modes
isolate top-level parallel chats rather than nested `Task` calls unless the root
prepares separate worktree directories. `bugbot` and `security-review` are not
the default review path.

## Claude Code

Use `Agent` (or legacy `Task` where exposed), never Codex-only parameters such
as `fork_turns`, `fork_context`, `reasoning_effort`, or `task_name`. Pass a
self-contained mission in `prompt` with a matching `subagent_type` (built-in
`Explore`, `Plan`, `general-purpose`, or a custom role in `.claude/agents/*.md`
or `~/.claude/agents/*.md`, where project definitions win on name clashes). Omit
`resume` on every attempt. Limit messages to necessary in-flight facts.

Omit `model` unless overriding intentionally so custom agent frontmatter
(`sonnet`, `opus`, `haiku`, or `inherit`) or session defaults apply. Custom
agent `tools` / `disallowedTools` frontmatter genuinely restricts child tool
exposure (keep `Agent` out of leaf children so depth stays 1); prompt wording
alone does not.

When parallel writers would contend on builds or shared locks, `Agent` supports
`isolation: "worktree"` (creating a temporary checkout under
`.claude/worktrees/`). Because `isolation: "worktree"` branches from committed
refs (defaulting to `origin/HEAD` unless `worktree.baseRef` is set) and never
copies dirty working-tree edits, commit or patch shared contract baselines
first; review/integrate the returned branch or worktree diff in the root and
remove temporary worktrees/branches once integrated. Use `TaskStop` when exposed
to terminate unneeded background tasks; synchronous `Agent` completion does not
expose a separate slot-release call.

## Antigravity

Use `invoke_subagent` (`TypeName`, `Role`, `Prompt`, optional `Model`, and
`Workspace="inherit" | "share" | "branch"`, or SDK `start_subagent`) for bounded
leaf tasks with a self-contained prompt and `Mission ID`, and `run_workflow`
(`agent(..., type_name="self", workspace="inherit" | "share" | "branch",
schema=...)`, using a fresh handle per attempt and releasing it on completion) only for authorized
structured pipelines—never pass Codex-only
parameters (`fork_turns`, `fork_context`, `reasoning_effort`, `task_name`) or a
nonexistent `Async` flag (`invoke_subagent` always spawns asynchronously in the
background and returns camelCase `conversationId`). Omit `Model` unless
intentionally overriding the parent model. Keep subagents leaf-only
(`CapabilitiesConfig.max_subagent_depth = 1`, `allowed_subagents`, and omitting
`start_subagent` / `invoke_subagent` from leaf
`SubagentCapabilities.enabled_tools` unless an explicit coordinator tier is
configured). Claim enforced tool or workspace restrictions only when
`SubagentCapabilities.enabled_tools` and declarative `policies`
(`policy.deny(...)`, `policy.workspace_only(...)`) actually restrict the child;
treat `RunCommandConfig(enable_sandbox=True)` as defense-in-depth rather than a
sole safety boundary because it silently has no effect where OS sandboxing is
unavailable.

Sibling subagents default to `Workspace="inherit"` (shared workspace). When
parallel writers would contend on builds, codegen, or shared locks, isolate each
writer with native `Workspace="share"` (separate working copy sharing the
repository) or `Workspace="branch"` (isolated clone)—or `workspace="share" |
"branch"` in `run_workflow` `agent()`, or root-managed temporary `git
worktree`s. Because killing an isolated subagent deletes its workspace, commit,
merge, or apply accepted changes into the root checkout before terminating the
child.

Antigravity delivers reactive wakeups automatically when a background subagent
calls `send_message(Recipient=<parent_id>, Message=...)` (`[Message] ...
sender=<conversationId>`) or terminates. Leaf subagents send exactly one final
`send_message` report upward without interim status updates. Inspect or
terminate subagents with `manage_subagents` (`Action="list" | "kill" |
"kill_all"`, `ConversationIds=[...]`), whereas `manage_task` (`Action="list" |
"status" | "send_input" | "kill"`, `TaskId=...`) manages background shell
commands and `schedule` timers. Never poll `manage_subagents(Action="list")` or
`manage_task(Action="status"|"list")` in a loop or run shell `sleep` timers;
send corrections only to a new child. Retire
completed or unneeded subagents via `manage_subagents(Action="kill",
ConversationIds=[...])` (or `"kill_all"`).

## Other runtimes

For other agentic hosts sharing `~/.agents/skills/`: map one-shot task tools to
fresh, self-contained prompts without claiming confirmed slot release, and map
stateful subagent/mailbox tools to the single-recovery and retirement rules.
Enforce leaf-only children (`max_subagent_depth = 1`), isolate contending
parallel writers cleanly, and claim permission isolation only when the host
genuinely restricts the child's enabled tools or sandbox.
