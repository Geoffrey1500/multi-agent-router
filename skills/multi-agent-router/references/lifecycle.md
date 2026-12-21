# Subagent lifecycle

Read before the first dispatch; consult only relevant sections afterward.
Root owns lifecycle operations. Children return a bounded result and end their
turn; they do not wait for assignments or choose the next phase.

## Mission identity and recovery record

A logical mission is a deliverable against named inputs and acceptance criteria.
Changing agent ID, role, task name, model, or wording does not create a new mission.
New work identifies a changed requirement/input or newly discovered issue with
a separate deliverable; related subject matter alone does not justify rerunning.
An unmet original acceptance criterion remains the same mission, even if found
after acceptance; relabeling it as a new issue does not reset recovery.

Reuse native IDs and the existing plan/handoff. Only if that cannot survive
compaction, use one small private root-owned scratch file outside tracked
source for this task. Do not duplicate fields available in durable native state:

- Mission ID, deliverable/input baseline, child ID, owned files.
- Delivery/acceptance state, recovery used (default 0/1), evidence, next action.
- Retired IDs, writer/process state, observed runtime closure/release.

Delivery progresses from running to delivered to accepted. One recovery may
return incomplete work to delivered. Retire each attempt after handoff, even
if native status says idle. Root acceptance may finish later; retirement does
not prove slot release.

Update at dispatch, delivery, recovery, acceptance, or retirement, not periodically.
Carry the record locator, open dependencies and blockers through compaction.
Recover only the relevant entries and artifacts before dispatch. Query native
status once if live state is unclear. Unknown state warrants reconciliation,
not another spawn or "continue". Check current files before using old handoffs.

## Handoff brief and return contract

Keep narrow read-only lookups to a compact question, target paths, and desired
citation format. For substantial implementation or verification missions, structure
the brief so the child needs zero conversation history:

- **Mission & deliverable**: `Mission ID: <mission-id>` and the single checkable output (keep the same `Mission ID` on any fresh-context replacement so recovery accounting links both runs).
- **Baseline & facts**: Current revision/diff, contract constraints, and artifact paths.
- **Boundary**: Exact owned write paths (or `read-only`), forbidden actions (no
  child spawns; no `git checkout/switch/reset/stash/commit/clean`; no repo-wide
  formatters or lockfile edits outside owned paths; no conflicting ports/locks),
  and stop point.
- **Unprimed verifier rule**: For independent risk/review missions, provide exact
  claims, diff/target paths, named risk, and check commands—omit arguments for
  why the change should work, and require `passed | broken | unverified` per
  claim backed by execution or code-path evidence.
- **Final handoff**: Use the normal final response once. Return the outcome,
  any decision and reason not clear from the work, changed paths, evidence
  locators, exact checks and exit codes (or unrun), unresolved risks/next step
  and active PIDs/ports (`none` required on writer exit). Prefer a precise
  pointer into existing output over a long report. Read-only children write
  nothing. Only root updates the shared plan.

Before dispatching parallel writers in a shared checkout, complete shared type,
schema, codegen, migration, and dependency-install steps in the root so workers
never race on lockfiles or generated files. Stay in the shared tree only when
worker checks are module- or file-local and do not contend on shared build
directories (`target/`, `dist/`, `.next/`), databases, ports, or half-edited
sibling imports; run whole-tree builds and integration suites in the root after
delivery. When parallel writers must each compile or run contending suites,
isolate them via host workspace/worktree support (`isolation="worktree"` or
`Workspace="share" | "branch"`) or root-managed temporary `git worktree`s
outside the checkout. Because isolated clones/worktrees branch from committed
refs rather than dirty working-tree files, commit or patch shared contract
baselines first; after verifying writer stop and integrating accepted diffs in
the root (before any host `kill` that deletes isolated child workspaces), remove
temporary worktrees and scratch branches (`git worktree remove` / `git worktree
prune`) before exit.

## Hand off before retirement

1. Root captures the handoff in the existing mission entry. For partial,
   missing or cancelled returns, use available evidence and mark gaps unverified.
   Retire the attempt immediately after capture. Never wake it for a report.
2. Before destructive close or cleanup, check needed references survive the
   child's workspace. Preserve unique required outputs at an authorized stable
   location and update their pointers. If blocked, protect the only copy and
   flag the gap. Close promptly when safe via a real exposed tool and record
   its result. Do not keep a standby pool.
3. Confirm writer stop from runtime/process evidence and the handoff before
   transferring files. Account for child-started background jobs; a final message
   does not stop them. If stop is unconfirmed, preserve ownership.
4. Validate separately. Fix small gaps in root. For a material missing
   criterion, choose root takeover or the recovery below.

Accepted/retired children receive no assignments. Reuse their findings. A changed
input may justify a fresh delta mission under the delegation gate, not replaying
the old work. Duplicate/late results do not restart a mission or transfer ownership;
reconcile their IDs and retain only genuinely new evidence.

## Keep handoffs small and current

- **Keep one live entry per result.** For open dependencies, blockers or
  pending acceptance, update in place by deliverable, including on correction.
  Name the consumer or exit condition. A pointer suffices when the source,
  test or required report already explains the result. No per-child reports,
  parallel index, transcripts, secrets or append-only history.
  Example: `M7 @rev+input | parser::decode + test_empty (exit 0) | empty
  stays unknown to avoid false zero | pending export check by M9`.
- **Read on demand.** Give a successor the relevant baseline and precise
  path plus symbol, test or section. If the plan is private, relay only the
  needed facts and accessible references. Never forward whole plans, logs
  or chat histories. Keep independent checks unprimed. Before reuse, check
  the target, revision, local edits and relevant inputs. On drift or a dead
  link, mark the claim unverified and recheck the affected slice before use.
- **Prune at milestones, resume and exit.** Replace superseded pointers.
  Once the last consumer and acceptance are done, drop temporary detail.
  Fold enduring decisions into existing code, tests or maintained docs when
  in scope. Preserve required plans, evidence and history. Keep minimal IDs,
  recovery counts and ownership state available through task closure. Look
  them up by mission instead of replaying the roster into root context.
  No routine archive. Remove only this task's own disposable scratch when
  confirmed unreferenced and safe. Never bulk-delete by age or name. Keep
  unresolved work discoverable across interruption or cancellation.

## Recovery and context

Default to one initial execution plus at most one fresh corrective child per
logical mission. A new child ID and minimal fresh context are mandatory for
every retry, including infrastructure retries. Track the substantive allowance
across child IDs, root turns, and compaction; user budgets prevail. Ordinary
in-flight answers within the same scope do not consume it or expand the mission.

Before recovery, record the unmet criterion, new evidence/changed condition,
remaining slice, and stop point. Do not reissue the whole assignment or send
"continue", "check again", or "keep improving". One scope clarification uses this
same allowance. After it is spent, or the same cause persists, root completes
remaining work or reports the blocker; do not abandon the authorized main task.

Never reuse a child for correction. For lost constraints or repeated rediscovery,
save decisions, evidence, changed files, remaining work, and process state.
Confirm writer stop and retire before a justified replacement takes only the
remaining slice. Replacement spends the same allowance. Recheck the original
purpose; a parallel-only mission with no useful parallel root work stays in root.
Context isolation or independent verification may still justify a bounded child.

Prevent growth with minimal forks, targeted reads, bounded output, and artifact
pointers. Split known long pipelines at independently acceptable deliverables
before dispatch; do not extend a child through research, implementation, and
review phases. Healthy native compaction inside an active attempt needs no
restart. Do not invent token thresholds or override native context management.

## Waiting, capacity, and exit

Use observed host limits and user constraints. The router sets no numeric
concurrency or lifetime spawn budget. Keep new work queued while full and
refill available slots with fresh attempts when justified.

Use native notifications; wait only on a needed result after root work is
exhausted. Batch relevant waits/status rather than short polling or unchanged
reports. A normal timeout is not failure and never authorizes restarting.
A missed agreed checkpoint warrants an evidence-based status check.

With a close tool, count the child until closure is confirmed. Without one,
terminal completion may count as inactive for scheduling, but release remains
unconfirmed. Idle/interrupted states do not prove free capacity. Actual spawn
success/capacity errors are authoritative: after an error reconcile once, then
do root work or wait. Never loop spawns, revive retired children to evade limits,
archive user chats, delete sessions, or kill the shared server for slots.

Repair environment failures rather than adding agents; escalate models only
for demonstrated reasoning limitations, within the same recovery allowance.
Separate runtime infrastructure errors from substantive deliverable gaps:

- **Hard quota, billing, model-entitlement, or permission blocks** (including
  non-interactive approval failures or unavailable roles): zero child retries;
  keep the slice in the root or report the blocker immediately.
- **Slot-capacity limits**: reconcile live/retired children once (`close_agent`
  / `list_agents` / `manage_subagents`), then advance root work or wait on a
  real dependency.
- **Transient rate-limit (`429`), `502`/`503` overload, or transport/stream
  drops before any child writes or external side effects**: allow at most one
  bounded infrastructure retry without consuming the mission's single
  substantive deliverable recovery. If transient or rate-limit errors recur,
  stop spawning concurrent children and finish sequentially in the root.
- **Post-edit or partial-output failures**: once a child has modified files or
  produced partial deliverables, confirm writer stop first; any fresh
  replacement uses the mission's single substantive recovery.

Validate partial output and avoid duplicate external side effects.

Before root's final response, reconcile all children from this task, retain
results, stop unneeded writers using available tools, and report unresolved
states. Never wake retired children for cleanup. Lifecycle details stay in the
record; user reporting focuses on outcomes. These are behavioral instructions,
not host-enforced limits or proof of reduced token usage.
