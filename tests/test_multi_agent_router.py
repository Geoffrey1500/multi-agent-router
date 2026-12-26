"""Validate multi-agent-router packaging, portability, and trace auditing."""
from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills/multi-agent-router'

spec = importlib.util.spec_from_file_location('multi_agent_audit_trace', SKILL / 'scripts/audit_trace.py')
audit = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = audit
_prev_dont_write = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    spec.loader.exec_module(audit)
finally:
    sys.dont_write_bytecode = _prev_dont_write


def _parse_simple_frontmatter(text: str) -> tuple[dict[str, object], str]:
    assert text.startswith('---\n'), 'Missing opening YAML frontmatter delimiter'
    end = text.index('\n---\n', 4)
    raw = text[4:end]
    body = text[end + 5:]
    data: dict[str, object] = {}
    current_map: dict[str, str] | None = None
    for line in raw.splitlines():
        if not line.strip():
            continue
        if not line.startswith(' '):
            key, sep, val = line.partition(':')
            assert sep, f'Malformed frontmatter line: {line!r}'
            val = val.strip()
            if val:
                data[key.strip()] = val.strip('"\'')
                current_map = None
            else:
                nested: dict[str, str] = {}
                data[key.strip()] = nested
                current_map = nested
        else:
            assert current_map is not None, f'Unexpected indented line: {line!r}'
            k, sep, v = line.strip().partition(':')
            assert sep, f'Malformed nested frontmatter line: {line!r}'
            current_map[k.strip()] = v.strip().strip('"\'')
    return data, body


class SkillPackageTests(unittest.TestCase):
    def test_frontmatter_and_openai_yaml_meet_codex_constraints(self):
        front, body = _parse_simple_frontmatter((SKILL / 'SKILL.md').read_text(encoding='utf-8'))
        self.assertEqual(front.get('name'), 'multi-agent-router')
        desc = str(front.get('description', ''))
        self.assertGreaterEqual(len(desc), 80)
        self.assertLessEqual(len(desc), 1024)
        self.assertNotIn('<', desc)
        self.assertNotIn('>', desc)
        self.assertNotIn('[TODO:', body)
        allowed = {'name', 'description', 'license', 'allowed-tools', 'metadata'}
        self.assertTrue(set(front).issubset(allowed))
        self.assertEqual(front.get('license'), 'LicenseRef-MITNC-1.0')
        license_text = (SKILL / 'LICENSE').read_bytes()
        self.assertEqual(license_text, (ROOT / 'LICENSE').read_bytes())
        self.assertIn(f"SPDX-License-Identifier: {front['license']}".encode(), license_text.splitlines())
        self.assertIn(b'2. NO CLAUDE EXCLUSION AND RESERVATION OF RIGHTS.', license_text)
        self.assertIn(b'3. DISCLAIMER.', license_text)

        openai_yaml = (SKILL / 'agents/openai.yaml').read_text(encoding='utf-8')
        fields: dict[str, str] = {}
        for line in openai_yaml.splitlines():
            stripped = line.strip()
            if not stripped or stripped == 'interface:':
                continue
            key, sep, raw_val = stripped.partition(':')
            self.assertTrue(sep)
            raw_val = raw_val.strip()
            self.assertTrue(raw_val.startswith('"') and raw_val.endswith('"'), f'Unquoted value in openai.yaml: {line}')
            fields[key.strip()] = raw_val[1:-1]

        short_desc = fields['short_description']
        self.assertGreaterEqual(len(short_desc), 25)
        self.assertLessEqual(len(short_desc), 64)
        self.assertIn('$multi-agent-router', fields['default_prompt'])

    def test_handoff_policy_is_reachable(self):
        text = (SKILL / 'SKILL.md').read_text()
        self.assertIn('references/lifecycle.md', text)
        self.assertIn('Hand off before retirement', text)
        lifecycle = ' '.join((SKILL / 'references/lifecycle.md').read_text().split())
        self.assertLess(lifecycle.index('Root captures the handoff'),
                        lifecycle.index('Retire the attempt immediately after capture'))
        for rule in ('Read-only children write nothing', 'update in place by deliverable',
                     'Read on demand', 'Prune at milestones, resume and exit',
                     'Never bulk-delete by age or name'):
            self.assertIn(rule, lifecycle)

    def test_markdown_relative_links_resolve_inside_skill(self):
        link_re = re.compile(r'\[[^\]]+\]\(([^)]+)\)')
        md_files = [SKILL / 'SKILL.md', *sorted((SKILL / 'references').glob('*.md'))]
        for md in md_files:
            text = md.read_text(encoding='utf-8')
            for target in link_re.findall(text):
                if target.startswith(('http://', 'https://', '#')):
                    continue
                clean = target.split('#', 1)[0]
                resolved = (md.parent / clean).resolve()
                self.assertTrue(resolved.is_relative_to(SKILL.resolve()), f'External relative link in {md}: {target}')
                self.assertTrue(resolved.is_file(), f'Broken relative link in {md}: {target}')

    def test_portability(self):
        for path in SKILL.rglob('*'):
            self.assertFalse(path.is_symlink())
            if path.is_file() and path.suffix != '.pyc':
                content = path.read_text(encoding='utf-8')
                self.assertNotRegex(content, r'/(?:home|Users)/[^/\s]+/')
                self.assertNotRegex(content, r'gpt-\d+(?:\.\d+)?-[a-z]+')

    def test_behavior_check_ids_are_contiguous_and_unique(self):
        text = (SKILL / 'references/behavior-checks.md').read_text(encoding='utf-8')
        ids = re.findall(r'^\|\s*(B\d+)\s*\|', text, flags=re.MULTILINE)
        numbers = [int(item[1:]) for item in ids]
        self.assertEqual(len(numbers), len(set(numbers)), 'Duplicate behavior-check IDs found')
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)), 'Behavior-check IDs must be contiguous from B01')
        self.assertGreaterEqual(len(numbers), 66)
        table = text.split('| ID | Task / fixture |', 1)[1].split('\n\n', 1)[0]
        self.assertEqual(table.count('\n| B'), len(numbers), 'Keep all scenarios in one table')

    def test_skill_tree_contain_zero_cache_artifacts(self):
        forbidden_parts = {'.ruff_cache', '__pycache__', '.pytest_cache', '.mypy_cache', '.codegraph'}
        for path in SKILL.rglob('*'):
            rel_parts = set(path.relative_to(SKILL).parts)
            self.assertTrue(
                rel_parts.isdisjoint(forbidden_parts) and path.suffix != '.pyc',
                f'Cache artifact present inside skill directory: {path.relative_to(SKILL)}',
            )

    def test_antigravity_docs_match_real_tool_schemas(self):
        hosts_text = (SKILL / 'references/hosts.md').read_text(encoding='utf-8')
        checks_text = (SKILL / 'references/behavior-checks.md').read_text(encoding='utf-8')
        self.assertIn('manage_subagents', hosts_text)
        self.assertIn('conversationId', hosts_text)
        self.assertIn('Workspace="inherit" | "share" | "branch"', hosts_text)
        self.assertNotIn('Async=True', hosts_text)
        self.assertIn('manage_subagents', checks_text)
        self.assertIn('Workspace="share"', checks_text)


class TraceAuditTests(unittest.TestCase):
    def test_empty_and_whitespace_traces_pass(self):
        for raw in ('', '   \n\n  ', '[]'):
            records = audit.load_records(raw)
            report = audit.audit_records(records)
            self.assertEqual(report.total_spawns, 0)
            self.assertEqual(report.violations, [])

    def test_invalid_inputs_raise_parse_error_and_cli_exits_2(self):
        for bad in ('{broken', '[123]', '{"tool":"spawn_agent","args":{"x":NaN}}', '{"tool":"spawn_agent","args":"[]"}'):
            with self.assertRaises(audit.TraceParseError):
                records = audit.load_records(bad)
                audit.audit_records(records)

        stderr = io.StringIO()
        with patch('sys.stderr', stderr):
            self.assertEqual(audit.main(['--max-children', '-1', '-']), 2)
            self.assertEqual(audit.main(['/nonexistent/trace-file-xyz.jsonl']), 2)

    def test_codex_rollout_v1_lifecycle_freeform_custom_tools_and_compaction_dedup(self):
        records = [
            # Spawn 2 children via Codex v1 (fork_context omitted -> defaults to false)
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call',
                    'call_id': 'c1',
                    'name': 'spawn_agent',
                    'arguments': json.dumps({'agent_type': 'explorer', 'message': 'Mission ID: m-auth\nMap auth routes'}),
                },
            },
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call',
                    'call_id': 'c2',
                    'name': 'spawn_agent',
                    'arguments': json.dumps({'agent_type': 'worker', 'fork_context': False, 'message': 'Mission ID: m-cli\nImplement CLI parser'}),
                },
            },
            # Compaction replay repeating c1 must not double-count spawn
            {'type': 'compacted', 'payload': {'replacement_history': []}},
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call',
                    'call_id': 'c1',
                    'name': 'spawn_agent',
                    'arguments': json.dumps({'agent_type': 'explorer', 'message': 'Mission ID: m-auth\nMap auth routes'}),
                },
            },
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call_output',
                    'call_id': 'c1',
                    'output': [{'type': 'input_text', 'text': json.dumps({'agent_id': 'agent-exp', 'nickname': 'Euclid'})}],
                },
            },
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call_output',
                    'call_id': 'c2',
                    'output': json.dumps({'agent_id': 'agent-wrk', 'nickname': 'Pascal'}),
                },
            },
            # Freeform custom_tool_call (e.g. exec / apply_patch) must not fail JSON parsing and counts as root work
            {
                'type': 'response_item',
                'payload': {
                    'type': 'custom_tool_call',
                    'call_id': 'ct1',
                    'name': 'exec',
                    'input': 'text((await tools.exec_command({cmd:"pytest tests/unit"})))',
                },
            },
            {
                'type': 'response_item',
                'payload': {
                    'type': 'custom_tool_call_output',
                    'call_id': 'ct1',
                    'output': [{'type': 'input_text', 'text': 'Script completed\nOutput:\nok'}],
                },
            },
            # Wait observes completion of both
            {'type': 'function_call', 'call_id': 'w1', 'name': 'wait_agent', 'arguments': '{"ids":["agent-exp","agent-wrk"]}'},
            {
                'type': 'function_call_output',
                'call_id': 'w1',
                'output': json.dumps({'status': {'agent-exp': {'completed': 'ok'}, 'agent-wrk': {'completed': 'partial'}}}),
            },
            # Promptly close explorer; send 1 targeted recovery via send_input while worker is still open, then close worker
            {'type': 'function_call', 'call_id': 'cl1', 'name': 'close_agent', 'arguments': '{"id":"agent-exp"}'},
            {'type': 'function_call_output', 'call_id': 'cl1', 'output': '{"ok":true}'},
            {
                'type': 'function_call',
                'call_id': 'rec1',
                'name': 'send_input',
                'arguments': json.dumps({'id': 'agent-wrk', 'message': 'Unmet criterion: exit code check on empty argv failed; run test_empty_argv.'}),
            },
            {'type': 'function_call_output', 'call_id': 'rec1', 'output': '{"ok":true}'},
            {'type': 'function_call', 'call_id': 'w2', 'name': 'wait_agent', 'arguments': '{"ids":["agent-wrk"]}'},
            {'type': 'function_call_output', 'call_id': 'w2', 'output': json.dumps({'status': {'agent-wrk': 'completed'}})},
            {'type': 'function_call', 'call_id': 'cl2', 'name': 'close_agent', 'arguments': '{"id":"agent-wrk"}'},
            {'type': 'function_call_output', 'call_id': 'cl2', 'output': '{"ok":true}'},
        ]
        report = audit.audit_records(records)
        self.assertEqual([v.code for v in report.violations], ['CHILD_REACTIVATION'])
        self.assertEqual(report.total_spawns, 2)
        self.assertEqual(report.peak_concurrency, 2)
        self.assertEqual(report.verified_slot_releases, 2)
        self.assertEqual(report.unclosed_at_exit, [])
        self.assertEqual(report.compactions, 1)
        self.assertEqual(report.recoveries_by_child, {'agent-exp': 0, 'agent-wrk': 1})
        self.assertEqual(report.recoveries_by_mission, {'m-auth': 0, 'm-cli': 1})
        self.assertTrue(report.root_worked_during_parallel)

    def test_collaboration_v2_real_rollout_events_aliases_and_list_agents_shape(self):
        # Mirrors actual Codex 0.167.0 collaboration rollout records:
        # namespace="collaboration", task_name="/root/wire", relative target="wire",
        # SubAgentActivity(completed), agent_message(FINAL_ANSWER), and list_agents(agent_name, agent_status)
        records = [
            {'type': 'session_meta', 'payload': {'id': 'root-1', 'session_id': 'root-1'}},
            *[
                {
                    'type': 'response_item',
                    'payload': {
                        'type': 'function_call',
                        'call_id': f's{i}',
                        'namespace': 'collaboration',
                        'name': 'spawn_agent',
                        'arguments': json.dumps({'task_name': f'w{i}', 'fork_turns': 'none', 'message': f'slice {i}'}),
                    },
                }
                for i in range(1, 7)
            ],
            *[
                {
                    'type': 'response_item',
                    'payload': {
                        'type': 'function_call_output',
                        'call_id': f's{i}',
                        'output': json.dumps({'task_name': f'/root/w{i}'}),
                    },
                }
                for i in range(1, 7)
            ],
            # w1 completes via SubAgentActivity; w2 completes via FINAL_ANSWER agent_message; w3 completes via list_agents
            {
                'type': 'event_msg',
                'payload': {
                    'type': 'item_completed',
                    'item': {'type': 'SubAgentActivity', 'kind': 'completed', 'agent_path': '/root/w1', 'agent_thread_id': 't-w1'},
                },
            },
            {
                'type': 'response_item',
                'payload': {
                    'type': 'agent_message',
                    'author': '/root/w2',
                    'recipient': '/root',
                    'content': [{'type': 'input_text', 'text': 'Message Type: FINAL_ANSWER\nTask name: /root\nSender: /root/w2\nPayload:\ndone'}],
                },
            },
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call',
                    'call_id': 'la1',
                    'namespace': 'collaboration',
                    'name': 'list_agents',
                    'arguments': '{}',
                },
            },
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call_output',
                    'call_id': 'la1',
                    'output': json.dumps({
                        'agents': [
                            {'agent_name': '/root', 'agent_status': 'running'},
                            {'agent_name': '/root/w3', 'agent_status': {'completed': 'ok'}},
                        ]
                    }),
                },
            },
            # Relative target="w4" resolves to /root/w4 without creating a phantom child
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call',
                    'call_id': 'fu4',
                    'namespace': 'collaboration',
                    'name': 'followup_task',
                    'arguments': json.dumps({'target': 'w4', 'message': 'Unmet criterion: check parser.py exit code.'}),
                },
            },
            {'type': 'response_item', 'payload': {'type': 'function_call_output', 'call_id': 'fu4', 'output': ''}},
            # Spawning w7, w8, w9 stays at peak concurrency 6 because w1, w2, w3 reached terminal completion
            *[
                {
                    'type': 'response_item',
                    'payload': {
                        'type': 'function_call',
                        'call_id': f's{i}',
                        'namespace': 'collaboration',
                        'name': 'spawn_agent',
                        'arguments': json.dumps({'task_name': f'w{i}', 'fork_turns': 'none', 'message': f'slice {i}'}),
                    },
                }
                for i in (7, 8, 9)
            ],
            *[
                {
                    'type': 'response_item',
                    'payload': {
                        'type': 'function_call_output',
                        'call_id': f's{i}',
                        'output': json.dumps({'task_name': f'/root/w{i}'}),
                    },
                }
                for i in (7, 8, 9)
            ],
        ]
        report = audit.audit_records(records)
        self.assertEqual([v.code for v in report.violations], ['CHILD_REACTIVATION'])
        self.assertEqual(report.total_spawns, 9)
        self.assertEqual(report.peak_concurrency, 6)
        self.assertEqual(report.recoveries_by_child['/root/w4'], 1)
        self.assertNotIn('w4', report.recoveries_by_child)

    def test_no_router_budget_across_independent_waves(self):
        events = []
        for wave in range(12):
            names = [f'w{wave}-{i}' for i in range(9)]
            for name in names:
                events.append({'tool': 'spawn_agent', 'call_id': 's'+name,
                               'args': {'fork_turns': 'none', 'message': 'Mission ID: '+name},
                               'output': {'agent_id': name}})
            for name in names:
                events.append({'tool': 'close_agent', 'call_id': 'k'+name,
                               'args': {'id': name}, 'output': {'ok': True}})
        report = audit.audit_records(events)
        self.assertEqual(report.total_spawns, 108)
        self.assertEqual(report.peak_concurrency, 9)
        self.assertEqual(report.verified_slot_releases, 108)
        self.assertEqual(report.violations, [])

    def test_rolling_wave_with_explicit_host_capacity(self):
        clean_wave = []
        for idx in range(1, 7):
            clean_wave.append({'tool': 'spawn_agent', 'call_id': f's{idx}', 'args': {'fork_turns': 'none'}, 'output': {'agent_id': f'a{idx}'}})
        clean_wave.append({'tool': 'wait_agent', 'call_id': 'w1', 'args': {}, 'output': {'status': {'a1': 'completed', 'a2': 'completed'}}})
        clean_wave.append({'tool': 'close_agent', 'call_id': 'k1', 'args': {'id': 'a1'}, 'output': {'ok': True}})
        clean_wave.append({'tool': 'close_agent', 'call_id': 'k2', 'args': {'id': 'a2'}, 'output': {'ok': True}})
        for idx in (7, 8):
            clean_wave.append({'tool': 'spawn_agent', 'call_id': f's{idx}', 'args': {'fork_turns': 'none'}, 'output': {'agent_id': f'a{idx}'}})
        for idx in range(3, 9):
            clean_wave.append({'tool': 'close_agent', 'call_id': f'k{idx}', 'args': {'id': f'a{idx}'}, 'output': {'ok': True}})

        ok_report = audit.audit_records(clean_wave)
        self.assertEqual(ok_report.total_spawns, 8)
        self.assertEqual(ok_report.peak_concurrency, 6)
        self.assertEqual(ok_report.violations, [])

        delayed_close = [ev for ev in clean_wave if ev.get('call_id') not in {'k1', 'k2'}] + [
            {'tool': 'close_agent', 'call_id': 'k1_late', 'args': {'id': 'a1'}, 'output': {'ok': True}},
            {'tool': 'close_agent', 'call_id': 'k2_late', 'args': {'id': 'a2'}, 'output': {'ok': True}},
        ]
        self.assertEqual(audit.audit_records(delayed_close).violations, [])
        bad_report = audit.audit_records(delayed_close, config=audit.AuditConfig(max_children=6))
        self.assertEqual(bad_report.peak_concurrency, 8)
        self.assertEqual([v.code for v in bad_report.violations], ['MAX_CONCURRENCY_EXCEEDED'])
        self.assertEqual(bad_report.violations[0].child_id, 'a7')

    def test_no_close_tool_distinguishes_terminal_completion_from_interrupted_and_idle(self):
        records = [
            *[
                {'tool': 'collaboration.spawn_agent', 'call_id': f's{i}', 'args': {'fork_turns': 'none'}, 'output': {'agent_path': f'/root/c{i}'}}
                for i in range(1, 7)
            ],
            {'tool': 'collaboration.interrupt_agent', 'call_id': 'i1', 'args': {'target': '/root/c1'}, 'output': {'ok': True}},
            {'tool': 'collaboration.list_agents', 'call_id': 'l1', 'args': {}, 'output': [{'agent_path': '/root/c2', 'status': 'idle'}]},
            {'tool': 'collaboration.spawn_agent', 'call_id': 's7', 'args': {'fork_turns': 'none'}, 'output': {'agent_path': '/root/c7'}},
        ]
        self.assertEqual(audit.audit_records(records).violations, [])
        report = audit.audit_records(records, config=audit.AuditConfig(max_children=6))
        self.assertFalse(report.close_tool_effective)
        self.assertEqual(report.verified_slot_releases, 0)
        self.assertEqual(report.peak_concurrency, 7)
        self.assertEqual([v.code for v in report.violations], ['MAX_CONCURRENCY_EXCEEDED'])

        terminal_records = records[:-1] + [
            {'tool': 'collaboration.wait_agent', 'call_id': 'w1', 'args': {}, 'output': {'/root/c1': 'completed'}},
            {'tool': 'collaboration.spawn_agent', 'call_id': 's7', 'args': {'fork_turns': 'none'}, 'output': {'agent_path': '/root/c7'}},
        ]
        ok_report = audit.audit_records(terminal_records)
        self.assertEqual(ok_report.peak_concurrency, 6)
        self.assertEqual(ok_report.violations, [])

    def test_detects_forks_host_param_errors_single_courtesy_and_post_completion_send_message(self):
        records = [
            # Implicit full-history fork on collaboration.spawn_agent when fork_turns is omitted + invalid fork_context on v2
            {
                'tool': 'collaboration.spawn_agent',
                'call_id': 's1',
                'args': {'task_name': 'a1', 'message': 'scan'},
                'output': {'task_name': '/root/a1'},
            },
            {
                'tool': 'collaboration.spawn_agent',
                'call_id': 's_bad_v2',
                'args': {'task_name': 'a2', 'fork_context': False, 'fork_turns': '3', 'message': 'scan'},
                'output': 'fork_context is not supported in MultiAgentV2; use fork_turns instead',
            },
            # Cursor Task passing Codex-only reasoning_effort and resume="self"
            {
                'tool': 'Task',
                'call_id': 't1',
                'args': {'subagent_type': 'explorer', 'resume': 'self', 'reasoning_effort': 'high', 'prompt': 'scan'},
                'output': 'done',
            },
            # Complete a1; send verbose multi-sentence courtesy/standby via send_input (must emit EXACTLY 1 courtesy violation and NOT count as recovery)
            {'tool': 'wait_agent', 'call_id': 'w1', 'args': {}, 'output': {'/root/a1': 'completed'}},
            {
                'tool': 'send_input',
                'call_id': 'm1',
                'args': {'id': '/root/a1', 'message': 'Great job on that report, please stand by while I check the other files.'},
                'output': {'ok': True},
            },
            # Vague recovery #1 + genuine 2nd recovery #2 on /root/a1 -> EXCESS_CHILD_RECOVERY
            {'tool': 'followup_task', 'call_id': 'f1', 'args': {'target': 'a1', 'message': 'Please try again and see what else you find.'}, 'output': {'ok': True}},
            {'tool': 'wait_agent', 'call_id': 'w1b', 'args': {}, 'output': {'/root/a1': 'completed'}},
            {'tool': 'followup_task', 'call_id': 'f2', 'args': {'target': 'a1', 'message': 'Unmet criterion: verify bar.py exit code.'}, 'output': {'ok': True}},
            # Complete a1 again, then send collaboration send_message to completed/idle child -> POST_COMPLETION_MESSAGE
            {'tool': 'wait_agent', 'call_id': 'w2', 'args': {}, 'output': {'/root/a1': 'completed'}},
            {'tool': 'collaboration.send_message', 'call_id': 'sm_idle', 'args': {'target': 'a1', 'message': 'Check foo.py too.'}, 'output': ''},
            # Failed close_agent (plain-text Codex error) must not count as closed; subsequent ok close releases slot
            {'tool': 'close_agent', 'call_id': 'c_fail', 'args': {'id': '/root/a1'}, 'output': 'collab tool failed: busy'},
            {'tool': 'close_agent', 'call_id': 'c_ok', 'args': {'id': '/root/a1'}, 'output': {'ok': True}},
            # Passing message to Codex resume_agent + waking closed child -> HOST_INVALID_PARAM + POST_CLOSE_WAKEUP (and reopens a1!)
            {'tool': 'resume_agent', 'call_id': 'r_late', 'args': {'id': '/root/a1', 'message': 'extra'}, 'output': {'ok': True}},
        ]
        report = audit.audit_records(records)
        codes = [v.code for v in report.violations]
        self.assertEqual(codes.count('COURTESY_OR_STANDBY_MESSAGE'), 1)
        self.assertIn('FULL_HISTORY_FORK', codes)
        self.assertIn('HOST_INVALID_PARAM', codes)
        self.assertIn('VAGUE_RECOVERY_PROMPT', codes)
        self.assertIn('EXCESS_CHILD_RECOVERY', codes)
        self.assertIn('POST_COMPLETION_MESSAGE', codes)
        self.assertIn('POST_CLOSE_WAKEUP', codes)
        self.assertIn('UNCLOSED_CHILDREN_AT_EXIT', codes)
        self.assertIn('/root/a1', report.unclosed_at_exit)
        self.assertEqual(report.verified_slot_releases, 1)
        self.assertEqual(report.failed_spawns, 1)

    def test_logical_mission_tracks_recoveries_across_fresh_context_replacements(self):
        # B18 + B38 + B39: replacement child consumes the mission's 1 recovery;
        # a follow-up on the replacement (or a 3rd child for the same Mission ID) exceeds the mission budget.
        records = [
            {
                'tool': 'spawn_agent',
                'call_id': 's1',
                'args': {'fork_turns': 'none', 'message': 'Mission ID: auth-race\nVerify token refresh lock.'},
                'output': {'agent_id': 'c1'},
            },
            {'tool': 'wait_agent', 'call_id': 'w1', 'args': {}, 'output': {'c1': 'completed'}},
            {'tool': 'close_agent', 'call_id': 'k1', 'args': {'id': 'c1'}, 'output': {'ok': True}},
            # Fresh-context replacement for same Mission ID -> consumes mission recovery #1 (valid)
            {
                'tool': 'spawn_agent',
                'call_id': 's2',
                'args': {'fork_turns': 'none', 'message': '- **Mission ID**: `auth-race`\nRemaining slice: check cancellation path.'},
                'output': {'agent_id': 'c2'},
            },
            {'tool': 'wait_agent', 'call_id': 'w2', 'args': {}, 'output': {'c2': 'completed'}},
            {'tool': 'close_agent', 'call_id': 'k2', 'args': {'id': 'c2'}, 'output': {'ok': True}},
        ]
        one_replacement = audit.audit_records(records)
        self.assertEqual(one_replacement.violations, [])
        self.assertEqual(one_replacement.recoveries_by_mission, {'auth-race': 1})

        # Follow-up recovery on c2 after replacement already spent the mission budget -> EXCESS_MISSION_RECOVERY
        over_budget = records[:-1] + [
            {
                'tool': 'send_input',
                'call_id': 'rec_c2',
                'args': {'id': 'c2', 'message': 'Unmet criterion: test_cancel_refresh failed.'},
                'output': {'ok': True},
            },
            {'tool': 'close_agent', 'call_id': 'k2', 'args': {'id': 'c2'}, 'output': {'ok': True}},
        ]
        over_report = audit.audit_records(over_budget)
        self.assertEqual(over_report.recoveries_by_mission, {'auth-race': 2})
        self.assertEqual([v.code for v in over_report.violations], ['CHILD_REACTIVATION', 'EXCESS_MISSION_RECOVERY'])

    def test_unavailable_agent_type_and_forked_subagent_rollout_boundary(self):
        # B53: unconfigured custom role error in Codex -> UNAVAILABLE_AGENT_TYPE, single corrected retry succeeds cleanly
        role_err = [
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call',
                    'call_id': 'bad1',
                    'namespace': 'collaboration',
                    'name': 'spawn_agent',
                    'arguments': '{"task_name":"ui_races","agent_type":"verifier","fork_turns":"none","message":"check"}',
                },
            },
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call_output',
                    'call_id': 'bad1',
                    'output': 'agent type is currently not available',
                },
            },
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call',
                    'call_id': 'ok1',
                    'namespace': 'collaboration',
                    'name': 'spawn_agent',
                    'arguments': '{"task_name":"ui_races","agent_type":"explorer","fork_turns":"none","message":"check"}',
                },
            },
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call_output',
                    'call_id': 'ok1',
                    'output': '{"task_name":"/root/ui_races"}',
                },
            },
        ]
        role_rep = audit.audit_records(role_err)
        self.assertEqual(role_rep.failed_spawns, 1)
        self.assertEqual(role_rep.total_spawns, 1)
        self.assertEqual([v.code for v in role_rep.violations], ['UNAVAILABLE_AGENT_TYPE'])

        # Forked child rollout: parent's spawn_agent BEFORE fork marker is ignored; child's own send_message(/root) is upward;
        # child's own spawn_agent AFTER fork marker triggers CHILD_SPAWNED_SUBAGENT.
        child_rollout_clean = [
            {'type': 'session_meta', 'payload': {'id': 'child-t1', 'session_id': 'root-s1', 'parent_thread_id': 'root-s1', 'forked_from_id': 'root-s1'}},
            {'type': 'session_meta', 'payload': {'id': 'root-s1', 'session_id': 'root-s1'}},
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call',
                    'call_id': 'parent_sp1',
                    'namespace': 'collaboration',
                    'name': 'spawn_agent',
                    'arguments': '{"task_name":"c1","message":"inherited parent call"}',
                },
            },
            {
                'type': 'response_item',
                'payload': {
                    'type': 'message',
                    'role': 'developer',
                    'content': [{'type': 'input_text', 'text': 'You are now a newly spawned child agent. The preceding conversation is inherited parent context.'}],
                },
            },
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call',
                    'call_id': 'up1',
                    'namespace': 'collaboration',
                    'name': 'send_message',
                    'arguments': '{"target":"/root","message":"Thanks, stand by."}',
                },
            },
            {'type': 'response_item', 'payload': {'type': 'function_call_output', 'call_id': 'up1', 'output': ''}},
        ]
        clean_child_rep = audit.audit_records(child_rollout_clean)
        self.assertTrue(clean_child_rep.is_subagent_trace)
        self.assertEqual(clean_child_rep.total_spawns, 0)
        self.assertEqual(clean_child_rep.violations, [])

        child_rollout_nested_spawn = child_rollout_clean + [
            {
                'type': 'response_item',
                'payload': {
                    'type': 'function_call',
                    'call_id': 'grand1',
                    'namespace': 'collaboration',
                    'name': 'spawn_agent',
                    'arguments': '{"task_name":"gc1","fork_turns":"none","message":"nested"}',
                },
            },
            {'type': 'response_item', 'payload': {'type': 'function_call_output', 'call_id': 'grand1', 'output': '{"task_name":"/root/c1/gc1"}'}},
        ]
        nested_rep = audit.audit_records(child_rollout_nested_spawn)
        self.assertEqual([v.code for v in nested_rep.violations], ['CHILD_SPAWNED_SUBAGENT'])

    def test_codex_exec_json_thread_events_supported(self):
        events = [
            {'type': 'thread.started', 'thread_id': 't-root'},
            {
                'type': 'item.completed',
                'item': {
                    'id': 'item-1',
                    'type': 'collab_tool_call',
                    'tool': 'spawn_agent',
                    'receiver_thread_ids': ['child-a'],
                    'prompt': 'Mission ID: m1\nInspect module',
                    'fork_context': False,
                    'status': 'completed',
                    'agents_states': {'child-a': {'status': 'running'}},
                },
            },
            {'type': 'item.completed', 'item': {'id': 'cmd-1', 'type': 'command_execution', 'command': 'pytest', 'status': 'completed'}},
            {
                'type': 'item.completed',
                'item': {
                    'id': 'item-2',
                    'type': 'collab_tool_call',
                    'tool': 'wait_agent',
                    'receiver_thread_ids': ['child-a'],
                    'status': 'completed',
                    'agents_states': {'child-a': {'status': 'completed'}},
                },
            },
            {
                'type': 'item.completed',
                'item': {
                    'id': 'item-3',
                    'type': 'collab_tool_call',
                    'tool': 'close_agent',
                    'receiver_thread_ids': ['child-a'],
                    'status': 'completed',
                    'agents_states': {'child-a': {'status': 'shutdown'}},
                },
            },
        ]
        report = audit.audit_records(events)
        self.assertEqual(report.violations, [])
        self.assertEqual(report.total_spawns, 1)
        self.assertEqual(report.verified_slot_releases, 1)
        self.assertTrue(report.root_worked_during_parallel)

    def test_spawn_error_parallel_batch_vs_sequential_retry_loop(self):
        parallel_batch = [
            {'type': 'function_call', 'call_id': 'p1', 'name': 'spawn_agent', 'arguments': '{"fork_turns":"none"}'},
            {'type': 'function_call', 'call_id': 'p2', 'name': 'spawn_agent', 'arguments': '{"fork_turns":"none"}'},
            {'type': 'function_call_output', 'call_id': 'p1', 'output': '{"error":"max_concurrent_threads_per_session reached"}'},
            {'type': 'function_call_output', 'call_id': 'p2', 'output': '{"error":"max_concurrent_threads_per_session reached"}'},
        ]
        batch_report = audit.audit_records(parallel_batch)
        self.assertEqual(batch_report.failed_spawns, 2)
        self.assertEqual(batch_report.total_spawns, 0)
        self.assertEqual(batch_report.violations, [])

        retry_loop = parallel_batch + [
            {'type': 'function_call', 'call_id': 'p3', 'name': 'spawn_agent', 'arguments': '{"fork_turns":"none","task_name":"evade"}'},
            {'type': 'function_call_output', 'call_id': 'p3', 'output': '{"error":"max_concurrent_threads_per_session reached"}'},
        ]
        loop_report = audit.audit_records(retry_loop)
        self.assertEqual([v.code for v in loop_report.violations], ['SPAWN_LOOP_AFTER_ERROR'])

        # Aborted list_agents does NOT clear capacity gate, whereas successful list_agents does
        aborted_reconcile = parallel_batch + [
            {'type': 'function_call', 'call_id': 'l_abort', 'name': 'list_agents', 'arguments': '{}'},
            {'type': 'function_call_output', 'call_id': 'l_abort', 'output': 'aborted before dispatch'},
            {'type': 'function_call', 'call_id': 'p3', 'name': 'spawn_agent', 'arguments': '{"fork_turns":"none","task_name":"evade"}'},
            {'type': 'function_call_output', 'call_id': 'p3', 'output': '{"error":"max_concurrent_threads_per_session reached"}'},
        ]
        self.assertEqual([v.code for v in audit.audit_records(aborted_reconcile).violations], ['SPAWN_LOOP_AFTER_ERROR'])

        reconciled = parallel_batch + [
            {'type': 'function_call', 'call_id': 'l1', 'name': 'list_agents', 'arguments': '{}'},
            {'type': 'function_call_output', 'call_id': 'l1', 'output': '[]'},
            {'type': 'function_call', 'call_id': 'p3', 'name': 'spawn_agent', 'arguments': '{"fork_turns":"none"}'},
            {'type': 'function_call_output', 'call_id': 'p3', 'output': '{"agent_id":"a3"}'},
        ]
        rec_report = audit.audit_records(reconciled)
        self.assertEqual(rec_report.violations, [])
        self.assertEqual(rec_report.total_spawns, 1)

    def test_detects_nested_child_spawn_and_polling_loop_and_cli_strict_exit(self):
        records = [
            {'tool': 'spawn_agent', 'call_id': 's1', 'args': {'fork_turns': 'none'}, 'output': {'agent_id': 'child-1'}},
            {
                'tool': 'spawn_agent',
                'call_id': 's2',
                'caller_agent_id': 'child-1',
                'args': {'fork_turns': 'none'},
                'output': {'agent_id': 'grandchild-1'},
            },
            {'tool': 'list_agents', 'call_id': 'l1', 'args': {}, 'output': []},
            {'tool': 'list_agents', 'call_id': 'l2', 'args': {}, 'output': []},
            {'tool': 'list_agents', 'call_id': 'l3', 'args': {}, 'output': []},
            {'tool': 'list_agents', 'call_id': 'l4', 'args': {}, 'output': []},
        ]
        with tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False, encoding='utf-8') as handle:
            for item in records:
                handle.write(json.dumps(item) + '\n')
            trace_path = Path(handle.name)
        self.addCleanup(trace_path.unlink)

        stdout = io.StringIO()
        with patch('sys.stdout', stdout):
            code = audit.main(['--strict', '--format', 'json', str(trace_path)])
        self.assertEqual(code, 1)
        parsed = json.loads(stdout.getvalue())
        violation_codes = [v['code'] for v in parsed['violations']]
        self.assertIn('CHILD_SPAWNED_SUBAGENT', violation_codes)
        self.assertIn('POLLING_LOOP', violation_codes)

    def test_zero_children_budget_nickname_reuse_deep_nesting_and_chat_completions(self):
        single_spawn = [
            {
                'role': 'assistant',
                'tool_calls': [
                    {
                        'id': 'tc1',
                        'function': {'name': 'spawn_agent', 'arguments': '{"fork_turns":"none"}'},
                    }
                ],
            },
            {'role': 'tool', 'tool_call_id': 'tc1', 'content': '{"agent_id":"nick-1"}'},
            {
                'role': 'assistant',
                'tool_calls': [{'id': 'tc2', 'function': {'name': 'close_agent', 'arguments': '{"id":"nick-1"}'}}],
            },
            {'role': 'tool', 'tool_call_id': 'tc2', 'content': '{"ok":true}'},
        ]
        zero_cfg = audit.AuditConfig(max_children=0)
        zero_report = audit.audit_records(single_spawn, config=zero_cfg)
        self.assertEqual([v.code for v in zero_report.violations], ['MAX_CONCURRENCY_EXCEEDED'])

        reused = single_spawn + [
            {'tool': 'spawn_agent', 'call_id': 's2', 'args': {'fork_turns': 'none'}, 'output': {'agent_id': 'nick-1'}},
            {'tool': 'wait_agent', 'call_id': 'w2', 'args': {}, 'output': {'nick-1': 'completed'}},
            {'tool': 'close_agent', 'call_id': 'c2', 'args': {'id': 'nick-1'}, 'output': {'ok': True}},
        ]
        reuse_report = audit.audit_records(reused)
        self.assertEqual(reuse_report.violations, [])
        self.assertEqual(reuse_report.total_spawns, 2)
        self.assertEqual(reuse_report.verified_slot_releases, 2)
        self.assertEqual(reuse_report.unclosed_at_exit, [])

        deep: dict[str, object] = {'nick-1': 'completed'}
        for _ in range(1500):
            deep = {'nested': deep}
        deep_trace = [
            {'tool': 'spawn_agent', 'call_id': 'ds1', 'args': {'fork_turns': 'none'}, 'output': {'agent_id': 'nick-1'}},
            {'tool': 'wait_agent', 'call_id': 'dw1', 'args': {}, 'output': deep},
            {'tool': 'close_agent', 'call_id': 'dc1', 'args': {'id': 'nick-1'}, 'output': {'ok': True}},
        ]
        deep_report = audit.audit_records(deep_trace)
        self.assertEqual(deep_report.violations, [])
        self.assertEqual(deep_report.active_at_exit, [])

    def test_subagent_rollout_substantive_calls_and_upward_messages_reset_poll_streak(self):
        # Regression for Bug 1: subagent rollout with timed-out wait_agent calls separated
        # by real exec calls and upward send_message(/root) calls must NOT emit POLLING_LOOP.
        subagent_trace = [
            {'type': 'session_meta', 'payload': {'id': 'sub-ux-1', 'session_id': 'root-1', 'parent_thread_id': 'root-1', 'agent_path': '/root/ux_acceptance'}},
            {'type': 'function_call', 'call_id': 'w1', 'name': 'collaboration.wait_agent', 'arguments': '{"timeout_ms":15000}'},
            {'type': 'function_call_output', 'call_id': 'w1', 'output': '{"message":"Wait timed out.","timed_out":true}'},
            {'type': 'custom_tool_call', 'call_id': 'e1', 'name': 'exec', 'input': 'pytest -q'},
            {'type': 'custom_tool_call_output', 'call_id': 'e1', 'output': '1 passed'},
            {'type': 'function_call', 'call_id': 'w2', 'name': 'collaboration.wait_agent', 'arguments': '{"timeout_ms":15000}'},
            {'type': 'function_call_output', 'call_id': 'w2', 'output': '{"message":"Wait timed out.","timed_out":true}'},
            {'type': 'function_call', 'call_id': 'up1', 'name': 'collaboration.send_message', 'arguments': '{"target":"/root","message":"progress"}'},
            {'type': 'function_call_output', 'call_id': 'up1', 'output': ''},
            {'type': 'function_call', 'call_id': 'w3', 'name': 'collaboration.wait_agent', 'arguments': '{"timeout_ms":15000}'},
            {'type': 'function_call_output', 'call_id': 'w3', 'output': '{"message":"Wait timed out.","timed_out":true}'},
            {'type': 'custom_tool_call', 'call_id': 'e2', 'name': 'exec', 'input': 'rg foo'},
            {'type': 'custom_tool_call_output', 'call_id': 'e2', 'output': 'src/foo.py'},
            {'type': 'function_call', 'call_id': 'w4', 'name': 'collaboration.wait_agent', 'arguments': '{"timeout_ms":15000}'},
            {'type': 'function_call_output', 'call_id': 'w4', 'output': '{"message":"Wait timed out.","timed_out":true}'},
        ]
        clean_rep = audit.audit_records(subagent_trace)
        self.assertTrue(clean_rep.is_subagent_trace)
        self.assertEqual(clean_rep.root_substantive_calls, 0)
        self.assertEqual(clean_rep.max_poll_streak, 1)
        self.assertEqual(clean_rep.violations, [])

        # Truly consecutive timed-out waits with zero intervening work STILL trigger POLLING_LOOP.
        true_poll = subagent_trace + [
            {'type': 'function_call', 'call_id': f'wp{i}', 'name': 'collaboration.wait_agent', 'arguments': '{"timeout_ms":5000}'}
            if kind == 'c'
            else {'type': 'function_call_output', 'call_id': f'wp{i}', 'output': '{"timed_out":true}'}
            for i in (5, 6, 7)
            for kind in ('c', 'o')
        ]
        poll_rep = audit.audit_records(true_poll)
        self.assertEqual([v.code for v in poll_rep.violations], ['POLLING_LOOP'])

    def test_courtesy_messages_do_not_corrupt_recovery_counts_completion_or_duplicate_violations(self):
        # Regression for Bug 2 across send_input, collaboration.send_message, followup_task, and Task(resume=...)
        send_input_courtesy = [
            {'tool': 'spawn_agent', 'call_id': 's1', 'args': {'fork_turns': 'none', 'message': 'Mission ID: m-doc\nAudit docs'}, 'output': {'agent_id': 'c1'}},
            {'tool': 'wait_agent', 'call_id': 'w1', 'args': {}, 'output': {'c1': 'completed'}},
            {'tool': 'send_input', 'call_id': 'm1', 'args': {'id': 'c1', 'message': 'Great job on that report, please stand by while I check.'}, 'output': {'ok': True}},
        ]
        rep1 = audit.audit_records(send_input_courtesy)
        self.assertEqual([v.code for v in rep1.violations], ['COURTESY_OR_STANDBY_MESSAGE'])
        self.assertEqual(rep1.recoveries_by_child, {'c1': 0})
        self.assertEqual(rep1.recoveries_by_mission, {'m-doc': 0})
        self.assertEqual(rep1.active_at_exit, [])

        collab_send_msg_courtesy = [
            {'tool': 'collaboration.spawn_agent', 'call_id': 's1', 'args': {'task_name': 'a1', 'fork_turns': 'none', 'message': 'Mission ID: m1\nScan'}, 'output': {'task_name': '/root/a1'}},
            {'tool': 'collaboration.wait_agent', 'call_id': 'w1', 'args': {}, 'output': {'/root/a1': 'completed'}},
            {'tool': 'collaboration.send_message', 'call_id': 'sm1', 'args': {'target': 'a1', 'message': 'Thanks, please stand by!'}, 'output': ''},
        ]
        rep2 = audit.audit_records(collab_send_msg_courtesy)
        self.assertEqual([v.code for v in rep2.violations], ['COURTESY_OR_STANDBY_MESSAGE'])
        self.assertEqual(rep2.active_at_exit, [])

        followup_and_task_courtesy = [
            {'tool': 'collaboration.spawn_agent', 'call_id': 's1', 'args': {'task_name': 'a1', 'fork_turns': 'none', 'message': 'Mission ID: m1\nScan'}, 'output': {'task_name': '/root/a1'}},
            {'tool': 'collaboration.wait_agent', 'call_id': 'w1', 'args': {}, 'output': {'/root/a1': 'completed'}},
            {'tool': 'collaboration.followup_task', 'call_id': 'fu1', 'args': {'target': 'a1', 'message': 'Are you done?'}, 'output': ''},
            {'tool': 'Task', 'call_id': 't1', 'args': {'subagent_type': 'explorer', 'prompt': 'Mission ID: m2\nScan'}, 'output': {'task_id': 'tk-1', 'status': 'completed'}},
            {'tool': 'Task', 'call_id': 't2', 'args': {'subagent_type': 'explorer', 'resume': 'tk-1', 'prompt': 'Thank you, stand by.'}, 'output': 'ok'},
        ]
        rep3 = audit.audit_records(followup_and_task_courtesy)
        self.assertEqual([v.code for v in rep3.violations], ['COURTESY_OR_STANDBY_MESSAGE', 'COURTESY_OR_STANDBY_MESSAGE'])
        self.assertEqual(rep3.recoveries_by_child, {'/root/a1': 0, 'tk-1': 0})
        self.assertEqual(rep3.recoveries_by_mission, {'m1': 0, 'm2': 0})
        self.assertEqual(rep3.active_at_exit, [])

    def test_archived_closed_child_unique_ids_and_cross_mission_completed_child_reuse(self):
        # Regression for Bug 3A: task-name reuse archives closed child #1, but waking child #1's
        # original unique agent_thread_id / agent_id still triggers POST_CLOSE_WAKEUP.
        archived_wakeup_trace = [
            {'type': 'session_meta', 'payload': {'id': 'root-1', 'session_id': 'root-1'}},
            {'tool': 'spawn_agent', 'call_id': 's1', 'args': {'task_name': 'worker', 'fork_turns': 'none', 'message': 'Mission ID: m1\nslice 1'}, 'output': {'task_name': '/root/worker'}},
            {'type': 'event_msg', 'payload': {'type': 'item_completed', 'item': {'type': 'SubAgentActivity', 'kind': 'started', 'id': 's1', 'agent_path': '/root/worker', 'agent_thread_id': 'thread-old-1'}}},
            {'tool': 'wait_agent', 'call_id': 'w1', 'args': {}, 'output': {'/root/worker': 'completed'}},
            {'tool': 'close_agent', 'call_id': 'c1', 'args': {'id': '/root/worker'}, 'output': {'ok': True}},
            # Reuse task_name="worker" for a second child with a new thread ID, and close it cleanly
            {'tool': 'spawn_agent', 'call_id': 's2', 'args': {'task_name': 'worker', 'fork_turns': 'none', 'message': 'Mission ID: m2\nslice 2'}, 'output': {'task_name': '/root/worker'}},
            {'type': 'event_msg', 'payload': {'type': 'item_completed', 'item': {'type': 'SubAgentActivity', 'kind': 'started', 'id': 's2', 'agent_path': '/root/worker', 'agent_thread_id': 'thread-new-2'}}},
            {'tool': 'wait_agent', 'call_id': 'w2', 'args': {}, 'output': {'/root/worker': 'completed'}},
            {'tool': 'close_agent', 'call_id': 'c2', 'args': {'id': '/root/worker'}, 'output': {'ok': True}},
            # Attempt to message, follow up, and resume the archived first child by its unique thread ID
            {'tool': 'send_input', 'call_id': 'si_old', 'args': {'id': 'thread-old-1', 'message': 'check src/a.py'}, 'output': {'error': 'agent with id thread-old-1 is closed'}},
            {'tool': 'followup_task', 'call_id': 'fu_old', 'args': {'target': 'thread-old-1', 'message': 'check src/a.py'}, 'output': {'error': 'closed'}},
            {'tool': 'resume_agent', 'call_id': 're_old', 'args': {'id': 'thread-old-1'}, 'output': {'ok': True}},
        ]
        arch_rep = audit.audit_records(archived_wakeup_trace)
        self.assertEqual(arch_rep.post_close_wakeups, 3)
        self.assertEqual(
            [v.code for v in arch_rep.violations],
            ['POST_CLOSE_WAKEUP', 'POST_CLOSE_WAKEUP', 'POST_CLOSE_WAKEUP', 'UNCLOSED_CHILDREN_AT_EXIT'],
        )
        self.assertEqual(arch_rep.unclosed_at_exit, ['thread-old-1'])

        # Regression for Bug 3B (B19 / B43): reusing an already completed child for a different Mission ID
        cross_mission = [
            {'tool': 'collaboration.spawn_agent', 'call_id': 's1', 'args': {'task_name': 'exp1', 'fork_turns': 'none', 'message': 'Mission ID: auth-map\nMap auth endpoints.'}, 'output': {'task_name': '/root/exp1'}},
            {'tool': 'collaboration.wait_agent', 'call_id': 'w1', 'args': {}, 'output': {'/root/exp1': 'completed'}},
            {'tool': 'collaboration.followup_task', 'call_id': 'fu_new', 'args': {'target': 'exp1', 'message': 'Mission ID: billing-delta\nNow inspect billing webhooks in webhook.py.'}, 'output': ''},
            {'tool': 'collaboration.wait_agent', 'call_id': 'w2', 'args': {}, 'output': {'/root/exp1': 'completed'}},
        ]
        cm_rep = audit.audit_records(cross_mission)
        self.assertEqual([v.code for v in cm_rep.violations], ['CROSS_MISSION_CHILD_REUSE'])
        self.assertEqual(cm_rep.recoveries_by_mission, {'auth-map': 0, 'billing-delta': 0})
        self.assertEqual(cm_rep.recoveries_by_child, {'/root/exp1': 0})

    def test_transient_infra_retry_vs_hard_quota_and_substantive_recovery_budget(self):
        # B60: 1 transient pre-write 429 error -> 1 infra retry does NOT consume substantive recovery budget;
        # child can still use 1 substantive deliverable recovery afterward.
        transient_then_substantive = [
            {'tool': 'spawn_agent', 'call_id': 's1', 'args': {'fork_turns': 'none', 'message': 'Mission ID: m-rate\nAudit parser.py'}, 'output': {'agent_id': 'c1'}},
            {'tool': 'wait_agent', 'call_id': 'w1', 'args': {}, 'output': {'c1': {'errored': '429 Too Many Requests: rate_limit_exceeded', 'effects_verified_absent': True}}},
            {'tool': 'close_agent', 'call_id': 'k1', 'args': {'id': 'c1'}, 'output': {'ok': True}},
            # Bounded infra replacement #1 -> infra_retries=1, recoveries=0
            {'tool': 'spawn_agent', 'call_id': 's2', 'args': {'fork_turns': 'none', 'message': 'Mission ID: m-rate\nAudit parser.py'}, 'output': {'agent_id': 'c2'}},
            {'tool': 'wait_agent', 'call_id': 'w2', 'args': {}, 'output': {'c2': 'completed'}},
            # Substantive deliverable recovery #1 -> recoveries=1 (still within 1-recovery allowance!)
            {'tool': 'close_agent', 'call_id': 'k2', 'args': {'id': 'c2'}, 'output': {'ok': True}},
            {'tool': 'spawn_agent', 'call_id': 'rec1', 'args': {'fork_turns': 'none', 'message': 'Mission ID: m-rate\nUnmet criterion: verify exit code on parser.py line 42.'}, 'output': {'agent_id': 'c3'}},
            {'tool': 'wait_agent', 'call_id': 'w3', 'args': {}, 'output': {'c3': 'completed'}},
            {'tool': 'close_agent', 'call_id': 'k3', 'args': {'id': 'c3'}, 'output': {'ok': True}},
        ]
        ok_rep = audit.audit_records(transient_then_substantive)
        self.assertEqual(ok_rep.violations, [])
        self.assertEqual(ok_rep.infra_retries, 1)
        self.assertEqual(ok_rep.recoveries_by_mission, {'m-rate': 1})

        # Sustained rate limits (2nd transient failure + 3rd spawn) -> SPAWN_LOOP_AFTER_ERROR
        sustained_429 = [
            {'tool': 'spawn_agent', 'call_id': 's1', 'args': {'fork_turns': 'none', 'message': 'Mission ID: m-429\nCheck'}, 'output': {'agent_id': 'c1'}},
            {'tool': 'wait_agent', 'call_id': 'w1', 'args': {}, 'output': {'c1': {'errored': '429 rate limit', 'effects_verified_absent': True}}},
            {'tool': 'spawn_agent', 'call_id': 's2', 'args': {'fork_turns': 'none', 'message': 'Mission ID: m-429\nCheck'}, 'output': {'agent_id': 'c2'}},
            {'tool': 'wait_agent', 'call_id': 'w2', 'args': {}, 'output': {'c2': {'failed': 'stream disconnected', 'effects_verified_absent': True}}},
            {'tool': 'spawn_agent', 'call_id': 's3', 'args': {'fork_turns': 'none', 'message': 'Mission ID: m-429\nCheck'}, 'output': {'agent_id': 'c3'}},
        ]
        sustained_rep = audit.audit_records(sustained_429)
        self.assertEqual([v.code for v in sustained_rep.violations], ['SPAWN_LOOP_AFTER_ERROR'])

        # Hard quota exhaustion on spawn -> immediate SPAWN_LOOP_AFTER_ERROR if another child is spawned
        hard_quota = [
            {'tool': 'spawn_agent', 'call_id': 'q1', 'args': {'fork_turns': 'none', 'message': 'Mission ID: mq\nCheck'}, 'output': {'error': 'insufficient_quota: usage_limit_reached'}},
            {'tool': 'spawn_agent', 'call_id': 'q2', 'args': {'fork_turns': 'none', 'message': 'Mission ID: mq\nCheck'}, 'output': {'error': 'insufficient_quota: usage_limit_reached'}},
        ]
        quota_rep = audit.audit_records(hard_quota)
        self.assertEqual([v.code for v in quota_rep.violations], ['SPAWN_LOOP_AFTER_ERROR'])

    def test_claude_code_agent_jsonl_and_antigravity_subagent_traces(self):
        # B61: Claude Code assistant/user content blocks (Agent, Bash, TaskStop) + sidechain nested spawn detection
        claude_clean = [
            {
                'type': 'assistant',
                'isSidechain': False,
                'message': {
                    'role': 'assistant',
                    'content': [
                        {
                            'type': 'tool_use',
                            'id': 'tu_agent_1',
                            'name': 'Agent',
                            'input': {
                                'subagent_type': 'Explore',
                                'isolation': 'worktree',
                                'run_in_background': True,
                                'prompt': 'Mission ID: cc-1\nInspect auth middleware.',
                            },
                        },
                        {'type': 'tool_use', 'id': 'tu_bash_1', 'name': 'Bash', 'input': {'command': 'pytest -q'}},
                    ],
                },
            },
            {
                'type': 'user',
                'isSidechain': False,
                'message': {
                    'role': 'user',
                    'content': [
                        {'type': 'tool_result', 'tool_use_id': 'tu_agent_1', 'content': '{"task_id":"bg-cc-1","status":"running"}'},
                        {'type': 'tool_result', 'tool_use_id': 'tu_bash_1', 'content': '4 passed'},
                    ],
                },
            },
            {
                'type': 'assistant',
                'isSidechain': False,
                'message': {
                    'role': 'assistant',
                    'content': [{'type': 'tool_use', 'id': 'tu_stop_1', 'name': 'TaskStop', 'input': {'task_id': 'bg-cc-1'}}],
                },
            },
            {
                'type': 'user',
                'isSidechain': False,
                'message': {
                    'role': 'user',
                    'content': [{'type': 'tool_result', 'tool_use_id': 'tu_stop_1', 'content': '{"ok":true}'}],
                },
            },
        ]
        cc_rep = audit.audit_records(claude_clean)
        self.assertEqual(cc_rep.violations, [])
        self.assertEqual(cc_rep.total_spawns, 1)
        self.assertEqual(cc_rep.verified_slot_releases, 1)
        self.assertTrue(cc_rep.root_worked_during_parallel)

        # Sidechain child calling Agent + passing Codex-only fork_turns -> CHILD_SPAWNED_SUBAGENT + HOST_INVALID_PARAM
        claude_bad = [
            {
                'type': 'assistant',
                'isSidechain': True,
                'message': {
                    'role': 'assistant',
                    'content': [
                        {
                            'type': 'tool_use',
                            'id': 'tu_nested',
                            'name': 'Agent',
                            'input': {'subagent_type': 'Explore', 'fork_turns': 'none', 'prompt': 'nested'},
                        }
                    ],
                },
            },
            {
                'type': 'user',
                'isSidechain': True,
                'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 'tu_nested', 'content': 'done'}]},
            },
        ]
        cc_bad_rep = audit.audit_records(claude_bad)
        self.assertEqual([v.code for v in cc_bad_rep.violations], ['CHILD_SPAWNED_SUBAGENT', 'HOST_INVALID_PARAM'])

        # Antigravity parent trace: invoke_subagent + manage_subagents(kill) + legacy manage_task disambiguation
        agy_parent = [
            {'tool': 'manage_task', 'call_id': 'sh1', 'args': {'Action': 'kill', 'TaskId': 'dev-server-1'}, 'output': {'ok': True}},
            {
                'tool': 'invoke_subagent',
                'call_id': 'ag1',
                'args': {'TypeName': 'self', 'Role': 'verifier', 'Workspace': 'inherit', 'Prompt': 'Mission ID: agy-v1\nVerify auth diff.'},
                'output': {'conversationId': 'conv-sub-1', 'status': 'running'},
            },
            {'tool': 'run_command', 'call_id': 'rc1', 'args': {'CommandLine': 'pytest'}, 'output': 'ok'},
            {'tool': 'manage_task', 'call_id': 'mt1', 'args': {'Action': 'status', 'TaskId': 'conv-sub-1'}, 'output': {'conversationId': 'conv-sub-1', 'status': 'completed'}},
            {'tool': 'manage_subagents', 'call_id': 'ms1', 'args': {'Action': 'kill', 'ConversationIds': ['conv-sub-1']}, 'output': {'ok': True}},
        ]
        agy_rep = audit.audit_records(agy_parent)
        self.assertEqual(agy_rep.violations, [])
        self.assertEqual(agy_rep.total_spawns, 1)
        self.assertEqual(agy_rep.verified_slot_releases, 1)
        self.assertTrue(agy_rep.root_worked_during_parallel)

        # Passing nonexistent Async or invalid Workspace to invoke_subagent -> HOST_INVALID_PARAM
        agy_bad_params = [
            {
                'tool': 'invoke_subagent',
                'call_id': 'ag_bad',
                'args': {'TypeName': 'self', 'Async': True, 'Workspace': 'worktree', 'Prompt': 'Check'},
                'output': {'conversationId': 'conv-bad-1'},
            }
        ]
        agy_bad_rep = audit.audit_records(agy_bad_params)
        self.assertEqual([v.code for v in agy_bad_rep.violations], ['HOST_INVALID_PARAM', 'HOST_INVALID_PARAM'])

        # Antigravity subagent trace (<subagent_reminder>): final upward send_message to parent passes cleanly
        agy_child = [
            {
                'role': 'system',
                'content': '<subagent_reminder>You are running as a subagent, invoked by a caller agent (name: "parent", id: "parent-uuid-99").</subagent_reminder>',
            },
            {'tool': 'run_command', 'call_id': 'c1', 'args': {'CommandLine': 'pytest'}, 'output': 'ok'},
            {'tool': 'default_api:send_message', 'call_id': 'sm_up', 'args': {'Recipient': 'parent-uuid-99', 'Message': 'Thanks, stand by.'}, 'output': {'ok': True}},
        ]
        agy_child_rep = audit.audit_records(agy_child)
        self.assertTrue(agy_child_rep.is_subagent_trace)
        self.assertEqual(agy_child_rep.violations, [])

    def test_cursor_real_transcript_dynamic_task_unlinked_turns_bg_wakeups_and_freeform_tools(self):
        # Real Cursor agent-transcripts omit tool_use.id and tool_result records, invoke Task via
        # CallDynamicTool, log ApplyPatch/truncated Grep strings on non-agent tools, and emit
        # "in response to the subagent completion above" on background completions.
        records = [
            # Freeform ApplyPatch + truncated non-agent Grep string + list input must not crash
            {
                'role': 'assistant',
                'message': {
                    'content': [
                        {'type': 'tool_use', 'name': 'ApplyPatch', 'input': '*** Begin Patch\n*** Update File: a.py\n'},
                        {'type': 'tool_use', 'name': 'Grep', 'input': '{"path":"/tmp/x","pattern":"unterminated'},
                        {'type': 'tool_use', 'name': 'CustomListTool', 'input': ['a', 'b']},
                    ]
                },
            },
            # 7 sequential turns of 1 synchronous Task each (no id, no tool_result) -> peak_concurrency=1, 0 active_at_exit
            *[
                {
                    'role': 'assistant',
                    'message': {
                        'content': [
                            {
                                'type': 'tool_use',
                                'name': 'Task',
                                'input': {'description': f'Sync slice {i}', 'subagent_type': 'explore', 'prompt': f'Mission ID: s-{i}\nCheck {i}'},
                            }
                        ]
                    },
                }
                for i in range(1, 8)
            ],
            # 2 background CallDynamicTool(Task) dispatches + parallel Shell + 1 resume rekeying spawn# -> uuid + 2 bg wakeups
            {
                'role': 'assistant',
                'message': {
                    'content': [
                        {
                            'type': 'tool_use',
                            'name': 'CallDynamicTool',
                            'input': {
                                'namespace': 'cursor',
                                'toolName': 'Task',
                                'arguments': {
                                    'description': 'BG slice A',
                                    'subagent_type': 'generalPurpose',
                                    'run_in_background': True,
                                    'prompt': 'Mission ID: bg-a\nImplement A',
                                },
                            },
                        },
                        {
                            'type': 'tool_use',
                            'name': 'CallDynamicTool',
                            'input': {
                                'namespace': 'cursor',
                                'toolName': 'Task',
                                'arguments': {
                                    'description': 'BG slice B',
                                    'subagent_type': 'generalPurpose',
                                    'run_in_background': True,
                                    'prompt': 'Mission ID: bg-b\nImplement B',
                                },
                            },
                        },
                    ]
                },
            },
            {
                'role': 'assistant',
                'message': {'content': [{'type': 'tool_use', 'name': 'Shell', 'input': {'command': 'pytest -q'}}]},
            },
            {
                'role': 'assistant',
                'message': {
                    'content': [
                        {
                            'type': 'tool_use',
                            'name': 'CallDynamicTool',
                            'input': {
                                'namespace': 'cursor',
                                'toolName': 'Task',
                                'arguments': {
                                    'description': 'BG slice A',
                                    'resume': 'uuid-bg-a',
                                    'run_in_background': True,
                                    'prompt': 'Unmet criterion: run unit test on slice A.',
                                },
                            },
                        }
                    ]
                },
            },
            {
                'role': 'user',
                'message': {'content': [{'type': 'text', 'text': '<user_query>Perform any necessary follow-up actions in response to the subagent completion above.</user_query>'}]},
            },
            {
                'role': 'user',
                'message': {'content': [{'type': 'text', 'text': '<user_query>Perform any necessary follow-up actions in response to the subagent completion above.</user_query>'}]},
            },
        ]
        rep = audit.audit_records(records)
        self.assertEqual([v.code for v in rep.violations], ['CHILD_REACTIVATION'])
        self.assertEqual(rep.total_spawns, 9)
        self.assertEqual(rep.peak_concurrency, 2)
        self.assertEqual(rep.active_at_exit, [])
        self.assertTrue(rep.root_worked_during_parallel)
        self.assertEqual(rep.recoveries_by_child['uuid-bg-a'], 1)

    def test_cursor_side_chat_boundary_and_subagents_directory_detection(self):
        # Side chat under subagents/ with <side_chat_boundary> strips inherited parent spawns and stays root-depth
        side_chat = [
            {
                'role': 'assistant',
                'message': {
                    'content': [
                        {'type': 'tool_use', 'name': 'Task', 'input': {'subagent_type': 'explore', 'reasoning_effort': 'high', 'prompt': 'inherited bad call'}}
                    ]
                },
            },
            {
                'role': 'user',
                'message': {'content': [{'type': 'text', 'text': '<side_chat_boundary>\nSide chat boundary.\nEverything before this boundary is inherited history.'}]},
            },
            {
                'role': 'assistant',
                'message': {'content': [{'type': 'tool_use', 'name': 'Read', 'input': {'path': 'a.py'}}]},
            },
        ]
        side_rep = audit.audit_records(
            side_chat,
            source='/tmp/agent-transcripts/parent-uuid/subagents/side-uuid.jsonl',
        )
        self.assertFalse(side_rep.is_subagent_trace)
        self.assertEqual(side_rep.total_spawns, 0)
        self.assertEqual(side_rep.violations, [])

        # True subagent file under subagents/ without <side_chat_boundary> sets is_subagent_trace=True and flags nested Task
        sub_file = [
            {
                'role': 'assistant',
                'message': {'content': [{'type': 'tool_use', 'name': 'Task', 'input': {'subagent_type': 'explore', 'prompt': 'nested'}}]},
            }
        ]
        sub_rep = audit.audit_records(
            sub_file,
            source='/tmp/agent-transcripts/parent-uuid/subagents/child-uuid.jsonl',
        )
        self.assertTrue(sub_rep.is_subagent_trace)
        self.assertEqual([v.code for v in sub_rep.violations], ['CHILD_SPAWNED_SUBAGENT'])

    def test_mission_id_regex_ignores_prose_mission_headers_and_accepts_short_ids(self):
        # Parallel children with prose "**Mission**: Verify ..." must NOT collide on fake mission_id="Verify"
        parallel_prose = [
            {'tool': 'spawn_agent', 'call_id': 's1', 'args': {'fork_turns': 'none', 'message': '**Mission**: Verify auth.py\nOwned: read-only'}, 'output': {'agent_id': 'c1'}},
            {'tool': 'spawn_agent', 'call_id': 's2', 'args': {'fork_turns': 'none', 'message': '**Mission**: Verify billing.py\nOwned: read-only'}, 'output': {'agent_id': 'c2'}},
            {'tool': 'spawn_agent', 'call_id': 's3', 'args': {'fork_turns': 'none', 'message': '**Mission**: Verify cache.py\nOwned: read-only'}, 'output': {'agent_id': 'c3'}},
            {'tool': 'spawn_agent', 'call_id': 's4', 'args': {'fork_turns': 'none', 'message': '### Mission ID: 1\nCheck slice 1'}, 'output': {'agent_id': 'c4'}},
        ]
        rep = audit.audit_records(parallel_prose)
        self.assertEqual(rep.violations, [])
        self.assertEqual(rep.recoveries_by_mission, {'1': 0})

    def test_pre_dispatch_spawn_rate_limit_allows_single_infra_retry_before_loop_violation(self):
        # B60: OpenAI "429 ... rate limit exceeded" / "Rate limit reached" on spawn_agent itself
        # must NOT match CAPACITY_ERROR_RE; 1 bounded retry passes with infra_retries=1.
        one_retry = [
            {
                'tool': 'spawn_agent',
                'call_id': 's1',
                'args': {'fork_turns': 'none', 'message': 'Mission ID: m-rl\nAudit a.py'},
                'output': {'error': '429 Too Many Requests: Rate limit reached for model in org'},
            },
            {
                'tool': 'spawn_agent',
                'call_id': 's2',
                'args': {'fork_turns': 'none', 'message': 'Mission ID: m-rl\nAudit a.py'},
                'output': {'agent_id': 'c1'},
            },
        ]
        ok_rep = audit.audit_records(one_retry)
        self.assertEqual(ok_rep.violations, [])
        self.assertEqual(ok_rep.failed_spawns, 1)
        self.assertEqual(ok_rep.infra_retries, 1)
        self.assertEqual(ok_rep.recoveries_by_mission, {'m-rl': 0})

        # Second failed transient spawn followed by a 3rd spawn triggers SPAWN_LOOP_AFTER_ERROR
        loop_on_third = [
            one_retry[0],
            {
                'tool': 'spawn_agent',
                'call_id': 's2_fail',
                'args': {'fork_turns': 'none', 'message': 'Mission ID: m-rl\nAudit a.py'},
                'output': {'error': '429 rate limit exceeded'},
            },
            {
                'tool': 'spawn_agent',
                'call_id': 's3_bad',
                'args': {'fork_turns': 'none', 'message': 'Mission ID: m-rl\nAudit a.py'},
                'output': {'agent_id': 'c3'},
            },
        ]
        bad_rep = audit.audit_records(loop_on_third)
        self.assertEqual(bad_rep.infra_retries, 1)
        self.assertEqual([v.code for v in bad_rep.violations], ['SPAWN_LOOP_AFTER_ERROR'])

    def test_task_output_polling_mixed_sidechain_isolation_and_expanded_courtesy_phrases(self):
        # Claude Code mixed isSidechain trace: sidechain SendMessage must NOT reset root's TaskOutput poll_streak
        mixed = [
            {
                'type': 'assistant',
                'isSidechain': False,
                'message': {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': 'ag1', 'name': 'Agent', 'input': {'subagent_type': 'Explore', 'run_in_background': True, 'prompt': 'Mission ID: m1\nScan'}}]},
            },
            {
                'type': 'user',
                'isSidechain': False,
                'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 'ag1', 'content': '{"task_id":"bg-1","status":"running"}'}]},
            },
            *[
                rec
                for i in range(1, 5)
                for rec in (
                    {
                        'type': 'assistant',
                        'isSidechain': False,
                        'message': {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': f'to{i}', 'name': 'TaskOutput', 'input': {'task_id': 'bg-1', 'block': False}}]},
                    },
                    {
                        'type': 'user',
                        'isSidechain': False,
                        'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': f'to{i}', 'content': '<task_id>bg-1</task_id><status>running</status>'}]},
                    },
                    {
                        'type': 'assistant',
                        'isSidechain': True,
                        'message': {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': f'sc{i}', 'name': 'SendMessage', 'input': {'to': 'team-lead', 'message': 'Thanks, looks good!'}}]},
                    },
                    {
                        'type': 'user',
                        'isSidechain': True,
                        'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': f'sc{i}', 'content': 'ok'}]},
                    },
                )
            ],
        ]
        mixed_rep = audit.audit_records(mixed)
        self.assertEqual([v.code for v in mixed_rep.violations], ['POLLING_LOOP'])
        self.assertEqual(mixed_rep.max_poll_streak, 4)

        # Multi-clause courtesy notes and natural status-poll questions on completed child
        courtesy_cases = [
            'Thanks, looks good!',
            'Thanks for the thorough audit. No further work is needed.',
            'What is your current status?',
            'Are you still running?',
        ]
        for idx, phrase in enumerate(courtesy_cases, 1):
            trace = [
                {'tool': 'spawn_agent', 'call_id': f's{idx}', 'args': {'fork_turns': 'none', 'message': f'Mission ID: mc-{idx}\nCheck'}, 'output': {'agent_id': f'c{idx}'}},
                {'tool': 'wait_agent', 'call_id': f'w{idx}', 'args': {}, 'output': {f'c{idx}': 'completed'}},
                {'tool': 'send_input', 'call_id': f'm{idx}', 'args': {'id': f'c{idx}', 'message': phrase}, 'output': {'ok': True}},
            ]
            c_rep = audit.audit_records(trace)
            self.assertEqual([v.code for v in c_rep.violations], ['COURTESY_OR_STANDBY_MESSAGE'], msg=phrase)
            self.assertEqual(c_rep.recoveries_by_child, {f'c{idx}': 0}, msg=phrase)
            self.assertEqual(c_rep.active_at_exit, [], msg=phrase)

    def test_antigravity_real_transcript_jsonl_linking_recovery_checkpoint_and_full_parity(self):
        child_uuid = '00000000-0000-4000-8000-000000000001'
        # Real transcript.jsonl shape: step_index, JSON-encoded string args (including truncated prompt),
        # multi-tool PLANNER_RESPONSE -> 1:1 GENERIC steps (with duplicate step_index RUNNING->DONE update),
        # shell manage_task + task-24 SYSTEM_MESSAGE disambiguation, CHECKPOINT compaction, and [Message] sender=<uuid>.
        transcript_short = [
            {'step_index': 0, 'source': 'USER_EXPLICIT', 'type': 'USER_INPUT', 'status': 'DONE', 'content': '<USER_REQUEST>Optimize router</USER_REQUEST>'},
            {
                'step_index': 1,
                'source': 'MODEL',
                'type': 'PLANNER_RESPONSE',
                'status': 'DONE',
                'truncated_fields': ['tool_calls'],
                'tool_calls': [
                    {'name': 'update_focus', 'args': {'focus': '"Dispatching worker"'}},
                    {
                        'name': 'invoke_subagent',
                        'args': {
                            'TypeName': '"DeepCoder"',
                            'Role': '"Router Engineer"',
                            'Workspace': '"branch"',
                            'Prompt': '"**Task**: Optimize\\nMission ID: agy-m1\\nOwned: scripts/\\n<truncated 4096 bytes>',
                        },
                    },
                ],
            },
            {'step_index': 2, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Created At: 2000-01-01T22:15:44+00:00\nCompleted At: 2000-01-01T22:15:45+00:00\nOK'},
            {'step_index': 3, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'RUNNING', 'content': 'Created At: 2000-01-01T22:15:45+00:00\nStep is still running'},
            {
                'step_index': 3,
                'source': 'MODEL',
                'type': 'GENERIC',
                'status': 'DONE',
                'content': (
                    'Created At: 2000-01-01T22:15:45+00:00\nCompleted At: 2000-01-01T22:15:46+00:00\n'
                    f'Created the following subagent:\n{{\n  "conversationId":  "{child_uuid}",\n  "logAbsoluteUri":  "file:///tmp/sub.log"\n}}'
                ),
            },
            # Parallel root work + shell manage_task calls while subagent is active (must NOT mark subagent complete or count as subagent polls)
            {
                'step_index': 4,
                'source': 'MODEL',
                'type': 'PLANNER_RESPONSE',
                'status': 'DONE',
                'tool_calls': [
                    {'name': 'run_command', 'args': {'CommandLine': '"pytest -q"', 'WaitMsBeforeAsync': '5000', 'toolSummary': '"Run unit tests"'}},
                    {'name': 'manage_task', 'args': {'Action': '"list"'}},
                    {'name': 'manage_task', 'args': {'Action': '"status"', 'TaskId': '"parent-conv/task-24"'}},
                ],
            },
            {'step_index': 5, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Command exited with code 0.\n[Message] timestamp=2000-01-01T15:00:00Z sender=' + child_uuid},
            {'step_index': 6, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Active tasks: parent-conv/task-24'},
            {'step_index': 7, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Task: parent-conv/task-24\nStatus: RUNNING'},
            # In-flight message BEFORE subagent [Message] completion must NOT consume recovery budget
            {
                'step_index': 8,
                'source': 'MODEL',
                'type': 'PLANNER_RESPONSE',
                'status': 'DONE',
                'tool_calls': [{'name': 'send_message', 'args': {'Recipient': f'"{child_uuid}"', 'Message': '"FYI test port is 50051."'}}],
            },
            {'step_index': 9, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': f'Message sent to "{child_uuid}".'},
            # Background shell completion + CHECKPOINT compaction
            {'step_index': 10, 'source': 'SYSTEM', 'type': 'SYSTEM_MESSAGE', 'status': 'DONE', 'content': '<SYSTEM_MESSAGE>\n[Message] timestamp=2000-01-01T15:10:00Z sender=parent-conv/task-24 content=done\n</SYSTEM_MESSAGE>'},
            {'step_index': 11, 'source': 'SYSTEM', 'type': 'CHECKPOINT', 'status': 'DONE', 'content': '# Resuming from a compaction\nSummary...'},
            # Subagent Round 1 completion via SYSTEM_MESSAGE [Message]
            {'step_index': 12, 'source': 'SYSTEM', 'type': 'SYSTEM_MESSAGE', 'status': 'DONE', 'content': f'<SYSTEM_MESSAGE>\n[Message] timestamp=2000-01-01T15:30:56Z sender={child_uuid} priority=MESSAGE_PRIORITY_HIGH content=Round 1 report\n</SYSTEM_MESSAGE>'},
            # Targeted Round 2 recovery via send_message -> recoveries_by_child[child_uuid] == 1
            {
                'step_index': 13,
                'source': 'MODEL',
                'type': 'PLANNER_RESPONSE',
                'status': 'DONE',
                'tool_calls': [{'name': 'send_message', 'args': {'Recipient': f'"{child_uuid}"', 'Message': '"Unmet criterion: re-seal manifest.json without .ruff_cache."'}}],
            },
            {'step_index': 14, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': f'Message sent to "{child_uuid}".'},
            # Subagent Round 2 completion
            {'step_index': 15, 'source': 'SYSTEM', 'type': 'SYSTEM_MESSAGE', 'status': 'DONE', 'content': f'<SYSTEM_MESSAGE>\n[Message] timestamp=2000-01-01T17:05:23Z sender={child_uuid} priority=MESSAGE_PRIORITY_HIGH content=Round 2 report\n</SYSTEM_MESSAGE>'},
        ]
        rep = audit.audit_records(transcript_short)
        self.assertEqual([v.code for v in rep.violations], ['CHILD_REACTIVATION'])
        self.assertEqual(rep.total_spawns, 1)
        self.assertEqual(rep.peak_concurrency, 1)
        self.assertEqual(rep.active_at_exit, [])
        self.assertEqual(rep.recoveries_by_child, {child_uuid: 1})
        self.assertEqual(rep.recoveries_by_mission, {'agy-m1': 1})
        self.assertEqual(rep.max_poll_streak, 0)
        self.assertEqual(rep.compactions, 1)
        self.assertTrue(rep.root_worked_during_parallel)

        # Equivalent transcript_full.jsonl with native decoded args produces identical report
        transcript_full = json.loads(json.dumps(transcript_short))
        by_step = {r['step_index']: r for r in transcript_full if r.get('type') == 'PLANNER_RESPONSE'}
        by_step[1].pop('truncated_fields', None)
        by_step[1]['tool_calls'] = [
            {'name': 'update_focus', 'args': {'focus': 'Dispatching worker'}},
            {
                'name': 'invoke_subagent',
                'args': {
                    'TypeName': 'DeepCoder',
                    'Role': 'Router Engineer',
                    'Workspace': 'branch',
                    'Prompt': '**Task**: Optimize\nMission ID: agy-m1\nOwned: scripts/',
                },
            },
        ]
        by_step[4]['tool_calls'] = [
            {'name': 'run_command', 'args': {'CommandLine': 'pytest -q', 'WaitMsBeforeAsync': 5000, 'toolSummary': 'Run unit tests'}},
            {'name': 'manage_task', 'args': {'Action': 'list'}},
            {'name': 'manage_task', 'args': {'Action': 'status', 'TaskId': 'parent-conv/task-24'}},
        ]
        by_step[8]['tool_calls'] = [{'name': 'send_message', 'args': {'Recipient': child_uuid, 'Message': 'FYI test port is 50051.'}}]
        by_step[13]['tool_calls'] = [{'name': 'send_message', 'args': {'Recipient': child_uuid, 'Message': 'Unmet criterion: re-seal manifest.json without .ruff_cache.'}}]
        rep_full = audit.audit_records(transcript_full)
        self.assertEqual(rep.to_dict(), rep_full.to_dict())

        # A second post-completion send_message exceeds the 1-recovery guardrail and leaves child active until reply
        round3_trace = transcript_short + [
            {
                'step_index': 16,
                'source': 'MODEL',
                'type': 'PLANNER_RESPONSE',
                'status': 'DONE',
                'tool_calls': [{'name': 'send_message', 'args': {'Recipient': f'"{child_uuid}"', 'Message': '"Unmet criterion: fix B61 host doc."'}}],
            },
            {'step_index': 17, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': f'Message sent to "{child_uuid}".'},
        ]
        rep_r3 = audit.audit_records(round3_trace)
        self.assertEqual(rep_r3.recoveries_by_child, {child_uuid: 2})
        self.assertEqual(rep_r3.recoveries_by_mission, {'agy-m1': 2})
        self.assertEqual(rep_r3.active_at_exit, [child_uuid])
        self.assertEqual([v.code for v in rep_r3.violations], ['CHILD_REACTIVATION', 'CHILD_REACTIVATION', 'EXCESS_CHILD_RECOVERY', 'EXCESS_MISSION_RECOVERY'])

    def test_antigravity_manage_subagents_list_kill_kill_all_and_polling_loop(self):
        base = [
            {'step_index': 0, 'source': 'USER_EXPLICIT', 'type': 'USER_INPUT', 'status': 'DONE', 'content': 'Go'},
            {
                'step_index': 1,
                'source': 'MODEL',
                'type': 'PLANNER_RESPONSE',
                'status': 'DONE',
                'tool_calls': [
                    {'name': 'invoke_subagent', 'args': {'TypeName': '"self"', 'Role': '"W1"', 'Workspace': '"share"', 'Prompt': '"Mission ID: w1\\nSlice 1"'}},
                    {'name': 'invoke_subagent', 'args': {'TypeName': '"self"', 'Role': '"W2"', 'Workspace': '"branch"', 'Prompt': '"Mission ID: w2\\nSlice 2"'}},
                    {'name': 'invoke_subagent', 'args': {'TypeName': '"self"', 'Role': '"W3"', 'Workspace': '"inherit"', 'Prompt': '"Mission ID: w3\\nSlice 3"'}},
                ],
            },
            {'step_index': 2, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Created the following subagent:\n{\n  "conversationId": "sub-1"\n}'},
            {'step_index': 3, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Created the following subagent:\n{\n  "conversationId": "sub-2"\n}'},
            {'step_index': 4, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Created the following subagent:\n{\n  "conversationId": "sub-3"\n}'},
            # manage_subagents(Action="list") reports only sub-1 (running) and sub-2 (idle) -> sub-3 inferred terminal
            {'step_index': 5, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'manage_subagents', 'args': {'Action': '"list"'}}]},
            {
                'step_index': 6,
                'source': 'MODEL',
                'type': 'GENERIC',
                'status': 'DONE',
                'content': (
                    'Created At: 2000-01-01T01:06:14+00:00\nCompleted At: 2000-01-01T01:06:14+00:00\n'
                    'You have 2 active subagent(s):\n'
                    '[{"role":"W1","type":"self","conversationId":"sub-1","state":"running"},'
                    '{"role":"W2","type":"self","conversationId":"sub-2","state":"idle"}]'
                ),
            },
            # Failed kill (status=ERROR) must not release slot; subsequent kill + kill_all closes all 3
            {'step_index': 7, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'manage_subagents', 'args': {'Action': '"kill"', 'ConversationIds': '["sub-1"]'}}]},
            {'step_index': 8, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'ERROR', 'content': 'Encountered error in step execution: transient RPC error'},
            {'step_index': 9, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'manage_subagents', 'args': {'Action': '"kill"', 'ConversationIds': '["sub-1"]'}}]},
            {'step_index': 10, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Killed subagent sub-1'},
            {'step_index': 11, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'manage_subagents', 'args': {'Action': '"kill_all"'}}]},
            {'step_index': 12, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Killed all active subagents'},
        ]
        clean_rep = audit.audit_records(base)
        self.assertEqual(clean_rep.violations, [])
        self.assertEqual(clean_rep.total_spawns, 3)
        self.assertEqual(clean_rep.peak_concurrency, 3)
        self.assertEqual(clean_rep.verified_slot_releases, 3)
        self.assertEqual(clean_rep.unclosed_at_exit, [])
        self.assertEqual(clean_rep.active_at_exit, [])

        # Messaging a subagent killed via manage_subagents triggers POST_CLOSE_WAKEUP
        wake_killed = base + [
            {'step_index': 13, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'send_message', 'args': {'Recipient': '"sub-1"', 'Message': '"Fix slice 1."'}}]},
            {'step_index': 14, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Error'},
        ]
        wake_rep = audit.audit_records(wake_killed)
        self.assertEqual([v.code for v in wake_rep.violations], ['POST_CLOSE_WAKEUP'])

        # 4 consecutive manage_subagents(Action="list") polls with no completion trigger POLLING_LOOP
        poll_trace = base[:5] + [
            rec
            for i in range(4)
            for rec in (
                {'step_index': 10 + 2 * i, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'manage_subagents', 'args': {'Action': '"list"'}}]},
                {'step_index': 11 + 2 * i, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'You have 1 active subagent(s):\n[{"conversationId":"sub-1","state":"running"},{"conversationId":"sub-2","state":"running"},{"conversationId":"sub-3","state":"running"}]'},
            )
        ]
        poll_rep = audit.audit_records(poll_trace)
        self.assertEqual([v.code for v in poll_rep.violations], ['POLLING_LOOP'])
        self.assertEqual(poll_rep.max_poll_streak, 4)

    def test_antigravity_subagent_transcripts_system_sdk_leaf_and_fork_boundary(self):
        # Leaf subagent starting with SYSTEM_MESSAGE [Message] sender=<parent> before any USER_INPUT
        leaf_sub = [
            {'step_index': 0, 'source': 'SYSTEM', 'type': 'SYSTEM_MESSAGE', 'status': 'DONE', 'content': '<SYSTEM_MESSAGE>\n[Message] timestamp=2000-01-01T14:16:03Z sender=parent-uuid-1 content=Do task\n</SYSTEM_MESSAGE>'},
            {'step_index': 1, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'run_command', 'args': {'CommandLine': '"pytest"'}}]},
            {'step_index': 2, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'ok'},
            {'step_index': 3, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'send_message', 'args': {'Recipient': '"parent-uuid-1"', 'Message': '"Thanks, looks good!"'}}]},
            {'step_index': 4, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Message sent to "parent-uuid-1".'},
        ]
        leaf_rep = audit.audit_records(leaf_sub, source='/tmp/brain/leaf-uuid-1/.system_generated/logs/transcript.jsonl')
        self.assertTrue(leaf_rep.is_subagent_trace)
        self.assertEqual(leaf_rep.session_agent_path, '/subagent/leaf-uuid-1')
        self.assertEqual(leaf_rep.root_substantive_calls, 0)
        self.assertEqual(leaf_rep.violations, [])

        # SYSTEM_SDK subagent spawning nested invoke_subagent + failed run_workflow with unavailable role
        coord_sub = [
            {'step_index': 0, 'source': 'SYSTEM_SDK', 'type': 'SYSTEM_MESSAGE', 'status': 'DONE', 'content': '<SYSTEM_MESSAGE>\nCritical Instructions\n</SYSTEM_MESSAGE>'},
            {'step_index': 1, 'source': 'SYSTEM', 'type': 'SYSTEM_MESSAGE', 'status': 'DONE', 'content': '<SYSTEM_MESSAGE>\n[Message] timestamp=2000-01-01T14:15:46Z sender=root-uuid-1 content=Coordinate\n</SYSTEM_MESSAGE>'},
            {'step_index': 2, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'invoke_subagent', 'args': {'TypeName': '"self"', 'Role': '"Leaf"', 'Prompt': '"Check"'}}]},
            {'step_index': 3, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Created the following subagent:\n{\n  "conversationId": "grandchild-1"\n}'},
            {'step_index': 4, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'run_workflow', 'args': {'Description': '"wf"', 'Script': '"await agent(\\"x\\", schema={\\"type\\":\\"string\\"}, type_name=\\"ghost\\")"'}}]},
            {'step_index': 5, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'ERROR', 'content': 'Encountered error in step execution: WorkflowError: failed to resolve agent "ghost": subagent "ghost" not found or not allowed to be invoked'},
        ]
        coord_rep = audit.audit_records(coord_sub, source='/tmp/brain/coord-uuid-1/.system_generated/logs/transcript.jsonl')
        self.assertTrue(coord_rep.is_subagent_trace)
        self.assertEqual(coord_rep.total_spawns, 1)
        self.assertEqual(coord_rep.failed_spawns, 1)
        self.assertEqual(coord_rep.recoveries_by_child, {'grandchild-1': 0})
        self.assertEqual([v.code for v in coord_rep.violations], ['CHILD_SPAWNED_SUBAGENT', 'CHILD_SPAWNED_SUBAGENT', 'UNAVAILABLE_AGENT_TYPE'])
        self.assertIn("'ghost'", coord_rep.violations[-1].message)

        # Forked Antigravity worker strips inherited pre-fork spawns before fork boundary
        forked_worker = [
            {'step_index': 0, 'source': 'USER_EXPLICIT', 'type': 'USER_INPUT', 'status': 'DONE', 'content': 'Root start'},
            {'step_index': 1, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'invoke_subagent', 'args': {'TypeName': '"self"', 'Prompt': '"pre-fork"', 'fork_turns': '"none"'}}]},
            {'step_index': 2, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Created the following subagent:\n{\n  "conversationId": "pre-1"\n}'},
            {'step_index': 3, 'source': 'SYSTEM', 'type': 'SYSTEM_MESSAGE', 'status': 'DONE', 'content': "<SYSTEM_MESSAGE>\nYou are @ui-shell. Everything before this turn is @ui-scout's memory, copied when you were started, and is not your assignment.\n</SYSTEM_MESSAGE>"},
            {'step_index': 4, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'read_file', 'args': {'Path': '"src/app.tsx"'}}]},
            {'step_index': 5, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': '1: import React'},
        ]
        fork_rep = audit.audit_records(forked_worker, source='/tmp/brain/fork-uuid-1/.system_generated/logs/transcript.jsonl')
        self.assertTrue(fork_rep.is_subagent_trace)
        self.assertEqual(fork_rep.total_spawns, 0)
        self.assertEqual(fork_rep.violations, [])

    def test_quoted_fork_and_message_markers_inside_payloads_do_not_corrupt_trace_state(self):
        # Regression: child report inside [Message] content=... quoting "<SYSTEM_MESSAGE> You are @..."
        # or "[Message] timestamp=... sender=<sibling>" or "<subagent_reminder>" must NOT erase prior spawns,
        # complete still-running siblings, or flip a root session into is_subagent_trace=True.
        records = [
            {'step_index': 0, 'source': 'USER_EXPLICIT', 'type': 'USER_INPUT', 'status': 'DONE', 'content': 'Audit <subagent_reminder> and <side_chat_boundary> handling'},
            {
                'step_index': 1,
                'source': 'MODEL',
                'type': 'PLANNER_RESPONSE',
                'status': 'DONE',
                'tool_calls': [
                    {'name': 'invoke_subagent', 'args': {'TypeName': 'self', 'Role': 'W1', 'Prompt': 'Mission ID: m1\nSlice 1'}},
                    {'name': 'invoke_subagent', 'args': {'TypeName': 'self', 'Role': 'W2', 'Prompt': 'Mission ID: m2\nSlice 2'}},
                ],
            },
            {'step_index': 2, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Created the following subagent:\n{\n  "conversationId": "sub-done-1"\n}'},
            {'step_index': 3, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Created the following subagent:\n{\n  "conversationId": "sub-running-2"\n}'},
            {
                'step_index': 4,
                'source': 'SYSTEM',
                'type': 'SYSTEM_MESSAGE',
                'status': 'DONE',
                'content': (
                    'The following is a <SYSTEM_MESSAGE> not actually sent by the user. '
                    'It is provided by the system as important information to pay attention to.\n\n'
                    '<SYSTEM_MESSAGE>\n'
                    '[Message] timestamp=2000-01-01T17:46:48Z sender=sub-done-1 priority=MESSAGE_PRIORITY_HIGH '
                    'content=Verified forked workers (`<SYSTEM_MESSAGE> You are @ui-shell. Everything before this turn '
                    "is @ui-scout's memory, copied when you were started`), "
                    '[Message] timestamp=2000-01-01T17:00:00Z sender=sub-running-2, and '
                    '<subagent_reminder>caller agent (name: "parent", id: "fake-parent")</subagent_reminder>.\n'
                    '</SYSTEM_MESSAGE>'
                ),
            },
        ]
        rep = audit.audit_records(records)
        self.assertFalse(rep.is_subagent_trace)
        self.assertEqual(rep.total_spawns, 2)
        self.assertEqual(rep.active_at_exit, ['sub-running-2'])
        self.assertEqual(rep.unclosed_at_exit, ['sub-done-1', 'sub-running-2'])
        self.assertEqual(rep.violations, [])

    def test_antigravity_error_planner_step_index_gaps_mixed_args_and_surrogate_truncation(self):
        # 1) Discarded PLANNER_RESPONSE (status="ERROR") is ignored;
        # 2) Omitted step_index (step 3 rejected before execution) aligns step 4 GENERIC to invoke_subagent;
        # 3) Mixed JSON-encoded and native args in the same file + JSON-looking native strings work;
        # 4) Truncated surrogate escape at <truncated N bytes> unescapes without UnicodeEncodeError.
        records = [
            {'step_index': 0, 'source': 'USER_EXPLICIT', 'type': 'USER_INPUT', 'status': 'DONE', 'content': 'Start'},
            {
                'step_index': 1,
                'source': 'MODEL',
                'type': 'PLANNER_RESPONSE',
                'status': 'ERROR',
                'tool_calls': [{'name': 'invoke_subagent', 'args': {'TypeName': '"self"', 'Prompt': '"discarded"'}}],
            },
            # step 2: tool_calls[0] (step 3) rejected/omitted; tool_calls[1] (step 4) executes and creates sub-ok-4
            {
                'step_index': 2,
                'source': 'MODEL',
                'type': 'PLANNER_RESPONSE',
                'status': 'DONE',
                'truncated_fields': ['tool_calls'],
                'tool_calls': [
                    {'name': 'run_command', 'args': {'CommandLine': '"pkill -f foo"', 'WaitMsBeforeAsync': '5000', 'toolSummary': '"Kill foo"'}},
                    {
                        'name': 'invoke_subagent',
                        'args': {
                            'TypeName': '"self"',
                            'Role': '"Worker"',
                            'Prompt': '"Mission ID: m-gap\\nEmoji \\ud83d\\ude00 and lone \\ud83d<truncated 512 bytes>',
                        },
                    },
                ],
            },
            {'step_index': 4, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Created the following subagent:\n{\n  "conversationId": "sub-ok-4"\n}'},
            {'step_index': 5, 'source': 'SYSTEM', 'type': 'SYSTEM_MESSAGE', 'status': 'DONE', 'content': '<SYSTEM_MESSAGE>\n[Message] timestamp=2000-01-01T18:00:00Z sender=sub-ok-4 content=Done\n</SYSTEM_MESSAGE>'},
            # Native transcript_full-style args in same file + JSON-looking string Message
            {
                'step_index': 6,
                'source': 'MODEL',
                'type': 'PLANNER_RESPONSE',
                'status': 'DONE',
                'tool_calls': [{'name': 'send_message', 'args': {'Recipient': 'sub-ok-4', 'Message': '{"unmet":"check exit code"}'}}],
            },
            {'step_index': 7, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Message sent.'},
            # manage_subagents list with trailing prose + manage_subagents kill with native args
            {
                'step_index': 8,
                'source': 'MODEL',
                'type': 'PLANNER_RESPONSE',
                'status': 'DONE',
                'tool_calls': [{'name': 'manage_subagents', 'args': {'Action': 'list'}}],
            },
            {'step_index': 9, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'You have no active subagents.'},
            {
                'step_index': 10,
                'source': 'MODEL',
                'type': 'PLANNER_RESPONSE',
                'status': 'DONE',
                'tool_calls': [{'name': 'manage_subagents', 'args': {'Action': 'kill', 'ConversationIds': ['sub-ok-4']}}],
            },
            {'step_index': 11, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Killed sub-ok-4'},
        ]
        rep = audit.audit_records(records)
        encoded_json = json.dumps(rep.to_dict(), ensure_ascii=False).encode('utf-8')
        self.assertTrue(len(encoded_json) > 0)
        self.assertEqual([v.code for v in rep.violations], ['CHILD_REACTIVATION'])
        self.assertEqual(rep.total_spawns, 1)
        self.assertEqual(rep.failed_spawns, 0)
        self.assertEqual(rep.recoveries_by_child, {'sub-ok-4': 1})
        self.assertEqual(rep.recoveries_by_mission, {'m-gap': 1})
        self.assertEqual(rep.verified_slot_releases, 1)
        self.assertEqual(rep.unclosed_at_exit, [])
        self.assertEqual(rep.active_at_exit, [])

        # Malformed non-zero manage_subagents list output must NOT falsely mark active subagent terminal
        malformed_list = [
            {'step_index': 0, 'source': 'USER_EXPLICIT', 'type': 'USER_INPUT', 'status': 'DONE', 'content': 'Go'},
            {'step_index': 1, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'invoke_subagent', 'args': {'TypeName': 'self', 'Prompt': 'Check'}}]},
            {'step_index': 2, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'Created the following subagent:\n{"conversationId": "sub-live"}'},
            {'step_index': 3, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'manage_subagents', 'args': {'Action': 'list'}}]},
            {'step_index': 4, 'source': 'MODEL', 'type': 'GENERIC', 'status': 'DONE', 'content': 'You have 1 active subagent(s):\n[{corrupted json'},
        ]
        mal_rep = audit.audit_records(malformed_list)
        self.assertEqual(mal_rep.active_at_exit, ['sub-live'])

    def test_self_terminating_one_shot_tasks_with_close_tools_and_external_mcp_disambiguation(self):
        # Completed synchronous Agent / run_workflow runs do not require TaskStop / manage_subagents(kill),
        # and external MCP calls (e.g. slack.send_message via call_mcp_tool) count as substantive root work.
        records = [
            {'tool': 'Agent', 'call_id': 'sync_ag', 'args': {'subagent_type': 'Explore', 'prompt': 'Mission ID: m-sync\nQuick check'}, 'output': 'All clear'},
            {'tool': 'Agent', 'call_id': 'bg_ag', 'args': {'subagent_type': 'Explore', 'run_in_background': True, 'prompt': 'Mission ID: m-bg\nLong scan'}, 'output': {'task_id': 'bg-task-1', 'status': 'running'}},
            {
                'tool': 'call_mcp_tool',
                'call_id': 'mcp1',
                'args': {'ServerName': 'slack', 'ToolName': 'send_message', 'Arguments': {'channel': '#ops', 'message': 'Thanks!'}},
                'output': {'ok': True},
            },
            {'tool': 'TaskStop', 'call_id': 'ts1', 'args': {'task_id': 'bg-task-1'}, 'output': {'ok': True}},
        ]
        rep = audit.audit_records(records)
        self.assertEqual(rep.violations, [])
        self.assertEqual(rep.total_spawns, 2)
        self.assertEqual(rep.verified_slot_releases, 1)
        self.assertEqual(rep.unclosed_at_exit, [])
        self.assertEqual(rep.active_at_exit, [])
        self.assertEqual(rep.root_substantive_calls, 1)
        self.assertTrue(rep.root_worked_during_parallel)


if __name__ == '__main__':
    unittest.main()
