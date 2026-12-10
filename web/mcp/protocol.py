"""The Model Context Protocol, as much of it as a server offering only tools needs.

One JSON-RPC message in, one out, nothing kept between calls: `handle()` returns
the reply, or None for a message that expects none (a notification).
"""
import json

from web.mcp.answers import ToolError
from web.mcp.tools import TOOLS, may_use

PROTOCOL_VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26')   # newest first
SERVER_INFO = {'name': 'scoutpro', 'title': 'ScoutPro', 'version': '1.0.0'}
INSTRUCTIONS = (
    'ScoutPro holds FPRO Robotics\' scouting of FRC and FTC events: pit reports on robots and '
    'scouts\' reports of each robot in each match, with the schedule and rankings from the '
    'league\'s data source. Start with list_events. "We" and "our" mean the home team, which the '
    'tools assume when team_number is left out. For a question about a whole event, use the '
    'tools that answer for every team in one call (get_event_stats, get_pit_reports, '
    'get_event_rankings); keep get_team for a closer look at one or two teams. Our own scouting '
    '(get_event_stats) covers only the matches we watched; get_field_strength covers every '
    'team\'s whole season from official results. Before saving or '
    'interpreting a report, read get_scouting_fields for that event. Reports are collected by '
    'students at events and can\'t be re-collected: only save what the user asked you to.'
)

METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INVALID_REQUEST = -32600


def handle(message, user):
    method, params = message.get('method'), message.get('params') or {}
    if 'id' not in message or not method:        # a notification, or a reply to us
        return None
    if method == 'initialize':
        return _result(message, _initialize(params))
    if method == 'ping':
        return _result(message, {})
    if method == 'tools/list':
        return _result(message, {'tools': [t['listing'] for t in TOOLS.values() if may_use(t, user)]})
    if method == 'tools/call':
        tool = TOOLS.get(params.get('name'))
        if not tool:
            return error(message.get('id'), INVALID_PARAMS, f"Unknown tool: {params.get('name')}")
        return _result(message, _call(tool, user, params.get('arguments') or {}))
    return error(message.get('id'), METHOD_NOT_FOUND, f'Method not found: {method}')


def error(message_id, code, text):
    return {'jsonrpc': '2.0', 'id': message_id, 'error': {'code': code, 'message': text}}


def _result(message, result):
    return {'jsonrpc': '2.0', 'id': message['id'], 'result': result}


def _initialize(params):
    asked = params.get('protocolVersion')
    return {
        'protocolVersion': asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
        'capabilities': {'tools': {}},
        'serverInfo': SERVER_INFO,
        'instructions': INSTRUCTIONS,
    }


def _call(tool, user, arguments):
    """Run a tool. What the caller got wrong goes back as a result Claude can
    read and correct, not as a protocol error."""
    properties = tool['listing']['inputSchema']
    missing = [k for k in properties['required'] if arguments.get(k) is None]
    extra = sorted(set(arguments) - set(properties['properties']))
    try:
        if not may_use(tool, user):
            raise ToolError('Only a lead mentor can do this.')
        if missing or extra:
            raise ToolError(' '.join(filter(None, [
                missing and f'Missing: {", ".join(missing)}.',
                extra and f'Not an argument: {", ".join(extra)}.'])))
        text, failed = json.dumps(tool['handler'](user, **arguments), separators=(',', ':')), False
    except ToolError as e:
        text, failed = str(e), True
    return {'content': [{'type': 'text', 'text': text}], 'isError': failed}
