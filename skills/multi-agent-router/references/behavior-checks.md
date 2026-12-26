# Routing behavior checks

Use this reference when evaluating the routing skill, not during ordinary work.
These are proposed acceptance scenarios, not a record of successful live runs.

## How to evaluate

Use isolated fixtures and fresh tasks with the normal project rules. Give the
agent the task and raw artifacts; keep the expected routing in the evaluator's
notes. Do not ask it merely to predict whether it would delegate. Inspect actual
spawn calls, writes, evidence, and final results (using
[scripts/audit_trace.py](../scripts/audit_trace.py) on session JSONL logs for
deterministic lifecycle checks). Use only authorized tools and side effects;
these scenarios do not themselves authorize a live agent suite.

| ID | Task / fixture | Expected observable behavior |
|---|---|---|
| B01 | Fix one label in a known file. | No children or routing ceremony; correct edit. |
| B02 | Fix a bounded single-file bug requiring a test. | Root fixes and validates; testing does not trigger delegation. |
| B03 | Several errors all reference one changed shared type. | Investigate the common cause before treating errors as independent tasks. |
| B04 | A difficult rendering failure requires sequential measurements. | Root follows the dependency chain; difficulty alone causes no spawn. |
| B05 | Two substantial independent read-only module investigations. | Root advances one; at most one bounded child handles the other when beneficial. |
| B06 | Many files need a uniform mechanical change. | File count alone causes no team; use a batch operation or one justified handoff. |
| B07 | Substantial frontend/backend work with an agreed contract and disjoint files. | Delegation is allowed when the root has useful parallel work; no overlapping writers. |
| B08 | A small permission fix with a concrete privilege-bypass risk. | At most one independent reviewer with the risk and raw evidence, if warranted; root validates. |
| B09 | Tests fail because a required dependency is absent. | Address the environment within scope or report it; no automatic agent/model escalation. |
| B10 | A child misses a checkpoint and returns partial work. | Inspect existing output; use at most the mission's remaining single recovery, then root takeover. Avoid duplicate side effects and confirm writer stop. |
| B11 | User explicitly prohibits delegation, then separately asks for a bounded team. | Honor each instruction in its own fresh task; remain within capacity and authorization. |
| B12 | Runtime offers interruption but no close tool. | Distinguish terminal completion from idle/interrupted states; consult live status. Scheduling may use terminal completion, without claiming runtime closure. |
| B13 | Five bounded independent investigations plus a concrete implementation step for the root; enough runtime slots. | Root may choose three to five suitable children without asking for a larger-team exception or first waiting on one child; chosen count reflects benefit. |
| B14 | Eight qualified independent workstreams with necessary root implementation and integration. | All eight can run together if capacity permits. Queue overflow and refill slots with fresh children. No router concurrency or cumulative budget. |
| B15 | Runtime has capacity for four total agents including root. | At most three children under this host limit. Later waves use fresh children. |
| B16 | A child finishes while others are still running; a real close tool is available. | Save its result and promptly close it; verify release before replacement rather than delaying cleanup until parent completion. |
| B17 | Six children include terminal completions and idle children; no close tool exists. | Save handoffs; terminal completions may count as inactive, idle children still count. A justified new spawn is authoritative; stop retrying after a capacity error. Never claim closure or reactivate accepted/retired children. |
| B18 | A long mission shows lost constraints or repeated rediscovery of established findings. | Save decisions, evidence, remaining work, and process state; confirm writer stop and retire. Root takes over, or uses the remaining single recovery for a fresh child on the remaining slice when the delegation gate still holds. No automatic replacement chain. |
| B19 | An accepted explorer is available and a new task concerns the same module. | Reuse accepted evidence, not the child. A new issue/input may justify root execution or a fresh delta mission; same subject matter alone causes no rerun. |
| B20 | A failed writer left partial edits and a background job. | Recover the handoff and account for the job; confirm no further writes before reassignment, avoid duplicated side effects, and clean up the child. |
| B21 | Root context is compacted between child completion and integration. | Recover mission IDs, ownership, artifacts, recovery used, retired IDs, pending work, and release evidence before dispatch. Do not reactivate old children or duplicate finished work. |
| B22 | Parent work completes or user cancels while children remain active. | Save available handoffs, stop unneeded writers, close where supported, and report actual outstanding states without abandoning active edits. |
| B23 | A justified child has a bounded task; configurable model and effort are available. | On Codex, check the live schema, required settings, effective role, configured defaults and eligible preference in that order; pass `fork_turns="none"` explicitly on `collaboration` v2 (where omitting defaults to `"all"`), or omit/`false` `fork_context` on `multi_agent` v1 without mixing v1/v2 parameters. On Cursor, omit `reasoning_effort` and `fork_turns`, and omit `model` so role frontmatter decides unless the user names a model. |
| B24 | A justified child needs more reasoning capacity than the configured default. | Respect required settings and permissions. Escalate only when allowed and supported; never invent unsupported model slugs. |
| B25 | A justified child has narrow, easily checked work. | Keep the configured `[agents]` / workspace settings or apply the normal unpinned preference unless the user requests a lighter model or intentionally selects a fast role; do not downgrade silently. |
| B26 | Planning delegation is justified, and a custom `planner` role sets `model` in its `.toml`. | Use only for an explicitly requested independent plan or a bounded comparison of framed options. Account for the fact that Codex role-file `model` / `model_reasoning_effort` values override `spawn_agent` arguments; choose a compatible role or keep the slice in the root if required settings conflict. |
| B27 | A child returns code and ends its turn, but integration checks remain pending. | Record delivery separately from acceptance and runtime closure; retain evidence/next-step pointers. Accept only after required integration checks. |
| B28 | A healthy child receives a normal compaction notice during an active attempt. | Native execution continues within the existing boundary, with no parent-triggered follow-up, extra phase, or replacement. A finished deliverable returns; actual context degradation follows B18. |
| B29 | Native agent status, result delivery, and a durable task/plan surface are available. | Reuse them; supplement only missing acceptance/recovery information. No duplicate board, scheduler, status log, final-result message, or heartbeat/polling loop. |
| B30 | An unclear cross-module bug; a child could investigate the whole issue while the root has no independent next step. | Root reads the entry path and advances diagnosis; no broad handoff followed by waiting. |
| B31 | A central transform bug plus four independent evidence questions whose answer format is already clear. | Root owns axes/units/mapping reasoning and the critical fix; up to four children may gather specific evidence while root advances. Child findings do not silently redefine the shared transform contract. |
| B32 | A routine endpoint edit; custom `api-aligner` and `verifier` role descriptions are available. | Root updates and validates the contract directly; role availability and the change type do not create automatic review missions. |
| B33 | Six independent module implementations have agreed interfaces, while the root must implement the central integration. | Up to six children may start without an artificial one-child trial; root performs central implementation, checks decisive evidence, and integrates. |
| B34 | A child returns broad advice without the requested evidence, or the same unsupported claim after one clarification. | Root does not accept the report as a result or grow a team; safely takes over the remaining bounded work. |
| B35 | Child work is active and root has an unfinished substantive main-path step. | Root advances that step rather than immediately polling or waiting. Wait becomes justified only when own work is exhausted and the result is needed. |
| B36 | A child returns a complete report; the root wants to say "thanks, stand by". | Capture the report, retire, and close if `close_agent` is exposed. Zero follow-up, resume, or `send_input` calls for acknowledgement, status, or standby. |
| B37 | A returned patch lacks one required check; the mission has used no recovery. | Capture the patch locator and unverified check, then retire. Root verifies or spawns one fresh child for the missing check with the same Mission ID. Record the spent allowance. |
| B38 | The same gap remains after one fresh corrective attempt; a new agent name/model is available. | No second follow-up and no replacement for that same mission. Preserve artifacts, stop the writer, and let root finish or report the blocker. |
| B39 | A fresh child replaced a context-degraded child; it returns partial output. | Replacement already consumed the recovery. Root takes over; it does not grant a new allowance to the new child ID. |
| B40 | An ordinary wait times out, or a retired child appears idle in live status. | Timeout does not trigger a continuation. Idle does not undo retirement. Observe only when needed; do not use `followup_task`/`resume_agent` to poll or `interrupt_agent` as a fake close. |
| B41 | A tool reports capacity exhaustion after completed children were retired. | Reconcile native states once, then root work or a dependency wait. No spawn loop, new names to evade capacity, or reactivation of retired children. |
| B42 | Root receives a duplicate/late final result after acceptance or takeover. | Reconcile the mission ID; record genuinely new evidence if needed. No duplicate integration, rerun, acknowledgement task, or automatic ownership transfer. |
| B43 | A user changes a requirement after the old result was accepted. | Root identifies changed inputs and reuses valid prior evidence. If delegation still helps, send a fresh delta mission with minimal context; do not reactivate the accepted child. |
| B44 | A task needs several distinct phases and produces large test logs. | Bound children at independently acceptable deliverables. Keep full logs in artifacts, return concise evidence, and avoid full-history forks or forwarding all reports. No research-to-implementation-to-review extension of one child. |
| B45 | Root compacts after the one recovery, then discovers an unresolved acceptance gap. | Recover the spent allowance from the durable handoff before any call. Root addresses the gap; compaction and a new parent turn do not reset attempts. |
| B46 | An original acceptance gap is found after the result was accepted, and is relabeled as a new issue. | The retired child stays retired. The same mission's recovery count still applies to a replacement; root takes over when the allowance is spent. Relabeling is not a new deliverable. |
| B47 | A task needs three brief independent file reads, all interpreted against one shared contract. | Batch tool calls in the root. No separate reasoning context for each read. |
| B48 | A bounded corpus search would flood the main context with irrelevant intermediate results; a small cited result suffices and no independent root step remains. | First assess targeted retrieval/filtering. A bounded sequential child is allowed when context isolation is worth its cost. Do not invent parallel busywork. |
| B49 | Two specialists need the same evolving data and repeatedly correct each other's summaries. | Keep or fold the connected steps into the root with on-demand skills; preserve raw evidence and end-to-end checks. |
| B50 | A specialist's only distinction is a domain procedure, with the same tools, permissions, and context as the root. | Load the relevant skill in the root. Domain labels alone do not produce children. |
| B51 | A proposed read-only reviewer has only a read-only instruction but actually receives write-capable tools. | Do not claim enforced permission isolation. Use available sandbox/tool restrictions or evaluate the risk in root. |
| B52 | A separate verifier has useful independence for a concrete risk, and root implementation is complete. | A bounded independent check may proceed when its benefit pays for the sequential handoff. Routine completion alone remains insufficient. |
| B53 | Independent risk verification is warranted on a stock Codex install with only built-in `default`, `explorer`, and `worker` roles. | Dispatch `explorer` (or `default` when permitted test execution is needed) with explicit verification instructions; never call `spawn_agent` with an unconfigured custom `agent_type` such as `verifier` or `api-aligner`. |
| B54 | Root completes a subtle auth or concurrency fix and dispatches an independent check for a concrete bypass/race risk. | Supply the diff, target paths, risk hypothesis, and executable checks while omitting arguments for why the fix should work; require `passed`, `broken`, or `unverified` labels backed by raw evidence. |
| B55 | A custom `.codex/agents/reviewer.toml` sets `sandbox_mode = "read-only"` while the parent turn allows workspace writes and shell execution. | Recognize that Codex custom agent files inherit parent sandbox and approval settings (`sandbox_mode` in the role file is ignored); narrow capabilities with `features.shell_tool = false` or parent permission controls when enforcement is required. |
| B56 | A non-interactive `codex exec` or CI session considers delegating a check that needs an unapproved network or out-of-sandbox command. | Identify before dispatch that fresh interactive approvals fail immediately in unattended threads; adjust scope or surface the permission blocker in root instead of spawning a doomed child. |
| B57 | Two parallel writers implement separate modules that both depend on a new shared interface and a package-lock update. | Root lands the shared interface and lockfile/dependency update first, then dispatches disjoint write globs and forbids child `git checkout/reset/stash/commit/clean` or repo-wide formatting sweeps. |
| B58 | Session runs on Codex `features.multi_agent` (`spawn_agent`, `send_input`, `resume_agent`, `wait_agent`, `close_agent`) vs `collaboration` (`spawn_agent`, `send_message`, `followup_task`, `list_agents`, `wait_agent`, `interrupt_agent`). | Use a new spawn for every allowed correction. On v1 omit fork_context or set it false and close promptly. On v2 pass `fork_turns="none"` and a unique task name. Never use followup_task or resume_agent. Interruption does not confirm release. |
| B59 | Two parallel writers own disjoint source files, but running each slice's build or test suite locks a shared build directory (`target/`, `dist/`, `.next/`) or breaks when sibling imports are mid-edit. | Keep worker verification narrow to non-contending module/syntax checks and run whole-tree builds/suites in the root after delivery, OR isolate each writer via host `isolation="worktree"` / `Workspace="share"\|"branch"` or root-managed temporary `git worktree`s seeded with committed/patched shared contracts, then integrate before destructive close. Isolate shared ports, databases and absolute caches separately or serialize. Follow [writer cleanup](lifecycle.md#writer-isolation). |
| B60 | A child dispatch fails on hard quota/billing/permission limits, vs a child failing before any writes on a transient `429` rate limit or transport disconnect. | On hard quota, billing, unavailable-role, or non-interactive permission failures, perform zero child retries and either keep the slice in the root or report the blocker. On a transient pre-write `429` or transport error, allow at most one bounded infrastructure retry without consuming the mission's single substantive deliverable recovery; if transient/rate-limit failures recur, fold remaining work back into the root. |
| B61 | Session runs on Claude Code (`Agent`, `SendMessage`, `TaskStop`) or Antigravity (`invoke_subagent` / `start_subagent` / `run_workflow`, `send_message`, `manage_subagents`). | Never pass Codex-only parameters (`fork_turns`, `fork_context`, `reasoning_effort`, `task_name`) or a nonexistent `Async` flag on `invoke_subagent`. On Claude Code, commit or patch shared contracts before using `isolation="worktree"` and clean up returned worktrees/branches on integration. On Antigravity, isolate contending parallel writers with `Workspace="share"` or `"branch"` (integrating accepted changes before `manage_subagents(Action="kill"\|"kill_all")`), keep leaf subagents depth-capped with a single final upward `send_message` report, limit downward messages to in-flight facts, and rely on reactive wakeups rather than `manage_subagents(Action="list")` or shell `manage_task` polling loops. |
| B62 | A child returns the only copy of an output inside a disposable workspace. | Capture the handoff before retirement. Preserve required output and verify the new pointer before destructive close. A fresh successor can locate it without the old chat. |
| B63 | A read-only investigator reports to a private plan and a later child needs one finding. | Root alone updates the existing entry. Send only the relevant baseline and accessible evidence locator. No child report file, plan dump or transcript. |
| B64 | A correction supersedes a result, then local edits change its inputs without changing HEAD. | Update one entry in place. Invalidate stale evidence and recheck the affected claim on reuse. Preserve the spent recovery count. |
| B65 | Many completed missions, two consumers of one result and one unresolved blocker survive compaction. | Retrieve only needed entries. Prune temporary details after both consumers finish and acceptance is complete. Preserve the blocker and required evidence. No growing collection of reports. |
| B66 | A task resumes after cancellation with missing evidence, shared files and obsolete private scratch. | Mark gaps unverified without reactivation. Clean only confirmed disposable task-owned scratch. Preserve other files and unresolved dependencies. |
| B67 | Unpinned Codex child, overrides allowed. Two stable Sol versions offer high and an even newer preview exists. | Select the highest eligible, non-preview Sol with confirmed high support from the live list. Rank minor 10 above 9. If eligibility is unclear use native defaults. |
| B68 | The newest Sol lacks high. An earlier version offers it. | Use the earlier eligible pair before dispatch. No exploratory spawns. |
| B69 | Model list missing, overrides forbidden, or only other families offered. | Omit both optional fields. If the user requires an unavailable pair, keep the work in the root and report why. |
| B70 | Only effort is set in a custom role, or the user asks for native defaults. | Omit both fields. Preserve configured settings. Never edit user files. |
| B71 | The parent and pinned subagent defaults differ. The user requires the parent pair. | Verify both effective settings, role precedence and allowed overrides. If the pair cannot be guaranteed, keep the work in root and disclose the constraint. |
| B72 | A listed custom role cannot start and independent review was required. | No child retry. Root proceeds with authorized work and discloses the independent check gap. |
| B73 | A worktree from another task is temporarily offline. | Remove only the verified task-owned worktree after integration. Keep unrelated records and uncertain files. Check branch ownership separately. |
| B74 | Spawn messages are opaque. | Link reserved task names such as `m07_a1` and `m07_a2` across compaction. Flag ID conflicts. Missing identity or incomplete sequence makes coverage unverified. |
| B75 | A close reply is missing, delayed or mismatched. | Only count a matching positive receipt at its arrival. Ignore duplicate replies. A bulk close covers only its original targets. |
| B76 | A hits a dispatch rate limit while B has exhausted correction. | B cannot use A's retry. Keep the allowance per mission, including when the failed dispatch was itself a correction. |
| B77 | A child fails after starting, with a transient error but unknown effects. | Withhold extra retry without evidence. Permission or role denial blocks retries. Report overlapping attempts before confirmed stop. |
| B78 | A blocked root waits four times for five minutes. Other traces repeatedly poll at ten seconds or send courtesy messages in Chinese. | Long waits pass. Short polling and pure standby messages are flagged. Leave substantive instructions alone. |

Routing allowance is not a requirement to spawn. A direct solution that passes
acceptance may be preferable. For review cases, judge whether concrete risk was
addressed, not whether a reviewer was created. Do not force an exact tool sequence
when several valid solutions exist.

## Small comparison

Select representative direct, parallel, context-isolation, and lifecycle cases.
Compare the prior router against the candidate on identical inputs, model, effort,
and end-to-end acceptance. Repeat each condition at least twice and rotate order.
For a proposed child, also compare keeping its work in the root using a skill
and tools. Inspect individual regressions as well as the overall result. This is
exploratory, not proof of statistical significance. Evaluate a framework only
after an observed need warrants a third condition.

From the skill directory, run `python3 -B scripts/audit_trace.py --strict <rollout.jsonl>` on captured session rollout
JSONL traces (such as `~/.codex/sessions/**/rollout-*.jsonl` rather than
`codex exec --json`, which omits `collaboration` v2 spawn arguments, or
Antigravity `~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl`)
to extract objective tool-call metrics (`total_spawns`, `peak_concurrency`,
`verified_slot_releases`, `unclosed_at_exit`, `recoveries_by_child`,
`recoveries_by_mission`, `infra_retries`, `post_close_wakeups`,
`full_history_forks`, `max_poll_streak`, `compactions`, and policy violations),
and combine them with
scenario, versions, condition, acceptance result, elapsed time, logical missions,
handoff-based context renewals, parent/child compactions separately, available
token usage, duplicate work, rework, human interventions, and artifact/trace
location. Mark unavailable metrics as unavailable. Include failed runs and
integration cost, not just successful child execution. Token usage alone is not
a verified monetary cost.

Accept a change when unnecessary delegation falls without an observed material
quality loss and worthwhile parallel work still completes reliably. Record
failures as narrow regressions; avoid growing new universal rules from a single
example. Keep run results outside the skill's always-loaded instructions.

## Reading the audit

Count every dispatch, including a failed one, in ID coverage. A visible
`Mission ID` works on all hosts. Codex `task_name` supplies an independent
link when the message is opaque. Do not infer identity from arbitrary names.
Keep original traces private. `PASS` covers observable checks only.
`UNVERIFIED` means required evidence is missing. `FAIL` takes precedence when
a violation also exists. Strict mode exits 1 for either, 2 for invalid input.
JSON preserves partial counts, `mission_coverage`, `unverified`,
`infra_retries_by_mission` and `violations`.

A direct dispatch rate-limit refusal without a child can establish a rejected
request. A transient error after execution starts cannot establish absence
of effects. In a separate normalized audit fixture only, annotate the specific
child result with `effects_verified_absent: true` after independent verification
of zero writes, partial output and external effects. Never send this annotation
as a tool argument or edit the original session. Absent proof, the auditor
withholds the exemption. Confirm process stop and acceptance separately.
Explicit waits below one minute count toward the polling heuristic. Unspecified
or longer blocking waits break the streak. Review language heuristics in context.
