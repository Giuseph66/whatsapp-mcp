"""Adaptador para proxy HTTPS privado; executar exclusivamente em loopback."""
import ipaddress
import os
from urllib.parse import urlsplit

from starlette.responses import Response


class PrivateHTTPSProxy:
    def __init__(self, application, origin, local_port):
        parsed = urlsplit(origin)
        parsed.port  # Validate malformed ports at startup.
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or
                parsed.password or parsed.path or parsed.query or parsed.fragment or
                parsed.netloc != parsed.netloc.lower()):
            raise ValueError('MANAGER_EXTERNAL_ORIGIN deve ser uma origem HTTPS exata')
        self.application = application
        self.host = parsed.netloc.encode('ascii')
        self.origin = origin.encode('ascii')
        self.local_host = f'127.0.0.1:{local_port}'.encode('ascii')
        self.local_origin = b'http://' + self.local_host

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'lifespan':
            return await self.application(scope, receive, send)
        if scope['type'] != 'http':
            if scope['type'] == 'websocket':
                await send({'type': 'websocket.close', 'code': 1008})
            return
        try:
            peer = ipaddress.ip_address(scope['client'][0])
        except (ValueError, TypeError, KeyError):
            peer = None
        headers = scope['headers']
        hosts = [value for key, value in headers if key.lower() == b'host']
        origins = [value for key, value in headers if key.lower() == b'origin']
        if not peer or not peer.is_loopback or len(hosts) != 1 or len(origins) > 1:
            return await Response(status_code=400)(scope, receive, send)
        if hosts[0] == self.local_host and scope['path'] == '/api/health' and scope['method'] == 'GET' and not origins:
            return await self.application(scope, receive, send)
        if hosts[0] != self.host or (origins and origins[0] != self.origin):
            return await Response(status_code=403)(scope, receive, send)
        if scope['path'] == '/mcp' or scope['path'].startswith(('/mcp/', '/api/assistant/jobs')):  # MCP e executor do assistente: só local
            return await Response(status_code=404)(scope, receive, send)
        scope = dict(scope)
        scope['scheme'] = 'https'
        scope['headers'] = [(key, self.local_host if key.lower() == b'host' else self.local_origin if key.lower() == b'origin' else value) for key, value in headers]
        return await self.application(scope, receive, send)


def create_app():
    from app import app, PORT
    return PrivateHTTPSProxy(app, os.environ['MANAGER_EXTERNAL_ORIGIN'], PORT)
