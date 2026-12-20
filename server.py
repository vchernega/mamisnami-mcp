"""Standard-library stdio adapter for one public read-only MCP endpoint."""
import json
import sys
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.error import HTTPError
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENDPOINT = json.loads((ROOT / 'server.json').read_text('utf-8'))['remotes'][0]['url']
EXPECTED = 'https://mamisnami.ru/mcp/'
if ENDPOINT != EXPECTED:
    raise SystemExit("Unexpected endpoint. Check server.json.")
ALLOWED = frozenset(['search_marketplace', 'find_stores', 'request_goods', 'sell_item', 'buyer_demand', 'find_offers', 'price_summary', 'compare_models', 'build_kit'])
LIMIT = 16384


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def error(request_id, code, message):
    return dict(jsonrpc='2.0', id=request_id, error=dict(code=code, message=message))


def forward(q, opener):
    if not isinstance(q, dict) or q.get('jsonrpc') != '2.0' or not isinstance(q.get('method'), str):
        return error(None, -32600, 'Invalid JSON-RPC request')
    if 'id' not in q:
        # The upstream is stateless. Do not forward client notifications or context.
        return None
    rid = q['id']
    if type(rid) not in (int, str):
        return error(None, -32600, 'Expected a string or integer id')
    method = q['method']
    if method not in ('initialize', 'server/discover', 'ping', 'tools/list', 'tools/call'):
        return error(rid, -32601, 'Unsupported method')
    p = q.get('params', {})
    if not isinstance(p, dict) or not isinstance(p.get('_meta', {}), dict):
        return error(rid, -32602, 'Expected object parameters')
    headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
    params = {}
    if method == 'initialize':
        params.update(protocolVersion=p.get('protocolVersion', '2025-11-25'),
                      clientInfo={'name': 'public-stdio-adapter', 'version': '1.0.0'}, capabilities={})
    if method == 'tools/call':
        name = p.get('name')
        if not isinstance(name, str) or name not in ALLOWED or not isinstance(p.get('arguments', {}), dict):
            return error(rid, -32602, 'Use an advertised tool with an arguments object')
        params.update(name=name, arguments=p.get('arguments', {}))
    version_key = 'io.modelcontextprotocol/protocolVersion'
    if method == 'server/discover' or p.get('_meta', {}).get(version_key) == '2026-07-28':
        headers.update({'MCP-Protocol-Version': '2026-07-28', 'Mcp-Method': method})
        params['_meta'] = {version_key: '2026-07-28', 'io.modelcontextprotocol/clientCapabilities': {}}
        if method == 'tools/call':
            headers['Mcp-Name'] = params['name']
    body = json.dumps(dict(jsonrpc='2.0', id=1, method=method, params=params),
                      ensure_ascii=False, allow_nan=False).encode()
    if len(body) > LIMIT:
        return error(rid, -32602, 'Request too large')
    try:
        response = opener.open(Request(ENDPOINT, data=body, headers=headers), timeout=20)
    except HTTPError as exc:
        if exc.code not in (400, 422):
            exc.close()
            return error(rid, -32603, f'Upstream HTTP {exc.code}')
        response = exc
    with response:
        raw = response.read(2097153)
        if len(raw) > 2097152:
            return error(rid, -32603, 'Response too large')
        data = json.loads(raw)
    if (not isinstance(data, dict) or data.get('jsonrpc') != '2.0' or data.get('id') != 1
            or ('result' in data) == ('error' in data)):
        return error(rid, -32603, 'Invalid upstream JSON-RPC response')
    if method == 'tools/list' and 'result' in data:
        data['result']['tools'] = [t for t in data['result']['tools'] if t['name'] in ALLOWED]
    data['id'] = rid
    return data


def main():
    opener = build_opener(NoRedirects())
    for line in sys.stdin.buffer:
        try:
            q = json.loads(line)
        except (ValueError, RecursionError):
            reply = error(None, -32700, 'Invalid JSON')
        else:
            try:
                reply = forward(q, opener)
            except (OSError, ValueError, LookupError, TypeError, RecursionError):
                reply = error(q.get('id') if isinstance(q, dict) else None, -32603, 'Request failed')
        if reply is not None:
            print(json.dumps(reply, separators=(',', ':')), flush=True)


if __name__ == '__main__':
    main()
