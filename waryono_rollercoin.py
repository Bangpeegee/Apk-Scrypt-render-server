"""Solver captcha hamster RollerCoin via Waryono — method `rollercoin`.

Ditulis 10 Des 2026 (riset lanjutan dari RESEARCH.md — provider diganti
dari 2Captcha ke Waryono atas keputusan NealZz "Pake waryono ajh").

Alur Waryono (docs https://docs.waryono.my.id/, dibaca 10 Des 2026,
bagian "RollerCoin" / "RollerCaptcha"):
  1. POST https://api.waryono.my.id/in.php
     body JSON {"apikey": "<KEY>", "methods": "rollercoin",
                "fingerprint": "<UUID fingerprint engine>", "json": 1}
     -> {"status": 1, "request": "<id>"}
  2. Poll GET https://api.waryono.my.id/res.php
        ?apikey=<KEY>&action=get&id=<id>&json=1
     tiap 2 detik sampai status=1 (hasil) atau ERROR_*/timeout.
     -> {"status": 1, "request": "<HASIL>"}   (isi HASIL: lihat bawah)

BEDA DENGAN 2Captcha: method ini minta `fingerprint`, BUKAN gambar
base64. Dugaan kuat: backend Waryono memanggil captcha-status RollerCoin
dengan fingerprint itu, mengambil gambar challengenya sendiri, lalu
menyelesaikannya. Karena itu modul ini TIDAK pernah mengunggah gambar.

APA ISI `request` DI res.php — BELUM DIKETAHUI DARI DOCS (bagian
RollerCoin di docs TIDAK memberi contoh respons solved; hanya contoh
in.php). Dari method Waryono lain, bentuk yang mungkin:
  (a) koordinat  "x:173,y:26, x:125,y:172"   (seperti method clipcoin)
      -> kita yang submit validate-captcha dengan challenge + points.
  (b) penanda solved / token  "OK" / "solved" / "CAPTCHA_SOLUTION_TOKEN"
      -> Waryono sudah validate sendiri di sisinya; kita lanjut
         email-auth (atau captcha-status ulang: kalau fingerprint sudah
         cleared, is_captcha_required=false).
  (c) bentuk lain yang belum terlihat.
`parse_result()` di bawah TOLERAN terhadap ketiganya dan SELALU
mengembalikan string mentah apa adanya — tes live (test_waryono_live.py)
yang akan menjawab bentuk pastinya. JANGAN menebak bentuk hasil di
kode integrasi sebelum tes live.

KENDALA KRITIS (terbukti lewat probe live 10 Des 2026, tanpa key):
  - captcha-status dengan fingerprint YANG SAMA mengembalikan challenge
    BARU di tiap panggilan (29abb00b... lalu 482199bb...).
  - create-captcha dengan challenge yang SUDAH DIGANTI (challenge lama)
    dibalas HTTP 400 (gambar kosong). Jadi challenge itu single-use dan
    hanya challenge TERBARU untuk fingerprint itu yang valid.
  - Konsekuensi: JANGAN panggil captcha-status lagi di antara solve
    Waryono dan validate/email-auth dengan challenge itu — panggilan
    captcha-status baru akan menghanguskan challenge yang sedang di-solve.
    Integrasi HARUS meneruskan challenge lewat parameter, bukan
    mengambil ulang (lihat WARYONO-PLAN.md §3).

KEAMANAN / ATURAN (sama seperti solver lain di server ini):
  - API key HANYA dari environment variable WARYONO_API_KEY (sudah ada
    di Config server.py baris ~820 untuk Aviso — dipakai ulang, BUKAN
    var baru). JANGAN PERNAH hardcode, JANGAN pernah minta/terima key
    lewat chat, JANGAN tulis key ke file/log (log hanya potongan
    "key: ****...4 digit terakhir" — tidak, bahkan itu pun tidak; log
    TIDAK menyebut key sama sekali).
  - Kill-switch: ROLLERCAPTCHA_ENABLED=1 baru solver aktif (default 0
    = perilaku lama, MENUNGGU CAPTCHA manual).
  - Pakai `requests` (urllib murni GAGAL 2x IncompleteRead di body
    ~67KB pada endpoint captcha RollerCoin — lihat RESEARCH.md §3).
  - requests==2.32.3 sudah ada di requirements.txt server.

Modul ini STANDALONE (tidak mengimpor server.py) supaya bisa diuji
sendiri; integrasi ke _ensure_login() dijelaskan di WARYONO-PLAN.md.
"""

import json
import os
import random
import re
import time

import requests

WARYONO_API = "https://api.waryono.my.id"
ROLLERCOIN_CAPTCHA_API = "https://captcha.rollercoin.com/api"

METHOD = "rollercoin"
COST_TOKEN_PER_SOLVE = 0.5  # docs real-time 10 Des 2026 (harga 0,5 token)

POLL_INTERVAL_S = 2.0
SOLVE_TIMEOUT_S = 180.0     # Waryono: request auto-expire 300 dtk
MAX_CHALLENGES = 2           # maks challenge baru per satu sesi login
MAX_VALIDATE_FAILS = 4       # maks validate gagal per challenge (aturan
                             # widget RollerCoin: setelah itu challenge
                             # hangus, wajib challenge baru)
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

_RE_COORD = re.compile(r"x\s*[:=]\s*(\d+(?:\.\d+)?)\s*,\s*y\s*[:=]\s*(\d+(?:\.\d+)?)")
_RE_CHALLENGE = re.compile(r"\b[0-9a-f]{32}\b")
_SOLVED_WORDS = ("ok", "solved", "success", "true", "done", "valid")


def _log(on_log, msg):
    if on_log:
        on_log(msg)


# ----------------------------------------------------------------------
# Waryono: saldo, submit, polling
# ----------------------------------------------------------------------

def get_balance(api_key, session=None, on_log=None):
    """Saldo token Waryono (float) atau None kalau tidak bisa dibaca.

    Coba balance.php?json=1 dulu, lalu tanpa json, lalu
    res.php?action=getuser — pola yang sama dengan WaryonoSolver.kt
    (saldo di HP user pernah gagal dibaca padahal key valid, jadi
    parsing dibuat toleran: angka polos / string desimal / field JSON).
    """
    s = session or requests.Session()
    urls = [
        f"{WARYONO_API}/balance.php?apikey={api_key}&json=1",
        f"{WARYONO_API}/balance.php?apikey={api_key}",
        f"{WARYONO_API}/res.php?apikey={api_key}&action=getuser&json=1",
    ]
    for url in urls:
        try:
            r = s.get(url, timeout=30)
        except requests.RequestException as e:
            _log(on_log, f"Cek saldo gagal ({url.split('?')[0]}): {e}")
            continue
        body = (r.text or "").strip()
        if r.status_code != 200:
            _log(on_log, f"Cek saldo HTTP {r.status_code}: {body[:120]}")
            continue
        try:
            data = json.loads(body)
            if isinstance(data, dict):
                if data.get("status") not in (None, 1):
                    _log(on_log, f"Cek saldo ditolak: {body[:120]}")
                    continue
                bal = data.get("balance")
                if bal is not None:
                    return float(bal)
        except (ValueError, TypeError):
            pass
        try:
            return float(body)
        except ValueError:
            _log(on_log, f"Cek saldo: respons tidak dikenal: {body[:120]}")
    return None


def submit_rollercoin(fingerprint, api_key, session=None, on_log=None):
    """Kirim 1 tugas rollercoin ke Waryono.

    -> (request_id, None) kalau diterima, (None, "alasan") kalau ditolak.
    """
    s = session or requests.Session()
    try:
        r = s.post(
            f"{WARYONO_API}/in.php",
            json={"apikey": api_key, "methods": METHOD,
                  "fingerprint": fingerprint, "json": 1},
            timeout=30,
        )
    except requests.RequestException as e:
        return None, f"Submit gagal (jaringan): {e}"
    body = (r.text or "").strip()
    if r.status_code != 200:
        return None, f"Submit ditolak HTTP {r.status_code}: {body[:200]}"
    try:
        data = json.loads(body)
    except ValueError:
        return None, f"Submit: respons bukan JSON: {body[:200]}"
    if data.get("status") != 1:
        return None, f"Submit ditolak: {body[:200]}"
    req_id = data.get("request")
    if not req_id:
        return None, "Submit OK tapi tidak ada request id"
    _log(on_log, f"Solve rollercoin terkirim (id {req_id}), menunggu...")
    return str(req_id), None


def poll_result(request_id, api_key, session=None,
                timeout_s=SOLVE_TIMEOUT_S, interval_s=POLL_INTERVAL_S,
                on_log=None):
    """Poll res.php sampai solved / gagal / timeout.

    -> (raw_request_string, None) kalau status=1,
       (None, "alasan") kalau ERROR_* / timeout.
    HTTP 429 saat polling = sementara, lanjut polling (pola
    WaryonoSolver.kt v2.0.3). Mengembalikan string MENTAH apa adanya —
    pemanggil yang menafsirkan (lihat parse_result).
    """
    s = session or requests.Session()
    deadline = time.time() + timeout_s
    waited = 0.0
    while time.time() < deadline:
        time.sleep(interval_s)
        waited += interval_s
        try:
            r = s.get(
                f"{WARYONO_API}/res.php?apikey={api_key}"
                f"&action=get&id={request_id}&json=1",
                timeout=30,
            )
        except requests.RequestException:
            continue  # jaringan putus sesaat -> polling lagi
        if r.status_code == 429:
            continue  # throttle Waryono (100 req/30 dtk) -> lanjut
        if r.status_code != 200:
            return None, f"Poll res.php gagal HTTP {r.status_code}"
        try:
            data = json.loads(r.text or "")
        except ValueError:
            return None, f"Poll: respons bukan JSON: {(r.text or '')[:200]}"
        status = data.get("status")
        req = data.get("request")
        if status == 1 and req:
            _log(on_log, f"Solve selesai ({int(waited)} dtk).")
            return str(req), None
        req_s = str(req or "")
        if "ERROR" in req_s:
            return None, f"Waryono: {req_s}"
        # status 0 + CAPCHA_NOT_READY -> terus polling.
    return None, f"Timeout menunggu solve rollercoin ({int(timeout_s)} dtk)"


# ----------------------------------------------------------------------
# Tafsir hasil res.php (TOLERAN — bentuk pastinya ditentukan tes live)
# ----------------------------------------------------------------------

def parse_result(raw):
    """Tafsir string mentah dari res.php.

    -> {"kind": "coordinates"|"solved"|"token"|"unknown",
        "points": [(x, y), ...] (int piksel, kosong kalau bukan koordinat),
        "challenge": "<32 hex>" atau None (kalau hasil membawa challenge),
        "confidence": <float ncc> atau None,
        "raw": <string mentah>}
    """
    raw_s = (raw or "").strip()
    out = {"kind": "unknown", "points": [], "challenge": None,
           "confidence": None, "raw": raw_s}
    if not raw_s:
        return out
    m_ch = _RE_CHALLENGE.search(raw_s)
    if m_ch:
        out["challenge"] = m_ch.group(0)
    m_ncc = re.search(r"ncc\s*[:=]\s*(\d+(?:\.\d+)?)", raw_s)
    if m_ncc:
        try:
            out["confidence"] = float(m_ncc.group(1))
        except ValueError:
            pass
    coords = _RE_COORD.findall(raw_s)
    if coords:
        out["kind"] = "coordinates"
        out["points"] = [(int(round(float(x))), int(round(float(y))))
                         for x, y in coords]
        return out
    # Bentuk 2Captcha-style: "coordinate:x=170,y=35;x=60,y=140"
    m2 = re.findall(r"(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)", raw_s)
    if raw_s.lower().startswith("coordinate") and m2:
        out["kind"] = "coordinates"
        out["points"] = [(int(round(float(x))), int(round(float(y))))
                         for x, y in m2]
        return out
    low = raw_s.lower()
    if "error" in low:
        # String error (ERROR_CAPTCHA_UNSOLVABLE dll.) — bukan hasil.
        # (poll_result() sudah menyaring ini; ini pertahanan lapis-2
        # supaya parse_result tidak salah mengira error sebagai token.)
        return out
    if low in _SOLVED_WORDS or low.startswith(("ok|", "ok ", "solved")):
        out["kind"] = "solved"
        return out
    if len(raw_s) >= 8 and re.fullmatch(r"[A-Za-z0-9_\-]{8,}", raw_s):
        out["kind"] = "token"  # token/penanda lain — perlakukan sebagai (b)
        return out
    return out


# ----------------------------------------------------------------------
# RollerCoin: create-captcha + validate-captcha (HIPOTESIS dari JS widget)
# ----------------------------------------------------------------------

def validate_points(challenge, points, captcha_session=None, on_log=None):
    """Satu percobaan validate jawaban klik ke captcha RollerCoin.

    Alur widget: create-captcha dulu (cookie HttpOnly `http-cookie`
    di-set di sesi yang SAMA), lalu validate-captcha dengan points
    string "x1,y1,x2,y2". -> (True/False, "keterangan") atau
    (None, "keterangan") kalau challenge sudah hangus / HTTP error
    (create 400 = challenge diganti challenge baru — lihat header
    modul; JANGAN hitung ini sebagai 1 dari 4x gagal, tapi sebagai
    "challenge mati, minta challenge baru").
    """
    s = captcha_session or requests.Session()
    s.headers.update({"User-Agent": UA,
                      "Accept": "application/json, text/plain, */*"})
    points_s = ",".join(str(v) for pt in points for v in pt)
    try:
        r = s.post(f"{ROLLERCOIN_CAPTCHA_API}/create-captcha",
                   json={"challenge": challenge}, timeout=30)
    except requests.RequestException as e:
        return None, f"create-captcha gagal (jaringan): {e}"
    if r.status_code == 400:
        return None, ("create-captcha HTTP 400 — challenge sudah hangus "
                      "(diganti challenge baru). Minta challenge baru.")
    if r.status_code != 200:
        return None, f"create-captcha HTTP {r.status_code}"
    try:
        r2 = s.post(f"{ROLLERCOIN_CAPTCHA_API}/validate-captcha",
                    json={"challenge": challenge, "points": points_s},
                    timeout=30)
    except requests.RequestException as e:
        return None, f"validate-captcha gagal (jaringan): {e}"
    if r2.status_code != 200:
        return None, f"validate-captcha HTTP {r2.status_code}"
    try:
        data = r2.json()
    except ValueError:
        return None, "validate-captcha: respons bukan JSON"
    valid = ((data.get("data") or {}).get("is_valid")
             if isinstance(data, dict) else None)
    if valid is True:
        return True, "is_valid=true"
    if valid is False:
        return False, "is_valid=false"
    return None, f"validate-captcha: respons tak dikenal: {str(data)[:200]}"


# ----------------------------------------------------------------------
# Orkestrasi satu solve lengkap (dipakai engine)
# ----------------------------------------------------------------------

def solve_rollercoin_captcha(fingerprint, api_key=None, on_log=None,
                             timeout_s=SOLVE_TIMEOUT_S,
                             max_challenges=MAX_CHALLENGES,
                             max_validate_fails=MAX_VALIDATE_FAILS,
                             validate=True):
    """Selesaikan 1 captcha hamster lewat Waryono.

    -> {"ok": True, "challenge": "<32 hex yang ter-solve>",
        "points": [...], "kind": "coordinates"|"solved",
        "raw": "<hasil mentah res.php>"}
       atau {"ok": False, "error": "<alasan>", "raw": ..., "kind": ...}

    Alur: cek kill-switch + saldo -> submit -> poll -> tafsir hasil ->
      (a) koordinat: validate (maks 4x gagal per challenge; jeda acak
          2-5 dtk sebelum submit, meniru manusia) -> ok / ulang
          challenge baru (maks 2) / gagal;
      (b) solved/token: ok langsung — Waryono sudah menyelesaikan di
          sisinya; pemanggil lanjut email-auth (request_code() akan
          cek captcha-status lagi; kalau fingerprint cleared,
          is_captcha_required=false dan email-auth jalan dengan
          challenge=None — lihat WARYONO-PLAN.md §3).
    api_key None -> dibaca dari env WARYONO_API_KEY. Key TIDAK PERNAH
    ditulis ke log (on_log hanya menerima pesan tanpa key).
    """
    if os.environ.get("ROLLERCAPTCHA_ENABLED", "0").strip() not in (
            "1", "true", "yes", "on"):
        return {"ok": False, "error": "ROLLERCAPTCHA_ENABLED bukan 1 "
                "(kill-switch mati — perilaku manual)."}
    key = (api_key or os.environ.get("WARYONO_API_KEY", "")).strip()
    if not key:
        return {"ok": False, "error": "WARYONO_API_KEY kosong — isi di "
                "Railway Variables (jangan lewat chat)."}
    s = requests.Session()
    balance = get_balance(key, session=s, on_log=on_log)
    if balance is not None and balance < COST_TOKEN_PER_SOLVE:
        return {"ok": False,
                "error": f"Saldo Waryono {balance} token < "
                f"{COST_TOKEN_PER_SOLVE} (biaya 1 solve) — top-up dulu."}
    if balance is not None:
        _log(on_log, f"Saldo Waryono: {balance} token "
             f"(1 solve = {COST_TOKEN_PER_SOLVE}).")

    for attempt in range(1, max_challenges + 1):
        req_id, err = submit_rollercoin(fingerprint, key, session=s,
                                        on_log=on_log)
        if err:
            return {"ok": False, "error": err}
        raw, err = poll_result(req_id, key, session=s,
                               timeout_s=timeout_s, on_log=on_log)
        if err:
            return {"ok": False, "error": err}
        parsed = parse_result(raw)
        _log(on_log, f"Hasil Waryono (mentah): {raw[:200]}")
        kind = parsed["kind"]
        if kind in ("solved", "token"):
            # Waryono menyelesaikan di sisinya (atau mengembalikan
            # token/penanda). Challenge yang ter-solve TIDAK kita
            # ketahui — pemanggil lanjut lewat request_code() biasa.
            return {"ok": True, "challenge": parsed["challenge"],
                    "points": [], "kind": kind, "raw": raw}
        if kind != "coordinates" or not parsed["points"]:
            return {"ok": False, "error": "Hasil Waryono tidak dikenal "
                    f"(kind={kind}) — lihat 'raw' di log.", "raw": raw,
                    "kind": kind}
        if not validate:
            return {"ok": True, "challenge": parsed["challenge"],
                    "points": parsed["points"], "kind": kind, "raw": raw}
        # (a) koordinat -> butuh challenge untuk validate.
        challenge = parsed["challenge"]
        if not challenge:
            return {"ok": False,
                    "error": "Waryono mengembalikan koordinat TANPA "
                    "challenge — tidak bisa validate (challenge dari "
                    "captcha-status engine sudah hangus begitu Waryono "
                    "memanggil captcha-status). Butuh challenge di "
                    "hasil res.php (lihat WARYONO-PLAN.md §5).",
                    "raw": raw, "kind": kind,
                    "points": parsed["points"]}
        cap_sess = requests.Session()
        fails = 0
        dead = False
        while fails < max_validate_fails:
            time.sleep(random.uniform(2.0, 5.0))  # jeda acak ala manusia
            ok, detail = validate_points(challenge, parsed["points"],
                                         captcha_session=cap_sess,
                                         on_log=on_log)
            _log(on_log, f"Validate percobaan {fails + 1}: {detail}")
            if ok is True:
                return {"ok": True, "challenge": challenge,
                        "points": parsed["points"], "kind": kind,
                        "raw": raw}
            if ok is None:
                # Challenge hangus / error transport — bukan 1 dari 4x
                # gagal; berhenti untuk challenge ini.
                dead = True
                break
            fails += 1
        if dead:
            _log(on_log, "Challenge mati — "
                 + ("minta challenge baru." if attempt < max_challenges
                    else "sudah challenge terakhir, berhenti."))
            if attempt >= max_challenges:
                return {"ok": False, "error": detail, "raw": raw,
                        "kind": kind, "challenge_dead": True}
            continue  # challenge baru (iterasi for berikutnya)
        _log(on_log, f"Validate gagal {fails}x untuk challenge ini — "
             "minta challenge baru." if attempt < max_challenges else
             "Validate gagal 4x — berhenti.")
    return {"ok": False,
            "error": f"Gagal menyelesaikan captcha setelah "
            f"{max_challenges} challenge — kembali ke MENUNGGU CAPTCHA "
            "manual (fallback aman, saldo tidak dibakar lagi)."}
