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

import hmac
import json
import logging
import os
import random
import re
import threading
import time
from collections import deque
from datetime import datetime, timezone
from urllib.parse import urljoin

import requests
from flask import Flask, jsonify, request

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

# Epsilon perbandingan desimal — 2.3096 - 2.2396 dalam float adalah
# 0.06999999999999984, bukan persis 0.07 (pelajaran dari bug APK v2.0.0).
EPSILON = 1e-9

HISTORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "history.json")
MAX_HISTORY = 500
MAX_LOG_LINES = 100

# Jeda backoff setelah 5 gagal beruntun (menit): 5 -> 10 -> 20 -> 30.
BACKOFF_DELAYS_MIN = [5, 10, 20, 30]
MAX_CONSECUTIVE_FAILS = 5

# Jeda loop klaim (sama seperti APK v2.0.3 / script):
SUCCESS_DELAY_MIN_S = 2
SUCCESS_DELAY_MAX_S = 4
WAIT_DELAY_S = 60
FAIL_DELAY_S = 10
LOGIN_FAIL_DELAY_S = 10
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

    @classmethod
    def configured(cls):
        return bool(cls.email and cls.solver_key)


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

    def _solve(self, method, sitekey, domain, emit):
        payload = {
            "apikey": self.api_key,
            "methods": method,
            "domain": domain,
            "sitekey": sitekey,
            "json": 1,
        }
        try:
            r = self.http.post(f"{WARYONO_API}/in.php", json=payload, timeout=30)
        except requests.RequestException as e:
            raise SolveError(f"Submit gagal: {e}")
        status = json_number_field(r.text, "status")
        if status != 1:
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


# --------------------------------------------------------------------------
# Verifikasi reward — porting RewardVerifier.kt (aturan SAMA PERSIS)
# --------------------------------------------------------------------------


def verify_reward(reported, balance_before, balance_after, raw_status):
    """-> "VERIFIED" | "ZERO_REWARD" | "UNVERIFIED" | "FAILED".

    1. rawStatus mengandung "fail" / diawali "unknown" / "timeout" -> FAILED.
    2. reported <= 0 -> ZERO_REWARD (bukan pemasukan).
    3. reported > 0 DAN kedua saldo terbaca DAN delta >= reported - eps
       -> VERIFIED.
    4. Selain itu -> UNVERIFIED (status "done" saja TIDAK PERNAH dihitung
       sebagai pemasukan — perbaikan bug kritis APK v1.4.0).
    """
    status = (raw_status or "").strip().lower()
    if "fail" in status or status.startswith("unknown") or status.startswith("timeout"):
        return "FAILED"
    if reported is None or reported <= 0.0:
        return "ZERO_REWARD"
    if balance_before is None or balance_after is None:
        return "UNVERIFIED"
    if balance_after - balance_before >= reported - EPSILON:
        return "VERIFIED"
    return "UNVERIFIED"


def verify_task_reward(reported, balance_before, balance_after):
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
    """
    if reported is not None and reported <= 0.0:
        return (0.0, "ZERO_REWARD")
    if balance_before is None or balance_after is None:
        return (reported if reported is not None else 0.0, "UNVERIFIED")
    delta = balance_after - balance_before
    if reported is not None:
        if delta >= reported - EPSILON:
            return (reported, "VERIFIED")
        return (reported, "UNVERIFIED")
    if delta > EPSILON:
        return (delta, "VERIFIED")
    return (0.0, "UNVERIFIED")


def backoff_delay_min(cycle):
    """Jeda backoff (menit) untuk siklus ke-`cycle`: 5 -> 10 -> 20 -> 30."""
    return BACKOFF_DELAYS_MIN[min(cycle, len(BACKOFF_DELAYS_MIN) - 1)]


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
        if self.client.login(Config.email):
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
                balance_after = self.client.fetch_balance()
                self._set_balance(balance_after)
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
        balance_after = self.client.fetch_balance()
        self._set_balance(balance_after)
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
        balance_after = self.client.fetch_balance()
        self._set_balance(balance_after)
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
        balance_after = self.client.fetch_balance()
        self._set_balance(balance_after)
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
        balance_after = self.client.fetch_balance()
        self._set_balance(balance_after)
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
        balance_after = self.client.fetch_balance()
        self._set_balance(balance_after)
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

    def _enter_backoff(self, reason):
        delay_min = backoff_delay_min(self.backoff_cycle)
        self.backoff_cycle += 1
        self.consecutive_fails = 0
        self.backoff_until = time.time() + delay_min * 60
        self._set_phase("backoff")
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
        logged_in = False

        while not self.stop_event.is_set():
            if not logged_in:
                if not self.login_once():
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
# Flask app — GET / (health JSON) dan GET /status (dashboard HTML)
# --------------------------------------------------------------------------

app = Flask(__name__)
engine = Engine()
_engine_started = False
_engine_start_lock = threading.Lock()


def ensure_engine_started():
    """Jalankan thread klaim sekali (saat proses web pertama kali siap).
    Dilewati kalau SATOSHION_ENGINE_AUTOSTART=0 (dipakai test lokal)."""
    global _engine_started
    if os.environ.get("SATOSHION_ENGINE_AUTOSTART", "1") != "1":
        return
    with _engine_start_lock:
        if not _engine_started:
            _engine_started = True
            engine.start()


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
    return jsonify({
        "service": "satoshion-autoclaim-server",
        "version": "3.0.0",
        **snap,
    })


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
.pill.running{{background:#0a3d2e;color:#00e676}} .pill.waiting,.pill.backoff{{background:#4a3200;color:#ffb300}}
.pill.idle,.pill.login{{background:#263238;color:#b0bec5}}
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
<div class="card"><h2>LOG TERAKHIR</h2><pre>{log_html}</pre></div>
<p class="note">Tidak ada auto-withdraw di server ini. Withdraw tetap manual lewat situs Satoshion / APK. Riwayat klaim disimpan di file history.json (best-effort — hilang kalau service restart). Free tier tidur kalau idle (Render 15 menit tanpa traffic masuk; Railway 5–10 menit tanpa traffic keluar): pasang keep-alive (UptimeRobot / cron-job.org) yang ping endpoint / tiap 5 menit.</p>
</div></body></html>"""


def _esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


@app.route("/status", methods=["GET"])
def status_page():
    if not _status_authorized():
        return ("<h1>401 Unauthorized</h1>"
                "<p>Endpoint ini dilindungi STATUS_TOKEN.</p>",
                401, {"Content-Type": "text/html; charset=utf-8"})
    snap = engine.snapshot()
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
    # Banner kesehatan (v3.1): MENCOLOK di atas supaya error langsung
    # ketahuan dari /status — "ADA MASALAH: Wheel BLOCKED — <detail>;
    # Faucet FAILED — <detail>" atau "Semua task normal" (hijau).
    issues = snap.get("issues") or []
    if issues:
        labels = {"wheel": "Wheel", "hack": "Hack", "faucet": "Faucet",
                  "checkin": "Check-in", "mining": "Mining"}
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
        log_html=_esc("\n".join(snap["recent_log"]) or "(log kosong)"),
    )
    return html, 200, {"Content-Type": "text/html; charset=utf-8"}


if __name__ == "__main__":
    ensure_engine_started()
    app.run(host="0.0.0.0", port=Config.port, threaded=True)
