"""Single-user RC. Trust only the explicitly configured browser origin."""
import base64
import os
import secrets
from urllib.parse import urlsplit

from fastapi.responses import JSONResponse


async def protect(request, call_next):
    path = request.url.path
    if path == '/api/health' and request.method == 'GET':
        return await call_next(request)
    origin = os.getenv('FLOW_ORIGIN', 'http://127.0.0.1:8010')
    parsed = urlsplit(origin)
    password = os.getenv('FLOW_PASSWORD', '')
    if (len(password) < 20 or not password.isascii() or not parsed.hostname
            or origin != f'{parsed.scheme}://{parsed.netloc}' or parsed.username is not None
            or not (parsed.scheme == 'https' or
                    (parsed.scheme == 'http' and parsed.hostname in ('localhost', '127.0.0.1')))):
        return JSONResponse({'detail': 'Configuration requise'}, 503)
    origins = request.headers.getlist('origin')
    if (request.headers.getlist('host') != [parsed.netloc]
            or request.url.scheme != parsed.scheme
            or (origins and origins != [origin])
            or request.headers.get('sec-fetch-site') == 'cross-site'
            or (request.method not in ('GET', 'HEAD') and origins != [origin])):
        return JSONResponse({'detail': 'Origine refusée'}, 403)
    expected = b'Basic ' + base64.b64encode(('flow:' + password).encode())
    if not secrets.compare_digest(request.headers.get('authorization', '').encode(), expected):
        return JSONResponse({'detail': 'Authentification requise'}, 401,
                            headers={'WWW-Authenticate': 'Basic realm="Flow"'})
    if path.startswith('/api/update') and request.method != 'GET':
        return JSONResponse({'detail': 'Mise à jour désactivée en recette'}, 403)
    if path.startswith('/static/v7-lab') and path != '/static/v7-lab.js':
        return JSONResponse({'detail': 'Laboratoire isolé'}, 404)
    response = await call_next(request)
    response.headers.update({
        'Cache-Control': 'no-store',
        'X-Content-Type-Options': 'nosniff',
        'X-Frame-Options': 'DENY',
        'Referrer-Policy': 'no-referrer',
        'Content-Security-Policy': "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    })
    return response
