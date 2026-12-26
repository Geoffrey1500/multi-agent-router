"""Replay receipt, identity and retry edge cases without user session data."""
import io
import json
from unittest import TestCase
from unittest.mock import patch

from test_multi_agent_router import audit


OPAQUE = 'gAAAAA' + 'x' * 56 + '=='


def spawn(name, message=OPAQUE, error=None):
    return {
        'tool': 'collaboration.spawn_agent', 'call_id': 's-' + name,
        'args': {'task_name': name, 'message': message, 'fork_turns': 'none'},
        'output': {'agent_path': '/root/' + name} if error is None else {'error': error},
    }


def done(name, result='completed'):
    return {'tool': 'collaboration.wait_agent', 'call_id': 'w-' + name,
            'args': {}, 'output': {'/root/' + name: result}}


def output(cid, data):
    return {'type': 'function_call_output', 'call_id': cid, 'output': json.dumps(data)}


def codes(report):
    return [v.code for v in report.violations]


class MissionEvidenceTests(TestCase):
    def test_opaque_rollout_uses_only_reserved_task_name(self):
        events = []
        for i in range(1, 4):
            name = f'm07_a{i}'
            events.extend([
                {'type': 'response_item', 'payload': {
                    'type': 'function_call', 'namespace': 'collaboration', 'name': 'spawn_agent',
                    'call_id': name, 'arguments': json.dumps(spawn(name)['args']),
                }},
                output(name, {'task_name': '/root/' + name}),
                {'type': 'event_msg', 'payload': {'type': 'item_completed', 'item': {
                    'type': 'SubAgentActivity', 'kind': 'completed', 'agent_path': '/root/' + name,
                }}},
                {'type': 'compacted'},
            ])
        report = audit.audit_records(events)
        self.assertEqual(report.to_dict()['mission_coverage'], {'identified': 3, 'attempts': 3})
        self.assertEqual(report.recoveries_by_mission, {'m07': 2})
        self.assertEqual(codes(report), ['EXCESS_MISSION_RECOVERY'])

    def test_partial_coverage_cannot_pass_strict(self):
        events = [spawn('m01_a1'), done('m01_a1'), spawn('legacy'), done('legacy')]
        buf = io.StringIO()
        with patch('sys.stdin', io.StringIO(json.dumps(events))), patch('sys.stdout', buf):
            self.assertEqual(audit.main(['--strict', '--format', 'json', '-']), 1)
        data = json.loads(buf.getvalue())
        self.assertEqual(data['status'], 'UNVERIFIED')
        self.assertFalse(data['ok'])
        self.assertEqual(data['violations'], [])
        self.assertEqual(data['unverified'][0]['code'], 'MISSING_MISSION_ID')
        self.assertEqual(data['mission_coverage'], {'identified': 1, 'attempts': 2})
        md = audit.format_markdown([audit.audit_records(events)])
        self.assertIn('1/2', md)
        self.assertIn('unknown', md)
        self.assertNotIn(OPAQUE, md)

    def test_identity_mismatch_and_missing_attempt(self):
        conflict = audit.audit_records([spawn('m01_a1', 'Mission ID: m02')])
        self.assertIn('MISSION_ID_CONFLICT', codes(conflict))
        for name in ('m01_a3', 'm01_a0', 'work_m01_a1', 'm01_a1_notes'):
            with self.subTest(name=name):
                self.assertEqual(audit.audit_records([spawn(name)]).status, 'UNVERIFIED')
        self.assertEqual(audit.audit_records([spawn('old', 'Mission ID: old-format')]).status, 'PASS')

    def test_no_retirement_by_timeout_or_interrupt(self):
        for status in ('idle', 'running', 'interrupted'):
            with self.subTest(status=status):
                rep = audit.audit_records([spawn('m01_a1'), done('m01_a1', status), spawn('m01_a2')])
                self.assertIn('OVERLAPPING_ATTEMPTS', codes(rep))

    def test_concurrent_missions_keep_distinct_infrastructure_budgets(self):
        rep = audit.audit_records([
            spawn('m01_a1', error='429 Too Many Requests'), spawn('m02_a1'), done('m02_a1'),
            spawn('m03_a1', error='429 Too Many Requests'), spawn('m01_a2'), spawn('m03_a2'),
        ])
        self.assertEqual(rep.status, 'PASS')
        self.assertEqual(rep.infra_retries, 2)
        self.assertEqual(rep.infra_retries_by_mission, {'m01': 1, 'm02': 0, 'm03': 1})
        self.assertEqual(rep.recoveries_by_mission, {'m01': 0, 'm02': 0, 'm03': 0})

    def test_other_mission_cannot_borrow_retry_after_compaction(self):
        rep = audit.audit_records([
            spawn('m02_a1'), done('m02_a1'), spawn('m02_a2'), done('m02_a2'),
            {'type': 'compacted'}, spawn('m01_a1', error='429 Too Many Requests'),
            spawn('m02_a3'), done('m02_a3'), spawn('m01_a2'),
        ])
        self.assertEqual(codes(rep), ['EXCESS_MISSION_RECOVERY'])
        self.assertEqual(rep.infra_retries_by_mission, {'m01': 1, 'm02': 0})
        self.assertEqual(rep.recoveries_by_mission, {'m01': 0, 'm02': 2})

    def test_429_during_corrective_dispatch_does_not_erase_correction(self):
        rep = audit.audit_records([
            spawn('m04_a1'), done('m04_a1'), spawn('m04_a2', error='429 Too Many Requests'),
            spawn('m04_a3'), done('m04_a3'), spawn('m04_a4'),
        ])
        self.assertEqual(rep.infra_retries, 1)
        self.assertEqual(rep.recoveries_by_mission, {'m04': 2})
        self.assertIn('EXCESS_MISSION_RECOVERY', codes(rep))

    def test_hard_denials_remain_blocked_only_for_their_mission(self):
        for failed in ([spawn('m01_a1', error='permission denied')],
                       [spawn('m01_a1', error='agent type is currently not available')],
                       [spawn('m01_a1'), done('m01_a1', {'errored': 'approval required'})]):
            rep = audit.audit_records([*failed, spawn('m02_a1'), {'type': 'compacted'}, spawn('m01_a2')])
            self.assertEqual([v.call_index for v in rep.violations if v.code == 'SPAWN_LOOP_AFTER_ERROR'],
                             [len(failed) + 2])

    def test_ambiguous_dispatch_is_not_proof_of_no_side_effects(self):
        for error in ('stream disconnected', 'wrote a.py then received 429', '502 Bad Gateway'):
            with self.subTest(error=error):
                rep = audit.audit_records([spawn('m06_a1', error=error), spawn('m06_a2')])
                self.assertEqual(rep.infra_retries, 0)
                self.assertEqual(rep.status, 'UNVERIFIED')
        spawned = spawn('m06_a1', error='429 Too Many Requests')
        spawned['output']['agent_id'] = 'worker'
        self.assertEqual(audit.audit_records([spawned, spawn('m06_a2')]).status, 'UNVERIFIED')

    def test_no_false_retry_from_completed_message_about_an_error(self):
        rep = audit.audit_records([
            spawn('m01_a1'), {'type': 'event_msg', 'payload': {'type': 'item_completed', 'item': {
                'type': 'SubAgentActivity', 'kind': 'completed', 'agent_path': '/root/m01_a1',
                'message': 'Added regression tests for permission denied and 429.',
            }}}, spawn('m01_a2'),
        ])
        self.assertEqual(rep.status, 'PASS')
        self.assertEqual(rep.recoveries_by_mission, {'m01': 1})

    def test_cursor_task_body_identity_survives_without_codex_options(self):
        events = [
            {'tool': 'Task', 'call_id': str(i), 'args': {'prompt': 'Mission ID: m07\nRead a.py'},
             'output': {'task_id': f'a{i}', 'status': 'completed'}} for i in range(3)
        ]
        rep = audit.audit_records(events)
        self.assertEqual(rep.identified_attempts, 3)
        self.assertEqual(codes(rep), ['EXCESS_MISSION_RECOVERY'])

    def test_started_child_needs_explicit_effect_evidence(self):
        for extras in ({}, {'writes': 1, 'effects_verified_absent': True},
                       {'external_side_effects': True}, {'partial_output': True}):
            with self.subTest(extras=extras):
                rep = audit.audit_records([
                    spawn('m05_a1'), done('m05_a1', {'errored': 'stream disconnected 429', **extras}),
                    spawn('m05_a2'), done('m05_a2'), spawn('m05_a3'),
                ])
                self.assertEqual(rep.infra_retries, 0)
                self.assertIn('EXCESS_MISSION_RECOVERY', codes(rep))
                self.assertIn('UNVERIFIED_EFFECTS', [u.code for u in rep.unverified])

    def test_duplicate_terminal_does_not_give_another_retry(self):
        err = {'errored': '429 Too Many Requests', 'effects_verified_absent': True}
        rep = audit.audit_records([
            spawn('m05_a1'), done('m05_a1', err), spawn('m05_a2'),
            dict(done('m05_a1', err), call_id='late'), done('m05_a2'), spawn('m05_a3'),
        ])
        self.assertEqual(rep.infra_retries, 1)
        self.assertEqual(rep.recoveries_by_mission['m05'], 1)
        self.assertEqual(rep.status, 'PASS')


class ReceiptAndWaitTests(TestCase):
    start = {'tool': 'spawn_agent', 'args': {'message': 'Mission ID: A'}, 'output': {'agent_id': 'a'}}
    close = {'tool': 'close_agent', 'args': {'id': 'a'}, 'call_id': 'close_a'}

    def test_only_positive_matching_acknowledgements_release(self):
        for receipt in ([], [output('unrelated', {'ok': True})], [output('close_a', {})],
                        [output('close_a', {'status': 'running'})], [output('close_a', 'timed out')],
                        [output('close_a', {'ok': True, 'timed_out': True})],
                        [output('close_a', {'agent_id': 'b', 'ok': True})]):
            with self.subTest(receipt=receipt):
                rep = audit.audit_records([self.start, self.close, *receipt])
                self.assertEqual(rep.verified_slot_releases, 0)
                self.assertIn('UNCLOSED_CHILDREN_AT_EXIT', codes(rep))

    def test_target_status_map_is_not_a_batch_acknowledgement(self):
        for key, count in [('a', 1), ('unrelated', 0)]:
            rep = audit.audit_records([self.start, self.close, output('close_a', {'status': {key: 'shutdown'}})])
            self.assertEqual(rep.verified_slot_releases, count)

    def test_late_and_duplicate_close_acknowledgement(self):
        other = {'tool': 'spawn_agent', 'args': {'message': 'Mission ID: B'}, 'output': {'agent_id': 'b'}}
        rep = audit.audit_records([
            self.start, self.close, other, output('close_a', {'ok': True}), output('close_a', {'ok': True}),
            {'tool': 'close_agent', 'args': {'id': 'b'}, 'output': {'ok': True}},
        ], config=audit.AuditConfig(max_children=1))
        self.assertEqual(rep.peak_concurrency, 2)
        self.assertEqual(rep.verified_slot_releases, 2)
        self.assertEqual(codes(rep), ['MAX_CONCURRENCY_EXCEEDED'])

    def test_kill_all_receipt_applies_only_to_original_roster(self):
        kill = {'tool': 'manage_subagents', 'args': {'Action': 'kill_all'}, 'call_id': 'ka'}
        rep = audit.audit_records([spawn('m01_a1'), kill, spawn('m02_a1'), output('ka', {'ok': True})])
        self.assertEqual(rep.unclosed_at_exit, ['/root/m02_a1'])
        self.assertEqual(rep.verified_slot_releases, 1)

    def test_distinguish_blocking_wait_from_short_polls(self):
        for args, polling in [({}, False), ({'timeout_ms': 300000}, False), ({'timeout_ms': 10000}, True)]:
            events = [{'tool': 'collaboration.wait_agent', 'args': args,
                       'call_id': str(i), 'output': {'timed_out': True}} for i in range(4)]
            self.assertEqual('POLLING_LOOP' in codes(audit.audit_records(events)), polling)

    def test_narrow_chinese_courtesy_detection(self):
        for text, flagged in [('收到，辛苦了，先待命。', True), ('进度如何？', True), ('谢谢！', True),
                              ('收到，修复 a.py 的失败分支。', False), ('测试文案是“请待命”。', False)]:
            msg = {'tool': 'collaboration.send_message', 'args': {'target': 'm01_a1', 'message': text}}
            self.assertEqual('COURTESY_OR_STANDBY_MESSAGE' in codes(audit.audit_records([spawn('m01_a1'), msg])), flagged)
