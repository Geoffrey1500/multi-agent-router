# Host settings

Read the relevant section when the live schema, permissions or model choice
need clarification. Use the current tools, role descriptions and constraints.
If a role is unavailable even when listed, root takes over and reports any
missing independent check. Never silently downgrade required settings.
For any host, verify required model and effort before dispatch. If a
substitution occurs, report it and flag the affected result as unverified.

## Codex

### Choose by exposed tools

| Surface | Dispatch | Running and retirement |
| --- | --- | --- |
| `features.multi_agent` with `send_input` and `close_agent` | `spawn_agent` with `fork_context=false` or omit it. Do not mix in `fork_turns` or `task_name`. | Send only necessary in-flight facts via `send_input`. Never use `resume_agent`. Close retired children promptly when safe. |
| `collaboration` with `send_message` and `interrupt_agent` | `spawn_agent` with explicit `fork_turns="none"`. Omission can copy full history. Do not pass `fork_context`. | `send_message` only queues facts for a running child. Never use `followup_task`. Interruption stops a turn without proving closure, release or process stop. |

Use only exposed fields. If the schema differs, follow its actual capabilities.
Start each dispatch with its mission ID, e.g. `Mission ID: m07`. When
`task_name` is available, reserve an opaque session-unique mission prefix
(`m` plus digits) and append `_a` plus the attempt number starting at 1.
Use `m07_a1`, `m07_a2`, etc. Increment for every attempt including infrastructure
retries. Keep the mission prefix fixed. Never encode business details.

Respect host depth and capacity. Forbid child spawns even if tools are
exposed. Use `wait_agent` for dependencies and `list_agents` when available
to reconcile uncertain state. Confirm closure only by a successful close
receipt. Follow [recovery rules](lifecycle.md#recovery-and-context).

### Model and reasoning

Honor user and workspace requirements within live tool restrictions. Check
the effective custom role in project `.codex/agents/*.toml` or user
`~/.codex/agents/*.toml` (project wins on collision). Role `model` and
`model_reasoning_effort` override corresponding spawn arguments. Check
both fields for compatibility when only one is set. Spawn arguments take
precedence over `agents.default_subagent_model` and
`agents.default_subagent_reasoning_effort`. Otherwise native resolution
uses parent settings or the selected model's default effort.

- **Native defaults** — omit both fields when requested or when either
  setting is pinned and no override is required. Preserve role and configured
  defaults. Omission alone cannot guarantee a parent match.
- **Required settings** — for an explicit pair or required parent match,
  resolve the target model and effort and check both against role, defaults,
  allowed overrides and model support. Use a compatible role and pass
  supported overrides only where needed and permitted. If the match cannot
  be established, explain the constraint and keep work in root. Distinguish
  requested settings from confirmed selection and disclose substitutions.
- **Unpinned preference** — where overrides are allowed, consult the current
  model list (e.g. `list_agent_models`) once per unchanged session. Prefer
  the highest listed Sol ID supporting `high` and eligible for normal use.
  Exclude previews. Match exact IDs against `^gpt-([0-9]+)(?:\.([0-9]+))?-sol$`
  and rank numeric major then minor (omitted minor is zero). Request the
  listed ID with `reasoning_effort="high"` in fresh context. If eligibility,
  availability or support is uncertain, omit both fields. Never guess IDs,
  probe by spawning or edit settings.

### Permissions and isolation

Subagents inherit parent sandbox and approval policy. Custom role
`sandbox_mode`, `approval_policy`, `model_provider` and `mcp_servers` cannot
override the session. Use supported restrictions such as disabling
`features.shell_tool`, `features.apps`, `features.plugins`, `features.memories`
or `features.request_permissions_tool`, and supported skill configuration.
Verify actual access before claiming enforcement. In unattended runs fresh
approval requests fail immediately. Hosted ChatGPT Work shares parent tools
without local role files or OS sandbox controls. Desktop `--worktree` separates
chats. Siblings share the checkout and index unless separately isolated.

## Cursor

Put the mission identity in the prompt on this and all subsequent hosts.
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
plan or admin limits block the configured one. Report substitutions without retrying.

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
first. Integrate the returned diff and follow [writer cleanup](lifecycle.md#writer-isolation).
Use `TaskStop` when exposed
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
`send_message` report upward without interim status updates. Use
`manage_subagents(Action="list")` for reconciliation. `manage_task` controls
background shell commands and timers. Avoid polling or shell sleep loops.
After preserving outputs, retire children individually with
`manage_subagents(Action="kill", ConversationIds=[...])` and verify each receipt.

## Other runtimes

For other agentic hosts sharing `~/.agents/skills/`: map one-shot task tools to
fresh, self-contained prompts without claiming confirmed slot release, and map
stateful subagent/mailbox tools to the single-recovery and retirement rules.
Enforce leaf-only children (`max_subagent_depth = 1`), isolate contending
parallel writers cleanly, and claim permission isolation only when the host
genuinely restricts the child's enabled tools or sandbox.
