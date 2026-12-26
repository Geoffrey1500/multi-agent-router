---
name: multi-agent-router
description: Decide whether to spawn subagents or stay single-agent, managing delegation briefs, disjoint ownership, evidence-based acceptance, and cleanup. Use for parallel workstreams or independent review; skip for routine edits/reads.
license: LicenseRef-MITNC-1.0
metadata:
  short-description: Route subagents with clean boundaries, evidence, and lifecycle discipline
---

# Multi-Agent Router

Default to one agent. Honor user and project instructions, team preferences
and actual permissions. Root owns framing, planning, shared contracts,
connected reasoning, communication, integration and acceptance. Batch
independent reads or commands in root.

## Decide

Require an independently checkable result and a benefit worth the handoff
cost. Delegate only for one of these reasons.

- **Parallel work** — substantial independent slices while root advances
  the main task. Fix shared contracts first and assign disjoint ownership.
- **Context isolation** — bounded analysis would overwhelm root even after
  targeted retrieval, filtering and native compaction.
- **Independent check** — a named risk warrants an unprimed review or an
  enforced narrower permission boundary. Instructions alone cannot enforce it.

The last two can run sequentially. Keep tightly coupled work in root.
Difficulty, length, routine tests, roles and free slots alone do not qualify.
Use a planner only for a requested independent opinion or bounded comparison
of already framed options.

## Dispatch

State each owner, scope and output, plus root's next work or the reason for
a sequential handoff. Check tools, sandbox, network and approvals first.
Unattended runs cannot rely on fresh approvals. Use a suitable exposed role
such as explorer for reads, worker for edits, default for mixed work or a
matching custom role. If unavailable, root takes over and reports any unmet
independence requirement. Respect required model and effort. Check the
[active host section](references/hosts.md) for unfamiliar surfaces, model
selection or permission details. Never silently downgrade.

Use native tools with minimal fresh context. On Codex pass `fork_turns="none"`
when exposed. Otherwise omit or disable `fork_context` when supported.
On Cursor use a fresh Task, omit `resume` and leave the model to the role
unless the user names one.
Start the message with a session-unique ID such as `Mission ID: m07`.
When Codex exposes `task_name`, use an opaque name such as
`m07_a1`, then `m07_a2` and so on for every retry including infrastructure
failures. Keep the prefix fixed. Other hosts use the message identity.

Specify one deliverable, baseline, ownership, allowed actions, stop point,
checks and remaining recovery allowance. No child spawns. Read-only children
write nothing. Provide exact claims, paths, risk and checks for independent
review without arguing the case. Before dispatching writers, consult
[writer isolation](references/lifecycle.md#writer-isolation) and remind
shared-tree writers to preserve others' work.

Dispatch qualified parallel slices within host capacity and resource limits.
Queue excess work. The router adds no concurrency or lifetime cap. Advance
root work and wait only on real dependencies.

## Finish

**Hand off before retirement.** Request one concise final result with changed
paths, decisions, evidence pointers, checks and exit codes, blockers and
writer state. Record it or flag missing evidence, then retire immediately.
Preserve outputs before closing safely. Only a successful close receipt proves
closure. Verify writer and process stop before transferring ownership. Root
checks acceptance separately. Update existing plan entries in place and
revalidate evidence before reuse.

Never wake or reassign a retired child. Default to one fresh corrective child
per logical mission across compaction. Before retrying, resolving uncertain
state or cleaning up, consult [lifecycle](references/lifecycle.md). An extra
transient infrastructure retry requires proof of no writes, partial outputs
or external effects. Never retry permission, quota or unavailable-role failures.
Timeouts and healthy compaction do not justify restart.

For policy changes use [behavior checks](references/behavior-checks.md)
and [trace auditing](scripts/audit_trace.py). Compare acceptance, latency,
handoff loss and tokens against root-only work on identical inputs.

Design reference. [Anthropic, Building agents — When to fold
subagents into your main agent loop](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop).

Copyright (c) 2026 Multi-Agent Router contributors
