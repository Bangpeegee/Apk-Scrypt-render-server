# TEST-REPORT — Satoshion Auto-Claim Server (Render)

Tanggal: 8 Des 2026. Lokasi: `~/workspace/satoshion-server-render/`.
Perintah: `python3 -m unittest test_server -v`
(python 3.12.3, venv Flask 3.1.0 / requests 2.32.3 / gunicorn 23.0.0).

## Ringkasan

| Bagian | Hasil |
|---|---|
| Unit test (mock penuh, tanpa klaim sungguhan) | **28/28 PASS** (0,108 dtk) |
| Live run lokal (server beneran, kredensial dummy) | **PASS** — endpoint 200, gagal login ditangani anggun, backoff masuk |
| Klaim sungguhan ke satoshion.top | **BLOCKED** — butuh kredensial asli + deploy Render |
| Deploy ke Render | **TIDAK DILAKUKAN** — butuh akun user (parent yang push + user deploy) |

## Test unit — 28/28 PASS

| # | Test | Hasil |
|---|---|---|
| 1 | `parse_decimal_lenient` (int/float/string "2.2396"/"9554.1"/"abc"/None/bool) | PASS |
| 2 | `json_number_field` (angka polos, string ber-quote, field hilang) | PASS |
| 3 | `json_string_field` | PASS |
| 4 | `format_sats` tetap desimal (0.07 -> "0.0700", bukan 0) | PASS |
| 5 | `mask_email` | PASS |
| 6 | `verify_reward` VERIFIED lewat delta saldo (0.07: 2.2396 -> 2.3096) | PASS |
| 7 | `verify_reward` VERIFIED dengan epsilon float (2.3096-2.2396 = 0.06999... ) | PASS |
| 8 | `verify_reward` UNVERIFIED (saldo tidak naik) | PASS |
| 9 | `verify_reward` UNVERIFIED (saldo tidak terbaca) | PASS |
| 10 | `verify_reward` ZERO_REWARD (reward 0 bukan pemasukan) | PASS |
| 11 | `verify_reward` FAILED menang atas status (failed/solve_failed/timeout/unknown) | PASS |
| 12 | `backoff_delay_min` urutan 5 -> 10 -> 20 -> 30 -> 30 | PASS |
| 13 | `extract_adslab_sitekey` eksplisit (data-sitekey) | PASS |
| 14 | `extract_adslab_sitekey` fallback UUID lain | PASS |
| 15 | `extract_adslab_sitekey` None kalau hanya token UUID | PASS |
| 16 | Skipcha Turnstile mengembalikan token | PASS |
| 17 | Skipcha submit ditolak (`ERROR_WRONG_USER_KEY`) -> SolveError | PASS |
| 18 | Skipcha ERROR saat polling (`ERROR_ZERO_BALANCE`) -> SolveError | PASS |
| 19 | Skipcha balance string desimal ("9554.1" -> 9554) | PASS |
| 20 | Skipcha adslab_hosted mengembalikan return URL | PASS |
| 21 | Waryono submit JSON berisi apikey/methods/domain/sitekey | PASS |
| 22 | Waryono balance string desimal | PASS |
| 23 | Siklus klaim penuh (mock): login -> CSRF -> redirect Adslab -> solve -> status done 0.07 -> saldo 2.2396 -> 2.3096 -> **VERIFIED**, history tersimpan | PASS |
| 24 | Siklus klaim: server done 0.07 tapi saldo TETAP -> **UNVERIFIED**, tidak dihitung pemasukan | PASS |
| 25 | SESSION_DEAD saat tidak ada CSRF | PASS |
| 26 | GET / health JSON 200 (semua field status ada) | PASS |
| 27 | GET /status HTML 200 | PASS |
| 28 | Route Telegram (/telegram, /webhook, /start, /stop) -> 404 | PASS |

## Live run lokal — PASS

Server dijalankan beneran (`python3 server.py`, port 10099) dengan
kredensial dummy (`SATOSHION_EMAIL=test@example.com`,
`SOLVER_API_KEY=dummy-key-123`, `SOLVER=skipcha`):

- `GET /` -> **200**, JSON status benar (`"status": "login"`,
  `"solver": "skipcha"`, email termasker `te*****@example.com`,
  `"configured": true`, `"running": true`).
- `GET /status` -> **200**, dashboard HTML tampil.
- Engine jalan: referral `https://satoshion.top/?ref=3179` berhasil
  dikunjungi (HTTP 200 dari situs asli — koneksi ke Satoshion dari VM
  ini bekerja).
- Skipcha menolak key dummy dengan mentah:
  `{"request":"ERROR_WRONG_USER_KEY","status":0}` — dicatat di log
  **tanpa pernah menulis key-nya**.
- Setelah 5x login gagal: engine masuk backoff —
  `"Gagal 5x beruntun (login gagal) — jeda 5 menit, lalu coba lagi
  otomatis. Bukan berhenti total."` Health endpoint menunjukkan
  `backoff_cycle: 1`, `backoff_until` terisi, `consecutive_fails: 0`.
- **Tidak ada klaim sungguhan** (tidak ada kredensial asli), tidak ada
  crash, server dimatikan bersih setelah test (port 10099 tidak lagi
  merespons, tidak ada proses tersisa).

## Bug yang ditemukan & diperbaiki saat test

1. **Deadlock RLock (KRITIS):** `Engine.snapshot()` memegang `lock`
   lalu memanggil `verified_last_24h()` yang mengambil lock yang sama —
   `threading.Lock` biasa deadlock, test menggantung >120 detik.
   Perbaikan: `threading.RLock()`. Setelah perbaikan: 28 test selesai
   0,108 detik.
2. **Session tidak ter-inject (test):** `SatoshionClient` membuat
   `requests.Session()` asli sendiri, jadi HTTP Satoshion di test lolos
   ke internet asli (2 test gagal + 1 lolos secara kebetulan karena
   timeout jaringan). Perbaikan: `SatoshionClient(solver, emit,
   session=None)` — session bisa di-inject; test memakai FakeSession
   yang sama untuk solver + client.

## Verifikasi penghapusan Telegram

- `grep -ri telegram` di proyek: hanya 2 baris — catatan di docstring
  `server.py` ("TIDAK ADA kendali Telegram di paket ini") dan test
  `test_no_telegram_routes` (memastikan route Telegram 404). Bukan fitur.
- `grep TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID / python-telegram-bot`:
  **tidak ada**.
- Tidak ada dependensi Telegram di `requirements.txt`.

## BLOCKED (butuh langkah user / deploy)

| Item | Alasan | Cara buka |
|---|---|---|
| Klaim sungguhan end-to-end di Render | Butuh kredensial asli (email + API key solver) di env var Render | Deploy (README Langkah 3-4), lalu cek `/status` |
| Keep-alive UptimeRobot/cron-job.org | Butuh akun user + URL service setelah deploy | README Langkah 6 |
| Jalur Adslab Waryono | Hampir pasti gagal (`ERROR_CAPTCHA_UNSOLVABLE`, sitekey privat publisher) — belum bisa dibuktikan tanpa key Waryono asli | Pakai solver default `skipcha` |
| Endpoint saldo solver di Render | Belum dites dari IP Render (kemungkinan diblokir/rate-limit berbeda) | Cek log setelah deploy |
| Wheel/Hack/Faucet Biasa di server | Di luar scope v1 (hanya Unlimited faucet) | Lihat README "Langkah berikutnya" |

## Yang TIDAK dites

- Deploy Blueprint `render.yaml` ke Render (tidak ada akun user di VM).
- Perilaku tidur/bangun free tier Render (hanya bisa diamati setelah
  deploy + keep-alive aktif beberapa hari).
- Ketahanan history.json terhadap restart Render (ephemeral — diasumsikan
  hilang, sesuai dokumentasi Render).
