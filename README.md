# Satoshion Auto-Claim — Server (Render / Railway Gratis)

Bot auto-claim faucet **satoshion.top** yang jalan di server gratis —
HP 0% beban, bot jalan terus tanpa perlu HP nyala. Bisa di-deploy di
**Render** (Blueprint `render.yaml`) atau **Railway** (Procfile +
`railpack.json` + start command di dashboard) — kodenya sama, tinggal
pilih platformnya.

Ini adalah versi server dari logika yang sama dengan APK Satoshion
Auto-Claim v2.0.5 (porting dari script Termux `satoshion_36_u933.py`):
login → klaim Unlimited faucet → solve captcha Adslab → **verifikasi
reward lewat delta saldo** (bukan sekadar status "done" server).
Setelah klaim sukses, bot juga mengerjakan **task lain** (Fortune
Wheel, Hack Blockchain, Faucet Biasa — v2; Daily Check-in + Bitcoin
Mining Collect — v3) dengan verifikasi yang sama.

## Yang dilakukan bot ini

- Loop klaim Unlimited faucet otomatis, 24 jam (selama service hidup).
- Verifikasi setiap klaim lewat saldo `/balance` sebelum vs sesudah:
  - Saldo terbukti naik sebesar reward → **VERIFIED** (dihitung).
  - Reward 0 → **ZERO_REWARD** (bukan pemasukan, tidak dihitung).
  - Saldo tidak bertambah / tidak terbaca → **UNVERIFIED** (bukan sukses).
- Task lain setelah klaim Unlimited sukses (lihat "Task lain" di bawah):
  Fortune Wheel (spin ×1 kalau poin ≥ 1), Hack Blockchain (tiap 3 jam),
  Faucet Biasa (View Ad → tunggu timer → klaim), Daily Check-in (sekali
  sehari), Bitcoin Mining Collect (tiap 6 jam). Masing-masing reward-nya
  diverifikasi lewat delta saldo yang sama; gagalnya task tidak
  menambah hitungan gagal klaim dan tidak menyentuh `/withdrawal`.
- Kunjungi link referral `https://satoshion.top/?ref=3179` sebelum setiap
  login (atribusi server tidak bisa diverifikasi dari client — aplikasi
  hanya memastikan link dikunjungi).
- Backoff setelah 5 gagal beruntun (jeda 5 → 10 → 20 → 30 menit, lalu coba
  lagi otomatis). **Tidak pernah berhenti total karena gagal.**
- Dashboard status di `GET /status` + health JSON di `GET /`.

## Yang TIDAK dilakukan bot ini

- **Tidak ada auto-withdraw.** Withdraw tetap manual lewat situs/APK.
- **Tidak ada kendali Telegram.** Pemantauan hanya lewat endpoint `/` dan
  `/status`; menghentikan bot = Suspend service di dashboard Render.
- **Promo code TIDAK diotomatisasi** — butuh kode promo manual dari user,
  tidak ada kode yang ditebak/dicoba.

## Task lain (Wheel / Hack / Faucet Biasa) — v2, 8 Des 2026

Setelah **setiap klaim Unlimited sukses**, bot menjalankan ketiga task
ini sekali (Wheel → Hack → Faucet), persis seperti APK v2.0.4. Toggle
lewat env var `EXTRA_TASKS` (default `1` = nyala; isi `0` untuk
mematikan — klaim Unlimited tetap jalan).

| Task | Aturan | Bukti yang dipakai |
|---|---|---|
| **Fortune Wheel** | Spin ×1 HANYA kalau poin ≥ 1 (30 klaim Unlimited = 1 poin; referral 1.000 sats = 1 poin). 0 poin = skip tanpa POST. ×2/×5/×10/×25 TIDAK dipakai. | Screenshot `/wheel` 8 Des 2026: "You have 0 points", segmen 0.86 / 1.15 / 2.3 / 2.88 / 5.76 / 17.29 / 0.58 / "Try again". |
| **Hack Blockchain** | HANYA kalau tidak cooldown (1x per 3 jam). Cooldown diparse dari "Next hack in H:MM:SS" dan dihormati (skip tanpa POST + guard memori). Kalau respons meminta captcha, jenisnya dicatat — TIDAK ditebak. | Screenshot `/hack` 8 Des 2026: "BLOCK LOCKED", "Next hack in 2:03:59", 1–2 sats. |
| **Faucet Biasa** | View Ad → tunggu timer (dari halaman, 5 detik) + buffer 2 detik → POST klaim. Sudah diklaim = skip. Interval minimum 60 detik antar percobaan. Kalau timer ternyata client-side JS dan klaim ditolak, task dilaporkan BLOCKED (bukan dipaksakan). | Screenshot `/dashboard` 8 Des 2026: "Timer: 5 s, Reward: 0.2628 sats", tombol View Ad + Claim Reward. |

- **Verifikasi sama seperti Unlimited:** reward hanya diakui kalau
  saldo terbukti naik (delta ≥ reward − epsilon). Reward 0 ("Try
  again") = ZERO_REWARD, bukan pemasukan. Saldo tidak terbaca =
  UNVERIFIED. Desimal tidak pernah di-truncate.
- **Form tidak dikenali = tidak ada POST.** Nama field/action form
  dibaca dari halaman, bukan di-hardcode — kalau struktur halaman
  berubah, task jadi BLOCKED dengan bukti di log.
- Hasil terakhir tiap task tampil di `GET /` (field `extra_tasks`) dan
  di `GET /status` (kartu TASK LAIN), plus tercatat di `history.json`
  dengan field `task` = `wheel` / `hack` / `faucet`.

## Daily Check-in + Bitcoin Mining (Collect) — v3, 8 Des 2026

Setelah **setiap klaim Unlimited sukses**, bot juga mengerjakan dua
task ini (urutan: Wheel → Hack → Faucet → **Check-in → Mining**).
Keduanya ikut toggle `EXTRA_TASKS` yang sama (default nyala).

| Task | Aturan | Bukti yang dipakai |
|---|---|---|
| **Daily Check-in** | Sekali sehari. Reward hari ini dibaca dari label tombol ("Check in · +0.43 sats"). Kalau halaman bilang sudah check-in, skip tanpa POST. Guard tanggal di memori (sekali per hari); restart service mereset guard, tapi halaman tetap sumber kebenaran (sudah check-in = skip). | Screenshot `/checkin` 8 Des 2026: kalender 30 hari (Day 6 +1.01 … Day 30 +17.29), tombol "Check in · +0.43 sats", "Today ends in 21h 16m (server time)". |
| **Bitcoin Mining Collect** | Baca `/mining` (hashrate, SPEED sats/24h, COLLECTED all-time), lalu tekan "Collect to balance" kalau mekanismenya dikenali (form dulu, lalu link). Interval minimum antar collect: **6 jam** (env `MINING_COLLECT_INTERVAL_HOURS`, minimal 1 jam). Kalau storage terbaca 0, skip tanpa POST. | Screenshot `/mining` 8 Des 2026: 16.1 H = 0.93 sats/24h, tombol "Collect to balance", "in your storage, growing every second". |

- **Verifikasi sama seperti task lain:** reward hanya diakui kalau
  saldo terbukti naik (delta ≥ reward − epsilon). Untuk Collect, jumlah
  yang di-collect tidak tertulis di halaman, jadi kebenaran ditentukan
  delta saldo: naik → VERIFIED (reported = delta), tidak naik →
  UNVERIFIED (bukan pemasukan).
- **Form/link tidak dikenali = tidak ada POST.** Nama field/action form
  dibaca dari halaman, bukan di-hardcode.
- **JUJUR — mekanisme tombol Collect belum terkonfirmasi.** Screenshot
  hanya menunjukkan tombolnya, bukan apakah itu `<form>`, `<a>`, atau
  tombol JS/AJAX. Server mencoba form dulu, lalu link; kalau keduanya
  tidak ada, task dilaporkan **BLOCKED** (bukan ditebak endpoint-nya).
  Bentuk respons Collect juga tidak diketahui dari screenshot — semua
  respons 2xx tanpa sinyal gagal dianggap terkirim, dan delta saldo
  yang memutuskan. **Bukti pertama yang menentukan adalah log setelah
  deploy + kredensial asli:** kalau Collect dilaporkan BLOCKED/FAILED,
  amati bentuk sebenarnya halaman/respons `/mining` (mis. dari log
  browser) sebelum mengubah kode.

## STATUS_TOKEN — lindungi endpoint status (untuk widget APK)

`GET /` dan `GET /status` dipakai widget APK untuk menampilkan data
server. Supaya tidak semua orang bisa membaca status bot kamu, isi
env var `STATUS_TOKEN` dengan token bebas (mis. string acak panjang)
di dashboard hosting — **token ini BUKAN API key solver, jangan
samakan; dan jangan tulis di repo/chat.**

- Kalau `STATUS_TOKEN` **kosong** (default): endpoint tetap publik
  seperti sekarang (backward compatible).
- Kalau **diisi**: request harus membawa header
  `X-Status-Token: <token>` ATAU query `?token=<token>`, kalau tidak
  dibalas **401 Unauthorized** (JSON `{"error": "unauthorized"}` untuk
  `/`; halaman 401 untuk `/status`). Token yang salah juga 401.
- **Kontrak untuk APK:** widget memanggil `GET /` dengan header
  `X-Status-Token` (atau `?token=`), lalu membaca JSON yang sama
  seperti sekarang — field saldo, klaim terverifikasi, `status`,
  `extra_tasks`, dan `recent_log` sudah cukup; tidak ada endpoint baru.
  Catatan: kalau token diisi, membuka `/status` di browser biasa tanpa
  `?token=` akan 401 — tambahkan `?token=<token>` di URL.

## Jujur soal free tier Render (baca dulu!)

> **KOREKSI 8 Des 2026 — Render ternyata MINTA kartu kredit.** Hasil
> pencarian sebelumnya bilang free tier Render tanpa kartu, tapi di
> praktik saat membuat Blueprint (8 Des 2026) Render menampilkan dialog
> "Add Card — Add credit card to verify your identity" (otorisasi
> sementara $1, bukan tagihan). Jadi **Render bukan lagi jalur tanpa
> kartu**. Kalau kamu tidak mau isi kartu, pakai **Railway** di bawah —
> yang itu benar-benar tanpa kartu.

1. **Service gratis tidur setelah 15 menit tanpa traffic masuk** — dan
   thread klaim ikut tidur bersamanya. Workaround: keep-alive gratis
   (UptimeRobot / cron-job.org) yang ping `https://<service>.onrender.com/`
   tiap 5 menit (langkah 6 di bawah). Ini **bukan jaminan 100% nonstop**:
   kalau Render mengubah aturan / service restart, engine re-login dan
   lanjut dari awal.
2. **Filesystem ephemeral**: file `history.json` (riwayat klaim) bisa hilang
   saat service restart. Saldo & klaim yang sudah masuk ke akun Satoshion
   tidak hilang — yang hilang hanya riwayat lokal di server.
3. **750 jam/bulan** untuk satu service gratis — cukup untuk 1 service
   jalan sebulan penuh (~730 jam).
4. **Background worker tidak gratis** di Render — karena itu bot ini jalan
   sebagai thread di dalam web service, bukan worker terpisah.

## Peringatan (dari FAQ resmi Satoshion)

> "Duplicate accounts, bots and self-referrals lose their balance and
> can be closed."

Bot otomatis + self-referral bisa menyebabkan akun ditutup dan saldo
hilang. Keputusan memakai bot ini ada di kamu — dan jangan pernah memakai
bot ini di akun yang saldonya tidak rela hilang.

## Yang kamu butuhkan sebelum deploy

- Akun **GitHub** (gratis).
- Akun **Railway** (gratis, **tanpa kartu kredit**) — jalur yang
  dipilih. ATAU akun **Render** (gratis — catatan: saat membuat
  Blueprint 8 Des 2026 ternyata minta kartu kredit untuk verifikasi
  identitas, otorisasi sementara $1).
- Akun **UptimeRobot** (gratis) ATAU **cron-job.org** (gratis) untuk keep-alive.
- Email Satoshion (email FaucetPay) + API key solver (Waryono atau
  Skipcha). **Key dimasukkan di dashboard Render, TIDAK PERNAH di repo,
  TIDAK PERNAH di chat.**

## Deploy langkah demi langkah

### Langkah 1 — Repo GitHub (sudah dibuat)

Repo target: **`Bangpeegee/Apk-Scrypt-render-server`**
(`https://github.com/Bangpeegee/Apk-Scrypt-render-server`) — repo ini
sudah dibuat di github.com dan masih kosong. Kode di folder ini akan
di-push ke repo itu (oleh Kit/parent setelah paket selesai).

### Langkah 2 — Buat akun Render (gratis — TAPI minta kartu saat Blueprint)

1. Buka https://dashboard.render.com/register — daftar pakai email atau
   GitHub.
2. Setelah masuk, hubungkan akun GitHub kamu kalau belum (Settings →
   GitHub → Connect).

> **Koreksi 8 Des 2026:** langkah ini yang dulu ditulis "tanpa kartu"
> ternyata salah di praktik — saat membuat Blueprint, Render meminta
> kartu kredit untuk verifikasi identitas (otorisasi sementara $1,
> bukan tagihan). Kalau kamu tidak mau isi kartu, **lewati Render dan
> pakai Railway** (bagian di bawah) — repo dan kodenya sama.

### Langkah 3 — Deploy dari Blueprint

1. Di dashboard Render, klik **New → Blueprint**.
2. Pilih repo **`Bangpeegee/Apk-Scrypt-render-server`**.
3. Render membaca `render.yaml` dan membuat satu web service bernama
   `satoshion-autoclaim` (plan **free**). Klik **Apply**.
4. Tunggu build selesai (sekitar 2–5 menit). Service akan jalan dengan
   status `live` di URL seperti
   `https://satoshion-autoclaim.onrender.com`.

> Catatan: `render.yaml` memakai **1 worker saja** (`--workers 1`).
> Jangan naikkan workers — klaim ganda = token solver kebakar 2x.

### Langkah 4 — Isi Environment Variables (WAJIB)

Tanpa ini engine berstatus `idle` dan tidak klaim apa-apa. Di dashboard
Render, buka service → **Environment** → isi:

| Key | Isi | Contoh |
|---|---|---|
| `SATOSHION_EMAIL` | Email FaucetPay Satoshion kamu | `<email-satoshion-kamu>` |
| `SOLVER_API_KEY` | API key solver kamu | `<api-key-solver-kamu>` |
| `SOLVER` | `skipcha` (disarankan) atau `waryono` | `skipcha` |
| `POLL_INTERVAL` | Interval polling solver (detik) | `2` |
| `EXTRA_TASKS` | `1` = task lain nyala (default), `0` = mati | `1` |
| `MINING_COLLECT_INTERVAL_HOURS` | Interval minimum antar Collect Mining (jam, minimal 1) | `6` |
| `STATUS_TOKEN` | Token pelindung endpoint `/` dan `/status` (kosong = publik) | `<token-acak-panjang>` |

> **JANGAN** tulis key asli di file, di repo, atau di chat. Hanya di
> kolom Environment Variables Render. Setelah disimpan, Render
> me-restart service otomatis dan engine mulai jalan.

**Pilih solver:**
- **Skipcha (default, disarankan):** Turnstile 0,50 token, adslab_hosted
  0,2 token. Jalur ini yang terbukti jalan di APK (Turnstile +
  adslab_hosted, return URL).
- **Waryono:** Turnstile 2,3 token, Adslab 0,5 token. **Adslab Waryono
  hampir pasti gagal** (`ERROR_CAPTCHA_UNSOLVABLE`) karena sitekey yang
  diminta adalah api key privat publisher Satoshion — bukan UUID. Turnstile
  Waryono jalan, Adslab-nya tidak. Pakai Waryono hanya kalau kamu sadar
  klaim akan gagal di langkah Adslab.

### Langkah 5 — Cek bot jalan

- Buka `https://satoshion-autoclaim.onrender.com/` — harus menampilkan
  JSON status (`"status": "running"`, saldo, klaim terverifikasi).
- Buka `https://satoshion-autoclaim.onrender.com/status` — dashboard
  HTML: saldo, statistik, klaim terakhir, log terakhir.
- Kalau status `idle`, berarti env var belum diisi (lihat Langkah 4).
- Kalau `STATUS_TOKEN` diisi, tambahkan `?token=<token>` di URL (atau
  header `X-Status-Token`) — kalau tidak, dibalas 401.

### Langkah 6 — Keep-alive (WAJIB untuk free tier)

Tanpa ini service tidur setelah 15 menit idle dan bot berhenti.

**Pilihan A — UptimeRobot (gratis):**
1. Daftar di https://uptimerobot.com (gratis).
2. Add New Monitor → Monitor Type: **HTTP(s)**.
3. URL: `https://satoshion-autoclaim.onrender.com/` (ganti dengan URL
   service kamu).
4. Monitoring Interval: **5 minutes**. Simpan.

**Pilihan B — cron-job.org (gratis):**
1. Daftar di https://cron-job.org.
2. Create cronjob → URL: `https://satoshion-autoclaim.onrender.com/`,
   interval **every 5 minutes**. Simpan.

Ping tiap 5 menit membuat service tidak pernah idle 15 menit, jadi
thread klaim tetap hidup.

## Deploy di Railway (gratis, tanpa kartu) — jalur yang dipilih 8 Des 2026

Railway dipilih karena **benar-benar tanpa kartu kredit** (Free plan
$0/bulan, jatah $5 usage tiap bulan, reset tiap cycle, tidak rollover)
setelah Render ternyata minta kartu saat membuat Blueprint. Deploy-nya
dari repo GitHub yang sama — tidak ada perubahan kode, hanya file
konfigurasi tambahan (`Procfile` + `railpack.json`).

### Jujur soal Railway Free (baca dulu!)

1. **30 hari pertama = Trial, service TIDAK tidur.** Akun baru dapat
   Trial 30 hari (grant $5 sekali, limit lebih tinggi) — selama trial
   service tidak tidur. **Ini jendela tes terbaik**: deploy sekarang,
   amati 30 hari pertama.
2. **Setelah trial habis → Free plan, service tidur.** Free plan tidur
   setelah **5–10 menit TANPA OUTBOUND traffic**. Penting: yang dihitung
   itu traffic **keluar** (outbound), bukan traffic masuk. Loop klaim bot
   ini terus mengirim outbound traffic (solve captcha, cek saldo, klaim)
   selama aktif — jadi **saat bot sedang klaim, service cenderung tetap
   bangun**. Saat backoff panjang (sampai 30 menit) tidak ada outbound,
   service bisa tidur.
3. **Keep-alive hanya MEMBANGUNKAN, tidak mencegah tidur.** Ping dari
   UptimeRobot/cron-job.org tiap 5 menit membangunkan service yang tidur,
   tapi tidak membuat Railway menganggapnya "aktif". Jadi di Free plan
   akan ada **jeda kecil** (service tidur → ping membangunkan → bot
   lanjut klaim). Bukan 100% nonstop, tapi jedanya kecil.
4. **Jatah $5/bulan.** Kalau $5 habis, service berhenti sampai cycle
   berikutnya. Aplikasi ini ringan (Flask + 1 worker, ~0,1 GB RAM,
   1 vCPU max, 1 replica) sehingga estimasi muat dalam jatah — tapi
   angka pastinya baru ketahuan setelah jalan sebulan. Pantau usage di
   dashboard Railway.
5. **Custom domain dan cron butuh Hobby ($5/bulan)** — tidak dibutuhkan
   di sini. Deploy dari repo GitHub, Railway memakai env var `PORT`
   otomatis.
6. **Tidak ada `railway.json`.** Railway sudah **mendeprekasi Config as
   Code** (`railway.json` / `railway.toml`): service baru tidak bisa
   opt-in, file lama berhenti dibaca 1 Jan 2027 (docs.railway.com).
   Karena itu repo ini TIDAK memakai `railway.json` — start command
   diatur lewat tiga jalur yang isinya sama persis (jadi tidak bisa
   bentrok): `Procfile`, `railpack.json`, dan Custom Start Command di
   dashboard (langkah 3 di bawah).

### Langkah 1 — Buat akun Railway (gratis, tanpa kartu)

1. Buka https://railway.com — klik **Start a New Project** / **Login**,
   daftar pakai email atau GitHub. **Tidak perlu kartu kredit** untuk
   Free plan.
2. Setelah masuk, hubungkan akun GitHub kamu kalau belum (Account
   Settings → GitHub).

### Langkah 2 — Deploy dari repo GitHub

1. Di dashboard Railway, klik **New Project → Deploy from GitHub repo**.
2. Pilih repo **`Bangpeegee/Apk-Scrypt-render-server`**.
3. Railway mendeteksi Python dari `requirements.txt` dan membangun
   dengan Railpack. Tunggu build selesai (sekitar 2–5 menit).
4. Railway memberi domain publik otomatis, misal
   `https://satoshion-autoclaim-production.up.railway.app` — catat
   URL ini untuk langkah keep-alive.

> Catatan: Railpack membaca `Procfile` di root repo untuk start
> command (`web: gunicorn ... --workers 1`). Jangan naikkan workers —
> klaim ganda = token solver kebakar 2x.

### Langkah 3 — Isi Environment Variables + Start Command (WAJIB)

Tanpa ini engine berstatus `idle` dan tidak klaim apa-apa. Di dashboard
Railway, buka service → **Variables** → isi (sama seperti Render):

| Key | Isi | Contoh |
|---|---|---|
| `SATOSHION_EMAIL` | Email FaucetPay Satoshion kamu | `<email-satoshion-kamu>` |
| `SOLVER_API_KEY` | API key solver kamu | `<api-key-solver-kamu>` |
| `SOLVER` | `skipcha` (disarankan) atau `waryono` | `skipcha` |
| `POLL_INTERVAL` | Interval polling solver (detik) | `2` |
| `EXTRA_TASKS` | `1` = task lain nyala (default), `0` = mati | `1` |
| `MINING_COLLECT_INTERVAL_HOURS` | Interval minimum antar Collect Mining (jam, minimal 1) | `6` |
| `STATUS_TOKEN` | Token pelindung endpoint `/` dan `/status` (kosong = publik) | `<token-acak-panjang>` |

> **JANGAN** tulis key asli di file, di repo, atau di chat. Hanya di
> kolom Variables Railway.

Lalu pastikan start command-nya benar — buka service → **Settings →
Deploy → Custom Start Command**, isi persis:

```
gunicorn server:app --bind 0.0.0.0:$PORT --workers 1 --timeout 120
```

Kalau kolomnya sudah terisi dari `Procfile`/`railpack.json`, tidak perlu
diubah. Setelah disimpan, klik **Deploy** (atau Redeploy) supaya
perubahan berlaku.

**Pilih solver:** sama seperti Render — **Skipcha (default,
disarankan)**: Turnstile 0,50 token, adslab_hosted 0,2 token (jalur
terbukti jalan). **Waryono:** Turnstile 2,3 token, Adslab hampir pasti
gagal (`ERROR_CAPTCHA_UNSOLVABLE`, sitekey privat publisher).

### Langkah 4 — Cek bot jalan

- Buka `https://<service-kamu>.up.railway.app/` — harus menampilkan
  JSON status (`"status": "running"`, saldo, klaim terverifikasi).
- Buka `https://<service-kamu>.up.railway.app/status` — dashboard
  HTML: saldo, statistik, klaim terakhir, log terakhir.
- Kalau status `idle`, berarti env var belum diisi (lihat Langkah 3).
- Kalau `STATUS_TOKEN` diisi, tambahkan `?token=<token>` di URL (atau
  header `X-Status-Token`) — kalau tidak, dibalas 401.

### Langkah 5 — Keep-alive (penting untuk Free plan)

Di Trial 30 hari pertama tidak wajib (service tidak tidur), tapi
pasang dari awal supaya kebiasaan dan transisi ke Free plan mulus:

**Pilihan A — UptimeRobot (gratis):** daftar di
https://uptimerobot.com → Add New Monitor → HTTP(s) → URL
`https://<service-kamu>.up.railway.app/` → interval **5 minutes**.

**Pilihan B — cron-job.org (gratis):** daftar di https://cron-job.org
→ Create cronjob → URL yang sama, interval **every 5 minutes**.

Ping tiap 5 menit membangunkan service yang sempat tidur, jadi bot
lanjut klaim dengan jeda kecil.

## Memantau & menghentikan

- **Pantau:** buka `/status` kapan saja (refresh otomatis 30 detik).
- **Berhenti sementara (Render):** dashboard Render → service →
  **Suspend**. **Jalan lagi:** **Resume**.
- **Berhenti sementara (Railway):** dashboard Railway → service →
  **Settings → Sleep** / hapus deployment. **Jalan lagi:** **Deploy**
  / **Redeploy**. Engine re-login otomatis dari awal.
- **Ganti solver / key:** ubah Environment Variables → service restart
  otomatis.

## File di repo ini

| File | Isi |
|---|---|
| `server.py` | Semua logika: solver (Skipcha/Waryono), client Satoshion, engine loop, endpoint Flask. |
| `requirements.txt` | Flask 3.1.0, requests 2.32.3, gunicorn 23.0.0 (versi pin). |
| `render.yaml` | Blueprint Render: 1 web service plan free, health check `/`. |
| `Procfile` | Start command Railway/Railpack: `web: gunicorn ... --workers 1`. |
| `railpack.json` | Start command yang sama untuk builder Railpack (`deploy.startCommand`). |
| `test_server.py` | Test unit + siklus klaim mock (57 test). Jalankan: `python3 -m unittest test_server -v`. |
| `TEST-REPORT.md` | Hasil test lokal + yang masih BLOCKED. |
| `history.json` | Dibuat otomatis saat bot jalan (riwayat klaim, best-effort). Jangan commit file ini. |

## Env var lengkap

| Key | Wajib | Default | Keterangan |
|---|---|---|---|
| `SATOSHION_EMAIL` | Ya | — | Email login Satoshion. |
| `SOLVER_API_KEY` | Ya | — | API key solver (Skipcha/Waryono). |
| `SOLVER` | Tidak | `skipcha` | `skipcha` atau `waryono`. |
| `POLL_INTERVAL` | Tidak | `2` | Detik antar polling solver. |
| `SOLVE_TIMEOUT` | Tidak | `180` | Timeout satu solve (detik). |
| `EXTRA_TASKS` | Tidak | `1` | `1` = Wheel/Hack/Faucet/Check-in/Mining nyala, `0` = mati. |
| `MINING_COLLECT_INTERVAL_HOURS` | Tidak | `6` | Interval minimum antar Collect Mining (jam, minimal 1). |
| `STATUS_TOKEN` | Tidak | (kosong) | Token pelindung `GET /` dan `/status` (header `X-Status-Token` atau `?token=`); kosong = publik. |
| `PORT` | Tidak | `10000` | Diisi otomatis oleh Render / Railway. |

## Kesehatan server (v3.1, 8 Des 2026)

Supaya error langsung ketahuan tanpa membaca log panjang:

- `GET /` mengembalikan field **`health`** (`"ok"` kalau tidak ada
  task yang blocked/failed, `"degraded"` kalau ada) dan **`issues`**:
  list `{task, outcome, detail, time}` untuk setiap extra task yang
  outcome-nya `blocked` atau `failed` (kosong kalau tidak ada).
  Field lama tidak berubah; `version` sekarang `"3.0.0"`.
- Halaman `/status` menampilkan **banner di atas**: merah
  `ADA MASALAH: Wheel BLOCKED — <detail>; Faucet FAILED — <detail>`
  kalau ada issues, atau hijau `SEMUA TASK NORMAL` kalau tidak ada.
  Kartu TASK LAIN dan LOG TERAKHIR tetap tampil seperti biasa.
- Widget APK membaca `health`/`issues` yang sama dari `GET /`.

## Langkah berikutnya (belum di v2 server)

- **Mekanisme Collect Mining di server asli — BELUM TERKONFIRMASI.**
  Screenshot hanya menunjukkan tombol "Collect to balance", bukan
  apakah itu form/link/JS. Server mencoba form dulu, lalu link;
  kalau keduanya tidak ada, task dilaporkan BLOCKED. Buka dengan
  mengamati bentuk sebenarnya halaman/respons `/mining` setelah
  deploy (mis. dari log browser), lalu sesuaikan kode.
- Multi-bot paralel (bot kedua) — sesuai keputusan 8 Des 2026: bot jalan
  bersamaan, toggle ON/OFF per bot, UI rapi, kerja HP/server ringan
  (langkah berat antre satu per satu).

## Lisensi / tanggung jawab

Pakai dengan risiko sendiri. Bot ini berinteraksi dengan situs pihak
ketiga (satoshion.top, api.skipcha.online, api.waryono.my.id) dan
kepatuhan terhadap aturan situs-situs itu adalah tanggung jawab pemilik
akun.
