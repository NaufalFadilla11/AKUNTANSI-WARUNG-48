"""JWT HS256 minimal, hanya memakai pustaka standar Python (hmac, hashlib, base64)."""
import base64, hashlib, hmac, json, time

def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b'=').decode()

def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))

def _sig(data: str, secret: str) -> str:
    return _b64(hmac.new(secret.encode(), data.encode(), hashlib.sha256).digest())

def sign(payload: dict, secret: str, ttl: int = 900) -> str:
    now = int(time.time())
    kepala = _b64(json.dumps({'alg': 'HS256', 'typ': 'JWT'}, separators=(',', ':')).encode())
    isi = _b64(json.dumps({**payload, 'iat': now, 'exp': now + ttl}, separators=(',', ':')).encode())
    data = kepala + '.' + isi
    return data + '.' + _sig(data, secret)

def verify(token: str, secret: str) -> dict:
    p = str(token or '').split('.')
    if len(p) != 3:
        raise ValueError('format token salah')
    if not hmac.compare_digest(_sig(p[0] + '.' + p[1], secret).encode(), p[2].encode()):
        raise ValueError('tanda tangan token tidak valid')
    try:
        isi = json.loads(_unb64(p[1]))
    except Exception:
        raise ValueError('format token salah')
    if isi.get('exp', 0) < time.time():
        raise ValueError('token kedaluwarsa')
    return isi
