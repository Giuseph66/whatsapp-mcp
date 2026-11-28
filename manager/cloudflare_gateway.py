"""Gateway local exclusivo do painel; o MCP nunca passa por este listener."""
import ipaddress
import os
from urllib.parse import urlsplit

import httpx
from starlette.responses import Response

HOP = {b'connection', b'keep-alive', b'proxy-authenticate', b'proxy-authorization', b'te', b'trailer', b'transfer-encoding', b'upgrade'}


class Gateway:
    def __init__(self, origin: str, backend_port: int):
        parsed = urlsplit(origin)
        parsed.port
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or
                parsed.path or parsed.query or parsed.fragment or parsed.netloc != parsed.netloc.lower()):
            raise ValueError('Origem HTTPS inválida')
        self.host = parsed.netloc.encode('ascii')
        self.origin = origin.encode('ascii')
        self.backend = f'http://127.0.0.1:{backend_port}'
        self.backend_host = f'127.0.0.1:{backend_port}'.encode()

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'lifespan':
            while True:
                message = await receive()
                if message['type'] == 'lifespan.startup':
                    await send({'type': 'lifespan.startup.complete'})
                elif message['type'] == 'lifespan.shutdown':
                    await send({'type': 'lifespan.shutdown.complete'})
                    return
        if scope['type'] != 'http':
            if scope['type'] == 'websocket':
                await send({'type': 'websocket.close', 'code': 1008})
            return
        try:
            peer = ipaddress.ip_address(scope['client'][0])
        except (TypeError, ValueError, KeyError):
            peer = None
        headers = scope['headers']
        hosts = [v for k, v in headers if k.lower() == b'host']
        origins = [v for k, v in headers if k.lower() == b'origin']
        if not peer or not peer.is_loopback or hosts != [self.host] or len(origins) > 1 or (origins and origins[0] != self.origin):
            return await Response(status_code=403)(scope, receive, send)
        if scope['path'] == '/mcp' or scope['path'].startswith(('/mcp/', '/api/assistant/jobs')):  # MCP e executor do assistente: só local
            return await Response(status_code=404)(scope, receive, send)

        async def body():
            while True:
                event = await receive()
                if event['type'] == 'http.disconnect':
                    return
                yield event.get('body', b'')
                if not event.get('more_body'):
                    return

        forwarded = [(k, v) for k, v in headers if k.lower() not in HOP | {b'host', b'origin', b'forwarded', b'x-forwarded-for', b'x-forwarded-host', b'x-forwarded-proto'}]
        forwarded.append((b'host', self.backend_host))
        if origins:
            forwarded.append((b'origin', self.backend.encode()))
        path = scope.get('raw_path', scope['path'].encode()).decode('ascii')
        query = scope.get('query_string', b'').decode('ascii')
        url = self.backend + path + ('?' + query if query else '')
        started = False
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=180, follow_redirects=False) as client:
                async with client.stream(scope['method'], url, headers=forwarded, content=body()) as response:
                    outgoing = []
                    for key, value in response.headers.raw:
                        if key.lower() in HOP:
                            continue
                        if key.lower() == b'set-cookie' and not any(part.strip().lower() == b'secure' for part in value.split(b';')[1:]):
                            value += b'; Secure'
                        outgoing.append((key, value))
                    await send({'type': 'http.response.start', 'status': response.status_code, 'headers': outgoing})
                    started = True
                    async for chunk in response.aiter_raw():
                        await send({'type': 'http.response.body', 'body': chunk, 'more_body': True})
                    await send({'type': 'http.response.body', 'body': b'', 'more_body': False})
        except httpx.HTTPError:
            if started:
                raise
            await Response(status_code=502)(scope, receive, send)


def create_app():
    return Gateway(os.environ['MANAGER_EXTERNAL_ORIGIN'], int(os.environ.get('MANAGER_PORT', '18765')))
