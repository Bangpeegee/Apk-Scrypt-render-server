# Satoshion Auto-Claim — Server (Render / Railway Gratis)

Bot auto-claim faucet **satoshion.top** yang jalan di server gratis —
HP 0% beban, bot jalan terus tanpa perlu HP nyala. Bisa di-deploy di
**Render** (Blueprint `render.yaml`) atau **Railway** (`Procfile` +
`railpack.json` — Railpack; v4.4.4 rollback dari Docker, lihat
catatan di bagian WMRFast) — kodenya sama, tinggal pilih platformnya.

Ini adalah versi server dari logika yang sama dengan APK Satoshion
Auto-Claim v2.0.5 (porting dari script Termux `satoshion_36_u933.py`):
login → klaim Unlimited faucet → solve captcha Adslab → **verifikasi
reward lewat delta saldo** (bukan sekadar status "done" server).
Setelah klaim sukses, bot juga mengerjakan **task lain** (Fortune
Wheel, Hack Blockchain, Faucet Biasa — v2; Daily Check-in + Bitcoin
Mining Collect — v3) dengan verifikasi yang sama. Sejak **v4.0**
(8 Des 2026) ada **engine Aviso kedua** (aviso.bz — Surfing +
YouTube, saldo RUB) di service yang sama, default STOPPED dan bisa
di-start/stop manual (lihat "Engine Aviso" di bawah).

## Yang dilakukan bot ini

- Loop klaim Unlimited faucet otomatis, 24 jam (selama service hidup).
- Verifikasi setiap klaim lewat saldo `/balance` sebelum vs sesudah:
  - Saldo terbukti naik sebesar reward → **VERIFIED** (dihitung).
  - Reward 0 → **ZERO_REWARD** (bukan pemasukan, tidak dihitung).
  - Saldo tidak bertambah / tidak terbaca → **UNVERIFIED** (bukan sukses).
  - Kalau bacaan saldo sesudah klaim belum menunjukkan delta, saldo
    dibaca ulang dari GET baru (maks 2x, jeda 2 detik) sebelum
    menyimpulkan UNVERIFIED — bacaan pertama bisa basi sesaat setelah
    klaim (bukti Aviso 8 Des 2026: klaim +0,031 RUB masuk tapi bacaan
    pertama tetap 2,09).
- Task lain setelah klaim Unlimited sukses (lihat "Task lain" di bawah):
  Fortune Wheel (spin ×1 kalau poin ≥ 1), Hack Blockchain (tiap 3 jam),
  Faucet Biasa (View Ad → tunggu timer → klaim), Daily Check-in (sekali
  sehari), Bitcoin Mining Collect (tiap 6 jam). Masing-masing reward-nya
  diverifikasi lewat delta saldo yang sama; gagalnya task tidak
  menambah hitungan gagal klaim dan tidak menyentuh `/withdrawal`.
- Kunjungi link referral `https://satoshion.top/?ref=3179` sebelum setiap
  login (atribusi server tidak bisa diverifikasi dari client — aplikasi
  hanya memastikan link dikunjungi).
- Backoff setelah 5 gagal beruntun (jeda 10 → 20 → 30 → 60 menit, lalu coba
  lagi otomatis; v4.3.8: naik dari 5 → 10 → 20 → 30). **Tidak pernah berhenti total karena gagal.**
- **Rate limit solver (HTTP 429) = backoff langsung, BUKAN login gagal biasa (v4.3.8).** 429 terbukti berasal dari `POST https://api.skipcha.online/in.php` (permintaan token Turnstile ke solver Skipcha), BUKAN dari satoshion.top dan BUKAN dari submit login — `login()` sudah return sebelum POST login tercapai, jadi akun Satoshion tidak teruji sama sekali oleh loop itu. Perilaku lama (429 disamakan dengan login gagal) menghabiskan 5 percobaan/siklus — 15 submit ditolak dalam ±35 menit pada 8 Des 2026. Sekarang: 429 melempar `SolverRateLimited`, `login()` mengembalikan penanda `"rate_limited"`, engine langsung `_enter_backoff("solver 429")` setelah **1 submit**; jeda memakai header `Retry-After` bila ada (detik maupun HTTP-date), kalau tidak ada minimal **20 menit**. Saldo solver juga dicek sekali tiap start (`SkipchaSolver.balance()`): saldo 0 → engine idle tanpa login; cek gagal → start tetap lanjut. Jeda 30 detik sebelum login pertama pasca-start. Koreksi klaim lama: respons 429 tidak menghasilkan `request_id`, jadi kemungkinan besar **tidak tertagih token** — kerugian nyata adalah waktu lockout, bukan "0,50 token per percobaan".
- Dashboard status di `GET /status` + health JSON di `GET /`.
- **Engine Aviso kedua (v4.0):** Surfing + YouTube di aviso.bz, saldo
  RUB, verifikasi reward lewat delta saldo yang sama. Default
  STOPPED (`AVISO_ENABLED=0`); start/stop lewat `POST /aviso/control`
  atau tombol di `/status`. Satu lock bersama untuk semua solve captcha
  supaya dua engine tidak pernah solve bersamaan.

## Yang TIDAK dilakukan bot ini

- **Tidak ada auto-withdraw.** Withdraw tetap manual lewat situs/APK
  (Satoshion maupun Aviso).
- **Tidak ada kendali Telegram.** Pemantauan hanya lewat endpoint `/` dan
  `/status`; menghentikan bot = Suspend service di dashboard Render.
  Engine Aviso dihentikan lewat tombol di `/status` atau
  `POST /aviso/control` (bukan lewat Telegram).
- **Promo code TIDAK diotomatisasi** — butuh kode promo manual dari user,
  tidak ada kode yang ditebak/dicoba.
- **Login Aviso 2FA TIDAK didukung server** — kalau akun Aviso mengaktifkan
  2FA, engine Aviso berhenti dengan status BLOCKED ("butuh kode 2FA —
  server tidak bisa memasukkan kode"). Akun user saat ini (8 Des 2026)
  **tidak ada 2FA**, jadi login server full otomatis; pengaman ini hanya
  untuk jaga-jaga kalau 2FA diaktifkan suatu hari.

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

## Engine Aviso (Surfing + YouTube, RUB) — v4.0 + v4.1 (PIN), 8 Des 2026

Engine kedua di service yang sama (thread latar independen dari thread
Satoshion), porting 1:1 dari script PHP CLI Termux `bot.php`
(`AVISO-BOT-REFERENCE.php` di repo APK) untuk **aviso.bz** — situs PTC
Rusia (mirip SeoFast). User bertanya "bisa gak taroh di railway? Tpi
mode aman bisa start dan stop" — jawabannya ya, dan mode aman itu
artinya: **default STOPPED** (`AVISO_ENABLED=0`), engine TIDAK jalan
otomatis setelah deploy/reboot sampai user tekan Start.

### Cara kerja

| Bagian | Aturan |
|---|---|
| **Login** | POST `/ajax/log_reg.php` `func=login` (username, password, `csrf_token` + field fingerprint persis dari script: murmur, score, hashFont, GPU Adreno 740, Android 10, timezone Asia/Jakarta, dll). Sesi diverifikasi lewat GET `/` (ada `/logout`). |
| **Referral** | Kunjungi `https://aviso.bz/?r=cryptoretjeh` sebelum SETIAP login (hardcode `cryptoretjeh`). Login **tidak pernah diblokir** kalau kunjungan referral gagal (di-log sebagai warning). Atribusi server tidak bisa diverifikasi dari client. |
| **Surfing** | GET `/tasks-surf` → parse tombol `start-surfing-btn` (`data-surfing-id`, `data-hash`, `data-timer`) → `go-serf` → tunggu timer + 2–4 detik → `confirm-serf`. Kalau respons bilang "tidak selesai" (не завершено / не закончен — dicek dari stem-nya, termasuk bentuk feminin "не завершена"), ulangi konfirmasi maks 3x. |
| **YouTube** | GET `/tasks-youtube` → parse `sid` + daftar iklan → `/go/create-task-view.php` → parse payload (`reportId`, `hash`, `timer`, `videoId`) → kalau ada captcha (hCaptcha/Turnstile), solve via **Waryono** (`WARYONO_API_KEY`) → tunggu timer + 2–3 detik → POST `ajax-youtube-external.php`. |
| **Captcha** | hCaptcha diverifikasi via POST `/ajax/captcha.php` (`token`, `captcha_id`). Kalau `WARYONO_API_KEY` kosong, task yang kena captcha **di-skip** dengan alasan jelas — bukan ditebak, bukan pakai key Skipcha (key Skipcha `SOLVER_API_KEY` tetap hanya untuk Satoshion). |
| **Verifikasi reward (RUB, desimal)** | Saldo dari `#new-money-ballans` di homepage, sebelum vs sesudah tiap task. VERIFIED hanya kalau delta saldo ≥ reward; reward 0 bukan pemasukan; saldo tidak terbaca → UNVERIFIED. Kalau bacaan sesudah klaim belum menunjukkan delta, saldo dibaca ulang dari GET `/` baru (maks 2x, jeda 2 detik) sebelum UNVERIFIED — bacaan pertama bisa basi (bukti 8 Des 2026: klaim +0,031 RUB masuk tapi bacaan pertama tetap 2,09). |
| **Tidak dikenali = tidak ada POST** | Halaman/payload tidak dikenali → task BLOCKED dengan alasan spesifik. Endpoint tidak ditebak. |
| **2FA / PIN (v4.1)** | Respons login yang menandakan 2FA/PIN → engine masuk state **`waiting_for_pin`** (BUKAN blocked terminal): engine **berhenti mencoba login** sampai user mengirim kode PIN lewat formulir di `/status` atau `POST /aviso/control {"action": "pin", "code": "..."}`. PIN dikirim Aviso ke email untuk login perangkat/IP baru **walau 2FA mati** (terbukti 8 Des 2026: akun user tidak ada 2FA tapi login baru tetap memicu PIN email, berlaku 1 jam). Kode benar → login lanjut; kode salah → tetap menunggu + pesan error, tanpa retry otomatis (user kirim ulang manual). PIN **TIDAK PERNAH** ditulis ke log/JSON. |

### Start / Stop ("mode aman")

- **Default STOPPED.** Env `AVISO_ENABLED=0` (default): setelah deploy
  atau reboot, engine Aviso tidak jalan sampai ditekan Start.
  `AVISO_ENABLED=1` = auto-start seperti Satoshion (tidak disarankan
  kalau belum yakin kredensial benar).
- **Start:** `POST /aviso/control` JSON `{"action": "start"}` atau
  tombol **START AVISO** di `/status`. Kalau kredensial kosong, dibalas
  400 dengan pesan jelas (bukan crash).
- **Stop:** `POST /aviso/control` JSON `{"action": "stop"}` atau tombol
  **STOP AVISO** di `/status`. Task yang sedang jalan diselesaikan
  dulu sampai titik cek berikutnya; thread keluar sendiri.
- **Proteksi token:** kalau `STATUS_TOKEN` di-set, `/aviso/control`
  butuh header `X-Status-Token` atau `?token=` yang sama (salah/tanpa
  token → 401). Kalau `STATUS_TOKEN` kosong, endpoint terbuka seperti
  `/` dan `/status` saat ini.
- **Form POST** (tombol di `/status`) me-redirect kembali ke `/status`
  (token query dipertahankan kalau halaman dibuka dengan `?token=`).
- **Satoshion tidak disentuh:** engine Satoshion jalan terus seperti
  biasa selama Aviso di-start/stop; satu-satunya yang dibagi adalah
  lock solver (solve captcha antre satu per satu, tidak pernah
  bersamaan).

### Kode PIN login Aviso (v4.1)

- **Kapan muncul:** Aviso mengirim kode PIN ke email akun saat login
  dari perangkat/IP baru — **walau 2FA mati** (ini cek terpisah dari
  2FA; terbukti 8 Des 2026 di akun user). PIN berlaku **1 jam**.
- **Yang terjadi di server:** engine masuk status
  `waiting_for_pin` dan **berhenti mencoba login** (tiap percobaan
  login mengirim PIN baru ke email, jadi jangan di-spam). Status ini
  tampil di `GET /` JSON (`aviso.status="waiting_for_pin"`,
  health `degraded` + banner **ADA MASALAH**) dan di kartu ENGINE
  AVISO di `/status` (ada formulir input PIN + tombol **KIRIM PIN**).
- **Cara kirim PIN — dari `/status`:** isi kode di formulir di kartu
  ENGINE AVISO, tekan **KIRIM PIN**. Kode benar → login lanjut dan
  engine mulai klaim. Kode salah → tetap menunggu + pesan error merah
  di kartu (kirim ulang dengan kode terbaru).
- **Cara kirim PIN — dari aplikasi / curl:** `POST /aviso/control`
  JSON `{"action": "pin", "code": "123456"}` (dilindungi STATUS_TOKEN
  sama seperti start/stop). Kalau engine tidak sedang menunggu PIN,
  dibalas 400.
- **Kode salah / PIN kedaluwarsa:** tekan **STOP** lalu **START**
  untuk login ulang (PIN baru dikirim ke email), lalu kirim kode
  terbaru.
- **PIN tidak pernah di-log** dan tidak pernah muncul di JSON/log
  manapun. Jangan bagikan kode PIN ke siapa pun.

### Yang tampil di status

- `GET /` JSON tambah field **`"aviso"`**: `{enabled, running, status,
  configured, username (disamarkan), balance_rub, total_verified_claims,
  total_verified_rub, verified_last_24h_rub, total_failed,
  consecutive_fails, backoff_cycle, backoff_until, last_claim,
  recent_log, health, issues, tasks, blocked_reason, pin_error}`.
  `status` bisa `"waiting_for_pin"` (v4.1 — butuh kode PIN dari user).
- Field **`health`** top-level mempertimbangkan **kedua** engine:
  `"degraded"` kalau ada blocked/failed di Satoshion ATAU Aviso.
- Halaman `/status` tambah kartu **ENGINE AVISO** (status, saldo RUB,
  klaim, task Surf/YouTube terakhir, log Aviso, tombol Start/Stop) dan
  banner **ADA MASALAH** ikut menampilkan masalah Aviso.

### Batas jujur (baca sebelum pakai)

- **Fingerprint palsu + solve captcha + "nonton" palsu = pelanggaran
  ToS aviso.bz.** Akun bisa di-ban dan saldo hilang. Ini risiko yang
  sama seperti script Termux aslinya — server tidak mengubahnya.
- **Bayaran per task pecahan rubel** (contoh di script: 0.03–0.05 RUB
  per tugas). WD minimum ~1–3 RUB via Payeer/WebMoney/kripto.
  Jangan harap cuan besar dari sini.
- **Referral hanya berlaku untuk akun baru** yang daftar lewat link
  `?r=cryptoretjeh`; akun lama tidak bisa diubah jadi referral.
- **Endpoint YouTube/Surfing dipetik dari script** (`bot.php`), bukan
  dari dokumentasi resmi aviso.bz. Kalau situs mengubah struktur
  halaman/endpoint, task jadi BLOCKED (bukan ditebak) sampai kode
  disesuaikan dengan bentuk baru yang teramati.
- **Klaim sungguhan Aviso belum pernah jalan dari server ini.**
  Yang terverifikasi: test mock 35 test + live run lokal dengan
  kredensial dummy (login dummy ditolak situs dengan pesan asli
  "Неверные данные - Логин(email)/пароль", membuktikan format
  request login diterima situs). Klaim pertama dengan kredensial
  asli adalah bukti yang menentukan.

## Engine Kronaz — bot #3 (Crane + Surfing + YouTube + Mining-Collect) — v4.2.0, 8 Des 2026

Engine ketiga di service yang sama (thread latar independen dari
Satoshion dan Aviso), untuk **kronaz.com** — situs PTC Rusia keluarga
Aviso ("Новый Букс KRONAZ"). Dibangun dari dua sumber: script PHP CLI
Termux `bot.php` v1 dan v2 (`KRONAZ-BOT-REFERENCE.php` /
`KRONAZ-BOT-REFERENCE-v2.php` di repo APK) **plus** discovery langsung
dari bundle JavaScript frontend kronaz.com (`*-ui.mjs`, `app.js`) —
dan di mana keduanya bertentangan, **frontend yang dipakai**
(contoh: script v2 melewati `/captcha/verify` dan mengirim
`captchaToken` mentah; frontend membuktikan alurnya prepare →
solve → **verify** → claim dengan captcha sebagai objek `{id}`).

### Cara kerja per jenis tugas

Urutan tiap siklus: **Bonus harian → Crane (kalau sudah waktunya) →
Surfing → YouTube → Mining → tidur 30–60 detik.** Kegagalan satu
jenis tidak menghentikan jenis lain dan tidak menambah
`consecutive_fails` utama (hanya login + Crane yang menambahnya).

| Jenis | Aturan |
|---|---|
| **Login** | POST `/api/auth/login` `{identifier, password}` (Referer `/login`) → user; cookies dipertahankan. Sesi diverifikasi lewat GET `/api/me` (saldo kopeck /100 = RUB, level). |
| **Referral** | Kunjungi `https://kronaz.com/?ref=13859` sebelum SETIAP login (hardcode `13859`). Login **tidak pernah diblokir** kalau kunjungan referral gagal. Di UI **tidak ada tulisan "referral"** (permintaan user) — kunjungan tetap jalan di belakang layar. Atribusi server tidak bisa diverifikasi dari client. |
| **Bonus harian** | POST `/api/experience/daily` 1x/hari (dari script). |
| **Crane** | GET `/api/crane` → tunggu cooldown (`last.next_at - now`) → POST `/api/crane/prepare {requestId}` → kalau challenge `required: true` dan tipe `turnstile`, solve via **Waryono** (`WARYONO_API_KEY`, `action:"crane_claim"`, `cData: nonce`, deadline 300 detik, poll tiap 3 detik, token valid ≥100 karakter) → POST `/api/crane/captcha/verify {requestId, captcha: {id, token}}` → POST `/api/crane/claim {requestId, captcha: {id}}` (objek, bukan token mentah). Kalau verify 404 (endpoint tidak ada) → fallback `captchaToken` gaya script v2. Kalau challenge `pictures`/`math`/`combined` → **BLOCKED dengan alasan spesifik, jangan ditebak** (solver Turnstile tidak bisa). Kalau `prepare` tidak required → claim langsung. **v4.3.1 — gate tidak lagi hard-block:** kalau `access.completed < access.required` ("Активация крана"), isi gate mentah dicatat ke log lalu klaim **tetap dicoba** — bukti 8 Des 2026: klaim manual user di situs berhasil padahal gate bilang 0/1 tugas (gate kemungkinan menghitung tugas Jobs, bukan klaim Crane). LOCKED hanya kalau server **menolak klaim** dengan error aktivasi (pesan mengandung aktivasi/access/Активация/tugas) — lalu cek ulang 10 menit lagi, bukan spam retry. → tunggu sampai `flight.land` (lenient: land detik dikali 1000, string aneh → default 2 dtk) → POST `/api/crane/finish {claimId}` (coba sampai 4x; "ещё продолжается"/"Падение" = masih jatuh, **error/transport/HTTP-error juga di-retry 4x**, jeda 0,7 dtk) → verifikasi via GET `/api/crane` (klaim terakhir id == claimId DAN reward > 0) + **delta saldo ≥ reward**. **Finish gagal tidak pernah dihitung sukses** (juga tidak menaikkan counter klaim terverifikasi). Cooldown sesudah ronde = cooldown crane + acak 13–18 detik. Tidak ada batas klaim (loop selamanya). Keep-alive ringan GET `/api/me` tiap 90 detik saat menunggu lama. |
| **Surfing** | GET `/api/surfing/` (daftar kampanye) → POST `/api/surfing/start {id}` → `{id, left, openUrl}` → **GET openUrl** (server bisa menolak kalau URL tidak pernah dimuat) → heartbeat POST `/api/surfing/pulse {id, windowOpen, visibleAway}` **tiap 2 detik** sampai timer habis (state != `active` = view batal → POST `/api/surfing/cancel`, tanpa claim) → POST `/api/surfing/claim {id}` → `{reward}` → verifikasi via delta saldo. Tanpa captcha. |
| **YouTube** | GET `/api/youtube/` → POST `/api/youtube/start {id}` → `{id, left, openUrl}` → GET openUrl → tunggu timer. **TIDAK ADA endpoint klaim** di frontend (jangan karang `/youtube/claim`) — server kemungkinan mengkredit otomatis setelah timer. Verifikasi hanya via delta saldo; kalau tidak ada kredit → **belum terverifikasi, bukan sukses**. Tanpa captcha; frontend tidak me-embed player YouTube (video dibuka di popup). |
| **Mining — Collect saja** | GET `/api/mining` tiap 30 menit → `{machines[], round, balances, room, config, enabled, preview}`. Collect hanya mesin **TERPASANG** (`x !== null`) dengan blok ≥ **0,01** (blok = min(capacity, chargeUnits + elapsedJam × power); elapsedJam = (nowServer − data.now)/3600000): POST `/api/mining/action {"action":"collect","id":<machineId>,"requestId":"<uuid-v4>"}` → respons = state mining lengkap yang baru. Verifikasi dari respons: chargeUnits mesin kembali ≈ 0 **DAN** `round.collected` bertambah. **Collect TIDAK langsung menambah saldo RUB** — collect hanya memindahkan blok ke hitungan ronde; RUB masuk OTOMATIS saat settlement ronde (00:00 dan 12:00 MSK) berdasarkan share = blok user / total blok. Yang dilaporkan: blok terkumpul + share % + estimasi RUB ronde berjalan (`round.estimate`) + waktu settlement berikutnya (`round.ends`). **Jangan pernah** laporkan "RUB didapat" per collect. Interval harus < ~3 jam (`config.storageHours` = 3 jam; kalau penuh, akumulasi BERHENTI dan produksi terbuang). Tanpa captcha, tanpa prepare, tanpa timer, tanpa cooldown collect. **Aksi lain (buy/place/store/upgrade/expand/decor) TIDAK diimplementasikan** — beli miner = transaksi, butuh persetujuan user per aksi. Syarat awal: minimal SATU mesin terpasang; room awal + satu mesin gratis tapi harus dipasang di sel sekali secara manual — kalau tidak ada mesin terpasang, engine melapor jelas "tidak ada mesin terpasang — pasang mesin gratis/beli di situs dulu", bukan spam collect kosong. `enabled === false` → "mining ditutup sementara"; `preview === true` (mode tes, bukan rubel asli) → engine **MENOLAK** jalan. Respons 428 = email belum dikonfirmasi → dilaporkan sebagai alasan spesifik itu. |
| **Mining — Claim langsung** | Setelah ronde berakhir (`round.ends` lewat), cek `history[]`: kalau ada entri `claimed === null` (reward tertahan belum dikreditkan), panggil **SATU KALI** POST `/api/mining/action {"action":"claim","requestId":"<uuid-v4>"}` (tanpa id ronde — persis frontend) dan verifikasi via **delta saldo** (GET `/api/me` sebelum vs sesudah). Kalau delta naik sebesar amount → claim **TERBUKTI** bekerja, dilaporkan "klaim langsung ke saldo". Kalau claim tidak berpengaruh / error / tidak ada entri tertahan → dilaporkan jujur bahwa settlement otomatis 12 jam adalah timing situs dan tidak bisa dipaksa; engine tetap mengandalkan settlement otomatis. **Jangan laporkan "RUB didapat" dari claim tanpa bukti delta saldo.** (Efek claim belum terbukti sampai ada reward tertahan sungguhan yang diklaim dan delta-nya terverifikasi.) |
| **Captcha (Turnstile)** | Solve via **Waryono** (`WARYONO_API_KEY`) memakai `SOLVER_LOCK` bersama — solve tidak pernah bersamaan dengan Aviso. Error solver diklasifikasi: **fatal** (key tidak diisi/tidak valid, saldo tidak cukup, method tidak dikenali) → engine berhenti dengan pesan; **rate limit/cooldown/slot penuh** → tunggu 60 detik lalu retry; unsolvable/timeout → retry (maks 3x). Kalau `WARYONO_API_KEY` kosong dan prepare required → engine **pause di state menunggu** dengan alasan jelas "WARYONO_API_KEY belum diisi" (bukan BLOCKED terminal, bukan retry tanpa henti, bukan tebak). **Jangan pakai `SOLVER_API_KEY` Skipcha untuk Waryono.** Token divalidasi seperti script v2 (strip `OK|`, panjang ≥100, charset `[A-Za-z0-9._~+/=-]+`, tidak diawali `ERROR|CAPCHA|WRONG|OK|INTERNAL`). |
| **2FA / PIN** | Seperti Aviso v4.1: tantangan login PIN/2FA → engine masuk state **`waiting_for_pin`** (BUKAN blocked terminal): engine **berhenti mencoba login** sampai user mengirim kode lewat formulir di `/status` atau `POST /kronaz/control {"action": "pin", "code": "..."}`. Kode salah → tetap menunggu + pesan error, tanpa retry otomatis. PIN **TIDAK PERNAH** ditulis ke log/JSON. |
| **Verifikasi reward (RUB, desimal)** | Saldo dari GET `/api/me` (kopeck /100), sebelum vs sesudah tiap task. VERIFIED hanya kalau delta saldo ≥ reward (epsilon kecil); reward 0 bukan pemasukan; saldo tidak terbaca → UNVERIFIED. Kalau bacaan sesudah klaim belum menunjukkan delta, saldo dibaca ulang dari GET `/api/me` baru (maks 2x, jeda 2 detik) sebelum UNVERIFIED. Reward Crane mikro-RUB (/1.000.000). |
| **Tidak dikenali = tidak ada POST** | Halaman/payload tidak dikenali → task BLOCKED dengan alasan spesifik. Endpoint tidak ditebak. |

### Yang TIDAK didukung (jujur, tampil di JSON + /status)

| Jenis | Alasan |
|---|---|
| **Letters** | GET `/api/letters/`; POST `/api/letters/read {id}` → `{id, choices[], url, ...}`; POST `/api/letters/answer {token, choice}` — harus **BACA isi surat lalu jawab soal pilihan ganda dengan benar** (jawaban salah = error, harus ulang); tidak ada endpoint klaim (kemungkinan kredit otomatis setelah timer). Otomasi butuh pemahaman bacaan (non-deterministik) → tidak diimplementasikan sebagai klaim otomatis. |
| **Tasks / Jobs** | GET `/api/jobs/list`, `/api/jobs/detail?id=`, POST `/api/jobs/start {id, requestId}` (buka situs advertiser), POST `/api/jobs/upload {id, image}` (bukti screenshot maks 3×3MB), keputusan approve/reject oleh advertiser (review manusia). Tiap tugas = kerja manual berbeda di situs pihak ketiga + laporan + screenshot + review manusia → **tidak ada jalan HTTP deterministik**. |
| **Tap** | Tidak ada endpoint Tap (nol referensi "tap" di semua JS/HTML; `/tap` → 404). Kartu "Tap" memakai gambar crane — **Tap = game Crane**. Jangan buat endpoint Tap. |

### Start / Stop ("mode aman")

- **Default STOPPED.** Env `KRONAZ_ENABLED=0` (default): setelah deploy
  atau reboot, engine Kronaz tidak jalan sampai ditekan Start.
  `KRONAZ_ENABLED=1` = auto-start (tidak disarankan kalau belum yakin
  kredensial benar).
- **Start:** `POST /kronaz/control` JSON `{"action": "start"}` atau
  tombol **START KRONAZ** di `/status`. Kalau kredensial kosong, dibalas
  400 dengan pesan jelas (bukan crash).
- **Stop:** `POST /kronaz/control` JSON `{"action": "stop"}` atau tombol
  **STOP KRONAZ** di `/status`. Task yang sedang jalan diselesaikan
  dulu sampai titik cek berikutnya; thread keluar sendiri.
- **Proteksi token:** kalau `STATUS_TOKEN` di-set, `/kronaz/control`
  butuh header `X-Status-Token` atau `?token=` yang sama (salah/tanpa
  token → 401). Kalau `STATUS_TOKEN` kosong, endpoint terbuka seperti
  `/` dan `/status` saat ini.
- **Form POST** (tombol di `/status`) me-redirect kembali ke `/status`
  (token query dipertahankan kalau halaman dibuka dengan `?token=`).
- **Satoshion dan Aviso tidak disentuh:** engine lain jalan terus
  seperti biasa selama Kronaz di-start/stop; satu-satunya yang dibagi
  adalah lock solver (solve captcha antre satu per satu).

### Yang tampil di status

- `GET /` JSON tambah field **`"kronaz"`**: `{enabled, running, status,
  configured, username (disamarkan), balance_rub, total_verified_claims,
  total_verified_rub, verified_last_24h_rub, total_failed,
  consecutive_fails, backoff_cycle, backoff_until, last_claim,
  recent_log, health, issues, tasks, blocked_reason, pin_error,
  waiting_reason, blocked_task, mining_info, unsupported}`.
  `tasks` berisi per jenis (`bonus`, `crane`, `surfing`, `youtube`,
  `mining`, `mining_claim`) dengan status + klaim terverifikasi per
  jenis; `unsupported` berisi `{letters, jobs, tap}` dengan alasan.
  `status` bisa `"waiting_for_pin"` (butuh kode PIN) atau
  `"waiting"` (mis. menunggu `WARYONO_API_KEY`).
- Field **`health`** top-level mempertimbangkan **ketiga** engine
  (saat v4.2; sejak v4.3 **keempat** engine — tambah SeoFast; sejak
  v4.4.0 **kelima** engine — tambah WMRFast):
  `"degraded"` kalau ada blocked/failed di Satoshion, Aviso, ATAU
  Kronaz. `version` saat v4.2 adalah `"4.2.0"` (sekarang `"4.4.4"`,
  lihat bagian Engine SeoFast dan perbaikan Crane v4.3.1 di atas).
- Halaman `/status` tambah kartu **ENGINE KRONAZ** (status, saldo RUB,
  klaim, rincian per jenis tugas + baris TIDAK DIDUKUNG untuk
  Letters/Jobs/Tap, info Mining (blok, share %, estimasi RUB, waktu
  settlement), log Kronaz, tombol Start/Stop + formulir PIN saat
  menunggu) dan banner **ADA MASALAH** ikut menampilkan masalah Kronaz.

### Batas jujur (baca sebelum pakai)

- **Solve captcha + "nonton" palsu + fingerprint = pelanggaran ToS
  kronaz.com.** Akun bisa di-ban dan saldo hilang. Ini risiko yang
  sama seperti script Termux aslinya — server tidak mengubahnya.
- **Bayaran per task pecahan rubel** (Crane mikro-RUB, Surfing/
  YouTube pecahan rubel). Jangan harap cuan besar dari sini.
- **Referral hanya berlaku untuk akun baru** yang daftar lewat link
  `?ref=13859`; akun lama tidak bisa diubah jadi referral. Di UI
  tidak ada tulisan "referral".
- **Endpoint dipetik dari script + bundle JS frontend**, bukan dari
  dokumentasi resmi kronaz.com. Kalau situs mengubah struktur/
  endpoint, task jadi BLOCKED (bukan ditebak) sampai kode disesuaikan
  dengan bentuk baru yang teramati.
- **Klaim sungguhan Kronaz belum pernah jalan dari server ini.**
  Yang terverifikasi: test mock 69 test Kronaz + live run lokal
  dengan kredensial dummy. Klaim pertama dengan kredensial asli
  adalah bukti yang menentukan — terutama Crane (alur verify vs
  captchaToken), kredit otomatis YouTube, dan efek claim Mining.
- **Mining Collect tidak menambah RUB langsung** — RUB masuk saat
  settlement ronde (00:00/12:00 MSK). Jangan salah baca angka blok
  sebagai RUB.
- **Verifier kopeck (v4.3.5)** — klaim Crane 8 Des 2026 16:51 WIB
  (reward 0,020028 RUB, saldo 0,31 → 0,33) sempat divonis UNVERIFIED
  karena verifier lama menuntut delta >= 0,020027999 (ambang float
  `reported - 1e-9`), padahal situs mengkredit reward mikro-RUB
  sebagai kopeck utuh (0,02). Sejak v4.3.5, Kronaz + Aviso
  memverifikasi dalam kopeck bulat (`floor(reported*100)` vs
  delta kopeck, minimal 1 kopeck) lewat parameter `decimals=2` di
  `verify_reward` / `verify_task_reward` / `_balance_delta_sufficient` /
  `reread_balance_after`. Satoshion (sats 4 desimal) tidak diubah.

## Engine SeoFast — bot #4 (Surfing + Surat + Transitions + YouTube) — v4.3.0, 8 Des 2026

Engine keempat di service yang sama (thread latar independen dari
Satoshion, Aviso, dan Kronaz), untuk **seo-fast.bz** — situs PTC
Rusia (satu keluarga dengan Aviso/Kronaz, tapi situs + endpoint
berbeda). Dibangun dari **JS frontend publik** seo-fast.bz
(`js/login.js`, `js/head.js`, `js/work_jump_youtube.js`, plus
`js/online.js` untuk fingerprint login) — investigasi endpoint ada
di `/tmp/seofast-inv/REPORT.md`. **Bukan dari /webapp/**: halaman
`/webapp/` mengembalikan 403 "hanya dari aplikasi" dan butuh header
`X-App-Token` yang cara hitungnya tidak ditemukan di strings APK —
jadi engine ini memakai **jalur desktop**, bukan webapp/APK.

### Cara kerja per jenis tugas

Urutan tiap siklus: **baca daftar kerja → Surfing → Surat →
Transitions → YouTube → tidur 30–60 detik.** Daftar tugas dibaca
dari halaman kerja tiap siklus (`/work_surfing` berisi baris
Surfing DAN Transitions, `/work_mails`, `/work_youtube`).
Kegagalan satu jenis tidak menghentikan jenis lain dan tidak
menambah `consecutive_fails` utama (hanya login yang menambahnya).

| Jenis | Aturan |
|---|---|
| **Login** | GET `/login` dulu untuk mengambil token `l_entrance` (inline `<script>`: `var l_entrance = $.trim('...')`) — token ini **berubah tiap muat halaman, JANGAN hardcode** — plus `val_entrance` (evercookie `entrance`). Lalu POST `ajax/ajax_login.php` `{sf: l_entrance, logusername, logpassword, entrance_session, capcha_mat, info_monitor, cashe_pl, video_gpu, c_choice: 2, captcha}` (persis `login('1')` di `login.js`). **Sukses kalau respons body persis `'0'`**, lalu verifikasi sesi lewat GET `/` (ada tautan `Выход`). Kalau respons kosong / bukan `'0'` → login gagal (pesan error situs ditampilkan). Situs terbukti menjawab login gagal **~25 detik dengan HTTP 200 body kosong** (tarpit — teramati 8 Des 2026 via curl), jadi timeout POST login di-set **45 detik** (bukan 25). Kalau halaman `/login` menampilkan widget SmartCaptcha (`<div id='captcha-container'>`) → **BLOCKED dengan alasan spesifik** (lihat baris Captcha). |
| **Saldo** | **v4.3.7 — parse HTML homepage login** (`SeoFastClient.parse_homepage_balance`): saldo server-rendered di sidebar ("Основной счёт 78.4416 Рублей", teramati live di browser login 8 Des 2026 17:08 WIB, akun nealzzcr). `fetch_balance(html_text=None)`: html diberikan → parse itu; None → GET `/` segar → fallback GET `/mystat` → fallback GET `/payment_user`, berhenti di halaman pertama yang menghasilkan angka valid; sebelum parse tiap halaman cek "Выход" (sesi mati → `None`, run_loop relog). Jangkar HANYA "Основной счёт" (toleran ё/е) — "Рекламный счёт" (akun iklan, 0 RUB) tidak pernah dicocokkan; digit terpisah di elemen ("78." + "4416") tetap terbaca via `parse_rub`; rating TIDAK jadi syarat. **infoall.php DITINGGALKAN** — live menjawab HTML menu walau sudah 2x diperbaiki (v4.3.3 body-form, v4.3.6 empty-body) dan premis definisi `renew_balance_rating` tidak dapat direproduksi (ronde v4.3.7). `parse_infoall_balance` dipertahankan sebagai kode/test dokumentasi saja. Kalau saldo tidak terbaca → `None` + log spesifik (halaman mana, "Выход" ada/tidak, jendela di sekitar label), bukan "tidak terbaca" generik. Satuan **RUB desimal** (format Rusia: `0.03`, `1.000`, `1,5`, `1 234,56` — parser `parse_rub`). **S1 MASIH BLOKIR sampai saldo live terbaca angka aslinya.** |
| **Surfing** | Baris daftar dikenali dari `start_surfing_go('id')` (+ harga `0.03 руб.` + timer `60 сек.` di baris yang sama) → POST `/site_surfing/ajax/ajax_surfing_all.php` `{sf: viewing_surfing, id}` → `{success, button}` dengan URL advertiser → **GET URL advertiser** (server bisa menolak kredit kalau URL tidak pernah dimuat) → tunggu timer **10–60 detik** (dari baris daftar; default 60 kalau tidak tertulis) → verifikasi via **delta saldo**. **TIDAK ADA endpoint klaim**: `test_pay` di `start_surfing_result` **DICOMMENT-OUT** di frontend — kredit kemungkinan server-side saat visit. Kalau tidak ada kredit setelah timer → **belum terverifikasi, bukan sukses**. Penolakan start oleh server (mis. `{"success": false, "error": true, "text": "Что-то пошло не так [1]"}` — teramati live 8 Des 2026, Surfing #335388) ditampilkan **apa adanya**; request start terverifikasi identik dengan `head.js` (fetch ulang 8 Des 2026), jadi penolakan itu keputusan server, bukan request salah format. |
| **Surat** | Baris daftar dari `start_mails_go('id')` → POST `/site_mails/ajax/ajax_mails_all.php` `{sf: viewing_mails, id}` → `{success, button}` → tunggu 3 detik → verifikasi via delta saldo. **TIDAK ADA panggilan klaim** (frontend hanya tampil "Спасибо за просмотр") — kredit tampaknya saat baca. Paling sederhana. |
| **Transitions** | Baris daftar dari `start_transitions('id')` (satu halaman dengan Surfing) → POST `viewing_transitions.php` `{sf: start_transitions, id}` → `{success, button}` → GET URL → tunggu timer → klaim POST `/site_transitions/ajax/ajax_transitions_all.php` `{sf: test_pay, id}` → **`data == '0'` = DIBAYAR (logika terbalik, hati-hati)** → tetap verifikasi via delta saldo. |
| **YouTube** | Baris daftar dari `func_js['go-jump']('elem', 'id', time, 'hash', 'type')` — **`hash` WAJIB ada** (tanpa hash, klaim tidak bisa dipanggil dan task dilewati, bukan ditebak) → POST `/site_youtube/ajax/ajax_youtube_nobd.php` `{sf: start_youtube_view_y, id, hash, go-jump: true, type_viev}` → `{success, url, hash}` → GET `r.url` → tunggu timer → klaim POST `/statica/ajax/ajax-youtube-external.php` `{hash}` → `result == 'success'` → verifikasi via delta saldo. Hash klaim memakai **hash dari respons start** (bisa berbeda dari hash daftar). Cek "window tertutup" di frontend DICOMMENT-OUT — tidak dipakai. |
| **Captcha (Yandex SmartCaptcha)** | Situs memakai **Yandex SmartCaptcha** (sitekey `4uJL8Ux12Ai5TFZtPamOIgL4evbtTq93Veqo1wnv` di `/login`) + fingerprint cookie (`Fingerprint2` / FingerprintJS → cookie `fingerprint` / `_buzz_fpc_`). **Waryono HANYA bisa Turnstile/hCaptcha** — SmartCaptcha **TIDAK BISA** di-solve Waryono, dan `WARYONO_API_KEY` **TIDAK dipakai** engine ini. Kalau captcha muncul (di login, daftar, start, atau klaim) → engine **BLOCKED dengan alasan spesifik** ("Yandex SmartCaptcha tidak bisa di-solve Waryono"), loop berhenti, user selesaikan captcha di situs lalu tekan Start lagi. **Jangan ditebak, jangan pura-pura sukses.** |
| **PIN / 2FA** | **TIDAK ADA alur PIN di SeoFast** (login hanya email+password; tantangan yang ada adalah SmartCaptcha). `POST /seofast/control {"action": "pin"}` dibalas **400** dengan penjelasan itu — bukan pura-pura diproses. |
| **Verifikasi reward (RUB, desimal)** | Saldo dari parse HTML homepage (GET `/` segar) sebelum vs sesudah tiap task. VERIFIED hanya kalau delta saldo ≥ reward (epsilon kecil); reward 0 bukan pemasukan; saldo tidak terbaca → UNVERIFIED. Kalau bacaan sesudah task belum menunjukkan delta, saldo dibaca ulang dari GET `/` baru (maks 2x, jeda 2 detik) sebelum UNVERIFIED. |
| **Tidak dikenali = tidak ada POST** | Halaman/payload tidak dikenali → task BLOCKED/failed dengan alasan spesifik. Endpoint tidak ditebak. |

### Yang TIDAK didukung (jujur, tampil di JSON + /status)

| Jenis | Alasan |
|---|---|
| **Tests** | Start `POST ajax/ajax_tests.php {sf: test_interval, id}` lalu jawab soal (`POST ajax/ajax_task.php {sf: otvettask, ...}`) — harus **baca soal lalu jawab dengan benar**; otomasi butuh pemahaman bacaan (non-deterministik). |
| **Tasks** | Tiap tugas = kerja manual berbeda di situs advertiser + laporan + screenshot bukti + review manusia oleh advertiser → **tidak ada jalan HTTP deterministik**. |
| **VK / Telegram / TikTok / Twitter** | Aksinya (subscribe/like/repost) terjadi di jejaring sosial itu sendiri dan server kemungkinan memverifikasi via API sosial/akun terhubung — klaim HTTP saja kemungkinan gagal tanpa aksi nyata. |

### Start / Stop ("mode aman")

- **Default STOPPED.** Env `SEOFAST_ENABLED=0` (default): setelah deploy
  atau reboot, engine SeoFast tidak jalan sampai ditekan Start.
  `SEOFAST_ENABLED=1` = auto-start (tidak disarankan kalau belum yakin
  kredensial benar).
- **Start:** `POST /seofast/control` JSON `{"action": "start"}` atau
  tombol **START SEOFAST** di `/status`. Kalau kredensial kosong, dibalas
  400 dengan pesan jelas (bukan crash).
- **Stop:** `POST /seofast/control` JSON `{"action": "stop"}` atau tombol
  **STOP SEOFAST** di `/status`. Task yang sedang jalan diselesaikan
  dulu sampai titik cek berikutnya; thread keluar sendiri.
- **Proteksi token:** kalau `STATUS_TOKEN` di-set, `/seofast/control`
  butuh header `X-Status-Token` atau `?token=` yang sama (salah/tanpa
  token → 401). Kalau `STATUS_TOKEN` kosong, endpoint terbuka seperti
  `/` dan `/status` saat ini.
- **Form POST** (tombol di `/status`) me-redirect kembali ke `/status`
  (token query dipertahankan kalau halaman dibuka dengan `?token=`).
- **Satoshion, Aviso, dan Kronaz tidak disentuh:** engine lain jalan
  terus seperti biasa selama SeoFast di-start/stop.

### Yang tampil di status

- `GET /` JSON tambah field **`"seofast"`**: `{enabled, running, status,
  configured, username (disamarkan), balance_rub, total_verified_claims,
  total_verified_rub, verified_last_24h_rub, total_failed,
  consecutive_fails, backoff_cycle, backoff_until, last_claim,
  recent_log, health, issues, tasks, blocked_reason, blocked_task,
  unsupported}`. `tasks` berisi per jenis (`surfing`, `mails`,
  `transitions`, `youtube`) dengan status + klaim terverifikasi per
  jenis; `unsupported` berisi `{tests, tasks, social}` dengan alasan.
  `status` bisa `"blocked"` (Yandex SmartCaptcha).
- Field **`health`** top-level mempertimbangkan **kelima** engine:
  `"degraded"` kalau ada blocked/failed di Satoshion, Aviso, Kronaz,
  SeoFast, ATAU WMRFast. `version` sekarang `"4.4.4"`.
- Halaman `/status` tambah kartu **ENGINE SEOFAST** (status, saldo RUB,
  klaim, rincian per jenis tugas + baris TIDAK DIDUKUNG untuk
  Tests/Tasks/VK-Telegram-TikTok, log SeoFast, tombol Start/Stop
  — **tanpa formulir PIN**) dan banner **ADA MASALAH** ikut
  menampilkan masalah SeoFast.

### Batas jujur (baca sebelum pakai)

- **Solve captcha + "nonton" palsu + fingerprint = pelanggaran ToS
  seo-fast.bz.** Akun bisa di-ban dan saldo hilang. Ini risiko yang
  sama seperti bot HTTP Aviso/Kronaz — server tidak mengubahnya.
- **Bayaran per task pecahan rubel** (Surfing/Surat/Transitions/
  YouTube pecahan rubel). Jangan harap cuan besar dari sini.
- **Endpoint dipetik dari JS frontend publik**, bukan dari dokumentasi
  resmi seo-fast.bz. Kalau situs mengubah struktur/endpoint, task
  jadi BLOCKED (bukan ditebak) sampai kode disesuaikan dengan bentuk
  baru yang teramati.
- **Klaim sungguhan SeoFast belum pernah jalan dari server ini.**
  Yang terverifikasi: test mock 51 test SeoFast + live run lokal
  dengan kredensial dummy (login dummy ditolak situs: respons kosong
  HTTP 200 setelah ~25 detik — membuktikan request login sampai ke
  situs dengan format yang diterima, tapi BUKAN bukti login berhasil).
  Klaim pertama dengan kredensial asli adalah bukti yang menentukan
  — terutama apakah Surfing/YouTube benar-benar dibayar tanpa
  membuka URL/video (kredit server-side), dan apakah SmartCaptcha
  muncul saat login dari IP server.
- **Kunjungan pra-login SeoFast (v4.3.2)** — sebelum SETIAP login,
  engine GET link pendaftaran `https://seo-fast.ru/?r=3212676`
  (kode `3212676`, dari user 8 Des 2026 15:16 WIB; situs asli
  terverifikasi) — sama seperti Satoshion/Aviso/Kronaz. Gagal
  (HTTP bukan 2xx / transport) tidak memblokir login. Atribusi
  server tidak bisa diverifikasi dari client.
- **Dead-task SeoFast (v4.3.4)** — task yang start-nya ditolak server
  (JSON `{success:false}`, mis. Surfing #335388) ditandai MATI
  (`dead_tasks`, tampil di snapshot + health issue dengan `first_seen`)
  dan dilewati sampai TTL 24 jam / hilang dari daftar 3 siklus
  berturut-turut; pass tanpa verifikasi + task mati → jeda 10 menit
  (bukan 30–60 detik); semua task mati → status `empty` ("semua task
  ditolak server"), bukan `failed`. S1 saldo **BLOKIR**: definisi
  `renew_balance_rating` tidak ditemukan di JS publik — `fetch_balance`
  tidak diubah.

## Engine WMRFast — bot #5 (YouTube + Transitions) — v4.4.0, 8 Des 2026

Engine kelima di service yang sama (thread latar independen dari
Satoshion, Aviso, Kronaz, dan SeoFast), untuk **wmrfast.com** — situs
PTC Rusia (satu keluarga dengan Aviso/Kronaz/SeoFast, tapi situs +
endpoint berbeda). Dibangun dari **script bot.py** (924 baris, dari
user 8 Des 2026 20:31 WIB, file `Wmrfast_117_lfcp.zip`) — BUKAN dari
JS frontend publik. **v4.4.0 adalah fitur bot #5 baru, BUKAN
kelanjutan ronde investigasi v4.3.9 yang dibatalkan** (nomor itu
tidak dipakai di sini).

**Docker + Tesseract lokal v4.4.2 (integrasi penuh, menggantikan
probe v4.4.1):** captcha login di-solve DI SERVER pakai Tesseract
5.3 lokal — `Dockerfile` di root (python:3.12-slim-bookworm + apt
`tesseract-ocr` + pip `opencv-python-headless` + `pytesseract`;
Railway auto-detect memakai Dockerfile di root, docs resmi).
`solve_captcha_tesseract()` porting persis `solve_captcha` script:
channel biru → resize 4x INTER_CUBIC → threshold Otsu → padding
putih 20px → loop PSM (7, 8, 6) whitelist `0123456789`; hasil
HARUS persis 5 digit (`^\d{5}$`) sebelum POST `login_ajax.php`
(hash1/hash2/cap/username/password/response="123") + `login.php`;
gagal baca → captcha baru, maks 5x/siklus login, lalu MENUNGGU
CAPTCHA. Nilai kode captcha TIDAK PERNAH ditulis ke log —
diagnostik hanya ukuran byte + dimensi + jumlah digit per PSM.
Kalau Tesseract tidak tersedia di image, login berhenti di
MENUNGGU CAPTCHA dengan alasan jelas.

> **ROLLBACK v4.4.4 ke Railpack (8 Des 2026 ~23:26 WIB):** Docker
> GAGAL total — deployment baru v4.4.3 bahkan tidak pernah dimulai
> (deployment ID tetap 87d54b20 dari 23:09 WIB; error `'$PORT'`
> terus muncul sampai 23:20:40 WIB, 99 error; dugaan: Railway
> meng-override CMD Docker dengan start command lama yang
> tersimpan). `Dockerfile` + `entrypoint.sh` DIHAPUS, Railway
> kembali memakai Railpack. Konsekuensi JUJUR: **Tesseract TIDAK
> tersedia di Railpack — WMRFast server kembali MENUNGGU CAPTCHA**
> seperti v4.4.0/v4.4.1 (bukan kegagalan baru). Kode OCR
> (`solve_captcha_tesseract`, lazy import) TETAP ADA di `server.py`
> supaya bisa dipakai lagi kalau suatu saat pindah ke Docker yang
> benar; tanpa cv2 ia mengembalikan `available=False` dan server
> TIDAK crash.

### Cara kerja per jenis tugas

| Jenis | Alur (porting bot.py) |
|---|---|
| **Login** | Kunjungan pra-login GET `https://wmrfast.com/?r=2367798` (kode `2367798`, dari user 8 Des 2026 20:40 WIB) sebelum SETIAP login — gagal tidak memblokir login. Lalu GET `/` (ambil `hash1`/`hash2` + `x-csrf-token1/time1`) → GET `newcaptcha2.php` → **solve OCR lokal Tesseract** (v4.4.2, Docker; **v4.4.4 rollback ke Railpack: Tesseract TIDAK tersedia, login berhenti di MENUNGGU CAPTCHA**) → POST `login_ajax.php` → POST `login.php` (atau MENUNGGU OTP kalau subnet baru). Sesi yang masih hidup dipakai ulang lewat GET `/` dulu (`ensure_login`). Login max 5 percobaan seperti script. |
| **Saldo** | `#osn_money` di HTML beranda (`WmrfastClient.extract_balance`, regex — tanpa BeautifulSoup) + fallback regex mentah. Satuan **RUB desimal** (format Rusia: `12.34`, `1 234,56` — parser `parse_rub`). Saldo tidak terbaca → `None` + log spesifik, klaim jadi UNVERIFIED. |
| **YouTube** | GET `serfing_ytn.php` → baris `goyt(id, timestamp, 'hash')` + harga/durasi `clickprice` → POST `ajax_vyt.php` `{load_video: 1, id, time, hash, scrt}` → respons `ok\|-\|wait\|-\|vid\|-\|...\|-\|claim_id\|-\|yhash\|-\|yhash2\|-\|tit_time` → tunggu `timer x1,3 + 2` detik (dibatasi 300 detik) → klaim POST `ajax_vyt132.php` `{check_yt_new: 1, id, hash, hash2, time, video, timer, vss: 2, ct, dur}` dengan Referer/Origin `https://bestnetvideo1.blogspot.com/` → `+X руб` = angka kredit, `зачислена` tanpa angka = reward daftar → verifikasi via **delta saldo**. Tanpa nonton video nyata (sesuai script). |
| **Transitions** | GET `serfingnew.php` → baris `view_sitesnew.php` + atribut `timer` → GET `view_sitesnew.php` (cookie `viewserf = task_id`; hash/sid dari `localStorage.setItem`, fallback query `hh`/`h`) → tunggu `timer + 3` detik (dibatasi 300 detik) → klaim POST `check_serf_new.php` `{hash, sid, mt}` dengan token `mt` = telemetri JSON di-XOR key `'k29as8D!qP'` + Base64 (`generate_mt_token`) → `ok\|earned` = dibayar, `no4` = terlalu cepat → verifikasi via **delta saldo**. |
| **Siklus** | YouTube lalu Transitions (diurutkan durasi terpendek dulu), jeda 2–4 detik antar tugas, lalu cooldown **1–1,5 jam** sebelum siklus berikut (seperti script). Sesi mati di tengah → login ulang. |

### Yang tampil di status

- `GET /` JSON tambah field **`"wmrfast"`**: `{enabled, running, status,
  configured, username (disamarkan), balance_rub, total_verified_claims,
  total_verified_rub, verified_last_24h_rub, total_failed,
  consecutive_fails, backoff_cycle, backoff_until, last_claim,
  recent_log, health, issues, tasks, blocked_reason, blocked_task,
  unsupported}`. `tasks` berisi per jenis (`youtube`, `website`) dengan
  status + klaim terverifikasi per jenis; `unsupported` berisi
  `{withdraw, referral}` dengan alasan. `status` bisa `"blocked"`
  (MENUNGGU CAPTCHA / MENUNGGU OTP).
- Field **`health`** top-level mempertimbangkan **kelima** engine:
  `"degraded"` kalau ada blocked/failed di Satoshion, Aviso, Kronaz,
  SeoFast, ATAU WMRFast. `version` sekarang `"4.4.4"`.
- Halaman `/status` tambah kartu **ENGINE WMRFAST** (status, saldo RUB,
  klaim, rincian per jenis tugas + baris TIDAK DIDUKUNG untuk
  Withdraw/Referral, log WMRFast, tombol Start/Stop — **tanpa formulir
  PIN/OTP**) dan banner **ADA MASALAH** ikut menampilkan masalah
  WMRFast. `POST /wmrfast/control` menerima `start`/`stop`; action
  `pin`/`otp` dibalas 400 dengan penjelasan (tidak ada alur PIN, dan
  OTP tidak bisa di-submit karena login berhenti di captcha dulu).

### Batas jujur (baca sebelum pakai)

- **MENUNGGU CAPTCHA — OCR lokal gagal baca / Tesseract tidak
  tersedia.** v4.4.2 sempat memakai Tesseract lokal (Docker +
  tesseract-ocr 5.3, porting persis script Termux) — tapi Docker
  GAGAL deploy dan di-rollback ke Railpack (v4.4.4), jadi di
  Railpack Tesseract TIDAK tersedia dan login berhenti di
  MENUNGGU CAPTCHA dengan alasan jelas. Kalau OCR tersedia dan
  gagal baca 5x, engine berhenti di `blocked` dengan alasan
  `MENUNGGU CAPTCHA` sebelum `login_ajax.php` sempat dipanggil —
  captcha TIDAK PERNAH ditebak. Kalau image server tanpa Tesseract
  (mis. deploy Railpack), login berhenti di MENUNGGU CAPTCHA dengan
  alasan jelas. **Klaim nyata WMRFast belum pernah jalan dari server
  ini** — butuh bukti live (dulu: pasca-deploy v4.4.2; sekarang:
  butuh jalur captcha yang jalan di Railpack atau Docker yang benar).
  Yang terverifikasi: test mock 57 test WMRFast (login OCR lokal,
  parse saldo `#osn_money`, token `mt`, klaim YouTube +
  Transitions + verifikasi delta).
- **MENUNGGU OTP — subnet baru.** Kalau IP/subnet server baru, situs
  meminta OTP email (`ajax_user3.php` + `ajax.php check_vhod`,
  frasa `с данной подсети` / `выслан код для входа`). Parser
  parameter OTP diimplementasikan + dites (`parse_subnet_otp_params`),
  tapi OTP **tidak bisa teramati sebelum captcha teratasi** — engine
  berhenti di `MENUNGGU OTP`, jangan nebak, jangan retry-loop.
- **Solve captcha + "nonton"/telemetri palsu = pelanggaran ToS
  wmrfast.com.** Akun bisa di-ban dan saldo hilang. Ini risiko yang
  sama seperti bot HTTP Aviso/Kronaz/SeoFast — server tidak
  mengubahnya.
- **Bayaran per task pecahan rubel** (YouTube/Transitions pecahan
  rubel). Jangan harap cuan besar dari sini.
- **Tanpa withdraw.** Script tidak punya withdraw; withdraw tetap
  manual lewat situs.
- **Batas jujur referral: hanya berlaku untuk akun baru yang daftar
  lewat link, akun lama tidak bisa diubah, atribusi server tidak
  bisa diverifikasi dari client.** Link pendaftaran
  `https://wmrfast.com/?r=2367798` (kode `2367798`, dari user 8 Des
  2026 20:40 WIB) dikunjungi sebelum setiap login — kunjungan gagal
  tidak memblokir login, dan server tidak bisa memastikan apakah
  pendaftaran/atribusi benar-benar tercatat di sisi wmrfast.com.
- **Endpoint dipetik dari script bot.py**, bukan dari dokumentasi
  resmi wmrfast.com. Kalau situs mengubah struktur/endpoint, task
  jadi BLOCKED (bukan ditebak) sampai kode disesuaikan dengan bentuk
  baru yang teramati.

## Engine RollerCoin — bot #6 (15 mini-game, power) — v4.5.14, 10 Des 2026

Engine keenam di service yang sama (thread latar independen).
Login **TANPA password**: email + kode sementara dari email.
Akun bot sudah terdaftar 9 Des 2026 (akhuncrypt005@gmail.com,
profil "HENSON WALTER", power 0 Gh/s, saldo 0).

**Endpoint — DITEMUKAN dari JS bundle live rollercoin.com
(9 Des 2026, main-app `a8e03e97...`), BUKAN dari dokumentasi
resmi (tidak ada API publik):**
- `GET /api/auth/captcha-status?fingerprint=..&action=auth` →
  `{success, data: {is_captcha_required, challenge, ...}}`
- `POST /api/auth/email-auth`
  `{mail, registrationLanguage, challenge, action: "auth"}` →
  `{success, data: {email, user_id, confirm_code_id}}`
- `POST /api/auth/validate-auth-code`
  `{user_id, code_id, code, platform}` → login
- `POST /api/auth/resend-auth-code` `{prev_code_id}` → code_id baru
- `GET /api/profile/user-power-data` →
  `data {games, miners, total, bonus, power, current_power, ...}`
- `GET /api/profile/user-profile-data`

**Yang sudah TERVERIFIKASI live (9 Des 2026, dari VM ini):**
- `captcha-status` terhadap situs asli: `('ok', True, <challenge>)`
  — endpoint asli, captcha memang diwajibkan untuk fingerprint baru.
- `request_code` berhenti di `needs_captcha` tanpa mengirim email
  dan tanpa `user_id`/`code_id` — gerbang login bekerja.
- `fetch_power` tanpa login: `(None, None)`, `logged_in: False`.
- Server lokal (gunicorn, `ROLLERCOIN_EMAIL` terisi): `GET /`
  menampilkan `rollercoin` (`module: rollercoin`, 15 game, versi
  `4.5.0`); `POST /rollercoin/control action=request_code` →
  `waiting_captcha`; Start → loop masuk `waiting_captcha`;
  Stop → berhenti.
- Proxy Tab Web: `GET /rollercoin/web` HTTP 200 (homepage live);
  rewrite URL terverifikasi — 0 URL `rollercoin.com` langsung yang
  tersisa (termasuk CDN `productionassets`/`static`/`avatars` lewat
  `/rollercoin/web/__host__/…`, dan JSON-LD cacat RollerCoin
  `https://rollercoin.comhttps://productionassets…` yang ditemukan
  live). CSS lewat proxy HTTP 200. Host selain `*.rollercoin.com`
  ditolak (bukan open proxy).
- **v4.5.1 — perbaikan proxy Tab Web** (laporan "Gk merespon"
  9 Des 2026 18:06 WIB): route origin `/api/*`, `/locales/*`,
  `/fav/*`, `/pwa/*`, `/_next/*`, `/manifest.json`, `/static/*`
  (via `before_request` — route `/static` bawaan Flask membayangi
  route buatan) meneruskan request origin-relatif WebView ke
  rollercoin.com; POST meneruskan RAW body + Content-Type; Cookie
  diteruskan dan `Set-Cookie` diteruskan dengan `Domain=` dibuang;
  respons teks JS/CSS/JSON ditulis ulang (URL absolut
  `rollercoin.com` -> `/rollercoin/web/__host__/…`); route
  `/rollercoin/web/` (trailing slash) eksplisit. Akar masalah
  terverifikasi live: `/api/auth/captcha-status` via proxy root =
  404 Flask, via `/rollercoin/web/api/...` = 400 (jawaban
  RollerCoin sendiri) — JS memanggil `/api/*` relatif terhadap
  origin WebView (host Railway), jadi tanpa route origin tombol
  CONTINUE spinner selamanya dan file i18n `/locales/*` 404.
- **v4.5.2 — catch-all 404 Tab Web** (laporan "Setelah masuk kode
  malah gini" 9 Des 2026 18:39 WIB): `@app.errorhandler(404)`
  mem-proxy path apa pun yang tidak punya route Flask ke
  `rollercoin.com` (seperti `/rollercoin/web/<path>`). Akar masalah:
  `/thank-you-verify` RollerCoin menjalankan
  `setTimeout(() => { location.href = '/game'; }, 1000)` —
  navigasi HARD root-relative yang di WebView (origin Railway)
  jadi `https://<railway>/game`, dan Flask tidak punya route
  `/game` (juga `/thank-you-verify`, `/sign-in`, `/market`, ... —
  semua Flask 404, terverifikasi live). Denylist
  `/telegram`, `/webhook`, `/start`, `/stop` tetap 404 Flask
  (tanpa Telegram). Kalau RollerCoin sendiri 404, status 404
  dipertahankan dengan halaman NOTFOUND RollerCoin, bukan putih.
- **v4.5.3 — WebSocket Tab Web tidak rusak rewrite** (laporan
  "Stuck sini terus, menu login pun nge bug" 9 Des 2026 19:05 WIB
  — Tab Web stuck di layar loading hamster, tidak pernah lanjut
  ke menu login / game): rewrite `//host` di
  `_rollercoin_rewrite_text` / `_rollercoin_rewrite_html` cocok di
  dalam `"wss://ws.rollercoin.com/cmd"` (substring
  `"//ws.rollercoin.com"`) dan merusaknya menjadi
  `"wss:/rollercoin/web/__host__/ws.rollercoin.com/cmd"` (sama
  untuk `wss://nws.rollercoin.com`) — terverifikasi dari diff JS
  bundle live. Akibatnya socket game tidak pernah connect dan
  `isSessionSocketChecked` (hanya diset saat WS nws mengirim
  `profile_info`) tetap false, jadi app yang sudah login tidak
  pernah lepas dari loading. Perbaikan: pola `//...` memakai
  lookbehind `(?<!:)` di kedua fungsi rewrite, jadi `wss://`
  tetap utuh dan connect LANGSUNG dari HP (proxy HTTP Flask ini
  tidak bisa mem-proxy WebSocket — trade-off jujur: host
  `ws./nws.rollercoin.com` melihat IP HP, sementara semua
  HTTP/API tetap lewat Railway). Tanpa ini `/game` tidak akan
  pernah jalan. APK juga diperbaiki: `shouldOverrideUrlLoading`
  hanya mencegat navigasi frame utama — subframe (mis. iframe
  noscript Google Tag Manager) yang dibatalkan bisa membuat
  window `load` tidak selesai dan preLoader hamster stuck.
- **v4.5.4 — header auth Tab Web diteruskan** (laporan "Balik ke
  login lagi dia" 9 Des 2026 19:57 WIB — captcha + kode berhasil
  di Tab Web, loader hamster, lalu BALIK ke halaman login): sesi
  RollerCoin BUKAN cookie — token di localStorage dan setiap
  panggilan API terautentikasi dikirim JS dengan header
  `Authorization: Bearer <token>` + `CSRF-Token` (bundle
  app-CqwYlGkp.js, helper `j()`; 401 -> hapus token -> refresh ->
  coba lagi). Proxy sebelumnya hanya meneruskan UA/Accept/
  Cookie/Content-Type, jadi `user-profile-data` sampai tanpa
  auth -> 401 -> token dihapus -> logout -> /sign-in. Perbaikan:
  `_rollercoin_proxy_request` kini meneruskan `Authorization`,
  `CSRF-Token`, `X-Timezone`, `X-Requested-With`. Cookie `x-csrf`
  sudah benar diteruskan sebelumnya (Domain= dibuang). APK tidak
  berubah (WebView sudah domStorageEnabled + cookie aktif).
- **v4.5.5 — sinkronisasi sesi Tab Web → engine** (laporan "Udah
  login di web tapi masih begitu gk ke save" 9 Des 2026 20:13
  WIB — Tab Web sudah login sebagai HENSON WALTER, tapi Pengaturan
  APK masih "Belum login" dan PLAY diblokir toast "Login dulu di
  Pengaturan"). Akar masalah: sesi WebView (localStorage token)
  dan sesi engine (`requests.Session` + `rollercoin_session.json`)
  TERPISAH sejak awal. Perbaikan: action baru
  `POST /rollercoin/control {"action": "set_session",
  "access_token": "...", "refresh_token": "...", "csrf_token":
  "..."}` — APK membaca token dari localStorage WebView lalu
  mengirimnya ke server (HTTPS); server menyimpan token, lalu
  MEMVERIFIKASI dengan `GET user-power-data` sebelum mengaku
  login (token palsu/kedaluwarsa → 400). Agar verifikasi itu bisa
  jalan, `_api` kini mengirim header `Authorization: Bearer
  <token>` + `CSRF-Token` di setiap panggilan kalau token ada
  (persis helper `j()` di JS; sebelumnya `_api` tidak mengirim
  header auth sama sekali). Snapshot kini membawa `"logged_in"`
  supaya APK tahu engine sudah login. Token TIDAK PERNAH ditulis
  ke log. APK juga diperbaiki di ronde yang sama: Tab Web
  full-screen (kartu Cara pakai/Trade-off jadi collapsible),
  tombol "✓ Pakai Login Ini" + "Pakai login Web ini untuk bot",
  dan toast "Login dulu" diganti teks status di dalam kartu
  (tidak lagi menutupi tombol Simpan).
- **v4.5.6 — fungsi encode skor DI-REVERSE + `play_game()` jalan**
  (perintah "Ayo" + "Smua game nya agar verif" 9 Des 2026 20:35
  WIB). Dari JS bundle live (chunk game `uqUrvJeCbN39...` +
  `DaLam0TySYd5KhxLOZ933.js`): finish game memanggil
  `la(result, uid)` → `POST /api/game/encode-data/<uid> {data}` →
  WS `wss://ws.rollercoin.com/cmd {cmd: "game_end_request",
  cmdval: <data>}`; start game sama polanya
  (`qe({game_number}, uid)` → `POST
  /api/game/encode-start-game-data/<uid>?seccode=` → WS
  `game_start_request` → `game_start_response {user_game_id,
  level, cool_down}`). `la`/`qe` = AES-256-CBC, key =
  utf8(MD5hex turunan UID: digit UID diurutkan + awalan UID +
  jumlah digit), IV utf8(`dYQ9R99bkKLsLHad`), PKCS7, output
  base64 — implementasi Python (pycryptodome) terverifikasi
  offline sepakat byte-for-byte dengan referensi Node dari kode
  JS asli (5 test vector). Payload finish:
  `{power: skor, time: Date.now(), user_game_id, win_status: 3}`;
  skor maks per level dari tabel `Se` bundle (Lv1 Coin Click =
  6000) dan power yang diberikan = skor/5 (Se/5 = reward Lv1 di
  semua 15 game). `play_game()` kini: WS connect
  (`?token=<access_token>`) → `games_data_request` → start →
  tunggu durasi game → finish → tunggu `game_finished_accepted`;
  engine tetap memverifikasi lewat DELTA POWER (VERIFIED hanya
  kalau power benar naik sebesar reward Lv1). Dependensi baru:
  `pycryptodome` + `websocket-client`. Coin Click dites live
  dulu sebagai proof, baru 14 game lain satu per satu.
- **v4.5.7 — perbaikan verifikasi power game** (laporan "Masih
  unverif" 9 Des 2026 20:54 WIB). Bukti live: submit game 1–3
  DITERIMA RollerCoin (`game_finished_accepted`) tapi
  power_before/power_after sama-sama None — `fetch_power` lama
  hanya membaca `data.total` lewat `parse_decimal_lenient`,
  yang mengembalikan None untuk string berformat / field
  bersarang, padahal respons `success=True` (`logged_in: True`).
  Perbaikan: `parse_power_value` (angka, string "1,200" /
  "1.2K" / "1,200 Gh/s", dict bersarang) untuk total/games/
  power/current_power; verifikasi memakai delta power GAMES
  dulu (hanya berubah saat main game), fallback delta TOTAL;
  pengaman satuan — delta >100x reward = UNVERIFIED "satuan
  tidak cocok", bukan VERIFIED palsu; refresh token sungguhan
  `POST /api/auth/refresh {refresh_token, platform: "web"}`
  (cara client web di bundle live) — `fetch_power` otomatis
  refresh + ulangi saat 401; diagnostik bentuk respons
  `user-power-data` ditulis ke log kalau total/games tidak
  terbaca. Backoff 5-gagal-beruntun → 10 menit tetap ada (by
  design); yang diperbaiki adalah penyebab gagalnya, bukan
  backoff-nya.
- **v4.5.8 — perbaikan loop macet di game 4–8 + format power**
  (laporan "Gmna?" 9 Des 2026 21:24 WIB + "Klo bisa power ny di
  konvert biar gk gede begitu" 21:28 WIB). Bukti live: game 1–3
  VERIFIED (Coin Click +1200, Token Blaster +6552, Flappy Rocket
  +2376), game 4/5/7/8 gagal "tidak ada game_finished_accepted",
  game 6 "belum login", lalu backoff 10 menit. Akar masalah:
  (1) `play_game()` tidur BUTA selama durasi game — WS game
  ditutup server karena ping tidak dijawab (pola waktu: durasi
  40 dtk lolos, 60–70 dtk gagal semua di finish); perbaikan:
  recv() 1 dtk sekali selama tunggu (menjawab ping jadi pong),
  ping tiap 10 dtk, reconnect kalau WS putus, finish dicoba
  sekali lagi lewat WS baru. (2) `fetch_power` sempat
  BrokenPipe dan langsung set `logged_in=False` — gangguan
  jaringan sesaat membunuh loop; perbaikan: kegagalan jaringan /
  respons bukan JSON TIDAK mengubah `logged_in`, pakai bacaan
  power terakhir; `play_game` + `_play_one_game` mencoba refresh
  token dulu sebelum menyerah "belum login". (3) APK: badge per
  game di tab Games mengikuti status VERIFIED dari server
  (`snapshot.games[].verified`), pesan error DNS tidak lagi
  dilabeli "modul belum terpasang", Loop memakai `loop_count`
  dari server (sebelumnya selalu 0), dan Total Power dikonversi
  ~~H/s → satuan enak dibaca (282.869.221 H/s → "282,87 MH/s")
  di Dashboard, widget, dan Statistik — hanya format tampilan,
  logika verifikasi TIDAK berubah (field server `power_ghs`
  sebenarnya berisi H/s)~~ — **SALAH, dikoreksi di v4.5.9 di bawah:
  satuan sebenarnya GH/s, 282.869.221 GH/s → "282,87 PH/s"**.
- **v4.5.9 — breakdown Power Miner + koreksi satuan + auto-update**
  (permintaan NealZz 22:01 WIB "Nnti gnti jadi power miner ny bisa
  gk?" + 22:04 WIB "total power sama miner hrus auto update klo ad
  miner baru"). Bukti koreksi satuan dari screenshot Tab Web NealZz
  22:02 WIB: "MY POWER Total: 1.357 Eh/s | Bonus: +78.99%", saldo
  0.120000 RLT, kamar penuh miner; server saat itu `power_ghs` =
  1.357.081.044 — jadi `power_ghs` SATUANNYA GH/s, BUKAN H/s
  (1.357.081.044 GH/s = 1,357 EH/s; tampilan lama "284,14 MH/s"
  salah 1 miliar kali). `fetch_power()` kini membaca field `miners`
  (+ `bonus`) dari `/api/profile/user-power-data` (kalau tidak ada,
  diturunkan total − games − bonus, dijepit ≥ 0; tidak terbaca →
  None, bukan 0); snapshot `GET /` membawa `total_power`
  (= `power_ghs`), `games_power` (sementara) dan `miners_power`
  (permanen); `/status` menampilkan "Miner: X (permanen) · Game: Y
  (sementara)". VERIFIKASI game TIDAK BERUBAH (tetap delta GAMES).
  Auto-update: `snapshot()` membaca ulang `user-power-data` tiap
  poll APK (throttle 10 detik) selama engine login — miner baru
  langsung tampil tanpa restart APK (sebelumnya `engine.power`
  hanya diperbarui tiap iterasi loop, tidak pernah saat STOPPED).
  APK v1.1.0: `formatPowerScaled` GH/s → TH/s → PH/s → EH/s, kartu
  Power Miner + breakdown di Dashboard, baris Miner/Game di
  Statistik, tombol "↻ Refresh power" (cadangan manual). Di akun
  ini Miner JAUH lebih besar dari Game (kamar penuh miner, power
  game terverifikasi cuma ~56 ribu) — NORMAL, bukan bug. Test
  server 464/464 PASS, APK 115/115 PASS. Live: v4.5.9 ter-deploy
  (commit `c8b13b04`), snapshot membawa kunci breakdown — nilai
  masih None sampai NealZz login ulang (redeploy menghapus sesi
  engine; Tab Web → "✓ Pakai Login Ini").
- **v4.5.10 — perbaikan token kedaluwarsa di tengah loop**
  (pertanyaan NealZz 23:27 WIB "Knpa ad game yg tidak verif?" —
  game 1–7 VERIFIED, game 8 Coin Flip 15:28:46 WIB "encode-data
  ditolak: Not authorized", game 9–12 "belum login"). Akar masalah:
  (1) refresh lama mengirim `Authorization: Bearer` token yang
  sudah kedaluwarsa + `platform: "web"` — bukti bundle live
  (chunk 8548, `refreshTokens()`): client web mengirim refresh
  TANPA header auth sama sekali, body `{"refresh_token": ...}`
  saja; refresh lama diam-diam gagal tanpa alasan. (2) Refresh
  hanya reaktif saat `fetch_power` 401 — `encode-data` di finish
  adalah panggilan pertama yang kena 401 (token mati SELAMA
  durasi game). Perbaikan: `_api(auth=False)` untuk refresh;
  `ensure_fresh_token()` proaktif sebelum tiap game DAN sebelum
  finish (JWT exp < 5 menit, atau token opaque > 600 detik sejak
  didapat — access token hidup ~15 menit); start/finish yang
  ditolak "Not authorized" di-retry sekali setelah refresh +
  reconnect WS dengan token baru; `_play_one_game` juga retry
  "Not authorized"; kegagalan refresh kini ditulis ke log; token
  hasil refresh disimpan ke file sesi. Test server 469/469 PASS.
- **v4.5.11/v4.5.12 — sesi login lebih awet** (dikirim sebagai v4.5.12, se-deploy dengan perbaikan reward level asli di bawah) (permintaan NealZz 23:43 WIB
  "Untuk sesi login simpan lebih awet jdi gk login melulu").
  Masalah: file `rollercoin_session.json` di samping `server.py`
  hilang tiap redeploy Railway (filesystem container ephemeral) —
  engine `logged_out`, user harus "Pakai Login Ini" lagi. Perbaikan
  2 lapis: (1) Server: `rollercoin_session_path()` — env
  `ROLLERCOIN_SESSION_PATH` dulu, lalu `/data/rollercoin_session.json`
  kalau direktori `/data` ada (mount point Railway Volume), lalu
  file lokal; `_save_session()` tulis atomik (tmp + `os.replace`,
  mode 0600); `_restore_saved_session()` di awal `run_loop` —
  refresh proaktif dari sesi tersimpan lalu verifikasi
  `fetch_power`, login pulih tanpa kode baru. (2) APK v1.2.0:
  "Pakai Login Ini" menyimpan salinan refresh token terenkripsi di
  HP (AndroidKeyStore); begitu poll status melihat engine belum
  login, APK mengirim ulang token tersimpan itu (`set_session`,
  dibatasi 1x/5 menit) — server memverifikasi + refresh. Token
  TIDAK PERNAH ditulis ke log/repo/chat. Test server 478/478 PASS (termasuk 6 test sesi awet + 3 test reward level asli v4.5.12),
  test APK 120/120 PASS.
  - **Langkah manual (opsional, 1x):** supaya file sesi server
    selamat dari redeploy TANPA mengandalkan HP — di Railway
    dashboard: service -> Volumes -> New Volume -> mount path
    `/data`. Tanpa volume ini, ketahanan sesi bergantung pada
    cadangan refresh token di APK (tetap jalan, tapi kalau APK
    di-uninstall / "Keluar" / "Hapus Sesi Web", cadangan ikut
    hilang dan user harus login ulang sekali).
- **v4.5.13 — sesi Tab Web awet + anti-detect manual** (10 Des 2026,
  perintah NealZz 06:06 WIB "Perbaiki, skalian masukan rencana kita
  kmarin yaa" + ralat 06:07 WIB + tambahan 06:08 WIB).
  Akar penyebab sesi Tab Web cepat habis TERBUKTI (screenshot 05:44
  WIB = 2 menit setelah refresh engine 22:42:10 UTC): refresh token
  dirotasi — engine dan WebView berebut satu pasang token; refresh
  proaktif engine sebelum tiap game bikin token WebView basi -> API
  401 -> clearTokens() -> logout. Perbaikan: (A) endpoint baru
  `POST /rollercoin/control {"action": "get_session_tokens"}`
  (dilindungi STATUS_TOKEN sama seperti action lain; token TIDAK
  PERNAH masuk `GET /` snapshot) — APK tiap poll 10 dtk membaca
  token engine dan menulis pasangan segar ke localStorage WebView +
  salinan SecureStore kalau beda; (B) penjaga 404 di APK (judul
  "404 | RollerCoin.com" / teks "PAGE NOT FOUND" + URL
  `/rollercoin/web` -> `/rollercoin/web/game` kalau login, atau
  `/sign-in`; muatan awal Tab Web langsung ke `/game` saat engine
  login); (C) `refresh_access_token()` mencatat "refresh_token
  rotated: yes/no" (tanpa nilai token). Anti-detect MANUAL: SATU
  persentase skor yang diatur user di Pengaturan APK (50-100%,
  default 85%) — dipakai SEMUA game, TIDAK ADA mode event/normal,
  TIDAK ADA deteksi event otomatis (ralat NealZz 06:07 WIB); skor =
  skor maks level x persentase (±2%); jeda antar game acak 10-60
  dtk (rentang bisa diatur user); urutan 15 game di-shuffle tiap
  loop (semua game ON tepat 1x); sebagian kecil game sengaja KALAH
  (peluang bisa diatur user, 0-30%, default 15% — permintaan NealZz
  06:08 WIB "Main game jgn win trus yaa, ada kalah ny juga"):
  skor rendah 5-15% + win_status 1, dicatat "lost" (bukan VERIFIED,
  tidak memicu backoff). Verifikasi power tetap delta power — reward
  yang diharapkan ikut menyesuaikan persentase (skor/5).
  **BATAS JUJUR: anti-detect ini hanya membuat pola lebih manusiawi,
  BUKAN tidak bisa dideteksi — jangan klaim 100% aman.** Nilai
  win_status kalah (1) BELUM terverifikasi dari bundle live (chunk
  game dimuat lazy, tidak ada di bundle homepage). Test server
  494/494 PASS (termasuk 16 test baru v4.5.13), test APK 159/159 PASS.
- **v4.5.14 — backoff diperbaiki: cooldown=skip + backoff bisa diatur
  dari APK** (10 Des 2026, perintah NealZz 14:40 WIB "Perbaiki back
  off jgn lama. Buat bisa di atur di apk saja"). (A) Game yang
  COOLDOWN = SKIP, bukan gagal: dulu `cool_down > 0` dari
  `games_data` / `game_start_response` dikembalikan sebagai
  "error" sehingga menambah `consecutive_fails` dan setelah 5x
  memicu backoff 10-60 menit; sekarang `play_game` mengembalikan
  kind `"cooldown"` (dengan sisa detik) dan engine mencatatnya
  `"cooldown"` — dilewati, tanpa menambah gagal, tanpa memicu
  backoff; satu loop yang semua gamenya cooldown tidur 60 dtk
  lalu ulang (tidak putar panas, loop tidak dihitung selesai).
  (B) Backoff MAKSIMAL DIPER PENDEK + bisa diatur dari APK:
  ladder lama [10, 20, 30, 60] diganti tangga ganda dari base
  yang diatur lewat `set_anti_detect` (`backoff_base_min` /
  `backoff_cap_min`, menit) — default baru base 5 mnt / cap 15
  mnt -> [5, 10, 15]; APK mengirim nilai dari Pengaturan
  (awal + cap) tiap poll saat mode Server, dan memakai nilai
  yang sama di mode Lokal. Nilai backoff tampil di snapshot
  (`anti_detect.backoff_base_min` / `backoff_cap_min`).
  **Konsekuensi deploy: redeploy membunuh loop yang sedang jalan
  + menghapus state in-memory (sesi login server hilang); loop
  harus di-Start ulang dari APK — sesi dipulihkan via cadangan
  refresh token terenkripsi APK (max 1x/5 mnt) atau login ulang
  via Tab Web bila perlu.** Test server 501/501 PASS (termasuk
  7 test baru v4.5.14).
- **v4.5.15 — statistik kumulatif RollerCoin PERSISTEN** (10 Des 2026,
  keluhan NealZz 16:29 WIB "trus reset", "gak tersimpan smua data
  nya"). Akar masalah: `total_verified_games` / `total_verified_power`
  / `loop_count` / `task_counts` / `game_levels` hanya field memori
  `RollerCoinEngine` — TIDAK PERNAH disimpan ke file (tidak seperti
  token sesi di `rollercoin_session.json`, v4.5.11); tiap redeploy /
  restart proses, snapshot kembali 0 dan APK ikut menampilkan 0.
  Perbaikan: file baru `rollercoin_stats.json` di DIREKTORI YANG SAMA
  dengan file sesi (ikut Volume `/data` kalau dipasang, atau env
  `ROLLERCOIN_SESSION_PATH`) — simpan atomik (tmp + `os.replace`,
  mode 0600), muat di `__init__` (best-effort, file hilang/rusak =
  mulai 0 tanpa crash); disimpan tiap game VERIFIED, tiap loop
  selesai, dan tiap `_save_session`. TIDAK ADA token di file ini
  (hanya angka). Lapis pengaman utama tetap high-water mark di APK
  Admin v1.0.6 — tanpa Volume, file ini sama ephemeral-nya dengan
  file sesi. String versi `GET /` diperbaiki ke `4.5.15` (selama ini
  tertinggal di `4.5.13` walau kode sudah v4.5.14). Test server
  507/507 PASS (termasuk 6 test baru v4.5.15).
  **BELUM DI-DEPLOY — menunggu persetujuan NealZz (lihat
  TEST-REPORT.md § v4.5.15).**
- **v4.5.18 — flag captcha nyangkut dibersihkan** (10 Des 2026,
  perintah NealZz 21:31 WIB "Perbaiki semua yg masih eror"). Live
  21:30 WIB: `needs_captcha` True + `blocked_reason` captcha padahal
  status running + game VERIFIED terus. Akar: `_ensure_login` hanya
  menyalakan flag saat login mati, cabang "login hidup" tidak pernah
  membersihkannya. Perbaikan: `_clear_login_block()` tiap kali login
  terkonfirmasi hidup; snapshot melaporkan `needs_captcha` = flag DAN
  belum login; `last_token_death_reason` dibersihkan saat token hidup
  lagi (refresh/impor/submit sukses). Koreksi diagnosis: snapshot
  tidak pernah punya key `loop`/`verified_games` — key benar
  `loop_count`/`total_verified_games` adalah angka hidup (live: 0 +
  6), bukan None; widget mentok di 45 karena counter reset tiap
  redeploy (tanpa Volume `/data`) + high-water mark APK. Test server
  543/543 PASS (termasuk 8 test baru v4.5.18).
  **Konsekuensi deploy: sama seperti biasa — redeploy membunuh loop +
  menghapus state in-memory; NealZz harus login ulang via Tab Web +
  "Pakai Login Ini" + START lagi.**
- **v4.5.19 — statistik lifetime RollerCoin di snapshot** (11 Des 2026,
  perintah NealZz 07:56 WIB "Ya, deploy sekarang"). Endpoint GET
  /api/profile/games-played-count terbukti dari JS bundle publik
  RollerCoin (chunk profile-stats) + probe tanpa auth 401 seperti
  endpoint yang diketahui ada; respons {success, data: {won, lost,
  total}} dengan nilai STRING. Baru:
  `RollerCoinClient.fetch_lifetime_game_stats()` -> (won, lost, total)
  int atau None kalau gagal (jaringan / 401 / success False / data
  bukan angka); snapshot() membawa `games_won` / `games_lost` /
  `games_played_total` hanya saat engine login dan fetch sukses, kalau
  tidak key tidak ada dan APK memakai angka epoch. APK Admin v1.0.14 /
  User v1.0.13 sudah bisa membaca field ini — habis deploy, tampilan
  langsung jadi Won/Total asli tanpa update APK. Test server
  555/555 PASS (termasuk 12 test baru v4.5.19).

**BATAS JUJUR — baca sebelum mengira modul ini "sudah jalan":**
- Endpoint login/power di atas **belum dites dengan akun nyata**
  (baru captcha-status + gerbang login). Asumsi: `registrationLanguage`
  = `en`, `platform` = `web`, fingerprint = UUID stabil buatan server
  (asli: FingerprintJS). Langkah verifikasi berikutnya: tekan
  "Kirim Kode" saat captcha TIDAK diwajibkan (atau setelah captcha
  diselesaikan lewat Tab Web) → kode masuk email → verifikasi kode
  → `user-power-data` terbaca.
- Captcha klik-gambar hamster **tidak bisa di-solve server**.
  Kalau `captcha-status` bilang captcha diwajibkan, engine berhenti
  di `MENUNGGU CAPTCHA` — selesaikan captcha lewat Tab Web (proxy
  server), lalu tekan "Kirim Kode" lagi.
- **Submit skor game SUDAH BISA (v4.5.6).** Fungsi encode
  di-reverse dari JS bundle live (AES-CBC, kunci MD5 turunan UID)
  dan `play_game()` memainkan game sungguhan (start → tunggu
  durasi → finish → WS accepted). VERIFIED per game HANYA dari
  delta power live — Coin Click (game 1) adalah proof pertama;
  14 game lain dites satu per satu dan dicatat
  VERIFIED/UNVERIFIED-nya sendiri.
- Reward Lv1 dari `REWARD_TABLE` script bot ter-decode (kedua file
  sepakat; Coin Click Lv1 = 1200 … Mission Hampossible Lv1 = 7000).
  VERIFIED hanya dari delta power; satuan reward diasumsikan sama
  seperti `total` di `user-power-data` — **BELUM terverifikasi**.
- **Tidak ada auto-beli miner, tidak ada auto-withdraw, tidak ada
  referral.** Sesi di memori + file `rollercoin_session.json`
  (best-effort, mode 0600, token tidak pernah di-log).
- Default STOPPED (`ROLLERCOIN_ENABLED=0`); kontrol
  `POST /rollercoin/control` (`start`/`stop`/`request_code`/`code`/
  `set_games`/`toggle`) + tombol di `/status`; Tab Web di
  `GET /rollercoin/web` (tampil di dalam APK, bukan browser HP).

## STATUS_TOKEN — lindungi endpoint status (untuk widget APK)

`GET /` dan `GET /status` dipakai widget APK untuk menampilkan data
server. Supaya tidak semua orang bisa membaca status bot kamu, isi
env var `STATUS_TOKEN` dengan token bebas (mis. string acak panjang)
di dashboard hosting — **token ini BUKAN API key solver, jangan
samakan; dan jangan tulis di repo/chat.** Token yang sama juga
melindungi `POST /aviso/control` (start/stop engine Aviso) dan
`POST /kronaz/control` (start/stop engine Kronaz) kalau di-set.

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
| `AVISO_USERNAME` | Username login aviso.bz (untuk engine Aviso v4.0; kosong = Aviso mati) | `<username-aviso-kamu>` |
| `AVISO_PASSWORD` | Password login aviso.bz (jangan tulis di repo/chat) | `<password-aviso-kamu>` |
| `WARYONO_API_KEY` | API key Waryono untuk captcha Aviso + Kronaz (opsional; kosong = task kena captcha di-skip / engine pause menunggu) | `<api-key-waryono-kamu>` |
| `AVISO_ENABLED` | `0` = Aviso STOPPED setelah deploy (default, mode aman), `1` = auto-start | `0` |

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
konfigurasi tambahan (`Procfile` + `railpack.json`; `Dockerfile`
sempat dipakai v4.4.2–v4.4.3 lalu DIHAPUS saat rollback v4.4.4
ke Railpack).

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
   Karena itu repo ini TIDAK memakai `railway.json` — build memakai
   Railpack (`railpack.json` + `Procfile`; `Dockerfile` sempat dipakai
   v4.4.2–v4.4.3 lalu dihapus saat rollback v4.4.4 karena deployment
   Docker gagal total di Railway) dan start command ada di
   `railpack.json` + `Procfile` (isinya sama persis, jadi tidak bisa
   bentrok).

### Langkah 1 — Buat akun Railway (gratis, tanpa kartu)

1. Buka https://railway.com — klik **Start a New Project** / **Login**,
   daftar pakai email atau GitHub. **Tidak perlu kartu kredit** untuk
   Free plan.
2. Setelah masuk, hubungkan akun GitHub kamu kalau belum (Account
   Settings → GitHub).

### Langkah 2 — Deploy dari repo GitHub

1. Di dashboard Railway, klik **New Project → Deploy from GitHub repo**.
2. Pilih repo **`Bangpeegee/Apk-Scrypt-render-server`**.
3. Railway membangun dengan Railpack. Tunggu build
   selesai (sekitar 2–5 menit).
4. Railway memberi domain publik otomatis, misal
   `https://satoshion-autoclaim-production.up.railway.app` — catat
   URL ini untuk langkah keep-alive.

> Catatan: `Dockerfile` CMD menjalankan gunicorn 1 worker
> (`--workers 1`). Jangan naikkan workers — klaim ganda = token
> solver kebakar 2x. `railpack.json` di repo sudah tidak dipakai
> untuk build (dibiarkan sebagai arsip).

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
| `AVISO_USERNAME` | Username login aviso.bz (untuk engine Aviso v4.0; kosong = Aviso mati) | `<username-aviso-kamu>` |
| `AVISO_PASSWORD` | Password login aviso.bz (jangan tulis di repo/chat) | `<password-aviso-kamu>` |
| `WARYONO_API_KEY` | API key Waryono untuk captcha Aviso + Kronaz (opsional; kosong = task kena captcha di-skip / engine pause menunggu) | `<api-key-waryono-kamu>` |
| `AVISO_ENABLED` | `0` = Aviso STOPPED setelah deploy (default, mode aman), `1` = auto-start | `0` |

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
| `server.py` | Semua logika: solver (Skipcha/Waryono), client Satoshion + Aviso, engine loop Satoshion + Aviso, endpoint Flask. |
| `requirements.txt` | Flask 3.1.0, requests 2.32.3, gunicorn 23.0.0 (versi pin). |
| `render.yaml` | Blueprint Render: 1 web service plan free, health check `/`. |
| `Procfile` | Start command Railway/Railpack: `web: gunicorn ... --workers 1`. |
| `railpack.json` | Start command yang sama untuk builder Railpack (`deploy.startCommand`). |
| `test_server.py` | Test unit + siklus klaim mock (374 test). Jalankan: `python3 -m unittest test_server -v`. |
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
| `STATUS_TOKEN` | Tidak | (kosong) | Token pelindung `GET /` dan `/status` (header `X-Status-Token` atau `?token=`); kosong = publik. Juga melindungi `POST /aviso/control`, `/kronaz/control`, `/seofast/control`, `/wmrfast/control`, dan `/rollercoin/control`. |
| `AVISO_USERNAME` | Tidak* | (kosong) | Username login aviso.bz. *Wajib kalau mau pakai engine Aviso. |
| `AVISO_PASSWORD` | Tidak* | (kosong) | Password login aviso.bz. *Wajib kalau mau pakai engine Aviso. Tidak pernah ditulis ke log. |
| `WARYONO_API_KEY` | Tidak | (kosong) | API key Waryono untuk captcha Aviso + Kronaz (hCaptcha/Turnstile). Kosong = task yang kena captcha di-skip / engine pause menunggu. BUKAN `SOLVER_API_KEY` (itu tetap untuk Satoshion/Skipcha). |
| `AVISO_ENABLED` | Tidak | `0` | `0` = engine Aviso STOPPED setelah deploy (mode aman, start manual); `1` = auto-start. |
| `KRONAZ_EMAIL` | Tidak* | (kosong) | Email login kronaz.com. *Wajib kalau mau pakai engine Kronaz. |
| `KRONAZ_PASSWORD` | Tidak* | (kosong) | Password login kronaz.com. *Wajib kalau mau pakai engine Kronaz. Tidak pernah ditulis ke log. |
| `KRONAZ_ENABLED` | Tidak | `0` | `0` = engine Kronaz STOPPED setelah deploy (mode aman, start manual); `1` = auto-start. |
| `SEOFAST_USERNAME` | Tidak* | (kosong) | Email login seo-fast.bz. *Wajib kalau mau pakai engine SeoFast. Username disamarkan di log/JSON. |
| `SEOFAST_PASSWORD` | Tidak* | (kosong) | Password login seo-fast.bz. *Wajib kalau mau pakai engine SeoFast. Tidak pernah ditulis ke log. |
| `SEOFAST_ENABLED` | Tidak | `0` | `0` = engine SeoFast STOPPED setelah deploy (mode aman, start manual); `1` = auto-start. |
| `WMRFAST_USERNAME` | Tidak* | (kosong) | Username login wmrfast.com. *Wajib kalau mau pakai engine WMRFast. Username disamarkan di log/JSON. |
| `WMRFAST_PASSWORD` | Tidak* | (kosong) | Password login wmrfast.com. *Wajib kalau mau pakai engine WMRFast. Tidak pernah ditulis ke log. |
| `WMRFAST_ENABLED` | Tidak | `0` | `0` = engine WMRFast STOPPED setelah deploy (mode aman, start manual); `1` = auto-start. |
| `ROLLERCOIN_EMAIL` | Tidak* | (kosong) | Email login rollercoin.com (TANPA password — login pakai kode dari email). *Wajib kalau mau pakai engine RollerCoin. Email disamarkan di log/JSON. |
| `ROLLERCOIN_ENABLED` | Tidak | `0` | `0` = engine RollerCoin STOPPED setelah deploy (mode aman, start manual); `1` = auto-start. |
| `PORT` | Tidak | `10000` | Diisi otomatis oleh Render / Railway. |

> Belum punya `WARYONO_API_KEY`? Ketik `/dailycheckin` di bot [@ski_control_api_Bot](https://t.me/ski_control_api_Bot?start=_tgr_jb1rkpIzZmY1) untuk token gratis.

## Kesehatan server (v4.3.1, 8 Des 2026)

Supaya error langsung ketahuan tanpa membaca log panjang:

- `GET /` mengembalikan field **`health`** (`"ok"` kalau tidak ada
  task yang blocked/failed, `"degraded"` kalau ada) dan **`issues`**:
  list `{task, outcome, detail, time}` untuk setiap extra task yang
  outcome-nya `blocked` atau `failed` (kosong kalau tidak ada).
  Sejak v4.0, `health`/`issues` mempertimbangkan **kelima engine**
  (Satoshion + Aviso + Kronaz + SeoFast + WMRFast, sejak v4.4.0) dan ada field
  **`"aviso"`**, **`"kronaz"`**, **`"seofast"`**, dan **`"wmrfast"`**
  dengan snapshot masing-masing engine (lihat bagian Engine Aviso /
  Engine Kronaz / Engine SeoFast / Engine WMRFast). Field lama
  tidak berubah; `version` sekarang `"4.4.4"`.
- Halaman `/status` menampilkan **banner di atas**: merah
  `ADA MASALAH: Wheel BLOCKED — <detail>; Faucet FAILED — <detail>`
  kalau ada issues (termasuk masalah Aviso), atau hijau
  `SEMUA TASK NORMAL` kalau tidak ada. Kartu TASK LAIN, kartu
  ENGINE AVISO (dengan tombol Start/Stop), dan LOG TERAKHIR tetap
  tampil seperti biasa.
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
  (langkah berat antre satu per satu). **Sisi server selesai di v4.0
  (engine Aviso), v4.2.0 (engine Kronaz, bot #3), dan v4.3.0 (engine
  SeoFast, bot #4) + v4.3.1 (perbaikan Crane Kronaz) + v4.3.2
  (kunjungan pra-login SeoFast) + v4.3.3 (perbaikan baca saldo
  SeoFast + penolakan start Surfing dilaporkan apa adanya) + v4.3.4 (dead-task SeoFast + jeda panjang pass mati; S1 saldo BLOKIR) + v4.3.5 (perbaikan verifier Kronaz/Aviso: reward mikro-RUB dikuantisasi ke kopeck — klaim Crane 0,020028 RUB yang masuk tidak lagi divonis UNVERIFIED) + v4.3.6 (perbaikan AKAR MASALAH saldo SeoFast: `fetch_balance` kirim POST body KOSONG persis `renew_balance_rating` di head.js — v4.3.3 salah kirim `echo_info_us` di body sehingga live dijawab HTML menu) + v4.3.7 (saldo SeoFast dari parse HTML homepage "Основной счёт", infoall.php DITINGGALKAN — S1 masih BLOKIR sampai saldo live terbaca angka aslinya) + v4.3.8 (loop login Satoshion HTTP 429 diperbaiki: 429 dari `in.php` Skipcha = backoff langsung setelah 1 submit, hormati `Retry-After`, cek saldo solver saat start, jeda 30 detik pasca-start; bukti live login sukses + klaim VERIFIED masih menunggu pasca-deploy) + v4.4.0 (engine WMRFast bot #5: YouTube + Transitions wmrfast.com, token `mt` XOR + Base64; login berhenti di MENUNGGU CAPTCHA — captcha angka 5 digit tanpa solver terbukti; klaim nyata belum pernah jalan) + v4.4.1 (PROBE OCR Skipcha untuk captcha login WMRFast: captcha dikirim ke Skipcha `in.php` method "base64" dulu, cadangan "ocr", hasil HARUS 5 digit, 0,5 token/solve; engine BERHENTI dengan status "PROBE OCR: ..." — login_ajax.php BELUM diimplementasikan di ronde probe; nilai kode tidak pernah ditulis ke log).** Sisi APK (Aviso
  sebagai bot #2, v2.1.0) masih dibangun terpisah; bot keenam dan
  seterusnya menunggu script dari user.

## Lisensi / tanggung jawab

Pakai dengan risiko sendiri. Bot ini berinteraksi dengan situs pihak
ketiga (satoshion.top, api.skipcha.online, api.waryono.my.id,
aviso.bz, kronaz.com, seo-fast.bz) dan kepatuhan terhadap aturan situs-situs itu
adalah tanggung jawab pemilik akun.
