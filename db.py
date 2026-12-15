"""Basis data Sistem B (Akuntansi): SQLite, terpisah dari basis data kasir (MySQL)."""
import os, sqlite3

DB_FILE = os.environ.get('DB_FILE', 'akuntansi.db')

SKEMA = """
CREATE TABLE IF NOT EXISTS coa (            -- akun perkiraan
  kode_akun TEXT PRIMARY KEY, nama_akun TEXT NOT NULL, tipe TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS item_akun (      -- pemetaan item_code (kode barang kasir) -> akun pendapatan
  item_code TEXT PRIMARY KEY, kode_akun TEXT NOT NULL REFERENCES coa(kode_akun)
);
CREATE TABLE IF NOT EXISTS jurnal_header (
  no_jurnal TEXT PRIMARY KEY, tanggal TEXT NOT NULL,
  transaction_id TEXT NOT NULL UNIQUE, keterangan TEXT NOT NULL,
  total_debit REAL NOT NULL, total_kredit REAL NOT NULL,
  status TEXT NOT NULL DEFAULT 'POSTED', dibuat TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jurnal_detail (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  no_jurnal TEXT NOT NULL REFERENCES jurnal_header(no_jurnal),
  kode_akun TEXT NOT NULL, nilai_debit REAL NOT NULL, nilai_kredit REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS idempotency_keys ( -- transaction_id dan request_id yang sudah diproses
  key TEXT PRIMARY KEY, no_jurnal TEXT NOT NULL, dibuat TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS integration_logs ( -- semua percobaan kirim, berhasil maupun gagal
  id INTEGER PRIMARY KEY AUTOINCREMENT, waktu TEXT NOT NULL,
  method TEXT, endpoint TEXT, transaction_id TEXT, request_id TEXT,
  status_code INTEGER, hasil TEXT, pesan TEXT, payload TEXT
);
"""

def koneksi():
    c = sqlite3.connect(DB_FILE, timeout=10)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    c = koneksi()
    c.execute('PRAGMA journal_mode = WAL')
    c.executescript(SKEMA)
    if c.execute('SELECT COUNT(*) FROM coa').fetchone()[0] == 0:
        c.executemany('INSERT INTO coa VALUES (?,?,?)', [
            ('1101', 'Kas', 'Aset'), ('2201', 'Hutang PPN', 'Liabilitas'),
            ('4101', 'Pendapatan Kopi Susu 250ml', 'Pendapatan'), ('4102', 'Pendapatan Roti Coklat', 'Pendapatan'),
            ('4103', 'Pendapatan Air Mineral 600ml', 'Pendapatan'), ('4104', 'Pendapatan Mie Instan', 'Pendapatan'),
            ('4901', 'Diskon Penjualan', 'Kontra Pendapatan')])
        c.executemany('INSERT INTO item_akun VALUES (?,?)',
                      [('BRG-001', '4101'), ('BRG-002', '4102'), ('BRG-003', '4103'), ('BRG-004', '4104')])
        c.commit()
    c.close()
