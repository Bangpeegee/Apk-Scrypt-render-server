#!/usr/bin/env python3
"""
CryptoRetjeh Satoshion Auto-Claim — versi SERVER (Render gratis).

Porting alur klaim dari script Termux satoshion_36_u933.py + engine APK
v2.0.5 (SatoshionClient / ClaimEngine / RewardVerifier) ke satu proses
Python yang jalan di Render free tier:

  - Web service Flask: GET / (health JSON) dan GET /status (dashboard HTML).
  - Background thread: loop klaim Unlimited faucet Satoshion, verifikasi
    reward lewat DELTA SALDO (bukan status "done" server).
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

import json
import logging
import os
import random
import re
import threading
import time
from collections import deque
from datetime import datetime, timezone

import requests
from flask import Flask, jsonify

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


def strip_tags(html):
    return re.sub(r"<[^>]+>", " ", html or "")


def strip_ws(text):
    return re.sub(r"\s+", " ", text or "").strip()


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
                     raw_status, verification, error):
        return {
            "uuid": uuid,
            "timestamp": time.time(),
            "time": datetime.now(timezone.utc).astimezone().strftime(
                "%Y-%m-%d %H:%M:%S"),
            "solver": self.solver_name,
            "reported_reward": reported,
            "balance_before": balance_before,
            "balance_after": balance_after,
            "verification": verification,
            "raw_status": raw_status,
            "error": error,
        }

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
                      "di Environment Variables Render, lalu restart service.")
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

    def snapshot(self):
        with self.lock:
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


@app.route("/", methods=["GET"])
def health():
    snap = engine.snapshot()
    return jsonify({
        "service": "satoshion-autoclaim-server",
        "version": "1.0.0",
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
pre{{background:#050914;border:1px solid #1c2f52;border-radius:10px;padding:12px;font-size:12px;white-space:pre-wrap;word-break:break-word;color:#b0bec5}}
.note{{font-size:12px;color:#8fa3c8;line-height:1.6}}
a{{color:#40c4ff}}
</style></head><body><div class="wrap">
<h1>CryptoRetjeh <span>Satoshion Auto-Claim</span> — Server</h1>
<p class="sub">Render gratis &middot; refresh otomatis 30 detik &middot; kontrol: Suspend/Resume service di dashboard Render</p>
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
<div class="card"><h2>LOG TERAKHIR</h2><pre>{log_html}</pre></div>
<p class="note">Tidak ada auto-withdraw di server ini. Withdraw tetap manual lewat situs Satoshion / APK. Riwayat klaim disimpan di file history.json (best-effort — hilang kalau service restart). Free tier Render tidur setelah 15 menit tanpa traffic: pasang keep-alive (UptimeRobot / cron-job.org) yang ping endpoint / tiap 5 menit.</p>
</div></body></html>"""


def _esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


@app.route("/status", methods=["GET"])
def status_page():
    snap = engine.snapshot()
    phase = snap["status"]
    phase_class = phase if phase in ("running", "waiting", "backoff", "idle", "login") else "idle"
    last = snap["last_claim"]
    if last:
        v = last["verification"]
        vcls = "ok" if v == "VERIFIED" else ("warn" if v in ("UNVERIFIED", "ZERO_REWARD") else "bad")
        last_claim_html = (
            f"<table><tr><th>Waktu</th><td>{_esc(last.get('time', '-'))}</td></tr>"
            f"<tr><th>Reward laporan</th><td>{format_sats(last.get('reported_reward'))} SATS</td></tr>"
            f"<tr><th>Verifikasi</th><td class=\"{vcls}\">{_esc(v)}</td></tr>"
            f"<tr><th>Status mentah</th><td>{_esc(last.get('raw_status', '-'))}</td></tr>"
            f"<tr><th>UUID</th><td>{_esc(last.get('uuid', '-'))}</td></tr></table>"
        )
        last_time = _esc(last.get("time", "-"))
    else:
        last_claim_html = "<p class=\"note\">Belum ada klaim.</p>"
        last_time = "-"
    html = STATUS_HTML.format(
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
        log_html=_esc("\n".join(snap["recent_log"]) or "(log kosong)"),
    )
    return html, 200, {"Content-Type": "text/html; charset=utf-8"}


if __name__ == "__main__":
    ensure_engine_started()
    app.run(host="0.0.0.0", port=Config.port, threaded=True)
