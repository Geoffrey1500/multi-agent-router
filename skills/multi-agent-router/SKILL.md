---
name: multi-agent-router
description: Decide whether to spawn subagents or stay single-agent, managing delegation briefs, disjoint ownership, evidence-based acceptance, and cleanup. Use for parallel workstreams or independent review; skip for routine edits/reads.
license: LicenseRef-MITNC-1.0
metadata:
  short-description: Route subagents with clean boundaries, evidence, and lifecycle discipline
---

# Multi-Agent Router

Keep the main conversation, problem framing, plan, shared contracts, and
connected reasoning in the root. Load domain skills and tool details on demand.
Use parallel tool calls in the root for independent reads or commands that need
no separate reasoning context. Honor the user's team or model preference and the
runtime's actual permissions.

## Choose a context boundary

Before delegating, identify both an output the root can verify independently and
a concrete reason a separate context pays for its setup, latency, token, and
integration cost. Keep steps in the root when they share evolving state or need
frequent cross-boundary corrections. Role names, available custom agents, task
length, difficulty, file count, routine testing, and spare slots alone never
justify spawning. Plan and revise plans in the root; use a planner child only
when the user requests an independent second opinion or a bounded comparison of
already framed options.

A child is worthwhile only under one of these archetypes:

- **Contract-first parallel work**: Independent substantial investigations or
  implementations run concurrently while the root advances substantive main-path
  work. For parallel writers in a shared checkout, lock shared interfaces,
  schemas, lockfiles, and codegen in the root first, keep write paths strictly
  disjoint, and restrict worker checks to non-contending module/file scopes
  (deferring whole-tree builds or shared-lock suites to root integration). When
  each writer must run conflicting builds, codegen, migrations, or package-wide
  test suites, isolate writers via host workspace/worktree isolation or
  root-managed temporary `git worktree`s seeded with the contract baseline, then
  integrate diffs and remove temporary workspaces/worktrees/branches before exit.
- **Context-isolating sidecar**: A bounded search, log triage, or large-input
  analysis would flood the main thread with irrelevant intermediate output after
  considering targeted retrieval, tool filtering, and native compaction. A
  sequential handoff is valid when context preservation outweighs handoff cost.
- **Unprimed independent check**: A named concrete risk (such as an auth bypass,
  race, or producer/consumer drift) warrants a fresh-context check, or a task
  needs an actually enforced narrower tool/permission boundary. Prompt text
  alone neither isolates writes nor grants permissions.

Before dispatch, state each child's deliverable and owned scope plus the root's
next substantive step (or the isolation/verification purpose when sequential).
Do not invent busywork to justify parallelism. Verify that parent sandbox,
network, and approval settings permit the child's required commands—especially
in non-interactive runs where fresh approval prompts fail immediately. The root
keeps user communication, integration, and final acceptance.

## Dispatch and acceptance

Read [lifecycle](references/lifecycle.md) and only the active runtime's section
of [host settings](references/hosts.md) before the first dispatch; reuse them
while current. Use the host's native agent tools.

Apply no router limit to concurrent children or cumulative spawns. Respect
actual host capacity, resource contention and user constraints. When full,
queue independent work and dispatch fresh children as capacity returns.
Launch qualified parallel slices without an artificial one-child trial. Children
must not spawn agents. Remind parallel writers that they share the working tree
and must preserve others' edits.

Select roles that actually exist in the current tool schema: built-in `explorer`
for read-heavy investigation or read-only checks, `worker` for owned edits,
`default` when mixed capabilities are needed, or a configured custom role (such
as a project or user `verifier` or `api-aligner`) only when exposed. Role
descriptions suggesting proactive use do not bypass the delegation gate. Follow the
[host model policy](references/hosts.md) before dispatch. On Codex, apply the
adaptive preference only when model overrides are permitted and no setting is
pinned. Keep the slice in the root if required settings are unavailable.

Give each child one fixed deliverable with a unique `Mission ID: <id>` (reused
only when replacing that exact mission) and minimal fresh context (pass
`fork_turns="none"` when exposed, omit/`false` `fork_context` on v1, or use a
fresh prompt; keep large logs in artifacts):

- Objective, input baseline, and only relevant dependencies. Point to exact
  source symbols, tests or artifact sections the child can read on demand.
- Owned files, permitted side effects, dependencies, and an observable stop
  point (for writers: no git HEAD/index/stash mutations, no unowned formatting
  sweeps, and no lingering background processes).
- For independent verifiers: exact claims, diff/target paths, named risk, and
  executable checks—omit persuasive arguments for why the change should work.
- Acceptance criteria, required checks, remaining recovery allowance, and one
  compact final handoff: outcome, non-obvious decision and reason, changed
  paths, decisive evidence, commands and exit codes, blockers and writer state.
  Link bulky results instead of sending them. No per-child report files.

Advance root work while parallel children run; wait only when a child's output
becomes an actual dependency. Inspect decisive evidence and integration checks
in the root rather than trusting a lossy summary.

## Completion and recovery

Each child gets one attempt on one bounded deliverable. Split long pipelines
at independently verifiable outputs before dispatch. Send only necessary
in-flight facts within the original scope. **Hand off before retirement.** Root
captures usable pointers or flags missing evidence, then immediately retires
the attempt, even on failure. Check acceptance separately. Keep one current
entry per needed result in the existing plan, updated in place. Revalidate on
reuse and prune spent pointers at milestones and exit per [lifecycle](references/lifecycle.md).
Never depend on a retired chat. Confirm writer and background-process stop before
transferring file ownership. Close retired children promptly through a
real close tool (such as `close_agent` or `manage_subagents`) when exposed;
interruption or idle status alone does not prove closure or released capacity.
Accepted or retired children receive no acknowledgements, status checks, standby holds, or new assignments;
reuse their evidence instead.

Default to one initial execution plus at most one targeted recovery per logical
mission for substantive deliverable gaps. Every delegated retry requires a
new child ID, fresh context and the same Mission ID. Never resume or wake an
old child for corrections. Keep retry counts across compaction. Name the unmet criterion,
new evidence, and remaining slice; after that single recovery, the root finishes
the work or reports the blocker. Distinguish runtime failures from deliverable
gaps: never retry hard quota, billing, permission, or unavailable-role errors in
children; reconcile slot-capacity errors once before waiting or doing root work;
and allow at most one bounded infrastructure retry on a transient rate-limit
(`429`) or transport failure that produced zero writes or side effects (if it
recurs, fold the slice back into the root). Ordinary wait timeouts and healthy
child compactions do not trigger restarts.

## Maintain the policy

Use [behavior checks](references/behavior-checks.md) and
[scripts/audit_trace.py](scripts/audit_trace.py) when changing routing rules or
auditing session traces. Compare end-to-end acceptance, latency, handoff loss,
and token usage on identical inputs against keeping the slice in the root with
skills and tools; fold one unnecessary child back into the root loop at a time.
User instructions and repository rules override this skill's defaults. The
single-recovery budget is an operational guardrail.

Design reference. [Anthropic, Building agents — When to fold
subagents into your main agent loop](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop).

Copyright (c) 2026 Multi-Agent Router contributors
