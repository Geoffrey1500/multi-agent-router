# Multi-Agent Router

[中文](README.md) · [Skill](skills/multi-agent-router/SKILL.md) · [MIT + NO CLAUDE](LICENSE)

A Codex skill for deciding when to delegate, keeping parallel edits separate, and checking the result before accepting a handoff.

If both the frontend and backend fail on the same field, the main agent investigates the shared contract first. Once the contract is stable, independent changes can proceed in parallel. The main agent runs the integration check and owns the final answer.

## Install

Download or clone the repository. Run this from its root to install for your user account. It stops if the destination already exists. For a single project, copy the entire `skills/multi-agent-router` folder into that project's `.agents/skills/` instead. Use one location to avoid duplicate entries.

```sh
(
  set -eu
  dest="$HOME/.agents/skills/multi-agent-router"
  mkdir -p "$HOME/.agents/skills"
  if [ -e "$dest" ] || [ -L "$dest" ]; then
    echo "Already installed: $dest" >&2
    exit 1
  fi
  cp -R skills/multi-agent-router "$dest"
)
```

Type `$multi-agent-router` in Codex. If missing, restart the client and check [skill discovery](https://developers.openai.com/codex/skills/). To update, back up the old folder outside the discovery paths and copy in the new one. To uninstall, move the installed copy out of the skills directory.

The skill needs no additional API key, MCP server, or custom roles. Delegation requires native subagent tools and can increase token usage. Instructions alone cannot enforce read-only access, isolate files, or grant permissions. Notes for other hosts are provided for adaptation.

## Try it

- `$multi-agent-router Fix a typo in the README.` Expect a direct edit by the main agent.
- `$multi-agent-router Investigate slow imports and broken export encoding in parallel. Read only. Cite both call paths.` If independent, the main agent can investigate one path and delegate the other.
- `$multi-agent-router Get an independent check for duplicate writes in this change. Include reproduction steps and any unverified assumptions.` The reviewer gets the risk and raw diff. The main agent verifies the evidence.

Each child owns one deliverable. Capture its result before retirement. A missing deliverable normally gets at most one recovery in a fresh context. See the [lifecycle rules](skills/multi-agent-router/references/lifecycle.md).

## Model preference

When no setting is pinned, overrides are allowed, and a live subagent catalog is available, request the newest stable Sol that supports `high`. For example, choose `gpt-6.2-sol` over `gpt-6.1-sol` if both qualify. Choose 6.1 when only 6.1 qualifies. This is guidance for Codex. A request alone does not establish which model ran.

If settings are pinned or unclear, overrides are restricted, or no eligible pair can be verified, omit both arguments and rely on Codex. If a required model is unavailable, the main agent explains the constraint and keeps the work.

Ask for native defaults or specify a pair in your prompt. To pin a single version persistently, merge these keys into your existing configuration under one `[agents]` table.

```toml
[agents]
default_subagent_model = "gpt-6.2-sol"
default_subagent_reasoning_effort = "high"
```

Native subagent defaults can differ from the parent. An explicit parent match requires checking both fields and allowed overrides. Role settings can override spawn arguments. See [Codex precedence](https://developers.openai.com/codex/subagents/) and the [selection policy](skills/multi-agent-router/references/hosts.md). Installing the skill leaves your configuration untouched.

## Local checks

The optional audit script and tests use the Python standard library. Python 3.11 or later is recommended. Run these commands from the repository root.

```sh
python3 -B -m unittest discover -s tests
python3 -B skills/multi-agent-router/scripts/audit_trace.py --strict --no-close-tool examples/handoff.json
```

The [synthetic trace](examples/handoff.json) has one completed child and no close tool. Expect `PASS` with one spawn and zero confirmed slot releases. Use distinct `task_name` values such as `m07_a1` and `m07_a2` where supported, starting each message with `Mission ID: m07`. The report shows identified attempts out of all dispatches. Missing identity or retry evidence yields `UNVERIFIED`. A violation yields `FAIL`. Strict mode exits 1 for either, 2 for invalid input. A trace check only covers observable events. See [behavior scenarios](skills/multi-agent-router/references/behavior-checks.md).

**Keep raw sessions and reports private.** The script reads the given input locally and prints to the terminal. Paths, task identifiers and tool arguments may disclose sensitive details. Use minimal synthetic examples when reporting problems.

## License

This project is source available under [MIT + NO CLAUDE (MITNC-1.0)](LICENSE). The license permits use, modification, redistribution and commercial use by everyone except Anthropic and the other parties defined in Section 2. Keep the copyright and permission notices when redistributing. Section 2 also applies to derivative works.

Independent users may choose their own tools for their own purposes. This grants Anthropic no rights to retain the work, train on it or use it for evaluation. See the [full terms](LICENSE) and [license project](https://github.com/the-shop/mitnc).
