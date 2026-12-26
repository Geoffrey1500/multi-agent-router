#!/usr/bin/env python3
"""Audit multi-agent session traces against multi-agent-router lifecycle rules."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sys
from typing import Any

SPAWN_TOOLS = {
    'spawn_agent',
    'Task',
    'Agent',
    'invoke_subagent',
    'start_subagent',
    'run_workflow',
}
ONE_SHOT_TASK_TOOLS = {
    'Task',
    'Agent',
    'invoke_subagent',
    'start_subagent',
    'run_workflow',
}
ALWAYS_ASYNC_SPAWN_TOOLS = {'invoke_subagent'}
PERSISTENT_SLOT_TOOLS = {'spawn_agent', 'invoke_subagent', 'start_subagent'}
HOST_TOOL_NAMESPACES = {
    '',
    'cursor',
    'claude',
    'codex',
    'antigravity',
    'collaboration',
    'multi_agent',
    'functions',
    'tools',
    'default_api',
}
MESSAGE_TOOLS = {'send_input', 'send_message', 'SendMessage'}
RECOVERY_TOOLS = {'resume_agent', 'followup_task'}
WAIT_TOOLS = {'wait_agent', 'wait_to_complete', 'list_agents', 'TaskOutput'}
CLOSE_TOOLS = {'close_agent', 'TaskStop'}
INTERRUPT_TOOLS = {'interrupt_agent'}
MANAGE_SUBAGENTS_TOOLS = {'manage_subagents'}
MANAGE_TASK_TOOLS = {'manage_task'}
ALL_AGENT_TOOLS = (
    SPAWN_TOOLS
    | MESSAGE_TOOLS
    | RECOVERY_TOOLS
    | WAIT_TOOLS
    | CLOSE_TOOLS
    | INTERRUPT_TOOLS
    | MANAGE_SUBAGENTS_TOOLS
    | MANAGE_TASK_TOOLS
)
ANTIGRAVITY_STEP_TYPES = {
    'USER_INPUT',
    'PLANNER_RESPONSE',
    'GENERIC',
    'SYSTEM_MESSAGE',
    'ERROR_MESSAGE',
    'CHECKPOINT',
}

TERMINAL_STATES = {
    'completed',
    'complete',
    'done',
    'succeeded',
    'success',
    'failed',
    'errored',
    'error',
    'cancelled',
    'canceled',
    'terminated',
    'shutdown',
    'closed',
    'killed',
    'stopped',
}
ERROR_STATES = {
    'failed',
    'errored',
    'error',
}
NON_TERMINAL_STATES = {
    'running',
    'in_progress',
    'active',
    'pending',
    'pending_init',
    'queued',
    'idle',
    'interrupted',
    'paused',
    'waiting',
    'started',
    'working',
    'thinking',
}

_COURTESY_CLAUSE = (
    r'thanks(?:\s+you|\s+(?:so|very)\s+much|\s+a\s+lot)?(?:\s+for\s+[\w\s.\'/-]{1,60})?|'
    r'thank\s+you(?:\s+(?:so|very)\s+much)?(?:\s+for\s+[\w\s.\'/-]{1,60})?|'
    r'thx|ty|'
    r'(?:great|nice|good|awesome|excellent|solid)\s+(?:job|work)(?:\s+on\s+[\w\s.\'/-]{1,60})?|'
    r'looks\s+(?:good|great|solid|clean|fine)|well\s+done|lgtm|'
    r'ack|acknowledged|got\s+it|noted|received|understood|'
    r'(?:we(?:\'re|\s+are)\s+)?all\s+set|we(?:\'re|\s+are)\s+good|'
    r'(?:please\s+)?stand\s*by|hold\s+on|stay\s+idle|'
    r'no\s+(?:further|more|additional)\s+(?:action|work|changes?|edits?|input|steps?)'
    r'(?:\s+(?:is\s+|are\s+)?needed|\s+required)?|'
    r'nothing\s+(?:else|more|further)(?:\s+(?:is\s+)?needed|\s+to\s+do)?|'
    r'you\s+(?:are\s+done|can\s+(?:stop|wrap\s+up)(?:\s+now)?)'
)
COURTESY_SHORT_RE = re.compile(
    rf'^\s*(?:{_COURTESY_CLAUSE})(?:[,.;!\s]+(?:{_COURTESY_CLAUSE}))*[.!?\s]*$',
    re.IGNORECASE,
)
STATUS_POLL_TEXT_RE = re.compile(
    r'^\s*(?:hey[,!\s]+|hi[,!\s]+)?(?:'
    r'(?:what(?:\'s|\s+is)\s+(?:your\s+)?(?:current\s+)?status)|'
    r'status(?:\s+check|\s+update)?|'
    r'(?:are\s+you\s+)?done|'
    r'are\s+you\s+(?:finished|still\s+(?:running|working|active|there))(?:[\s\w]{0,30})?|'
    r'did\s+you\s+(?:finish|complete)(?:[\s\w]{0,30})?|'
    r'any\s+(?:updates?|progress|news)(?:[\s\w]{0,20})?|'
    r'how\s+is\s+(?:it|that|progress)\s+going|'
    r'(?:just\s+)?checking\s+in(?:\s+on\s+[\w\s-]{1,40})?'
    r')[.!?\s]*$',
    re.IGNORECASE,
)
STANDBY_CLAUSE_RE = re.compile(
    r'\b(?:'
    r'(?:please\s+)?stand\s*by(?:\s+(?:while|until|in\s+case|for)\b)?|'
    r'wait\s+for\s+(?:my\s+|further\s+)?(?:next\s+)?(?:task|instruction|assignment)s?\b|'
    r'hold\s+on\s+(?:while|until)\s+i\b|'
    r'stay\s+idle\b'
    r')',
    re.IGNORECASE,
)
IMPERATIVE_WORK_RE = re.compile(
    r'\b(?:'
    r'unmet|criterion|fix|implement|update|patch|add|remove|refactor|rewrite|'
    r'pytest|cargo|npm|exit\s+code'
    r')\b',
    re.IGNORECASE,
)
CONCRETE_WORK_HINT_RE = re.compile(
    r'(?:'
    r'\bunmet\b|\bcriterion\b|\bfix\b|\bimplement\b|\bupdate\b|\bpatch\b|'
    r'\bpytest\b|\bcargo\b|\bnpm\b|\bexit\s+code\b|'
    r'[A-Za-z0-9_/-]+\.(?:py|ts|tsx|js|jsx|rs|go|java|md|json|ya?ml|toml)\b'
    r')',
    re.IGNORECASE,
)
VAGUE_RECOVERY_RE = re.compile(
    r'^\s*(?:please\s+)?(?:'
    r'continue|keep\s+going|check\s+again|keep\s+improving|try\s+again|do\s+more|'
    r'take\s+another\s+look|look\s+again|retry'
    r')(?:\s+and\s+(?:see\s+what\s+else\s+you\s+find|let\s+me\s+know|report\s+back))?[.!?\s]*$',
    re.IGNORECASE,
)
MISSION_ID_TEXT_RE = re.compile(
    r'(?:^|[\n(])\s*(?:#{1,6}\s+|[-*+]\s+|\d+\.\s+)?\*{0,2}Mission[\s_-]+ID\*{0,2}\s*[:=]\s*`?([A-Za-z0-9][A-Za-z0-9_./:-]{0,79})`?',
    re.IGNORECASE,
)
MULTI_AGENT_ROLE_RE = re.compile(
    r'<multi_agent_role>\s*You\s+are\s+`?(/[A-Za-z0-9_./-]+)`?',
    re.IGNORECASE,
)
SUBAGENT_REMINDER_RE = re.compile(
    r'<subagent_reminder>.*?caller\s+agent\s*\([^)]*\bid:\s*["\']([^"\']+)["\']',
    re.IGNORECASE | re.DOTALL,
)
CHILD_FORK_BOUNDARY_TEXT = 'You are now a newly spawned child agent. The preceding conversation is inherited parent context.'
SIDE_CHAT_BOUNDARY_RE = re.compile(
    r'^\s*(?:<timestamp>[^<]*</timestamp>\s*)?<side_chat_boundary>\s*Side\s+chat\s+boundary\b',
    re.IGNORECASE,
)
CURSOR_BG_COMPLETION_TEXT = 'in response to the subagent completion above'
_AGY_SYS_ENVELOPE_RE = re.compile(
    r'^\s*(?:The following is a <SYSTEM_MESSAGE> not actually sent by the user\.[^\n]*\n+)?'
    r'\s*(?:<SYSTEM_MESSAGE>\s*)?',
)
ANTIGRAVITY_FORK_BOUNDARY_BODY_RE = re.compile(
    r'^You\s+are\s+@[A-Za-z0-9_][A-Za-z0-9_.-]*\.\s+'
    r'Everything\s+before\s+this\s+turn\s+is\s+@[A-Za-z0-9_][A-Za-z0-9_.-]*\'s\s+memory,\s+'
    r'copied\s+when\s+you\s+were\s+started\b',
)
ANTIGRAVITY_SYSTEM_MSG_BODY_RE = re.compile(
    r'^\[Message\]\s+timestamp=\S+\s+sender=([^\s>]+)',
)
ANTIGRAVITY_TRUNCATED_RE = re.compile(r'\n?<truncated \d+ bytes>$')
ANTIGRAVITY_JSON_ESCAPE_RE = re.compile(r'\\(["\\/bfnrt]|u[0-9a-fA-F]{4})')
ANTIGRAVITY_BG_TASK_ID_RE = re.compile(
    r'\bTool\s+is\s+running\s+as\s+a\s+background\s+task\s+with\s+task\s+id:\s*([^\s\n]+)',
    re.IGNORECASE,
)
ANTIGRAVITY_BG_RUNNING_RE = re.compile(
    r'\b(?:step\s+is\s+still\s+running|running\s+as\s+a\s+background\s+task|running\s+in\s+the\s+background)\b',
    re.IGNORECASE,
)
AGENT_ID_TEXT_RE = re.compile(
    r'\b(?:agent_id|agent_path|agent_name|task_name|thread_id|task_id|conversationId|conversation_id|subagent_id)["\']?\s*[:=]\s*["\']?([A-Za-z0-9_./:-]+)',
    re.IGNORECASE,
)
ERROR_TEXT_RE = re.compile(
    r'(?:'
    r'^\s*(?:'
    r'error\b|failed\b|capacity\b|max_concurrent|max_threads|limit\s+exceeded|'
    r'permission\s+denied|rejected\b|rate\s+limit\b|429\b|too\s+many\s+requests\b|'
    r'quota\s+exceeded\b|usage\s+limit\b|insufficient[_\s]quota\b|overloaded\b|'
    r'service\s+unavailable\b|(?:api|network|transport|connection)\s+error\b|stream\s+disconnected\b'
    r')|'
    r'\bencountered\s+error\s+in\s+step\s+execution\b|'
    r'\bcollab\s+(?:spawn|tool)\s+failed\b|'
    r'\bagent\s+depth\s+limit\s+reached\b|'
    r'\bagent\s+type\s+is\s+currently\s+not\s+available\b|'
    r'\bunknown\s+agent[_ ]type\b|'
    r'\bfork_context\s+is\s+not\s+supported\b|'
    r'\bfork_turns\s+must\s+be\b|'
    r'\bagent\s+with\s+id\s+\S+\s+(?:not\s+found|is\s+closed)\b|'
    r'\binvalid\s+agent\s+id\b|'
    r'^\s*aborted\s+before\s+dispatch\s*$'
    r')',
    re.IGNORECASE,
)
UNAVAILABLE_ROLE_ERROR_RE = re.compile(
    r'\b(?:'
    r'agent\s+type\s+is\s+currently\s+not\s+available|'
    r'unknown\s+agent[_ ]type|'
    r'subagent_type\s+.*\bnot\s+found\b|'
    r'subagent\s+["\']?[^"\']+["\']?\s+not\s+found(?:\s+or\s+not\s+allowed)?'
    r')\b',
    re.IGNORECASE,
)
CAPACITY_ERROR_RE = re.compile(
    r'\b(?:'
    r'max_concurrent|max_threads|capacity|'
    r'too\s+many\s+(?:agents|threads|subagents|tasks)|'
    r'(?:agent|thread|subagent|slot|concurrency|depth)s?\s+limit'
    r')\b',
    re.IGNORECASE,
)
QUOTA_EXHAUSTED_RE = re.compile(
    r'\b(?:'
    r'insufficient[_\s]quota|usage[_\s]limit(?:[_\s]reached)?|'
    r'quota\s+exceeded|billing[_\s]hard[_\s]limit|plan\s+limit(?:\s+reached)?|'
    r'credit\s+balance\s+is\s+too\s+low|out\s+of\s+credits|spending\s+limit'
    r')\b',
    re.IGNORECASE,
)
TRANSIENT_INFRA_ERROR_RE = re.compile(
    r'(?:'
    r'\brate[_\s]limit(?:[_\s](?:exceeded|reached)|ed)?\b|'
    r'\b429\b|\b502\b|\b503\b|\b504\b|'
    r'\btoo\s+many\s+requests\b|'
    r'\boverloaded(?:_error)?\b|'
    r'\bservice\s+unavailable\b|'
    r'\bbad\s+gateway\b|\bgateway\s+timeout\b|'
    r'\bstream\s+disconnected\b|'
    r'\bconnection\s+(?:reset|refused|aborted|error|closed)\b|'
    r'\btransport\s+error\b|\btemporarily\s+unavailable\b'
    r')',
    re.IGNORECASE,
)
FERNET_TOKEN_RE = re.compile(r'^gAAAAA[A-Za-z0-9_-]{40,}={0,2}$')
ATTEMPT_NAME_RE = re.compile(r'(?:/root/)?(m[0-9]+)_a([1-9][0-9]{0,8})')
DENIED_RE = re.compile(
    r'\b(?:permission[_ ]denied|access[_ ]denied|forbidden|approval[_ ](?:denied|required)|'
    r'unauthorized|model[_ ](?:not[_ ]available|not[_ ]allowed|entitlement))\b|权限不足|拒绝访问',
    re.IGNORECASE,
)
ZH_ACK_RE = re.compile(
    r'(?:收到(?:了)?|好的?|明白(?:了)?|了解(?:了)?|谢谢(?:你)?|多谢|辛苦了|干得好|'
    r'(?:请)?(?:先|原地)?待命|等待(?:下一步|后续)指令|不用继续|暂无其他任务|'
    r'进度如何|现在什么进度|有进展吗|完成了吗|做完了吗)'
)
# Explicit sub-minute waits are the only blocking waits considered short polls.
LONG_WAIT_MS = 60_000


class TraceParseError(ValueError):
    """Raised when a trace file cannot be parsed into valid JSON records."""


@dataclass
class NormalizedCall:
    index: int
    call_id: str | None
    raw_name: str
    base_name: str
    args: dict[str, Any]
    caller_id: str | None = None
    caller_depth: int = 0
    output: Any = None
    has_output: bool = False


@dataclass
class ChildState:
    child_id: str
    role: str
    spawn_index: int
    tool: str
    mission_id: str | None = None
    completed: bool = False
    closed: bool = False
    interrupted: bool = False
    recoveries: int = 0
    messages: int = 0


@dataclass
class MissionState:
    mission_id: str
    child_ids: list[str] = field(default_factory=list)
    recoveries: int = 0
    infra_retries: int = 0
    retry_origin: str | None = None  # 'dispatch' (no child) or 'execution' (verified no effects)
    blocked: bool = False
    attempts: int = 0


@dataclass
class Violation:
    code: str
    message: str
    call_index: int | None = None
    child_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {'code': self.code, 'message': self.message}
        if self.call_index is not None:
            result['call_index'] = self.call_index
        if self.child_id is not None:
            result['child_id'] = self.child_id
        return result


@dataclass
class AuditConfig:
    max_children: int | None = None
    max_recoveries: int = 1
    max_poll_streak: int = 3
    close_tool_mode: str = 'auto'  # 'auto' | 'required' | 'absent'


@dataclass
class AuditReport:
    source: str
    session_agent_path: str = '/root'
    is_subagent_trace: bool = False
    total_spawns: int = 0
    failed_spawns: int = 0
    peak_concurrency: int = 0
    peak_open_unclosed: int = 0
    peak_scheduled_active: int = 0
    verified_slot_releases: int = 0
    unclosed_at_exit: list[str] = field(default_factory=list)
    active_at_exit: list[str] = field(default_factory=list)
    recoveries_by_child: dict[str, int] = field(default_factory=dict)
    recoveries_by_mission: dict[str, int] = field(default_factory=dict)
    infra_retries_by_mission: dict[str, int] = field(default_factory=dict)
    infra_retries: int = 0
    post_close_wakeups: int = 0
    full_history_forks: int = 0
    max_poll_streak: int = 0
    compactions: int = 0
    root_substantive_calls: int = 0
    root_worked_during_parallel: bool = False
    close_tool_effective: bool = False
    identified_attempts: int = 0
    unverified: list[Violation] = field(default_factory=list)
    violations: list[Violation] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.violations:
            return 'FAIL'
        return 'UNVERIFIED' if self.unverified else 'PASS'

    @property
    def attempts(self) -> int:
        return self.total_spawns + self.failed_spawns

    def to_dict(self) -> dict[str, Any]:
        return {
            'source': self.source,
            'status': self.status,
            'ok': self.status == 'PASS',
            'mission_coverage': {'identified': self.identified_attempts, 'attempts': self.attempts},
            'unverified': [v.to_dict() for v in self.unverified],
            'session_agent_path': self.session_agent_path,
            'is_subagent_trace': self.is_subagent_trace,
            'total_spawns': self.total_spawns,
            'failed_spawns': self.failed_spawns,
            'peak_concurrency': self.peak_concurrency,
            'peak_open_unclosed': self.peak_open_unclosed,
            'peak_scheduled_active': self.peak_scheduled_active,
            'verified_slot_releases': self.verified_slot_releases,
            'unclosed_at_exit': self.unclosed_at_exit,
            'active_at_exit': self.active_at_exit,
            'recoveries_by_child': self.recoveries_by_child,
            'recoveries_by_mission': self.recoveries_by_mission,
            'infra_retries_by_mission': self.infra_retries_by_mission,
            'infra_retries': self.infra_retries,
            'post_close_wakeups': self.post_close_wakeups,
            'full_history_forks': self.full_history_forks,
            'max_poll_streak': self.max_poll_streak,
            'compactions': self.compactions,
            'root_substantive_calls': self.root_substantive_calls,
            'root_worked_during_parallel': self.root_worked_during_parallel,
            'close_tool_effective': self.close_tool_effective,
            'violations': [v.to_dict() for v in self.violations],
        }


def _strict_json_loads(text: str, location: str) -> Any:
    def reject_constant(token: str) -> Any:
        raise TraceParseError(f'{location}: non-finite JSON constant {token!r} is not allowed')

    try:
        return json.loads(text, parse_constant=reject_constant)
    except TraceParseError:
        raise
    except json.JSONDecodeError as exc:
        raise TraceParseError(f'{location}: invalid JSON ({exc.msg} at col {exc.colno})') from exc


def load_records(text: str, source: str = '<memory>') -> list[dict[str, Any]]:
    stripped = text.strip()
    if not stripped:
        return []
    if stripped.startswith('['):
        parsed = _strict_json_loads(stripped, source)
        if not isinstance(parsed, list):
            raise TraceParseError(f'{source}: expected JSON array')
        records: list[dict[str, Any]] = []
        for idx, item in enumerate(parsed, 1):
            if not isinstance(item, dict):
                raise TraceParseError(f'{source}[{idx}]: expected JSON object, got {type(item).__name__}')
            records.append(item)
        return records

    records = []
    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        item = _strict_json_loads(line, f'{source}:{lineno}')
        if not isinstance(item, dict):
            raise TraceParseError(f'{source}:{lineno}: expected JSON object, got {type(item).__name__}')
        records.append(item)
    return records


def normalize_tool_name(name: str) -> str:
    cleaned = name.strip()
    for prefix in ('collaboration.', 'multi_agent.', 'functions.', 'tools.', 'default_api:'):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix):]
    if '.' in cleaned:
        ns, tail = cleaned.rsplit('.', 1)
        if tail in ALL_AGENT_TOOLS and ns.strip().lower() in HOST_TOOL_NAMESPACES:
            return tail
    return cleaned


def _unwrap_tool_invocation(raw_name: str, raw_args: Any) -> tuple[str, Any]:
    cleaned = normalize_tool_name(raw_name)
    if cleaned == 'CallDynamicTool' and isinstance(raw_args, dict):
        inner_tool = raw_args.get('toolName') or raw_args.get('ToolName') or raw_args.get('tool')
        if isinstance(inner_tool, str) and inner_tool.strip():
            ns = raw_args.get('namespace') or raw_args.get('server') or raw_args.get('ServerName')
            inner_clean = inner_tool.strip()
            if isinstance(ns, str) and ns.strip() and '.' not in inner_clean:
                inner_clean = f'{ns.strip()}.{inner_clean}'
            unwrapped_args = raw_args.get('arguments', raw_args.get('Arguments', raw_args.get('input', {})))
            return inner_clean, unwrapped_args
    return raw_name, raw_args


def _parse_args(raw: Any, location: str, allow_freeform: bool = False) -> dict[str, Any]:
    if raw is None or raw == '':
        return {}
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        if allow_freeform:
            stripped = raw.strip()
            if stripped.startswith('{') and stripped.endswith('}'):
                try:
                    parsed = _strict_json_loads(stripped, location)
                    if isinstance(parsed, dict):
                        return parsed
                except TraceParseError:
                    pass
            return {'_raw_input': raw}
        parsed = _strict_json_loads(raw, location)
        if not isinstance(parsed, dict):
            raise TraceParseError(f'{location}: tool arguments must decode to an object')
        return parsed
    if allow_freeform:
        return {'_raw_input': raw}
    raise TraceParseError(f'{location}: unsupported tool arguments type {type(raw).__name__}')


def _normalize_output(value: Any, _depth: int = 0) -> Any:
    if _depth >= 4:
        return value
    if isinstance(value, str):
        s = value.strip()
        if (s.startswith('{') and s.endswith('}')) or (s.startswith('[') and s.endswith(']')):
            try:
                return _normalize_output(json.loads(s), _depth + 1)
            except (ValueError, RecursionError):
                return value
        return value
    if isinstance(value, list) and value and all(
        isinstance(el, dict) and isinstance(el.get('text'), str) for el in value
    ):
        joined = '\n'.join(el['text'] for el in value).strip()
        return _normalize_output(joined, _depth + 1)
    return value


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get('text'), str):
                parts.append(item['text'])
        return '\n'.join(parts)
    return ''


def _caller_metadata(
    record: dict[str, Any],
    inner: dict[str, Any] | None = None,
    default_caller: str | None = None,
    default_depth: int = 0,
) -> tuple[str | None, int]:
    sources = [inner, record] if inner else [record]
    caller_id: str | None = None
    depth = default_depth
    for src in sources:
        if not isinstance(src, dict):
            continue
        for key in ('caller_agent_id', 'sender_thread_id', 'actor_id', 'sender_id', 'agent_id', 'source_agent_id'):
            val = src.get(key)
            if isinstance(val, str) and val.strip() and caller_id is None:
                caller_id = val.strip()
        raw_depth = src.get('depth', src.get('subagent_depth'))
        if isinstance(raw_depth, int) and not isinstance(raw_depth, bool) and raw_depth > depth:
            depth = raw_depth
        if src.get('isSidechain') is True and depth == 0:
            depth = 1
        parent = (
            src.get('parent_agent_id')
            or src.get('parent_thread_id')
            or src.get('parent_conversation_id')
        )
        if isinstance(parent, str) and parent.strip() and depth == 0:
            depth = 1
    if caller_id is None and default_caller and default_depth > 0:
        caller_id = default_caller
    return caller_id, depth


_ANTIGRAVITY_ESCAPE_MAP = {
    '"': '"',
    '\\': '\\',
    '/': '/',
    'b': '\b',
    'f': '\f',
    'n': '\n',
    'r': '\r',
    't': '\t',
}


_AGY_KNOWN_STR_KEYS = {
    'Action',
    'action',
    'Recipient',
    'recipient',
    'TypeName',
    'type_name',
    'Role',
    'role',
    'Workspace',
    'workspace',
    'Prompt',
    'prompt',
    'Message',
    'message',
    'Description',
    'description',
    'Script',
    'ScriptPath',
    'TaskId',
    'task_id',
    'Path',
    'CommandLine',
    'focus',
    'query',
    'toolSummary',
    'Model',
    'model',
    'Name',
    'name',
    'SubagentName',
    'AgentName',
    'Target',
    'Replacement',
    'Content',
    'ServerName',
    'ToolName',
    'Uri',
}
_AGY_STRONG_ENCODED_KEYS = {
    'Action',
    'action',
    'Workspace',
    'workspace',
    'TypeName',
    'type_name',
    'Recipient',
    'recipient',
    'TaskId',
    'task_id',
    'ConversationIds',
    'conversationIds',
    'WaitMsBeforeAsync',
    'NotificationTimeoutSeconds',
    'IsDaemon',
    'Overwrite',
    'Append',
    'StartLine',
    'EndLine',
    'ByteOffset',
    'Role',
    'Model',
}


def _strip_agy_system_envelope(text: str) -> str:
    return _AGY_SYS_ENVELOPE_RE.sub('', text, count=1)


def _unescape_truncated_agy_string(raw: str) -> str:
    body = ANTIGRAVITY_TRUNCATED_RE.sub('', raw)
    if body.startswith('"'):
        body = body[1:]

    def _repl(match: re.Match[str]) -> str:
        tok = match.group(1)
        if tok.startswith('u'):
            return chr(int(tok[1:], 16))
        return _ANTIGRAVITY_ESCAPE_MAP.get(tok, tok)

    unescaped = ANTIGRAVITY_JSON_ESCAPE_RE.sub(_repl, body)
    return unescaped.encode('utf-16', 'surrogatepass').decode('utf-16', 'replace')


def _is_agy_encoded_arg_entry(key: str, val: Any) -> bool:
    if not isinstance(val, str):
        return False
    if key in _AGY_KNOWN_STR_KEYS and val != 'null' and not val.startswith('"'):
        return False
    try:
        json.loads(val)
        return True
    except ValueError:
        return bool(ANTIGRAVITY_TRUNCATED_RE.search(val) and val.startswith(('"', '[', '{')))


def _is_agy_encoded_args_dict(raw_args: Any) -> bool:
    return (
        isinstance(raw_args, dict)
        and bool(raw_args)
        and all(_is_agy_encoded_arg_entry(str(k), v) for k, v in raw_args.items())
    )


def _detect_agy_encoded_args_file(records: list[dict[str, Any]]) -> bool:
    arg_dicts: list[dict[str, Any]] = []
    for rec in records:
        if rec.get('type') != 'PLANNER_RESPONSE':
            continue
        tcs = rec.get('tool_calls')
        if not isinstance(tcs, list):
            continue
        for tc in tcs:
            if not isinstance(tc, dict):
                continue
            fn = tc.get('function') if isinstance(tc.get('function'), dict) else tc
            raw_args = fn.get('args') if isinstance(fn.get('args'), dict) else fn.get('arguments')
            if isinstance(raw_args, dict) and raw_args:
                arg_dicts.append(raw_args)
    return bool(arg_dicts) and all(_is_agy_encoded_args_dict(d) for d in arg_dicts)


def _decode_agy_args(raw_args: Any) -> Any:
    if not isinstance(raw_args, dict) or not raw_args:
        return raw_args
    decoded: dict[str, Any] = {}
    for key, val in raw_args.items():
        if isinstance(val, str):
            try:
                decoded[key] = json.loads(val)
            except ValueError:
                if ANTIGRAVITY_TRUNCATED_RE.search(val):
                    decoded[key] = (
                        _unescape_truncated_agy_string(val)
                        if val.startswith('"')
                        else ANTIGRAVITY_TRUNCATED_RE.sub('', val)
                    )
                else:
                    decoded[key] = val
        else:
            decoded[key] = val
    return decoded


def _deduplicate_antigravity_steps(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not any(
        isinstance(r.get('step_index'), int)
        and not isinstance(r.get('step_index'), bool)
        and r.get('type') in ANTIGRAVITY_STEP_TYPES
        for r in records
    ):
        return records
    step_pos: dict[int, int] = {}
    deduped: list[dict[str, Any]] = []
    for rec in records:
        si = rec.get('step_index')
        if isinstance(si, int) and not isinstance(si, bool) and rec.get('type') in ANTIGRAVITY_STEP_TYPES:
            if si in step_pos:
                deduped[step_pos[si]] = rec
            else:
                step_pos[si] = len(deduped)
                deduped.append(rec)
        else:
            deduped.append(rec)
    return deduped


def extract_events(
    records: list[dict[str, Any]],
    source: str = '<trace>',
) -> tuple[list[tuple[str, Any]], str, int, set[str]]:
    """Return (events, session_agent_path, session_depth, parent_agent_ids)."""
    records = _deduplicate_antigravity_steps(records)
    agy_json_encoded_args = _detect_agy_encoded_args_file(records)
    events: list[tuple[str, Any]] = []
    calls_by_id: dict[str, NormalizedCall] = {}
    seen_outputs: set[str] = set()
    pending_agy_call_ids: list[str] = []
    agy_step_to_cid: dict[int, str] = {}
    saw_agy_user_or_planner = False
    counter = 0
    session_agent_path = '/root'
    session_depth = 0
    parent_agent_ids: set[str] = set()
    saw_compacted_record = any(r.get('type') == 'compacted' for r in records)

    agy_source_conv_id: str | None = None
    if source not in {'<trace>', '<memory>', '<stdin>'}:
        src_path = Path(source)
        if (
            src_path.parent.name == 'logs'
            and src_path.parent.parent.name == '.system_generated'
            and src_path.parent.parent.parent.name
        ):
            agy_source_conv_id = src_path.parent.parent.parent.name

    # Detect Claude Code pure-sidechain subagent traces where every sidechain-annotated record is true.
    sidechain_flags = [r.get('isSidechain') for r in records if isinstance(r.get('isSidechain'), bool)]
    if sidechain_flags and all(sidechain_flags):
        session_depth = max(session_depth, 1)

    # In Codex child rollouts created with fork_turns="all", Cursor side chats
    # containing <side_chat_boundary>, or Antigravity forked workers, records up to
    # the boundary are inherited parent/peer transcript.
    fork_boundary_idx = 0
    has_side_chat_boundary = False
    first_meta = records[0].get('payload') if records and records[0].get('type') == 'session_meta' else None
    has_fork_meta = isinstance(first_meta, dict) and bool(
        first_meta.get('parent_thread_id') or first_meta.get('forked_from_id')
    )
    for scan_idx, scan_rec in enumerate(records, 1):
        if scan_rec.get('type') == 'SYSTEM_MESSAGE':
            agy_sys_text = _content_text(scan_rec.get('content'))
            if agy_sys_text:
                agy_sys_body = _strip_agy_system_envelope(agy_sys_text)
                if ANTIGRAVITY_FORK_BOUNDARY_BODY_RE.match(agy_sys_body):
                    fork_boundary_idx = max(fork_boundary_idx, scan_idx)
                    session_depth = max(session_depth, 1)
                    if session_agent_path == '/root':
                        session_agent_path = f'/subagent/{agy_source_conv_id}' if agy_source_conv_id else '/subagent'
        scan_msg = scan_rec.get('message') if isinstance(scan_rec.get('message'), dict) else None
        scan_inner = (
            scan_rec['payload']
            if scan_rec.get('type') == 'response_item' and isinstance(scan_rec.get('payload'), dict)
            else (scan_msg if scan_msg is not None and isinstance(scan_msg.get('content'), (list, str)) else scan_rec)
        )
        scan_role = scan_inner.get('role') or scan_rec.get('role')
        if scan_role in {'developer', 'user', 'system'}:
            scan_text = _content_text(scan_inner.get('content'))
            if (
                has_fork_meta
                and scan_inner.get('type') == 'message'
                and scan_role == 'developer'
                and CHILD_FORK_BOUNDARY_TEXT in scan_text
                and not fork_boundary_idx
            ):
                fork_boundary_idx = scan_idx
            elif scan_text and SIDE_CHAT_BOUNDARY_RE.search(scan_text):
                fork_boundary_idx = max(fork_boundary_idx, scan_idx)
                has_side_chat_boundary = True

    if not has_side_chat_boundary and source not in {'<trace>', '<memory>', '<stdin>'}:
        src_path = Path(source)
        if 'subagents' in src_path.parts[:-1]:
            session_depth = max(session_depth, 1)
            if session_agent_path == '/root':
                session_agent_path = f'/subagent/{src_path.stem}'
            if src_path.parent.name == 'subagents' and src_path.parent.parent.name:
                parent_agent_ids.add(src_path.parent.parent.name)

    def add_call(
        raw_name: str,
        raw_args: Any,
        call_id: str | None,
        caller_id: str | None,
        depth: int,
        loc: str,
        inline_output: Any = None,
        has_inline_output: bool = False,
    ) -> int | None:
        nonlocal counter
        raw_name, raw_args = _unwrap_tool_invocation(raw_name, raw_args)
        cid = call_id.strip() if isinstance(call_id, str) and call_id.strip() else None
        if cid and cid in calls_by_id:
            existing = calls_by_id[cid]
            if has_inline_output and cid not in seen_outputs:
                seen_outputs.add(cid)
                existing.output = _normalize_output(inline_output)
                existing.has_output = True
                events.append(('output', (cid, existing.output, existing)))
            return None
        counter += 1
        base_name = normalize_tool_name(raw_name)
        call = NormalizedCall(
            index=counter,
            call_id=cid,
            raw_name=raw_name,
            base_name=base_name,
            args=_parse_args(
                raw_args,
                loc,
                allow_freeform=(base_name not in ALL_AGENT_TOOLS),
            ),
            caller_id=caller_id,
            caller_depth=depth,
        )
        if cid:
            calls_by_id[cid] = call
        events.append(('call', call))
        if has_inline_output:
            if cid:
                seen_outputs.add(cid)
            call.output = _normalize_output(inline_output)
            call.has_output = True
            events.append(('output', (cid, call.output, call)))
        return call.index

    def add_output(call_id: str | None, payload: Any) -> None:
        cid = call_id.strip() if isinstance(call_id, str) and call_id.strip() else None
        if cid and cid in seen_outputs:
            return
        if cid:
            seen_outputs.add(cid)
        parsed = _normalize_output(payload)
        linked = calls_by_id.get(cid) if cid else None
        if linked is not None:
            linked.output = parsed
            linked.has_output = True
        events.append(('output', (cid, parsed, linked)))

    for idx, rec in enumerate(records, 1):
        loc = f'{source}#{idx}'
        rec_type = rec.get('type')

        if rec_type == 'session_meta' and isinstance(rec.get('payload'), dict):
            if idx == 1 or not fork_boundary_idx:
                meta = rec['payload']
                parent_tid = meta.get('parent_thread_id') or meta.get('parent_conversation_id')
                if isinstance(parent_tid, str) and parent_tid.strip():
                    session_depth = max(session_depth, 1)
                    parent_agent_ids.add(parent_tid.strip())
                apath = meta.get('agent_path')
                if isinstance(apath, str) and apath.strip():
                    session_agent_path = apath.strip()
                    if session_agent_path != '/root':
                        session_depth = max(session_depth, max(1, session_agent_path.strip('/').count('/')))
                elif session_depth > 0 and session_agent_path == '/root':
                    tid = meta.get('id')
                    if isinstance(tid, str) and tid.strip():
                        session_agent_path = f'/subagent/{tid.strip()}'
            continue

        if fork_boundary_idx and idx <= fork_boundary_idx:
            continue

        if rec_type in {'compacted', 'CHECKPOINT'}:
            events.append(('compaction', None))
            continue

        if rec_type == 'ERROR_MESSAGE' and rec.get('source') == 'SYSTEM':
            continue

        if rec_type == 'USER_INPUT':
            pending_agy_call_ids.clear()
            agy_step_to_cid.clear()
            saw_agy_user_or_planner = True
            user_text = _content_text(rec.get('content'))
            if user_text and CURSOR_BG_COMPLETION_TEXT in user_text:
                events.append(('unlinked_bg_complete', 1))
            continue

        if rec_type == 'SYSTEM_MESSAGE':
            sys_text = _content_text(rec.get('content'))
            sys_body = _strip_agy_system_envelope(sys_text) if sys_text else ''
            msg_match = ANTIGRAVITY_SYSTEM_MSG_BODY_RE.match(sys_body) if sys_body else None
            if sys_body and not msg_match:
                rem_match = SUBAGENT_REMINDER_RE.search(sys_body)
                if rem_match:
                    parent_agent_ids.add(rem_match.group(1).strip())
                    session_depth = max(session_depth, 1)
                    if session_agent_path == '/root':
                        session_agent_path = f'/subagent/{agy_source_conv_id}' if agy_source_conv_id else '/subagent'
            if not saw_agy_user_or_planner and rec.get('source') == 'SYSTEM_SDK':
                session_depth = max(session_depth, 1)
                if session_agent_path == '/root':
                    session_agent_path = f'/subagent/{agy_source_conv_id}' if agy_source_conv_id else '/subagent'
            if msg_match:
                sender_id = msg_match.group(1).strip()
                if sender_id:
                    if not saw_agy_user_or_planner:
                        if '/task-' not in sender_id:
                            parent_agent_ids.add(sender_id)
                            session_depth = max(session_depth, 1)
                            if session_agent_path == '/root':
                                session_agent_path = (
                                    f'/subagent/{agy_source_conv_id}' if agy_source_conv_id else '/subagent'
                                )
                    elif sender_id not in parent_agent_ids:
                        events.append(
                            (
                                'subagent_activity',
                                {'kind': 'completed', 'agent_path': sender_id, 'agent_thread_id': sender_id},
                            )
                        )
            continue

        if rec_type == 'GENERIC':
            gsi = rec.get('step_index')
            matched_cid: str | None = None
            if isinstance(gsi, int) and not isinstance(gsi, bool) and gsi in agy_step_to_cid:
                matched_cid = agy_step_to_cid.pop(gsi)
            elif pending_agy_call_ids:
                matched_cid = pending_agy_call_ids.pop(0)
            if matched_cid is not None:
                raw_content = rec.get('content')
                if str(rec.get('status') or '').strip().upper() == 'ERROR':
                    err_str = _content_text(raw_content) or 'Encountered error in step execution'
                    out_val: Any = {'is_error': True, 'error': err_str}
                else:
                    out_val = raw_content
                add_output(matched_cid, out_val)
            continue

        if rec_type == 'event_msg' and isinstance(rec.get('payload'), dict):
            ev_payload = rec['payload']
            if ev_payload.get('type') == 'item_completed' and isinstance(ev_payload.get('item'), dict):
                item = ev_payload['item']
                itype = item.get('type')
                if itype == 'SubAgentActivity':
                    events.append(
                        (
                            'subagent_activity',
                            {
                                'kind': item.get('kind'),
                                'id': item.get('id'),
                                'agent_path': item.get('agent_path'),
                                'agent_thread_id': item.get('agent_thread_id'),
                                'error': item.get('error') or item.get('message'),
                                'zero_effects': _zero_effects_verified(item),
                            },
                        )
                    )
                elif itype == 'ContextCompaction' and not saw_compacted_record:
                    events.append(('compaction', None))
            continue

        # codex exec --json ThreadEvent items
        if rec_type == 'item.completed' and isinstance(rec.get('item'), dict):
            item = rec['item']
            itype = item.get('type')
            if itype == 'collab_tool_call':
                tname = item.get('tool') or item.get('name')
                if isinstance(tname, str) and tname.strip():
                    if tname.strip() == 'wait':
                        tname = 'wait_agent'
                    caller_id, depth = _caller_metadata(
                        rec, item, default_caller=session_agent_path, default_depth=session_depth
                    )
                    receivers = item.get('receiver_thread_ids')
                    first_target = item.get('receiver_thread_id') or (
                        receivers[0] if isinstance(receivers, list) and receivers else None
                    )
                    synth_args: dict[str, Any] = {}
                    if isinstance(first_target, str) and first_target.strip():
                        synth_args['id'] = first_target.strip()
                    if isinstance(receivers, list) and receivers:
                        synth_args['ids'] = receivers
                    if isinstance(item.get('prompt'), str):
                        synth_args['message'] = item['prompt']
                    for opt_key in ('model', 'reasoning_effort', 'agent_type', 'fork_turns', 'fork_context', 'task_name'):
                        if item.get(opt_key) is not None:
                            synth_args[opt_key] = item[opt_key]
                    states = item.get('agents_states')
                    if item.get('status') == 'failed' or item.get('error'):
                        synth_out: Any = {'error': item.get('error') or 'collab_tool_call failed'}
                    elif normalize_tool_name(tname) == 'spawn_agent' and first_target:
                        synth_out = {'agent_id': first_target, 'status': states}
                    elif normalize_tool_name(tname) == 'close_agent' and states is None:
                        synth_out = {'ok': item.get('status') == 'completed'}
                    elif states is not None:
                        synth_out = {'status': states}
                    else:
                        synth_out = {'ok': True}
                    add_call(
                        tname,
                        synth_args,
                        item.get('id'),
                        caller_id,
                        depth,
                        loc,
                        inline_output=synth_out,
                        has_inline_output=True,
                    )
            elif itype in {'command_execution', 'file_change', 'mcp_tool_call', 'web_search'}:
                caller_id, depth = _caller_metadata(
                    rec, item, default_caller=session_agent_path, default_depth=session_depth
                )
                add_call(str(itype), {}, item.get('id'), caller_id, depth, loc)
            continue

        # Claude Code / Anthropic message wrapper ({"type": "assistant"|"user", "message": {"role": ..., "content": [...]}})
        msg_obj = rec.get('message') if isinstance(rec.get('message'), dict) else None
        inner = (
            rec['payload']
            if rec_type == 'response_item' and isinstance(rec.get('payload'), dict)
            else (msg_obj if msg_obj is not None and isinstance(msg_obj.get('content'), (list, str)) else rec)
        )
        rtype = inner.get('type')

        # Scan developer/system/user prompts for Codex <multi_agent_role>, Antigravity <subagent_reminder>,
        # or Cursor background subagent completion wakeups.
        eff_role = inner.get('role') or rec.get('role')
        if eff_role in {'developer', 'system', 'user'} and not isinstance(inner.get('tool_calls'), list):
            text = _content_text(inner.get('content'))
            if text:
                role_match = MULTI_AGENT_ROLE_RE.search(text)
                if role_match and eff_role == 'developer':
                    apath = role_match.group(1).strip()
                    session_agent_path = apath
                    if apath != '/root':
                        session_depth = max(session_depth, max(1, apath.strip('/').count('/')))
                if eff_role in {'developer', 'system'}:
                    rem_match = SUBAGENT_REMINDER_RE.search(text)
                    if rem_match:
                        parent_agent_ids.add(rem_match.group(1).strip())
                        session_depth = max(session_depth, 1)
                        if session_agent_path == '/root':
                            session_agent_path = '/subagent'
                if eff_role == 'user' and CURSOR_BG_COMPLETION_TEXT in text:
                    events.append(('unlinked_bg_complete', 1))

        # Anthropic / Claude Code / Cursor content blocks: tool_use + tool_result
        content_blocks = inner.get('content')
        if isinstance(content_blocks, list) and any(
            isinstance(b, dict) and b.get('type') in {'tool_use', 'tool_result'} for b in content_blocks
        ):
            caller_id, depth = _caller_metadata(
                rec, inner, default_caller=session_agent_path, default_depth=session_depth
            )
            turn_call_indices: list[int] = []
            for b_idx, block in enumerate(content_blocks, 1):
                if not isinstance(block, dict):
                    continue
                btype = block.get('type')
                if btype == 'tool_use' and isinstance(block.get('name'), str):
                    cidx = add_call(
                        block['name'],
                        block.get('input', block.get('arguments')),
                        block.get('id') or block.get('call_id'),
                        caller_id,
                        depth,
                        f'{loc}.content[{b_idx}]',
                    )
                    if cidx is not None:
                        turn_call_indices.append(cidx)
                elif btype == 'tool_result':
                    raw_res = block.get('content')
                    if block.get('is_error') is True:
                        err_msg = _content_text(raw_res) or str(raw_res or 'tool_result error')
                        out_val: Any = {'is_error': True, 'error': err_msg}
                    else:
                        out_val = _content_text(raw_res) if isinstance(raw_res, list) else raw_res
                    add_output(block.get('tool_use_id') or block.get('call_id') or block.get('id'), out_val)
            if turn_call_indices:
                events.append(('turn_end', turn_call_indices))
            continue

        if rtype == 'message' and inner.get('role') == 'developer':
            continue

        if rtype == 'agent_message':
            author = inner.get('author')
            text = _content_text(inner.get('content')).lstrip()
            if (
                isinstance(author, str)
                and author.strip()
                and author.strip() != '/root'
                and text.startswith('Message Type: FINAL_ANSWER')
            ):
                events.append(
                    (
                        'subagent_activity',
                        {'kind': 'completed', 'agent_path': author.strip(), 'agent_thread_id': None},
                    )
                )
            continue

        if rtype in {'function_call', 'custom_tool_call'} and isinstance(inner.get('name'), str):
            caller_id, depth = _caller_metadata(
                rec, inner, default_caller=session_agent_path, default_depth=session_depth
            )
            raw_name = inner['name'].strip()
            namespace = inner.get('namespace')
            if isinstance(namespace, str) and namespace.strip() and '.' not in raw_name:
                raw_name = f'{namespace.strip()}.{raw_name}'
            raw_args = inner.get('arguments') if rtype == 'function_call' else inner.get('input', inner.get('arguments'))
            cidx = add_call(
                raw_name,
                raw_args,
                inner.get('call_id') or inner.get('id'),
                caller_id,
                depth,
                loc,
            )
            if cidx is not None and not (inner.get('call_id') or inner.get('id')):
                events.append(('turn_end', [cidx]))
            continue

        if rtype in {'function_call_output', 'custom_tool_call_output'}:
            add_output(inner.get('call_id') or inner.get('id'), inner.get('output'))
            continue

        if isinstance(inner.get('tool_calls'), list):
            is_agy_planner = rec_type == 'PLANNER_RESPONSE'
            if is_agy_planner:
                pending_agy_call_ids.clear()
                agy_step_to_cid.clear()
                saw_agy_user_or_planner = True
                if str(rec.get('status') or '').strip().upper() == 'ERROR':
                    continue
            caller_id, depth = _caller_metadata(
                rec, inner, default_caller=session_agent_path, default_depth=session_depth
            )
            valid_tcs: list[tuple[int, dict[str, Any], dict[str, Any], str]] = []
            for t_idx, tc in enumerate(inner['tool_calls'], 1):
                if not isinstance(tc, dict):
                    continue
                fn = tc.get('function') if isinstance(tc.get('function'), dict) else tc
                name = fn.get('name')
                if isinstance(name, str):
                    valid_tcs.append((t_idx, tc, fn, name))

            psi = rec.get('step_index')
            next_boundary_idx0 = len(records)
            turn_generics: list[dict[str, Any]] = []
            if is_agy_planner:
                for fwd_idx0 in range(idx, len(records)):
                    if records[fwd_idx0].get('type') in {'PLANNER_RESPONSE', 'USER_INPUT'}:
                        next_boundary_idx0 = fwd_idx0
                        break
                turn_generics = [r for r in records[idx:next_boundary_idx0] if r.get('type') == 'GENERIC']
            use_step_offsets = bool(
                is_agy_planner
                and isinstance(psi, int)
                and not isinstance(psi, bool)
                and all(
                    isinstance(g.get('step_index'), int)
                    and not isinstance(g.get('step_index'), bool)
                    and 1 <= g['step_index'] - psi <= len(valid_tcs)
                    for g in turn_generics
                )
            )
            generic_si_set = {g['step_index'] for g in turn_generics} if use_step_offsets else set()
            max_later_si = (
                max(
                    (
                        r['step_index']
                        for r in records[idx:]
                        if isinstance(r.get('step_index'), int) and not isinstance(r.get('step_index'), bool)
                    ),
                    default=psi,
                )
                if use_step_offsets and isinstance(psi, int)
                else 0
            )
            trunc_fields = rec.get('truncated_fields') if isinstance(rec.get('truncated_fields'), list) else []

            turn_call_indices = []
            turn_aborted_cids: list[str] = []
            for offset, (t_idx, tc, fn, name) in enumerate(valid_tcs, 1):
                raw_tc_args = fn.get('arguments', fn.get('args'))
                if is_agy_planner and _is_agy_encoded_args_dict(raw_tc_args) and (
                    agy_json_encoded_args
                    or 'tool_calls' in trunc_fields
                    or len(raw_tc_args) >= 2
                    or any(k in _AGY_STRONG_ENCODED_KEYS for k in raw_tc_args)
                ):
                    raw_tc_args = _decode_agy_args(raw_tc_args)
                explicit_cid = tc.get('id') or tc.get('call_id')
                eff_cid = explicit_cid or (f'__agy_{idx}_{t_idx}' if is_agy_planner else None)
                cidx = add_call(
                    name,
                    raw_tc_args,
                    eff_cid,
                    caller_id,
                    depth,
                    f'{loc}.tool_calls[{t_idx}]',
                )
                if is_agy_planner and explicit_cid is None and cidx is not None and eff_cid is not None:
                    if use_step_offsets and isinstance(psi, int):
                        expected_si = psi + offset
                        if expected_si in generic_si_set:
                            agy_step_to_cid[expected_si] = eff_cid
                        elif expected_si < max_later_si or next_boundary_idx0 < len(records):
                            turn_aborted_cids.append(eff_cid)
                    else:
                        pending_agy_call_ids.append(eff_cid)
                elif cidx is not None:
                    turn_call_indices.append(cidx)
            for aborted_cid in turn_aborted_cids:
                add_output(aborted_cid, {'is_error': True, 'error': 'aborted before dispatch'})
            if turn_call_indices:
                events.append(('turn_end', turn_call_indices))
            continue

        if rec_type == 'PLANNER_RESPONSE':
            pending_agy_call_ids.clear()
            agy_step_to_cid.clear()
            saw_agy_user_or_planner = True
            continue

        if inner.get('role') == 'tool' and (inner.get('tool_call_id') or inner.get('call_id')):
            add_output(inner.get('tool_call_id') or inner.get('call_id'), inner.get('content'))
            continue

        if isinstance(inner.get('tool'), str):
            caller_id, depth = _caller_metadata(
                rec, inner, default_caller=session_agent_path, default_depth=session_depth
            )
            has_out = 'output' in inner or 'result' in inner
            out_val = inner.get('output', inner.get('result'))
            cidx = add_call(
                inner['tool'],
                inner.get('args', inner.get('arguments')),
                inner.get('call_id') or inner.get('id'),
                caller_id,
                depth,
                loc,
                inline_output=out_val,
                has_inline_output=has_out,
            )
            if cidx is not None and not has_out and not (inner.get('call_id') or inner.get('id')):
                events.append(('turn_end', [cidx]))

    return events, session_agent_path, session_depth, parent_agent_ids


def _extract_child_id_from_output(output: Any) -> str | None:
    if isinstance(output, dict):
        for key in (
            'agent_id',
            'agent_path',
            'agent_name',
            'task_name',
            'thread_id',
            'task_id',
            'TaskId',
            'conversationId',
            'conversation_id',
            'ConversationId',
            'subagent_id',
            'id',
        ):
            val = output.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        for nested_key in ('data', 'result', 'agent'):
            nested = output.get(nested_key)
            if isinstance(nested, dict):
                found = _extract_child_id_from_output(nested)
                if found:
                    return found
    elif isinstance(output, str):
        match = AGENT_ID_TEXT_RE.search(output)
        if match:
            return match.group(1)
        bg_match = ANTIGRAVITY_BG_TASK_ID_RE.search(output)
        if bg_match:
            return bg_match.group(1)
    return None


def _extract_child_aliases_from_output(output: Any) -> list[str]:
    aliases: list[str] = []
    if isinstance(output, dict):
        for key in (
            'agent_id',
            'agent_path',
            'task_name',
            'nickname',
            'thread_id',
            'task_id',
            'TaskId',
            'conversationId',
            'conversation_id',
            'ConversationId',
            'subagent_id',
            'id',
        ):
            val = output.get(key)
            if isinstance(val, str) and val.strip():
                aliases.append(val.strip())
    return aliases


def _error_text(output: Any) -> str:
    if isinstance(output, str):
        return output
    if isinstance(output, dict):
        parts = [str(output.get(k)) for k in ('error', 'message', 'status', 'detail') if output.get(k)]
        return ' '.join(parts)
    return ''


def _is_tool_error(output: Any, allow_child_id: bool = False) -> bool:
    if output is None:
        return False
    if isinstance(output, dict):
        if output.get('is_error') is True or output.get('ok') is False or output.get('success') is False:
            return True
        if 'error' in output and output['error']:
            return True
        status = str(output.get('status', '')).lower()
        if DENIED_RE.match(status) or status in {
            'error', 'failed', 'rejected', 'capacity_exceeded', 'aborted', 'rate_limited', 'quota_exceeded',
        }:
            return True
        return False
    if isinstance(output, str):
        if allow_child_id and _extract_child_id_from_output(output):
            return False
        return bool(ERROR_TEXT_RE.search(output) or DENIED_RE.match(output)
                    or (allow_child_id and TRANSIENT_INFRA_ERROR_RE.match(output)))
    return False


def _extract_message_text(args: dict[str, Any]) -> str:
    for key in (
        'message',
        'Message',
        'prompt',
        'Prompt',
        'task',
        'Task',
        'input',
        'Input',
        'instruction',
        'Instruction',
        'content',
    ):
        val = args.get(key)
        if isinstance(val, str):
            return val
    items = args.get('items')
    if isinstance(items, list):
        parts: list[str] = []
        for item in items:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get('text'), str):
                parts.append(item['text'])
        return ' '.join(parts)
    return ''


def _extract_mission_id(args: dict[str, Any]) -> str | None:
    for key in ('mission_id', 'MissionId'):
        raw = args.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    prompt = _extract_message_text(args).strip()
    if not prompt or FERNET_TOKEN_RE.match(prompt):
        return None
    match = MISSION_ID_TEXT_RE.search(prompt)
    if match:
        return match.group(1).strip()
    return None


def _is_courtesy_or_standby(text: str) -> bool:
    stripped = text.strip()
    if not stripped or FERNET_TOKEN_RE.match(stripped):
        return False
    clauses = re.split(r'[\s，。！？、,.!?；;]+', stripped.rstrip('，。！？、,.!?；;'))
    if all(ZH_ACK_RE.fullmatch(part) for part in clauses):
        return True
    if not IMPERATIVE_WORK_RE.search(stripped):
        if COURTESY_SHORT_RE.match(stripped) or STATUS_POLL_TEXT_RE.match(stripped):
            return True
    if len(stripped) <= 240 and STANDBY_CLAUSE_RE.search(stripped) and not CONCRETE_WORK_HINT_RE.search(stripped):
        return True
    return False


def _is_vague_recovery(text: str) -> bool:
    stripped = text.strip()
    if not stripped or FERNET_TOKEN_RE.match(stripped):
        return False
    return bool(VAGUE_RECOVERY_RE.match(stripped) or re.fullmatch(
        r'(?:请)?(?:继续|继续做|再试一次|继续改进|再检查一下)[。！!]*', stripped
    ))


def _target_id(args: dict[str, Any]) -> str | None:
    for key in (
        'id',
        'agent_id',
        'target',
        'recipient',
        'Recipient',
        'to',
        'agent_path',
        'resume',
        'task_id',
        'TaskId',
        'conversationId',
        'conversation_id',
        'ConversationId',
    ):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def _target_ids(args: dict[str, Any]) -> list[str]:
    result: list[str] = []
    for key in (
        'ConversationIds',
        'conversationIds',
        'conversation_ids',
        'ids',
        'TaskIds',
        'task_ids',
    ):
        raw = args.get(key)
        if isinstance(raw, str):
            stripped = raw.strip()
            if stripped.startswith('[') and stripped.endswith(']'):
                try:
                    raw = json.loads(stripped)
                except ValueError:
                    raw = [stripped]
            elif stripped:
                raw = [stripped]
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, str) and item.strip():
                    clean = item.strip()
                    if clean not in result:
                        result.append(clean)
    single = _target_id(args)
    if single and single not in result:
        result.append(single)
    return result


def _close_confirmed(output: Any, targets: set[str], *, all_children: bool) -> bool:
    """Require positive acknowledgement, scoped to this request and child."""
    if _is_tool_error(output):
        return False
    if isinstance(output, str):
        text = output.strip()
        if text.lower() in {'closed', 'shutdown', 'killed', 'terminated'}:
            return True
        if all_children:
            return text == 'Killed all active subagents'
        return any(text in (f'Killed subagent {tid}', f'Killed {tid}') for tid in targets)
    if not isinstance(output, dict) or output.get('timed_out') or output.get('timeout'):
        return False
    target = _extract_child_id_from_output(output)
    if (target and target not in targets) or output.get('closed') is False:
        return False
    status = output.get('status')
    if isinstance(status, dict):
        return any(tid in status and _close_confirmed(status[tid], targets, all_children=False)
                   for tid in targets)
    if status is not None:
        return str(status).lower() in {'closed', 'shutdown', 'killed', 'terminated', 'success'}
    return output.get('ok') is True or output.get('success') is True or output.get('closed') is True


def _classify_state_and_detail(value: Any) -> tuple[str | None, str]:
    if isinstance(value, str):
        low = value.strip().lower()
        if low in TERMINAL_STATES:
            return 'terminal', (low if low in ERROR_STATES else '')
        if low in NON_TERMINAL_STATES:
            return 'non_terminal', ''
    elif isinstance(value, dict):
        for status_key in ('status', 'agent_status', 'state'):
            if status_key in value:
                kind, detail = _classify_state_and_detail(value[status_key])
                if kind:
                    extra = ' '.join(
                        str(value[k]) for k in ('error', 'message', 'reason', 'detail') if value.get(k)
                    )
                    return kind, f'{detail} {extra}'.strip()
        for key, subval in value.items():
            low = str(key).strip().lower()
            if low in TERMINAL_STATES:
                detail = str(subval) if low in ERROR_STATES and subval is not None else ''
                return 'terminal', f'{low} {detail}'.strip()
            if low in NON_TERMINAL_STATES:
                return 'non_terminal', ''
    return None, ''


def _classify_state_value(value: Any) -> str | None:
    kind, _ = _classify_state_and_detail(value)
    return kind


def _parse_agy_active_subagent_list(text: str) -> list[Any] | None:
    if '<truncated ' in text:
        return None
    if re.search(r'\b(?:no|0)\s+active\s+subagents?(?:\(s\))?\b', text, re.IGNORECASE):
        return []
    match = re.search(r'active\s+subagents?(?:\(s\))?\s*:\s*(\[)', text, re.IGNORECASE)
    if not match:
        return None
    try:
        parsed, _ = json.JSONDecoder().raw_decode(text, match.start(1))
    except ValueError:
        return None
    return parsed if isinstance(parsed, list) else None


def _extract_agy_active_subagent_ids(output: Any) -> set[str] | None:
    if not isinstance(output, str):
        return None
    parsed = _parse_agy_active_subagent_list(output)
    if parsed is None:
        return None
    ids: set[str] = set()
    for item in parsed:
        if isinstance(item, dict):
            for key in ('conversationId', 'conversation_id', 'ConversationId', 'id'):
                val = item.get(key)
                if isinstance(val, str) and val.strip():
                    ids.add(val.strip())
                    break
    return ids


def _has_effects(data: Any) -> bool:
    return isinstance(data, dict) and any(data.get(key) for key in ('writes', 'partial_output', 'external_side_effects'))


def _zero_effects_verified(data: Any) -> bool:
    """Audit annotation on a per-attempt result, never inferred from silence or a prompt."""
    return isinstance(data, dict) and data.get('effects_verified_absent') is True and not _has_effects(data)


def _dispatch_rejected(data: Any) -> bool:
    # A refusal at dispatch is distinct from a timeout or an error mentioning a status code.
    if _has_effects(data) or _extract_child_id_from_output(data):
        return False
    if _zero_effects_verified(data):
        return True
    if isinstance(data, dict):
        if data.get('effects_verified_absent') is False:
            return False
        if data.get('status') == 'rate_limited':
            return True
    return bool(re.fullmatch(
        r'(?:429(?: too many requests)?(?::? rate limit (?:reached|exceeded)(?: for [^\n]+)?)?|'
        r'429 rate limit|rate limit(?: reached| exceeded)?|too many requests|overloaded)',
        _error_text(data).strip(), re.IGNORECASE,
    ))


def _long_or_unspecified_wait(args: dict[str, Any]) -> bool:
    timeout = args.get('timeout_ms')
    return not isinstance(timeout, (int, float)) or timeout >= LONG_WAIT_MS


def _extract_status_updates(
    output: Any,
    known_keys: set[str],
) -> tuple[dict[str, tuple[str, str, bool]], bool, bool]:
    """Collect state, error detail and verified effect evidence per target, plus wait flags."""
    updates: dict[str, tuple[str, str, bool]] = {}
    timed_out = False
    explicit_completed_wait = False
    normalized = _normalize_output(output)
    stack: list[Any] = []
    if isinstance(normalized, str):
        if re.search(r'\b(?:timed?\s*out|timeout|still\s+running)\b|<retrieval_status>\s*timeout\s*</retrieval_status>', normalized, re.IGNORECASE):
            timed_out = True
        xml_tid = re.search(r'<task_id>\s*([^<\s]+)\s*</task_id>', normalized, re.IGNORECASE)
        xml_status = re.search(r'<status>\s*([^<\s]+)\s*</status>', normalized, re.IGNORECASE)
        if xml_status:
            kind, detail = _classify_state_and_detail(xml_status.group(1))
            if kind and xml_tid:
                updates[xml_tid.group(1).strip()] = (kind, detail, False)
            elif kind == 'non_terminal':
                timed_out = True
        parsed_agy_list = _parse_agy_active_subagent_list(normalized)
        if parsed_agy_list is not None:
            stack.append(parsed_agy_list)
        if not stack:
            return updates, timed_out, explicit_completed_wait
    else:
        stack.append(normalized)

    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if (
                node.get('timed_out') is True
                or node.get('timeout') is True
                or str(node.get('retrieval_status', '')).strip().lower() in {'timeout', 'not_ready'}
            ):
                timed_out = True
            elif node.get('timed_out') is False or node.get('timeout') is False:
                explicit_completed_wait = True
            cid = None
            for k in (
                'agent_id',
                'agent_name',
                'agent_path',
                'task_name',
                'task_id',
                'TaskId',
                'conversationId',
                'conversation_id',
                'ConversationId',
                'id',
                'target',
            ):
                v = node.get(k)
                if isinstance(v, str) and v.strip():
                    cid = v.strip()
                    break
            if cid and cid != '/root':
                for status_key in ('status', 'agent_status', 'state'):
                    if status_key in node:
                        kind, detail = _classify_state_and_detail(node[status_key])
                        if kind:
                            extra = ' '.join(
                                str(node[k]) for k in ('error', 'message', 'reason', 'detail') if node.get(k)
                            )
                            updates[cid] = (kind, f'{detail} {extra}'.strip(), _zero_effects_verified(node))
                        break
            for k, v in node.items():
                if k != '/root' and k in known_keys:
                    kind, detail = _classify_state_and_detail(v)
                    if kind:
                        updates[k] = (kind, detail, _zero_effects_verified(v))
                        continue
                if isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(node, list):
            for elem in reversed(node):
                if isinstance(elem, (dict, list)):
                    stack.append(elem)

    return updates, timed_out, explicit_completed_wait


def audit_records(
    records: list[dict[str, Any]],
    source: str = '<trace>',
    config: AuditConfig | None = None,
) -> AuditReport:
    cfg = config or AuditConfig()
    events, session_agent_path, session_depth, parent_agent_ids = extract_events(records, source=source)
    report = AuditReport(
        source=source,
        session_agent_path=session_agent_path,
        is_subagent_trace=(session_depth > 0),
    )

    observed_close_call = any(
        kind == 'call'
        and payload.caller_depth <= session_depth
        and (
            payload.base_name in CLOSE_TOOLS
            or (
                payload.base_name in MANAGE_SUBAGENTS_TOOLS
                and str(payload.args.get('Action') or payload.args.get('action') or '').strip().lower()
                in {'kill', 'kill_all'}
            )
        )
        for kind, payload in events
    )
    if cfg.close_tool_mode == 'required':
        report.close_tool_effective = True
    elif cfg.close_tool_mode == 'absent':
        report.close_tool_effective = False
    else:
        report.close_tool_effective = observed_close_call

    children: dict[str, ChildState] = {}
    archived_children: dict[str, ChildState] = {}
    alias_to_cid: dict[str, str] = {}
    archived_alias_to_cid: dict[str, str] = {}
    unlinked_desc_to_cid: dict[str, str] = {}
    unlinked_child_ids: set[str] = set()
    missions: dict[str, MissionState] = {}
    pending_spawns: dict[int, tuple[NormalizedCall, str]] = {}
    call_id_to_spawn_index: dict[str, int] = {}
    failed_spawn_calls: dict[int, MissionState | None] = {}
    awaiting_capacity_reconcile = False
    hard_quota_exhausted = False
    # Bind receipts at call time, never to the roster at a later reply.
    pending_closes: dict[int, list[tuple[ChildState, set[str]]]] = {}
    consecutive_failed_spawns = 0
    poll_streak = 0
    poll_violation_emitted = False
    concurrency_violation_emitted = False

    parent_prefix = session_agent_path.rstrip('/') or '/root'

    def _alias_variants(raw: str) -> list[str]:
        clean = raw.strip()
        variants = [clean]
        if clean.startswith(parent_prefix + '/'):
            rel = clean[len(parent_prefix) + 1:]
            if rel and '/' not in rel:
                variants.append(rel)
        elif not clean.startswith('/') and '/' not in clean:
            variants.append(f'{parent_prefix}/{clean}')
        return variants

    def bind_aliases(canonical_id: str, *extra: str | None) -> None:
        for raw in (canonical_id, *extra):
            if not isinstance(raw, str) or not raw.strip() or raw.strip() == '/root':
                continue
            for variant in _alias_variants(raw):
                alias_to_cid[variant] = canonical_id
                archived_alias_to_cid.pop(variant, None)

    def resolve_cid(raw_id: str | None) -> str | None:
        if not isinstance(raw_id, str) or not raw_id.strip():
            return None
        for cand in _alias_variants(raw_id):
            if cand in children:
                return cand
            mapped = alias_to_cid.get(cand)
            if mapped and mapped in children:
                return mapped
        return None

    def resolve_archived_key(raw_id: str | None) -> str | None:
        if not isinstance(raw_id, str) or not raw_id.strip():
            return None
        for cand in _alias_variants(raw_id):
            if cand in archived_children:
                return cand
            mapped = archived_alias_to_cid.get(cand)
            if mapped and mapped in archived_children:
                return mapped
        return None

    def resolve_any_child(raw_id: str | None) -> tuple[ChildState | None, str | None, bool]:
        live_cid = resolve_cid(raw_id)
        if live_cid is not None:
            return children[live_cid], live_cid, False
        arch_key = resolve_archived_key(raw_id)
        if arch_key is not None:
            return archived_children[arch_key], arch_key, True
        return None, None, False

    def archive_closed_child(existing_key: str) -> str:
        old = children.pop(existing_key)
        arch_key = f'{existing_key}@{old.spawn_index}'
        while arch_key in archived_children:
            arch_key = f'{arch_key}_'
        archived_children[arch_key] = old
        migrated = [existing_key]
        for k, v in list(alias_to_cid.items()):
            if v == existing_key:
                alias_to_cid.pop(k, None)
                migrated.append(k)
        for k in migrated:
            for variant in _alias_variants(k):
                archived_alias_to_cid[variant] = arch_key
        return arch_key

    def reopen_child(
        child: ChildState,
        resolved_key: str | None,
        is_archived: bool,
        raw_tid: str | None,
    ) -> str:
        child.closed = False
        if not is_archived:
            return child.child_id
        old_cid = child.child_id
        if resolved_key:
            archived_children.pop(resolved_key, None)
        cand_tid = raw_tid.strip() if isinstance(raw_tid, str) and raw_tid.strip() else ''
        if cand_tid and cand_tid not in children:
            restore_id = cand_tid
        elif old_cid not in children:
            restore_id = old_cid
        else:
            restore_id = resolved_key or f'{old_cid}#{child.spawn_index}'
        child.child_id = restore_id
        children[restore_id] = child
        for k, v in list(archived_alias_to_cid.items()):
            if v == resolved_key:
                archived_alias_to_cid.pop(k, None)
                if k not in alias_to_cid and k not in children:
                    alias_to_cid[k] = restore_id
        bind_aliases(restore_id)
        if restore_id != old_cid and child.mission_id and child.mission_id in missions:
            m = missions[child.mission_id]
            if restore_id not in m.child_ids:
                m.child_ids.append(restore_id)
        return restore_id

    def rekey_child(old_id: str, new_id: str) -> str:
        if not new_id or new_id == old_id or old_id not in children:
            bind_aliases(old_id, new_id)
            return old_id
        if new_id in children:
            if children[new_id].closed:
                archive_closed_child(new_id)
            else:
                bind_aliases(old_id, new_id)
                return old_id
        child = children.pop(old_id)
        child.child_id = new_id
        children[new_id] = child
        for k, v in list(alias_to_cid.items()):
            if v == old_id:
                alias_to_cid[k] = new_id
        bind_aliases(new_id, old_id)
        if child.mission_id and child.mission_id in missions:
            m = missions[child.mission_id]
            m.child_ids = [new_id if cid == old_id else cid for cid in m.child_ids]
        for v in report.violations:
            if v.child_id == old_id:
                v.child_id = new_id
        return new_id

    def _is_upward_target(tid: str | None) -> bool:
        if not report.is_subagent_trace or not isinstance(tid, str) or not tid.strip():
            return False
        clean = tid.strip()
        if clean in {'/root', 'root', 'parent'} or clean in parent_agent_ids:
            return True
        if clean.startswith('/') and session_agent_path.startswith(clean.rstrip('/') + '/'):
            return True
        return False

    def _requires_explicit_close(child: ChildState) -> bool:
        return (not child.closed) and (child.tool in PERSISTENT_SLOT_TOOLS or not child.completed)

    def recompute_peaks() -> tuple[int, int]:
        open_unclosed = sum(1 for c in children.values() if _requires_explicit_close(c))
        scheduled_active = sum(
            1
            for c in children.values()
            if not c.closed and ((report.close_tool_effective and _requires_explicit_close(c)) or not c.completed)
        )
        report.peak_open_unclosed = max(report.peak_open_unclosed, open_unclosed)
        report.peak_scheduled_active = max(report.peak_scheduled_active, scheduled_active)
        effective = open_unclosed if report.close_tool_effective else scheduled_active
        report.peak_concurrency = max(report.peak_concurrency, effective)
        return open_unclosed, scheduled_active

    def check_concurrency(call_index: int, child_id: str) -> None:
        nonlocal concurrency_violation_emitted
        open_unclosed, scheduled_active = recompute_peaks()
        effective = open_unclosed if report.close_tool_effective else scheduled_active
        if cfg.max_children is not None and effective > cfg.max_children and not concurrency_violation_emitted:
            concurrency_violation_emitted = True
            report.violations.append(
                Violation(
                    code='MAX_CONCURRENCY_EXCEEDED',
                    message=(
                        f'Concurrent active children reached {effective}, '
                        f'exceeding ceiling {cfg.max_children}.'
                    ),
                    call_index=call_index,
                    child_id=child_id,
                )
            )

    def ensure_mission(mission_id: str | None, child_id: str) -> MissionState | None:
        if not mission_id:
            return None
        if mission_id not in missions:
            missions[mission_id] = MissionState(mission_id=mission_id, child_ids=[child_id])
        elif child_id not in missions[mission_id].child_ids:
            missions[mission_id].child_ids.append(child_id)
        return missions[mission_id]

    def bump_mission_recovery(mission_id: str | None, call_index: int, child_id: str, reason: str) -> None:
        if not mission_id or mission_id not in missions:
            return
        m = missions[mission_id]
        m.recoveries += 1
        if m.recoveries > cfg.max_recoveries:
            report.violations.append(
                Violation(
                    code='EXCESS_MISSION_RECOVERY',
                    message=(
                        f'Logical mission {mission_id!r} used {m.recoveries} recoveries '
                        f'across follow-ups/replacements ({reason}; allowance is {cfg.max_recoveries}).'
                    ),
                    call_index=call_index,
                    child_id=child_id,
                )
            )

    def begin_attempt(call: NormalizedCall) -> tuple[MissionState | None, bool]:
        mid = _extract_mission_id(call.args)
        tag = ATTEMPT_NAME_RE.fullmatch(str(call.args.get('task_name', ''))) if call.base_name == 'spawn_agent' else None
        if tag:
            if mid and mid != tag[1]:
                report.violations.append(Violation('MISSION_ID_CONFLICT', 'Task name and mission ID disagree.', call.index))
            mid = tag[1]
        if not mid:
            report.unverified.append(Violation(
                'MISSING_MISSION_ID', 'Cannot link attempt to a mission or verify its retry budget.', call.index,
            ))
            return None, False

        report.identified_attempts += 1
        mission = missions.setdefault(mid, MissionState(mid))
        mission.attempts += 1
        if tag and int(tag[2]) != mission.attempts:
            report.unverified.append(Violation(
                'ATTEMPT_SEQUENCE', 'Missing, duplicate or out-of-order attempt number.', call.index,
            ))
        if mission.blocked:
            report.violations.append(Violation(
                'SPAWN_LOOP_AFTER_ERROR', 'Retried a mission after a non-retryable failure.', call.index,
            ))
        origin = mission.retry_origin
        if origin:
            mission.retry_origin = None
            mission.infra_retries += 1
            report.infra_retries += 1
        # Dispatch failures during correction must not erase the corrective attempt.
        return mission, origin == 'execution'

    def observe_failure(mission: MissionState | None, detail: str, index: int, *,
                        zero_effects: bool, origin: str = 'execution') -> None:
        nonlocal hard_quota_exhausted
        if QUOTA_EXHAUSTED_RE.search(detail):
            hard_quota_exhausted = True
        elif mission and (DENIED_RE.search(detail) or UNAVAILABLE_ROLE_ERROR_RE.search(detail)):
            mission.blocked = True
        elif mission and TRANSIENT_INFRA_ERROR_RE.search(detail):
            if mission.infra_retries:
                mission.blocked = True
            elif zero_effects:
                mission.retry_origin = origin
            else:
                report.unverified.append(Violation(
                    'UNVERIFIED_EFFECTS', 'No proof of zero writes, partial results and external effects. '
                    'Any replacement counts against the recovery budget.', index,
                ))

    def mark_child_terminal(child: ChildState, detail: str = '', *, zero_effects: bool = False) -> None:
        if child.completed or child.closed:
            return
        child.completed = True
        if detail:
            mission = missions.get(child.mission_id) if child.mission_id else None
            if not mission or (mission.child_ids and mission.child_ids[-1] == child.child_id):
                observe_failure(mission, detail, child.spawn_index, zero_effects=zero_effects)

    def handle_cross_mission_reuse(
        call: NormalizedCall,
        child: ChildState,
        new_mission_id: str,
        starts_turn: bool,
    ) -> None:
        prev_mission = child.mission_id
        report.violations.append(
            Violation(
                code='CROSS_MISSION_CHILD_REUSE',
                message=(
                    f'Reused child {child.child_id!r} from mission {prev_mission!r} '
                    f'for different mission {new_mission_id!r}; retire completed children and dispatch a fresh mission if warranted.'
                ),
                call_index=call.index,
                child_id=child.child_id,
            )
        )
        existed = new_mission_id in missions
        ensure_mission(new_mission_id, child.child_id)
        if existed:
            bump_mission_recovery(new_mission_id, call.index, child.child_id, f'via {call.base_name}')
        child.mission_id = new_mission_id
        if starts_turn:
            child.completed = False
            child.interrupted = False
            check_concurrency(call.index, child.child_id)

    def record_recovery(
        call: NormalizedCall,
        child: ChildState,
        prompt_text: str,
        new_mission_id: str | None = None,
    ) -> None:
        report.violations.append(Violation(
            code='CHILD_REACTIVATION',
            message=f'{call.base_name} reused a child. Use a fresh child for permitted retries.',
            call_index=call.index,
            child_id=child.child_id,
        ))
        if hard_quota_exhausted:
            report.violations.append(
                Violation(
                    code='SPAWN_LOOP_AFTER_ERROR',
                    message='Retried child after hard quota/billing exhaustion; fold remaining work into the root or report the blocker.',
                    call_index=call.index,
                    child_id=child.child_id,
                )
            )

        if child.mission_id is None and new_mission_id:
            child.mission_id = new_mission_id
            ensure_mission(new_mission_id, child.child_id)

        if prompt_text and _is_vague_recovery(prompt_text):
            report.violations.append(
                Violation(
                    code='VAGUE_RECOVERY_PROMPT',
                    message=f'Recovery via {call.base_name} used vague continuation prompt without unmet criterion.',
                    call_index=call.index,
                    child_id=child.child_id,
                )
            )
        child.recoveries += 1
        child.completed = False
        child.interrupted = False
        if child.recoveries > cfg.max_recoveries:
            report.violations.append(
                Violation(
                    code='EXCESS_CHILD_RECOVERY',
                    message=(
                        f'Child {child.child_id!r} received {child.recoveries} recoveries '
                        f'(allowance is {cfg.max_recoveries}).'
                    ),
                    call_index=call.index,
                    child_id=child.child_id,
                )
            )
        bump_mission_recovery(child.mission_id, call.index, child.child_id, f'via {call.base_name}')

    for kind, payload in events:
        if kind == 'compaction':
            report.compactions += 1
            continue

        if kind == 'turn_end':
            for cidx in payload:
                if cidx in pending_spawns:
                    sp_call, sp_cid = pending_spawns[cidx]
                    if (
                        sp_call.base_name in ONE_SHOT_TASK_TOOLS
                        and sp_call.base_name not in ALWAYS_ASYNC_SPAWN_TOOLS
                        and sp_call.call_id is None
                        and not sp_call.has_output
                    ):
                        bg = bool(
                            sp_call.args.get('run_in_background') is True
                            or sp_call.args.get('Async') is True
                            or sp_call.args.get('background') is True
                        )
                        if not bg:
                            pending_spawns.pop(cidx, None)
                            if sp_cid in children:
                                mark_child_terminal(children[sp_cid])
            continue

        if kind == 'unlinked_bg_complete':
            remaining = int(payload or 1)
            for cid in list(children.keys()):
                if remaining <= 0:
                    break
                c = children[cid]
                if cid in unlinked_child_ids and not c.closed and not c.completed:
                    mark_child_terminal(c)
                    for p_idx, (_, p_cid) in list(pending_spawns.items()):
                        if p_cid == cid:
                            pending_spawns.pop(p_idx, None)
                    remaining -= 1
            awaiting_capacity_reconcile = False
            consecutive_failed_spawns = 0
            poll_streak = 0
            poll_violation_emitted = False
            continue

        if kind == 'subagent_activity':
            act_kind = str(payload.get('kind') or '').lower()
            apath = payload.get('agent_path')
            atid = payload.get('agent_thread_id')
            act_id = payload.get('id')
            act_err = str(payload.get('error') or '')
            if act_kind in {'started', 'interacted'}:
                spawn_idx = call_id_to_spawn_index.get(act_id) if isinstance(act_id, str) else None
                if act_kind == 'started' and spawn_idx is not None and spawn_idx in pending_spawns:
                    _, prev_id = pending_spawns[spawn_idx]
                    if isinstance(apath, str) and apath.strip():
                        prev_id = rekey_child(prev_id, apath.strip())
                        pending_spawns[spawn_idx] = (pending_spawns[spawn_idx][0], prev_id)
                    bind_aliases(prev_id, apath, atid)
                else:
                    resolved = resolve_cid(apath) or resolve_cid(atid)
                    if resolved:
                        bind_aliases(resolved, apath, atid)
            elif act_kind in TERMINAL_STATES:
                resolved = resolve_cid(apath) or resolve_cid(atid)
                if resolved and resolved in children:
                    err_detail = f'{act_kind} {act_err}'.strip() if act_kind in ERROR_STATES else ''
                    mark_child_terminal(children[resolved], err_detail, zero_effects=payload.get('zero_effects', False))
                    awaiting_capacity_reconcile = False
                    consecutive_failed_spawns = 0
                    poll_streak = 0
                    poll_violation_emitted = False
            continue

        if kind == 'call':
            call: NormalizedCall = payload
            bname = call.base_name
            args = call.args
            resolved_caller = resolve_cid(call.caller_id)
            is_child_actor = (resolved_caller is not None) or (call.caller_depth > session_depth)

            # Handle Antigravity manage_subagents (subagent list / kill / kill_all).
            if bname in MANAGE_SUBAGENTS_TOOLS:
                if is_child_actor:
                    continue
                action = str(args.get('Action') or args.get('action') or '').strip().lower()
                if action in {'kill', 'kill_all'}:
                    bname = 'close_agent'
                elif action in {'list', 'status'}:
                    bname = 'list_agents'
                else:
                    continue

            # Disambiguate Antigravity manage_task calls: manage_task manages background shell commands
            # and schedules, only mapping to an agent operation when TaskId explicitly matches a known child.
            if bname in MANAGE_TASK_TOOLS:
                action = str(args.get('Action') or args.get('action') or '').strip().lower()
                tid = _target_id(args)
                matched_child, _, _ = resolve_any_child(tid)
                if action in {'kill', 'stop', 'cancel', 'close'} and matched_child is not None:
                    if cfg.close_tool_mode == 'auto' and not is_child_actor:
                        report.close_tool_effective = True
                    bname = 'close_agent'
                elif action == 'send_input' and matched_child is not None:
                    bname = 'send_input'
                elif action in {'list', 'status'} and matched_child is not None:
                    bname = 'list_agents'
                else:
                    bname = '_non_agent_manage_task'

            if bname not in ALL_AGENT_TOOLS:
                if not is_child_actor:
                    poll_streak = 0
                    poll_violation_emitted = False
                    consecutive_failed_spawns = 0
                    if not report.is_subagent_trace:
                        report.root_substantive_calls += 1
                        _, scheduled_active = recompute_peaks()
                        if scheduled_active > 0 or any(not c.completed and not c.closed for c in children.values()):
                            report.root_worked_during_parallel = True
                continue

            if bname in SPAWN_TOOLS:
                if call.caller_depth > 0 or (resolved_caller is not None):
                    report.violations.append(
                        Violation(
                            code='CHILD_SPAWNED_SUBAGENT',
                            message=f'Nested subagent spawn via {bname} is prohibited (max depth is 1).',
                            call_index=call.index,
                            child_id=resolved_caller or call.caller_id,
                        )
                    )
                if bname in ONE_SHOT_TASK_TOOLS:
                    codex_only = [k for k in ('fork_turns', 'fork_context', 'reasoning_effort', 'task_name') if k in args]
                    if codex_only:
                        report.violations.append(
                            Violation(
                                code='HOST_INVALID_PARAM',
                                message=f'{bname} must not pass Codex-only parameter(s): {", ".join(codex_only)}.',
                                call_index=call.index,
                            )
                        )
                    if bname == 'invoke_subagent':
                        bad_async = [k for k in ('Async', 'async') if k in args]
                        if bad_async:
                            report.violations.append(
                                Violation(
                                    code='HOST_INVALID_PARAM',
                                    message='invoke_subagent always spawns asynchronously in the background and has no Async parameter.',
                                    call_index=call.index,
                                )
                            )
                        for ws_key in ('Workspace', 'workspace'):
                            if ws_key in args and args[ws_key] is not None:
                                ws_val = args[ws_key]
                                if not isinstance(ws_val, str) or ws_val.strip() not in {'inherit', 'share', 'branch'}:
                                    report.violations.append(
                                        Violation(
                                            code='HOST_INVALID_PARAM',
                                            message=f'invoke_subagent {ws_key} must be "inherit", "share", or "branch", got {ws_val!r}.',
                                            call_index=call.index,
                                        )
                                    )
                if is_child_actor:
                    continue

                poll_streak = 0
                poll_violation_emitted = False

                if hard_quota_exhausted or awaiting_capacity_reconcile or consecutive_failed_spawns >= 2:
                    reason = (
                        'Attempted another spawn after hard quota/billing exhaustion; fold work into the root or report the blocker.'
                        if hard_quota_exhausted
                        else 'Attempted another spawn after spawn/capacity error(s) without reconciling or freeing capacity.'
                    )
                    report.violations.append(
                        Violation(
                            code='SPAWN_LOOP_AFTER_ERROR',
                            message=reason,
                            call_index=call.index,
                        )
                    )

                if bname in ONE_SHOT_TASK_TOOLS:
                    resume_target = args.get('resume')
                    if isinstance(resume_target, str) and resume_target.strip():
                        rtarget = resume_target.strip()
                        if rtarget == 'self':
                            report.full_history_forks += 1
                            report.violations.append(
                                Violation(
                                    code='FULL_HISTORY_FORK',
                                    message=f'{bname} resume="self" forks full parent history; pass minimal explicit facts.',
                                    call_index=call.index,
                                )
                            )
                        else:
                            msg = _extract_message_text(args)
                            new_mission_id = _extract_mission_id(args)
                            is_courtesy = bool(msg and _is_courtesy_or_standby(msg))
                            child, _, is_archived = resolve_any_child(rtarget)
                            if child is None:
                                desc_key = str(args.get('description') or '').strip()
                                matched_unlinked = unlinked_desc_to_cid.get(desc_key) if desc_key else None
                                if not (matched_unlinked and matched_unlinked in children and matched_unlinked in unlinked_child_ids):
                                    matched_unlinked = next(
                                        (
                                            cid for cid in children
                                            if cid in unlinked_child_ids and cid.startswith('spawn#') and not children[cid].completed
                                        ),
                                        None,
                                    ) or next(
                                        (cid for cid in children if cid in unlinked_child_ids and cid.startswith('spawn#')),
                                        None,
                                    )
                                if matched_unlinked and matched_unlinked in children:
                                    for dk, dv in list(unlinked_desc_to_cid.items()):
                                        if dv == matched_unlinked:
                                            unlinked_desc_to_cid.pop(dk, None)
                                    new_cid = rekey_child(matched_unlinked, rtarget)
                                    unlinked_child_ids.discard(matched_unlinked)
                                    unlinked_child_ids.add(new_cid)
                                    child = children.get(new_cid)
                            effective_id = rtarget if is_archived else (child.child_id if child else rtarget)
                            if child is None:
                                child = ChildState(
                                    child_id=rtarget,
                                    role=str(args.get('subagent_type') or args.get('Name') or 'unknown'),
                                    spawn_index=call.index,
                                    tool=bname,
                                )
                                children[rtarget] = child
                                bind_aliases(rtarget)
                                if call.call_id is None and not call.has_output:
                                    unlinked_child_ids.add(rtarget)
                            if is_courtesy:
                                report.violations.append(
                                    Violation(
                                        code='COURTESY_OR_STANDBY_MESSAGE',
                                        message=f'Sent non-substantive courtesy/standby/poll message via {bname}.',
                                        call_index=call.index,
                                        child_id=effective_id,
                                    )
                                )
                            if child.closed:
                                if not is_courtesy and child.mission_id and new_mission_id and new_mission_id != child.mission_id:
                                    report.violations.append(
                                        Violation(
                                            code='CROSS_MISSION_CHILD_REUSE',
                                            message=(
                                                f'Reused closed child {effective_id!r} from mission {child.mission_id!r} '
                                                f'for different mission {new_mission_id!r}.'
                                            ),
                                            call_index=call.index,
                                            child_id=effective_id,
                                        )
                                    )
                                report.post_close_wakeups += 1
                                report.violations.append(
                                    Violation(
                                        code='POST_CLOSE_WAKEUP',
                                        message=f'Reactivated closed child {effective_id!r}.',
                                        call_index=call.index,
                                        child_id=effective_id,
                                    )
                                )
                            elif not is_courtesy:
                                if child.mission_id and new_mission_id and new_mission_id != child.mission_id:
                                    handle_cross_mission_reuse(call, child, new_mission_id, starts_turn=True)
                                else:
                                    record_recovery(call, child, msg, new_mission_id=new_mission_id)
                                    check_concurrency(call.index, child.child_id)
                                pending_spawns[call.index] = (call, child.child_id)
                            continue

                if bname == 'spawn_agent':
                    fork_turns = args.get('fork_turns')
                    fork_context = args.get('fork_context')
                    has_collab_markers = call.raw_name.startswith('collaboration.') or 'task_name' in args

                    if has_collab_markers and 'fork_context' in args:
                        report.violations.append(
                            Violation(
                                code='HOST_INVALID_PARAM',
                                message='fork_context is not supported in Codex collaboration v2; use fork_turns="none".',
                                call_index=call.index,
                            )
                        )
                    if fork_turns is not None and (
                        not isinstance(fork_turns, str) or fork_turns.strip().lower() not in {'none', 'all'}
                    ):
                        report.violations.append(
                            Violation(
                                code='HOST_INVALID_PARAM',
                                message=f'Codex fork_turns must be "none" or "all", got {fork_turns!r}.',
                                call_index=call.index,
                            )
                        )

                    is_collab_v2 = has_collab_markers and 'fork_context' not in args
                    explicit_full_fork = (
                        (isinstance(fork_turns, str) and fork_turns.strip().lower() == 'all')
                        or fork_context is True
                    )
                    implicit_v2_full_fork = is_collab_v2 and fork_turns is None
                    if explicit_full_fork or implicit_v2_full_fork:
                        report.full_history_forks += 1
                        detail = (
                            'collaboration.spawn_agent omitted fork_turns (defaults to "all"); pass fork_turns="none" explicitly.'
                            if implicit_v2_full_fork
                            else 'spawn_agent used full-history fork (fork_turns="all" or fork_context=true).'
                        )
                        report.violations.append(
                            Violation(
                                code='FULL_HISTORY_FORK',
                                message=detail,
                                call_index=call.index,
                            )
                        )

                mission, replace_clean_child = begin_attempt(call)
                mission_id = mission.mission_id if mission else None
                if call.has_output and _is_tool_error(call.output, allow_child_id=True):
                    failed_spawn_calls[call.index] = mission
                    continue

                awaiting_capacity_reconcile = False
                consecutive_failed_spawns = 0
                raw_task_name = str(
                    args.get('task_name')
                    or args.get('name')
                    or args.get('Name')
                    or args.get('SubagentName')
                    or args.get('AgentName')
                    or ''
                ).strip()
                public_call_id = (
                    call.call_id
                    if call.call_id and not call.call_id.startswith('__agy_')
                    else None
                )
                provisional_id = (
                    _extract_child_id_from_output(call.output)
                    if call.has_output
                    else None
                ) or (
                    raw_task_name
                    or (public_call_id or f'spawn#{call.index}')
                )
                existing_key = resolve_cid(provisional_id)
                if existing_key and existing_key in children:
                    if children[existing_key].closed:
                        archive_closed_child(existing_key)
                    else:
                        provisional_id = f'{provisional_id}#{call.index}'

                role = str(
                    args.get('agent_type')
                    or args.get('subagent_type')
                    or args.get('TypeName')
                    or args.get('Role')
                    or args.get('Name')
                    or args.get('SubagentName')
                    or 'default'
                )
                child = ChildState(
                    child_id=provisional_id,
                    role=role,
                    spawn_index=call.index,
                    tool=bname,
                    mission_id=mission_id,
                )
                children[provisional_id] = child
                if (
                    bname in ONE_SHOT_TASK_TOOLS
                    and bname not in ALWAYS_ASYNC_SPAWN_TOOLS
                    and call.call_id is None
                    and not call.has_output
                ):
                    unlinked_child_ids.add(provisional_id)
                    desc_key = str(args.get('description') or '').strip()
                    if desc_key and desc_key not in unlinked_desc_to_cid:
                        unlinked_desc_to_cid[desc_key] = provisional_id
                extra_aliases = _extract_child_aliases_from_output(call.output) if call.has_output else []
                bind_aliases(provisional_id, raw_task_name or None, *extra_aliases)
                pending_spawns[call.index] = (call, provisional_id)
                if call.call_id:
                    call_id_to_spawn_index[call.call_id] = call.index

                if mission:
                    if any(c.mission_id == mission_id and c is not child and not c.closed and not c.completed
                           for c in children.values()):
                        report.violations.append(Violation(
                            'OVERLAPPING_ATTEMPTS', 'Previous attempt is still active or its stop is unconfirmed.',
                            call.index, provisional_id,
                        ))
                    if mission.child_ids and not replace_clean_child:
                        bump_mission_recovery(mission_id, call.index, provisional_id, 'via fresh-context replacement')
                    mission.child_ids.append(provisional_id)

                report.total_spawns += 1
                check_concurrency(call.index, provisional_id)
                continue

            if is_child_actor:
                continue

            if bname in MESSAGE_TOOLS:
                tid = _target_id(args)
                msg = _extract_message_text(args)

                # Upward child-to-parent reporting inside a subagent trace resets poll streak and skips root lifecycle checks.
                if _is_upward_target(tid):
                    poll_streak = 0
                    poll_violation_emitted = False
                    continue

                poll_streak = 0
                poll_violation_emitted = False
                child, _, is_archived = resolve_any_child(tid)
                effective_tid = (tid.strip() if is_archived and isinstance(tid, str) else None) or (
                    child.child_id if child else tid
                )
                is_courtesy = bool(msg and _is_courtesy_or_standby(msg))
                if is_courtesy:
                    report.violations.append(
                        Violation(
                            code='COURTESY_OR_STANDBY_MESSAGE',
                            message=f'Sent non-substantive courtesy/standby/poll message via {bname}.',
                            call_index=call.index,
                            child_id=effective_tid,
                        )
                    )
                if child is not None:
                    child.messages += 1
                    new_mission_id = _extract_mission_id(args)
                    if child.closed:
                        if not is_courtesy and child.mission_id and new_mission_id and new_mission_id != child.mission_id:
                            report.violations.append(
                                Violation(
                                    code='CROSS_MISSION_CHILD_REUSE',
                                    message=(
                                        f'Reused closed child {effective_tid!r} from mission {child.mission_id!r} '
                                        f'for different mission {new_mission_id!r}.'
                                    ),
                                    call_index=call.index,
                                    child_id=effective_tid,
                                )
                            )
                        report.post_close_wakeups += 1
                        report.violations.append(
                            Violation(
                                code='POST_CLOSE_WAKEUP',
                                message=f'Sent {bname} to already closed child {effective_tid!r}.',
                                call_index=call.index,
                                child_id=effective_tid,
                            )
                        )
                    elif not is_courtesy:
                        is_antigravity_msg = (
                            ('Recipient' in args or 'Message' in args)
                            and not call.raw_name.startswith('collaboration.')
                        )
                        starts_turn = bname in {'send_input', 'SendMessage'} or is_antigravity_msg
                        if child.mission_id and new_mission_id and new_mission_id != child.mission_id:
                            was_completed = child.completed
                            handle_cross_mission_reuse(call, child, new_mission_id, starts_turn=starts_turn)
                            if was_completed and not starts_turn:
                                report.violations.append(
                                    Violation(
                                        code='POST_COMPLETION_MESSAGE',
                                        message=(
                                            f'Sent send_message to completed/idle child {child.child_id!r}; '
                                            f'send_message does not trigger a turn in collaboration v2 and violates retirement.'
                                        ),
                                        call_index=call.index,
                                        child_id=child.child_id,
                                    )
                                )
                        elif child.completed and starts_turn:
                            record_recovery(call, child, msg, new_mission_id=new_mission_id)
                            check_concurrency(call.index, child.child_id)
                        elif child.completed and not starts_turn:
                            report.violations.append(
                                Violation(
                                    code='POST_COMPLETION_MESSAGE',
                                    message=(
                                        f'Sent send_message to completed/idle child {child.child_id!r}; '
                                        f'send_message does not trigger a turn in collaboration v2 and violates retirement.'
                                    ),
                                    call_index=call.index,
                                    child_id=child.child_id,
                                )
                            )
                        elif not child.completed and child.mission_id is None and new_mission_id:
                            child.mission_id = new_mission_id
                            ensure_mission(new_mission_id, child.child_id)
                continue

            if bname in RECOVERY_TOOLS:
                poll_streak = 0
                poll_violation_emitted = False
                tid = _target_id(args)
                msg = _extract_message_text(args)
                new_mission_id = _extract_mission_id(args)
                is_courtesy = bool(msg and _is_courtesy_or_standby(msg))
                if bname == 'resume_agent':
                    unexpected_msg_keys = [
                        k for k in ('message', 'prompt', 'task', 'input', 'items') if args.get(k) not in (None, '')
                    ]
                    if unexpected_msg_keys:
                        child_ref, _, is_arch_ref = resolve_any_child(tid)
                        err_cid = (tid.strip() if is_arch_ref and isinstance(tid, str) else None) or (
                            child_ref.child_id if child_ref else tid
                        )
                        report.violations.append(
                            Violation(
                                code='HOST_INVALID_PARAM',
                                message=(
                                    f'Codex resume_agent accepts only id to reopen a closed child '
                                    f'(unexpected {", ".join(unexpected_msg_keys)}); use send_input while open.'
                                ),
                                call_index=call.index,
                                child_id=err_cid,
                            )
                        )
                if tid:
                    child, resolved_key, is_archived = resolve_any_child(tid)
                    clean_tid = tid.strip()
                    effective_tid = clean_tid if is_archived else (child.child_id if child else clean_tid)
                    if child is None:
                        child = ChildState(
                            child_id=clean_tid,
                            role='unknown',
                            spawn_index=call.index,
                            tool=bname,
                        )
                        children[clean_tid] = child
                        bind_aliases(clean_tid, tid)
                    if is_courtesy:
                        report.violations.append(
                            Violation(
                                code='COURTESY_OR_STANDBY_MESSAGE',
                                message=f'Sent non-substantive courtesy/standby/poll message via {bname}.',
                                call_index=call.index,
                                child_id=effective_tid,
                            )
                        )
                    if child.closed:
                        if not is_courtesy and child.mission_id and new_mission_id and new_mission_id != child.mission_id:
                            report.violations.append(
                                Violation(
                                    code='CROSS_MISSION_CHILD_REUSE',
                                    message=(
                                        f'Reused closed child {effective_tid!r} from mission {child.mission_id!r} '
                                        f'for different mission {new_mission_id!r}.'
                                    ),
                                    call_index=call.index,
                                    child_id=effective_tid,
                                )
                            )
                        report.post_close_wakeups += 1
                        report.violations.append(
                            Violation(
                                code='POST_CLOSE_WAKEUP',
                                message=f'Called {bname} on already closed child {effective_tid!r}.',
                                call_index=call.index,
                                child_id=effective_tid,
                            )
                        )
                        if bname == 'resume_agent' and not (
                            call.has_output and _is_tool_error(call.output, allow_child_id=False)
                        ):
                            reopen_child(child, resolved_key, is_archived, clean_tid)
                    elif not is_courtesy:
                        if child.mission_id and new_mission_id and new_mission_id != child.mission_id:
                            handle_cross_mission_reuse(call, child, new_mission_id, starts_turn=True)
                        else:
                            record_recovery(call, child, msg, new_mission_id=new_mission_id)
                            check_concurrency(call.index, child.child_id)
                continue

            if bname in INTERRUPT_TOOLS:
                poll_streak = 0
                poll_violation_emitted = False
                resolved_tid = resolve_cid(_target_id(args))
                if resolved_tid and resolved_tid in children:
                    children[resolved_tid].interrupted = True
                continue

            if bname in CLOSE_TOOLS:
                poll_streak = 0
                poll_violation_emitted = False
                if cfg.close_tool_mode == 'auto':
                    report.close_tool_effective = True
                if (call.base_name in MANAGE_SUBAGENTS_TOOLS
                        and str(args.get('Action') or args.get('action') or '').strip().lower() == 'kill_all'):
                    keys = list(children)
                else:
                    keys = [resolve_cid(raw) for raw in _target_ids(args)]
                pending_closes[call.index] = [
                    (children[key], {key} | {a for a, cid in alias_to_cid.items() if cid == key})
                    for key in keys if key and not children[key].closed
                ]
                continue

            if bname in WAIT_TOOLS:
                if bname == 'list_agents':
                    if not (call.has_output and _is_tool_error(call.output, allow_child_id=False)):
                        awaiting_capacity_reconcile = False
                        consecutive_failed_spawns = 0
                    poll_streak += 1
                    report.max_poll_streak = max(report.max_poll_streak, poll_streak)
                    if poll_streak > cfg.max_poll_streak and not poll_violation_emitted:
                        poll_violation_emitted = True
                        report.violations.append(
                            Violation(
                                code='POLLING_LOOP',
                                message=(
                                    f'Observed {poll_streak} consecutive status polls '
                                    f'without intervening root work or completion (limit {cfg.max_poll_streak}).'
                                ),
                                call_index=call.index,
                            )
                        )
                continue

        elif kind == 'output':
            _, out_payload, linked_call = payload
            if linked_call is None:
                continue
            if resolve_cid(linked_call.caller_id) is not None or linked_call.caller_depth > session_depth:
                continue
            bname = linked_call.base_name
            if linked_call.index in pending_closes:
                args = linked_call.args
                close_all = str(args.get('Action') or args.get('action') or '').strip().lower() == 'kill_all'
                for child, aliases in pending_closes.pop(linked_call.index):
                    if child.closed or not _close_confirmed(out_payload, aliases, all_children=close_all):
                        continue
                    child.closed = True
                    report.verified_slot_releases += 1
                    awaiting_capacity_reconcile = False
                    consecutive_failed_spawns = 0
                    pending_spawns.pop(child.spawn_index, None)
                continue
            is_manage_subagents_list = False
            if bname in MANAGE_SUBAGENTS_TOOLS:
                action = str(linked_call.args.get('Action') or linked_call.args.get('action') or '').strip().lower()
                if action in {'list', 'status'}:
                    bname = 'list_agents'
                    is_manage_subagents_list = action == 'list'
                else:
                    continue
            elif bname in MANAGE_TASK_TOOLS:
                action = str(linked_call.args.get('Action') or linked_call.args.get('action') or '').strip().lower()
                matched_child, _, _ = resolve_any_child(_target_id(linked_call.args))
                if action in {'list', 'status'} and matched_child is not None:
                    bname = 'list_agents'
                else:
                    continue

            if bname in SPAWN_TOOLS and linked_call.index in failed_spawn_calls:
                mission = failed_spawn_calls.pop(linked_call.index)
                report.failed_spawns += 1
                err_str = _error_text(out_payload)
                if UNAVAILABLE_ROLE_ERROR_RE.search(err_str):
                    bad_role = (
                        linked_call.args.get('agent_type')
                        or linked_call.args.get('subagent_type')
                        or linked_call.args.get('TypeName')
                        or linked_call.args.get('Role')
                        or linked_call.args.get('Name')
                    )
                    if not bad_role:
                        err_role_match = re.search(
                            r'subagent\s+["\']([^"\']+)["\']\s+not\s+found',
                            err_str,
                            re.IGNORECASE,
                        )
                        bad_role = err_role_match.group(1) if err_role_match else 'unknown'
                    report.violations.append(
                        Violation(
                            code='UNAVAILABLE_AGENT_TYPE',
                            message=(
                                f'Spawn failed because requested agent_type {bad_role!r} '
                                f'was unavailable in the active runtime.'
                            ),
                            call_index=linked_call.index,
                        )
                    )
                observe_failure(mission, err_str, linked_call.index,
                                zero_effects=_dispatch_rejected(out_payload), origin='dispatch')
                if CAPACITY_ERROR_RE.search(err_str) and not TRANSIENT_INFRA_ERROR_RE.search(err_str):
                    awaiting_capacity_reconcile = True
                elif not mission or not (mission.blocked or mission.retry_origin):
                    consecutive_failed_spawns += 1
                continue

            if bname in SPAWN_TOOLS and linked_call.index in pending_spawns:
                _, prev_id = pending_spawns.pop(linked_call.index)
                real_id = _extract_child_id_from_output(out_payload)
                extra_aliases = _extract_child_aliases_from_output(out_payload)
                if real_id:
                    prev_id = rekey_child(prev_id, real_id)
                bind_aliases(prev_id, *extra_aliases)

                if bname in ONE_SHOT_TASK_TOOLS and prev_id in children:
                    bg = bool(
                        bname in ALWAYS_ASYNC_SPAWN_TOOLS
                        or linked_call.args.get('run_in_background') is True
                        or linked_call.args.get('Async') is True
                        or linked_call.args.get('background') is True
                        or (isinstance(out_payload, str) and ANTIGRAVITY_BG_RUNNING_RE.search(out_payload))
                    )
                    status_kind, err_detail = _classify_state_and_detail(out_payload)
                    if status_kind == 'terminal' or (not bg and status_kind != 'non_terminal'):
                        mark_child_terminal(children[prev_id], err_detail, zero_effects=_zero_effects_verified(out_payload))
                continue

            if bname in WAIT_TOOLS:
                if _is_tool_error(out_payload, allow_child_id=False):
                    continue
                known_keys = set(children) | set(alias_to_cid)
                updates, timed_out, explicit_completed_wait = _extract_status_updates(out_payload, known_keys)
                if is_manage_subagents_list:
                    agy_active_ids = _extract_agy_active_subagent_ids(out_payload)
                    if agy_active_ids is not None:
                        listed_cids = {resolve_cid(rk) for rk in agy_active_ids} | agy_active_ids
                        for live_cid, live_child in children.items():
                            if (
                                live_child.tool in {'invoke_subagent', 'start_subagent'}
                                and not live_child.closed
                                and not live_child.completed
                                and live_cid not in listed_cids
                            ):
                                updates[live_cid] = ('terminal', '', False)
                any_terminal = False
                for raw_key, (state_kind, err_detail, clean) in updates.items():
                    resolved = resolve_cid(raw_key)
                    if resolved and resolved in children and state_kind == 'terminal':
                        mark_child_terminal(children[resolved], err_detail, zero_effects=clean)
                        any_terminal = True
                all_non_terminal = bool(updates) and all(kind == 'non_terminal' for kind, _, _ in updates.values())
                non_blocking_poll = (
                    bname == 'TaskOutput' and linked_call.args.get('block') is False and not any_terminal
                )
                if any_terminal:
                    awaiting_capacity_reconcile = False
                    consecutive_failed_spawns = 0
                    poll_streak = 0
                    poll_violation_emitted = False
                elif bname != 'list_agents' and not non_blocking_poll and _long_or_unspecified_wait(linked_call.args):
                    poll_streak = 0
                    poll_violation_emitted = False
                elif bname != 'list_agents' and (timed_out or all_non_terminal or non_blocking_poll):
                    poll_streak += 1
                    report.max_poll_streak = max(report.max_poll_streak, poll_streak)
                    if poll_streak > cfg.max_poll_streak and not poll_violation_emitted:
                        poll_violation_emitted = True
                        report.violations.append(
                            Violation(
                                code='POLLING_LOOP',
                                message=(
                                    f'Observed {poll_streak} consecutive timed-out waits/polls '
                                    f'without intervening root work or completion (limit {cfg.max_poll_streak}).'
                                ),
                                call_index=linked_call.index,
                            )
                        )
                elif bname != 'list_agents' and explicit_completed_wait:
                    poll_streak = 0
                    poll_violation_emitted = False

    all_children = {**archived_children, **children}
    report.recoveries_by_child = {cid: c.recoveries for cid, c in all_children.items()}
    report.recoveries_by_mission = {mid: m.recoveries for mid, m in missions.items()}
    report.infra_retries_by_mission = {mid: m.infra_retries for mid, m in missions.items()}
    report.unclosed_at_exit = [cid for cid, c in children.items() if _requires_explicit_close(c)]
    report.active_at_exit = [
        cid for cid, c in children.items() if not c.closed and not c.completed
    ]
    if report.close_tool_effective and report.unclosed_at_exit:
        report.violations.append(
            Violation(
                code='UNCLOSED_CHILDREN_AT_EXIT',
                message=(
                    'Close tool was available, but child thread(s) remained unclosed at exit: '
                    + ', '.join(report.unclosed_at_exit)
                ),
            )
        )
    return report


def audit_file(path: Path | str, config: AuditConfig | None = None) -> AuditReport:
    if str(path) == '-':
        return audit_records(load_records(sys.stdin.read(), '<stdin>'), '<stdin>', config=config)
    file_path = Path(path)
    try:
        content = file_path.read_text(encoding='utf-8')
    except OSError as exc:
        raise TraceParseError(f'{file_path}: {exc.strerror or exc}') from exc
    except UnicodeDecodeError as exc:
        raise TraceParseError(f'{file_path}: invalid UTF-8 ({exc})') from exc
    return audit_records(load_records(content, str(file_path)), str(file_path), config=config)


def format_markdown(reports: list[AuditReport]) -> str:
    lines = [
        '| Trace | Status | IDs / Attempts | Spawns | Peak Conc. | Verified Releases | Active @ Exit | Unclosed @ Exit | Max Recoveries | Infra Retries | Post-Close Wakeups | Full Forks | Compactions | Findings |',
        '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |',
    ]
    for r in reports:
        status = r.status
        max_rec = max(
            [*r.recoveries_by_child.values(), *r.recoveries_by_mission.values()],
            default=0,
        )
        codes = ', '.join(dict.fromkeys(v.code for v in r.violations + r.unverified)) or 'none'
        if r.unverified:
            max_rec = 'unknown'
        lines.append(
            f'| `{r.source}` | {status} | {r.identified_attempts}/{r.attempts} | {r.total_spawns} | {r.peak_concurrency} | '
            f'{r.verified_slot_releases} | {len(r.active_at_exit)} | {len(r.unclosed_at_exit)} | {max_rec} | '
            f'{r.infra_retries} | {r.post_close_wakeups} | {r.full_history_forks} | {r.compactions} | {codes} |'
        )
    for r in reports:
        if r.violations or r.unverified:
            lines.append('')
            lines.append(f'### Findings in `{r.source}`')
            for v in r.violations + r.unverified:
                loc = f' (call #{v.call_index})' if v.call_index is not None else ''
                target = f' [{v.child_id}]' if v.child_id else ''
                lines.append(f'- `{v.code}`{loc}{target}: {v.message}')
    return '\n'.join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('traces', nargs='+', help='JSONL or JSON trace path(s), or "-" for stdin')
    parser.add_argument('--format', choices=('markdown', 'json'), default='markdown')
    parser.add_argument('--max-children', type=int, help='Optional observed host limit for concurrent children')
    parser.add_argument('--max-recoveries', type=int, default=1)
    parser.add_argument('--max-poll-streak', type=int, default=3)
    close_group = parser.add_mutually_exclusive_group()
    close_group.add_argument('--require-close', action='store_true', help='Require close_agent on every spawned child')
    close_group.add_argument('--no-close-tool', action='store_true', help='Treat runtime as lacking a close tool')
    parser.add_argument('--strict', action='store_true', help='Exit 1 on violations or unverified mission evidence')
    args = parser.parse_args(argv)

    if (args.max_children is not None and args.max_children < 0) or args.max_recoveries < 0 or args.max_poll_streak < 0:
        print('audit_trace: numeric thresholds must be non-negative', file=sys.stderr)
        return 2

    mode = 'required' if args.require_close else ('absent' if args.no_close_tool else 'auto')
    cfg = AuditConfig(
        max_children=args.max_children,
        max_recoveries=args.max_recoveries,
        max_poll_streak=args.max_poll_streak,
        close_tool_mode=mode,
    )

    try:
        reports = [audit_file(p, config=cfg) for p in args.traces]
    except TraceParseError as exc:
        print(f'audit_trace: {exc}', file=sys.stderr)
        return 2

    if args.format == 'json':
        payload = reports[0].to_dict() if len(reports) == 1 else [r.to_dict() for r in reports]
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(format_markdown(reports))

    if args.strict and any(r.status != 'PASS' for r in reports):
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
