"""Sistem B: Akuntansi (Python + Flask + SQLite). Terpisah dari Sistem A (Node.js + Express + MySQL)."""
import hmac, json, os, re, sqlite3, time
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from db import init_db, koneksi
from jwt_util import sign, verify

PORT = int(os.environ.get('PORT', 4000))
JWT_SECRET = os.environ.get('AKUNTANSI_JWT_SECRET', 'rahasia-jwt-akuntansi')
CLIENT_ID = os.environ.get('CLIENT_ID', 'kasir-app')
CLIENT_SECRET = os.environ.get('CLIENT_SECRET', 'rahasia-kasir')
PROD = os.environ.get('APP_ENV') == 'production'                      # mode hosting
HOST = os.environ.get('HOST', '127.0.0.1')                            # di hosting isi 0.0.0.0
UI_USER = os.environ.get('AKUNTANSI_USER', 'akuntan')                 # login untuk membuka halaman akuntansi
UI_PASSWORD = os.environ.get('AKUNTANSI_PASSWORD', '' if PROD else 'akuntan123')
if PROD:   # di hosting wajib memakai rahasia sendiri, bukan nilai contoh
    kurang = [k for k in ('AKUNTANSI_JWT_SECRET', 'CLIENT_SECRET', 'AKUNTANSI_PASSWORD') if not os.environ.get(k)]
    if kurang:
        raise SystemExit('Mode production: variabel ini wajib diisi: ' + ', '.join(kurang))

app = Flask(__name__, static_folder='public', static_url_path='')
app.json.ensure_ascii = False
app.json.sort_keys = False
if PROD or os.environ.get('TRUST_PROXY'):
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)         # IP asli dari header proxy hosting
init_db()                                                             # aman dipanggil berulang, juga saat dijalankan lewat gunicorn


def waktu():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')

def body():
    b = request.get_json(silent=True)
    return b if isinstance(b, dict) else {}

def num(n):
    n = float(n)
    return int(n) if n.is_integer() else n

def tulis(sql, params=()):
    c = koneksi()
    try:
        with c:
            c.execute(sql, params)
    finally:
        c.close()

def url_lengkap():
    return request.path + ('?' + request.query_string.decode() if request.query_string else '')


# ---------- Logging: setiap percobaan masuk integration_logs ----------
def reply(status, hasil, pesan, **extra):
    b = body()
    payload = None
    if request.method == 'POST':
        pb = dict(b)
        if pb.get('client_secret'):
            pb['client_secret'] = '***'          # rahasia tidak dicatat
        else:
            pb.pop('client_secret', None)
        payload = json.dumps(pb, ensure_ascii=False)
    tulis('INSERT INTO integration_logs (waktu,method,endpoint,transaction_id,request_id,status_code,hasil,pesan,payload) '
          'VALUES (?,?,?,?,?,?,?,?,?)',
          (waktu(), request.method, url_lengkap(),
           b['transaction_id'] if isinstance(b.get('transaction_id'), str) else None,
           b['request_id'] if isinstance(b.get('request_id'), str) else None,
           status, hasil, pesan, payload))
    return jsonify({('error' if status >= 400 else 'message'): pesan, **extra}), status


# ---------- Keamanan: JWT ----------
# Sistem A menukar client_id + client_secret dengan token bertanda tangan (berlaku 15 menit)
@app.post('/api/auth/token')
def terbitkan_token():
    b = body()
    ip = request.remote_addr
    if terblokir(ip):
        return reply(429, 'RATE_LIMIT', 'Terlalu banyak percobaan, coba lagi beberapa menit lagi')
    if b.get('client_id') != CLIENT_ID or b.get('client_secret') != CLIENT_SECRET:
        catat_gagal(ip)
        return reply(401, 'UNAUTHORIZED', 'client_id atau client_secret salah')
    t = sign({'sub': CLIENT_ID, 'typ': 'svc', 'scope': 'item:read jurnal:write'}, JWT_SECRET, 900)
    return reply(200, 'SUCCESS', 'Token diterbitkan (berlaku 15 menit)', access_token=t, token_type='Bearer', expires_in=900)

def auth(f):
    """Setiap permintaan integrasi wajib membawa header Authorization: Bearer <token>."""
    @wraps(f)
    def pembungkus(*a, **k):
        try:
            h = request.headers.get('Authorization', '')
            request.client = verify(h[7:] if h.startswith('Bearer ') else h, JWT_SECRET)
            if request.client.get('typ') != 'svc':
                raise ValueError('jenis token salah')
        except ValueError as e:
            return reply(401, 'UNAUTHORIZED', 'Token ditolak: ' + str(e))
        return f(*a, **k)
    return pembungkus


# ---------- Pembatas percobaan (aktif di mode production) ----------
_gagal = {}
def terblokir(ip):
    g = _gagal.get(ip)
    return PROD and bool(g and g[0] >= 5 and time.time() < g[1])

def catat_gagal(ip):
    if not PROD:
        return
    g = _gagal.get(ip)
    if not g or time.time() > g[1]:
        _gagal[ip] = [1, time.time() + 300]
    else:
        g[0] += 1


# ---------- Login halaman akuntansi (token jenis 'ui', terpisah dari token layanan Sistem A) ----------
@app.post('/api/login')
def login_ui():
    ip = request.remote_addr
    if terblokir(ip):
        return jsonify(error='Terlalu banyak percobaan login. Coba lagi beberapa menit lagi.'), 429
    b = body()
    ok_u = hmac.compare_digest(str(b.get('username') or '').encode(), UI_USER.encode())
    ok_p = hmac.compare_digest(str(b.get('password') or '').encode(), UI_PASSWORD.encode())
    if not (ok_u and ok_p and UI_PASSWORD):
        catat_gagal(ip)
        return jsonify(error='Username atau password salah'), 401
    _gagal.pop(ip, None)
    return jsonify(token=sign({'sub': UI_USER, 'typ': 'ui'}, JWT_SECRET, 8 * 3600), nama=UI_USER)

def auth_ui(f):
    @wraps(f)
    def pembungkus(*a, **k):
        try:
            h = request.headers.get('Authorization', '')
            if verify(h[7:] if h.startswith('Bearer ') else h, JWT_SECRET).get('typ') != 'ui':
                raise ValueError('jenis token salah')
        except ValueError as e:
            return jsonify(error='Silakan login: ' + str(e)), 401
        return f(*a, **k)
    return pembungkus


# ---------- Endpoint sinkron: validasi kode barang ----------
@app.get('/api/item/<kode>')
@auth
def cek_item(kode):
    c = koneksi()
    try:
        r = c.execute('SELECT i.item_code, i.kode_akun, c.nama_akun FROM item_akun i '
                      'JOIN coa c ON c.kode_akun = i.kode_akun WHERE i.item_code = ?', (kode,)).fetchone()
    finally:
        c.close()
    if not r:
        return reply(404, 'REJECTED', f'Kode barang {kode} belum punya akun perkiraan')
    tulis('INSERT INTO integration_logs (waktu,method,endpoint,status_code,hasil,pesan) VALUES (?,?,?,?,?,?)',
          (waktu(), 'GET', url_lengkap(), 200, 'SUCCESS', 'Kode valid → akun ' + r['kode_akun']))
    return jsonify(dict(r))


# ---------- Pendaftaran barang: akun pendapatan per barang dibuat/diperbarui otomatis ----------
@app.put('/api/item/<kode>')
@auth
def daftar_item(kode):
    nama = str(body().get('nama') or '').strip()
    if not nama or len(nama) > 60:
        return reply(422, 'REJECTED', 'nama barang wajib diisi (maksimal 60 karakter)')
    nama_akun = 'Pendapatan ' + nama
    c = koneksi()
    try:
        ada = c.execute('SELECT kode_akun FROM item_akun WHERE item_code = ?', (kode,)).fetchone()
        if ada:
            with c:
                c.execute('UPDATE coa SET nama_akun = ? WHERE kode_akun = ?', (nama_akun, ada['kode_akun']))
            return reply(200, 'SUCCESS', f'Akun {ada["kode_akun"]} diperbarui menjadi "{nama_akun}"',
                         item_code=kode, kode_akun=ada['kode_akun'], nama_akun=nama_akun)
        mx = c.execute("SELECT MAX(kode_akun) FROM coa WHERE kode_akun GLOB '41[0-9][0-9]'").fetchone()[0]
        baru = str((int(mx) if mx else 4100) + 1)
        if int(baru) > 4199:
            return reply(422, 'REJECTED', 'Nomor akun pendapatan (4101-4199) sudah habis')
        try:
            with c:
                c.execute('INSERT INTO coa VALUES (?,?,?)', (baru, nama_akun, 'Pendapatan'))
                c.execute('INSERT INTO item_akun VALUES (?,?)', (kode, baru))
        except sqlite3.Error:
            return reply(500, 'ERROR', 'Gagal membuat akun')
        return reply(201, 'SUCCESS', f'Akun {baru} "{nama_akun}" dibuat untuk barang {kode}',
                     item_code=kode, kode_akun=baru, nama_akun=nama_akun)
    finally:
        c.close()


# ---------- Validasi payload ----------
def _angka(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)

def validasi(c, p):
    if not isinstance(p.get('transaction_id'), str) or not p['transaction_id']:
        return 'transaction_id wajib diisi'
    if not isinstance(p.get('request_id'), str) or not p['request_id']:
        return 'request_id wajib diisi'
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(p.get('tanggal_jurnal') or '')):
        return 'tanggal_jurnal harus berformat YYYY-MM-DD'
    lines = p.get('lines')
    if not isinstance(lines, list) or len(lines) < 2:
        return 'lines minimal 2 baris'
    d = k = 0
    for l in lines:
        l = l if isinstance(l, dict) else {}
        if not c.execute('SELECT 1 FROM coa WHERE kode_akun = ?', (l.get('kode_akun'),)).fetchone():
            return f'Akun tidak dikenal: {l.get("kode_akun")}'
        if not _angka(l.get('nilai_debit')) or not _angka(l.get('nilai_kredit')) or l['nilai_debit'] < 0 or l['nilai_kredit'] < 0:
            return 'nilai_debit/nilai_kredit harus angka ≥ 0'
        d += l['nilai_debit']
        k += l['nilai_kredit']
    if abs(d - k) > 0.01:
        return f'Jurnal tidak seimbang (debit {num(d)} ≠ kredit {num(k)})'
    return None


# ---------- Endpoint asinkron: terima data penjualan -> jurnal otomatis ----------
@app.post('/api/jurnal')
@auth
def jurnal_baru():
    p = body()
    c = koneksi()
    try:
        err = validasi(c, p)
        if err:
            return reply(422, 'REJECTED', err)
        # idempotency: tolak jika transaction_id ATAU request_id sudah pernah diproses
        ada = c.execute('SELECT h.no_jurnal, h.transaction_id, h.total_debit FROM idempotency_keys k '
                        'JOIN jurnal_header h ON h.no_jurnal = k.no_jurnal WHERE k.key IN (?,?) LIMIT 1',
                        (p['transaction_id'], p['request_id'])).fetchone()
        if ada:
            total = sum(l['nilai_debit'] for l in p['lines'])
            # kiriman ulang yang sama persis -> duplikat (aman dianggap sudah tercatat)
            if ada['transaction_id'] == p['transaction_id'] and abs(ada['total_debit'] - total) < 0.01:
                return reply(409, 'DUPLICATE', 'Duplikat ditolak, sudah tercatat sebagai ' + ada['no_jurnal'], no_jurnal=ada['no_jurnal'])
            # key sama tetapi isi berbeda -> bukan duplikat, tolak sebagai konflik
            return reply(422, 'CONFLICT', f'Key sudah dipakai {ada["no_jurnal"]} ({ada["transaction_id"]}, total {num(ada["total_debit"])}) dengan data berbeda')

        t = waktu()
        no = 'JU-%04d' % (c.execute('SELECT COUNT(*) FROM jurnal_header').fetchone()[0] + 1)
        td = sum(l['nilai_debit'] for l in p['lines'])
        tk = sum(l['nilai_kredit'] for l in p['lines'])
        try:
            with c:
                c.execute('INSERT INTO jurnal_header VALUES (?,?,?,?,?,?,?,?)',
                          (no, p['tanggal_jurnal'], p['transaction_id'], 'Penjualan ' + p['transaction_id'], td, tk, 'POSTED', t))
                c.executemany('INSERT INTO jurnal_detail (no_jurnal,kode_akun,nilai_debit,nilai_kredit) VALUES (?,?,?,?)',
                              [(no, l['kode_akun'], l['nilai_debit'], l['nilai_kredit']) for l in p['lines']])
                c.executemany('INSERT INTO idempotency_keys VALUES (?,?,?)',
                              [(p['transaction_id'], no, t), (p['request_id'], no, t)])
        except sqlite3.Error:
            return reply(500, 'ERROR', 'Gagal memposting jurnal')
        return reply(201, 'SUCCESS', f'Jurnal {no} diposting', no_jurnal=no)
    finally:
        c.close()


# ---------- Endpoint baca untuk tampilan web ----------
@app.get('/api/jurnal')
@auth_ui
def daftar_jurnal():
    c = koneksi()
    try:
        out = []
        for h in c.execute('SELECT * FROM jurnal_header ORDER BY no_jurnal DESC').fetchall():
            d = dict(h)
            d['lines'] = [dict(x) for x in c.execute('SELECT * FROM jurnal_detail WHERE no_jurnal = ? ORDER BY id', (h['no_jurnal'],))]
            out.append(d)
        return jsonify(out)
    finally:
        c.close()

def _semua(sql):
    c = koneksi()
    try:
        return jsonify([dict(r) for r in c.execute(sql).fetchall()])
    finally:
        c.close()

@app.get('/api/coa')
@auth_ui
def daftar_coa():
    return _semua('SELECT * FROM coa ORDER BY kode_akun')

@app.get('/api/logs')
@auth_ui
def daftar_log():
    return _semua('SELECT * FROM integration_logs ORDER BY id DESC LIMIT 100')

@app.get('/health')
def health():
    c = koneksi()
    try:
        c.execute('SELECT 1').fetchone()
    finally:
        c.close()
    return jsonify(status='ok', sistem='akuntansi')

@app.get('/')
def beranda():
    return app.send_static_file('index.html')

@app.errorhandler(Exception)
def galat(e):
    if isinstance(e, HTTPException):
        return jsonify(error={404: 'Tidak ditemukan'}.get(e.code, e.description)), e.code
    app.logger.exception(e)
    return jsonify(error='Terjadi kesalahan di server'), 500


if __name__ == '__main__':
    print(f'Sistem Akuntansi (Python/Flask) berjalan di http://localhost:{PORT}')
    try:
        from waitress import serve                      # server siap production (Windows dan Linux)
        # di belakang proxy hosting, header X-Forwarded-For harus diteruskan agar IP asli pengunjung terbaca
        lewat_proxy = {'clear_untrusted_proxy_headers': False} if (PROD or os.environ.get('TRUST_PROXY')) else {}
        serve(app, host=HOST, port=PORT, threads=8, **lewat_proxy)
    except ImportError:
        app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))    # cadangan: server pengembangan Flask
