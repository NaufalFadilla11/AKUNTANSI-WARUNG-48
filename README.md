# Sistem B: Akuntansi (port 4000)

Menerima data penjualan dari Sistem A dan membuat jurnal otomatis berstatus POSTED. Basis data sendiri: `akuntansi.db`
(SQLite) berisi coa, item_akun, jurnal_header, jurnal_detail, idempotency_keys, integration_logs.

Sistem B ditulis dengan **Python dan framework Flask**, berbeda dari Sistem A (Node.js, Express, MySQL), sehingga kedua
sistem heterogen dan hanya berkomunikasi lewat REST API.

## Prasyarat
Python 3.10 atau lebih baru (`python --version`). Di Windows, unduh dari python.org dan **centang "Add python.exe to PATH"**
saat memasang. Jika perintah `python` tidak dikenali, gunakan `py` sebagai gantinya.

## Menjalankan
```
pip install -r requirements.txt
python app.py
```
Buka http://localhost:4000 dan login (bawaan untuk lokal: `akuntan` / `akuntan123`), lalu pilih tab Ringkasan, Jurnal, Neraca Saldo, Daftar Akun, atau Log Integrasi. Semua waktu ditampilkan dalam WIB.
Peringatan "This is a development server" dari Flask adalah normal untuk keperluan tugas ini.

## Pengaturan (variabel lingkungan, semua opsional)
| Variabel | Bawaan | Fungsi |
|---|---|---|
| PORT | 4000 | port akuntansi |
| DB_FILE | akuntansi.db | lokasi database |
| AKUNTANSI_JWT_SECRET | rahasia-jwt-akuntansi | kunci penandatangan token |
| CLIENT_ID / CLIENT_SECRET | kasir-app / rahasia-kasir | kredensial yang diterima dari Sistem A (harus sama dengan di A) |
| AKUNTANSI_USER / AKUNTANSI_PASSWORD | akuntan / akuntan123 (hanya lokal) | login untuk membuka halaman akuntansi |
| APP_ENV / HOST / TRUST_PROXY | (kosong) / 127.0.0.1 / (kosong) | mode hosting, alamat yang didengarkan, dan membaca IP dari proxy |

Contoh di PowerShell: `$env:PORT='4001'; python app.py`

## Endpoint
- `POST /api/auth/token` : tukar client_id + client_secret dengan JWT (berlaku 15 menit)
- `GET /api/item/:kode` : validasi kode barang ke akun perkiraan (butuh token)
- `PUT /api/item/:kode` : daftarkan barang atau ganti namanya, akun pendapatan `41xx` dibuat/diperbarui otomatis (butuh token)
- `POST /api/jurnal` : terima data penjualan, buat jurnal (butuh token)
- `GET /api/jurnal`, `/api/coa`, `/api/logs` : untuk tampilan web

## Kode respons `POST /api/jurnal`
| Kode | Arti |
|---|---|
| 201 | jurnal diposting |
| 409 DUPLICATE | kiriman ulang yang sama persis, ditolak (idempotency) |
| 422 REJECTED | payload tidak valid (mis. debit tidak sama dengan kredit) |
| 422 CONFLICT | transaction_id/request_id sudah dipakai dengan data berbeda |
| 401 | token tidak ada, salah, atau kedaluwarsa |

Semua percobaan, berhasil maupun gagal, tercatat di `integration_logs`. `client_secret` disamarkan di log.

## Struktur file
`app.py` (server Flask dan endpoint), `db.py` (skema dan data awal SQLite), `jwt_util.py` (JWT HS256 dengan pustaka standar Python),
`requirements.txt`, dan folder `public` (tampilan HTML, CSS, JavaScript).

## Hosting (mode production)
Setel `APP_ENV=production`, `HOST=0.0.0.0`, dan isi semua variabel di `.env.example`. Pada mode ini server menolak berjalan jika
`AKUNTANSI_JWT_SECRET`, `CLIENT_SECRET`, atau `AKUNTANSI_PASSWORD` belum diisi, percobaan login dan permintaan token dibatasi
(5 kali gagal per 5 menit per IP), dan IP asli dibaca dari proxy hosting. `GET /health` tersedia untuk pemeriksaan hosting.
- Halaman web, jurnal, akun, dan log **wajib login** (`AKUNTANSI_USER` dan `AKUNTANSI_PASSWORD`; bawaan untuk lokal: `akuntan` dan `akuntan123`).
- `DB_FILE` harus menunjuk ke **disk permanen**. Di platform yang disknya sementara, data hilang saat layanan dimulai ulang.
- Server memakai `waitress` (siap production). Alternatif: `gunicorn app:app`.
- Sistem B **hanya boleh dijangkau lewat proxy hosting** (jangan membuka port-nya langsung ke internet). Pembatas login membaca IP dari header `X-Forwarded-For`, dan header itu bisa dipalsukan jika port dibuka langsung.
- Perintah menjalankan: `pip install -r requirements.txt` lalu `python app.py`. Platform hosting mengatur `PORT` sendiri.

## Mengulang dari nol
Matikan kedua sistem, lalu hapus `akuntansi.db` di folder ini **dan** database `kasir` di MySQL, bersamaan
(lihat README Sistem A). Menghapus hanya satu sisi membuat nomor transaksi bertabrakan dengan data lama di sisi lainnya.
