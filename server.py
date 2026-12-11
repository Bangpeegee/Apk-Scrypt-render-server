#!/usr/bin/env python3
"""
CryptoRetjeh Satoshion Auto-Claim — versi SERVER (Render gratis).

Porting alur klaim dari script Termux satoshion_36_u933.py + engine APK
v2.0.5 (SatoshionClient / ClaimEngine / RewardVerifier) ke satu proses
Python yang jalan di Render free tier:

  - Web service Flask: GET / (health JSON) dan GET /status (dashboard HTML).
  - Background thread: loop klaim Unlimited faucet Satoshion, verifikasi
    reward lewat DELTA SALDO (bukan status "done" server); setelah klaim
    sukses, jalankan task lain sekali (Fortune Wheel / Hack Blockchain /
    Faucet Biasa — v2, bisa dimatikan lewat EXTRA_TASKS=0; Daily
    Check-in + Bitcoin Mining Collect — v3).
  - GET / dan /status bisa dilindungi token opsional (STATUS_TOKEN) untuk
    widget APK: header X-Status-Token atau query ?token=; kosong = publik.
  - v4.0: engine Aviso KEDUA (aviso.bz — Surfing + YouTube, saldo RUB),
    thread latar independen dari thread Satoshion, SATU lock bersama
    untuk semua solve captcha (tidak pernah dua solve bersamaan).
    Default STOPPED (AVISO_ENABLED=0); start/stop lewat
    POST /aviso/control (dilindungi STATUS_TOKEN kalau di-set) + tombol
    di /status.
  - v4.1: login Aviso yang kena tantangan PIN/2FA masuk state
    "waiting_for_pin" (BUKAN blocked terminal): engine berhenti
    mencoba login sampai user mengirim PIN lewat formulir di /status
    atau POST /aviso/control {"action": "pin", "code": "..."}.
    Aviso mengirim PIN ke email untuk login perangkat/IP baru walau
    2FA mati (PIN berlaku 1 jam). PIN TIDAK PERNAH ditulis ke log.
  - v4.2: engine Kronaz KETIGA (kronaz.com — SEMUA tugas kecuali
    yang tidak bisa via HTTP), thread latar independen. Alur dari
    frontend kronaz.com (bukan hanya script): Crane pakai prepare ->
    solve Turnstile via Waryono -> verify -> claim {captcha:{id}} ->
    finish -> verifikasi (id + reward > 0); Surfing (start -> GET
    openUrl -> pulse tiap 2 detik -> claim -> verifikasi delta);
    YouTube (start -> GET openUrl -> tunggu timer -> verifikasi delta,
    TIDAK ADA endpoint claim — jangan dikarang); Mining-Collect
    (GET /api/mining -> collect mesin terpasang >= 0,01 blok, verifikasi
    charge reset + round.collected naik — collect TIDAK langsung
    menambah RUB, RUB masuk saat settlement ronde 00:00/12:00 MSK) +
    Mining-Claim (setelah round.ends, kalau ada history claimed=null,
    claim 1x + verifikasi delta saldo — kalau tidak berpengaruh,
    laporkan jujur settlement otomatis tidak bisa dipaksa). Letters
    TIDAK DIDUKUNG (butuh baca + jawab soal pilihan ganda) dan Jobs
    TIDAK DIDUKUNG (kerja manual + screenshot + review manusia) —
    keduanya dilaporkan sebagai unsupported, bukan pura-pura jalan.
    Tap = game Crane (tidak ada endpoint /tap). Default STOPPED
    (KRONAZ_ENABLED=0); start/stop/PIN lewat POST /kronaz/control +
    tombol di /status. Tantangan PIN/2FA -> "waiting_for_pin" (PIN
    dikirim ulang = 1x coba login lagi; script TIDAK PUNYA endpoint
    kirim PIN, jadi PIN tidak bisa di-submit ke situs — lihat README).
    Tantangan pictures/math -> blocked dengan alasan spesifik, TIDAK
    ditebak. WARYONO_API_KEY kosong + prepare butuh captcha -> phase
    menunggu dengan alasan jelas (bukan blocked, bukan retry).
  - v4.3: engine SeoFast KEEMPAT (seo-fast.bz — Surfing + Surat +
    Transitions + YouTube jalur DESKTOP), thread latar independen.
    Alur dari JS frontend publik seo-fast.bz (login.js, head.js,
    work_jump_youtube.js — BUKAN /webapp/, yang 403 tanpa
    X-App-Token): login POST ajax/ajax_login.php {sf: l_entrance
    (token per-halaman, dibaca dari /login — JANGAN hardcode),
    logusername, logpassword, ...} -> sukses kalau respons '0';
    saldo dibaca dari parse HTML halaman login ("Основной счёт …
    Рублей" di sidebar, v4.3.7 — infoall.php DITINGGALKAN: live
    menjawab HTML menu walau sudah 2x diperbaiki, v4.3.3 & v4.3.6);
    ajax_surfing_all.php {sf: viewing_surfing, id} -> GET URL
    advertiser -> tunggu timer 10-60 detik -> verifikasi delta saldo
    (test_pay DICOMMENT-OUT di frontend — kredit kemungkinan
    server-side, TIDAK ADA endpoint klaim yang bisa dipanggil);
    Surat start POST /site_mails/ajax/ajax_mails_all.php
    {sf: viewing_mails, id} (tanpa klaim — kredit saat baca);
    Transitions start POST viewing_transitions.php
    {sf: start_transitions, id} -> GET URL -> tunggu timer -> klaim
    POST /site_transitions/ajax/ajax_transitions_all.php
    {sf: test_pay, id} (data=='0' = dibayar, logika terbalik);
    YouTube start POST /site_youtube/ajax/ajax_youtube_nobd.php
    {sf: start_youtube_view_y, id, hash, go-jump: true, type_viev}
    -> GET r.url -> tunggu timer -> klaim POST /statica/ajax/
    ajax-youtube-external.php {hash} -> result=='success'.
    VK/Telegram/TikTok, Tests, Tasks TIDAK DIDUKUNG (aksi sosial
    diverifikasi / butuh baca+jawab / kerja manual + review manusia).
    Anti-bot: Yandex SmartCaptcha (sitekey 4uJL8Ux12Ai5TFZtPamOIgL4
    evbtTq93Veqo1wnv di /login) + fingerprint cookie — Waryono
    HANYA bisa Turnstile/hCaptcha, jadi captcha yang muncul ->
    BLOCKED dengan alasan spesifik, jangan ditebak atau pura-pura
    sukses. Default STOPPED (SEOFAST_ENABLED=0); start/stop lewat
    POST /seofast/control + tombol di /status. TIDAK ADA alur PIN
    di SeoFast (login tidak memakai PIN) — action "pin" di control
    dibalas 400 dengan penjelasan itu.
  - v4.4.0: engine WMRFast KELIMA (wmrfast.com — YouTube + Transitions
    ke situs, saldo RUB), thread latar independen. Porting script
    bot.py (924 baris, dari user 8 Des 2026): login username/password
    via GET / (hash1/hash2) + captcha angka 5 digit newcaptcha2.php
    + POST login_ajax.php + POST login.php; kunjungan pra-login
    https://wmrfast.com/?r=2367798 sebelum SETIAP login (gagal tidak
    memblokir login); saldo dari #osn_money;
    YouTube GET serfing_ytn.php -> POST ajax_vyt.php -> tunggu timer
    x1,3+2 -> klaim POST ajax_vyt132.php (Referer
    bestnetvideo1.blogspot.com); Transitions GET serfingnew.php ->
    GET view_sitesnew.php (cookie viewserf + hash/sid dari
    localStorage) -> tunggu timer+3 -> klaim POST check_serf_new.php
    {hash, sid, mt} dengan token mt = XOR key 'k29as8D!qP' + Base64
    + telemetri. Cooldown 1-1,5 jam/siklus, jeda 2-4 detik antar
    tugas. Reward VERIFIED hanya dari delta saldo.
    BATAS JUJUR v4.4.0: login SELALU menampilkan captcha angka 5
    digit dan TIDAK ADA solver terbukti untuk captcha gambar kustom
    ini di server (Skipcha/Waryono hanya terbukti Turnstile/Adslab;
    OCR lokal OpenCV+Tesseract ala script butuh binary + library
    yang tidak ada di Railway dan akurasinya tidak terbukti) — jadi
    engine berhenti di MENUNGGU CAPTCHA (blocked, bukan ditebak)
    sebelum login_ajax sempat dipanggil. OTP email subnet baru juga
    berhenti di MENUNGGU OTP (parser parameter ajax_user3.php
    diimplementasikan + dites, tapi tidak bisa teramati sebelum
    captcha teratasi). Klaim nyata WMRFast belum pernah jalan dari
    server ini — butuh jalur captcha terbukti dulu. Default STOPPED
    (WMRFAST_ENABLED=0); start/stop lewat POST /wmrfast/control +
    tombol di /status. TIDAK ADA auto-withdraw / referral di script.
  - v4.4.1: PROBE OCR Skipcha untuk captcha login WMRFast (bukan
    integrasi penuh). Captcha yang berhasil diunduh dikirim ke
    Skipcha in.php (method "base64" dulu, cadangan "ocr"; hasil
    HARUS 5 digit, 0,5 token/solve, token hanya kepotong kalau
    sukses menurut docs PyPI resmi Skipcha); engine lalu BERHENTI
    dengan status "PROBE OCR: ..." — login_ajax.php BELUM
    diimplementasikan di ronde ini. Nilai kode captcha TIDAK PERNAH
    ditulis ke log. 429 solver -> SolverRateLimited (backoff v4.3.8).
  - v4.4.2: Docker + Tesseract LOKAL untuk captcha login WMRFast
    (integrasi penuh, menggantikan probe v4.4.1). Dockerfile di root
    (python:3.12-slim-bookworm + apt tesseract-ocr 5.3 + pip
    opencv-python-headless + pytesseract) — Railway auto-detect
    memakai Dockerfile di root (docs resmi); railpack.json TIDAK
    lagi dipakai untuk build ini. solve_captcha_tesseract() porting
    persis bot.py solve_captcha: channel biru -> resize 4x
    INTER_CUBIC -> threshold Otsu -> padding putih 20px -> loop PSM
    (7, 8, 6) whitelist 0123456789; hasil HARUS persis 5 digit
    sebelum POST login_ajax.php (hash1/hash2/cap/username/password/
    response="123") + login.php; gagal baca -> captcha baru, maks
    5x/siklus login, lalu MENUNGGU CAPTCHA. OTP subnet baru tetap
    berhenti di MENUNGGU OTP (parser ajax_user3.php sudah ada).
    Nilai kode captcha TIDAK PERNAH ditulis ke log — diagnostik
    hanya ukuran byte + dimensi + jumlah digit per PSM. Kalau
    Tesseract tidak tersedia di image, login berhenti di MENUNGGU
    CAPTCHA dengan alasan jelas (bukan ditebak).
  - v4.4.3 (HOTFIX deploy): CMD shell-form Dockerfile v4.4.2
    ("--bind 0.0.0.0:$PORT") TIDAK mengembang di runtime Railway —
    gunicorn menerima literal "$PORT" dan crash-loop ("'$PORT' is
    not a valid port number", log Railway 22:57-23:04 WIB 8 Des
    2026; build image-nya sendiri sukses). Perbaikan: entrypoint.sh
    (exec gunicorn --bind "0.0.0.0:${PORT:-8000}" --workers 1
    --timeout 120) + Dockerfile CMD exec-form ["/entrypoint.sh"].
    Isi engine tidak berubah.
  - v4.4.4 (ROLLBACK ke Railpack, 8 Des 2026 ~23:26 WIB): Docker
    GAGAL total — deployment baru v4.4.3 bahkan tidak pernah
    dimulai (deployment ID tetap 87d54b20 dari 23:09 WIB; error
    '$PORT' terus muncul di log sampai 23:20:40 WIB, 99 error).
    Dugaan kuat: Railway meng-override CMD Docker dengan start
    command lama yang tersimpan (railpack.json + Procfile sama-sama
    berisi "--bind 0.0.0.0:$PORT" yang dijalankan tanpa shell),
    jadi perbaikan entrypoint tidak pernah terpakai. Rollback:
    Dockerfile + entrypoint.sh DIHAPUS, requirements kembali
    seperti v4.4.1 (tanpa opencv/pytesseract), Railway kembali
    memakai Railpack yang terbukti jalan (startCommand yang sama
    mengekspansi $PORT lewat shell). Konsekuensi JUJUR: OCR
    Tesseract TIDAK tersedia di Railpack — WMRFast server kembali
    MENUNGGU CAPTCHA seperti v4.4.0/v4.4.1 (bukan kegagalan baru,
    melainkan kembali ke state sebelum Docker). Kode OCR
    (solve_captcha_tesseract, lazy import) TETAP ADA di server.py
    supaya bisa dipakai lagi kalau suatu saat pindah ke Docker
    yang benar — tanpa cv2, ia mengembalikan available=False dan
    login berhenti dengan alasan jelas, server TIDAK crash.
  - v4.5.0: engine RollerCoin KEENAM (rollercoin.com — 15 mini-game,
    power). Login TANPA password: email + kode sementara dari email
    (alur terverifikasi browser 9 Des 2026: /sign-in -> captcha
    klik-gambar hamster -> kode -> /thank-you-verify -> /game;
    akun bot akhuncrypt005@gmail.com, profil "HENSON WALTER").
    Client API JSON (endpoint ditemukan dari JS bundle live:
    captcha-status, email-auth, validate-auth-code,
    user-power-data); submit skor game BELUM terverifikasi —
    play_game() BLOCKED "butuh live trace" (mekanisme diketahui:
    encode-data + WebSocket game_end_request, fungsi encode belum
    di-reverse; Coin Click = proof pertama). Captcha hamster tidak bisa
    di-solve server -> MENUNGGU CAPTCHA, diselesaikan user lewat
    Tab Web (proxy /rollercoin/web). Reward Lv1 dari REWARD_TABLE
    script ter-decode (kedua file sepakat); VERIFIED hanya dari
    delta power (satuan reward diasumsikan sama seperti total di
    user-power-data — BELUM terverifikasi). Default STOPPED
    (ROLLERCOIN_ENABLED=0);
    kontrol POST /rollercoin/control (start/stop/request_code/code/
    set_games/toggle) + tombol di /status. TIDAK ADA auto-beli
    miner / auto-withdraw / referral.
  - v4.5.1: perbaikan proxy Tab Web (laporan "Gk merespon" 9 Des
    2026 18:06 WIB — login tampil kunci i18n mentah, tombol
    CONTINUE spinner, halaman NOTFOUND): route origin /api/*,
    /locales/*, /fav/*, /pwa/*, /_next/*, /manifest.json dan
    /static/* (via before_request — route /static bawaan Flask
    membayangi route buatan) meneruskan request origin-relatif
    WebView ke rollercoin.com; POST meneruskan RAW body + Content-
    Type (JSON email-auth tidak lagi jadi body kosong); Cookie
    diteruskan dan Set-Cookie diteruskan dengan Domain= dibuang;
    respons teks JS/CSS/JSON ditulis ulang (URL absolut
    rollercoin.com -> /rollercoin/web/__host__/...); route
    /rollercoin/web/ (trailing slash) eksplisit; rewrite HTML
    juga untuk atribut content=. Akar masalah terverifikasi live
    dengan curl: /api/auth/captcha-status via proxy root = 404
    Flask, via /rollercoin/web/api/... = 400 (jawaban RollerCoin
    sendiri).
  - v4.5.2: catch-all 404 Tab Web (laporan "Setelah masuk kode
    malah gini" 9 Des 2026 18:39 WIB — captcha + kode berhasil di
    Tab Web, lalu halaman putih Flask 404). Akar masalah:
    /thank-you-verify RollerCoin berisi script
    `setTimeout(() => { location.href = '/game'; }, 1000)` —
    navigasi HARD root-relative; di WebView (origin Railway)
    '/game' jadi https://<railway>/game, dan Flask TIDAK PUNYA
    route /game (juga /thank-you-verify, /sign-in, /market, ... —
    semua 404 Flask, terverifikasi live). Perbaikan: errorhandler
    404 yang mem-proxy path tak dikenal ke rollercoin.com (sama
    seperti /rollercoin/web/<path>), kecuali denylist
    /telegram, /webhook, /start, /stop yang TETAP 404 Flask
    (keputusan tanpa Telegram + test test_no_telegram_routes).
    Jadi redirect setelah kode (dan navigasi hard lain di SPA)
    mendarat di halaman RollerCoin, bukan halaman putih Flask.
  - v4.5.3: perbaikan WebSocket Tab Web (laporan "Stuck sini
    terus, menu login pun nge bug" 9 Des 2026 19:05 WIB — Tab Web
    stuck di layar loading hamster snowman, tidak pernah lanjut
    ke menu login / game). Akar masalah TERBUKTI dari diff JS
    bundle live: rewrite `//host` di _rollercoin_rewrite_text /
    _rollercoin_rewrite_html cocok di dalam "wss://ws.rollercoin.
    com/cmd" (substring "//ws.rollercoin.com") dan mengubahnya
    menjadi "wss:/rollercoin/web/__host__/ws.rollercoin.com/cmd"
    (sama untuk wss://nws.rollercoin.com). Akibatnya socket game
    tidak pernah connect: `new WebSocket()` URL rusak melempar,
    `isSessionSocketChecked` (hanya diset saat WS nws mengirim
    profile_info) tetap false, dan app RollerCoin yang sudah login
    tidak pernah lepas dari loading — padahal halaman sign-in
    tanpa token lolos (kedua flag diset langsung). Perbaikan:
    pola `//...` memakai lookbehind (?<!:) di kedua fungsi
    rewrite (+ `//rollercoin.com` polos diganti re.sub yang sama),
    jadi wss:// tetap utuh dan connect LANGSUNG dari HP (proxy
    HTTP Flask ini tidak bisa mem-proxy WebSocket — trade-off
    jujur: host ws./nws.rollercoin.com melihat IP HP, sementara
    semua HTTP/API tetap lewat Railway). Tanpa ini /game tidak
    akan pernah jalan.
  - v4.5.4: perbaikan sesi Tab Web tidak tersimpan (laporan "Balik
    ke login lagi dia" 9 Des 2026 19:57 WIB — captcha + kode
    berhasil di Tab Web, layar loading hamster, lalu BALIK ke
    halaman login). Akar masalah TERBUKTI dari bundle JS live
    (app-CqwYlGkp.js): sesi RollerCoin BUKAN cookie — token ada
    di localStorage ("token"/"refreshToken") dan SETIAP panggilan
    API terautentikasi dikirim JS dengan header `Authorization:
    Bearer <token>` + `CSRF-Token: <isi cookie x-csrf>` (helper
    `j()` di bundle; 401 -> hapus token -> refresh -> coba lagi).
    Tapi `_rollercoin_proxy_request` hanya meneruskan User-Agent,
    Accept, Accept-Language, Cookie, Content-Type — `Authorization`
    dan `CSRF-Token` DIBUANG. Akibatnya panggilan pertama setelah
    login (`GET /api/profile/user-profile-data`) sampai ke
    RollerCoin TANPA auth -> 401 -> JS menghapus token dari
    localStorage -> refresh juga tanpa header -> 401 lagi ->
    logout -> redirect ke /sign-in. Persis urutan screenshot
    user (kode -> spinner -> loader hamster -> login lagi).
    Perbaikan: proxy kini meneruskan `Authorization`, `CSRF-Token`,
    `X-Timezone`, `X-Requested-With`. Cookie `x-csrf` sendiri
    SUDAH benar diteruskan (Set-Cookie Domain= dibuang, Path/
    Expires utuh — terverifikasi live via get-pixel); localStorage
    WebView juga sudah aktif di APK (domStorageEnabled=true).
    Header Cookie WebView TIDAK ditimpa session engine — dibuktikan
    dengan tes requests.Session lokal (header Cookie eksplisit
    menang atas cookie jar).
  - v4.5.5: sinkronisasi sesi Tab Web -> engine (laporan "Udah
    login di web tapi masih begitu gk ke save" 9 Des 2026 20:13
    WIB — Tab Web sudah login sebagai HENSON WALTER, tapi
    Pengaturan APK masih "Belum login" dan PLAY diblokir toast
    "Login dulu di Pengaturan"). Akar masalah: sesi WebView
    (localStorage token) dan sesi engine server (requests.Session
    + rollercoin_session.json) TERPISAH sejak awal dan tidak pernah
    disinkronkan. Perbaikan: action baru /rollercoin/control
    "set_session" {access_token, refresh_token, csrf_token?} —
    APK membaca token dari localStorage WebView lalu mengirimnya
    ke server (HTTPS, ke Railway user sendiri); server menyimpan
    token, lalu MEMVERIFIKASI dengan GET user-power-data SEBELUM
    mengaku login (token palsu/kedaluwarsa -> 400, bukan login
    palsu). Agar verifikasi itu bisa jalan, _api kini mengirim
    header `Authorization: Bearer <access_token>` +
    `CSRF-Token: <csrf_token>` di SETIAP panggilan API kalau token
    ada — persis helper j() di JS RollerCoin; sebelumnya _api
    TIDAK mengirim header auth sama sekali (fetch_power engine
    hanya mengandalkan cookie session, yang tidak ada untuk sesi
    impor Web). Token TIDAK PERNAH ditulis ke log; snapshot kini
    membawa "logged_in" supaya APK tahu engine sudah login dan
    tidak lagi memblokir PLAY. Tab Web juga dibuat full-screen
    di APK (kartu Cara pakai/Trade-off jadi collapsible).
  - v4.5.6: fungsi encode skor RollerCoin DI-REVERSE dari JS bundle
    live (perintah "Ayo" + "Smua game nya agar verif" 9 Des 2026
    20:35 WIB). Bukti dari bundle main-app a8e03e97...: chunk game
    (uqUrvJeCbN39...) gameFinishCallback memanggil la(result, uid)
    -> POST /api/game/encode-data/<uid> {data} -> WS
    wss://ws.rollercoin.com/cmd {cmd:"game_end_request",
    cmdval:<data dari encode-data>}; start game sama polanya
    (qe({game_number}, uid) -> POST
    /api/game/encode-start-game-data/<uid>?seccode= -> WS
    game_start_request -> game_start_response {user_game_id,
    level, cool_down}). la/qe = AES-256-CBC (key = utf8(MD5hex
    turunan UID: digit UID diurutkan + awalan UID + jumlah digit),
    IV utf8("dYQ9R99bkKLsLHad"), PKCS7, output base64 — diverifikasi
    offline: implementasi Python (pycryptodome) sepakat byte-for-byte
    dengan implementasi referensi Node dari kode JS asli di 5 test
    vector. Payload finish: {power: skor, time: Date.now(),
    user_game_id, win_status: 3=menang}; skor maks per level dari
    tabel Se di bundle (Se[game][level], Lv1 Coin Click = 6000) dan
    power yang diberikan = skor/5 (Se/5 = reward Lv1 script
    ter-decode di semua 15 game — 6000/5=1200 dst). play_game()
    kini memainkan game sungguhan: start -> tunggu durasi game ->
    finish -> tunggu game_finished_accepted, lalu engine tetap
    memverifikasi lewat DELTA POWER (VERIFIED hanya kalau power
    benar naik sebesar reward Lv1; kalau tidak, UNVERIFIED — bukan
    VERIFIED palsu). Satu game dites live dulu (Coin Click),
    baru 14 game lain satu per satu; tiap game dicatat
    VERIFIED/UNVERIFIED-nya sendiri. Dependensi baru:
    pycryptodome + websocket-client (WS game ke
    wss://ws.rollercoin.com/cmd?token=<access_token>).
  - v4.5.7: perbaikan verifikasi power game RollerCoin (laporan
    "Masih unverif" 9 Des 2026 20:54 WIB). Bukti live: submit
    game 1-3 DITERIMA RollerCoin (game_finished_accepted) tapi
    power_before/power_after sama-sama None — fetch_power lama
    hanya membaca data.total lewat parse_decimal_lenient, yang
    mengembalikan None untuk string berformat / field bersarang,
    padahal respons success=True (logged_in True). Perbaikan:
    parse_power_value (angka, string "1,200"/"1.2K"/"1,200 Gh/s",
    dict bersarang) untuk total/games/power/current_power;
    verifikasi memakai delta power GAMES dulu (hanya berubah
    saat main game), fallback delta TOTAL; pengaman satuan —
    delta >100x reward = UNVERIFIED "satuan tidak cocok", bukan
    VERIFIED palsu; refresh token sungguhan POST /api/auth/refresh
    (bundle live: refreshTokens() client web) — fetch_power
    otomatis refresh + ulangi saat 401; diagnostik bentuk
    respons user-power-data ditulis ke log kalau total/games
    tidak terbaca.
  - v4.5.9: breakdown Power Miner terpisah (permintaan NealZz
    9 Des 2026 22:01 WIB: "Nnti gnti jadi power miner ny bisa gk?")
    + KOREKSI SATUAN power (bukti screenshot Tab Web NealZz
    22:02 WIB: "MY POWER Total: 1.357 Eh/s | Bonus: +78.99%",
    saldo 0.120000 RLT, kamar penuh miner; server saat itu
    power_ghs = 1.357.081.044). Jadi power_ghs SATUANNYA GH/s,
    BUKAN H/s: 1.357.081.044 GH/s = 1,357 EH/s. Tampilan APK lama
    "284,14 MH/s" SALAH konversi 1 miliar kali (282.869.221 GH/s
    yang benar = 282,87 PH/s). fetch_power() kini juga membaca
    field `miners` (+ `bonus`) dari /api/profile/user-power-data:
    kalau field miners ada dipakai langsung, kalau tidak ada
    diturunkan dari total - games - bonus (total =
    games+miners+bonus; hasil < 0 dijepit ke 0), kalau total/games
    tidak terbaca -> miners None (bukan 0). Snapshot GET / kini
    membawa total_power (= power_ghs, dipertahankan untuk APK
    lama), games_power (sementara, dari main game) dan miners_power
    (permanen, dari miner yang dimiliki). VERIFIKASI game TIDAK
    BERUBAH: tetap delta power GAMES dulu, fallback delta TOTAL
    (lihat _play_one_game) — miners_power hanya tampilan, tidak
    dipakai verifikasi. /status menampilkan "Miner: X (permanen)
    · Game: Y (sementara)". Di akun ini Power Miner JAUH lebih
    besar dari Power Game (kamar penuh miner, power game
    terverifikasi cuma ~56 ribu) — itu NORMAL, bukan bug.
    Auto-update (tambahan NealZz 22:04 WIB: "total power sama miner
    hrus auto update klo ad miner baru"): snapshot() membaca ulang
    user-power-data tiap poll APK (throttle 10 detik, seirama poll
    status APK) selama engine sudah login — engine.power sebelumnya
    hanya diperbarui tiap iterasi loop (dan tidak pernah saat
    STOPPED), jadi miner baru tidak tampil sampai loop berikutnya.
    APK sendiri sudah poll status tiap 10 detik + ada tombol
    refresh manual di Dashboard sebagai cadangan.
  - v4.5.10: perbaikan token kedaluwarsa di tengah loop
    (pertanyaan NealZz 9 Des 2026 23:27 WIB: "Knpa ad game yg
    tidak verif?" — game 1-7 VERIFIED 15:20-15:27 WIB, game 8
    Coin Flip 15:28:46 WIB "encode-data ditolak: Not authorized",
    game 9-12 "belum login", game 13-15 belum jalan). Akar
    masalah: (1) refresh_access_token() lama MENGIRIM
    Authorization: Bearer token yang SUDAH kedaluwarsa +
    platform "web" — bukti bundle live (chunk 8548,
    refreshTokens()): refresh dikirim TANPA header auth sama
    sekali, body {"refresh_token": ...} saja; refresh lama
    diam-diam gagal (return False tanpa alasan). (2) Refresh
    hanya reaktif saat fetch_power 401 — encode-data yang
    pertama kali kena 401 (di finish, setelah token mati
    SELAMA durasi game 40-70 detik) tidak pernah memicu
    refresh. Perbaikan: _api(auth=False) untuk refresh;
    ensure_fresh_token() proaktif sebelum tiap game DAN sebelum
    finish (JWT exp < 5 menit, atau token opaque > 600 detik
    sejak didapat — access token hidup ~15 menit); start/finish
    yang ditolak "Not authorized" di-retry sekali setelah
    refresh + reconnect WS dengan token baru; _play_one_game
    juga retry "Not authorized"; kegagalan refresh kini ditulis
    ke log (tanpa token); token hasil refresh disimpan ke file
    sesi (_save_session) supaya selamat dari restart engine.
  - v4.5.8: perbaikan loop macet di game 4-8 (laporan "Gmna?"
    9 Des 2026 21:24 WIB — game 1-3 VERIFIED, game 4/5/7/8
    gagal "tidak ada game_finished_accepted", game 6 "belum
    login", lalu backoff 10 menit). Akar masalah: (1) play_game
    tidur BUTA selama durasi game — WS game ditutup server
    karena ping tidak dijawab; bukti pola waktu: game durasi
    40 dtk (1-3) lolos, game durasi 60-70 dtk (4/5/7/8) gagal
    semua di finish. Perbaikan: selama tunggu durasi, recv()
    1 dtk sekali (menjawab ping jadi pong), ping tiap 10 dtk,
    reconnect kalau WS putus, dan finish dicoba sekali lagi
    lewat WS baru kalau tidak terjawab. (2) fetch_power sempat
    BrokenPipe (14:20:26 WIB) dan langsung set logged_in=False
    — gangguan jaringan sesaat membunuh loop dan dihitung
    "belum login". Perbaikan: kegagalan jaringan / respons
    bukan JSON TIDAK mengubah logged_in, pakai bacaan power
    terakhir; play_game + _play_one_game mencoba refresh token
    dulu sebelum menyerah "belum login". (3) APK: badge per
    game di tab Games kini mengikuti status VERIFIED dari
    server (sebelumnya statis Unverified — Dashboard sudah
    Verified tapi tab Games masih Unverified semua), pesan
    error DNS tidak lagi dilabeli "modul belum terpasang",
    dan Loop kini memakai loop_count dari server (sebelumnya
    selalu 0 — "data pada nol").
  - v4.5.13 (10 Des 2026): perbaikan sesi Tab Web cepat habis +
    anti-detect manual (RALAT NealZz 06:07 WIB — SATU persentase
    manual, BUKAN mode event/normal). Akar penyebab TERBUKTI
    (screenshot 05:44 WIB = 2 menit setelah refresh engine
    22:42:10 UTC): refresh token dirotasi — engine dan WebView
    berebut satu pasang token; refresh proaktif engine sebelum tiap
    game bikin token WebView basi -> API 401 -> clearTokens() ->
    logout. localStorage WebView persisten (domStorageEnabled=true),
    bukan masalah storage. PAGE NOT FOUND muncul karena SPA
    RollerCoin punya route catch-all [...notFound] — pathname
    berawalan prefix proxy (/rollercoin/web...) tidak cocok route
    apa pun. Perbaikan: (A) endpoint baru POST /rollercoin/control
    {"action": "get_session_tokens"} (dilindungi STATUS_TOKEN sama
    seperti action control lain; token TIDAK PERNAH masuk GET /
    snapshot) — APK membaca token engine tiap poll 10 dtk dan
    menulis pasangan segar ke localStorage WebView + salinan
    SecureStore kalau beda; (B) penjaga 404 di APK (judul
    "404 | RollerCoin.com" / teks "PAGE NOT FOUND" + URL
    /rollercoin/web -> /rollercoin/web/game kalau login, atau
    /sign-in kalau tidak; muatan awal Tab Web langsung ke
    /rollercoin/web/game saat engine login); (C) refresh_access_token
    mencatat "refresh_token rotated: yes/no" (bandingkan token lama
    vs baru, TANPA nilai token). Anti-detect: SATU persentase skor
    manual yang diatur user (50-100%, default 85%) — server memakai
    itu untuk SEMUA game (tidak ada deteksi event, tidak ada mode
    event/normal); skor = skor_maks_level x persentase, diacak
    sedikit +/-2% di sekitarnya; jeda antar game acak 10-60 dtk
    (rentang bisa diatur user, default 10-60); urutan 15 game
    di-shuffle tiap loop (semua game ON tepat 1x per loop).
    Verifikasi power tetap delta power — reward yang diharapkan ikut
    menyesuaikan persentase (skor/5). BATAS JUJUR: ini hanya membuat
    pola lebih manusiawi, BUKAN tidak bisa dideteksi — jangan klaim
    anti-detect 100% aman.
  - v4.5.14 (10 Des 2026): backoff RollerCoin diperbaiki (perintah
    NealZz 14:40 WIB — "backoff jgn lama, bisa diatur di apk").
    Dua perbaikan: (A) game yang COOLDOWN = SKIP, bukan gagal —
    dulu cool_down > 0 dari games_data / game_start_response
    dikembalikan sebagai "error" sehingga menambah
    consecutive_fails dan setelah 5x memicu backoff 10-60 menit;
    sekarang play_game mengembalikan kind "cooldown" dan engine
    mencatatnya "cooldown" (dilewati, tanpa menambah gagal,
    tanpa memicu backoff); satu loop yang semua gamenya cooldown
    tidur 60 dtk lalu ulang (tidak putar panas). (B) backoff
    MAKSIMAL DIPER PENDEK + bisa diatur dari APK: ladder lama
    [10, 20, 30, 60] diganti tangga ganda dari base yang diatur
    lewat set_anti_detect (backoff_base_min / backoff_cap_min) —
    default baru base 5 mnt / cap 15 mnt -> [5, 10, 15]; APK
    mengirim nilai dari Pengaturan tiap poll, mode Lokal memakai
    nilai yang sama dari EnginePrefs.
  - v4.5.15 (10 Des 2026): statistik kumulatif RollerCoin
    PERSISTEN (keluhan NealZz 16:29 WIB — "trus reset", "gak
    tersimpan smua data nya"). Akar masalah: `total_verified_games`
    / `total_verified_power` / `loop_count` / `task_counts` /
    `game_levels` hanya field memori `RollerCoinEngine` (__init__:
    semua 0) — TIDAK PERNAH disimpan ke file, tidak seperti token
    sesi (`rollercoin_session.json`, v4.5.11). Tiap redeploy /
    restart proses, snapshot kembali 0 dan APK (yang memetakan
    snapshot 1:1) ikut menampilkan 0. Perbaikan: file baru
    `rollercoin_stats.json` DI DIREKTORI YANG SAMA dengan file sesi
    (jadi ikut Volume /data kalau dipasang, atau env
    `ROLLERCOIN_SESSION_PATH`) — simpan atomik (tmp + os.replace,
    mode 0600), muat di `__init__` (best-effort, file hilang/rusak
    = mulai 0 tanpa crash); disimpan tiap game VERIFIED, tiap loop
    selesai, dan tiap `_save_session`. TIDAK ADA token di file ini
    (hanya angka). Lapis pengaman utama tetap high-water mark di
    APK Admin v1.0.6 — tanpa Volume, file ini sama ephemeral-nya
    dengan file sesi. (Catatan: string versi GET / selama ini
    "4.5.13" walau kode sudah v4.5.14 — diperbaiki ke "4.5.15"
    di sini.)
  - v4.5.16 (10 Des 2026): solver captcha hamster RollerCoin via
    Waryono (keputusan NealZz 20:49 WIB — "Pake waryono ajh").
    Saat login kena captcha, engine mencoba solve otomatis lewat
    method `rollercoin` Waryono (0,5 token/solve, key dipakai ulang
    dari WARYONO_API_KEY yang sudah ada untuk Aviso) — kill-switch
    env ROLLERCAPTCHA_ENABLED, default "0" = perilaku lama
    (MENUNGGU CAPTCHA manual). Hasil solve: koordinat -> validate
    sendiri lalu email-auth dengan challenge yang ter-solve;
    solved/token -> request_code() biasa lagi. Challenge itu
    single-use (panggilan captcha-status baru menghanguskan yang
    lama), jadi challenge diteruskan lewat parameter, TIDAK diambil
    ulang. Guard: cek saldo dulu, maks 2 challenge, maks 4x
    validate gagal per challenge, jeda acak 2-5 dtk, throttle
    5 menit antar percobaan solver (run_loop retry _ensure_login
    tiap 30 dtk — tanpa throttle tiap retry = 1 submit baru);
    gagal -> kembali ke MENUNGGU CAPTCHA manual, TIDAK PERNAH
    infinite loop bakar saldo. PERINGATAN JUJUR: menyelesaikan
    captcha lewat solver melanggar ToS RollerCoin — akun bisa
    diblokir; solver HANYA menghilangkan langkah captcha, kode
    email tetap manual (dikirim ke email akun, dibaca user).
  - v4.5.17 (10 Des 2026): P0 umur sesi (SESSION-LIFETIME.md —
    keputusan NealZz 21:00 WIB "Perbaiki sekarang"). Akar masalah
    TERBUKTI: race rotating refresh token engine vs Tab Web; lubang
    fatal `import_web_session` menimpa token engine dengan token
    WebView basi lalu mengeset kedua token jadi None saat verifikasi
    gagal — token sehat ikut musnah. Perbaikan: (1) impor sesi Web
    diverifikasi dulu dengan client SEMENTARA sebelum token engine
    disentuh; gagal -> token lama dipertahankan utuh, TIDAK PERNAH
    di-None-kan. (2) `set_session` (tombol "Pakai Login Ini") hanya
    diterima saat engine TIDAK login; saat engine masih login
    ditolak mentah-mentah ("engine masih login — sesi tidak
    diganti"). (3) Diagnostik umur sesi di snapshot:
    token_refresh_count, token_import_failed_count,
    last_token_death_reason (tanpa nilai token). Solver Waryono
    TIDAK diubah (kill-switch default 0 tetap).
  - v4.5.18 (10 Des 2026): flag captcha nyangkut + alasan kematian
    token basi (perintah NealZz 21:31 WIB "Perbaiki semua yg masih
    eror"). Live 21:30 WIB: needs_captcha True + blocked_reason
    captcha padahal status running + game VERIFIED terus. Akar
    masalah: _ensure_login hanya MENYALAKAN flag saat login mati,
    tapi cabang "login hidup" tidak pernah membersihkannya — episode
    captcha yang pulih sendiri (refresh sukses di percobaan
    berikut) meninggalkan flag basi selamanya, dan APK memakai flag
    itu untuk memaksa Tab Web ke /sign-in. Perbaikan: (1)
    _clear_login_block() dipanggil setiap kali login terkonfirmasi
    hidup (_ensure_login 2 cabang + _restore_saved_session); hanya
    blokir LOGIN yang dibersihkan, blokir game tidak disentuh. (2)
    Snapshot melaporkan needs_captcha = flag internal DAN belum
    login (sabuk pengaman — flag basi tidak sampai ke APK). (3)
    last_token_death_reason dibersihkan saat token hidup lagi
    (refresh sukses / impor sesi sukses / submit kode sukses) —
    alasan "tidak ada refresh token" dari fase sebelum login tidak
    lagi menyesatkan. KOREKSI DIAGNOSIS: snapshot TIDAK PERNAH punya
    key "loop"/"verified_games" (key benar loop_count /
    total_verified_games) — nilai live loop_count 0 +
    total_verified_games 6 adalah angka hidup dari memori engine,
    BUKAN None dan BUKAN regresi v4.5.17; widget mentok di 45 karena
    counter server reset 0 tiap redeploy (tanpa Volume /data) +
    high-water mark APK max(45, 6) = 45 — angka naik lagi begitu
    server melewati 45. Logika game / P0 / solver / license / APK
    TIDAK diubah.
  - v4.5.19 (11 Des 2026): statistik lifetime RollerCoin di snapshot
    (perintah NealZz 07:56 WIB "Ya, deploy sekarang"). Endpoint
    GET /api/profile/games-played-count terbukti dari JS bundle
    publik RollerCoin (chunk profile-stats) + probe tanpa auth 401
    seperti endpoint yang diketahui ada; respons {success, data:
    {won, lost, total}} dengan nilai STRING. Baru:
    RollerCoinClient.fetch_lifetime_game_stats() -> (won, lost,
    total) int atau None kalau gagal (jaringan / 401 / success
    False / data bukan angka — success False HARUS None, kalau
    tidak 401 tanpa `data` terbaca (0, 0, 0)); snapshot() membawa
    games_won / games_lost / games_played_total HANYA saat engine
    login dan fetch sukses, kalau tidak key tidak ada dan APK
    memakai angka epoch. TIDAK PERNAH melempar ke pemanggil
    snapshot(); tidak disimpan ke file (angka milik RollerCoin,
    diambil live tiap snapshot). APK Admin v1.0.14 / User v1.0.13
    sudah bisa membaca field ini — habis deploy, tampilan langsung
    jadi Won/Total asli tanpa update APK. Logika game / P0 /
    solver / license / APK TIDAK diubah.
  - TIDAK ADA kendali Telegram di paket ini (sesuai keputusan user 8 Des
    2026): kontrol hanya lewat dashboard Render (Suspend/Resume service)
    dan pemantauan lewat endpoint / dan /status.

PRINSIP (dari skill android_http_bot_build):
  - Saldo & reward DESIMAL (0.07, 2.2396) — jangan pernah cast ke integer.
  - Klaim hanya VERIFIED kalau saldo terbukti naik sebesar reward; reward 0
    bukan pemasukan; saldo tidak terbaca -> UNVERIFIED.
  - Sesi login di memori; saat proses restart selalu re-login (filesystem
    Render free itu ephemeral — jangan andalkan cookie file).
  - Backoff setelah 5 gagal beruntun (5 -> 10 -> 20 -> 30 menit), lalu coba
    lagi otomatis. TIDAK PERNAH berhenti total karena gagal.
  - TIDAK ADA auto-withdraw di server ini. Withdraw tetap manual.
  - Kredensial HANYA lewat env var. API key / email TIDAK PERNAH ditulis
    ke log, dan TIDAK PERNAH ada contoh key asli di repo ini.

JUJUR soal free tier Render:
  Service gratis tidur setelah 15 menit tanpa traffic masuk — dan thread
  klaim ikut tidur bersamanya. Workaround: keep-alive gratis (UptimeRobot
  / cron-job.org) yang ping https://<service>.onrender.com/ tiap 5 menit.
  Ini BUKAN jaminan 100% nonstop: kalau Render mengubah aturan / service
  restart, engine re-login dan lanjut dari awal. History klaim disimpan
  ke file JSON (best-effort, boleh hilang saat restart).
"""

import base64
import hashlib
import hmac
import html
import json
import logging
import math
import os
import random
import re
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin

import requests
from flask import Flask, Response, jsonify, redirect, request

# Solver captcha hamster RollerCoin via Waryono (v4.5.16) — modul di
# samping server.py. Import dijaga: kalau file tidak ikut deploy,
# server tetap jalan dan engine fallback ke MENUNGGU CAPTCHA manual.
try:
    import waryono_rollercoin
except Exception:  # noqa: BLE001 - modul opsional
    waryono_rollercoin = None

# --------------------------------------------------------------------------
# Konstanta
# --------------------------------------------------------------------------

DOMAIN = "https://satoshion.top"
REFERRAL_URL = "https://satoshion.top/?ref=3179"
REFERRAL_ID = "3179"
SATOSHION_SITEKEY = "0x4AAAAAAGYcrxlCSMImLsEk"
SATOSHION_PAGEURL = "https://satoshion.top/"
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
SKIPCHA_API = "https://api.skipcha.online"
WARYONO_API = "https://api.waryono.my.id"

# Aviso (v4.0) — porting bot.php (script PHP CLI Termux) ke engine kedua.
AVISO_HOST = "https://aviso.bz"
AVISO_REFERRAL_URL = "https://aviso.bz/?r=cryptoretjeh"
AVISO_REFERRAL_CODE = "cryptoretjeh"
# UA + fingerprint persis dari script asli (Android 10 / Adreno 740) —
# situs menerima nilai-nilai ini di script; jangan diubah sembarangan.
AVISO_UA = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/150.0.0.0 Mobile Safari/537.36")

# Kronaz (v4.2) — engine ketiga. kronaz.com: PTC Rusia sekeluarga Aviso
# ("Новый Букс KRONAZ"). API JSON murni, UA Chrome 137 Android (script
# v2). Saldo akun dalam KOPECK (/100 = RUB); reward Crane dalam
# MIKRO-RUB (/1.000.000 = RUB) — desimal, jangan cast int. Reward
# Surfing/YouTube dalam kopeck (/100 = RUB, asumsi satuan uang situs).
# Mining: blok (desimal), power MP (1 MP = 1 blok/jam), uang kopeck.
KRONAZ_HOST = "https://kronaz.com"
KRONAZ_REFERRAL_URL = "https://kronaz.com/?ref=13859"
KRONAZ_REFERRAL_CODE = "13859"
KRONAZ_UA = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/137.0.0.0 Mobile Safari/537.36")
KRONAZ_MICRO = 1000000.0
KRONAZ_MAX_CLAIM_TRIES = 6
KRONAZ_MAX_FINISH_TRIES = 4
KRONAZ_FALL_WAIT_EXTRA_S = 0.8  # script: tunggu land + 0.8 dtk
KRONAZ_FALL_WAIT_MAX_S = 300  # pengaman: jangan tunggu jatuh > 5 menit
KRONAZ_CD_MIN_S = 13  # script v2: jeda setelah ronde = cooldown + 13-18 dtk
KRONAZ_CD_MAX_S = 18
KRONAZ_SOLVER_TIMEOUT_S = 300  # script v2: deadline poll Turnstile 300 dtk
KRONAZ_SOLVER_POLL_S = 3.0  # script v2: poll solver tiap ~3 dtk
KRONAZ_WAIT_RECHECK_S = 600  # tanpa WARYONO_API_KEY: cek ulang tiap 10 mnt
KRONAZ_KEEPALIVE_S = 90  # script v2: keep-alive (GET /api/me) tiap 90 dtk
KRONAZ_SURF_PULSE_S = 2.0  # frontend: heartbeat surfing tiap 2 detik
KRONAZ_VIEW_OPEN_TIMEOUT_S = 25  # GET openUrl (situs/video advertiser)
KRONAZ_MINING_CHECK_INTERVAL_S = 1800  # poll GET /api/mining tiap 30 mnt
# (HARUS < ~3 jam: storage default config.storageHours = 3 jam; kalau
# penuh, akumulasi berhenti dan produksi terbuang).
KRONAZ_MINING_COLLECT_MIN_BLOCKS = 0.01  # frontend: tombol collect
# aktif kalau chargeUnits >= 0,01 blok.
KRONAZ_CRANE_ACCESS_REQUIRED_DEFAULT = 3  # frontend: aktivasi kran
# butuh menyelesaikan N tugas dulu (access.required, default 3).

# SeoFast (v4.3) — engine keempat. seo-fast.bz: PTC Rusia (keluarga
# yang sama dengan Aviso/Kronaz, tapi situs + endpoint berbeda).
# JALUR DESKTOP (js publik: login.js, head.js, work_jump_youtube.js)
# — JANGAN pakai /webapp/ (403 "hanya dari aplikasi", butuh
# X-App-Token yang cara hitungnya tidak ada di strings APK).
# Saldo RUB desimal (parse HTML homepage "Основной счёт", v4.3.7;
# infoall.php DITINGGALKAN). Timer surfing
# publik 10-60 detik (REPORT.md /tmp/seofast-inv).
SEOFAST_HOST = "https://seo-fast.bz"
# UA desktop (situs desktop; UA Android TIDAK dipakai di sini).
SEOFAST_UA = DEFAULT_UA
# Sitekey Yandex SmartCaptcha yang teramati di halaman /login
# (8 Des 2026, fetch read-only). Dipakai HANYA untuk mengenali/
# melaporkan tantangan — Waryono TIDAK BISA solve SmartCaptcha
# (hanya Turnstile/hCaptcha), jadi captcha -> BLOCKED, bukan solve.
SEOFAST_SMARTCAPTCHA_SITEKEY = "4uJL8Ux12Ai5TFZtPamOIgL4evbtTq93Veqo1wnv"
SEOFAST_VIEW_OPEN_TIMEOUT_S = 25  # GET URL advertiser/video
SEOFAST_SURF_TIMER_MIN_S = 10  # timer publik surfing (detik)
SEOFAST_SURF_TIMER_MAX_S = 60
SEOFAST_YOUTUBE_TIMER_MAX_S = 300  # pengaman: jangan tunggu > 5 mnt
SEOFAST_MAILS_WAIT_S = 3  # jeda baca surat sebelum cek saldo
# Dead-task (v4.3.4): task yang start-nya DITOLAK server (JSON
# terstruktur {success:false}, mis. Surfing #335388 "Что-то пошло
# не так [1]") dilewati — jangan dicoba lagi tiap siklus. Dihapus
# kalau id hilang dari daftar 3 siklus berturut-turut, atau maks
# 24 jam sejak pertama ditolak. Pass tanpa verifikasi + task mati
# -> jeda panjang sebelum siklus berikut (bukan 30-60 detik).
SEOFAST_DEAD_TASK_TTL_S = 24 * 3600
SEOFAST_DEAD_TASK_MISS_CYCLES = 3
SEOFAST_DEAD_PASS_SLEEP_S = 600
# Fingerprint login (online.js): info_monitor = resolusi layar,
# cashe_pl = plugin browser (NONE kalau tidak ada), video_gpu =
# renderer WebGL (error_br1 kalau WebGL tidak ada). Nilai desktop
# yang konsisten dengan UA di atas; dikirim apa adanya, bukan
# hasil hitung browser nyata.
SEOFAST_INFO_MONITOR = "1920|1040|1920|1080|24|24"
SEOFAST_CASHE_PL = "NONE"
SEOFAST_VIDEO_GPU = "error_br1"
# Link pendaftaran SeoFast (dari user 8 Des 2026 15:16 WIB, situs
# asli terverifikasi 200 OK). Dikunjungi sebelum SETIAP login
# (seperti Satoshion/Aviso/Kronaz) — gagal tidak memblokir login.
# Atribusi server tidak bisa diverifikasi dari client.
SEOFAST_REFERRAL_URL = "https://seo-fast.ru/?r=3212676"
SEOFAST_REFERRAL_CODE = "3212676"

# WMRFast (v4.4.0) — engine kelima. wmrfast.com: PTC Rusia
# (keluarga yang sama dengan Aviso/Kronaz/SeoFast, tapi situs +
# endpoint berbeda). Porting script bot.py (924 baris, dari user
# 8 Des 2026 20:31 WIB). UA Chrome 124 Windows persis script.
# Saldo RUB desimal dari #osn_money (parse_rub). Cooldown
# 1-1,5 jam/siklus seperti script; jeda 2-4 detik antar tugas.
# Token mt klaim Transitions: XOR key 'k29as8D!qP' + Base64 (script
# generate_mt_token) — key ini BUKAN kredensial, melainkan konstanta
# telemetri dari script; jangan disamakan dengan API key.
# Captcha login: angka 5 digit (newcaptcha2.php) yang di-solve
# script secara lokal pakai OpenCV+Tesseract — v4.4.2 server sempat
# memakai Tesseract lokal yang sama (Docker + tesseract-ocr 5.3),
# tapi Docker GAGAL deploy di Railway dan di-rollback ke Railpack
# (v4.4.4): di Railpack Tesseract TIDAK tersedia, jadi login kembali
# berhenti di MENUNGGU CAPTCHA seperti v4.4.0/v4.4.1; gagal baca
# maks 5x -> MENUNGGU CAPTCHA (kalau OCR tersedia).
# OTP email subnet baru: parser parameter ajax_user3.php ada
# (parse_subnet_otp_params), tapi tidak bisa teramati sebelum
# captcha teratasi — engine berhenti di MENUNGGU OTP.
WMRFAST_HOST = "https://wmrfast.com"
# Link pendaftaran WMRFast (dari user 8 Des 2026 20:40 WIB).
# Dikunjungi sebelum SETIAP login (seperti Satoshion/Aviso/Kronaz/
# SeoFast) — gagal tidak memblokir login. Atribusi server tidak
# bisa diverifikasi dari client; referral hanya berlaku untuk akun
# baru yang daftar lewat link, akun lama tidak bisa diubah.
WMRFAST_REFERRAL_URL = "https://wmrfast.com/?r=2367798"
WMRFAST_REFERRAL_CODE = "2367798"
WMRFAST_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
              "AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0.0.0 Safari/537.36")
WMRFAST_MT_KEY = "k29as8D!qP"
WMRFAST_YT_CLAIM_ORIGIN = "https://bestnetvideo1.blogspot.com"
WMRFAST_LOGIN_MAX_ATTEMPTS = 5  # script: max 5 percobaan login
WMRFAST_CYCLE_COOLDOWN_MIN_S = 3600  # script: 1-1,5 jam/siklus
WMRFAST_CYCLE_COOLDOWN_MAX_S = 5400
WMRFAST_DELAY_BETWEEN_TASKS_MIN_S = 2.0  # script: jeda 2-4 detik
WMRFAST_DELAY_BETWEEN_TASKS_MAX_S = 4.0
WMRFAST_WAIT_MAX_S = 300  # pengaman: jangan tunggu timer > 5 mnt
WMRFAST_YT_WAIT_FACTOR = 1.3  # script: tunggu timer x1,3 + 2 detik
WMRFAST_YT_WAIT_EXTRA_S = 2
WMRFAST_WEB_WAIT_EXTRA_S = 3  # script: tunggu timer + 3 detik

# Klasifikasi error solver Waryono — porting solver_err_map() dari
# script Kronaz v2 (KRONAZ-BOT-REFERENCE-v2.php). Dipakai engine Kronaz
# untuk memutuskan: fatal -> engine berhenti (blocked); rate -> tunggu
# lalu retry; retry -> coba lagi (dibatasi per ronde).
WARYONO_FATAL_ERRORS = {
    "ERROR_KEY_DOES_NOT_EXIST", "ERROR_WRONG_USER_KEY",
    "ERROR_ZERO_BALANCE", "ERROR_NO_SUCH_METHOD",
    "ERROR_BAD_PARAMETERS", "ERROR_METHOD_NOT_SPECIFIED",
    "ERROR_WRONG_METHOD", "ERROR_BAD_REQUEST",
}
WARYONO_RATE_ERRORS = {
    "ERROR_REQUEST_COOLDOWN", "ERROR_TOO_MANY_REQUESTS",
    "ERROR_RATE_LIMIT", "ERROR_NO_SLOT_AVAILABLE",
    "ERROR_SLOT_NOT_AVAILABLE",
}


def classify_waryono_error(message):
    """-> "fatal" | "rate" | "retry" dari teks error solver (cocokkan
    substring — SolveError membawa pesan mentah "Waryono: ERROR_...").
    Tidak dikenal -> "retry" (bukan fatal: jangan matikan engine untuk
    error yang belum dipetakan)."""
    text = (message or "").upper()
    for code in WARYONO_FATAL_ERRORS:
        if code in text:
            return "fatal"
    for code in WARYONO_RATE_ERRORS:
        if code in text:
            return "rate"
    return "retry"


def valid_turnstile_token(token):
    """Validasi token Turnstile seperti sol_tok() di script v2: buang
    prefix "OK|", panjang >= 100, charset token, dan BUKAN pesan error
    (ERROR/CAPCHA/WRONG/OK/INTERNAL). Token invalid -> retry solve,
    bukan dikirim ke situs."""
    tok = (token or "").strip()
    if tok.upper().startswith("OK|"):
        tok = tok[3:].strip()
    if len(tok) < 100:
        return False
    if not re.fullmatch(r"[A-Za-z0-9._~+/=\-]+", tok):
        return False
    if re.match(r"^(ERROR|CAPCHA|WRONG|OK|INTERNAL)", tok, re.I):
        return False
    return True

# SATU lock bersama untuk SEMUA panggilan solver captcha (Skipcha +
# Waryono, engine Satoshion + Aviso): solve tidak pernah jalan
# bersamaan dari dua engine — antre satu per satu (hemat token,
# hemat beban). Dipegang selama submit+polling _solve.
SOLVER_LOCK = threading.Lock()

# Epsilon perbandingan desimal — 2.3096 - 2.2396 dalam float adalah
# 0.06999999999999984, bukan persis 0.07 (pelajaran dari bug APK v2.0.0).
EPSILON = 1e-9

# Baca-ulang saldo verifikasi (v4.3.1 — perbaikan baca basi).
# Bukti bug (Aviso, 8 Des 2026): klaim Surf +0,031 RUB MASUK di situs
# (saldo 2,09 -> 2,13) tapi bacaan pertama server tetap 2,09 — saldo
# yang disajikan situs bisa basi sesaat setelah klaim (cache sisi
# server / update asinkron). Satu bacaan saja membuat klaim yang
# berhasil tercatat UNVERIFIED. Karena itu saldo sesudah klaim dibaca
# ulang dari GET baru (maks BALANCE_VERIFY_REREADS kali, jeda
# BALANCE_VERIFY_DELAY_S detik) sampai delta >= reward; kalau semua
# bacaan tetap tanpa delta -> UNVERIFIED (bukan VERIFIED palsu).
BALANCE_VERIFY_REREADS = 2
BALANCE_VERIFY_DELAY_S = 2.0

HISTORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "history.json")
MAX_HISTORY = 500
MAX_LOG_LINES = 100

# Jeda backoff setelah 5 gagal beruntun (menit): 10 -> 20 -> 30 -> 60.
# v4.3.8: naik dari [5, 10, 20, 30] — backoff 5 menit terbukti tidak
# memulihkan rate limit solver (loop 429 Satoshion 8 Des 2026).
BACKOFF_DELAYS_MIN = [10, 20, 30, 60]
MAX_CONSECUTIVE_FAILS = 5

# Jeda loop klaim (sama seperti APK v2.0.3 / script):
SUCCESS_DELAY_MIN_S = 2
SUCCESS_DELAY_MAX_S = 4
WAIT_DELAY_S = 60
FAIL_DELAY_S = 10
LOGIN_FAIL_DELAY_S = 10
# v4.3.8 (R3): jeda sebelum percobaan login pertama pasca-start — memberi
# waktu rate limit solver pulih setelah restart proses. Bukan perbaikan
# akar masalah 429 (request pertama pun bisa ditolak), hanya pengurang
# risiko; backoff 429 langsung (R1) yang menghentikan loop.
STARTUP_DELAY_S = 30
SESSION_DEAD_DELAY_S = 2
MAX_STATUS_POLLS = 30
STATUS_POLL_INTERVAL_S = 1.0

# Task lain (porting APK v2.0.4): interval minimum antar percobaan
# Faucet Biasa (60 detik) — seperti FAUCET_MIN_INTERVAL_MS di APK.
FAUCET_MIN_INTERVAL_S = 60

# --------------------------------------------------------------------------
# Konfigurasi (100% env var — tidak ada kredensial di file/repo)
# --------------------------------------------------------------------------


def _env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return float(default)


class Config:
    email = os.environ.get("SATOSHION_EMAIL", "").strip()
    solver_key = os.environ.get("SOLVER_API_KEY", "").strip()
    solver = os.environ.get("SOLVER", "skipcha").strip().lower()
    if solver not in ("skipcha", "waryono"):
        solver = "skipcha"
    # Interval polling solver (detik) — default 2 (APK v2.0.3).
    poll_interval = _env_float("POLL_INTERVAL", 2.0)
    solve_timeout = _env_float("SOLVE_TIMEOUT", 180.0)
    port = int(os.environ.get("PORT", "10000"))
    # Task lain (Wheel / Hack / Faucet Biasa) — default nyala; matikan
    # dengan EXTRA_TASKS=0 (nilai 0/false/no/off dianggap mati).
    # Daily Check-in + Bitcoin Mining Collect (v3) ikut toggle yang sama.
    extra_tasks = os.environ.get("EXTRA_TASKS", "1").strip().lower() not in (
        "0", "false", "no", "off", "")
    # Bitcoin Mining Collect — interval minimum antar collect (jam),
    # default 6 (env MINING_COLLECT_INTERVAL_HOURS). Minimal 1 jam
    # supaya tidak spam collect (mined sats menumpuk pelan: ~0.93
    # sats/24h di hashrate user 8 Des 2026).
    mining_collect_interval_h = max(
        1.0, _env_float("MINING_COLLECT_INTERVAL_HOURS", 6.0))
    # Token opsional untuk melindungi GET / dan /status (dipakai APK /
    # widget). Kosong = publik seperti sekarang; kalau diisi, request
    # harus membawa header X-Status-Token atau query ?token= yang sama,
    # kalau tidak dibalas 401. Token TIDAK PERNAH ditulis ke log.
    status_token = os.environ.get("STATUS_TOKEN", "").strip()

    # Aviso (v4.0) — kredensial + key Waryono HANYA lewat env var.
    # AVISO_USERNAME / AVISO_PASSWORD: akun aviso.bz user (diisi sendiri
    # di Railway; TIDAK PERNAH ditulis ke log — username disamarkan).
    # WARYONO_API_KEY: key solver Waryono untuk captcha Aviso (opsional;
    # kalau kosong, task yang kena captcha di-skip, bukan ditebak).
    # SOLVER_API_KEY yang sudah ada TETAP untuk Satoshion (Skipcha) —
    # jangan dipakai untuk Waryono.
    # AVISO_ENABLED: "1" = engine Aviso jalan otomatis setelah deploy;
    # default "0" = STOPPED (mode aman — start manual lewat
    # POST /aviso/control atau tombol di /status).
    aviso_username = os.environ.get("AVISO_USERNAME", "").strip()
    aviso_password = os.environ.get("AVISO_PASSWORD", "").strip()
    waryono_key = os.environ.get("WARYONO_API_KEY", "").strip()
    aviso_enabled = os.environ.get("AVISO_ENABLED", "0").strip().lower() in (
        "1", "true", "yes", "on")

    # Kronaz (v4.2) — kredensial HANYA lewat env var.
    # KRONAZ_EMAIL / KRONAZ_PASSWORD: akun kronaz.com user (diisi
    # sendiri di Railway; email disamarkan di log/JSON).
    # KRONAZ_ENABLED: "1" = engine Kronaz jalan otomatis setelah
    # deploy; default "0" = STOPPED (mode aman — start manual lewat
    # POST /kronaz/control atau tombol di /status).
    kronaz_email = os.environ.get("KRONAZ_EMAIL", "").strip()
    kronaz_password = os.environ.get("KRONAZ_PASSWORD", "").strip()
    kronaz_enabled = os.environ.get("KRONAZ_ENABLED", "0").strip().lower() in (
        "1", "true", "yes", "on")

    # SeoFast (v4.3) — kredensial HANYA lewat env var.
    # SEOFAST_USERNAME / SEOFAST_PASSWORD: akun seo-fast.bz user
    # (login pakai E-mail; diisi sendiri di Railway; username
    # disamarkan di log/JSON). WARYONO_API_KEY yang sudah ada TIDAK
    # dipakai engine ini — Yandex SmartCaptcha tidak bisa di-solve
    # Waryono (hanya Turnstile/hCaptcha).
    # SEOFAST_ENABLED: "1" = engine SeoFast jalan otomatis setelah
    # deploy; default "0" = STOPPED (mode aman — start manual lewat
    # POST /seofast/control atau tombol di /status).
    seofast_username = os.environ.get("SEOFAST_USERNAME", "").strip()
    seofast_password = os.environ.get("SEOFAST_PASSWORD", "").strip()
    seofast_enabled = os.environ.get("SEOFAST_ENABLED", "0").strip().lower() in (
        "1", "true", "yes", "on")

    # WMRFast (v4.4.0) — kredensial HANYA lewat env var.
    # WMRFAST_USERNAME / WMRFAST_PASSWORD: akun wmrfast.com user
    # (diisi sendiri di Railway; username disamarkan di log/JSON).
    # Captcha angka 5 digit login (newcaptcha2.php): v4.4.2 sempat
    # solve LOKAL pakai Tesseract (Docker + tesseract-ocr) — login
    # dilanjutkan ke login_ajax.php + login.php; gagal baca maks
    # 5x -> MENUNGGU CAPTCHA. v4.4.4 ROLLBACK ke Railpack: Tesseract
    # TIDAK tersedia, login berhenti di MENUNGGU CAPTCHA dengan
    # alasan jelas (kode OCR tetap ada, lazy import).
    # WMRFAST_ENABLED: "1" = engine WMRFast jalan otomatis setelah
    # deploy; default "0" = STOPPED (mode aman — start manual lewat
    # POST /wmrfast/control atau tombol di /status).
    wmrfast_username = os.environ.get("WMRFAST_USERNAME", "").strip()
    wmrfast_password = os.environ.get("WMRFAST_PASSWORD", "").strip()
    wmrfast_enabled = os.environ.get("WMRFAST_ENABLED", "0").strip().lower() in (
        "1", "true", "yes", "on")

    # RollerCoin (v4.5.0) — TANPA password: login email + kode
    # sementara dari email (alur terverifikasi browser 9 Des 2026).
    # ROLLERCOIN_EMAIL: diisi sendiri di Railway (email akun bot).
    # ROLLERCOIN_ENABLED: "1" = engine RollerCoin jalan otomatis
    # setelah deploy; default "0" = STOPPED (mode aman — start
    # manual lewat POST /rollercoin/control atau tombol di /status).
    rollercoin_email = os.environ.get("ROLLERCOIN_EMAIL", "").strip()
    rollercoin_enabled = os.environ.get("ROLLERCOIN_ENABLED", "0").strip().lower() in (
        "1", "true", "yes", "on")
    # Solver captcha hamster RollerCoin via Waryono (v4.5.16) —
    # kill-switch. ROLLERCAPTCHA_ENABLED: "1" = solver aktif saat
    # captcha muncul; default "0" = perilaku lama (MENUNGGU CAPTCHA
    # manual). API key dipakai ulang dari WARYONO_API_KEY (sudah ada
    # untuk Aviso) — BUKAN var baru. Peringatan jujur: menyelesaikan
    # captcha lewat solver melanggar ToS RollerCoin — akun bisa
    # diblokir; solver HANYA menghilangkan langkah captcha, kode
    # email tetap manual.
    rollercaptcha_enabled = os.environ.get(
        "ROLLERCAPTCHA_ENABLED", "0").strip().lower() in (
        "1", "true", "yes", "on")

    @classmethod
    def configured(cls):
        return bool(cls.email and cls.solver_key)

    @classmethod
    def aviso_configured(cls):
        return bool(cls.aviso_username and cls.aviso_password)

    @classmethod
    def kronaz_configured(cls):
        return bool(cls.kronaz_email and cls.kronaz_password)

    @classmethod
    def seofast_configured(cls):
        return bool(cls.seofast_username and cls.seofast_password)

    @classmethod
    def wmrfast_configured(cls):
        return bool(cls.wmrfast_username and cls.wmrfast_password)

    @classmethod
    def rollercoin_configured(cls):
        return bool(cls.rollercoin_email)


# --------------------------------------------------------------------------
# Logging — kunci & token TIDAK PERNAH ditulis ke log
# --------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("satoshion-server")


def mask_email(email):
    """piwpiuu@gmail.com -> pi*****@gmail.com (seperti script Termux)."""
    if "@" not in email:
        return email
    local, domain = email.split("@", 1)
    if len(local) <= 2:
        return f"{local}*****@{domain}"
    return f"{local[:2]}*****@{domain}"


def mask_username(username):
    """cryptoretjeh -> cr***** (username Aviso disamarkan di log/JSON,
    seperti email Satoshion)."""
    username = (username or "").strip()
    if len(username) <= 2:
        return (username or "-") + "*****" if username else "-"
    return f"{username[:2]}*****"


def format_sats(value):
    """Tampilkan desimal sats 4 angka di belakang koma (2.2396, 0.07)."""
    if value is None:
        return "-"
    return f"{value:.4f}"


def strip_ignorable_html(html):
    """Buang isi <script>...</script>, <style>...</style>, dan komentar
    HTML <!--...--> sebelum parsing.

    Bukti live (10:13 WIB, /wheel): halaman mengandung blok
    <script>tailwind.config = {...}</script> yang ikut terbaca sebagai
    teks — isi script bisa mengandung string yang mirip tag HTML (mis.
    template '<form ...>' di JS) atau kata kunci (mis. keyframes 'spin'
    di config Tailwind) sehingga parser salah mengenali form. Komentar
    juga bisa menyembunyikan form yang sudah tidak dipakai."""
    text = html or ""
    text = re.sub(r"<script\b[^>]*>.*?</script>", " ",
                  text, flags=re.I | re.S)
    text = re.sub(r"<style\b[^>]*>.*?</style>", " ",
                  text, flags=re.I | re.S)
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    return text


def strip_tags(html):
    return re.sub(r"<[^>]+>", " ", strip_ignorable_html(html))


def strip_ws(text):
    return re.sub(r"\s+", " ", text or "").strip()


# --------------------------------------------------------------------------
# Parser form HTML — porting companion SatoshionClient.kt (v2.0.3/v2.0.4).
# Nama field TIDAK di-hardcode: dibaca dari halaman, bukan ditebak.
# Kalau form tidak dikenali, pemanggil JANGAN POST.
# --------------------------------------------------------------------------


def extract_form_inputs(html):
    """Semua input <input name=... value=...> + <select> (opsi selected,
    atau opsi pertama kalau tidak ada yang terpilih — perilaku browser).
    Dipakai pemilih "Spins at once" di halaman Wheel (default x1).
    Isi <script>/<style> dibuang dulu (lihat strip_ignorable_html)."""
    html = strip_ignorable_html(html)
    out = {}
    for tag in re.finditer(r"<input\b[^>]*>", html or "", re.I):
        name = re.search(r'name\s*=\s*"([^"]+)"', tag.group(0), re.I)
        if not name:
            continue
        value = re.search(r'value\s*=\s*"([^"]*)"', tag.group(0), re.I)
        out[name.group(1)] = value.group(1) if value else ""
    for sel in re.finditer(
            r'<select\b[^>]*name\s*=\s*"([^"]+)"[^>]*>(.*?)</select>',
            html or "", re.I | re.S):
        name, inner = sel.group(1), sel.group(2)
        options = re.findall(r"<option\b([^>]*)>(.*?)</option>", inner,
                             re.I | re.S)
        if not options:
            continue
        chosen = next(
            (o for o in options if re.search(r"\bselected\b", o[0], re.I)),
            options[0])
        value = re.search(r'value\s*=\s*"([^"]*)"', chosen[0], re.I)
        out[name] = (value.group(1) if value
                     else strip_tags(chosen[1]).strip())
    return out


def detect_submit_field_name(html):
    """Nama tombol submit form (input/button type=submit yang punya name)."""
    for tag in re.finditer(r"<(?:input|button)\b[^>]*>", html or "", re.I):
        type_m = re.search(r'type\s*=\s*"([^"]+)"', tag.group(0), re.I)
        if not type_m or type_m.group(1).lower() != "submit":
            continue
        name = re.search(r'name\s*=\s*"([^"]+)"', tag.group(0), re.I)
        if name:
            return name.group(1)
    return None


def _form_has_submit_control(inner):
    """True kalau form punya kontrol submit: <input>/<button>
    type=submit, atau <button> tanpa atribut type (default-nya submit
    di dalam form). Dipakai guard extract_forms supaya form kosong /
    hantu (tanpa input dan tanpa tombol submit) tidak dianggap form."""
    for tag in re.finditer(r"<(?:input|button)\b[^>]*>", inner or "", re.I):
        tag_text = tag.group(0)
        type_m = re.search(r'type\s*=\s*"([^"]+)"', tag_text, re.I)
        if tag_text.lower().startswith("<button") and not type_m:
            return True
        if type_m and type_m.group(1).lower() == "submit":
            return True
    return False


def extract_forms(html):
    """Semua form <form ...>...</form>: action + method + input + inner HTML.
    Isi <script>/<style>/komentar dibuang dulu supaya string '<form>'
    di dalam JS (mis. template) tidak terbaca sebagai form hantu.
    Form yang tidak punya input bernama DAN tidak punya kontrol submit
    dilewati — bukan form yang bisa di-submit."""
    out = []
    for m in re.finditer(r"<form\b([^>]*)>(.*?)</form>",
                         strip_ignorable_html(html), re.I | re.S):
        attrs, inner = m.group(1), m.group(2)
        action = re.search(r'action\s*=\s*"([^"]*)"', attrs, re.I)
        method = re.search(r'method\s*=\s*"([^"]*)"', attrs, re.I)
        inputs = extract_form_inputs(inner)
        if not inputs and not _form_has_submit_control(inner):
            continue
        out.append({
            "action": action.group(1) if action else "",
            "method": ((method.group(1) if method else "post") or "post").lower(),
            "inputs": inputs,
            "inner_html": inner,
        })
    return out


def find_form(html, marker):
    """Form yang isi dalamnya mengandung [marker] (tidak peduli huruf
    besar/kecil) — mis. form spin ("Need 1 point"), form hack
    ("HACK THE BLOCKCHAIN"), form klaim faucet ("Claim Reward").
    Marker juga dicocokkan ke atribut action form (mis. action
    "/wheel/spin" cocok untuk marker "wheel"/"spin") supaya form yang
    tombolnya hanya ikon (tanpa teks marker di dalamnya) tetap ketemu.
    None kalau tidak ada yang cocok — pemanggil JANGAN POST."""
    marker = marker.lower()
    for form in extract_forms(html):
        if (marker in strip_tags(form["inner_html"]).lower()
                or marker in form["inner_html"].lower()
                or marker in (form["action"] or "").lower()):
            return form
    return None


def extract_link_href(html, link_text):
    """Href link <a ...>teks</a> yang teksnya mengandung [link_text] —
    mis. tombol "View Ad" di halaman Faucet. None kalau tidak ada.
    Isi <script>/<style> dibuang dulu supaya link di dalam JS tidak
    terbaca sebagai link halaman."""
    for m in re.finditer(
            r'<a\b[^>]*href\s*=\s*"([^"]+)"[^>]*>(.*?)</a>',
            strip_ignorable_html(html), re.I | re.S):
        if link_text.lower() in strip_tags(m.group(2)).lower():
            return m.group(1)
    return None


def extract_button_url(html, link_text):
    """URL dari tombol <button ...>teks</button> — dari onclick
    window.open('URL') / location.href='URL', atau atribut data-href /
    data-url / href. Dipakai tombol "View Ad" di halaman Faucet yang
    berupa <button> (bukan link <a>). Hanya URL yang bisa di-GET;
    None kalau tidak ada (pemanggil JANGAN menebak URL)."""
    for m in re.finditer(r"<button\b([^>]*)>(.*?)</button>",
                         strip_ignorable_html(html), re.I | re.S):
        attrs, inner = m.group(1), m.group(2)
        if link_text.lower() not in strip_tags(inner).lower():
            continue
        for pattern in (r"window\.open\(\s*['\"]([^'\"]+)['\"]",
                        r"location\.href\s*=\s*['\"]([^'\"]+)['\"]",
                        r"location\s*=\s*['\"]([^'\"]+)['\"]"):
            found = re.search(pattern, attrs, re.I)
            if found:
                return found.group(1)
        for attr in ("data-href", "data-url", "href"):
            found = re.search(attr + r"\s*=\s*\"([^\"]+)\"", attrs, re.I)
            if found:
                return found.group(1)
            found = re.search(attr + r"\s*=\s*'([^']+)'", attrs, re.I)
            if found:
                return found.group(1)
    return None


def resolve_url(base, href):
    """Resolve URL relatif terhadap [base] (mis. "/wheel" -> absolut)."""
    if href.startswith("http://") or href.startswith("https://"):
        return href
    return urljoin(base, href)


# --------------------------------------------------------------------------
# Parser angka lenient — respons bisa angka polos, string "9554.1",
# atau desimal. JANGAN pernah cast ke int sebelum bandingkan.
# --------------------------------------------------------------------------


def parse_decimal_lenient(value):
    """Terima int/float/str numerik -> float. None kalau bukan angka."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


_POWER_UNIT_TO_GHS = {
    "eh/s": 1e9, "eh": 1e9,
    "ph/s": 1e6, "ph": 1e6,
    "th/s": 1e3, "th": 1e3,
    "gh/s": 1.0, "gh": 1.0,
    "mh/s": 1e-3, "mh": 1e-3,
    "kh/s": 1e-6, "kh": 1e-6,
    "h/s": 1e-9, "h": 1e-9,
}


def parse_power_value(value):
    """Parse nilai power RollerCoin -> float Gh/s, atau None.

    Endpoint /api/profile/user-power-data mengembalikan total/games/
    power sebagai angka (defaultData bundle live: total:0, games:0,
    ...), tapi frontend mengoersi nilainya dengan +n — di respons
    live nilainya bisa berupa string berformat ("1,200",
    "1.2K", "1,200 Gh/s"). Angka polos dianggap Gh/s, sama seperti
    satuan tabel reward Lv1. Bukti perlunya parser ini (v4.5.7):
    submit game 1-3 sudah diterima RollerCoin (game_finished_
    accepted) tapi power_before/power_after sama-sama None —
    fetch_power lama hanya memakai parse_decimal_lenient(total),
    yang mengembalikan None untuk string berformat / field
    bersarang, padahal responsnya success=True (logged_in True)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, dict):
        for key in ("power", "value", "total", "amount"):
            if value.get(key) is not None:
                return parse_power_value(value.get(key))
        return None
    if isinstance(value, str):
        text = value.strip().replace(",", "").replace(" ", "").replace("_", "")
        if not text:
            return None
        low = text.lower()
        scale = 1.0
        for suffix in ("eh/s", "ph/s", "th/s", "gh/s", "mh/s", "kh/s",
                       "h/s", "eh", "ph", "th", "gh", "mh", "kh", "h"):
            if low.endswith(suffix):
                scale = _POWER_UNIT_TO_GHS[suffix]
                low = low[: -len(suffix)]
                break
        if low and low[-1] in ("k", "m", "b", "t"):
            mult = {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12}[low[-1]]
            try:
                return float(low[:-1]) * mult * scale
            except ValueError:
                return None
        try:
            return float(low) * scale
        except ValueError:
            return None
    return None


def json_number_field(body, field):
    """Ambil angka field dari body JSON (angka polos atau string ber-quote).

    Dipakai karena format respons solver/situs tidak selalu sama dengan
    docs (kasus nyata APK v1.1.0: balance Waryono "9554.1" string).
    """
    if not body:
        return None
    # "field": 12.34  atau  "field": "12.34"  atau  "field": 12
    m = re.search(
        r'"' + re.escape(field) + r'"\s*:\s*"?(-?\d+(?:\.\d+)?)"?',
        body,
    )
    if not m:
        return None
    return parse_decimal_lenient(m.group(1))


def json_string_field(body, field):
    if not body:
        return None
    m = re.search(r'"' + re.escape(field) + r'"\s*:\s*"([^"]*)"', body)
    return m.group(1) if m else None


# --------------------------------------------------------------------------
# Solver captcha
#
# Dua solver, satu pola (submit -> polling sampai siap / ERROR / timeout):
#   Skipcha : POST form in.php {key, method, sitekey, pageurl, domain, json}
#             poll GET res.php?key&action=get&id&json=1
#   Waryono : POST JSON in.php {apikey, methods, domain, sitekey, json}
#             poll GET res.php?apikey&action=get&id&json=1
#
# Harga (terkonfirmasi dari perangkat / docs, 7-8 Des 2026):
#   Skipcha  Turnstile 0.50 token, adslab_hosted 0.2 token.
#   Waryono  Turnstile 2.3 token, Adslab 0.5 token.
#
# PERBEDAAN PENTING — Adslab:
#   Skipcha adslab_hosted mengembalikan RETURN URL satoshion.top (jalan).
#   Waryono adslab mengembalikan token JWT; sitekey yang diminta adalah
#   adslab_api_key PRIVAT milik publisher Satoshion (tidak ada di publik)
#   — UUID sebagai sitekey hampir pasti ditolak ERROR_CAPTCHA_UNSOLVABLE
#   (investigasi APK v1.3.0). Kode di bawah tetap mencoba (ekstraksi
#   sitekey dari halaman captcha, fallback UUID) dan mencatat kegagalan
#   dengan jujur; solver default adalah skipcha.
# --------------------------------------------------------------------------


class SolveError(Exception):
    pass


class SolverRateLimited(SolveError):
    """Solver menolak submit karena rate limit (HTTP 429).

    Bukan kegagalan login biasa: pemanggil harus backoff LANGSUNG tanpa
    menghabiskan 5 percobaan login, dan menghormati Retry-After bila ada.
    retry_after_s: detik dari header Retry-After (None kalau tidak ada).
    v4.3.8 — 429 terbukti berasal dari POST solver /in.php (Skipcha),
    BUKAN dari satoshion.top dan BUKAN dari submit login (loop 8 Des 2026:
    15 submit ditolak dalam ±35 menit karena 429 disamakan dengan login
    gagal biasa). Respons 429 tidak menghasilkan request_id, jadi
    kemungkinan besar tidak tertagih token — kerugian nyata adalah waktu
    lockout, bukan token (koreksi klaim lama "0,50 token per percobaan").
    """

    def __init__(self, message, retry_after_s=None):
        super().__init__(message)
        self.retry_after_s = retry_after_s


def _parse_retry_after(headers):
    """Parse header Retry-After -> detik (int) atau None.

    Menerima nilai detik ("120") maupun HTTP-date
    ("Tue, 08 Dec 2026 11:00:00 GMT"). Tanggal di masa lalu / nilai
    tidak dikenal -> None (pemanggil pakai fallback). v4.3.8.
    """
    if not headers:
        return None
    raw = headers.get("Retry-After")
    if raw is None:
        return None
    raw = str(raw).strip()
    if not raw:
        return None
    try:
        seconds = int(raw)
        return seconds if seconds >= 0 else None
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    delta = (dt - datetime.now(timezone.utc)).total_seconds()
    if delta <= 0:
        return None
    return int(delta)


def _poll_solver(poll_fn, timeout_s, poll_interval_s, method_name, emit):
    """Polling generik sampai siap / ERROR / timeout.

    poll_fn() -> ("ready", hasil) | ("error", alasan) | ("not_ready", None)
    HTTP 429 saat polling dianggap sementara (lanjut), bukan gagal.
    """
    deadline = time.time() + timeout_s
    waited = 0.0
    while time.time() < deadline:
        time.sleep(poll_interval_s)
        waited += poll_interval_s
        try:
            state, value = poll_fn()
        except requests.RequestException:
            continue  # jaringan putus sesaat -> poll lagi
        if state == "ready":
            emit(f"Hasil {method_name} didapat ({int(waited)} dtk).")
            return value
        if state == "error":
            raise SolveError(value)
        # "not_ready" -> lanjut polling
    raise SolveError(f"Timeout menunggu solve {method_name} ({int(timeout_s)} dtk)")


class SkipchaSolver:
    kind = "skipcha"

    def __init__(self, api_key, http, poll_interval=2.0, timeout=180.0):
        self.api_key = api_key
        self.http = http  # requests.Session
        self.poll_interval = poll_interval
        self.timeout = timeout

    def solve_turnstile(self, emit):
        emit("Minta token Turnstile ke Skipcha...")
        return self._solve("turnstile", SATOSHION_SITEKEY, SATOSHION_PAGEURL, emit)

    def solve_adslab(self, uuid, captcha_url, emit):
        """adslab_hosted: sitekey=UUID, hasil = return URL satoshion.top."""
        emit("Minta solve Adslab ke Skipcha...")
        return self._solve("adslab_hosted", uuid, captcha_url, emit)

    # -- OCR captcha gambar (PROBE v4.4.1, WMRFast) ----------------------
    # Paket resmi Skipcha di PyPI mendokumentasikan client.ocr(image)
    # 0,5 token/solve (token hanya kepotong kalau sukses) — tapi nama
    # method HTTP di in.php TIDAK terverifikasi dari docs (docs resmi
    # tidak bisa dibuka saat probe ditulis). Kandidat paling mungkin:
    # "base64" (standar protokol 2Captcha untuk captcha gambar);
    # cadangan: "ocr". Probe mencoba kandidat itu berurutan, maksimal
    # 2 method; hasil HARUS persis 5 digit — nilai kode TIDAK PERNAH
    # ditulis ke log. 429 -> SolverRateLimited (backoff v4.3.8).

    OCR_TIMEOUT_S = 120.0
    OCR_POLL_INTERVAL_S = 2.0

    @staticmethod
    def _ocr_error_kind(text):
        """Klasifikasi error submit OCR -> "method" | "param" | "other".

        Hanya dipakai untuk memilih kandidat fallback; error lain
        dilempar apa adanya (tidak ditebak ulang tanpa batas)."""
        t = (text or "").lower()
        if ("method" in t or "wrong_method" in t
                or "unknown_method" in t or "unsupported_method" in t):
            return "method"
        if ("numeric" in t or "min_len" in t or "max_len" in t
                or "parameter" in t or "invalid param" in t):
            return "param"
        return "other"

    def solve_ocr(self, image_bytes, emit):
        """Solve captcha GAMBAR (bytes) via Skipcha in.php/res.php.
        -> string 5 digit (validasi ^\\d{5}$) atau raise SolveError /
        SolverRateLimited. Cek saldo dulu (R5 v4.3.8): saldo 0 -> idle
        tanpa submit; cek saldo gagal -> lanjut (seperti Turnstile).
        Satu lock bersama (SOLVER_LOCK) seperti _solve."""
        with SOLVER_LOCK:
            return self._solve_ocr_inner(image_bytes, emit)

    def _solve_ocr_inner(self, image_bytes, emit):
        bal = self.balance(emit)
        if bal is not None and bal <= 0:
            raise SolveError("Saldo Skipcha 0 — isi ulang dulu, "
                             "probe OCR tidak di-submit.")
        b64 = base64.b64encode(image_bytes or b"").decode("ascii")
        # Kandidat (method, numeric): base64+numeric dulu; fallback
        # SEKALI ganti method kalau error jelas soal method, atau
        # buang param numeric kalau error jelas soal parameter.
        # Maksimal 3 submit (tidak ada retry tanpa batas).
        tried = []
        method, numeric = "base64", True
        for _ in range(3):
            if (method, numeric) in tried:
                break
            tried.append((method, numeric))
            try:
                result = self._ocr_submit_once(method, b64, numeric, emit)
            except SolverRateLimited:
                raise
            except SolveError as e:
                msg = str(e)
                if not msg.startswith("Submit OCR ditolak"):
                    raise
                kind = self._ocr_error_kind(msg)
                if kind == "method" and method != "ocr":
                    method, numeric = "ocr", True
                    continue
                if kind == "param" and numeric:
                    numeric = False
                    continue
                raise
            result = (result or "").strip()
            if not re.fullmatch(r"\d{5}", result):
                raise SolveError("Hasil OCR bukan 5 digit.")
            return result
        raise SolveError("Submit OCR ditolak semua kandidat method.")

    def _ocr_submit_once(self, method, image_b64, numeric, emit):
        """Satu submit in.php + polling res.php -> teks hasil (mentah).
        429 submit -> SolverRateLimited. Error submit membawa prefix
        "Submit OCR ditolak" supaya pemanggil bisa mengklasifikasi
        fallback (method vs param)."""
        data = {
            "key": self.api_key,
            "method": method,
            "body": image_b64,
            "json": "1",
        }
        if numeric:
            # 2Captcha: captcha angka saja, panjang tepat 5.
            data["numeric"] = "1"
            data["min_len"] = "5"
            data["max_len"] = "5"
        try:
            r = self.http.post(f"{SKIPCHA_API}/in.php",
                               data=data, timeout=30)
        except requests.RequestException as e:
            raise SolveError(f"Submit OCR gagal: {e}")
        status = json_number_field(r.text, "status")
        if status != 1:
            if r.status_code == 429:
                raise SolverRateLimited(
                    f"Submit OCR ditolak (HTTP 429): {r.text[:1000]}",
                    _parse_retry_after(r.headers))
            raise SolveError(
                f"Submit OCR ditolak (HTTP {r.status_code}): "
                f"{r.text[:200]}")
        request_id = json_string_field(r.text, "request")
        if not request_id:
            raise SolveError("Submit OCR OK tapi tidak ada request id")
        emit(f"Solve OCR terkirim (id {request_id}), menunggu...")

        def poll_fn():
            r = self.http.get(
                f"{SKIPCHA_API}/res.php",
                params={"key": self.api_key, "action": "get",
                        "id": request_id, "json": "1"},
                timeout=20,
            )
            if r.status_code == 429:
                return ("not_ready", None)
            if not (200 <= r.status_code < 300):
                return ("error", f"Poll res.php gagal (HTTP {r.status_code})")
            status = json_number_field(r.text, "status")
            if status == 1:
                result = json_string_field(r.text, "request")
                if result:
                    return ("ready", result)
                return ("error", "Solve OCR selesai tapi hasil kosong")
            request = json_string_field(r.text, "request") or ""
            if "ERROR" in request:
                return ("error", f"Skipcha: {request}")
            return ("not_ready", None)  # CAPCHA_NOT_READY

        return _poll_solver(poll_fn, self.OCR_TIMEOUT_S,
                            self.OCR_POLL_INTERVAL_S, "OCR", emit)

    def balance(self, emit):
        """GET /balance.php?apikey=... -> token. None kalau gagal."""
        try:
            r = self.http.get(f"{SKIPCHA_API}/balance.php",
                              params={"apikey": self.api_key}, timeout=20)
        except requests.RequestException as e:
            emit(f"Cek saldo Skipcha gagal: {e}")
            return None
        if r.status_code not in (200, 299) and not (200 <= r.status_code < 300):
            emit(f"Cek saldo Skipcha gagal: HTTP {r.status_code}")
            return None
        status = json_number_field(r.text, "status")
        if status is not None and status != 1:
            emit(f"Cek saldo Skipcha ditolak: {r.text[:120]}")
            return None
        value = json_number_field(r.text, "balance")
        if value is None:
            emit("Cek saldo Skipcha gagal: respons tanpa field balance.")
            return None
        return int(value)

    def _solve(self, method, sitekey, pageurl, emit):
        # Satu lock bersama (SOLVER_LOCK): solve captcha tidak pernah
        # jalan bersamaan dari dua engine — antre satu per satu.
        with SOLVER_LOCK:
            return self._solve_inner(method, sitekey, pageurl, emit)

    def _solve_inner(self, method, sitekey, pageurl, emit):
        try:
            r = self.http.post(
                f"{SKIPCHA_API}/in.php",
                data={
                    "key": self.api_key,
                    "method": method,
                    "sitekey": sitekey,
                    "pageurl": pageurl,
                    # v2.0.0 APK: docs Skipcha memakai field `domain` —
                    # kirim bersama pageurl (nilai sama).
                    "domain": pageurl,
                    "json": "1",
                },
                timeout=30,
            )
        except requests.RequestException as e:
            raise SolveError(f"Submit gagal: {e}")
        status = json_number_field(r.text, "status")
        if status != 1:
            if r.status_code == 429:
                # v4.3.8 (R1/R2/R4): 429 solver = rate limit, BUKAN login
                # gagal biasa — lempar khusus supaya login() + run_loop
                # langsung backoff tanpa menghabiskan 5 percobaan.
                # Body dilog lebih lengkap ([:1000]) khusus 429; body
                # error Skipcha tidak berisi kredensial/API key.
                raise SolverRateLimited(
                    f"Submit ditolak (HTTP 429): {r.text[:1000]}",
                    _parse_retry_after(r.headers))
            raise SolveError(f"Submit ditolak (HTTP {r.status_code}): {r.text[:200]}")
        request_id = json_string_field(r.text, "request")
        if not request_id:
            raise SolveError("Submit OK tapi tidak ada request id")
        emit(f"Solve {method} terkirim (id {request_id}), menunggu...")

        def poll_fn():
            r = self.http.get(
                f"{SKIPCHA_API}/res.php",
                params={"key": self.api_key, "action": "get",
                        "id": request_id, "json": "1"},
                timeout=20,
            )
            if r.status_code == 429:
                return ("not_ready", None)
            if not (200 <= r.status_code < 300):
                return ("error", f"Poll res.php gagal (HTTP {r.status_code})")
            status = json_number_field(r.text, "status")
            if status == 1:
                result = json_string_field(r.text, "request")
                if result:
                    return ("ready", result)
                return ("error", "Solve selesai tapi hasil kosong")
            request = json_string_field(r.text, "request") or ""
            if "ERROR" in request:
                return ("error", f"Skipcha: {request}")
            return ("not_ready", None)  # CAPCHA_NOT_READY

        return _poll_solver(poll_fn, self.timeout, self.poll_interval, method, emit)


class WaryonoSolver:
    kind = "waryono"
    TURNSTILE_COST_TOKEN = 2.3
    ADSLAB_COST_TOKEN = 0.5

    def __init__(self, api_key, http, poll_interval=2.0, timeout=180.0,
                 fetch_adslab_page=None):
        self.api_key = api_key
        self.http = http
        self.poll_interval = poll_interval
        self.timeout = timeout
        self.fetch_adslab_page = fetch_adslab_page

    def solve_turnstile(self, emit):
        emit("Minta token Turnstile ke Waryono...")
        return self._solve("turnstile", SATOSHION_SITEKEY, "https://satoshion.top", emit)

    def solve_adslab(self, uuid, captcha_url, emit):
        """Adslab Waryono -> token JWT. Lihat catatan di header file:
        sitekey yang benar adalah api key privat publisher; UUID sebagai
        fallback hampir pasti ditolak. Tetap dicoba + dicatat jujur."""
        page_html = None
        if self.fetch_adslab_page is not None:
            try:
                page_html = self.fetch_adslab_page(captcha_url)
            except Exception:
                page_html = None
        sitekey = extract_adslab_sitekey(page_html, uuid) if page_html else None
        if sitekey and sitekey != uuid:
            emit(f"Sitekey Adslab dari halaman: {sitekey}")
        else:
            emit("Sitekey Adslab tidak ditemukan di halaman, pakai UUID.")
            sitekey = uuid
        emit("Minta solve Adslab ke Waryono...")
        return self._solve("adslab", sitekey, "adslab.me", emit)

    def balance(self, emit):
        for label, params in (("json=1", {"apikey": self.api_key, "json": "1"}),
                              ("tanpa json", {"apikey": self.api_key})):
            try:
                r = self.http.get(f"{WARYONO_API}/balance.php",
                                  params=params, timeout=20)
            except requests.RequestException as e:
                emit(f"Cek saldo gagal ({label}): {e}")
                continue
            if not (200 <= r.status_code < 300):
                emit(f"Cek saldo gagal ({label}): HTTP {r.status_code}")
                continue
            status = json_number_field(r.text, "status")
            if status is not None:
                if status != 1:
                    emit(f"Cek saldo ditolak ({label}): {r.text[:120]}")
                    continue
                value = json_number_field(r.text, "balance")
                if value is None:
                    emit(f"Cek saldo gagal ({label}): tanpa field balance.")
                    continue
                return int(value)
            bare = parse_decimal_lenient(r.text.strip())
            if bare is not None:
                return int(bare)
            emit(f"Cek saldo gagal ({label}): respons tidak dikenal.")
        return None

    def solve_generic(self, method, sitekey, domain, emit, action=None,
                      cdata=None):
        """Solve generik (dipakai Aviso: hcaptcha / turnstile dengan
        domain aviso.bz; dipakai Kronaz: turnstile kronaz.com dengan
        action="crane_claim" + cData=nonce dari prepare). Method
        diteruskan apa adanya ke Waryono. action/cdata opsional supaya
        pemanggil lama (Aviso, tanpa action) tidak berubah."""
        emit(f"Minta solve {method} ke Waryono...")
        return self._solve(method, sitekey, domain, emit, action, cdata)

    def _solve(self, method, sitekey, domain, emit, action=None,
               cdata=None):
        # Satu lock bersama (SOLVER_LOCK): solve captcha tidak pernah
        # jalan bersamaan dari dua engine — antre satu per satu.
        with SOLVER_LOCK:
            return self._solve_inner(method, sitekey, domain, emit,
                                     action, cdata)

    def _solve_inner(self, method, sitekey, domain, emit, action=None,
                     cdata=None):
        payload = {
            "apikey": self.api_key,
            "methods": method,
            "domain": domain,
            "sitekey": sitekey,
            "json": 1,
        }
        # Kronaz v2: action="crane_claim", cData=nonce dari prepare.
        # Hanya dikirim kalau diisi (Aviso tidak pakai field ini).
        if action:
            payload["action"] = action
        if cdata:
            payload["cData"] = cdata
        try:
            r = self.http.post(f"{WARYONO_API}/in.php", json=payload, timeout=30)
        except requests.RequestException as e:
            raise SolveError(f"Submit gagal: {e}")
        status = json_number_field(r.text, "status")
        if status != 1:
            if r.status_code == 429:
                # v4.3.8 (R1/R2/R4): sama seperti Skipcha — 429 solver =
                # rate limit, lempar khusus supaya langsung backoff.
                raise SolverRateLimited(
                    f"Submit ditolak (HTTP 429): {r.text[:1000]}",
                    _parse_retry_after(r.headers))
            raise SolveError(f"Submit ditolak (HTTP {r.status_code}): {r.text[:200]}")
        request_id = json_string_field(r.text, "request")
        if not request_id:
            raise SolveError("Submit OK tapi tidak ada request id")
        emit(f"Solve {method} terkirim (id {request_id}), menunggu...")

        def poll_fn():
            r = self.http.get(
                f"{WARYONO_API}/res.php",
                params={"apikey": self.api_key, "action": "get",
                        "id": request_id, "json": "1"},
                timeout=20,
            )
            if r.status_code == 429:
                return ("not_ready", None)
            if not (200 <= r.status_code < 300):
                return ("error", f"Poll res.php gagal (HTTP {r.status_code})")
            status = json_number_field(r.text, "status")
            if status == 1:
                token = json_string_field(r.text, "request")
                if token:
                    return ("ready", token)
                return ("error", "Solve selesai tapi token kosong")
            request = json_string_field(r.text, "request") or ""
            if "ERROR" in request:
                return ("error", f"Waryono: {request}")
            return ("not_ready", None)  # CAPCHA_NOT_READY

        return _poll_solver(poll_fn, self.timeout, self.poll_interval, method, emit)


def extract_adslab_sitekey(html, uuid):
    """Cari sitekey Adslab asli dari HTML halaman captcha (pola APK v1.2.0).
    Fallback: UUID lain di halaman yang berbeda dari token URL."""
    if not html:
        return None
    patterns = [
        r'data-sitekey\s*=\s*"([^"]+)"',
        r"data-sitekey\s*=\s*'([^']+)'",
        r'"sitekey"\s*:\s*"([^"]+)"',
        r"'sitekey'\s*:\s*'([^']+)'",
        r'sitekey\s*=\s*"([^"]+)"',
        r"sitekey\s*=\s*'([^']+)'",
    ]
    for pat in patterns:
        m = re.search(pat, html)
        if m and m.group(1).strip():
            return m.group(1).strip()
    uuid_re = re.compile(
        r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
        r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
    )
    for m in uuid_re.finditer(html):
        if m.group(0).lower() != uuid.lower():
            return m.group(0)
    return None


# --------------------------------------------------------------------------
# Client HTTP satoshion.top — porting 1:1 dari script Python + SatoshionClient.kt
# --------------------------------------------------------------------------


def looks_like_cooldown(text):
    plain = strip_tags(text or "")
    return re.search(r"wait|cooldown|too fast|try again later", plain, re.I) is not None


class SatoshionClient:
    def __init__(self, solver, emit, session=None):
        self.solver = solver
        self.emit = emit
        # session bisa di-inject (dipakai test: FakeSession). Kalau None,
        # buat requests.Session asli.
        self.session = session if session is not None else requests.Session()
        self.session.headers.update({"User-Agent": DEFAULT_UA})
        # v4.3.8: detik Retry-After dari 429 solver terakhir (None kalau
        # tidak ada / bukan 429) — dibaca run_loop untuk jeda backoff.
        self.last_solver_retry_after_s = None

    def _headers(self, referer=None):
        return {
            "User-Agent": DEFAULT_UA,
            "Referer": referer or f"{DOMAIN}/",
            "Origin": DOMAIN,
        }

    def visit_referral(self):
        """GET link referral SEBELUM login (ref=3179). Gagal -> warning,
        login TETAP lanjut. Atribusi server tidak bisa diverifikasi client."""
        try:
            r = self.session.get(REFERRAL_URL, headers=self._headers(), timeout=25)
            if 200 <= r.status_code < 300:
                self.emit(f"Referral diterapkan (ref={REFERRAL_ID})")
                return True
            self.emit(f"Referral gagal diterapkan (HTTP {r.status_code}), "
                      "login tetap dilanjutkan.")
            return False
        except requests.RequestException as e:
            self.emit(f"Referral gagal diterapkan ({e}), login tetap dilanjutkan.")
            return False

    def login(self, email):
        """Login email + token Turnstile. Sukses kalau ada 'Log out';
        kalau tidak, coba GET /dashboard dan cek lagi (seperti script)."""
        try:
            token = self.solver.solve_turnstile(self.emit)
        except SolverRateLimited as e:
            # v4.3.8 (R1): 429 solver BUKAN login gagal biasa — kembalikan
            # penanda khusus supaya run_loop langsung backoff tanpa
            # menghabiskan 5 percobaan. POST login ke satoshion.top TIDAK
            # PERNAH tercapai di jalur ini (return di sini).
            self.last_solver_retry_after_s = e.retry_after_s
            retry_note = (f" (Retry-After: {e.retry_after_s} dtk)"
                          if e.retry_after_s is not None else "")
            self.emit(f"Login captcha gagal: solver rate-limited (HTTP 429)"
                      f"{retry_note}: {e}")
            return "rate_limited"
        except SolveError as e:
            self.emit(f"Login captcha gagal: {e}")
            return False
        # Token Turnstile TIDAK PERNAH ditulis ke log.
        try:
            r = self.session.post(
                f"{DOMAIN}/",
                data={"email": email, "cf-turnstile-response": token,
                      "login": "Log in and start earning"},
                headers=self._headers(),
                timeout=25,
            )
            if "Log out" in r.text:
                return True
            self.emit(f"Login: POST / HTTP {r.status_code}, respons: "
                      f"{strip_ws(strip_tags(r.text))[:200]}")
            d = self.session.get(f"{DOMAIN}/dashboard", headers=self._headers(),
                                 timeout=25)
            if "Log out" in d.text:
                return True
            self.emit(f"Login: GET /dashboard HTTP {d.status_code}, respons: "
                      f"{strip_ws(strip_tags(d.text))[:200]}")
            return False
        except requests.RequestException as e:
            self.emit(f"Login: exception {e}")
            return False

    def fetch_unlimited_csrf(self):
        """GET /faucet_unlimited -> csrf_token, atau None (sesi mati)."""
        try:
            r = self.session.get(f"{DOMAIN}/faucet_unlimited",
                                 headers=self._headers(), timeout=25)
            if not (200 <= r.status_code < 300):
                return None
            m = re.search(r'name="csrf_token" value="([^"]+)"', r.text)
            return m.group(1) if m else None
        except requests.RequestException:
            return None

    def submit_claim(self, csrf_token):
        """POST claim TANPA mengikuti redirect (supaya Location terbaca).
        -> ("adslab", uuid, captcha_url) | ("wait", None, None)
           | ("fail", alasan, None)"""
        try:
            r = self.session.post(
                f"{DOMAIN}/faucet_unlimited",
                data={"csrf_token": csrf_token, "claim": "1"},
                headers=self._headers(referer=f"{DOMAIN}/faucet_unlimited"),
                allow_redirects=False,
                timeout=25,
            )
        except requests.RequestException as e:
            return ("fail", f"Gagal claim: {e}", None)
        location = r.headers.get("Location", "")
        if "adslab.me/captcha?token=" in location:
            uuid = location.split("token=")[1].split("&")[0]
            url = location if location.startswith("http") else "https://adslab.me" + location
            return ("adslab", uuid, url)
        if looks_like_cooldown(r.text):
            return ("wait", None, None)
        reason = strip_ws(strip_tags(r.text))[:120]
        return ("fail", f"Gagal claim: {reason}", None)

    def fetch_adslab_page(self, captcha_url):
        """GET halaman captcha adslab (untuk ekstraksi sitekey Waryono)."""
        try:
            r = self.session.get(captcha_url, headers=self._headers(), timeout=25)
            if 200 <= r.status_code < 300:
                return r.text
            return None
        except requests.RequestException:
            return None

    def submit_adslab_return_url(self, answer_url, uuid):
        """Jalur SKIPCHA: GET return URL + token=<uuid>, ambil sub=.
        -> sub (str) atau None (disertai potongan respons mentah di log)."""
        sep = "&" if "?" in answer_url else "?"
        url = answer_url + sep + "token=" + uuid
        try:
            r = self.session.get(url, headers=self._headers(), timeout=25)
        except requests.RequestException as e:
            self.emit(f"Submit Adslab gagal: {e}")
            return None
        haystack = answer_url + "\n" + r.url + "\n" + r.text
        m = re.search(r"sub=([^&\s\"']+)", haystack)
        if m:
            return m.group(1)
        self.emit("Submit Adslab gagal. Respons mentah:\n"
                  f"URL akhir: {r.url}\n{strip_ws(strip_tags(r.text))[:300]}")
        return None

    def submit_adslab_token(self, captcha_url, uuid, jwt):
        """Jalur WARYONO: POST alc-token + token ke adslab.me, ikuti
        redirect, ambil sub= dari URL akhir / body. -> sub atau None."""
        try:
            r = self.session.post(
                captcha_url,
                data={"alc-token": jwt, "token": uuid},
                headers=self._headers(),
                allow_redirects=True,
                timeout=25,
            )
        except requests.RequestException as e:
            self.emit(f"Submit Adslab gagal: {e}")
            return None
        haystack = r.url + "\n" + r.text
        m = re.search(r"sub=([^&\s\"']+)", haystack)
        if m:
            return m.group(1)
        m2 = re.search(r"https://satoshion\.top/[^\"'\s<>]*sub=[^\"'\s<>]+", r.text)
        if m2:
            m3 = re.search(r"sub=([^&\s\"']+)", m2.group(0))
            if m3:
                return m3.group(1)
        self.emit("Submit Adslab gagal. Respons mentah:\n"
                  f"URL akhir: {r.url}\n{strip_ws(strip_tags(r.text))[:300]}")
        return None

    def check_adslab_status(self, sub):
        """Satu kali polling GET /adslab_status.php?sub=<sub>.
        -> ("done", reward_float) | ("failed"/"unknown", None)
           | ("pending", None) | ("http_error", kode) | ("error", detail)"""
        try:
            r = self.session.get(f"{DOMAIN}/adslab_status.php?sub={sub}",
                                 headers=self._headers(), timeout=25)
        except requests.RequestException as e:
            return ("error", str(e))
        if not (200 <= r.status_code < 300):
            return ("http_error", r.status_code)
        status = json_string_field(r.text, "status")
        if status == "done":
            # DESIMAL — jangan truncate: reward 0.07, bukan 0.
            reward = json_number_field(r.text, "reward")
            if reward is None:
                reward = 0.0
            self.emit(f"Status mentah: {r.text[:200]} "
                      f"(reward={format_sats(reward)} SATS)")
            return ("done", reward)
        if status in ("failed", "unknown"):
            return (status, None)
        return ("pending", None)

    def fetch_balance(self):
        """GET /balance -> saldo SATS desimal, atau None kalau gagal.
        Format/satuan endpoint BELUM terverifikasi mutlak (sats vs BTC) —
        nilai ditampilkan apa adanya dalam satuan situs."""
        try:
            r = self.session.get(f"{DOMAIN}/balance", headers=self._headers(),
                                 timeout=25)
        except requests.RequestException:
            return None
        if not (200 <= r.status_code < 300):
            return None
        value = json_number_field(r.text, "balance")
        self.emit(f"Saldo mentah /balance: {r.text[:200]} -> "
                  f"{'tidak terbaca' if value is None else format_sats(value) + ' SATS'}")
        return value

    # ---------- Fortune Wheel (v2 — porting SatoshionClient.kt v2.0.4) ----------

    def fetch_wheel_points(self):
        """GET /wheel -> jumlah poin spin, atau None kalau tidak terbaca.

        Bukti (screenshot user 8 Des 2026): "You have 0 points. Claim on
        the faucets to earn more." + panel "Spin points — 0 available".
        """
        try:
            r = self.session.get(f"{DOMAIN}/wheel", headers=self._headers(),
                                 timeout=25)
        except requests.RequestException as e:
            self.emit(f"Wheel: gagal baca poin ({e})")
            return None
        if not (200 <= r.status_code < 300):
            return None
        plain = strip_ws(strip_tags(r.text))
        m = re.search(r"You have\s+(\d+)\s+points", plain, re.I)
        if m:
            return int(m.group(1))
        m = re.search(r"(\d+)\s+available", plain, re.I)
        return int(m.group(1)) if m else None

    def spin_wheel(self, spins=1):
        """Spin Fortune Wheel x1 (default; x2/x5/x10/x25 TIDAK dipakai
        tanpa persetujuan user). -> ("spun", reported, detail)
        | ("no_points", None, None)
        | ("form_not_recognized", snippet, None) | ("failed", alasan, None).
        Form tidak dikenali -> TIDAK ADA POST yang dikirim."""
        try:
            page = self.session.get(f"{DOMAIN}/wheel", headers=self._headers(),
                                    timeout=25)
        except requests.RequestException as e:
            return ("failed", f"Wheel exception: {e}", None)
        if not (200 <= page.status_code < 300):
            return ("failed",
                    f"Halaman Wheel gagal dibuka (HTTP {page.status_code}).", None)
        plain = strip_ws(strip_tags(page.text))
        if re.search(r"You have\s+0\s+points", plain, re.I):
            return ("no_points", None, None)
        if not extract_forms(page.text):
            # Halaman /wheel tidak punya <form> sama sekali — tombol spin
            # kemungkinan digerakkan JS (fetch), bukan form. Bedakan dari
            # "form ada tapi tidak cocok" supaya log produksi jelas.
            self.emit("Form Wheel tidak dikenali: halaman /wheel tidak "
                      "punya <form> (tombol spin kemungkinan JS).")
            return ("form_not_recognized",
                    "halaman /wheel tidak punya <form>", None)
        form = (find_form(page.text, "Need 1 point")
                or find_form(page.text, "spin")
                or find_form(page.text, "wheel"))
        if form is None:
            snippet = plain[:300]
            self.emit(f"Form Wheel tidak dikenali: {snippet}")
            return ("form_not_recognized", snippet, None)
        action = (f"{DOMAIN}/wheel" if not form["action"]
                  else resolve_url(DOMAIN, form["action"]))
        form_data = dict(form["inputs"])
        spin_field = next(
            (k for k in form_data
             if k.lower() in ("spins", "spin", "count", "amount", "quantity")),
            None)
        if spin_field is not None:
            form_data[spin_field] = str(spins)
        submit_name = detect_submit_field_name(form["inner_html"])
        if submit_name is not None:
            form_data[submit_name] = form["inputs"].get(submit_name, "1")
        try:
            res = self.session.post(action, data=form_data,
                                    headers=self._headers(),
                                    allow_redirects=True, timeout=25)
        except requests.RequestException as e:
            return ("failed", f"Wheel exception: {e}", None)
        answer = strip_ws(strip_tags(res.text))
        lower = answer.lower()
        if "try again" in lower:
            return ("spun", 0.0, "Try again — tidak dapat hadiah.")
        if "not enough" in lower and "point" in lower:
            return ("no_points", None, None)
        if "won" in lower or "congrat" in lower or "you win" in lower:
            m = re.search(r"(\d+(?:\.\d+)?)\s*sats", answer, re.I)
            reward = float(m.group(1)) if m else None
            return ("spun", reward, answer[:200])
        snippet = answer[:300]
        self.emit(f"Respons Wheel tidak dikenali: {snippet}")
        return ("failed", f"Respons Wheel tidak dikenali: {snippet}", None)

    # ---------- Hack Blockchain (v2 — porting SatoshionClient.kt v2.0.4) ----------

    def fetch_hack_status(self):
        """GET /hack -> ("open", None) | ("locked", detik_atau_None)
        | ("unknown", snippet).

        Bukti (screenshot user 8 Des 2026): "BLOCK LOCKED"; "Next hack in
        2:03:59"; "once every 3 hours"."""
        try:
            r = self.session.get(f"{DOMAIN}/hack", headers=self._headers(),
                                 timeout=25)
        except requests.RequestException as e:
            self.emit(f"Hack: gagal baca status ({e})")
            return ("unknown", f"Hack exception: {e}")
        if not (200 <= r.status_code < 300):
            return ("unknown", f"Halaman Hack gagal dibuka (HTTP {r.status_code}).")
        plain = strip_ws(strip_tags(r.text))
        m = re.search(r"Next hack in\s+(\d+):(\d+):(\d+)", plain, re.I)
        if m:
            seconds = (int(m.group(1)) * 3600 + int(m.group(2)) * 60
                       + int(m.group(3)))
            return ("locked", seconds)
        if "block locked" in plain.lower() or "locked" in plain.lower():
            return ("locked", None)
        # "HACK THE BLOCKCHAIN" ada di atribut value tombol submit —
        # strip_tags menghapus atribut, jadi cek di HTML mentah.
        if "hack the blockchain" in r.text.lower():
            return ("open", None)
        return ("unknown", plain[:300])

    def run_hack(self):
        """Satu hack (hanya dipanggil kalau status Open). -> ("done",
        reported, detail) | ("captcha", jenis, None)
        | ("locked", detik, None)
        | ("form_not_recognized", snippet, None) | ("failed", alasan, None).
        Kalau respons meminta captcha, jenisnya dicatat — TIDAK ditebak."""
        try:
            page = self.session.get(f"{DOMAIN}/hack", headers=self._headers(),
                                    timeout=25)
        except requests.RequestException as e:
            return ("failed", f"Hack exception: {e}", None)
        if not (200 <= page.status_code < 300):
            return ("failed",
                    f"Halaman Hack gagal dibuka (HTTP {page.status_code}).", None)
        plain = strip_ws(strip_tags(page.text))
        m = re.search(r"Next hack in\s+(\d+):(\d+):(\d+)", plain, re.I)
        if m:
            seconds = (int(m.group(1)) * 3600 + int(m.group(2)) * 60
                       + int(m.group(3)))
            return ("locked", seconds, None)
        form = (find_form(page.text, "HACK THE BLOCKCHAIN")
                or find_form(page.text, "hack"))
        if form is None:
            snippet = plain[:300]
            self.emit(f"Form Hack tidak dikenali: {snippet}")
            return ("form_not_recognized", snippet, None)
        action = (f"{DOMAIN}/hack" if not form["action"]
                  else resolve_url(DOMAIN, form["action"]))
        form_data = dict(form["inputs"])
        submit_name = detect_submit_field_name(form["inner_html"])
        if submit_name is not None:
            form_data[submit_name] = form["inputs"].get(submit_name, "1")
        try:
            res = self.session.post(action, data=form_data,
                                    headers=self._headers(),
                                    allow_redirects=True, timeout=25)
        except requests.RequestException as e:
            return ("failed", f"Hack exception: {e}", None)
        answer = strip_ws(strip_tags(res.text))
        lower = answer.lower()
        if "turnstile" in lower:
            return ("captcha", "turnstile", None)
        if "adslab" in lower:
            return ("captcha", "adslab", None)
        if "captcha" in lower:
            return ("captcha", "captcha", None)
        if "next hack in" in lower:
            m2 = re.search(r"Next hack in\s+(\d+):(\d+):(\d+)", answer, re.I)
            seconds = None
            if m2:
                seconds = (int(m2.group(1)) * 3600 + int(m2.group(2)) * 60
                           + int(m2.group(3)))
            return ("locked", seconds, None)
        if "took" in lower or "hacked" in lower or "success" in lower:
            m3 = re.search(r"(\d+(?:\.\d+)?)\s*sats", answer, re.I)
            reward = float(m3.group(1)) if m3 else None
            return ("done", reward, answer[:200])
        snippet = answer[:300]
        self.emit(f"Respons Hack tidak dikenali: {snippet}")
        return ("failed", f"Respons Hack tidak dikenali: {snippet}", None)

    # ---------- Faucet Biasa / Watch videos (v2 — porting v2.0.4) ----------

    def fetch_faucet_info(self):
        """GET /dashboard -> ("ok", info) | ("failed", alasan)
        | ("blocked", alasan).

        Bukti (screenshot user 8 Des 2026): "Faucet — Main. Watch videos
        *auto*. Timer: 5 s, Reward: 0.2628 sats. 1. Click View Ad — the
        site opens in a new tab. 2. Stay on that tab until the timer
        finishes. 3. Come back here and press Claim Reward." + tombol
        "View Ad".

        Bukti live (10:13 WIB): fetch lama mengembalikan None — timer
        tidak terbaca dari HTML dashboard. Penyebab yang mungkin: teks
        timer terpecah tag HTML ("Timer :</span> 5 s" — strip_tags
        menyisipkan spasi), atau section Faucet dimuat via JS/AJAX
        sehingga tidak ada di HTML mentah. Karena itu pola timer/reward
        dibuat toleran spasi dan tanpa titik dua wajib, dan kegagalan
        dibedakan alasannya (bukan lagi None bisu): section tidak ada
        vs timer tidak terbaca. Tombol "View Ad" juga bisa berupa
        <button onclick> (bukan link <a>) — dicoba keduanya.

        CATATAN: timer dihitung server dari saat link iklan diklik —
        aplikasi mengunjungi URL iklan itu lewat HTTP, menunggu timer +
        buffer, lalu POST form klaim. Kalau klaim ditolak karena timer
        dianggap belum selesai (timer client-side JS yang tidak bisa
        ditiru HTTP), hasilnya Cooldown/Failed dengan bukti di log —
        task ini lalu dilaporkan BLOCKED, bukan dipaksakan.
        """
        try:
            r = self.session.get(f"{DOMAIN}/dashboard", headers=self._headers(),
                                 timeout=25)
        except requests.RequestException as e:
            self.emit(f"Faucet: gagal baca info ({e})")
            return ("failed", f"dashboard tidak bisa dibuka ({e})")
        if not (200 <= r.status_code < 300):
            return ("failed",
                    f"dashboard gagal dibuka (HTTP {r.status_code})")
        plain = strip_ws(strip_tags(r.text))
        if "watch videos" not in plain.lower():
            return ("blocked",
                    "bagian Faucet (Watch videos) tidak ada di HTML "
                    "dashboard — kemungkinan section dimuat via JS/AJAX, "
                    "bukan server-rendered")
        # Pola toleran: "Timer: 5 s", "Timer: 5s", "Timer 5 s",
        # "Timer : 5 s" (titik dua terpisah tag) — titik dua opsional.
        timer = re.search(r"Timer\s*:?\s*(\d+)\s*(?:s|detik|seconds?)\b",
                          plain, re.I)
        if not timer:
            return ("blocked",
                    "timer Faucet tidak terbaca dari dashboard (format "
                    "berubah atau timer di-render JS — angka tidak ada "
                    "di HTML mentah)")
        reward_m = re.search(
            r"Reward\s*:?\s*(\d+(?:\.\d+)?)\s*sats", plain, re.I)
        ad_href = (extract_link_href(r.text, "View Ad")
                   or extract_button_url(r.text, "View Ad"))
        form = find_form(r.text, "Claim Reward")
        return ("ok", {
            "timer_seconds": int(timer.group(1)),
            "reward_sats": float(reward_m.group(1)) if reward_m else None,
            "ad_url": resolve_url(DOMAIN, ad_href) if ad_href else None,
            "claim_action": ((f"{DOMAIN}/dashboard" if not form["action"]
                              else resolve_url(DOMAIN, form["action"]))
                             if form else None),
            "claim_inputs": form["inputs"] if form else {},
        })

    def visit_ad_url(self, ad_url):
        """Kunjungi URL iklan (langkah 1 alur Faucet) — ikuti redirect.
        True kalau HTTP 2xx."""
        try:
            r = self.session.get(ad_url, headers=self._headers(), timeout=25)
            return 200 <= r.status_code < 300
        except requests.RequestException as e:
            self.emit(f"Faucet: gagal buka iklan ({e})")
            return False

    def submit_faucet_claim(self, info):
        """POST form "Claim Reward" (langkah 3 alur Faucet). -> ("claimed",
        reported, detail) | ("cooldown", detail, None)
        | ("form_not_recognized", snippet, None) | ("failed", alasan, None).
        Form tidak dikenali -> TIDAK ADA POST yang dikirim."""
        action = info.get("claim_action")
        inputs = info.get("claim_inputs") or {}
        if not action or not inputs:
            snippet = "Form klaim Faucet tidak ditemukan di halaman dashboard."
            self.emit(snippet)
            return ("form_not_recognized", snippet, None)
        try:
            res = self.session.post(action, data=dict(inputs),
                                    headers=self._headers(),
                                    allow_redirects=True, timeout=25)
        except requests.RequestException as e:
            return ("failed", f"Faucet exception: {e}", None)
        answer = strip_ws(strip_tags(res.text))
        lower = answer.lower()
        if ("already claimed" in lower or "come back" in lower
                or "try again later" in lower or "wait" in lower):
            return ("cooldown", answer[:200], None)
        if "success" in lower or "claimed" in lower or "reward" in lower:
            m = re.search(r"(\d+(?:\.\d+)?)\s*sats", answer, re.I)
            reward = float(m.group(1)) if m else None
            return ("claimed", reward, answer[:200])
        snippet = answer[:300]
        self.emit(f"Respons klaim Faucet tidak dikenali: {snippet}")
        return ("failed", f"Respons klaim Faucet tidak dikenali: {snippet}", None)

    # ---------- Daily Check-in (v3 — screenshot /checkin 8 Des 2026) ----------

    def fetch_checkin_info(self):
        """GET /checkin -> ("available", info) | ("already", None)
        | ("form_not_recognized", snippet) | ("unknown", snippet).

        Bukti (screenshot user 8 Des 2026): kalender 30 hari, tombol
        "Check in · +0.43 sats", "Today ends in 21h 16m (server time)".
        Reward hari ini tertulis di label tombol — dipakai sebagai
        expected reward untuk verifikasi delta saldo.
        Form tidak dikenali -> TIDAK ADA POST yang dikirim."""
        try:
            r = self.session.get(f"{DOMAIN}/checkin",
                                 headers=self._headers(), timeout=25)
        except requests.RequestException as e:
            self.emit(f"Check-in: gagal baca halaman ({e})")
            return ("unknown", f"Check-in exception: {e}")
        if not (200 <= r.status_code < 300):
            return ("unknown",
                    f"Halaman Check-in gagal dibuka (HTTP {r.status_code}).")
        plain = strip_ws(strip_tags(r.text))
        lower = plain.lower()
        reward = None
        m = re.search(r"Check in\s*[·•]\s*\+?(\d+(?:\.\d+)?)\s*sats",
                      plain, re.I)
        if m:
            reward = float(m.group(1))
        form = find_form(r.text, "check in")
        if form is not None:
            return ("available", {
                "method": "form", "form": form, "reward_sats": reward,
            })
        href = extract_link_href(r.text, "Check in")
        if href:
            return ("available", {
                "method": "link", "url": resolve_url(DOMAIN, href),
                "reward_sats": reward,
            })
        if ("already" in lower or "come back tomorrow" in lower
                or "checked in" in lower):
            return ("already", None)
        if reward is not None:
            snippet = plain[:300]
            self.emit(f"Form Check-in tidak dikenali: {snippet}")
            return ("form_not_recognized", snippet)
        return ("unknown", plain[:300])

    def submit_checkin(self, info):
        """Submit check-in (form POST atau ikuti link). -> ("done",
        reported, detail) | ("already", None, None)
        | ("captcha", jenis, None)
        | ("form_not_recognized", snippet, None) | ("failed", alasan, None).
        Form tidak dikenali -> TIDAK ADA POST yang dikirim."""
        method = info.get("method")
        try:
            if method == "link":
                res = self.session.get(info["url"],
                                       headers=self._headers(),
                                       allow_redirects=True, timeout=25)
            elif method == "form":
                form = info.get("form") or {}
                action = (f"{DOMAIN}/checkin" if not form.get("action")
                          else resolve_url(DOMAIN, form["action"]))
                form_data = dict(form.get("inputs") or {})
                if not action or not form_data:
                    snippet = "Form Check-in tidak ditemukan."
                    self.emit(snippet)
                    return ("form_not_recognized", snippet, None)
                submit_name = detect_submit_field_name(
                    form.get("inner_html", ""))
                if submit_name is not None:
                    form_data[submit_name] = form_data.get(submit_name, "1")
                res = self.session.post(action, data=form_data,
                                        headers=self._headers(),
                                        allow_redirects=True, timeout=25)
            else:
                return ("form_not_recognized",
                        "Info Check-in tidak punya form/link.", None)
        except requests.RequestException as e:
            return ("failed", f"Check-in exception: {e}", None)
        if not (200 <= res.status_code < 300):
            return ("failed",
                    f"Check-in gagal (HTTP {res.status_code}).", None)
        answer = strip_ws(strip_tags(res.text))
        lower = answer.lower()
        if "already" in lower or "come back tomorrow" in lower:
            return ("already", None, None)
        if ("turnstile" in lower or "captcha" in lower
                or "adslab" in lower):
            return ("captcha", "captcha", None)
        if ("checked in" in lower or "success" in lower
                or "claimed" in lower or "earned" in lower):
            m = re.search(r"(\d+(?:\.\d+)?)\s*sats", answer, re.I)
            reward = float(m.group(1)) if m else info.get("reward_sats")
            return ("done", reward, answer[:200])
        snippet = answer[:300]
        self.emit(f"Respons Check-in tidak dikenali: {snippet}")
        return ("failed", f"Respons Check-in tidak dikenali: {snippet}", None)

    # ---------- Bitcoin Mining / Collect (v3 — screenshot /mining 8 Des 2026) ----------

    def fetch_mining_info(self):
        """GET /mining -> info dict, atau None kalau halaman tidak terbaca.

        Bukti (screenshot user 8 Des 2026): hashrate "16.1 H = 0.93 sats
        / 24 h", SPEED 0.93 sats/24h, COLLECTED 0 sats all-time, tombol
        "Collect to balance" (mined sats "in your storage, growing every
        second").

        JUJUR: mekanisme tombol Collect TIDAK terlihat dari screenshot —
        bisa berupa <form>, <a>, atau tombol JS/AJAX. Implementasi ini
        mencoba form dulu, lalu link; kalau keduanya tidak ada, field
        "collect" None dan pemanggil MELAPORKAN BLOCKED (jangan tebak
        endpoint). Jumlah sats di storage tidak terlihat angkanya di
        screenshot, jadi tidak dijadikan syarat — verifikasi tetap lewat
        delta saldo setelah collect.
        """
        try:
            r = self.session.get(f"{DOMAIN}/mining",
                                 headers=self._headers(), timeout=25)
        except requests.RequestException as e:
            self.emit(f"Mining: gagal baca halaman ({e})")
            return None
        if not (200 <= r.status_code < 300):
            return None
        plain = strip_ws(strip_tags(r.text))
        hashrate = None
        m = re.search(r"(\d+(?:\.\d+)?)\s*H\s*=", plain)
        if not m:
            m = re.search(r"(\d+(?:\.\d+)?)\s*H\b", plain)
        if m:
            hashrate = float(m.group(1))
        speed = None
        m2 = re.search(r"(\d+(?:\.\d+)?)\s*sats\s*/\s*24\s*h", plain, re.I)
        if m2:
            speed = float(m2.group(1))
        collected = None
        m3 = re.search(r"(\d+(?:\.\d+)?)\s*sats all-time", plain, re.I)
        if m3:
            collected = float(m3.group(1))
        stored = None
        m4 = re.search(r"(\d+(?:\.\d+)?)\s*sats?\s+in your storage",
                       plain, re.I)
        if m4:
            stored = float(m4.group(1))
        collect = None
        form = find_form(r.text, "collect to balance")
        if form is not None:
            collect = {"method": "form", "form": form}
        else:
            href = extract_link_href(r.text, "Collect to balance")
            if href:
                collect = {"method": "link",
                           "url": resolve_url(DOMAIN, href)}
        return {
            "hashrate_h": hashrate,
            "speed_sats_24h": speed,
            "collected_all_time": collected,
            "stored_sats": stored,
            "collect": collect,
        }

    def submit_mining_collect(self, info):
        """Jalankan Collect (form POST atau ikuti link). -> ("done",
        reported, detail) | ("empty", detail, None)
        | ("form_not_recognized", snippet, None) | ("failed", alasan, None).

        Bentuk respons Collect TIDAK diketahui dari screenshot, jadi
        aturannya: sinyal "tidak ada yang bisa di-collect" -> "empty";
        sinyal gagal jelas ("failed"/"error") -> "failed"; selain itu
        respons 2xx dianggap terkirim dan kebenaran ditentukan DELTA
        SALDO oleh pemanggil (reported None -> pakai delta). Kalau
        ternyata situs mengembalikan halaman tanpa pesan sukses, hasil
        tetap jujur: UNVERIFIED bila saldo tidak naik, bukan pemasukan.
        Mekanisme tidak dikenali -> TIDAK ADA POST yang dikirim."""
        collect = info.get("collect") or {}
        method = collect.get("method")
        try:
            if method == "link":
                res = self.session.get(collect["url"],
                                       headers=self._headers(),
                                       allow_redirects=True, timeout=25)
            elif method == "form":
                form = collect.get("form") or {}
                action = (f"{DOMAIN}/mining" if not form.get("action")
                          else resolve_url(DOMAIN, form["action"]))
                form_data = dict(form.get("inputs") or {})
                if not action or not form_data:
                    snippet = "Form Collect tidak ditemukan."
                    self.emit(snippet)
                    return ("form_not_recognized", snippet, None)
                submit_name = detect_submit_field_name(
                    form.get("inner_html", ""))
                if submit_name is not None:
                    form_data[submit_name] = form_data.get(submit_name, "1")
                res = self.session.post(action, data=form_data,
                                        headers=self._headers(),
                                        allow_redirects=True, timeout=25)
            else:
                snippet = ("Tombol Collect tidak dikenali di halaman "
                           "Mining (bukan form/link).")
                self.emit(snippet)
                return ("form_not_recognized", snippet, None)
        except requests.RequestException as e:
            return ("failed", f"Mining exception: {e}", None)
        if not (200 <= res.status_code < 300):
            return ("failed",
                    f"Collect gagal (HTTP {res.status_code}).", None)
        answer = strip_ws(strip_tags(res.text))
        lower = answer.lower()
        if ("nothing to collect" in lower or "no sats to collect" in lower
                or "storage is empty" in lower or "not enough" in lower):
            return ("empty", answer[:200], None)
        if "failed" in lower or "error" in lower:
            snippet = answer[:300]
            self.emit(f"Respons Collect gagal: {snippet}")
            return ("failed", f"Respons Collect gagal: {snippet}", None)
        m = re.search(r"collected\s+(\d+(?:\.\d+)?)\s*sats", answer, re.I)
        reward = float(m.group(1)) if m else None
        return ("done", reward, answer[:200])


def parse_rub(text):
    """Uang Rusia -> float RUB desimal, atau None.

    Format yang teramati di seo-fast.bz: "0.03", "1.000", "1,5",
    "1 234,56". Aturan: buang spasi (termasuk spasi non-breaking
    pemisah ribuan); kalau ada koma, koma = desimal (titik sebelumnya
    = pemisah ribuan, dibuang); kalau hanya ada titik, titik =
    desimal. "1.000" -> 1.0 (satu rubel, bukan seribu — harga task
    YouTube subscribe di daftar; konsisten dengan "0.03 руб." di
    surfing). Jangan pernah cast ke int."""
    if text is None:
        return None
    s = str(text).strip()
    s = s.replace("\u00a0", "").replace(" ", "")
    s = re.sub(r"[^0-9.,\-]", "", s)
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


# --------------------------------------------------------------------------
# Client HTTP seo-fast.bz — porting dari JS frontend publik (login.js,
# head.js, work_jump_youtube.js; bukti di /tmp/seofast-inv/REPORT.md).
# JALUR DESKTOP — JANGAN pakai /webapp/ (403 tanpa X-App-Token).
# TIDAK ADA captcha solver di sini: Yandex SmartCaptcha TIDAK BISA
# di-solve Waryono — kalau situs menampilkan tantangan, client
# MELAPORKAN ("captcha") bukan menebak atau pura-pura sukses.
# --------------------------------------------------------------------------


class SeoFastClient:
    def __init__(self, emit, session=None):
        # session bisa di-inject (test).
        self.emit = emit
        self.session = session if session is not None else requests.Session()
        self.session.headers.update({"User-Agent": SEOFAST_UA})

    def _headers(self, referer=None):
        return {
            "User-Agent": SEOFAST_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;"
                      "q=0.9,*/*;q=0.8",
            "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
            "Referer": referer or f"{SEOFAST_HOST}/",
            "Origin": SEOFAST_HOST,
        }

    def _ajax_headers(self, referer):
        headers = self._headers(referer)
        headers.update({
            "X-Requested-With": "XMLHttpRequest",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "Accept": "application/json, text/javascript, */*; q=0.01",
        })
        return headers

    def _post_ajax(self, url, data, referer, timeout_s=25):
        """POST form AJAX -> teks respons, atau "" kalau gagal.
        timeout_s default 25 detik; login memakai 45 detik karena
        situs terbukti menjawab login gagal ~25 detik (tarpit /
        respons kosong HTTP 200 — teramati 8 Des 2026 via curl)."""
        try:
            r = self.session.post(url, data=data,
                                  headers=self._ajax_headers(referer),
                                  timeout=timeout_s)
        except requests.RequestException:
            return ""
        if not (200 <= r.status_code < 300):
            return ""
        return r.text

    def visit_referral(self):
        """GET link pendaftaran SEBELUM login (?r=3212676). Gagal ->
        warning, login TETAP lanjut. Atribusi server tidak bisa
        diverifikasi client. Pesan log TIDAK memakai kata 'referral'
        (sesuai permintaan user untuk SeoFast)."""
        try:
            r = self.session.get(SEOFAST_REFERRAL_URL,
                                 headers=self._headers(), timeout=25)
            if 200 <= r.status_code < 300:
                self.emit(f"Kunjungan pra-login SeoFast OK "
                          f"(r={SEOFAST_REFERRAL_CODE})")
                return True
            self.emit(f"Kunjungan pra-login SeoFast gagal "
                      f"(HTTP {r.status_code}), login tetap dilanjutkan.")
            return False
        except requests.RequestException as e:
            self.emit(f"Kunjungan pra-login SeoFast gagal ({e}), "
                      "login tetap dilanjutkan.")
            return False

    @staticmethod
    def _looks_like_captcha(text):
        low = (text or "").lower()
        return any(k in low for k in (
            "captcha", "капч", "smartcaptcha", "yandex",
            "подтвердите, что вы не робот", "я не робот"))

    @staticmethod
    def _looks_like_pin(text):
        # SeoFast TIDAK PUNYA alur PIN yang teramati di JS publik —
        # helper ini hanya untuk membedakan pesan "kode dari email"
        # (kalau situs menambahkannya nanti) dari error login biasa.
        low = (text or "").lower()
        return any(k in low for k in (
            "код подтверждения", "confirm code", "код из письма",
            "verification code"))

    @staticmethod
    def is_logged(html_text):
        """Penanda sesi login: tautan 'Выход' (fungsi exit_us di
        head.js). Halaman login TIDAK mengandung kata itu."""
        return "Выход" in (html_text or "")

    @staticmethod
    def extract_l_entrance(html_text):
        """Token login per-halaman dari /login (login.js):
        var l_entrance = $.trim('...'). Token ini BERUBAH tiap
        muat halaman — JANGAN hardcode nilainya."""
        m = re.search(
            r"var\s+l_entrance\s*=\s*\$\.trim\('([^']+)'\)",
            html_text or "")
        if m:
            return m.group(1)
        m = re.search(r"l_entrance\s*=\s*['\"]([0-9A-Fa-f]{16,})['\"]",
                      html_text or "")
        return m.group(1) if m else None

    @staticmethod
    def extract_val_entrance(html_text):
        """Nilai evercookie 'entrance' dari /login:
        var val_entrance = '...'. Dipakai sebagai cookie entrance
        kalau sesi evercookie belum ada (login.js)."""
        m = re.search(r"var\s+val_entrance\s*=\s*'([^']+)'",
                      html_text or "")
        return m.group(1) if m else None

    @staticmethod
    def _page_has_captcha_widget(html_text):
        """True kalau halaman /login benar-benar menampilkan widget
        SmartCaptcha (ada <div id='captcha-container'>) — bukan
        sekadar script onloadFunction global yang selalu ada di
        semua halaman. Widget tampil = login butuh token captcha
        yang TIDAK BISA di-solve otomatis."""
        return bool(re.search(
            r"<[^>]*id\s*=\s*['\"]captcha-container['\"]",
            html_text or "", re.I))

    def login(self, username, password):
        """Login email/password (login.js: login('1')):
        GET /login (ambil l_entrance + val_entrance) -> POST
        ajax/ajax_login.php {sf: l_entrance, logusername,
        logpassword, entrance_session, capcha_mat, info_monitor,
        cashe_pl, video_gpu, c_choice: 2, captcha} -> sukses kalau
        respons body persis '0', lalu verifikasi sesi lewat GET /.
        -> ("ok", html_home) | ("captcha", alasan) | ("err", alasan).
        Password TIDAK PERNAH ditulis ke log. Kunjungan pra-login
        dilakukan di sini (sebelum SETIAP login) supaya tidak ada
        jalur login yang melewatkannya."""
        self.visit_referral()
        try:
            page = self.session.get(f"{SEOFAST_HOST}/login",
                                    headers=self._headers(), timeout=25)
            page_text = page.text if 200 <= page.status_code < 300 else ""
        except requests.RequestException as e:
            return ("err", f"gagal buka /login: {e}")
        if self._page_has_captcha_widget(page_text):
            return ("captcha",
                    "Yandex SmartCaptcha tampil di halaman login — "
                    "Waryono hanya bisa Turnstile/hCaptcha, captcha "
                    "ini tidak bisa di-solve otomatis.")
        l_entrance = self.extract_l_entrance(page_text)
        if not l_entrance:
            return ("err", "token login (l_entrance) tidak ditemukan "
                           "di halaman /login — struktur situs berubah")
        val_entrance = self.extract_val_entrance(page_text)
        if val_entrance:
            # Seperti login.js saat evercookie belum ada: set cookie
            # entrance = val_entrance (32 hex).
            try:
                self.session.cookies.set("entrance", val_entrance,
                                         domain="seo-fast.bz", path="/")
            except Exception:
                pass
        body = {
            "sf": l_entrance,
            "logusername": username,
            "logpassword": password,
            "entrance_session": "",
            "capcha_mat": "",
            "info_monitor": SEOFAST_INFO_MONITOR,
            "cashe_pl": SEOFAST_CASHE_PL,
            "video_gpu": SEOFAST_VIDEO_GPU,
            "c_choice": "2",
            "captcha": "",
        }
        res = self._post_ajax(f"{SEOFAST_HOST}/ajax/ajax_login.php",
                              body, f"{SEOFAST_HOST}/login",
                              timeout_s=45)
        if res.strip() != "0":
            msg = clean_txt(res)[:200] if res else (
                "login gagal (respons kosong)")
            if self._looks_like_captcha(res) or self._looks_like_captcha(msg):
                return ("captcha",
                        f"tantangan captcha saat login: {msg}")
            return ("err", msg or "login gagal")
        # Verifikasi sesi terbentuk (seperti Aviso ensure_login).
        try:
            home = self.session.get(f"{SEOFAST_HOST}/",
                                    headers=self._headers(), timeout=25)
            home_text = home.text if 200 <= home.status_code < 300 else ""
        except requests.RequestException as e:
            return ("err", f"gagal cek sesi: {e}")
        if not self.is_logged(home_text):
            return ("err", "sesi tidak terbentuk setelah login")
        return ("ok", home_text)

    def ensure_login(self, username, password):
        """GET / dulu (sesi mungkin masih hidup), kalau belum login
        baru login penuh."""
        try:
            home = self.session.get(f"{SEOFAST_HOST}/",
                                    headers=self._headers(), timeout=25)
            home_text = home.text if 200 <= home.status_code < 300 else ""
        except requests.RequestException:
            home_text = ""
        if self.is_logged(home_text):
            return ("ok", home_text)
        return self.login(username, password)

    @staticmethod
    def parse_infoall_balance(raw):
        """Parser respons infoall.php -> (nilai_RUB_atau_None, alasan).
        DOKUMENTASI SAJA sejak v4.3.7: TIDAK dipakai jalur produksi
        (fetch_balance baca saldo dari parse HTML homepage) —
        dipertahankan supaya riwayat format "uang|rating" yang
        pernah diklaim terverifikasi tetap terdokumentasi + testnya
        tetap jalan sebagai dokumentasi.
        Format yang DIHARAPKAN: "uang|rating" (angka pertama = saldo
        RUB, dipisah "|"). Format ini TERVERIFIKASI dari frontend
        publik: renew_balance_rating DIDEFINISIKAN di /js/head.js
        (terbukti live di browser login 8 Des 2026 17:10 WIB —
        klaim v4.3.0-v4.3.5 bahwa fungsi itu "TIDAK didefinisikan"
        SALAH, crawler browser.open merusak isi head.js sehingga
        definisinya terlewat):
            function renew_balance_rating(){
              $.post('infoall.php?echo_info_us=ok', function(data){
                $("#echo_moneys").html(data.split('|')[0]);
                $("#echo_rating").html(data.split('|')[1]); }); }
        Jadi respons = teks "uang|rating" (contoh live: "78.4416|2196").
        Alasan: "ok" | "empty" | "html" | "unknown_format".
        "html" = respons berupa HTML (mis. <ul class='menu_line_bot'>,
        teramati live 8 Des 2026 16:10 WIB): server tidak mengenali
        permintaan / sesi mati — BUKAN saldo, jangan ditebak angkanya.
        """
        text = (raw or "").strip()
        if not text:
            return (None, "empty")
        low = text.lower()
        if (text.startswith("<") or "<html" in low
                or "<ul" in low or "menu_line_bot" in low):
            return (None, "html")
        value = parse_rub(text.split("|")[0])
        if value is None:
            return (None, "unknown_format")
        return (value, "ok")

    @staticmethod
    def parse_homepage_balance(html):
        """Saldo RUB dari HTML halaman login (server-rendered) ->
        float, atau None kalau tidak terbaca.

        v4.3.7 — infoall.php DITINGGALKAN: live menjawab HTML menu
        walau sudah 2x diperbaiki (v4.3.3 body-form, v4.3.6
        empty-body), dan premis definisi renew_balance_rating
        tidak dapat direproduksi (ronde v4.3.7). Saldo yang tampil
        di sidebar halaman login ("Основной счёт 78.4416 Рублей",
        teramati live di browser login 8 Des 2026 17:08 WIB)
        dibaca langsung dari HTML itu.
        Aturan: strip script/style/komentar + tag (strip_tags
        mengganti tiap tag dengan satu spasi, jadi "78." + "4416"
        di elemen terpisah menjadi "78. 4416" — parse_rub
        menghapus spasi sebelum konversi); jangkar HANYA pada
        "Основной счёт" (toleran ё/е, kapitalisasi) — JANGAN
        pernah cocokkan "Рекламный счёт" (akun iklan, 0 RUB);
        kemunculan pertama bila label muncul >1x; hasil
        parse_rub harus bukan None dan >= 0; angka blok "total
        earned/withdrawn" TIDAK pernah diambil (bukan label ini).
        Rating TIDAK jadi syarat — saldo jalan tanpa rating."""
        text = strip_ws(strip_tags(html))
        if not text:
            return None
        label = re.search(r"Основной\s+сч[её]т", text, re.I)
        if not label:
            return None
        number = r"\d(?:[\d\s\u00a0]*\d)?(?:[.,]\s*\d+)?"
        m = re.search(
            r"Основной\s+сч[её]т\s*[:\-–—]?\s*"
            f"({number})\\s*Рубл",
            text, re.I)
        if m:
            value = parse_rub(m.group(1))
            if value is not None and value >= 0:
                return value
        window = text[label.end():label.end() + 60]
        m2 = re.search(number, window)
        if m2:
            value = parse_rub(m2.group(0))
            if value is not None and value >= 0:
                return value
        return None

    def fetch_balance(self, html_text=None):
        """Saldo RUB dari parse HTML halaman login, atau None.
        v4.3.7 — JANGAN pakai infoall.php lagi (lihat
        parse_homepage_balance). Kalau html_text diberikan, parse
        itu; kalau None, GET / segar -> fallback GET /mystat ->
        fallback GET /payment_user; berhenti di halaman pertama
        yang menghasilkan angka valid. Tiap GET pakai session yang
        sama + _headers(). Sebelum parse tiap halaman, cek
        is_logged ("Выход"): kalau tidak ada, sesi mati -> None
        (run_loop relog seperti biasa). Rating TIDAK jadi syarat.
        Kalau None, log SPESIFIK (halaman mana, apakah "Выход"
        ada, 120 karakter pertama jendela di sekitar label) —
        jangan menebak angka dari tempat lain."""
        if html_text is not None:
            if not self.is_logged(html_text):
                self.emit("Saldo SeoFast tidak terbaca: HTML yang "
                          "diberikan bukan halaman login (tidak ada "
                          "'Выход' — sesi mati).")
                return None
            value = self.parse_homepage_balance(html_text)
            if value is None:
                self.emit("Saldo SeoFast tidak terbaca: label "
                          "'Основной счёт' tidak ditemukan / tidak "
                          "ada angka valid di HTML yang diberikan.")
            return value
        for path in ("/", "/mystat", "/payment_user"):
            try:
                r = self.session.get(f"{SEOFAST_HOST}{path}",
                                     headers=self._headers(), timeout=25)
            except requests.RequestException:
                continue
            if not (200 <= r.status_code < 300):
                continue
            page = r.text or ""
            if not self.is_logged(page):
                self.emit(f"Saldo SeoFast tidak terbaca: {path} tanpa "
                          "'Выход' — sesi mati.")
                return None
            value = self.parse_homepage_balance(page)
            if value is not None:
                return value
            text = strip_ws(strip_tags(page))
            m = re.search(r"Основной\s+сч[её]т", text, re.I)
            if m:
                window = text[max(0, m.start() - 20):m.end() + 120]
                self.emit(f"Saldo SeoFast tidak terbaca di {path}: "
                          f"'Выход' ada, jendela label: {window[:120]!r}")
            else:
                self.emit(f"Saldo SeoFast tidak terbaca di {path}: "
                          "'Выход' ada, label 'Основной счёт' tidak "
                          f"ditemukan; awal halaman: {text[:120]!r}")
        return None

    # -- daftar tugas (halaman kerja, server-rendered) ------------------
    # Halaman: /work_surfing (berisi baris Surfing DAN Transitions —
    # teramati di page_work_surfing.html), /work_mails, /work_youtube.
    # Baris task dikenali dari onclick-nya: start_surfing_go('id'),
    # start_mails_go('id'), start_transitions('id'),
    # func_js['go-jump']('elem', 'id', time, 'hash', 'type').
    # Kalau halaman menampilkan go_login('id') ("Войдите в аккаунт")
    # = sesi mati -> relog. Baris tanpa pola yang dikenali dilewati
    # (bukan ditebak).

    @staticmethod
    def _rows(html_text):
        """Pecah halaman daftar jadi potongan <tr>...</tr> (satu
        potongan per task). Kalau tidak ada <tr>, seluruh halaman
        jadi satu potongan."""
        text = html_text or ""
        rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", text, re.I | re.S)
        return rows if rows else [text]

    @staticmethod
    def _row_price_rub(row_html):
        m = re.search(
            r"class\s*=\s*['\"]price_pay['\"][^>]*>\s*([\d\s.,]+)\s*руб",
            row_html or "", re.I)
        if m:
            return parse_rub(m.group(1))
        m = re.search(r"([\d\s.,]+)\s*руб", row_html or "")
        return parse_rub(m.group(1)) if m else None

    @staticmethod
    def _row_timer_s(row_html):
        """Timer dari '60 сек.' (title 'Просмотреть секунд')."""
        m = re.search(r"(\d+)\s*сек", row_html or "", re.I)
        if m:
            try:
                return int(m.group(1))
            except ValueError:
                return None
        return None

    @classmethod
    def parse_surfing_tasks(cls, html_text):
        """-> list {id, price_rub, timer_s} dari
        start_surfing_go('id'). Timer default 60 (maks publik)
        kalau tidak tertulis di baris."""
        out = []
        for row in cls._rows(html_text):
            for m in re.finditer(r"start_surfing_go\('(\d+)'\)", row):
                timer = cls._row_timer_s(row)
                out.append({
                    "id": m.group(1),
                    "price_rub": cls._row_price_rub(row),
                    "timer_s": timer if timer is not None
                               else SEOFAST_SURF_TIMER_MAX_S,
                })
        return out

    @classmethod
    def parse_mails_tasks(cls, html_text):
        """-> list {id, price_rub} dari start_mails_go('id').
        Surat tidak punya timer (kredit saat baca)."""
        out = []
        for row in cls._rows(html_text):
            for m in re.finditer(r"start_mails_go\('(\d+)'\)", row):
                out.append({
                    "id": m.group(1),
                    "price_rub": cls._row_price_rub(row),
                })
        return out

    @classmethod
    def parse_transitions_tasks(cls, html_text):
        """-> list {id, price_rub, timer_s} dari
        start_transitions('id')."""
        out = []
        for row in cls._rows(html_text):
            for m in re.finditer(r"start_transitions\('(\d+)'\)", row):
                timer = cls._row_timer_s(row)
                out.append({
                    "id": m.group(1),
                    "price_rub": cls._row_price_rub(row),
                    "timer_s": timer if timer is not None
                               else SEOFAST_SURF_TIMER_MAX_S,
                })
        return out

    @classmethod
    def parse_youtube_tasks(cls, html_text):
        """-> list {id, time_s, hash, type_viev} dari
        func_js['go-jump']('elem', 'id', time, 'hash', 'type')
        (work_jump_youtube.js). hash WAJIB ada — tanpa hash, klaim
        /statica/ajax/ajax-youtube-external.php tidak bisa dipanggil
        dan task dilewati (bukan ditebak). Tanda kutip tunggal/ganda
        dua-duanya diterima."""
        out = []
        pattern = re.compile(
            r"go-jump['\"]?\]\(\s*['\"]([^'\"]*)['\"]\s*,\s*['\"](\d+)['\"]"
            r"\s*,\s*(\d+)\s*,\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]*)['\"]",
            re.I)
        for row in cls._rows(html_text):
            for m in pattern.finditer(row):
                try:
                    time_s = int(m.group(3))
                except ValueError:
                    continue
                out.append({
                    "id": m.group(2),
                    "time_s": min(max(time_s, 0),
                                  SEOFAST_YOUTUBE_TIMER_MAX_S),
                    "hash": m.group(4),
                    "type_viev": m.group(5),
                })
        return out

    @staticmethod
    def _looks_logged_out(html_text):
        """Halaman daftar menampilkan go_login('id') / ajakan login
        = sesi mati (teramati di page_work_youtube.html saat
        logged-out)."""
        text = html_text or ""
        return ("go_login(" in text
                or "Войдите в аккаунт" in text)

    def _fetch_list_page(self, path):
        """GET halaman daftar kerja. -> (html, None) | (None, "relog")
        | (None, "failed")."""
        try:
            r = self.session.get(f"{SEOFAST_HOST}{path}",
                                 headers=self._headers(), timeout=25)
        except requests.RequestException as e:
            return (None, f"gagal buka {path}: {e}")
        if not (200 <= r.status_code < 300):
            return (None, f"{path} HTTP {r.status_code}")
        if self._looks_logged_out(r.text):
            return (None, "relog")
        return (r.text, None)

    def fetch_work_lists(self):
        """Ambil SEMUA daftar kerja sekaligus (3 halaman).
        -> ({"surfing": [...], "mails": [...], "transitions": [...],
             "youtube": [...]}, None)
        | (None, "relog") | (None, alasan).
        /work_surfing berisi baris Surfing + Transitions (satu
        halaman yang sama); /work_mails dan /work_youtube terpisah.
        Sesi mati di halaman mana pun -> relog (satu sesi untuk
        semua)."""
        lists = {"surfing": [], "mails": [], "transitions": [],
                 "youtube": []}
        html, err = self._fetch_list_page("/work_surfing")
        if err == "relog":
            return (None, "relog")
        if err is not None:
            return (None, err)
        lists["surfing"] = self.parse_surfing_tasks(html)
        lists["transitions"] = self.parse_transitions_tasks(html)
        html, err = self._fetch_list_page("/work_mails")
        if err == "relog":
            return (None, "relog")
        if err is not None:
            return (None, err)
        lists["mails"] = self.parse_mails_tasks(html)
        html, err = self._fetch_list_page("/work_youtube")
        if err == "relog":
            return (None, "relog")
        if err is not None:
            return (None, err)
        lists["youtube"] = self.parse_youtube_tasks(html)
        return (lists, None)

    # -- start / klaim per jenis ----------------------------------------
    # Semua start mengembalikan ("ok", payload) | ("captcha", alasan)
    # | ("err", alasan) | ("relog", alasan). Respons yang mengandung
    # kata captcha -> "captcha" (BLOCKED di engine), bukan "err"
    # biasa — supaya alasannya spesifik di /status.

    def _ajax_json(self, url, data, referer):
        """POST AJAX -> (dict, None) | (None, "captcha") |
        (None, alasan)."""
        raw = self._post_ajax(url, data, referer)
        if not raw:
            return (None, "respons kosong / HTTP gagal")
        if self._looks_like_captcha(raw):
            return (None, "captcha")
        try:
            parsed = json.loads(raw)
        except ValueError:
            return (None, f"respons bukan JSON: {clean_txt(raw)[:120]}")
        if not isinstance(parsed, dict):
            return (None, "respons JSON bukan objek")
        return (parsed, None)

    @staticmethod
    def _button_url(button_html):
        """URL advertiser dari r.button (HTML tombol hasil start):
        href pertama. None kalau tidak ada."""
        if not button_html:
            return None
        m = re.search(r"href\s*=\s*['\"]([^'\"]+)['\"]",
                      button_html, re.I)
        if m:
            return m.group(1)
        m = re.search(r"(https?://[^\s\"'<>]+)", button_html)
        return m.group(1) if m else None

    def surfing_start(self, task_id):
        """POST /site_surfing/ajax/ajax_surfing_all.php
        {sf: viewing_surfing, id} (head.js: start_surfing_go) ->
        {success, button} dengan URL advertiser.
        TERVERIFIKASI 8 Des 2026 (fetch ulang head.js): request ini
        IDENTIK dengan frontend — URL, method POST, dan parameter
        {sf: viewing_surfing, id} sama persis, dan TIDAK ADA langkah
        pra-start / token / parameter tambahan di head.js
        (`viewing_surfing` hanya muncul di start_surfing_go).
        Penolakan server "Что-то пошло не так [1]" (teramati live
        8 Des 2026, Surfing #335388) adalah teks server — frasa itu
        TIDAK ADA di head.js (yang ada hanya "Что то пошло не так."
        tanpa "[1]" di alur klaim lama yang sudah dicomment-out) —
        jadi penolakan itu keputusan server (task/akun), BUKAN
        request yang salah format; teksnya ditampilkan apa adanya.
        Penolakan terstruktur ({success:false}) -> ("rejected",
        teks) — BUKAN ("err", ...) — supaya engine bisa menandai
        task ini MATI (dead-task, v4.3.4) dan tidak mencoba lagi
        tiap siklus; ("err", ...) hanya untuk error transport /
        respons bukan JSON.
        -> ("ok", url) | ("captcha", alasan) | ("rejected", alasan)
        | ("err", alasan)."""
        data, err = self._ajax_json(
            f"{SEOFAST_HOST}/site_surfing/ajax/ajax_surfing_all.php",
            {"sf": "viewing_surfing", "id": str(task_id)},
            f"{SEOFAST_HOST}/work_surfing")
        if err == "captcha":
            return ("captcha", "tantangan captcha saat start Surfing")
        if err is not None:
            return ("err", err)
        if not data.get("success"):
            return ("rejected", clean_txt(str(data.get("text") or
                                            "start Surfing ditolak"))[:200])
        url = self._button_url(data.get("button") or "")
        if not url:
            return ("err", "start Surfing OK tapi tanpa URL advertiser")
        return ("ok", url)

    def mails_start(self, task_id):
        """POST /site_mails/ajax/ajax_mails_all.php
        {sf: viewing_mails, id} (head.js: start_mails_go) ->
        {success, button}. TIDAK ADA panggilan klaim sesudahnya
        (frontend hanya tampil "Спасибо за просмотр") — kredit
        tampaknya saat baca.
        Penolakan terstruktur ({success:false}) -> ("rejected",
        teks) — task MATI (dead-task, v4.3.4), bukan ("err", ...).
        -> ("ok", url_atau_None) | ("captcha", alasan)
        | ("rejected", alasan) | ("err", alasan)."""
        data, err = self._ajax_json(
            f"{SEOFAST_HOST}/site_mails/ajax/ajax_mails_all.php",
            {"sf": "viewing_mails", "id": str(task_id)},
            f"{SEOFAST_HOST}/work_mails")
        if err == "captcha":
            return ("captcha", "tantangan captcha saat start Surat")
        if err is not None:
            return ("err", err)
        if not data.get("success"):
            return ("rejected", clean_txt(str(data.get("text") or
                                            "start Surat ditolak"))[:200])
        return ("ok", self._button_url(data.get("button") or ""))

    def transitions_start(self, task_id):
        """POST viewing_transitions.php {sf: start_transitions, id}
        (head.js: start_transitions) -> {success, button} dengan
        URL advertiser.
        Penolakan terstruktur ({success:false}) -> ("rejected",
        teks) — task MATI (dead-task, v4.3.4), bukan ("err", ...).
        -> ("ok", url) | ("captcha", alasan) | ("rejected", alasan)
        | ("err", alasan)."""
        data, err = self._ajax_json(
            f"{SEOFAST_HOST}/viewing_transitions.php",
            {"sf": "start_transitions", "id": str(task_id)},
            f"{SEOFAST_HOST}/work_surfing")
        if err == "captcha":
            return ("captcha",
                    "tantangan captcha saat start Transitions")
        if err is not None:
            return ("err", err)
        if not data.get("success"):
            return ("rejected", clean_txt(str(data.get("text") or
                                            "start Transitions ditolak"))[:200])
        url = self._button_url(data.get("button") or "")
        if not url:
            return ("err",
                    "start Transitions OK tapi tanpa URL advertiser")
        return ("ok", url)

    def transitions_claim(self, task_id):
        """POST /site_transitions/ajax/ajax_transitions_all.php
        {sf: test_pay, id} (head.js: start_transitions_result) ->
        data == '0' = DIBAYAR (logika terbalik, hati-hati: '0'
        BUKAN gagal di sini).
        -> ("paid", None) | ("not_paid", teks) | ("captcha", alasan)
        | ("err", alasan)."""
        raw = self._post_ajax(
            f"{SEOFAST_HOST}/site_transitions/ajax/ajax_transitions_all.php",
            {"sf": "test_pay", "id": str(task_id)},
            f"{SEOFAST_HOST}/work_surfing")
        if not raw:
            return ("err", "klaim Transitions: respons kosong")
        if self._looks_like_captcha(raw):
            return ("captcha", "tantangan captcha saat klaim Transitions")
        if raw.strip() == "0":
            return ("paid", None)
        return ("not_paid", clean_txt(raw)[:120])

    def youtube_start(self, task_id, task_hash, type_viev):
        """POST /site_youtube/ajax/ajax_youtube_nobd.php
        {sf: start_youtube_view_y, id, hash, go-jump: true,
        type_viev} (work_jump_youtube.js: func_js['go-jump']) ->
        {success, url, hash}. Hash di respons dipakai untuk klaim
        (bisa berbeda dari hash daftar — pakai yang dari respons).
        Penolakan terstruktur ({success:false}) -> ("rejected",
        teks) — task MATI (dead-task, v4.3.4), bukan ("err", ...).
        -> ("ok", (url, hash)) | ("captcha", alasan)
        | ("rejected", alasan) | ("err", alasan)."""
        data, err = self._ajax_json(
            f"{SEOFAST_HOST}/site_youtube/ajax/ajax_youtube_nobd.php",
            {"sf": "start_youtube_view_y", "id": str(task_id),
             "hash": task_hash, "go-jump": "true",
             "type_viev": str(type_viev)},
            f"{SEOFAST_HOST}/work_youtube")
        if err == "captcha":
            return ("captcha", "tantangan captcha saat start YouTube")
        if err is not None:
            return ("err", err)
        if not data.get("success"):
            return ("rejected", clean_txt(str(data.get("text") or
                                            "start YouTube ditolak"))[:200])
        url = data.get("url") or ""
        claim_hash = data.get("hash") or task_hash
        if not url:
            return ("err", "start YouTube OK tapi tanpa URL video")
        if not claim_hash:
            return ("err", "start YouTube OK tapi tanpa hash klaim")
        return ("ok", (url, claim_hash))

    def youtube_claim(self, claim_hash):
        """POST /statica/ajax/ajax-youtube-external.php {hash}
        (work_jump_youtube.js: func_js['start_jump']) ->
        {result: 'success'}.
        -> ("paid", None) | ("not_paid", teks) | ("captcha", alasan)
        | ("err", alasan)."""
        data, err = self._ajax_json(
            f"{SEOFAST_HOST}/statica/ajax/ajax-youtube-external.php",
            {"hash": claim_hash},
            f"{SEOFAST_HOST}/work_youtube")
        if err == "captcha":
            return ("captcha", "tantangan captcha saat klaim YouTube")
        if err is not None:
            return ("err", err)
        if data.get("result") == "success":
            return ("paid", None)
        return ("not_paid", clean_txt(str(data))[:120])

    def open_url(self, url):
        """GET URL advertiser/video (r.url dari start) supaya server
        melihat URL pernah dimuat — frontend membuka URL ini di
        window baru; server BISA menolak klaim kalau URL tidak pernah
        dimuat. -> True kalau HTTP 2xx/3xx, False kalau gagal
        (pemanggil tetap lanjut + catat warning; isi URL tidak
        dipakai)."""
        if not url:
            return False
        try:
            r = self.session.get(url, headers=self._headers(
                f"{SEOFAST_HOST}/"), timeout=SEOFAST_VIEW_OPEN_TIMEOUT_S)
            return 200 <= r.status_code < 400
        except requests.RequestException:
            return False


# --------------------------------------------------------------------------
# Client HTTP wmrfast.com — porting script bot.py (924 baris, dari user
# 8 Des 2026 20:31 WIB). TIDAK ADA solver captcha di sini: captcha
# angka 5 digit login (newcaptcha2.php) HANYA terbukti di-solve script
# secara lokal pakai OpenCV+Tesseract di Windows — solver server
# (Skipcha/Waryono) hanya Turnstile/Adslab, jadi login MELAPORKAN
# ("captcha") bukan menebak atau pura-pura sukses. TIDAK ADA
# auto-withdraw di script; link referral ?r=2367798 (dari user
# 8 Des 2026 20:40 WIB) dikunjungi sebelum setiap login.
# --------------------------------------------------------------------------


def solve_captcha_tesseract(img_bytes, emit):
    """Solve captcha GAMBAR angka 5 digit (newcaptcha2.php) secara
    LOKAL pakai OpenCV + Tesseract — porting persis bot.py
    solve_captcha (script Termux): channel biru -> resize 4x
    INTER_CUBIC -> threshold Otsu -> padding putih 20px -> loop PSM
    (7, 8, 6) whitelist 0123456789.
    -> (code, diag): code = string 5 digit atau None; diag =
    {"available": bool, "bytes": int, "shape": [h, w] | None,
    "psm_digits": {7: n, 8: n, 6: n}} — jumlah digit per PSM,
    BUKAN nilainya (kode TIDAK PERNAH ditulis ke log).
    Beda dari script: hasil HANYA diterima kalau PERSIS 5 digit
    (script menerima >= 4 — kode 4 digit pasti ditolak server
    ("noh"), jadi tidak pernah di-submit).
    cv2/numpy/pytesseract di-import LAZY di sini (bukan top-level)
    supaya server tetap jalan di image tanpa Tesseract (Railpack
    lama): kalau tidak tersedia, kembalikan available=False dan
    login berhenti di MENUNGGU CAPTCHA dengan alasan jelas."""
    n_bytes = len(img_bytes or b"")
    diag = {"available": False, "bytes": n_bytes, "shape": None,
            "psm_digits": {}}
    try:
        import cv2
        import numpy as np
        import pytesseract
    except ImportError:
        return None, diag
    diag["available"] = True
    try:
        np_arr = np.frombuffer(img_bytes, np.uint8)
        img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
        if img is None:
            return None, diag
        diag["shape"] = [int(img.shape[0]), int(img.shape[1])]
        blue = img[:, :, 0]
        scaled = cv2.resize(blue, None, fx=4, fy=4,
                            interpolation=cv2.INTER_CUBIC)
        _, thresh = cv2.threshold(scaled, 0, 255,
                                  cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        padded = cv2.copyMakeBorder(thresh, 20, 20, 20, 20,
                                    cv2.BORDER_CONSTANT, value=255)
        for psm in (7, 8, 6):
            config = (f"--psm {psm} "
                      "-c tessedit_char_whitelist=0123456789")
            text = pytesseract.image_to_string(padded, config=config)
            digits = re.sub(r"\D+", "", text).strip()
            diag["psm_digits"][psm] = len(digits)
            if re.fullmatch(r"\d{5}", digits):
                return digits, diag
    except Exception as e:
        emit(f"OCR lokal gagal ({e})")
        return None, diag
    return None, diag


class WmrfastClient:
    def __init__(self, emit, session=None, solver=None, ocr=None):
        # session bisa di-inject (test). solver: SkipchaSolver untuk
        # PROBE OCR v4.4.1 — TIDAK LAGI dipakai login sejak v4.4.2
        # (dibiarkan demi kompatibilitas pemanggil lama).
        # ocr: callable (img_bytes, emit) -> (code|None, diag);
        # default solve_captcha_tesseract (Tesseract lokal; TIDAK
        # tersedia di build Railpack v4.4.4 — rollback Docker).
        # Di-inject test untuk mock OCR tanpa binary Tesseract.
        self.emit = emit
        self.session = session if session is not None else requests.Session()
        self.session.headers.update({"User-Agent": WMRFAST_UA})
        self.solver = solver
        self.ocr = ocr if ocr is not None else solve_captcha_tesseract
        # Parameter OTP subnet yang ter-parse dari halaman login.php
        # (handle_subnet_otp di script) — disimpan supaya alur OTP
        # terdokumentasi; TIDAK PERNAH di-submit otomatis (captcha
        # memblokir login sebelum OTP sempat teramati).
        self.pending_otp_params = None

    def _headers(self, referer=None):
        return {
            "User-Agent": WMRFAST_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;"
                      "q=0.9,*/*;q=0.8",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": referer or f"{WMRFAST_HOST}/",
            "Origin": WMRFAST_HOST,
        }

    def _ajax_headers(self, referer):
        headers = self._headers(referer)
        headers.update({
            "X-Requested-With": "XMLHttpRequest",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "Accept": "application/json, text/javascript, */*; q=0.01",
        })
        return headers

    def _post_ajax(self, url, data, referer, timeout_s=30):
        """POST form AJAX -> teks respons, atau "" kalau gagal."""
        try:
            r = self.session.post(url, data=data,
                                  headers=self._ajax_headers(referer),
                                  timeout=timeout_s)
        except requests.RequestException:
            return ""
        if not (200 <= r.status_code < 300):
            return ""
        return r.text

    def visit_referral(self):
        """GET link pendaftaran SEBELUM login (?r=2367798). Gagal ->
        warning, login TETAP lanjut. Atribusi server tidak bisa
        diverifikasi client. Pesan log TIDAK memakai kata 'referral'
        (seperti SeoFast)."""
        try:
            r = self.session.get(WMRFAST_REFERRAL_URL,
                                 headers=self._headers(), timeout=25)
            if 200 <= r.status_code < 300:
                self.emit(f"Kunjungan pra-login WMRFast OK "
                          f"(r={WMRFAST_REFERRAL_CODE})")
                return True
            self.emit(f"Kunjungan pra-login WMRFast gagal "
                      f"(HTTP {r.status_code}), login tetap dilanjutkan.")
            return False
        except requests.RequestException as e:
            self.emit(f"Kunjungan pra-login WMRFast gagal ({e}), "
                      "login tetap dilanjutkan.")
            return False

    # -- parser saldo & sesi (porting bot.py, tanpa BeautifulSoup) -----
    # Server ini tidak memakai bs4 (requirements hanya Flask/requests/
    # gunicorn) — semua parse memakai regex seperti SeoFastClient.

    @staticmethod
    def parse_amount(text):
        """Angka dari teks "12.34 руб." / "1 234,56 ₽" (bot.py
        _parse_amount)."""
        if not text:
            return None
        cleaned = (str(text).replace("\xa0", "").replace(" ", "")
                   .replace(",", "."))
        m = re.search(r"-?\d+(?:\.\d+)?", cleaned)
        if not m:
            return None
        try:
            return float(m.group(0))
        except ValueError:
            return None

    @staticmethod
    def extract_balance(html_text):
        """Saldo RUB dari HTML — elemen #osn_money dulu (bot.py
        extract_balance), lalu fallback regex mentah. -> float atau
        None. JANGAN pernah cocokkan "Рекламный счёт" (akun iklan)."""
        html = html_text or ""
        m = re.search(
            r"<[^>]*\bid\s*=\s*['\"]osn_money['\"][^>]*>(.*?)</",
            html, re.I | re.S)
        if m:
            value = WmrfastClient.parse_amount(
                re.sub(r"<[^>]+>", " ", m.group(1)))
            if value is not None:
                return value
        for pattern in (
            r"#osn_money[\"']\)\.html\(\s*[\"']([^\"']+)",
            r"osn_money\s*[:=]\s*[\"']?([\d\s.,]+)",
        ):
            m = re.search(pattern, html, re.S | re.I)
            if m:
                value = WmrfastClient.parse_amount(m.group(1))
                if value is not None:
                    return value
        return None

    @staticmethod
    def is_logged(html_text):
        """Penanda sesi login (bot.py is_logged): #osn_money atau
        /logout.php = login; vhusername / NoWmrName / login_ajax.php
        = belum login."""
        text = html_text or ""
        if ('id="osn_money"' in text or "id='osn_money'" in text
                or "/logout.php" in text):
            return True
        if ('id="vhusername"' in text or 'user: "NoWmrName"' in text
                or "login_ajax.php" in text):
            return False
        return False

    @staticmethod
    def extract_csrf_headers(html, referer_page):
        """x-csrf-token / x-csrf-time dari $.ajaxSetup di halaman
        (bot.py extract_csrf_headers)."""
        token_m = re.search(r'"x-csrf-token"\s*:\s*"([^"]+)"', html or "")
        time_m = re.search(r'"x-csrf-time"\s*:\s*"([^"]+)"', html or "")
        if not token_m:
            token_m = re.search(r"'x-csrf-token'\s*:\s*'([^']+)'",
                                html or "")
        if not time_m:
            time_m = re.search(r"'x-csrf-time'\s*:\s*'([^']+)'",
                               html or "")
        headers = {
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"{WMRFAST_HOST}/{referer_page}",
            "Origin": WMRFAST_HOST,
        }
        if token_m:
            headers["x-csrf-token"] = token_m.group(1)
        if time_m:
            headers["x-csrf-time"] = time_m.group(1)
        return headers

    @staticmethod
    def generate_mt_token(duration_sec):
        """Token telemetri klaim Transitions (bot.py
        generate_mt_token): JSON {t, s, r, f, d} di-XOR dengan key
        'k29as8D!qP' lalu Base64. Key ini konstanta telemetri dari
        script, BUKAN kredensial."""
        key = WMRFAST_MT_KEY
        payload = {
            "t": int(time.time() * 1000),
            "s": round(random.uniform(72.0, 94.0), 1),
            "r": "ok",
            "f": {"la": False, "np": False, "ns": False, "nk": False,
                  "wd": False, "sp": False, "fs": False, "ip": False,
                  "is": False, "ss": False, "li": False},
            "d": {"ds": round(float(duration_sec)
                              + random.uniform(0.5, 3.0), 1),
                  "ar": round(random.uniform(0.75, 0.98), 2),
                  "pm": random.randint(25, 110),
                  "pp": round(random.uniform(400.0, 2200.0), 1),
                  "se": random.randint(3, 18),
                  "sd": random.randint(250, 1400)},
        }
        raw = json.dumps(payload, separators=(",", ":"))
        xored = bytes(ord(c) ^ ord(key[i % len(key)])
                      for i, c in enumerate(raw))
        return base64.b64encode(xored).decode("ascii")

    # -- login -----------------------------------------------------------
    # Urutan script (login): GET / (hash1/hash2 + csrf) -> GET
    # newcaptcha2.php -> solve OCR LOKAL (Tesseract, v4.4.2) -> POST
    # login_ajax.php -> POST login.php (atau OTP subnet). Hasil OCR
    # HARUS persis 5 digit sebelum di-submit; gagal baca -> captcha
    # baru di percobaan berikutnya (maks 5x). Kode captcha TIDAK
    # PERNAH ditebak dan TIDAK PERNAH ditulis ke log — diagnostik
    # hanya ukuran byte + dimensi + jumlah digit per PSM. Kalau
    # Tesseract tidak tersedia di image, login berhenti di MENUNGGU
    # CAPTCHA dengan alasan jelas. Alur OTP hanya di-parse
    # (lihat parse_subnet_otp_params).

    def login(self, username, password,
              max_attempts=WMRFAST_LOGIN_MAX_ATTEMPTS):
        """-> ("ok", html_home) | ("captcha", alasan)
        | ("otp", alasan) | ("err", alasan).
        Password TIDAK PERNAH ditulis ke log. Kunjungan pra-login
        dilakukan di sini (sebelum SETIAP login) supaya tidak ada
        jalur login yang melewatkannya."""
        self.visit_referral()
        for attempt in range(1, max_attempts + 1):
            try:
                r = self.session.get(f"{WMRFAST_HOST}/",
                                     headers=self._headers(), timeout=30)
                home_text = (r.text
                             if 200 <= r.status_code < 300 else "")
            except requests.RequestException as e:
                return ("err", f"gagal buka beranda: {e}")
            if self.is_logged(home_text):
                return ("ok", home_text)
            h1_m = re.search(r"hash1\s*:\s*(\d+)", home_text)
            h2_m = re.search(r'hash2\s*:\s*"([^"]+)"', home_text)
            if not (h1_m and h2_m):
                if attempt >= max_attempts:
                    return ("err", "token login (hash1/hash2) tidak "
                                   "ditemukan di beranda — struktur "
                                   "situs berubah")
                continue
            # Captcha angka 5 digit SELALU diminta script di titik
            # ini. v4.4.2 sempat solve LOKAL pakai Tesseract (Docker +
            # tesseract-ocr) — porting solve_captcha script persis;
            # v4.4.4 rollback ke Railpack: Tesseract tidak tersedia,
            # login berhenti di MENUNGGU CAPTCHA dengan alasan jelas.
            # Hasil HARUS persis 5 digit sebelum di-submit (kode 4
            # digit pasti ditolak server "noh"); gagal baca -> ambil
            # captcha baru di percobaan berikutnya (maks 5x).
            try:
                ms = int(time.time() * 1000) % 1000
                cap = self.session.get(
                    f"{WMRFAST_HOST}/newcaptcha2.php?{ms}",
                    headers=self._headers(), timeout=30)
            except requests.RequestException as e:
                return ("err", f"gagal ambil captcha: {e}")
            cap_bytes = getattr(cap, "content", b"") or b""
            if not (200 <= cap.status_code < 300) or not cap_bytes:
                if attempt >= max_attempts:
                    return ("err", "captcha login tidak bisa diambil "
                                   "(respons kosong / HTTP gagal)")
                continue
            code, diag = self._solve_captcha_local(cap_bytes)
            if not diag.get("available"):
                return ("captcha",
                        "MENUNGGU CAPTCHA — OCR lokal (Tesseract) "
                        "tidak tersedia di build Railpack server ini "
                        "(rollback v4.4.4 — Docker gagal deploy di "
                        "Railway); captcha angka 5 digit TIDAK PERNAH "
                        "ditebak.")
            shape = diag.get("shape")
            shape_s = (f"{shape[0]}x{shape[1]}" if shape
                       else "?")
            self.emit(f"WMRFast: OCR captcha {diag['bytes']} byte, "
                      f"gambar {shape_s}, digit per PSM: "
                      f"{diag['psm_digits']}.")
            # Validasi PERSIS 5 digit SEBELUM submit (defense in
            # depth — OCR sendiri juga memvalidasi; kode bukan 5
            # digit diperlakukan seperti gagal baca, bukan ditebak).
            if not code or not re.fullmatch(r"\d{5}", code):
                if attempt >= max_attempts:
                    return ("captcha",
                            "MENUNGGU CAPTCHA — OCR lokal gagal "
                            "membaca captcha angka 5 digit setelah "
                            f"{max_attempts}x coba. Login manual dulu "
                            "di browser, lalu nyalakan lagi.")
                time.sleep(2)
                continue
            # --- submit login_ajax.php (porting login() script) ---
            csrf_t_m = re.search(
                r"'x-csrf-token1'\s*:\s*'([^']+)'", home_text)
            csrf_tm_m = re.search(
                r"'x-csrf-time1'\s*:\s*'([^']+)'", home_text)
            ajax_headers = {
                "X-Requested-With": "XMLHttpRequest",
                "Referer": f"{WMRFAST_HOST}/",
                "Origin": WMRFAST_HOST,
            }
            if csrf_t_m:
                ajax_headers["x-csrf-token1"] = csrf_t_m.group(1)
            if csrf_tm_m:
                ajax_headers["x-csrf-time1"] = csrf_tm_m.group(1)
            time.sleep(2)
            ajax_payload = {
                "hash1": h1_m.group(1),
                "hash2": h2_m.group(1),
                "cap": code,
                "username": username,
                "password": password,
                "response": "123",
            }
            try:
                ajax_resp = self.session.post(
                    f"{WMRFAST_HOST}/login_ajax.php",
                    data=ajax_payload, headers=ajax_headers,
                    timeout=30)
                ajax_text = (ajax_resp.text if 200 <=
                             ajax_resp.status_code < 300 else "")
            except requests.RequestException:
                ajax_text = ""
            ajax_clean = strip_ws(strip_tags(ajax_text))
            # 'noh' = captcha/hash salah; skip login.php, coba baru.
            if ajax_clean.lower() == "noh":
                if attempt >= max_attempts:
                    return ("err", "login gagal: captcha ditolak "
                                   "server (noh) setelah "
                                   f"{max_attempts}x coba")
                time.sleep(2)
                continue
            form_payload = {
                "username": username,
                "password": password,
                "logsuccess": "",
            }
            try:
                resp = self.session.post(
                    f"{WMRFAST_HOST}/login.php", data=form_payload,
                    headers=self._headers(), timeout=30)
                login_text = (resp.text
                              if 200 <= resp.status_code < 300 else "")
            except requests.RequestException as e:
                return ("err", f"gagal POST login.php: {e}")
            if self.is_logged(login_text):
                return ("ok", login_text)
            if self.detect_subnet_otp(login_text):
                self.pending_otp_params = (
                    self.parse_subnet_otp_params(login_text))
                return ("otp", "login WMRFast meminta kode OTP email "
                               "subnet baru — isi kode dari email lalu "
                               "nyalakan lagi (OTP tidak di-submit "
                               "otomatis).")
            # Fallback script: GET / baru (JS/meta redirect).
            try:
                home_check = self.session.get(
                    f"{WMRFAST_HOST}/", headers=self._headers(),
                    timeout=30)
                home_check_text = (home_check.text if 200 <=
                                   home_check.status_code < 300 else "")
            except requests.RequestException:
                home_check_text = ""
            if self.is_logged(home_check_text):
                return ("ok", home_check_text)
            csrf_state = ("ok" if (csrf_t_m and csrf_tm_m)
                          else "missing")
            self.emit(f"WMRFast: login gagal (csrf={csrf_state}, "
                      f"ajax='{ajax_clean[:40]}').")
            if attempt >= max_attempts:
                return ("err", "login gagal setelah "
                               f"{max_attempts} percobaan")
            time.sleep(2)
        return ("err", "login gagal setelah "
                       f"{max_attempts} percobaan")

    def _solve_captcha_local(self, cap_bytes):
        """OCR lokal via self.ocr (default: solve_captcha_tesseract).
        -> (code_atau_None, diag). Error di OCR -> (None, diag
        available=False) + pesan log (tanpa nilai kode)."""
        try:
            return self.ocr(cap_bytes, self.emit)
        except Exception as e:
            self.emit(f"OCR lokal gagal ({e})")
            return None, {"available": False,
                          "bytes": len(cap_bytes or b""),
                          "shape": None, "psm_digits": {}}

    def ensure_login(self, username, password):
        """GET / dulu (sesi mungkin masih hidup), kalau belum login
        baru login penuh."""
        try:
            home = self.session.get(f"{WMRFAST_HOST}/",
                                    headers=self._headers(), timeout=30)
            home_text = home.text if 200 <= home.status_code < 300 else ""
        except requests.RequestException:
            home_text = ""
        if self.is_logged(home_text):
            return ("ok", home_text)
        return self.login(username, password)

    # -- OTP subnet (parser saja — lihat docstring login) ---------------

    @staticmethod
    def detect_subnet_otp(html_text):
        """True kalau login.php meminta OTP email subnet baru
        (bot.py handle_subnet_otp: frasa Rusia di respons)."""
        text = html_text or ""
        return ("с данной подсети" in text
                or "выслан код для входа" in text)

    @staticmethod
    def parse_subnet_otp_params(html):
        """Parse parameter kirim + cek OTP dari halaman login.php
        (bot.py handle_subnet_otp): blok ajax_user3.php
        {t_auth_send: ...} dan ajax.php {check_vhod: 1, ...}.
        -> dict {send, check} atau None kalau tidak lengkap.
        TIDAK mengirim apa pun — dipakai engine hanya untuk
        mendokumentasikan bahwa OTP diminta + parameternya lengkap."""
        text = html or ""
        send_m = re.search(
            r"ajax_user3\.php[\"']\s*,\s*\{\s*t_auth_send\s*:([^}]+)\}",
            text, re.S)
        check_m = re.search(
            r"ajax\.php[\"']\s*,\s*\{\s*check_vhod\s*:\s*1\s*,([^}]+)\}",
            text, re.S)
        if not (send_m and check_m):
            return None
        s_block = send_m.group(1)
        c_block = check_m.group(1)

        def _field(block, name, quoted=True):
            if quoted:
                m = re.search(r"\b" + name + r"\s*:\s*[\"']([^\"']+)[\"']",
                              block)
            else:
                m = re.search(r"\b" + name + r"\s*:\s*(\d+)", block)
            return m.group(1) if m else None

        send = {
            "email": _field(s_block, "email"),
            "code": _field(s_block, "code"),
            "code2": _field(s_block, "code2"),
            "t": _field(s_block, "t", quoted=False),
            "hash": _field(s_block, "hash"),
            "u": _field(s_block, "u"),
        }
        check = {
            "user": _field(c_block, "user"),
            "hash": _field(c_block, "hash"),
        }
        if not (send["email"] and send["code"] and send["code2"]
                and send["t"] and send["hash"] and check["hash"]):
            return None
        return {"send": send, "check": check}

    # -- saldo ------------------------------------------------------------

    def fetch_balance(self, html_text=None):
        """Saldo RUB dari #osn_money, atau None. html_text diberikan
        -> parse itu (cek is_logged dulu); None -> GET / segar.
        Kalau None, log SPESIFIK (sesi mati / label tidak ada) —
        jangan menebak angka dari tempat lain."""
        if html_text is not None:
            if not self.is_logged(html_text):
                self.emit("Saldo WMRFast tidak terbaca: HTML yang "
                          "diberikan bukan halaman login (tidak ada "
                          "'#osn_money'/'/logout.php' — sesi mati).")
                return None
            value = self.extract_balance(html_text)
            if value is None:
                self.emit("Saldo WMRFast tidak terbaca: elemen "
                          "'#osn_money' tidak ditemukan / tidak ada "
                          "angka valid di HTML yang diberikan.")
            return value
        try:
            r = self.session.get(f"{WMRFAST_HOST}/",
                                 headers=self._headers(), timeout=30)
        except requests.RequestException:
            return None
        if not (200 <= r.status_code < 300):
            return None
        page = r.text or ""
        if not self.is_logged(page):
            self.emit("Saldo WMRFast tidak terbaca: beranda tanpa "
                      "tanda login — sesi mati.")
            return None
        value = self.extract_balance(page)
        if value is None:
            self.emit("Saldo WMRFast tidak terbaca: '#osn_money' "
                      "tidak ditemukan di beranda login.")
        return value

    # -- daftar tugas ------------------------------------------------------

    @staticmethod
    def _form_blocks(html_text):
        """Potongan <form id='serf_form_N'>...</form> (satu per task)."""
        text = html_text or ""
        blocks = re.findall(
            r"<form\b[^>]*\bid\s*=\s*['\"]serf_form_(\d+)['\"][^>]*>"
            r"(.*?)</form>", text, re.I | re.S)
        return blocks

    @staticmethod
    def _form_prices(form_html):
        """(reward, time) dari span clickprice di satu form."""
        prices = re.findall(
            r"class\s*=\s*['\"]clickprice['\"][^>]*>([^<]*)<",
            form_html or "", re.I)
        reward = None
        time_sec = None
        if len(prices) >= 1:
            m = re.search(r"[\d.,]+", prices[0])
            if m:
                reward = WmrfastClient.parse_amount(m.group(0))
        if len(prices) >= 2:
            m = re.search(r"\d+", prices[1])
            if m:
                time_sec = int(m.group(0))
        return reward, time_sec

    @classmethod
    def parse_youtube_tasks(cls, html_text):
        """-> list {form_id, task_id, timestamp, hash, title, reward,
        duration} dari goyt(id, timestamp, 'hash') di
        serfing_ytn.php (bot.py fetch_youtube_tasks)."""
        out = []
        goyt_re = re.compile(
            r"goyt\(\s*(\d+)\s*,\s*(\d+)\s*,\s*['\"]([^'\"]+)['\"]\s*\)")
        for form_id, form_html in cls._form_blocks(html_text):
            link_m = re.search(
                r"<a\b[^>]*>(.*?)</a>", form_html, re.I | re.S)
            if not link_m:
                continue
            link_html = link_m.group(0)
            m = goyt_re.search(link_html)
            if not m:
                continue
            task_id, timestamp, task_hash = m.groups()
            title = re.sub(r"\s+", " ",
                           re.sub(r"<[^>]+>", " ",
                                  link_m.group(1))).strip()
            reward, time_sec = cls._form_prices(form_html)
            out.append({
                "form_id": form_id,
                "task_id": task_id,
                "timestamp": timestamp,
                "hash": task_hash,
                "title": title,
                "reward": reward if reward is not None else 0.0,
                "duration": time_sec if time_sec is not None else 0,
            })
        return out

    @classmethod
    def parse_website_tasks(cls, html_text):
        """-> list {task_id, href, title, reward, duration} dari
        serfingnew.php (bot.py fetch_website_tasks): link
        class serf_hash ke view_sitesnew.php + atribut timer."""
        out = []
        for form_id, form_html in cls._form_blocks(html_text):
            link_m = re.search(
                r"<a\b[^>]*\bclass\s*=\s*['\"]serf_hash['\"][^>]*>"
                r"(.*?)</a>", form_html, re.I | re.S)
            if not link_m:
                continue
            link_tag = link_m.group(0)
            href_m = re.search(r"href\s*=\s*['\"]([^'\"]+)['\"]",
                               link_tag, re.I)
            if not href_m or "view_sitesnew.php" not in href_m.group(1):
                continue
            timer_m = re.search(r"timer\s*=\s*['\"](\d+)['\"]",
                                link_tag, re.I)
            duration = int(timer_m.group(1)) if timer_m else 10
            title = re.sub(r"\s+", " ",
                           re.sub(r"<[^>]+>", " ",
                                  link_m.group(1))).strip()
            reward, _ = cls._form_prices(form_html)
            out.append({
                "task_id": form_id,
                "href": href_m.group(1),
                "title": title,
                "reward": reward if reward is not None else 0.0,
                "duration": duration,
            })
        return out

    @staticmethod
    def parse_view_claim_params(view_html, view_url=""):
        """(hash, sid) klaim Transitions dari respons
        view_sitesnew.php (bot.py execute_website_task):
        localStorage.setItem("hash"/"sid"); fallback query hh/h
        di URL, sid fallback = task_id (diisi pemanggil)."""
        text = view_html or ""
        hash_m = re.search(
            r"localStorage\.setItem\(\s*[\"']hash[\"']\s*,\s*[\"']"
            r"([^\"']+)[\"']", text)
        sid_m = re.search(
            r"localStorage\.setItem\(\s*[\"']sid[\"']\s*,\s*[\"']?"
            r"([^\"'\)]+)[\"']?", text)
        claim_hash = hash_m.group(1) if hash_m else None
        claim_sid = sid_m.group(1).strip() if sid_m else None
        if not claim_hash and view_url:
            qs_m = re.search(r"[?&](?:hh|h)=([^&#]+)", view_url)
            if qs_m:
                claim_hash = qs_m.group(1)
        return claim_hash, claim_sid

    def _fetch_list_page(self, path):
        """GET halaman daftar kerja. -> (html, None) | (None, "relog")
        | (None, alasan)."""
        try:
            r = self.session.get(f"{WMRFAST_HOST}{path}",
                                 headers=self._headers(), timeout=30)
        except requests.RequestException as e:
            return (None, f"gagal buka {path}: {e}")
        if not (200 <= r.status_code < 300):
            return (None, f"{path} HTTP {r.status_code}")
        if not self.is_logged(r.text):
            return (None, "relog")
        return (r.text, None)

    def fetch_youtube_tasks(self):
        """GET serfing_ytn.php -> (tasks, csrf_headers, balance) |
        (None, "relog") | (None, alasan). "Нет доступных" = daftar
        kosong. Saldo dari halaman; fallback baca ulang beranda."""
        html, err = self._fetch_list_page("/serfing_ytn.php")
        if err is not None:
            return (None, err)
        csrf_headers = self.extract_csrf_headers(html, "serfing_ytn.php")
        balance = self.extract_balance(html)
        if balance is None:
            balance = self.fetch_balance()
        if "Нет доступных" in html:
            return ([], csrf_headers, balance)
        return (self.parse_youtube_tasks(html), csrf_headers, balance)

    def fetch_website_tasks(self):
        """GET serfingnew.php -> (tasks, csrf_headers, balance) |
        (None, "relog") | (None, alasan)."""
        html, err = self._fetch_list_page("/serfingnew.php")
        if err is not None:
            return (None, err)
        csrf_headers = self.extract_csrf_headers(html, "serfingnew.php")
        balance = self.extract_balance(html)
        if balance is None:
            balance = self.fetch_balance()
        return (self.parse_website_tasks(html), csrf_headers, balance)

    # -- start / klaim -----------------------------------------------------

    def youtube_start(self, task):
        """POST ajax_vyt.php {load_video:1, id, time, hash, scrt}
        (bot.py execute_youtube_task) -> ("ok", {wait_s, vid_id,
        claim_id, yhash, yhash2, tit_time}) | ("err", alasan).
        Respons "ok|-|wait|-|vid|-|...|-|claim_id|-|yhash|-|yhash2
        |-|tit_time" dipisah "|-|"."""
        start_payload = {
            "load_video": 1,
            "id": task["task_id"],
            "time": task["timestamp"],
            "hash": task["hash"],
            "scrt": random.randint(100, 600),
        }
        try:
            r = self.session.post(
                f"{WMRFAST_HOST}/ajax_vyt.php",
                data=start_payload,
                headers=self._ajax_headers(
                    f"{WMRFAST_HOST}/serfing_ytn.php"),
                timeout=30)
            raw = r.text if 200 <= r.status_code < 300 else ""
        except requests.RequestException as e:
            return ("err", f"start YouTube gagal: {e}")
        parts = (raw or "").strip().split("|-|")
        if not parts or parts[0] != "ok":
            return ("err", clean_txt(raw)[:120] or "start YouTube gagal")
        wait_sec = (int(parts[1]) if len(parts) > 1
                    and parts[1].isdigit() else int(task["duration"] or 0))
        return ("ok", {
            "wait_s": wait_sec,
            "vid_id": parts[2] if len(parts) > 2 else "",
            "claim_id": parts[4] if len(parts) > 4 else task["task_id"],
            "yhash": parts[5] if len(parts) > 5 else task["hash"],
            "yhash2": parts[6] if len(parts) > 6 else "",
            "tit_time": parts[7] if len(parts) > 7
                        else task["timestamp"],
        })

    def youtube_claim(self, task, start_info):
        """POST ajax_vyt132.php {check_yt_new:1, id, hash, hash2,
        time, video, timer, vss:2, ct, dur} dengan Referer/Origin
        bestnetvideo1.blogspot.com (bot.py execute_youtube_task) ->
        ("paid", earned_RUB) | ("not_paid", teks) | ("err", alasan).
        "+X руб" di teks = angka kredit; "зачислена" tanpa angka =
        reward daftar."""
        wait_sec = int(start_info.get("wait_s") or 0)
        ct = wait_sec + random.randint(1, 3)
        dur = ct + random.randint(30, 240)
        claim_payload = {
            "check_yt_new": 1,
            "id": start_info.get("claim_id") or task["task_id"],
            "hash": start_info.get("yhash") or task["hash"],
            "hash2": start_info.get("yhash2") or "",
            "time": start_info.get("tit_time") or task["timestamp"],
            "video": start_info.get("vid_id") or "",
            "timer": wait_sec,
            "vss": 2,
            "ct": ct,
            "dur": dur,
        }
        claim_headers = {
            "Origin": WMRFAST_YT_CLAIM_ORIGIN,
            "Referer": f"{WMRFAST_YT_CLAIM_ORIGIN}/",
            "X-Requested-With": "XMLHttpRequest",
        }
        try:
            r = self.session.post(
                f"{WMRFAST_HOST}/ajax_vyt132.php",
                data=claim_payload, headers=claim_headers, timeout=30)
            raw = r.text if 200 <= r.status_code < 300 else ""
        except requests.RequestException as e:
            return ("err", f"klaim YouTube gagal: {e}")
        clean_resp = clean_txt(raw)
        if not clean_resp:
            return ("err", "respons kosong dari ajax_vyt132.php")
        m_earned = re.search(r"\+\s*([\d.,]+)\s*руб", clean_resp)
        if m_earned:
            earned = self.parse_amount(m_earned.group(1))
            if earned is not None:
                return ("paid", earned)
        if "зачислена" in clean_resp.lower():
            return ("paid", float(task.get("reward") or 0.0))
        return ("not_paid", clean_resp[:120])

    def website_start(self, task):
        """GET view_sitesnew.php (bot.py execute_website_task) ->
        ("ok", {hash, sid}) | ("err", alasan). Cookie viewserf =
        task_id (goserf); hash/sid dari localStorage.setItem di
        respons, fallback query hh/h."""
        try:
            self.session.cookies.set("viewserf", str(task["task_id"]),
                                     domain="wmrfast.com")
        except Exception:
            pass
        view_url = (task["href"] if task["href"].startswith("http")
                    else f"{WMRFAST_HOST}/{task['href'].lstrip('/')}")
        try:
            r = self.session.get(
                view_url,
                headers=self._headers(
                    f"{WMRFAST_HOST}/serfingnew.php"),
                allow_redirects=False, timeout=30)
            view_text = r.text if 200 <= r.status_code < 400 else ""
        except requests.RequestException as e:
            return ("err", f"buka view_sitesnew gagal: {e}")
        claim_hash, claim_sid = self.parse_view_claim_params(
            view_text, view_url)
        if not claim_hash:
            return ("err", "hash klaim tidak ditemukan di "
                           "view_sitesnew.php")
        return ("ok", {"hash": claim_hash,
                       "sid": claim_sid or str(task["task_id"])})

    def website_claim(self, claim_info, wait_sec):
        """POST check_serf_new.php {hash, sid, mt} (bot.py
        execute_website_task) -> ("paid", earned_RUB) |
        ("not_paid", teks) | ("err", alasan). Respons "ok|earned"
        = dibayar; "no4" = terlalu cepat (situs minta tunggu
        lebih lama)."""
        claim_payload = {
            "hash": claim_info["hash"],
            "sid": claim_info["sid"],
            "mt": self.generate_mt_token(wait_sec),
        }
        try:
            r = self.session.post(
                f"{WMRFAST_HOST}/check_serf_new.php",
                data=claim_payload,
                headers=self._ajax_headers(
                    f"{WMRFAST_HOST}/serfingnew.php"),
                timeout=30)
            raw = r.text if 200 <= r.status_code < 300 else ""
        except requests.RequestException as e:
            return ("err", f"klaim Transitions gagal: {e}")
        parts = (raw or "").strip().split("|")
        if parts and parts[0] == "ok" and len(parts) > 1:
            earned = self.parse_amount(parts[1])
            if earned is not None:
                return ("paid", earned)
            return ("err", f"klaim ok tapi angka tidak terbaca: "
                           f"{clean_txt(raw)[:120]}")
        if parts and parts[0] == "no4":
            needed = parts[1] if len(parts) > 1 else "?"
            return ("not_paid", f"terlalu cepat: situs minta "
                                f"minimal {needed} detik")
        return ("err", clean_txt(raw)[:120] or "klaim Transitions gagal")


# --------------------------------------------------------------------------
# Verifikasi reward — porting RewardVerifier.kt (aturan SAMA PERSIS)
# --------------------------------------------------------------------------


def tab_id():
    """ID tab acak seperti script (tab_<ms>_<8 hex>) — dikirim ke
    endpoint surf/YouTube sebagai tabId."""
    return f"tab_{int(time.time() * 1000)}_{random.getrandbits(32):08x}"


def clean_txt(text):
    """Bersihkan teks HTML (seperti clean_txt() di bot.php): <br> ->
    spasi, buang tag, decode entity, rapikan spasi."""
    s = re.sub(r"<br\s*/?>", " ", text or "", flags=re.I)
    s = strip_tags(s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


# --------------------------------------------------------------------------
# Client HTTP aviso.bz — porting 1:1 dari AVISO-BOT-REFERENCE.php (bot.php).
# --------------------------------------------------------------------------


class AvisoClient:
    def __init__(self, solver, emit, session=None):
        # solver: WaryonoSolver atau None (key kosong -> task yang kena
        # captcha di-skip, bukan ditebak). session bisa di-inject (test).
        self.solver = solver
        self.emit = emit
        self.session = session if session is not None else requests.Session()
        self.session.headers.update({"User-Agent": AVISO_UA})

    def _headers(self, referer=None):
        return {
            "User-Agent": AVISO_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;"
                      "q=0.9,*/*;q=0.8",
            "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": referer or f"{AVISO_HOST}/",
            "Origin": AVISO_HOST,
        }

    def _ajax_headers(self, referer):
        headers = self._headers(referer)
        headers.update({
            "X-Requested-With": "XMLHttpRequest",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "Accept": "application/json, text/javascript, */*; q=0.01",
        })
        return headers

    def _post_ajax(self, url, data, referer):
        """POST form AJAX -> teks respons, atau "" kalau gagal."""
        try:
            r = self.session.post(url, data=data,
                                  headers=self._ajax_headers(referer),
                                  timeout=25)
        except requests.RequestException:
            return ""
        if not (200 <= r.status_code < 300):
            return ""
        return r.text

    def _post_json(self, url, payload, referer):
        """POST JSON (verifikasi hCaptcha) -> teks respons, atau ""."""
        try:
            r = self.session.post(
                url, json=payload,
                headers={
                    "User-Agent": AVISO_UA,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "X-Requested-With": "XMLHttpRequest",
                    "Referer": referer,
                    "Origin": AVISO_HOST,
                },
                timeout=25)
        except requests.RequestException:
            return ""
        if not (200 <= r.status_code < 300):
            return ""
        return r.text

    def visit_referral(self):
        """GET link referral SEBELUM login (?r=cryptoretjeh). Gagal ->
        warning, login TETAP lanjut. Atribusi server tidak bisa
        diverifikasi client."""
        try:
            r = self.session.get(AVISO_REFERRAL_URL,
                                 headers=self._headers(), timeout=25)
            if 200 <= r.status_code < 300:
                self.emit(f"Referral Aviso diterapkan (r={AVISO_REFERRAL_CODE})")
                return True
            self.emit(f"Referral Aviso gagal diterapkan "
                      f"(HTTP {r.status_code}), login tetap dilanjutkan.")
            return False
        except requests.RequestException as e:
            self.emit(f"Referral Aviso gagal diterapkan ({e}), "
                      "login tetap dilanjutkan.")
            return False

    @staticmethod
    def _get_csrf(html_text):
        m = re.search(r'name="csrf-token"\s+content="([^"]+)"',
                      html_text or "", re.I)
        return m.group(1) if m else ""

    @staticmethod
    def is_logged(html_text):
        return ("/logout" in (html_text or "")
                or "Выход" in (html_text or ""))

    @staticmethod
    def _fingerprint_body():
        """Field fingerprint login — NILAI KONSTANTA persis dari script
        asli (murmur/score/hashFont/GPU/dll). Situs menerima nilai-nilai
        ini di script; jangan diubah sembarangan."""
        return {
            "murmur": "8f2b1c9d4e6a7b3c5d8e9f0a1b2c3d4e",
            "murmur2": "",
            "score": "0.9",
            "hashFont": "9f8e7d6c5b4a39281706f5e4d3c2b1a0",
            "userAgent": AVISO_UA,
            "platform": "Linux armv8l",
            "screenRes": "393x873",
            "langs": "id-ID,id,en-US,en",
            "gpu": "Qualcomm~Adreno (TM) 740",
            "os": "Android 10",
            "osName": "Android",
            "browser": "Chrome 150.0.0.0 Blink",
            "timezone": "Asia/Jakarta",
            "memory": "8",
            "hardwareConcurrency": "8",
        }

    def login(self, username, password):
        """Login username/password + csrf + fingerprint.
        -> ("ok", html_home) | ("2fa", None) | ("err", alasan).
        Password TIDAK PERNAH ditulis ke log."""
        try:
            page = self.session.get(f"{AVISO_HOST}/login",
                                    headers=self._headers(), timeout=25)
            page_text = page.text if 200 <= page.status_code < 300 else ""
        except requests.RequestException as e:
            return ("err", f"gagal buka /login: {e}")
        csrf = self._get_csrf(page_text)
        if not csrf:
            return ("err", "csrf tidak ditemukan")
        body = {"func": "login", "username": username,
                "password": password, "csrf_token": csrf}
        body.update(self._fingerprint_body())
        res = self._post_ajax(f"{AVISO_HOST}/ajax/log_reg.php", body,
                              f"{AVISO_HOST}/login")
        try:
            data = json.loads(res) if res else None
        except ValueError:
            data = None
        if not isinstance(data, dict) or not data.get("status"):
            msg = "login gagal"
            if isinstance(data, dict) and data.get("code"):
                msg = clean_txt(str(data["code"]))
            return ("err", msg)
        code = str(data.get("code") or "")
        if "'2fa'" in code or '"2fa"' in code:
            return ("2fa", None)
        # Verifikasi sesi terbentuk (seperti ensure_login di script).
        try:
            dash = self.session.get(f"{AVISO_HOST}/",
                                    headers=self._headers(), timeout=25)
            dash_text = dash.text if 200 <= dash.status_code < 300 else ""
        except requests.RequestException as e:
            return ("err", f"gagal cek sesi: {e}")
        if not self.is_logged(dash_text):
            return ("err", "sesi tidak terbentuk")
        return ("ok", dash_text)

    def submit_2fa(self, code):
        """Kirim kode PIN/2FA dari email (func=2fa, seperti bot.php:
        POST /ajax/log_reg.php func=2fa&code=..., Referer /2fa).
        -> ("ok", html_home) | ("err", alasan).
        Kode TIDAK PERNAH ditulis ke log — pemanggil jangan log
        argumen ini."""
        body = {"func": "2fa", "code": code}
        res = self._post_ajax(f"{AVISO_HOST}/ajax/log_reg.php", body,
                              f"{AVISO_HOST}/2fa")
        try:
            data = json.loads(res) if res else None
        except ValueError:
            data = None
        if not isinstance(data, dict) or not data.get("status"):
            msg = "kode PIN salah"
            if isinstance(data, dict) and data.get("code"):
                msg = clean_txt(str(data["code"]))
            return ("err", msg)
        # Verifikasi sesi terbentuk setelah PIN diterima.
        try:
            dash = self.session.get(f"{AVISO_HOST}/",
                                    headers=self._headers(), timeout=25)
            dash_text = dash.text if 200 <= dash.status_code < 300 else ""
        except requests.RequestException as e:
            return ("err", f"gagal cek sesi: {e}")
        if not self.is_logged(dash_text):
            return ("err", "sesi tidak terbentuk")
        return ("ok", dash_text)

    def ensure_login(self, username, password):
        """GET / dulu (sesi mungkin masih hidup), kalau belum login baru
        login penuh. -> ("ok", html_home) | ("2fa", None) | ("err", alasan)."""
        try:
            dash = self.session.get(f"{AVISO_HOST}/",
                                    headers=self._headers(), timeout=25)
            dash_text = dash.text if 200 <= dash.status_code < 300 else ""
        except requests.RequestException:
            dash_text = ""
        if self.is_logged(dash_text):
            return ("ok", dash_text)
        return self.login(username, password)

    @staticmethod
    def _parse_rub(text):
        """'123.45' / '1 234,56 руб' -> float RUB, atau None."""
        if text is None:
            return None
        s = str(text).replace("\u00a0", " ").replace(" ", "")
        s = re.sub(r"руб\.?", "", s, flags=re.I)
        if "," in s and "." not in s:
            s = s.replace(",", ".")
        return parse_decimal_lenient(s)

    def fetch_balance(self, html_text=None):
        """Saldo RUB dari #new-money-ballans di homepage, atau None."""
        if html_text is None:
            try:
                r = self.session.get(f"{AVISO_HOST}/",
                                     headers=self._headers(), timeout=25)
            except requests.RequestException:
                return None
            if not (200 <= r.status_code < 300):
                return None
            html_text = r.text
        m = re.search(r'id="new-money-ballans"[^>]*>\s*([^<]+)<',
                      html_text or "", re.I)
        if not m:
            return None
        return self._parse_rub(m.group(1))

    # ---------- Surfing ----------

    @staticmethod
    def parse_surf_tasks(html_text):
        """Tombol start-surfing-btn -> [{id, hash, timer}]."""
        out, seen = [], set()
        for tag in re.finditer(
                r'<a\b[^>]*class="[^"]*start-surfing-btn[^"]*"[^>]*>',
                html_text or "", re.I):
            t = tag.group(0)
            mid = re.search(r'data-surfing-id=["\'](\d+)["\']', t, re.I)
            mh = re.search(r'data-hash=["\']([a-f0-9]+)["\']', t, re.I)
            if not mid or not mh:
                continue
            task_id = mid.group(1)
            if task_id in seen:
                continue
            seen.add(task_id)
            mt = re.search(r'data-timer=["\'](\d+)["\']', t, re.I)
            out.append({"id": task_id, "hash": mh.group(1),
                        "timer": int(mt.group(1)) if mt else 0})
        return out

    def fetch_surf_tasks(self):
        """GET /tasks-surf -> ("ok", tasks) | ("relog", None)
        | ("failed", alasan)."""
        try:
            r = self.session.get(f"{AVISO_HOST}/tasks-surf",
                                 headers=self._headers(), timeout=25)
        except requests.RequestException as e:
            return ("failed", f"gagal buka /tasks-surf: {e}")
        if not (200 <= r.status_code < 300):
            return ("failed", f"/tasks-surf HTTP {r.status_code}")
        if not self.is_logged(r.text):
            return ("relog", None)
        return ("ok", self.parse_surf_tasks(r.text))

    @staticmethod
    def _too_early(msg):
        # "tidak selesai" — cek STEM (bukan akhiran): "не завершена"
        # (feminin, bentuk nyata dari situs) maupun "не завершено" /
        # "не закончен". Script PHP hanya cek bentuk maskulin/neuter
        # sehingga "Задача не завершена" lolos dari retry — di sini
        # diperbaiki.
        low = (msg or "").lower()
        return "не завершен" in low or "не закончен" in low

    @staticmethod
    def is_limit(msg):
        """Pesan limit Rusia (seperti is_limit() di script)."""
        low = (msg or "").lower()
        return any(k in low for k in (
            "лимит", "недоступн", "ограничен", "больше не",
            "не осталось", "закончил", "исчерпан"))

    @staticmethod
    def parse_reward(msg):
        """Reward dari pesan sukses: <b>0.05</b> atau '0.05 руб'."""
        if not msg:
            return None
        m = re.search(r"<b>([\d.,]+)</b>", msg)
        if not m:
            m = re.search(r"([\d]+[.,][\d]+)\s*руб", msg, re.I)
        if not m:
            return None
        value = m.group(1)
        if "," in value and "." not in value:
            value = value.replace(",", ".")
        return parse_decimal_lenient(value)

    def claim_surf(self, task, tab, wait):
        """Satu tugas Surfing: go-serf -> tunggu timer -> confirm-serf.
        wait(detik) -> bool (False = dihentikan). -> ("ok", pesan)
        | ("err", pesan) | ("stop", None). Respons go-serf diabaikan
        seperti script (tidak ada payload sukses di sana)."""
        self._post_ajax(
            f"{AVISO_HOST}/ajax/earnings/ajax-serf.php",
            {"id": task["id"], "hash": task["hash"], "func": "go-serf",
             "auto_redirect": "true", "tabId": tab},
            f"{AVISO_HOST}/tasks-surf")
        wait_s = (task["timer"] if task["timer"] > 0 else 1) \
            + random.randint(2, 4)
        if not wait(wait_s):
            return ("stop", None)
        data = {"id": task["id"], "func": "confirm-serf",
                "hash": task["hash"], "tabId": tab}
        msg = "gagal"
        for attempt in range(4):  # 1x + 3x ulang kalau "tidak selesai"
            res = self._post_ajax(
                f"{AVISO_HOST}/ajax/earnings/serf_status.php", data,
                f"{AVISO_HOST}/tasks-surf")
            try:
                data_j = json.loads(res) if res else None
            except ValueError:
                data_j = None
            if not isinstance(data_j, dict):
                return ("err", "respons tidak valid")
            msg = clean_txt(str(data_j.get("message") or "gagal"))
            if data_j.get("success"):
                return ("ok", msg)
            if self._too_early(msg) and attempt < 3:
                if not wait(3):
                    return ("stop", None)
                continue
            return ("err", msg)
        return ("err", msg)

    # ---------- YouTube ----------

    @staticmethod
    def parse_yt_tasks(html_text):
        """(sid, [{id, reward}]) dari /tasks-youtube."""
        sid = ""
        m = re.search(r"var\s+sid\s*=\s*'([^']+)'", html_text or "", re.I)
        if m:
            sid = m.group(1)
        out, seen = [], set()
        parts = re.split(r'<table id="ads-link-', html_text or "")
        for part in parts[1:]:
            m2 = re.match(r"(\d+)", part)
            if not m2:
                continue
            task_id = m2.group(1)
            if task_id in seen:
                continue
            seen.add(task_id)
            rew = ""
            mr = re.search(r'([\d.]+)<span class="ruble-symbol"',
                           part, re.I)
            if mr:
                rew = mr.group(1)
            out.append({"id": task_id, "rew": rew})
        return sid, out

    def fetch_yt_tasks(self):
        """GET /tasks-youtube -> ("ok", sid, tasks) | ("relog", None, None)
        | ("failed", alasan, None)."""
        try:
            r = self.session.get(f"{AVISO_HOST}/tasks-youtube",
                                 headers=self._headers(), timeout=25)
        except requests.RequestException as e:
            return ("failed", f"gagal buka /tasks-youtube: {e}", None)
        if not (200 <= r.status_code < 300):
            return ("failed", f"/tasks-youtube HTTP {r.status_code}", None)
        if not self.is_logged(r.text):
            return ("relog", None, None)
        sid, tasks = self.parse_yt_tasks(r.text)
        return ("ok", sid, tasks)

    @staticmethod
    def parse_yt_payload(page):
        """reportId/hash/timer/videoId dari halaman view, atau None."""
        mr = re.search(r'reportId:\s*"(\d+)"', page or "")
        mh = re.search(r'hash:\s*"([a-f0-9]+)"', page or "")
        mt = re.search(r'timer:\s*"(\d+)"', page or "")
        if not (mr and mh and mt):
            return None
        mv = re.search(r'videoId:\s*"([^"]*)"', page or "")
        return {"report_id": mr.group(1), "hash": mh.group(1),
                "timer": int(mt.group(1)),
                "video_id": mv.group(1) if mv else ""}

    @staticmethod
    def detect_captcha(page):
        """(jenis, sitekey, captcha_id) atau None. hCaptcha butuh
        captchaId; Turnstile dikenali dari cf-turnstile di halaman."""
        m = (re.search(r'data-sitekey="([^"]+)"', page or "")
             or re.search(r"data-sitekey='([^']+)'", page or ""))
        if not m:
            return None
        sitekey = m.group(1)
        mc = re.search(r"captchaId\s*=\s*'([^']+)'", page or "")
        if mc:
            return ("hcaptcha", sitekey, mc.group(1))
        if ("cf-turnstile" in page
                or "challenges.cloudflare.com" in page):
            return ("turnstile", sitekey, None)
        return None

    def claim_yt(self, task, sid, tab, wait):
        """Satu tugas YouTube: buka view -> payload -> (captcha) ->
        tunggu timer -> lapor. wait(detik) -> bool.
        -> ("ok", pesan) | ("err", pesan) | ("skip", alasan)
           | ("stop", None)."""
        base = (f"{AVISO_HOST}/go/create-task-view.php"
                f"?id={task['id']}&tabId={tab}")
        referer = f"{AVISO_HOST}/tasks-youtube"
        try:
            self.session.get(base, headers=self._headers(referer=referer),
                             timeout=25)
            r = self.session.get(base + "&yt_checked=1",
                                 headers=self._headers(referer=referer),
                                 timeout=25)
            page = r.text if 200 <= r.status_code < 300 else ""
        except requests.RequestException as e:
            return ("err", f"gagal buka view: {e}")
        payload = self.parse_yt_payload(page)
        if payload is None:
            cap = self.detect_captcha(page)
            if cap:
                ctype, sitekey, captcha_id = cap
                if self.solver is None:
                    return ("skip",
                            f"{ctype} (key Waryono belum diisi di Railway)")
                method = ("turnstile" if ctype == "turnstile"
                          else "hcaptcha")
                self.emit(f"Aviso YouTube: {ctype} terdeteksi, solve...")
                try:
                    token = self.solver.solve_generic(
                        method, sitekey, "aviso.bz", self.emit)
                except SolveError as e:
                    return ("err", f"solver: {e}")
                if ctype == "hcaptcha":
                    ver = self._post_json(
                        f"{AVISO_HOST}/ajax/captcha.php",
                        {"token": token, "captcha_id": captcha_id}, base)
                    try:
                        vj = json.loads(ver) if ver else None
                    except ValueError:
                        vj = None
                    if isinstance(vj, dict) and vj.get("error"):
                        return ("err", "verifikasi captcha gagal")
                try:
                    r = self.session.get(
                        base + "&yt_checked=1",
                        headers=self._headers(referer=referer), timeout=25)
                    page = r.text if 200 <= r.status_code < 300 else ""
                except requests.RequestException as e:
                    return ("err", f"gagal buka view: {e}")
                payload = self.parse_yt_payload(page)
            else:
                try:
                    r = self.session.get(
                        base + "&yt_checked=1",
                        headers=self._headers(referer=referer), timeout=25)
                    page = r.text if 200 <= r.status_code < 300 else ""
                except requests.RequestException as e:
                    return ("err", f"gagal buka view: {e}")
                payload = self.parse_yt_payload(page)
        if payload is None:
            return ("err", "payload video tidak ditemukan")
        wait_s = max(1, payload["timer"]) + random.randint(2, 3)
        if not wait(wait_s):
            return ("stop", None)
        res = self._post_ajax(
            f"{AVISO_HOST}/ajax/earnings/ajax-youtube-external.php",
            {"hash": payload["hash"], "sid": sid, "task_id": task["id"],
             "report_id": payload["report_id"],
             "video_id": payload["video_id"], "timer": payload["timer"]},
            referer)
        try:
            data_j = json.loads(res) if res else None
        except ValueError:
            data_j = None
        if not isinstance(data_j, dict):
            return ("err", "respons tidak valid")
        if not data_j.get("error"):
            return ("ok", clean_txt(str(data_j.get("html") or "")))
        return ("err", clean_txt(str(data_j.get("html") or "gagal")))


# --------------------------------------------------------------------------
# Client HTTP kronaz.com — porting 1:1 dari KRONAZ-BOT-REFERENCE.php
# (bot.php). API JSON murni: login -> /api/me -> Crane (claim/finish)
# -> bonus harian. TIDAK ADA captcha di script — kalau situs
# menampilkan tantangan captcha/2FA, client MELAPORKAN (bukan
# menebak endpoint atau men-solve).
# --------------------------------------------------------------------------


class KronazClient:
    def __init__(self, emit, session=None):
        # session bisa di-inject (test). Solver Turnstile TIDAK di
        # sini: engine yang memegang WaryonoSolver (SOLVER_LOCK
        # bersama) dan memanggil solve_generic dengan action/cData
        # dari prepare; client hanya mengirim token hasil solve.
        self.emit = emit
        self.session = session if session is not None else requests.Session()
        self.session.headers.update({"User-Agent": KRONAZ_UA})

    def _headers(self, referer=None):
        return {
            "User-Agent": KRONAZ_UA,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
            "Origin": KRONAZ_HOST,
            "Referer": referer or f"{KRONAZ_HOST}/",
            "Content-Type": "application/json",
        }

    def _request(self, method, url, payload=None, referer=None):
        """HTTP -> dict (JSON + "_code"); gagal transport ->
        {"_transport": ..., "_code": 0}; bukan JSON -> {"_raw": ...}."""
        try:
            if method == "POST":
                r = self.session.post(
                    url, json=payload if payload is not None else {},
                    headers=self._headers(referer), timeout=30)
            else:
                r = self.session.get(url, headers=self._headers(referer),
                                     timeout=30)
        except requests.RequestException as e:
            return {"_transport": str(e), "_code": 0}
        try:
            data = json.loads(r.text) if r.text else {}
        except ValueError:
            return {"_raw": (r.text or "")[:400], "_code": r.status_code}
        if not isinstance(data, dict):
            return {"_raw": (r.text or "")[:400], "_code": r.status_code}
        data["_code"] = r.status_code
        return data

    def _request_raw(self, method, url, payload=None, referer=None):
        """HTTP -> TEKS mentah (finish Crane mengembalikan string,
        bukan JSON — seperti script: cek "ещё продолжается").

        v4.3.1: error transport / HTTP-error TIDAK LAGI ditelan jadi
        string kosong (itu membuat loop finish mengira respons sukses
        lalu `break` — celah finish). Transport -> {"_transport": ...,
        "_code": 0}; HTTP >= 400 -> {"_raw": teks, "_code": status}.
        Satu-satunya pemakai adalah crane_finish."""
        try:
            if method == "POST":
                r = self.session.post(
                    url, json=payload if payload is not None else {},
                    headers=self._headers(referer), timeout=30)
            else:
                r = self.session.get(url, headers=self._headers(referer),
                                     timeout=30)
        except requests.RequestException as e:
            return {"_transport": str(e), "_code": 0}
        text = r.text or ""
        if r.status_code >= 400:
            return {"_raw": text[:400], "_code": r.status_code}
        return text

    def api(self, path, data=None, referer=None):
        """GET kalau data None, POST JSON kalau tidak (persis script:
        api($path, $data, $referer))."""
        if data is None:
            return self._request("GET", f"{KRONAZ_HOST}{path}",
                                 referer=referer)
        return self._request("POST", f"{KRONAZ_HOST}{path}", data, referer)

    @staticmethod
    def _err_text(resp):
        """Pesan error dari respons API (field error/message), atau
        teks mentah yang dipotong."""
        if isinstance(resp, dict):
            for key in ("error", "message", "msg"):
                if resp.get(key):
                    return clean_txt(str(resp[key]))
            if resp.get("_transport"):
                return clean_txt(str(resp["_transport"]))
            if resp.get("_raw"):
                return clean_txt(str(resp["_raw"])[:200])
        return clean_txt(str(resp)[:200]) if resp else "gagal"

    @staticmethod
    def _looks_like_captcha(text):
        low = (text or "").lower()
        return any(k in low for k in (
            "captcha", "капч", "hcaptcha", "turnstile",
            "cloudflare", "cf-turnstile"))

    @staticmethod
    def _looks_like_pin(text):
        low = (text or "").lower()
        return any(k in low for k in (
            "2fa", "two-factor", "two factor", "verification code",
            "код подтверждения", "confirm code", "код из письма"))

    @staticmethod
    def is_session_dead(resp):
        """401, atau pesan sesi habis / belum login. Dipakai engine
        untuk re-login (SESSION_DEAD), bukan dihitung gagal."""
        if not isinstance(resp, dict):
            return False
        if resp.get("_code") == 401:
            return True
        low = (str(resp.get("error") or resp.get("message") or "")
               .lower())
        return any(k in low for k in (
            "unauthorized", "не авторизован", "login required",
            "требуется авториза", "session expired", "сессия истекла",
            "not authenticated", "требуется вход"))

    def visit_referral(self):
        """GET link referral SEBELUM login (?ref=13859). Gagal ->
        warning, login TETAP lanjut. Atribusi server tidak bisa
        diverifikasi client."""
        try:
            r = self.session.get(KRONAZ_REFERRAL_URL,
                                 headers=self._headers(), timeout=25)
            if 200 <= r.status_code < 300:
                self.emit(f"Referral Kronaz diterapkan "
                          f"(ref={KRONAZ_REFERRAL_CODE})")
                return True
            self.emit(f"Referral Kronaz gagal diterapkan "
                      f"(HTTP {r.status_code}), login tetap dilanjutkan.")
            return False
        except requests.RequestException as e:
            self.emit(f"Referral Kronaz gagal diterapkan ({e}), "
                      "login tetap dilanjutkan.")
            return False

    @staticmethod
    def balance_rub(user):
        """Saldo akun (kopeck) -> RUB desimal, atau None."""
        if not isinstance(user, dict):
            return None
        value = parse_decimal_lenient(user.get("balance"))
        if value is None:
            return None
        return value / 100.0

    @staticmethod
    def micro_to_rub(value):
        """Reward Crane (mikro-RUB) -> RUB desimal, atau None."""
        parsed = parse_decimal_lenient(value)
        if parsed is None:
            return None
        return parsed / KRONAZ_MICRO

    def me(self):
        """GET /api/me -> user dict, atau {} (sesi mati / gagal)."""
        d = self.api("/api/me")
        if not isinstance(d, dict) or "_transport" in d:
            return {}
        user = d.get("user")
        return user if isinstance(user, dict) else {}

    def login(self, email, password):
        """Login email/password (identifier + password, Referer
        /login). Kunjungan referral dilakukan di sini (sebelum SETIAP
        login — termasuk login ulang setelah PIN) supaya tidak ada
        jalur login yang melewatkannya.
        -> ("ok", user) | ("pin", None) | ("captcha", alasan)
        | ("err", alasan). Password TIDAK PERNAH ditulis ke log."""
        self.visit_referral()
        d = self.api("/api/auth/login",
                     {"identifier": email, "password": password},
                     f"{KRONAZ_HOST}/login")
        if isinstance(d, dict) and isinstance(d.get("user"), dict):
            return ("ok", d["user"])
        err = self._err_text(d)
        if self._looks_like_captcha(err) or self._looks_like_captcha(
                json.dumps(d, ensure_ascii=False)):
            return ("captcha", f"tantangan captcha: {err}")
        if self._looks_like_pin(err) or self._looks_like_pin(
                json.dumps(d, ensure_ascii=False)):
            return ("pin", None)
        if self.is_session_dead(d):
            return ("err", err or "sesi tidak terbentuk")
        return ("err", err or "login gagal")

    def ensure_login(self, email, password):
        """GET /api/me dulu (sesi mungkin masih hidup), kalau belum
        login baru login penuh."""
        user = self.me()
        if user.get("id"):
            return ("ok", user)
        return self.login(email, password)

    def crane_state(self):
        """GET /api/crane -> dict mentah (last/next_at/level/dll)."""
        return self.api("/api/crane", None, f"{KRONAZ_HOST}/crane")

    def daily_bonus(self):
        """POST /api/experience/daily (body JSON kosong, seperti
        script: json_encode([]) — body kosong diterima endpoint).
        -> ("ok", detail) | ("err", detail) | ("relog", detail)."""
        d = self.api("/api/experience/daily", {},
                     f"{KRONAZ_HOST}/experience")
        if self.is_session_dead(d):
            return ("relog", self._err_text(d))
        if isinstance(d, dict) and "_transport" in d:
            return ("err", self._err_text(d))
        if isinstance(d, dict) and d.get("error"):
            return ("err", self._err_text(d))
        if isinstance(d, dict) and d.get("ok"):
            return ("ok", "bonus harian diklaim")
        detail = ""
        if isinstance(d, dict):
            detail = clean_txt(str(d.get("message") or ""))
        return ("ok", detail or "bonus harian sudah diklaim / tidak ada")

    def crane_prepare(self, request_id, refresh=False):
        """POST /api/crane/prepare {requestId} (frontend:
        crane-ui.mjs + crane-captcha-ui.mjs) -> challenge dict:
        {required, id, type, siteKey, action, cData, nonce, prompt,
        images, image, secondaryType} atau {required: false}.
        refresh=True = minta challenge baru (tombol "Perbarui")."""
        payload = {"requestId": request_id}
        if refresh:
            payload["refresh"] = True
        return self.api("/api/crane/prepare", payload,
                        f"{KRONAZ_HOST}/crane")

    def crane_captcha_verify(self, request_id, captcha):
        """POST /api/crane/captcha/verify {requestId, captcha} dengan
        captcha = {id, token?, answer?} (frontend). Sukses -> claim
        boleh jalan dengan captcha {id}. Gagal 404/unknown -> pemanggil
        boleh fallback ke captchaToken gaya script v2 (lihat
        run_crane_once); gagal lain -> jangan claim."""
        return self.api("/api/crane/captcha/verify",
                        {"requestId": request_id, "captcha": captcha},
                        f"{KRONAZ_HOST}/crane")

    def crane_claim(self, request_id=None, captcha=None,
                    captcha_token=None):
        """POST /api/crane/claim. Alur FRONTEND (dipakai dulu):
        {requestId, captcha: {id}} — captcha sebagai OBJEK {id}, bukan
        string token mentah. Fallback gaya script v2 (HANYA kalau
        /captcha/verify terbukti tidak tersedia): {requestId,
        captchaToken}. Tanpa captcha: {requestId} saja."""
        body = {"requestId": request_id or str(uuid.uuid4())}
        if captcha is not None:
            body["captcha"] = captcha
        elif captcha_token is not None:
            body["captchaToken"] = captcha_token
        return self.api("/api/crane/claim", body,
                        f"{KRONAZ_HOST}/crane")

    def crane_finish(self, claim_id):
        """POST /api/crane/finish {claimId} -> TEKS mentah. Script v2
        mengecek string JSON-encoded respons untuk "ещё продолжается"
        (masih jatuh) atau "Падение" — teks mentah ini mengandung
        string yang sama, jadi pengecekan substring di pemanggil
        bekerja untuk keduanya."""
        return self._request_raw(
            "POST", f"{KRONAZ_HOST}/api/crane/finish",
            {"claimId": claim_id}, f"{KRONAZ_HOST}/crane")

    @staticmethod
    def finish_error(resp):
        """Klasifikasi respons POST /api/crane/finish (v4.3.1) ->
        None kalau SUKSES, atau string alasan kalau harus di-retry /
        dilaporkan gagal: "masih jatuh", error JSON/HTTP, transport.
        Loop finish memakai ini supaya error/transport ikut di-retry
        sampai 4x (seperti script v2), bukan `break` di percobaan
        pertama."""
        if isinstance(resp, dict):
            if resp.get("_transport"):
                return KronazClient._err_text(resp)
            code = resp.get("_code") or 0
            if code and code >= 400:
                return (f"HTTP {code}: "
                        f"{KronazClient._err_text(resp)}")
            if resp.get("error"):
                return KronazClient._err_text(resp)
            return None
        text = resp if isinstance(resp, str) else ""
        # JSON string berisi {"error": ...} (finish mengembalikan
        # string JSON-encoded, seperti script v2).
        try:
            parsed = json.loads(text) if text else None
        except (ValueError, TypeError):
            parsed = None
        if isinstance(parsed, dict) and parsed.get("error"):
            return KronazClient._err_text(parsed)
        if "ещё продолжается" in text or "Падение" in text:
            return "Crane masih jatuh (ещё продолжается)"
        low = text.lower()
        if any(k in low for k in ("error", "ошибк", "не удалось",
                                  "failed")):
            return KronazClient._err_text(resp)
        return None

    @staticmethod
    def is_activation_error(resp):
        """Apakah penolakan klaim berarti Crane belum aktif (bukan
        error sementara)? True kalau pesan mengandung aktivasi /
        access / Активация / tugas (atau padanan Rusianya). Dipakai
        loop claim v4.3.1: penolakan semacam ini -> outcome "locked"
        (cek ulang 10 menit lagi), bukan spam retry 6x."""
        if isinstance(resp, dict):
            text = str(resp.get("error") or resp.get("message")
                       or resp.get("_raw") or "")
        else:
            text = str(resp or "")
        low = text.lower()
        return any(k in low for k in (
            "aktivasi", "активац", "access", "tugas", "задани",
            "не актив", "crane belum aktif"))

    @staticmethod
    def crane_access(state):
        """Gate aktivasi Crane (frontend: dialog "Активация крана"):
        state["access"] = {required, completed}. -> (required,
        completed); default required=3 kalau field tidak ada."""
        access = (state or {}).get("access") or {}
        try:
            required = int(access.get("required")
                           or KRONAZ_CRANE_ACCESS_REQUIRED_DEFAULT)
        except (TypeError, ValueError):
            required = KRONAZ_CRANE_ACCESS_REQUIRED_DEFAULT
        try:
            completed = int(access.get("completed") or 0)
        except (TypeError, ValueError):
            completed = 0
        return (required, completed)

    @staticmethod
    def _parse_flight(flight):
        """flight bisa string JSON atau dict -> {"land": ms}."""
        if isinstance(flight, str):
            try:
                flight = json.loads(flight)
            except ValueError:
                return {}
        return flight if isinstance(flight, dict) else {}

    @classmethod
    def claimed_state(cls, state, claim_id):
        """Verifikasi klaim dari GET /api/crane terbaru — aturan v2
        (script + frontend): last.id harus == claim_id DAN reward > 0.
        TIDAK ada cek rescued/landed lagi (itu aturan v1, sudah
        diganti v2). -> {"reward_rub","land","rescued","next_at","now"}
        atau None (id tidak cocok)."""
        if not isinstance(state, dict):
            return None
        last = state.get("last") or {}
        try:
            if int(last.get("id") or 0) != int(claim_id or 0):
                return None
        except (TypeError, ValueError):
            return None
        flight = cls._parse_flight(last.get("flight"))
        try:
            now = int(state.get("now") or time.time() * 1000)
        except (TypeError, ValueError):
            now = int(time.time() * 1000)
        # v4.3.1: land dibaca lenient (bukan int() mentah — crash
        # kalau land string aneh) + samakan detik -> ms.
        land_val = parse_decimal_lenient(flight.get("land"))
        land_ms = int(land_val) if land_val else 0
        if land_ms and land_ms < 1e12:
            land_ms *= 1000
        return {
            "reward_rub": cls.micro_to_rub(last.get("reward")),
            "land": land_ms,
            "rescued": int(last.get("rescued") or 0),
            "next_at": int(last.get("next_at") or 0),
            "now": now,
        }

    # -- Surfing / YouTube (frontend surf-ui.mjs, youtube-ui.mjs) -----
    # List: GET /api/surfing/ dan GET /api/youtube/ -> {campaigns:[...]}
    # (atau bare list). Campaign minimal {id, title}. Reward kampanye
    # dalam kopeck (/100 = RUB, asumsi satuan uang situs — sama seperti
    # saldo); klaim Surfing mengembalikan {reward} yang diverifikasi
    # via delta saldo. YouTube TIDAK PUNYA endpoint claim (jangan
    # dikarang): kredit otomatis server setelah timer habis.

    @staticmethod
    def _campaigns(resp):
        """Ambil list campaign dari respons list (dict["campaigns"]
        atau bare list). Bentuk lain -> [] (pemanggil skip, bukan
        crash)."""
        if isinstance(resp, list):
            return [c for c in resp if isinstance(c, dict)]
        if isinstance(resp, dict):
            for key in ("campaigns", "items", "list", "videos", "sites"):
                value = resp.get(key)
                if isinstance(value, list):
                    return [c for c in value if isinstance(c, dict)]
        return []

    def surfing_list(self):
        """GET /api/surfing/ -> (campaigns, status): status None kalau
        OK, "relog" kalau sesi mati (401), "failed" kalau transport /
        bukan JSON. List kosong ([]) + status None = memang tidak ada
        kampanye — bukan error."""
        resp = self.api("/api/surfing/", None, f"{KRONAZ_HOST}/surf")
        if self.is_session_dead(resp):
            return ([], "relog")
        if isinstance(resp, dict) and ("_transport" in resp
                                      or "_raw" in resp):
            return ([], "failed")
        return (self._campaigns(resp), None)

    def surfing_start(self, campaign_id):
        """POST /api/surfing/start {id} -> {id, left, openUrl,
        isolatedWindow}."""
        return self.api("/api/surfing/start", {"id": int(campaign_id)},
                        f"{KRONAZ_HOST}/surf")

    def surfing_pulse(self, campaign_id, window_open=True,
                      visible_away=False):
        """POST /api/surfing/pulse {id, windowOpen, visibleAway} —
        heartbeat TIAP 2 DETIK selama view (frontend). state !=
        'active' = view batal -> pemanggil cancel + berhenti."""
        return self.api("/api/surfing/pulse",
                        {"id": int(campaign_id), "windowOpen": bool(window_open),
                         "visibleAway": bool(visible_away)},
                        f"{KRONAZ_HOST}/surf")

    def surfing_claim(self, campaign_id):
        """POST /api/surfing/claim {id} -> {reward} (kopeck)."""
        return self.api("/api/surfing/claim", {"id": int(campaign_id)},
                        f"{KRONAZ_HOST}/surf")

    def surfing_cancel(self, campaign_id):
        """POST /api/surfing/cancel {id} (best-effort saat view batal)."""
        return self.api("/api/surfing/cancel", {"id": int(campaign_id)},
                        f"{KRONAZ_HOST}/surf")

    def youtube_list(self):
        """GET /api/youtube/ -> (campaigns, status), sama seperti
        surfing_list: None = OK, "relog" = sesi mati, "failed" =
        transport/bukan JSON."""
        resp = self.api("/api/youtube/", None, f"{KRONAZ_HOST}/youtube")
        if self.is_session_dead(resp):
            return ([], "relog")
        if isinstance(resp, dict) and ("_transport" in resp
                                      or "_raw" in resp):
            return ([], "failed")
        return (self._campaigns(resp), None)

    def youtube_start(self, campaign_id):
        """POST /api/youtube/start {id} -> {id, left, openUrl}."""
        return self.api("/api/youtube/start", {"id": int(campaign_id)},
                        f"{KRONAZ_HOST}/youtube")

    def youtube_cancel(self, campaign_id):
        """POST /api/youtube/cancel {id} (best-effort saat batal)."""
        return self.api("/api/youtube/cancel", {"id": int(campaign_id)},
                        f"{KRONAZ_HOST}/youtube")

    def open_url(self, url):
        """GET URL advertiser/video (openUrl dari start) supaya server
        melihat URL pernah dimuat — frontend membuka popup ke URL ini;
        server BISA menolak klaim kalau URL tidak pernah dimuat.
        -> True kalau HTTP 2xx/3xx, False kalau gagal (pemanggil tetap
        lanjut + catat warning; isi URL tidak dipakai)."""
        if not url:
            return False
        try:
            r = self.session.get(url, headers=self._headers(
                f"{KRONAZ_HOST}/"), timeout=KRONAZ_VIEW_OPEN_TIMEOUT_S)
            return 200 <= r.status_code < 400
        except requests.RequestException:
            return False

    # -- Mining collect + claim (frontend mining-ui.mjs) ----------------
    # GET /api/mining -> {machines[], round, balances, room, config,
    # enabled, preview, history, now}. Collect per mesin TERPASANG
    # (x !== null) dengan blok >= 0,01: POST /api/mining/action
    # {action:"collect", id, requestId} -> state mining lengkap yang
    # baru. Sukses frontend: "Блоки собраны и учтены в текущем
    # раунде". Collect TIDAK langsung menambah RUB — blok masuk
    # hitungan ronde; RUB masuk saat settlement ronde (00:00/12:00
    # MSK) berdasarkan share. Claim: POST /api/mining/action
    # {action:"claim", requestId} (tanpa id) — toast "Награда
    # переведена на баланс"; efeknya BELUM TERBUKTI (situs bilang
    # reward masuk otomatis), jadi SELALU verifikasi via delta saldo.
    # Aksi lain (buy/place/store/upgrade/expand/decor) DI LUAR SCOPE
    # dan TIDAK PERNAH dipanggil engine ini (pembelian = transaksi,
    # butuh persetujuan user per aksi).

    def mining_state(self):
        """GET /api/mining -> dict mentah (state lengkap)."""
        return self.api("/api/mining", None, f"{KRONAZ_HOST}/mining")

    def mining_action(self, action, extra=None):
        """POST /api/mining/action {action, ...extra, requestId}.
        HANYA dipakai untuk 'collect' dan 'claim' oleh engine."""
        payload = {"action": action}
        if extra:
            payload.update(extra)
        payload["requestId"] = str(uuid.uuid4())
        return self.api("/api/mining/action", payload,
                        f"{KRONAZ_HOST}/mining")

    def mining_collect(self, machine_id):
        """POST /api/mining/action {action:"collect", id}."""
        return self.mining_action("collect", {"id": int(machine_id)})

    def mining_claim(self):
        """POST /api/mining/action {action:"claim"} (tanpa id)."""
        return self.mining_action("claim")

    @staticmethod
    def mining_collectible_blocks(machine):
        """Blok yang bisa dikumpulkan dari satu mesin, dari state
        SEGAR (chargeUnits saat fetch): float, atau 0. Mesin di
        inventaris (x null) tidak bekerja -> 0 walau charge ada."""
        if not isinstance(machine, dict):
            return 0.0
        if machine.get("x") is None:
            return 0.0
        value = parse_decimal_lenient(machine.get("chargeUnits"))
        return float(value) if value is not None else 0.0

    @staticmethod
    def mining_unclaimed_history(state):
        """Entri history ronde yang reward-nya tertahan: claimed is
        None DAN ronde sudah berakhir (ends <= now). -> list dict
        {ends, amount, claimed}. amount dalam kopeck."""
        if not isinstance(state, dict):
            return []
        history = state.get("history") or []
        try:
            now_ms = int(state.get("now") or time.time() * 1000)
        except (TypeError, ValueError):
            now_ms = int(time.time() * 1000)
        out = []
        for entry in history:
            if not isinstance(entry, dict):
                continue
            if entry.get("claimed") is not None:
                continue
            try:
                ends = int(entry.get("ends") or 0)
            except (TypeError, ValueError):
                continue
            if ends and ends <= now_ms:
                out.append(entry)
        return out

    @staticmethod
    def cooldown_s(state):
        """Sisa cooldown Crane (detik) dari last.next_at - now."""
        if not isinstance(state, dict):
            return 0.0
        last = state.get("last") or {}
        try:
            next_at = int(last.get("next_at") or 0)
            now = int(state.get("now") or time.time() * 1000)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, (next_at - now) / 1000.0)

    @staticmethod
    def fall_wait_s(claim, now_ms=None):
        """Berapa detik menunggu sampai Crane jatuh (land - now),
        dibatasi KRONAZ_FALL_WAIT_MAX_S; kalau land tidak ada -> 2 dtk
        (default script).

        v4.3.1 (audit): land dibaca lenient via parse_decimal_lenient
        (int() mentah crash kalau land string aneh seperti "12.5"
        atau "abc"); land dalam DETIK (epoch ~1,7e9) dikali 1000
        supaya tidak dihitung sudah lewat (need 0 -> finish terlalu
        dini). land ms (epoch ~1,7e12) dipakai apa adanya."""
        if not isinstance(claim, dict):
            return 2.0
        flight = KronazClient._parse_flight(claim.get("flight"))
        land = parse_decimal_lenient(flight.get("land"))
        if not land:
            return 2.0
        if now_ms is None:
            now_ms = int(time.time() * 1000)
        if land < 1e12:
            land = land * 1000.0
        need = max(0.0, (land - now_ms) / 1000.0)
        return min(need, float(KRONAZ_FALL_WAIT_MAX_S))

    @staticmethod
    def level_bonus_pct(state):
        """Bonus level dari state Crane: levelBonuses[level-1] %."""
        if not isinstance(state, dict):
            return 0
        try:
            lvl = int(state.get("level") or 1)
        except (TypeError, ValueError):
            lvl = 1
        bonuses = state.get("levelBonuses") or []
        if 0 < lvl <= len(bonuses):
            try:
                return int(bonuses[lvl - 1])
            except (TypeError, ValueError):
                return 0
        return 0


def _delta_sufficient_quantized(reported, balance_before, balance_after,
                                decimals):
    """Bandingkan delta saldo dalam satuan bulat presisi saldo.

    Saldo Kronaz/Aviso berpresisi kopeck (decimals=2) sementara reward
    bisa berpresisi mikro-RUB (mis. Crane 0,020028 RUB): situs
    mengkredit reward itu sebagai kopeck utuh (0,02), jadi ambang
    float `reported - 1e-9` mustahil tercapai dan klaim yang masuk
    divonis UNVERIFIED (bukti live 8 Des 2026 16:51 WIB: delta 0,02
    vs ambang 0,020027999). floor() pada reported: situs terbukti
    membulatkan KE BAWAH ke kopeck (0,020028 -> 0,02, bukan 0,03 —
    round-half-up salah karena menuntut 0,03 untuk reward 0,025xxx
    padahal situs bisa mengkredit 0,02). `+ 1e-9` di dalam floor
    hanya menetralkan galat float (0,29*100 = 28,999999999999996).
    max(..., 1): reported < 1 satuan tetap wajib ada delta >= 1
    satuan — tanpa guard ini delta 0 lolos untuk reward sub-satuan.
    -> True kalau delta mencukupi."""
    unit = 10 ** decimals
    delta_units = (round(balance_after * unit)
                   - round(balance_before * unit))
    if reported is None:
        return delta_units > 0
    reported_units = math.floor(reported * unit + 1e-9)
    return delta_units >= max(reported_units, 1) and delta_units > 0


def verify_reward(reported, balance_before, balance_after, raw_status,
                  decimals=None):
    """-> "VERIFIED" | "ZERO_REWARD" | "UNVERIFIED" | "FAILED".

    1. rawStatus mengandung "fail" / diawali "unknown" / "timeout" -> FAILED.
    2. reported <= 0 -> ZERO_REWARD (bukan pemasukan).
    3. reported > 0 DAN kedua saldo terbaca DAN delta >= reported - eps
       -> VERIFIED.
    4. Selain itu -> UNVERIFIED (status "done" saja TIDAK PERNAH dihitung
       sebagai pemasukan — perbaikan bug kritis APK v1.4.0).

    decimals: presisi saldo dalam desimal (mis. 2 untuk Kronaz/Aviso
    yang saldonya kopeck). Kalau diisi, perbandingan memakai
    _delta_sufficient_quantized (aritmetika integer satuan saldo)
    karena reward mikro-RUB dikredit situs sebagai kopeck utuh.
    None (default) = perbandingan float lama — dipakai Satoshion
    (saldo sats 4 desimal) dan SeoFast; JANGAN isi 2 untuk mereka.
    """
    status = (raw_status or "").strip().lower()
    if "fail" in status or status.startswith("unknown") or status.startswith("timeout"):
        return "FAILED"
    if reported is None or reported <= 0.0:
        return "ZERO_REWARD"
    if balance_before is None or balance_after is None:
        return "UNVERIFIED"
    if decimals is not None:
        if _delta_sufficient_quantized(reported, balance_before,
                                       balance_after, decimals):
            return "VERIFIED"
        return "UNVERIFIED"
    if balance_after - balance_before >= reported - EPSILON:
        return "VERIFIED"
    return "UNVERIFIED"


def verify_task_reward(reported, balance_before, balance_after,
                       decimals=None):
    """Verifikasi reward task (Wheel/Hack/Faucet) dari DELTA SALDO —
    porting ClaimEngine.kt verifyTaskReward (aturan SAMA PERSIS dengan
    APK v2.0.4). Task tidak punya endpoint status terpisah seperti
    adslab_status.php, jadi delta saldo satu-satunya sumber kebenaran.

    -> (reported_untuk_record, verification):
    - reported <= 0 ("Try again") -> (0.0, "ZERO_REWARD").
    - reported > 0 -> VERIFIED kalau delta >= reported - epsilon,
      kalau tidak UNVERIFIED.
    - reported None (halaman tidak menyebut angka) -> VERIFIED kalau
      delta > epsilon (reported = delta, angka dari saldo itu sendiri),
      kalau tidak UNVERIFIED.
    - Saldo tidak terbaca -> UNVERIFIED (kecuali reported <= 0).

    decimals: lihat verify_reward — isi 2 untuk Kronaz/Aviso
    (saldo kopeck, reward bisa mikro-RUB); None (default) untuk
    Satoshion (sats 4 desimal) dan SeoFast.
    """
    if reported is not None and reported <= 0.0:
        return (0.0, "ZERO_REWARD")
    if balance_before is None or balance_after is None:
        return (reported if reported is not None else 0.0, "UNVERIFIED")
    delta = balance_after - balance_before
    if decimals is not None:
        if _delta_sufficient_quantized(reported, balance_before,
                                       balance_after, decimals):
            return (reported if reported is not None else delta,
                    "VERIFIED")
        return (reported if reported is not None else 0.0, "UNVERIFIED")
    if reported is not None:
        if delta >= reported - EPSILON:
            return (reported, "VERIFIED")
        return (reported, "UNVERIFIED")
    if delta > EPSILON:
        return (delta, "VERIFIED")
    return (0.0, "UNVERIFIED")


def _balance_delta_sufficient(balance_after, balance_before, reported,
                              decimals=None):
    """Apakah delta saldo sudah cukup untuk memverifikasi reward?
    reported <= 0 -> delta tidak dibutuhkan (ZERO_REWARD).
    Saldo tidak terbaca -> tidak cukup (layak dibaca ulang).
    decimals: lihat verify_reward — isi 2 untuk Kronaz/Aviso."""
    if balance_after is None or balance_before is None:
        return False
    if reported is not None and reported <= 0:
        return True
    if decimals is not None:
        return _delta_sufficient_quantized(reported, balance_before,
                                           balance_after, decimals)
    delta = balance_after - balance_before
    if reported is not None:
        return delta >= reported - EPSILON
    return delta > EPSILON


def reread_balance_after(read_fn, balance_before, reported,
                         sleep_fn=None, decimals=None):
    """Baca saldo sesudah klaim, dengan baca-ulang kalau bacaan pertama
    belum menunjukkan delta reward (saldo basi — lihat konstanta
    BALANCE_VERIFY_* di atas).

    read_fn HARUS melakukan request HTTP baru tiap dipanggil (bukan
    nilai cache). Kalau balance_before None, tidak ada yang bisa
    dibandingkan — kembalikan bacaan pertama apa adanya.
    sleep_fn(detik) -> False = berhenti (stop diminta).
    decimals: presisi saldo (2 untuk Kronaz/Aviso) — diteruskan ke
    _balance_delta_sufficient; None = perbandingan float lama.
    -> (balance_after, jumlah_baca_ulang). Kalau semua bacaan tetap
    tanpa delta, kembalikan bacaan terakhir (pemanggil tetap
    UNVERIFIED — tidak ada VERIFIED palsu)."""
    balance_after = read_fn()
    if balance_before is None:
        return balance_after, 0
    rereads = 0
    while rereads < BALANCE_VERIFY_REREADS:
        if _balance_delta_sufficient(balance_after, balance_before,
                                     reported, decimals):
            break
        if sleep_fn is not None and not sleep_fn(BALANCE_VERIFY_DELAY_S):
            break
        rereads += 1
        balance_after = read_fn()
    return balance_after, rereads


def backoff_delay_min(cycle):
    """Jeda backoff (menit) untuk siklus ke-`cycle`: 10 -> 20 -> 30 -> 60."""
    return BACKOFF_DELAYS_MIN[min(cycle, len(BACKOFF_DELAYS_MIN) - 1)]


# Backoff RollerCoin (v4.5.14, perintah NealZz 10 Des 2026 14:40 WIB:
# "backoff jgn lama, bisa diatur di apk") — ladder lama [10, 20, 30,
# 60] diganti tangga ganda dari base yang bisa diatur APK:
# base, 2x base, ... dijepit cap. Default baru base 5 mnt / cap
# 15 mnt -> [5, 10, 15, 15, ...]. Base dijepit 1-60, cap dijepit
# base-120.
ROLLERCOIN_BACKOFF_BASE_DEFAULT_MIN = 5.0
ROLLERCOIN_BACKOFF_CAP_DEFAULT_MIN = 15.0


def rollercoin_backoff_delay_min(cycle, base_min=None, cap_min=None):
    """Jeda backoff RollerCoin (menit) siklus ke-`cycle` (v4.5.14):
    base -> 2x base -> ... dijepit cap."""
    try:
        base = float(base_min) if base_min is not None \
            else ROLLERCOIN_BACKOFF_BASE_DEFAULT_MIN
    except (TypeError, ValueError):
        base = ROLLERCOIN_BACKOFF_BASE_DEFAULT_MIN
    try:
        cap = float(cap_min) if cap_min is not None \
            else ROLLERCOIN_BACKOFF_CAP_DEFAULT_MIN
    except (TypeError, ValueError):
        cap = ROLLERCOIN_BACKOFF_CAP_DEFAULT_MIN
    base = max(1.0, min(60.0, base))
    cap = max(base, min(120.0, cap))
    return min(base * (2 ** max(0, int(cycle))), cap)


# --------------------------------------------------------------------------
# Engine — loop klaim di background thread + state bersama (thread-safe)
# --------------------------------------------------------------------------


class Engine:
    def __init__(self):
        self.lock = threading.RLock()  # RLock: snapshot() memanggil
        # verified_last_24h() yang juga mengambil lock yang sama.
        self.stop_event = threading.Event()
        self.started_at = time.time()
        self.phase = "idle"  # idle | running | waiting | backoff | login
        self.running = False
        self.configured = Config.configured()
        self.solver_name = Config.solver
        self.email_masked = mask_email(Config.email) if Config.email else "-"
        self.balance = None
        self.total_verified_claims = 0
        self.total_verified_sats = 0.0
        self.total_failed = 0
        self.consecutive_fails = 0
        self.backoff_cycle = 0
        self.backoff_until = None
        self.last_claim = None  # dict ringkas klaim terakhir
        self.log_lines = deque(maxlen=MAX_LOG_LINES)
        self.history = self._load_history()
        self._apply_history_aggregates()
        self.client = None
        self.thread = None
        # Task lain (v2): guard cooldown Hack + interval Faucet di memori,
        # hasil terakhir per task untuk dashboard / JSON (widget APK).
        self.next_hack_at = None  # epoch detik; None = belum diketahui
        self.last_faucet_attempt = None  # epoch detik
        self.last_extra = {}  # task -> {"outcome", "detail", "time"}
        # Task lain (v3): guard Check-in sekali sehari (tanggal UTC) +
        # interval Collect Mining di memori (restart service mereset
        # guard — halaman situs tetap sumber kebenaran).
        self.last_checkin_date = None  # "YYYY-MM-DD" (UTC)
        self.last_mining_collect_at = None  # epoch detik

    # -- log & state ------------------------------------------------------

    def emit(self, text):
        stamp = datetime.now(timezone.utc).astimezone().strftime("%H:%M:%S")
        line = f"{stamp} {text}"
        with self.lock:
            self.log_lines.append(line)
        log.info(text)

    def _set_phase(self, phase):
        with self.lock:
            self.phase = phase

    def _set_balance(self, value):
        with self.lock:
            if value is not None:
                self.balance = value

    def _verify_balance_after(self, balance_before, reported):
        """Saldo sesudah klaim + baca-ulang kalau bacaan pertama basi
        (lihat reread_balance_after). -> balance_after (atau None)."""
        balance_after, rereads = reread_balance_after(
            self.client.fetch_balance, balance_before, reported,
            self._sleep_interruptible)
        self._set_balance(balance_after)
        if rereads:
            self.emit(f"Saldo sesudah klaim dibaca ulang {rereads}x "
                      "(bacaan pertama belum menunjukkan delta).")
        return balance_after

    # -- history (file JSON, best-effort — boleh hilang saat restart) -----

    def _load_history(self):
        try:
            with open(HISTORY_FILE, "r") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data[-MAX_HISTORY:]
        except Exception:
            pass
        return []

    def _save_history(self):
        try:
            with open(HISTORY_FILE, "w") as f:
                json.dump(self.history[-MAX_HISTORY:], f)
        except Exception as e:
            log.warning("Gagal simpan history: %s", e)

    def _apply_history_aggregates(self):
        verified = [h for h in self.history if h.get("verification") == "VERIFIED"]
        self.total_verified_claims = len(verified)
        self.total_verified_sats = sum(h.get("reported_reward", 0.0) for h in verified)
        self.total_failed = sum(1 for h in self.history
                                if h.get("verification") == "FAILED")
        if self.history:
            self.last_claim = self.history[-1]

    def _record_claim(self, record):
        with self.lock:
            self.history.append(record)
            self.history = self.history[-MAX_HISTORY:]
            self.last_claim = record
            if record["verification"] == "VERIFIED":
                self.total_verified_claims += 1
                self.total_verified_sats += record["reported_reward"]
            elif record["verification"] == "FAILED":
                self.total_failed += 1
        self._save_history()

    def verified_last_24h(self):
        cutoff = time.time() - 24 * 3600
        with self.lock:
            return sum(
                h.get("reported_reward", 0.0)
                for h in self.history
                if h.get("verification") == "VERIFIED"
                and h.get("timestamp", 0) >= cutoff
            )

    # -- satu klaim penuh -------------------------------------------------

    def login_once(self):
        self._set_phase("login")
        self.emit("Login ke Satoshion...")
        self.client.visit_referral()
        result = self.client.login(Config.email)
        if result == "rate_limited":
            # v4.3.8 (R1): teruskan penanda ke run_loop — JANGAN hitung
            # sebagai gagal biasa, JANGAN tulis "Login gagal. Cek email."
            return "rate_limited"
        if result:
            self.emit("Login berhasil!")
            return True
        self.emit("Login gagal. Cek email.")
        return False

    def run_one_claim(self):
        """Satu putaran klaim. -> ("paid", record) | ("wait", None)
        | ("fail", alasan) | ("session_dead", None)"""
        self._set_phase("running")
        self.emit("Membuka Unlimited Faucet...")
        csrf = self.client.fetch_unlimited_csrf()
        if csrf is None:
            self.emit("Session mati / gagal ambil CSRF.")
            return ("session_dead", None)

        balance_before = self.client.fetch_balance()
        self._set_balance(balance_before)

        kind, a, b = self.client.submit_claim(csrf)
        if kind == "wait":
            self.emit("Site minta cooldown.")
            return ("wait", None)
        if kind == "fail":
            self.emit(a)
            self._record_claim(self._make_record(
                uuid=f"fail-{int(time.time())}", reported=0.0,
                balance_before=balance_before, balance_after=None,
                raw_status="submit_failed", verification="FAILED", error=a))
            return ("fail", a)

        uuid, captcha_url = a, b
        self.emit(f"Dapat UUID: {uuid}")
        t0 = time.time()
        try:
            solved = self.client.solver.solve_adslab(uuid, captcha_url, self.emit)
        except SolveError as e:
            self.emit(f"Solve Adslab gagal dalam {time.time() - t0:.1f} dtk: {e}")
            self._record_claim(self._make_record(
                uuid=uuid, reported=0.0, balance_before=balance_before,
                balance_after=None, raw_status="solve_failed",
                verification="FAILED", error=f"Adslab solve gagal: {e}"))
            return ("fail", f"Adslab solve gagal: {e}")
        self.emit(f"Solve Adslab selesai dalam {time.time() - t0:.1f} dtk.")

        if self.client.solver.kind == "waryono":
            self.emit("Token Adslab didapat, submit ke adslab.me...")
            sub = self.client.submit_adslab_token(captcha_url, uuid, solved)
        else:
            if not solved.startswith("https://satoshion.top/"):
                self.emit("Skipcha mengembalikan jawaban bukan URL Satoshion.")
                self._record_claim(self._make_record(
                    uuid=uuid, reported=0.0, balance_before=balance_before,
                    balance_after=None, raw_status="submit_failed",
                    verification="FAILED",
                    error="Skipcha hosted gagal (jawaban bukan URL)"))
                return ("fail", "Skipcha hosted gagal (jawaban bukan URL)")
            self.emit("Return URL didapat!")
            sub = self.client.submit_adslab_return_url(solved, uuid)

        if sub is None:
            self._record_claim(self._make_record(
                uuid=uuid, reported=0.0, balance_before=balance_before,
                balance_after=None, raw_status="submit_failed",
                verification="FAILED", error="Submit Adslab gagal (lihat log)"))
            return ("fail", "Submit Adslab gagal (lihat log)")

        self.emit("Cek status pembayaran...")
        return self._poll_status(uuid, sub, balance_before)

    def _poll_status(self, uuid, sub, balance_before):
        last_raw = "pending"
        t0 = time.time()
        polls = 0
        for _ in range(MAX_STATUS_POLLS):
            if self.stop_event.is_set():
                return ("fail", "Dihentikan saat polling status.")
            polls += 1
            status, value = self.client.check_adslab_status(sub)
            if status == "done":
                balance_after = self._verify_balance_after(
                    balance_before, value)
                raw = f"done reward={format_sats(value)}"
                verification = verify_reward(value, balance_before,
                                             balance_after, raw)
                record = self._make_record(
                    uuid=uuid, reported=value, balance_before=balance_before,
                    balance_after=balance_after, raw_status=raw,
                    verification=verification, error=None)
                self._record_claim(record)
                self.emit(f"Status done dalam {time.time() - t0:.1f} dtk "
                          f"({polls} cek).")
                return ("paid", record)
            if status in ("failed", "unknown"):
                self.emit(f"Payout {status} dalam {time.time() - t0:.1f} dtk "
                          f"({polls} cek).")
                self._record_claim(self._make_record(
                    uuid=uuid, reported=0.0, balance_before=balance_before,
                    balance_after=None, raw_status=status,
                    verification="FAILED", error=f"Payout {status}"))
                return ("fail", f"Payout {status}")
            if status == "http_error":
                last_raw = f"http:{value}"
                self.emit(f"Cek status: HTTP {value}, coba lagi...")
            elif status == "error":
                last_raw = "error"
                self.emit(f"Cek status gagal ({value}), coba lagi...")
            else:
                last_raw = "pending"
            time.sleep(STATUS_POLL_INTERVAL_S)
        self.emit(f"Timeout nunggu konfirmasi pembayaran "
                  f"(dalam {time.time() - t0:.1f} dtk, {polls} cek).")
        self._record_claim(self._make_record(
            uuid=uuid, reported=0.0, balance_before=balance_before,
            balance_after=None, raw_status=f"timeout (terakhir: {last_raw})",
            verification="FAILED", error="Timeout nunggu konfirmasi"))
        return ("fail", "Timeout nunggu konfirmasi")

    def _make_record(self, uuid, reported, balance_before, balance_after,
                     raw_status, verification, error, task="unlimited"):
        return {
            "uuid": uuid,
            "timestamp": time.time(),
            "time": datetime.now(timezone.utc).astimezone().strftime(
                "%Y-%m-%d %H:%M:%S"),
            "solver": self.solver_name,
            "task": task,
            "reported_reward": reported,
            "balance_before": balance_before,
            "balance_after": balance_after,
            "verification": verification,
            "raw_status": raw_status,
            "error": error,
        }

    # -- task lain: Wheel / Hack / Faucet (v2 — porting ClaimEngine.kt) --

    def _set_last_extra(self, task, outcome, detail):
        with self.lock:
            self.last_extra[task] = {
                "outcome": outcome,
                "detail": detail,
                "time": datetime.now(timezone.utc).astimezone().strftime(
                    "%Y-%m-%d %H:%M:%S"),
            }

    def _finish_task(self, task, uuid, reported, balance_before,
                     balance_after, verification, raw_status, error):
        """Catat hasil satu task ke history (seperti klaim Unlimited tapi
        dengan field task). Klaim VERIFIED menambah penghitung sesi, sama
        seperti klaim Unlimited (porting finishTaskClaim APK)."""
        record = self._make_record(
            uuid=uuid, reported=reported, balance_before=balance_before,
            balance_after=balance_after, raw_status=raw_status,
            verification=verification, error=error, task=task)
        self._record_claim(record)
        return record

    def run_wheel_once(self):
        """Satu putaran Fortune Wheel (spin x1, hanya kalau poin >= 1).
        -> ("done", record) | ("skipped", alasan) | ("failed", alasan)
           | ("blocked", alasan)."""
        self.emit("Wheel: cek poin spin...")
        points = self.client.fetch_wheel_points()
        if points is None:
            return ("failed", "Wheel: halaman tidak bisa dibaca.")
        if points < 1:
            self.emit(f"Wheel: {points} poin, lewati (butuh 1 poin).")
            return ("skipped", "Wheel: 0 poin, lewati")
        balance_before = self.client.fetch_balance()
        self._set_balance(balance_before)
        uuid = f"wheel-{int(time.time() * 1000)}"
        kind, value, detail = self.client.spin_wheel(1)
        if kind == "no_points":
            return ("skipped", "Wheel: poin habis saat spin.")
        if kind == "form_not_recognized":
            self.emit("Wheel: form tidak dikenali, tidak ada spin.")
            return ("blocked", f"Form Wheel tidak dikenali: {value[:120]}")
        if kind == "failed":
            return ("failed", value)
        balance_after = self._verify_balance_after(balance_before, value)
        reported, verification = verify_task_reward(
            value, balance_before, balance_after)
        record = self._finish_task(
            "wheel", uuid, reported, balance_before, balance_after,
            verification, f"wheel spin: {(detail or '')[:120]}",
            None if verification == "VERIFIED"
            else "Wheel: reward tidak terverifikasi dari saldo.")
        self.emit(f"Wheel: spin selesai — {verification}, "
                  f"+{format_sats(reported)} sats.")
        return ("done", record)

    def run_hack_once(self):
        """Satu percobaan Hack Blockchain (hanya kalau tidak cooldown).
        -> ("done", record) | ("skipped", alasan) | ("failed", alasan)
           | ("blocked", alasan)."""
        now = time.time()
        if self.next_hack_at is not None and now < self.next_hack_at:
            return ("skipped", "Hack: masih cooldown.")
        self.emit("Hack: cek status cooldown...")
        status, value = self.client.fetch_hack_status()
        if status == "locked":
            if value is not None:
                self.next_hack_at = now + value
            self.emit("Hack: masih cooldown, lewati.")
            return ("skipped",
                    f"Hack: masih cooldown ({value if value is not None else '?'} detik).")
        if status == "unknown":
            return ("failed", f"Hack: {value[:120]}")
        # open
        balance_before = self.client.fetch_balance()
        self._set_balance(balance_before)
        uuid = f"hack-{int(time.time() * 1000)}"
        kind, value, detail = self.client.run_hack()
        if kind == "locked":
            if value is not None:
                self.next_hack_at = time.time() + value
            return ("skipped", "Hack: masih cooldown.")
        if kind == "captcha":
            self.emit(f"Hack: minta captcha ({value}) — tidak ditebak, dilewati.")
            return ("blocked", f"Hack minta captcha ({value}).")
        if kind == "form_not_recognized":
            self.emit("Hack: form tidak dikenali, tidak ada hack.")
            return ("blocked", f"Form Hack tidak dikenali: {value[:120]}")
        if kind == "failed":
            return ("failed", value)
        balance_after = self._verify_balance_after(balance_before, value)
        reported, verification = verify_task_reward(
            value, balance_before, balance_after)
        record = self._finish_task(
            "hack", uuid, reported, balance_before, balance_after,
            verification, f"hack: {(detail or '')[:120]}",
            None if verification == "VERIFIED"
            else "Hack: reward tidak terverifikasi dari saldo.")
        self.emit(f"Hack: selesai — {verification}, "
                  f"+{format_sats(reported)} sats.")
        return ("done", record)

    def run_faucet_once(self):
        """Satu putaran Faucet Biasa (View Ad -> tunggu timer -> klaim).
        -> ("done", record) | ("skipped", alasan) | ("failed", alasan)
           | ("blocked", alasan)."""
        now = time.time()
        if (self.last_faucet_attempt is not None
                and now - self.last_faucet_attempt < FAUCET_MIN_INTERVAL_S):
            return ("skipped", "Faucet: baru dicoba, tunggu jeda 60 detik.")
        self.emit("Faucet: baca info Watch videos...")
        kind, payload = self.client.fetch_faucet_info()
        if kind == "failed":
            return ("failed", f"Faucet: {payload}")
        if kind == "blocked":
            return ("blocked", f"Faucet: {payload}")
        info = payload
        self.last_faucet_attempt = time.time()
        ad_url = info.get("ad_url")
        if not ad_url:
            return ("blocked", "Faucet: link View Ad tidak ditemukan.")
        self.emit(f"Faucet: buka iklan, tunggu timer "
                  f"{info['timer_seconds']} detik...")
        if not self.client.visit_ad_url(ad_url):
            return ("failed", "Faucet: gagal buka iklan.")
        # Timer + buffer 2 detik (seperti APK v2.0.4).
        if not self._sleep_interruptible(info["timer_seconds"] + 2):
            return ("skipped", "Faucet: dihentikan saat menunggu timer.")
        balance_before = self.client.fetch_balance()
        self._set_balance(balance_before)
        uuid = f"faucet-{int(time.time() * 1000)}"
        kind, value, detail = self.client.submit_faucet_claim(info)
        if kind == "cooldown":
            return ("skipped", f"Faucet: {(value or '')[:120]}")
        if kind == "form_not_recognized":
            self.emit("Faucet: form klaim tidak dikenali.")
            return ("blocked", "Form klaim Faucet tidak dikenali.")
        if kind == "failed":
            return ("failed", value)
        balance_after = self._verify_balance_after(
            balance_before,
            value if value is not None else info.get("reward_sats"))
        # Reward yang dilaporkan respons; kalau tidak ada, pakai reward
        # yang tertera di halaman (0.2628 sats).
        reported, verification = verify_task_reward(
            value if value is not None else info.get("reward_sats"),
            balance_before, balance_after)
        record = self._finish_task(
            "faucet", uuid, reported, balance_before, balance_after,
            verification, f"faucet: {(detail or '')[:120]}",
            None if verification == "VERIFIED"
            else "Faucet: reward tidak terverifikasi dari saldo.")
        self.emit(f"Faucet: klaim selesai — {verification}, "
                  f"+{format_sats(reported)} sats.")
        return ("done", record)

    def run_checkin_once(self):
        """Satu percobaan Daily Check-in (sekali sehari).
        -> ("done", record) | ("skipped", alasan) | ("failed", alasan)
           | ("blocked", alasan)."""
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if self.last_checkin_date == today:
            return ("skipped", "Check-in: sudah dilakukan hari ini.")
        self.emit("Check-in: buka halaman /checkin...")
        kind, info = self.client.fetch_checkin_info()
        if kind == "already":
            self.last_checkin_date = today
            self.emit("Check-in: sudah dilakukan hari ini.")
            return ("skipped", "Check-in: sudah dilakukan hari ini.")
        if kind == "form_not_recognized":
            self.emit("Check-in: form tidak dikenali, tidak ada submit.")
            return ("blocked",
                    f"Form Check-in tidak dikenali: {str(info)[:120]}")
        if kind == "unknown":
            return ("failed", f"Check-in: {str(info)[:120]}")
        # available
        balance_before = self.client.fetch_balance()
        self._set_balance(balance_before)
        uuid = f"checkin-{int(time.time() * 1000)}"
        kind2, value, detail = self.client.submit_checkin(info)
        if kind2 == "already":
            self.last_checkin_date = today
            return ("skipped", "Check-in: sudah dilakukan hari ini.")
        if kind2 == "captcha":
            self.emit(f"Check-in: minta captcha ({value}) — tidak ditebak.")
            return ("blocked", f"Check-in minta captcha ({value}).")
        if kind2 == "form_not_recognized":
            self.emit("Check-in: form tidak dikenali.")
            return ("blocked", f"Form Check-in tidak dikenali: {value[:120]}")
        if kind2 == "failed":
            return ("failed", value)
        balance_after = self._verify_balance_after(balance_before, value)
        reported, verification = verify_task_reward(
            value, balance_before, balance_after)
        record = self._finish_task(
            "checkin", uuid, reported, balance_before, balance_after,
            verification, f"checkin: {(detail or '')[:120]}",
            None if verification == "VERIFIED"
            else "Check-in: reward tidak terverifikasi dari saldo.")
        self.last_checkin_date = today
        self.emit(f"Check-in: selesai — {verification}, "
                  f"+{format_sats(reported)} sats.")
        return ("done", record)

    def run_mining_collect_once(self):
        """Satu percobaan Collect Bitcoin Mining.
        -> ("done", record) | ("skipped", alasan) | ("failed", alasan)
           | ("blocked", alasan)."""
        now = time.time()
        interval_s = Config.mining_collect_interval_h * 3600
        if (self.last_mining_collect_at is not None
                and now - self.last_mining_collect_at < interval_s):
            return ("skipped", "Mining: interval collect belum tercapai.")
        self.emit("Mining: baca halaman /mining...")
        info = self.client.fetch_mining_info()
        if info is None:
            return ("failed", "Mining: halaman tidak bisa dibaca.")
        if info.get("stored_sats") is not None and info["stored_sats"] <= 0:
            return ("skipped", "Mining: belum ada sats di storage.")
        if not info.get("collect"):
            self.emit("Mining: tombol Collect tidak dikenali "
                      "(bukan form/link) — tidak ada POST.")
            return ("blocked",
                    "Mining: mekanisme Collect tidak dikenali di halaman "
                    "(bukan form/link — kemungkinan tombol JS/AJAX).")
        self.last_mining_collect_at = time.time()
        balance_before = self.client.fetch_balance()
        self._set_balance(balance_before)
        uuid = f"mining-{int(time.time() * 1000)}"
        kind, value, detail = self.client.submit_mining_collect(info)
        if kind == "empty":
            return ("skipped",
                    f"Mining: {(detail or '')[:120]}")
        if kind == "form_not_recognized":
            self.emit("Mining: mekanisme Collect tidak dikenali.")
            return ("blocked", f"Mekanisme Collect tidak dikenali: {value[:120]}")
        if kind == "failed":
            return ("failed", value)
        balance_after = self._verify_balance_after(balance_before, value)
        reported, verification = verify_task_reward(
            value, balance_before, balance_after)
        record = self._finish_task(
            "mining", uuid, reported, balance_before, balance_after,
            verification, f"mining collect: {(detail or '')[:120]}",
            None if verification == "VERIFIED"
            else "Mining: collect tidak terverifikasi dari saldo.")
        self.emit(f"Mining: collect selesai — {verification}, "
                  f"+{format_sats(reported)} sats.")
        return ("done", record)

    def run_extra_tasks_once(self):
        """Jalankan kelima task lain sekali (Wheel -> Hack -> Faucet ->
        Check-in -> Mining), masing-masing dilindungi try/except supaya
        satu task yang crash tidak mematikan loop klaim. TIDAK pernah
        menyentuh consecutive_fails (kegagalan task bukan kegagalan klaim
        Unlimited) dan TIDAK pernah menyentuh /withdrawal. Dimatikan
        kalau EXTRA_TASKS=0 (default nyala)."""
        if not Config.extra_tasks:
            return []
        results = []
        for task, fn in (("wheel", self.run_wheel_once),
                         ("hack", self.run_hack_once),
                         ("faucet", self.run_faucet_once),
                         ("checkin", self.run_checkin_once),
                         ("mining", self.run_mining_collect_once)):
            try:
                outcome, payload = fn()
            except Exception as e:
                self.emit(f"{task.capitalize()} crash: {e}")
                outcome, payload = "failed", f"{task.capitalize()} crash: {e}"
            detail = (payload.get("raw_status", "") if outcome == "done"
                      else str(payload))
            self._set_last_extra(task, outcome, detail)
            results.append((task, outcome, payload))
        return results

    # -- loop utama -------------------------------------------------------

    def _sleep_interruptible(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if self.stop_event.is_set():
                return False
            time.sleep(min(1.0, end - time.time()))
        return not self.stop_event.is_set()

    def _enter_backoff(self, reason, delay_min=None):
        # v4.3.8 (R2): delay_min eksplisit (mis. dari Retry-After 429
        # solver) mengalahkan jadwal siklus; None = jadwal biasa.
        explicit = delay_min is not None
        if delay_min is None:
            delay_min = backoff_delay_min(self.backoff_cycle)
        self.backoff_cycle += 1
        self.consecutive_fails = 0
        self.backoff_until = time.time() + delay_min * 60
        self._set_phase("backoff")
        if explicit:
            # Jeda eksplisit (mis. solver 429): BUKAN 5x gagal beruntun —
            # jangan tulis itu di log.
            self.emit(f"Backoff langsung ({reason}) — jeda {delay_min} menit, "
                      "lalu coba lagi otomatis. Bukan berhenti total.")
        else:
            self.emit(f"Gagal {MAX_CONSECUTIVE_FAILS}x beruntun ({reason}) — jeda "
                      f"{delay_min} menit, lalu coba lagi otomatis. "
                      "Bukan berhenti total.")
        self._sleep_interruptible(delay_min * 60)
        self.backoff_until = None

    def run_loop(self):
        """Loop utama. Berjalan sampai proses mati — TIDAK PERNAH berhenti
        total karena gagal (backoff, lalu coba lagi)."""
        if not Config.configured():
            self._set_phase("idle")
            self.emit("Engine idle: isi SATOSHION_EMAIL dan SOLVER_API_KEY "
                      "di Environment Variables (dashboard hosting), lalu "
                      "restart service.")
            while not self.stop_event.is_set():
                time.sleep(60)
            return

        http = requests.Session()
        if Config.solver == "waryono":
            solver = WaryonoSolver(
                Config.solver_key, http,
                poll_interval=Config.poll_interval,
                timeout=Config.solve_timeout,
                fetch_adslab_page=None,  # diisi setelah client dibuat
            )
        else:
            solver = SkipchaSolver(
                Config.solver_key, http,
                poll_interval=Config.poll_interval,
                timeout=Config.solve_timeout,
            )
        self.client = SatoshionClient(solver, self.emit)
        if Config.solver == "waryono":
            solver.fetch_adslab_page = self.client.fetch_adslab_page

        self.running = True
        self._set_phase("running")
        self.emit(f"Auto Claim dimulai. Solver: {Config.solver} "
                  f"(email: {mask_email(Config.email)}).")

        # v4.3.8 (R5): cek saldo solver SEKALI saat start. Saldo 0 =
        # tiap submit akan ditolak — jangan login sama sekali, idle
        # sampai user top-up. None = cek saldo gagal (endpoint
        # bermasalah) — lanjut seperti biasa, tidak memblokir start.
        solver_balance = solver.balance(self.emit)
        if solver_balance == 0:
            self.emit("Saldo solver 0 — login tidak dicoba sampai saldo "
                      "diisi. Engine idle.")
            self._set_phase("idle")
            self.running = False
            return
        if solver_balance is not None:
            self.emit(f"Saldo solver: {solver_balance} token.")

        # v4.3.8 (R3): jeda 30 detik sebelum login pertama pasca-start.
        self.emit("Jeda 30 detik sebelum login pertama...")
        self._sleep_interruptible(STARTUP_DELAY_S)

        logged_in = False

        while not self.stop_event.is_set():
            if not logged_in:
                login_result = self.login_once()
                if login_result == "rate_limited":
                    # v4.3.8 (R1/R2): 429 solver = backoff LANGSUNG, tanpa
                    # menghabiskan 5 percobaan. Jeda: Retry-After bila
                    # ada, kalau tidak minimal 20 menit (jadwal siklus
                    # atau 20, mana yang lebih besar).
                    retry_after_s = getattr(
                        self.client, "last_solver_retry_after_s", None)
                    if retry_after_s is not None:
                        delay_min = max(1, math.ceil(retry_after_s / 60))
                    else:
                        delay_min = max(
                            backoff_delay_min(self.backoff_cycle), 20)
                    self._enter_backoff("solver 429", delay_min=delay_min)
                    continue
                if not login_result:
                    self.consecutive_fails += 1
                    if self.consecutive_fails >= MAX_CONSECUTIVE_FAILS:
                        self._enter_backoff("login gagal")
                        continue
                    self.emit("Login gagal, mencoba ulang dalam 10 detik...")
                    self._sleep_interruptible(LOGIN_FAIL_DELAY_S)
                    continue
                self.consecutive_fails = 0
                logged_in = True
                bal = self.client.fetch_balance()
                self._set_balance(bal)
                if bal is not None:
                    self.emit(f"Saldo saat ini: {format_sats(bal)} SATS")

            t0 = time.time()
            outcome, payload = self.run_one_claim()
            claim_s = time.time() - t0

            if outcome == "paid":
                record = payload
                self.consecutive_fails = 0
                self.backoff_cycle = 0
                if record["verification"] == "VERIFIED":
                    self.emit(f"SUKSES! PAID +{format_sats(record['reported_reward'])} "
                              f"sats (terverifikasi) "
                              f"(Total terverifikasi: {self.total_verified_claims}x)")
                elif record["verification"] == "ZERO_REWARD":
                    self.emit("PAID +0.0000 sats — reward 0, tidak dihitung "
                              "sebagai pemasukan.")
                else:
                    self.emit(f"PAID +{format_sats(record['reported_reward'])} sats "
                              "— belum terverifikasi (saldo tidak bertambah "
                              "sesuai laporan).")
                # v2/v3: setelah klaim Unlimited sukses (sesi terbukti hidup),
                # jalankan task lain sekali (Wheel -> Hack -> Faucet ->
                # Check-in -> Mining). Gagalnya task TIDAK menambah
                # consecutive_fails.
                self.run_extra_tasks_once()
                delay = random.randint(SUCCESS_DELAY_MIN_S, SUCCESS_DELAY_MAX_S)
                self.emit(f"Jeda {delay} detik sebelum klaim berikutnya...")
                self.emit(f"Durasi klaim: {claim_s:.1f} dtk total.")
                self._sleep_interruptible(delay)

            elif outcome == "wait":
                self._set_phase("waiting")
                self.emit("Site minta cooldown. Nunggu 60 detik...")
                self.emit(f"Durasi klaim: {claim_s:.1f} dtk total.")
                self._sleep_interruptible(WAIT_DELAY_S)
                self._set_phase("running")

            elif outcome == "session_dead":
                self.consecutive_fails += 1
                self.emit("Session expired. Relogin...")
                logged_in = False
                if self.consecutive_fails >= MAX_CONSECUTIVE_FAILS:
                    self._enter_backoff("sesi mati")
                else:
                    self._sleep_interruptible(SESSION_DEAD_DELAY_S)

            else:  # fail
                self.consecutive_fails += 1
                self.emit("Claim gagal, mencoba lagi dalam 10 detik...")
                self.emit(f"Durasi klaim: {claim_s:.1f} dtk total.")
                if self.consecutive_fails >= MAX_CONSECUTIVE_FAILS:
                    self._enter_backoff("klaim gagal")
                else:
                    self._sleep_interruptible(FAIL_DELAY_S)

        self._set_phase("idle")
        self.running = False
        self.emit("Loop dihentikan.")

    def start(self):
        if self.thread is not None and self.thread.is_alive():
            return
        self.thread = threading.Thread(target=self.run_loop, daemon=True,
                                       name="claim-loop")
        self.thread.start()

    EXTRA_TASK_ORDER = ("wheel", "hack", "faucet", "checkin", "mining")

    def _health_issues(self):
        """(health, issues) dari hasil terakhir extra tasks.
        health "ok" kalau tidak ada task blocked/failed; "degraded"
        kalau ada minimal satu. issues: [{task, outcome, detail, time}]
        dalam urutan task kanonis. Dipanggil di dalam lock snapshot."""
        issues = []
        for tid in self.EXTRA_TASK_ORDER:
            info = self.last_extra.get(tid)
            if info and info.get("outcome") in ("blocked", "failed"):
                issues.append({
                    "task": tid,
                    "outcome": info["outcome"],
                    "detail": info.get("detail", ""),
                    "time": info.get("time", ""),
                })
        return ("degraded" if issues else "ok", issues)

    def snapshot(self):
        with self.lock:
            health, issues = self._health_issues()
            return {
                "status": self.phase,
                "running": self.running,
                "solver": self.solver_name,
                "email": self.email_masked,
                "configured": self.configured,
                "uptime_seconds": int(time.time() - self.started_at),
                "balance_sats": self.balance,
                "total_verified_claims": self.total_verified_claims,
                "total_verified_sats": round(self.total_verified_sats, 4),
                "verified_last_24h_sats": round(self.verified_last_24h(), 4),
                "total_failed": self.total_failed,
                "consecutive_fails": self.consecutive_fails,
                "backoff_cycle": self.backoff_cycle,
                "backoff_until": self.backoff_until,
                "last_claim": self.last_claim,
                "recent_log": list(self.log_lines)[-15:],
                # Kesehatan extra tasks (v3.1): "ok" kalau tidak ada
                # blocked/failed, "degraded" kalau ada. Dipakai widget
                # APK + banner /status supaya error langsung ketahuan.
                "health": health,
                "issues": issues,
                # Task lain (v2) — dipakai widget APK: toggle + hasil terakhir.
                "extra_tasks_enabled": Config.extra_tasks,
                "extra_tasks": dict(self.last_extra),
            }


# --------------------------------------------------------------------------
# Engine Aviso (v4.0) — thread latar KEDUA, independen dari thread
# Satoshion. Alur loop (seperti bot.php): login -> Surf -> YouTube ->
# jeda (60-78 dtk kalau tidak ada task, 3-6 dtk kalau ada). Default
# STOPPED (AVISO_ENABLED=0); start/stop lewat request_start/stop.
# Login 2FA -> phase "blocked" (tidak ada input kode di server) dan
# loop berhenti — bukan spam login (tiap login 2FA mengirim kode baru).
# --------------------------------------------------------------------------


class AvisoEngine:
    AVISO_TASK_ORDER = ("surf", "youtube")

    def __init__(self):
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.started_at = time.time()
        self.phase = "stopped"  # stopped|idle|login|running|waiting|backoff|blocked|waiting_for_pin
        self.enabled = Config.aviso_enabled
        self.running = False
        self.configured = Config.aviso_configured()
        self.username_masked = (mask_username(Config.aviso_username)
                                if Config.aviso_username else "-")
        self.balance = None
        self.total_verified_claims = 0
        self.total_verified_rub = 0.0
        self.total_failed = 0
        self.consecutive_fails = 0
        self.backoff_cycle = 0
        self.backoff_until = None
        self.last_claim = None
        self.history = []  # in-memory saja (tidak dicampur history Satoshion)
        self.log_lines = deque(maxlen=MAX_LOG_LINES)
        self.last_tasks = {}  # surf/youtube -> {"outcome","detail","time"}
        self.client = None
        self.thread = None
        self.blocked_reason = None
        self.blocked_at = None
        # State PIN (v4.1): engine menunggu kode PIN dari user.
        self.pin_event = threading.Event()
        self.pin_error = None
        self.pin_requested_at = None
        self._pin_home = None

    # -- log & state ------------------------------------------------------

    def emit(self, text):
        stamp = datetime.now(timezone.utc).astimezone().strftime("%H:%M:%S")
        line = f"{stamp} {text}"
        with self.lock:
            self.log_lines.append(line)
        log.info(text)

    def _set_phase(self, phase):
        with self.lock:
            self.phase = phase

    def _set_balance(self, value):
        with self.lock:
            if value is not None:
                self.balance = value

    def _verify_balance_after(self, balance_before, reported):
        """Saldo sesudah klaim + baca-ulang kalau bacaan pertama basi
        (lihat reread_balance_after). GET / baru tiap bacaan.
        Saldo Aviso RUB 2 desimal -> decimals=2 (kuantisasi kopeck,
        v4.3.5). -> balance_after (atau None)."""
        balance_after, rereads = reread_balance_after(
            self.client.fetch_balance, balance_before, reported,
            self._sleep_interruptible, decimals=2)
        self._set_balance(balance_after)
        if rereads:
            self.emit(f"Saldo sesudah klaim dibaca ulang {rereads}x "
                      "(bacaan pertama belum menunjukkan delta).")
        return balance_after

    def _set_last_task(self, task, outcome, detail):
        with self.lock:
            self.last_tasks[task] = {
                "outcome": outcome,
                "detail": detail,
                "time": datetime.now(timezone.utc).astimezone().strftime(
                    "%Y-%m-%d %H:%M:%S"),
            }

    def _refresh_config(self):
        """Baca ulang Config (env dibaca saat import; request_start
        memanggil ini supaya test/patch Config ikut berlaku)."""
        self.configured = Config.aviso_configured()
        self.username_masked = (mask_username(Config.aviso_username)
                                if Config.aviso_username else "-")

    # -- start / stop ("mode aman") ---------------------------------------

    def request_start(self):
        """Start manual (POST /aviso/control atau tombol /status).
        -> (ok, pesan)."""
        with self.lock:
            self._refresh_config()
            if not self.configured:
                return (False, "Isi AVISO_USERNAME dan AVISO_PASSWORD di "
                               "Environment Variables Railway dulu, lalu "
                               "tekan Start lagi.")
            if self.thread is not None and self.thread.is_alive():
                return (True, "Engine Aviso sudah jalan.")
            self.enabled = True
            self.blocked_reason = None
            self.blocked_at = None
            self.pin_event.clear()
            self.pin_error = None
            self.pin_requested_at = None
            self._pin_home = None
            self.stop_event.clear()
            self.thread = threading.Thread(target=self.run_loop,
                                           daemon=True, name="aviso-loop")
            self.thread.start()
            return (True, "Engine Aviso dimulai.")

    def request_stop(self):
        """Stop manual. Task yang sedang jalan diselesaikan dulu sampai
        titik cek berikutnya; thread keluar sendiri. -> (True, pesan)."""
        with self.lock:
            self.enabled = False
            self.stop_event.set()
            return (True, "Engine Aviso dihentikan.")

    def request_pin(self, code):
        """Kirim kode PIN/2FA dari email (POST /aviso/control atau
        formulir di /status). Dipanggil dari thread Flask, bukan
        thread engine — thread engine sedang menunggu di pin_event.
        -> (ok, pesan). Kode TIDAK PERNAH ditulis ke log/JSON."""
        code = (code or "").strip()
        if not code:
            return (False, "Kode PIN kosong.")
        with self.lock:
            if self.phase != "waiting_for_pin":
                return (False, "Engine Aviso tidak sedang menunggu "
                               "kode PIN.")
            if self.client is None:
                return (False, "Engine Aviso belum siap.")
        # Kirim ke situs (di luar lock — request HTTP lambat).
        # Sesi yang sama dipakai (cookie dari percobaan login).
        kind, payload = self.client.submit_2fa(code)
        with self.lock:
            if self.phase != "waiting_for_pin":
                return (False, "Engine Aviso sudah berhenti.")
            if kind == "ok":
                self.pin_error = None
                self._pin_home = payload
                self.pin_event.set()
                self.emit("Kode PIN diterima — login Aviso dilanjutkan.")
                return (True, "Kode PIN diterima, login Aviso "
                              "dilanjutkan.")
            self.pin_error = payload
            self.emit("Kode PIN ditolak Aviso: " + payload)
            return (False, f"Kode PIN ditolak: {payload}. Kirim ulang "
                           "dengan kode terbaru dari email (berlaku "
                           "1 jam).")

    def start(self):
        """Jalur boot (AVISO_ENABLED=1). Tidak jalan kalau kredensial
        kosong — phase idle + pesan, bukan crash."""
        if not self.enabled:
            return
        ok, msg = self.request_start()
        if not ok:
            self.emit(f"Aviso: {msg}")
            self._set_phase("idle")

    # -- loop -------------------------------------------------------------

    def _sleep_interruptible(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if self.stop_event.is_set():
                return False
            time.sleep(min(1.0, end - time.time()))
        return not self.stop_event.is_set()

    def _enter_backoff(self, reason):
        delay_min = backoff_delay_min(self.backoff_cycle)
        self.backoff_cycle += 1
        self.consecutive_fails = 0
        self.backoff_until = time.time() + delay_min * 60
        self._set_phase("backoff")
        self.emit(f"Aviso: gagal {MAX_CONSECUTIVE_FAILS}x beruntun "
                  f"({reason}) — jeda {delay_min} menit, lalu coba lagi "
                  "otomatis. Bukan berhenti total.")
        self._sleep_interruptible(delay_min * 60)
        self.backoff_until = None

    def _make_record(self, task, reported, balance_before, balance_after,
                     verification, raw_status, error):
        return {
            "uuid": f"aviso-{task}-{int(time.time() * 1000)}",
            "timestamp": time.time(),
            "time": datetime.now(timezone.utc).astimezone().strftime(
                "%Y-%m-%d %H:%M:%S"),
            "task": f"aviso-{task}",
            "reported_reward": reported,
            "balance_before": balance_before,
            "balance_after": balance_after,
            "verification": verification,
            "raw_status": raw_status,
            "error": error,
        }

    def _record_task(self, task, reported, balance_before, balance_after,
                     verification, raw_status, error):
        record = self._make_record(task, reported, balance_before,
                                   balance_after, verification, raw_status,
                                   error)
        with self.lock:
            self.history.append(record)
            self.history = self.history[-MAX_HISTORY:]
            self.last_claim = record
            if verification == "VERIFIED":
                self.total_verified_claims += 1
                self.total_verified_rub += reported
            elif verification == "FAILED":
                self.total_failed += 1
        return record

    def verified_last_24h(self):
        cutoff = time.time() - 24 * 3600
        with self.lock:
            return sum(
                h.get("reported_reward", 0.0)
                for h in self.history
                if h.get("verification") == "VERIFIED"
                and h.get("timestamp", 0) >= cutoff
            )

    def login_once(self):
        """-> ("ok", html_home) | ("2fa", None) | ("err", alasan)."""
        self._set_phase("login")
        self.emit("Login ke Aviso...")
        self.client.visit_referral()
        kind, payload = self.client.ensure_login(Config.aviso_username,
                                                 Config.aviso_password)
        if kind == "ok":
            self.emit("Login Aviso berhasil!")
            return ("ok", payload)
        if kind == "2fa":
            return ("2fa", None)
        self.emit(f"Login Aviso gagal: {payload}")
        return ("err", payload)

    def run_surf_once(self, tab):
        """Satu putaran Surfing. -> ("ok", n) | ("empty", 0)
        | ("relog", 0) | ("failed", alasan)."""
        kind, tasks = self.client.fetch_surf_tasks()
        if kind == "relog":
            return ("relog", 0)
        if kind == "failed":
            return ("failed", f"Surf: {tasks}")
        if not tasks:
            return ("empty", 0)
        self.emit(f"Surf: {len(tasks)} task.")
        n = 0
        for task in tasks:
            if self.stop_event.is_set():
                break
            balance_before = self.client.fetch_balance()
            self._set_balance(balance_before)
            outcome, msg = self.client.claim_surf(
                task, tab, self._sleep_interruptible)
            if outcome == "stop":
                break
            if outcome == "limit":
                self.emit(f"Surf: limit — {msg}")
                break
            if outcome == "ok":
                reported = AvisoClient.parse_reward(msg)
                balance_after = self._verify_balance_after(
                    balance_before, reported)
                rep, ver = verify_task_reward(reported, balance_before,
                                              balance_after, decimals=2)
                self._record_task("surf", rep, balance_before,
                                  balance_after, ver, f"surf: {msg[:120]}",
                                  None if ver == "VERIFIED"
                                  else "Surf: reward tidak terverifikasi "
                                        "dari saldo.")
                n += 1
                self.emit(f"Surf: selesai — {ver}, +{rep} RUB.")
                if not self._sleep_interruptible(random.randint(2, 4)):
                    break
            else:  # err
                self.emit(f"Surf #{task['id']} gagal: {msg}")
                if not self._sleep_interruptible(random.randint(2, 3)):
                    break
        return ("ok", n) if n > 0 else ("empty", 0)

    def run_youtube_once(self, tab):
        """Satu putaran YouTube. -> ("ok", n) | ("empty", 0)
        | ("relog", 0) | ("failed", alasan)."""
        kind, sid, tasks = self.client.fetch_yt_tasks()
        if kind == "relog":
            return ("relog", 0)
        if kind == "failed":
            return ("failed", f"YouTube: {sid}")
        if not sid or not tasks:
            return ("empty", 0)
        self.emit(f"YouTube: {len(tasks)} task.")
        n = 0
        for task in tasks:
            if self.stop_event.is_set():
                break
            balance_before = self.client.fetch_balance()
            self._set_balance(balance_before)
            outcome, msg = self.client.claim_yt(
                task, sid, tab, self._sleep_interruptible)
            if outcome == "stop":
                break
            if outcome == "limit":
                self.emit(f"YouTube: limit — {msg}")
                break
            if outcome == "skip":
                self.emit(f"YouTube #{task['id']} dilewati: {msg}")
                continue
            if outcome == "ok":
                reported = AvisoClient.parse_reward(msg)
                balance_after = self._verify_balance_after(
                    balance_before, reported)
                rep, ver = verify_task_reward(reported, balance_before,
                                              balance_after, decimals=2)
                self._record_task("youtube", rep, balance_before,
                                  balance_after, ver,
                                  f"youtube: {msg[:120]}",
                                  None if ver == "VERIFIED"
                                  else "YouTube: reward tidak terverifikasi "
                                        "dari saldo.")
                n += 1
                self.emit(f"YouTube: selesai — {ver}, +{rep} RUB.")
                if not self._sleep_interruptible(random.randint(2, 4)):
                    break
            else:  # err
                self.emit(f"YouTube #{task['id']} gagal: {msg}")
                # Refresh sid seperti script (sid bisa berubah).
                kind2, sid2, _ = self.client.fetch_yt_tasks()
                if kind2 == "ok" and sid2:
                    sid = sid2
                if not self._sleep_interruptible(random.randint(2, 4)):
                    break
        return ("ok", n) if n > 0 else ("empty", 0)

    def run_loop(self):
        """Loop utama Aviso. Berjalan sampai stop / proses mati.
        Login yang kena PIN -> menunggu kode dari user
        (waiting_for_pin), bukan berhenti total."""
        self._refresh_config()
        if not self.configured:
            self._set_phase("idle")
            self.emit("Aviso idle: isi AVISO_USERNAME dan AVISO_PASSWORD "
                      "di Environment Variables Railway, lalu tekan Start.")
            return
        http = requests.Session()
        solver = None
        if Config.waryono_key:
            solver = WaryonoSolver(
                Config.waryono_key, http,
                poll_interval=Config.poll_interval,
                timeout=Config.solve_timeout)
        else:
            self.emit("Aviso: WARYONO_API_KEY kosong — task yang kena "
                      "captcha akan di-skip.")
        self.client = AvisoClient(solver, self.emit)
        self.running = True
        self._set_phase("running")
        self.emit(f"Engine Aviso dimulai (username: "
                  f"{self.username_masked}).")
        logged_in = False
        try:
            while not self.stop_event.is_set():
                if not logged_in:
                    kind, payload = self.login_once()
                    if kind == "2fa":
                        # Login baru dari perangkat/IP baru memicu PIN
                        # email (walau 2FA mati — ini cek terpisah).
                        # JANGAN spam login (tiap percobaan kirim PIN
                        # baru ke email): tunggu PIN dari user, tanpa
                        # retry otomatis.
                        self._set_phase("waiting_for_pin")
                        self.pin_requested_at = (
                            datetime.now(timezone.utc).astimezone()
                            .strftime("%Y-%m-%d %H:%M:%S"))
                        self.pin_error = None
                        self.pin_event.clear()
                        self.emit("Login Aviso butuh kode PIN dari email "
                                  "— kirim lewat formulir di /status atau "
                                  "POST /aviso/control (action pin). "
                                  "PIN berlaku 1 jam.")
                        while (not self.pin_event.is_set()
                               and not self.stop_event.is_set()):
                            self.pin_event.wait(0.5)
                        if self.stop_event.is_set():
                            break
                        home = self._pin_home
                        self._pin_home = None
                        self.pin_event.clear()
                        self._set_phase("running")
                        self.consecutive_fails = 0
                        logged_in = True
                        bal = self.client.fetch_balance(home)
                        self._set_balance(bal)
                        if bal is not None:
                            self.emit(f"Saldo Aviso saat ini: {bal} RUB")
                        continue
                    if kind != "ok":
                        self.consecutive_fails += 1
                        if self.consecutive_fails >= MAX_CONSECUTIVE_FAILS:
                            self._enter_backoff("login Aviso gagal")
                            continue
                        self.emit("Login Aviso gagal, mencoba ulang dalam "
                                  "10 detik...")
                        if not self._sleep_interruptible(LOGIN_FAIL_DELAY_S):
                            break
                        continue
                    self.consecutive_fails = 0
                    logged_in = True
                    bal = self.client.fetch_balance(payload)
                    self._set_balance(bal)
                    if bal is not None:
                        self.emit(f"Saldo Aviso saat ini: {bal} RUB")

                tab = tab_id()
                r1 = self.run_surf_once(tab)
                if self.stop_event.is_set():
                    break
                if r1[0] == "relog":
                    logged_in = False
                    continue
                r2 = self.run_youtube_once(tab)
                if self.stop_event.is_set():
                    break
                if r2[0] == "relog":
                    logged_in = False
                    continue
                # Hasil terakhir per task untuk dashboard / JSON.
                self._set_last_task(
                    "surf", r1[0],
                    "Surf: tidak ada task." if r1[0] == "empty"
                    else f"Surf: {r1[1]} task selesai." if r1[0] == "ok"
                    else f"Surf: {r1[1]}")
                self._set_last_task(
                    "youtube", r2[0],
                    "YouTube: tidak ada task." if r2[0] == "empty"
                    else f"YouTube: {r2[1]} task selesai."
                    if r2[0] == "ok" else f"YouTube: {r2[1]}")
                if r1[0] == "empty" and r2[0] == "empty":
                    if not self._sleep_interruptible(
                            60 + random.randint(13, 18)):
                        break
                else:
                    if not self._sleep_interruptible(random.randint(3, 6)):
                        break
        finally:
            self.running = False
            if self.phase != "blocked":
                self._set_phase("stopped")
            self.emit("Engine Aviso dihentikan.")

    def _health_issues(self):
        """(health, issues) Aviso: 2FA blocked + task blocked/failed
        + menunggu PIN (butuh aksi user)."""
        issues = []
        if self.blocked_reason:
            issues.append({
                "task": "aviso-login",
                "outcome": "blocked",
                "detail": self.blocked_reason,
                "time": self.blocked_at or "",
            })
        if self.phase == "waiting_for_pin":
            issues.append({
                "task": "aviso-login",
                "outcome": "waiting_for_pin",
                "detail": "Login Aviso butuh kode PIN dari email — "
                          "kirim lewat /status atau POST /aviso/control "
                          "(action pin).",
                "time": self.pin_requested_at or "",
            })
        for tid in self.AVISO_TASK_ORDER:
            info = self.last_tasks.get(tid)
            if info and info.get("outcome") in ("blocked", "failed"):
                issues.append({
                    "task": f"aviso-{tid}",
                    "outcome": info["outcome"],
                    "detail": info.get("detail", ""),
                    "time": info.get("time", ""),
                })
        return ("degraded" if issues else "ok", issues)

    def snapshot(self):
        with self.lock:
            health, issues = self._health_issues()
            return {
                "enabled": self.enabled,
                "running": self.running,
                "status": self.phase,
                "configured": self.configured,
                "username": self.username_masked,
                "balance_rub": self.balance,
                "total_verified_claims": self.total_verified_claims,
                "total_verified_rub": round(self.total_verified_rub, 4),
                "verified_last_24h_rub": round(self.verified_last_24h(), 4),
                "total_failed": self.total_failed,
                "consecutive_fails": self.consecutive_fails,
                "backoff_cycle": self.backoff_cycle,
                "backoff_until": self.backoff_until,
                "last_claim": self.last_claim,
                "recent_log": list(self.log_lines)[-15:],
                "health": health,
                "issues": issues,
                "tasks": dict(self.last_tasks),
                "blocked_reason": self.blocked_reason,
                "pin_error": self.pin_error,
            }


# --------------------------------------------------------------------------
# Engine Kronaz (v4.2) — thread latar KETIGA, independen dari thread
# Satoshion dan Aviso. Satu siklus: login -> bonus harian (1x/hari) ->
# Crane (prepare -> solve Turnstile -> verify -> claim -> finish ->
# verifikasi) -> Surfing -> YouTube -> Mining-Collect (+ Mining-Claim
# kalau ada reward ronde tertahan) -> jeda singkat -> ulang. Tiap jenis
# punya jadwal/throttle sendiri (Crane: next_crane_at dari cooldown +
# 13-18 detik; Mining: cek tiap 30 menit); gagal satu jenis TIDAK
# menghentikan jenis lain dan TIDAK menambah consecutive_fails utama
# (hanya login + Crane yang dihitung — backoff 5 gagal beruntun tetap
# berlaku untuk keduanya). Default STOPPED (KRONAZ_ENABLED=0);
# start/stop lewat request_start/stop. Login yang kena PIN -> phase
# "waiting_for_pin" (bukan blocked): engine berhenti mencoba login
# sampai user kirim kode lewat /kronaz/control; tiap kode yang dikirim
# memicu SATU percobaan login ulang (script TIDAK PUNYA endpoint kirim
# PIN, jadi kode tidak bisa di-submit ke situs — kalau tantangan masih
# muncul, engine kembali menunggu). Tantangan pictures/math/combined ->
# blocked dengan alasan spesifik (loop berhenti, TIDAK ditebak).
# WARYONO_API_KEY kosong + prepare butuh captcha -> task Crane
# "waiting" dengan waiting_reason jelas, dicek ulang tiap 10 menit.
# Letters/Jobs TIDAK dijalankan (unsupported — lihat snapshot).
# --------------------------------------------------------------------------

class KronazEngine:
    KRONAZ_TASK_ORDER = ("crane", "bonus", "surfing", "youtube", "mining")
    # Alasan unsupported — tampil di JSON + /status, BUKAN issues
    # (keterbatasan yang diketahui, bukan error yang harus diperbaiki).
    KRONAZ_UNSUPPORTED = {
        "letters": ("Tidak didukung — harus baca isi surat lalu jawab "
                    "soal pilihan ganda dengan benar; otomasi butuh "
                    "pemahaman bacaan (non-deterministik) dan tidak ada "
                    "endpoint klaim."),
        "jobs": ("Tidak didukung — tiap tugas = kerja manual berbeda "
                 "di situs advertiser + laporan + screenshot bukti + "
                 "review manusia oleh advertiser; tidak ada jalan HTTP "
                 "deterministik."),
        "tap": ("Tap = game Crane — tidak ada endpoint /tap di frontend "
                "(nol referensi 'tap'); kartu Tap memakai gambar Crane."),
    }

    def __init__(self):
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.started_at = time.time()
        self.phase = "stopped"  # stopped|idle|login|running|waiting|backoff|blocked|waiting_for_pin
        self.enabled = Config.kronaz_enabled
        self.running = False
        self.configured = Config.kronaz_configured()
        self.username_masked = (mask_email(Config.kronaz_email)
                                if Config.kronaz_email else "-")
        self.balance = None
        self.total_verified_claims = 0
        self.total_verified_rub = 0.0
        self.total_failed = 0
        self.consecutive_fails = 0
        self.backoff_cycle = 0
        self.backoff_until = None
        self.last_claim = None
        self.history = []  # in-memory saja (tidak dicampur history lain)
        self.log_lines = deque(maxlen=MAX_LOG_LINES)
        self.last_tasks = {}  # crane/bonus -> {"outcome","detail","time"}
        self.client = None
        self.thread = None
        self.blocked_reason = None
        self.blocked_at = None
        self.blocked_task = None  # "kronaz-login" | "kronaz-crane" | ...
        # Crane menunggu key solver (prepare butuh Turnstile tapi
        # WARYONO_API_KEY kosong): alasan jelas, bukan blocked.
        self.waiting_reason = None
        # Jadwal per jenis (epoch detik): Crane jalan kalau
        # now >= next_crane_at (cooldown + 13-18 dtk setelah ronde).
        self.next_crane_at = 0.0
        # Mining: cek state paling cepat tiap 30 menit (throttle).
        self.last_mining_check_at = None
        # Ringkasan mining terakhir (untuk JSON + /status): blok
        # terkumpul, share %, estimasi RUB ronde, settlement berikut.
        self.mining_info = {}
        # Klaim terverifikasi per jenis (crane/surfing/youtube/mining).
        self.task_counts = {}
        # State PIN (seperti Aviso v4.1): engine menunggu kode PIN.
        self.pin_event = threading.Event()
        self.pin_error = None
        self.pin_requested_at = None
        self.last_bonus_day = None

    # -- log & state ------------------------------------------------------

    def emit(self, text):
        stamp = datetime.now(timezone.utc).astimezone().strftime("%H:%M:%S")
        line = f"{stamp} {text}"
        with self.lock:
            self.log_lines.append(line)
        log.info(text)

    def _set_phase(self, phase):
        with self.lock:
            self.phase = phase

    def _set_balance(self, value):
        with self.lock:
            if value is not None:
                self.balance = value

    def _set_last_task(self, task, outcome, detail, extra=None):
        with self.lock:
            info = {
                "outcome": outcome,
                "detail": detail,
                "time": datetime.now(timezone.utc).astimezone().strftime(
                    "%Y-%m-%d %H:%M:%S"),
            }
            if extra:
                info.update(extra)
            self.last_tasks[task] = info

    def _task_stats(self, task):
        """Ringkasan per jenis untuk JSON: klaim terverifikasi + total
        RUB (mining-collect tidak masuk sini — blok bukan RUB)."""
        if task == "mining_claim":
            # Klaim dicatat via _record_task("mining-claim", ...) yang
            # memetakan tid -> "mining" (hanya klaim yang masuk counter
            # RUB mining; collect tidak pernah memanggil _record_task).
            counts = self.task_counts.get("mining", {})
            return {
                "verified_claims": counts.get("verified", 0),
                "verified_rub": round(counts.get("verified_rub", 0.0), 4),
            }
        counts = self.task_counts.get(task, {})
        stats = {
            "verified_claims": counts.get("verified", 0),
            "verified_rub": round(counts.get("verified_rub", 0.0), 4),
        }
        if task == "mining":
            stats["blocks_collected"] = round(
                self.mining_info.get("blocks_collected_total", 0.0), 4)
            for key in ("round_share_pct", "round_estimate_rub",
                        "round_ends", "round_collected"):
                if self.mining_info.get(key) is not None:
                    stats[key] = self.mining_info[key]
        return stats

    def _refresh_config(self):
        """Baca ulang Config (env dibaca saat import; request_start
        memanggil ini supaya test/patch Config ikut berlaku)."""
        self.configured = Config.kronaz_configured()
        self.username_masked = (mask_email(Config.kronaz_email)
                                if Config.kronaz_email else "-")

    # -- start / stop ("mode aman") ---------------------------------------

    def request_start(self):
        """Start manual (POST /kronaz/control atau tombol /status).
        -> (ok, pesan)."""
        with self.lock:
            self._refresh_config()
            if not self.configured:
                return (False, "Isi KRONAZ_EMAIL dan KRONAZ_PASSWORD di "
                               "Environment Variables Railway dulu, lalu "
                               "tekan Start lagi.")
            if self.thread is not None and self.thread.is_alive():
                return (True, "Engine Kronaz sudah jalan.")
            self.enabled = True
            self.blocked_reason = None
            self.blocked_at = None
            self.blocked_task = None
            self.waiting_reason = None
            self.pin_event.clear()
            self.pin_error = None
            self.pin_requested_at = None
            self.stop_event.clear()
            self.thread = threading.Thread(target=self.run_loop,
                                           daemon=True, name="kronaz-loop")
            self.thread.start()
            return (True, "Engine Kronaz dimulai.")

    def request_stop(self):
        """Stop manual. Task yang sedang jalan diselesaikan dulu sampai
        titik cek berikutnya; thread keluar sendiri. -> (True, pesan)."""
        with self.lock:
            self.enabled = False
            self.stop_event.set()
            return (True, "Engine Kronaz dihentikan.")

    def request_pin(self, code):
        """Kirim kode PIN dari email (POST /kronaz/control atau
        formulir di /status). Dipanggil dari thread Flask, bukan
        thread engine — thread engine sedang menunggu di pin_event.
        -> (ok, pesan). Kode TIDAK PERNAH ditulis ke log/JSON.

        JUJUR: bot.php TIDAK PUNYA endpoint kirim PIN (tidak ada
        /api/auth/2fa atau sejenisnya di script), jadi kode ini
        TIDAK di-submit ke situs mana pun — kode hanya membuka blokir
        supaya engine mencoba login SATU kali lagi. Kalau situs masih
        minta PIN, engine kembali ke waiting_for_pin dan user kirim
        kode terbaru. Jangan menebak endpoint PIN."""
        code = (code or "").strip()
        if not code:
            return (False, "Kode PIN kosong.")
        with self.lock:
            if self.phase != "waiting_for_pin":
                return (False, "Engine Kronaz tidak sedang menunggu "
                               "kode PIN.")
            if self.client is None:
                return (False, "Engine Kronaz belum siap.")
        self.pin_event.set()
        self.emit("Kode PIN diterima — login Kronaz dicoba ulang "
                  "sekali.")
        return (True, "Kode PIN diterima, login Kronaz dicoba ulang "
                      "sekali. (bot.php tidak punya endpoint kirim "
                      "PIN — kalau situs masih minta PIN, kirim kode "
                      "terbaru.)")

    def start(self):
        """Jalur boot (KRONAZ_ENABLED=1). Tidak jalan kalau kredensial
        kosong — phase idle + pesan, bukan crash."""
        if not self.enabled:
            return
        ok, msg = self.request_start()
        if not ok:
            self.emit(f"Kronaz: {msg}")
            self._set_phase("idle")

    # -- loop -------------------------------------------------------------

    def _sleep_interruptible(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if self.stop_event.is_set():
                return False
            time.sleep(min(1.0, end - time.time()))
        return not self.stop_event.is_set()

    def _enter_backoff(self, reason):
        delay_min = backoff_delay_min(self.backoff_cycle)
        self.backoff_cycle += 1
        self.consecutive_fails = 0
        self.backoff_until = time.time() + delay_min * 60
        self._set_phase("backoff")
        self.emit(f"Kronaz: gagal {MAX_CONSECUTIVE_FAILS}x beruntun "
                  f"({reason}) — jeda {delay_min} menit, lalu coba lagi "
                  "otomatis. Bukan berhenti total.")
        self._sleep_interruptible(delay_min * 60)
        self.backoff_until = None

    def _enter_blocked(self, reason, task=None):
        """Tantangan yang tidak bisa di-solve (captcha pictures/math,
        solver fatal, login captcha): laporkan blocked, loop berhenti.
        TIDAK ditebak / di-solve. User tekan Start lagi setelah
        tantangan di situs selesai. `task` = id task penyebab
        ("kronaz-login" / "kronaz-crane") untuk banner /status."""
        self.blocked_reason = reason
        self.blocked_at = (datetime.now(timezone.utc).astimezone()
                           .strftime("%Y-%m-%d %H:%M:%S"))
        self.blocked_task = task or "kronaz-crane"
        self._set_phase("blocked")
        self.emit(f"Kronaz BLOCKED: {reason}")

    def _make_record(self, task, reported, balance_before, balance_after,
                     verification, raw_status, error):
        return {
            "uuid": f"kronaz-{task}-{int(time.time() * 1000)}",
            "timestamp": time.time(),
            "time": datetime.now(timezone.utc).astimezone().strftime(
                "%Y-%m-%d %H:%M:%S"),
            "task": f"kronaz-{task}",
            "reported_reward": reported,
            "balance_before": balance_before,
            "balance_after": balance_after,
            "verification": verification,
            "raw_status": raw_status,
            "error": error,
        }

    def _record_task(self, task, reported, balance_before, balance_after,
                     verification, raw_status, error):
        record = self._make_record(task, reported, balance_before,
                                   balance_after, verification, raw_status,
                                   error)
        with self.lock:
            self.history.append(record)
            self.history = self.history[-MAX_HISTORY:]
            self.last_claim = record
            if verification == "VERIFIED":
                self.total_verified_claims += 1
                self.total_verified_rub += reported
                # Counter per jenis (kronaz-crane / kronaz-surfing /
                # kronaz-youtube / kronaz-mining-claim) untuk JSON.
                tid = task.split("-")[0]
                counts = self.task_counts.setdefault(
                    tid, {"verified": 0, "verified_rub": 0.0})
                counts["verified"] += 1
                counts["verified_rub"] += reported
            elif verification == "FAILED":
                self.total_failed += 1
        return record

    def verified_last_24h(self):
        cutoff = time.time() - 24 * 3600
        with self.lock:
            return sum(
                h.get("reported_reward", 0.0)
                for h in self.history
                if h.get("verification") == "VERIFIED"
                and h.get("timestamp", 0) >= cutoff
            )

    def login_once(self):
        """-> ("ok", user) | ("pin", None) | ("captcha", alasan)
        | ("err", alasan)."""
        self._set_phase("login")
        self.emit("Login ke Kronaz...")
        kind, payload = self.client.ensure_login(Config.kronaz_email,
                                                 Config.kronaz_password)
        if kind == "ok":
            self.emit("Login Kronaz berhasil!")
            return ("ok", payload)
        if kind == "pin":
            return ("pin", None)
        if kind == "captcha":
            return ("captcha", payload)
        self.emit(f"Login Kronaz gagal: {payload}")
        return ("err", payload)

    def run_daily_bonus_once(self):
        """Bonus harian 1x/hari kalender (seperti script: cek tanggal
        tiap iterasi). -> ("ok", detail) | ("err", detail)
        | ("relog", detail) | ("skip", None)."""
        today = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
        if self.last_bonus_day == today:
            return ("skip", None)
        kind, detail = self.client.daily_bonus()
        # Dicoba 1x/hari apa pun hasilnya (seperti script) — kecuali
        # sesi mati (relog dulu, bonus dicoba lagi iterasi berikut).
        if kind != "relog":
            self.last_bonus_day = today
        if kind == "ok":
            self.emit(f"Bonus harian Kronaz: {detail}")
        elif kind == "err":
            self.emit(f"Bonus harian Kronaz gagal: {detail}")
        return (kind, detail)

    def _sleep_with_keepalive(self, seconds):
        """Tidur interruptible dalam potongan <= 90 detik; tiap
        potongan panggil GET /api/me ringan (keep-alive sesi, seperti
        script v2). TIDAK ADA cache saldo 45 detik di sini — bacaan
        saldo untuk verifikasi harus selalu segar (me() dipanggil
        langsung saat dibutuhkan, bukan dari cache). -> False kalau
        stop diminta."""
        end = time.time() + seconds
        while time.time() < end:
            chunk = min(KRONAZ_KEEPALIVE_S, end - time.time())
            if not self._sleep_interruptible(chunk):
                return False
            if time.time() < end and self.client is not None:
                try:
                    self.client.me()
                except Exception:
                    pass
        return not self.stop_event.is_set()

    def _solve_crane_turnstile(self, sitekey, action, cdata):
        """Solve Turnstile Crane via Waryono (SOLVER_LOCK di dalam
        solve_generic — solve tidak pernah jalan bersamaan dari dua
        engine). -> (token, None) | (None, (kind, msg)) dengan kind
        "fatal" | "rate" | "retry" (klasifikasi solver_err_map v2).
        Token divalidasi aturan sol_tok v2 (panjang >= 100);
        invalid -> retry, bukan dikirim ke situs."""
        solver = WaryonoSolver(Config.waryono_key, requests.Session(),
                               poll_interval=KRONAZ_SOLVER_POLL_S,
                               timeout=KRONAZ_SOLVER_TIMEOUT_S)
        for attempt in range(3):
            if self.stop_event.is_set():
                return (None, ("retry", "dihentikan"))
            try:
                token = solver.solve_generic(
                    "turnstile", sitekey, "kronaz.com", self.emit,
                    action=action, cdata=cdata)
            except SolveError as e:
                kind = classify_waryono_error(str(e))
                if kind == "fatal":
                    return (None, ("fatal", str(e)))
                if kind == "rate":
                    self.emit("Solver Waryono rate limit — tunggu 60 "
                              f"detik (percobaan {attempt + 1}/3).")
                    if not self._sleep_interruptible(60):
                        return (None, ("retry", "dihentikan"))
                    continue
                self.emit(f"Solve Turnstile gagal ({e}) — coba lagi "
                          f"({attempt + 1}/3).")
                continue
            if valid_turnstile_token(token):
                return (token, None)
            self.emit("Token Turnstile dari solver tidak valid "
                      "(< 100 karakter / format salah) — coba lagi.")
        return (None, ("retry", "solve Turnstile gagal 3x"))

    def _crane_post_wait(self):
        """Jeda setelah ronde (script v2): cooldown crane + acak
        13-18 detik; kalau state gagal dibaca -> 20 + 13-18 detik."""
        try:
            state = self.client.crane_state()
            wait = KronazClient.cooldown_s(state) if isinstance(
                state, dict) else 0.0
        except Exception:
            wait = 0.0
        base = wait if wait and wait > 0 else 20.0
        return base + random.randint(KRONAZ_CD_MIN_S, KRONAZ_CD_MAX_S)

    def _verify_balance_after(self, balance_before, reported):
        """Saldo sesudah klaim + baca-ulang kalau bacaan pertama basi
        (lihat reread_balance_after). GET /api/me baru tiap bacaan.
        Saldo Kronaz RUB 2 desimal -> decimals=2 (kuantisasi kopeck,
        v4.3.5). -> balance_after (atau None)."""
        balance_after, rereads = reread_balance_after(
            lambda: KronazClient.balance_rub(self.client.me()),
            balance_before, reported, self._sleep_interruptible,
            decimals=2)
        self._set_balance(balance_after)
        if rereads:
            self.emit(f"Saldo sesudah klaim dibaca ulang {rereads}x "
                      "(bacaan pertama belum menunjukkan delta).")
        return balance_after

    def run_crane_once(self):
        """Satu ronde Crane (alur FRONTEND — crane-ui.mjs +
        crane-captcha-ui.mjs, bukan script v2 mentah): state -> gate
        aktivasi (DICATAT saja, v4.3.1: tidak lagi hard-block — klaim
        tetap dicoba; LOCKED hanya kalau server menolak klaim dengan
        error aktivasi) -> tunggu cooldown -> prepare -> (solve
        Turnstile via Waryono kalau required + verify) -> claim
        {captcha:{id}} -> tunggu jatuh -> finish (retry 4x juga pada
        error/transport) -> verifikasi (finish OK + last.id == claimId
        DAN reward > 0, aturan v2) + delta saldo.
        -> ("ok", jeda_pasca_ronde) | ("wait", detik) | ("failed", alasan)
        | ("relog", 0) | ("blocked", alasan) | ("waiting", alasan)
        | ("locked", alasan) | ("stop", 0)."""
        state = self.client.crane_state()
        if (not isinstance(state, dict) or "_transport" in state
                or "_raw" in state):
            reason = (KronazClient._err_text(state)
                      if isinstance(state, dict) else "state error")
            return ("failed", f"Crane: state error ({reason})")
        if KronazClient.is_session_dead(state):
            return ("relog", 0)
        if KronazClient._looks_like_captcha(
                json.dumps(state, ensure_ascii=False)):
            return ("blocked", "Crane: tantangan captcha di /api/crane")

        required, completed = KronazClient.crane_access(state)
        # v4.3.1: gate TIDAK LAGI hard-block. Bukti 8 Des 2026: klaim
        # manual user di kronaz.com/crane BERHASIL padahal gate bilang
        # 0/1 tugas (gate kemungkinan menghitung tugas Jobs, bukan
        # klaim Crane — atau field gate salah dibaca). Isi gate mentah
        # dicatat ke log, lalu klaim TETAP dicoba. LOCKED hanya kalau
        # server MENOLAK klaim dengan error aktivasi (lihat loop claim
        # di bawah) — dan itu pun cek ulang 10 menit lagi, bukan spam.
        if completed < required:
            raw_access = (state or {}).get("access")
            self.emit(
                f"Crane: gate aktivasi {completed}/{required} "
                f"(access mentah: "
                f"{json.dumps(raw_access, ensure_ascii=False)}) — "
                "tetap coba klaim, gate pernah salah baca.")

        cooldown = KronazClient.cooldown_s(state)
        if cooldown > 0.5:
            self.emit(f"Crane: cooldown {cooldown:.0f} detik.")
            if not self._sleep_with_keepalive(cooldown):
                return ("stop", 0)

        balance_before = KronazClient.balance_rub(self.client.me())
        self._set_balance(balance_before)

        request_id = str(uuid.uuid4())
        captcha = None
        captcha_token = None
        prep = self.client.crane_prepare(request_id)
        if KronazClient.is_session_dead(prep):
            return ("relog", 0)
        if isinstance(prep, dict) and "_transport" in prep:
            return ("failed", f"Crane: prepare gagal "
                             f"({KronazClient._err_text(prep)})")
        if isinstance(prep, dict) and prep.get("required"):
            challenge = prep
            ctype = challenge.get("type") or ""
            kind = (challenge.get("secondaryType") if ctype == "combined"
                    else ctype)
            if kind != "turnstile":
                return ("blocked",
                        f"Crane: tantangan '{kind}' — solver Turnstile "
                        "tidak bisa (butuh pilih gambar / jawab soal), "
                        "jangan tebak.")
            sitekey = (challenge.get("siteKey") or "").strip()
            nonce = (challenge.get("nonce")
                     or challenge.get("cData") or "")
            action = challenge.get("action") or "crane_claim"
            if not sitekey:
                return ("failed", "Crane: prepare butuh captcha tapi "
                                  "sitekey kosong.")
            if not Config.waryono_key:
                return ("waiting",
                        "WARYONO_API_KEY belum diisi — isi key Waryono "
                        "di Railway (atau ketik /dailycheckin di "
                        "@ski_control_api_Bot untuk token gratis), lalu "
                        "Crane lanjut otomatis.")
            token, err = self._solve_crane_turnstile(sitekey, action,
                                                     nonce)
            if err is not None:
                err_kind, msg = err
                if err_kind == "fatal":
                    return ("blocked",
                            f"Crane: solver Waryono fatal ({msg})")
                return ("failed", f"Crane: solve Turnstile gagal ({msg})")
            # Verifikasi captcha dulu (alur frontend). Kalau endpoint
            # verify tidak ada (404/unknown), fallback ke captchaToken
            # gaya script v2 — hanya dalam kasus itu (captcha objek
            # TIDAK diisi supaya claim mengirim captchaToken).
            ver = self.client.crane_captcha_verify(
                request_id, {"id": challenge.get("id"), "token": token})
            if isinstance(ver, dict) and ver.get("error"):
                err_text = KronazClient._err_text(ver)
                code = ver.get("_code")
                if code == 404 or "not found" in err_text.lower() \
                        or "unknown" in err_text.lower():
                    self.emit("Verify captcha tidak tersedia (404) — "
                              "fallback captchaToken gaya script v2.")
                    captcha_token = token
                else:
                    return ("failed",
                            "Crane: verifikasi captcha gagal "
                            f"({err_text})")
            elif isinstance(ver, dict) and "_transport" in ver:
                return ("failed",
                        "Crane: verifikasi captcha gagal "
                        f"({KronazClient._err_text(ver)})")
            else:
                captcha = {"id": challenge.get("id")}
        elif isinstance(prep, dict) and prep.get("error"):
            return ("failed",
                    f"Crane: prepare gagal "
                    f"({KronazClient._err_text(prep)})")

        # Claim (coba sampai 6x, jeda 1,5 detik — seperti script).
        claim_resp = None
        last_err = "claim gagal"
        for attempt in range(KRONAZ_MAX_CLAIM_TRIES):
            if self.stop_event.is_set():
                return ("stop", 0)
            claim_resp = self.client.crane_claim(
                request_id, captcha=captcha, captcha_token=captcha_token)
            if KronazClient.is_session_dead(claim_resp):
                return ("relog", 0)
            if KronazClient._looks_like_captcha(
                    json.dumps(claim_resp, ensure_ascii=False)):
                return ("blocked", "Crane: tantangan captcha saat claim")
            if (isinstance(claim_resp, dict)
                    and isinstance(claim_resp.get("claim"), dict)):
                break
            last_err = KronazClient._err_text(claim_resp)
            # v4.3.1: server menolak klaim karena Crane belum aktif ->
            # outcome "locked" (run_loop cek ulang 10 menit lagi),
            # JANGAN spam retry 6x.
            if KronazClient.is_activation_error(claim_resp):
                return ("locked",
                        f"Crane belum aktif — server menolak klaim: "
                        f"{last_err} (gate: {completed}/{required} "
                        "tugas). Selesaikan tugas dulu.")
            if attempt < KRONAZ_MAX_CLAIM_TRIES - 1:
                if not self._sleep_interruptible(1.5):
                    return ("stop", 0)
        else:
            claim_resp = None
        if not (isinstance(claim_resp, dict)
                and isinstance(claim_resp.get("claim"), dict)):
            self.emit(f"Crane: claim gagal — {last_err}")
            # Seperti script: state segar -> cooldown-nya, atau 20 dtk.
            fresh = self.client.crane_state()
            wait = 20.0
            if isinstance(fresh, dict) and "_transport" not in fresh:
                wait = KronazClient.cooldown_s(fresh) or 20.0
            return ("wait", wait)

        claim = claim_resp["claim"]
        cid = claim.get("id")
        if not cid:
            return ("failed", "Crane: claim id kosong")
        lvl = state.get("level", 1)
        bpct = KronazClient.level_bonus_pct(state)
        reported = KronazClient.micro_to_rub(claim.get("reward"))
        now_ms = claim_resp.get("now")
        try:
            now_ms = int(now_ms) if now_ms is not None else None
        except (TypeError, ValueError):
            now_ms = None
        need = KronazClient.fall_wait_s(claim, now_ms)
        self.emit(f"Crane: jatuh {need:.1f} detik (level {lvl} bonus "
                  f"+{bpct}% · reward "
                  f"{reported if reported is not None else '?'} RUB).")
        if not self._sleep_with_keepalive(need + KRONAZ_FALL_WAIT_EXTRA_S):
            return ("stop", 0)

        # Finish (coba sampai 4x — seperti script v2). v4.3.1: retry
        # JUGA pada error/transport/HTTP-error, bukan cuma saat
        # "masih jatuh" — loop lama `break` pada respons lain apa pun
        # termasuk error, jadi finish gagal di percobaan pertama
        # langsung lolos ke verifikasi. Jeda 0,7 detik antar percobaan.
        finish_raw = ""
        finish_error = None
        for attempt in range(KRONAZ_MAX_FINISH_TRIES):
            if self.stop_event.is_set():
                return ("stop", 0)
            finish_raw = self.client.crane_finish(cid)
            finish_error = KronazClient.finish_error(finish_raw)
            if finish_error is None:
                break
            if attempt < KRONAZ_MAX_FINISH_TRIES - 1:
                if not self._sleep_interruptible(0.7):
                    return ("stop", 0)
        finish_text = (finish_raw if isinstance(finish_raw, str)
                       else json.dumps(finish_raw, ensure_ascii=False))
        if KronazClient._looks_like_captcha(finish_text):
            return ("blocked", "Crane: tantangan captcha saat finish")

        # Verifikasi v2: last.id == claimId DAN reward > 0 (+ delta).
        # v4.3.1: finish gagal (finish_error bukan None) TIDAK PERNAH
        # dihitung sukses — sukses HANYA kalau finish OK + state cocok
        # + delta saldo terverifikasi.
        st = KronazClient.claimed_state(self.client.crane_state(), cid)
        balance_after = self._verify_balance_after(balance_before,
                                                   reported)
        done = bool(st and (st["reward_rub"] or 0) > 0)
        rep = st["reward_rub"] if st else reported
        ver_reported, ver = verify_task_reward(rep, balance_before,
                                               balance_after, decimals=2)
        if finish_error is None and done and ver == "VERIFIED":
            self.waiting_reason = None
            self._record_task("crane", ver_reported, balance_before,
                              balance_after, ver,
                              f"crane: reward {ver_reported} RUB", None)
            self.emit(f"Crane: selesai — VERIFIED, "
                      f"+{ver_reported} RUB.")
            return ("ok", self._crane_post_wait())
        if finish_error is not None:
            reason = f"finish gagal: {finish_error}"
        elif not done:
            reason = ("finish OK tapi klaim tidak cocok di state "
                      "terbaru (last.id/reward)")
        else:
            reason = "reward tidak terverifikasi dari saldo"
        self._record_task("crane", ver_reported, balance_before,
                          balance_after,
                          # v4.3.1: finish gagal -> SELALU "FAILED"
                          # (bukan `ver`): `ver` bisa "VERIFIED" dari
                          # delta/state walau finish 404, dan _record_task
                          # menaikkan total_verified_claims untuk
                          # "VERIFIED" — klaim gagal akan terhitung
                          # sukses di dashboard.
                          "FAILED" if (finish_error is not None
                                       or not done) else ver,
                          f"crane: {reason[:120]}", reason)
        self.emit(f"Crane: {reason}")
        return ("failed", f"Crane: {reason}")

    def _run_surf_view(self, campaign_id, title):
        """Satu view Surfing (frontend surf-ui.mjs): start -> GET
        openUrl -> pulse tiap 2 detik sampai timer habis -> claim ->
        verifikasi delta saldo. -> (True, detail) | (False, "relog" |
        "stop" | alasan)."""
        balance_before = KronazClient.balance_rub(self.client.me())
        start = self.client.surfing_start(campaign_id)
        if KronazClient.is_session_dead(start):
            return (False, "relog")
        if not isinstance(start, dict) or "_transport" in start \
                or start.get("error"):
            return (False, f"start gagal: "
                           f"{KronazClient._err_text(start)}")
        left = start.get("left")
        try:
            left = float(left) if left is not None else 0.0
        except (TypeError, ValueError):
            left = 0.0
        open_url = start.get("openUrl")
        if open_url:
            if not self.client.open_url(open_url):
                self.emit(f"Surfing {title}: openUrl gagal dimuat "
                          "(server bisa menolak klaim) — tetap coba.")
        else:
            self.emit(f"Surfing {title}: start tanpa openUrl — "
                      "tetap coba.")
        view_id = start.get("id") or campaign_id
        deadline = time.time() + max(left, 0) + 30  # pengaman
        while left > 0:
            if self.stop_event.is_set():
                self.client.surfing_cancel(view_id)
                return (False, "stop")
            if time.time() > deadline:
                self.client.surfing_cancel(view_id)
                return (False, "timer view habis tanpa selesai")
            if not self._sleep_interruptible(KRONAZ_SURF_PULSE_S):
                self.client.surfing_cancel(view_id)
                return (False, "stop")
            pulse = self.client.surfing_pulse(view_id, True, False)
            if KronazClient.is_session_dead(pulse):
                return (False, "relog")
            if isinstance(pulse, dict) and pulse.get("state") \
                    and pulse.get("state") != "active":
                self.client.surfing_cancel(view_id)
                return (False,
                        f"view batal (state {pulse.get('state')})")
            if isinstance(pulse, dict) and pulse.get("left") is not None:
                try:
                    left = float(pulse.get("left"))
                except (TypeError, ValueError):
                    left = max(0.0, left - KRONAZ_SURF_PULSE_S)
            else:
                left = max(0.0, left - KRONAZ_SURF_PULSE_S)
        # Timer habis -> heartbeat terakhir lalu claim (frontend).
        self.client.surfing_pulse(view_id, True, False)
        claim = self.client.surfing_claim(view_id)
        if KronazClient.is_session_dead(claim):
            return (False, "relog")
        if not isinstance(claim, dict) or "_transport" in claim \
                or claim.get("error"):
            return (False, f"claim gagal: "
                           f"{KronazClient._err_text(claim)}")
        reported = None
        reward_raw = claim.get("reward")
        if reward_raw is not None:
            parsed = parse_decimal_lenient(reward_raw)
            reported = (parsed / 100.0) if parsed is not None else None
        balance_after = self._verify_balance_after(balance_before,
                                                   reported)
        ver_reported, ver = verify_task_reward(reported, balance_before,
                                               balance_after, decimals=2)
        if ver == "VERIFIED":
            self._record_task("surfing", ver_reported, balance_before,
                              balance_after, ver,
                              f"surfing: {title} +{ver_reported} RUB",
                              None)
            self.emit(f"Surfing {title}: VERIFIED +{ver_reported} RUB.")
            return (True, f"+{ver_reported} RUB")
        self._record_task("surfing", ver_reported, balance_before,
                          balance_after, ver,
                          f"surfing: {title} {ver}", None)
        return (False, f"{title}: reward tidak terverifikasi ({ver})")

    def run_surfing_once(self):
        """Satu putaran Surfing: list -> tiap kampanye view+claim.
        Gagal satu kampanye TIDAK menghentikan kampanye lain dan TIDAK
        menambah consecutive_fails utama. Task note di-set di sini.
        -> ("ok", n) | ("empty", 0) | ("failed", alasan) | ("relog", 0)
        | ("stop", 0)."""
        campaigns, status = self.client.surfing_list()
        if status == "relog":
            return ("relog", 0)
        if status == "failed":
            self._set_last_task("surfing", "failed",
                                "Surfing: daftar kampanye gagal dibaca.",
                                self._task_stats("surfing"))
            return ("failed", "daftar surfing gagal dibaca")
        if not campaigns:
            self._set_last_task(
                "surfing", "empty",
                "Surfing: tidak ada kampanye tersedia.",
                self._task_stats("surfing"))
            return ("empty", 0)
        verified = 0
        failed = 0
        for camp in campaigns:
            if self.stop_event.is_set():
                return ("stop", 0)
            cid = camp.get("id")
            if cid is None:
                continue
            title = camp.get("title") or f"#{cid}"
            ok, detail = self._run_surf_view(cid, title)
            if ok:
                verified += 1
            elif detail == "relog":
                return ("relog", 0)
            elif detail == "stop":
                return ("stop", 0)
            else:
                failed += 1
                self.emit(f"Surfing {title}: gagal ({detail}).")
        if verified:
            detail = (f"Surfing: {verified} kampanye terverifikasi"
                      + (f", {failed} gagal" if failed else ""))
            self._set_last_task("surfing", "ok", detail,
                                self._task_stats("surfing"))
            return ("ok", verified)
        if failed:
            detail = (f"Surfing: {failed} kampanye gagal, tidak ada "
                      "yang terverifikasi.")
            self._set_last_task("surfing", "failed", detail,
                                self._task_stats("surfing"))
            return ("failed", detail)
        self._set_last_task("surfing", "empty",
                            "Surfing: tidak ada kampanye tersedia.",
                            self._task_stats("surfing"))
        return ("empty", 0)

    def _run_youtube_view(self, campaign_id, title):
        """Satu view YouTube (frontend youtube-ui.mjs): start -> GET
        openUrl -> tunggu timer -> verifikasi delta saldo. TIDAK ADA
        endpoint claim — kredit otomatis server setelah timer habis;
        kalau tidak ada kredit, laporkan belum terverifikasi, BUKAN
        sukses. -> (True, detail) | (False, "relog" | "stop" | alasan)."""
        balance_before = KronazClient.balance_rub(self.client.me())
        start = self.client.youtube_start(campaign_id)
        if KronazClient.is_session_dead(start):
            return (False, "relog")
        if not isinstance(start, dict) or "_transport" in start \
                or start.get("error"):
            return (False, f"start gagal: "
                           f"{KronazClient._err_text(start)}")
        left = start.get("left")
        try:
            left = float(left) if left is not None else 30.0
        except (TypeError, ValueError):
            left = 30.0
        left = min(max(left, 0.0), 300.0)
        open_url = start.get("openUrl")
        if open_url:
            if not self.client.open_url(open_url):
                self.emit(f"YouTube {title}: openUrl gagal dimuat — "
                          "tetap tunggu timer.")
        if left > 0:
            # Frontend tidak me-embed player (video dibuka di popup):
            # tunggu timer dengan keep-alive ringan.
            if not self._sleep_with_keepalive(left):
                self.client.youtube_cancel(start.get("id") or campaign_id)
                return (False, "stop")
        balance_after = self._verify_balance_after(balance_before, None)
        ver_reported, ver = verify_task_reward(None, balance_before,
                                               balance_after, decimals=2)
        if ver == "VERIFIED":
            self._record_task("youtube", ver_reported, balance_before,
                              balance_after, ver,
                              f"youtube: {title} +{ver_reported} RUB",
                              None)
            self.emit(f"YouTube {title}: VERIFIED +{round(ver_reported, 4)} "
                      "RUB (kredit otomatis server).")
            return (True, f"+{ver_reported} RUB")
        self._record_task("youtube", ver_reported, balance_before,
                          balance_after, ver,
                          f"youtube: {title} {ver}", None)
        return (False, f"{title}: tidak ada kredit terdeteksi setelah "
                       "timer — belum terverifikasi, bukan sukses.")

    def run_youtube_once(self):
        """Satu putaran YouTube: list -> tiap video start+tunggu+
        verifikasi delta. Sama seperti Surfing: gagal satu video tidak
        menghentikan yang lain, tidak menambah consecutive_fails.
        -> ("ok", n) | ("empty", 0) | ("failed", alasan) | ("relog", 0)
        | ("stop", 0)."""
        campaigns, status = self.client.youtube_list()
        if status == "relog":
            return ("relog", 0)
        if status == "failed":
            self._set_last_task("youtube", "failed",
                                "YouTube: daftar video gagal dibaca.",
                                self._task_stats("youtube"))
            return ("failed", "daftar YouTube gagal dibaca")
        if not campaigns:
            self._set_last_task(
                "youtube", "empty",
                "YouTube: tidak ada video tersedia.",
                self._task_stats("youtube"))
            return ("empty", 0)
        verified = 0
        failed = 0
        for camp in campaigns:
            if self.stop_event.is_set():
                return ("stop", 0)
            cid = camp.get("id")
            if cid is None:
                continue
            title = camp.get("title") or f"#{cid}"
            ok, detail = self._run_youtube_view(cid, title)
            if ok:
                verified += 1
            elif detail == "relog":
                return ("relog", 0)
            elif detail == "stop":
                return ("stop", 0)
            else:
                failed += 1
                self.emit(f"YouTube {title}: gagal ({detail}).")
        if verified:
            detail = (f"YouTube: {verified} video terverifikasi"
                      + (f", {failed} gagal" if failed else ""))
            self._set_last_task("youtube", "ok", detail,
                                self._task_stats("youtube"))
            return ("ok", verified)
        if failed:
            detail = (f"YouTube: {failed} video gagal, tidak ada yang "
                      "terverifikasi.")
            self._set_last_task("youtube", "failed", detail,
                                self._task_stats("youtube"))
            return ("failed", detail)
        self._set_last_task("youtube", "empty",
                            "YouTube: tidak ada video tersedia.",
                            self._task_stats("youtube"))
        return ("empty", 0)

    def _update_mining_info(self, state, blocks_collected_total):
        """Simpan ringkasan mining terakhir untuk JSON + /status. Blok
        BUKAN RUB — jangan pernah dijumlah ke total_verified_rub."""
        round_info = (state or {}).get("round") or {}
        info = dict(self.mining_info)
        info["blocks_collected_total"] = round(
            info.get("blocks_collected_total", 0.0)
            + blocks_collected_total, 4)
        try:
            info["round_collected"] = float(round_info.get("collected")) \
                if round_info.get("collected") is not None else None
        except (TypeError, ValueError):
            info["round_collected"] = None
        try:
            share = round_info.get("share")
            info["round_share_pct"] = float(share) \
                if share is not None else None
        except (TypeError, ValueError):
            info["round_share_pct"] = None
        est = parse_decimal_lenient(round_info.get("estimate"))
        info["round_estimate_rub"] = (round(float(est) / 100.0, 4)
                                      if est is not None else None)
        ends = round_info.get("ends")
        info["round_ends"] = None
        if ends:
            try:
                info["round_ends"] = datetime.fromtimestamp(
                    int(ends) / 1000, tz=timezone.utc).astimezone(
                        ).strftime("%Y-%m-%d %H:%M:%S")
            except (TypeError, ValueError, OSError):
                info["round_ends"] = None
        self.mining_info = info

    def _run_mining_claim(self, state):
        """Klaim reward ronde tertahan (history claimed=null + ronde
        sudah berakhir) — SATU KALI per putaran. Verifikasi via delta
        saldo /api/me sebelum vs sesudah. -> ("claimed", note) |
        ("noeffect", note) | ("error", note) | ("none", None).
        TIDAK PERNAH laporkan RUB tanpa bukti delta saldo."""
        unclaimed = KronazClient.mining_unclaimed_history(state)
        if not unclaimed:
            return ("none", None)
        expected_kopeck = 0.0
        for entry in unclaimed:
            value = parse_decimal_lenient(entry.get("amount"))
            if value is not None:
                expected_kopeck += float(value)
        expected_rub = expected_kopeck / 100.0
        balance_before = KronazClient.balance_rub(self.client.me())
        resp = self.client.mining_claim()
        if KronazClient.is_session_dead(resp):
            return ("relog", "claim gagal: sesi mati (re-login dulu)")
        if not isinstance(resp, dict) or "_transport" in resp \
                or resp.get("error"):
            err = f"claim gagal: {KronazClient._err_text(resp)}"
            self._set_last_task("mining_claim", "failed",
                                f"Mining Claim: {err}.",
                                self._task_stats("mining_claim"))
            return ("error", err)
        balance_after = self._verify_balance_after(balance_before,
                                                   expected_rub)
        if balance_before is None or balance_after is None:
            self._set_last_task(
                "mining_claim", "failed",
                "Mining Claim: claim dipanggil, tapi saldo tidak terbaca "
                "— tidak bisa verifikasi, bukan sukses.",
                self._task_stats("mining_claim"))
            return ("noeffect", "claim dipanggil, tapi saldo tidak "
                                "terbaca — tidak bisa verifikasi, bukan "
                                "sukses.")
        delta = balance_after - balance_before
        if delta > EPSILON and delta >= expected_rub - EPSILON:
            self._record_task("mining-claim", delta, balance_before,
                              balance_after, "VERIFIED",
                              "mining-claim: langsung ke saldo", None)
            self._set_last_task(
                "mining_claim", "verified",
                f"Mining Claim: klaim langsung ke saldo TERBUKTI "
                f"+{delta} RUB.",
                self._task_stats("mining_claim"))
            self.emit(f"Mining: claim TERBUKTI — +{delta} RUB langsung "
                      "ke saldo.")
            return ("claimed",
                    f"klaim langsung ke saldo TERBUKTI +{delta} RUB")
        if delta > EPSILON:
            self._record_task("mining-claim", delta, balance_before,
                              balance_after, "VERIFIED",
                              "mining-claim: langsung ke saldo (sebagian)",
                              None)
            self._set_last_task(
                "mining_claim", "verified",
                f"Mining Claim: klaim langsung ke saldo +{delta} RUB "
                f"(ekspektasi {expected_rub} RUB).",
                self._task_stats("mining_claim"))
            return ("claimed", f"klaim langsung ke saldo +{delta} RUB "
                               f"(ekspektasi {expected_rub} RUB)")
        self._set_last_task(
            "mining_claim", "failed",
            "Mining Claim: claim tidak berpengaruh (saldo tidak naik) — "
            "settlement otomatis 12 jam tetap jadi timing situs dan "
            "tidak bisa dipaksa.",
            self._task_stats("mining_claim"))
        return ("noeffect", "claim tidak berpengaruh (saldo tidak "
                            "naik) — settlement otomatis 12 jam tetap "
                            "jadi timing situs dan tidak bisa dipaksa.")

    def run_mining_once(self):
        """Satu putaran Mining-Collect (+ Mining-Claim kalau ada reward
        ronde tertahan). Throttle: cek state paling cepat tiap 30 menit
        (HARUS < ~3 jam: storage penuh -> akumulasi berhenti).
        Urutan: claim ronde tertahan dulu (SATU KALI), lalu collect
        mesin terpasang (x !== null) dengan blok >= 0,01; verifikasi
        collect: charge reset + round.collected naik. Collect TIDAK
        menambah RUB langsung — blok masuk hitungan ronde.
        -> ("ok", n_collect) | ("empty", 0) | ("failed", alasan)
        | ("relog", 0) | ("skip", None) | ("stop", 0)."""
        now = time.time()
        if (self.last_mining_check_at is not None
                and now - self.last_mining_check_at
                < KRONAZ_MINING_CHECK_INTERVAL_S):
            return ("skip", None)
        self.last_mining_check_at = now
        state = self.client.mining_state()
        if not isinstance(state, dict):
            self._set_last_task("mining", "failed",
                                "Mining: state gagal dibaca.",
                                self._task_stats("mining"))
            return ("failed", "state mining gagal dibaca")
        if "_transport" in state or "_raw" in state:
            self._set_last_task(
                "mining", "failed",
                f"Mining: state gagal dibaca "
                f"({KronazClient._err_text(state)}).",
                self._task_stats("mining"))
            return ("failed", "state mining gagal dibaca")
        if state.get("_code") == 428:
            self._set_last_task(
                "mining", "failed",
                "Mining: email akun belum dikonfirmasi (HTTP 428) — "
                "konfirmasi email dulu, lalu Mining jalan.",
                self._task_stats("mining"))
            return ("failed", "email belum dikonfirmasi (428)")
        if state.get("preview") is True:
            self._set_last_task(
                "mining", "failed",
                "Mining: mode preview/tes aktif — engine MENOLAK jalan "
                "(dana/reward tes, bukan rubel asli).",
                self._task_stats("mining"))
            return ("failed", "mode preview/tes — engine menolak jalan")
        if state.get("enabled") is False:
            self._set_last_task(
                "mining", "failed",
                "Mining: mining ditutup sementara (enabled=false).",
                self._task_stats("mining"))
            return ("failed", "mining ditutup sementara")
        self._update_mining_info(state, 0.0)
        # Claim ronde tertahan dulu (kalau ada) — SATU KALI.
        claim_outcome, claim_note = self._run_mining_claim(state)
        if claim_outcome == "relog":
            return ("relog", 0)
        if claim_outcome in ("claimed", "noeffect", "error"):
            # State bisa berubah setelah claim -> baca ulang sekali.
            fresh = self.client.mining_state()
            if (isinstance(fresh, dict) and "_transport" not in fresh
                    and "_raw" not in fresh):
                state = fresh
                self._update_mining_info(state, 0.0)
        machines = state.get("machines") or []
        placed = [m for m in machines if isinstance(m, dict)
                  and m.get("x") is not None]
        if not placed:
            if claim_outcome == "claimed":
                detail = ("Mining: tidak ada mesin terpasang — "
                          f"{claim_note}")
                self._set_last_task("mining", "ok", detail,
                                    self._task_stats("mining"))
                return ("ok", 0)
            if claim_outcome in ("error", "noeffect"):
                detail = ("Mining: tidak ada mesin terpasang — "
                          f"{claim_note}")
                self._set_last_task("mining", "failed", detail,
                                    self._task_stats("mining"))
                return ("failed", detail)
            self._set_last_task(
                "mining", "empty",
                "Mining: tidak ada mesin terpasang — pasang mesin "
                "gratis/beli di situs dulu (pembelian TIDAK otomatis).",
                self._task_stats("mining"))
            return ("empty", 0)
        round_info = state.get("round") or {}
        collected_before = round_info.get("collected")
        try:
            collected_before = float(collected_before) \
                if collected_before is not None else None
        except (TypeError, ValueError):
            collected_before = None
        collected = 0
        collected_blocks = 0.0
        failed = 0
        for machine in placed:
            if self.stop_event.is_set():
                return ("stop", 0)
            blocks = KronazClient.mining_collectible_blocks(machine)
            if blocks < KRONAZ_MINING_COLLECT_MIN_BLOCKS:
                continue
            mid = machine.get("id")
            resp = self.client.mining_collect(mid)
            if KronazClient.is_session_dead(resp):
                return ("relog", 0)
            if not isinstance(resp, dict) or "_transport" in resp \
                    or resp.get("error"):
                failed += 1
                self.emit(f"Mining: collect mesin {mid} gagal "
                          f"({KronazClient._err_text(resp)}).")
                continue
            new_machines = resp.get("machines") or []
            new_machine = next(
                (m for m in new_machines if isinstance(m, dict)
                 and m.get("id") == mid), None)
            new_charge = (
                KronazClient.mining_collectible_blocks(new_machine)
                if new_machine is not None else None)
            new_round = resp.get("round") or {}
            try:
                new_collected = float(new_round.get("collected")) \
                    if new_round.get("collected") is not None else None
            except (TypeError, ValueError):
                new_collected = None
            charge_reset = (new_charge is not None and new_charge
                            < KRONAZ_MINING_COLLECT_MIN_BLOCKS)
            collected_up = (collected_before is not None
                            and new_collected is not None
                            and new_collected > collected_before)
            if charge_reset and collected_up:
                collected += 1
                collected_blocks += blocks
                collected_before = new_collected
                self.emit(f"Mining: collect mesin {mid} OK — {blocks} "
                          "blok masuk hitungan ronde.")
            else:
                failed += 1
                self.emit(f"Mining: collect mesin {mid} tidak "
                          "terverifikasi (charge tidak reset / collected "
                          "tidak naik) — laporkan gagal, bukan sukses.")
            state = resp
            self._update_mining_info(state, 0.0)
        self.mining_info["blocks_collected_total"] = round(
            self.mining_info.get("blocks_collected_total", 0.0)
            + collected_blocks, 4)
        detail = (f"Mining: {collected} mesin ter-collect "
                  f"({collected_blocks} blok masuk ronde)")
        if failed:
            detail += f", {failed} gagal"
        if claim_note:
            detail += f"; {claim_note}"
        if collected or claim_outcome == "claimed":
            self._set_last_task("mining", "ok", detail,
                                self._task_stats("mining"))
            return ("ok", collected)
        if failed or claim_outcome in ("error", "noeffect"):
            # Claim tidak berpengaruh / error: laporkan jujur sebagai
            # failed supaya user tahu settlement otomatis 12 jam tidak
            # bisa dipaksa (bukan disembunyikan sebagai "ok").
            self._set_last_task("mining", "failed", detail,
                                self._task_stats("mining"))
            return ("failed", detail)
        self._set_last_task("mining", "empty",
                            "Mining: tidak ada mesin dengan blok >= 0,01.",
                            self._task_stats("mining"))
        return ("empty", 0)

    def run_loop(self):
        """Loop utama Kronaz. Berjalan sampai stop / proses mati.
        Login yang kena PIN -> menunggu kode dari user
        (waiting_for_pin), bukan berhenti total; tiap kode yang
        dikirim memicu SATU percobaan login ulang. Satu siklus:
        bonus -> Crane (kalau jadwal tiba) -> Surfing -> YouTube ->
        Mining (throttle 30 menit) -> jeda 30-60 detik -> ulang.
        Gagal Surfing/YouTube/Mining TIDAK menambah consecutive_fails
        utama (hanya login + Crane yang dihitung)."""
        self._refresh_config()
        if not self.configured:
            self._set_phase("idle")
            self.emit("Kronaz idle: isi KRONAZ_EMAIL dan KRONAZ_PASSWORD "
                      "di Environment Variables Railway, lalu tekan Start.")
            return
        self.client = KronazClient(self.emit)
        self.running = True
        self._set_phase("running")
        self.emit(f"Engine Kronaz dimulai (email: "
                  f"{self.username_masked}).")
        logged_in = False
        try:
            while not self.stop_event.is_set():
                if not logged_in:
                    kind, payload = self.login_once()
                    if kind == "pin":
                        # Login dari perangkat/IP baru memicu PIN
                        # email (seperti Aviso). JANGAN spam login
                        # (tiap percobaan bisa kirim PIN baru):
                        # tunggu PIN dari user, tanpa retry otomatis.
                        # pin_error TIDAK dihapus di sini: kalau
                        # percobaan login ulang setelah PIN masih kena
                        # tantangan, pesannya harus tetap tampil.
                        self._set_phase("waiting_for_pin")
                        self.pin_requested_at = (
                            datetime.now(timezone.utc).astimezone()
                            .strftime("%Y-%m-%d %H:%M:%S"))
                        self.pin_event.clear()
                        self.emit("Login Kronaz butuh kode PIN dari email "
                                  "— kirim lewat formulir di /status atau "
                                  "POST /kronaz/control (action pin). "
                                  "Kode memicu 1x percobaan login ulang.")
                        while (not self.pin_event.is_set()
                               and not self.stop_event.is_set()):
                            self.pin_event.wait(0.5)
                        if self.stop_event.is_set():
                            break
                        self.pin_event.clear()
                        # Satu percobaan login ulang untuk kode ini.
                        kind2, payload2 = self.login_once()
                        if kind2 == "pin":
                            self.pin_error = (
                                "Tantangan PIN masih muncul — kirim kode "
                                "terbaru dari email.")
                            self.emit("Login Kronaz masih minta PIN — "
                                      "menunggu kode terbaru.")
                            continue
                        if kind2 == "captcha":
                            self._enter_blocked(payload2,
                                                task="kronaz-login")
                            return
                        if kind2 != "ok":
                            self.consecutive_fails += 1
                            if (self.consecutive_fails
                                    >= MAX_CONSECUTIVE_FAILS):
                                self._enter_backoff("login Kronaz gagal")
                                continue
                            self.emit("Login Kronaz gagal, mencoba ulang "
                                      "dalam 10 detik...")
                            if not self._sleep_interruptible(
                                    LOGIN_FAIL_DELAY_S):
                                break
                            continue
                        self.consecutive_fails = 0
                        logged_in = True
                        self._set_phase("running")
                        self.pin_error = None
                        bal = KronazClient.balance_rub(payload2)
                        self._set_balance(bal)
                        if bal is not None:
                            self.emit(f"Saldo Kronaz saat ini: {bal} RUB")
                        continue
                    if kind == "captcha":
                        self._enter_blocked(payload, task="kronaz-login")
                        return
                    if kind != "ok":
                        self.consecutive_fails += 1
                        if (self.consecutive_fails
                                >= MAX_CONSECUTIVE_FAILS):
                            self._enter_backoff("login Kronaz gagal")
                            continue
                        self.emit("Login Kronaz gagal, mencoba ulang dalam "
                                  "10 detik...")
                        if not self._sleep_interruptible(LOGIN_FAIL_DELAY_S):
                            break
                        continue
                    self.consecutive_fails = 0
                    logged_in = True
                    self._set_phase("running")
                    self.pin_error = None
                    bal = KronazClient.balance_rub(payload)
                    self._set_balance(bal)
                    if bal is not None:
                        self.emit(f"Saldo Kronaz saat ini: {bal} RUB")

                bonus = self.run_daily_bonus_once()
                if self.stop_event.is_set():
                    break
                if bonus[0] == "relog":
                    logged_in = False
                    continue
                self._set_last_task(
                    "bonus", bonus[0],
                    "Bonus: sudah diklaim hari ini." if bonus[0] == "skip"
                    else f"Bonus: {bonus[1]}" if bonus[0] == "ok"
                    else f"Bonus: {bonus[1]}")

                # Crane — hanya kalau jadwalnya tiba (cooldown + 13-18
                # detik setelah ronde; 20 detik setelah gagal; 10 menit
                # setelah locked/waiting).
                if time.time() >= self.next_crane_at:
                    r = self.run_crane_once()
                    if self.stop_event.is_set():
                        break
                    if r[0] == "relog":
                        logged_in = False
                        continue
                    if r[0] in ("captcha", "blocked"):
                        self._enter_blocked(r[1], task="kronaz-crane")
                        return
                    if r[0] == "stop":
                        break
                    if r[0] == "ok":
                        self.consecutive_fails = 0
                        self.next_crane_at = time.time() + r[1]
                        self._set_last_task(
                            "crane", "ok", "Crane: klaim selesai.",
                            self._task_stats("crane"))
                    elif r[0] == "wait":
                        self.next_crane_at = time.time() + r[1]
                        self._set_last_task(
                            "crane", "failed",
                            f"Crane: claim error — tunggu {r[1]:.0f} "
                            "detik (cooldown situs).",
                            self._task_stats("crane"))
                    elif r[0] == "locked":
                        self.next_crane_at = (
                            time.time() + KRONAZ_WAIT_RECHECK_S)
                        self._set_last_task(
                            "crane", "locked", f"Crane: {r[1]}",
                            self._task_stats("crane"))
                    elif r[0] == "waiting":
                        self.waiting_reason = r[1]
                        self.next_crane_at = (
                            time.time() + KRONAZ_WAIT_RECHECK_S)
                        self._set_last_task(
                            "crane", "waiting", f"Crane: {r[1]}",
                            self._task_stats("crane"))
                    else:  # failed
                        self.consecutive_fails += 1
                        self.next_crane_at = time.time() + 20
                        self._set_last_task(
                            "crane", "failed", f"Crane: {r[1]}",
                            self._task_stats("crane"))
                        if (self.consecutive_fails
                                >= MAX_CONSECUTIVE_FAILS):
                            self._enter_backoff("Crane gagal")
                            continue

                # Surfing / YouTube / Mining: gagal jenis ini TIDAK
                # menambah consecutive_fails utama (hanya task note).
                s = self.run_surfing_once()
                if self.stop_event.is_set():
                    break
                if s[0] == "relog":
                    logged_in = False
                    continue
                if s[0] == "stop":
                    break
                y = self.run_youtube_once()
                if self.stop_event.is_set():
                    break
                if y[0] == "relog":
                    logged_in = False
                    continue
                if y[0] == "stop":
                    break
                m = self.run_mining_once()
                if self.stop_event.is_set():
                    break
                if m[0] == "relog":
                    logged_in = False
                    continue
                if m[0] == "stop":
                    break
                if not self._sleep_interruptible(random.randint(30, 60)):
                    break
        finally:
            self.running = False
            if self.phase != "blocked":
                self._set_phase("stopped")

    def _health_issues(self):
        """(health, issues) Kronaz: captcha blocked + task
        blocked/failed + menunggu PIN (butuh aksi user) + menunggu
        WARYONO_API_KEY (butuh isi key). Letters/Jobs TIDAK masuk
        issues — keduanya unsupported yang diketahui, bukan error."""
        issues = []
        if self.blocked_reason:
            issues.append({
                "task": self.blocked_task or "kronaz-login",
                "outcome": "blocked",
                "detail": self.blocked_reason,
                "time": self.blocked_at or "",
            })
        if self.phase == "waiting_for_pin":
            issues.append({
                "task": "kronaz-login",
                "outcome": "waiting_for_pin",
                "detail": "Login Kronaz butuh kode PIN dari email — "
                          "kirim lewat /status atau POST /kronaz/control "
                          "(action pin).",
                "time": self.pin_requested_at or "",
            })
        if self.waiting_reason:
            issues.append({
                "task": "kronaz-crane",
                "outcome": "waiting",
                "detail": self.waiting_reason,
                "time": "",
            })
        for tid in self.KRONAZ_TASK_ORDER:
            info = self.last_tasks.get(tid)
            if info and info.get("outcome") in ("blocked", "failed"):
                issues.append({
                    "task": f"kronaz-{tid}",
                    "outcome": info["outcome"],
                    "detail": info.get("detail", ""),
                    "time": info.get("time", ""),
                })
        return ("degraded" if issues else "ok", issues)

    def snapshot(self):
        with self.lock:
            health, issues = self._health_issues()
            tasks = {}
            # mining_claim bukan langkah siklus sendiri (jalan di dalam
            # run_mining_once) tapi dilaporkan sebagai baris tasks
            # sendiri supaya status klaim langsung ke saldo terlihat
            # eksplisit di JSON + /status.
            for tid in self.KRONAZ_TASK_ORDER + ("mining_claim",):
                info = dict(self.last_tasks.get(tid) or {})
                info.update(self._task_stats(tid))
                if not self.last_tasks.get(tid):
                    info.setdefault("outcome", "-")
                    info.setdefault("detail", "Belum jalan")
                    info.setdefault("time", "-")
                tasks[tid] = info
            return {
                "enabled": self.enabled,
                "running": self.running,
                "status": self.phase,
                "configured": self.configured,
                "username": self.username_masked,
                "balance_rub": self.balance,
                "total_verified_claims": self.total_verified_claims,
                "total_verified_rub": round(self.total_verified_rub, 4),
                "verified_last_24h_rub": round(self.verified_last_24h(), 4),
                "total_failed": self.total_failed,
                "consecutive_fails": self.consecutive_fails,
                "backoff_cycle": self.backoff_cycle,
                "backoff_until": self.backoff_until,
                "last_claim": self.last_claim,
                "recent_log": list(self.log_lines)[-15:],
                "health": health,
                "issues": issues,
                "tasks": tasks,
                "unsupported": dict(self.KRONAZ_UNSUPPORTED),
                "blocked_reason": self.blocked_reason,
                "blocked_task": self.blocked_task,
                "waiting_reason": self.waiting_reason,
                "pin_error": self.pin_error,
            }


# --------------------------------------------------------------------------
# Engine SeoFast (v4.3) — thread latar KEEMPAT, independen dari thread
# Satoshion, Aviso, dan Kronaz. Satu siklus: login -> Surfing -> Surat
# -> Transitions -> YouTube -> jeda 30-60 detik -> ulang. Daftar
# tugas dibaca dari halaman kerja (/work_surfing, /work_mails,
# /work_youtube) tiap siklus. Gagal satu jenis TIDAK menghentikan
# jenis lain dan TIDAK menambah consecutive_fails utama (hanya login
# yang dihitung — backoff 5 gagal beruntun tetap berlaku). Tantangan
# Yandex SmartCaptcha -> BLOCKED dengan alasan spesifik (Waryono
# tidak bisa solve SmartCaptcha — jangan ditebak). Default STOPPED
# (SEOFAST_ENABLED=0); start/stop lewat request_start/stop.
# TIDAK ADA alur PIN di SeoFast — login tidak memakai PIN.
# --------------------------------------------------------------------------


class SeoFastEngine:
    SEOFAST_TASK_ORDER = ("surfing", "mails", "transitions", "youtube")
    # Alasan unsupported — tampil di JSON + /status, BUKAN issues
    # (keterbatasan yang diketahui, bukan error yang harus diperbaiki).
    SEOFAST_UNSUPPORTED = {
        "tests": ("Tidak didukung — harus baca soal lalu jawab "
                  "dengan benar (POST ajax/ajax_tests.php sf="
                  "test_interval lalu jawab); otomasi butuh pemahaman "
                  "bacaan (non-deterministik)."),
        "tasks": ("Tidak didukung — tiap tugas = kerja manual berbeda "
                  "di situs advertiser + laporan + screenshot bukti + "
                  "review manusia oleh advertiser; tidak ada jalan "
                  "HTTP deterministik."),
        "social": ("Tidak didukung — VK/Telegram/TikTok/Twitter: "
                   "aksinya (subscribe/like/repost) terjadi di "
                   "jejaring sosial itu sendiri dan server kemungkinan "
                   "memverifikasi via API sosial/akun terhubung — "
                   "klaim HTTP saja kemungkinan gagal tanpa aksi "
                   "nyata."),
    }

    def __init__(self):
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.started_at = time.time()
        self.phase = "stopped"  # stopped|idle|login|running|waiting|backoff|blocked
        self.enabled = Config.seofast_enabled
        self.running = False
        self.configured = Config.seofast_configured()
        self.username_masked = (mask_username(Config.seofast_username)
                                if Config.seofast_username else "-")
        self.balance = None
        self.total_verified_claims = 0
        self.total_verified_rub = 0.0
        self.total_failed = 0
        self.consecutive_fails = 0
        self.backoff_cycle = 0
        self.backoff_until = None
        self.last_claim = None
        self.history = []  # in-memory saja (tidak dicampur history lain)
        self.log_lines = deque(maxlen=MAX_LOG_LINES)
        self.last_tasks = {}  # surfing/mails/transitions/youtube
        self.client = None
        self.thread = None
        self.blocked_reason = None
        self.blocked_at = None
        self.blocked_task = None  # "seofast-login" | "seofast-surfing" | ...
        # Klaim terverifikasi per jenis (surfing/mails/transitions/youtube).
        self.task_counts = {}
        # Dead-task (v4.3.4): "kind:id" -> {kind, task_id, reason,
        # first_seen, first_seen_ts, attempts, miss_cycles}. Task
        # yang start-nya ditolak server (JSON terstruktur
        # {success:false}) dilewati sampai TTL 24 jam atau id hilang
        # dari daftar 3 siklus berturut-turut.
        self.dead_tasks = {}
        # Task mati (baru ditolak / dilewati filter) dalam siklus
        # berjalan — dipakai run_loop untuk jeda panjang (S3).
        self.dead_hits_this_cycle = 0

    # -- log & state ------------------------------------------------------

    def emit(self, text):
        stamp = datetime.now(timezone.utc).astimezone().strftime("%H:%M:%S")
        line = f"{stamp} {text}"
        with self.lock:
            self.log_lines.append(line)
        log.info(text)

    def _set_phase(self, phase):
        with self.lock:
            self.phase = phase

    def _set_balance(self, value):
        with self.lock:
            if value is not None:
                self.balance = value

    def _set_last_task(self, task, outcome, detail, extra=None):
        with self.lock:
            info = {
                "outcome": outcome,
                "detail": detail,
                "time": datetime.now(timezone.utc).astimezone().strftime(
                    "%Y-%m-%d %H:%M:%S"),
            }
            if extra:
                info.update(extra)
            self.last_tasks[task] = info

    def _task_stats(self, task):
        """Ringkasan per jenis untuk JSON: klaim terverifikasi + total
        RUB."""
        counts = self.task_counts.get(task, {})
        return {
            "verified_claims": counts.get("verified", 0),
            "verified_rub": round(counts.get("verified_rub", 0.0), 4),
        }

    def _refresh_config(self):
        """Baca ulang Config (env dibaca saat import; request_start
        memanggil ini supaya test/patch Config ikut berlaku)."""
        self.configured = Config.seofast_configured()
        self.username_masked = (mask_username(Config.seofast_username)
                                if Config.seofast_username else "-")

    # -- start / stop ("mode aman") ---------------------------------------

    def request_start(self):
        """Start manual (POST /seofast/control atau tombol /status).
        -> (ok, pesan)."""
        with self.lock:
            self._refresh_config()
            if not self.configured:
                return (False, "Isi SEOFAST_USERNAME dan SEOFAST_PASSWORD "
                               "di Environment Variables Railway dulu, "
                               "lalu tekan Start lagi.")
            if self.thread is not None and self.thread.is_alive():
                return (True, "Engine SeoFast sudah jalan.")
            self.enabled = True
            self.blocked_reason = None
            self.blocked_at = None
            self.blocked_task = None
            self.stop_event.clear()
            self.thread = threading.Thread(target=self.run_loop,
                                           daemon=True, name="seofast-loop")
            self.thread.start()
            return (True, "Engine SeoFast dimulai.")

    def request_stop(self):
        """Stop manual. Task yang sedang jalan diselesaikan dulu sampai
        titik cek berikutnya; thread keluar sendiri. -> (True, pesan)."""
        with self.lock:
            self.enabled = False
            self.stop_event.set()
            return (True, "Engine SeoFast dihentikan.")

    def start(self):
        """Jalur boot (SEOFAST_ENABLED=1). Tidak jalan kalau kredensial
        kosong — phase idle + pesan, bukan crash."""
        if not self.enabled:
            return
        ok, msg = self.request_start()
        if not ok:
            self.emit(f"SeoFast: {msg}")
            self._set_phase("idle")

    # -- loop -------------------------------------------------------------

    def _sleep_interruptible(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if self.stop_event.is_set():
                return False
            time.sleep(min(1.0, end - time.time()))
        return not self.stop_event.is_set()

    def _enter_backoff(self, reason):
        delay_min = backoff_delay_min(self.backoff_cycle)
        self.backoff_cycle += 1
        self.consecutive_fails = 0
        self.backoff_until = time.time() + delay_min * 60
        self._set_phase("backoff")
        self.emit(f"SeoFast: gagal {MAX_CONSECUTIVE_FAILS}x beruntun "
                  f"({reason}) — jeda {delay_min} menit, lalu coba lagi "
                  "otomatis. Bukan berhenti total.")
        self._sleep_interruptible(delay_min * 60)
        self.backoff_until = None

    def _enter_blocked(self, reason, task=None):
        """Tantangan yang tidak bisa di-solve (Yandex SmartCaptcha di
        login/daftar/start/klaim): laporkan blocked, loop berhenti.
        TIDAK ditebak / di-solve. User tekan Start lagi setelah
        tantangan di situs selesai. `task` = id task penyebab
        ("seofast-login" / "seofast-surfing" / ...) untuk banner
        /status."""
        self.blocked_reason = reason
        self.blocked_at = (datetime.now(timezone.utc).astimezone()
                           .strftime("%Y-%m-%d %H:%M:%S"))
        self.blocked_task = task or "seofast-login"
        self._set_phase("blocked")
        self.emit(f"SeoFast BLOCKED: {reason}")

    def _make_record(self, task, reported, balance_before, balance_after,
                     verification, raw_status, error):
        return {
            "uuid": f"seofast-{task}-{int(time.time() * 1000)}",
            "timestamp": time.time(),
            "time": datetime.now(timezone.utc).astimezone().strftime(
                "%Y-%m-%d %H:%M:%S"),
            "task": f"seofast-{task}",
            "reported_reward": reported,
            "balance_before": balance_before,
            "balance_after": balance_after,
            "verification": verification,
            "raw_status": raw_status,
            "error": error,
        }

    def _record_task(self, task, reported, balance_before, balance_after,
                     verification, raw_status, error):
        record = self._make_record(task, reported, balance_before,
                                   balance_after, verification, raw_status,
                                   error)
        with self.lock:
            self.history.append(record)
            self.history = self.history[-MAX_HISTORY:]
            self.last_claim = record
            if verification == "VERIFIED":
                self.total_verified_claims += 1
                self.total_verified_rub += reported
                tid = task.split("-")[0]
                counts = self.task_counts.setdefault(
                    tid, {"verified": 0, "verified_rub": 0.0})
                counts["verified"] += 1
                counts["verified_rub"] += reported
            elif verification == "FAILED":
                self.total_failed += 1
        return record

    def verified_last_24h(self):
        cutoff = time.time() - 24 * 3600
        with self.lock:
            return sum(
                h.get("reported_reward", 0.0)
                for h in self.history
                if h.get("verification") == "VERIFIED"
                and h.get("timestamp", 0) >= cutoff
            )

    def login_once(self):
        """-> ("ok", html_home) | ("captcha", alasan) | ("err", alasan)."""
        self._set_phase("login")
        self.emit("Login ke SeoFast...")
        kind, payload = self.client.ensure_login(
            Config.seofast_username, Config.seofast_password)
        if kind == "ok":
            self.emit("Login SeoFast berhasil!")
            return ("ok", payload)
        if kind == "captcha":
            return ("captcha", payload)
        self.emit(f"Login SeoFast gagal: {payload}")
        return ("err", payload)

    def _verify_balance_after(self, balance_before, reported):
        """Saldo sesudah task + baca-ulang kalau bacaan pertama basi
        (lihat reread_balance_after). GET / baru tiap
        bacaan (v4.3.7 — bukan lagi POST infoall.php). -> balance_after (atau None)."""
        balance_after, rereads = reread_balance_after(
            self.client.fetch_balance, balance_before, reported,
            self._sleep_interruptible)
        self._set_balance(balance_after)
        if rereads:
            self.emit(f"Saldo sesudah klaim dibaca ulang {rereads}x "
                      "(bacaan pertama belum menunjukkan delta).")
        return balance_after

    def _verify_and_record(self, task, label, reported, balance_before):
        """Verifikasi delta saldo sesudah task + catat record.
        -> ("verified", detail) | ("unverified", detail). reported
        boleh None (tidak ada angka laporan — delta sendiri jadi
        angka, seperti verify_task_reward)."""
        balance_after = self._verify_balance_after(balance_before,
                                                   reported)
        ver_reported, ver = verify_task_reward(
            reported, balance_before, balance_after)
        if ver == "VERIFIED":
            self._record_task(task, ver_reported, balance_before,
                              balance_after, ver,
                              f"{task}: {label} +{ver_reported} RUB", None)
            self.emit(f"SeoFast {label}: VERIFIED +{ver_reported} RUB.")
            return ("verified", f"+{ver_reported} RUB")
        self._record_task(task, ver_reported, balance_before,
                          balance_after, ver,
                          f"{task}: {label} {ver}", None)
        return ("unverified",
                f"{label}: reward tidak terverifikasi ({ver})")

    # -- dead-task (v4.3.4) ------------------------------------------------
    # Akar masalah (8 Des 2026): task yang start-nya ditolak server
    # (JSON terstruktur {success:false, error:true}, mis. Surfing
    # #335388 "Что-то пошло не так [1]") dicoba lagi tiap siklus
    # selamanya — daftar di-fetch ulang segar tiap siklus, hasil
    # "failed" diabaikan run_loop, backoff tidak pernah terpicu
    # (gagal per-task tidak menambah consecutive_fails), dan tiap
    # retry membakar satu bacaan saldo yang pasti gagal
    # (fetch_balance() sebelum start). Solusi: tandai MATI saat
    # penolakan terstruktur pertama, lewati dari daftar.

    @staticmethod
    def _dead_key(kind, task_id):
        return f"{kind}:{task_id}"

    def _mark_dead_task(self, kind, task_id, reason):
        """Catat task MATI (start ditolak server). -> entri dict.
        attempts naik tiap penolakan baru; first_seen TIDAK berubah
        (TTL 24 jam dihitung dari penolakan pertama)."""
        key = self._dead_key(kind, str(task_id))
        now = time.time()
        with self.lock:
            entry = self.dead_tasks.get(key)
            if entry is None:
                entry = {
                    "kind": kind,
                    "task_id": str(task_id),
                    "reason": (reason or "")[:200],
                    "first_seen": datetime.now(timezone.utc).astimezone().strftime(
                        "%Y-%m-%d %H:%M:%S"),
                    "first_seen_ts": now,
                    "attempts": 0,
                    "miss_cycles": 0,
                }
                self.dead_tasks[key] = entry
            entry["attempts"] += 1
            entry["reason"] = (reason or "")[:200]
            self.dead_hits_this_cycle += 1
        self.emit(f"SeoFast {kind} #{task_id}: start ditolak server — "
                  f"task MATI, dilewati sampai TTL/miss habis "
                  f"(alasan: {reason}).")
        return entry

    def _filter_dead_tasks(self, kind, tasks):
        """Buang task mati dari daftar + prune entri kedaluwarsa.
        Entri dihapus kalau id hilang dari daftar 3 siklus
        berturut-turut (miss_cycles) ATAU TTL 24 jam habis.
        -> (live_tasks, n_skipped_dead)."""
        now = time.time()
        with self.lock:
            current = {str(t.get("id")) for t in (tasks or [])}
            for key in [k for k, e in self.dead_tasks.items()
                        if e["kind"] == kind]:
                entry = self.dead_tasks[key]
                if entry["task_id"] in current:
                    entry["miss_cycles"] = 0
                else:
                    entry["miss_cycles"] += 1
                if (entry["miss_cycles"]
                        >= SEOFAST_DEAD_TASK_MISS_CYCLES
                        or now - entry["first_seen_ts"]
                        >= SEOFAST_DEAD_TASK_TTL_S):
                    del self.dead_tasks[key]
            live = [t for t in (tasks or [])
                    if self._dead_key(kind, t.get("id"))
                    not in self.dead_tasks]
            skipped = len(tasks or []) - len(live)
            if skipped:
                self.dead_hits_this_cycle += skipped
        return live, skipped

    def _run_surf_view(self, task):
        """Satu view Surfing (head.js: start_surfing_go +
        start_surfing_result): start -> GET URL advertiser -> tunggu
        timer 10-60 detik -> verifikasi delta saldo. TIDAK ADA
        endpoint klaim (test_pay DICOMMENT-OUT di frontend) — kredit
        kemungkinan server-side saat visit; kalau tidak ada kredit,
        laporkan belum terverifikasi, BUKAN sukses.
        -> (True, detail) | (False, "relog" | "stop" | "captcha" |
        alasan)."""
        tid = task["id"]
        balance_before = self.client.fetch_balance()
        self._set_balance(balance_before)
        kind, url = self.client.surfing_start(tid)
        if kind == "captcha":
            return (False, "captcha")
        if kind == "rejected":
            # Penolakan terstruktur server -> task MATI (v4.3.4).
            self._mark_dead_task("surfing", tid, url)
            return (False, f"dead: start ditolak server ({url})")
        if kind != "ok":
            return (False, f"start gagal: {url}")
        if not self.client.open_url(url):
            self.emit(f"Surfing #{tid}: URL advertiser gagal dimuat "
                      "(server bisa menolak kredit) — tetap coba.")
        timer = min(max(int(task.get("timer_s")
                            or SEOFAST_SURF_TIMER_MAX_S),
                        SEOFAST_SURF_TIMER_MIN_S),
                    SEOFAST_SURF_TIMER_MAX_S)
        if not self._sleep_interruptible(timer):
            return (False, "stop")
        ok, detail = self._verify_and_record(
            "surfing", f"Surfing #{tid}", task.get("price_rub"),
            balance_before)
        return (ok == "verified", detail)

    def run_surfing_once(self, lists):
        """Satu putaran Surfing: tiap task di daftar view+verifikasi.
        Gagal satu task TIDAK menghentikan task lain. Task MATI
        (start ditolak server) difilter sebelum loop (v4.3.4).
        -> ("ok", n) | ("empty", 0) | ("failed", alasan)
        | ("captcha", alasan) | ("stop", 0). "empty" juga dipakai
        kalau SEMUA task mati (ditolak server) — bukan "failed",
        supaya tidak menambah noise tiap siklus."""
        tasks = (lists or {}).get("surfing") or []
        if not tasks:
            self._set_last_task("surfing", "empty",
                                "Surfing: tidak ada task tersedia.",
                                self._task_stats("surfing"))
            return ("empty", 0)
        live, skipped_dead = self._filter_dead_tasks("surfing", tasks)
        if not live:
            detail = ("Surfing: semua task ditolak server "
                      f"({skipped_dead} task mati dilewati).")
            self._set_last_task("surfing", "empty", detail,
                                self._task_stats("surfing"))
            return ("empty", 0)
        verified = 0
        failed = 0
        dead = skipped_dead
        for task in live:
            if self.stop_event.is_set():
                return ("stop", 0)
            ok, detail = self._run_surf_view(task)
            if ok:
                verified += 1
            elif detail == "captcha":
                return ("captcha", "Surfing: tantangan captcha")
            elif detail == "stop":
                return ("stop", 0)
            elif detail.startswith("dead:"):
                dead += 1
                self.emit(f"Surfing #{task['id']}: {detail}.")
            else:
                failed += 1
                self.emit(f"Surfing #{task['id']}: gagal ({detail}).")
        if verified:
            detail = (f"Surfing: {verified} task terverifikasi"
                      + (f", {failed} gagal" if failed else "")
                      + (f", {dead} task mati" if dead else ""))
            self._set_last_task("surfing", "ok", detail,
                                self._task_stats("surfing"))
            return ("ok", verified)
        if dead and not failed:
            detail = (f"Surfing: semua task ditolak server "
                      f"({dead} task mati).")
            self._set_last_task("surfing", "empty", detail,
                                self._task_stats("surfing"))
            return ("empty", 0)
        detail = (f"Surfing: {failed} task gagal, tidak ada yang "
                  "terverifikasi."
                  + (f" {dead} task mati." if dead else ""))
        self._set_last_task("surfing", "failed", detail,
                            self._task_stats("surfing"))
        return ("failed", detail)

    def _run_mail_view(self, task):
        """Satu Surat (head.js: start_mails_go): start -> tunggu
        sebentar -> verifikasi delta saldo. TIDAK ADA panggilan
        klaim (frontend hanya tampil "Спасибо за просмотр") — kredit
        tampaknya saat baca.
        -> (True, detail) | (False, "captcha" | alasan)."""
        tid = task["id"]
        balance_before = self.client.fetch_balance()
        self._set_balance(balance_before)
        kind, url = self.client.mails_start(tid)
        if kind == "captcha":
            return (False, "captcha")
        if kind == "rejected":
            self._mark_dead_task("mails", tid, url)
            return (False, f"dead: start ditolak server ({url})")
        if kind != "ok":
            return (False, f"start gagal: {url}")
        if url:
            self.client.open_url(url)
        if not self._sleep_interruptible(SEOFAST_MAILS_WAIT_S):
            return (False, "stop")
        ok, detail = self._verify_and_record(
            "mails", f"Surat #{tid}", task.get("price_rub"),
            balance_before)
        return (ok == "verified", detail)

    def run_mails_once(self, lists):
        """Satu putaran Surat. Task MATI (start ditolak server)
        difilter sebelum loop (v4.3.4).
        -> ("ok", n) | ("empty", 0) | ("failed", alasan)
        | ("captcha", alasan) | ("stop", 0). "empty" juga dipakai
        kalau SEMUA surat mati (ditolak server) — bukan "failed"."""
        tasks = (lists or {}).get("mails") or []
        if not tasks:
            self._set_last_task("mails", "empty",
                                "Surat: tidak ada surat tersedia.",
                                self._task_stats("mails"))
            return ("empty", 0)
        live, skipped_dead = self._filter_dead_tasks("mails", tasks)
        if not live:
            detail = ("Surat: semua task ditolak server "
                      f"({skipped_dead} task mati dilewati).")
            self._set_last_task("mails", "empty", detail,
                                self._task_stats("mails"))
            return ("empty", 0)
        verified = 0
        failed = 0
        dead = skipped_dead
        for task in live:
            if self.stop_event.is_set():
                return ("stop", 0)
            ok, detail = self._run_mail_view(task)
            if ok:
                verified += 1
            elif detail == "captcha":
                return ("captcha", "Surat: tantangan captcha")
            elif detail == "stop":
                return ("stop", 0)
            elif detail.startswith("dead:"):
                dead += 1
                self.emit(f"Surat #{task['id']}: {detail}.")
            else:
                failed += 1
                self.emit(f"Surat #{task['id']}: gagal ({detail}).")
        if verified:
            detail = (f"Surat: {verified} surat terverifikasi"
                      + (f", {failed} gagal" if failed else "")
                      + (f", {dead} task mati" if dead else ""))
            self._set_last_task("mails", "ok", detail,
                                self._task_stats("mails"))
            return ("ok", verified)
        if dead and not failed:
            detail = (f"Surat: semua task ditolak server "
                      f"({dead} task mati).")
            self._set_last_task("mails", "empty", detail,
                                self._task_stats("mails"))
            return ("empty", 0)
        detail = (f"Surat: {failed} surat gagal, tidak ada yang "
                  "terverifikasi."
                  + (f" {dead} task mati." if dead else ""))
        self._set_last_task("mails", "failed", detail,
                            self._task_stats("mails"))
        return ("failed", detail)

    def _run_transitions_view(self, task):
        """Satu Transitions (head.js: start_transitions +
        start_transitions_result): start -> GET URL -> tunggu timer
        -> klaim test_pay (data=='0' = dibayar) -> verifikasi delta.
        -> (True, detail) | (False, "captcha" | "stop" | alasan)."""
        tid = task["id"]
        balance_before = self.client.fetch_balance()
        self._set_balance(balance_before)
        kind, url = self.client.transitions_start(tid)
        if kind == "captcha":
            return (False, "captcha")
        if kind == "rejected":
            self._mark_dead_task("transitions", tid, url)
            return (False, f"dead: start ditolak server ({url})")
        if kind != "ok":
            return (False, f"start gagal: {url}")
        if not self.client.open_url(url):
            self.emit(f"Transitions #{tid}: URL gagal dimuat — "
                      "tetap coba.")
        timer = min(max(int(task.get("timer_s")
                            or SEOFAST_SURF_TIMER_MAX_S),
                        SEOFAST_SURF_TIMER_MIN_S),
                    SEOFAST_SURF_TIMER_MAX_S)
        if not self._sleep_interruptible(timer):
            return (False, "stop")
        kind, payload = self.client.transitions_claim(tid)
        if kind == "captcha":
            return (False, "captcha")
        if kind == "err":
            return (False, f"klaim gagal: {payload}")
        if kind == "not_paid":
            self._record_task("transitions", 0.0, balance_before, None,
                              "FAILED",
                              f"transitions: klaim ditolak ({payload})",
                              f"klaim Transitions ditolak: {payload}")
            return (False, f"klaim ditolak ({payload})")
        # paid (data == '0') — tetap verifikasi via delta saldo.
        ok, detail = self._verify_and_record(
            "transitions", f"Transitions #{tid}", task.get("price_rub"),
            balance_before)
        return (ok == "verified", detail)

    def run_transitions_once(self, lists):
        """Satu putaran Transitions. Task MATI (start ditolak server)
        difilter sebelum loop (v4.3.4).
        -> ("ok", n) | ("empty", 0) | ("failed", alasan)
        | ("captcha", alasan) | ("stop", 0). "empty" juga dipakai
        kalau SEMUA task mati (ditolak server) — bukan "failed"."""
        tasks = (lists or {}).get("transitions") or []
        if not tasks:
            self._set_last_task("transitions", "empty",
                                "Transitions: tidak ada task tersedia.",
                                self._task_stats("transitions"))
            return ("empty", 0)
        live, skipped_dead = self._filter_dead_tasks("transitions", tasks)
        if not live:
            detail = ("Transitions: semua task ditolak server "
                      f"({skipped_dead} task mati dilewati).")
            self._set_last_task("transitions", "empty", detail,
                                self._task_stats("transitions"))
            return ("empty", 0)
        verified = 0
        failed = 0
        dead = skipped_dead
        for task in live:
            if self.stop_event.is_set():
                return ("stop", 0)
            ok, detail = self._run_transitions_view(task)
            if ok:
                verified += 1
            elif detail == "captcha":
                return ("captcha", "Transitions: tantangan captcha")
            elif detail == "stop":
                return ("stop", 0)
            elif detail.startswith("dead:"):
                dead += 1
                self.emit(f"Transitions #{task['id']}: {detail}.")
            else:
                failed += 1
                self.emit(f"Transitions #{task['id']}: gagal ({detail}).")
        if verified:
            detail = (f"Transitions: {verified} task terverifikasi"
                      + (f", {failed} gagal" if failed else "")
                      + (f", {dead} task mati" if dead else ""))
            self._set_last_task("transitions", "ok", detail,
                                self._task_stats("transitions"))
            return ("ok", verified)
        if dead and not failed:
            detail = (f"Transitions: semua task ditolak server "
                      f"({dead} task mati).")
            self._set_last_task("transitions", "empty", detail,
                                self._task_stats("transitions"))
            return ("empty", 0)
        detail = (f"Transitions: {failed} task gagal, tidak ada yang "
                  "terverifikasi."
                  + (f" {dead} task mati." if dead else ""))
        self._set_last_task("transitions", "failed", detail,
                            self._task_stats("transitions"))
        return ("failed", detail)

    def _run_youtube_view(self, task):
        """Satu view YouTube (work_jump_youtube.js: func_js['go-jump']
        + func_js['start_jump']): start -> GET r.url -> tunggu timer
        -> klaim {hash} -> verifikasi delta saldo.
        -> (True, detail) | (False, "captcha" | "stop" | alasan)."""
        tid = task["id"]
        balance_before = self.client.fetch_balance()
        self._set_balance(balance_before)
        kind, payload = self.client.youtube_start(
            tid, task.get("hash") or "", task.get("type_viev") or "")
        if kind == "captcha":
            return (False, "captcha")
        if kind == "rejected":
            self._mark_dead_task("youtube", tid, payload)
            return (False, f"dead: start ditolak server ({payload})")
        if kind != "ok":
            return (False, f"start gagal: {payload}")
        url, claim_hash = payload
        if not self.client.open_url(url):
            self.emit(f"YouTube #{tid}: URL video gagal dimuat — "
                      "tetap coba.")
        timer = int(task.get("time_s") or 30)
        if not self._sleep_interruptible(timer):
            return (False, "stop")
        kind, payload = self.client.youtube_claim(claim_hash)
        if kind == "captcha":
            return (False, "captcha")
        if kind == "err":
            return (False, f"klaim gagal: {payload}")
        if kind == "not_paid":
            self._record_task("youtube", 0.0, balance_before, None,
                              "FAILED",
                              f"youtube: klaim ditolak ({payload})",
                              f"klaim YouTube ditolak: {payload}")
            return (False, f"klaim ditolak ({payload})")
        ok, detail = self._verify_and_record(
            "youtube", f"YouTube #{tid}", task.get("price_rub"),
            balance_before)
        return (ok == "verified", detail)

    def run_youtube_once(self, lists):
        """Satu putaran YouTube. Task MATI (start ditolak server)
        difilter sebelum loop (v4.3.4).
        -> ("ok", n) | ("empty", 0) | ("failed", alasan)
        | ("captcha", alasan) | ("stop", 0). "empty" juga dipakai
        kalau SEMUA video mati (ditolak server) — bukan "failed"."""
        tasks = (lists or {}).get("youtube") or []
        if not tasks:
            self._set_last_task("youtube", "empty",
                                "YouTube: tidak ada video tersedia.",
                                self._task_stats("youtube"))
            return ("empty", 0)
        live, skipped_dead = self._filter_dead_tasks("youtube", tasks)
        if not live:
            detail = ("YouTube: semua task ditolak server "
                      f"({skipped_dead} task mati dilewati).")
            self._set_last_task("youtube", "empty", detail,
                                self._task_stats("youtube"))
            return ("empty", 0)
        verified = 0
        failed = 0
        dead = skipped_dead
        for task in live:
            if self.stop_event.is_set():
                return ("stop", 0)
            ok, detail = self._run_youtube_view(task)
            if ok:
                verified += 1
            elif detail == "captcha":
                return ("captcha", "YouTube: tantangan captcha")
            elif detail == "stop":
                return ("stop", 0)
            elif detail.startswith("dead:"):
                dead += 1
                self.emit(f"YouTube #{task['id']}: {detail}.")
            else:
                failed += 1
                self.emit(f"YouTube #{task['id']}: gagal ({detail}).")
        if verified:
            detail = (f"YouTube: {verified} video terverifikasi"
                      + (f", {failed} gagal" if failed else "")
                      + (f", {dead} task mati" if dead else ""))
            self._set_last_task("youtube", "ok", detail,
                                self._task_stats("youtube"))
            return ("ok", verified)
        if dead and not failed:
            detail = (f"YouTube: semua task ditolak server "
                      f"({dead} task mati).")
            self._set_last_task("youtube", "empty", detail,
                                self._task_stats("youtube"))
            return ("empty", 0)
        detail = (f"YouTube: {failed} video gagal, tidak ada yang "
                  "terverifikasi."
                  + (f" {dead} task mati." if dead else ""))
        self._set_last_task("youtube", "failed", detail,
                            self._task_stats("youtube"))
        return ("failed", detail)

    def run_loop(self):
        """Loop utama SeoFast. Berjalan sampai stop / proses mati.
        Satu siklus: baca daftar kerja -> Surfing -> Surat ->
        Transitions -> YouTube -> jeda 30-60 detik -> ulang. Sesi
        mati -> login ulang. Captcha (Yandex SmartCaptcha) ->
        BLOCKED, loop berhenti (bukan spam). Gagal satu jenis TIDAK
        menambah consecutive_fails utama (hanya login yang
        dihitung). Pass tanpa verifikasi SAMA SEKALI + ada task mati
        (v4.3.4) -> jeda 10 menit, bukan 30-60 detik — supaya task
        yang ditolak server tidak diputar tanpa akhir."""
        self._refresh_config()
        if not self.configured:
            self._set_phase("idle")
            self.emit("SeoFast idle: isi SEOFAST_USERNAME dan "
                      "SEOFAST_PASSWORD di Environment Variables "
                      "Railway, lalu tekan Start.")
            return
        self.client = SeoFastClient(self.emit)
        self.running = True
        self._set_phase("running")
        self.emit(f"Engine SeoFast dimulai (username: "
                  f"{self.username_masked}).")
        logged_in = False
        try:
            while not self.stop_event.is_set():
                if not logged_in:
                    kind, payload = self.login_once()
                    if kind == "captcha":
                        self._enter_blocked(payload,
                                            task="seofast-login")
                        return
                    if kind != "ok":
                        self.consecutive_fails += 1
                        if (self.consecutive_fails
                                >= MAX_CONSECUTIVE_FAILS):
                            self._enter_backoff("login SeoFast gagal")
                            continue
                        self.emit("Login SeoFast gagal, mencoba ulang "
                                  "dalam 10 detik...")
                        if not self._sleep_interruptible(
                                LOGIN_FAIL_DELAY_S):
                            break
                        continue
                    self.consecutive_fails = 0
                    logged_in = True
                    self._set_phase("running")
                    bal = self.client.fetch_balance(payload)
                    self._set_balance(bal)
                    if bal is not None:
                        self.emit(f"Saldo SeoFast saat ini: {bal} RUB")
                    else:
                        self.emit("Saldo SeoFast tidak terbaca setelah "
                                  "login (parse HTML homepage) — klaim tetap "
                                  "jalan tapi TIDAK BISA terverifikasi "
                                  "(UNVERIFIED) sampai saldo terbaca.")

                lists, err = self.client.fetch_work_lists()
                if self.stop_event.is_set():
                    break
                if err == "relog":
                    logged_in = False
                    continue
                if err is not None:
                    self.emit(f"SeoFast: daftar kerja gagal dibaca "
                              f"({err}) — jeda 60 detik.")
                    if not self._sleep_interruptible(60):
                        break
                    continue

                self.dead_hits_this_cycle = 0
                results = []
                for runner, task_id in (
                        (self.run_surfing_once, "seofast-surfing"),
                        (self.run_mails_once, "seofast-mails"),
                        (self.run_transitions_once, "seofast-transitions"),
                        (self.run_youtube_once, "seofast-youtube")):
                    if self.stop_event.is_set():
                        break
                    result = runner(lists)
                    results.append(result)
                    if result[0] == "captcha":
                        self._enter_blocked(
                            f"{result[1]} — Yandex SmartCaptcha tidak "
                            "bisa di-solve Waryono (hanya Turnstile/"
                            "hCaptcha).",
                            task=task_id)
                        return
                    if result[0] == "stop":
                        break
                if self.stop_event.is_set():
                    break
                # S3 (v4.3.4): pass tanpa verifikasi + task mati ->
                # jeda panjang (10 menit), bukan 30-60 detik.
                any_verified = any(r[0] == "ok" for r in results)
                if not any_verified and self.dead_hits_this_cycle:
                    self.emit(
                        "SeoFast: pass tanpa verifikasi + "
                        f"{self.dead_hits_this_cycle} task mati — jeda "
                        f"{SEOFAST_DEAD_PASS_SLEEP_S // 60} menit "
                        "sebelum siklus berikut.")
                    if not self._sleep_interruptible(
                            SEOFAST_DEAD_PASS_SLEEP_S):
                        break
                elif not self._sleep_interruptible(random.randint(30, 60)):
                    break
        finally:
            self.running = False
            if self.phase != "blocked":
                self._set_phase("stopped")
            self.emit("Engine SeoFast dihentikan.")

    def _health_issues(self):
        """(health, issues) SeoFast: captcha blocked + task
        blocked/failed. Tests/Tasks/Sosial TIDAK masuk issues —
        ketiganya unsupported yang diketahui, bukan error."""
        issues = []
        if self.blocked_reason:
            issues.append({
                "task": self.blocked_task or "seofast-login",
                "outcome": "blocked",
                "detail": self.blocked_reason,
                "time": self.blocked_at or "",
            })
        for tid in self.SEOFAST_TASK_ORDER:
            info = self.last_tasks.get(tid)
            if info and info.get("outcome") in ("blocked", "failed"):
                issues.append({
                    "task": f"seofast-{tid}",
                    "outcome": info["outcome"],
                    "detail": info.get("detail", ""),
                    "time": info.get("time", ""),
                })
        # Dead-task (v4.3.4): tiap task mati = satu issue dengan
        # first_seen (waktu penolakan pertama server).
        for key in sorted(self.dead_tasks):
            entry = self.dead_tasks[key]
            issues.append({
                "task": f"seofast-{entry['kind']}",
                "outcome": "dead",
                "detail": (f"Task #{entry['task_id']} ditolak server "
                           f"({entry['reason']}) — dilewati; percobaan "
                           f"ditolak: {entry['attempts']}."),
                "time": entry["first_seen"],
            })
        return ("degraded" if issues else "ok", issues)

    def snapshot(self):
        with self.lock:
            health, issues = self._health_issues()
            tasks = {}
            for tid in self.SEOFAST_TASK_ORDER:
                info = dict(self.last_tasks.get(tid) or {})
                info.update(self._task_stats(tid))
                if not self.last_tasks.get(tid):
                    info.setdefault("outcome", "-")
                    info.setdefault("detail", "Belum jalan")
                    info.setdefault("time", "-")
                tasks[tid] = info
            return {
                "enabled": self.enabled,
                "running": self.running,
                "status": self.phase,
                "configured": self.configured,
                "username": self.username_masked,
                "balance_rub": self.balance,
                "total_verified_claims": self.total_verified_claims,
                "total_verified_rub": round(self.total_verified_rub, 4),
                "verified_last_24h_rub": round(self.verified_last_24h(), 4),
                "total_failed": self.total_failed,
                "consecutive_fails": self.consecutive_fails,
                "dead_tasks": {
                    k: {kk: vv for kk, vv in v.items()
                        if kk != "first_seen_ts"}
                    for k, v in self.dead_tasks.items()},
                "backoff_cycle": self.backoff_cycle,
                "backoff_until": self.backoff_until,
                "last_claim": self.last_claim,
                "recent_log": list(self.log_lines)[-15:],
                "health": health,
                "issues": issues,
                "tasks": tasks,
                "unsupported": dict(self.SEOFAST_UNSUPPORTED),
                "blocked_reason": self.blocked_reason,
                "blocked_task": self.blocked_task,
            }


class WmrfastEngine:
    WMRFAST_TASK_ORDER = ("youtube", "website")
    # Alasan unsupported — tampil di JSON + /status, BUKAN issues
    # (keterbatasan yang diketahui, bukan error yang harus diperbaiki).
    WMRFAST_UNSUPPORTED = {
        "withdraw": ("Tidak didukung — script bot.py tidak punya "
                     "withdraw; withdraw tetap manual lewat situs "
                     "wmrfast.com."),
        "referral": ("Link pendaftaran (?r=2367798) dikunjungi "
                     "sebelum setiap login, tapi atribusi server "
                     "tidak bisa diverifikasi dari client; referral "
                     "hanya berlaku untuk akun baru yang daftar lewat "
                     "link — akun lama tidak bisa diubah."),
    }

    def __init__(self):
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.started_at = time.time()
        self.phase = "stopped"  # stopped|idle|login|running|backoff|blocked
        self.enabled = Config.wmrfast_enabled
        self.running = False
        self.configured = Config.wmrfast_configured()
        self.username_masked = (mask_username(Config.wmrfast_username)
                                if Config.wmrfast_username else "-")
        self.balance = None
        self.total_verified_claims = 0
        self.total_verified_rub = 0.0
        self.total_failed = 0
        self.consecutive_fails = 0
        self.backoff_cycle = 0
        self.backoff_until = None
        self.last_claim = None
        self.history = []  # in-memory saja (tidak dicampur history lain)
        self.log_lines = deque(maxlen=MAX_LOG_LINES)
        self.last_tasks = {}  # youtube/website
        self.client = None
        self.thread = None
        self.blocked_reason = None
        self.blocked_at = None
        self.blocked_task = None  # "wmrfast-login" | "wmrfast-youtube" | ...
        # Klaim terverifikasi per jenis (youtube/website).
        self.task_counts = {}

    # -- log & state ------------------------------------------------------

    def emit(self, text):
        stamp = datetime.now(timezone.utc).astimezone().strftime("%H:%M:%S")
        line = f"{stamp} {text}"
        with self.lock:
            self.log_lines.append(line)
        log.info(text)

    def _set_phase(self, phase):
        with self.lock:
            self.phase = phase

    def _set_balance(self, value):
        with self.lock:
            if value is not None:
                self.balance = value

    def _set_last_task(self, task, outcome, detail, extra=None):
        with self.lock:
            info = {
                "outcome": outcome,
                "detail": detail,
                "time": datetime.now(timezone.utc).astimezone().strftime(
                    "%Y-%m-%d %H:%M:%S"),
            }
            if extra:
                info.update(extra)
            self.last_tasks[task] = info

    def _task_stats(self, task):
        """Ringkasan per jenis untuk JSON: klaim terverifikasi + total
        RUB."""
        counts = self.task_counts.get(task, {})
        return {
            "verified_claims": counts.get("verified", 0),
            "verified_rub": round(counts.get("verified_rub", 0.0), 4),
        }

    def _refresh_config(self):
        """Baca ulang Config (env dibaca saat import; request_start
        memanggil ini supaya test/patch Config ikut berlaku)."""
        self.configured = Config.wmrfast_configured()
        self.username_masked = (mask_username(Config.wmrfast_username)
                                if Config.wmrfast_username else "-")

    # -- start / stop ("mode aman") ---------------------------------------

    def request_start(self):
        """Start manual (POST /wmrfast/control atau tombol /status).
        -> (ok, pesan)."""
        with self.lock:
            self._refresh_config()
            if not self.configured:
                return (False, "Isi WMRFAST_USERNAME dan WMRFAST_PASSWORD "
                               "di Environment Variables Railway dulu, "
                               "lalu tekan Start lagi.")
            if self.thread is not None and self.thread.is_alive():
                return (True, "Engine WMRFast sudah jalan.")
            self.enabled = True
            self.blocked_reason = None
            self.blocked_at = None
            self.blocked_task = None
            self.stop_event.clear()
            self.thread = threading.Thread(target=self.run_loop,
                                           daemon=True, name="wmrfast-loop")
            self.thread.start()
            return (True, "Engine WMRFast dimulai.")

    def request_stop(self):
        """Stop manual. Task yang sedang jalan diselesaikan dulu sampai
        titik cek berikutnya; thread keluar sendiri. -> (True, pesan)."""
        with self.lock:
            self.enabled = False
            self.stop_event.set()
            return (True, "Engine WMRFast dihentikan.")

    def start(self):
        """Jalur boot (WMRFAST_ENABLED=1). Tidak jalan kalau kredensial
        kosong — phase idle + pesan, bukan crash."""
        if not self.enabled:
            return
        ok, msg = self.request_start()
        if not ok:
            self.emit(f"WMRFast: {msg}")
            self._set_phase("idle")

    # -- loop -------------------------------------------------------------

    def _sleep_interruptible(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if self.stop_event.is_set():
                return False
            time.sleep(min(1.0, end - time.time()))
        return not self.stop_event.is_set()

    def _enter_backoff(self, reason):
        delay_min = backoff_delay_min(self.backoff_cycle)
        self.backoff_cycle += 1
        self.consecutive_fails = 0
        self.backoff_until = time.time() + delay_min * 60
        self._set_phase("backoff")
        self.emit(f"WMRFast: gagal {MAX_CONSECUTIVE_FAILS}x beruntun "
                  f"({reason}) — jeda {delay_min} menit, lalu coba lagi "
                  "otomatis. Bukan berhenti total.")
        self._sleep_interruptible(delay_min * 60)
        self.backoff_until = None

    def _enter_blocked(self, reason, task=None):
        """Tantangan yang tidak bisa di-solve (captcha angka 5 digit
        di login / OTP email subnet baru): laporkan blocked, loop
        berhenti. TIDAK ditebak / di-solve / di-retry-loop. User
        tekan Start lagi setelah tantangan di situs selesai.
        `task` = id task penyebab ("wmrfast-login" /
        "wmrfast-youtube" / "wmrfast-website") untuk banner
        /status."""
        self.blocked_reason = reason
        self.blocked_at = (datetime.now(timezone.utc).astimezone()
                           .strftime("%Y-%m-%d %H:%M:%S"))
        self.blocked_task = task or "wmrfast-login"
        self._set_phase("blocked")
        self.emit(f"WMRFast BLOCKED: {reason}")

    def _make_record(self, task, reported, balance_before, balance_after,
                     verification, raw_status, error):
        return {
            "uuid": f"wmrfast-{task}-{int(time.time() * 1000)}",
            "timestamp": time.time(),
            "time": datetime.now(timezone.utc).astimezone().strftime(
                "%Y-%m-%d %H:%M:%S"),
            "task": f"wmrfast-{task}",
            "reported_reward": reported,
            "balance_before": balance_before,
            "balance_after": balance_after,
            "verification": verification,
            "raw_status": raw_status,
            "error": error,
        }

    def _record_task(self, task, reported, balance_before, balance_after,
                     verification, raw_status, error):
        record = self._make_record(task, reported, balance_before,
                                   balance_after, verification, raw_status,
                                   error)
        with self.lock:
            self.history.append(record)
            self.history = self.history[-MAX_HISTORY:]
            self.last_claim = record
            if verification == "VERIFIED":
                self.total_verified_claims += 1
                self.total_verified_rub += reported
                tid = task.split("-")[0]
                counts = self.task_counts.setdefault(
                    tid, {"verified": 0, "verified_rub": 0.0})
                counts["verified"] += 1
                counts["verified_rub"] += reported
            elif verification == "FAILED":
                self.total_failed += 1
        return record

    def verified_last_24h(self):
        cutoff = time.time() - 24 * 3600
        with self.lock:
            return sum(
                h.get("reported_reward", 0.0)
                for h in self.history
                if h.get("verification") == "VERIFIED"
                and h.get("timestamp", 0) >= cutoff
            )

    def login_once(self):
        """-> ("ok", html_home) | ("captcha", alasan) | ("otp", alasan)
        | ("probe", alasan) | ("err", alasan)."""
        self._set_phase("login")
        self.emit("Login ke WMRFast...")
        kind, payload = self.client.ensure_login(
            Config.wmrfast_username, Config.wmrfast_password)
        if kind == "ok":
            self.emit("Login WMRFast berhasil!")
            return ("ok", payload)
        if kind in ("captcha", "otp", "probe"):
            return (kind, payload)
        self.emit(f"Login WMRFast gagal: {payload}")
        return ("err", payload)

    def _verify_balance_after(self, balance_before, reported):
        """Saldo sesudah task + baca-ulang kalau bacaan pertama basi
        (lihat reread_balance_after). GET / baru tiap bacaan.
        -> balance_after (atau None)."""
        balance_after, rereads = reread_balance_after(
            self.client.fetch_balance, balance_before, reported,
            self._sleep_interruptible)
        self._set_balance(balance_after)
        if rereads:
            self.emit(f"Saldo sesudah klaim dibaca ulang {rereads}x "
                      "(bacaan pertama belum menunjukkan delta).")
        return balance_after

    def _verify_and_record(self, task, label, reported, balance_before):
        """Verifikasi delta saldo sesudah task + catat record.
        -> ("verified", detail) | ("unverified", detail). reported
        boleh None (tidak ada angka laporan — delta sendiri jadi
        angka, seperti verify_task_reward)."""
        balance_after = self._verify_balance_after(balance_before,
                                                   reported)
        ver_reported, ver = verify_task_reward(
            reported, balance_before, balance_after)
        if ver == "VERIFIED":
            self._record_task(task, ver_reported, balance_before,
                              balance_after, ver,
                              f"{task}: {label} +{ver_reported} RUB", None)
            self.emit(f"WMRFast {label}: VERIFIED +{ver_reported} RUB.")
            return ("verified", f"+{ver_reported} RUB")
        self._record_task(task, ver_reported, balance_before,
                          balance_after, ver,
                          f"{task}: {label} {ver}", None)
        return ("unverified",
                f"{label}: reward tidak terverifikasi ({ver})")

    def _run_youtube_view(self, task):
        """Satu YouTube (bot.py execute_youtube_task): start ->
        tunggu timer x1,3+2 (dibatasi 300 detik) -> klaim
        ajax_vyt132.php -> verifikasi delta saldo. TIDAK ADA nonton
        video nyata (sesuai script).
        -> (True, detail) | (False, "stop" | alasan)."""
        tid = task["task_id"]
        balance_before = self.client.fetch_balance()
        self._set_balance(balance_before)
        kind, start_info = self.client.youtube_start(task)
        if kind != "ok":
            return (False, f"start gagal: {start_info}")
        wait_sec = min(
            int(int(start_info.get("wait_s") or 0)
                * WMRFAST_YT_WAIT_FACTOR) + WMRFAST_YT_WAIT_EXTRA_S,
            WMRFAST_WAIT_MAX_S)
        if not self._sleep_interruptible(wait_sec):
            return (False, "stop")
        kind, payload = self.client.youtube_claim(task, start_info)
        if kind == "err":
            return (False, f"klaim gagal: {payload}")
        if kind == "not_paid":
            self._record_task("youtube", 0.0, balance_before, None,
                              "FAILED",
                              f"youtube: klaim ditolak ({payload})",
                              f"klaim YouTube ditolak: {payload}")
            return (False, f"klaim ditolak ({payload})")
        reported = payload if payload and payload > 0 else task.get("reward")
        ok, detail = self._verify_and_record(
            "youtube", f"YouTube #{tid}", reported, balance_before)
        return (ok == "verified", detail)

    def run_youtube_once(self, lists):
        """Satu putaran YouTube (diurutkan durasi terpendek dulu,
        seperti script). Gagal satu task TIDAK menghentikan task lain.
        -> ("ok", n) | ("empty", 0) | ("failed", alasan)
        | ("stop", 0)."""
        tasks = sorted((lists or {}).get("youtube") or [],
                       key=lambda t: int(t.get("duration") or 0))
        if not tasks:
            self._set_last_task("youtube", "empty",
                                "YouTube: tidak ada video tersedia.",
                                self._task_stats("youtube"))
            return ("empty", 0)
        verified = 0
        failed = 0
        for idx, task in enumerate(tasks):
            if self.stop_event.is_set():
                return ("stop", 0)
            ok, detail = self._run_youtube_view(task)
            if ok:
                verified += 1
            elif detail == "stop":
                return ("stop", 0)
            else:
                failed += 1
                self.emit(f"YouTube #{task['task_id']}: gagal ({detail}).")
            if idx + 1 < len(tasks):
                if not self._sleep_interruptible(random.uniform(
                        WMRFAST_DELAY_BETWEEN_TASKS_MIN_S,
                        WMRFAST_DELAY_BETWEEN_TASKS_MAX_S)):
                    return ("stop", 0)
        if verified:
            detail = (f"YouTube: {verified} video terverifikasi"
                      + (f", {failed} gagal" if failed else ""))
            self._set_last_task("youtube", "ok", detail,
                                self._task_stats("youtube"))
            return ("ok", verified)
        detail = (f"YouTube: {failed} video gagal, tidak ada yang "
                  "terverifikasi.")
        self._set_last_task("youtube", "failed", detail,
                            self._task_stats("youtube"))
        return ("failed", detail)

    def _run_website_view(self, task):
        """Satu Transitions (bot.py execute_website_task): GET
        view_sitesnew.php -> tunggu timer+3 (dibatasi 300 detik) ->
        klaim check_serf_new.php {hash, sid, mt} -> verifikasi
        delta saldo.
        -> (True, detail) | (False, "stop" | alasan)."""
        tid = task["task_id"]
        balance_before = self.client.fetch_balance()
        self._set_balance(balance_before)
        kind, claim_info = self.client.website_start(task)
        if kind != "ok":
            return (False, f"start gagal: {claim_info}")
        wait_sec = min(int(task.get("duration") or 10)
                       + WMRFAST_WEB_WAIT_EXTRA_S, WMRFAST_WAIT_MAX_S)
        if not self._sleep_interruptible(wait_sec):
            return (False, "stop")
        kind, payload = self.client.website_claim(claim_info, wait_sec)
        if kind == "err":
            return (False, f"klaim gagal: {payload}")
        if kind == "not_paid":
            self._record_task("website", 0.0, balance_before, None,
                              "FAILED",
                              f"website: klaim ditolak ({payload})",
                              f"klaim Transitions ditolak: {payload}")
            return (False, f"klaim ditolak ({payload})")
        reported = payload if payload and payload > 0 else task.get("reward")
        ok, detail = self._verify_and_record(
            "website", f"Transitions #{tid}", reported, balance_before)
        return (ok == "verified", detail)

    def run_website_once(self, lists):
        """Satu putaran Transitions ke situs (diurutkan durasi
        terpendek dulu, seperti script).
        -> ("ok", n) | ("empty", 0) | ("failed", alasan)
        | ("stop", 0)."""
        tasks = sorted((lists or {}).get("website") or [],
                       key=lambda t: int(t.get("duration") or 0))
        if not tasks:
            self._set_last_task("website", "empty",
                                "Transitions: tidak ada situs tersedia.",
                                self._task_stats("website"))
            return ("empty", 0)
        verified = 0
        failed = 0
        for idx, task in enumerate(tasks):
            if self.stop_event.is_set():
                return ("stop", 0)
            ok, detail = self._run_website_view(task)
            if ok:
                verified += 1
            elif detail == "stop":
                return ("stop", 0)
            else:
                failed += 1
                self.emit(f"Transitions #{task['task_id']}: gagal "
                          f"({detail}).")
            if idx + 1 < len(tasks):
                if not self._sleep_interruptible(random.uniform(
                        WMRFAST_DELAY_BETWEEN_TASKS_MIN_S,
                        WMRFAST_DELAY_BETWEEN_TASKS_MAX_S)):
                    return ("stop", 0)
        if verified:
            detail = (f"Transitions: {verified} situs terverifikasi"
                      + (f", {failed} gagal" if failed else ""))
            self._set_last_task("website", "ok", detail,
                                self._task_stats("website"))
            return ("ok", verified)
        detail = (f"Transitions: {failed} situs gagal, tidak ada yang "
                  "terverifikasi.")
        self._set_last_task("website", "failed", detail,
                            self._task_stats("website"))
        return ("failed", detail)

    def run_loop(self):
        """Loop utama WMRFast. Berjalan sampai stop / proses mati.
        Satu siklus: login (atau pakai sesi hidup) -> YouTube ->
        Transitions -> cooldown 1-1,5 jam -> ulang. Sesi mati ->
        login ulang. Captcha login / OTP subnet baru -> BLOCKED,
        loop berhenti (bukan spam, bukan retry-loop). Gagal login biasa
        -> backoff setelah 5x beruntun."""
        self._refresh_config()
        if not self.configured:
            self._set_phase("idle")
            self.emit("WMRFast idle: isi WMRFAST_USERNAME dan "
                      "WMRFAST_PASSWORD di Environment Variables "
                      "Railway, lalu tekan Start.")
            return
        # v4.4.2 sempat OCR captcha lokal (Tesseract, Docker) —
        # TIDAK pakai solver Skipcha/Waryono lagi untuk WMRFast.
        # v4.4.4 ROLLBACK ke Railpack: Tesseract tidak tersedia,
        # login berhenti di MENUNGGU CAPTCHA (kode OCR tetap ada).
        self.client = WmrfastClient(self.emit)
        self.running = True
        self._set_phase("running")
        self.emit(f"Engine WMRFast dimulai (username: "
                  f"{self.username_masked}).")
        logged_in = False
        try:
            while not self.stop_event.is_set():
                if not logged_in:
                    kind, payload = self.login_once()
                    if kind == "probe":
                        self._enter_blocked(payload,
                                            task="wmrfast-login")
                        return
                    if kind == "captcha":
                        self._enter_blocked(payload,
                                            task="wmrfast-login")
                        return
                    if kind == "otp":
                        self._enter_blocked(
                            "MENUNGGU OTP — " + payload,
                            task="wmrfast-login")
                        return
                    if kind != "ok":
                        self.consecutive_fails += 1
                        if (self.consecutive_fails
                                >= MAX_CONSECUTIVE_FAILS):
                            self._enter_backoff("login WMRFast gagal")
                            continue
                        self.emit("Login WMRFast gagal, mencoba ulang "
                                  "dalam 10 detik...")
                        if not self._sleep_interruptible(
                                LOGIN_FAIL_DELAY_S):
                            break
                        continue
                    self.consecutive_fails = 0
                    logged_in = True
                    self._set_phase("running")
                    bal = self.client.fetch_balance(payload)
                    self._set_balance(bal)
                    if bal is not None:
                        self.emit(f"Saldo WMRFast saat ini: {bal} RUB")
                    else:
                        self.emit("Saldo WMRFast tidak terbaca setelah "
                                  "login (parse #osn_money) — klaim tetap "
                                  "jalan tapi TIDAK BISA terverifikasi "
                                  "(UNVERIFIED) sampai saldo terbaca.")

                yt_tasks, yt_csrf, yt_bal = self.client.fetch_youtube_tasks()
                if self.stop_event.is_set():
                    break
                if yt_tasks is None:
                    if yt_csrf == "relog":
                        logged_in = False
                        continue
                    self.emit(f"WMRFast: daftar YouTube gagal dibaca "
                              f"({yt_csrf}) — jeda 60 detik.")
                    if not self._sleep_interruptible(60):
                        break
                    continue
                if yt_bal is not None:
                    self._set_balance(yt_bal)
                self.run_youtube_once({"youtube": yt_tasks})
                if self.stop_event.is_set():
                    break

                web_tasks, web_csrf, web_bal = (
                    self.client.fetch_website_tasks())
                if self.stop_event.is_set():
                    break
                if web_tasks is None:
                    if web_csrf == "relog":
                        logged_in = False
                        continue
                    self.emit(f"WMRFast: daftar Transitions gagal "
                              f"dibaca ({web_csrf}) — jeda 60 detik.")
                    if not self._sleep_interruptible(60):
                        break
                    continue
                if web_bal is not None:
                    self._set_balance(web_bal)
                self.run_website_once({"website": web_tasks})
                if self.stop_event.is_set():
                    break

                # Cooldown script: 1-1,5 jam/siklus.
                cooldown = random.randint(
                    WMRFAST_CYCLE_COOLDOWN_MIN_S,
                    WMRFAST_CYCLE_COOLDOWN_MAX_S)
                self.emit(f"WMRFast: siklus selesai — cooldown "
                          f"{cooldown // 60} menit sebelum siklus "
                          "berikut.")
                if not self._sleep_interruptible(cooldown):
                    break
        finally:
            self.running = False
            if self.phase != "blocked":
                self._set_phase("stopped")
            self.emit("Engine WMRFast dihentikan.")

    def _health_issues(self):
        """(health, issues) WMRFast: captcha/OTP blocked + task
        blocked/failed. Withdraw/referral TIDAK masuk issues —
        keduanya unsupported yang diketahui, bukan error."""
        issues = []
        if self.blocked_reason:
            issues.append({
                "task": self.blocked_task or "wmrfast-login",
                "outcome": "blocked",
                "detail": self.blocked_reason,
                "time": self.blocked_at or "",
            })
        for tid in self.WMRFAST_TASK_ORDER:
            info = self.last_tasks.get(tid)
            if info and info.get("outcome") in ("blocked", "failed"):
                issues.append({
                    "task": f"wmrfast-{tid}",
                    "outcome": info["outcome"],
                    "detail": info.get("detail", ""),
                    "time": info.get("time", ""),
                })
        return ("degraded" if issues else "ok", issues)

    def snapshot(self):
        with self.lock:
            health, issues = self._health_issues()
            tasks = {}
            for tid in self.WMRFAST_TASK_ORDER:
                info = dict(self.last_tasks.get(tid) or {})
                info.update(self._task_stats(tid))
                if not self.last_tasks.get(tid):
                    info.setdefault("outcome", "-")
                    info.setdefault("detail", "Belum jalan")
                    info.setdefault("time", "-")
                tasks[tid] = info
            return {
                "enabled": self.enabled,
                "running": self.running,
                "status": self.phase,
                "configured": self.configured,
                "username": self.username_masked,
                "balance_rub": self.balance,
                "total_verified_claims": self.total_verified_claims,
                "total_verified_rub": round(self.total_verified_rub, 4),
                "verified_last_24h_rub": round(self.verified_last_24h(), 4),
                "total_failed": self.total_failed,
                "consecutive_fails": self.consecutive_fails,
                "backoff_cycle": self.backoff_cycle,
                "backoff_until": self.backoff_until,
                "last_claim": self.last_claim,
                "recent_log": list(self.log_lines)[-15:],
                "health": health,
                "issues": issues,
                "tasks": tasks,
                "unsupported": dict(self.WMRFAST_UNSUPPORTED),
                "blocked_reason": self.blocked_reason,
                "blocked_task": self.blocked_task,
            }


# ---------------------------------------------------------------------------
# RollerCoin (v4.5.0) — engine KEENAM (rollercoin.com — 15 mini-game, power)
#
# Akun: email SAJA, TANPA password. Alur login terverifikasi di browser
# 9 Des 2026 16:47 WIB (akun baru akhuncrypt005@gmail.com, profil
# "HENSON WALTER"): /sign-in -> captcha klik-gambar hamster -> kode login
# sementara dari email -> /thank-you-verify -> /game. TIDAK diminta
# password/username sama sekali.
#
# BATAS JUJUR v4.5.0 (baca sebelum mengira modul ini "sudah jalan"):
#  - Endpoint API DITEMUKAN dari JS bundle live rollercoin.com
#    (9 Des 2026, main-app a8e03e97edcdc93a2511f59d66db28ed):
#    captcha-status, email-auth, validate-auth-code, resend-auth-code,
#    user-power-data, user-profile-data. Endpoint ini BELUM dites
#    dengan akun nyata — asumsi: registrationLanguage="en",
#    platform="web", fingerprint UUID stabil buatan server (asli:
#    FingerprintJS). Live test pertama: request_code dengan email
#    akun bot (mengirim kode sungguhan ke email — lakukan sekali
#    saat verifikasi).
#  - Captcha klik-gambar hamster TIDAK BISA di-solve server. Kalau
#    captcha-status bilang captcha diwajibkan, engine berhenti di
#    MENUNGGU CAPTCHA — captcha diselesaikan user lewat Tab Web
#    (proxy server, /rollercoin/web), lalu tekan "Kirim Kode" lagi.
#    Captcha TIDAK PERNAH ditebak.
#  - Submit skor game: DI-REVERSE dari JS bundle live (v4.5.6,
#    9 Des 2026) — encode AES-CBC (qe/la) + encode-start-game-data
#    + WS game_start_request, lalu encode-data + WS
#    game_end_request; play_game() memainkan game sungguhan dan
#    engine memverifikasi lewat DELTA POWER (Coin Click = proof
#    pertama, 14 game lain satu per satu).
#  - Login ulang: sesi di memori + file rollercoin_session.json
#    (best-effort, mode 0600, token TIDAK PERNAH ditulis ke log).
#    Kalau sesi habis / service restart tanpa sesi tersimpan, engine
#    menunggu kode baru dari APK (phase waiting_code) — kode TIDAK
#    PERNAH ditebak, dan kode yang sudah dipakai langsung dibuang.
#  - Satuan reward: REWARD_TABLE dari script bot ter-decode memberi
#    angka (mis. Coin Click Lv1 = 1200) TANPA satuan tertulis; modul
#    ini mengasumsikan satuannya SAMA dengan angka "total" di
#    user-power-data (asumsi BELUM terverifikasi — lihat
#    ROLLERCOIN_REWARD_UNIT_NOTE). Kalau asumsi ini salah, verifikasi
#    delta akan UNVERIFIED (bukan VERIFIED palsu).
#  - TIDAK ADA auto-beli miner, TIDAK ADA auto-withdraw, TIDAK ADA
#    referral. Power game bersifat sementara (habis), power miner
#    permanen — modul ini hanya memainkan game, bukan membeli miner.
# ---------------------------------------------------------------------------

ROLLERCOIN_HOST = "https://rollercoin.com"
ROLLERCOIN_AUTO_REFRESH_MIN = 15  # dari konstanta AUTO_REFRESH_MIN script
# v4.5.9 (auto-update miner baru, permintaan NealZz 22:04 WIB):
# jeda minimum antar baca-ulang power live di snapshot() — APK poll
# status tiap 10 detik, jadi tiap poll GET / membaca ulang
# user-power-data (bukan cache engine) supaya miner baru yang
# dipasang/dibeli lewat Tab Web langsung tampil di Dashboard tanpa
# restart APK. 10 detik = seirama poll APK, tidak lebih sering.
ROLLERCOIN_POWER_REFRESH_MIN_S = 10
ROLLERCOIN_SESSION_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "rollercoin_session.json")


def rollercoin_session_path():
    """Lokasi file sesi RollerCoin — v4.5.11 (sesi awet, permintaan
    NealZz 23:43 WIB: "sesi login simpan lebih awet jdi gk login
    melulu").

    Masalah: file sesi selama ini di samping server.py — di Railway
    filesystem container EPHEMERAL, tiap redeploy file hilang dan
    engine logged_out, user harus "Pakai Login Ini" lagi.
    Urutan lokasi (yang pertama cocok dipakai):
    1. Env ROLLERCOIN_SESSION_PATH (eksplisit, mis. path Volume).
    2. /data/rollercoin_session.json kalau direktori /data ADA —
       itu mount point Railway Volume (lihat README § "Sesi awet"):
       pasang Volume di Railway, mount ke /data, sesi selamat
       dari redeploy TANPA langkah lain dari user.
    3. rollercoin_session.json lokal (fallback lama — tetap
       ephemeral di Railway, tapi jalan di server lain / lokal).
    Token TIDAK PERNAH ditulis ke log di mana pun."""
    explicit = os.environ.get("ROLLERCOIN_SESSION_PATH", "").strip()
    if explicit:
        return explicit
    if os.path.isdir("/data"):
        return "/data/rollercoin_session.json"
    return ROLLERCOIN_SESSION_FILE


def rollercoin_stats_path():
    """Lokasi file statistik kumulatif RollerCoin — v4.5.15 (Bug 1:
    counter `total_verified_games` / `loop_count` /
    `total_verified_power` selama ini hanya di memori engine, jadi
    tiap redeploy/restart proses APK menampilkan 0 lagi).

    File `rollercoin_stats.json` di direktori YANG SAMA dengan file
    sesi — jadi ikut selamat kalau sesi selamat (Volume Railway
    /data, atau env ROLLERCOIN_SESSION_PATH). Tanpa volume, file ini
    sama ephemeral-nya dengan file sesi; lapis pengaman utama tetap
    high-water mark di APK (Admin v1.0.6). Token TIDAK PERNAH ada di
    file ini — hanya angka counter. Tulis atomik (tmp + os.replace),
    baca best-effort (file rusak/hilang = mulai dari 0, tanpa crash).
    """
    return os.path.join(
        os.path.dirname(rollercoin_session_path()),
        "rollercoin_stats.json")
# Satuan reward (lihat batas jujur di atas): diasumsikan Gh/s, sama
# dengan "My power: Total: X Gh/s" di profil. BELUM terverifikasi.
ROLLERCOIN_REWARD_UNIT_NOTE = (
    "Reward Lv1 diasumsikan dalam satuan yang sama seperti angka "
    "total di /api/profile/user-power-data. Satuan ini BELUM "
    "terverifikasi — kalau salah, hasil verifikasi jadi UNVERIFIED, "
    "bukan VERIFIED palsu.")
ROLLERCOIN_GAME_NAMES = {
    1: "Coin Click", 2: "Token Blaster", 3: "Flappy Rocket",
    4: "Cryptonoid", 5: "Coin Match", 6: "Crypto Hamster",
    7: "2048 Coin", 8: "Coin Flip", 9: "Dr. Hamster",
    10: "Token Surfer: Snow Ride", 11: "Lambo Rider",
    12: "Hamster Climber", 13: "Coin Fisher",
    14: "Mission Hampossible", 15: "Crypto Hex",
}
# Reward Lv1 (level 1) dari REWARD_TABLE kedua file script ter-decode
# (pepek_153_s1ow.js dan bot_154_0113.js — keduanya SEPAKAT).
ROLLERCOIN_REWARD_LV1 = {
    1: 1200, 2: 6552, 3: 2376, 4: 6768, 5: 2160, 6: 6090, 7: 1008,
    8: 1152, 9: 3012, 10: 3528, 11: 6528, 12: 2550, 13: 2550,
    14: 7000, 15: 2550,
}
# Durasi (detik) dari TIME_TABLE — HANYA game 13-15 yang punya durasi.
ROLLERCOIN_TIME_S = {13: 40, 14: 45, 15: 30}
# Skor MAKSIMUM per game per level — tabel `Se` dari JS bundle live
# (app-CqwYlGkp.js, setReward): skor = power yang dikirim di payload
# finish; power yang DIBERIKAN server = skor / 5 (Se[game][1] / 5 =
# reward Lv1 script ter-decode di SEMUA 15 game: 6000/5=1200 dst).
ROLLERCOIN_SCORE_MAX = {
    1: {1: 6000, 2: 6000, 3: 6000, 4: 6000, 5: 7200, 6: 7200, 7: 7200,
        8: 7200, 9: 8400, 10: 8400},
    2: {1: 32760, 2: 36120, 3: 38610, 4: 42000, 5: 44805, 6: 47700,
        7: 50310, 8: 53235, 9: 56160, 10: 70200},
    3: {1: 11880, 2: 12960, 3: 13650, 4: 14700, 5: 15750, 6: 16800,
        7: 17850, 8: 18900, 9: 19950, 10: 21000},
    4: {1: 33840, 2: 34560, 3: 36000, 4: 37440, 5: 38160, 6: 39600,
        7: 54720, 8: 55680, 9: 57600, 10: 58560},
    5: {1: 10800, 2: 10980, 3: 11160, 4: 13230, 5: 13440, 6: 13650,
        7: 13860, 8: 14070, 9: 14280, 10: 15630},
    6: {1: 30450, 2: 32460, 3: 34530, 4: 36660, 5: 38850, 6: 41130,
        7: 43440, 8: 45840, 9: 48270, 10: 50760},
    7: {1: 5040, 2: 5355, 3: 5670, 4: 5985, 5: 6300, 6: 6615, 7: 6930,
        8: 7245, 9: 7560, 10: 7875},
    8: {1: 5760, 2: 5760, 3: 5760, 4: 7680, 5: 8040, 6: 8040, 7: 8040,
        8: 10050, 9: 10050, 10: 10050},
    9: {1: 15060, 2: 16470, 3: 17790, 4: 19020, 5: 20130, 6: 21150,
        7: 22050, 8: 22920, 9: 23670, 10: 24330},
    10: {1: 17640, 2: 19110, 3: 20580, 4: 22050, 5: 23520, 6: 24990,
         7: 26460, 8: 27930, 9: 29400, 10: 30870},
    11: {1: 32640, 2: 34875, 3: 37125, 4: 39360, 5: 41595, 6: 43845,
         7: 46080, 8: 48315, 9: 50565, 10: 52800},
    12: {1: 12750, 2: 14850, 3: 16650, 4: 18600, 5: 20400, 6: 22350,
         7: 24300, 8: 26250, 9: 28200, 10: 30000},
    13: {1: 12750, 2: 14850, 3: 16650, 4: 18600, 5: 20400, 6: 22350,
         7: 24300, 8: 26250, 9: 28200, 10: 30000},
    14: {1: 35000, 2: 40000, 3: 45000, 4: 50000, 5: 55000, 6: 60000,
         7: 65000, 8: 70000, 9: 75000, 10: 80000},
    15: {1: 12750, 2: 14850, 3: 16650, 4: 18600, 5: 20400, 6: 22350,
         7: 24300, 8: 26250, 9: 28200, 10: 30000},
}
def rollercoin_reward_at_level(game_id, level):
    """Reward power game pada level asli akun (v4.5.12).

    Skor maks per level dari tabel `Se` bundle live; power yang
    DIBERIKAN RollerCoin = skor / 5 (terbukti di Lv1: Se/5 = reward
    Lv1 script ter-decode di SEMUA 15 game — lihat test
    test_rollercoin_score_max_is_five_times_lv1_reward). Level di
    luar 1-10 / game tak dikenal -> fallback Lv1 (bukan crash).
    Sebelum v4.5.12 engine SELALU memakai ROLLERCOIN_REWARD_LV1
    untuk verifikasi delta power, padahal play_game() mengirim skor
    level ASLI akun (mis. Lv3) — delta yang diharapkan salah dan
    hasil bisa jadi UNVERIFIED padahal game berhasil."""
    try:
        lvl = int(level or 1)
    except (TypeError, ValueError):
        lvl = 1
    table = ROLLERCOIN_SCORE_MAX.get(game_id) or {}
    score = table.get(lvl) or table.get(1)
    if score is None:
        return ROLLERCOIN_REWARD_LV1.get(game_id, 0)
    return score // 5


# Anti-detect manual (v4.5.13, RALAT NealZz 10 Des 2026 06:07 WIB:
# "buatkan saja ad seting manual mau di brp persen").
# SATU persentase skor manual yang diatur user di Pengaturan APK —
# TIDAK ADA mode event/normal, TIDAK ADA deteksi event otomatis.
# Default 85% (di bawah 100% supaya tidak sekonsisten mesin, tapi
# tetap dekat maksimal); rentang yang diizinkan 50-100%.
ROLLERCOIN_SCORE_PCT_DEFAULT = 85
ROLLERCOIN_SCORE_PCT_MIN = 50
ROLLERCOIN_SCORE_PCT_MAX = 100
# Jitter kecil di sekitar persentase manual (+/-2%) supaya skor
# tidak persis sama tiap game — tetap dalam kendali persentase
# user, BUKAN acak lebar 70-85%.
ROLLERCOIN_SCORE_JITTER_PCT = 2.0
# Jeda antar game diacak dalam rentang ini (v4.5.13, dulu 5-15 dtk
# tetap); rentang bisa diatur user, default 10-60 dtk, jeda tetap
# ada (tidak pernah 0 dtk).
ROLLERCOIN_DELAY_MIN_DEFAULT_S = 10.0
ROLLERCOIN_DELAY_MAX_DEFAULT_S = 60.0


def rollercoin_clamp_score_pct(pct):
    """Persentase skor manual -> int dalam 50-100 (v4.5.13).
    Nilai tidak valid / di luar rentang dijepit; None / bukan angka
    -> default 85."""
    try:
        value = int(float(pct))
    except (TypeError, ValueError):
        return ROLLERCOIN_SCORE_PCT_DEFAULT
    return max(ROLLERCOIN_SCORE_PCT_MIN,
               min(ROLLERCOIN_SCORE_PCT_MAX, value))


def rollercoin_adjusted_score(max_score, pct, jitter_pct=None):
    """Skor yang dikirim untuk satu game (v4.5.13): skor maks level
    itu x persentase manual user, diacak sedikit +/-jitter_pct di
    sekitar persentase itu (default 2%). -> int >= 1.
    Contoh: maks 6000, pct 85 -> ~5100 (4998-5220). pct 100 -> ~6000.
    Power yang diberikan RollerCoin = skor/5, jadi reward yang
    diharapkan ikut menyesuaikan persentase (lihat _play_one_game)."""
    if jitter_pct is None:
        jitter_pct = ROLLERCOIN_SCORE_JITTER_PCT
    pct_eff = rollercoin_clamp_score_pct(pct)
    try:
        jitter = float(jitter_pct)
    except (TypeError, ValueError):
        jitter = ROLLERCOIN_SCORE_JITTER_PCT
    pct_eff = pct_eff + random.uniform(-abs(jitter), abs(jitter))
    pct_eff = max(1.0, min(100.0, pct_eff))
    return max(1, int(round((max_score or 0) * pct_eff / 100.0)))


def rollercoin_shuffle_games(game_ids):
    """Urutan game satu loop, diacak (v4.5.13): tiap loop baru urutan
    15 game di-shuffle; semua game yang diberikan tetap muncul tepat
    1x (tidak ada yang kelewat / dobel). -> list baru (input tidak
    diubah)."""
    order = list(game_ids)
    random.shuffle(order)
    return order


# Kalah disengaja (v4.5.13, permintaan NealZz 10 Des 2026 06:08 WIB:
# "Main game jgn win trus yaa, ada kalah ny juga"). Manusia tidak
# menang 100% terus — sebagian kecil game sengaja dibuat KALAH
# supaya polanya tidak sempurna. Peluang kalah BISA DIATUR user
# (seperti persentase skor manual), default 15%, rentang 0-30%
# (jangan terlalu sering — power game jadi tidak ada gunanya).
ROLLERCOIN_LOSE_PCT_DEFAULT = 15
ROLLERCOIN_LOSE_PCT_MIN = 0
ROLLERCOIN_LOSE_PCT_MAX = 30
# Skor game yang kalah: sengaja RENDAH, 5-15% dari skor maks level
# itu (acak dalam rentang itu) — seperti main yang buruk, bukan
# seperti mesin yang selalu sempurna. win_status yang dikirim = 1
# (kalah; 3 = menang — satu-satunya nilai yang terdokumentasi dari
# bundle adalah 3=menang, lihat _game_finish).
# BATAS JUJUR: nilai win_status=1 sebagai "kalah" BELUM terverifikasi
# dari bundle live — chunk game RollerCoin dimuat lazy saat masuk
# game dan TIDAK ADA di bundle homepage (dicek 10 Des 2026: tidak
# ada "win_status"/"user_game_id" di 17 chunk homepage), jadi nilai
# kalah pastinya belum bisa dipastikan tanpa trace live. Kalau
# RollerCoin menolak finish itu, game tersebut TETAP tercatat kalah
# (bukan VERIFIED, bukan gagal yang memicu backoff) — hasil akhirnya
# sama: tidak ada reward penuh dari game itu.
ROLLERCOIN_LOSE_SCORE_MIN_PCT = 5
ROLLERCOIN_LOSE_SCORE_MAX_PCT = 15
ROLLERCOIN_WIN_STATUS_WIN = 3
ROLLERCOIN_WIN_STATUS_LOSE = 1


def rollercoin_clamp_lose_pct(pct):
    """Peluang kalah manual -> int dalam 0-30 (v4.5.13).
    Nilai tidak valid / di luar rentang dijepit; None / bukan angka
    -> default 15."""
    try:
        value = int(float(pct))
    except (TypeError, ValueError):
        return ROLLERCOIN_LOSE_PCT_DEFAULT
    return max(ROLLERCOIN_LOSE_PCT_MIN,
               min(ROLLERCOIN_LOSE_PCT_MAX, value))


def rollercoin_lose_score(max_score):
    """Skor untuk game yang sengaja kalah (v4.5.13): 5-15% dari skor
    maks level itu, acak. -> int >= 1."""
    pct = random.uniform(ROLLERCOIN_LOSE_SCORE_MIN_PCT,
                         ROLLERCOIN_LOSE_SCORE_MAX_PCT)
    return max(1, int(round((max_score or 0) * pct / 100.0)))


def rollercoin_decide_loss(lose_pct):
    """Acak apakah game ini sengaja kalah (v4.5.13): True dengan
    peluang lose_pct% (0% = tidak pernah kalah, 30% = paling sering).
    Satu roll per game, independen antar game."""
    try:
        pct = float(lose_pct)
    except (TypeError, ValueError):
        pct = ROLLERCOIN_LOSE_PCT_DEFAULT
    if pct <= 0:
        return False
    if pct >= 100:
        return True
    return random.random() < pct / 100.0


# Durasi permainan (detik) per game level 1 — dari daftar game bundle
# (field `time` / setTime) + scene Phaser (gameTime). Dipakai sebagai
# jeda start -> finish supaya delta waktu masuk akal; Coin Click 40 dtk.
ROLLERCOIN_GAME_DURATION_S = {
    1: 40, 2: 40, 3: 40, 4: 60, 5: 70, 6: 40, 7: 60, 8: 60, 9: 60,
    10: 60, 11: 60, 12: 60, 13: 40, 14: 45, 15: 30,
}
ROLLERCOIN_GAME_WS_URL = "wss://ws.rollercoin.com/cmd"
ROLLERCOIN_ENCODE_IV = b"dYQ9R99bkKLsLHad"


def rollercoin_derive_key(uid):
    """Turunan kunci encode dari UID — fungsi $e() di bundle live
    (DaLam0TySYd5KhxLOZ933.js): digit UID diurutkan naik, lalu
    `len(digit)` karakter pertama UID, lalu jumlah digit; semuanya
    digabung jadi string lalu MD5 hex. UID tanpa digit ->
    MD5("defaultrollersid"). -> MD5 hex 32 karakter (kunci AES-256
    sebagai bytes UTF-8)."""
    digits = []
    chars = []
    if uid:
        chars = list(str(uid))
        for ch in chars:
            # JS: Number(ch) >= 0 (digit -> nilainya; spasi -> 0;
            # huruf -> NaN -> dilewati).
            if ch.isdigit():
                digits.append(int(ch))
            elif ch.isspace():
                digits.append(0)
    if not digits:
        return hashlib.md5(b"defaultrollersid").hexdigest()
    total = sum(digits)
    ordered = sorted(digits)
    joined = "".join(str(d) for d in ordered) + "".join(
        chars[:len(ordered)]) + str(total)
    return hashlib.md5(joined.encode("utf-8")).hexdigest()


def rollercoin_encode(payload, uid):
    """Encode hasil game persis fungsi qe()/la() di bundle live
    (DaLam0TySYd5KhxLOZ933.js): AES-256-CBC, key = utf8(MD5hex
    turunan UID), IV utf8("dYQ9R99bkKLsLHad"), padding PKCS7,
    output base64. payload dict -> JSON compact (seperti
    JSON.stringify). -> base64 string. Mengangkat ImportError
    kalau pycryptodome belum terpasang (pemanggil mengubahnya
    jadi jawaban "blocked" yang jelas, bukan crash)."""
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad
    key = rollercoin_derive_key(uid).encode("utf-8")
    data = payload if isinstance(payload, str) else json.dumps(
        payload, separators=(",", ":"))
    cipher = AES.new(key, AES.MODE_CBC, ROLLERCOIN_ENCODE_IV)
    return base64.b64encode(
        cipher.encrypt(pad(data.encode("utf-8"),
                           AES.block_size))).decode("ascii")
ROLLERCOIN_UNSUPPORTED = {
    "withdraw": ("Tidak didukung — withdraw tetap manual lewat situs "
                 "rollercoin.com (1x/hari per koin, konfirmasi kode "
                 "email). Server tidak pernah menyentuh /withdrawal."),
    "buy_miner": ("Tidak didukung — beli/jual miner tetap manual "
                  "lewat Tab Web. Server hanya memainkan mini-game."),
    "referral": ("Tidak didukung — tidak ada link referral yang "
                 "dikunjungi sebelum login RollerCoin."),
}
# Endpoint / mekanisme yang BELUM terverifikasi (tampil di JSON +
# /status — keterbatasan yang diketahui, BUKAN error).
ROLLERCOIN_UNVERIFIED = [
    {"key": "login-endpoint",
     "reason": "Endpoint login DITEMUKAN dari JS bundle live "
               "(POST /api/auth/email-auth + /api/auth/validate-auth-code, "
               "9 Des 2026) tapi BELUM dites dengan akun nyata — "
               "asumsi: registrationLanguage=en, platform=web, "
               "fingerprint UUID stabil buatan server."},
    {"key": "profile-power-endpoint",
     "reason": "Power dibaca dari GET /api/profile/user-power-data "
               "(data.total, ditemukan dari JS bundle live) — BELUM "
               "dites dengan akun nyata; satuan reward (Gh/s) masih "
               "asumsi."},
    {"key": "score-submit-endpoint",
     "reason": "Mekanisme submit DI-REVERSE dari JS bundle live "
               "(v4.5.6, 9 Des 2026): AES-CBC encode (qe/la) + POST "
               "/api/game/encode-start-game-data/<uid> + WS "
               "game_start_request, lalu POST /api/game/encode-data/"
               "<uid> + WS game_end_request. Fungsi encode terverifikasi "
               "offline (Python sepakat byte-for-byte dengan referensi "
               "Node dari kode JS asli); VERIFIED per game HANYA dari "
               "delta power live, satu game dites dulu (Coin Click)."},
    {"key": "token-refresh-endpoint",
     "reason": "Refresh sesi dilakukan dengan membuka ulang "
               "user-power-data; endpoint refresh khusus belum "
               "terverifikasi."},
    {"key": "anti-detect",
     "reason": "Anti-detect v4.5.13 HANYA membuat pola lebih manusiawi "
               "(skor = maks x persentase manual user +/-2%, jeda acak "
               "10-60 dtk, urutan di-shuffle, sebagian kecil game sengaja "
               "kalah) — BUKAN jaminan tidak terdeteksi. Nilai win_status "
               "kalah (1) BELUM terverifikasi dari bundle live (chunk game "
               "dimuat lazy). Login tetap dari IP datacenter Railway."},
    {"key": "web-proxy-spa",
     "reason": "Proxy Tab Web (/rollercoin/web + route origin /api, "
               "/locales, /static, /fav, /pwa, /_next) meneruskan "
               "halaman + API + locale + aset dengan body JSON, "
               "cookie (Domain= dibuang), dan rewrite JS/CSS; "
               "interaksi penuh SPA (mis. drag-and-drop tata letak "
               "miner) dan WebSocket game belum terverifikasi."},
]
_POWER_UNITS = {"gh/s": 1.0, "th/s": 1e3, "ph/s": 1e6, "eh/s": 1e9}


def rollercoin_parse_power(text):
    """'My power: Total: 49.7 EH' / 'Total: 0 Gh/s' -> float Gh/s.

    None kalau pola tidak ketemu (saldo/power tidak terbaca ->
    UNVERIFIED, bukan 0)."""
    m = re.search(r"total\s*:\s*([\d.,]+)\s*(gh|th|ph|eh)(/s)?",
                  text or "", re.I)
    if not m:
        return None
    try:
        value = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    return value * _POWER_UNITS[m.group(2).lower() + "/s"]


def rollercoin_parse_balance(text):
    """Saldo dari teks halaman ('Balance: 0.00000000' / JSON
    '"balance": 0.000...'). None kalau tidak ketemu — saldo yang
    tidak terbaca berarti UNVERIFIED, bukan 0."""
    m = re.search(r'"balance"\s*:\s*"?([\d.,]+)"?', text or "", re.I)
    if not m:
        m = re.search(r"balance\s*:\s*([\d.,]+)", text or "", re.I)
    if not m:
        return None
    return parse_decimal_lenient(m.group(1))


def _rollercoin_captcha_present(html):
    low = (html or "").lower()
    return any(marker in low for marker in (
        "click to verify", "cf-turnstile", "g-recaptcha", "hcaptcha",
        "click on hamsters", "turnstile"))


class RollerCoinClient:
    """Client RollerCoin — API JSON (bukan form HTML).

    Endpoint DITEMUKAN dari JS bundle live rollercoin.com
    (9 Des 2026, main-app a8e03e97edcdc93a2511f59d66db28ed):
      GET  /api/auth/captcha-status?fingerprint=..&action=auth
      POST /api/auth/email-auth        {mail, registrationLanguage,
                                        challenge, action: "auth"}
      POST /api/auth/validate-auth-code {user_id, code_id, code,
                                         platform}
      POST /api/auth/resend-auth-code  {prev_code_id}
      GET  /api/profile/user-power-data
           -> data {games, miners, total, bonus, power, ...}
      GET  /api/profile/user-profile-data
    Game: POST /api/game/encode-start-game-data/<uid> + WS
    game_start_request, lalu POST /api/game/encode-data/<uid> +
    WS game_end_request — fungsi encode-nya (qe/la: AES-CBC, kunci
    MD5 turunan UID) DI-REVERSE dari bundle live v4.5.6, lihat
    rollercoin_encode + play_game.

    Asumsi yang BELUM terverifikasi (ditandai di kode + README):
    registrationLanguage="en", platform="web", fingerprint = UUID
    stabil buatan server (asli: FingerprintJS, disimpan di
    localStorage "fpdata"). Kode login TIDAK PERNAH ditulis ke log."""

    def __init__(self, emit, session=None, fingerprint=None):
        self.emit = emit
        self.session = (session if session is not None
                        else requests.Session())
        try:
            self.session.headers.update({
                "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) "
                               "AppleWebKit/537.36 (KHTML, like Gecko) "
                               "Chrome/120.0 Safari/537.36"),
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "en-US,en;q=0.9",
                "Content-Type": "application/json",
            })
        except Exception:
            pass
        self.fingerprint = fingerprint or str(uuid.uuid4())
        self.user_id = None
        self.code_id = None
        self.uid = None  # userData.id (Redux) — kunci encode + path API
        self.access_token = None
        self.refresh_token = None
        self.csrf_token = None
        self.logged_in = False
        # v4.5.10: kapan access_token terakhir didapat / di-refresh
        # (epoch detik). Dipakai ensure_fresh_token() untuk token
        # opaque (exp JWT tidak terbaca) — access token RollerCoin
        # hidup ~15 menit (bukti live 23:23 WIB: impor 15:16, mati
        # di game 8 jam 15:28).
        self.token_obtained_at = None
        # v4.5.17: diagnostik umur sesi (tampil di snapshot engine) —
        # dihitung di sumber kejadian, reset tiap restart proses.
        # token_refresh_count = refresh token sukses (rotasi);
        # token_import_failed_count = impor sesi Web gagal;
        # last_token_death_reason = alasan kematian token terakhir
        # (tanpa nilai token). Ringan, tidak mengubah perilaku.
        self.token_refresh_count = 0
        self.token_import_failed_count = 0
        self.last_token_death_reason = None
        # Bacaan power terakhir (v4.5.7): total + games dipisah karena
        # verifikasi game memakai delta power GAMES (hanya berubah
        # saat main game), sedangkan total = games+miners+bonus.
        self.last_total_power = None
        self.last_games_power = None
        # v4.5.9: breakdown miner vs game (permintaan NealZz 22:01 WIB).
        # user-power-data membawa field `miners` (+ `bonus`) — total =
        # games+miners+bonus. miners_power HANYA tampilan; verifikasi
        # game tetap pakai delta GAMES (lihat _play_one_game).
        self.last_miners_power = None
        self.last_bonus_power = None
        self._power_shape_logged = False
        # v4.5.12: level ASLI tiap game dari games_data / respons
        # game_start (WS) — disimpan di sini supaya engine bisa
        # memakainya untuk verifikasi + snapshot, tanpa WS ulang.
        # {} = belum pernah main / belum diketahui (bukan Lv1).
        self.game_levels = {}
        # v4.5.13: skor + win_status TERAKHIR yang dikirim
        # (play_game) — engine memakainya untuk menghitung reward
        # yang diharapkan (skor/5) + mencatat kalah/menang.
        self.last_score = None
        self.last_win_status = None

    # -- HTTP dasar ------------------------------------------------------
    def _api(self, method, path, json_body=None, timeout=25, auth=True):
        """-> (status_code, dict_atau_None). None kalau jaringan gagal
        atau respons bukan JSON.

        Header auth (v4.5.5): kalau access_token sudah ada, SETIAP
        panggilan dikirim dengan `Authorization: Bearer <token>` +
        `CSRF-Token: <csrf_token>` — persis helper j() di JS
        RollerCoin (ditemukan di bundle live). Tanpa ini, sesi yang
        diimpor dari Tab Web (token localStorage, tanpa cookie
        session) selalu 401 di fetch_power dan engine tidak pernah
        mengaku login.

        auth=False (v4.5.10): JANGAN kirim header auth sama sekali —
        dipakai HANYA untuk POST /api/auth/refresh. Bukti bundle
        live (chunk 8548, refreshTokens()): refresh dikirim dengan
        header Accept + Content-Type SAJA dan body
        {"refresh_token": ...} — tanpa Authorization, tanpa
        CSRF-Token, tanpa platform. Versi lama mengirim Bearer
        token yang SUDAH kedaluwarsa di refresh — kemungkinan
        besar itu yang membuat refresh ditolak RollerCoin sebelum
        handler refresh sempat membaca body (game 8, 15:28:46 WIB:
        encode-data "Not authorized", lalu game 9+ "belum login")."""
        headers = {}
        if auth:
            if self.access_token:
                headers["Authorization"] = "Bearer " + self.access_token
            if self.csrf_token:
                headers["CSRF-Token"] = self.csrf_token
        try:
            if method == "GET":
                resp = self.session.get(ROLLERCOIN_HOST + path,
                                        headers=headers, timeout=timeout)
            else:
                resp = self.session.post(ROLLERCOIN_HOST + path,
                                         headers=headers, json=json_body,
                                         timeout=timeout)
        except Exception as exc:
            self.emit(f"RollerCoin: {method} {path} gagal: {exc}")
            return None, None
        try:
            return resp.status_code, resp.json()
        except Exception:
            return resp.status_code, None

    def _api_error(self, payload):
        if isinstance(payload, dict):
            return str(payload.get("error") or payload.get("message")
                       or "error dari API tanpa pesan")
        return "respons API bukan JSON"

    # -- captcha + login -------------------------------------------------
    def captcha_status(self):
        """-> ("ok", is_required, challenge) | ("error", None, pesan).
        GET captcha-status — tanpa efek samping (tidak mengirim kode)."""
        status, payload = self._api(
            "GET", "/api/auth/captcha-status?fingerprint="
                   f"{self.fingerprint}&action=auth")
        if status is None:
            return ("error", None,
                    "tidak bisa menghubungi rollercoin.com.")
        if status == 429:
            return ("error", None,
                    "terlalu banyak percobaan (HTTP 429 dari "
                    "captcha-status) — tunggu sebelum mencoba lagi.")
        if not isinstance(payload, dict) or not payload.get("success"):
            return ("error", None, "captcha-status gagal: "
                    + self._api_error(payload))
        data = payload.get("data") or {}
        return ("ok", bool(data.get("is_captcha_required")),
                data.get("challenge"))

    def request_code(self, email):
        """Minta kode login sementara ke email.
        -> ("code_sent", pesan) | ("needs_captcha", alasan) |
           ("error", alasan)."""
        kind, required, msg = self.captcha_status()
        if kind == "error":
            return ("error", msg)
        if required:
            return ("needs_captcha",
                    "captcha verifikasi (klik-gambar hamster) sedang "
                    "diwajibkan RollerCoin dan tidak bisa di-solve "
                    "server — selesaikan captcha di Tab Web (proxy "
                    "server), lalu tekan 'Kirim Kode' lagi.")
        return self._email_auth(email, None)

    def request_code_with_challenge(self, email, challenge):
        """Minta kode login dengan challenge captcha yang SUDAH
        ter-solve (v4.5.16, dipakai setelah solver Waryono berhasil
        validate koordinat) — TANPA memanggil captcha-status lagi.
        PENTING: challenge itu single-use — panggilan captcha-status
        baru menerbitkan challenge baru dan menghanguskan challenge
        yang sedang di-solve (probe live 10 Des 2026: create-captcha
        dengan challenge lama dibalas HTTP 400). Jadi challenge HARUS
        diteruskan lewat parameter, bukan diambil ulang.
        -> ("code_sent", pesan) | ("error", alasan)."""
        challenge = (challenge or "").strip() or None
        return self._email_auth(email, challenge)

    def _email_auth(self, email, challenge):
        """POST /api/auth/email-auth + parse respons.
        challenge=None = tanpa captcha (alur normal request_code);
        challenge=32 hex = challenge yang sudah ter-solve.
        -> ("code_sent", pesan) | ("error", alasan)."""
        _status, payload = self._api("POST", "/api/auth/email-auth", {
            "mail": email,
            "registrationLanguage": "en",
            "challenge": challenge,
            "action": "auth",
        })
        if not isinstance(payload, dict) or not payload.get("success"):
            return ("error", "email-auth gagal: "
                    + self._api_error(payload))
        data = payload.get("data") or {}
        self.user_id = data.get("user_id")
        self.code_id = data.get("confirm_code_id")
        if not self.user_id or not self.code_id:
            return ("error", "email-auth sukses tapi respons tidak "
                             "membawa user_id/confirm_code_id.")
        return ("code_sent", "kode login sementara dikirim ke email — "
                             "masukkan kode lewat APK "
                             "(/rollercoin/control action=code).")

    def resend_code(self):
        """Minta kode baru (ganti code_id lama).
        -> ("code_sent", pesan) | ("error", alasan)."""
        if not self.code_id:
            return ("error", "belum ada kode yang diminta — tekan "
                             "'Kirim Kode' dulu.")
        _status, payload = self._api(
            "POST", "/api/auth/resend-auth-code",
            {"prev_code_id": self.code_id})
        if not isinstance(payload, dict) or not payload.get("success"):
            return ("error", "resend-auth-code gagal: "
                    + self._api_error(payload))
        new_id = (payload.get("data") or {}).get("confirm_code_id")
        if new_id:
            self.code_id = new_id
        return ("code_sent", "kode baru dikirim ke email.")

    def submit_code(self, code):
        """Kirim kode login sementara dari email.
        -> ("ok", pesan) | ("error", alasan). Kode TIDAK PERNAH
        ditulis ke log."""
        if not self.user_id or not self.code_id:
            return ("error", "belum ada kode yang diminta — tekan "
                             "'Kirim Kode' dulu, baru masukkan kode.")
        _status, payload = self._api(
            "POST", "/api/auth/validate-auth-code", {
                "user_id": self.user_id,
                "code_id": self.code_id,
                "code": code,
                # Nilai platform belum terverifikasi (asumsi "web").
                "platform": "web",
            })
        if not isinstance(payload, dict) or not payload.get("success"):
            return ("error", "kode ditolak / tidak dikenali RollerCoin: "
                    + self._api_error(payload) + " Kirim ulang dengan "
                    "kode terbaru dari email.")
        self.logged_in = True
        data = payload.get("data") or {}
        for key in ("access_token", "refresh_token", "csrf_token"):
            if data.get(key):
                setattr(self, key, data[key])
        self.token_obtained_at = time.time()
        # v4.5.18: login baru berhasil -> alasan kematian token lama
        # basi.
        self.last_token_death_reason = None
        return ("ok", "kode diterima — login RollerCoin berhasil.")

    def import_web_session(self, access_token, refresh_token,
                           csrf_token=None):
        """Pakai sesi login Tab Web (token localStorage WebView) untuk
        engine — v4.5.5, laporan "Udah login di web tapi masih
        begitu gk ke save" 9 Des 2026 20:13 WIB.
        -> ("ok", pesan) | ("error", alasan). Token TIDAK PERNAH
        ditulis ke log.

        v4.5.17 (BUG umur sesi, SESSION-LIFETIME.md): token Web
        DIVERIFIKASI dulu dengan client SEMENTARA (fetch_power)
        SEBELUM token engine disentuh. Kalau verifikasi gagal, token
        engine lama DIPERTAHANKAN apa adanya — versi lama menimpa
        dulu lalu mengeset kedua token jadi None saat verifikasi
        gagal, sehingga satu dorongan token WebView basi dari Tab Web
        memusnahkan token engine yang masih sehat (race rotating
        refresh token: engine dan WebView berebut satu pasang token,
        siapa refresh duluan menang). Hanya kalau verifikasi sukses
        token Web diadopsi (termasuk hasil rotasi sekali-retry 401
        di fetch_power)."""
        access_token = (access_token or "").strip()
        refresh_token = (refresh_token or "").strip()
        if len(access_token) < 20 or len(refresh_token) < 10:
            self.token_import_failed_count += 1
            self.last_token_death_reason = ("impor sesi Web: token "
                                            "tidak terbaca")
            return ("error", "sesi Web tidak terbaca — login dulu di "
                             "Tab Web sampai kamar game tampil, lalu "
                             "tekan tombol ini lagi.")
        # Verifikasi dengan client sementara — sesi yang sama (cookie
        # ikut), fingerprint yang sama; token engine TIDAK disentuh
        # sampai token Web terbukti bisa dipakai.
        probe = RollerCoinClient(self.emit, session=self.session,
                                 fingerprint=self.fingerprint)
        probe.access_token = access_token
        probe.refresh_token = refresh_token
        if csrf_token:
            probe.csrf_token = (csrf_token or "").strip() or None
        probe.token_obtained_at = time.time()
        power, _balance = probe.fetch_power()
        if not probe.logged_in:
            self.token_import_failed_count += 1
            self.last_token_death_reason = ("impor sesi Web ditolak: "
                                            "token Web tidak bisa dipakai")
            self.emit("RollerCoin: impor sesi Web ditolak — token lama "
                      "dipertahankan (token Web tidak bisa dipakai).")
            return ("error", "token Web tidak bisa dipakai (sesi "
                             "kedaluwarsa / ditolak RollerCoin) — "
                             "login ulang di Tab Web, lalu coba lagi.")
        # Terverifikasi — adopsi keadaan akhir probe (fetch_power
        # mungkin sudah merotasi refresh token sekali lewat retry 401).
        self.access_token = probe.access_token
        self.refresh_token = probe.refresh_token
        self.csrf_token = probe.csrf_token
        self.token_obtained_at = probe.token_obtained_at
        self.logged_in = True
        # v4.5.18: token Web terverifikasi + diadopsi -> alasan
        # kematian token lama basi.
        self.last_token_death_reason = None
        return ("ok", "sesi Web dipakai untuk bot — engine ikut login "
                      f"(power: {power if power is not None else '-'})")

    def is_logged(self, html_text):
        """Dipakai fetch_power versi lama — dipertahankan untuk
        kompatibilitas tes; login API tidak memakai HTML."""
        low = (html_text or "").lower()
        return "my power" in low or "log out" in low or "logout" in low

    def refresh_access_token(self):
        """Perbarui access_token lewat POST /api/auth/refresh —
        PERSIS cara client web (bundle live, chunk 8548,
        refreshTokens()): header Accept + Content-Type SAJA, body
        {"refresh_token": ...} — TANPA Authorization Bearer,
        TANPA CSRF-Token, TANPA platform. Versi lama (v4.5.7-4.5.9)
        mengirim Bearer token yang sudah kedaluwarsa + platform
        "web" — refresh diam-diam gagal (return False tanpa alasan),
        lalu encode-data game 8 ditolak "Not authorized" dan game
        9+ jatuh ke "belum login" (23:23 WIB).
        -> True kalau token baru didapat. Gagalnya ditulis ke log
        (tanpa token) supaya tidak diam-diam lagi."""
        if not self.refresh_token:
            self.last_token_death_reason = ("refresh token gagal: "
                                            "tidak ada refresh token")
            return False
        _st, payload = self._api("POST", "/api/auth/refresh", {
            "refresh_token": self.refresh_token}, auth=False)
        if not isinstance(payload, dict) or not payload.get("success"):
            self.last_token_death_reason = ("refresh token gagal: "
                                            + self._api_error(payload))
            self.emit("RollerCoin: refresh token gagal: "
                      + self._api_error(payload))
            return False
        data = payload.get("data") or {}
        if not isinstance(data, dict):
            self.last_token_death_reason = ("refresh token gagal: respons "
                                            "refresh bukan dict")
            self.emit("RollerCoin: refresh token gagal: respons "
                      "refresh bukan dict.")
            return False
        new_access = data.get("access_token")
        if not new_access:
            self.last_token_death_reason = ("refresh token gagal: respons "
                                            "tidak membawa access_token baru")
            self.emit("RollerCoin: refresh token gagal: respons "
                      "tidak membawa access_token baru.")
            return False
        self.access_token = new_access
        # v4.5.13: catat ROTASI refresh token — bandingkan token lama
        # vs baru, TANPA nilai token: "refresh_token rotated: yes/no".
        # Ini bukti apakah refresh engine yang bikin token WebView
        # basi (akar penyebab sesi Tab Web cepat habis).
        new_refresh = data.get("refresh_token")
        rotated = bool(new_refresh) and new_refresh != self.refresh_token
        if new_refresh:
            self.refresh_token = new_refresh
        self.emit("RollerCoin: refresh_token rotated: "
                  + ("yes" if rotated else "no"))
        self.token_obtained_at = time.time()
        # v4.5.17: hitung rotasi sukses (diagnostik umur sesi).
        self.token_refresh_count += 1
        # v4.5.18: token hidup lagi -> alasan kematian token yang
        # lama basi (mis. "tidak ada refresh token" dari fase
        # sebelum login) — jangan biarkan menyesatkan.
        self.last_token_death_reason = None
        return True

    def access_token_expires_in(self):
        """Sisa umur access_token (detik) kalau token-nya JWT dengan
        klaim exp — persis cara client web mengeceknya (chunk 8548:
        1e3*exp < Date.now() = kedaluwarsa). None kalau token
        opaque / exp tidak terbaca."""
        token = self.access_token or ""
        parts = token.split(".")
        if len(parts) != 3:
            return None
        try:
            padded = parts[1] + "=" * (-len(parts[1]) % 4)
            payload = json.loads(
                base64.urlsafe_b64decode(padded).decode("utf-8"))
            exp = payload.get("exp")
            if exp is None:
                return None
            return float(exp) - time.time()
        except Exception:
            return None

    def ensure_fresh_token(self, margin_s=300):
        """Pastikan access_token masih berlaku SEBELUM dipakai —
        seperti getAccessToken() di client web yang refresh
        proaktif kalau JWT kedaluwarsa, bukan menunggu 401.
        JWT: refresh kalau sisa < margin_s (default 5 menit).
        Token opaque: refresh kalau sudah dipakai > 600 detik
        sejak didapat/di-refresh. Kalau umur token tidak diketahui
        sama sekali (mis. sesi dimuat dari file lama tanpa
        token_obtained_at), JANGAN menebak — kembalikan True dan
        biarkan jalur reaktif (401 -> refresh) yang bekerja,
        supaya token yang sebenarnya masih hidup tidak dibuang.
        -> True kalau token bisa dipakai, False kalau refresh
        gagal / tidak ada refresh_token."""
        if not self.access_token:
            return False
        remaining = self.access_token_expires_in()
        if remaining is not None:
            if remaining > margin_s:
                return True
        elif self.token_obtained_at is not None:
            if time.time() - self.token_obtained_at < 600:
                return True
        else:
            return True
        if self.refresh_access_token():
            self.emit("RollerCoin: access_token diperbarui proaktif "
                      "(sebelum kedaluwarsa di tengah game).")
            return True
        return False

    # -- profil / power --------------------------------------------------
    def fetch_power(self, _retried=False):
        """-> (power_total_Gh/s, balance) — masing-masing None kalau
        tidak terbaca. Mengatur self.logged_in. Juga mengisi
        last_total_power / last_games_power / last_miners_power /
        last_bonus_power (v4.5.9: breakdown Miner vs Game).

        SATUAN (koreksi v4.5.9, bukti screenshot Tab Web 22:02 WIB:
        "Total: 1.357 Eh/s" saat power_ghs = 1.357.081.044): angka
        mentah user-power-data adalah GH/s, BUKAN H/s.

        Kalau 401/403 atau success False: coba refresh token sekali
        (POST /api/auth/refresh) lalu ulangi — token impor Web bisa
        kedaluwarsa di tengah loop. Kalau respons success tapi
        total DAN games tidak terbaca, emit SATU baris diagnostik
        berisi bentuk respons (keys + tipe nilai) supaya akar
        masalahnya terlihat di log, bukan sekadar None."""
        status, payload = self._api(
            "GET", "/api/profile/user-power-data")
        if status is None:
            # v4.5.8: jaringan gagal (mis. BrokenPipe saat loop game 6,
            # 14:20:26 WIB) — JANGAN set logged_in=False: itu bukan
            # sesi mati, hanya request ini yang gagal. Pakai bacaan
            # terakhir supaya satu putusnya koneksi tidak membunuh
            # seluruh loop dan dihitung sebagai "belum login".
            self.emit("RollerCoin: user-power-data gagal (jaringan) — "
                      "pakai bacaan power terakhir.")
            return (self.last_total_power, None)
        if status in (401, 403) or (
                isinstance(payload, dict) and not payload.get("success")):
            if not _retried and self.refresh_access_token():
                return self.fetch_power(_retried=True)
            self.logged_in = False
            return (None, None)
        if not isinstance(payload, dict):
            # Respons 200 tapi bukan JSON — gangguan sesaat, bukan
            # sesi mati: jangan flip logged_in (alasan sama di atas).
            self.emit("RollerCoin: user-power-data bukan JSON — pakai "
                      "bacaan power terakhir.")
            return (self.last_total_power, None)
        data = payload.get("data") or {}
        self.logged_in = True
        if not isinstance(data, dict):
            self.last_total_power = None
            self.last_games_power = None
            self.last_miners_power = None
            self.last_bonus_power = None
            return (None, None)
        total = parse_power_value(data.get("total"))
        games = parse_power_value(data.get("games"))
        power_field = parse_power_value(data.get("power"))
        current = parse_power_value(data.get("current_power"))
        # v4.5.9: miners — pakai field `miners` kalau ada; kalau tidak
        # ada, turunkan dari total - games - bonus (total =
        # games+miners+bonus); hasil negatif dijepit ke 0 (data
        # aneh, bukan miner negatif). Kalau total/games tidak
        # terbaca -> None, bukan 0 (belum terbaca != tidak punya).
        miners = parse_power_value(data.get("miners"))
        bonus = parse_power_value(data.get("bonus"))
        if miners is None and total is not None and games is not None:
            miners = total - games - (bonus or 0.0)
            if miners < 0:
                miners = 0.0
        self.last_total_power = total
        self.last_games_power = games
        self.last_miners_power = miners
        self.last_bonus_power = bonus
        if total is None and games is None and not self._power_shape_logged:
            self._power_shape_logged = True
            self.emit("RollerCoin: user-power-data sukses tapi "
                      "total/games tidak terbaca — keys="
                      f"{sorted(data.keys())}, total="
                      f"{str(data.get('total'))[:80]!r}, games="
                      f"{str(data.get('games'))[:80]!r}, miners="
                      f"{str(data.get('miners'))[:80]!r}")
        power = total
        if power is None:
            power = power_field
        if power is None:
            power = current
        if power is None:
            power = games
        balance = None
        _st, prof = self._api("GET", "/api/profile/user-profile-data")
        if isinstance(prof, dict):
            pdata = prof.get("data") or {}
            for key in ("balance", "total_balance", "btc_balance"):
                if pdata.get(key) is not None:
                    balance = parse_decimal_lenient(pdata.get(key))
                    break
        return (power, balance)

    def fetch_lifetime_game_stats(self):
        """-> (won, lost, total) int dari GET
        /api/profile/games-played-count, atau None kalau gagal.

        v4.5.19: angka lifetime ASLI akun (sejak registrasi) — sumber
        angka Won/Lost/Total Played di halaman /profile/profile-stats
        (JS bundle publik RollerCoin; probe tanpa auth menjawab 401
        seperti endpoint yang diketahui ada). Nilai respons STRING
        ("498") — di-parse ke int. Gagal (jaringan / 401 / success
        False / data bukan angka) -> None: snapshot tidak membawa
        field-nya dan APK memakai angka epoch. success False HARUS
        None — respons 401 tidak punya `data`, tanpanya akan terbaca
        (0, 0, 0) dan APK menampilkan 0. Timeout pendek (10 dtk)
        supaya snapshot() tidak tertahan lama kalau API RollerCoin
        lambat. TIDAK PERNAH mengubah logged_in — fetch_power di
        _refresh_power_for_snapshot sudah lebih dulu memverifikasi
        sesi; kegagalan di sini bukan bukti sesi mati. TIDAK
        disimpan ke file — angka milik RollerCoin, diambil live
        tiap snapshot."""
        try:
            status, payload = self._api(
                "GET", "/api/profile/games-played-count", timeout=10)
        except Exception:
            return None
        if status is None or status in (401, 403):
            return None
        if not isinstance(payload, dict) or not payload.get("success"):
            return None
        data = payload.get("data") or {}
        if not isinstance(data, dict):
            return None
        try:
            won = int(str(data.get("won", "0")).strip() or "0")
            lost = int(str(data.get("lost", "0")).strip() or "0")
            total = int(str(data.get("total", "0")).strip() or "0")
        except (TypeError, ValueError):
            return None
        if won < 0 or lost < 0 or total < 0:
            return None
        return (won, lost, total)

    def refresh_session(self):
        """Jaga sesi tetap hidup (buka ulang user-power-data).
        -> ("ok", pesan) | ("error", alasan)."""
        power, _balance = self.fetch_power()
        if self.logged_in:
            return ("ok", "sesi RollerCoin masih hidup "
                          f"(power: {power if power is not None else '-'})")
        return ("error", "sesi RollerCoin habis — login ulang dengan "
                         "kode baru dari email.")

    # -- main game -------------------------------------------------------
    def get_uid(self):
        """UID akun (userData.id di Redux) — dipakai sebagai kunci
        encode + path encode-data. Diambil dari
        GET /api/profile/user-profile-data (data.id) atau, kalau
        tidak ada, dari payload JWT access_token (sub/id).
        -> str uid atau None. Token TIDAK PERNAH ditulis ke log."""
        if getattr(self, "uid", None):
            return self.uid
        _st, prof = self._api("GET", "/api/profile/user-profile-data")
        if isinstance(prof, dict):
            data = prof.get("data") or {}
            for key in ("id", "user_id", "uid"):
                if data.get(key) is not None:
                    self.uid = str(data[key])
                    return self.uid
        token = self.access_token or ""
        parts = token.split(".")
        if len(parts) >= 2:
            try:
                padded = parts[1] + "=" * (-len(parts[1]) % 4)
                payload = json.loads(
                    base64.urlsafe_b64decode(padded).decode("utf-8"))
                for key in ("sub", "id", "user_id", "uid"):
                    if payload.get(key) is not None:
                        self.uid = str(payload[key])
                        return self.uid
            except Exception:
                pass
        return None

    def _ws_game_connect(self, timeout=20):
        """Buka WebSocket game wss://ws.rollercoin.com/cmd?token=...
        persis class Ca di bundle (token di query string, header
        Origin rollercoin.com). -> objek WS (websocket-client)
        atau None (lib belum terpasang / koneksi gagal — pemanggil
        mengubahnya jadi "error" yang jelas, bukan crash)."""
        if not self.access_token:
            return None
        try:
            import websocket
        except ImportError:
            return None
        url = ROLLERCOIN_GAME_WS_URL + "?token=" + self.access_token
        try:
            return websocket.create_connection(
                url, timeout=timeout,
                header=["Origin: https://rollercoin.com",
                        "User-Agent: Mozilla/5.0 (X11; Linux x86_64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/120.0 Safari/537.36"])
        except Exception as exc:
            self.emit(f"RollerCoin: WS game gagal connect: {exc}")
            return None

    @staticmethod
    def _ws_wait_cmd(ws, wanted, timeout=30):
        """Tunggu pesan WS dengan cmd di `wanted` (set str).
        -> (cmd, cmdval) atau (None, None) kalau timeout / WS mati /
        pesan bukan JSON. Pesan cmd lain dilewati."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                ws.settimeout(max(1.0, deadline - time.time()))
                raw = ws.recv()
            except Exception:
                return None, None
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            if not isinstance(msg, dict):
                continue
            cmd = msg.get("cmd")
            if cmd in wanted:
                return cmd, msg.get("cmdval")
        return None, None

    def _ws_games_data(self, ws, timeout=20):
        """Minta daftar game + level + cool_down lewat WS
        (games_data_request -> games_data_response, persis halaman
        Games di bundle). -> dict {game_number: {level, cool_down}}
        atau {} kalau tidak terjawab (pemanggil pakai level 1)."""
        try:
            ws.send(json.dumps({"cmd": "games_data_request"}))
        except Exception:
            return {}
        _cmd, val = self._ws_wait_cmd(ws, {"games_data_response"},
                                      timeout)
        out = {}
        if isinstance(val, list):
            for item in val:
                if not isinstance(item, dict):
                    continue
                try:
                    num = int(item.get("game_number"))
                except (TypeError, ValueError):
                    continue
                level = (item.get("level") or {}).get("level", 1)
                try:
                    level = int(level or 1)
                except (TypeError, ValueError):
                    level = 1
                out[num] = {"level": level,
                            "cool_down": item.get("cool_down", 0)}
        return out

    def _game_start(self, ws, uid, game_id):
        """Mulai satu game: encode {game_number} -> POST
        encode-start-game-data -> WS game_start_request -> tunggu
        game_start_response. -> (user_game_id, level) kalau sukses,
        ("error"/"blocked", alasan) kalau gagal."""
        name = ROLLERCOIN_GAME_NAMES.get(game_id, f"game {game_id}")
        try:
            encoded = rollercoin_encode({"game_number": game_id}, uid)
        except ImportError:
            return ("blocked", f"{name}: pycryptodome belum terpasang "
                               "di server — encode tidak bisa jalan.")
        _st, payload = self._api(
            "POST", "/api/game/encode-start-game-data/" + uid +
            "?seccode=", {"data": encoded})
        if not isinstance(payload, dict) or not payload.get("success"):
            return ("error", f"{name}: encode-start-game-data ditolak: "
                             + self._api_error(payload))
        try:
            ws.send(json.dumps({"cmd": "game_start_request",
                                "cmdval": payload.get("data")}))
        except Exception as exc:
            return ("error", f"{name}: WS game_start_request gagal: "
                             f"{exc}")
        _cmd, val = self._ws_wait_cmd(ws, {"game_start_response"}, 30)
        if not isinstance(val, dict) or not val.get("user_game_id"):
            return ("error", f"{name}: tidak ada game_start_response "
                             "dari RollerCoin (WS diam / sesi ditolak).")
        try:
            cool_down = float(val.get("cool_down") or 0)
        except (TypeError, ValueError):
            cool_down = 0
        if cool_down > 0:
            # v4.5.14: cooldown = SKIP, bukan error — play_game
            # meneruskannya sebagai kind "cooldown" (3-tuple dengan
            # sisa detik) supaya engine tidak menghitungnya gagal.
            return ("cooldown", f"{name}: masih cooling down "
                               f"({cool_down:.0f} dtk) — coba lagi nanti.",
                    cool_down)
        level = (val.get("level") or {}).get("level", 1)
        try:
            level = int(level or 1)
        except (TypeError, ValueError):
            level = 1
        return (val.get("user_game_id"), level)

    def _game_finish(self, ws, uid, game_id, user_game_id, score,
                     win_status=3):
        """Selesaikan satu game: encode {power, time, user_game_id,
        win_status} -> POST encode-data -> WS game_end_request ->
        tunggu game_finished_accepted / game_finished_error.
        -> ("ok", power_yang_diberikan) | ("error", alasan)."""
        name = ROLLERCOIN_GAME_NAMES.get(game_id, f"game {game_id}")
        payload_obj = {"power": int(score),
                       "time": int(time.time() * 1000),
                       "user_game_id": user_game_id,
                       "win_status": int(win_status)}
        try:
            encoded = rollercoin_encode(payload_obj, uid)
        except ImportError:
            return ("error", f"{name}: pycryptodome belum terpasang.")
        _st, payload = self._api(
            "POST", "/api/game/encode-data/" + uid, {"data": encoded})
        if not isinstance(payload, dict) or not payload.get("success"):
            return ("error", f"{name}: encode-data ditolak: "
                             + self._api_error(payload))
        try:
            ws.send(json.dumps({"cmd": "game_end_request",
                                "cmdval": payload.get("data")}))
        except Exception as exc:
            return ("error", f"{name}: WS game_end_request gagal: "
                             f"{exc}")
        cmd, val = self._ws_wait_cmd(
            ws, {"game_finished_accepted", "game_finished_error"}, 30)
        if cmd == "game_finished_error":
            return ("error", f"{name}: RollerCoin menolak hasil game: "
                             f"{val}")
        if cmd != "game_finished_accepted" or not isinstance(val, dict):
            return ("error", f"{name}: tidak ada game_finished_accepted "
                             "dari RollerCoin.")
        return ("ok", val.get("power"))

    def play_game(self, game_id, level=1, stop_fn=None, score_pct=None,
                  force_loss=False):
        """Mainkan satu game penuh seperti client web:
        WS connect -> games_data (level + cool_down) -> start ->
        tunggu durasi game -> finish -> tunggu accepted.
        -> ("ok", detail) | ("blocked", alasan) | ("error", alasan)
        | ("cooldown", alasan, sisa_detik) — v4.5.14: game yang
        masih cooling down = SKIP (bukan error); engine mencatatnya
        "cooldown" tanpa menambah consecutive_fails / memicu
        backoff.
        "ok" di sini baru berarti submit DITERIMA RollerCoin;
        VERIFIED/UNVERIFIED diputuskan engine dari DELTA POWER
        (lihat _play_one_game) — KECUALI game yang sengaja kalah
        (force_loss): itu dicatat "lost", bukan VERIFIED.
        Skor yang dikirim (v4.5.13, persentase manual user):
        skor maks level itu x persentase manual (+/-2%), win_status
        3 (menang). Kalau force_loss: skor RENDAH (5-15% dari maks)
        + win_status 1 (kalah) — lihat ROLLERCOIN_LOSE_* (nilai
        kalah 1 BELUM terverifikasi dari bundle; kalau RollerCoin
        menolak finish itu, game tetap tercatat kalah).
        Jeda start -> finish = durasi nominal game supaya delta
        waktu masuk akal; stop_fn() True = berhenti (Stop dari APK).
        TIDAK ADA skor yang dikirim sebelum encode terbukti di sini —
        encode sudah terverifikasi offline (Python vs referensi Node
        dari kode JS asli, 5 test vector sepakat byte-for-byte)."""
        name = ROLLERCOIN_GAME_NAMES.get(game_id, f"game {game_id}")
        if not self.logged_in:
            # v4.5.8: jangan langsung menyerah — token impor Web bisa
            # kedaluwarsa di tengah loop (game 6, 14:20:26 WIB, jatuh
            # ke "belum login" padahal snapshot logged_in=True karena
            # fetch_power sempat BrokenPipe). Coba refresh + baca
            # power dulu; baru menyerah kalau tetap tidak login.
            recovered = False
            if self.access_token and self.refresh_access_token():
                self.fetch_power()
                recovered = self.logged_in
            if not recovered:
                return ("error", f"{name}: belum login — login dulu "
                                 "dengan kode dari email.")
        # v4.5.10: refresh PROAKTIF sebelum game dimulai — jangan
        # menunggu 401 di tengah game. Token impor Web hidup ~15
        # menit; satu game 40-70 detik + jeda antar game, jadi
        # token yang masih hidup di awal game bisa mati sebelum
        # finish (game 8 Coin Flip, 15:28:46 WIB).
        if not self.ensure_fresh_token():
            return ("error", f"{name}: belum login — login dulu "
                             "dengan kode dari email.")
        if game_id not in ROLLERCOIN_GAME_NAMES:
            return ("error", f"Tidak ada game {game_id}.")
        uid = self.get_uid()
        if not uid:
            return ("error", f"{name}: UID akun tidak terbaca dari "
                             "profil — login ulang, lalu coba lagi.")
        ws = self._ws_game_connect()
        if ws is None:
            return ("error", f"{name}: tidak bisa connect WS game "
                             "(websocket-client belum terpasang / "
                             "jaringan ke ws.rollercoin.com gagal).")
        try:
            for cmd in ("game_state_request", "get_global_settings"):
                try:
                    ws.send(json.dumps({"cmd": cmd}))
                except Exception:
                    pass
            games = self._ws_games_data(ws)
            info = games.get(game_id) or {}
            lvl = int(info.get("level") or level or 1)
            try:
                cool_down = float(info.get("cool_down") or 0)
            except (TypeError, ValueError):
                cool_down = 0
            if cool_down > 0:
                # v4.5.14: cooldown = SKIP (3-tuple dengan sisa
                # detik), bukan "error" — dulu ini menambah
                # consecutive_fails dan memicu backoff 10-60 mnt.
                return ("cooldown", f"{name}: masih cooling down "
                                    f"({cool_down:.0f} dtk).",
                        cool_down)
            started = self._game_start(ws, uid, game_id)
            if isinstance(started, tuple) and len(started) == 3 and \
                    started[0] == "cooldown":
                # v4.5.14: cooldown dari game_start_response —
                # teruskan apa adanya (bukan error, bukan retry).
                return started
            if isinstance(started, tuple) and len(started) == 2 and \
                    started[0] in ("error", "blocked"):
                if started[0] == "error" and \
                        "Not authorized" in str(started[1]) and \
                        self.refresh_access_token():
                    # v4.5.10: token mati persis saat start — refresh
                    # + WS baru (token baru) + start ulang sekali.
                    self.emit(f"RollerCoin: start {name} ditolak "
                              "(token kedaluwarsa) — refresh + coba lagi.")
                    ws2 = self._ws_game_connect()
                    if ws2 is not None:
                        try:
                            ws.close()
                        except Exception:
                            pass
                        ws = ws2
                        started = self._game_start(ws, uid, game_id)
                if isinstance(started, tuple) and len(started) == 2 and \
                        started[0] in ("error", "blocked"):
                    return started
            user_game_id, lvl = started
            # v4.5.12: level ASLI dari game_start_response disimpan —
            # engine + snapshot memakainya (bukan asumsi Lv1).
            self.game_levels[game_id] = lvl
            # v4.5.13: skor = maks level x persentase manual user
            # (+/-2%); game yang sengaja kalah = skor rendah 5-15%
            # + win_status 1 (bukan 3).
            max_score = ROLLERCOIN_SCORE_MAX[game_id].get(lvl) or \
                ROLLERCOIN_SCORE_MAX[game_id][1]
            if force_loss:
                score = rollercoin_lose_score(max_score)
                win_status = ROLLERCOIN_WIN_STATUS_LOSE
            else:
                score = rollercoin_adjusted_score(
                    max_score,
                    ROLLERCOIN_SCORE_PCT_DEFAULT
                    if score_pct is None else score_pct)
                win_status = ROLLERCOIN_WIN_STATUS_WIN
            self.last_score = score
            self.last_win_status = win_status
            duration = ROLLERCOIN_GAME_DURATION_S.get(game_id, 40)
            end = time.time() + duration
            last_ping = 0.0
            while time.time() < end:
                if stop_fn is not None and stop_fn():
                    return ("error", f"{name}: dihentikan (Stop).")
                # v4.5.8: JANGAN tidur buta selama durasi game — WS
                # game mati kalau dibiarkan diam. Bukti live: game
                # 1-3 (durasi 40 dtk) lolos, game 4/5/7/8 (60-70 dtk)
                # gagal "tidak ada game_finished_accepted" — WS
                # ditutup server karena ping-nya tidak dijawab selama
                # tidur. recv() 1 dtk sekali (menjawab ping otomatis
                # jadi pong), kirim ping tiap 10 dtk, reconnect kalau
                # putus — game tetap jalan di server (user_game_id),
                # finish nanti dikirim lewat WS baru.
                try:
                    ws.settimeout(1.0)
                    ws.recv()
                except Exception as exc:
                    exc_name = type(exc).__name__
                    if exc_name == "WebSocketTimeoutException" or \
                            "timed out" in str(exc).lower() or \
                            "timeout" in str(exc).lower():
                        pass
                    else:
                        self.emit(f"RollerCoin: WS game putus saat "
                                  f"menunggu {name} — reconnect.")
                        try:
                            ws.close()
                        except Exception:
                            pass
                        ws = self._ws_game_connect()
                        if ws is None:
                            return ("error", f"{name}: WS game putus "
                                            "dan reconnect gagal.")
                if time.time() - last_ping >= 10:
                    last_ping = time.time()
                    try:
                        ws.ping()
                    except Exception:
                        pass
            # v4.5.10: token bisa kedaluwarsa SELAMA menunggu durasi
            # game (40-70 detik) — refresh proaktif SEBELUM finish,
            # dan sambung ulang WS dengan token baru kalau token
            # berubah (WS lama dibuka dengan token lama).
            token_before_finish = self.access_token
            if not self.ensure_fresh_token():
                return ("error", f"{name}: belum login — login dulu "
                                 "dengan kode dari email.")
            if self.access_token != token_before_finish:
                ws2 = self._ws_game_connect()
                if ws2 is None:
                    return ("error", f"{name}: WS game putus setelah "
                                     "refresh token dan reconnect gagal.")
                try:
                    ws.close()
                except Exception:
                    pass
                ws = ws2
            kind, result = self._game_finish(ws, uid, game_id,
                                             user_game_id, score, win_status)
            if kind != "ok" and "Not authorized" in str(result):
                # v4.5.10: finish ditolak 401 padahal start lolos
                # (game 8 Coin Flip, 15:28:46 WIB) — refresh +
                # WS baru + finish ulang sekali (encode ulang,
                # user_game_id sama).
                if self.refresh_access_token():
                    ws2 = self._ws_game_connect()
                    if ws2 is not None:
                        try:
                            ws.close()
                        except Exception:
                            pass
                        ws = ws2
                        self.emit(f"RollerCoin: finish {name} ditolak "
                                  "(token kedaluwarsa) — refresh + "
                                  "coba lagi lewat WS baru.")
                        kind, result = self._game_finish(
                            ws, uid, game_id, user_game_id, score, win_status)
            if kind != "ok" and \
                    "tidak ada game_finished_accepted" in str(result):
                # v4.5.8: finish tidak terjawab kemungkinan WS mati
                # persis di ujung — coba sekali lagi lewat WS baru
                # (encode ulang, user_game_id sama).
                ws2 = self._ws_game_connect()
                if ws2 is not None:
                    try:
                        ws.close()
                    except Exception:
                        pass
                    ws = ws2
                    self.emit(f"RollerCoin: finish {name} tidak "
                              "terjawab — coba lagi lewat WS baru.")
                    kind, result = self._game_finish(
                        ws, uid, game_id, user_game_id, score, win_status)
            if kind != "ok":
                return (kind, result)
            outcome_note = (" (KALAH disengaja — skor rendah)"
                            if force_loss else "")
            return ("ok", f"{name}: hasil diterima RollerCoin "
                          f"(skor {score}, power WS: {result})"
                          f"{outcome_note}")
        finally:
            try:
                ws.close()
            except Exception:
                pass
class RollerCoinEngine:
    """Engine RollerCoin — loop 15 mini-game lewat server.

    Phase: stopped|idle|login|waiting_code|waiting_captcha|running|
    backoff|blocked. Default STOPPED (ROLLERCOIN_ENABLED=0); start
    manual lewat POST /rollercoin/control atau tombol /status."""

    def __init__(self):
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.code_event = threading.Event()
        self.started_at = time.time()
        self.phase = "stopped"
        self.enabled = Config.rollercoin_enabled
        self.running = False
        self.configured = Config.rollercoin_configured()
        self.email_masked = (mask_email(Config.rollercoin_email)
                             if Config.rollercoin_email else "-")
        self.power = None
        self.balance = None
        # v4.5.9: breakdown power (GH/s mentah, sama seperti power):
        # games_power = sementara (main game, habis ±24 jam),
        # miners_power = permanen (miner yang dimiliki).
        self.games_power = None
        self.miners_power = None
        self.total_verified_games = 0
        self.total_verified_power = 0.0
        self.total_failed = 0
        self.consecutive_fails = 0
        self.backoff_cycle = 0
        self.backoff_until = None
        self.last_game = None
        self.history = []
        self.log_lines = deque(maxlen=MAX_LOG_LINES)
        self.last_tasks = {}  # str(game_id) -> {outcome, detail, time}
        self.client = None
        self.thread = None
        self.blocked_reason = None
        self.blocked_at = None
        self.blocked_task = None
        self.current_game = None
        self.last_refresh_at = None
        self._last_power_refresh_at = None  # v4.5.9: throttle baca-ulang
        # power live di snapshot() (auto-update miner baru).
        self.loop_count = 0  # putaran penuh 1-15 yang selesai (v4.5.8:
        # APK menampilkan Loop: 0 selamanya karena server tidak
        # mengirim hitungan loop — "data pada nol" 9 Des 2026 21:26)
        self.needs_captcha = False
        # v4.5.16: throttle solver captcha Waryono — run_loop memanggil
        # _ensure_login tiap 30 dtk saat waiting_captcha; tanpa throttle
        # tiap retry = 1 submit baru ke Waryono (0,5 token/30 dtk).
        # Solver dicoba maks 1x per 5 menit; gagal -> tunggu 5 menit
        # lagi (atau selesaikan manual di Tab Web). Direset saat login
        # berhasil (lihat _attempt_captcha_solver).
        self._captcha_solver_next_retry_at = 0.0
        self.enabled_games = set(ROLLERCOIN_GAME_NAMES)
        self.task_counts = {}
        # v4.5.12: level ASLI tiap game (dari client.game_levels,
        # diisi tiap play_game) — {} = belum diketahui, tampil
        # "Lv —" di APK, bukan Lv1 palsu.
        self.game_levels = {}
        # v4.5.13: anti-detect manual (diatur user di Pengaturan APK,
        # dikirim via /rollercoin/control action=set_anti_detect).
        # SATU persentase skor manual (50-100%, default 85%) — tidak
        # ada mode event/normal; peluang kalah (0-30%, default 15%);
        # jeda antar game acak (default 10-60 dtk).
        self.score_pct = ROLLERCOIN_SCORE_PCT_DEFAULT
        self.lose_pct = ROLLERCOIN_LOSE_PCT_DEFAULT
        self.delay_min_s = ROLLERCOIN_DELAY_MIN_DEFAULT_S
        self.delay_max_s = ROLLERCOIN_DELAY_MAX_DEFAULT_S
        # v4.5.14: backoff RollerCoin bisa diatur dari APK (awal +
        # cap, menit) — default baru 5 / 15 (dulu ladder tetap
        # [10, 20, 30, 60]).
        self.backoff_base_min = ROLLERCOIN_BACKOFF_BASE_DEFAULT_MIN
        self.backoff_cap_min = ROLLERCOIN_BACKOFF_CAP_DEFAULT_MIN
        # Urutan game loop yang sedang berjalan (di-shuffle tiap
        # loop) — tampil di snapshot + log supaya terlihat.
        self.loop_order = []
        self.total_lost_games = 0
        # v4.5.15: pulihkan counter kumulatif dari file (best-effort)
        # — lihat _load_stats: tanpa ini tiap restart proses semua
        # counter mulai 0 lagi (akar Bug 1).
        self._load_stats()

    # -- log & state ------------------------------------------------------
    def emit(self, text):
        stamp = datetime.now(timezone.utc).astimezone().strftime("%H:%M:%S")
        line = f"{stamp} {text}"
        with self.lock:
            self.log_lines.append(line)
        log.info(text)

    def _set_phase(self, phase):
        with self.lock:
            self.phase = phase

    def _clear_login_block(self):
        """Bersihkan status blokir LOGIN yang basi (v4.5.18).

        needs_captcha / blocked_reason / blocked_task hanya bermakna
        saat engine BENAR-BENAR butuh captcha/kode untuk lanjut.
        Begitu login terkonfirmasi hidup (fetch_power lolos, sesi
        tersimpan pulih, game terverifikasi), ketiganya harus bersih
        — kalau tidak, flag nyangkut True sementara game jalan dan
        APK memaksa Tab Web ke /sign-in walau sesi hidup (live 10 Des
        2026 21:30 WIB: needs_captcha True + blocked_reason captcha
        padahal status running + VERIFIED terus). Akarnya:
        _ensure_login hanya MENYALAKAN flag saat login mati, tapi
        cabang "login hidup" tidak pernah membersihkannya — jadi
        episode captcha yang pulih sendiri (refresh sukses pada
        percobaan berikutnya) meninggalkan flag basi selamanya.
        Hanya membersihkan blokir LOGIN ("rollercoin-login"); blokir
        game ("rollercoin-game") tidak disentuh."""
        with self.lock:
            self.needs_captcha = False
            if self.blocked_task in (None, "rollercoin-login"):
                self.blocked_reason = None
                self.blocked_task = None

    def _set_power(self, power, balance, games_power=None,
                   miners_power=None):
        with self.lock:
            if power is not None:
                self.power = power
            if balance is not None:
                self.balance = balance
            # v4.5.9: breakdown hanya ditimpa kalau terbaca (bukan
            # None) — bacaan gagal tidak menghapus breakdown terakhir.
            if games_power is not None:
                self.games_power = games_power
            if miners_power is not None:
                self.miners_power = miners_power

    def _refresh_power_for_snapshot(self):
        """Baca-ulang power live untuk snapshot() — v4.5.9, auto-update
        miner baru (permintaan NealZz 22:04 WIB: "total power sama
        miner hrus auto update klo ad miner baru").

        Alasan: engine.power sebelumnya HANYA diperbarui _ensure_login
        (tiap iterasi loop — satu putaran 15 game bisa belasan menit —
        dan TIDAK PERNAH saat engine STOPPED). Jadi miner baru yang
        dipasang lewat Tab Web tidak akan tampil di Dashboard sampai
        loop berikutnya. Sekarang snapshot() — yang dibaca APK tiap
        10 detik — membaca ulang user-power-data (throttle 10 detik,
        seirama poll APK) selama engine sudah login, jadi Total Power
        + Power Miner berubah sendiri tanpa restart APK / tombol
        refresh. Gagal baca = diam (pakai bacaan terakhir); TIDAK
        PERNAH melempar ke pemanggil snapshot()."""
        client = self.client
        if client is None or not getattr(client, "logged_in", False):
            return
        now = time.time()
        if (self._last_power_refresh_at is not None
                and now - self._last_power_refresh_at
                < ROLLERCOIN_POWER_REFRESH_MIN_S):
            return
        self._last_power_refresh_at = now
        try:
            power, balance = client.fetch_power()
        except Exception:
            return
        if getattr(client, "logged_in", False):
            self._set_power(power, balance,
                            getattr(client, "last_games_power", None),
                            getattr(client, "last_miners_power", None))

    def _set_last_game(self, game_id, outcome, detail, extra=None):
        with self.lock:
            info = {
                "outcome": outcome,
                "detail": detail,
                "time": datetime.now(timezone.utc).astimezone().strftime(
                    "%Y-%m-%d %H:%M:%S"),
            }
            if extra:
                info.update(extra)
            self.last_tasks[str(game_id)] = info
            self.last_game = dict(info)
            self.last_game["game_id"] = game_id
            self.last_game["game"] = ROLLERCOIN_GAME_NAMES.get(game_id, "?")

    def _refresh_config(self):
        self.configured = Config.rollercoin_configured()
        self.email_masked = (mask_email(Config.rollercoin_email)
                             if Config.rollercoin_email else "-")

    def _get_client(self):
        if self.client is None:
            self.client = RollerCoinClient(
                self.emit, fingerprint=self._load_fingerprint())
            self._load_session()
        return self.client

    def _load_fingerprint(self):
        """Fingerprint stabil buatan server (UUID, disimpan di file
        sesi). Asli: FingerprintJS di browser; server memakai UUID
        stabil supaya captcha-status konsisten antar restart."""
        try:
            with open(rollercoin_session_path()) as fh:
                data = json.load(fh)
            if data.get("fingerprint"):
                return data["fingerprint"]
        except Exception:
            pass
        return str(uuid.uuid4())

    # -- sesi (best-effort, mode 0600, token TIDAK PERNAH di-log) --------
    def _save_session(self):
        if self.client is None:
            return
        try:
            cookies = {}
            jar = getattr(self.client.session, "cookies", None)
            if jar is not None:
                try:
                    cookies = requests.utils.dict_from_cookiejar(jar)
                except Exception:
                    cookies = {}
            data = {
                "cookies": cookies,
                "fingerprint": self.client.fingerprint,
                "user_id": self.client.user_id,
                "code_id": self.client.code_id,
                "access_token": self.client.access_token,
                "refresh_token": self.client.refresh_token,
                "csrf_token": self.client.csrf_token,
            }
            # v4.5.11: tulis atomik (tmp + os.replace) — kalau proses
            # mati/redeploy tepat saat menulis, file lama tetap utuh
            # dan tidak corrupt; sesi tersimpan tetap bisa dipulihkan.
            path = rollercoin_session_path()
            tmp = path + ".tmp"
            with open(tmp, "w") as fh:
                json.dump(data, fh)
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
            # v4.5.15: tiap sesi disimpan, statistik kumulatif ikut
            # disimpan (refresh/login/import = titik simpan gratis).
            self._save_stats()
        except Exception as exc:
            self.emit(f"RollerCoin: simpan sesi gagal (best-effort): {exc}")

    def _load_session(self):
        try:
            with open(rollercoin_session_path()) as fh:
                data = json.load(fh)
        except Exception:
            return
        try:
            jar = getattr(self.client.session, "cookies", None)
            if jar is not None and data.get("cookies"):
                requests.utils.add_dict_to_cookiejar(
                    jar, data["cookies"])
            self.client.access_token = data.get("access_token")
            self.client.refresh_token = data.get("refresh_token")
            self.client.csrf_token = data.get("csrf_token")
            self.client.user_id = data.get("user_id")
            self.client.code_id = data.get("code_id")
            # v4.5.11: catat di log kalau ada sesi tersimpan yang
            # dimuat (tanpa nilai token) — supaya kelihatan apakah
            # sesi selamat dari redeploy atau hilang.
            if data.get("refresh_token"):
                self.emit("RollerCoin: sesi tersimpan dimuat dari file — "
                          "mencoba pulihkan login tanpa kode baru.")
        except Exception as exc:
            self.emit(f"RollerCoin: muat sesi gagal (best-effort): {exc}")

    # -- statistik kumulatif (file, v4.5.15 — Bug 1) ----------------------
    def _save_stats(self):
        """Simpan counter kumulatif ke rollercoin_stats.json (atomik,
        mode 0600, best-effort — gagal simpan tidak boleh mengganggu
        loop). Dipanggil tiap game VERIFIED, tiap loop selesai, dan
        tiap _save_session (refresh/login/import). Hanya angka — TIDAK
        ADA token di file ini."""
        try:
            with self.lock:
                data = {
                    "total_verified_games": int(self.total_verified_games),
                    "total_verified_power": float(self.total_verified_power),
                    "total_failed": int(self.total_failed),
                    "total_lost_games": int(self.total_lost_games),
                    "loop_count": int(self.loop_count),
                    "task_counts": {
                        str(k): {"verified": int(v.get("verified", 0))}
                        for k, v in self.task_counts.items()
                    },
                    "game_levels": {
                        str(k): int(v) for k, v in self.game_levels.items()
                    },
                }
            path = rollercoin_stats_path()
            tmp = path + ".tmp"
            with open(tmp, "w") as fh:
                json.dump(data, fh)
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        except Exception as exc:
            self.emit(f"RollerCoin: simpan statistik gagal (best-effort): {exc}")

    def _load_stats(self):
        """Pulihkan counter kumulatif dari rollercoin_stats.json
        (dipanggil di __init__). File hilang/rusak = mulai dari 0
        (tanpa crash) — nilai lama yang tidak terselamatkan tetap
        ditutup high-water mark APK (Admin v1.0.6)."""
        try:
            with open(rollercoin_stats_path()) as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                return
            with self.lock:
                self.total_verified_games = int(data.get("total_verified_games", 0) or 0)
                self.total_verified_power = float(data.get("total_verified_power", 0.0) or 0.0)
                self.total_failed = int(data.get("total_failed", 0) or 0)
                self.total_lost_games = int(data.get("total_lost_games", 0) or 0)
                self.loop_count = int(data.get("loop_count", 0) or 0)
                counts = data.get("task_counts") or {}
                if isinstance(counts, dict):
                    self.task_counts = {
                        str(k): {"verified": int((v or {}).get("verified", 0))}
                        for k, v in counts.items()
                        if isinstance(v, dict)
                    }
                levels = data.get("game_levels") or {}
                if isinstance(levels, dict):
                    self.game_levels = {
                        int(k): int(v) for k, v in levels.items()
                        if str(k).isdigit()
                    }
        except Exception:
            return

    def _restore_saved_session(self):
        """Pulihkan login dari sesi tersimpan (file) — v4.5.11.

        Dipanggil sekali di awal run_loop, SETELAH _get_client()
        (yang memuat file sesi). Kalau ada refresh_token: refresh
        proaktif (ensure_fresh_token — sudah diperbaiki v4.5.10)
        lalu verifikasi dengan fetch_power. -> True kalau engine
        sudah login tanpa kode/captcha baru, False kalau tidak ada
        sesi tersimpan / refresh gagal (loop lanjut ke jalur kode
        seperti biasa — TIDAK PERNAH menebak kode).
        Token hasil refresh langsung disimpan (_save_session)."""
        client = self.client
        if client is None or not client.refresh_token:
            return False
        try:
            if not client.ensure_fresh_token():
                self.emit("RollerCoin: refresh sesi tersimpan gagal — "
                          "login ulang di Tab Web lalu tekan "
                          "'Pakai Login Ini'.")
                return False
            power, balance = client.fetch_power()
            if not client.logged_in:
                self.emit("RollerCoin: sesi tersimpan tidak bisa "
                          "dipakai lagi — login ulang di Tab Web lalu "
                          "tekan 'Pakai Login Ini'.")
                return False
            self._set_power(power, balance, client.last_games_power,
                            client.last_miners_power)
            self._save_session()
            # v4.5.18: sesi hidup lagi -> blokir login basi dibersihkan.
            self._clear_login_block()
            self.emit("RollerCoin: sesi tersimpan dipulihkan — login "
                      "tanpa kode baru.")
            return True
        except Exception as exc:
            self.emit(f"RollerCoin: pulihkan sesi tersimpan gagal: {exc}")
            return False

    # -- start / stop / kode ("mode aman") --------------------------------
    def request_start(self):
        """Start manual (POST /rollercoin/control atau tombol /status).
        -> (ok, pesan)."""
        with self.lock:
            self._refresh_config()
            if not self.configured:
                return (False, "Isi ROLLERCOIN_EMAIL di Environment "
                               "Variables Railway dulu, lalu tekan Start "
                               "lagi.")
            if self.thread is not None and self.thread.is_alive():
                return (True, "Engine RollerCoin sudah jalan.")
            self.enabled = True
            self.blocked_reason = None
            self.blocked_at = None
            self.blocked_task = None
            self.needs_captcha = False
            self.stop_event.clear()
            self.code_event.clear()
            self.thread = threading.Thread(target=self.run_loop,
                                           daemon=True,
                                           name="rollercoin-loop")
            self.thread.start()
            # v4.5.8: loop dimulai/dihentikan masuk recent_log supaya
            # Activity Log APK lengkap (bukan hanya hasil game).
            self.emit(f"RollerCoin: loop dimulai — "
                      f"{len(self.enabled_games)} game aktif.")
            return (True, "Engine RollerCoin dimulai.")

    def request_stop(self):
        """Stop manual. Task yang sedang jalan diselesaikan dulu sampai
        titik cek berikutnya; thread keluar sendiri. -> (True, pesan)."""
        with self.lock:
            self.enabled = False
            self.stop_event.set()
            self.code_event.set()
            self.emit("RollerCoin: loop dihentikan.")
            return (True, "Engine RollerCoin dihentikan.")

    def request_send_code(self):
        """Minta kode login baru ke email (dipanggil dari thread Flask).
        -> (ok, pesan)."""
        client = self._get_client()
        with self.lock:
            if not self.configured:
                return (False, "Isi ROLLERCOIN_EMAIL di Environment "
                               "Variables Railway dulu.")
        if client.code_id:
            kind, msg = client.resend_code()
        else:
            kind, msg = client.request_code(Config.rollercoin_email)
        if kind == "needs_captcha":
            # v4.5.16: coba solver Waryono dulu — DI LUAR self.lock
            # (solve bisa makan waktu sampai 180 dtk polling; jangan
            # tahan lock engine selama itu). Berhasil -> lanjut ke
            # cabang code_sent di bawah.
            solved, _info = self._attempt_captcha_solver(client)
            if solved == "solved":
                kind, msg = ("code_sent", "captcha ter-solve via "
                             "Waryono — kode dikirim ke email.")
        with self.lock:
            if kind == "needs_captcha":
                self.needs_captcha = True
                self._set_phase("waiting_captcha")
                self.blocked_reason = msg
                self.emit(f"RollerCoin: {msg}")
                return (False, msg)
            if kind == "code_sent":
                self.needs_captcha = False
                self.code_event.clear()
                if self.phase not in ("running",):
                    self._set_phase("waiting_code")
                self.emit("RollerCoin: kode login dikirim ke email — "
                          "masukkan kode lewat APK.")
                return (True, msg)
            self.blocked_reason = msg
            return (False, msg)

    def request_code(self, code):
        """Kirim kode login dari APK (POST /rollercoin/control atau
        formulir di /status). Dipanggil dari thread Flask. Kode TIDAK
        PERNAH ditulis ke log/JSON, dan langsung dibuang setelah
        dipakai. -> (ok, pesan)."""
        code = (code or "").strip()
        if not code:
            return (False, "Kode login kosong.")
        client = self._get_client()
        with self.lock:
            if self.phase not in ("waiting_code", "waiting_captcha",
                                  "login", "blocked", "idle", "running"):
                return (False, "Engine RollerCoin tidak sedang menunggu "
                               "kode login.")
        kind, msg = client.submit_code(code)
        code = None  # buang kode segera setelah dipakai
        with self.lock:
            if kind == "ok":
                self.needs_captcha = False
                self.blocked_reason = None
                self.code_event.set()
                self._save_session()
                self.emit("RollerCoin: kode diterima — login dilanjutkan.")
                return (True, "Kode diterima, login RollerCoin "
                              "dilanjutkan.")
            self.emit(f"RollerCoin: kode ditolak: {msg}")
            return (False, f"{msg} Kirim ulang dengan kode terbaru "
                           "dari email.")

    def import_web_session(self, access_token, refresh_token,
                           csrf_token=None):
        """Pakai sesi login Tab Web untuk engine (action
        /rollercoin/control "set_session", v4.5.5). Token TIDAK
        PERNAH ditulis ke log. -> (ok, pesan).

        v4.5.17 (single-holder, SESSION-LIFETIME.md): set_session
        HANYA diterima saat engine sedang TIDAK login. Kalau engine
        masih login, dorongan ditolak mentah-mentah supaya token
        engine yang sehat tidak tercabut oleh token WebView basi
        (race rotating refresh token). Tujuan asli set_session memang
        hanya pemulihan saat engine logout — APK didorong token
        hanya saat logout (perbaikan sisi APK menyusul); tombol
        "Pakai Login Ini" dipakai hanya saat engine logout."""
        client = self._get_client()
        with self.lock:
            if getattr(client, "logged_in", False):
                self.emit("RollerCoin: set_session ditolak — engine "
                          "masih login, sesi tidak diganti.")
                return (False, "Engine masih login — sesi tidak "
                               "diganti. Tutup Tab Web dan biarkan bot "
                               "jalan; pakai 'Pakai Login Ini' hanya "
                               "saat engine logout.")
        kind, msg = client.import_web_session(
            access_token, refresh_token, csrf_token)
        with self.lock:
            if kind == "ok":
                self.needs_captcha = False
                self.blocked_reason = None
                self.blocked_task = None
                if self.phase in ("stopped", "blocked", "login",
                                  "waiting_code", "waiting_captcha"):
                    self._set_phase("idle")
                self._save_session()
                self.emit("RollerCoin: sesi Web dipakai untuk bot — "
                          "engine ikut login.")
                return (True, msg)
            self.emit(f"RollerCoin: impor sesi Web gagal: {msg}")
            return (False, msg)

    def set_games(self, game_ids):
        """Atur game yang toggle ON (dari APK). game_ids: iterable int.
        -> (ok, pesan)."""
        try:
            wanted = {int(g) for g in game_ids}
        except (TypeError, ValueError):
            return (False, "Daftar game tidak valid.")
        wanted &= set(ROLLERCOIN_GAME_NAMES)
        if not wanted:
            return (False, "Pilih minimal 1 game.")
        with self.lock:
            self.enabled_games = wanted
        self.emit(f"RollerCoin: game aktif = {sorted(wanted)} "
                  f"({len(wanted)}/15).")
        return (True, f"Game aktif: {len(wanted)}/15.")

    def toggle_game(self, game_id):
        """Toggle satu game ON/OFF. -> (ok, pesan)."""
        try:
            gid = int(game_id)
        except (TypeError, ValueError):
            return (False, "ID game tidak valid.")
        if gid not in ROLLERCOIN_GAME_NAMES:
            return (False, f"Tidak ada game {game_id}.")
        with self.lock:
            if gid in self.enabled_games:
                self.enabled_games.discard(gid)
                state = "OFF"
            else:
                self.enabled_games.add(gid)
                state = "ON"
        name = ROLLERCOIN_GAME_NAMES[gid]
        return (True, f"{name}: {state} "
                      f"({len(self.enabled_games)}/15 aktif).")

    def set_anti_detect(self, score_pct=None, lose_pct=None,
                        delay_min_s=None, delay_max_s=None,
                        backoff_base_min=None, backoff_cap_min=None):
        """Atur anti-detect manual dari APK (v4.5.13,
        /rollercoin/control action=set_anti_detect).
        - score_pct: persentase skor manual user (50-100%, default
          85) — dipakai SEMUA game, tidak ada mode event/normal.
        - lose_pct: peluang tiap game sengaja KALAH (0-30%, default
          15) — game kalah = skor rendah 5-15% + win_status 1.
        - delay_min_s / delay_max_s: rentang jeda acak antar game
          (detik, default 10-60; min dijepit 1-300, max dijepit
          min-300). Nilai yang tidak diberikan (None) tidak diubah.
        - backoff_base_min / backoff_cap_min (v4.5.14): awal +
          cap backoff RollerCoin (menit, default 5 / 15; base
          dijepit 1-60, cap dijepit base-120). Tangga backoff =
          base, 2x base, ... dijepit cap.
        -> (ok, pesan). Disimpan di engine (in-memory); hilang saat
        redeploy — APK mengirim ulang pengaturannya tiap poll kalau
        berbeda (lihat MainActivity)."""
        with self.lock:
            if score_pct is not None:
                self.score_pct = rollercoin_clamp_score_pct(score_pct)
            if lose_pct is not None:
                self.lose_pct = rollercoin_clamp_lose_pct(lose_pct)
            if delay_min_s is not None or delay_max_s is not None:
                try:
                    new_min = float(delay_min_s) \
                        if delay_min_s is not None else self.delay_min_s
                except (TypeError, ValueError):
                    new_min = self.delay_min_s
                try:
                    new_max = float(delay_max_s) \
                        if delay_max_s is not None else self.delay_max_s
                except (TypeError, ValueError):
                    new_max = self.delay_max_s
                new_min = max(1.0, min(300.0, new_min))
                new_max = max(new_min, min(300.0, new_max))
                self.delay_min_s = new_min
                self.delay_max_s = new_max
            if backoff_base_min is not None or backoff_cap_min is not None:
                try:
                    new_base = float(backoff_base_min) \
                        if backoff_base_min is not None \
                        else self.backoff_base_min
                except (TypeError, ValueError):
                    new_base = self.backoff_base_min
                try:
                    new_cap = float(backoff_cap_min) \
                        if backoff_cap_min is not None \
                        else self.backoff_cap_min
                except (TypeError, ValueError):
                    new_cap = self.backoff_cap_min
                new_base = max(1.0, min(60.0, new_base))
                new_cap = max(new_base, min(120.0, new_cap))
                self.backoff_base_min = new_base
                self.backoff_cap_min = new_cap
            msg = (f"Anti-detect: skor {self.score_pct}%, kalah "
                   f"{self.lose_pct}%, jeda {self.delay_min_s:.0f}-"
                   f"{self.delay_max_s:.0f} dtk, backoff "
                   f"{self.backoff_base_min:.0f}-"
                   f"{self.backoff_cap_min:.0f} mnt.")
        self.emit(f"RollerCoin: {msg}")
        return (True, msg)

    def get_session_tokens(self):
        """Ambil pasangan token engine untuk sinkronisasi ke Tab Web
        (v4.5.13, /rollercoin/control action=get_session_tokens).
        Dipakai APK tiap poll status: kalau token WebView beda dengan
        token engine (refresh engine merotasi token), APK menulis
        pasangan segar ke localStorage WebView + salinan SecureStore.
        Token HANYA keluar lewat endpoint control ini (dilindungi
        STATUS_TOKEN sama seperti action lain) — TIDAK PERNAH masuk
        GET / snapshot atau log. -> (ok, dict/pesan)."""
        client = self._get_client()
        with self.lock:
            if not getattr(client, "logged_in", False):
                return (False, "Engine belum login — tidak ada sesi "
                               "yang bisa disinkronkan ke Tab Web.")
            if not client.access_token or not client.refresh_token:
                return (False, "Engine login tapi token tidak terbaca "
                               "— login ulang di Tab Web lalu tekan "
                               "'Pakai Login Ini'.")
            return (True, {
                "access_token": client.access_token,
                "refresh_token": client.refresh_token,
                "csrf_token": client.csrf_token,
            })

    def start(self):
        """Jalur boot (ROLLERCOIN_ENABLED=1). Tidak jalan kalau email
        kosong — phase idle + pesan, bukan crash."""
        if not self.enabled:
            return
        ok, msg = self.request_start()
        if not ok:
            self.emit(f"RollerCoin: {msg}")
            self._set_phase("idle")

    # -- loop -------------------------------------------------------------
    def _sleep_interruptible(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if self.stop_event.is_set():
                return False
            time.sleep(min(1.0, end - time.time()))
        return not self.stop_event.is_set()

    def _enter_backoff(self, reason):
        # v4.5.14: tangga backoff dari base/cap yang diatur APK
        # (default 5 -> 10 -> 15 mnt), bukan lagi [10, 20, 30, 60].
        delay_min = rollercoin_backoff_delay_min(
            self.backoff_cycle, self.backoff_base_min,
            self.backoff_cap_min)
        self.backoff_cycle += 1
        self.consecutive_fails = 0
        self.backoff_until = time.time() + delay_min * 60
        self._set_phase("backoff")
        self.emit(f"RollerCoin: backoff {delay_min} menit — {reason}")
        self._sleep_interruptible(delay_min * 60)
        if not self.stop_event.is_set():
            self._set_phase("idle")

    # -- solver captcha hamster via Waryono (v4.5.16) --------------------
    ROLLERCAPTCHA_SOLVER_RETRY_S = 300.0  # throttle antar percobaan

    def _attempt_captcha_solver(self, client):
        """Coba selesaikan captcha hamster lewat Waryono (v4.5.16).
        Dipanggil saat client.request_code mengembalikan
        needs_captcha — dari _ensure_login (loop) maupun
        request_send_code (tombol "Kirim Kode" manual).
        -> ("solved", challenge) kalau captcha ter-solve DAN kode
           email sudah dikirim (phase sudah waiting_code);
           ("manual", alasan) kalau solver mati / key kosong /
           throttle / gagal — pemanggil lanjut ke perilaku manual
           lama (MENUNGGU CAPTCHA, selesaikan di Tab Web).
        Guard: kill-switch Config.rollercaptcha_enabled, key
        Config.waryono_key (dipakai ulang dari Aviso), throttle
        5 menit antar percobaan (run_loop retry _ensure_login tiap
        30 dtk — tanpa throttle tiap retry = 1 submit baru),
        SOLVER_LOCK (satu solve dalam satu waktu). Key TIDAK PERNAH
        ditulis ke log; hasil mentah res.php dicatat modul via
        on_log (tanpa key, tanpa koordinat).
        PERINGATAN JUJUR: menyelesaikan captcha lewat solver
        melanggar ToS RollerCoin — akun bisa diblokir."""
        with SOLVER_LOCK:
            if not Config.rollercaptcha_enabled:
                return ("manual", "solver captcha mati "
                        "(ROLLERCAPTCHA_ENABLED bukan 1) — selesaikan "
                        "captcha di Tab Web.")
            if not Config.waryono_key:
                return ("manual", "WARYONO_API_KEY kosong — isi di "
                        "Railway Variables (jangan lewat chat), lalu "
                        "selesaikan captcha di Tab Web.")
            now = time.time()
            if now < self._captcha_solver_next_retry_at:
                wait = int(self._captcha_solver_next_retry_at - now)
                return ("manual", "solver captcha sudah dicoba — "
                        f"coba lagi dalam {wait} dtk, atau selesaikan "
                        "captcha di Tab Web.")
            if waryono_rollercoin is None:
                return ("manual", "modul waryono_rollercoin tidak "
                        "tersedia di server — selesaikan captcha di "
                        "Tab Web.")
            result = waryono_rollercoin.solve_rollercoin_captcha(
                client.fingerprint, api_key=Config.waryono_key,
                on_log=lambda m: self.emit(f"RollerCoin: {m}"))
            # Percobaan sudah dilakukan (submit ke Waryono) — throttle
            # 5 menit apapun hasilnya, supaya loop 30-detik tidak
            # membakar saldo.
            self._captcha_solver_next_retry_at = (
                time.time() + self.ROLLERCAPTCHA_SOLVER_RETRY_S)
            if not result.get("ok"):
                err = result.get("error") or "solver gagal"
                self.emit("RollerCoin: solver captcha Waryono gagal: "
                          f"{err} — kembali ke MENUNGGU CAPTCHA manual.")
                return ("manual", err)
            kind = result.get("kind")
            challenge = result.get("challenge")
            if kind == "coordinates" and challenge:
                # (a) koordinat + challenge: validate sudah dilakukan
                # di dalam modul; challenge ter-solve -> email-auth
                # LANGSUNG dengan challenge itu (TANPA captcha-status
                # ulang — challenge single-use, panggilan baru
                # menghanguskannya).
                k2, m2 = client.request_code_with_challenge(
                    Config.rollercoin_email, challenge)
                if k2 == "code_sent":
                    self._captcha_solver_next_retry_at = 0.0
                    self.needs_captcha = False
                    self.code_event.clear()
                    if self.phase not in ("running",):
                        self._set_phase("waiting_code")
                    self.emit("RollerCoin: captcha hamster ter-solve "
                              "via Waryono — kode login dikirim ke "
                              "email, masukkan kode lewat APK.")
                    return ("solved", challenge)
                self.emit("RollerCoin: email-auth sesudah solve "
                          f"gagal: {m2}")
                return ("manual", m2)
            if kind in ("solved", "token"):
                # (b) Waryono menyelesaikan di sisinya — coba
                # request_code() biasa: captcha-status ulang; kalau
                # fingerprint sudah cleared -> code_sent.
                k2, m2 = client.request_code(Config.rollercoin_email)
                if k2 == "code_sent":
                    self._captcha_solver_next_retry_at = 0.0
                    self.needs_captcha = False
                    self.code_event.clear()
                    if self.phase not in ("running",):
                        self._set_phase("waiting_code")
                    self.emit("RollerCoin: captcha hamster ter-solve "
                              "via Waryono — kode login dikirim ke "
                              "email, masukkan kode lewat APK.")
                    return ("solved", None)
                return ("manual", m2)
            return ("manual", "hasil Waryono tidak dikenal "
                    f"(kind={kind}) — kembali ke MENUNGGU CAPTCHA "
                    "manual (lihat 'raw' di log).")

    def _ensure_login(self):
        """Pastikan sesi login hidup. -> True kalau login, False kalau
        masih menunggu kode/captcha atau login gagal."""
        client = self._get_client()
        power, balance = client.fetch_power()
        if client.logged_in:
            # Login hidup -> throttle solver direset (episode captcha
            # berikutnya mulai bersih) DAN status blokir login yang
            # basi dibersihkan (v4.5.18: flag captcha dari episode
            # sebelumnya tidak boleh nyangkut saat sesi sudah hidup).
            self._captcha_solver_next_retry_at = 0.0
            self._clear_login_block()
            self._set_power(power, balance, client.last_games_power,
                            client.last_miners_power)
            return True
        kind, msg = client.request_code(Config.rollercoin_email)
        if kind == "needs_captcha":
            # v4.5.16: coba solver Waryono dulu (kill-switch + key +
            # throttle di dalam _attempt_captcha_solver). Berhasil ->
            # kode sudah dikirim (phase waiting_code) -> lanjut ke
            # blok tunggu-kode di bawah seperti jalur code_sent.
            solved, _info = self._attempt_captcha_solver(client)
            if solved == "solved":
                kind, msg = ("code_sent", "captcha ter-solve via "
                             "Waryono — kode dikirim ke email.")
            else:
                self.needs_captcha = True
                self._set_phase("waiting_captcha")
                self.blocked_reason = msg
                self.blocked_task = "rollercoin-login"
                self.emit(f"RollerCoin: {msg}")
                return False
        if kind != "code_sent":
            self.blocked_reason = msg
            self.blocked_task = "rollercoin-login"
            self._set_phase("blocked")
            self.emit(f"RollerCoin: {msg}")
            return False
        self._set_phase("waiting_code")
        self.emit("RollerCoin: kode login dikirim ke email — masukkan "
                  "kode lewat APK (/rollercoin/control action=code).")
        # Tunggu kode dari APK (maks 10 menit, interruptible).
        waited = 0.0
        while waited < 600 and not self.stop_event.is_set():
            if self.code_event.wait(timeout=5):
                break
            waited += 5
        self.code_event.clear()
        if self.stop_event.is_set():
            return False
        power, balance = client.fetch_power()
        if client.logged_in:
            # v4.5.18: login terkonfirmasi sesudah kode -> blokir
            # login basi (mis. captcha dari percobaan sebelumnya)
            # dibersihkan, seperti cabang login-hidup di atas.
            self._clear_login_block()
            self._set_power(power, balance, client.last_games_power,
                            client.last_miners_power)
            self._save_session()
            return True
        self.blocked_reason = ("Kode belum diterima / sesi belum "
                               "terverifikasi — kirim kode terbaru.")
        self.blocked_task = "rollercoin-login"
        return False

    def _sync_game_level(self, game_id):
        """Salin level asli game dari client ke engine (v4.5.12) —
        dipanggil setelah play_game() (termasuk percobaan retry),
        supaya snapshot + verifikasi memakai level yang benar."""
        client = self.client
        if client is None:
            return None
        lvl = (getattr(client, "game_levels", {}) or {}).get(game_id)
        if lvl is not None:
            with self.lock:
                self.game_levels[game_id] = lvl
        return lvl

    def _refresh_if_due(self):
        if self.last_refresh_at is None:
            self.last_refresh_at = time.time()
            return True
        if time.time() - self.last_refresh_at < ROLLERCOIN_AUTO_REFRESH_MIN * 60:
            return True
        client = self._get_client()
        kind, msg = client.refresh_session()
        self.last_refresh_at = time.time()
        if kind != "ok":
            self.emit(f"RollerCoin: refresh sesi gagal: {msg}")
            return False
        return True

    def _play_one_game(self, game_id, force_loss=False):
        """Mainkan 1 game + verifikasi delta power.
        -> "ok" | "unverified" | "failed" | "blocked" | "lost" |
        "cooldown" (v4.5.14: game masih cooling down = SKIP —
        dicatat "cooldown", tanpa menambah consecutive_fails /
        memicu backoff).

        Metrik verifikasi (v4.5.7): delta power GAMES dulu
        (last_games_power dari user-power-data — hanya berubah saat
        main game), fallback ke delta TOTAL kalau games tidak
        terbaca. Alasan: total = games+miners+bonus; delta total
        tetap benar, tapi games lebih bersih. Kalau delta jauh
        lebih besar dari reward (>100x), itu pertanda satuan power
        tidak cocok (mis. mentah H/s vs reward Gh/s) — JANGAN
        klaim VERIFIED, laporkan sebagai UNVERIFIED dengan alasan
        satuan.

        v4.5.13: skor yang dikirim = skor maks level x persentase
        manual user (play_game, via client.last_score) — reward yang
        diharapkan = skor/5, BUKAN lagi reward level penuh. Game yang
        sengaja kalah (force_loss=True): submit skor rendah +
        win_status 1; hasilnya dicatat "lost" (JUJUR — bukan
        VERIFIED, bukan gagal): tidak menambah total_verified,
        tidak menambah consecutive_fails (tidak memicu backoff),
        dan loop lanjut ke game berikut. Kalau submit kalah itu
        DITOLAK RollerCoin (mis. win_status 1 belum terverifikasi),
        hasilnya tetap "lost" — tidak ada reward penuh dari game
        itu, sama seperti kalah beneran. Pengecualian: masalah
        LOGIN ("belum login"/"Not authorized") dan "blocked" tetap
        ditangani seperti biasa — sesi mati bukan kalah."""
        name = ROLLERCOIN_GAME_NAMES.get(game_id, f"game {game_id}")
        client = self._get_client()
        # v4.5.12: reward yang diverifikasi = reward LEVEL ASLI akun
        # (dari play_game sebelumnya / tabel Se), BUKAN selalu Lv1.
        # Level diketahui setelah play_game() jalan (games_data +
        # game_start_response) — jadi `reported` dihitung ULANG
        # setelah play_game() di bawah; nilai awal ini hanya dipakai
        # kalau play_game() gagal total sebelum start (level belum
        # diketahui -> fallback Lv1, ditandai di log).
        reported = ROLLERCOIN_REWARD_LV1[game_id]
        power_before, _bal = client.fetch_power()
        games_before = client.last_games_power
        if games_before is not None:
            metric_before = games_before
            metric_name = "games"
        else:
            metric_before = power_before
            metric_name = "total"
        # v4.5.13: reset skor terakhir — kalau play_game gagal
        # sebelum start, last_score basi dari game sebelumnya JANGAN
        # dipakai untuk menghitung `reported`.
        client.last_score = None
        client.last_win_status = None
        kind, detail = None, None
        cool_s = 0
        _res = client.play_game(
            game_id, stop_fn=lambda: self.stop_event.is_set(),
            score_pct=self.score_pct, force_loss=force_loss)
        kind, detail = _res[0], _res[1]
        cool_s = _res[2] if len(_res) > 2 else 0
        _lvl = self._sync_game_level(game_id)
        if _lvl is not None:
            reported = rollercoin_reward_at_level(game_id, _lvl)
        # v4.5.13: reward yang diharapkan = skor yang BENAR-BENAR
        # dikirim / 5 (skor sudah dikali persentase manual / skor
        # rendah kalau kalah) — bukan reward level penuh.
        if client.last_score is not None:
            reported = client.last_score // 5
        if kind == "error" and ("belum login" in detail or
                                "Not authorized" in detail):
            # v4.5.8: gagal "belum login" di tengah loop sering hanya
            # token yang kedaluwarsa / satu request jaringan yang
            # putus (game 6) — refresh + coba sekali lagi sebelum
            # dihitung gagal (supaya tidak memicu backoff 5-gagal).
            # v4.5.10: "Not authorized" juga masuk sini — encode-data
            # game 8 ditolak 401 padahal start lolos, dan play_game
            # sendiri sudah mencoba refresh+retry, tapi kalau masih
            # gagal di sini, satu percobaan terakhir di level engine.
            if client.refresh_access_token():
                client.fetch_power()
                if client.logged_in:
                    _res = client.play_game(
                        game_id,
                        stop_fn=lambda: self.stop_event.is_set(),
                        score_pct=self.score_pct,
                        force_loss=force_loss)
                    kind, detail = _res[0], _res[1]
                    cool_s = _res[2] if len(_res) > 2 else 0
                    _lvl = self._sync_game_level(game_id)
                    if _lvl is not None:
                        reported = rollercoin_reward_at_level(game_id, _lvl)
                    if client.last_score is not None:
                        reported = client.last_score // 5
                    # Token hasil refresh (termasuk refresh_token
                    # yang dirotasi) disimpan supaya selamat dari
                    # restart engine dalam satu container.
                    self._save_session()
        if kind == "cooldown":
            # v4.5.14: game masih cooling down = SKIP — dicatat
            # "cooldown", TIDAK menambah total_failed /
            # consecutive_fails, TIDAK memicu backoff. (Dicek
            # sebelum force_loss: game kalah yang sedang cooldown
            # juga dilewati, bukan dicatat "lost".)
            self._set_last_game(game_id, "cooldown", detail,
                                {"cooldown_seconds": cool_s})
            self.emit(f"RollerCoin: {detail} — dilewati (bukan "
                      "gagal, tidak memicu backoff).")
            return "cooldown"
        if kind == "blocked":
            self._set_last_game(game_id, "blocked", detail)
            self.blocked_reason = detail
            self.blocked_task = "rollercoin-game"
            # v4.5.8: hasil tiap game HARUS masuk recent_log — APK
            # menampilkan log server, dan user protes "log juga gak
            # lengkap gak ad log berhasil game" (9 Des 2026 21:31 WIB):
            # sebelumnya hanya last_tasks yang diisi, recent_log
            # tidak pernah berisi hasil game.
            self.emit(f"RollerCoin: {detail}")
            return "blocked"
        if force_loss and kind in ("ok", "error"):
            # v4.5.13: game kalah disengaja — masalah login sudah
            # ditangani di atas (masih "belum login"/"Not authorized"
            # setelah retry = sesi mati, BUKAN kalah — jatuh ke
            # penanganan error biasa di bawah). Selain itu: submit
            # diterima ATAU ditolak RollerCoin -> tetap "lost".
            if kind == "error" and ("belum login" in detail or
                                    "Not authorized" in detail):
                pass
            else:
                self.total_lost_games += 1
                lost_extra = {
                    "reported_power": reported,
                    "score": client.last_score,
                    "win_status": client.last_win_status,
                    "verification": "LOST",
                }
                if kind == "ok":
                    lost_detail = (f"{name}: KALAH disengaja "
                                   f"(skor {client.last_score}, "
                                   f"power kecil +{reported}) — "
                                   f"bukan VERIFIED")
                else:
                    lost_detail = (f"{name}: KALAH disengaja — "
                                   f"submit kalah ditolak RollerCoin "
                                   f"({detail}) — bukan VERIFIED")
                self._set_last_game(game_id, "lost", lost_detail,
                                    lost_extra)
                self.emit(f"RollerCoin: {lost_detail}")
                return "lost"
        if kind == "error":
            self.total_failed += 1
            self.consecutive_fails += 1
            self._set_last_game(game_id, "failed", detail)
            self.emit(f"RollerCoin: {detail}")
            return "failed"
        # Sukses submit (baru mungkin setelah live trace membuktikan
        # endpointnya): verifikasi lewat delta power, baca-ulang
        # kalau bacaan pertama belum menunjukkan delta.
        def _read_metric():
            total, _b = client.fetch_power()
            games = client.last_games_power
            return games if games is not None else total

        power_after, _rereads = reread_balance_after(
            _read_metric, metric_before, reported,
            sleep_fn=lambda s: self._sleep_interruptible(s))
        verification = verify_reward(reported, metric_before, power_after,
                                     "ok")
        delta = None
        if metric_before is not None and power_after is not None:
            delta = power_after - metric_before
            if (verification == "VERIFIED"
                    and delta > reported * 100):
                verification = "UNVERIFIED"
        extra = {"reported_power": reported,
                 "power_before": metric_before,
                 "power_after": power_after,
                 "power_metric": metric_name,
                 "power_delta": delta,
                 "verification": verification}
        if verification == "VERIFIED":
            self.total_verified_games += 1
            self.total_verified_power += reported
            counts = self.task_counts.setdefault(game_id, {})
            counts["verified"] = counts.get("verified", 0) + 1
            self.consecutive_fails = 0
            self._set_last_game(game_id, "verified",
                                f"{name}: +{reported} power terverifikasi",
                                extra)
            self.emit(f"RollerCoin: {name}: +{reported} power "
                      "terverifikasi (VERIFIED)")
            # v4.5.15: simpan counter langsung — kalau proses mati
            # sebelum refresh berikutnya, game ini tetap tercatat.
            self._save_stats()
            return "ok"
        self.total_failed += 1
        self.consecutive_fails += 1
        if metric_before is None or power_after is None:
            reason = (f"{name}: power tidak terbaca "
                      f"(metrik {metric_name}: sebelum={metric_before}, "
                      f"sesudah={power_after}) — hasil game diterima "
                      "RollerCoin tapi tidak bisa diverifikasi")
        elif verification == "UNVERIFIED" and delta is not None \
                and delta > reported * 100:
            reason = (f"{name}: delta power {metric_name} {delta} jauh "
                      f"di atas reward {reported} — satuan power "
                      "tidak cocok, butuh kalibrasi")
        else:
            reason = (f"{name}: power {metric_name} tidak naik sebesar "
                      f"{reported} ({verification})")
        self._set_last_game(game_id, "unverified", reason, extra)
        self.emit(f"RollerCoin: {reason}")
        return "unverified"

    def run_loop(self):
        self.running = True
        self._get_client()
        self._set_phase("login")
        # v4.5.11 (sesi awet): sebelum minta kode baru, coba pulihkan
        # sesi tersimpan (file — selamat dari redeploy kalau pakai
        # Railway Volume /data, atau dari backup refresh token APK).
        # Berhasil -> _ensure_login di bawah langsung lolos lewat
        # fetch_power; gagal -> jalur kode seperti biasa.
        self._restore_saved_session()
        try:
            while not self.stop_event.is_set():
                if not self._ensure_login():
                    if self.stop_event.is_set():
                        break
                    if self.phase in ("waiting_code", "waiting_captcha"):
                        # Tunggu kode/captcha dari user — cek tiap 30 dtk.
                        self._sleep_interruptible(30)
                        continue
                    self._enter_backoff("login RollerCoin gagal")
                    continue
                self._set_phase("running")
                if not self._refresh_if_due():
                    self._enter_backoff("refresh sesi RollerCoin gagal")
                    continue
                played = False
                any_played = False  # v4.5.14: ada game yang
                # benar-benar dimainkan (bukan semua cooldown).
                blocked = False
                # v4.5.13: urutan game di-SHUFFLE tiap loop (bukan
                # 1-15 berurutan terus) — semua game ON tetap main
                # tepat 1x per loop, cuma urutannya beda-beda. Urutan
                # dicatat di log + snapshot (loop_order) supaya
                # terlihat.
                order = rollercoin_shuffle_games(
                    sorted(self.enabled_games))
                with self.lock:
                    self.loop_order = list(order)
                order_names = " → ".join(
                    ROLLERCOIN_GAME_NAMES[g] for g in order)
                self.emit(f"RollerCoin: urutan loop "
                          f"{self.loop_count + 1}: {order_names} "
                          f"(skor {self.score_pct}%, kalah "
                          f"{self.lose_pct}%, jeda "
                          f"{self.delay_min_s:.0f}-"
                          f"{self.delay_max_s:.0f} dtk)")
                for gid in order:
                    if self.stop_event.is_set():
                        break
                    self.current_game = gid
                    # v4.5.13: sebagian kecil game sengaja KALAH
                    # (peluang lose_pct% per game, independen) —
                    # manusia tidak menang 100% terus.
                    force_loss = rollercoin_decide_loss(self.lose_pct)
                    if force_loss:
                        self.emit(f"RollerCoin: "
                                  f"{ROLLERCOIN_GAME_NAMES[gid]}: game "
                                  f"ini sengaja KALAH (peluang kalah "
                                  f"{self.lose_pct}%)")
                    outcome = self._play_one_game(gid,
                                                  force_loss=force_loss)
                    played = True
                    if outcome != "cooldown":
                        any_played = True
                    if outcome == "blocked":
                        blocked = True
                        break
                    if self.consecutive_fails >= 5:
                        break
                    # v4.5.13: jeda antar game diacak dari rentang
                    # yang diatur user (default 10-60 dtk, bukan
                    # 5-15 tetap); jeda tetap ada, tidak pernah 0.
                    delay = random.uniform(self.delay_min_s,
                                           self.delay_max_s)
                    self.emit(f"RollerCoin: jeda {delay:.0f} dtk "
                              f"(acak {self.delay_min_s:.0f}-"
                              f"{self.delay_max_s:.0f}) sebelum game "
                              f"berikut")
                    if not self._sleep_interruptible(delay):
                        break
                self.current_game = None
                if self.stop_event.is_set():
                    break
                if blocked:
                    self._enter_backoff("game RollerCoin blocked — "
                                        "endpoint belum terverifikasi")
                    continue
                if self.consecutive_fails >= 5:
                    self._enter_backoff("5 gagal beruntun di game "
                                        "RollerCoin")
                    continue
                if not played:
                    self._sleep_interruptible(60)
                elif not any_played:
                    # v4.5.14: semua game masih cooldown — jangan
                    # putar panas; tidur 60 dtk lalu ulang (loop
                    # tidak dihitung selesai).
                    self.emit("RollerCoin: semua game masih cooldown "
                              "— jeda 60 dtk sebelum putaran berikut.")
                    self._sleep_interruptible(60)
                else:
                    # Satu putaran penuh selesai tanpa blocked/backoff.
                    self.loop_count += 1
                    # v4.5.15: simpan counter langsung.
                    self._save_stats()
                # Loop selesai satu putaran penuh -> ulang dari awal.
        finally:
            self.running = False
            self.current_game = None
            self._set_phase("stopped")

    # -- snapshot ---------------------------------------------------------
    def _health_issues(self):
        issues = []
        for gid, info in self.last_tasks.items():
            if info.get("outcome") in ("blocked", "failed"):
                issues.append({
                    "task": ("rollercoin-game"
                             if gid != "login" else "rollercoin-login"),
                    "outcome": info["outcome"],
                    "detail": info.get("detail", ""),
                })
        if self.phase == "blocked" and self.blocked_reason:
            task = self.blocked_task or "rollercoin-login"
            if not any(i["task"] == task for i in issues):
                issues.append({"task": task, "outcome": "blocked",
                               "detail": self.blocked_reason})
        health = "degraded" if issues else "ok"
        return health, issues

    def snapshot(self):
        # v4.5.9: baca-ulang power live dulu (throttle 10 dtk) supaya
        # Total Power + Power Miner di snapshot selalu segar — miner
        # baru langsung kebaca tanpa menunggu putaran loop.
        self._refresh_power_for_snapshot()
        with self.lock:
            health, issues = self._health_issues()
            games = {}
            for gid, name in ROLLERCOIN_GAME_NAMES.items():
                info = dict(self.last_tasks.get(str(gid)) or {})
                info.setdefault("outcome", "-")
                info.setdefault("detail", "Belum jalan")
                info.setdefault("time", "-")
                info["name"] = name
                # v4.5.12: level + reward ASLI (dari game_start_response
                # WS saat game dimainkan). Belum pernah main -> level
                # None (APK tampil "Lv —") dan reward None — BUKAN
                # Lv1/reward-Lv1 yang disamarkan sebagai data asli.
                # reward_lv1 dipertahankan untuk APK lama.
                _lvl = self.game_levels.get(gid)
                info["level"] = _lvl
                info["reward"] = (rollercoin_reward_at_level(gid, _lvl)
                                 if _lvl is not None else None)
                info["reward_lv1"] = ROLLERCOIN_REWARD_LV1[gid]
                # v4.5.12: durasi ASLI semua 15 game (bukan cuma
                # 13-15): 40/40/40/60/70/40/60/60/60/60/60/60/40/45/30
                # dtk dari ROLLERCOIN_GAME_DURATION_S (bundle live).
                info["time_s"] = ROLLERCOIN_GAME_DURATION_S.get(gid)
                info["enabled"] = gid in self.enabled_games
                counts = self.task_counts.get(gid, {})
                info["verified"] = counts.get("verified", 0)
                games[str(gid)] = info
            # v4.5.18: kebutuhan captcha di snapshot diturunkan dari
            # keadaan saat ini — captcha hanya relevan saat auth;
            # kalau sesi hidup, flag internal yang basi tidak boleh
            # sampai ke APK (APK memakainya untuk mengarahkan Tab Web
            # ke /sign-in — flag basi = Tab Web dipaksa login walau
            # sesi hidup).
            snap_logged_in = bool(
                self.client is not None and self.client.logged_in)
            # v4.5.19: statistik lifetime ASLI akun (Won/Lost/Total
            # Played sejak registrasi) dari GET
            # /api/profile/games-played-count — hanya saat engine
            # login; gagal -> key tidak ada (APK memakai epoch).
            # TIDAK PERNAH melempar ke pemanggil snapshot().
            lifetime_stats = None
            if snap_logged_in:
                try:
                    lifetime_stats = self.client.fetch_lifetime_game_stats()
                except Exception:
                    lifetime_stats = None
            snap = {
                "module": "rollercoin",
                "health": health,
                "enabled": self.enabled,
                "running": self.running,
                "status": self.phase,
                "logged_in": snap_logged_in,
                "configured": self.configured,
                "email": self.email_masked,
                "power_ghs": self.power,
                # v4.5.9: breakdown Miner vs Game (GH/s mentah, sama
                # seperti power_ghs). power_ghs dipertahankan untuk
                # APK lama; total_power = power_ghs.
                "total_power": self.power,
                "games_power": self.games_power,
                "miners_power": self.miners_power,
                "balance": self.balance,
                # v4.5.12: current_game = NAMA game ("Coin Click"),
                # bukan id angka — APK (MiniJson.stringField) + log
                # mengharapkan string; id angka dulu terbaca null.
                "current_game": (ROLLERCOIN_GAME_NAMES.get(self.current_game)
                               if self.current_game is not None else None),
                "loop_count": self.loop_count,
                "games": games,
                "games_enabled": sorted(self.enabled_games),
                "total_verified_games": self.total_verified_games,
                "total_verified_power": round(self.total_verified_power, 4),
                "total_failed": self.total_failed,
                # v4.5.13: anti-detect manual (SATU persentase skor
                # manual user — tidak ada mode event/normal, tidak
                # ada deteksi event) + peluang kalah + rentang jeda
                # + urutan loop berjalan. TIDAK PERNAH berisi token
                # (token hanya keluar lewat POST /rollercoin/control
                # action=get_session_tokens).
                "anti_detect": {
                    "score_pct": self.score_pct,
                    "lose_pct": self.lose_pct,
                    "delay_min_s": self.delay_min_s,
                    "delay_max_s": self.delay_max_s,
                    # v4.5.14: awal + cap backoff (menit) yang
                    # diatur APK — dibaca APK tiap poll.
                    "backoff_base_min": self.backoff_base_min,
                    "backoff_cap_min": self.backoff_cap_min,
                    "loop_order": list(self.loop_order),
                    "loop_order_names": [
                        ROLLERCOIN_GAME_NAMES.get(g, "?")
                        for g in self.loop_order],
                },
                "total_lost_games": self.total_lost_games,
                "consecutive_fails": self.consecutive_fails,
                "backoff_cycle": self.backoff_cycle,
                "backoff_until": self.backoff_until,
                "last_game": self.last_game,
                "recent_log": list(self.log_lines)[-15:],
                "issues": issues,
                "unsupported": dict(ROLLERCOIN_UNSUPPORTED),
                "unverified": [dict(u) for u in ROLLERCOIN_UNVERIFIED],
                "reward_unit_note": ROLLERCOIN_REWARD_UNIT_NOTE,
                "blocked_reason": self.blocked_reason,
                "blocked_task": self.blocked_task,
                "needs_captcha": (self.needs_captcha
                                  and not snap_logged_in),
                "waiting_code": self.phase == "waiting_code",
                # v4.5.17: diagnostik umur sesi (counter ringan di
                # client — reset tiap restart proses, TIDAK PERNAH
                # berisi token).
                "token_refresh_count": (
                    int(getattr(self.client, "token_refresh_count", 0))
                    if self.client is not None else 0),
                "token_import_failed_count": (
                    int(getattr(self.client,
                                "token_import_failed_count", 0))
                    if self.client is not None else 0),
                "last_token_death_reason": (
                    getattr(self.client, "last_token_death_reason", None)
                    if self.client is not None else None),
            }
            if lifetime_stats is not None:
                won, lost, total = lifetime_stats
                snap["games_won"] = won
                snap["games_lost"] = lost
                snap["games_played_total"] = total
            return snap

# --------------------------------------------------------------------------
# Flask app — GET / (health JSON) dan GET /status (dashboard HTML)
# --------------------------------------------------------------------------

app = Flask(__name__)
engine = Engine()
aviso_engine = AvisoEngine()
kronaz_engine = KronazEngine()
seofast_engine = SeoFastEngine()
wmrfast_engine = WmrfastEngine()
rollercoin_engine = RollerCoinEngine()
_engine_started = False
_engine_start_lock = threading.Lock()


def ensure_engine_started():
    """Jalankan thread klaim sekali (saat proses web pertama kali siap).
    Dilewati kalau SATOSHION_ENGINE_AUTOSTART=0 (dipakai test lokal).
    Engine Aviso hanya auto-start kalau AVISO_ENABLED=1 (default 0);
    engine Kronaz hanya auto-start kalau KRONAZ_ENABLED=1 (default 0);
    engine SeoFast hanya auto-start kalau SEOFAST_ENABLED=1 (default 0);
    engine WMRFast hanya auto-start kalau WMRFAST_ENABLED=1 (default 0);
    engine RollerCoin hanya auto-start kalau ROLLERCOIN_ENABLED=1 (default 0)."""
    global _engine_started
    if os.environ.get("SATOSHION_ENGINE_AUTOSTART", "1") != "1":
        return
    with _engine_start_lock:
        if not _engine_started:
            _engine_started = True
            engine.start()
            aviso_engine.start()
            kronaz_engine.start()
            seofast_engine.start()
            wmrfast_engine.start()
            rollercoin_engine.start()


@app.before_request
def _start_engine_once():
    ensure_engine_started()


def _status_authorized():
    """True kalau endpoint status boleh diakses: tanpa STATUS_TOKEN semua
    boleh (backward compatible); kalau token diisi, request harus membawa
    header X-Status-Token atau query ?token= yang sama. Token TIDAK
    PERNAH ditulis ke log (bandingkan dengan hmac.compare_digest)."""
    token = Config.status_token
    if not token:
        return True
    provided = (request.headers.get("X-Status-Token")
                or request.args.get("token"))
    if not provided:
        return False
    return hmac.compare_digest(provided, token)


@app.route("/", methods=["GET"])
def health():
    if not _status_authorized():
        return jsonify({"error": "unauthorized"}), 401
    snap = engine.snapshot()
    aviso_snap = aviso_engine.snapshot()
    kronaz_snap = kronaz_engine.snapshot()
    seofast_snap = seofast_engine.snapshot()
    wmrfast_snap = wmrfast_engine.snapshot()
    rollercoin_snap = rollercoin_engine.snapshot()
    # Health top-level mempertimbangkan KEENAM engine (v4.0, v4.2,
    # v4.3, v4.4.0, v4.5.0): degraded kalau ada blocked/failed di
    # Satoshion, Aviso, Kronaz, SeoFast, WMRFast, ATAU RollerCoin.
    combined_issues = (snap["issues"] + aviso_snap["issues"]
                       + kronaz_snap["issues"] + seofast_snap["issues"]
                       + wmrfast_snap["issues"]
                       + rollercoin_snap["issues"])
    snap["health"] = "degraded" if combined_issues else "ok"
    snap["issues"] = combined_issues
    snap["aviso"] = aviso_snap
    snap["kronaz"] = kronaz_snap
    snap["seofast"] = seofast_snap
    snap["wmrfast"] = wmrfast_snap
    snap["rollercoin"] = rollercoin_snap
    return jsonify({
        "service": "satoshion-autoclaim-server",
        "version": "4.5.19",
        **snap,
    })


@app.route("/aviso/control", methods=["POST"])
def aviso_control():
    """Start/stop engine Aviso ("mode aman") + kirim kode PIN (v4.1).
    Body JSON {"action": "start"|"stop"} atau
    {"action": "pin", "code": "..."}; form POST action=start|stop|pin
    (tombol + formulir di /status). Dilindungi STATUS_TOKEN kalau
    di-set (header X-Status-Token atau ?token=). JSON -> JSON;
    form -> redirect kembali ke /status (token query dipertahankan
    kalau ada). Kode PIN TIDAK PERNAH ditulis ke log."""
    if not _status_authorized():
        if request.is_json:
            return jsonify({"error": "unauthorized"}), 401
        return ("<h1>401 Unauthorized</h1>"
                "<p>Endpoint ini dilindungi STATUS_TOKEN.</p>",
                401, {"Content-Type": "text/html; charset=utf-8"})
    action = None
    code = None
    if request.is_json:
        data = request.get_json(silent=True) or {}
        action = data.get("action")
        code = data.get("code")
    if not action:
        action = request.form.get("action")
    if not code:
        code = request.form.get("code")
    if action == "start":
        ok, msg = aviso_engine.request_start()
        status = 200 if ok else 400
    elif action == "stop":
        ok, msg = aviso_engine.request_stop()
        status = 200
    elif action == "pin":
        ok, msg = aviso_engine.request_pin(code)
        status = 200 if ok else 400
    else:
        if request.is_json:
            return jsonify(
                {"error": "action harus 'start', 'stop', atau 'pin'"}), 400
        return ("<h1>400 Bad Request</h1>"
                "<p>action harus 'start', 'stop', atau 'pin'.</p>",
                400, {"Content-Type": "text/html; charset=utf-8"})
    if request.is_json:
        return jsonify({"aviso": aviso_engine.snapshot(),
                        "message": msg}), status
    qs = ""
    tok = request.args.get("token")
    if tok:
        qs = f"?token={tok}"
    return redirect(f"/status{qs}", code=302)


@app.route("/kronaz/control", methods=["POST"])
def kronaz_control():
    """Start/stop engine Kronaz ("mode aman") + kirim kode PIN (v4.2).
    Body JSON {"action": "start"|"stop"} atau
    {"action": "pin", "code": "..."}; form POST action=start|stop|pin
    (tombol + formulir di /status). Dilindungi STATUS_TOKEN kalau
    di-set (header X-Status-Token atau ?token=). JSON -> JSON;
    form -> redirect kembali ke /status (token query dipertahankan
    kalau ada). Kode PIN TIDAK PERNAH ditulis ke log.

    CATATAN JUJUR: bot.php TIDAK PUNYA endpoint kirim PIN, jadi kode
    yang dikirim di sini TIDAK di-submit ke situs — kode hanya
    membuka blokir supaya engine mencoba login SATU kali lagi.
    Kalau situs masih minta PIN, engine kembali menunggu."""
    if not _status_authorized():
        if request.is_json:
            return jsonify({"error": "unauthorized"}), 401
        return ("<h1>401 Unauthorized</h1>"
                "<p>Endpoint ini dilindungi STATUS_TOKEN.</p>",
                401, {"Content-Type": "text/html; charset=utf-8"})
    action = None
    code = None
    if request.is_json:
        data = request.get_json(silent=True) or {}
        action = data.get("action")
        code = data.get("code")
    if not action:
        action = request.form.get("action")
    if not code:
        code = request.form.get("code")
    if action == "start":
        ok, msg = kronaz_engine.request_start()
        status = 200 if ok else 400
    elif action == "stop":
        ok, msg = kronaz_engine.request_stop()
        status = 200
    elif action == "pin":
        ok, msg = kronaz_engine.request_pin(code)
        status = 200 if ok else 400
    else:
        if request.is_json:
            return jsonify(
                {"error": "action harus 'start', 'stop', atau 'pin'"}), 400
        return ("<h1>400 Bad Request</h1>"
                "<p>action harus 'start', 'stop', atau 'pin'.</p>",
                400, {"Content-Type": "text/html; charset=utf-8"})
    if request.is_json:
        return jsonify({"kronaz": kronaz_engine.snapshot(),
                        "message": msg}), status
    qs = ""
    tok = request.args.get("token")
    if tok:
        qs = f"?token={tok}"
    return redirect(f"/status{qs}", code=302)


@app.route("/seofast/control", methods=["POST"])
def seofast_control():
    """Start/stop engine SeoFast ("mode aman").
    Body JSON {"action": "start"|"stop"}; form POST action=start|stop
    (tombol di /status). Dilindungi STATUS_TOKEN kalau di-set (header
    X-Status-Token atau ?token=). JSON -> JSON; form -> redirect
    kembali ke /status (token query dipertahankan kalau ada).

    TIDAK ADA action "pin": SeoFast tidak punya alur PIN/2FA di JS
    publiknya (login hanya email+password; tantangan yang ada adalah
    Yandex SmartCaptcha, yang tidak bisa di-solve otomatis) — action
    pin dibalas 400 dengan penjelasan itu, bukan pura-pura diproses."""
    if not _status_authorized():
        if request.is_json:
            return jsonify({"error": "unauthorized"}), 401
        return ("<h1>401 Unauthorized</h1>"
                "<p>Endpoint ini dilindungi STATUS_TOKEN.</p>",
                401, {"Content-Type": "text/html; charset=utf-8"})
    action = None
    if request.is_json:
        data = request.get_json(silent=True) or {}
        action = data.get("action")
    if not action:
        action = request.form.get("action")
    if action == "start":
        ok, msg = seofast_engine.request_start()
        status = 200 if ok else 400
    elif action == "stop":
        ok, msg = seofast_engine.request_stop()
        status = 200
    elif action == "pin":
        ok, msg = (False, "SeoFast tidak punya alur PIN — login "
                          "SeoFast hanya email+password; tantangan "
                          "yang ada adalah Yandex SmartCaptcha yang "
                          "tidak bisa di-solve otomatis. Kalau engine "
                          "blocked karena captcha, selesaikan captcha "
                          "di situs lalu tekan Start lagi.")
        status = 400
    else:
        if request.is_json:
            return jsonify(
                {"error": "action harus 'start' atau 'stop'"}), 400
        return ("<h1>400 Bad Request</h1>"
                "<p>action harus 'start' atau 'stop'.</p>",
                400, {"Content-Type": "text/html; charset=utf-8"})
    if request.is_json:
        return jsonify({"seofast": seofast_engine.snapshot(),
                        "message": msg}), status
    qs = ""
    tok = request.args.get("token")
    if tok:
        qs = f"?token={tok}"
    return redirect(f"/status{qs}", code=302)


@app.route("/wmrfast/control", methods=["POST"])
def wmrfast_control():
    """Start/stop engine WMRFast ("mode aman").
    Body JSON {"action": "start"|"stop"}; form POST action=start|stop
    (tombol di /status). Dilindungi STATUS_TOKEN kalau di-set (header
    X-Status-Token atau ?token=). JSON -> JSON; form -> redirect
    kembali ke /status (token query dipertahankan kalau ada).

    TIDAK ADA action "pin"/"otp": WMRFast tidak punya alur PIN, dan
    OTP email subnet baru tidak bisa di-submit dari sini — login
    server saat ini berhenti di captcha angka 5 digit (MENUNGGU
    CAPTCHA) sebelum OTP sempat teramati, dan captcha itu tidak bisa
    di-solve otomatis. Action pin/otp dibalas 400 dengan penjelasan
    itu, bukan pura-pura diproses."""
    if not _status_authorized():
        if request.is_json:
            return jsonify({"error": "unauthorized"}), 401
        return ("<h1>401 Unauthorized</h1>"
                "<p>Endpoint ini dilindungi STATUS_TOKEN.</p>",
                401, {"Content-Type": "text/html; charset=utf-8"})
    action = None
    if request.is_json:
        data = request.get_json(silent=True) or {}
        action = data.get("action")
    if not action:
        action = request.form.get("action")
    if action == "start":
        ok, msg = wmrfast_engine.request_start()
        status = 200 if ok else 400
    elif action == "stop":
        ok, msg = wmrfast_engine.request_stop()
        status = 200
    elif action in ("pin", "otp"):
        ok, msg = (False, "WMRFast tidak punya alur PIN — OTP email "
                          "subnet baru tidak bisa dikirim dari sini: "
                          "login server saat ini berhenti di captcha "
                          "angka 5 digit (MENUNGGU CAPTCHA) sebelum "
                          "OTP sempat teramati, dan captcha itu tidak "
                          "bisa di-solve otomatis. Kalau engine "
                          "blocked karena captcha, tunggu jalur solver "
                          "terbukti lalu tekan Start lagi.")
        status = 400
    else:
        if request.is_json:
            return jsonify(
                {"error": "action harus 'start' atau 'stop'"}), 400
        return ("<h1>400 Bad Request</h1>"
                "<p>action harus 'start' atau 'stop'.</p>",
                400, {"Content-Type": "text/html; charset=utf-8"})
    if request.is_json:
        return jsonify({"wmrfast": wmrfast_engine.snapshot(),
                        "message": msg}), status
    qs = ""
    tok = request.args.get("token")
    if tok:
        qs = f"?token={tok}"
    return redirect(f"/status{qs}", code=302)



@app.route("/rollercoin/control", methods=["POST"])
def rollercoin_control():
    """Start/stop engine RollerCoin + alur kode login (v4.5.0).
    Body JSON {"action": "start"|"stop"|"request_code"|"code",
    "code": "..."} atau {"action": "set_games", "games": [1, 2, ...]}
    atau {"action": "toggle", "game": 3} atau (v4.5.5) {"action":
    "set_session", "access_token": "...", "refresh_token": "...",
    "csrf_token": "..."} — pakai sesi login Tab Web (token
    localStorage WebView) untuk engine, tanpa minta kode lagi.
    Atau (v4.5.13) {"action": "get_session_tokens"} — ambil pasangan
    token engine untuk disinkronkan APK ke localStorage WebView
    (arah sebaliknya: engine -> Web); {"action": "set_anti_detect",
    "score_pct": 85, "lose_pct": 15, "delay_min_s": 10,
    "delay_max_s": 60, "backoff_base_min": 5, "backoff_cap_min": 15}
    — atur anti-detect manual user + awal/cap backoff (v4.5.14).
    Token TIDAK PERNAH ditulis ke log. Dilindungi STATUS_TOKEN
    kalau di-set (header X-Status-Token atau ?token=<redacted> JSON
    -> JSON; form -> redirect kembali ke /status.
    Kode login TIDAK PERNAH ditulis ke log."""
    if not _status_authorized():
        if request.is_json:
            return jsonify({"error": "unauthorized"}), 401
        return ("<h1>401 Unauthorized</h1>"
                "<p>Endpoint ini dilindungi STATUS_TOKEN.</p>",
                401, {"Content-Type": "text/html; charset=utf-8"})
    action = None
    code = None
    games = None
    game = None
    access_token = None
    refresh_token = None
    csrf_token = None
    score_pct = None
    lose_pct = None
    delay_min_s = None
    delay_max_s = None
    backoff_base_min = None
    backoff_cap_min = None
    if request.is_json:
        data = request.get_json(silent=True) or {}
        action = data.get("action")
        code = data.get("code")
        games = data.get("games")
        game = data.get("game")
        access_token = data.get("access_token")
        refresh_token = data.get("refresh_token")
        csrf_token = data.get("csrf_token")
        score_pct = data.get("score_pct")
        lose_pct = data.get("lose_pct")
        delay_min_s = data.get("delay_min_s")
        delay_max_s = data.get("delay_max_s")
        backoff_base_min = data.get("backoff_base_min")
        backoff_cap_min = data.get("backoff_cap_min")
    if not action:
        action = request.form.get("action")
    if not code:
        code = request.form.get("code")
    if games is None and request.form.get("games"):
        games = [g.strip() for g in
                 request.form.get("games", "").split(",") if g.strip()]
    if game is None:
        game = request.form.get("game")
    if score_pct is None:
        score_pct = request.form.get("score_pct")
    if lose_pct is None:
        lose_pct = request.form.get("lose_pct")
    if delay_min_s is None:
        delay_min_s = request.form.get("delay_min_s")
    if delay_max_s is None:
        delay_max_s = request.form.get("delay_max_s")
    if backoff_base_min is None:
        backoff_base_min = request.form.get("backoff_base_min")
    if backoff_cap_min is None:
        backoff_cap_min = request.form.get("backoff_cap_min")
    session_tokens = None
    if action == "start":
        ok, msg = rollercoin_engine.request_start()
        status = 200 if ok else 400
    elif action == "stop":
        ok, msg = rollercoin_engine.request_stop()
        status = 200
    elif action == "request_code":
        ok, msg = rollercoin_engine.request_send_code()
        status = 200 if ok else 400
    elif action == "code":
        ok, msg = rollercoin_engine.request_code(code)
        status = 200 if ok else 400
    elif action == "set_games":
        ok, msg = rollercoin_engine.set_games(games or [])
        status = 200 if ok else 400
    elif action == "toggle":
        ok, msg = rollercoin_engine.toggle_game(game)
        status = 200 if ok else 400
    elif action == "set_session":
        ok, msg = rollercoin_engine.import_web_session(
            access_token, refresh_token, csrf_token)
        status = 200 if ok else 400
    elif action == "get_session_tokens":
        # v4.5.13: token engine -> APK -> localStorage WebView.
        # Token HANYA di jawaban JSON ini, TIDAK PERNAH di GET /
        # snapshot atau log.
        ok, result = rollercoin_engine.get_session_tokens()
        if ok:
            session_tokens = result
            msg = "Token engine dibaca — sinkronkan ke Tab Web."
        else:
            msg = result
        status = 200 if ok else 400
    elif action == "set_anti_detect":
        ok, msg = rollercoin_engine.set_anti_detect(
            score_pct=score_pct, lose_pct=lose_pct,
            delay_min_s=delay_min_s, delay_max_s=delay_max_s,
            backoff_base_min=backoff_base_min,
            backoff_cap_min=backoff_cap_min)
        status = 200 if ok else 400
    else:
        if request.is_json:
            return jsonify({"error": "action harus 'start', 'stop', "
                                    "'request_code', 'code', 'set_games', "
                                    "'toggle', 'set_session', "
                                    "'get_session_tokens', atau "
                                    "'set_anti_detect'"}), 400
        return ("<h1>400 Bad Request</h1>"
                "<p>action harus 'start', 'stop', 'request_code', 'code', "
                "'set_games', 'toggle', 'set_session', "
                "'get_session_tokens', atau 'set_anti_detect'.</p>",
                400, {"Content-Type": "text/html; charset=utf-8"})
    if request.is_json:
        body = {"rollercoin": rollercoin_engine.snapshot(),
                "message": msg}
        if session_tokens is not None:
            body["session_tokens"] = session_tokens
        return jsonify(body), status
    qs = ""
    tok = request.args.get("token")
    if tok:
        qs = f"?token=<redacted>"
    return redirect(f"/status{qs}", code=302)


def _rollercoin_rewrite_html(html):
    """Tulis ulang URL rollercoin.com di halaman proxy menjadi
    /rollercoin/web/... supaya Tab Web di APK tetap lewat server
    (IP HP tidak bocor). Host utama -> /rollercoin/web/<path>;
    subdomain (productionassets/static/avatars/...) ->
    /rollercoin/web/__host__/<host>/<path>. Hanya rewrite
    href/src/action. Guard `rollercoin/web` mencegah double-prefix
    (bug live test 9 Des 2026: canonical jadi
    /rollercoin/web/rollercoin/web)."""
    base = "/rollercoin/web"
    # (1) Host utama rollercoin.com -> base (path setelah host tetap).
    # JANGAN pakai str.replace("//rollercoin.com") polos: itu juga
    # cocok di dalam "wss://rollercoin.com" dan merusak URL WebSocket.
    html = html.replace("https://rollercoin.com", base)
    html = html.replace("http://rollercoin.com", base)
    html = re.sub(r'(?<!:)//rollercoin\.com', base, html)
    # (2) Subdomain *.rollercoin.com -> __host__ (aset JS/CSS/gambar
    # CDN juga harus lewat server, kalau tidak IP HP bocor ke CDN).
    # Lookbehind (?<!:) di pola `//...` WAJIB: tanpa itu, pola ini
    # cocok di dalam "wss://ws.rollercoin.com/cmd" (substring
    # "//ws.rollercoin.com") dan mengubahnya menjadi
    # "wss:/rollercoin/web/__host__/ws.rollercoin.com/cmd" — URL
    # WebSocket rusak, `new WebSocket()` melempar, socket game
    # (ws./nws.) tidak pernah connect, dan app RollerCoin yang
    # sudah login tidak pernah lepas dari layar loading hamster
    # (isSessionSocketChecked hanya diset saat WS nws mengirim
    # profile_info). Terbukti 9 Des 2026 19:05 WIB: Tab Web stuck
    # di loader hamster setelah login. wss:// sengaja TIDAK diubah:
    # proxy HTTP Flask ini tidak bisa mem-proxy WebSocket.
    html = re.sub(
        r'https?://([a-z0-9-]+\.)+rollercoin\.com',
        lambda m: base + "/__host__/" + m.group(0).split("://", 1)[1],
        html)
    html = re.sub(
        r'(?<!:)//([a-z0-9-]+\.)+rollercoin\.com',
        lambda m: base + "/__host__/" + m.group(0)[2:],
        html)
    # (3) Root-relative href/src/action -> base (kecuali yang sudah
    # diawali /rollercoin/web).
    html = re.sub(r'((?:href|src|action)\s*=\s*")/(?!/|rollercoin/web)',
                  r"\1" + base + "/", html)
    html = re.sub(r"((?:href|src|action)\s*=\s*')/(?!/|rollercoin/web)",
                  r"\1" + base + "/", html)
    # (3b) Root-relative content="..." (og:image, dll.) — bukan
    # href/src/action, jadi lolos dari rewrite (3) dan nyasar ke
    # Flask 404 (temuan Tab Web 9 Des 2026).
    html = re.sub(r'((?:content)\s*=\s*")/(?!/|rollercoin/web)',
                  r"\1" + base + "/", html)
    html = re.sub(r"((?:content)\s*=\s*')/(?!/|rollercoin/web)",
                  r"\1" + base + "/", html)
    # (4) JSON-LD RollerCoin sendiri kadang berisi URL cacat
    # "https://rollercoin.comhttps://productionassets..." (ditemukan
    # live 9 Des 2026, 7x di homepage) — gabungkan prefix ganda.
    html = re.sub(r"(/rollercoin/web){2,}", base, html)
    return html


def _rollercoin_rewrite_text(text):
    """Tulis ulang URL absolut rollercoin.com di teks non-HTML
    (JS/CSS/JSON): host utama -> /rollercoin/web, subdomain ->
    /rollercoin/web/__host__/<host>. JS sebelumnya dilewat mentah,
    jadi URL absolut di JS (static.*, captcha.*, productionassets.*)
    dimuat langsung dari HP (IP bocor ke CDN/captcha) dan widget
    captcha tidak lewat proxy. wss:// sengaja TIDAK diubah
    (WebSocket tidak bisa lewat proxy HTTP Flask ini) — pola
    `//...` di bawah memakai lookbehind (?<!:) supaya TIDAK cocok
    di dalam "wss://ws.rollercoin.com/cmd" (tanpa itu URL WebSocket
    rusak menjadi "wss:/rollercoin/web/__host__/ws.rollercoin.com/
    cmd" dan Tab Web stuck di loader hamster setelah login;
    terbukti 9 Des 2026 19:05 WIB)."""
    base = "/rollercoin/web"
    text = text.replace("https://rollercoin.com", base)
    text = text.replace("http://rollercoin.com", base)
    text = re.sub(r'(?<!:)//rollercoin\.com', base, text)
    text = re.sub(
        r'https?://([a-z0-9-]+\.)+rollercoin\.com',
        lambda m: base + "/__host__/" + m.group(0).split("://", 1)[1],
        text)
    text = re.sub(
        r'(?<!:)//([a-z0-9-]+\.)+rollercoin\.com',
        lambda m: base + "/__host__/" + m.group(0)[2:],
        text)
    text = re.sub(r"(/rollercoin/web){2,}", base, text)
    return text


def _rollercoin_strip_cookie_domain(set_cookie):
    """Buang atribut Domain= dari Set-Cookie RollerCoin: cookie itu
    diterbitkan untuk .rollercoin.com, tapi WebView membukanya dari
    origin Railway — cookie ber-Domain asing ditolak browser, jadi
    sesi Tab Web tidak pernah tersimpan. Tanpa Domain=, cookie jadi
    host-only untuk origin proxy (Railway) dan tersimpan normal."""
    parts = [p.strip() for p in str(set_cookie).split(";")]
    kept = [p for p in parts if not p.lower().startswith("domain=")]
    return "; ".join(kept)


def _rollercoin_rewrite_location(location):
    """Location dari RollerCoin -> lokasi yang sama lewat proxy:
    absolut rollercoin.com -> /rollercoin/web/..., relatif /...
    -> /rollercoin/web/... (relatif dihitung dari root
    rollercoin.com, BUKAN dari root Railway)."""
    if not location:
        return location
    base = "/rollercoin/web"
    if location.startswith("https://rollercoin.com"):
        return base + location[len("https://rollercoin.com"):]
    if location.startswith("http://rollercoin.com"):
        return base + location[len("http://rollercoin.com"):]
    m = re.match(r'https?://([a-z0-9-]+\.)+rollercoin\.com(/.*)?$',
                 location)
    if m:
        rest = location.split("://", 1)[1]
        host, _, tail = rest.partition("/")
        return base + "/__host__/" + host + ("/" + tail if tail else "")
    if location.startswith("/") and not location.startswith(base):
        return base + location
    return location


def _rollercoin_proxy_request(target_url):
    """Teruskan satu request WebView ke RollerCoin dan kembalikan
    respons Flask. Dipakai /rollercoin/web/* dan route origin
    (/api/*, /locales/*, ...). Perbedaan dari proxy v4.5.0:
    - POST/PUT meneruskan RAW body + Content-Type (sebelumnya
      request.form.to_dict() — POST JSON email-auth jadi body
      kosong).
    - Cookie request diteruskan; Set-Cookie respons diteruskan
      dengan Domain= dibuang (lihat helper di atas).
    - Header auth JS diteruskan (v4.5.4): `Authorization`,
      `CSRF-Token`, `X-Timezone`, `X-Requested-With`. WAJIB —
      sesi RollerCoin ada di localStorage + Bearer header (bukan
      cookie): tanpa ini panggilan terautentikasi pertama setelah
      login sampai tanpa auth -> 401 -> JS menghapus token ->
      balik ke login (laporan 9 Des 2026 19:57 WIB). Referer/
      Origin TIDAK diteruskan (engine bekerja tanpanya; Origin
      Railway bisa memicu penolakan di sisi RollerCoin).
    - Location + Cache-Control diteruskan (Location ditulis ulang
      ke proxy).
    - Respons teks (HTML/JS/CSS/JSON) ditulis ulang supaya URL
      absolut rollercoin.com lewat proxy; biner (gambar/font)
      dilewat apa adanya."""
    if not _status_authorized():
        return jsonify({"error": "unauthorized"}), 401
    client = rollercoin_engine._get_client()
    headers = {}
    ua = request.headers.get("User-Agent")
    if ua:
        headers["User-Agent"] = ua
    accept = request.headers.get("Accept")
    if accept:
        headers["Accept"] = accept
    lang = request.headers.get("Accept-Language")
    if lang:
        headers["Accept-Language"] = lang
    cookie = request.headers.get("Cookie")
    if cookie:
        headers["Cookie"] = cookie
    for _h in ("Authorization", "CSRF-Token", "X-Timezone",
               "X-Requested-With"):
        _v = request.headers.get(_h)
        if _v:
            headers[_h] = _v
    body = request.get_data() or None
    ctype_in = request.headers.get("Content-Type")
    if body is not None and ctype_in:
        headers["Content-Type"] = ctype_in
    try:
        if request.method == "POST":
            resp = client.session.post(target_url, data=body,
                                       headers=headers, timeout=30)
        else:
            resp = client.session.get(target_url, headers=headers,
                                      timeout=30)
    except Exception as exc:
        return jsonify({"error": f"proxy ke RollerCoin gagal: {exc}"}), 502
    raw_headers = getattr(resp, "headers", {}) or {}
    ctype = (raw_headers.get("Content-Type", "")
             if hasattr(raw_headers, "get") else "")
    raw = resp.content if hasattr(resp, "content") else b""
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    text_like = ("text/html" in ctype or "javascript" in ctype
                 or "text/css" in ctype or "json" in ctype
                 or "text/plain" in ctype or "xml" in ctype)
    if text_like:
        try:
            text = raw.decode("utf-8")
        except Exception:
            text = raw.decode("utf-8", "replace")
        if "text/html" in ctype:
            text = _rollercoin_rewrite_html(text)
        else:
            text = _rollercoin_rewrite_text(text)
        raw = text.encode("utf-8")
    out = Response(raw, status=resp.status_code)
    out.headers["Content-Type"] = ctype or "application/octet-stream"
    cookies = []
    try:
        if hasattr(raw_headers, "getlist"):
            cookies = raw_headers.getlist("Set-Cookie")
    except Exception:
        cookies = []
    if not cookies:
        single = (raw_headers.get("Set-Cookie")
                  if hasattr(raw_headers, "get") else None)
        cookies = [single] if single else []
    for c in cookies:
        out.headers.add("Set-Cookie",
                        _rollercoin_strip_cookie_domain(c))
    loc = (raw_headers.get("Location")
           if hasattr(raw_headers, "get") else None)
    if loc:
        out.headers["Location"] = _rollercoin_rewrite_location(loc)
    cc = (raw_headers.get("Cache-Control")
          if hasattr(raw_headers, "get") else None)
    if cc:
        out.headers["Cache-Control"] = cc
    return out


@app.before_request
def _rollercoin_static_before_request():
    """Route /static bawaan Flask membayangi route /static buatan
    (terverifikasi 9 Des 2026: selalu 404), jadi request /static/*
    dari WebView (mis. /static/img/icon/hamster.svg) dicegat di sini
    dan di-proxy ke rollercoin.com. Server ini tidak punya file
    statis sendiri (tidak ada folder static/), jadi tidak ada yang
    tertimpa."""
    if request.path == "/static" or request.path.startswith("/static/"):
        if not _status_authorized():
            return jsonify({"error": "unauthorized"}), 401
        target = ROLLERCOIN_HOST + request.path
        if request.query_string:
            target += ("?" + request.query_string.decode("utf-8",
                                                          "replace"))
        return _rollercoin_proxy_request(target)
    return None


@app.route("/api/<path:subpath>", methods=["GET", "POST"])
@app.route("/locales/<path:subpath>", methods=["GET", "POST"])
@app.route("/fav/<path:subpath>", methods=["GET", "POST"])
@app.route("/pwa/<path:subpath>", methods=["GET", "POST"])
@app.route("/_next/<path:subpath>", methods=["GET", "POST"])
@app.route("/manifest.json", methods=["GET"])
def rollercoin_origin_proxy(subpath=""):
    """Request origin-relatif dari WebView Tab Web: JS RollerCoin
    memanggil /api/* (captcha-status, email-auth, ...),
    /locales/* (file terjemahan i18n), /fav/*, /pwa/*, /_next/*
    secara relatif terhadap origin — origin WebView adalah host
    Railway, jadi tanpa route ini semuanya 404 di Flask: tombol
    CONTINUE spinner selamanya, kunci i18n mentah (LOGIN.ROLLER-
    COINLOGIN, signUp.email, ...), gambar rusak. Diteruskan apa
    adanya ke rollercoin.com (host yang sama)."""
    target = ROLLERCOIN_HOST + request.path
    if request.query_string:
        target += "?" + request.query_string.decode("utf-8", "replace")
    return _rollercoin_proxy_request(target)


@app.route("/rollercoin/web", methods=["GET", "POST"])
@app.route("/rollercoin/web/", methods=["GET", "POST"])
@app.route("/rollercoin/web/<path:subpath>", methods=["GET", "POST"])
def rollercoin_web(subpath=""):
    """Proxy Tab Web RollerCoin lewat server (v4.5.1): APK menampilkan
    halaman ini DI DALAM APK — bukan browser HP, bukan WebView
    langsung ke rollercoin.com. RollerCoin hanya melihat IP server.
    Sesi login server dipakai (cookie dari engine). Dilindungi
    STATUS_TOKEN kalau di-set.
    Route /rollercoin/web/ (trailing slash) eksplisit: converter
    <path:> tidak cocok string kosong, jadi tanpa route ini Flask
    menjawab 404 (temuan Tab Web 9 Des 2026).
    BATAS JUJUR: halaman awal + navigasi dasar + API/locale lewat
    route origin di atas; interaksi penuh SPA (mis. drag-and-drop
    tata letak miner) dan WebSocket game belum terverifikasi."""
    # Subdomain via __host__: /rollercoin/web/__host__/<host>/<path>.
    # HANYA host *.rollercoin.com — bukan open proxy.
    target_host = ROLLERCOIN_HOST
    path = "/" + subpath if subpath else "/"
    if subpath.startswith("__host__/"):
        rest = subpath[len("__host__/"):]
        host, _, tail = rest.partition("/")
        if not (host == "rollercoin.com"
                or host.endswith(".rollercoin.com")):
            return jsonify({"error": "host tidak diizinkan"}), 400
        target_host = "https://" + host
        path = "/" + tail
    if request.query_string:
        path += "?" + request.query_string.decode("utf-8", "replace")
    return _rollercoin_proxy_request(target_host + path)


# Path yang TIDAK PERNAH di-proxy catch-all di bawah (tetap 404
# Flask): keputusan tanpa Telegram (test test_no_telegram_routes).
_ROLLERCOIN_CATCHALL_DENY = ("/telegram", "/webhook", "/start",
                             "/stop")


@app.errorhandler(404)
def _rollercoin_catchall_404(exc):
    """Catch-all Tab Web (v4.5.2): path apa pun yang tidak punya
    route Flask di-proxy ke rollercoin.com — seolah-olah
    /rollercoin/web/<path>. Tanpa ini, navigasi HARD root-relative
    di SPA RollerCoin (mis. /thank-you-verify yang 1 detik setelah
    load menjalankan `location.href = '/game'`) mendarat di
    https://<railway>/game dan Flask menjawab 404 putih (laporan
    9 Des 2026 18:39 WIB: captcha + kode berhasil, lalu Not Found).
    Handler ini HANYA jalan kalau tidak ada route yang cocok, jadi
    /, /status, /rollercoin/control, /rollercoin/web*, /api/* dan
    semua route engine lain tidak tersentuh. Kalau RollerCoin
    sendiri 404 untuk path itu, status 404 dipertahankan — tapi
    isinya halaman NOTFOUND RollerCoin, bukan halaman putih Flask.
    Hanya GET/POST yang di-proxy; method lain tetap 404 Flask."""
    path = request.path
    if path in _ROLLERCOIN_CATCHALL_DENY:
        # Tetap 404 Flask biasa (bukan proxy): kembalikan respons
        # 404 eksplisit, jangan `return exc` (perilaku itu
        # tergantung versi Flask) dan jangan abort() di dalam
        # errorhandler.
        return ("<!doctype html><html><head><title>404 Not Found"
                "</title></head><body><h1>Not Found</h1><p>The "
                "requested URL was not found on the server. If you "
                "entered the URL manually please check your spelling "
                "and try again.</p></body></html>", 404)
    if request.method not in ("GET", "POST"):
        return ("<!doctype html><html><head><title>404 Not Found"
                "</title></head><body><h1>Not Found</h1><p>The "
                "requested URL was not found on the server. If you "
                "entered the URL manually please check your spelling "
                "and try again.</p></body></html>", 404)
    target = ROLLERCOIN_HOST + path
    if request.query_string:
        target += ("?" + request.query_string.decode("utf-8",
                                                      "replace"))
    return _rollercoin_proxy_request(target)


STATUS_HTML = """<!DOCTYPE html>
<html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="30">
<title>Satoshion Auto-Claim — Status Server</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#070b16;color:#eaf1ff;font-family:-apple-system,"Segoe UI",Roboto,Arial,sans-serif;padding:20px}}
.wrap{{max-width:720px;margin:0 auto}}
h1{{font-size:22px;margin-bottom:4px}} h1 span{{color:#40c4ff}}
.sub{{color:#8fa3c8;font-size:13px;margin-bottom:18px}}
.card{{background:#0e1b33;border:1px solid #2a3f66;border-radius:14px;padding:16px;margin-bottom:14px}}
.card h2{{font-size:14px;color:#8fa3c8;margin-bottom:10px}}
.big{{font-size:32px;font-weight:700}} .big small{{font-size:16px;color:#8fa3c8}}
.pill{{display:inline-block;padding:4px 12px;border-radius:20px;font-size:12px;font-weight:700}}
.pill.running{{background:#0a3d2e;color:#00e676}} .pill.waiting,.pill.backoff,.pill.waiting_for_pin{{background:#4a3200;color:#ffb300}}
.pill.idle,.pill.login,.pill.stopped{{background:#263238;color:#b0bec5}} .pill.blocked{{background:#3d0a0a;color:#ff5252}}
button{{border:0;border-radius:10px;padding:10px 18px;font-size:14px;font-weight:700;cursor:pointer;color:#fff}}
button.start{{background:#00a152}} button.stop{{background:#c62828}} button:disabled{{opacity:.45;cursor:default}}
.grid{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px}}
.stat{{background:#12264d;border:1px solid #2a3f66;border-radius:12px;padding:12px}}
.stat .v{{font-size:20px;font-weight:700}} .stat .k{{font-size:12px;color:#8fa3c8}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
td,th{{padding:6px 4px;border-bottom:1px solid #1c2f52;text-align:left}}
th{{color:#8fa3c8;font-weight:600}} .ok{{color:#00e676}} .bad{{color:#ff5252}} .warn{{color:#ffb300}}
.alert{{background:#3d0a0a;border:1px solid #ff5252}} .alert h2{{color:#ff5252}} .alert p{{font-size:14px;line-height:1.6}}
.okbanner{{background:#0a3d2e;border:1px solid #00e676}} .okbanner h2{{color:#00e676}} .okbanner p{{font-size:13px;color:#b0bec5}}
pre{{background:#050914;border:1px solid #1c2f52;border-radius:10px;padding:12px;font-size:12px;white-space:pre-wrap;word-break:break-word;color:#b0bec5}}
.note{{font-size:12px;color:#8fa3c8;line-height:1.6}}
a{{color:#40c4ff}}
</style></head><body><div class="wrap">
<h1>CryptoRetjeh <span>Satoshion Auto-Claim</span> — Server</h1>
<p class="sub">Server gratis &middot; refresh otomatis 30 detik &middot; kontrol: Suspend/Resume service di dashboard</p>
{health_banner}
<div class="card"><h2>STATUS ENGINE</h2>
<p><span class="pill {phase_class}">{status}</span></p>
<p style="margin-top:10px">Saldo: <span class="big">{balance} <small>SATS</small></span></p>
<p class="note">Solver: {solver} &middot; Email: {email} &middot; Uptime: {uptime} &middot; Terakhir klaim: {last_claim_time}</p>
</div>
<div class="grid">
<div class="stat"><div class="v">{verified_claims}</div><div class="k">Klaim terverifikasi</div></div>
<div class="stat"><div class="v">{verified_sats} SATS</div><div class="k">Total reward terverifikasi</div></div>
<div class="stat"><div class="v">{verified_24h} SATS</div><div class="k">Terverifikasi 24 jam</div></div>
<div class="stat"><div class="v">{failed}</div><div class="k">Gagal</div></div>
<div class="stat"><div class="v">{consec}</div><div class="k">Gagal beruntun</div></div>
<div class="stat"><div class="v">{backoff}</div><div class="k">Backoff (siklus)</div></div>
</div>
<div class="card"><h2>KLAIM TERAKHIR</h2>{last_claim_html}</div>
<div class="card"><h2>TASK LAIN (WHEEL / HACK / FAUCET / CHECK-IN / MINING)</h2>{extra_tasks_html}</div>
<div class="card"><h2>ENGINE AVISO (SURFING + YOUTUBE, RUB)</h2>{aviso_card}</div>
<div class="card"><h2>ENGINE KRONAZ (CRANE + BONUS HARIAN, RUB)</h2>{kronaz_card}</div>
<div class="card"><h2>ENGINE SEOFAST (SURFING + SURAT + TRANSITIONS + YOUTUBE, RUB)</h2>{seofast_card}</div>
<div class="card"><h2>ENGINE WMRFAST (YOUTUBE + TRANSITIONS, RUB)</h2>{wmrfast_card}</div>
<div class="card"><h2>ENGINE ROLLERCOIN (15 MINI-GAME, POWER)</h2>{rollercoin_card}</div>
<div class="card"><h2>LOG TERAKHIR</h2><pre>{log_html}</pre></div>
<p class="note">Tidak ada auto-withdraw di server ini. Withdraw tetap manual lewat situs Satoshion / APK. Riwayat klaim disimpan di file history.json (best-effort — hilang kalau service restart). Free tier tidur kalau idle (Render 15 menit tanpa traffic masuk; Railway 5–10 menit tanpa traffic keluar): pasang keep-alive (UptimeRobot / cron-job.org) yang ping endpoint / tiap 5 menit.</p>
</div></body></html>"""


def _esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def _aviso_card_html(aviso_snap, token_qs):
    """Kartu engine Aviso di /status: status, saldo RUB, klaim, task
    Surf/YouTube terakhir, log Aviso, + tombol Start/Stop (form POST
    ke /aviso/control; token query dipertahankan kalau halaman dibuka
    dengan ?token=)."""
    phase = aviso_snap["status"]
    phase_class = phase if phase in (
        "running", "waiting", "backoff", "idle", "login", "stopped",
        "blocked", "waiting_for_pin") else "stopped"
    rows = ""
    for tid, label in (("surf", "Surfing"), ("youtube", "YouTube")):
        info = (aviso_snap.get("tasks") or {}).get(tid)
        if info:
            rows += (f"<tr><th>{label}</th><td>{_esc(info['outcome'].upper())}</td>"
                     f"<td>{_esc(info['detail'])}</td><td>{_esc(info['time'])}</td></tr>")
        else:
            rows += (f"<tr><th>{label}</th><td>—</td>"
                     f"<td>Belum jalan</td><td>—</td></tr>")
    tasks_html = ("<table><tr><th>Task</th><th>Status</th>"
                  "<th>Detail</th><th>Waktu</th></tr>"
                  f"{rows}</table>")
    if aviso_snap.get("blocked_reason"):
        tasks_html += (f"<p class=\"note\" style=\"color:#ff5252;margin-top:8px\">"
                       f"{_esc(aviso_snap['blocked_reason'])}</p>")
    if not aviso_snap.get("configured"):
        tasks_html += ("<p class=\"note\" style=\"margin-top:8px\">"
                       "Isi AVISO_USERNAME dan AVISO_PASSWORD di "
                       "Environment Variables Railway, lalu tekan Start.</p>")
    last = aviso_snap.get("last_claim")
    last_html = ("<p class=\"note\">Belum ada klaim Aviso.</p>" if not last
                 else (f"<p class=\"note\">Terakhir klaim: "
                       f"{_esc(last.get('time', '-'))} &middot; "
                       f"{_esc(last.get('task', '-'))} &middot; "
                       f"{last.get('reported_reward')} RUB &middot; "
                       f"{_esc(last.get('verification', '-'))}</p>"))
    running = aviso_snap.get("running")
    start_dis = "disabled" if running else ""
    stop_dis = "" if running else "disabled"
    pin_form = ""
    if phase == "waiting_for_pin":
        pin_form = (
            "<form method=\"post\" action=\"/aviso/control"
            f"{token_qs}\" style=\"margin-top:12px\">"
            "<input type=\"hidden\" name=\"action\" value=\"pin\">"
            "<input type=\"text\" name=\"code\" "
            "placeholder=\"Kode PIN dari email\" maxlength=\"12\" "
            "inputmode=\"numeric\" autocomplete=\"one-time-code\" "
            "style=\"padding:10px;border-radius:10px;border:1px solid "
            "#2a3f66;background:#050914;color:#eaf1ff;font-size:16px;"
            "width:180px\" required> "
            "<button class=\"start\" type=\"submit\">KIRIM PIN</button>"
            "</form>"
            "<p class=\"note\" style=\"margin-top:8px\">Aviso mengirim "
            "kode PIN ke email akun saat login dari perangkat/IP baru "
            "— berlaku 1 jam, jangan dibagikan. Kode salah? Tekan STOP "
            "lalu START untuk login ulang (PIN baru dikirim ke email), "
            "lalu kirim kode terbaru di sini.</p>")
        if aviso_snap.get("pin_error"):
            pin_form += (f"<p class=\"note\" style=\"color:#ff5252;"
                         f"margin-top:8px\">"
                         f"Kode PIN ditolak: {_esc(aviso_snap['pin_error'])}</p>")
    return (
        f"<p><span class=\"pill {phase_class}\">{_esc(phase.upper())}</span>"
        f" <span class=\"note\">Enabled: "
        f"{'ya' if aviso_snap.get('enabled') else 'tidak (stopped)'}</span></p>"
        f"<p style=\"margin-top:10px\">Saldo: <span class=\"big\">"
        f"{aviso_snap['balance_rub'] if aviso_snap['balance_rub'] is not None else '-'} "
        f"<small>RUB</small></span></p>"
        f"<p class=\"note\">Username: {_esc(aviso_snap.get('username', '-'))} "
        f"&middot; Klaim terverifikasi: {aviso_snap['total_verified_claims']} "
        f"&middot; Total: {aviso_snap['total_verified_rub']} RUB "
        f"&middot; Gagal: {aviso_snap['total_failed']} "
        f"&middot; Gagal beruntun: {aviso_snap['consecutive_fails']}</p>"
        f"<div style=\"margin:12px 0\">{tasks_html}</div>"
        f"{last_html}"
        f"{pin_form}"
        f"<div style=\"display:flex;gap:10px;margin-top:12px\">"
        f"<form method=\"post\" action=\"/aviso/control{token_qs}\">"
        f"<input type=\"hidden\" name=\"action\" value=\"start\">"
        f"<button class=\"start\" type=\"submit\" {start_dis}>▶ START AVISO</button></form>"
        f"<form method=\"post\" action=\"/aviso/control{token_qs}\">"
        f"<input type=\"hidden\" name=\"action\" value=\"stop\">"
        f"<button class=\"stop\" type=\"submit\" {stop_dis}>■ STOP AVISO</button></form>"
        f"</div>"
        f"<pre style=\"margin-top:12px\">{_esc(chr(10).join(aviso_snap.get('recent_log') or []) or '(log Aviso kosong)')}</pre>"
    )


def _kronaz_card_html(kronaz_snap, token_qs):
    """Kartu engine Kronaz di /status: status, saldo RUB, klaim, task
    per jenis (Crane/Bonus/Surfing/YouTube/Mining) + baris unsupported
    (Letters/Jobs/Tap) + waiting_reason, log Kronaz, + tombol
    Start/Stop (form POST ke /kronaz/control; token query
    dipertahankan kalau halaman dibuka dengan ?token=). Mining TIDAK
    menampilkan RUB per collect (blok bukan RUB) — hanya blok, share,
    estimasi ronde, dan settlement berikut."""
    phase = kronaz_snap["status"]
    phase_class = phase if phase in (
        "running", "waiting", "backoff", "idle", "login", "stopped",
        "blocked", "waiting_for_pin") else "stopped"
    rows = ""
    for tid, label in (("crane", "Crane"), ("bonus", "Bonus Harian"),
                       ("surfing", "Surfing"), ("youtube", "YouTube"),
                       ("mining", "Mining Collect"),
                       ("mining_claim", "Mining Claim")):
        info = (kronaz_snap.get("tasks") or {}).get(tid)
        if info:
            detail = info.get("detail", "")
            if tid == "mining":
                extra = []
                if info.get("blocks_collected") is not None:
                    extra.append(f"Blok terkumpul: "
                                 f"{info['blocks_collected']}")
                if info.get("round_share_pct") is not None:
                    extra.append(f"Share ronde: "
                                 f"{info['round_share_pct']}%")
                if info.get("round_estimate_rub") is not None:
                    extra.append(f"Estimasi ronde: "
                                 f"{info['round_estimate_rub']} RUB")
                if info.get("round_ends"):
                    extra.append(f"Settlement: {info['round_ends']}")
                if extra:
                    detail += (" — " if detail else "") + "; ".join(extra)
            rows += (f"<tr><th>{label}</th><td>{_esc(info['outcome'].upper())}</td>"
                     f"<td>{_esc(detail)}</td><td>{_esc(info['time'])}</td></tr>")
        else:
            rows += (f"<tr><th>{label}</th><td>—</td>"
                     f"<td>Belum jalan</td><td>—</td></tr>")
    for tid, label in (("letters", "Letters"), ("jobs", "Tasks"),
                       ("tap", "Tap")):
        reason = (kronaz_snap.get("unsupported") or {}).get(tid, "")
        rows += (f"<tr><th>{label}</th><td>TIDAK DIDUKUNG</td>"
                 f"<td>{_esc(reason)}</td><td>—</td></tr>")
    tasks_html = ("<table><tr><th>Task</th><th>Status</th>"
                  "<th>Detail</th><th>Waktu</th></tr>"
                  f"{rows}</table>")
    if kronaz_snap.get("blocked_reason"):
        tasks_html += (f"<p class=\"note\" style=\"color:#ff5252;margin-top:8px\">"
                       f"{_esc(kronaz_snap['blocked_reason'])}</p>")
    if kronaz_snap.get("waiting_reason"):
        tasks_html += (f"<p class=\"note\" style=\"color:#ffb020;margin-top:8px\">"
                       f"Menunggu: {_esc(kronaz_snap['waiting_reason'])}</p>")
    if not kronaz_snap.get("configured"):
        tasks_html += ("<p class=\"note\" style=\"margin-top:8px\">"
                       "Isi KRONAZ_EMAIL dan KRONAZ_PASSWORD di "
                       "Environment Variables Railway, lalu tekan Start.</p>")
    last = kronaz_snap.get("last_claim")
    last_html = ("<p class=\"note\">Belum ada klaim Kronaz.</p>" if not last
                 else (f"<p class=\"note\">Terakhir klaim: "
                       f"{_esc(last.get('time', '-'))} &middot; "
                       f"{_esc(last.get('task', '-'))} &middot; "
                       f"{last.get('reported_reward')} RUB &middot; "
                       f"{_esc(last.get('verification', '-'))}</p>"))
    running = kronaz_snap.get("running")
    start_dis = "disabled" if running else ""
    stop_dis = "" if running else "disabled"
    pin_form = ""
    if phase == "waiting_for_pin":
        pin_form = (
            "<form method=\"post\" action=\"/kronaz/control"
            f"{token_qs}\" style=\"margin-top:12px\">"
            "<input type=\"hidden\" name=\"action\" value=\"pin\">"
            "<input type=\"text\" name=\"code\" "
            "placeholder=\"Kode PIN dari email\" maxlength=\"12\" "
            "inputmode=\"numeric\" autocomplete=\"one-time-code\" "
            "style=\"padding:10px;border-radius:10px;border:1px solid "
            "#2a3f66;background:#050914;color:#eaf1ff;font-size:16px;"
            "width:180px\" required> "
            "<button class=\"start\" type=\"submit\">KIRIM PIN</button>"
            "</form>"
            "<p class=\"note\" style=\"margin-top:8px\">Kronaz mengirim "
            "kode PIN ke email akun saat login dari perangkat/IP baru "
            "— berlaku 1 jam, jangan dibagikan. <b>Catatan jujur:</b> "
            "script Kronaz tidak punya endpoint kirim PIN, jadi kode "
            "di sini hanya memicu 1x percobaan login ulang — kalau "
            "situs masih minta PIN, kirim kode terbaru.</p>")
        if kronaz_snap.get("pin_error"):
            pin_form += (f"<p class=\"note\" style=\"color:#ff5252;"
                         f"margin-top:8px\">"
                         f"Kode PIN ditolak: {_esc(kronaz_snap['pin_error'])}</p>")
    return (
        f"<p><span class=\"pill {phase_class}\">{_esc(phase.upper())}</span>"
        f" <span class=\"note\">Enabled: "
        f"{'ya' if kronaz_snap.get('enabled') else 'tidak (stopped)'}</span></p>"
        f"<p style=\"margin-top:10px\">Saldo: <span class=\"big\">"
        f"{kronaz_snap['balance_rub'] if kronaz_snap['balance_rub'] is not None else '-'} "
        f"<small>RUB</small></span></p>"
        f"<p class=\"note\">Email: {_esc(kronaz_snap.get('username', '-'))} "
        f"&middot; Klaim terverifikasi: {kronaz_snap['total_verified_claims']} "
        f"&middot; Total: {kronaz_snap['total_verified_rub']} RUB "
        f"&middot; Gagal: {kronaz_snap['total_failed']} "
        f"&middot; Gagal beruntun: {kronaz_snap['consecutive_fails']}</p>"
        f"<div style=\"margin:12px 0\">{tasks_html}</div>"
        f"{last_html}"
        f"{pin_form}"
        f"<div style=\"display:flex;gap:10px;margin-top:12px\">"
        f"<form method=\"post\" action=\"/kronaz/control{token_qs}\">"
        f"<input type=\"hidden\" name=\"action\" value=\"start\">"
        f"<button class=\"start\" type=\"submit\" {start_dis}>▶ START KRONAZ</button></form>"
        f"<form method=\"post\" action=\"/kronaz/control{token_qs}\">"
        f"<input type=\"hidden\" name=\"action\" value=\"stop\">"
        f"<button class=\"stop\" type=\"submit\" {stop_dis}>■ STOP KRONAZ</button></form>"
        f"</div>"
        f"<pre style=\"margin-top:12px\">{_esc(chr(10).join(kronaz_snap.get('recent_log') or []) or '(log Kronaz kosong)')}</pre>"
    )


def _seofast_card_html(seofast_snap, token_qs):
    """Kartu engine SeoFast di /status: status, saldo RUB, klaim, task
    per jenis (Surfing/Surat/Transitions/YouTube) + baris unsupported
    (Tests/Tasks/Sosial) + log SeoFast + tombol Start/Stop (form POST
    ke /seofast/control; token query dipertahankan kalau halaman
    dibuka dengan ?token=). TIDAK ADA formulir PIN — SeoFast tidak
    punya alur PIN."""
    phase = seofast_snap["status"]
    phase_class = phase if phase in (
        "running", "waiting", "backoff", "idle", "login", "stopped",
        "blocked") else "stopped"
    rows = ""
    for tid, label in (("surfing", "Surfing"),
                       ("mails", "Surat"),
                       ("transitions", "Transitions"),
                       ("youtube", "YouTube")):
        info = (seofast_snap.get("tasks") or {}).get(tid)
        if info:
            rows += (f"<tr><th>{label}</th><td>{_esc(info['outcome'].upper())}</td>"
                     f"<td>{_esc(info['detail'])}</td><td>{_esc(info['time'])}</td></tr>")
        else:
            rows += (f"<tr><th>{label}</th><td>—</td>"
                     f"<td>Belum jalan</td><td>—</td></tr>")
    for tid, label in (("tests", "Tests"), ("tasks", "Tasks"),
                       ("social", "VK/Telegram/TikTok")):
        reason = (seofast_snap.get("unsupported") or {}).get(tid, "")
        rows += (f"<tr><th>{label}</th><td>TIDAK DIDUKUNG</td>"
                 f"<td>{_esc(reason)}</td><td>—</td></tr>")
    tasks_html = ("<table><tr><th>Task</th><th>Status</th>"
                  "<th>Detail</th><th>Waktu</th></tr>"
                  f"{rows}</table>")
    if seofast_snap.get("blocked_reason"):
        tasks_html += (f"<p class=\"note\" style=\"color:#ff5252;margin-top:8px\">"
                       f"{_esc(seofast_snap['blocked_reason'])}</p>")
    if not seofast_snap.get("configured"):
        tasks_html += ("<p class=\"note\" style=\"margin-top:8px\">"
                       "Isi SEOFAST_USERNAME dan SEOFAST_PASSWORD di "
                       "Environment Variables Railway, lalu tekan Start.</p>")
    last = seofast_snap.get("last_claim")
    last_html = ("<p class=\"note\">Belum ada klaim SeoFast.</p>" if not last
                 else (f"<p class=\"note\">Terakhir klaim: "
                       f"{_esc(last.get('time', '-'))} &middot; "
                       f"{_esc(last.get('task', '-'))} &middot; "
                       f"{last.get('reported_reward')} RUB &middot; "
                       f"{_esc(last.get('verification', '-'))}</p>"))
    running = seofast_snap.get("running")
    start_dis = "disabled" if running else ""
    stop_dis = "" if running else "disabled"
    return (
        f"<p><span class=\"pill {phase_class}\">{_esc(phase.upper())}</span>"
        f" <span class=\"note\">Enabled: "
        f"{'ya' if seofast_snap.get('enabled') else 'tidak (stopped)'}</span></p>"
        f"<p style=\"margin-top:10px\">Saldo: <span class=\"big\">"
        f"{seofast_snap['balance_rub'] if seofast_snap['balance_rub'] is not None else '-'} "
        f"<small>RUB</small></span></p>"
        f"<p class=\"note\">Username: {_esc(seofast_snap.get('username', '-'))} "
        f"&middot; Klaim terverifikasi: {seofast_snap['total_verified_claims']} "
        f"&middot; Total: {seofast_snap['total_verified_rub']} RUB "
        f"&middot; Gagal: {seofast_snap['total_failed']} "
        f"&middot; Gagal beruntun: {seofast_snap['consecutive_fails']}</p>"
        f"<div style=\"margin:12px 0\">{tasks_html}</div>"
        f"{last_html}"
        f"<div style=\"display:flex;gap:10px;margin-top:12px\">"
        f"<form method=\"post\" action=\"/seofast/control{token_qs}\">"
        f"<input type=\"hidden\" name=\"action\" value=\"start\">"
        f"<button class=\"start\" type=\"submit\" {start_dis}>▶ START SEOFAST</button></form>"
        f"<form method=\"post\" action=\"/seofast/control{token_qs}\">"
        f"<input type=\"hidden\" name=\"action\" value=\"stop\">"
        f"<button class=\"stop\" type=\"submit\" {stop_dis}>■ STOP SEOFAST</button></form>"
        f"</div>"
        f"<pre style=\"margin-top:12px\">{_esc(chr(10).join(seofast_snap.get('recent_log') or []) or '(log SeoFast kosong)')}</pre>"
    )


def _wmrfast_card_html(wmrfast_snap, token_qs):
    """Kartu engine WMRFast di /status: status, saldo RUB, klaim, task
    per jenis (YouTube/Transitions) + baris unsupported
    (Withdraw/Referral) + log WMRFast + tombol Start/Stop (form POST
    ke /wmrfast/control; token query dipertahankan kalau halaman
    dibuka dengan ?token=). TIDAK ADA formulir PIN/OTP — login
    berhenti di MENUNGGU CAPTCHA / MENUNGGU OTP."""
    phase = wmrfast_snap["status"]
    phase_class = phase if phase in (
        "running", "waiting", "backoff", "idle", "login", "stopped",
        "blocked") else "stopped"
    rows = ""
    for tid, label in (("youtube", "YouTube"),
                       ("website", "Transitions")):
        info = (wmrfast_snap.get("tasks") or {}).get(tid)
        if info:
            rows += (f"<tr><th>{label}</th><td>{_esc(info['outcome'].upper())}</td>"
                     f"<td>{_esc(info['detail'])}</td><td>{_esc(info['time'])}</td></tr>")
        else:
            rows += (f"<tr><th>{label}</th><td>—</td>"
                     f"<td>Belum jalan</td><td>—</td></tr>")
    for tid, label in (("withdraw", "Withdraw"),
                       ("referral", "Referral")):
        reason = (wmrfast_snap.get("unsupported") or {}).get(tid, "")
        rows += (f"<tr><th>{label}</th><td>TIDAK DIDUKUNG</td>"
                 f"<td>{_esc(reason)}</td><td>—</td></tr>")
    tasks_html = ("<table><tr><th>Task</th><th>Status</th>"
                  "<th>Detail</th><th>Waktu</th></tr>"
                  f"{rows}</table>")
    if wmrfast_snap.get("blocked_reason"):
        tasks_html += (f"<p class=\"note\" style=\"color:#ff5252;margin-top:8px\">"
                       f"{_esc(wmrfast_snap['blocked_reason'])}</p>")
    if not wmrfast_snap.get("configured"):
        tasks_html += ("<p class=\"note\" style=\"margin-top:8px\">"
                       "Isi WMRFAST_USERNAME dan WMRFAST_PASSWORD di "
                       "Environment Variables Railway, lalu tekan Start.</p>")
    last = wmrfast_snap.get("last_claim")
    last_html = ("<p class=\"note\">Belum ada klaim WMRFast.</p>" if not last
                 else (f"<p class=\"note\">Terakhir klaim: "
                       f"{_esc(last.get('time', '-'))} &middot; "
                       f"{_esc(last.get('task', '-'))} &middot; "
                       f"{last.get('reported_reward')} RUB &middot; "
                       f"{_esc(last.get('verification', '-'))}</p>"))
    running = wmrfast_snap.get("running")
    start_dis = "disabled" if running else ""
    stop_dis = "" if running else "disabled"
    return (
        f"<p><span class=\"pill {phase_class}\">{_esc(phase.upper())}</span>"
        f" <span class=\"note\">Enabled: "
        f"{'ya' if wmrfast_snap.get('enabled') else 'tidak (stopped)'}</span></p>"
        f"<p style=\"margin-top:10px\">Saldo: <span class=\"big\">"
        f"{wmrfast_snap['balance_rub'] if wmrfast_snap['balance_rub'] is not None else '-'} "
        f"<small>RUB</small></span></p>"
        f"<p class=\"note\">Username: {_esc(wmrfast_snap.get('username', '-'))} "
        f"&middot; Klaim terverifikasi: {wmrfast_snap['total_verified_claims']} "
        f"&middot; Total: {wmrfast_snap['total_verified_rub']} RUB "
        f"&middot; Gagal: {wmrfast_snap['total_failed']} "
        f"&middot; Gagal beruntun: {wmrfast_snap['consecutive_fails']}</p>"
        f"<div style=\"margin:12px 0\">{tasks_html}</div>"
        f"{last_html}"
        f"<div style=\"display:flex;gap:10px;margin-top:12px\">"
        f"<form method=\"post\" action=\"/wmrfast/control{token_qs}\">"
        f"<input type=\"hidden\" name=\"action\" value=\"start\">"
        f"<button class=\"start\" type=\"submit\" {start_dis}>▶ START WMRFAST</button></form>"
        f"<form method=\"post\" action=\"/wmrfast/control{token_qs}\">"
        f"<input type=\"hidden\" name=\"action\" value=\"stop\">"
        f"<button class=\"stop\" type=\"submit\" {stop_dis}>■ STOP WMRFAST</button></form>"
        f"</div>"
        f"<pre style=\"margin-top:12px\">{_esc(chr(10).join(wmrfast_snap.get('recent_log') or []) or '(log WMRFast kosong)')}</pre>"
    )



def _rollercoin_card_html(snap, token_qs):
    """Kartu engine RollerCoin di /status: status, power, game terakhir,
    15 game + status toggle, unsupported + unverified + log + tombol
    Start/Stop, Kirim Kode, dan formulir kode login (form POST ke
    /rollercoin/control; token query dipertahankan kalau halaman
    dibuka dengan ?token=<redacted>"""
    phase = snap["status"]
    phase_class = phase if phase in (
        "running", "waiting", "backoff", "idle", "login", "stopped",
        "blocked", "waiting_code", "waiting_captcha") else "stopped"
    power = snap.get("power_ghs")
    power_txt = f"{power:.4f} Gh/s" if power is not None else "-"
    # v4.5.9: breakdown Miner (permanen) vs Game (sementara) — satuan
    # GH/s mentah, sama seperti power_txt di atas.
    miners = snap.get("miners_power")
    games_p = snap.get("games_power")
    miners_txt = f"{miners:.4f} Gh/s" if miners is not None else "-"
    games_txt = f"{games_p:.4f} Gh/s" if games_p is not None else "-"
    bal = snap.get("balance")
    bal_txt = f"{bal}" if bal is not None else "-"
    rows = ""
    for gid in sorted(snap["games"], key=lambda x: int(x)):
        info = snap["games"][gid]
        onoff = "ON" if info.get("enabled") else "OFF"
        rows += (f"<tr><th>{_esc(info['name'])} ({onoff})</th>"
                 f"<td>{_esc(info['outcome'].upper())}</td>"
                 f"<td>{_esc(info['detail'])}</td>"
                 f"<td>{_esc(info['time'])}</td></tr>")
    for tid, label in (("withdraw", "Withdraw"),
                       ("buy_miner", "Beli Miner")):
        reason = (snap.get("unsupported") or {}).get(tid, "")
        rows += (f"<tr><th>{label}</th><td>TIDAK DIDUKUNG</td>"
                 f"<td>{_esc(reason)}</td><td>-</td></tr>")
    tasks_html = ("<table><tr><th>Game / Fitur</th><th>Status</th>"
                  "<th>Detail</th><th>Waktu</th></tr>"
                  f"{rows}</table>")
    if snap.get("blocked_reason"):
        tasks_html += (f"<p class=\"note\" style=\"color:#ff5252;margin-top:8px\">"
                       f"{_esc(snap['blocked_reason'])}</p>")
    if snap.get("unverified"):
        items = "; ".join(
            f"{_esc(u['key'])}: {_esc(u['reason'])}"
            for u in snap["unverified"])
        tasks_html += (f"<p class=\"note\" style=\"margin-top:8px\">"
                       f"Belum terverifikasi: {items}</p>")
    if not snap.get("configured"):
        tasks_html += ("<p class=\"note\" style=\"margin-top:8px\">"
                       "Isi ROLLERCOIN_EMAIL di Environment Variables "
                       "Railway, lalu tekan Start.</p>")
    last = snap.get("last_game")
    last_html = ("<p class=\"note\">Belum ada game yang dimainkan.</p>"
                 if not last else
                 (f"<p class=\"note\">Terakhir: "
                  f"{_esc(last.get('game', '-'))} &middot; "
                  f"{_esc(last.get('outcome', '-').upper())} &middot; "
                  f"{_esc(last.get('detail', '-'))}</p>"))
    log_html = _esc("\n".join(snap.get("recent_log") or []) or "(log kosong)")
    return f"""<p><span class="pill {phase_class}">{_esc(phase.upper())}</span>
<span class="note">Power: <b>{_esc(power_txt)}</b> &middot; Saldo: <b>{_esc(bal_txt)}</b>
&middot; Miner: <b>{_esc(miners_txt)}</b> (permanen) &middot; Game: <b>{_esc(games_txt)}</b> (sementara)
&middot; Game aktif: <b>{len(snap.get('games_enabled') or [])}/15</b>
&middot; Terverifikasi: <b>{snap.get('total_verified_games', 0)}</b>
&middot; Email: {_esc(snap.get('email', '-'))}</span></p>
{tasks_html}
{last_html}
<form method="post" action="/rollercoin/control{token_qs}" style="margin-top:10px">
<input type="hidden" name="action" value="start">
<button class="start" type="submit">START ROLLERCOIN</button></form>
<form method="post" action="/rollercoin/control{token_qs}">
<input type="hidden" name="action" value="stop">
<button class="stop" type="submit">STOP ROLLERCOIN</button></form>
<form method="post" action="/rollercoin/control{token_qs}">
<input type="hidden" name="action" value="request_code">
<button type="submit">KIRIM KODE LOGIN KE EMAIL</button></form>
<form method="post" action="/rollercoin/control{token_qs}">
<input type="hidden" name="action" value="code">
<input type="text" name="code" placeholder="Kode dari email" autocomplete="off"
style="padding:10px;border-radius:10px;border:1px solid #2a3f66;background:#050914;color:#eaf1ff">
<button type="submit">MASUKKAN KODE</button></form>
<p class="note" style="margin-top:8px">Tab Web: <a href="/rollercoin/web">/rollercoin/web</a>
(lewat server — bukan browser HP).</p>
<pre>{log_html}</pre>"""


@app.route("/status", methods=["GET"])
def status_page():
    if not _status_authorized():
        return ("<h1>401 Unauthorized</h1>"
                "<p>Endpoint ini dilindungi STATUS_TOKEN.</p>",
                401, {"Content-Type": "text/html; charset=utf-8"})
    snap = engine.snapshot()
    aviso_snap = aviso_engine.snapshot()
    kronaz_snap = kronaz_engine.snapshot()
    seofast_snap = seofast_engine.snapshot()
    wmrfast_snap = wmrfast_engine.snapshot()
    rollercoin_snap = rollercoin_engine.snapshot()
    # Token query yang dipakai untuk membuka halaman ini (kalau valid)
    # dipertahankan di action form Start/Stop supaya tombol tetap
    # berfungsi saat STATUS_TOKEN di-set.
    token_qs = ""
    provided = request.args.get("token")
    if (provided and Config.status_token
            and hmac.compare_digest(provided, Config.status_token)):
        token_qs = f"?token={provided}"
    phase = snap["status"]
    phase_class = phase if phase in ("running", "waiting", "backoff", "idle", "login") else "idle"
    last = snap["last_claim"]
    if last:
        v = last["verification"]
        vcls = "ok" if v == "VERIFIED" else ("warn" if v in ("UNVERIFIED", "ZERO_REWARD") else "bad")
        last_claim_html = (
            f"<table><tr><th>Waktu</th><td>{_esc(last.get('time', '-'))}</td></tr>"
            f"<tr><th>Task</th><td>{_esc(last.get('task', 'unlimited'))}</td></tr>"
            f"<tr><th>Reward laporan</th><td>{format_sats(last.get('reported_reward'))} SATS</td></tr>"
            f"<tr><th>Verifikasi</th><td class=\"{vcls}\">{_esc(v)}</td></tr>"
            f"<tr><th>Status mentah</th><td>{_esc(last.get('raw_status', '-'))}</td></tr>"
            f"<tr><th>UUID</th><td>{_esc(last.get('uuid', '-'))}</td></tr></table>"
        )
        last_time = _esc(last.get("time", "-"))
    else:
        last_claim_html = "<p class=\"note\">Belum ada klaim.</p>"
        last_time = "-"
    extra = snap.get("extra_tasks") or {}
    # Banner kesehatan (v3.1, diperluas v4.0 + v4.2 + v4.3 + v4.4.0): MENCOLOK di atas supaya
    # error langsung ketahuan dari /status — "ADA MASALAH: Wheel
    # BLOCKED — <detail>; Aviso Login BLOCKED — <detail>" atau "Semua
    # task normal" (hijau). Issues digabung dari KELIMA engine.
    issues = ((snap.get("issues") or []) + (aviso_snap.get("issues") or [])
              + (kronaz_snap.get("issues") or [])
              + (seofast_snap.get("issues") or [])
              + (wmrfast_snap.get("issues") or [])
              + (rollercoin_snap.get("issues") or []))
    if issues:
        labels = {"wheel": "Wheel", "hack": "Hack", "faucet": "Faucet",
                  "checkin": "Check-in", "mining": "Mining",
                  "aviso-login": "Aviso Login", "aviso-surf": "Aviso Surf",
                  "aviso-youtube": "Aviso YouTube",
                  "kronaz-login": "Kronaz Login",
                  "kronaz-crane": "Kronaz Crane",
                  "kronaz-bonus": "Kronaz Bonus",
                  "kronaz-surfing": "Kronaz Surfing",
                  "kronaz-youtube": "Kronaz YouTube",
                  "kronaz-mining": "Kronaz Mining",
                  "kronaz-mining-claim": "Kronaz Mining Claim",
                  "seofast-login": "SeoFast Login",
                  "seofast-surfing": "SeoFast Surfing",
                  "seofast-mails": "SeoFast Surat",
                  "seofast-transitions": "SeoFast Transitions",
                  "seofast-youtube": "SeoFast YouTube",
                  "wmrfast-login": "WMRFast Login",
                  "wmrfast-youtube": "WMRFast YouTube",
                  "wmrfast-website": "WMRFast Transitions",
                  "rollercoin-login": "RollerCoin Login",
                  "rollercoin-game": "RollerCoin Game"}
        items = "; ".join(
            f"{labels.get(i['task'], i['task'])} "
            f"{_esc(i['outcome'].upper())} — {_esc(i['detail'])}"
            for i in issues)
        health_banner = (f'<div class="card alert"><h2>ADA MASALAH</h2>'
                         f"<p>{items}</p></div>")
    else:
        health_banner = ('<div class="card okbanner">'
                         "<h2>SEMUA TASK NORMAL</h2>"
                         "<p>Tidak ada task yang blocked atau failed.</p>"
                         "</div>")
    if snap.get("extra_tasks_enabled"):
        rows = ""
        for tid, label in (("wheel", "Fortune Wheel"),
                           ("hack", "Hack Blockchain"),
                           ("faucet", "Faucet Biasa"),
                           ("checkin", "Daily Check-in"),
                           ("mining", "Bitcoin Mining")):
            info = extra.get(tid)
            if info:
                rows += (f"<tr><th>{label}</th><td>{_esc(info['outcome'].upper())}</td>"
                         f"<td>{_esc(info['detail'])}</td><td>{_esc(info['time'])}</td></tr>")
            else:
                rows += (f"<tr><th>{label}</th><td>—</td>"
                         f"<td>Belum jalan</td><td>—</td></tr>")
        extra_tasks_html = ("<table><tr><th>Task</th><th>Status</th>"
                            "<th>Detail</th><th>Waktu</th></tr>"
                            f"{rows}</table>")
    else:
        extra_tasks_html = ("<p class=\"note\">Task lain dimatikan "
                            "(EXTRA_TASKS=0).</p>")
    html = STATUS_HTML.format(
        health_banner=health_banner,
        phase_class=phase_class,
        status=_esc(phase.upper()),
        balance=format_sats(snap["balance_sats"]),
        solver=_esc(snap["solver"]),
        email=_esc(snap["email"]),
        uptime=f"{snap['uptime_seconds'] // 3600}j {(snap['uptime_seconds'] % 3600) // 60}m",
        last_claim_time=last_time,
        verified_claims=snap["total_verified_claims"],
        verified_sats=format_sats(snap["total_verified_sats"]),
        verified_24h=format_sats(snap["verified_last_24h_sats"]),
        failed=snap["total_failed"],
        consec=snap["consecutive_fails"],
        backoff=snap["backoff_cycle"],
        last_claim_html=last_claim_html,
        extra_tasks_html=extra_tasks_html,
        aviso_card=_aviso_card_html(aviso_snap, token_qs),
        kronaz_card=_kronaz_card_html(kronaz_snap, token_qs),
        seofast_card=_seofast_card_html(seofast_snap, token_qs),
        wmrfast_card=_wmrfast_card_html(wmrfast_snap, token_qs),
        rollercoin_card=_rollercoin_card_html(rollercoin_snap, token_qs),
        log_html=_esc("\n".join(snap["recent_log"]) or "(log kosong)"),
    )
    return html, 200, {"Content-Type": "text/html; charset=utf-8"}


if __name__ == "__main__":
    ensure_engine_started()
    app.run(host="0.0.0.0", port=Config.port, threaded=True)
