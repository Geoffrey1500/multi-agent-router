# Subagent lifecycle

Read the relevant section when writing, recovering, resuming or cleaning up.
Root owns lifecycle operations. Children return once and end their turn.

## Mission identity and recovery record

Identify a mission by deliverable, inputs and acceptance criteria. Use a
unique `Mission ID: m07` as the first message line. A changed input or new
issue needs a distinct deliverable to qualify as new work. An original gap
remains the same mission even after acceptance or a change of role, model,
agent ID or wording. Count attempts across turns and compaction.

Reuse native IDs and the existing plan. If necessary for compaction, use one
private root-owned scratch file outside tracked source. Record only missing
state at dispatch, handoff, recovery, acceptance and retirement.

- Mission, baseline, child ID, attempt number and ownership.
- Delivery, acceptance, recovery and infrastructure retry counts, evidence
  and next action.
- Retired IDs, writer/process state, closure and observed capacity.

Carry the locator, open dependencies and blockers through compaction. Recover
only relevant entries. If state is unclear, check native status once and
reconcile before acting. Never respawn on uncertainty.

## Handoff

For a narrow lookup give the question, paths and citation format. For larger
missions add contract, revision, diff, permitted actions and stop point.
Read-only children write nothing. Only root updates the shared plan.
For independent verification supply claims, paths, named risk and executable
checks without persuasive framing. Require `passed | broken | unverified`
per claim with execution or code-path evidence.

Request one final handoff with outcome, decisions and reasons, changed paths,
evidence locators, commands and exit codes or unrun checks, open risks and
next step. Writers report active PIDs and ports, both empty on exit.

## Writer isolation

Root settles shared types, schemas, codegen, migrations and dependencies first.
Give writers disjoint paths. Forbid HEAD, index and stash mutations, sweeping
formatting, unowned lockfile edits and lingering jobs. Use shared checkouts
only for non-contending file or module checks. Root runs whole-tree builds
and integration suites after delivery.

For conflicting builds, locks or half-edited imports use separate native
workspaces or root-created temporary Git worktrees outside the checkout.
Verify the committed baseline and apply authorized contract patches before
dispatch. Isolate databases, ports, absolute caches and build outputs across
trees separately. If isolation fails, serialize the work.

Before deleting a workspace, verify writer stop, integrate accepted changes
and preserve required outputs. Remove only a worktree you created for this
task after checking its exact path and confirming every change, including
untracked and ignored files, is preserved or disposable. Never use repository-wide
`git worktree prune` or force removal. Check scratch branch ownership, references
and integration separately before deletion. Preserve uncertain state and report it.

## Hand off before retirement

1. Root captures the handoff in the current mission entry. Mark missing,
   partial or cancelled evidence unverified. Retire the attempt immediately
   after capture. Never wake it for a report, correction or cleanup.
2. Check that referenced outputs survive destructive closure. Preserve unique
   results in an authorized stable location and update pointers. If blocked,
   protect the only copy. Close promptly when safe through an exposed close
   tool. Record closure only on a successful receipt for the target.
3. Confirm writer and background job stop through runtime/process evidence
   and the handoff before transferring ownership. Preserve ownership if unclear.
4. Validate separately. Fix small gaps in root. Reconcile duplicate or late
   results by ID and retain only new evidence. They cannot transfer ownership
   or restart work.

## Keep handoffs current

- Keep one live entry per needed result. For dependencies, blockers or
  pending acceptance, update in place by deliverable and name the consumer
  or exit condition. Use existing evidence. Avoid duplicate reports, indexes,
  transcripts, secrets and append-only logs.
- **Read on demand.** Relay only the baseline and accessible path plus symbol,
  test or section. Recheck revision, local edits and inputs before reuse.
  Mark stale or missing evidence unverified and recheck the affected slice.
- **Prune at milestones, resume and exit.** Replace stale pointers. Drop
  temporary detail after acceptance and last use. Preserve required plans,
  history and evidence. Keep IDs, recovery counts and ownership until closure.
  Keep unresolved work discoverable across interruptions. Remove only this
  task's confirmed disposable, unreferenced scratch. Never bulk-delete by age or name.

## Recovery and context

Default to one initial attempt and at most one fresh corrective child per
mission. User budgets prevail. Never resume, wake or reassign a child. Send
only necessary in-flight facts within scope. A replacement for lost context
or scope clarification consumes the same allowance.

Before retrying, retire the prior attempt, confirm writer stop and record
the unmet criterion, new evidence or changed condition, remaining slice and
stop point. Recheck the delegation gate. Use a fresh child ID and minimal
context with the same Mission ID and incremented attempt number. If the
cause persists or recovery is spent, root completes the work or reports the
blocker. Report any missing required independent check.

- Hard quota, billing, model entitlement, permission or unavailable role
  failures allow zero child retries. Root takes over.
- For capacity errors reconcile once, then work in root or wait.
- For transient `429`, `502`, `503` or transport errors allow one bounded
  infrastructure retry per mission outside the corrective allowance only
  after confirming zero writes and zero external side effects. Check
  execution records, affected resources and process state. Missing evidence
  requires reconciliation first. If uncertain, withhold the extra retry.
  On recurrence finish sequentially in root.
- Partial deliverables or edits require validation and count any replacement
  against the corrective allowance. Resolve uncertain side effects before
  repeating actions.

Split pipelines at independently verifiable outputs. Limit forks, reads and
returns to relevant evidence. Healthy native compaction and ordinary wait
timeouts never justify restarting. Respect native context management.

## Waiting, capacity and exit

Queue work while full. Use notifications and batch waits only on needed
results after root work is exhausted. Check status on a missed checkpoint
or unresolved state. Avoid polling and unchanged reports.

Count a child until confirmed closure when a close tool exists. Without one,
terminal completion may count as inactive for scheduling while release remains
unconfirmed. Idle and interrupted states prove neither closure nor capacity.
Actual spawn success or capacity errors govern scheduling. Never loop spawns,
archive user chats, delete sessions or kill a shared server to free slots.

Before the final response reconcile this task's children, preserve results,
stop unneeded writers and report unresolved states. Keep routine lifecycle
details in the record.
