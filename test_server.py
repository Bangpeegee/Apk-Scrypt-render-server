#!/usr/bin/env python3
"""Test lokal server Satoshion Auto-Claim (Render).

Jalankan:  python3 -m unittest test_server -v
  (atau:  python3 test_server.py)

TIDAK ADA klaim sungguhan di sini: semua HTTP dimock. Tidak ada
kredensial asli — solver dimock penuh, Satoshion dimock penuh.
"""

import base64
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

# Engine tidak auto-start saat test.
os.environ["SATOSHION_ENGINE_AUTOSTART"] = "0"

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import server  # noqa: E402

# v4.5.15: isolasi file sesi/statistik RollerCoin selama test.
# Engine baru (__init__) memuat rollercoin_stats.json dari path sesi;
# tanpa ini, test yang memainkan game menulis counter ke file di
# samping server.py dan engine di test berikutnya memuat counter itu
# (polusi antar-test: total_verified_games 9, bukan 1). Test sesi
# yang mengatur env sendiri tetap menimpa di setUp dan
# mengembalikannya di tearDown.
_ROLLERCOIN_TEST_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault(
    "ROLLERCOIN_SESSION_PATH",
    os.path.join(_ROLLERCOIN_TEST_TMP.name, "rollercoin_session.json"))
from server import (  # noqa: E402
    Engine,
    RollerCoinClient,
    RollerCoinEngine,
    SatoshionClient,
    SeoFastClient,
    SkipchaSolver,
    SolveError,
    SolverRateLimited,
    WaryonoSolver,
    WmrfastClient,
    _parse_retry_after,
    backoff_delay_min,
    extract_adslab_sitekey,
    extract_button_url,
    extract_form_inputs,
    extract_forms,
    extract_link_href,
    find_form,
    format_sats,
    json_number_field,
    json_string_field,
    mask_email,
    parse_decimal_lenient,
    parse_rub,
    rollercoin_parse_balance,
    rollercoin_parse_power,
    reread_balance_after,
    resolve_url,
    strip_tags,
    verify_reward,
    verify_task_reward,
)


# ---------------------------------------------------------------------------
# Fake HTTP layer
# ---------------------------------------------------------------------------


class FakeResponse:
    def __init__(self, text="", status_code=200, headers=None, url="",
                 content=None):
        self.text = text
        self.status_code = status_code
        self.headers = headers or {}
        self.url = url
        # Bodi biner (mis. gambar captcha newcaptcha2.php) — default
        # dari teks supaya handler lama tidak berubah.
        self.content = (content if content is not None
                        else text.encode("utf-8"))

    def json(self):
        return json.loads(self.text)


class FakeSession:
    """Session tiruan: balasan ditentukan oleh handler per URL.

    handler(method, url, **kwargs) -> FakeResponse
    """

    def __init__(self, handler):
        self.handler = handler
        self.headers = {}
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(("GET", url))
        return self.handler("GET", url, **kwargs)

    def post(self, url, **kwargs):
        self.calls.append(("POST", url))
        return self.handler("POST", url, **kwargs)


# ---------------------------------------------------------------------------
# Parser & verifier
# ---------------------------------------------------------------------------


class TestDecimalParsing(unittest.TestCase):
    def test_parse_decimal_lenient(self):
        self.assertEqual(parse_decimal_lenient(2), 2.0)
        self.assertEqual(parse_decimal_lenient(0.07), 0.07)
        self.assertEqual(parse_decimal_lenient("2.2396"), 2.2396)
        self.assertEqual(parse_decimal_lenient("9554.1"), 9554.1)
        self.assertEqual(parse_decimal_lenient(" 0.07 "), 0.07)
        self.assertIsNone(parse_decimal_lenient("abc"))
        self.assertIsNone(parse_decimal_lenient(None))
        self.assertIsNone(parse_decimal_lenient(True))

    def test_parse_power_value(self):
        # Angka polos = Gh/s (sama seperti tabel reward Lv1).
        self.assertEqual(server.parse_power_value(1200), 1200.0)
        self.assertEqual(server.parse_power_value(0), 0.0)
        self.assertEqual(server.parse_power_value("1200"), 1200.0)
        # String berformat (bukti live v4.5.7: total tidak terbaca
        # padahal respons success) — koma, spasi, satuan, suffix.
        self.assertEqual(server.parse_power_value("1,200"), 1200.0)
        self.assertEqual(server.parse_power_value("1,200 Gh/s"), 1200.0)
        self.assertEqual(server.parse_power_value("1.2K"), 1200.0)
        self.assertEqual(server.parse_power_value("2.5 TH/s"), 2500.0)
        self.assertAlmostEqual(
            server.parse_power_value("1,200,000 H/s"), 0.0012)
        self.assertEqual(server.parse_power_value({"power": "3,000"}),
                         3000.0)
        self.assertIsNone(server.parse_power_value(None))
        self.assertIsNone(server.parse_power_value("abc"))
        self.assertIsNone(server.parse_power_value({"weird": 1}))

    def test_json_number_field(self):
        self.assertEqual(json_number_field('{"balance": 2.2396}', "balance"), 2.2396)
        self.assertEqual(json_number_field('{"balance": "9554.1"}', "balance"), 9554.1)
        self.assertEqual(json_number_field('{"balance": 5}', "balance"), 5.0)
        self.assertEqual(json_number_field('{"status": 1}', "status"), 1.0)
        self.assertIsNone(json_number_field('{"other": 1}', "balance"))
        self.assertIsNone(json_number_field("bukan json", "balance"))

    def test_json_string_field(self):
        self.assertEqual(
            json_string_field('{"request": "abc123"}', "request"), "abc123")
        self.assertIsNone(json_string_field('{"status": 1}', "request"))

    def test_format_sats_keeps_decimals(self):
        # Bug APK v2.0.0: 0.07 -> 0 karena .toLong(). Di sini harus 0.0700.
        self.assertEqual(format_sats(0.07), "0.0700")
        self.assertEqual(format_sats(2.2396), "2.2396")
        self.assertEqual(format_sats(None), "-")

    def test_mask_email(self):
        self.assertEqual(mask_email("piwpiuu@gmail.com"), "pi*****@gmail.com")
        self.assertEqual(mask_email("ab@x.co"), "ab*****@x.co")


class TestRewardVerifier(unittest.TestCase):
    def test_verified_by_balance_delta(self):
        self.assertEqual(
            verify_reward(0.07, 2.2396, 2.3096, "done reward=0.07"), "VERIFIED")

    def test_verified_epsilon_float_error(self):
        # 2.3096 - 2.2396 dalam float = 0.06999999999999984, bukan 0.07.
        self.assertEqual(
            verify_reward(0.07, 2.2396, 2.3096, "done"), "VERIFIED")

    def test_unverified_when_balance_did_not_rise(self):
        self.assertEqual(
            verify_reward(0.07, 2.2396, 2.2396, "done reward=0.07"), "UNVERIFIED")

    def test_unverified_when_balance_unreadable(self):
        self.assertEqual(
            verify_reward(0.07, 2.2396, None, "done reward=0.07"), "UNVERIFIED")
        self.assertEqual(
            verify_reward(0.07, None, 2.3096, "done reward=0.07"), "UNVERIFIED")

    def test_zero_reward_is_not_income(self):
        self.assertEqual(
            verify_reward(0.0, 2.2396, 2.2396, "done reward=0"), "ZERO_REWARD")

    def test_failed_status_wins(self):
        self.assertEqual(verify_reward(0.07, 2.2396, 2.3096, "failed"), "FAILED")
        self.assertEqual(verify_reward(0.07, 2.2396, 2.3096, "solve_failed"), "FAILED")
        self.assertEqual(verify_reward(0.07, 2.2396, 2.3096, "timeout (terakhir: pending)"),
                         "FAILED")
        self.assertEqual(verify_reward(0.07, 2.2396, 2.3096, "unknown"), "FAILED")

    def test_kopeck_quantized_subkopeck_reward(self):
        # v4.3.5 — sama seperti Crane Kronaz: reward mikro-RUB
        # dikredit sebagai kopeck utuh.
        self.assertEqual(
            verify_reward(0.020028, 0.31, 0.33, "done", decimals=2),
            "VERIFIED")
        self.assertEqual(
            verify_reward(0.020028, 0.31, 0.32, "done", decimals=2),
            "UNVERIFIED")
        self.assertEqual(
            verify_reward(0.020028, 0.31, 0.31, "done", decimals=2),
            "UNVERIFIED")


class TestBackoff(unittest.TestCase):
    def test_backoff_sequence(self):
        # v4.3.8: naik dari [5, 10, 20, 30, 30, 30] — backoff 5 menit
        # terbukti tidak memulihkan rate limit solver.
        self.assertEqual([backoff_delay_min(i) for i in range(6)],
                         [10, 20, 30, 60, 60, 60])


class TestAdslabSitekey(unittest.TestCase):
    def test_explicit_sitekey(self):
        html = '<div data-sitekey="abc-123"></div>'
        self.assertEqual(extract_adslab_sitekey(html, "uuid-1"), "abc-123")

    def test_fallback_other_uuid(self):
        uuid = "11111111-2222-3333-4444-555555555555"
        other = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        html = f"token={uuid} sitekey {other}"
        self.assertEqual(extract_adslab_sitekey(html, uuid), other)

    def test_none_when_only_token_uuid(self):
        uuid = "11111111-2222-3333-4444-555555555555"
        self.assertIsNone(extract_adslab_sitekey(f"token={uuid}", uuid))


# ---------------------------------------------------------------------------
# Solver (mock HTTP)
# ---------------------------------------------------------------------------


def _skipcha_ok_handler(method, url, **kwargs):
    """Skipcha: submit OK, poll langsung ready."""
    if "in.php" in url:
        return FakeResponse('{"status": 1, "request": "req-1"}')
    if "res.php" in url:
        return FakeResponse('{"status": 1, "request": "TOKEN-ABC"}')
    if "balance.php" in url:
        return FakeResponse('{"status": 1, "balance": "9554.1"}')
    return FakeResponse("{}", 404)


class TestSkipchaSolver(unittest.TestCase):
    def test_solve_turnstile_returns_token(self):
        s = SkipchaSolver("key-dummy", FakeSession(_skipcha_ok_handler),
                          poll_interval=0.01, timeout=5)
        self.assertEqual(s.solve_turnstile(lambda m: None), "TOKEN-ABC")

    def test_submit_rejected_raises(self):
        def handler(method, url, **kwargs):
            return FakeResponse('{"status": 0, "request": "ERROR_WRONG_USER_KEY"}')
        s = SkipchaSolver("key-salah", FakeSession(handler),
                          poll_interval=0.01, timeout=5)
        with self.assertRaises(SolveError):
            s.solve_turnstile(lambda m: None)

    def test_error_in_poll_raises(self):
        def handler(method, url, **kwargs):
            if "in.php" in url:
                return FakeResponse('{"status": 1, "request": "req-9"}')
            return FakeResponse('{"status": 0, "request": "ERROR_ZERO_BALANCE"}')
        s = SkipchaSolver("key-dummy", FakeSession(handler),
                          poll_interval=0.01, timeout=5)
        with self.assertRaises(SolveError):
            s.solve_turnstile(lambda m: None)

    def test_balance_decimal_string(self):
        s = SkipchaSolver("key-dummy", FakeSession(_skipcha_ok_handler),
                          poll_interval=0.01, timeout=5)
        self.assertEqual(s.balance(lambda m: None), 9554)

    def test_adslab_hosted_returns_url(self):
        def handler(method, url, **kwargs):
            if "in.php" in url:
                return FakeResponse('{"status": 1, "request": "req-2"}')
            return FakeResponse(
                '{"status": 1, "request": "https://satoshion.top/claim?sub=S1"}')
        s = SkipchaSolver("key-dummy", FakeSession(handler),
                          poll_interval=0.01, timeout=5)
        out = s.solve_adslab("uuid-x", "https://adslab.me/captcha?token=uuid-x",
                             lambda m: None)
        self.assertEqual(out, "https://satoshion.top/claim?sub=S1")


# ---------------------------------------------------------------------------
# Skipcha OCR captcha gambar (PROBE v4.4.1, WMRFast)
#
# solve_ocr: POST in.php method="base64" (body=base64 gambar,
# numeric=1, min_len=5, max_len=5) -> poll res.php -> hasil HARUS
# 5 digit. Fallback SEKALI: method "ocr" kalau error jelas soal
# method, atau tanpa param numeric kalau error jelas soal parameter.
# ---------------------------------------------------------------------------


def _skipcha_ocr_ok_handler(result="48291", balance="10"):
    """Skipcha OCR: balance OK, submit OK, poll langsung ready."""
    def handler(method, url, **kwargs):
        if "balance.php" in url:
            return FakeResponse(
                '{"status": 1, "balance": "%s"}' % balance)
        if "in.php" in url:
            return FakeResponse('{"status": 1, "request": "req-ocr"}')
        if "res.php" in url:
            return FakeResponse(
                '{"status": 1, "request": "%s"}' % result)
        return FakeResponse("{}", 404)
    return handler


class TestSkipchaOcr(unittest.TestCase):
    def _solver(self, handler):
        s = SkipchaSolver("key-dummy", FakeSession(handler),
                          poll_interval=0.01, timeout=5)
        # Poll OCR cepat di test (produksi: 2 dtk).
        s.OCR_POLL_INTERVAL_S = 0.01
        return s

    def test_ocr_returns_five_digits_with_numeric_payload(self):
        seen = {}

        def handler(method, url, **kwargs):
            if "in.php" in url:
                seen["data"] = kwargs.get("data") or {}
            return _skipcha_ocr_ok_handler()(method, url, **kwargs)

        s = self._solver(handler)
        out = s.solve_ocr(b"fake-png-bytes", lambda m: None)
        self.assertEqual(out, "48291")
        self.assertEqual(seen["data"].get("method"), "base64")
        self.assertEqual(seen["data"].get("numeric"), "1")
        self.assertEqual(seen["data"].get("min_len"), "5")
        self.assertEqual(seen["data"].get("max_len"), "5")
        self.assertEqual(seen["data"].get("json"), "1")
        self.assertEqual(seen["data"].get("key"), "key-dummy")
        self.assertTrue(seen["data"].get("body"))

    def test_ocr_non_five_digit_result_raises(self):
        s = self._solver(_skipcha_ocr_ok_handler(result="abc"))
        with self.assertRaises(SolveError):
            s.solve_ocr(b"fake-png-bytes", lambda m: None)

    def test_ocr_submit_429_raises_rate_limited_once(self):
        calls = {"in_php": 0}

        def handler(method, url, **kwargs):
            if "balance.php" in url:
                return FakeResponse('{"status": 1, "balance": "10"}')
            if "in.php" in url:
                calls["in_php"] += 1
                return FakeResponse(
                    '{"status": 0, "request": "ERROR_RATE_LIMIT"}',
                    429)
            return FakeResponse("{}", 404)

        s = self._solver(handler)
        with self.assertRaises(SolverRateLimited):
            s.solve_ocr(b"fake-png-bytes", lambda m: None)
        # 429 TIDAK membakar kandidat fallback (v4.3.8 R1).
        self.assertEqual(calls["in_php"], 1)

    def test_ocr_method_error_falls_back_to_ocr_once(self):
        posts = []

        def handler(method, url, **kwargs):
            if "balance.php" in url:
                return FakeResponse('{"status": 1, "balance": "10"}')
            if "in.php" in url:
                posts.append((kwargs.get("data") or {}).get("method"))
                if len(posts) == 1:
                    return FakeResponse(
                        '{"status": 0, '
                        '"request": "ERROR_WRONG_METHOD"}')
                return FakeResponse(
                    '{"status": 1, "request": "req-ocr"}')
            if "res.php" in url:
                return FakeResponse(
                    '{"status": 1, "request": "48291"}')
            return FakeResponse("{}", 404)

        s = self._solver(handler)
        self.assertEqual(s.solve_ocr(b"fake-png-bytes",
                                     lambda m: None), "48291")
        self.assertEqual(posts, ["base64", "ocr"])

    def test_ocr_param_error_retries_without_numeric(self):
        posts = []

        def handler(method, url, **kwargs):
            if "balance.php" in url:
                return FakeResponse('{"status": 1, "balance": "10"}')
            if "in.php" in url:
                posts.append(dict(kwargs.get("data") or {}))
                if len(posts) == 1:
                    return FakeResponse(
                        '{"status": 0, "request": '
                        '"ERROR_BAD_PARAMETER numeric"}')
                return FakeResponse(
                    '{"status": 1, "request": "req-ocr"}')
            if "res.php" in url:
                return FakeResponse(
                    '{"status": 1, "request": "48291"}')
            return FakeResponse("{}", 404)

        s = self._solver(handler)
        self.assertEqual(s.solve_ocr(b"fake-png-bytes",
                                     lambda m: None), "48291")
        self.assertEqual(len(posts), 2)
        self.assertEqual(posts[0].get("method"), "base64")
        self.assertEqual(posts[0].get("numeric"), "1")
        self.assertEqual(posts[1].get("method"), "base64")
        self.assertNotIn("numeric", posts[1])
        self.assertNotIn("min_len", posts[1])

    def test_ocr_zero_balance_never_submits(self):
        calls = {"in_php": 0}

        def handler(method, url, **kwargs):
            if "balance.php" in url:
                return FakeResponse('{"status": 1, "balance": "0"}')
            if "in.php" in url:
                calls["in_php"] += 1
            return FakeResponse("{}", 404)

        s = self._solver(handler)
        with self.assertRaises(SolveError):
            s.solve_ocr(b"fake-png-bytes", lambda m: None)
        self.assertEqual(calls["in_php"], 0)

    def test_ocr_balance_check_failure_still_proceeds(self):
        def handler(method, url, **kwargs):
            if "balance.php" in url:
                return FakeResponse("gagal", 500)
            return _skipcha_ocr_ok_handler()(method, url, **kwargs)

        s = self._solver(handler)
        # R5 v4.3.8: cek saldo gagal -> lanjut (seperti Turnstile).
        self.assertEqual(s.solve_ocr(b"fake-png-bytes",
                                     lambda m: None), "48291")

    def test_ocr_poll_unsolvable_raises(self):
        def handler(method, url, **kwargs):
            if "balance.php" in url:
                return FakeResponse('{"status": 1, "balance": "10"}')
            if "in.php" in url:
                return FakeResponse(
                    '{"status": 1, "request": "req-ocr"}')
            if "res.php" in url:
                return FakeResponse(
                    '{"status": 0, '
                    '"request": "ERROR_CAPTCHA_UNSOLVABLE"}')
            return FakeResponse("{}", 404)

        s = self._solver(handler)
        with self.assertRaises(SolveError):
            s.solve_ocr(b"fake-png-bytes", lambda m: None)


class TestWaryonoSolver(unittest.TestCase):
    def test_submit_uses_json_with_apikey_methods_domain(self):
        seen = {}

        def handler(method, url, **kwargs):
            if "in.php" in url:
                seen["json"] = kwargs.get("json")
                return FakeResponse('{"status": 1, "request": "req-w"}')
            return FakeResponse('{"status": 1, "request": "jwt-token"}')
        s = WaryonoSolver("key-dummy", FakeSession(handler),
                          poll_interval=0.01, timeout=5)
        self.assertEqual(s.solve_turnstile(lambda m: None), "jwt-token")
        self.assertEqual(seen["json"]["apikey"], "key-dummy")
        self.assertEqual(seen["json"]["methods"], "turnstile")
        self.assertEqual(seen["json"]["domain"], "https://satoshion.top")
        self.assertEqual(seen["json"]["sitekey"], server.SATOSHION_SITEKEY)

    def test_solve_generic_with_action_and_cdata(self):
        """Kronaz: solve_generic(action='crane_claim', cdata=nonce)
        mengirim field action + cData ke in.php (script v2). Tanpa
        action/cdata (Aviso) payload tetap seperti dulu."""
        seen = {}

        def handler(method, url, **kwargs):
            if "in.php" in url:
                seen["json"] = kwargs.get("json")
                return FakeResponse('{"status": 1, "request": "req-k"}')
            return FakeResponse(json.dumps(
                {"status": 1, "request": "t" * 150}))
        s = WaryonoSolver("key-dummy", FakeSession(handler),
                          poll_interval=0.01, timeout=5)
        token = s.solve_generic("turnstile", "0x4AAAAAAA", "kronaz.com",
                                lambda m: None, action="crane_claim",
                                cdata="nonce-9")
        self.assertEqual(token, "t" * 150)
        self.assertEqual(seen["json"]["action"], "crane_claim")
        self.assertEqual(seen["json"]["cData"], "nonce-9")
        self.assertEqual(seen["json"]["domain"], "kronaz.com")
        # Tanpa action/cdata: field tidak dikirim (Aviso).
        seen.clear()
        s.solve_generic("turnstile", "sitekey-x", "aviso.bz",
                        lambda m: None)
        self.assertNotIn("action", seen["json"])
        self.assertNotIn("cData", seen["json"])

    def test_balance_string_decimal(self):
        def handler(method, url, **kwargs):
            return FakeResponse('{"status": 1, "balance": "9554.1"}')
        s = WaryonoSolver("key-dummy", FakeSession(handler),
                          poll_interval=0.01, timeout=5)
        self.assertEqual(s.balance(lambda m: None), 9554)


# ---------------------------------------------------------------------------
# Solver rate limit HTTP 429 (v4.3.8)
#
# 429 terbukti berasal dari POST solver /in.php (Skipcha), BUKAN dari
# satoshion.top dan BUKAN dari submit login: login() sudah return sebelum
# POST login tercapai. Perilaku lama: 429 disamakan dengan login gagal
# biasa -> 5 percobaan/siklus, 15 submit ditolak dalam ±35 menit.
# ---------------------------------------------------------------------------


def _skipcha_429_handler_factory(retry_after=None, body=None,
                                 balance="10"):
    """Skipcha: balance.php OK, tiap POST in.php ditolak 429.

    handler.calls: {"in_php": n, "login_posts": n} — login_posts harus
    tetap 0: POST login ke satoshion.top tidak pernah tercapai.
    """
    calls = {"in_php": 0, "login_posts": 0}

    def handler(method, url, **kwargs):
        if "api.skipcha.online/balance.php" in url:
            return FakeResponse(
                '{"status": 1, "balance": "%s"}' % balance)
        if "api.skipcha.online/in.php" in url:
            calls["in_php"] += 1
            headers = {}
            if retry_after is not None:
                headers["Retry-After"] = retry_after
            return FakeResponse(
                body if body is not None
                else '{"status": 0, "request": "ERROR_RATE_LIMIT"}',
                429, headers=headers)
        if "api.skipcha.online/res.php" in url:
            return FakeResponse(
                '{"status": 0, "request": "CAPCHA_NOT_READY"}')
        if url == "https://satoshion.top/?ref=3179":
            return FakeResponse("ok")
        if method == "POST" and url == "https://satoshion.top/":
            calls["login_posts"] += 1
            return FakeResponse("<html>Log out</html>")
        return FakeResponse("not found", 404)

    handler.calls = calls
    return handler


class TestSolverRateLimited(unittest.TestCase):
    def test_parse_retry_after_seconds(self):
        self.assertEqual(_parse_retry_after({"Retry-After": "120"}), 120)
        self.assertEqual(_parse_retry_after({"Retry-After": "0"}), 0)

    def test_parse_retry_after_missing_or_invalid(self):
        self.assertIsNone(_parse_retry_after({}))
        self.assertIsNone(_parse_retry_after(None))
        self.assertIsNone(_parse_retry_after({"Retry-After": ""}))
        self.assertIsNone(_parse_retry_after({"Retry-After": "bukan-angka"}))
        self.assertIsNone(_parse_retry_after({"Retry-After": "-5"}))

    def test_parse_retry_after_http_date(self):
        from email.utils import formatdate
        # Tanggal 1 jam ke depan -> ~3600 detik (toleransi 10 dtk).
        date = formatdate(time.time() + 3600, usegmt=True)
        value = _parse_retry_after({"Retry-After": date})
        self.assertIsNotNone(value)
        self.assertGreaterEqual(value, 3590)
        self.assertLessEqual(value, 3600)
        # Tanggal di masa lalu -> None (pemanggil pakai fallback).
        past = formatdate(time.time() - 3600, usegmt=True)
        self.assertIsNone(_parse_retry_after({"Retry-After": past}))

    def test_skipcha_429_raises_rate_limited_with_retry_after(self):
        handler = _skipcha_429_handler_factory(retry_after="120")
        s = SkipchaSolver("key-dummy", FakeSession(handler),
                          poll_interval=0.01, timeout=5)
        with self.assertRaises(SolverRateLimited) as ctx:
            s.solve_turnstile(lambda m: None)
        self.assertEqual(ctx.exception.retry_after_s, 120)
        self.assertIn("429", str(ctx.exception))

    def test_skipcha_429_without_retry_after(self):
        handler = _skipcha_429_handler_factory()
        s = SkipchaSolver("key-dummy", FakeSession(handler),
                          poll_interval=0.01, timeout=5)
        with self.assertRaises(SolverRateLimited) as ctx:
            s.solve_turnstile(lambda m: None)
        self.assertIsNone(ctx.exception.retry_after_s)

    def test_skipcha_429_logs_full_body(self):
        # R4: body 429 dilog sampai [:1000], bukan [:200].
        body = '{"status": 0, "request": "E' + "x" * 500 + '"}'
        handler = _skipcha_429_handler_factory(body=body)
        s = SkipchaSolver("key-dummy", FakeSession(handler),
                          poll_interval=0.01, timeout=5)
        with self.assertRaises(SolverRateLimited) as ctx:
            s.solve_turnstile(lambda m: None)
        self.assertIn("x" * 500, str(ctx.exception))

    def test_solver_rate_limited_is_subclass_of_solve_error(self):
        # Jalur gagal biasa tetap menangkapnya sebagai SolveError.
        self.assertTrue(issubclass(SolverRateLimited, SolveError))

    def test_waryono_429_raises_rate_limited(self):
        def handler(method, url, **kwargs):
            if "in.php" in url:
                return FakeResponse(
                    '{"status": 0, "request": "RATE_LIMITED"}', 429,
                    headers={"Retry-After": "300"})
            return FakeResponse('{"status": 1, "request": "tok"}')
        s = WaryonoSolver("key-dummy", FakeSession(handler),
                          poll_interval=0.01, timeout=5)
        with self.assertRaises(SolverRateLimited) as ctx:
            s.solve_turnstile(lambda m: None)
        self.assertEqual(ctx.exception.retry_after_s, 300)

    def test_non_429_submit_rejection_still_plain_solve_error(self):
        def handler(method, url, **kwargs):
            return FakeResponse(
                '{"status": 0, "request": "ERROR_WRONG_USER_KEY"}')
        s = SkipchaSolver("key-salah", FakeSession(handler),
                          poll_interval=0.01, timeout=5)
        with self.assertRaises(SolveError) as ctx:
            s.solve_turnstile(lambda m: None)
        self.assertNotIsInstance(ctx.exception, SolverRateLimited)

    def test_login_returns_rate_limited_marker(self):
        # login() mengembalikan "rate_limited" dan TIDAK PERNAH POST ke
        # satoshion.top (submit login tidak tercapai).
        session = FakeSession(_skipcha_429_handler_factory(retry_after="120"))
        solver = SkipchaSolver("key-dummy", session,
                               poll_interval=0.01, timeout=5)
        client = SatoshionClient(solver, lambda m: None, session=session)
        self.assertEqual(client.login("user@example.com"), "rate_limited")
        self.assertEqual(client.last_solver_retry_after_s, 120)
        self.assertEqual(session.handler.calls["login_posts"], 0)
        self.assertEqual(session.handler.calls["in_php"], 1)

    def test_login_once_passes_rate_limited_through(self):
        session = FakeSession(_skipcha_429_handler_factory())
        solver = SkipchaSolver("key-dummy", session,
                               poll_interval=0.01, timeout=5)
        client = SatoshionClient(solver, lambda m: None, session=session)
        engine = Engine()
        engine.client = client
        self.assertEqual(engine.login_once(), "rate_limited")

    def _run_loop_with_session(self, session):
        """Jalankan Engine.run_loop() dengan session palsu.

        Sleep dipalsukan: jeda < 60 dtk (startup 30 dtk) dilewati,
        jeda backoff (>= 60 dtk) menghentikan loop. Mengembalikan
        (engine, sleeps).
        """
        tmp = tempfile.TemporaryDirectory()
        orig_history = server.HISTORY_FILE
        server.HISTORY_FILE = os.path.join(tmp.name, "history.json")
        engine = Engine()
        sleeps = []

        def fake_sleep(seconds):
            sleeps.append(seconds)
            if seconds >= 60:
                engine.stop_event.set()
                return False
            return True

        engine._sleep_interruptible = fake_sleep
        try:
            with mock.patch.object(server.Config, "email",
                                   "user@example.com"), \
                    mock.patch.object(server.Config, "solver_key",
                                      "key-dummy"), \
                    mock.patch.object(server.Config, "solver", "skipcha"), \
                    mock.patch.object(server.requests, "Session",
                                      return_value=session):
                engine.run_loop()
        finally:
            server.HISTORY_FILE = orig_history
            tmp.cleanup()
        return engine, sleeps

    def test_run_loop_429_backoffs_after_one_submit(self):
        handler = _skipcha_429_handler_factory()
        engine, sleeps = self._run_loop_with_session(FakeSession(handler))
        # Dulu: 5 submit/siklus. Sekarang: 1 submit lalu backoff langsung.
        self.assertEqual(handler.calls["in_php"], 1)
        self.assertEqual(handler.calls["login_posts"], 0)
        self.assertEqual(engine.backoff_cycle, 1)
        self.assertEqual(engine.consecutive_fails, 0)
        # Tanpa Retry-After: fallback minimal 20 menit (bukan 10 dari
        # jadwal siklus pertama).
        self.assertIn(20 * 60, sleeps)

    def test_run_loop_429_honors_retry_after(self):
        # Retry-After: 1500 dtk -> backoff 25 menit, tetap 1 submit.
        handler = _skipcha_429_handler_factory(retry_after="1500")
        engine, sleeps = self._run_loop_with_session(FakeSession(handler))
        self.assertEqual(handler.calls["in_php"], 1)
        self.assertEqual(engine.backoff_cycle, 1)
        self.assertIn(25 * 60, sleeps)

    def test_run_loop_zero_solver_balance_never_logs_in(self):
        # R5: saldo solver 0 -> idle, tanpa satu pun submit in.php.
        handler = _skipcha_429_handler_factory(balance="0")
        engine, sleeps = self._run_loop_with_session(FakeSession(handler))
        self.assertEqual(handler.calls["in_php"], 0)
        self.assertEqual(handler.calls["login_posts"], 0)
        self.assertFalse(engine.running)
        self.assertEqual(engine.phase, "idle")

    def test_run_loop_balance_check_failure_does_not_block_start(self):
        # R5: cek saldo gagal (endpoint 500) -> tetap coba login; 429
        # tetap langsung backoff setelah 1 submit.
        calls = {"in_php": 0}

        def handler(method, url, **kwargs):
            if "balance.php" in url:
                return FakeResponse("error", 500)
            if "api.skipcha.online/in.php" in url:
                calls["in_php"] += 1
                return FakeResponse(
                    '{"status": 0, "request": "ERROR_RATE_LIMIT"}', 429)
            if url == "https://satoshion.top/?ref=3179":
                return FakeResponse("ok")
            return FakeResponse("not found", 404)

        engine, sleeps = self._run_loop_with_session(FakeSession(handler))
        self.assertEqual(calls["in_php"], 1)
        self.assertEqual(engine.backoff_cycle, 1)
        self.assertIn(20 * 60, sleeps)


# ---------------------------------------------------------------------------
# Siklus klaim penuh (mock Satoshion + mock Skipcha)
# ---------------------------------------------------------------------------

UUID = "123e4567-e89b-12d3-a456-426614174000"


def _full_cycle_handler_factory():
    balances = iter([2.2396, 2.3096, 2.3096])  # before, after, refresh

    def handler(method, url, **kwargs):
        # --- Skipcha ---
        if "api.skipcha.online/in.php" in url:
            return FakeResponse('{"status": 1, "request": "req-t"}')
        if "api.skipcha.online/res.php" in url:
            data = kwargs.get("data") or {}
            # Turnstile (method turnstile) vs adslab_hosted dibedakan
            # dari pemanggil — di sini urutan: turnstile dulu, adslab kedua.
            # Sederhananya: kembalikan token untuk turnstile; URL untuk
            # adslab. Dipisah lewat penghitung panggilan res.php.
            handler.calls += 1
            if handler.calls == 1:
                return FakeResponse('{"status": 1, "request": "turnstile-token"}')
            return FakeResponse(
                '{"status": 1, "request": "https://satoshion.top/claim?sub=SUB123"}')
        # --- Satoshion ---
        if url == "https://satoshion.top/?ref=3179":
            return FakeResponse("ok")
        if method == "POST" and url == "https://satoshion.top/":
            return FakeResponse("<html>Log out</html>")
        if url == "https://satoshion.top/faucet_unlimited":
            if method == "GET":
                return FakeResponse(
                    '<input name="csrf_token" value="csrf-xyz">')
            # POST claim tanpa redirect
            return FakeResponse(
                "", 302,
                headers={"Location": f"https://adslab.me/captcha?token={UUID}"})
        if url.startswith("https://satoshion.top/claim?sub=SUB123"):
            return FakeResponse("<html>ok</html>",
                                url="https://satoshion.top/claim?sub=SUB123&token=" + UUID)
        if "adslab_status.php" in url:
            return FakeResponse('{"status": "done", "reward": 0.07}')
        if url == "https://satoshion.top/balance":
            return FakeResponse(json.dumps({"balance": next(balances)}))
        return FakeResponse("not found", 404)

    handler.calls = 0
    return handler


class TestFullClaimCycle(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_history = server.HISTORY_FILE
        server.HISTORY_FILE = os.path.join(self._tmp.name, "history.json")

    def tearDown(self):
        server.HISTORY_FILE = self._orig_history
        self._tmp.cleanup()

    def test_verified_claim_end_to_end(self):
        session = FakeSession(_full_cycle_handler_factory())
        solver = SkipchaSolver("key-dummy", session,
                               poll_interval=0.01, timeout=5)
        client = SatoshionClient(solver, lambda m: None, session=session)
        engine = Engine()
        engine.client = client
        engine.solver_name = "skipcha"

        self.assertTrue(engine.login_once())
        outcome, record = engine.run_one_claim()

        self.assertEqual(outcome, "paid")
        self.assertEqual(record["verification"], "VERIFIED")
        self.assertEqual(record["reported_reward"], 0.07)
        self.assertEqual(record["balance_before"], 2.2396)
        self.assertEqual(record["balance_after"], 2.3096)
        self.assertEqual(record["uuid"], UUID)
        # History tersimpan (best-effort) + agregat naik.
        self.assertEqual(engine.total_verified_claims, 1)
        self.assertAlmostEqual(engine.total_verified_sats, 0.07)
        with open(server.HISTORY_FILE) as f:
            saved = json.load(f)
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["verification"], "VERIFIED")

    def test_unverified_when_balance_does_not_rise(self):
        def handler(method, url, **kwargs):
            if "api.skipcha.online" in url:
                if "in.php" in url:
                    return FakeResponse('{"status": 1, "request": "req-t"}')
                handler.calls += 1
                if handler.calls == 1:
                    return FakeResponse('{"status": 1, "request": "t-token"}')
                return FakeResponse(
                    '{"status": 1, "request": "https://satoshion.top/claim?sub=S9"}')
            if url == "https://satoshion.top/?ref=3179":
                return FakeResponse("ok")
            if method == "POST" and url == "https://satoshion.top/":
                return FakeResponse("<html>Log out</html>")
            if url == "https://satoshion.top/faucet_unlimited":
                if method == "GET":
                    return FakeResponse('<input name="csrf_token" value="c1">')
                return FakeResponse(
                    "", 302,
                    headers={"Location": f"https://adslab.me/captcha?token={UUID}"})
            if url.startswith("https://satoshion.top/claim?sub=S9"):
                return FakeResponse("<html>ok</html>",
                                    url="https://satoshion.top/claim?sub=S9&token=" + UUID)
            if "adslab_status.php" in url:
                return FakeResponse('{"status": "done", "reward": 0.07}')
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": 2.2396}))
            return FakeResponse("not found", 404)

        handler.calls = 0
        session = FakeSession(handler)
        solver = SkipchaSolver("key-dummy", session,
                               poll_interval=0.01, timeout=5)
        client = SatoshionClient(solver, lambda m: None, session=session)
        engine = Engine()
        engine.client = client
        engine.solver_name = "skipcha"

        self.assertTrue(engine.login_once())
        outcome, record = engine.run_one_claim()
        # Server bilang done 0.07 tapi saldo TETAP 2.2396 -> UNVERIFIED,
        # bukan dihitung sebagai pemasukan.
        self.assertEqual(outcome, "paid")
        self.assertEqual(record["verification"], "UNVERIFIED")
        self.assertEqual(engine.total_verified_claims, 0)
        self.assertEqual(engine.total_verified_sats, 0.0)

    def test_session_dead_when_no_csrf(self):
        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/faucet_unlimited":
                return FakeResponse("<html>login please</html>")
            return FakeResponse("not found", 404)
        session = FakeSession(handler)
        client = SatoshionClient(
            SkipchaSolver("k", session, poll_interval=0.01, timeout=5),
            lambda m: None, session=session)
        engine = Engine()
        engine.client = client
        outcome, _ = engine.run_one_claim()
        self.assertEqual(outcome, "session_dead")


# ---------------------------------------------------------------------------
# Endpoint Flask (tanpa engine — AUTOSTART=0)
# ---------------------------------------------------------------------------


class TestEndpoints(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_history = server.HISTORY_FILE
        server.HISTORY_FILE = os.path.join(self._tmp.name, "history.json")

    def tearDown(self):
        server.HISTORY_FILE = self._orig_history
        self._tmp.cleanup()

    def test_health_json(self):
        client = server.app.test_client()
        r = client.get("/")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        for key in ("status", "solver", "balance_sats",
                    "total_verified_claims", "total_verified_sats",
                    "total_failed", "recent_log"):
            self.assertIn(key, data)
        self.assertEqual(data["service"], "satoshion-autoclaim-server")

    def test_status_html(self):
        client = server.app.test_client()
        r = client.get("/status")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Satoshion Auto-Claim", r.get_data(as_text=True))
        self.assertIn("text/html", r.content_type)

    def test_no_telegram_routes(self):
        client = server.app.test_client()
        for path in ("/telegram", "/webhook", "/start", "/stop"):
            r = client.get(path)
            self.assertEqual(r.status_code, 404)

    def test_health_json_version_4_4_0(self):
        client = server.app.test_client()
        r = client.get("/")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["version"], "4.5.19")


class TestHealth(unittest.TestCase):
    """GET / -> health + issues; /status -> banner ADA MASALAH /
    SEMUA TASK NORMAL. Engine global dipakai (tidak ada thread klaim
    di test); last_extra disimpan/dikembalikan tiap test."""

    def setUp(self):
        self._saved = dict(server.engine.last_extra)

    def tearDown(self):
        server.engine.last_extra = self._saved

    def test_health_ok_when_no_issues(self):
        client = server.app.test_client()
        data = client.get("/").get_json()
        self.assertEqual(data["health"], "ok")
        self.assertEqual(data["issues"], [])

    def test_health_ok_when_done_and_skipped(self):
        server.engine._set_last_extra("wheel", "done", "wheel spin: +2.3")
        server.engine._set_last_extra("faucet", "skipped",
                                      "Faucet: baru dicoba")
        data = server.app.test_client().get("/").get_json()
        self.assertEqual(data["health"], "ok")
        self.assertEqual(data["issues"], [])

    def test_health_degraded_with_issues(self):
        server.engine._set_last_extra(
            "wheel", "blocked",
            "Form Wheel tidak dikenali: halaman /wheel tidak punya <form>")
        server.engine._set_last_extra(
            "faucet", "failed", "Faucet: info tidak terbaca dari dashboard.")
        data = server.app.test_client().get("/").get_json()
        self.assertEqual(data["health"], "degraded")
        self.assertEqual(len(data["issues"]), 2)
        self.assertEqual(data["issues"][0]["task"], "wheel")
        self.assertEqual(data["issues"][0]["outcome"], "blocked")
        self.assertIn("tidak punya <form>", data["issues"][0]["detail"])
        self.assertIn("time", data["issues"][0])
        self.assertEqual(data["issues"][1]["task"], "faucet")
        self.assertEqual(data["issues"][1]["outcome"], "failed")

    def test_status_banner_ok(self):
        html = server.app.test_client().get("/status").get_data(as_text=True)
        self.assertIn("SEMUA TASK NORMAL", html)
        self.assertNotIn("ADA MASALAH", html)

    def test_status_banner_degraded(self):
        server.engine._set_last_extra(
            "wheel", "blocked",
            "Form Wheel tidak dikenali: halaman /wheel tidak punya <form>")
        server.engine._set_last_extra(
            "faucet", "failed", "Faucet: info tidak terbaca dari dashboard.")
        html = server.app.test_client().get("/status").get_data(as_text=True)
        self.assertIn("ADA MASALAH", html)
        self.assertIn("Wheel BLOCKED", html)
        self.assertIn("Faucet FAILED", html)
        self.assertIn("tidak punya &lt;form&gt;", html)
        self.assertIn('class="card alert"', html)


# ---------------------------------------------------------------------------
# Form helpers (porting SatoshionClient.kt companion)
# ---------------------------------------------------------------------------


class TestFormHelpers(unittest.TestCase):
    def test_extract_form_inputs_with_select(self):
        html = ('<form action="/wheel" method="post">'
                '<input name="csrf_token" value="c1">'
                '<input name="spin" value="">'
                '<select name="spins"><option value="1" selected>1</option>'
                '<option value="2">2</option></select>'
                '<input type="submit" name="go" value="Spin">'
                '</form>')
        inputs = extract_form_inputs(html)
        self.assertEqual(inputs["csrf_token"], "c1")
        self.assertEqual(inputs["spin"], "")
        self.assertEqual(inputs["spins"], "1")  # opsi selected
        self.assertEqual(inputs["go"], "Spin")

    def test_extract_form_inputs_select_first_when_none_selected(self):
        html = ('<select name="spins"><option value="1">1</option>'
                '<option value="2">2</option></select>')
        self.assertEqual(extract_form_inputs(html)["spins"], "1")

    def test_find_form_by_marker(self):
        html = ('<form action="/a"><input name="x" value="1">hello</form>'
                '<form action="/wheel"><input name="csrf_token" value="c2">'
                'Need 1 point</form>')
        form = find_form(html, "Need 1 point")
        self.assertIsNotNone(form)
        self.assertEqual(form["action"], "/wheel")
        self.assertEqual(form["inputs"]["csrf_token"], "c2")
        self.assertIsNone(find_form(html, "tidak ada"))

    def test_extract_link_href(self):
        html = '<a href="/sponsor/abc">View Ad</a><a href="/x">Lain</a>'
        self.assertEqual(extract_link_href(html, "View Ad"), "/sponsor/abc")
        self.assertIsNone(extract_link_href(html, "Claim"))

    def test_resolve_url(self):
        self.assertEqual(resolve_url("https://satoshion.top", "/wheel"),
                         "https://satoshion.top/wheel")
        self.assertEqual(resolve_url("https://satoshion.top",
                                     "https://x.com/a"), "https://x.com/a")

    def test_strip_tags_removes_script_content(self):
        # Bukti live /wheel: plain text jangan lagi berisi JS tailwind.config.
        html = ('<html><head><title>Fortune Wheel</title><script>'
                'tailwind.config = { darkMode: \'class\', animation: '
                '{ spin: \'spin 1s linear infinite\' } };'
                '</script></head><body><p>You have 3 points.</p>'
                '</body></html>')
        plain = strip_tags(html)
        self.assertNotIn("tailwind.config", plain)
        self.assertNotIn("darkMode", plain)
        self.assertIn("You have 3 points", plain)

    def test_extract_forms_ignores_script_template_form(self):
        # Form hantu dari string '<form>' di dalam JS JANGAN terbaca.
        html = ('<html><head><script>tailwind.config = {}; '
                'const tpl = \'<form action="/wheel/spin" method="post">'
                '<input name="csrf_token" value="x"></form>\';'
                '</script></head><body>'
                '<form action="/wheel" method="post">'
                '<input name="csrf_token" value="w-csrf">'
                '<input type="submit" name="spin" value="Need 1 point">'
                '</form></body></html>')
        form = find_form(html, "spin")
        self.assertIsNotNone(form)
        self.assertEqual(form["action"], "/wheel")
        self.assertEqual(form["inputs"]["csrf_token"], "w-csrf")

    def test_find_form_matches_action(self):
        # Tombol spin hanya ikon (tanpa teks marker) tapi action jelas.
        html = ('<form action="/wheel/spin" method="post">'
                '<input name="csrf_token" value="w-csrf">'
                '<button type="submit" aria-label="Putar">'
                '<svg></svg></button></form>')
        form = find_form(html, "wheel")
        self.assertIsNotNone(form)
        self.assertEqual(form["action"], "/wheel/spin")
        self.assertIsNotNone(find_form(html, "spin"))

    def test_extract_forms_skips_empty_form(self):
        html = ('<form action="/x"></form>'
                '<form action="/wheel" method="post">'
                '<input name="csrf_token" value="w-csrf">'
                '<input type="submit" value="Spin"></form>')
        forms = extract_forms(html)
        self.assertEqual(len(forms), 1)
        self.assertEqual(forms[0]["action"], "/wheel")

    def test_extract_button_url_onclick(self):
        html = ('<button onclick="window.open(\'/sponsor/xyz\', '
                '\'_blank\')">View Ad</button>')
        self.assertEqual(extract_button_url(html, "View Ad"),
                         "/sponsor/xyz")
        html2 = ('<button data-href="/sponsor/abc">View Ad</button>')
        self.assertEqual(extract_button_url(html2, "View Ad"),
                         "/sponsor/abc")
        self.assertIsNone(extract_button_url(
            '<button>View Ad</button>', "View Ad"))


class TestVerifyTaskReward(unittest.TestCase):
    def test_zero_reward_try_again(self):
        self.assertEqual(verify_task_reward(0.0, 2.2396, 2.2396),
                         (0.0, "ZERO_REWARD"))

    def test_verified(self):
        self.assertEqual(verify_task_reward(2.3, 2.2396, 4.5396),
                         (2.3, "VERIFIED"))

    def test_unverified_delta_short(self):
        self.assertEqual(verify_task_reward(2.3, 2.2396, 2.2396),
                         (2.3, "UNVERIFIED"))

    def test_unverified_balance_unreadable(self):
        self.assertEqual(verify_task_reward(2.3, None, 4.5),
                         (2.3, "UNVERIFIED"))
        self.assertEqual(verify_task_reward(2.3, 2.2396, None),
                         (2.3, "UNVERIFIED"))

    def test_reported_none_uses_delta(self):
        reported, verification = verify_task_reward(None, 2.2396, 4.5396)
        self.assertAlmostEqual(reported, 2.3)
        self.assertEqual(verification, "VERIFIED")
        self.assertEqual(verify_task_reward(None, 2.2396, 2.2396),
                         (0.0, "UNVERIFIED"))

    # --- v4.3.5: kuantisasi kopeck (Kronaz/Aviso, decimals=2) ---------
    # Bukti live 8 Des 2026 16:51 WIB: Crane reward 0,020028 RUB,
    # saldo 0,31 -> 0,33 (delta 0,02 = 2 kopeck yang dikredit situs),
    # tapi verifier float menuntut delta >= 0,020027999 -> UNVERIFIED.

    def test_kronaz_crane_subkopeck_reward_verified(self):
        self.assertEqual(
            verify_task_reward(0.020028, 0.31, 0.33, decimals=2),
            (0.020028, "VERIFIED"))
        # Tanpa kuantisasi (jalur lama) kasus yang sama tetap gagal —
        # ini bug yang diperbaiki, bukan perubahan aturan Satoshion.
        self.assertEqual(
            verify_task_reward(0.020028, 0.31, 0.33),
            (0.020028, "UNVERIFIED"))

    def test_kronaz_crane_no_credit_stays_unverified(self):
        self.assertEqual(
            verify_task_reward(0.020028, 0.31, 0.31, decimals=2),
            (0.020028, "UNVERIFIED"))
        self.assertEqual(
            verify_task_reward(0.020028, 0.31, None, decimals=2),
            (0.020028, "UNVERIFIED"))

    def test_kronaz_crane_partial_kopeck_stays_unverified(self):
        # Hanya 1 dari 2 kopeck masuk -> tetap UNVERIFIED.
        self.assertEqual(
            verify_task_reward(0.020028, 0.31, 0.32, decimals=2),
            (0.020028, "UNVERIFIED"))

    def test_kopeck_floor_not_round_half_up(self):
        # Situs membulatkan KE BAWAH: reward 0,025xxx dikredit 0,02,
        # bukan 0,03 — jadi delta 2 kopeck sudah cukup.
        self.assertEqual(
            verify_task_reward(0.025, 0.31, 0.33, decimals=2),
            (0.025, "VERIFIED"))
        self.assertEqual(
            verify_task_reward(0.025, 0.31, 0.32, decimals=2),
            (0.025, "UNVERIFIED"))

    def test_sub_unit_reward_still_needs_one_unit_delta(self):
        # reported < 1 kopeck (floor = 0) tetap wajib ada delta
        # >= 1 kopeck — delta 0 tidak boleh lolos.
        self.assertEqual(
            verify_task_reward(0.005, 0.31, 0.31, decimals=2),
            (0.005, "UNVERIFIED"))
        self.assertEqual(
            verify_task_reward(0.005, 0.31, 0.32, decimals=2),
            (0.005, "VERIFIED"))

    def test_kopeck_reported_none_uses_delta_units(self):
        reported, verification = verify_task_reward(
            None, 0.31, 0.33, decimals=2)
        self.assertAlmostEqual(reported, 0.02)
        self.assertEqual(verification, "VERIFIED")
        self.assertEqual(
            verify_task_reward(None, 0.31, 0.31, decimals=2),
            (0.0, "UNVERIFIED"))


class TestBalanceReread(unittest.TestCase):
    """v4.3.1 — baca-ulang saldo verifikasi: bacaan pertama sesudah
    klaim bisa basi (kasus bukti Aviso 8 Des 2026: klaim +0,031 RUB
    masuk tapi bacaan pertama tetap 2,09), jadi engine membaca ulang
    dari GET baru sebelum menyimpulkan UNVERIFIED."""

    def test_stale_first_read_then_fresh_verified(self):
        reads = iter([2.09, 2.13])
        after, rereads = reread_balance_after(
            lambda: next(reads), 2.09, 0.031, lambda s: True)
        self.assertEqual(after, 2.13)
        self.assertEqual(rereads, 1)
        self.assertEqual(
            verify_task_reward(0.031, 2.09, after)[1], "VERIFIED")

    def test_all_reads_stale_stays_unverified(self):
        reads = iter([2.09, 2.09, 2.09])
        after, rereads = reread_balance_after(
            lambda: next(reads), 2.09, 0.031, lambda s: True)
        self.assertEqual(after, 2.09)
        self.assertEqual(rereads, 2)  # 1 bacaan awal + 2 baca-ulang
        self.assertEqual(
            verify_task_reward(0.031, 2.09, after)[1], "UNVERIFIED")

    def test_fresh_first_read_no_reread(self):
        calls = {"n": 0}

        def read():
            calls["n"] += 1
            return 4.5396
        after, rereads = reread_balance_after(
            read, 2.2396, 2.3, lambda s: True)
        self.assertEqual(after, 4.5396)
        self.assertEqual(rereads, 0)
        self.assertEqual(calls["n"], 1)

    def test_reported_none_rereads_until_delta(self):
        reads = iter([10.50, 10.53])
        after, rereads = reread_balance_after(
            lambda: next(reads), 10.50, None, lambda s: True)
        self.assertEqual(after, 10.53)
        self.assertEqual(rereads, 1)
        self.assertEqual(
            verify_task_reward(None, 10.50, after)[1], "VERIFIED")

    def test_failed_first_read_then_fresh(self):
        reads = iter([None, 2.13])
        after, rereads = reread_balance_after(
            lambda: next(reads), 2.09, 0.031, lambda s: True)
        self.assertEqual(after, 2.13)
        self.assertEqual(rereads, 1)

    def test_stop_requested_halts_reread(self):
        calls = {"n": 0}

        def read():
            calls["n"] += 1
            return 2.09
        after, rereads = reread_balance_after(
            read, 2.09, 0.031, lambda s: False)
        self.assertEqual(after, 2.09)
        self.assertEqual(rereads, 0)
        self.assertEqual(calls["n"], 1)

    def test_no_before_balance_no_reread(self):
        calls = {"n": 0}

        def read():
            calls["n"] += 1
            return 2.09
        after, rereads = reread_balance_after(
            read, None, 0.031, lambda s: True)
        self.assertEqual(after, 2.09)
        self.assertEqual(rereads, 0)
        self.assertEqual(calls["n"], 1)

    def test_zero_reported_needs_no_delta(self):
        calls = {"n": 0}

        def read():
            calls["n"] += 1
            return 2.2396
        after, rereads = reread_balance_after(
            read, 2.2396, 0.0, lambda s: True)
        self.assertEqual(rereads, 0)
        self.assertEqual(calls["n"], 1)

    def test_reread_breaks_on_fresh_kopeck_delta(self):
        # v4.3.5 — kasus Crane Kronaz 8 Des 2026 16:51 WIB: bacaan
        # pertama 0,31 (basi), bacaan kedua 0,33 (delta 2 kopeck).
        # Dengan kuantisasi, reread BERHENTI setelah 1 baca-ulang
        # (dulu: 2 baca-ulang habis tapi tetap UNVERIFIED karena
        # ambang float 0,020027999 tidak pernah tercapai).
        reads = iter([0.31, 0.33])
        after, rereads = reread_balance_after(
            lambda: next(reads), 0.31, 0.020028, lambda s: True,
            decimals=2)
        self.assertEqual(after, 0.33)
        self.assertEqual(rereads, 1)
        self.assertEqual(
            verify_task_reward(0.020028, 0.31, after,
                               decimals=2)[1], "VERIFIED")


# ---------------------------------------------------------------------------
# Task lain (mock Satoshion + mock Skipcha)
# ---------------------------------------------------------------------------

WHEEL_PAGE_POINTS = (
    '<html><body>You have 2 points. Claim on the faucets to earn more.'
    '<form action="/wheel" method="post">'
    '<input name="csrf_token" value="w-csrf">'
    '<select name="spins"><option value="1" selected>1</option>'
    '<option value="2">2</option></select>'
    '<input type="submit" name="spin" value="Need 1 point">'
    '</form></body></html>')

HACK_OPEN_PAGE = (
    '<html><body><form action="/hack" method="post">'
    '<input name="csrf_token" value="h-csrf">'
    '<input type="submit" name="hack" value="HACK THE BLOCKCHAIN">'
    '</form></body></html>')

DASHBOARD_FAUCET = (
    '<html><body>Faucet — Main. Watch videos *auto*. '
    'Timer: 5 s, Reward: 0.2628 sats. '
    '<a href="/sponsor/abc123">View Ad</a>'
    '<form action="/faucet/claim" method="post">'
    '<input name="csrf_token" value="f-csrf">'
    '<input type="submit" name="claim" value="Claim Reward">'
    '</form></body></html>')

# Halaman /checkin (v3) — dari screenshot user 8 Des 2026: kalender 30
# hari, tombol "Check in · +0.43 sats", "Today ends in 21h 16m".
CHECKIN_PAGE = (
    '<html><body><div class="calendar">DAY 6 +1.01 DAY 7 +2.31 '
    'DAY 30 +17.29</div>'
    '<form action="/checkin/claim" method="post">'
    '<input name="csrf_token" value="c-csrf">'
    '<input type="submit" name="checkin" value="Check in \u00b7 +0.43 sats">'
    '</form><p>Today ends in 21h 16m (server time).</p></body></html>')

CHECKIN_DONE_PAGE = (
    '<html><body><div class="calendar">DAY 6 +1.01 DAY 7 +2.31</div>'
    '<p>You have already checked in today. Come back tomorrow.</p>'
    '</body></html>')

CHECKIN_NO_FORM_PAGE = (
    '<html><body><p>Check in \u00b7 +0.43 sats</p>'
    '<p>Something changed on this page.</p></body></html>')

# Halaman /mining (v3) — dari screenshot user 8 Des 2026: "16.1 H =
# 0.93 sats / 24 h", SPEED 0.93, COLLECTED 0 sats all-time, tombol
# "Collect to balance".
MINING_PAGE_FORM = (
    '<html><body><div class="hero"><span>16.1 H</span></div>'
    '<p>16.1 H = 0.93 sats / 24 h</p>'
    '<p>SPEED 0.93 sats / 24 h</p><p>COLLECTED 0 sats all-time</p>'
    '<form action="/mining/collect" method="post">'
    '<input name="csrf_token" value="m-csrf">'
    '<input type="submit" name="collect" value="Collect to balance">'
    '</form></body></html>')

MINING_PAGE_LINK = (
    '<html><body><div class="hero"><span>16.1 H</span></div>'
    '<p>16.1 H = 0.93 sats / 24 h</p>'
    '<p>SPEED 0.93 sats / 24 h</p><p>COLLECTED 0 sats all-time</p>'
    '<a href="/mining/collect">Collect to balance</a></body></html>')

MINING_PAGE_NOFORM = (
    '<html><body><div class="hero"><span>16.1 H</span></div>'
    '<p>16.1 H = 0.93 sats / 24 h</p>'
    '<p>SPEED 0.93 sats / 24 h</p><p>COLLECTED 0 sats all-time</p>'
    '<div>Collect to balance</div></body></html>')


def _engine_with_client(handler):
    """Engine + FakeSession untuk satu handler. Pemanggil WAJIB mengatur
    server.HISTORY_FILE ke tmp dir dulu (lihat setUp tiap kelas)."""
    session = FakeSession(handler)
    solver = SkipchaSolver("key-dummy", session,
                           poll_interval=0.01, timeout=5)
    client = SatoshionClient(solver, lambda m: None, session=session)
    engine = Engine()
    engine.client = client
    engine.solver_name = "skipcha"
    return engine, session


class _HistoryTmpTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_history = server.HISTORY_FILE
        server.HISTORY_FILE = os.path.join(self._tmp.name, "history.json")

    def tearDown(self):
        server.HISTORY_FILE = self._orig_history
        self._tmp.cleanup()


class TestWheel(_HistoryTmpTestCase):
    def test_skip_when_zero_points_no_post(self):
        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/wheel":
                return FakeResponse("You have 0 points. Claim on the faucets.")
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, payload = engine.run_wheel_once()
        self.assertEqual(outcome, "skipped")
        self.assertEqual([c for c in session.calls if c[0] == "POST"], [])

    def test_spin_verified(self):
        balances = iter([2.2396, 4.5396])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/wheel":
                if method == "GET":
                    return FakeResponse(WHEEL_PAGE_POINTS)
                return FakeResponse("Congratulations! You won 2.30 sats")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, record = engine.run_wheel_once()
        self.assertEqual(outcome, "done")
        self.assertEqual(record["verification"], "VERIFIED")
        self.assertEqual(record["task"], "wheel")
        self.assertAlmostEqual(record["reported_reward"], 2.3)
        self.assertEqual(engine.total_verified_claims, 1)
        self.assertAlmostEqual(engine.total_verified_sats, 2.3)

    def test_spin_stale_first_balance_reread_verified(self):
        # v4.3.1: bacaan saldo pertama sesudah spin basi (tetap
        # 2.2396) — engine membaca ulang dari GET baru, bacaan segar
        # 4.5396 menunjukkan delta -> VERIFIED.
        balances = iter([2.2396, 2.2396, 4.5396])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/wheel":
                if method == "GET":
                    return FakeResponse(WHEEL_PAGE_POINTS)
                return FakeResponse("Congratulations! You won 2.30 sats")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, record = engine.run_wheel_once()
        self.assertEqual(outcome, "done")
        self.assertEqual(record["verification"], "VERIFIED")
        self.assertAlmostEqual(record["reported_reward"], 2.3)
        self.assertEqual(engine.total_verified_claims, 1)
        balance_calls = [c for c in session.calls
                         if c[1] == "https://satoshion.top/balance"]
        self.assertEqual(len(balance_calls), 3)  # sebelum + 2x sesudah

    def test_spin_all_balance_reads_stale_stays_unverified(self):
        # v4.3.1: semua bacaan tetap tanpa delta -> UNVERIFIED, bukan
        # VERIFIED palsu (1 sebelum + 1 sesudah + 2 baca-ulang).
        balances = iter([2.2396, 2.2396, 2.2396, 2.2396])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/wheel":
                if method == "GET":
                    return FakeResponse(WHEEL_PAGE_POINTS)
                return FakeResponse("Congratulations! You won 2.30 sats")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, record = engine.run_wheel_once()
        self.assertEqual(outcome, "done")
        self.assertEqual(record["verification"], "UNVERIFIED")
        self.assertEqual(engine.total_verified_claims, 0)
        balance_calls = [c for c in session.calls
                         if c[1] == "https://satoshion.top/balance"]
        self.assertEqual(len(balance_calls), 4)

    def test_try_again_is_zero_reward_not_income(self):
        balances = iter([2.2396, 2.2396])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/wheel":
                if method == "GET":
                    return FakeResponse(WHEEL_PAGE_POINTS)
                return FakeResponse("Try again — better luck next spin.")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, record = engine.run_wheel_once()
        self.assertEqual(outcome, "done")
        self.assertEqual(record["verification"], "ZERO_REWARD")
        self.assertEqual(engine.total_verified_claims, 0)
        self.assertEqual(engine.total_verified_sats, 0.0)

    def test_blocked_when_form_not_recognized_no_post(self):
        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/wheel":
                return FakeResponse("You have 3 points. <p>no form here</p>")
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, payload = engine.run_wheel_once()
        self.assertEqual(outcome, "blocked")
        self.assertEqual([c for c in session.calls if c[0] == "POST"], [])

    def test_spin_works_with_tailwind_script_on_page(self):
        # Regresi bug live 10:13 WIB: halaman /wheel diawali blok
        # <script>tailwind.config = {...}</script> — form spin yang benar
        # TETAP harus dikenali dan spin jalan.
        page = ('<html><head><title>Fortune Wheel</title><script>'
                'tailwind.config = { darkMode: \'class\', theme: '
                '{ fontFamily: { sans: [\'Instrument Sans\', '
                '\'sans-serif\'] }, extend: { colors: { brand: '
                '{ 50:\'#fff5e6\' } }, animation: { spin: \'spin 1s '
                'linear infinite\' } } } };'
                '</script></head><body>' + WHEEL_PAGE_POINTS + '</body></html>')
        balances = iter([2.2396, 4.5396])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/wheel":
                if method == "GET":
                    return FakeResponse(page)
                return FakeResponse("Congratulations! You won 2.30 sats")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, record = engine.run_wheel_once()
        self.assertEqual(outcome, "done")
        self.assertEqual(record["verification"], "VERIFIED")
        self.assertAlmostEqual(record["reported_reward"], 2.3)

    def test_blocked_when_no_form_js_button_only(self):
        # Cermin halaman live 10:13 WIB: ada script tailwind.config +
        # poin terbaca, tapi tombol spin digerakkan JS (tanpa <form>).
        # -> blocked, TANPA POST, dengan alasan yang spesifik.
        page = ('<html><head><title>Fortune Wheel</title><script>'
                'tailwind.config = { darkMode: \'class\', theme: '
                '{ fontFamily: { sans: [\'Instrument Sans\', '
                '\'sans-serif\'] } } };'
                '</script></head><body><p>You have 3 points.</p>'
                '<button onclick="spinWheel()">Spin</button>'
                '</body></html>')

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/wheel":
                return FakeResponse(page)
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, payload = engine.run_wheel_once()
        self.assertEqual(outcome, "blocked")
        self.assertIn("tidak punya <form>", payload)
        self.assertEqual([c for c in session.calls if c[0] == "POST"], [])


class TestHack(_HistoryTmpTestCase):
    def test_skip_on_cooldown_no_post(self):
        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/hack":
                return FakeResponse(
                    "BLOCK LOCKED. Next hack in 2:03:59. HACKS TODAY 387.")
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, payload = engine.run_hack_once()
        self.assertEqual(outcome, "skipped")
        self.assertEqual([c for c in session.calls if c[0] == "POST"], [])
        self.assertIsNotNone(engine.next_hack_at)
        # Panggilan kedua langsung skip dari guard memori (tanpa GET baru).
        calls_before = len(session.calls)
        outcome2, _ = engine.run_hack_once()
        self.assertEqual(outcome2, "skipped")
        self.assertEqual(len(session.calls), calls_before)

    def test_hack_done_verified(self):
        balances = iter([2.2396, 3.8896])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/hack":
                if method == "GET":
                    return FakeResponse(HACK_OPEN_PAGE)
                return FakeResponse("You hacked the block and took 1.65 sats!")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, record = engine.run_hack_once()
        self.assertEqual(outcome, "done")
        self.assertEqual(record["verification"], "VERIFIED")
        self.assertEqual(record["task"], "hack")
        self.assertAlmostEqual(record["reported_reward"], 1.65)
        self.assertEqual(engine.total_verified_claims, 1)

    def test_blocked_on_captcha(self):
        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/hack":
                if method == "GET":
                    return FakeResponse(HACK_OPEN_PAGE)
                return FakeResponse("Please solve the captcha to continue.")
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, payload = engine.run_hack_once()
        self.assertEqual(outcome, "blocked")
        self.assertIn("captcha", payload)


class TestFaucet(_HistoryTmpTestCase):
    def test_fetch_faucet_info_parses(self):
        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/dashboard":
                return FakeResponse(DASHBOARD_FAUCET)
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        kind, info = engine.client.fetch_faucet_info()
        self.assertEqual(kind, "ok")
        self.assertIsNotNone(info)
        self.assertEqual(info["timer_seconds"], 5)
        self.assertAlmostEqual(info["reward_sats"], 0.2628)
        self.assertEqual(info["ad_url"],
                         "https://satoshion.top/sponsor/abc123")
        self.assertEqual(info["claim_action"],
                         "https://satoshion.top/faucet/claim")
        self.assertEqual(info["claim_inputs"]["csrf_token"], "f-csrf")

    def test_claim_verified(self):
        balances = iter([2.2396, 2.5024])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/dashboard":
                return FakeResponse(DASHBOARD_FAUCET)
            if url == "https://satoshion.top/sponsor/abc123":
                return FakeResponse("<html>ad page</html>")
            if url == "https://satoshion.top/faucet/claim":
                return FakeResponse("Success! You claimed 0.2628 sats")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        engine._sleep_interruptible = lambda s: True  # lewati tunggu 7 dtk
        outcome, record = engine.run_faucet_once()
        self.assertEqual(outcome, "done")
        self.assertEqual(record["verification"], "VERIFIED")
        self.assertEqual(record["task"], "faucet")
        self.assertAlmostEqual(record["reported_reward"], 0.2628)
        self.assertEqual(engine.total_verified_claims, 1)

    def test_skip_when_already_claimed(self):
        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/dashboard":
                return FakeResponse(DASHBOARD_FAUCET)
            if url == "https://satoshion.top/sponsor/abc123":
                return FakeResponse("<html>ad page</html>")
            if url == "https://satoshion.top/faucet/claim":
                return FakeResponse(
                    "You have already claimed this faucet. Come back later.")
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        engine._sleep_interruptible = lambda s: True
        outcome, payload = engine.run_faucet_once()
        self.assertEqual(outcome, "skipped")
        # Skip tidak tercatat di history.
        self.assertEqual(len(engine.history), 0)

    def test_min_interval_skips_second_attempt(self):
        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/dashboard":
                return FakeResponse(DASHBOARD_FAUCET)
            if url == "https://satoshion.top/sponsor/abc123":
                return FakeResponse("<html>ad page</html>")
            if url == "https://satoshion.top/faucet/claim":
                return FakeResponse("Success! You claimed 0.2628 sats")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": 2.2396}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        engine._sleep_interruptible = lambda s: True
        outcome1, _ = engine.run_faucet_once()
        self.assertEqual(outcome1, "done")
        calls_after_first = len(session.calls)
        outcome2, _ = engine.run_faucet_once()
        self.assertEqual(outcome2, "skipped")
        self.assertEqual(len(session.calls), calls_after_first)

    def test_blocked_when_no_view_ad_link(self):
        no_ad = DASHBOARD_FAUCET.replace(
            '<a href="/sponsor/abc123">View Ad</a>', '')

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/dashboard":
                return FakeResponse(no_ad)
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, payload = engine.run_faucet_once()
        self.assertEqual(outcome, "blocked")

    def test_fetch_faucet_info_tolerates_split_timer(self):
        # Timer/reward terpecah tag HTML ("Timer :</span> 5 s") — pola
        # lama "Timer:" gagal di sini, pola baru harus tetap membaca.
        page = ('<html><body>Faucet — Main. Watch videos *auto*. '
                '<span>Timer</span><span>:</span> <span>5 s</span>, '
                '<span>Reward</span><span>:</span> '
                '<span>0.2628 sats</span>. '
                '<a href="/sponsor/abc123">View Ad</a>'
                '<form action="/faucet/claim" method="post">'
                '<input name="csrf_token" value="f-csrf">'
                '<input type="submit" name="claim" value="Claim Reward">'
                '</form></body></html>')

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/dashboard":
                return FakeResponse(page)
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        kind, info = engine.client.fetch_faucet_info()
        self.assertEqual(kind, "ok")
        self.assertEqual(info["timer_seconds"], 5)
        self.assertAlmostEqual(info["reward_sats"], 0.2628)

    def test_fetch_faucet_info_button_onclick_ad(self):
        # "View Ad" berupa <button onclick="window.open(...)">,
        # bukan link <a> — URL iklan tetap harus terbaca.
        page = DASHBOARD_FAUCET.replace(
            '<a href="/sponsor/abc123">View Ad</a>',
            '<button onclick="window.open(\'/sponsor/xyz\', '
            '\'_blank\')">View Ad</button>')

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/dashboard":
                return FakeResponse(page)
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        kind, info = engine.client.fetch_faucet_info()
        self.assertEqual(kind, "ok")
        self.assertEqual(info["ad_url"],
                         "https://satoshion.top/sponsor/xyz")

    def test_fetch_faucet_info_blocked_when_section_missing(self):
        # Dashboard tanpa section Faucet sama sekali (kemungkinan
        # dimuat via JS/AJAX) -> blocked dengan alasan spesifik.
        page = ('<html><body><h1>Dashboard</h1>'
                '<p>Balance: 5.4516 sats</p></body></html>')

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/dashboard":
                return FakeResponse(page)
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        kind, reason = engine.client.fetch_faucet_info()
        self.assertEqual(kind, "blocked")
        self.assertIn("Watch videos", reason)
        outcome, payload = engine.run_faucet_once()
        self.assertEqual(outcome, "blocked")
        self.assertEqual([c for c in session.calls if c[0] == "POST"], [])

    def test_fetch_faucet_info_blocked_when_timer_missing(self):
        # Section ada tapi angka timer tidak ada di HTML mentah
        # (kemungkinan di-render JS) -> blocked, alasan menyebut timer.
        page = DASHBOARD_FAUCET.replace("Timer: 5 s", "Timer: --")

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/dashboard":
                return FakeResponse(page)
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        kind, reason = engine.client.fetch_faucet_info()
        self.assertEqual(kind, "blocked")
        self.assertIn("timer", reason.lower())
        outcome, payload = engine.run_faucet_once()
        self.assertEqual(outcome, "blocked")
        self.assertEqual([c for c in session.calls if c[0] == "POST"], [])


class TestCheckin(_HistoryTmpTestCase):
    def test_checkin_verified(self):
        balances = iter([14.6916, 15.1216])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/checkin":
                return FakeResponse(CHECKIN_PAGE)
            if url == "https://satoshion.top/checkin/claim":
                return FakeResponse(
                    "Success! You checked in and earned 0.43 sats")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, record = engine.run_checkin_once()
        self.assertEqual(outcome, "done")
        self.assertEqual(record["verification"], "VERIFIED")
        self.assertEqual(record["task"], "checkin")
        self.assertAlmostEqual(record["reported_reward"], 0.43)
        self.assertEqual(engine.total_verified_claims, 1)
        self.assertIsNotNone(engine.last_checkin_date)

    def test_skip_when_already_checked_in_no_post(self):
        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/checkin":
                return FakeResponse(CHECKIN_DONE_PAGE)
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, payload = engine.run_checkin_once()
        self.assertEqual(outcome, "skipped")
        self.assertEqual([c for c in session.calls if c[0] == "POST"], [])
        self.assertIsNotNone(engine.last_checkin_date)

    def test_blocked_when_form_not_recognized_no_post(self):
        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/checkin":
                return FakeResponse(CHECKIN_NO_FORM_PAGE)
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, payload = engine.run_checkin_once()
        self.assertEqual(outcome, "blocked")
        self.assertEqual([c for c in session.calls if c[0] == "POST"], [])

    def test_second_attempt_same_day_skipped_without_http(self):
        balances = iter([14.6916, 15.1216])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/checkin":
                return FakeResponse(CHECKIN_PAGE)
            if url == "https://satoshion.top/checkin/claim":
                return FakeResponse(
                    "Success! You checked in and earned 0.43 sats")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome1, _ = engine.run_checkin_once()
        self.assertEqual(outcome1, "done")
        calls_after_first = len(session.calls)
        outcome2, _ = engine.run_checkin_once()
        self.assertEqual(outcome2, "skipped")
        self.assertEqual(len(session.calls), calls_after_first)


class TestMining(_HistoryTmpTestCase):
    def test_fetch_mining_info_parses(self):
        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/mining":
                return FakeResponse(MINING_PAGE_FORM)
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        info = engine.client.fetch_mining_info()
        self.assertIsNotNone(info)
        self.assertAlmostEqual(info["hashrate_h"], 16.1)
        self.assertAlmostEqual(info["speed_sats_24h"], 0.93)
        self.assertAlmostEqual(info["collected_all_time"], 0.0)
        self.assertIsNone(info["stored_sats"])
        self.assertEqual(info["collect"]["method"], "form")
        self.assertEqual(info["collect"]["form"]["inputs"]["csrf_token"],
                         "m-csrf")

    def test_collect_via_form_verified(self):
        balances = iter([14.6916, 14.9216])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/mining":
                return FakeResponse(MINING_PAGE_FORM)
            if url == "https://satoshion.top/mining/collect":
                return FakeResponse(
                    "Success! Collected 0.23 sats to your balance")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, record = engine.run_mining_collect_once()
        self.assertEqual(outcome, "done")
        self.assertEqual(record["verification"], "VERIFIED")
        self.assertEqual(record["task"], "mining")
        self.assertAlmostEqual(record["reported_reward"], 0.23)
        self.assertEqual(engine.total_verified_claims, 1)

    def test_collect_via_link_verified(self):
        balances = iter([14.6916, 14.8016])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/mining":
                return FakeResponse(MINING_PAGE_LINK)
            if url == "https://satoshion.top/mining/collect":
                return FakeResponse("Collected 0.11 sats to your balance")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, record = engine.run_mining_collect_once()
        self.assertEqual(outcome, "done")
        self.assertEqual(record["verification"], "VERIFIED")
        self.assertEqual(record["task"], "mining")
        self.assertAlmostEqual(record["reported_reward"], 0.11)

    def test_blocked_when_no_collect_mechanism_no_post(self):
        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/mining":
                return FakeResponse(MINING_PAGE_NOFORM)
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, payload = engine.run_mining_collect_once()
        self.assertEqual(outcome, "blocked")
        self.assertEqual([c for c in session.calls if c[0] == "POST"], [])

    def test_skip_when_interval_not_elapsed(self):
        balances = iter([14.6916, 14.9216])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/mining":
                return FakeResponse(MINING_PAGE_FORM)
            if url == "https://satoshion.top/mining/collect":
                return FakeResponse(
                    "Success! Collected 0.23 sats to your balance")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome1, _ = engine.run_mining_collect_once()
        self.assertEqual(outcome1, "done")
        calls_after_first = len(session.calls)
        outcome2, _ = engine.run_mining_collect_once()
        self.assertEqual(outcome2, "skipped")
        self.assertEqual(len(session.calls), calls_after_first)

    def test_zero_delta_is_unverified_not_income(self):
        # Respons collect tanpa angka + saldo tidak naik -> UNVERIFIED,
        # bukan pemasukan (aturan verifikasi delta yang sama).
        # 4 bacaan: sebelum + sesudah + 2x baca-ulang (v4.3.1) — semua
        # tetap tanpa delta, jadi tetap UNVERIFIED (bukan VERIFIED
        # palsu).
        balances = iter([14.6916, 14.6916, 14.6916, 14.6916])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/mining":
                return FakeResponse(MINING_PAGE_FORM)
            if url == "https://satoshion.top/mining/collect":
                return FakeResponse("Mining page reloaded.")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        outcome, record = engine.run_mining_collect_once()
        self.assertEqual(outcome, "done")
        self.assertEqual(record["verification"], "UNVERIFIED")
        self.assertEqual(engine.total_verified_claims, 0)
        self.assertEqual(engine.total_verified_sats, 0.0)


class TestExtraTasksIntegration(_HistoryTmpTestCase):
    def test_all_five_tasks_verified(self):
        balances = iter([2.2396, 3.0996, 3.0996, 4.7496, 4.7496, 5.0124,
                         5.0124, 5.4424, 5.4424, 5.6724])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/wheel":
                if method == "GET":
                    return FakeResponse(WHEEL_PAGE_POINTS)
                return FakeResponse("Congratulations! You won 0.86 sats")
            if url == "https://satoshion.top/hack":
                if method == "GET":
                    return FakeResponse(HACK_OPEN_PAGE)
                return FakeResponse("You hacked the block and took 1.65 sats!")
            if url == "https://satoshion.top/dashboard":
                return FakeResponse(DASHBOARD_FAUCET)
            if url == "https://satoshion.top/sponsor/abc123":
                return FakeResponse("<html>ad page</html>")
            if url == "https://satoshion.top/faucet/claim":
                return FakeResponse("Success! You claimed 0.2628 sats")
            if url == "https://satoshion.top/checkin":
                return FakeResponse(CHECKIN_PAGE)
            if url == "https://satoshion.top/checkin/claim":
                return FakeResponse(
                    "Success! You checked in and earned 0.43 sats")
            if url == "https://satoshion.top/mining":
                return FakeResponse(MINING_PAGE_FORM)
            if url == "https://satoshion.top/mining/collect":
                return FakeResponse(
                    "Success! Collected 0.23 sats to your balance")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        engine._sleep_interruptible = lambda s: True
        results = engine.run_extra_tasks_once()
        self.assertEqual([r[1] for r in results],
                         ["done", "done", "done", "done", "done"])
        self.assertEqual(engine.total_verified_claims, 5)
        self.assertAlmostEqual(engine.total_verified_sats,
                               0.86 + 1.65 + 0.2628 + 0.43 + 0.23)
        self.assertEqual(set(engine.last_extra),
                         {"wheel", "hack", "faucet", "checkin", "mining"})
        # Semua tercatat dengan field task masing-masing.
        self.assertEqual([h["task"] for h in engine.history],
                         ["wheel", "hack", "faucet", "checkin", "mining"])

    def test_extra_tasks_disabled_makes_no_http(self):
        orig = server.Config.extra_tasks
        server.Config.extra_tasks = False
        try:
            def handler(method, url, **kwargs):
                return FakeResponse("not found", 404)
            engine, session = _engine_with_client(handler)
            self.assertEqual(engine.run_extra_tasks_once(), [])
            self.assertEqual(session.calls, [])
        finally:
            server.Config.extra_tasks = orig

    def test_one_task_failing_does_not_stop_others(self):
        # Wheel crash (handler melempar) -> failed, Hack + Faucet +
        # Check-in + Mining tetap jalan.
        balances = iter([3.0996, 4.7496, 4.7496, 5.0124,
                         5.0124, 5.4424, 5.4424, 5.6724])

        def handler(method, url, **kwargs):
            if url == "https://satoshion.top/wheel":
                raise RuntimeError("jaringan putus")
            if url == "https://satoshion.top/hack":
                if method == "GET":
                    return FakeResponse(HACK_OPEN_PAGE)
                return FakeResponse("You hacked the block and took 1.65 sats!")
            if url == "https://satoshion.top/dashboard":
                return FakeResponse(DASHBOARD_FAUCET)
            if url == "https://satoshion.top/sponsor/abc123":
                return FakeResponse("<html>ad page</html>")
            if url == "https://satoshion.top/faucet/claim":
                return FakeResponse("Success! You claimed 0.2628 sats")
            if url == "https://satoshion.top/checkin":
                return FakeResponse(CHECKIN_PAGE)
            if url == "https://satoshion.top/checkin/claim":
                return FakeResponse(
                    "Success! You checked in and earned 0.43 sats")
            if url == "https://satoshion.top/mining":
                return FakeResponse(MINING_PAGE_FORM)
            if url == "https://satoshion.top/mining/collect":
                return FakeResponse(
                    "Success! Collected 0.23 sats to your balance")
            if url == "https://satoshion.top/balance":
                return FakeResponse(json.dumps({"balance": next(balances)}))
            return FakeResponse("not found", 404)
        engine, session = _engine_with_client(handler)
        engine._sleep_interruptible = lambda s: True
        results = engine.run_extra_tasks_once()
        self.assertEqual([r[1] for r in results],
                         ["failed", "done", "done", "done", "done"])
        self.assertEqual(engine.total_verified_claims, 4)


# ---------------------------------------------------------------------------
# STATUS_TOKEN (perlindungan endpoint untuk widget APK)
# ---------------------------------------------------------------------------


class TestStatusToken(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_history = server.HISTORY_FILE
        server.HISTORY_FILE = os.path.join(self._tmp.name, "history.json")
        self._orig_token = server.Config.status_token

    def tearDown(self):
        server.Config.status_token = self._orig_token
        server.HISTORY_FILE = self._orig_history
        self._tmp.cleanup()

    def test_public_when_token_empty(self):
        server.Config.status_token = ""
        client = server.app.test_client()
        self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(client.get("/status").status_code, 200)

    def test_401_without_token(self):
        server.Config.status_token = "tok-xyz"
        client = server.app.test_client()
        self.assertEqual(client.get("/").status_code, 401)
        self.assertEqual(client.get("/status").status_code, 401)
        self.assertEqual(client.get("/").get_json()["error"], "unauthorized")

    def test_200_with_header_or_query_token(self):
        server.Config.status_token = "tok-xyz"
        client = server.app.test_client()
        self.assertEqual(
            client.get("/", headers={"X-Status-Token": "tok-xyz"}).status_code,
            200)
        self.assertEqual(client.get("/?token=tok-xyz").status_code, 200)
        self.assertEqual(client.get("/status?token=tok-xyz").status_code, 200)
        self.assertEqual(
            client.get("/status", headers={"X-Status-Token": "tok-xyz"})
            .status_code, 200)

    def test_401_with_wrong_token(self):
        server.Config.status_token = "tok-xyz"
        client = server.app.test_client()
        self.assertEqual(
            client.get("/", headers={"X-Status-Token": "salah"}).status_code,
            401)
        self.assertEqual(client.get("/?token=salah").status_code, 401)


AVISO_HOME_PAGE = ('<html><body><a href="/logout">Выход</a>'
                   '<span id="new-money-ballans">12.34</span></body></html>')
AVISO_LOGIN_PAGE = ('<html><head><meta name="csrf-token" '
                    'content="csrf-123"></head><body>login</body></html>')
AVISO_SURF_PAGE = ('<html><body><a href="/logout">Выход</a>'
                   '<a class="start-surfing-btn" data-surfing-id="7" '
                   'data-hash="aabbcc" data-timer="5">Surf</a>'
                   '<a class="start-surfing-btn" data-surfing-id="8" '
                   'data-hash="ddeeff" data-timer="0">Surf</a></body></html>')
AVISO_YT_PAGE = ('<html><body><a href="/logout">Выход</a>'
                 "<script>var sid = 'sid123';</script>"
                 '<table id="ads-link-42"><tr><td>0.03'
                 '<span class="ruble-symbol"></span></td></tr></table>'
                 '</body></html>')
AVISO_YT_PAYLOAD = ('reportId: "7", hash: "deadbeef", timer: "5", '
                    'videoId: "vid1"')
AVISO_YT_CAPTCHA = ('<div class="g-recaptcha" '
                    'data-sitekey="sk-1"></div>'
                    "<script>var captchaId = 'cap-1';</script>")


class _FakeSolver:
    def solve_generic(self, method, sitekey, domain, emit):
        return "tok-abc"


class TestAvisoParsers(unittest.TestCase):
    def test_parse_surf_tasks(self):
        tasks = server.AvisoClient.parse_surf_tasks(AVISO_SURF_PAGE)
        self.assertEqual(len(tasks), 2)
        self.assertEqual(tasks[0], {"id": "7", "hash": "aabbcc",
                                    "timer": 5})
        self.assertEqual(tasks[1]["timer"], 0)  # timer hilang -> 0

    def test_parse_surf_tasks_empty(self):
        self.assertEqual(
            server.AvisoClient.parse_surf_tasks("<html>no buttons</html>"),
            [])

    def test_parse_yt_tasks(self):
        sid, tasks = server.AvisoClient.parse_yt_tasks(AVISO_YT_PAGE)
        self.assertEqual(sid, "sid123")
        self.assertEqual(tasks, [{"id": "42", "rew": "0.03"}])

    def test_parse_yt_payload(self):
        p = server.AvisoClient.parse_yt_payload(AVISO_YT_PAYLOAD)
        self.assertEqual(p, {"report_id": "7", "hash": "deadbeef",
                             "timer": 5, "video_id": "vid1"})

    def test_parse_yt_payload_none(self):
        self.assertIsNone(server.AvisoClient.parse_yt_payload("nope"))

    def test_detect_hcaptcha(self):
        self.assertEqual(
            server.AvisoClient.detect_captcha(AVISO_YT_CAPTCHA),
            ("hcaptcha", "sk-1", "cap-1"))

    def test_detect_turnstile(self):
        page = ('<div class="cf-turnstile" '
                'data-sitekey="sk-2"></div>')
        self.assertEqual(
            server.AvisoClient.detect_captcha(page),
            ("turnstile", "sk-2", None))

    def test_detect_captcha_none(self):
        self.assertIsNone(server.AvisoClient.detect_captcha("plain"))

    def test_parse_reward_bold(self):
        self.assertEqual(
            server.AvisoClient.parse_reward("Награда <b>0.05</b> руб"),
            0.05)

    def test_parse_reward_plain(self):
        self.assertEqual(
            server.AvisoClient.parse_reward("0.03 руб"), 0.03)
        self.assertIsNone(server.AvisoClient.parse_reward("no number"))

    def test_parse_rub(self):
        self.assertEqual(server.AvisoClient._parse_rub("12.34"), 12.34)
        self.assertEqual(server.AvisoClient._parse_rub("1 234,56 руб"),
                         1234.56)
        self.assertIsNone(server.AvisoClient._parse_rub("abc"))

    def test_fetch_balance(self):
        client = server.AvisoClient(None, lambda m: None)
        self.assertEqual(client.fetch_balance(AVISO_HOME_PAGE), 12.34)
        self.assertIsNone(client.fetch_balance("<html></html>"))

    def test_is_logged(self):
        self.assertTrue(server.AvisoClient.is_logged(AVISO_HOME_PAGE))
        self.assertFalse(server.AvisoClient.is_logged("<html></html>"))

    def test_fingerprint_body_matches_script(self):
        body = server.AvisoClient._fingerprint_body()
        self.assertEqual(body["murmur"],
                         "8f2b1c9d4e6a7b3c5d8e9f0a1b2c3d4e")
        self.assertEqual(body["timezone"], "Asia/Jakarta")
        self.assertIn("Adreno", body["gpu"])
        self.assertEqual(body["score"], "0.9")


class TestAvisoLogin(unittest.TestCase):
    def _client(self, handler):
        return server.AvisoClient(None, lambda m: None,
                                  session=FakeSession(handler))

    def test_login_ok_and_referral_visited(self):
        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/?r=cryptoretjeh":
                return FakeResponse("ref ok")
            if url == "https://aviso.bz/login":
                return FakeResponse(AVISO_LOGIN_PAGE)
            if url == "https://aviso.bz/ajax/log_reg.php":
                data = kwargs.get("data") or {}
                self.assertEqual(data["func"], "login")
                self.assertEqual(data["username"], "user1")
                self.assertEqual(data["csrf_token"], "csrf-123")
                self.assertEqual(data["murmur"],
                                 "8f2b1c9d4e6a7b3c5d8e9f0a1b2c3d4e")
                return FakeResponse(json.dumps({"status": True,
                                                "code": ""}))
            if url == "https://aviso.bz/":
                return FakeResponse(AVISO_HOME_PAGE)
            return FakeResponse("not found", 404)
        client = self._client(handler)
        self.assertTrue(client.visit_referral())
        kind, payload = client.ensure_login("user1", "pass1")
        self.assertEqual(kind, "ok")
        self.assertIn("/logout", payload)
        self.assertIn("https://aviso.bz/?r=cryptoretjeh",
                      [c[1] for c in
                       client.session.calls if c[0] == "GET"])

    def test_login_2fa_blocked(self):
        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/login":
                return FakeResponse(AVISO_LOGIN_PAGE)
            if url == "https://aviso.bz/ajax/log_reg.php":
                return FakeResponse(json.dumps(
                    {"status": True, "code": "func '2fa'"}))
            if url == "https://aviso.bz/":
                return FakeResponse(AVISO_HOME_PAGE)
            return FakeResponse("not found", 404)
        client = self._client(handler)
        kind, _ = client.login("user1", "pass1")
        self.assertEqual(kind, "2fa")

    def test_submit_2fa_ok(self):
        posted = {}

        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/ajax/log_reg.php":
                data = kwargs.get("data") or {}
                posted.update(data)
                self.assertEqual(data["func"], "2fa")
                self.assertEqual(data["code"], "123456")
                return FakeResponse(json.dumps({"status": True,
                                                "code": ""}))
            if url == "https://aviso.bz/":
                return FakeResponse(AVISO_HOME_PAGE)
            return FakeResponse("not found", 404)
        client = self._client(handler)
        kind, payload = client.submit_2fa("123456")
        self.assertEqual(kind, "ok")
        self.assertIn("/logout", payload)
        self.assertEqual(posted["func"], "2fa")

    def test_submit_2fa_wrong(self):
        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/ajax/log_reg.php":
                return FakeResponse(json.dumps(
                    {"status": False, "code": "Kode salah"}))
            return FakeResponse("not found", 404)
        client = self._client(handler)
        kind, msg = client.submit_2fa("000000")
        self.assertEqual(kind, "err")
        self.assertIn("Kode salah", msg)

    def test_login_failed_message(self):
        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/login":
                return FakeResponse(AVISO_LOGIN_PAGE)
            if url == "https://aviso.bz/ajax/log_reg.php":
                return FakeResponse(json.dumps(
                    {"status": False, "code": "Invalid password"}))
            return FakeResponse("not found", 404)
        client = self._client(handler)
        kind, msg = client.login("user1", "salah")
        self.assertEqual(kind, "err")
        self.assertIn("Invalid password", msg)

    def test_referral_failure_never_blocks_login(self):
        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/?r=cryptoretjeh":
                return FakeResponse("error", 500)
            if url == "https://aviso.bz/login":
                return FakeResponse(AVISO_LOGIN_PAGE)
            if url == "https://aviso.bz/ajax/log_reg.php":
                return FakeResponse(json.dumps({"status": True,
                                                "code": ""}))
            if url == "https://aviso.bz/":
                return FakeResponse(AVISO_HOME_PAGE)
            return FakeResponse("not found", 404)
        client = self._client(handler)
        self.assertFalse(client.visit_referral())
        kind, _ = client.ensure_login("user1", "pass1")
        self.assertEqual(kind, "ok")


class TestAvisoSurf(_HistoryTmpTestCase):
    def _engine(self, handler):
        engine = server.AvisoEngine()
        engine._sleep_interruptible = lambda s: True
        engine.client = server.AvisoClient(
            None, lambda m: None, session=FakeSession(handler))
        return engine

    def test_surf_verified(self):
        # Dua task di halaman: masing-masing baca saldo sebelum/sesudah.
        balances = iter(["12.34", "12.39", "12.39", "12.44"])

        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/tasks-surf":
                return FakeResponse(AVISO_SURF_PAGE)
            if url == "https://aviso.bz/ajax/earnings/ajax-serf.php":
                return FakeResponse(json.dumps({"success": True}))
            if url == "https://aviso.bz/ajax/earnings/serf_status.php":
                return FakeResponse(json.dumps(
                    {"success": True,
                     "message": "Награда <b>0.05</b> руб"}))
            if url == "https://aviso.bz/":
                return FakeResponse(
                    AVISO_HOME_PAGE.replace("12.34", next(balances)))
            return FakeResponse("not found", 404)
        engine = self._engine(handler)
        outcome, n = engine.run_surf_once("tab_x")
        self.assertEqual(outcome, "ok")
        self.assertEqual(n, 2)  # kedua task (timer 5 dan 0) diklaim
        self.assertEqual(engine.total_verified_claims, 2)
        self.assertAlmostEqual(engine.total_verified_rub, 0.10)

    def test_surf_stale_first_balance_reread_verified(self):
        # v4.3.1 — KASUS BUKTI live 8 Des 2026 14:52 WIB: klaim Surf
        # +0,031 RUB masuk di situs (saldo 2,09 -> 2,13) tapi bacaan
        # pertama server tetap 2,09. Engine membaca ulang dari GET
        # baru -> bacaan segar 2,13 -> VERIFIED.
        page = ('<html><body><a href="/logout">Выход</a>'
                '<a class="start-surfing-btn" data-surfing-id="7" '
                'data-hash="aabbcc" data-timer="5">Surf</a></body></html>')
        balances = iter(["2.09", "2.09", "2.13"])

        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/tasks-surf":
                return FakeResponse(page)
            if url == "https://aviso.bz/ajax/earnings/ajax-serf.php":
                return FakeResponse(json.dumps({"success": True}))
            if url == "https://aviso.bz/ajax/earnings/serf_status.php":
                return FakeResponse(json.dumps(
                    {"success": True,
                     "message": "Награда <b>0.031</b> руб"}))
            if url == "https://aviso.bz/":
                return FakeResponse(
                    AVISO_HOME_PAGE.replace("12.34", next(balances)))
            return FakeResponse("not found", 404)
        engine = self._engine(handler)
        outcome, n = engine.run_surf_once("tab_x")
        self.assertEqual(outcome, "ok")
        self.assertEqual(n, 1)
        self.assertEqual(engine.total_verified_claims, 1)
        self.assertAlmostEqual(engine.total_verified_rub, 0.031)
        self.assertEqual(engine.last_claim["verification"], "VERIFIED")
        home_calls = [c for c in engine.client.session.calls
                      if c[1] == "https://aviso.bz/"]
        self.assertEqual(len(home_calls), 3)  # sebelum + 2x sesudah

    def test_surf_all_balance_reads_stale_stays_unverified(self):
        # v4.3.1: semua bacaan tetap 2,09 (1 sebelum + 1 sesudah + 2
        # baca-ulang) -> UNVERIFIED, bukan VERIFIED palsu.
        page = ('<html><body><a href="/logout">Выход</a>'
                '<a class="start-surfing-btn" data-surfing-id="7" '
                'data-hash="aabbcc" data-timer="5">Surf</a></body></html>')
        balances = iter(["2.09", "2.09", "2.09", "2.09"])

        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/tasks-surf":
                return FakeResponse(page)
            if url == "https://aviso.bz/ajax/earnings/ajax-serf.php":
                return FakeResponse(json.dumps({"success": True}))
            if url == "https://aviso.bz/ajax/earnings/serf_status.php":
                return FakeResponse(json.dumps(
                    {"success": True,
                     "message": "Награда <b>0.031</b> руб"}))
            if url == "https://aviso.bz/":
                return FakeResponse(
                    AVISO_HOME_PAGE.replace("12.34", next(balances)))
            return FakeResponse("not found", 404)
        engine = self._engine(handler)
        outcome, n = engine.run_surf_once("tab_x")
        self.assertEqual(outcome, "ok")
        self.assertEqual(n, 1)
        self.assertEqual(engine.total_verified_claims, 0)
        self.assertEqual(engine.last_claim["verification"], "UNVERIFIED")
        home_calls = [c for c in engine.client.session.calls
                      if c[1] == "https://aviso.bz/"]
        self.assertEqual(len(home_calls), 4)

    def test_surf_too_early_retries_3x(self):
        calls = {"n": 0}
        page = ('<html><body><a href="/logout">Выход</a>'
                '<a class="start-surfing-btn" data-surfing-id="7" '
                'data-hash="aabbcc" data-timer="5">Surf</a></body></html>')
        balances = iter(["12.34", "12.39"])

        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/tasks-surf":
                return FakeResponse(page)
            if url == "https://aviso.bz/ajax/earnings/ajax-serf.php":
                return FakeResponse(json.dumps({"success": True}))
            if url == "https://aviso.bz/ajax/earnings/serf_status.php":
                calls["n"] += 1
                if calls["n"] < 3:
                    return FakeResponse(json.dumps(
                        {"success": False,
                         "message": "Задача не завершена"}))
                return FakeResponse(json.dumps(
                    {"success": True,
                     "message": "Награда <b>0.05</b> руб"}))
            if url == "https://aviso.bz/":
                return FakeResponse(
                    AVISO_HOME_PAGE.replace("12.34", next(balances)))
            return FakeResponse("not found", 404)
        engine = self._engine(handler)
        outcome, n = engine.run_surf_once("tab_x")
        self.assertEqual(outcome, "ok")
        self.assertEqual(calls["n"], 3)

    def test_surf_empty_no_post(self):
        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/tasks-surf":
                return FakeResponse(
                    '<html><a href="/logout">Выход</a></html>')
            return FakeResponse("not found", 404)
        engine = self._engine(handler)
        outcome, n = engine.run_surf_once("tab_x")
        self.assertEqual(outcome, "empty")
        self.assertEqual(
            [c for c in engine.client.session.calls if c[0] == "POST"], [])

    def test_surf_relog_when_logged_out(self):
        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/tasks-surf":
                return FakeResponse("<html>please login</html>")
            return FakeResponse("not found", 404)
        engine = self._engine(handler)
        outcome, _ = engine.run_surf_once("tab_x")
        self.assertEqual(outcome, "relog")


class TestAvisoYouTube(_HistoryTmpTestCase):
    def _engine(self, handler, solver=None):
        engine = server.AvisoEngine()
        engine._sleep_interruptible = lambda s: True
        engine.client = server.AvisoClient(
            solver, lambda m: None, session=FakeSession(handler))
        return engine

    def test_youtube_verified(self):
        balances = iter(["12.34", "12.37"])

        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/tasks-youtube":
                return FakeResponse(AVISO_YT_PAGE)
            if url.startswith(
                    "https://aviso.bz/go/create-task-view.php"):
                if "&yt_checked=1" in url:
                    return FakeResponse(AVISO_YT_PAYLOAD)
                return FakeResponse("view")
            if url == ("https://aviso.bz/ajax/earnings/"
                       "ajax-youtube-external.php"):
                return FakeResponse(json.dumps(
                    {"error": False,
                     "html": "Награда <b>0.03</b> руб"}))
            if url == "https://aviso.bz/":
                return FakeResponse(
                    AVISO_HOME_PAGE.replace("12.34", next(balances)))
            return FakeResponse("not found", 404)
        engine = self._engine(handler)
        outcome, n = engine.run_youtube_once("tab_x")
        self.assertEqual(outcome, "ok")
        self.assertEqual(n, 1)
        self.assertEqual(engine.total_verified_claims, 1)
        self.assertAlmostEqual(engine.total_verified_rub, 0.03)

    def test_youtube_captcha_skip_without_waryono_key(self):
        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/tasks-youtube":
                return FakeResponse(AVISO_YT_PAGE)
            if url.startswith(
                    "https://aviso.bz/go/create-task-view.php"):
                if "&yt_checked=1" in url:
                    return FakeResponse(AVISO_YT_CAPTCHA)
                return FakeResponse("view")
            if url == "https://aviso.bz/":
                return FakeResponse(AVISO_HOME_PAGE)
            return FakeResponse("not found", 404)
        engine = self._engine(handler, solver=None)
        outcome, n = engine.run_youtube_once("tab_x")
        self.assertEqual(outcome, "empty")
        self.assertEqual(engine.total_verified_claims, 0)
        # Tidak ada POST ke endpoint laporan — task dilewati, bukan ditebak.
        self.assertEqual(
            [c for c in engine.client.session.calls
             if "ajax-youtube-external" in c[1]], [])

    def test_youtube_hcaptcha_solved_then_verified(self):
        balances = iter(["12.34", "12.37"])
        views = {"n": 0}

        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/tasks-youtube":
                return FakeResponse(AVISO_YT_PAGE)
            if url.startswith(
                    "https://aviso.bz/go/create-task-view.php"):
                if "&yt_checked=1" in url:
                    views["n"] += 1
                    if views["n"] == 1:
                        return FakeResponse(AVISO_YT_CAPTCHA)
                    return FakeResponse(AVISO_YT_PAYLOAD)
                return FakeResponse("view")
            if url == "https://aviso.bz/ajax/captcha.php":
                payload = kwargs.get("json") or {}
                self.assertEqual(payload["token"], "tok-abc")
                self.assertEqual(payload["captcha_id"], "cap-1")
                return FakeResponse(json.dumps({"error": False}))
            if url == ("https://aviso.bz/ajax/earnings/"
                       "ajax-youtube-external.php"):
                return FakeResponse(json.dumps(
                    {"error": False,
                     "html": "Награда <b>0.03</b> руб"}))
            if url == "https://aviso.bz/":
                return FakeResponse(
                    AVISO_HOME_PAGE.replace("12.34", next(balances)))
            return FakeResponse("not found", 404)
        engine = self._engine(handler, solver=_FakeSolver())
        outcome, n = engine.run_youtube_once("tab_x")
        self.assertEqual(outcome, "ok")
        self.assertEqual(engine.total_verified_claims, 1)

    def test_youtube_empty_no_post(self):
        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/tasks-youtube":
                return FakeResponse(
                    '<html><a href="/logout">Выход</a></html>')
            return FakeResponse("not found", 404)
        engine = self._engine(handler)
        outcome, n = engine.run_youtube_once("tab_x")
        self.assertEqual(outcome, "empty")
        self.assertEqual(
            [c for c in engine.client.session.calls if c[0] == "POST"], [])


class TestAvisoEngineControl(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_history = server.HISTORY_FILE
        server.HISTORY_FILE = os.path.join(self._tmp.name, "history.json")
        self._orig_token = server.Config.status_token
        self._orig_user = server.Config.aviso_username
        self._orig_pass = server.Config.aviso_password
        self._orig_enabled = server.Config.aviso_enabled
        self._orig_engine = server.aviso_engine
        server.Config.status_token = ""
        server.Config.aviso_username = "user1"
        server.Config.aviso_password = "pass1"
        server.Config.aviso_enabled = False

    def tearDown(self):
        try:
            server.aviso_engine.request_stop()
        except Exception:
            pass
        server.aviso_engine = self._orig_engine
        server.Config.aviso_enabled = self._orig_enabled
        server.Config.aviso_password = self._orig_pass
        server.Config.aviso_username = self._orig_user
        server.Config.status_token = self._orig_token
        server.HISTORY_FILE = self._orig_history
        self._tmp.cleanup()

    def _stub_loop(self, eng):
        def loop():
            eng.running = True
            eng.stop_event.wait()
            eng.running = False
        eng.run_loop = loop

    def _wait(self, cond, timeout=3.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if cond():
                return True
            time.sleep(0.05)
        return cond()

    def test_default_stopped(self):
        # AVISO_ENABLED default 0 -> engine tidak jalan otomatis.
        eng = server.AvisoEngine()
        self.assertFalse(eng.enabled)
        self.assertFalse(eng.running)
        self.assertEqual(eng.phase, "stopped")

    def test_start_without_credentials_400(self):
        server.Config.aviso_username = ""
        server.Config.aviso_password = ""
        server.aviso_engine = server.AvisoEngine()
        client = server.app.test_client()
        r = client.post("/aviso/control",
                        json={"action": "start"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("AVISO_USERNAME", r.get_json()["message"])

    def test_start_stop_json(self):
        eng = server.AvisoEngine()
        self._stub_loop(eng)
        server.aviso_engine = eng
        client = server.app.test_client()
        r = client.post("/aviso/control", json={"action": "start"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self._wait(lambda: eng.running))
        snap = r.get_json()["aviso"]
        self.assertTrue(snap["enabled"])
        self.assertEqual(snap["username"], "us*****")
        r2 = client.post("/aviso/control", json={"action": "stop"})
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(self._wait(lambda: not eng.running))

    def test_invalid_action_400(self):
        client = server.app.test_client()
        r = client.post("/aviso/control", json={"action": "pause"})
        self.assertEqual(r.status_code, 400)

    def test_control_token_protection(self):
        server.Config.status_token = "tok-xyz"
        client = server.app.test_client()
        self.assertEqual(
            client.post("/aviso/control",
                        json={"action": "stop"}).status_code, 401)
        self.assertEqual(
            client.post("/aviso/control",
                        json={"action": "stop"},
                        headers={"X-Status-Token": "salah"})
            .status_code, 401)
        eng = server.AvisoEngine()
        self._stub_loop(eng)
        server.aviso_engine = eng
        r = client.post("/aviso/control", json={"action": "start"},
                        headers={"X-Status-Token": "tok-xyz"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self._wait(lambda: eng.running))
        client.post("/aviso/control", json={"action": "stop"},
                    headers={"X-Status-Token": "tok-xyz"})

    def test_form_post_redirects_to_status(self):
        eng = server.AvisoEngine()
        self._stub_loop(eng)
        server.aviso_engine = eng
        client = server.app.test_client()
        r = client.post("/aviso/control",
                        data={"action": "start"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/status"))
        self.assertTrue(self._wait(lambda: eng.running))
        r2 = client.post("/aviso/control", data={"action": "stop"})
        self.assertEqual(r2.status_code, 302)

    def test_health_json_has_aviso_and_version(self):
        client = server.app.test_client()
        data = client.get("/").get_json()
        self.assertEqual(data["version"], "4.5.19")
        self.assertIn("aviso", data)
        self.assertFalse(data["aviso"]["enabled"])
        self.assertEqual(data["aviso"]["status"], "stopped")
        # Alur Satoshion tidak berubah: field lama tetap ada.
        self.assertIn("balance_sats", data)
        self.assertIn("total_verified_claims", data)

    def test_combined_health_degraded_when_aviso_blocked(self):
        eng = server.AvisoEngine()
        server.aviso_engine = eng
        eng._set_last_task("surf", "blocked",
                           "Surf: halaman tidak dikenali")
        client = server.app.test_client()
        try:
            data = client.get("/").get_json()
            self.assertEqual(data["health"], "degraded")
            tasks = [i["task"] for i in data["issues"]]
            self.assertIn("aviso-surf", tasks)
            html = client.get("/status").data.decode()
            self.assertIn("ADA MASALAH", html)
            self.assertIn("Aviso Surf", html)
            self.assertIn("START AVISO", html)
            self.assertIn("STOP AVISO", html)
        finally:
            eng.last_tasks = {}

    def test_status_page_shows_aviso_card(self):
        client = server.app.test_client()
        html = client.get("/status").data.decode()
        self.assertIn("ENGINE AVISO", html)
        self.assertIn("START AVISO", html)


class TestAvisoPin(unittest.TestCase):
    """v4.1: login kena PIN -> waiting_for_pin, PIN dikirim lewat
    /aviso/control (JSON/form) atau formulir /status. PIN tidak
    pernah muncul di log/JSON. Kode dummy "123456" hanya untuk test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_history = server.HISTORY_FILE
        server.HISTORY_FILE = os.path.join(self._tmp.name, "history.json")
        self._orig_token = server.Config.status_token
        self._orig_user = server.Config.aviso_username
        self._orig_pass = server.Config.aviso_password
        self._orig_enabled = server.Config.aviso_enabled
        self._orig_waryono = server.Config.waryono_key
        self._orig_engine = server.aviso_engine
        server.Config.status_token = ""
        server.Config.aviso_username = "user1"
        server.Config.aviso_password = "pass1"
        server.Config.aviso_enabled = False
        server.Config.waryono_key = ""
        self._engines = []
        self._patcher = None

    def tearDown(self):
        for eng in self._engines:
            try:
                eng.request_stop()
            except Exception:
                pass
            t = getattr(eng, "thread", None)
            if t is not None:
                t.join(timeout=3)
        if self._patcher is not None:
            try:
                self._patcher.stop()
            except Exception:
                pass
        server.aviso_engine = self._orig_engine
        server.Config.waryono_key = self._orig_waryono
        server.Config.aviso_enabled = self._orig_enabled
        server.Config.aviso_password = self._orig_pass
        server.Config.aviso_username = self._orig_user
        server.Config.status_token = self._orig_token
        server.HISTORY_FILE = self._orig_history
        self._tmp.cleanup()

    def _wait(self, cond, timeout=5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if cond():
                return True
            time.sleep(0.05)
        return cond()

    def _handler_factory(self):
        """Fake Aviso: login pertama kena 2fa; func=2fa benar
        ("123456") -> sesi terbentuk; salah -> "Kode salah"."""
        state = {"authed": False}

        def handler(method, url, **kwargs):
            if url == "https://aviso.bz/?r=cryptoretjeh":
                return FakeResponse("ref ok")
            if url == "https://aviso.bz/login":
                return FakeResponse(AVISO_LOGIN_PAGE)
            if url == "https://aviso.bz/ajax/log_reg.php":
                data = kwargs.get("data") or {}
                if data.get("func") == "login":
                    return FakeResponse(json.dumps(
                        {"status": True, "code": "func '2fa'"}))
                if data.get("func") == "2fa":
                    if data.get("code") == "123456":
                        state["authed"] = True
                        return FakeResponse(json.dumps(
                            {"status": True, "code": ""}))
                    return FakeResponse(json.dumps(
                        {"status": False, "code": "Kode salah"}))
                return FakeResponse("not found", 404)
            if url == "https://aviso.bz/":
                if state["authed"]:
                    return FakeResponse(AVISO_HOME_PAGE)
                return FakeResponse("<html>silakan login</html>")
            if url == "https://aviso.bz/tasks-surf":
                return FakeResponse('<html><a href="/logout">Выход</a></html>')
            if url == "https://aviso.bz/tasks-youtube":
                return FakeResponse('<html><a href="/logout">Выход</a></html>')
            return FakeResponse("not found", 404)

        return state, handler

    def _start_engine(self):
        """Jalankan run_loop ASLI dengan HTTP fake. Patch
        requests.Session selama test supaya client engine memakai
        FakeSession."""
        _, handler = self._handler_factory()
        self._patcher = mock.patch.object(
            server.requests, "Session",
            return_value=FakeSession(handler))
        self._patcher.start()
        eng = server.AvisoEngine()
        eng._sleep_interruptible = lambda s: True
        self._engines.append(eng)
        t = threading.Thread(target=eng.run_loop, daemon=True)
        eng.thread = t
        t.start()
        self.assertTrue(
            self._wait(lambda: eng.phase == "waiting_for_pin"),
            "engine tidak masuk waiting_for_pin")
        return eng

    def test_engine_waits_for_pin(self):
        eng = self._start_engine()
        self.assertEqual(eng.phase, "waiting_for_pin")
        self.assertTrue(eng.thread.is_alive())
        snap = eng.snapshot()
        self.assertEqual(snap["status"], "waiting_for_pin")
        self.assertEqual(snap["health"], "degraded")
        issues = [i for i in snap["issues"]
                  if i["task"] == "aviso-login"]
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["outcome"], "waiting_for_pin")
        # Tanpa PIN, engine tetap menunggu (tidak spam login):
        # tidak ada POST login kedua setelah masuk waiting_for_pin.
        posts = [c for c in eng.client.session.calls
                 if c[0] == "POST"]
        self.assertEqual(len(posts), 1)  # hanya POST login pertama

    def test_pin_correct_continues_login(self):
        eng = self._start_engine()
        ok, msg = eng.request_pin("123456")
        self.assertTrue(ok)
        self.assertIn("diterima", msg)
        self.assertTrue(
            self._wait(lambda: eng.phase == "running"),
            "engine tidak lanjut setelah PIN benar")
        self.assertEqual(eng.balance, 12.34)
        self.assertIsNone(eng.pin_error)

    def test_pin_wrong_stays_waiting_and_code_never_logged(self):
        eng = self._start_engine()
        ok, msg = eng.request_pin("000000")
        self.assertFalse(ok)
        self.assertIn("ditolak", msg)
        self.assertEqual(eng.phase, "waiting_for_pin")
        self.assertTrue(eng.thread.is_alive())
        self.assertEqual(eng.pin_error, "Kode salah")
        # PIN salah TIDAK PERNAH muncul di log/JSON.
        blob = json.dumps(eng.snapshot()) + "\n".join(eng.log_lines)
        self.assertNotIn("000000", blob)
        # PIN benar setelahnya tetap bisa.
        ok2, _ = eng.request_pin("123456")
        self.assertTrue(ok2)
        self.assertTrue(self._wait(lambda: eng.phase == "running"))

    def test_pin_control_json_and_form(self):
        eng = self._start_engine()
        server.aviso_engine = eng
        client = server.app.test_client()
        # Form POST dengan PIN salah -> redirect 302, error tampil
        # di /status (bukan 400 — form selalu redirect).
        r = client.post("/aviso/control",
                        data={"action": "pin", "code": "000000"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/status"))
        html = client.get("/status").data.decode()
        self.assertIn("KIRIM PIN", html)
        self.assertIn("Kode PIN ditolak", html)
        self.assertEqual(eng.phase, "waiting_for_pin")
        # JSON POST dengan PIN benar -> 200.
        r2 = client.post("/aviso/control",
                         json={"action": "pin", "code": "123456"})
        self.assertEqual(r2.status_code, 200)
        self.assertIn("diterima", r2.get_json()["message"])
        self.assertTrue(self._wait(lambda: eng.phase == "running"))
        # PIN tidak muncul di respons JSON.
        self.assertNotIn("123456", r2.get_data(as_text=True))

    def test_pin_control_token_protection(self):
        server.Config.status_token = "tok-xyz"
        client = server.app.test_client()
        self.assertEqual(
            client.post("/aviso/control",
                        json={"action": "pin", "code": "123456"})
            .status_code, 401)
        self.assertEqual(
            client.post("/aviso/control",
                        json={"action": "pin", "code": "123456"},
                        headers={"X-Status-Token": "salah"})
            .status_code, 401)
        eng = self._start_engine()
        server.aviso_engine = eng
        r = client.post("/aviso/control",
                        json={"action": "pin", "code": "123456"},
                        headers={"X-Status-Token": "tok-xyz"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self._wait(lambda: eng.phase == "running"))

    def test_pin_when_not_waiting_400(self):
        client = server.app.test_client()
        r = client.post("/aviso/control",
                        json={"action": "pin", "code": "123456"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("tidak sedang menunggu", r.get_json()["message"])

    def test_pin_empty_code_400(self):
        eng = self._start_engine()
        server.aviso_engine = eng
        client = server.app.test_client()
        r = client.post("/aviso/control",
                        json={"action": "pin", "code": "   "})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(eng.phase, "waiting_for_pin")

    def test_status_page_shows_pin_form_when_waiting(self):
        eng = self._start_engine()
        server.aviso_engine = eng
        client = server.app.test_client()
        html = client.get("/status").data.decode()
        self.assertIn("WAITING_FOR_PIN", html)
        self.assertIn("KIRIM PIN", html)
        self.assertIn("Kode PIN dari email", html)
        self.assertIn("ADA MASALAH", html)
        data = client.get("/").get_json()
        self.assertEqual(data["health"], "degraded")
        self.assertEqual(data["aviso"]["status"], "waiting_for_pin")


# ---------------------------------------------------------------------------
# Kronaz (v4.2) — engine ketiga (kronaz.com, Crane + bonus harian, RUB)
# ---------------------------------------------------------------------------

KRONAZ_USER = {"id": 7, "login": "kronazuser", "balance": 12345,
               "experience": {"level": 3}}


def _kronaz_crane_state(now_ms, next_at_ms, last_id=101, reward=2500,
                        rescued=1, land_ms=None, access_completed=3,
                        access_required=3):
    return {
        "last": {"id": last_id, "reward": reward, "rescued": rescued,
                 "next_at": next_at_ms,
                 "flight": json.dumps(
                     {"land": now_ms if land_ms is None else land_ms})},
        "now": now_ms, "level": 3, "levelBonuses": [0, 5, 10],
        "access": {"required": access_required,
                   "completed": access_completed},
    }


class TestKronazParsers(unittest.TestCase):
    def test_balance_kopeck_to_rub(self):
        self.assertEqual(
            server.KronazClient.balance_rub({"balance": 12345}), 123.45)
        self.assertEqual(
            server.KronazClient.balance_rub({"balance": "12345"}), 123.45)
        self.assertIsNone(server.KronazClient.balance_rub({}))
        self.assertIsNone(server.KronazClient.balance_rub(None))

    def test_micro_to_rub_decimal(self):
        # Reward Crane mikro-RUB: desimal jangan pernah di-cast int.
        self.assertEqual(server.KronazClient.micro_to_rub(2500), 0.0025)
        self.assertEqual(server.KronazClient.micro_to_rub("1000000"), 1.0)
        self.assertEqual(server.KronazClient.micro_to_rub(70), 0.00007)
        self.assertIsNone(server.KronazClient.micro_to_rub(None))

    def test_cooldown_s(self):
        now_ms = int(time.time() * 1000)
        state = _kronaz_crane_state(now_ms, now_ms + 45000)
        self.assertEqual(server.KronazClient.cooldown_s(state), 45.0)
        state2 = _kronaz_crane_state(now_ms, now_ms - 60000)
        self.assertEqual(server.KronazClient.cooldown_s(state2), 0.0)
        self.assertEqual(server.KronazClient.cooldown_s({}), 0.0)

    def test_claimed_state_flight_string(self):
        now_ms = int(time.time() * 1000)
        state = _kronaz_crane_state(now_ms, now_ms + 120000, last_id=55)
        st = server.KronazClient.claimed_state(state, 55)
        self.assertIsNotNone(st)
        self.assertEqual(st["reward_rub"], 0.0025)
        self.assertEqual(st["rescued"], 1)
        self.assertEqual(st["land"], now_ms)
        self.assertEqual(st["now"], now_ms)

    def test_claimed_state_flight_dict(self):
        now_ms = int(time.time() * 1000)
        state = _kronaz_crane_state(now_ms, now_ms + 120000, last_id=55)
        state["last"]["flight"] = {"land": now_ms}
        st = server.KronazClient.claimed_state(state, 55)
        self.assertEqual(st["land"], now_ms)

    def test_claimed_state_wrong_id_none(self):
        now_ms = int(time.time() * 1000)
        state = _kronaz_crane_state(now_ms, now_ms + 120000, last_id=55)
        self.assertIsNone(server.KronazClient.claimed_state(state, 99))
        self.assertIsNone(server.KronazClient.claimed_state({}, 55))

    def test_fall_wait_s(self):
        now_ms = int(time.time() * 1000)
        claim = {"flight": json.dumps({"land": now_ms + 3000})}
        self.assertAlmostEqual(
            server.KronazClient.fall_wait_s(claim, now_ms), 3.0, places=1)
        self.assertEqual(server.KronazClient.fall_wait_s({}), 2.0)
        # Land jauh di masa depan -> dibatasi 300 detik (pengaman).
        claim_far = {"flight": json.dumps({"land": now_ms + 3600_000})}
        self.assertEqual(
            server.KronazClient.fall_wait_s(claim_far, now_ms), 300.0)

    def test_level_bonus_pct(self):
        now_ms = int(time.time() * 1000)
        state = _kronaz_crane_state(now_ms, now_ms)
        self.assertEqual(server.KronazClient.level_bonus_pct(state), 10)
        state["level"] = 99
        self.assertEqual(server.KronazClient.level_bonus_pct(state), 0)
        self.assertEqual(server.KronazClient.level_bonus_pct({}), 0)

    def test_is_session_dead(self):
        self.assertTrue(server.KronazClient.is_session_dead({"_code": 401}))
        self.assertTrue(server.KronazClient.is_session_dead(
            {"error": "Unauthorized"}))
        self.assertTrue(server.KronazClient.is_session_dead(
            {"error": "session expired"}))
        self.assertFalse(server.KronazClient.is_session_dead(
            {"error": "busy"}))
        self.assertFalse(server.KronazClient.is_session_dead({"ok": True}))

    def test_challenge_detectors(self):
        self.assertTrue(server.KronazClient._looks_like_captcha(
            "captcha required"))
        self.assertTrue(server.KronazClient._looks_like_captcha(
            "пройдите капчу"))
        self.assertFalse(server.KronazClient._looks_like_captcha(
            "busy, try later"))
        self.assertTrue(server.KronazClient._looks_like_pin(
            "2fa required"))
        self.assertTrue(server.KronazClient._looks_like_pin(
            "введите код подтверждения"))
        self.assertFalse(server.KronazClient._looks_like_pin(
            "wrong password"))


class TestKronazClient(unittest.TestCase):
    def _client(self, handler):
        return server.KronazClient(lambda m: None,
                                   session=FakeSession(handler))

    def test_login_ok_and_referral_visited(self):
        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/?ref=13859":
                return FakeResponse("ref ok")
            if url == "https://kronaz.com/api/me":
                return FakeResponse(json.dumps({"user": KRONAZ_USER}))
            return FakeResponse("not found", 404)

        client = self._client(handler)
        kind, user = client.ensure_login("kronaz@example.com", "pw")
        self.assertEqual(kind, "ok")
        self.assertEqual(user["login"], "kronazuser")
        # ensure_login memakai sesi hidup -> TIDAK POST /api/auth/login.
        posts = [c for c in client.session.calls if c[0] == "POST"]
        self.assertEqual(posts, [])

    def test_login_via_auth_endpoint_and_referral_first(self):
        seen = []

        def handler(method, url, **kwargs):
            seen.append(url)
            if url == "https://kronaz.com/?ref=13859":
                return FakeResponse("ref ok")
            if url == "https://kronaz.com/api/me":
                return FakeResponse('{"error":"Unauthorized"}', 401)
            if url == "https://kronaz.com/api/auth/login":
                data = kwargs.get("json") or {}
                self.assertEqual(data.get("identifier"),
                                 "kronaz@example.com")
                return FakeResponse(json.dumps({"user": KRONAZ_USER}))
            return FakeResponse("not found", 404)

        client = self._client(handler)
        kind, user = client.ensure_login("kronaz@example.com", "pw")
        self.assertEqual(kind, "ok")
        # Referral dikunjungi SEBELUM login (urutan panggilan).
        self.assertLess(seen.index("https://kronaz.com/?ref=13859"),
                        seen.index("https://kronaz.com/api/auth/login"))

    def test_login_failed_message(self):
        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/?ref=13859":
                return FakeResponse("ref ok")
            if url == "https://kronaz.com/api/me":
                return FakeResponse('{"error":"Unauthorized"}', 401)
            if url == "https://kronaz.com/api/auth/login":
                return FakeResponse(
                    json.dumps({"error": "Неверные данные"}))
            return FakeResponse("not found", 404)

        kind, msg = self._client(handler).login("kronaz@example.com", "x")
        self.assertEqual(kind, "err")
        self.assertIn("Неверные данные", msg)

    def test_login_pin_detected(self):
        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/?ref=13859":
                return FakeResponse("ref ok")
            if url == "https://kronaz.com/api/me":
                return FakeResponse('{"error":"Unauthorized"}', 401)
            if url == "https://kronaz.com/api/auth/login":
                return FakeResponse(json.dumps({"error": "2fa required"}))
            return FakeResponse("not found", 404)

        kind, payload = self._client(handler).login("k@example.com", "x")
        self.assertEqual(kind, "pin")
        self.assertIsNone(payload)

    def test_login_captcha_detected(self):
        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/?ref=13859":
                return FakeResponse("ref ok")
            if url == "https://kronaz.com/api/me":
                return FakeResponse('{"error":"Unauthorized"}', 401)
            if url == "https://kronaz.com/api/auth/login":
                return FakeResponse(
                    json.dumps({"error": "captcha required"}))
            return FakeResponse("not found", 404)

        kind, msg = self._client(handler).login("k@example.com", "x")
        self.assertEqual(kind, "captcha")
        self.assertIn("captcha", msg.lower())

    def test_referral_failure_never_blocks_login(self):
        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/?ref=13859":
                return FakeResponse("nope", 500)
            if url == "https://kronaz.com/api/me":
                return FakeResponse('{"error":"Unauthorized"}', 401)
            if url == "https://kronaz.com/api/auth/login":
                return FakeResponse(json.dumps({"user": KRONAZ_USER}))
            return FakeResponse("not found", 404)

        kind, _ = self._client(handler).login("k@example.com", "pw")
        self.assertEqual(kind, "ok")

    def test_daily_bonus_ok_and_relog(self):
        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/api/experience/daily":
                return FakeResponse(json.dumps({"ok": True}))
            return FakeResponse("not found", 404)

        kind, detail = self._client(handler).daily_bonus()
        self.assertEqual(kind, "ok")
        self.assertIn("diklaim", detail)

        def handler401(method, url, **kwargs):
            if url == "https://kronaz.com/api/experience/daily":
                return FakeResponse('{"error":"Unauthorized"}', 401)
            return FakeResponse("not found", 404)

        kind2, _ = self._client(handler401).daily_bonus()
        self.assertEqual(kind2, "relog")


class TestKronazCrane(unittest.TestCase):
    """Satu ronde Crane penuh (mock Kronaz): claim -> tunggu jatuh ->
    finish -> verifikasi delta saldo."""

    def _engine(self, handler):
        eng = server.KronazEngine()
        eng.client = server.KronazClient(lambda m: None,
                                         session=FakeSession(handler))
        eng._sleep_interruptible = lambda s: True
        # Keep-alive ikut di-mock: kalau tidak, _sleep_with_keepalive
        # busy-loop memanggil me() ribuan kali (sleep mock instan,
        # waktu tidak maju) dan merusak urutan bacaan saldo fixture.
        eng._sleep_with_keepalive = lambda s: True
        return eng

    def _flow_handler(self, balance_after=10250, finish_texts=("OK",),
                      claim_error=False, prepare=None):
        now_ms = int(time.time() * 1000)
        state = {"me_calls": 0, "finish_calls": 0}

        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/api/me":
                state["me_calls"] += 1
                bal = 10000 if state["me_calls"] == 1 else balance_after
                return FakeResponse(json.dumps(
                    {"user": dict(KRONAZ_USER, balance=bal)}))
            if url == "https://kronaz.com/api/crane":
                if method == "GET":
                    # GET pertama: state awal (tanpa cooldown);
                    # GET berikut: hasil klaim (last.id == 55).
                    state["crane_gets"] = state.get("crane_gets", 0) + 1
                    if state["crane_gets"] == 1:
                        return FakeResponse(json.dumps(
                            _kronaz_crane_state(now_ms, now_ms - 60000)))
                    return FakeResponse(json.dumps(
                        _kronaz_crane_state(now_ms, now_ms + 120000,
                                            last_id=55)))
                return FakeResponse("not found", 404)
            if url == "https://kronaz.com/api/crane/prepare":
                # Default: tidak butuh captcha (claim langsung).
                return FakeResponse(json.dumps(
                    prepare if prepare is not None
                    else {"required": False}))
            if url == "https://kronaz.com/api/crane/captcha/verify":
                return FakeResponse(json.dumps({"ok": True}))
            if url == "https://kronaz.com/api/crane/claim":
                if claim_error:
                    return FakeResponse(
                        json.dumps({"error": "busy"}))
                state["claimed"] = True
                return FakeResponse(json.dumps(
                    {"claim": {"id": 55, "reward": 2500,
                               "flight": json.dumps({"land": now_ms})},
                     "now": now_ms}))
            if url == "https://kronaz.com/api/crane/finish":
                idx = min(state["finish_calls"], len(finish_texts) - 1)
                state["finish_calls"] += 1
                return FakeResponse(finish_texts[idx])
            return FakeResponse("not found", 404)

        return handler

    def test_crane_verified(self):
        eng = self._engine(self._flow_handler())
        outcome, wait = eng.run_crane_once()
        self.assertEqual(outcome, "ok")
        # Jeda pasca-ronde = cooldown segar (120 dtk) + acak 13-18.
        self.assertGreaterEqual(wait, 133)
        self.assertLessEqual(wait, 138)
        self.assertEqual(eng.total_verified_claims, 1)
        self.assertAlmostEqual(eng.total_verified_rub, 0.0025)
        self.assertEqual(eng.balance, 102.5)
        rec = eng.last_claim
        self.assertEqual(rec["verification"], "VERIFIED")
        self.assertEqual(rec["task"], "kronaz-crane")

    def test_crane_finish_still_falling_retries(self):
        eng = self._engine(self._flow_handler(
            finish_texts=("ещё продолжается", "Падение", "OK")))
        outcome, _ = eng.run_crane_once()
        self.assertEqual(outcome, "ok")
        finishes = [c for c in eng.client.session.calls
                    if c[1].endswith("/api/crane/finish")]
        self.assertEqual(len(finishes), 3)

    def test_crane_unverified_when_delta_short(self):
        # Saldo tidak naik walau klaim "selesai" -> UNVERIFIED, bukan
        # pemasukan (aturan verifikasi yang sama seperti Aviso).
        eng = self._engine(self._flow_handler(balance_after=10000))
        outcome, _ = eng.run_crane_once()
        self.assertEqual(outcome, "failed")
        self.assertEqual(eng.total_verified_claims, 0)
        self.assertEqual(eng.last_claim["verification"], "UNVERIFIED")

    def test_crane_claim_fails_6x_no_finish(self):
        eng = self._engine(self._flow_handler(claim_error=True))
        outcome, wait = eng.run_crane_once()
        # Claim gagal 6x -> ("wait", cooldown segar) seperti script
        # (bukan "failed": ini jeda cooldown, bukan kegagalan hitung).
        self.assertEqual(outcome, "wait")
        self.assertGreaterEqual(wait, 20.0)
        claims = [c for c in eng.client.session.calls
                  if c[1].endswith("/api/crane/claim")]
        self.assertEqual(len(claims), 6)
        finishes = [c for c in eng.client.session.calls
                    if c[1].endswith("/api/crane/finish")]
        self.assertEqual(finishes, [])

    def test_crane_relog_when_session_dead(self):
        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/api/crane":
                return FakeResponse('{"error":"Unauthorized"}', 401)
            return FakeResponse("not found", 404)

        eng = self._engine(handler)
        self.assertEqual(eng.run_crane_once(), ("relog", 0))

    def test_crane_cooldown_waited_then_claims(self):
        now_ms = int(time.time() * 1000)
        sleeps = []
        me_calls = {"n": 0}

        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/api/me":
                me_calls["n"] += 1
                bal = 10000 if me_calls["n"] == 1 else 10250
                return FakeResponse(json.dumps(
                    {"user": dict(KRONAZ_USER, balance=bal)}))
            if url == "https://kronaz.com/api/crane" and method == "GET":
                return FakeResponse(json.dumps(
                    _kronaz_crane_state(now_ms, now_ms + 45000,
                                        last_id=55)))
            if url == "https://kronaz.com/api/crane/claim":
                return FakeResponse(json.dumps(
                    {"claim": {"id": 55, "reward": 2500,
                               "flight": json.dumps({"land": now_ms})},
                     "now": now_ms}))
            if url == "https://kronaz.com/api/crane/finish":
                return FakeResponse("OK")
            return FakeResponse("not found", 404)

        eng = self._engine(handler)
        eng._sleep_interruptible = lambda s: sleeps.append(s) or True
        # Cooldown + fall wait lewat _sleep_with_keepalive: mock
        # pencatat (bukan True polos) supaya sleeps terisi.
        eng._sleep_with_keepalive = lambda s: sleeps.append(s) or True
        outcome, wait = eng.run_crane_once()
        self.assertEqual(outcome, "ok")
        # Jeda pasca-ronde = cooldown segar (45 dtk) + acak 13-18.
        self.assertGreaterEqual(wait, 58)
        self.assertLessEqual(wait, 63)
        # Cooldown 45 detik benar-benar ditunggu (bukan dilewati).
        self.assertTrue(any(s >= 45.0 for s in sleeps),
                        f"cooldown tidak ditunggu: {sleeps}")


class TestKronazCranePrepare(unittest.TestCase):
    """v4.2 (alur frontend): prepare -> solve Turnstile -> verify ->
    claim {captcha:{id}} -> finish -> verifikasi v2 (id + reward)."""

    def _engine(self, handler):
        eng = server.KronazEngine()
        eng.client = server.KronazClient(lambda m: None,
                                         session=FakeSession(handler))
        eng._sleep_interruptible = lambda s: True
        eng._sleep_with_keepalive = lambda s: True
        return eng

    def _base_handler(self, prepare, verify_status=200,
                      verify_body=None, claim_captures=None):
        """Fake Crane lengkap dengan prepare + verify. claim_captures
        (list) menampung body JSON tiap POST claim untuk diperiksa."""
        now_ms = int(time.time() * 1000)
        state = {"me_calls": 0, "crane_gets": 0}

        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/api/me":
                state["me_calls"] += 1
                bal = 10000 if state["me_calls"] == 1 else 10250
                return FakeResponse(json.dumps(
                    {"user": dict(KRONAZ_USER, balance=bal)}))
            if url == "https://kronaz.com/api/crane" and method == "GET":
                state["crane_gets"] += 1
                if state["crane_gets"] == 1:
                    return FakeResponse(json.dumps(
                        _kronaz_crane_state(now_ms, now_ms - 60000)))
                return FakeResponse(json.dumps(
                    _kronaz_crane_state(now_ms, now_ms + 120000,
                                        last_id=55)))
            if url == "https://kronaz.com/api/crane/prepare":
                return FakeResponse(json.dumps(prepare))
            if url == "https://kronaz.com/api/crane/captcha/verify":
                body = verify_body if verify_body is not None \
                    else {"ok": True}
                return FakeResponse(json.dumps(body), verify_status)
            if url == "https://kronaz.com/api/crane/claim":
                if claim_captures is not None:
                    claim_captures.append(kwargs.get("json") or {})
                return FakeResponse(json.dumps(
                    {"claim": {"id": 55, "reward": 2500,
                               "flight": json.dumps({"land": now_ms})},
                     "now": now_ms}))
            if url == "https://kronaz.com/api/crane/finish":
                return FakeResponse("OK")
            return FakeResponse("not found", 404)

        return handler

    def test_prepare_required_turnstile_solve_verify_claim(self):
        """Prepare butuh Turnstile -> solve (mock) -> verify -> claim
        dengan captcha OBJEK {id} (bukan token mentah) -> VERIFIED."""
        token = "x" * 150  # token valid: >= 100 karakter
        captures = []
        prepare = {"required": True, "id": "chg-1", "type": "turnstile",
                   "siteKey": "0x4AAAAAAA", "action": "crane_claim",
                   "cData": "nonce-1", "nonce": "nonce-1"}
        eng = self._engine(self._base_handler(
            prepare, claim_captures=captures))
        eng._solve_crane_turnstile = lambda *a: (token, None)
        orig_key = server.Config.waryono_key
        server.Config.waryono_key = "dummy-key"
        try:
            outcome, _ = eng.run_crane_once()
        finally:
            server.Config.waryono_key = orig_key
        self.assertEqual(outcome, "ok")
        self.assertEqual(eng.total_verified_claims, 1)
        # Claim dikirim dengan captcha objek {id} (alur frontend).
        self.assertEqual(len(captures), 1)
        self.assertEqual(captures[0].get("captcha"), {"id": "chg-1"})
        self.assertNotIn("captchaToken", captures[0])
        # Verify dipanggil sekali dengan token hasil solve.
        verifies = [c for c in eng.client.session.calls
                    if c[1].endswith("/api/crane/captcha/verify")]
        self.assertEqual(len(verifies), 1)

    def test_prepare_required_pictures_blocked_no_guess(self):
        """Tantangan pictures -> blocked dengan alasan spesifik;
        solver TIDAK dipanggil, TIDAK ada tebakan."""
        prepare = {"required": True, "id": "chg-2", "type": "pictures",
                   "prompt": "Pilih gambar", "images": []}
        eng = self._engine(self._base_handler(prepare))
        eng._solve_crane_turnstile = lambda *a: (_ for _ in ()).throw(
            AssertionError("solver tidak boleh dipanggil"))
        outcome, reason = eng.run_crane_once()
        self.assertEqual(outcome, "blocked")
        self.assertIn("pictures", reason)
        claims = [c for c in eng.client.session.calls
                  if c[1].endswith("/api/crane/claim")]
        self.assertEqual(claims, [])

    def test_prepare_required_no_waryono_key_waits(self):
        """Prepare butuh captcha tapi WARYONO_API_KEY kosong -> task
        'waiting' + waiting_reason jelas; bukan blocked, bukan gagal
        (tidak menambah consecutive_fails di run_loop — di sini cek
        outcome + waiting_reason saja)."""
        prepare = {"required": True, "id": "chg-3", "type": "turnstile",
                   "siteKey": "0x4AAAAAAA", "action": "crane_claim",
                   "cData": "nonce-3"}
        eng = self._engine(self._base_handler(prepare))
        orig_key = server.Config.waryono_key
        server.Config.waryono_key = ""
        try:
            outcome, reason = eng.run_crane_once()
        finally:
            server.Config.waryono_key = orig_key
        self.assertEqual(outcome, "waiting")
        self.assertIn("WARYONO_API_KEY", reason)

    def test_solver_fatal_blocks_engine(self):
        """Solver fatal (saldo habis) -> blocked dengan pesan solver."""
        prepare = {"required": True, "id": "chg-4", "type": "turnstile",
                   "siteKey": "0x4AAAAAAA", "action": "crane_claim",
                   "cData": "nonce-4"}
        eng = self._engine(self._base_handler(prepare))
        eng._solve_crane_turnstile = lambda *a: (
            None, ("fatal", "Waryono: ERROR_ZERO_BALANCE"))
        orig_key = server.Config.waryono_key
        server.Config.waryono_key = "dummy-key"
        try:
            outcome, reason = eng.run_crane_once()
        finally:
            server.Config.waryono_key = orig_key
        self.assertEqual(outcome, "blocked")
        self.assertIn("ERROR_ZERO_BALANCE", reason)

    def test_crane_locked_when_not_activated(self):
        """v4.3.1 (PERUBAHAN PERILAKU — gate hard-block DIHAPUS):
        gate bilang belum aktif (1/3) TAPI klaim TETAP dicoba, karena
        gate terbukti salah baca (klaim manual user 8 Des 2026
        berhasil padahal gate 0/1). Di sini klaim sukses -> outcome
        "ok" + VERIFIED, bukan "locked" tanpa klaim."""
        now_ms = int(time.time() * 1000)
        state = {"me_calls": 0, "crane_gets": 0}

        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/api/me":
                state["me_calls"] += 1
                bal = 10000 if state["me_calls"] == 1 else 10250
                return FakeResponse(json.dumps(
                    {"user": dict(KRONAZ_USER, balance=bal)}))
            if url == "https://kronaz.com/api/crane" and method == "GET":
                state["crane_gets"] += 1
                if state["crane_gets"] == 1:
                    return FakeResponse(json.dumps(
                        _kronaz_crane_state(now_ms, now_ms - 60000,
                                            access_completed=1,
                                            access_required=3)))
                return FakeResponse(json.dumps(
                    _kronaz_crane_state(now_ms, now_ms + 120000,
                                        last_id=55,
                                        access_completed=1,
                                        access_required=3)))
            if url == "https://kronaz.com/api/crane/prepare":
                return FakeResponse(json.dumps({"required": False}))
            if url == "https://kronaz.com/api/crane/claim":
                return FakeResponse(json.dumps(
                    {"claim": {"id": 55, "reward": 2500,
                               "flight": json.dumps({"land": now_ms})},
                     "now": now_ms}))
            if url == "https://kronaz.com/api/crane/finish":
                return FakeResponse("OK")
            return FakeResponse("not found", 404)

        eng = self._engine(handler)
        outcome, _ = eng.run_crane_once()
        self.assertEqual(outcome, "ok")
        self.assertEqual(eng.total_verified_claims, 1)
        claims = [c for c in eng.client.session.calls
                  if c[1].endswith("/api/crane/claim")]
        self.assertEqual(len(claims), 1)
        # Isi gate mentah dicatat ke log (bukan diam-diam dilewat).
        self.assertTrue(any("gate aktivasi 1/3" in line
                            for line in eng.log_lines))

    def test_verify_404_falls_back_to_captcha_token(self):
        """Verify 404 (endpoint tidak ada) -> fallback captchaToken
        gaya script v2; klaim tetap jalan."""
        token = "y" * 150
        captures = []
        prepare = {"required": True, "id": "chg-5", "type": "turnstile",
                   "siteKey": "0x4AAAAAAA", "action": "crane_claim",
                   "cData": "nonce-5"}
        eng = self._engine(self._base_handler(
            prepare, verify_status=404,
            verify_body={"error": "not found"}, claim_captures=captures))
        eng._solve_crane_turnstile = lambda *a: (token, None)
        orig_key = server.Config.waryono_key
        server.Config.waryono_key = "dummy-key"
        try:
            outcome, _ = eng.run_crane_once()
        finally:
            server.Config.waryono_key = orig_key
        self.assertEqual(outcome, "ok")
        self.assertEqual(len(captures), 1)
        self.assertEqual(captures[0].get("captchaToken"), token)
        self.assertNotIn("captcha", captures[0])

    def test_waryono_error_classification(self):
        self.assertEqual(
            server.classify_waryono_error("Waryono: ERROR_ZERO_BALANCE"),
            "fatal")
        self.assertEqual(
            server.classify_waryono_error("ERROR_NO_SLOT_AVAILABLE"),
            "rate")
        self.assertEqual(
            server.classify_waryono_error("ERROR_CAPTCHA_UNSOLVABLE"),
            "retry")
        self.assertEqual(server.classify_waryono_error("hal aneh"),
                         "retry")

    def test_turnstile_token_validation(self):
        self.assertTrue(server.valid_turnstile_token("a" * 150))
        self.assertTrue(server.valid_turnstile_token("OK|" + "b" * 120))
        self.assertFalse(server.valid_turnstile_token("pendek"))
        self.assertFalse(server.valid_turnstile_token("ERROR_X" * 30))
        self.assertFalse(server.valid_turnstile_token("a" * 99))


class TestKronazCrane431(unittest.TestCase):
    """v4.3.1 — perbaikan Crane: gate tidak lagi hard-block (klaim
    tetap dicoba walau gate bilang terkunci), penolakan klaim karena
    aktivasi -> "locked" (bukan spam 6x), finish di-retry 4x juga pada
    error/transport/HTTP-error, finish gagal TIDAK PERNAH sukses."""

    def _engine(self, handler):
        eng = server.KronazEngine()
        eng.client = server.KronazClient(lambda m: None,
                                         session=FakeSession(handler))
        eng._sleep_interruptible = lambda s: True
        eng._sleep_with_keepalive = lambda s: True
        return eng

    def _handler(self, access_completed=3, access_required=3,
                 claim_error=None, finish_mode="ok",
                 balance_after=10250, land_offset_ms=0):
        """Fake Crane lengkap. finish_mode: "ok" | "http404" |
        "transport" (RequestException) | "error_json" | "still_falling".
        Mengembalikan (handler, state) — state berisi hitungan calls."""
        now_ms = int(time.time() * 1000)
        state = {"me_calls": 0, "crane_gets": 0, "finish_calls": 0,
                 "claim_calls": 0}

        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/api/me":
                state["me_calls"] += 1
                bal = 10000 if state["me_calls"] == 1 else balance_after
                return FakeResponse(json.dumps(
                    {"user": dict(KRONAZ_USER, balance=bal)}))
            if url == "https://kronaz.com/api/crane" and method == "GET":
                state["crane_gets"] += 1
                if state["crane_gets"] == 1:
                    return FakeResponse(json.dumps(
                        _kronaz_crane_state(
                            now_ms, now_ms - 60000,
                            access_completed=access_completed,
                            access_required=access_required)))
                return FakeResponse(json.dumps(
                    _kronaz_crane_state(
                        now_ms, now_ms + 120000, last_id=55,
                        access_completed=access_completed,
                        access_required=access_required)))
            if url == "https://kronaz.com/api/crane/prepare":
                return FakeResponse(json.dumps({"required": False}))
            if url == "https://kronaz.com/api/crane/claim":
                state["claim_calls"] += 1
                if claim_error is not None:
                    return FakeResponse(
                        json.dumps({"error": claim_error}))
                return FakeResponse(json.dumps(
                    {"claim": {"id": 55, "reward": 2500,
                               "flight": json.dumps(
                                   {"land": now_ms + land_offset_ms})},
                     "now": now_ms}))
            if url == "https://kronaz.com/api/crane/finish":
                state["finish_calls"] += 1
                if finish_mode == "http404":
                    return FakeResponse("not found", 404)
                if finish_mode == "transport":
                    raise server.requests.RequestException("putus")
                if finish_mode == "error_json":
                    return FakeResponse(json.dumps({"error": "busy"}))
                if finish_mode == "still_falling":
                    return FakeResponse("ещё продолжается")
                return FakeResponse("OK")
            return FakeResponse("not found", 404)

        return handler, state

    def test_gate_locked_still_claims(self):
        """(a) Gate bilang terkunci (0/3, kasus live 8 Des 2026) TAPI
        klaim tetap dicoba -> finish -> VERIFIED."""
        handler, state = self._handler(access_completed=0,
                                       access_required=3)
        eng = self._engine(handler)
        outcome, _ = eng.run_crane_once()
        self.assertEqual(outcome, "ok")
        self.assertEqual(state["claim_calls"], 1)
        self.assertEqual(state["finish_calls"], 1)
        self.assertEqual(eng.total_verified_claims, 1)
        self.assertTrue(any("gate aktivasi 0/3" in line
                            for line in eng.log_lines))

    def test_claim_activation_error_is_locked(self):
        """(b) Server menolak klaim dengan error aktivasi -> outcome
        "locked", klaim dicoba SEKALI (bukan 6x), finish tidak jalan."""
        handler, state = self._handler(
            access_completed=0, access_required=3,
            claim_error="Активация крана: выполните задания")
        eng = self._engine(handler)
        outcome, reason = eng.run_crane_once()
        self.assertEqual(outcome, "locked")
        self.assertIn("belum aktif", reason)
        self.assertEqual(state["claim_calls"], 1)
        self.assertEqual(state["finish_calls"], 0)

    def test_claim_activation_error_variants(self):
        """Helper is_activation_error: aktivasi/access/tugas (ID) dan
        Активация/задание (RU) -> True; error biasa -> False."""
        is_act = server.KronazClient.is_activation_error
        self.assertTrue(is_act({"error": "Crane belum aktif"}))
        self.assertTrue(is_act({"error": "Активация крана"}))
        self.assertTrue(is_act({"error": "selesaikan 1 tugas dulu"}))
        self.assertTrue(is_act({"error": "access denied: crane"}))
        self.assertTrue(is_act({"error": "выполните задания"}))
        self.assertFalse(is_act({"error": "busy, try later"}))
        self.assertFalse(is_act({"_transport": "putus"}))
        self.assertFalse(is_act({"ok": True}))

    def test_full_flow_land_wait_finish_verified(self):
        """(c) Alur penuh: claim -> tunggu land (3 dtk ke depan) ->
        finish -> delta VERIFIED."""
        handler, state = self._handler(land_offset_ms=3000)
        eng = self._engine(handler)
        sleeps = []
        eng._sleep_with_keepalive = lambda s: sleeps.append(s) or True
        outcome, _ = eng.run_crane_once()
        self.assertEqual(outcome, "ok")
        self.assertEqual(eng.total_verified_claims, 1)
        self.assertAlmostEqual(eng.total_verified_rub, 0.0025)
        # Tunggu jatuh benar-benar dijalani (land + 0,8 dtk).
        self.assertTrue(any(s >= 3.8 for s in sleeps),
                        f"tunggu jatuh tidak dijalani: {sleeps}")

    def test_finish_http404_is_failed_not_success(self):
        """(d) Finish 404 (4x) -> FAILED, bukan sukses — WALAU state
        cocok (last.id == claimId, reward > 0) DAN delta saldo naik.
        Counter verified TIDAK naik, record "FAILED"."""
        handler, state = self._handler(finish_mode="http404")
        eng = self._engine(handler)
        outcome, reason = eng.run_crane_once()
        self.assertEqual(outcome, "failed")
        self.assertIn("finish gagal", reason)
        self.assertIn("404", reason)
        self.assertEqual(state["finish_calls"], 4)
        self.assertEqual(eng.total_verified_claims, 0)
        self.assertEqual(eng.last_claim["verification"], "FAILED")

    def test_finish_error_json_retried_4x_failed(self):
        """(d2) Finish balas JSON {"error": ...} (HTTP 200) -> di-retry
        4x lalu FAILED, bukan sukses."""
        handler, state = self._handler(finish_mode="error_json")
        eng = self._engine(handler)
        outcome, reason = eng.run_crane_once()
        self.assertEqual(outcome, "failed")
        self.assertIn("finish gagal", reason)
        self.assertEqual(state["finish_calls"], 4)
        self.assertEqual(eng.total_verified_claims, 0)

    def test_finish_still_falling_4x_then_failed(self):
        """(d3) Finish selalu "ещё продолжается" 4x -> FAILED dengan
        alasan spesifik (bukan sukses, bukan "gagal" generik)."""
        handler, state = self._handler(finish_mode="still_falling")
        eng = self._engine(handler)
        outcome, reason = eng.run_crane_once()
        self.assertEqual(outcome, "failed")
        self.assertIn("masih jatuh", reason)
        self.assertEqual(state["finish_calls"], 4)
        self.assertEqual(eng.total_verified_claims, 0)

    def test_finish_transport_error_retried_4x(self):
        """(e) Finish error transport (koneksi putus) -> di-retry
        sampai 4x, lalu FAILED (bukan `break` di percobaan pertama)."""
        handler, state = self._handler(finish_mode="transport")
        eng = self._engine(handler)
        outcome, reason = eng.run_crane_once()
        self.assertEqual(outcome, "failed")
        self.assertIn("finish gagal", reason)
        self.assertEqual(state["finish_calls"], 4)
        self.assertEqual(eng.total_verified_claims, 0)

    def test_finish_error_classifier(self):
        """Unit helper finish_error: sukses -> None; masih jatuh /
        error / transport / HTTP-error -> string alasan."""
        fe = server.KronazClient.finish_error
        self.assertIsNone(fe("OK"))
        self.assertIsNone(fe("Успешно"))
        self.assertIsNone(fe({"ok": True}))
        self.assertIsNotNone(fe("ещё продолжается"))
        self.assertIsNotNone(fe("Падение"))
        self.assertIsNotNone(fe('{"error": "busy"}'))
        self.assertIsNotNone(fe({"error": "busy"}))
        self.assertIsNotNone(fe({"_transport": "putus", "_code": 0}))
        err404 = fe({"_raw": "not found", "_code": 404})
        self.assertIn("404", err404)

    def test_fall_wait_seconds_and_bad_land(self):
        """Audit fall_wait_s v4.3.1: land dalam DETIK dikali 1000;
        land string aneh tidak crash (default 2 dtk)."""
        # now_ms di batas detik persis supaya konversi detik -> ms
        # eksak (kalau tidak, trunkasi //1000 menggeser ~1 detik).
        now_ms = int(time.time()) * 1000
        claim_sec = {"flight": json.dumps(
            {"land": now_ms // 1000 + 3})}
        self.assertAlmostEqual(
            server.KronazClient.fall_wait_s(claim_sec, now_ms), 3.0,
            places=1)
        claim_bad = {"flight": json.dumps({"land": "abc"})}
        self.assertEqual(
            server.KronazClient.fall_wait_s(claim_bad, now_ms), 2.0)
        claim_str = {"flight": json.dumps(
            {"land": str(now_ms + 5000)})}
        self.assertAlmostEqual(
            server.KronazClient.fall_wait_s(claim_str, now_ms), 5.0,
            places=1)


class TestKronazBalanceReread(unittest.TestCase):
    """v4.3.1 — baca-ulang saldo verifikasi Crane: saldo /api/me
    sesudah finish bisa basi (seperti kasus Aviso 2,09), jadi engine
    membaca ulang dari GET /api/me baru sebelum menyimpulkan
    UNVERIFIED."""

    def _engine(self, handler):
        eng = server.KronazEngine()
        eng.client = server.KronazClient(lambda m: None,
                                         session=FakeSession(handler))
        eng._sleep_interruptible = lambda s: True
        eng._sleep_with_keepalive = lambda s: True
        return eng

    def _handler(self, me_balances):
        """Fake Crane lengkap; /api/me mengembalikan saldo (kopeck)
        berurutan dari me_balances."""
        now_ms = int(time.time() * 1000)
        state = {"me_calls": 0, "crane_gets": 0}

        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/api/me":
                bal = me_balances[min(state["me_calls"],
                                      len(me_balances) - 1)]
                state["me_calls"] += 1
                return FakeResponse(json.dumps(
                    {"user": dict(KRONAZ_USER, balance=bal)}))
            if url == "https://kronaz.com/api/crane" and method == "GET":
                state["crane_gets"] += 1
                if state["crane_gets"] == 1:
                    return FakeResponse(json.dumps(
                        _kronaz_crane_state(now_ms, now_ms - 60000)))
                return FakeResponse(json.dumps(
                    _kronaz_crane_state(now_ms, now_ms + 120000,
                                        last_id=55)))
            if url == "https://kronaz.com/api/crane/prepare":
                return FakeResponse(json.dumps({"required": False}))
            if url == "https://kronaz.com/api/crane/claim":
                return FakeResponse(json.dumps(
                    {"claim": {"id": 55, "reward": 2500,
                               "flight": json.dumps({"land": now_ms})},
                     "now": now_ms}))
            if url == "https://kronaz.com/api/crane/finish":
                return FakeResponse("OK")
            return FakeResponse("not found", 404)

        return handler, state

    def test_crane_stale_first_balance_reread_verified(self):
        # Saldo /api/me: sebelum 100,00 RUB, sesudah finish bacaan
        # pertama masih 100,00 (basi), baca-ulang 102,50 -> VERIFIED.
        handler, state = self._handler([10000, 10000, 10250])
        eng = self._engine(handler)
        outcome, _ = eng.run_crane_once()
        self.assertEqual(outcome, "ok")
        self.assertEqual(eng.total_verified_claims, 1)
        self.assertEqual(eng.last_claim["verification"], "VERIFIED")
        self.assertEqual(state["me_calls"], 3)

    def test_crane_all_balance_reads_stale_stays_unverified(self):
        # Semua bacaan /api/me tetap 100,00 (1 sebelum + 1 sesudah +
        # 2 baca-ulang) -> finish OK + state cocok TAPI delta 0 ->
        # UNVERIFIED (bukan VERIFIED palsu), outcome failed.
        handler, state = self._handler([10000, 10000, 10000, 10000])
        eng = self._engine(handler)
        outcome, reason = eng.run_crane_once()
        self.assertEqual(outcome, "failed")
        self.assertIn("tidak terverifikasi", reason)
        self.assertEqual(eng.total_verified_claims, 0)
        self.assertEqual(eng.last_claim["verification"], "UNVERIFIED")
        self.assertEqual(state["me_calls"], 4)


class TestKronazSurfing(unittest.TestCase):
    """v4.2: Surfing (frontend surf-ui.mjs) — start -> GET openUrl ->
    pulse tiap 2 detik -> claim -> verifikasi delta saldo."""

    def _engine(self, handler):
        eng = server.KronazEngine()
        eng.client = server.KronazClient(lambda m: None,
                                         session=FakeSession(handler))
        eng._sleep_interruptible = lambda s: True
        return eng

    def _handler(self, pulse_states=("active", "active"),
                 claim_reward=150, me_balances=(10000, 10150),
                 start_left=4):
        state = {"pulses": 0, "me": 0}

        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/api/me":
                bal = me_balances[min(state["me"],
                                      len(me_balances) - 1)]
                state["me"] += 1
                return FakeResponse(json.dumps(
                    {"user": dict(KRONAZ_USER, balance=bal)}))
            if url == "https://kronaz.com/api/surfing/":
                return FakeResponse(json.dumps(
                    {"campaigns": [{"id": 11, "title": "Toko A"}]}))
            if url == "https://kronaz.com/api/surfing/start":
                return FakeResponse(json.dumps(
                    {"id": 11, "left": start_left,
                     "openUrl": "https://example.com/ad"}))
            if url == "https://example.com/ad":
                return FakeResponse("<html>iklan</html>")
            if url == "https://kronaz.com/api/surfing/pulse":
                state["pulses"] += 1
                idx = min(state["pulses"] - 1, len(pulse_states) - 1)
                st = pulse_states[idx]
                left = max(0, start_left - 2 * state["pulses"])
                return FakeResponse(json.dumps(
                    {"state": st, "left": left}))
            if url == "https://kronaz.com/api/surfing/claim":
                return FakeResponse(json.dumps({"reward": claim_reward}))
            if url == "https://kronaz.com/api/surfing/cancel":
                return FakeResponse(json.dumps({"ok": True}))
            return FakeResponse("not found", 404)

        return state, handler

    def test_surf_view_verified(self):
        state, handler = self._handler()
        eng = self._engine(handler)
        outcome, n = eng.run_surfing_once()
        self.assertEqual((outcome, n), ("ok", 1))
        self.assertEqual(eng.total_verified_claims, 1)
        self.assertAlmostEqual(eng.total_verified_rub, 1.5)
        # openUrl benar-benar di-GET; pulse tiap 2 detik (left 4 ->
        # 2 pulse di loop + 1 heartbeat terakhir); claim 1x.
        urls = [c[1] for c in eng.client.session.calls]
        self.assertIn("https://example.com/ad", urls)
        pulses = [c for c in eng.client.session.calls
                  if c[1].endswith("/api/surfing/pulse")]
        self.assertEqual(len(pulses), 3)
        claims = [c for c in eng.client.session.calls
                  if c[1].endswith("/api/surfing/claim")]
        self.assertEqual(len(claims), 1)

    def test_surf_view_cancelled_no_claim(self):
        state, handler = self._handler(pulse_states=("cancelled",))
        eng = self._engine(handler)
        outcome, _ = eng.run_surfing_once()
        self.assertEqual(outcome, "failed")
        claims = [c for c in eng.client.session.calls
                  if c[1].endswith("/api/surfing/claim")]
        self.assertEqual(claims, [])
        cancels = [c for c in eng.client.session.calls
                   if c[1].endswith("/api/surfing/cancel")]
        self.assertEqual(len(cancels), 1)
        self.assertEqual(eng.total_verified_claims, 0)

    def test_surf_zero_reward_not_income(self):
        state, handler = self._handler(claim_reward=0,
                                       me_balances=(10000, 10000))
        eng = self._engine(handler)
        outcome, _ = eng.run_surfing_once()
        self.assertEqual(outcome, "failed")
        self.assertEqual(eng.total_verified_claims, 0)
        self.assertEqual(eng.last_claim["verification"], "ZERO_REWARD")

    def test_surf_empty_list(self):
        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/api/surfing/":
                return FakeResponse(json.dumps({"campaigns": []}))
            return FakeResponse("not found", 404)

        eng = self._engine(handler)
        self.assertEqual(eng.run_surfing_once(), ("empty", 0))


class TestKronazYouTube(unittest.TestCase):
    """v4.2: YouTube (frontend youtube-ui.mjs) — start -> GET openUrl ->
    tunggu timer -> verifikasi delta. TIDAK ADA endpoint claim."""

    def _engine(self, handler):
        eng = server.KronazEngine()
        eng.client = server.KronazClient(lambda m: None,
                                         session=FakeSession(handler))
        eng._sleep_interruptible = lambda s: True
        eng._sleep_with_keepalive = lambda s: True
        return eng

    def _handler(self, me_balances=(10000, 10080), start_left=5):
        state = {"me": 0}

        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/api/me":
                bal = me_balances[min(state["me"],
                                      len(me_balances) - 1)]
                state["me"] += 1
                return FakeResponse(json.dumps(
                    {"user": dict(KRONAZ_USER, balance=bal)}))
            if url == "https://kronaz.com/api/youtube/":
                return FakeResponse(json.dumps(
                    {"campaigns": [{"id": 21, "title": "Video B"}]}))
            if url == "https://kronaz.com/api/youtube/start":
                return FakeResponse(json.dumps(
                    {"id": 21, "left": start_left,
                     "openUrl": "https://example.com/v"}))
            if url == "https://example.com/v":
                return FakeResponse("<html>video</html>")
            if url == "https://kronaz.com/api/youtube/cancel":
                return FakeResponse(json.dumps({"ok": True}))
            return FakeResponse("not found", 404)

        return handler

    def test_youtube_verified_via_delta_no_claim_endpoint(self):
        eng = self._engine(self._handler())
        outcome, n = eng.run_youtube_once()
        self.assertEqual((outcome, n), ("ok", 1))
        self.assertEqual(eng.total_verified_claims, 1)
        self.assertAlmostEqual(eng.total_verified_rub, 0.8)
        # TIDAK ADA panggilan /youtube/claim (endpoint tidak ada —
        # jangan dikarang).
        urls = [c[1] for c in eng.client.session.calls]
        self.assertNotIn("https://kronaz.com/api/youtube/claim", urls)
        self.assertIn("https://example.com/v", urls)

    def test_youtube_no_credit_unverified_not_success(self):
        eng = self._engine(self._handler(me_balances=(10000, 10000)))
        outcome, _ = eng.run_youtube_once()
        self.assertEqual(outcome, "failed")
        self.assertEqual(eng.total_verified_claims, 0)
        self.assertEqual(eng.last_claim["verification"], "UNVERIFIED")


class TestKronazMining(unittest.TestCase):
    """v4.2: Mining-Collect + Mining-Claim (frontend mining-ui.mjs).
    Collect: mesin terpasang >= 0,01 blok, verifikasi charge reset +
    round.collected naik. Claim: history claimed=null + ronde lewat,
    verifikasi delta saldo. TIDAK ADA aksi beli/place/upgrade/dll."""

    def _engine(self, handler):
        eng = server.KronazEngine()
        eng.client = server.KronazClient(lambda m: None,
                                         session=FakeSession(handler))
        eng._sleep_interruptible = lambda s: True
        eng._sleep_with_keepalive = lambda s: True
        return eng

    def _mining_state(self, now_ms, machines, round_collected=100,
                      ends_ms=None, history=None, enabled=True,
                      preview=False):
        return {
            "machines": machines,
            "round": {"collected": round_collected,
                      "ends": (ends_ms if ends_ms is not None
                               else now_ms + 3600000),
                      "share": 2.5, "estimate": 5000},
            "balances": {"main": 10000, "advertising": 0},
            "history": history or [],
            "enabled": enabled, "preview": preview, "now": now_ms,
        }

    def _handler(self, mining_states, me_balances=(10000, 10000),
                 mining_code=200):
        """mining_states: list state yang dikembalikan berurutan untuk
        GET /api/mining; POST /api/mining/action mengembalikan state
        terakhir (collect: charge mesin -> 0, collected +blok)."""
        state = {"gets": 0, "me": 0, "actions": []}
        now_ms = int(time.time() * 1000)

        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/api/me":
                bal = me_balances[min(state["me"],
                                      len(me_balances) - 1)]
                state["me"] += 1
                return FakeResponse(json.dumps(
                    {"user": dict(KRONAZ_USER, balance=bal)}))
            if url == "https://kronaz.com/api/mining":
                if mining_code != 200:
                    return FakeResponse(
                        json.dumps({"error": "email not confirmed"}),
                        mining_code)
                idx = min(state["gets"], len(mining_states) - 1)
                state["gets"] += 1
                return FakeResponse(json.dumps(mining_states[idx]))
            if url == "https://kronaz.com/api/mining/action":
                body = kwargs.get("json") or {}
                state["actions"].append(body)
                last = mining_states[-1]
                if body.get("action") == "collect":
                    # Tiru server: charge mesin -> 0, collected naik.
                    import copy
                    new = copy.deepcopy(last)
                    for m in new["machines"]:
                        if m.get("id") == body.get("id"):
                            m["chargeUnits"] = 0
                    new["round"]["collected"] = (
                        new["round"]["collected"] + 5.0)
                    return FakeResponse(json.dumps(new))
                return FakeResponse(json.dumps(last))
            return FakeResponse("not found", 404)

        return state, handler

    def test_collect_placed_machine_verified(self):
        now_ms = int(time.time() * 1000)
        machines = [{"id": 1, "x": 0, "y": 0, "chargeUnits": 5.0,
                     "capacity": 10, "power": 1}]
        st, handler = self._handler(
            [self._mining_state(now_ms, machines)])
        eng = self._engine(handler)
        outcome, n = eng.run_mining_once()
        self.assertEqual((outcome, n), ("ok", 1))
        # Collect dipanggil 1x dengan payload benar (action + id +
        # requestId uuid).
        self.assertEqual(len(st["actions"]), 1)
        act = st["actions"][0]
        self.assertEqual(act.get("action"), "collect")
        self.assertEqual(act.get("id"), 1)
        self.assertIn("requestId", act)
        # Blok tercatat; TIDAK masuk total RUB (blok bukan RUB).
        snap = eng.snapshot()
        mining = snap["tasks"]["mining"]
        self.assertEqual(mining["blocks_collected"], 5.0)
        self.assertEqual(mining["round_collected"], 105.0)
        self.assertEqual(eng.total_verified_rub, 0.0)
        # TIDAK ADA aksi beli/place/upgrade/claim/dll.
        forbidden = {"buy", "place", "store", "upgrade", "expand",
                     "decor", "claim"}
        used = {a.get("action") for a in st["actions"]}
        self.assertFalse(used & forbidden, f"aksi terlarang: {used}")

    def test_collect_skips_inventory_and_small_charge(self):
        now_ms = int(time.time() * 1000)
        machines = [{"id": 2, "x": None, "y": None, "chargeUnits": 9.0,
                     "capacity": 10, "power": 1},
                    {"id": 3, "x": 1, "y": 0, "chargeUnits": 0.005,
                     "capacity": 10, "power": 1}]
        st, handler = self._handler(
            [self._mining_state(now_ms, machines)])
        eng = self._engine(handler)
        outcome, _ = eng.run_mining_once()
        self.assertEqual(outcome, "empty")
        self.assertEqual(st["actions"], [])

    def test_no_machines_empty_message(self):
        now_ms = int(time.time() * 1000)
        st, handler = self._handler([self._mining_state(now_ms, [])])
        eng = self._engine(handler)
        outcome, _ = eng.run_mining_once()
        self.assertEqual(outcome, "empty")
        self.assertIn("tidak ada mesin terpasang",
                      eng.last_tasks["mining"]["detail"])

    def test_preview_refused(self):
        now_ms = int(time.time() * 1000)
        machines = [{"id": 1, "x": 0, "y": 0, "chargeUnits": 5.0,
                     "capacity": 10, "power": 1}]
        st, handler = self._handler(
            [self._mining_state(now_ms, machines, preview=True)])
        eng = self._engine(handler)
        outcome, _ = eng.run_mining_once()
        self.assertEqual(outcome, "failed")
        self.assertIn("preview", eng.last_tasks["mining"]["detail"])
        self.assertEqual(st["actions"], [])

    def test_disabled_mining(self):
        now_ms = int(time.time() * 1000)
        st, handler = self._handler(
            [self._mining_state(now_ms, [], enabled=False)])
        eng = self._engine(handler)
        outcome, _ = eng.run_mining_once()
        self.assertEqual(outcome, "failed")
        self.assertIn("ditutup sementara",
                      eng.last_tasks["mining"]["detail"])

    def test_428_email_unconfirmed(self):
        now_ms = int(time.time() * 1000)
        st, handler = self._handler(
            [self._mining_state(now_ms, [])], mining_code=428)
        eng = self._engine(handler)
        outcome, _ = eng.run_mining_once()
        self.assertEqual(outcome, "failed")
        self.assertIn("428", eng.last_tasks["mining"]["detail"])

    def test_claim_held_reward_verified(self):
        """History claimed=null + ronde lewat -> claim 1x, delta
        saldo 25 RUB (ekspektasi 2500 kopeck) -> VERIFIED."""
        now_ms = int(time.time() * 1000)
        history = [{"ends": now_ms - 1000, "amount": 2500,
                    "claimed": None}]
        machines = [{"id": 1, "x": 0, "y": 0, "chargeUnits": 0.0,
                     "capacity": 10, "power": 1}]
        st, handler = self._handler(
            [self._mining_state(now_ms, machines, history=history,
                                ends_ms=now_ms - 1000)],
            me_balances=(10000, 12500))
        eng = self._engine(handler)
        outcome, _ = eng.run_mining_once()
        self.assertEqual(outcome, "ok")
        claims = [a for a in st["actions"]
                  if a.get("action") == "claim"]
        self.assertEqual(len(claims), 1)
        self.assertNotIn("id", claims[0])  # claim tanpa id mesin/ronde
        self.assertEqual(eng.total_verified_claims, 1)
        self.assertAlmostEqual(eng.total_verified_rub, 25.0)
        rec = eng.last_claim
        self.assertEqual(rec["task"], "kronaz-mining-claim")
        self.assertEqual(rec["verification"], "VERIFIED")

    def test_claim_row_visible_in_snapshot_and_status_card(self):
        """Claim dilaporkan sebagai baris tasks 'mining_claim' sendiri
        (bukan hanya last_claim/log): snapshot + kartu /status."""
        now_ms = int(time.time() * 1000)
        history = [{"ends": now_ms - 1000, "amount": 2500,
                    "claimed": None}]
        machines = [{"id": 1, "x": 0, "y": 0, "chargeUnits": 0.0,
                     "capacity": 10, "power": 1}]
        st, handler = self._handler(
            [self._mining_state(now_ms, machines, history=history,
                                ends_ms=now_ms - 1000)],
            me_balances=(10000, 12500))
        eng = self._engine(handler)
        outcome, _ = eng.run_mining_once()
        self.assertEqual(outcome, "ok")
        snap = eng.snapshot()
        claim = snap["tasks"]["mining_claim"]
        self.assertEqual(claim["outcome"], "verified")
        self.assertEqual(claim["verified_claims"], 1)
        self.assertAlmostEqual(claim["verified_rub"], 25.0)
        self.assertIn("TERBUKTI", claim["detail"])
        orig = server.kronaz_engine
        server.kronaz_engine = eng
        try:
            html = server.app.test_client().get("/status").data.decode()
            self.assertIn("Mining Claim", html)
            self.assertIn("TERBUKTI", html)
        finally:
            server.kronaz_engine = orig

    def test_claim_not_called_when_all_claimed(self):
        now_ms = int(time.time() * 1000)
        history = [{"ends": now_ms - 1000, "amount": 2500,
                    "claimed": now_ms - 500}]
        machines = [{"id": 1, "x": 0, "y": 0, "chargeUnits": 0.0,
                     "capacity": 10, "power": 1}]
        st, handler = self._handler(
            [self._mining_state(now_ms, machines, history=history,
                                ends_ms=now_ms - 1000)])
        eng = self._engine(handler)
        outcome, _ = eng.run_mining_once()
        self.assertEqual(outcome, "empty")
        claims = [a for a in st["actions"]
                  if a.get("action") == "claim"]
        self.assertEqual(claims, [])

    def test_claim_no_delta_honest(self):
        """Claim dipanggil tapi saldo tidak naik -> TIDAK ada RUB
        yang dicatat; laporan jujur settlement tidak bisa dipaksa."""
        now_ms = int(time.time() * 1000)
        history = [{"ends": now_ms - 1000, "amount": 2500,
                    "claimed": None}]
        machines = [{"id": 1, "x": 0, "y": 0, "chargeUnits": 0.0,
                     "capacity": 10, "power": 1}]
        st, handler = self._handler(
            [self._mining_state(now_ms, machines, history=history,
                                ends_ms=now_ms - 1000)],
            me_balances=(10000, 10000))
        eng = self._engine(handler)
        outcome, _ = eng.run_mining_once()
        self.assertEqual(outcome, "failed")
        self.assertEqual(eng.total_verified_claims, 0)
        self.assertEqual(eng.total_verified_rub, 0.0)
        self.assertIn("tidak bisa dipaksa",
                      eng.last_tasks["mining"]["detail"])

    def test_collectible_blocks_helper(self):
        self.assertEqual(
            server.KronazClient.mining_collectible_blocks(
                {"id": 1, "x": 0, "y": 0, "chargeUnits": 5.0}), 5.0)
        self.assertEqual(
            server.KronazClient.mining_collectible_blocks(
                {"id": 2, "x": None, "chargeUnits": 9.0}), 0.0)
        self.assertEqual(
            server.KronazClient.mining_collectible_blocks(
                {"id": 3, "x": 1, "chargeUnits": 0.005}), 0.005)

    def test_unclaimed_history_filter(self):
        now_ms = int(time.time() * 1000)
        state = {"now": now_ms,
                 "history": [
                     {"ends": now_ms - 1000, "amount": 100,
                      "claimed": None},
                     {"ends": now_ms - 1000, "amount": 200,
                      "claimed": now_ms - 500},
                     {"ends": now_ms + 3600000, "amount": 300,
                      "claimed": None}]}
        out = server.KronazClient.mining_unclaimed_history(state)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["amount"], 100)


class TestKronazUnsupported(unittest.TestCase):
    """v4.2: Letters/Jobs/Tap dilaporkan unsupported di JSON + /status;
    bukan issues (keterbatasan diketahui, bukan error)."""

    def test_snapshot_lists_unsupported_not_issues(self):
        eng = server.KronazEngine()
        snap = eng.snapshot()
        uns = snap["unsupported"]
        self.assertIn("letters", uns)
        self.assertIn("jobs", uns)
        self.assertIn("tap", uns)
        self.assertIn("pilihan ganda", uns["letters"])
        self.assertIn("review manusia", uns["jobs"])
        self.assertIn("Crane", uns["tap"])
        self.assertEqual(snap["health"], "ok")
        self.assertEqual(snap["issues"], [])
        self.assertEqual(snap["waiting_reason"], None)

    def test_status_page_shows_unsupported_rows(self):
        orig = server.kronaz_engine
        server.kronaz_engine = server.KronazEngine()
        try:
            html = server.app.test_client().get("/status").data.decode()
            self.assertIn("TIDAK DIDUKUNG", html)
            self.assertIn("Letters", html)
            self.assertIn("Tasks", html)
            self.assertIn("Surfing", html)
            self.assertIn("YouTube", html)
            self.assertIn("Mining Collect", html)
        finally:
            server.kronaz_engine = orig


class TestKronazEngineControl(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_history = server.HISTORY_FILE
        server.HISTORY_FILE = os.path.join(self._tmp.name, "history.json")
        self._orig_token = server.Config.status_token
        self._orig_email = server.Config.kronaz_email
        self._orig_pass = server.Config.kronaz_password
        self._orig_enabled = server.Config.kronaz_enabled
        self._orig_engine = server.kronaz_engine
        server.Config.status_token = ""
        server.Config.kronaz_email = "kronaz@example.com"
        server.Config.kronaz_password = "pass1"
        server.Config.kronaz_enabled = False

    def tearDown(self):
        try:
            server.kronaz_engine.request_stop()
        except Exception:
            pass
        server.kronaz_engine = self._orig_engine
        server.Config.kronaz_enabled = self._orig_enabled
        server.Config.kronaz_password = self._orig_pass
        server.Config.kronaz_email = self._orig_email
        server.Config.status_token = self._orig_token
        server.HISTORY_FILE = self._orig_history
        self._tmp.cleanup()

    def _stub_loop(self, eng):
        def loop():
            eng.running = True
            eng.stop_event.wait()
            eng.running = False
        eng.run_loop = loop

    def _wait(self, cond, timeout=3.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if cond():
                return True
            time.sleep(0.05)
        return cond()

    def test_default_stopped(self):
        # KRONAZ_ENABLED default 0 -> engine tidak jalan otomatis.
        eng = server.KronazEngine()
        self.assertFalse(eng.enabled)
        self.assertFalse(eng.running)
        self.assertEqual(eng.phase, "stopped")

    def test_start_without_credentials_400(self):
        server.Config.kronaz_email = ""
        server.Config.kronaz_password = ""
        server.kronaz_engine = server.KronazEngine()
        client = server.app.test_client()
        r = client.post("/kronaz/control",
                        json={"action": "start"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("KRONAZ_EMAIL", r.get_json()["message"])

    def test_start_stop_json(self):
        eng = server.KronazEngine()
        self._stub_loop(eng)
        server.kronaz_engine = eng
        client = server.app.test_client()
        r = client.post("/kronaz/control", json={"action": "start"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self._wait(lambda: eng.running))
        snap = r.get_json()["kronaz"]
        self.assertTrue(snap["enabled"])
        self.assertEqual(snap["username"], "kr*****@example.com")
        r2 = client.post("/kronaz/control", json={"action": "stop"})
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(self._wait(lambda: not eng.running))

    def test_invalid_action_400(self):
        client = server.app.test_client()
        r = client.post("/kronaz/control", json={"action": "pause"})
        self.assertEqual(r.status_code, 400)

    def test_control_token_protection(self):
        server.Config.status_token = "tok-xyz"
        client = server.app.test_client()
        self.assertEqual(
            client.post("/kronaz/control",
                        json={"action": "stop"}).status_code, 401)
        self.assertEqual(
            client.post("/kronaz/control",
                        json={"action": "stop"},
                        headers={"X-Status-Token": "salah"})
            .status_code, 401)
        eng = server.KronazEngine()
        self._stub_loop(eng)
        server.kronaz_engine = eng
        r = client.post("/kronaz/control", json={"action": "start"},
                        headers={"X-Status-Token": "tok-xyz"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self._wait(lambda: eng.running))
        client.post("/kronaz/control", json={"action": "stop"},
                    headers={"X-Status-Token": "tok-xyz"})

    def test_form_post_redirects_to_status(self):
        eng = server.KronazEngine()
        self._stub_loop(eng)
        server.kronaz_engine = eng
        client = server.app.test_client()
        r = client.post("/kronaz/control",
                        data={"action": "start"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/status"))
        self.assertTrue(self._wait(lambda: eng.running))
        r2 = client.post("/kronaz/control", data={"action": "stop"})
        self.assertEqual(r2.status_code, 302)

    def test_health_json_has_kronaz_and_version(self):
        client = server.app.test_client()
        data = client.get("/").get_json()
        self.assertEqual(data["version"], "4.5.19")
        self.assertIn("kronaz", data)
        self.assertFalse(data["kronaz"]["enabled"])
        self.assertEqual(data["kronaz"]["status"], "stopped")
        # Alur Satoshion + Aviso tidak berubah: field lama tetap ada.
        self.assertIn("balance_sats", data)
        self.assertIn("total_verified_claims", data)
        self.assertIn("aviso", data)

    def test_combined_health_degraded_when_kronaz_blocked(self):
        eng = server.KronazEngine()
        server.kronaz_engine = eng
        eng._set_last_task("crane", "blocked",
                           "Crane: tantangan captcha")
        client = server.app.test_client()
        try:
            data = client.get("/").get_json()
            self.assertEqual(data["health"], "degraded")
            tasks = [i["task"] for i in data["issues"]]
            self.assertIn("kronaz-crane", tasks)
            html = client.get("/status").data.decode()
            self.assertIn("ADA MASALAH", html)
            self.assertIn("Kronaz Crane", html)
            self.assertIn("START KRONAZ", html)
            self.assertIn("STOP KRONAZ", html)
        finally:
            eng.last_tasks = {}

    def test_status_page_shows_kronaz_card(self):
        client = server.app.test_client()
        html = client.get("/status").data.decode()
        self.assertIn("ENGINE KRONAZ", html)
        self.assertIn("START KRONAZ", html)


class TestKronazPin(unittest.TestCase):
    """v4.2: login kena PIN -> waiting_for_pin, PIN dikirim lewat
    /kronaz/control (JSON/form) atau formulir /status. PIN tidak
    pernah muncul di log/JSON. Kode dummy "123456" hanya untuk test.

    JUJUR: bot.php TIDAK PUNYA endpoint kirim PIN, jadi "PIN benar"
    di sini berarti percobaan login ulang setelah kode berhasil
    (situs tidak lagi minta PIN) — bukan submit kode ke endpoint."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_history = server.HISTORY_FILE
        server.HISTORY_FILE = os.path.join(self._tmp.name, "history.json")
        self._orig_token = server.Config.status_token
        self._orig_email = server.Config.kronaz_email
        self._orig_pass = server.Config.kronaz_password
        self._orig_enabled = server.Config.kronaz_enabled
        self._orig_engine = server.kronaz_engine
        server.Config.status_token = ""
        server.Config.kronaz_email = "kronaz@example.com"
        server.Config.kronaz_password = "pass1"
        server.Config.kronaz_enabled = False
        self._engines = []
        self._patcher = None

    def tearDown(self):
        for eng in self._engines:
            try:
                eng.request_stop()
            except Exception:
                pass
            t = getattr(eng, "thread", None)
            if t is not None:
                t.join(timeout=3)
        if self._patcher is not None:
            try:
                self._patcher.stop()
            except Exception:
                pass
        server.kronaz_engine = self._orig_engine
        server.Config.kronaz_enabled = self._orig_enabled
        server.Config.kronaz_password = self._orig_pass
        server.Config.kronaz_email = self._orig_email
        server.Config.status_token = self._orig_token
        server.HISTORY_FILE = self._orig_history
        self._tmp.cleanup()

    def _wait(self, cond, timeout=5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if cond():
                return True
            time.sleep(0.05)
        return cond()

    def _handler_factory(self, always_pin=False):
        """Fake Kronaz: login pertama kena PIN ("2fa required");
        login berikutnya (setelah PIN dikirim) berhasil — kecuali
        always_pin=True (situs tetap minta PIN). Crane dibuat
        SUKSES (klaim terverifikasi) supaya engine tetap "running"
        setelah login — kalau Crane selalu gagal, engine cepat masuk
        backoff dan fase "running" tidak sempat teramati."""
        state = {"authed": False, "logins": 0, "me_calls": 0,
                 "crane_gets": 0}

        def handler(method, url, **kwargs):
            now_ms = int(time.time() * 1000)
            if url == "https://kronaz.com/?ref=13859":
                return FakeResponse("ref ok")
            if url == "https://kronaz.com/api/me":
                if state["authed"]:
                    state["me_calls"] += 1
                    bal = 12345 if state["me_calls"] == 1 else 12345.25
                    return FakeResponse(json.dumps(
                        {"user": dict(KRONAZ_USER, balance=bal)}))
                return FakeResponse('{"error":"Unauthorized"}', 401)
            if url == "https://kronaz.com/api/auth/login":
                state["logins"] += 1
                if always_pin or state["logins"] == 1:
                    return FakeResponse(
                        json.dumps({"error": "2fa required"}))
                state["authed"] = True
                return FakeResponse(json.dumps({"user": KRONAZ_USER}))
            if url == "https://kronaz.com/api/experience/daily":
                return FakeResponse(json.dumps({"ok": True}))
            if url == "https://kronaz.com/api/crane" and method == "GET":
                state["crane_gets"] += 1
                if state["crane_gets"] == 1:
                    return FakeResponse(json.dumps(
                        _kronaz_crane_state(now_ms, now_ms - 60000)))
                return FakeResponse(json.dumps(
                    _kronaz_crane_state(now_ms, now_ms + 120000,
                                        last_id=55)))
            if url == "https://kronaz.com/api/crane/prepare":
                return FakeResponse(json.dumps({"required": False}))
            if url == "https://kronaz.com/api/crane/claim":
                return FakeResponse(json.dumps(
                    {"claim": {"id": 55, "reward": 2500,
                               "flight": json.dumps({"land": now_ms})},
                     "now": now_ms}))
            if url == "https://kronaz.com/api/crane/finish":
                return FakeResponse("OK")
            return FakeResponse("not found", 404)

        return state, handler

    def _start_engine(self, always_pin=False):
        """Jalankan run_loop ASLI dengan HTTP fake. Patch
        requests.Session selama test supaya client engine memakai
        FakeSession."""
        _, handler = self._handler_factory(always_pin=always_pin)
        self._patcher = mock.patch.object(
            server.requests, "Session",
            return_value=FakeSession(handler))
        self._patcher.start()
        eng = server.KronazEngine()
        eng._sleep_interruptible = lambda s: True
        eng._sleep_with_keepalive = lambda s: True
        self._engines.append(eng)
        t = threading.Thread(target=eng.run_loop, daemon=True)
        eng.thread = t
        t.start()
        self.assertTrue(
            self._wait(lambda: eng.phase == "waiting_for_pin"),
            "engine tidak masuk waiting_for_pin")
        return eng

    def test_engine_waits_for_pin(self):
        eng = self._start_engine()
        self.assertEqual(eng.phase, "waiting_for_pin")
        self.assertTrue(eng.thread.is_alive())
        snap = eng.snapshot()
        self.assertEqual(snap["status"], "waiting_for_pin")
        self.assertEqual(snap["health"], "degraded")
        issues = [i for i in snap["issues"]
                  if i["task"] == "kronaz-login"]
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["outcome"], "waiting_for_pin")
        # Tanpa PIN, engine tetap menunggu (tidak spam login):
        # tidak ada POST login kedua setelah masuk waiting_for_pin.
        posts = [c for c in eng.client.session.calls
                 if c[0] == "POST"
                 and c[1].endswith("/api/auth/login")]
        self.assertEqual(len(posts), 1)  # hanya POST login pertama

    def test_pin_correct_retries_login_and_continues(self):
        eng = self._start_engine()
        ok, msg = eng.request_pin("123456")
        self.assertTrue(ok)
        self.assertIn("dicoba ulang", msg)
        self.assertTrue(
            self._wait(lambda: eng.phase == "running"),
            "engine tidak lanjut setelah PIN")
        # Saldo dibaca saat login (123.45 RUB); ronde Crane yang
        # sudah jalan bisa menaikkannya sedikit (123.4525 RUB).
        self.assertIsNotNone(eng.balance)
        self.assertGreaterEqual(eng.balance, 123.45)
        self.assertIsNone(eng.pin_error)

    def test_pin_still_challenged_stays_waiting_and_code_never_logged(self):
        eng = self._start_engine(always_pin=True)
        ok, msg = eng.request_pin("123456")
        self.assertTrue(ok)
        self.assertTrue(
            self._wait(lambda: eng.pin_error is not None),
            "pin_error tidak terisi saat tantangan tetap muncul")
        self.assertEqual(eng.phase, "waiting_for_pin")
        self.assertTrue(eng.thread.is_alive())
        self.assertIn("masih muncul", eng.pin_error)
        # PIN TIDAK PERNAH muncul di log/JSON.
        blob = json.dumps(eng.snapshot()) + "\n".join(eng.log_lines)
        self.assertNotIn("123456", blob)

    def test_pin_control_json_and_form(self):
        eng = self._start_engine()
        server.kronaz_engine = eng
        client = server.app.test_client()
        # Form POST dengan PIN -> redirect 302 (bukan 400 — form
        # selalu redirect); engine lanjut setelah login ulang.
        r = client.post("/kronaz/control",
                        data={"action": "pin", "code": "123456"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/status"))
        self.assertTrue(self._wait(lambda: eng.phase == "running"))
        # PIN tidak muncul di respons JSON kontrol.
        r2 = client.post("/kronaz/control",
                         json={"action": "stop"})
        self.assertEqual(r2.status_code, 200)
        self.assertNotIn("123456", r2.get_data(as_text=True))

    def test_pin_control_token_protection(self):
        server.Config.status_token = "tok-xyz"
        client = server.app.test_client()
        self.assertEqual(
            client.post("/kronaz/control",
                        json={"action": "pin", "code": "123456"})
            .status_code, 401)
        self.assertEqual(
            client.post("/kronaz/control",
                        json={"action": "pin", "code": "123456"},
                        headers={"X-Status-Token": "salah"})
            .status_code, 401)
        eng = self._start_engine()
        server.kronaz_engine = eng
        r = client.post("/kronaz/control",
                        json={"action": "pin", "code": "123456"},
                        headers={"X-Status-Token": "tok-xyz"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self._wait(lambda: eng.phase == "running"))

    def test_pin_when_not_waiting_400(self):
        client = server.app.test_client()
        r = client.post("/kronaz/control",
                        json={"action": "pin", "code": "123456"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("tidak sedang menunggu", r.get_json()["message"])

    def test_pin_empty_code_400(self):
        eng = self._start_engine()
        server.kronaz_engine = eng
        client = server.app.test_client()
        r = client.post("/kronaz/control",
                        json={"action": "pin", "code": "   "})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(eng.phase, "waiting_for_pin")

    def test_status_page_shows_pin_form_when_waiting(self):
        eng = self._start_engine()
        server.kronaz_engine = eng
        client = server.app.test_client()
        html = client.get("/status").data.decode()
        self.assertIn("WAITING_FOR_PIN", html)
        self.assertIn("KIRIM PIN", html)
        self.assertIn("Kode PIN dari email", html)
        self.assertIn("ADA MASALAH", html)
        data = client.get("/").get_json()
        self.assertEqual(data["health"], "degraded")
        self.assertEqual(data["kronaz"]["status"], "waiting_for_pin")

    def test_captcha_challenge_blocks_engine(self):
        """Tantangan captcha murni -> blocked (bukan waiting_for_pin),
        loop berhenti, TIDAK ditebak/solve."""
        def handler(method, url, **kwargs):
            if url == "https://kronaz.com/?ref=13859":
                return FakeResponse("ref ok")
            if url == "https://kronaz.com/api/me":
                return FakeResponse('{"error":"Unauthorized"}', 401)
            if url == "https://kronaz.com/api/auth/login":
                return FakeResponse(
                    json.dumps({"error": "captcha required"}))
            return FakeResponse("not found", 404)

        patcher = mock.patch.object(
            server.requests, "Session",
            return_value=FakeSession(handler))
        patcher.start()
        self._patcher = patcher
        eng = server.KronazEngine()
        eng._sleep_interruptible = lambda s: True
        eng._sleep_with_keepalive = lambda s: True
        self._engines.append(eng)
        t = threading.Thread(target=eng.run_loop, daemon=True)
        eng.thread = t
        t.start()
        self.assertTrue(
            self._wait(lambda: eng.phase == "blocked"),
            "engine tidak masuk blocked saat captcha")
        self.assertIn("captcha", (eng.blocked_reason or "").lower())
        self.assertEqual(eng.snapshot()["health"], "degraded")
        # Loop berhenti (bukan jalan terus): thread keluar sendiri.
        t.join(timeout=3)
        self.assertFalse(t.is_alive())


# ---------------------------------------------------------------------------
# SeoFast (v4.3) — engine keempat: Surfing + Surat + Transitions +
# YouTube jalur DESKTOP seo-fast.bz. TIDAK ADA klaim sungguhan di sini:
# semua HTTP dimock. Login mengikuti login.js (l_entrance dari /login,
# POST ajax/ajax_login.php, sukses = respons '0').
# ---------------------------------------------------------------------------

SEOFAST_LOGIN_PAGE = (
    "<html><head><script> var l_entrance = $.trim('861B79CC3F0C194BE888A4E3422B5F01'); "
    "var val_entrance = '77e9f5524a9fb20ca14db2312cb0907d'; </script></head>"
    "<body><form method='POST' onsubmit=\"return login('1'); return false;\">"
    "<input id='logusername'><input id='logpassword'></form></body></html>"
)

SEOFAST_LOGIN_PAGE_CAPTCHA = (
    "<html><head><script> var l_entrance = $.trim('861B79CC3F0C194BE888A4E3422B5F01'); "
    "</script></head><body>"
    "<div id='captcha-container'></div>"
    "<form method='POST' onsubmit=\"return login('1'); return false;\">"
    "</form></body></html>"
)

SEOFAST_HOME_LOGGED_IN = "<html><body><a onclick=\"exit_us(1)\">Выход</a></body></html>"
SEOFAST_HOME_LOGGED_OUT = "<html><body><a href='/login'>Вход</a></body></html>"
# v4.3.7: homepage login dengan saldo di sidebar — label "Основной
# счёт" + digit terpisah di elemen ("78." dan "4416") + akun iklan
# "Рекламный счёт 0 Рублей" (saldo live nealzzcr, teramati di
# browser login 8 Des 2026 17:08 WIB).
SEOFAST_HOME_BALANCE = (
    "<html><body><a onclick=\"exit_us(1)\">Выход</a>"
    "<div>Вывести средства</div><div>Основной счёт</div>"
    "<div><span>78.</span><span>4416</span> Рублей</div>"
    "<div>Рекламный счёт 0 Рублей</div></body></html>")

SEOFAST_SURFING_ROWS = (
    "<table>"
    "<tr><td><a onclick=\"start_surfing_go('475292');\">Banner</a></td>"
    "<td><span class='price_pay' title='Оплата'>0.03 руб.</span> "
    "<span title='Просмотреть секунд'>60 сек.</span></td></tr>"
    "<tr><td><a onclick=\"start_transitions('131410');\">Кулинарный уголок</a></td>"
    "<td><span class='price_pay' title='Оплата'>0.03 руб.</span> "
    "<span title='Просмотреть секунд'>60 сек.</span></td></tr>"
    "<tr><td><a onclick=\"start_transitions('229936');\">Iklan B</a></td>"
    "<td><span class='price_pay' title='Оплата'>0.05 руб.</span> "
    "<span title='Просмотреть секунд'>10 сек.</span></td></tr>"
    "</table>"
)

SEOFAST_MAILS_ROWS = (
    "<table>"
    "<tr><td><a onclick=\"start_mails_go('881');\">Surat A</a></td>"
    "<td><span class='price_pay' title='Оплата'>0.02 руб.</span></td></tr>"
    "</table>"
)

SEOFAST_YOUTUBE_ROWS = (
    "<table>"
    "<tr><td><a onclick=\"func_js['go-jump']('timer_ads_5683171', '5683171', 30, "
    "'abc123hash', '1');\">Video A</a></td>"
    "<td><span class='price_pay' title='Оплата'>0.30 руб.</span></td></tr>"
    "</table>"
)

SEOFAST_YOUTUBE_ROWS_LOGGED_OUT = (
    "<table><tr><td><a onclick=\"go_login('5683171');\">Video A</a></td>"
    "<td>Войдите в аккаунт для работы</td></tr></table>"
)


class TestSeoFastParsers(unittest.TestCase):
    def test_parse_rub(self):
        self.assertEqual(parse_rub("0.03"), 0.03)
        self.assertEqual(parse_rub("1.000"), 1.0)
        self.assertEqual(parse_rub("1,5"), 1.5)
        self.assertEqual(parse_rub("1 234,56"), 1234.56)
        self.assertEqual(parse_rub(" 0.07 "), 0.07)
        self.assertIsNone(parse_rub("abc"))
        self.assertIsNone(parse_rub(""))
        self.assertIsNone(parse_rub(None))

    def test_l_entrance_extraction(self):
        self.assertEqual(
            SeoFastClient.extract_l_entrance(SEOFAST_LOGIN_PAGE),
            "861B79CC3F0C194BE888A4E3422B5F01")
        self.assertEqual(
            SeoFastClient.extract_val_entrance(SEOFAST_LOGIN_PAGE),
            "77e9f5524a9fb20ca14db2312cb0907d")
        self.assertIsNone(
            SeoFastClient.extract_l_entrance("<html>tanpa token</html>"))

    def test_captcha_widget_detection(self):
        # Script onloadFunction global SELALU ada — bukan bukti widget.
        self.assertFalse(SeoFastClient._page_has_captcha_widget(
            SEOFAST_LOGIN_PAGE))
        self.assertFalse(SeoFastClient._page_has_captcha_widget(
            "<script>window.smartCaptcha.render(container, "
            "{sitekey: 'x'})</script>"))
        self.assertTrue(SeoFastClient._page_has_captcha_widget(
            SEOFAST_LOGIN_PAGE_CAPTCHA))

    def test_is_logged(self):
        self.assertTrue(SeoFastClient.is_logged(SEOFAST_HOME_LOGGED_IN))
        self.assertFalse(SeoFastClient.is_logged(SEOFAST_HOME_LOGGED_OUT))
        self.assertFalse(SeoFastClient.is_logged(""))

    def test_parse_surfing_and_transitions_rows(self):
        surf = SeoFastClient.parse_surfing_tasks(SEOFAST_SURFING_ROWS)
        self.assertEqual(len(surf), 1)
        self.assertEqual(surf[0]["id"], "475292")
        self.assertAlmostEqual(surf[0]["price_rub"], 0.03)
        self.assertEqual(surf[0]["timer_s"], 60)
        trans = SeoFastClient.parse_transitions_tasks(SEOFAST_SURFING_ROWS)
        self.assertEqual(len(trans), 2)
        self.assertEqual(trans[0]["id"], "131410")
        self.assertEqual(trans[0]["timer_s"], 60)
        self.assertEqual(trans[1]["id"], "229936")
        self.assertAlmostEqual(trans[1]["price_rub"], 0.05)
        self.assertEqual(trans[1]["timer_s"], 10)

    def test_parse_mails_rows(self):
        mails = SeoFastClient.parse_mails_tasks(SEOFAST_MAILS_ROWS)
        self.assertEqual(len(mails), 1)
        self.assertEqual(mails[0]["id"], "881")
        self.assertAlmostEqual(mails[0]["price_rub"], 0.02)
        self.assertNotIn("timer_s", mails[0])

    def test_parse_youtube_rows(self):
        tasks = SeoFastClient.parse_youtube_tasks(SEOFAST_YOUTUBE_ROWS)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["id"], "5683171")
        self.assertEqual(tasks[0]["time_s"], 30)
        self.assertEqual(tasks[0]["hash"], "abc123hash")
        self.assertEqual(tasks[0]["type_viev"], "1")

    def test_youtube_logged_out_has_no_tasks(self):
        # go_login = sesi mati: parser TIDAK boleh mengarang task.
        self.assertEqual(SeoFastClient.parse_youtube_tasks(
            SEOFAST_YOUTUBE_ROWS_LOGGED_OUT), [])
        self.assertTrue(SeoFastClient._looks_logged_out(
            SEOFAST_YOUTUBE_ROWS_LOGGED_OUT))
        self.assertFalse(SeoFastClient._looks_logged_out(
            SEOFAST_YOUTUBE_ROWS))

    def test_button_url_extraction(self):
        self.assertEqual(
            SeoFastClient._button_url(
                '<a href="https://example.com/ad?x=1" class="btn">Go</a>'),
            "https://example.com/ad?x=1")
        self.assertIsNone(SeoFastClient._button_url(""))
        self.assertIsNone(SeoFastClient._button_url("<div>tanpa link</div>"))


class TestSeoFastClient(unittest.TestCase):
    def _client(self, handler):
        return SeoFastClient(lambda m: None, session=FakeSession(handler))

    def _login_handler(self, login_body="0", home=SEOFAST_HOME_LOGGED_IN,
                       login_page=SEOFAST_LOGIN_PAGE):
        def handler(method, url, **kwargs):
            if url == "https://seo-fast.bz/login":
                return FakeResponse(login_page)
            if url == "https://seo-fast.bz/ajax/ajax_login.php":
                data = kwargs.get("data") or {}
                # l_entrance dari halaman WAJIB dikirim (bukan hardcode
                # di client — test menegaskan token dibaca dari /login).
                assert data.get("sf") == (
                    "861B79CC3F0C194BE888A4E3422B5F01"), data
                assert data.get("logusername") == "user@example.com"
                assert "logpassword" in data
                return FakeResponse(login_body)
            if url == "https://seo-fast.bz/":
                return FakeResponse(home)
            return FakeResponse("not found", 404)
        return handler

    def test_login_ok(self):
        client = self._client(self._login_handler())
        kind, payload = client.login("user@example.com", "secret")
        self.assertEqual(kind, "ok")
        self.assertIn("Выход", payload)

    def test_login_ok_and_referral_visited(self):
        seen = []

        def handler(method, url, **kwargs):
            seen.append(url)
            if url == "https://seo-fast.ru/?r=3212676":
                return FakeResponse("ref ok")
            return self._login_handler()(method, url, **kwargs)

        client = self._client(handler)
        kind, payload = client.login("user@example.com", "secret")
        self.assertEqual(kind, "ok")
        self.assertIn("Выход", payload)
        # Link pendaftaran dikunjungi SEBELUM /login (urutan panggilan).
        self.assertLess(
            seen.index("https://seo-fast.ru/?r=3212676"),
            seen.index("https://seo-fast.bz/login"))

    def test_referral_failure_never_blocks_login(self):
        def handler(method, url, **kwargs):
            if url == "https://seo-fast.ru/?r=3212676":
                return FakeResponse("nope", 500)
            return self._login_handler()(method, url, **kwargs)

        client = self._client(handler)
        kind, payload = client.login("user@example.com", "secret")
        self.assertEqual(kind, "ok")
        self.assertIn("Выход", payload)

    def test_referral_url_constant(self):
        self.assertEqual(server.SEOFAST_REFERRAL_URL,
                         "https://seo-fast.ru/?r=3212676")
        self.assertEqual(server.SEOFAST_REFERRAL_CODE, "3212676")

    def test_visit_referral_log_never_says_referral(self):
        seen = []
        client = SeoFastClient(
            seen.append,
            session=FakeSession(lambda m, u, **k: FakeResponse("ok")))
        self.assertTrue(client.visit_referral())
        self.assertTrue(all("referral" not in m.lower() for m in seen))
        seen.clear()
        client2 = SeoFastClient(
            seen.append,
            session=FakeSession(
                lambda m, u, **k: FakeResponse("nope", 500)))
        self.assertFalse(client2.visit_referral())
        self.assertTrue(all("referral" not in m.lower() for m in seen))

    def test_login_rejected_with_server_message(self):
        client = self._client(self._login_handler(
            login_body="Неверные данные - Логин(email)/пароль"))
        kind, payload = client.login("user@example.com", "salah")
        self.assertEqual(kind, "err")
        self.assertIn("Неверные данные", payload)

    def test_login_captcha_widget_blocks(self):
        client = self._client(self._login_handler(
            login_page=SEOFAST_LOGIN_PAGE_CAPTCHA))
        kind, payload = client.login("user@example.com", "secret")
        self.assertEqual(kind, "captcha")
        self.assertIn("SmartCaptcha", payload)

    def test_login_missing_l_entrance(self):
        client = self._client(self._login_handler(
            login_page="<html><body>tanpa token</body></html>"))
        kind, payload = client.login("user@example.com", "secret")
        self.assertEqual(kind, "err")
        self.assertIn("l_entrance", payload)

    def test_login_zero_but_session_not_formed(self):
        client = self._client(self._login_handler(
            home=SEOFAST_HOME_LOGGED_OUT))
        kind, payload = client.login("user@example.com", "secret")
        self.assertEqual(kind, "err")
        self.assertIn("sesi tidak terbentuk", payload)

    def test_ensure_login_uses_live_session(self):
        calls = {"login_posts": 0}

        def handler(method, url, **kwargs):
            if url == "https://seo-fast.bz/":
                return FakeResponse(SEOFAST_HOME_LOGGED_IN)
            if url == "https://seo-fast.bz/ajax/ajax_login.php":
                calls["login_posts"] += 1
                return FakeResponse("0")
            return FakeResponse("not found", 404)

        client = self._client(handler)
        kind, _ = client.ensure_login("user@example.com", "secret")
        self.assertEqual(kind, "ok")
        self.assertEqual(calls["login_posts"], 0)

    def test_fetch_balance_homepage_html(self):
        """v4.3.7: saldo dari parse HTML homepage login — label
        "Основной счёт" + digit terpisah di elemen ("78." dan
        "4416") + "Рекламный счёт 0 Рублей" di sebelahnya -> 78.4416
        (bukan 0)."""
        client = self._client(lambda m, u, **k: FakeResponse("x"))
        self.assertEqual(
            client.fetch_balance(SEOFAST_HOME_BALANCE), 78.4416)

    def test_fetch_balance_plain(self):
        client = self._client(lambda m, u, **k: FakeResponse("x"))
        self.assertEqual(client.fetch_balance(
            "<html><body><a>Выход</a>"
            "Основной счёт 78.4416 Рублей</body></html>"), 78.4416)

    def test_fetch_balance_mystat_variant(self):
        """v4.3.7: varian /mystat — label yang sama di konten utama
        -> 78.4416."""
        client = self._client(lambda m, u, **k: FakeResponse("x"))
        self.assertEqual(client.fetch_balance(
            "<html><body><a>Выход</a><h1>Основной счёт 78.4416 "
            "Рублей</h1></body></html>"), 78.4416)

    def test_fetch_balance_no_balance_returns_none(self):
        client = self._client(lambda m, u, **k: FakeResponse("x"))
        self.assertIsNone(client.fetch_balance(
            "<html><body><a>Выход</a><div>Главная</div></body></html>"))

    def test_fetch_balance_advertising_only_returns_none(self):
        """v4.3.7: HANYA "Рекламный счёт 0 Рублей" (tanpa
        "Основной") -> None, BUKAN 0."""
        client = self._client(lambda m, u, **k: FakeResponse("x"))
        self.assertIsNone(client.fetch_balance(
            "<html><body><a>Выход</a>"
            "Рекламный счёт 0 Рублей</body></html>"))

    def test_fetch_balance_logged_out_html_returns_none(self):
        """v4.3.7: HTML berisi label saldo tapi TANPA "Выход"
        (sesi mati) -> None, jangan parse angka halaman logout."""
        client = self._client(lambda m, u, **k: FakeResponse("x"))
        self.assertIsNone(client.fetch_balance(
            "<html><body>Основной счёт 78.4416 Рублей</body></html>"))

    def test_fetch_balance_gets_homepage(self):
        """v4.3.7: tanpa argumen -> GET / segar, parse HTML-nya."""
        def handler(method, url, **kwargs):
            if url == "https://seo-fast.bz/":
                return FakeResponse(SEOFAST_HOME_BALANCE)
            return FakeResponse("not found", 404)

        client = self._client(handler)
        self.assertEqual(client.fetch_balance(), 78.4416)

    def test_fetch_balance_falls_back_to_mystat(self):
        """v4.3.7: GET / login tapi tanpa saldo -> fallback GET
        /mystat -> 78.4416; berhenti di halaman pertama yang
        menghasilkan angka valid."""
        seen = []

        def handler(method, url, **kwargs):
            seen.append(url)
            if url == "https://seo-fast.bz/":
                return FakeResponse(SEOFAST_HOME_LOGGED_IN)
            if url == "https://seo-fast.bz/mystat":
                return FakeResponse(
                    "<html><body><a>Выход</a>Основной счёт "
                    "78.4416 Рублей</body></html>")
            return FakeResponse("not found", 404)

        client = self._client(handler)
        self.assertEqual(client.fetch_balance(), 78.4416)
        self.assertEqual(seen, ["https://seo-fast.bz/",
                                "https://seo-fast.bz/mystat"])

    def test_fetch_balance_never_calls_infoall(self):
        """v4.3.7: infoall.php KELUAR dari jalur fetch_balance —
        tidak satu pun request ke infoall.php, walau saldo gagal."""
        seen = []

        def handler(method, url, **kwargs):
            seen.append(url)
            if url == "https://seo-fast.bz/":
                return FakeResponse(SEOFAST_HOME_LOGGED_IN)
            return FakeResponse("not found", 404)

        client = self._client(handler)
        self.assertIsNone(client.fetch_balance())
        self.assertFalse(any("infoall.php" in u for u in seen), seen)

    def test_parse_homepage_balance_formats(self):
        parse = SeoFastClient.parse_homepage_balance
        self.assertEqual(parse(
            "<html><body>Выход Основной счёт 78.4416 Рублей"
            "</body></html>"), 78.4416)
        # Digit terpisah ("78." + "4416") -> strip_tags sisip spasi.
        self.assertEqual(parse(
            "<html><body>Выход Основной счёт <span>78.</span>"
            "<span>4416</span> Рублей</body></html>"), 78.4416)
        self.assertEqual(parse(
            "<html><body>Выход Основной счёт 1 234,56 Рублей"
            "</body></html>"), 1234.56)
        self.assertIsNone(parse(
            "<html><body>Выход Рекламный счёт 0 Рублей</body></html>"))
        self.assertIsNone(parse(
            "<html><body>Выход <div>Главная</div></body></html>"))
        # Label di dalam <script> TIDAK dihitung (sudah dibuang).
        self.assertEqual(parse(
            "<html><head><script>var x='Основной счёт 999 Рублей';"
            "</script></head><body>Выход Основной счёт 5.25 Рублей"
            "</body></html>"), 5.25)

    def test_fetch_balance_homepage_no_label_logs_specific(self):
        """v4.3.7: GET / login tapi tanpa label saldo -> None + log
        spesifik (halaman mana, "Выход" ada, label tidak ditemukan)
        — bukan "tidak terbaca" generik."""
        seen = []

        def handler(method, url, **kwargs):
            return FakeResponse(SEOFAST_HOME_LOGGED_IN)

        client = SeoFastClient(seen.append,
                               session=FakeSession(handler))
        self.assertIsNone(client.fetch_balance())
        self.assertTrue(any("/" in m and "Выход" in m and "label" in m
                            for m in seen), seen)

    def test_parse_infoall_balance_formats(self):
        self.assertEqual(SeoFastClient.parse_infoall_balance("10.50|1234"),
                         (10.50, "ok"))
        self.assertEqual(SeoFastClient.parse_infoall_balance("0.27|0"),
                         (0.27, "ok"))
        self.assertEqual(SeoFastClient.parse_infoall_balance("10.50"),
                         (10.50, "ok"))
        self.assertEqual(
            SeoFastClient.parse_infoall_balance("1 234,56|7"),
            (1234.56, "ok"))
        self.assertEqual(SeoFastClient.parse_infoall_balance(""),
                         (None, "empty"))
        self.assertEqual(SeoFastClient.parse_infoall_balance("abc"),
                         (None, "unknown_format"))

    def test_fetch_balance_logged_out_page_logs_session_dead(self):
        """v4.3.7: GET / mengembalikan HTML menu TANPA "Выход"
        (sesi mati) -> None + log spesifik sesi mati (bukan
        "tidak terbaca" generik)."""
        seen = []

        def handler(method, url, **kwargs):
            return FakeResponse(
                "<ul class='menu_line_bot'><li>menu</li></ul>")

        client = SeoFastClient(seen.append,
                               session=FakeSession(handler))
        self.assertIsNone(client.fetch_balance())
        self.assertTrue(any("Выход" in m and "sesi mati" in m
                            for m in seen), seen)
        self.assertFalse(any("tidak terbaca: format" in m for m in seen))

    def test_parse_infoall_balance_html_menu(self):
        self.assertEqual(
            SeoFastClient.parse_infoall_balance(
                "<ul class='menu_line_bot'><li>x</li></ul>"),
            (None, "html"))
        self.assertEqual(
            SeoFastClient.parse_infoall_balance(
                "<html><body>menu</body></html>"),
            (None, "html"))

    def test_surfing_start_ok(self):
        def handler(method, url, **kwargs):
            if url.endswith("/site_surfing/ajax/ajax_surfing_all.php"):
                data = kwargs.get("data") or {}
                self.assertEqual(data.get("sf"), "viewing_surfing")
                self.assertEqual(data.get("id"), "475292")
                return FakeResponse(json.dumps({
                    "success": True,
                    "button": '<a href="https://example.com/ad">Go</a>'}))
            return FakeResponse("not found", 404)

        client = self._client(handler)
        self.assertEqual(client.surfing_start("475292"),
                         ("ok", "https://example.com/ad"))

    def test_surfing_start_rejected(self):
        """v4.3.4: penolakan terstruktur ({success:false}) -> kind
        "rejected" (bukan "err") supaya engine menandai task MATI."""
        def handler(method, url, **kwargs):
            return FakeResponse(json.dumps(
                {"success": False, "text": "Лимит просмотров"}))

        client = self._client(handler)
        kind, msg = client.surfing_start("475292")
        self.assertEqual(kind, "rejected")
        self.assertIn("Лимит", msg)

    def test_surfing_start_server_refusal_verbatim(self):
        """Payload penolakan live 8 Des 2026 (Surfing #335388):
        {"success": false, "error": true, "text": "Что-то пошло не
        так [1]"} — teks server ditampilkan APA ADANYA (bukan
        diganti pesan generik, bukan dianggap captcha / tidak ada
        task). Request start sudah terverifikasi identik dengan
        head.js, jadi ini penolakan sisi server."""
        def handler(method, url, **kwargs):
            return FakeResponse(json.dumps(
                {"success": False, "error": True,
                 "text": "Что-то пошло не так [1]"}))

        client = self._client(handler)
        kind, msg = client.surfing_start("335388")
        self.assertEqual(kind, "rejected")
        self.assertEqual(msg, "Что-то пошло не так [1]")

    def test_mails_start_ok_no_claim_endpoint(self):
        def handler(method, url, **kwargs):
            if url.endswith("/site_mails/ajax/ajax_mails_all.php"):
                data = kwargs.get("data") or {}
                self.assertEqual(data.get("sf"), "viewing_mails")
                return FakeResponse(json.dumps(
                    {"success": True, "button": ""}))
            return FakeResponse("not found", 404)

        client = self._client(handler)
        kind, url = client.mails_start("881")
        self.assertEqual(kind, "ok")
        self.assertIsNone(url)

    def test_transitions_claim_zero_means_paid(self):
        def handler(method, url, **kwargs):
            if url.endswith("/site_transitions/ajax/ajax_transitions_all.php"):
                data = kwargs.get("data") or {}
                self.assertEqual(data.get("sf"), "test_pay")
                self.assertEqual(data.get("id"), "131410")
                return FakeResponse("0")
            if url.endswith("viewing_transitions.php"):
                return FakeResponse(json.dumps({
                    "success": True,
                    "button": '<a href="https://example.com/t">Go</a>'}))
            return FakeResponse("not found", 404)

        client = self._client(handler)
        self.assertEqual(client.transitions_start("131410"),
                         ("ok", "https://example.com/t"))
        # data == '0' = DIBAYAR (logika terbalik — '0' bukan gagal).
        self.assertEqual(client.transitions_claim("131410"), ("paid", None))

    def test_transitions_claim_nonzero_means_not_paid(self):
        def handler(method, url, **kwargs):
            return FakeResponse("1")

        client = self._client(handler)
        kind, _ = client.transitions_claim("131410")
        self.assertEqual(kind, "not_paid")

    def test_youtube_start_and_claim(self):
        def handler(method, url, **kwargs):
            if url.endswith("/site_youtube/ajax/ajax_youtube_nobd.php"):
                data = kwargs.get("data") or {}
                self.assertEqual(data.get("sf"), "start_youtube_view_y")
                self.assertEqual(data.get("id"), "5683171")
                self.assertEqual(data.get("hash"), "abc123hash")
                self.assertEqual(data.get("go-jump"), "true")
                self.assertEqual(data.get("type_viev"), "1")
                return FakeResponse(json.dumps({
                    "success": True, "url": "https://example.com/video",
                    "hash": "hash-resp-9"}))
            if url.endswith("/statica/ajax/ajax-youtube-external.php"):
                data = kwargs.get("data") or {}
                # Klaim memakai hash dari RESPONS start, bukan daftar.
                self.assertEqual(data.get("hash"), "hash-resp-9")
                return FakeResponse(json.dumps({"result": "success"}))
            return FakeResponse("not found", 404)

        client = self._client(handler)
        self.assertEqual(
            client.youtube_start("5683171", "abc123hash", "1"),
            ("ok", ("https://example.com/video", "hash-resp-9")))
        self.assertEqual(client.youtube_claim("hash-resp-9"),
                         ("paid", None))

    def test_youtube_claim_not_success(self):
        def handler(method, url, **kwargs):
            return FakeResponse(json.dumps({"result": "error"}))

        client = self._client(handler)
        kind, _ = client.youtube_claim("hash-x")
        self.assertEqual(kind, "not_paid")

    def test_captcha_in_ajax_response(self):
        def handler(method, url, **kwargs):
            return FakeResponse("Подтвердите, что вы не робот — captcha")

        client = self._client(handler)
        kind, msg = client.surfing_start("475292")
        self.assertEqual(kind, "captcha")
        self.assertIn("captcha", msg.lower())


class _SeoFastEngineCase(unittest.TestCase):
    """Engine + FakeSession; sleep di-stub (timer tidak benar-benar
    ditunggu — seperti TestKronazSurfing)."""

    def _engine(self, handler):
        eng = server.SeoFastEngine()
        eng.client = SeoFastClient(lambda m: None,
                                   session=FakeSession(handler))
        eng._sleep_interruptible = lambda s: True
        return eng

    @staticmethod
    def _home_balance_html(value):
        """Homepage login dengan saldo `value` RUB (v4.3.7)."""
        return ("<html><body><a>Выход</a>Основной счёт "
                f"{value} Рублей</body></html>")

    def _balances(self, values):
        """Handler GET / yang mengembalikan saldo berurutan (v4.3.7:
        tiap bacaan saldo = 1 GET / segar, parse HTML homepage)."""
        state = {"i": 0}

        def balance():
            value = values[min(state["i"], len(values) - 1)]
            state["i"] += 1
            return FakeResponse(self._home_balance_html(value))

        return balance

    def _lists_handler(self, balance, surfing_rows=SEOFAST_SURFING_ROWS,
                       mails_rows=SEOFAST_MAILS_ROWS,
                       youtube_rows=SEOFAST_YOUTUBE_ROWS):
        def handler(method, url, **kwargs):
            if url == "https://seo-fast.bz/":
                return balance()
            if url == "https://seo-fast.bz/work_surfing":
                return FakeResponse(surfing_rows)
            if url == "https://seo-fast.bz/work_mails":
                return FakeResponse(mails_rows)
            if url == "https://seo-fast.bz/work_youtube":
                return FakeResponse(youtube_rows)
            if url == "https://example.com/ad":
                return FakeResponse("<html>iklan</html>")
            if url == "https://example.com/t":
                return FakeResponse("<html>transisi</html>")
            if url == "https://example.com/video":
                return FakeResponse("<html>video</html>")
            if url.endswith("/site_surfing/ajax/ajax_surfing_all.php"):
                return FakeResponse(json.dumps({
                    "success": True,
                    "button": '<a href="https://example.com/ad">Go</a>'}))
            if url.endswith("/site_mails/ajax/ajax_mails_all.php"):
                return FakeResponse(json.dumps(
                    {"success": True, "button": ""}))
            if url.endswith("viewing_transitions.php"):
                return FakeResponse(json.dumps({
                    "success": True,
                    "button": '<a href="https://example.com/t">Go</a>'}))
            if url.endswith("/site_transitions/ajax/ajax_transitions_all.php"):
                return FakeResponse("0")
            if url.endswith("/site_youtube/ajax/ajax_youtube_nobd.php"):
                return FakeResponse(json.dumps({
                    "success": True, "url": "https://example.com/video",
                    "hash": "abc123hash"}))
            if url.endswith("/statica/ajax/ajax-youtube-external.php"):
                return FakeResponse(json.dumps({"result": "success"}))
            return FakeResponse("not found", 404)

        return handler


class TestSeoFastSurfing(_SeoFastEngineCase):
    def test_surf_view_verified_via_delta(self):
        balance = self._balances((10.50, 10.53, 10.53, 10.53))
        eng = self._engine(self._lists_handler(balance))
        lists, err = eng.client.fetch_work_lists()
        self.assertIsNone(err)
        outcome, n = eng.run_surfing_once(lists)
        self.assertEqual((outcome, n), ("ok", 1))
        self.assertEqual(eng.total_verified_claims, 1)
        self.assertAlmostEqual(eng.total_verified_rub, 0.03)
        # URL advertiser benar-benar di-GET; TIDAK ADA panggilan klaim
        # Surfing (test_pay dicomment-out di frontend — jangan karang).
        urls = [c[1] for c in eng.client.session.calls]
        self.assertIn("https://example.com/ad", urls)
        self.assertFalse(any("test_pay" in u for u in urls))

    def test_surf_no_credit_unverified_not_success(self):
        balance = self._balances((10.50, 10.50))
        eng = self._engine(self._lists_handler(balance))
        lists, _ = eng.client.fetch_work_lists()
        outcome, _ = eng.run_surfing_once(lists)
        self.assertEqual(outcome, "failed")
        self.assertEqual(eng.total_verified_claims, 0)
        self.assertEqual(eng.last_claim["verification"], "UNVERIFIED")

    def test_surf_stale_first_balance_reread_verified(self):
        # v4.3.1: bacaan GET / pertama sesudah view basi
        # (tetap 10.50) — engine membaca ulang dari GET / baru, bacaan
        # segar 10.53 menunjukkan delta 0.03 -> VERIFIED.
        balance = self._balances((10.50, 10.50, 10.53))
        eng = self._engine(self._lists_handler(balance))
        lists, err = eng.client.fetch_work_lists()
        self.assertIsNone(err)
        outcome, n = eng.run_surfing_once(lists)
        self.assertEqual((outcome, n), ("ok", 1))
        self.assertEqual(eng.total_verified_claims, 1)
        self.assertAlmostEqual(eng.total_verified_rub, 0.03)
        home_calls = [c for c in eng.client.session.calls
                         if c[1] == "https://seo-fast.bz/"]
        self.assertEqual(len(home_calls), 3)  # sebelum + 2x sesudah

    def test_surf_all_balance_reads_stale_stays_unverified(self):
        # v4.3.1: semua bacaan tetap 10.50 (1 sebelum + 1 sesudah + 2
        # baca-ulang) -> UNVERIFIED, bukan VERIFIED palsu.
        balance = self._balances((10.50, 10.50))
        eng = self._engine(self._lists_handler(balance))
        lists, _ = eng.client.fetch_work_lists()
        outcome, _ = eng.run_surfing_once(lists)
        self.assertEqual(outcome, "failed")
        self.assertEqual(eng.total_verified_claims, 0)
        self.assertEqual(eng.last_claim["verification"], "UNVERIFIED")
        home_calls = [c for c in eng.client.session.calls
                         if c[1] == "https://seo-fast.bz/"]
        self.assertEqual(len(home_calls), 4)

    def test_surf_empty_list(self):
        eng = self._engine(self._lists_handler(
            self._balances((10.50,)), surfing_rows="<table></table>",
            mails_rows="<table></table>", youtube_rows="<table></table>"))
        lists, _ = eng.client.fetch_work_lists()
        self.assertEqual(eng.run_surfing_once(lists), ("empty", 0))
        self.assertEqual(eng.run_mails_once(lists), ("empty", 0))
        self.assertEqual(eng.run_transitions_once(lists), ("empty", 0))
        self.assertEqual(eng.run_youtube_once(lists), ("empty", 0))

    def test_surf_captcha_blocks(self):
        def handler(method, url, **kwargs):
            if url == "https://seo-fast.bz/":
                return FakeResponse(self._home_balance_html(10.50))
            if url == "https://seo-fast.bz/work_surfing":
                return FakeResponse(SEOFAST_SURFING_ROWS)
            if url.endswith("/site_surfing/ajax/ajax_surfing_all.php"):
                return FakeResponse("captcha required — SmartCaptcha")
            return FakeResponse("not found", 404)

        eng = self._engine(handler)
        lists = {"surfing": [{"id": "475292", "price_rub": 0.03,
                              "timer_s": 60}]}
        outcome, _ = eng.run_surfing_once(lists)
        self.assertEqual(outcome, "captcha")


class TestSeoFastDeadTasks(_SeoFastEngineCase):
    """Dead-task v4.3.4: start ditolak server (JSON terstruktur
    {success:false}, mis. Surfing #335388) -> task MATI, dilewati
    di siklus berikut; semua-mati -> ("empty", 0), bukan "failed"."""

    def _rejected_handler(self, balance=None):
        """GET / (HTML homepage bersaldo) -> saldo; start Surfing -> penolakan live
        #335388; URL lain 404. `balance`: HTML homepage (default:
        saldo 10.50 RUB) — test_session_alive_but_balance_html
        mengoper HTML menu tanpa saldo."""

        def handler(method, url, **kwargs):
            if url == "https://seo-fast.bz/":
                return FakeResponse(
                    balance or self._home_balance_html(10.50))
            if url.endswith("/site_surfing/ajax/ajax_surfing_all.php"):
                return FakeResponse(json.dumps(
                    {"success": False, "error": True,
                     "text": "Что-то пошло не так [1]"}))
            return FakeResponse("not found", 404)

        return handler

    def _start_calls(self, eng):
        return [c for c in eng.client.session.calls
                if c[1].endswith("/site_surfing/ajax/ajax_surfing_all.php")]

    def test_rejected_start_marks_dead_second_cycle_skips(self):
        """(i) start ditolak 2 siklus -> siklus ke-2 task di-skip
        (0 POST start baru, 0 bacaan saldo baru)."""
        eng = self._engine(self._rejected_handler())
        lists = {"surfing": [{"id": "335388", "price_rub": 0.03,
                              "timer_s": 60}]}
        outcome, n = eng.run_surfing_once(lists)
        self.assertEqual((outcome, n), ("empty", 0))
        self.assertIn("surfing:335388", eng.dead_tasks)
        self.assertEqual(len(self._start_calls(eng)), 1)
        home_1 = [c for c in eng.client.session.calls
                     if c[1] == "https://seo-fast.bz/"]
        outcome, n = eng.run_surfing_once(lists)
        self.assertEqual((outcome, n), ("empty", 0))
        self.assertEqual(len(self._start_calls(eng)), 1)
        home_2 = [c for c in eng.client.session.calls
                     if c[1] == "https://seo-fast.bz/"]
        self.assertEqual(len(home_2), len(home_1))
        self.assertIn("semua task ditolak server",
                      eng.last_tasks["surfing"]["detail"])

    def test_dead_task_pruned_after_3_missed_cycles(self):
        eng = self._engine(self._rejected_handler())
        lists = {"surfing": [{"id": "335388", "price_rub": 0.03,
                              "timer_s": 60}]}
        eng.run_surfing_once(lists)
        self.assertIn("surfing:335388", eng.dead_tasks)
        other = [{"id": "999999", "price_rub": 0.03, "timer_s": 60}]
        for _ in range(2):
            live, skipped = eng._filter_dead_tasks("surfing", other)
            self.assertEqual(live, other)
            self.assertIn("surfing:335388", eng.dead_tasks)
        eng._filter_dead_tasks("surfing", other)
        self.assertNotIn("surfing:335388", eng.dead_tasks)

    def test_dead_task_pruned_after_ttl(self):
        eng = self._engine(self._rejected_handler())
        eng._mark_dead_task("surfing", "335388", "x")
        eng.dead_tasks["surfing:335388"]["first_seen_ts"] = (
            time.time() - 25 * 3600)
        live, skipped = eng._filter_dead_tasks(
            "surfing", [{"id": "335388"}])
        self.assertEqual(live, [{"id": "335388"}])
        self.assertNotIn("surfing:335388", eng.dead_tasks)

    def test_dead_task_in_snapshot_and_health(self):
        eng = self._engine(self._rejected_handler())
        eng._mark_dead_task("surfing", "335388",
                            "Что-то пошло не так [1]")
        snap = eng.snapshot()
        entry = snap["dead_tasks"]["surfing:335388"]
        self.assertEqual(entry["task_id"], "335388")
        self.assertEqual(entry["attempts"], 1)
        self.assertNotIn("first_seen_ts", entry)
        self.assertEqual(snap["health"], "degraded")
        dead_issues = [i for i in snap["issues"]
                       if i["outcome"] == "dead"]
        self.assertEqual(len(dead_issues), 1)
        self.assertEqual(dead_issues[0]["time"], entry["first_seen"])
        self.assertIn("335388", dead_issues[0]["detail"])

    def test_mixed_dead_and_verified_returns_ok(self):
        """Satu task mati + satu terverifikasi -> ("ok", 1); task
        mati disebut di detail, tidak menghentikan task lain."""
        balance = self._balances((10.50, 10.53, 10.56, 10.56))

        def handler(method, url, **kwargs):
            if url == "https://seo-fast.bz/":
                return balance()
            if url == "https://example.com/ad":
                return FakeResponse("<html>iklan</html>")
            if url.endswith("/site_surfing/ajax/ajax_surfing_all.php"):
                data = kwargs.get("data") or {}
                if data.get("id") == "335388":
                    return FakeResponse(json.dumps(
                        {"success": False, "error": True,
                         "text": "Что-то пошло не так [1]"}))
                return FakeResponse(json.dumps({
                    "success": True,
                    "button": '<a href="https://example.com/ad">Go</a>'}))
            return FakeResponse("not found", 404)

        eng = self._engine(handler)
        lists = {"surfing": [{"id": "335388", "price_rub": 0.03,
                              "timer_s": 60},
                             {"id": "475292", "price_rub": 0.03,
                              "timer_s": 60}]}
        outcome, n = eng.run_surfing_once(lists)
        self.assertEqual((outcome, n), ("ok", 1))
        self.assertIn("surfing:335388", eng.dead_tasks)
        self.assertIn("task mati",
                      eng.last_tasks["surfing"]["detail"])

    def test_session_alive_but_balance_html(self):
        """(iii) Sesi HIDUP (start menjawab JSON terstruktur) tapi
        saldo homepage HTML tanpa saldo -> BUKAN "sesi mati": engine menandai
        task MATI (bukan relog/blocked), saldo tetap None."""
        eng = self._engine(self._rejected_handler(
            balance="<ul class='menu_line_bot'><li>menu</li></ul>"))
        lists = {"surfing": [{"id": "335388", "price_rub": 0.03,
                              "timer_s": 60}]}
        outcome, _ = eng.run_surfing_once(lists)
        self.assertEqual(outcome, "empty")
        self.assertIsNone(eng.balance)
        self.assertIn("surfing:335388", eng.dead_tasks)
        self.assertIsNone(eng.blocked_reason)

    def test_mails_rejected_start_marks_dead(self):
        def handler(method, url, **kwargs):
            if url == "https://seo-fast.bz/":
                return FakeResponse(self._home_balance_html(5.00))
            if url.endswith("/site_mails/ajax/ajax_mails_all.php"):
                return FakeResponse(json.dumps(
                    {"success": False, "error": True,
                     "text": "Что-то пошло не так [1]"}))
            return FakeResponse("not found", 404)

        eng = self._engine(handler)
        lists = {"mails": [{"id": "881", "price_rub": 0.02}]}
        outcome, _ = eng.run_mails_once(lists)
        self.assertEqual(outcome, "empty")
        self.assertIn("mails:881", eng.dead_tasks)
        before = len([c for c in eng.client.session.calls
                      if "ajax_mails_all" in c[1]])
        outcome, _ = eng.run_mails_once(lists)
        self.assertEqual(outcome, "empty")
        after = len([c for c in eng.client.session.calls
                     if "ajax_mails_all" in c[1]])
        self.assertEqual(after, before)

    def test_transitions_rejected_start_marks_dead(self):
        def handler(method, url, **kwargs):
            if url == "https://seo-fast.bz/":
                return FakeResponse(self._home_balance_html(10.50))
            if url.endswith("viewing_transitions.php"):
                return FakeResponse(json.dumps(
                    {"success": False, "error": True,
                     "text": "Что-то пошло не так [1]"}))
            return FakeResponse("not found", 404)

        eng = self._engine(handler)
        lists = {"transitions": [{"id": "131410", "price_rub": 0.03,
                                  "timer_s": 60}]}
        outcome, _ = eng.run_transitions_once(lists)
        self.assertEqual(outcome, "empty")
        self.assertIn("transitions:131410", eng.dead_tasks)

    def test_youtube_rejected_start_marks_dead(self):
        def handler(method, url, **kwargs):
            if url == "https://seo-fast.bz/":
                return FakeResponse(self._home_balance_html(10.50))
            if url.endswith("/site_youtube/ajax/ajax_youtube_nobd.php"):
                return FakeResponse(json.dumps(
                    {"success": False, "error": True,
                     "text": "Что-то пошло не так [1]"}))
            return FakeResponse("not found", 404)

        eng = self._engine(handler)
        lists = {"youtube": [{"id": "5683171", "time_s": 30,
                              "hash": "h1", "type_viev": "1"}]}
        outcome, _ = eng.run_youtube_once(lists)
        self.assertEqual(outcome, "empty")
        self.assertIn("youtube:5683171", eng.dead_tasks)


class TestSeoFastMails(_SeoFastEngineCase):
    def test_mail_verified_via_delta(self):
        balance = self._balances((5.00, 5.02))
        eng = self._engine(self._lists_handler(balance))
        lists, _ = eng.client.fetch_work_lists()
        outcome, n = eng.run_mails_once(lists)
        self.assertEqual((outcome, n), ("ok", 1))
        self.assertAlmostEqual(eng.total_verified_rub, 0.02)
        # Surat TIDAK memanggil endpoint klaim apa pun.
        urls = [c[1] for c in eng.client.session.calls]
        self.assertFalse(any("ajax_mails" in u and "pay" in u
                             for u in urls))

    def test_mail_no_credit_unverified(self):
        balance = self._balances((5.00, 5.00))
        eng = self._engine(self._lists_handler(balance))
        lists, _ = eng.client.fetch_work_lists()
        outcome, _ = eng.run_mails_once(lists)
        self.assertEqual(outcome, "failed")
        self.assertEqual(eng.last_claim["verification"], "UNVERIFIED")


class TestSeoFastTransitions(_SeoFastEngineCase):
    def test_transitions_verified_claim_zero_paid(self):
        # Saldo sebelum/sesudah tiap task: 10.50 -> 10.53 (+0.03) lalu
        # 10.53 -> 10.58 (+0.05) — 4 bacaan saldo berurutan.
        balance = self._balances((10.50, 10.53, 10.53, 10.58))
        eng = self._engine(self._lists_handler(balance))
        lists, _ = eng.client.fetch_work_lists()
        outcome, n = eng.run_transitions_once(lists)
        self.assertEqual((outcome, n), ("ok", 2))
        self.assertEqual(eng.total_verified_claims, 2)
        self.assertAlmostEqual(eng.total_verified_rub, 0.08)
        claims = [c for c in eng.client.session.calls
                  if c[1].endswith(
                      "/site_transitions/ajax/ajax_transitions_all.php")]
        self.assertEqual(len(claims), 2)

    def test_transitions_claim_rejected_no_verified(self):
        def handler(method, url, **kwargs):
            if url == "https://seo-fast.bz/":
                return FakeResponse(self._home_balance_html(10.50))
            if url == "https://seo-fast.bz/work_surfing":
                return FakeResponse(SEOFAST_SURFING_ROWS)
            if url.endswith("viewing_transitions.php"):
                return FakeResponse(json.dumps({
                    "success": True,
                    "button": '<a href="https://example.com/t">Go</a>'}))
            if url == "https://example.com/t":
                return FakeResponse("<html>t</html>")
            if url.endswith("/site_transitions/ajax/ajax_transitions_all.php"):
                return FakeResponse("1")  # bukan '0' = tidak dibayar
            return FakeResponse("not found", 404)

        eng = self._engine(handler)
        lists = {"transitions": [{"id": "131410", "price_rub": 0.03,
                                  "timer_s": 60}]}
        outcome, _ = eng.run_transitions_once(lists)
        self.assertEqual(outcome, "failed")
        self.assertEqual(eng.total_verified_claims, 0)
        self.assertEqual(eng.last_claim["verification"], "FAILED")


class TestSeoFastYouTube(_SeoFastEngineCase):
    def test_youtube_verified_via_delta(self):
        balance = self._balances((10.50, 10.80))
        eng = self._engine(self._lists_handler(balance))
        lists, _ = eng.client.fetch_work_lists()
        outcome, n = eng.run_youtube_once(lists)
        self.assertEqual((outcome, n), ("ok", 1))
        self.assertAlmostEqual(eng.total_verified_rub, 0.30)
        urls = [c[1] for c in eng.client.session.calls]
        self.assertIn("https://example.com/video", urls)
        self.assertTrue(any(
            u.endswith("/statica/ajax/ajax-youtube-external.php")
            for u in urls))

    def test_youtube_claim_fails_no_verified(self):
        def handler(method, url, **kwargs):
            if url == "https://seo-fast.bz/":
                return FakeResponse(self._home_balance_html(10.50))
            if url.endswith("/site_youtube/ajax/ajax_youtube_nobd.php"):
                return FakeResponse(json.dumps({
                    "success": True, "url": "https://example.com/video",
                    "hash": "h1"}))
            if url == "https://example.com/video":
                return FakeResponse("<html>v</html>")
            if url.endswith("/statica/ajax/ajax-youtube-external.php"):
                return FakeResponse(json.dumps({"result": "error"}))
            return FakeResponse("not found", 404)

        eng = self._engine(handler)
        lists = {"youtube": [{"id": "5683171", "time_s": 30,
                              "hash": "h1", "type_viev": "1"}]}
        outcome, _ = eng.run_youtube_once(lists)
        self.assertEqual(outcome, "failed")
        self.assertEqual(eng.total_verified_claims, 0)


class TestSeoFastFetchLists(_SeoFastEngineCase):
    def test_fetch_all_lists(self):
        eng = self._engine(self._lists_handler(self._balances((10.50,))))
        lists, err = eng.client.fetch_work_lists()
        self.assertIsNone(err)
        self.assertEqual(len(lists["surfing"]), 1)
        self.assertEqual(len(lists["transitions"]), 2)
        self.assertEqual(len(lists["mails"]), 1)
        self.assertEqual(len(lists["youtube"]), 1)

    def test_fetch_lists_relog_when_logged_out(self):
        def handler(method, url, **kwargs):
            if url == "https://seo-fast.bz/work_surfing":
                return FakeResponse(SEOFAST_SURFING_ROWS)
            if url == "https://seo-fast.bz/work_mails":
                return FakeResponse(SEOFAST_MAILS_ROWS)
            if url == "https://seo-fast.bz/work_youtube":
                return FakeResponse(SEOFAST_YOUTUBE_ROWS_LOGGED_OUT)
            return FakeResponse("not found", 404)

        eng = self._engine(handler)
        lists, err = eng.client.fetch_work_lists()
        self.assertIsNone(lists)
        self.assertEqual(err, "relog")


class TestSeoFastEngineControl(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_history = server.HISTORY_FILE
        server.HISTORY_FILE = os.path.join(self._tmp.name, "history.json")
        self._orig_token = server.Config.status_token
        self._orig_user = server.Config.seofast_username
        self._orig_pass = server.Config.seofast_password
        self._orig_enabled = server.Config.seofast_enabled
        self._orig_engine = server.seofast_engine
        server.Config.status_token = ""
        server.Config.seofast_username = "user@example.com"
        server.Config.seofast_password = "pass1"
        server.Config.seofast_enabled = False

    def tearDown(self):
        try:
            server.seofast_engine.request_stop()
        except Exception:
            pass
        server.seofast_engine = self._orig_engine
        server.Config.seofast_enabled = self._orig_enabled
        server.Config.seofast_password = self._orig_pass
        server.Config.seofast_username = self._orig_user
        server.Config.status_token = self._orig_token
        server.HISTORY_FILE = self._orig_history
        self._tmp.cleanup()

    def _stub_loop(self, eng):
        def loop():
            eng.running = True
            eng.stop_event.wait()
            eng.running = False
        eng.run_loop = loop

    def _wait(self, cond, timeout=3.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if cond():
                return True
            time.sleep(0.05)
        return cond()

    def test_default_stopped(self):
        # SEOFAST_ENABLED default 0 -> engine tidak jalan otomatis.
        eng = server.SeoFastEngine()
        self.assertFalse(eng.enabled)
        self.assertFalse(eng.running)
        self.assertEqual(eng.phase, "stopped")

    def test_start_without_credentials_400(self):
        server.Config.seofast_username = ""
        server.Config.seofast_password = ""
        server.seofast_engine = server.SeoFastEngine()
        client = server.app.test_client()
        r = client.post("/seofast/control",
                        json={"action": "start"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("SEOFAST_USERNAME", r.get_json()["message"])

    def test_start_stop_json(self):
        eng = server.SeoFastEngine()
        self._stub_loop(eng)
        server.seofast_engine = eng
        client = server.app.test_client()
        r = client.post("/seofast/control", json={"action": "start"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self._wait(lambda: eng.running))
        snap = r.get_json()["seofast"]
        self.assertTrue(snap["enabled"])
        self.assertEqual(snap["username"], "us*****")
        r2 = client.post("/seofast/control", json={"action": "stop"})
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(self._wait(lambda: not eng.running))

    def test_invalid_action_400(self):
        client = server.app.test_client()
        r = client.post("/seofast/control", json={"action": "pause"})
        self.assertEqual(r.status_code, 400)

    def test_pin_action_400_no_pin_flow(self):
        # SeoFast TIDAK PUNYA alur PIN — action pin ditolak dengan
        # penjelasan, bukan pura-pura diproses.
        client = server.app.test_client()
        r = client.post("/seofast/control",
                        json={"action": "pin", "code": "123456"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("tidak punya alur PIN", r.get_json()["message"])

    def test_control_token_protection(self):
        server.Config.status_token = "tok-xyz"
        client = server.app.test_client()
        self.assertEqual(
            client.post("/seofast/control",
                        json={"action": "stop"}).status_code, 401)
        self.assertEqual(
            client.post("/seofast/control",
                        json={"action": "stop"},
                        headers={"X-Status-Token": "salah"})
            .status_code, 401)
        eng = server.SeoFastEngine()
        self._stub_loop(eng)
        server.seofast_engine = eng
        r = client.post("/seofast/control", json={"action": "start"},
                        headers={"X-Status-Token": "tok-xyz"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self._wait(lambda: eng.running))
        client.post("/seofast/control", json={"action": "stop"},
                    headers={"X-Status-Token": "tok-xyz"})

    def test_form_post_redirects_to_status(self):
        eng = server.SeoFastEngine()
        self._stub_loop(eng)
        server.seofast_engine = eng
        client = server.app.test_client()
        r = client.post("/seofast/control",
                        data={"action": "start"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/status"))
        self.assertTrue(self._wait(lambda: eng.running))
        r2 = client.post("/seofast/control", data={"action": "stop"})
        self.assertEqual(r2.status_code, 302)

    def test_health_json_has_seofast_and_version(self):
        client = server.app.test_client()
        data = client.get("/").get_json()
        self.assertEqual(data["version"], "4.5.19")
        self.assertIn("seofast", data)
        self.assertFalse(data["seofast"]["enabled"])
        self.assertEqual(data["seofast"]["status"], "stopped")
        # Alur Satoshion + Aviso + Kronaz tidak berubah: field lama
        # tetap ada.
        self.assertIn("balance_sats", data)
        self.assertIn("total_verified_claims", data)
        self.assertIn("aviso", data)
        self.assertIn("kronaz", data)

    def test_combined_health_degraded_when_seofast_blocked(self):
        eng = server.SeoFastEngine()
        server.seofast_engine = eng
        eng._set_last_task("surfing", "blocked",
                           "Surfing: tantangan captcha")
        client = server.app.test_client()
        try:
            data = client.get("/").get_json()
            self.assertEqual(data["health"], "degraded")
            tasks = [i["task"] for i in data["issues"]]
            self.assertIn("seofast-surfing", tasks)
            html = client.get("/status").data.decode()
            self.assertIn("ADA MASALAH", html)
            self.assertIn("SeoFast Surfing", html)
            self.assertIn("START SEOFAST", html)
            self.assertIn("STOP SEOFAST", html)
        finally:
            eng.last_tasks = {}

    def test_status_page_shows_seofast_card(self):
        client = server.app.test_client()
        html = client.get("/status").data.decode()
        self.assertIn("ENGINE SEOFAST", html)
        self.assertIn("START SEOFAST", html)


class TestSeoFastUnsupported(unittest.TestCase):
    def test_snapshot_unsupported_and_health_ok(self):
        eng = server.SeoFastEngine()
        snap = eng.snapshot()
        self.assertIn("tests", snap["unsupported"])
        self.assertIn("tasks", snap["unsupported"])
        self.assertIn("social", snap["unsupported"])
        self.assertEqual(snap["health"], "ok")
        self.assertEqual(snap["issues"], [])

    def test_status_page_shows_not_supported(self):
        client = server.app.test_client()
        html = client.get("/status").data.decode()
        self.assertIn("TIDAK DIDUKUNG", html)
        self.assertIn("VK/Telegram/TikTok", html)


class TestSeoFastCaptchaBlocked(unittest.TestCase):
    """v4.3: Yandex SmartCaptcha di login -> blocked (bukan retry
    tanpa henti, bukan solve), loop berhenti. TIDAK ADA formulir PIN
    di /status untuk SeoFast."""

    def setUp(self):
        self._orig_user = server.Config.seofast_username
        self._orig_pass = server.Config.seofast_password
        server.Config.seofast_username = "user@example.com"
        server.Config.seofast_password = "pass1"
        self._engines = []
        self._patcher = None

    def tearDown(self):
        if self._patcher is not None:
            self._patcher.stop()
        for eng in self._engines:
            try:
                eng.request_stop()
            except Exception:
                pass
        server.Config.seofast_password = self._orig_pass
        server.Config.seofast_username = self._orig_user

    def _wait(self, cond, timeout=3.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if cond():
                return True
            time.sleep(0.05)
        return cond()

    def test_captcha_at_login_blocks_engine(self):
        def handler(method, url, **kwargs):
            if url == "https://seo-fast.bz/login":
                return FakeResponse(SEOFAST_LOGIN_PAGE_CAPTCHA)
            return FakeResponse("not found", 404)

        patcher = mock.patch.object(
            server.requests, "Session",
            return_value=FakeSession(handler))
        patcher.start()
        self._patcher = patcher
        eng = server.SeoFastEngine()
        eng._sleep_interruptible = lambda s: True
        self._engines.append(eng)
        t = threading.Thread(target=eng.run_loop, daemon=True)
        eng.thread = t
        t.start()
        self.assertTrue(
            self._wait(lambda: eng.phase == "blocked"),
            "engine tidak masuk blocked saat captcha login")
        self.assertIn("SmartCaptcha", eng.blocked_reason or "")
        self.assertEqual(eng.snapshot()["health"], "degraded")
        # Loop berhenti (bukan jalan terus): thread keluar sendiri.
        t.join(timeout=3)
        self.assertFalse(t.is_alive())

    def test_no_pin_form_on_status(self):
        client = server.app.test_client()
        html = client.get("/status").data.decode()
        # Kartu SeoFast ada, tapi TIDAK ADA formulir KIRIM PIN untuknya
        # (Aviso/Kronaz punya; SeoFast tidak punya alur PIN).
        self.assertIn("ENGINE SEOFAST", html)
        self.assertNotIn("KIRIM PIN", html.split("ENGINE SEOFAST")[1])


# ---------------------------------------------------------------------------
# WMRFast — engine #5 (v4.4.0)
# ---------------------------------------------------------------------------

# Beranda login WMRFast: #osn_money + /logout.php (bot.py is_logged).
WMRFAST_HOME_LOGGED_IN = (
    "<html><body><a href=\"/logout.php\">Выход</a>"
    "<span id=\"osn_money\">81.00 руб.</span></body></html>")
# Beranda belum login: hash1/hash2 + penanda login_ajax.php.
WMRFAST_HOME_LOGGED_OUT = (
    "<html><body>hash1: 12345, hash2: \"abcdef0123456789\", "
    "<a href=\"login_ajax.php\">Вход</a>"
    "<span id=\"vhusername\"></span></body></html>")

WMRFAST_YT_ROWS = (
    "<table>"
    "<form id=\"serf_form_101\">"
    "<a class=\"serf_hash\" onclick=\"goyt(201, 1700000000, 'hashyt1');\">"
    "Video A</a>"
    "<span class=\"clickprice\">0.05 руб.</span> "
    "<span class=\"clickprice\">30 сек.</span></form>"
    "<form id=\"serf_form_102\">"
    "<a class=\"serf_hash\" onclick=\"goyt(202, 1700000001, 'hashyt2');\">"
    "Video B</a>"
    "<span class=\"clickprice\">0.10 руб.</span> "
    "<span class=\"clickprice\">60 сек.</span></form>"
    "</table>")

WMRFAST_WEB_ROWS = (
    "<table>"
    "<form id=\"serf_form_301\">"
    "<a class=\"serf_hash\" href=\"view_sitesnew.php?id=301&hh=abc\" "
    "timer=\"15\">Situs A</a>"
    "<span class=\"clickprice\">0.02 руб.</span></form>"
    "<form id=\"serf_form_302\">"
    "<a class=\"serf_hash\" href=\"view_sitesnew.php?id=302&hh=def\" "
    "timer=\"10\">Situs B</a>"
    "<span class=\"clickprice\">0.03 руб.</span></form>"
    "</table>")

# Cuplikan login.php saat subnet baru minta OTP (bot.py
# handle_subnet_otp): blok ajax_user3.php + ajax.php check_vhod.
WMRFAST_OTP_PAGE = (
    "<html><body>с данной подсети выслан код для входа"
    "$.post('ajax_user3.php', {t_auth_send: 'em', "
    "email: \"user@mail.com\", code: \"c1\", code2: \"c2\", "
    "t: 1700000000, hash: \"h1\", u: \"user1\"});"
    "$.post('ajax.php', {check_vhod: 1, "
    "user: \"user1\", hash: \"h2\"});</body></html>")


class TestWmrfastParsers(unittest.TestCase):
    def test_parse_amount(self):
        self.assertEqual(WmrfastClient.parse_amount("12.34 руб."), 12.34)
        self.assertEqual(WmrfastClient.parse_amount("1 234,56 ₽"), 1234.56)
        self.assertEqual(WmrfastClient.parse_amount("0.2628"), 0.2628)
        self.assertIsNone(WmrfastClient.parse_amount(""))
        self.assertIsNone(WmrfastClient.parse_amount("tanpa angka"))

    def test_extract_balance_osn_money(self):
        self.assertEqual(
            WmrfastClient.extract_balance(WMRFAST_HOME_LOGGED_IN), 81.0)
        html = ("<html><body><div id=\"osn_money\">1 234,56 ₽</div>"
                "</body></html>")
        self.assertEqual(WmrfastClient.extract_balance(html), 1234.56)
        self.assertIsNone(
            WmrfastClient.extract_balance("<html><body>kosong</body></html>"))

    def test_is_logged(self):
        self.assertTrue(WmrfastClient.is_logged(WMRFAST_HOME_LOGGED_IN))
        self.assertFalse(WmrfastClient.is_logged(WMRFAST_HOME_LOGGED_OUT))
        self.assertFalse(WmrfastClient.is_logged(""))

    def test_parse_youtube_tasks(self):
        tasks = WmrfastClient.parse_youtube_tasks(WMRFAST_YT_ROWS)
        self.assertEqual(len(tasks), 2)
        self.assertEqual(tasks[0]["task_id"], "201")
        self.assertEqual(tasks[0]["timestamp"], "1700000000")
        self.assertEqual(tasks[0]["hash"], "hashyt1")
        self.assertEqual(tasks[0]["title"], "Video A")
        self.assertEqual(tasks[0]["reward"], 0.05)
        self.assertEqual(tasks[0]["duration"], 30)
        self.assertEqual(tasks[1]["duration"], 60)

    def test_parse_youtube_tasks_ignores_form_without_goyt(self):
        html = ("<form id=\"serf_form_9\"><a class=\"serf_hash\">"
                "Tanpa onclick</a></form>")
        self.assertEqual(WmrfastClient.parse_youtube_tasks(html), [])

    def test_parse_website_tasks(self):
        tasks = WmrfastClient.parse_website_tasks(WMRFAST_WEB_ROWS)
        self.assertEqual(len(tasks), 2)
        self.assertEqual(tasks[0]["task_id"], "301")
        self.assertIn("view_sitesnew.php", tasks[0]["href"])
        self.assertEqual(tasks[0]["duration"], 15)
        self.assertEqual(tasks[0]["reward"], 0.02)
        self.assertEqual(tasks[1]["duration"], 10)

    def test_parse_website_tasks_ignores_other_links(self):
        html = ("<form id=\"serf_form_9\"><a class=\"serf_hash\" "
                "href=\"other.php\" timer=\"5\">Bukan view</a></form>")
        self.assertEqual(WmrfastClient.parse_website_tasks(html), [])

    def test_parse_view_claim_params_localstorage(self):
        view = ("<script>localStorage.setItem(\"hash\", \"h123\");"
                "localStorage.setItem(\"sid\", \"s456\");</script>")
        h, s = WmrfastClient.parse_view_claim_params(view)
        self.assertEqual(h, "h123")
        self.assertEqual(s, "s456")

    def test_parse_view_claim_params_fallback_query(self):
        h, s = WmrfastClient.parse_view_claim_params(
            "<html>kosong</html>",
            "https://wmrfast.com/view_sitesnew.php?id=301&hh=abc")
        self.assertEqual(h, "abc")
        self.assertIsNone(s)

    def test_detect_and_parse_subnet_otp(self):
        self.assertTrue(
            WmrfastClient.detect_subnet_otp(WMRFAST_OTP_PAGE))
        self.assertFalse(WmrfastClient.detect_subnet_otp(
            "<html>login biasa</html>"))
        params = WmrfastClient.parse_subnet_otp_params(WMRFAST_OTP_PAGE)
        self.assertIsNotNone(params)
        self.assertEqual(params["send"]["email"], "user@mail.com")
        self.assertEqual(params["send"]["code"], "c1")
        self.assertEqual(params["send"]["t"], "1700000000")
        self.assertEqual(params["check"]["hash"], "h2")
        # Parameter tidak lengkap -> None (bukan ditebak).
        self.assertIsNone(WmrfastClient.parse_subnet_otp_params(
            "<html>tanpa blok otp</html>"))

    def test_generate_mt_token_decodes_to_telemetry_json(self):
        token = WmrfastClient.generate_mt_token(18)
        raw = base64.b64decode(token)
        key = b"k29as8D!qP"
        plain = bytes(b ^ key[i % len(key)] for i, b in enumerate(raw))
        payload = json.loads(plain.decode("utf-8"))
        self.assertEqual(payload["r"], "ok")
        self.assertTrue(all(v is False for v in payload["f"].values()))
        self.assertGreaterEqual(payload["d"]["ds"], 18.0)
        self.assertGreaterEqual(payload["s"], 72.0)
        self.assertLessEqual(payload["s"], 94.0)

    def test_extract_csrf_headers(self):
        html = ('$.ajaxSetup({headers: {"x-csrf-token": "tok1", '
                '"x-csrf-time": "t1"}});')
        headers = WmrfastClient.extract_csrf_headers(html, "login.php")
        self.assertEqual(headers["x-csrf-token"], "tok1")
        self.assertEqual(headers["x-csrf-time"], "t1")
        self.assertIn("serfing_ytn.php",
                      WmrfastClient.extract_csrf_headers(
                          "", "serfing_ytn.php")["Referer"])


class TestWmrfastClient(unittest.TestCase):
    def _client(self, handler):
        return WmrfastClient(lambda m: None, session=FakeSession(handler))

    def test_login_ok_when_already_logged_in(self):
        seen = []

        def handler(method, url, **kwargs):
            seen.append(url)
            if url == "https://wmrfast.com/":
                return FakeResponse(WMRFAST_HOME_LOGGED_IN)
            return FakeResponse("not found", 404)

        client = self._client(handler)
        kind, payload = client.login("user1", "secret")
        self.assertEqual(kind, "ok")
        self.assertIn("osn_money", payload)
        # Tidak pernah ambil captcha kalau sesi sudah hidup.
        self.assertTrue(all("newcaptcha2" not in u for u in seen))

    def test_referral_url_constant(self):
        self.assertEqual(server.WMRFAST_REFERRAL_URL,
                         "https://wmrfast.com/?r=2367798")
        self.assertEqual(server.WMRFAST_REFERRAL_CODE, "2367798")

    def test_visit_referral_log_never_says_referral(self):
        seen = []
        client = WmrfastClient(
            seen.append,
            session=FakeSession(lambda m, u, **k: FakeResponse("ok")))
        self.assertTrue(client.visit_referral())
        self.assertTrue(all("referral" not in m.lower() for m in seen))
        seen.clear()
        client2 = WmrfastClient(
            seen.append,
            session=FakeSession(
                lambda m, u, **k: FakeResponse("nope", 500)))
        self.assertFalse(client2.visit_referral())
        self.assertTrue(all("referral" not in m.lower() for m in seen))

    def test_login_visits_referral_before_homepage(self):
        seen = []

        def handler(method, url, **kwargs):
            seen.append(url)
            if url == "https://wmrfast.com/?r=2367798":
                return FakeResponse("ref ok")
            if url == "https://wmrfast.com/":
                return FakeResponse(WMRFAST_HOME_LOGGED_IN)
            return FakeResponse("not found", 404)

        client = self._client(handler)
        kind, _ = client.login("user1", "secret")
        self.assertEqual(kind, "ok")
        # Link pendaftaran dikunjungi SEBELUM GET / (urutan panggilan).
        self.assertLess(
            seen.index("https://wmrfast.com/?r=2367798"),
            seen.index("https://wmrfast.com/"))

    def test_referral_failure_never_blocks_login(self):
        def handler(method, url, **kwargs):
            if url == "https://wmrfast.com/?r=2367798":
                return FakeResponse("nope", 500)
            if url == "https://wmrfast.com/":
                return FakeResponse(WMRFAST_HOME_LOGGED_OUT)
            if url.startswith("https://wmrfast.com/newcaptcha2.php"):
                return FakeResponse("", content=b"fake-png-bytes")
            return FakeResponse("not found", 404)

        client = self._client(handler)
        # Kunjungan gagal -> login TETAP lanjut sampai MENUNGGU CAPTCHA.
        kind, payload = client.login("user1", "secret")
        self.assertEqual(kind, "captcha")
        self.assertIn("MENUNGGU CAPTCHA", payload)

    def test_login_stops_at_captcha_never_guesses(self):
        seen = []

        def handler(method, url, **kwargs):
            seen.append(url)
            if url == "https://wmrfast.com/":
                return FakeResponse(WMRFAST_HOME_LOGGED_OUT)
            if url.startswith("https://wmrfast.com/newcaptcha2.php"):
                return FakeResponse("", content=b"fake-png-bytes")
            return FakeResponse("not found", 404)

        client = self._client(handler)
        kind, payload = client.login("user1", "secret")
        self.assertEqual(kind, "captcha")
        self.assertIn("MENUNGGU CAPTCHA", payload)
        # Captcha diambil, tapi login_ajax TIDAK PERNAH dipanggil
        # (tidak ada kode captcha untuk dikirim).
        self.assertTrue(all("login_ajax" not in u for u in seen))
        self.assertTrue(all("login.php" not in u for u in seen))

    def test_login_missing_hashes(self):
        def handler(method, url, **kwargs):
            if url == "https://wmrfast.com/":
                return FakeResponse("<html><body>tanpa token</body></html>")
            return FakeResponse("not found", 404)

        client = self._client(handler)
        kind, payload = client.login("user1", "secret")
        self.assertEqual(kind, "err")
        self.assertIn("hash1/hash2", payload)

    def test_login_captcha_unreadable_is_error(self):
        def handler(method, url, **kwargs):
            if url == "https://wmrfast.com/":
                return FakeResponse(WMRFAST_HOME_LOGGED_OUT)
            if url.startswith("https://wmrfast.com/newcaptcha2.php"):
                return FakeResponse("", content=b"")
            return FakeResponse("not found", 404)

        client = self._client(handler)
        kind, _ = client.login("user1", "secret")
        self.assertEqual(kind, "err")

    def test_fetch_balance_from_given_html(self):
        client = self._client(lambda m, u, **k: FakeResponse("x"))
        self.assertEqual(
            client.fetch_balance(WMRFAST_HOME_LOGGED_IN), 81.0)
        self.assertIsNone(
            client.fetch_balance(WMRFAST_HOME_LOGGED_OUT))

    def test_fetch_youtube_tasks_empty_and_list(self):
        def handler(method, url, **kwargs):
            if url == "https://wmrfast.com/serfing_ytn.php":
                return FakeResponse(
                    "Нет доступных" + WMRFAST_HOME_LOGGED_IN)
            if url == "https://wmrfast.com/":
                return FakeResponse(WMRFAST_HOME_LOGGED_IN)
            return FakeResponse("not found", 404)

        client = self._client(handler)
        tasks, _, balance = client.fetch_youtube_tasks()
        self.assertEqual(tasks, [])
        self.assertEqual(balance, 81.0)

        def handler2(method, url, **kwargs):
            if url == "https://wmrfast.com/serfing_ytn.php":
                return FakeResponse(WMRFAST_YT_ROWS
                                    + WMRFAST_HOME_LOGGED_IN)
            if url == "https://wmrfast.com/":
                return FakeResponse(WMRFAST_HOME_LOGGED_IN)
            return FakeResponse("not found", 404)

        client2 = self._client(handler2)
        tasks, _, _ = client2.fetch_youtube_tasks()
        self.assertEqual(len(tasks), 2)

    def test_fetch_youtube_tasks_relog_when_logged_out(self):
        def handler(method, url, **kwargs):
            return FakeResponse(WMRFAST_HOME_LOGGED_OUT)

        client = self._client(handler)
        tasks, err = client.fetch_youtube_tasks()[0:2]
        self.assertIsNone(tasks)
        self.assertEqual(err, "relog")

    def test_youtube_start_and_claim(self):
        def handler(method, url, **kwargs):
            if url.endswith("/ajax_vyt.php"):
                data = kwargs.get("data") or {}
                self.assertEqual(data.get("load_video"), 1)
                self.assertEqual(data.get("id"), "201")
                return FakeResponse(
                    "ok|-|30|-|vid1|-|x|-|c9|-|yh|-|yh2|-|ts9")
            if url.endswith("/ajax_vyt132.php"):
                headers = kwargs.get("headers") or {}
                self.assertIn("bestnetvideo1.blogspot.com",
                              headers.get("Referer", ""))
                return FakeResponse("Поздравляем! +0,05 руб. зачислена")
            return FakeResponse("not found", 404)

        client = self._client(handler)
        task = WmrfastClient.parse_youtube_tasks(WMRFAST_YT_ROWS)[0]
        kind, info = client.youtube_start(task)
        self.assertEqual(kind, "ok")
        self.assertEqual(info["wait_s"], 30)
        self.assertEqual(info["vid_id"], "vid1")
        self.assertEqual(info["claim_id"], "c9")
        kind, earned = client.youtube_claim(task, info)
        self.assertEqual(kind, "paid")
        self.assertEqual(earned, 0.05)

    def test_youtube_claim_credited_without_number_uses_task_reward(self):
        def handler(method, url, **kwargs):
            if url.endswith("/ajax_vyt132.php"):
                return FakeResponse("Сумма зачислена на счёт")
            return FakeResponse("not found", 404)

        client = self._client(handler)
        task = WmrfastClient.parse_youtube_tasks(WMRFAST_YT_ROWS)[0]
        kind, earned = client.youtube_claim(task, {"wait_s": 30})
        self.assertEqual(kind, "paid")
        self.assertEqual(earned, 0.05)

    def test_youtube_start_rejected_is_error(self):
        def handler(method, url, **kwargs):
            if url.endswith("/ajax_vyt.php"):
                return FakeResponse("error_text")
            return FakeResponse("not found", 404)

        client = self._client(handler)
        task = WmrfastClient.parse_youtube_tasks(WMRFAST_YT_ROWS)[0]
        kind, _ = client.youtube_start(task)
        self.assertEqual(kind, "err")

    def test_website_start_and_claim(self):
        def handler(method, url, **kwargs):
            if "view_sitesnew.php" in url:
                return FakeResponse(
                    "<script>localStorage.setItem(\"hash\", \"h123\");"
                    "localStorage.setItem(\"sid\", \"s456\");</script>")
            if url.endswith("/check_serf_new.php"):
                data = kwargs.get("data") or {}
                self.assertEqual(data.get("hash"), "h123")
                self.assertEqual(data.get("sid"), "s456")
                self.assertTrue(data.get("mt"))
                return FakeResponse("ok|0.04")
            return FakeResponse("not found", 404)

        client = self._client(handler)
        task = WmrfastClient.parse_website_tasks(WMRFAST_WEB_ROWS)[0]
        kind, info = client.website_start(task)
        self.assertEqual(kind, "ok")
        self.assertEqual(info["hash"], "h123")
        kind, earned = client.website_claim(info, 18)
        self.assertEqual(kind, "paid")
        self.assertEqual(earned, 0.04)

    def test_website_claim_too_fast_is_not_paid(self):
        def handler(method, url, **kwargs):
            if url.endswith("/check_serf_new.php"):
                return FakeResponse("no4|15")
            return FakeResponse("not found", 404)

        client = self._client(handler)
        kind, msg = client.website_claim({"hash": "h", "sid": "s"}, 18)
        self.assertEqual(kind, "not_paid")
        self.assertIn("terlalu cepat", msg)

    def test_website_start_without_hash_is_error(self):
        def handler(method, url, **kwargs):
            if "view_sitesnew.php" in url:
                return FakeResponse("<html>tanpa hash</html>")
            return FakeResponse("not found", 404)

        client = self._client(handler)
        # URL tanpa hh/h + respons tanpa localStorage hash -> err.
        task = {"task_id": "301",
                "href": "view_sitesnew.php?id=301",
                "title": "Situs A", "reward": 0.02, "duration": 15}
        kind, _ = client.website_start(task)
        self.assertEqual(kind, "err")


class _WmrfastEngineCase(unittest.TestCase):
    """Engine + FakeSession; sleep di-stub (timer tidak benar-benar
    ditunggu — seperti _SeoFastEngineCase)."""

    def _engine(self, handler):
        eng = server.WmrfastEngine()
        eng.client = WmrfastClient(lambda m: None,
                                   session=FakeSession(handler))
        eng._sleep_interruptible = lambda s: True
        return eng

    @staticmethod
    def _home_balance_html(value):
        return ("<html><body><a href=\"/logout.php\">Выход</a>"
                f"<span id=\"osn_money\">{value} руб.</span>"
                "</body></html>")

    def _balances(self, values):
        state = {"i": 0}

        def balance():
            value = values[min(state["i"], len(values) - 1)]
            state["i"] += 1
            return FakeResponse(self._home_balance_html(value))

        return balance

    def _full_handler(self, balance):
        def handler(method, url, **kwargs):
            if url == "https://wmrfast.com/":
                return balance()
            if url == "https://wmrfast.com/serfing_ytn.php":
                return FakeResponse(WMRFAST_YT_ROWS
                                    + WMRFAST_HOME_LOGGED_IN)
            if url == "https://wmrfast.com/serfingnew.php":
                return FakeResponse(WMRFAST_WEB_ROWS
                                    + WMRFAST_HOME_LOGGED_IN)
            if url.endswith("/ajax_vyt.php"):
                return FakeResponse(
                    "ok|-|30|-|vid1|-|x|-|c9|-|yh|-|yh2|-|ts9")
            if url.endswith("/ajax_vyt132.php"):
                return FakeResponse("Поздравляем! +0,05 руб. зачислена")
            if "view_sitesnew.php" in url:
                return FakeResponse(
                    "<script>localStorage.setItem(\"hash\", \"h123\");"
                    "localStorage.setItem(\"sid\", \"s456\");</script>")
            if url.endswith("/check_serf_new.php"):
                return FakeResponse("ok|0.04")
            return FakeResponse("not found", 404)

        return handler


class TestWmrfastEngine(_WmrfastEngineCase):
    def test_youtube_view_verified_via_delta(self):
        # Saldo berurutan: before1, after1, before2, after2.
        balance = self._balances((10.50, 10.55, 10.55, 10.60))
        eng = self._engine(self._full_handler(balance))
        tasks = WmrfastClient.parse_youtube_tasks(WMRFAST_YT_ROWS)
        kind, n = eng.run_youtube_once({"youtube": tasks})
        self.assertEqual(kind, "ok")
        self.assertEqual(n, 2)
        self.assertEqual(eng.total_verified_claims, 2)
        self.assertAlmostEqual(eng.total_verified_rub, 0.10, places=4)

    def test_website_view_verified_via_delta(self):
        # Saldo berurutan: before1, after1, before2, after2.
        balance = self._balances((10.50, 10.54, 10.54, 10.58))
        eng = self._engine(self._full_handler(balance))
        tasks = WmrfastClient.parse_website_tasks(WMRFAST_WEB_ROWS)
        kind, n = eng.run_website_once({"website": tasks})
        self.assertEqual(kind, "ok")
        self.assertEqual(n, 2)
        self.assertEqual(eng.total_verified_claims, 2)
        self.assertAlmostEqual(eng.total_verified_rub, 0.08, places=4)

    def test_youtube_unverified_when_balance_flat(self):
        balance = self._balances((10.50, 10.50, 10.50, 10.50))
        eng = self._engine(self._full_handler(balance))
        tasks = WmrfastClient.parse_youtube_tasks(WMRFAST_YT_ROWS)
        kind, _ = eng.run_youtube_once({"youtube": tasks})
        self.assertEqual(kind, "failed")
        self.assertEqual(eng.total_verified_claims, 0)
        self.assertEqual(eng.last_claim["verification"], "UNVERIFIED")

    def test_website_claim_not_paid_records_failed(self):
        def handler(method, url, **kwargs):
            if url == "https://wmrfast.com/":
                return FakeResponse(self._home_balance_html(10.50))
            if "view_sitesnew.php" in url:
                return FakeResponse(
                    "<script>localStorage.setItem(\"hash\", \"h123\");"
                    "localStorage.setItem(\"sid\", \"s456\");</script>")
            if url.endswith("/check_serf_new.php"):
                return FakeResponse("no4|15")
            return FakeResponse("not found", 404)

        eng = self._engine(handler)
        tasks = WmrfastClient.parse_website_tasks(WMRFAST_WEB_ROWS)
        kind, _ = eng.run_website_once({"website": tasks})
        self.assertEqual(kind, "failed")
        self.assertEqual(eng.total_failed, 2)
        self.assertEqual(eng.last_claim["verification"], "FAILED")

    def test_empty_lists(self):
        eng = self._engine(lambda m, u, **k: FakeResponse("x"))
        self.assertEqual(eng.run_youtube_once({"youtube": []})[0], "empty")
        self.assertEqual(eng.run_website_once({"website": []})[0], "empty")


class TestWmrfastCaptchaBlocked(unittest.TestCase):
    """v4.4.0: captcha angka 5 digit di login -> blocked (bukan retry
    tanpa henti, bukan solve/tebak), loop berhenti. TIDAK ADA formulir
    PIN/OTP di /status untuk WMRFast."""

    def setUp(self):
        self._orig_user = server.Config.wmrfast_username
        self._orig_pass = server.Config.wmrfast_password
        server.Config.wmrfast_username = "user1"
        server.Config.wmrfast_password = "secret"
        self._engines = []
        self._patcher = None

    def tearDown(self):
        if self._patcher is not None:
            self._patcher.stop()
        for eng in self._engines:
            try:
                eng.request_stop()
            except Exception:
                pass
        server.Config.wmrfast_password = self._orig_pass
        server.Config.wmrfast_username = self._orig_user

    def _wait(self, cond, timeout=3.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if cond():
                return True
            time.sleep(0.05)
        return cond()

    def test_captcha_at_login_blocks_engine(self):
        def handler(method, url, **kwargs):
            if url == "https://wmrfast.com/":
                return FakeResponse(WMRFAST_HOME_LOGGED_OUT)
            if url.startswith("https://wmrfast.com/newcaptcha2.php"):
                return FakeResponse("", content=b"fake-png-bytes")
            return FakeResponse("not found", 404)

        patcher = mock.patch.object(
            server.requests, "Session",
            return_value=FakeSession(handler))
        patcher.start()
        self._patcher = patcher
        eng = server.WmrfastEngine()
        eng._sleep_interruptible = lambda s: True
        self._engines.append(eng)
        t = threading.Thread(target=eng.run_loop, daemon=True)
        eng.thread = t
        t.start()
        self.assertTrue(
            self._wait(lambda: eng.phase == "blocked"),
            "engine tidak masuk blocked saat captcha login")
        self.assertIn("MENUNGGU CAPTCHA", eng.blocked_reason or "")
        self.assertEqual(eng.blocked_task, "wmrfast-login")
        self.assertEqual(eng.snapshot()["health"], "degraded")
        # Loop berhenti (bukan jalan terus): thread keluar sendiri.
        t.join(timeout=3)
        self.assertFalse(t.is_alive())

    def test_no_pin_or_otp_form_on_status(self):
        client = server.app.test_client()
        html = client.get("/status").data.decode()
        # Kartu WMRFast ada, tapi TIDAK ADA formulir KIRIM PIN/OTP
        # untuknya (Aviso/Kronaz punya PIN; WMRFast tidak punya).
        self.assertIn("ENGINE WMRFAST", html)
        self.assertNotIn("KIRIM PIN", html.split("ENGINE WMRFAST")[1])
        self.assertNotIn("KIRIM OTP", html.split("ENGINE WMRFAST")[1])


class _FakeLocalOcr:
    """Stub OCR lokal untuk test login WMRFast v4.4.2: hasil preset
    per panggilan + diag palsu (tanpa nilai kode di diag)."""

    def __init__(self, results):
        # results: daftar (code|None, available) per panggilan.
        self.results = list(results)
        self.calls = 0
        self.image_bytes = None

    def __call__(self, image_bytes, emit):
        self.calls += 1
        self.image_bytes = image_bytes
        code, available = self.results[min(self.calls - 1,
                                           len(self.results) - 1)]
        diag = {"available": available, "bytes": len(image_bytes),
                "shape": [40, 120], "psm_digits": {7: 5, 8: 5, 6: 5}}
        return code, diag


class TestWmrfastLocalOcr(unittest.TestCase):
    """Login WMRFast v4.4.2: OCR LOKAL Tesseract -> login_ajax.php +
    login.php DILANJUTKAN (bukan probe). Nilai kode TIDAK PERNAH
    muncul di alasan/log."""

    def _client(self, handler, ocr, emitted=None):
        emit = (emitted.append if emitted is not None
                else (lambda m: None))
        return WmrfastClient(emit, session=FakeSession(handler),
                             ocr=ocr)

    def _handler(self, seen, ajax="ok", login_page="logged-in"):
        def handler(method, url, **kwargs):
            seen.append(url)
            if url == "https://wmrfast.com/":
                return FakeResponse(WMRFAST_HOME_LOGGED_OUT)
            if url.startswith("https://wmrfast.com/newcaptcha2.php"):
                return FakeResponse("", content=b"fake-png-bytes")
            if url == "https://wmrfast.com/login_ajax.php":
                return FakeResponse(ajax)
            if url == "https://wmrfast.com/login.php":
                if login_page == "logged-in":
                    return FakeResponse(WMRFAST_HOME_LOGGED_IN)
                if login_page == "otp":
                    return FakeResponse(WMRFAST_OTP_PAGE)
                return FakeResponse("<html><body>gagal</body></html>")
            return FakeResponse("not found", 404)
        return handler

    def test_login_ocr_success_continues_to_login_ajax(self):
        seen = []
        emitted = []
        ocr = _FakeLocalOcr([("48291", True)])
        client = self._client(self._handler(seen), ocr, emitted)
        with mock.patch.object(server.time, "sleep", lambda s: None):
            kind, payload = client.login("user1", "secret")
        self.assertEqual(kind, "ok")
        self.assertIn("osn_money", payload)
        self.assertIn("https://wmrfast.com/login_ajax.php", seen)
        self.assertIn("https://wmrfast.com/login.php", seen)
        self.assertEqual(ocr.calls, 1)
        self.assertEqual(ocr.image_bytes, b"fake-png-bytes")
        # Nilai kode TIDAK PERNAH muncul di log/alasan.
        self.assertNotIn("48291", "\n".join(emitted))
        self.assertNotIn("48291", payload)

    def test_login_ocr_invalid_result_never_submits(self):
        seen = []
        ocr = _FakeLocalOcr([("abc12", True)])
        client = self._client(self._handler(seen), ocr)
        kind, payload = client.login("user1", "secret",
                                     max_attempts=1)
        self.assertEqual(kind, "captcha")
        self.assertIn("MENUNGGU CAPTCHA", payload)
        self.assertTrue(all("login_ajax" not in u for u in seen))
        self.assertTrue(all("login.php" not in u for u in seen))

    def test_login_ocr_empty_retries_then_captcha(self):
        seen = []
        ocr = _FakeLocalOcr([(None, True), (None, True)])
        client = self._client(self._handler(seen), ocr)
        with mock.patch.object(server.time, "sleep", lambda s: None):
            kind, payload = client.login("user1", "secret",
                                         max_attempts=2)
        self.assertEqual(kind, "captcha")
        self.assertIn("MENUNGGU CAPTCHA", payload)
        self.assertEqual(ocr.calls, 2)
        self.assertTrue(all("login_ajax" not in u for u in seen))

    def test_login_ocr_unavailable_reports_clear_reason(self):
        seen = []
        ocr = _FakeLocalOcr([(None, False)])
        client = self._client(self._handler(seen), ocr)
        kind, payload = client.login("user1", "secret")
        self.assertEqual(kind, "captcha")
        self.assertIn("MENUNGGU CAPTCHA", payload)
        self.assertIn("Tesseract", payload)
        self.assertIn("Railpack", payload)

    def test_login_noh_retries_with_fresh_captcha(self):
        seen = []
        ajax_calls = {"n": 0}

        def handler(method, url, **kwargs):
            seen.append(url)
            if url == "https://wmrfast.com/":
                return FakeResponse(WMRFAST_HOME_LOGGED_OUT)
            if url.startswith("https://wmrfast.com/newcaptcha2.php"):
                return FakeResponse("", content=b"fake-png-bytes")
            if url == "https://wmrfast.com/login_ajax.php":
                ajax_calls["n"] += 1
                return FakeResponse(
                    "noh" if ajax_calls["n"] == 1 else "ok")
            if url == "https://wmrfast.com/login.php":
                return FakeResponse(WMRFAST_HOME_LOGGED_IN)
            return FakeResponse("not found", 404)

        ocr = _FakeLocalOcr([("48291", True), ("48291", True)])
        client = self._client(handler, ocr)
        with mock.patch.object(server.time, "sleep", lambda s: None):
            kind, payload = client.login("user1", "secret",
                                         max_attempts=2)
        self.assertEqual(kind, "ok")
        self.assertEqual(ocr.calls, 2)
        self.assertEqual(ajax_calls["n"], 2)

    def test_login_otp_detected_after_login_php(self):
        seen = []
        ocr = _FakeLocalOcr([("48291", True)])
        client = self._client(self._handler(seen, login_page="otp"),
                              ocr)
        with mock.patch.object(server.time, "sleep", lambda s: None):
            kind, payload = client.login("user1", "secret")
        self.assertEqual(kind, "otp")
        self.assertIn("OTP", payload)
        self.assertIn("subnet", payload)
        self.assertIsNotNone(client.pending_otp_params)

    def test_solve_captcha_tesseract_unavailable_without_cv2(self):
        # cv2 tidak ada -> available False, tanpa exception.
        with mock.patch.dict(sys.modules, {"cv2": None}):
            code, diag = server.solve_captcha_tesseract(
                b"fake-png-bytes", lambda m: None)
        self.assertIsNone(code)
        self.assertFalse(diag["available"])
        self.assertEqual(diag["bytes"], len(b"fake-png-bytes"))

    def test_ocr_fail_blocks_engine(self):
        """Engine: OCR gagal baca 5x -> blocked MENUNGGU CAPTCHA,
        loop berhenti (seperti captcha di v4.4.0)."""
        orig_user = server.Config.wmrfast_username
        orig_pass = server.Config.wmrfast_password
        server.Config.wmrfast_username = "user1"
        server.Config.wmrfast_password = "secret"
        patcher = None
        ocr_patcher = None
        sleep_patcher = None
        eng = None
        try:
            def handler(method, url, **kwargs):
                if url == "https://wmrfast.com/?r=2367798":
                    return FakeResponse("ref ok")
                if url == "https://wmrfast.com/":
                    return FakeResponse(WMRFAST_HOME_LOGGED_OUT)
                if url.startswith(
                        "https://wmrfast.com/newcaptcha2.php"):
                    return FakeResponse("", content=b"fake-png-bytes")
                return FakeResponse("not found", 404)

            patcher = mock.patch.object(
                server.requests, "Session",
                return_value=FakeSession(handler))
            patcher.start()
            ocr_patcher = mock.patch.object(
                server, "solve_captcha_tesseract",
                return_value=(None, {"available": True,
                                     "bytes": 14, "shape": [40, 120],
                                     "psm_digits": {7: 0, 8: 0, 6: 0}}))
            ocr_patcher.start()
            sleep_patcher = mock.patch.object(
                server.time, "sleep", lambda s: None)
            sleep_patcher.start()
            eng = server.WmrfastEngine()
            eng._sleep_interruptible = lambda s: True
            t = threading.Thread(target=eng.run_loop, daemon=True)
            eng.thread = t
            t.start()
            deadline = time.time() + 5.0
            while time.time() < deadline and eng.phase != "blocked":
                time.sleep(0.05)
            self.assertEqual(eng.phase, "blocked")
            self.assertIn("MENUNGGU CAPTCHA",
                          eng.blocked_reason or "")
            self.assertEqual(eng.blocked_task, "wmrfast-login")
            t.join(timeout=3)
            self.assertFalse(t.is_alive())
        finally:
            if sleep_patcher is not None:
                sleep_patcher.stop()
            if ocr_patcher is not None:
                ocr_patcher.stop()
            if patcher is not None:
                patcher.stop()
            if eng is not None:
                try:
                    eng.request_stop()
                except Exception:
                    pass
            server.Config.wmrfast_username = orig_user
            server.Config.wmrfast_password = orig_pass


class TestWmrfastEngineControl(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_history = server.HISTORY_FILE
        server.HISTORY_FILE = os.path.join(self._tmp.name, "history.json")
        self._orig_token = server.Config.status_token
        self._orig_user = server.Config.wmrfast_username
        self._orig_pass = server.Config.wmrfast_password
        self._orig_enabled = server.Config.wmrfast_enabled
        self._orig_engine = server.wmrfast_engine
        server.Config.status_token = ""
        server.Config.wmrfast_username = "user1"
        server.Config.wmrfast_password = "secret"
        server.Config.wmrfast_enabled = False

    def tearDown(self):
        try:
            server.wmrfast_engine.request_stop()
        except Exception:
            pass
        server.wmrfast_engine = self._orig_engine
        server.Config.wmrfast_enabled = self._orig_enabled
        server.Config.wmrfast_password = self._orig_pass
        server.Config.wmrfast_username = self._orig_user
        server.Config.status_token = self._orig_token
        server.HISTORY_FILE = self._orig_history
        self._tmp.cleanup()

    def _stub_loop(self, eng):
        def loop():
            eng.running = True
            eng.stop_event.wait()
            eng.running = False
        eng.run_loop = loop

    def _wait(self, cond, timeout=3.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if cond():
                return True
            time.sleep(0.05)
        return cond()

    def test_default_stopped(self):
        # WMRFAST_ENABLED default 0 -> engine tidak jalan otomatis.
        eng = server.WmrfastEngine()
        self.assertFalse(eng.enabled)
        self.assertFalse(eng.running)
        self.assertEqual(eng.phase, "stopped")

    def test_start_without_credentials_400(self):
        server.Config.wmrfast_username = ""
        server.Config.wmrfast_password = ""
        server.wmrfast_engine = server.WmrfastEngine()
        client = server.app.test_client()
        r = client.post("/wmrfast/control",
                        json={"action": "start"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("WMRFAST_USERNAME", r.get_json()["message"])

    def test_start_stop_json(self):
        eng = server.WmrfastEngine()
        self._stub_loop(eng)
        server.wmrfast_engine = eng
        client = server.app.test_client()
        r = client.post("/wmrfast/control", json={"action": "start"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self._wait(lambda: eng.running))
        snap = r.get_json()["wmrfast"]
        self.assertTrue(snap["enabled"])
        self.assertEqual(snap["username"], "us*****")
        r2 = client.post("/wmrfast/control", json={"action": "stop"})
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(self._wait(lambda: not eng.running))

    def test_invalid_action_400(self):
        client = server.app.test_client()
        r = client.post("/wmrfast/control", json={"action": "pause"})
        self.assertEqual(r.status_code, 400)

    def test_pin_action_400_no_pin_flow(self):
        # WMRFast TIDAK PUNYA alur PIN — action pin ditolak dengan
        # penjelasan, bukan pura-pura diproses.
        client = server.app.test_client()
        r = client.post("/wmrfast/control",
                        json={"action": "pin", "code": "123456"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("tidak punya alur PIN", r.get_json()["message"])

    def test_otp_action_400_captcha_blocks_first(self):
        # OTP tidak bisa di-submit: login berhenti di captcha dulu.
        client = server.app.test_client()
        r = client.post("/wmrfast/control",
                        json={"action": "otp", "code": "123456"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("MENUNGGU CAPTCHA", r.get_json()["message"])

    def test_control_token_protection(self):
        server.Config.status_token = "tok-xyz"
        client = server.app.test_client()
        self.assertEqual(
            client.post("/wmrfast/control",
                        json={"action": "stop"}).status_code, 401)
        self.assertEqual(
            client.post("/wmrfast/control",
                        json={"action": "stop"},
                        headers={"X-Status-Token": "salah"})
            .status_code, 401)
        eng = server.WmrfastEngine()
        self._stub_loop(eng)
        server.wmrfast_engine = eng
        r = client.post("/wmrfast/control", json={"action": "start"},
                        headers={"X-Status-Token": "tok-xyz"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self._wait(lambda: eng.running))
        client.post("/wmrfast/control", json={"action": "stop"},
                    headers={"X-Status-Token": "tok-xyz"})

    def test_form_post_redirects_to_status(self):
        eng = server.WmrfastEngine()
        self._stub_loop(eng)
        server.wmrfast_engine = eng
        client = server.app.test_client()
        r = client.post("/wmrfast/control",
                        data={"action": "start"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/status"))
        self.assertTrue(self._wait(lambda: eng.running))
        r2 = client.post("/wmrfast/control", data={"action": "stop"})
        self.assertEqual(r2.status_code, 302)

    def test_health_json_has_wmrfast_and_version(self):
        client = server.app.test_client()
        data = client.get("/").get_json()
        self.assertEqual(data["version"], "4.5.19")
        self.assertIn("wmrfast", data)
        self.assertFalse(data["wmrfast"]["enabled"])
        self.assertEqual(data["wmrfast"]["status"], "stopped")
        # Alur Satoshion + Aviso + Kronaz + SeoFast tidak berubah:
        # field lama tetap ada.
        self.assertIn("balance_sats", data)
        self.assertIn("total_verified_claims", data)
        self.assertIn("aviso", data)
        self.assertIn("kronaz", data)
        self.assertIn("seofast", data)

    def test_combined_health_degraded_when_wmrfast_blocked(self):
        eng = server.WmrfastEngine()
        server.wmrfast_engine = eng
        eng._set_last_task("youtube", "blocked",
                           "YouTube: tantangan captcha")
        client = server.app.test_client()
        try:
            data = client.get("/").get_json()
            self.assertEqual(data["health"], "degraded")
            tasks = [i["task"] for i in data["issues"]]
            self.assertIn("wmrfast-youtube", tasks)
            html = client.get("/status").data.decode()
            self.assertIn("ADA MASALAH", html)
            self.assertIn("WMRFast YouTube", html)
            self.assertIn("START WMRFAST", html)
            self.assertIn("STOP WMRFAST", html)
        finally:
            eng.last_tasks = {}

    def test_status_page_shows_wmrfast_card(self):
        client = server.app.test_client()
        html = client.get("/status").data.decode()
        self.assertIn("ENGINE WMRFAST", html)
        self.assertIn("START WMRFAST", html)


class TestWmrfastUnsupported(unittest.TestCase):
    def test_snapshot_unsupported_and_health_ok(self):
        eng = server.WmrfastEngine()
        snap = eng.snapshot()
        self.assertIn("withdraw", snap["unsupported"])
        self.assertIn("referral", snap["unsupported"])
        # Batas jujur referral: kunjungan pra-login ada, tapi atribusi
        # tidak bisa diverifikasi + hanya akun baru.
        self.assertIn("2367798", snap["unsupported"]["referral"])
        self.assertIn("akun baru", snap["unsupported"]["referral"])
        self.assertEqual(snap["health"], "ok")
        self.assertEqual(snap["issues"], [])

    def test_status_page_shows_not_supported(self):
        client = server.app.test_client()
        html = client.get("/status").data.decode()
        self.assertIn("ENGINE WMRFAST", html)
        self.assertIn("TIDAK DIDUKUNG", html)



# ---------------------------------------------------------------------------
# RollerCoin (v4.5.0)
# ---------------------------------------------------------------------------

ROLLERCOIN_CAPTCHA_REQUIRED = {
    "success": True,
    "data": {"is_captcha_required": True, "challenge": "abc",
             "width": "300px", "height": "300px", "max_dots": 5}}
ROLLERCOIN_CAPTCHA_FREE = {
    "success": True,
    "data": {"is_captcha_required": False}}
ROLLERCOIN_EMAIL_AUTH_OK = {
    "success": True,
    "data": {"email": "akhuncrypt005@gmail.com", "user_id": 123,
             "confirm_code_id": "cc-1"}}
ROLLERCOIN_VALIDATE_OK = {"success": True, "data": {}}
ROLLERCOIN_POWER_OK = {
    "success": True,
    "data": {"games": 1200, "miners": 0, "total": 1200, "bonus": 0,
             "power": 1200, "power_change": 0, "max_power": 1200,
             "current_power": 1200, "racks": 0}}
ROLLERCOIN_PROFILE_OK = {"success": True, "data": {"balance": 0.0}}


def _rollercoin_api_json(payload, status_code=200):
    return FakeResponse(json.dumps(payload), status_code=status_code)


class TestRollerCoinClient(unittest.TestCase):
    def _client(self, handler):
        return server.RollerCoinClient(
            lambda m: None, session=FakeSession(handler))

    def test_request_code_captcha_required_blocks_without_email_auth(self):
        session = FakeSession(
            lambda m, u, **k: _rollercoin_api_json(
                ROLLERCOIN_CAPTCHA_REQUIRED))
        client = server.RollerCoinClient(lambda m: None, session=session)
        kind, msg = client.request_code("akhuncrypt005@gmail.com")
        self.assertEqual(kind, "needs_captcha")
        self.assertIn("captcha", msg.lower())
        self.assertTrue(all(m == "GET" for m, _u in session.calls))
        self.assertNotIn("email-auth", "".join(u for _m, u in session.calls))

    def test_request_code_captcha_status_429(self):
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json(
                {"success": False, "error": "too many"}, status_code=429))
        kind, msg = client.request_code("akhuncrypt005@gmail.com")
        self.assertEqual(kind, "error")
        self.assertIn("429", msg)

    def test_request_code_sent_via_email_auth(self):
        seen = {}

        def handler(method, url, **kwargs):
            if "captcha-status" in url:
                return _rollercoin_api_json(ROLLERCOIN_CAPTCHA_FREE)
            seen["body"] = kwargs.get("json")
            return _rollercoin_api_json(ROLLERCOIN_EMAIL_AUTH_OK)

        client = self._client(handler)
        kind, _msg = client.request_code("akhuncrypt005@gmail.com")
        self.assertEqual(kind, "code_sent")
        self.assertEqual(client.user_id, 123)
        self.assertEqual(client.code_id, "cc-1")
        self.assertEqual(seen["body"]["mail"], "akhuncrypt005@gmail.com")
        self.assertEqual(seen["body"]["action"], "auth")

    def test_request_code_email_auth_error(self):
        def handler(method, url, **kwargs):
            if "captcha-status" in url:
                return _rollercoin_api_json(ROLLERCOIN_CAPTCHA_FREE)
            return _rollercoin_api_json(
                {"success": False, "error": "invalid_email"})

        client = self._client(handler)
        kind, msg = client.request_code("bukan-email")
        self.assertEqual(kind, "error")
        self.assertIn("invalid_email", msg)

    def test_submit_code_ok(self):
        def handler(method, url, **kwargs):
            if "captcha-status" in url:
                return _rollercoin_api_json(ROLLERCOIN_CAPTCHA_FREE)
            if "email-auth" in url:
                return _rollercoin_api_json(ROLLERCOIN_EMAIL_AUTH_OK)
            return _rollercoin_api_json(ROLLERCOIN_VALIDATE_OK)

        client = self._client(handler)
        self.assertEqual(client.request_code("akhuncrypt005@gmail.com")[0],
                         "code_sent")
        kind, _msg = client.submit_code("123456")
        self.assertEqual(kind, "ok")
        self.assertTrue(client.logged_in)

    def test_submit_code_without_request(self):
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json(ROLLERCOIN_VALIDATE_OK))
        kind, msg = client.submit_code("123456")
        self.assertEqual(kind, "error")
        self.assertIn("belum ada kode", msg)

    def test_submit_code_rejected(self):
        def handler(method, url, **kwargs):
            if "captcha-status" in url:
                return _rollercoin_api_json(ROLLERCOIN_CAPTCHA_FREE)
            if "email-auth" in url:
                return _rollercoin_api_json(ROLLERCOIN_EMAIL_AUTH_OK)
            return _rollercoin_api_json(
                {"success": False, "error": "wrong_code"})

        client = self._client(handler)
        client.request_code("akhuncrypt005@gmail.com")
        kind, msg = client.submit_code("000000")
        self.assertEqual(kind, "error")
        self.assertIn("wrong_code", msg)
        self.assertFalse(client.logged_in)

    def test_resend_code_updates_code_id(self):
        def handler(method, url, **kwargs):
            if "captcha-status" in url:
                return _rollercoin_api_json(ROLLERCOIN_CAPTCHA_FREE)
            if "email-auth" in url:
                return _rollercoin_api_json(ROLLERCOIN_EMAIL_AUTH_OK)
            return _rollercoin_api_json(
                {"success": True,
                 "data": {"confirm_code_id": "cc-2"}})

        client = self._client(handler)
        client.request_code("akhuncrypt005@gmail.com")
        kind, _msg = client.resend_code()
        self.assertEqual(kind, "code_sent")
        self.assertEqual(client.code_id, "cc-2")

    def test_fetch_power_parses_api(self):
        def handler(method, url, **kwargs):
            if "user-power-data" in url:
                return _rollercoin_api_json(ROLLERCOIN_POWER_OK)
            return _rollercoin_api_json(ROLLERCOIN_PROFILE_OK)

        client = self._client(handler)
        power, balance = client.fetch_power()
        self.assertEqual(power, 1200.0)
        self.assertEqual(balance, 0.0)
        self.assertTrue(client.logged_in)
        # v4.5.9: fixture membawa miners: 0 — terbaca sebagai 0,
        # bukan None (akun tanpa miner memang 0, bukan "belum terbaca").
        self.assertEqual(client.last_miners_power, 0.0)
        self.assertEqual(client.last_games_power, 1200.0)

    def test_fetch_power_parses_miners_field(self):
        # v4.5.9: field `miners` eksplisit dipakai langsung.
        # Bukti live 22:02 WIB: total 1.357.081.044 GH/s, kamar penuh
        # miner — miners JAUH lebih besar dari games (~56 ribu).
        def handler(method, url, **kwargs):
            if "user-power-data" in url:
                return _rollercoin_api_json({
                    "success": True,
                    "data": {"games": 56000, "miners": 1357021044,
                             "total": 1357081044, "bonus": 0,
                             "power": 1357081044,
                             "current_power": 1357081044}})
            return _rollercoin_api_json(ROLLERCOIN_PROFILE_OK)

        client = self._client(handler)
        power, _balance = client.fetch_power()
        self.assertEqual(power, 1357081044.0)
        self.assertEqual(client.last_games_power, 56000.0)
        self.assertEqual(client.last_miners_power, 1357021044.0)

    def test_fetch_power_derives_miners_when_field_missing(self):
        # v4.5.9: tanpa field miners -> total - games - bonus.
        def handler(method, url, **kwargs):
            if "user-power-data" in url:
                return _rollercoin_api_json({
                    "success": True,
                    "data": {"games": 1200, "total": 7000, "bonus": 300,
                             "power": 7000, "current_power": 7000}})
            return _rollercoin_api_json(ROLLERCOIN_PROFILE_OK)

        client = self._client(handler)
        power, _balance = client.fetch_power()
        self.assertEqual(power, 7000.0)
        self.assertEqual(client.last_miners_power, 5500.0)

    def test_fetch_power_derived_miners_clamped_at_zero(self):
        # Data aneh (total < games) -> miners 0, bukan negatif.
        def handler(method, url, **kwargs):
            if "user-power-data" in url:
                return _rollercoin_api_json({
                    "success": True,
                    "data": {"games": 1200, "total": 1000, "bonus": 0,
                             "power": 1000, "current_power": 1000}})
            return _rollercoin_api_json(ROLLERCOIN_PROFILE_OK)

        client = self._client(handler)
        client.fetch_power()
        self.assertEqual(client.last_miners_power, 0.0)

    def test_fetch_power_miners_unreadable_when_total_and_games_missing(self):
        # total/games tidak terbaca -> miners None (bukan 0).
        def handler(method, url, **kwargs):
            if "user-power-data" in url:
                return _rollercoin_api_json({
                    "success": True,
                    "data": {"total": None, "games": None, "miners": None}})
            return _rollercoin_api_json(ROLLERCOIN_PROFILE_OK)

        client = self._client(handler)
        power, _balance = client.fetch_power()
        self.assertIsNone(power)
        self.assertIsNone(client.last_miners_power)

    def test_fetch_power_unauthorized_means_logged_out(self):
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json(
                {"success": False, "error": "unauthorized"},
                status_code=401))
        power, balance = client.fetch_power()
        self.assertIsNone(power)
        self.assertIsNone(balance)
        self.assertFalse(client.logged_in)

    def test_fetch_power_parses_formatted_string_total(self):
        # v4.5.7: total sebagai string berformat tetap terbaca.
        def handler(method, url, **kwargs):
            if "user-power-data" in url:
                return _rollercoin_api_json({
                    "success": True,
                    "data": {"games": "1,200", "miners": 0,
                             "total": "1,200 Gh/s", "bonus": 0,
                             "power": "1,200", "current_power": "1,200"}})
            return _rollercoin_api_json(ROLLERCOIN_PROFILE_OK)

        client = self._client(handler)
        power, balance = client.fetch_power()
        self.assertEqual(power, 1200.0)
        self.assertEqual(client.last_games_power, 1200.0)
        self.assertEqual(client.last_total_power, 1200.0)
        self.assertTrue(client.logged_in)

    def test_fetch_power_falls_back_to_games_when_total_missing(self):
        # total null tapi games ada -> power tetap terbaca dari games.
        def handler(method, url, **kwargs):
            if "user-power-data" in url:
                return _rollercoin_api_json({
                    "success": True,
                    "data": {"games": 6552, "miners": 0, "total": None,
                             "bonus": 0, "power": None,
                             "current_power": None}})
            return _rollercoin_api_json(ROLLERCOIN_PROFILE_OK)

        client = self._client(handler)
        power, _balance = client.fetch_power()
        self.assertEqual(power, 6552.0)
        self.assertEqual(client.last_games_power, 6552.0)
        self.assertTrue(client.logged_in)

    def test_fetch_power_logs_shape_when_total_and_games_unreadable(self):
        # success=True tapi total/games tidak terbaca -> satu baris
        # diagnostik bentuk respons (bukan sekadar None diam-diam).
        msgs = []

        def handler(method, url, **kwargs):
            if "user-power-data" in url:
                return _rollercoin_api_json({
                    "success": True,
                    "data": {"total": {"weird": 1}, "games": None}})
            return _rollercoin_api_json(ROLLERCOIN_PROFILE_OK)

        client = server.RollerCoinClient(
            lambda m: msgs.append(m), session=FakeSession(handler))
        power, _balance = client.fetch_power()
        self.assertIsNone(power)
        self.assertTrue(client.logged_in)
        shape = [m for m in msgs if "tidak terbaca" in m]
        self.assertEqual(len(shape), 1)
        self.assertIn("total", shape[0])
        client.fetch_power()
        self.assertEqual(len([m for m in msgs if "tidak terbaca" in m]),
                         1)

    def test_fetch_power_refreshes_token_on_401_then_retries(self):
        # v4.5.7: access_token kedaluwarsa -> POST /api/auth/refresh
        # -> ulangi user-power-data dengan token baru.
        calls = {"power": 0}

        def handler(method, url, **kwargs):
            if "auth/refresh" in url:
                self.assertEqual(
                    kwargs.get("json", {}).get("refresh_token"), "r" * 30)
                return _rollercoin_api_json({
                    "success": True,
                    "data": {"access_token": "new-access-token-1234567890",
                             "refresh_token": "new-refresh-token-1234567890"}})
            if "user-power-data" in url:
                calls["power"] += 1
                if calls["power"] == 1:
                    return _rollercoin_api_json(
                        {"success": False, "error": "unauthorized"},
                        status_code=401)
                return _rollercoin_api_json(ROLLERCOIN_POWER_OK)
            return _rollercoin_api_json(ROLLERCOIN_PROFILE_OK)

        client = self._client(handler)
        client.access_token = "old-access-token-1234567890"
        client.refresh_token = "r" * 30
        power, _balance = client.fetch_power()
        self.assertEqual(power, 1200.0)
        self.assertTrue(client.logged_in)
        self.assertEqual(client.access_token, "new-access-token-1234567890")
        self.assertEqual(client.refresh_token,
                         "new-refresh-token-1234567890")
        self.assertEqual(calls["power"], 2)

    def test_refresh_sends_no_auth_headers_and_only_refresh_token(self):
        # v4.5.10 REGRESI: refresh HARUS persis client web (bundle
        # live chunk 8548, refreshTokens()) — TANPA Authorization
        # Bearer (token lama sudah kedaluwarsa), TANPA CSRF-Token,
        # body HANYA {"refresh_token": ...}. Versi lama mengirim
        # Bearer kedaluwarsa + platform "web" dan refresh diam-diam
        # gagal -> game 8 "Not authorized", game 9+ "belum login".
        seen = {}

        def handler(method, url, **kwargs):
            if "auth/refresh" in url:
                seen["headers"] = dict(kwargs.get("headers") or {})
                seen["body"] = kwargs.get("json")
                return _rollercoin_api_json({
                    "success": True,
                    "data": {"access_token": "new-access-token-1234567890",
                             "refresh_token": "new-refresh-token-1234567890"}})
            if "user-power-data" in url:
                if "refresh" not in seen:
                    seen["refresh"] = True
                    return _rollercoin_api_json(
                        {"success": False, "error": "unauthorized"},
                        status_code=401)
                return _rollercoin_api_json(ROLLERCOIN_POWER_OK)
            return _rollercoin_api_json(ROLLERCOIN_PROFILE_OK)

        client = self._client(handler)
        client.access_token = "a" * 30
        client.refresh_token = "r" * 30
        power, _balance = client.fetch_power()
        self.assertEqual(power, 1200.0)
        self.assertNotIn("Authorization", seen["headers"])
        self.assertNotIn("CSRF-Token", seen["headers"])
        self.assertEqual(seen["body"], {"refresh_token": "r" * 30})

    def _jwt(self, exp_in_seconds):
        import base64 as _b64
        header = _b64.urlsafe_b64encode(b'{"alg":"none"}').decode()
        payload = _b64.urlsafe_b64encode(json.dumps(
            {"exp": int(time.time()) + exp_in_seconds}).encode()).decode()
        return header + "." + payload + ".sig"

    def test_ensure_fresh_token_refreshes_expiring_jwt(self):
        # v4.5.10: JWT exp < 5 menit -> refresh proaktif; JWT masih
        # segar -> JANGAN refresh (tidak buang token yang hidup).
        calls = {"refresh": 0}

        def handler(method, url, **kwargs):
            if "auth/refresh" in url:
                calls["refresh"] += 1
                return _rollercoin_api_json({
                    "success": True,
                    "data": {"access_token": "tok-fresh",
                             "refresh_token": "r-fresh"}})
            return _rollercoin_api_json(ROLLERCOIN_POWER_OK)

        client = self._client(handler)
        client.access_token = self._jwt(60)
        client.refresh_token = "r" * 30
        self.assertTrue(client.ensure_fresh_token())
        self.assertEqual(calls["refresh"], 1)
        self.assertEqual(client.access_token, "tok-fresh")
        client.access_token = self._jwt(3600)
        self.assertTrue(client.ensure_fresh_token())
        self.assertEqual(calls["refresh"], 1)

    def test_ensure_fresh_token_refreshes_old_opaque_token(self):
        # v4.5.10: token opaque (exp tidak terbaca) -> refresh kalau
        # sudah dipakai > 600 detik; token opaque muda -> jangan.
        calls = {"refresh": 0}

        def handler(method, url, **kwargs):
            if "auth/refresh" in url:
                calls["refresh"] += 1
                return _rollercoin_api_json({
                    "success": True,
                    "data": {"access_token": "tok-new",
                             "refresh_token": "r-new"}})
            return _rollercoin_api_json(ROLLERCOIN_POWER_OK)

        client = self._client(handler)
        client.access_token = "a" * 30
        client.refresh_token = "r" * 30
        client.token_obtained_at = time.time() - 700
        self.assertTrue(client.ensure_fresh_token())
        self.assertEqual(calls["refresh"], 1)
        client.token_obtained_at = time.time()
        self.assertTrue(client.ensure_fresh_token())
        self.assertEqual(calls["refresh"], 1)

    def test_api_sends_bearer_and_csrf_headers_when_token_set(self):
        # REGRESI v4.5.5: _api WAJIB mengirim Authorization Bearer +
        # CSRF-Token kalau token ada (persis helper j() di JS) — tanpa
        # ini sesi impor dari Tab Web selalu 401 di fetch_power.
        seen = {}

        def handler(method, url, **kwargs):
            seen["headers"] = dict(kwargs.get("headers") or {})
            if "user-power-data" in url:
                return _rollercoin_api_json(ROLLERCOIN_POWER_OK)
            return _rollercoin_api_json(ROLLERCOIN_PROFILE_OK)

        client = self._client(handler)
        client.access_token = "acc-token-1234567890"
        client.csrf_token = "csrf-123"
        power, _bal = client.fetch_power()
        self.assertEqual(power, 1200.0)
        self.assertEqual(seen["headers"].get("Authorization"),
                         "Bearer acc-token-1234567890")
        self.assertEqual(seen["headers"].get("CSRF-Token"), "csrf-123")

    def test_import_web_session_ok_verifies_via_power(self):
        # v4.5.5: token Web diverifikasi dengan user-power-data
        # SEBELUM mengaku login — token valid -> ok + logged_in.
        seen = {}

        def handler(method, url, **kwargs):
            seen["headers"] = dict(kwargs.get("headers") or {})
            if "user-power-data" in url:
                return _rollercoin_api_json(ROLLERCOIN_POWER_OK)
            return _rollercoin_api_json(ROLLERCOIN_PROFILE_OK)

        client = self._client(handler)
        kind, _msg = client.import_web_session(
            "a" * 30, "r" * 30, "csrf-1")
        self.assertEqual(kind, "ok")
        self.assertTrue(client.logged_in)
        self.assertEqual(seen["headers"].get("Authorization"),
                         "Bearer " + "a" * 30)

    def test_import_web_session_rejected_token_not_stored(self):
        # Token kedaluwarsa/ditolak (401) -> error DAN token dibuang,
        # bukan disimpan lalu mengaku login.
        # v4.5.17: token engine lama yang SEHAT harus DIPERTAHANKAN
        # (bukan di-None-kan) — versi lama menimpa dulu lalu
        # mengeset kedua token jadi None saat verifikasi gagal.
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json(
                {"success": False, "error": "unauthorized"},
                status_code=401))
        client.access_token = "h" * 30
        client.refresh_token = "o" * 30
        client.logged_in = True
        kind, msg = client.import_web_session("a" * 30, "r" * 30)
        self.assertEqual(kind, "error")
        self.assertTrue(client.logged_in)
        self.assertEqual(client.access_token, "h" * 30)
        self.assertEqual(client.refresh_token, "o" * 30)
        self.assertEqual(client.token_import_failed_count, 1)
        self.assertIn("ditolak", client.last_token_death_reason)
        self.assertIn("login ulang", msg)

    def test_import_web_session_ok_replaces_old_tokens(self):
        # v4.5.17: token Web valid -> diadopsi, token engine lama
        # diganti (bukan dipertahankan) — verifikasi lewat probe.
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json(
                ROLLERCOIN_POWER_OK if "user-power-data" in u
                else ROLLERCOIN_PROFILE_OK))
        client.access_token = "h" * 30
        client.refresh_token = "o" * 30
        client.logged_in = True
        kind, _msg = client.import_web_session(
            "a" * 30, "r" * 30, "csrf-1")
        self.assertEqual(kind, "ok")
        self.assertTrue(client.logged_in)
        self.assertEqual(client.access_token, "a" * 30)
        self.assertEqual(client.refresh_token, "r" * 30)
        self.assertEqual(client.csrf_token, "csrf-1")
        self.assertEqual(client.token_import_failed_count, 0)

    def test_import_web_session_ok_via_refresh_retry(self):
        # v4.5.17: access token Web kedaluwarsa tapi refresh token
        # valid -> probe me-refresh sekali (rotasi) lalu sukses ->
        # token HASIL ROTASI yang diadopsi, bukan token Web mentah.
        calls = {"power": 0}

        def handler(method, url, **kwargs):
            if "auth/refresh" in url:
                return _rollercoin_api_json({
                    "success": True,
                    "data": {"access_token": "new-access-1234567890",
                             "refresh_token": "new-refresh-1234567890"}})
            if "user-power-data" in url:
                calls["power"] += 1
                if calls["power"] == 1:
                    return _rollercoin_api_json(
                        {"success": False, "error": "unauthorized"},
                        status_code=401)
                return _rollercoin_api_json(ROLLERCOIN_POWER_OK)
            return _rollercoin_api_json(ROLLERCOIN_PROFILE_OK)

        client = self._client(handler)
        client.access_token = "h" * 30
        client.refresh_token = "o" * 30
        kind, _msg = client.import_web_session("a" * 30, "r" * 30)
        self.assertEqual(kind, "ok")
        self.assertTrue(client.logged_in)
        self.assertEqual(client.access_token, "new-access-1234567890")
        self.assertEqual(client.refresh_token, "new-refresh-1234567890")
        self.assertEqual(calls["power"], 2)

    def test_import_missing_token_counts_failure(self):
        # v4.5.17: token kosong -> error + counter impor gagal naik.
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json(ROLLERCOIN_POWER_OK))
        kind, _msg = client.import_web_session("", "")
        self.assertEqual(kind, "error")
        self.assertEqual(client.token_import_failed_count, 1)
        self.assertIsNotNone(client.last_token_death_reason)

    def test_refresh_success_increments_counter(self):
        # v4.5.17: refresh sukses -> token_refresh_count naik 1;
        # refresh gagal -> counter tetap + death reason terisi.
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json({
                "success": True,
                "data": {"access_token": "new-access-1234567890",
                         "refresh_token": "new-refresh-1234567890"}}))
        client.refresh_token = "o" * 30
        self.assertTrue(client.refresh_access_token())
        self.assertEqual(client.token_refresh_count, 1)
        self.assertIsNone(client.last_token_death_reason)

        client2 = self._client(
            lambda m, u, **k: _rollercoin_api_json(
                {"success": False, "error": "expired"},
                status_code=401))
        client2.refresh_token = "o" * 30
        self.assertFalse(client2.refresh_access_token())
        self.assertEqual(client2.token_refresh_count, 0)
        self.assertIn("gagal", client2.last_token_death_reason)

    def test_import_web_session_missing_token(self):
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json(ROLLERCOIN_POWER_OK))
        kind, _msg = client.import_web_session("", "")
        self.assertEqual(kind, "error")
        self.assertFalse(client.logged_in)

    def test_rollercoin_encode_matches_js_bundle_vectors(self):
        # v4.5.6: qe()/la() di-reverse dari bundle live (AES-256-CBC,
        # key = MD5hex turunan UID, IV dYQ9R99bkKLsLHad, PKCS7,
        # base64). Vector di bawah dihitung implementasi referensi
        # Node yang ditranskrip langsung dari kode JS asli — Python
        # HARUS sepakat byte-for-byte, kalau tidak encode-data
        # ditolak RollerCoin ("Data can't be encoded").
        self.assertEqual(
            server.rollercoin_derive_key("12345"),
            "0ed090e1aa769c50823cda74e8ed6af5")
        self.assertEqual(
            server.rollercoin_derive_key("no-digits-here"),
            "1509fa0bcf93e7bfe8038fc0886e84d4")
        self.assertEqual(
            server.rollercoin_encode({"game_number": 1}, "12345"),
            "UhhkyltbWZpFrQ6Ir+SXMJXnDCABHw3mQpFStfs58JI=")
        self.assertEqual(
            server.rollercoin_encode({"game_number": 1},
                                     "no-digits-here"),
            "u7fbHNhe5UlFz99HIBT2lu3T3ugXXvmRXAHeH0IgUfE=")
        self.assertEqual(
            server.rollercoin_encode(
                {"power": 6000, "time": 1796820000000,
                 "user_game_id": 987654, "win_status": 3}, "12345"),
            "nVl9H7HUz3FCcXYmonYu7Z1hKzuAaonEJb+RtPLBRC3eRHEaKeRIdmDB"
            "s4uWr4g09YObu1gIPPIND6NVqutJGN1NuegdTCkOVZCp2xYly9o=")

    def test_rollercoin_score_max_is_five_times_lv1_reward(self):
        # Tabel Se bundle: skor maks Lv1 / 5 = reward Lv1 script
        # ter-decode di SEMUA 15 game — power yang diberikan server
        # = skor/5, jadi delta yang diverifikasi engine konsisten.
        for gid in range(1, 16):
            self.assertEqual(
                server.ROLLERCOIN_SCORE_MAX[gid][1] // 5,
                server.ROLLERCOIN_REWARD_LV1[gid])
            self.assertEqual(
                server.ROLLERCOIN_SCORE_MAX[gid][1] % 5, 0)

    def test_rollercoin_reward_at_level(self):
        # v4.5.12: reward = Se[game][level] / 5 (bukan selalu Lv1).
        # Lv1 harus sama dengan REWARD_LV1 di semua game; Lv3 game 2
        # = 38610/5 = 7722; semua skor di tabel habis dibagi 5.
        for gid in range(1, 16):
            self.assertEqual(
                server.rollercoin_reward_at_level(gid, 1),
                server.ROLLERCOIN_REWARD_LV1[gid])
            for lvl in range(1, 11):
                self.assertEqual(
                    server.ROLLERCOIN_SCORE_MAX[gid][lvl] % 5, 0)
                self.assertEqual(
                    server.rollercoin_reward_at_level(gid, lvl),
                    server.ROLLERCOIN_SCORE_MAX[gid][lvl] // 5)
        self.assertEqual(
            server.rollercoin_reward_at_level(2, 3), 7722)
        self.assertEqual(
            server.rollercoin_reward_at_level(14, 10), 16000)
        # Level di luar 1-10 / game tak dikenal -> fallback Lv1.
        self.assertEqual(
            server.rollercoin_reward_at_level(1, 99),
            server.ROLLERCOIN_REWARD_LV1[1])
        self.assertEqual(
            server.rollercoin_reward_at_level(1, None),
            server.ROLLERCOIN_REWARD_LV1[1])

    def test_play_game_stores_real_level_from_start_response(self):
        # v4.5.12: level ASLI (bukan Lv1) dari games_data_response +
        # game_start_response disimpan di client.game_levels — game 2
        # Lv3 -> skor 38610 (bukan 32760 Lv1).
        seen = {"posts": []}

        class FakeWS:
            def __init__(self):
                self.queue = [
                    json.dumps({"cmd": "games_data_response",
                                "cmdval": [{"game_number": 2,
                                            "level": {"level": 3},
                                            "cool_down": 0}]}),
                    json.dumps({"cmd": "game_start_response",
                                "cmdval": {"user_game_id": 888,
                                           "game_number": 2,
                                           "level": {"level": 3},
                                           "cool_down": 0}}),
                    json.dumps({"cmd": "game_finished_accepted",
                                "cmdval": {"power": 7722}}),
                ]

            def send(self, raw):
                pass

            def recv(self):
                return self.queue.pop(0)

            def settimeout(self, _s):
                pass

            def close(self):
                pass

        def handler(method, url, **kwargs):
            if "user-profile-data" in url:
                return _rollercoin_api_json(
                    {"success": True,
                     "data": {"id": "12345", "name": "HENSON WALTER"}})
            seen["posts"].append((url, kwargs.get("json")))
            return _rollercoin_api_json(
                {"success": True, "data": "enc-data-xyz"})

        client = self._client(handler)
        client.logged_in = True
        client.access_token = "tok-1234567890"
        fake_ws = FakeWS()
        client._ws_game_connect = lambda timeout=20: fake_ws
        orig_duration = server.ROLLERCOIN_GAME_DURATION_S[2]
        server.ROLLERCOIN_GAME_DURATION_S[2] = 0
        try:
            kind, detail = client.play_game(2)
        finally:
            server.ROLLERCOIN_GAME_DURATION_S[2] = orig_duration
        self.assertEqual(kind, "ok")
        # v4.5.13: skor = maks Lv3 (38610) x 85% (+/-2%) = 32046-33591.
        import re as _re
        _m = _re.search(r"skor (\d+)", detail)
        self.assertIsNotNone(_m, detail)
        self.assertGreaterEqual(int(_m.group(1)), 32046)
        self.assertLessEqual(int(_m.group(1)), 33591)
        self.assertEqual(client.game_levels.get(2), 3)

    def test_play_game_requires_login(self):
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json(ROLLERCOIN_POWER_OK))
        client.logged_in = False
        kind, detail = client.play_game(1)
        self.assertEqual(kind, "error")
        self.assertIn("belum login", detail)

    def test_play_game_cooldown_from_games_data_is_skip(self):
        # v4.5.14: cool_down > 0 di games_data -> kind "cooldown"
        # (3-tuple dengan sisa detik), BUKAN "error".
        class FakeWS:
            def __init__(self):
                self.queue = [
                    json.dumps({"cmd": "games_data_response",
                                "cmdval": [{"game_number": 1,
                                            "level": {"level": 1},
                                            "cool_down": 120}]}),
                ]

            def send(self, raw):
                pass

            def recv(self):
                return self.queue.pop(0)

            def settimeout(self, _s):
                pass

            def close(self):
                pass

        def handler(method, url, **kwargs):
            if "user-profile-data" in url:
                return _rollercoin_api_json(
                    {"success": True,
                     "data": {"id": "12345", "name": "HENSON WALTER"}})
            return _rollercoin_api_json(
                {"success": True, "data": "enc-data-xyz"})

        client = self._client(handler)
        client.logged_in = True
        client.access_token = "tok-1234567890"
        client._ws_game_connect = lambda timeout=20: FakeWS()
        res = client.play_game(1)
        self.assertEqual(res[0], "cooldown")
        self.assertIn("cooling down", res[1])
        self.assertEqual(res[2], 120)

    def test_play_game_cooldown_from_start_response_is_skip(self):
        # v4.5.14: cool_down > 0 di game_start_response -> kind
        # "cooldown" juga (bukan "error").
        class FakeWS:
            def __init__(self):
                self.queue = [
                    json.dumps({"cmd": "games_data_response",
                                "cmdval": [{"game_number": 1,
                                            "level": {"level": 1},
                                            "cool_down": 0}]}),
                    json.dumps({"cmd": "game_start_response",
                                "cmdval": {"user_game_id": 777,
                                           "game_number": 1,
                                           "level": {"level": 1},
                                           "cool_down": 90}}),
                ]

            def send(self, raw):
                pass

            def recv(self):
                return self.queue.pop(0)

            def settimeout(self, _s):
                pass

            def close(self):
                pass

        def handler(method, url, **kwargs):
            if "user-profile-data" in url:
                return _rollercoin_api_json(
                    {"success": True,
                     "data": {"id": "12345", "name": "HENSON WALTER"}})
            return _rollercoin_api_json(
                {"success": True, "data": "enc-data-xyz"})

        client = self._client(handler)
        client.logged_in = True
        client.access_token = "tok-1234567890"
        client._ws_game_connect = lambda timeout=20: FakeWS()
        res = client.play_game(1)
        self.assertEqual(res[0], "cooldown")
        self.assertIn("cooling down", res[1])
        self.assertEqual(res[2], 90)

    def test_play_game_full_flow_mocked_ws_and_api(self):
        # Alur lengkap dengan WS + API di-mock: games_data ->
        # start (encode-start-game-data) -> tunggu durasi (di-0-kan
        # di test ini) -> finish (encode-data) -> accepted.
        # Memastikan wiring encode + WS cmd + payload benar.
        seen = {"posts": [], "ws_sent": []}

        class FakeWS:
            def __init__(self):
                self.queue = [
                    json.dumps({"cmd": "games_data_response",
                                "cmdval": [{"game_number": 1,
                                            "level": {"level": 1},
                                            "cool_down": 0}]}),
                    json.dumps({"cmd": "game_start_response",
                                "cmdval": {"user_game_id": 777,
                                           "game_number": 1,
                                           "level": {"level": 1},
                                           "cool_down": 0}}),
                    json.dumps({"cmd": "game_finished_accepted",
                                "cmdval": {"power": 1200}}),
                ]

            def send(self, raw):
                seen["ws_sent"].append(json.loads(raw))

            def recv(self):
                return self.queue.pop(0)

            def settimeout(self, _s):
                pass

            def close(self):
                pass

        def handler(method, url, **kwargs):
            if "user-profile-data" in url:
                return _rollercoin_api_json(
                    {"success": True,
                     "data": {"id": "12345", "name": "HENSON WALTER"}})
            seen["posts"].append((url, kwargs.get("json")))
            return _rollercoin_api_json(
                {"success": True, "data": "enc-data-xyz"})

        client = self._client(handler)
        client.logged_in = True
        client.access_token = "tok-123"
        fake_ws = FakeWS()
        client._ws_game_connect = lambda timeout=20: fake_ws
        orig_duration = server.ROLLERCOIN_GAME_DURATION_S[1]
        server.ROLLERCOIN_GAME_DURATION_S[1] = 0
        try:
            kind, detail = client.play_game(1)
        finally:
            server.ROLLERCOIN_GAME_DURATION_S[1] = orig_duration
        self.assertEqual(kind, "ok")
        # v4.5.13: skor = maks Lv1 (6000) x persentase manual
        # default 85% (+/-2%) = 4980-5220, bukan lagi 6000 mentah.
        import re as _re
        _m = _re.search(r"skor (\d+)", detail)
        self.assertIsNotNone(_m, detail)
        self.assertGreaterEqual(int(_m.group(1)), 4980)
        self.assertLessEqual(int(_m.group(1)), 5220)
        start_posts = [p for p in seen["posts"]
                       if "encode-start-game-data" in p[0]]
        self.assertEqual(len(start_posts), 1)
        self.assertEqual(
            start_posts[0][1]["data"],
            server.rollercoin_encode({"game_number": 1}, "12345"))
        end_posts = [p for p in seen["posts"]
                     if "encode-data" in p[0]
                     and "encode-start" not in p[0]]
        self.assertEqual(len(end_posts), 1)
        cmds = [m.get("cmd") for m in seen["ws_sent"]]
        self.assertIn("game_start_request", cmds)
        self.assertIn("game_end_request", cmds)
        end_req = [m for m in seen["ws_sent"]
                   if m.get("cmd") == "game_end_request"][0]
        self.assertEqual(end_req["cmdval"], "enc-data-xyz")

    def test_play_game_start_rejected_is_error_not_blocked(self):
        def handler(method, url, **kwargs):
            if "user-profile-data" in url:
                return _rollercoin_api_json(
                    {"success": True, "data": {"id": "12345"}})
            return _rollercoin_api_json(
                {"success": False, "error": "invalid_data"})

        class FakeWS:
            def send(self, _raw):
                pass

            def recv(self):
                return json.dumps(
                    {"cmd": "games_data_response", "cmdval": []})

            def settimeout(self, _s):
                pass

            def close(self):
                pass

        client = self._client(handler)
        client.logged_in = True
        client.access_token = "tok-123"
        client._ws_game_connect = lambda timeout=20: FakeWS()
        kind, detail = client.play_game(1)
        self.assertEqual(kind, "error")
        self.assertIn("encode-start-game-data", detail)

    def test_fetch_power_network_error_keeps_logged_in(self):
        # v4.5.8: BrokenPipe di tengah loop (game 6, 14:20:26 WIB)
        # JANGAN set logged_in=False — itu gangguan jaringan sesaat,
        # bukan sesi mati. Bacaan terakhir dipakai, loop lanjut.
        def handler(method, url, **kwargs):
            raise ConnectionError("Broken pipe")

        client = self._client(handler)
        client.logged_in = True
        client.last_total_power = 500.0
        client.last_games_power = 500.0
        power, balance = client.fetch_power()
        self.assertEqual(power, 500.0)
        self.assertIsNone(balance)
        self.assertTrue(client.logged_in)

    def test_fetch_power_non_json_keeps_logged_in(self):
        # Respons 200 tapi bukan JSON — gangguan sesaat juga, bukan
        # sesi mati.
        client = self._client(
            lambda m, u, **k: FakeResponse("bukan json"))
        client.logged_in = True
        client.last_total_power = 700.0
        power, _balance = client.fetch_power()
        self.assertEqual(power, 700.0)
        self.assertTrue(client.logged_in)

    def test_play_game_recovers_login_via_refresh(self):
        # v4.5.8: logged_in False tapi token ada -> refresh dulu,
        # baru menyerah "belum login".
        def handler(method, url, **kwargs):
            if "auth/refresh" in url:
                return _rollercoin_api_json(
                    {"success": True,
                     "data": {"access_token": "tok-2",
                              "refresh_token": "r-2"}})
            if "user-power-data" in url:
                return _rollercoin_api_json(ROLLERCOIN_POWER_OK)
            if "user-profile-data" in url:
                return _rollercoin_api_json(
                    {"success": True,
                     "data": {"id": "12345", "name": "HENSON WALTER"}})
            return _rollercoin_api_json(
                {"success": True, "data": "enc-data-xyz"})

        class FakeWS:
            def __init__(self):
                self.queue = [
                    json.dumps({"cmd": "games_data_response",
                                "cmdval": [{"game_number": 1,
                                            "level": {"level": 1},
                                            "cool_down": 0}]}),
                    json.dumps({"cmd": "game_start_response",
                                "cmdval": {"user_game_id": 777,
                                           "game_number": 1,
                                           "level": {"level": 1},
                                           "cool_down": 0}}),
                    json.dumps({"cmd": "game_finished_accepted",
                                "cmdval": {"power": 1200}}),
                ]

            def send(self, _raw):
                pass

            def recv(self):
                return self.queue.pop(0)

            def settimeout(self, _s):
                pass

            def ping(self):
                pass

            def close(self):
                pass

        client = self._client(handler)
        client.logged_in = False
        client.access_token = "tok-1"
        client.refresh_token = "r-1"
        client._ws_game_connect = lambda timeout=20: FakeWS()
        orig_duration = server.ROLLERCOIN_GAME_DURATION_S[1]
        server.ROLLERCOIN_GAME_DURATION_S[1] = 0
        try:
            kind, detail = client.play_game(1)
        finally:
            server.ROLLERCOIN_GAME_DURATION_S[1] = orig_duration
        self.assertEqual(kind, "ok")
        self.assertEqual(client.access_token, "tok-2")

    def test_play_game_keeps_ws_alive_during_long_wait(self):
        # v4.5.8: game durasi 60-70 dtk gagal karena WS diam selama
        # tidur buta. Selama tunggu, play_game harus recv() (jawab
        # ping) + ping berkala — WS tidak boleh putus.
        class TimeoutExc(Exception):
            pass

        TimeoutExc.__name__ = "WebSocketTimeoutException"

        class FakeWS:
            def __init__(self):
                self.queue = [
                    json.dumps({"cmd": "games_data_response",
                                "cmdval": [{"game_number": 1,
                                            "level": {"level": 1},
                                            "cool_down": 0}]}),
                    json.dumps({"cmd": "game_start_response",
                                "cmdval": {"user_game_id": 777,
                                           "game_number": 1,
                                           "level": {"level": 1},
                                           "cool_down": 0}}),
                ]
                self.pings = 0
                self.sent = []

            def send(self, raw):
                self.sent.append(json.loads(raw))
                if json.loads(raw).get("cmd") == "game_end_request":
                    self.queue.append(json.dumps(
                        {"cmd": "game_finished_accepted",
                         "cmdval": {"power": 1200}}))

            def recv(self):
                if self.queue:
                    return self.queue.pop(0)
                raise TimeoutExc("timed out")

            def settimeout(self, _s):
                pass

            def ping(self):
                self.pings += 1

            def close(self):
                pass

        def handler(method, url, **kwargs):
            if "user-profile-data" in url:
                return _rollercoin_api_json(
                    {"success": True,
                     "data": {"id": "12345", "name": "HENSON WALTER"}})
            return _rollercoin_api_json(
                {"success": True, "data": "enc-data-xyz"})

        client = self._client(handler)
        client.logged_in = True
        client.access_token = "tok-123"
        fake_ws = FakeWS()
        client._ws_game_connect = lambda timeout=20: fake_ws
        orig_duration = server.ROLLERCOIN_GAME_DURATION_S[1]
        server.ROLLERCOIN_GAME_DURATION_S[1] = 2
        try:
            kind, detail = client.play_game(1)
        finally:
            server.ROLLERCOIN_GAME_DURATION_S[1] = orig_duration
        self.assertEqual(kind, "ok")
        self.assertGreaterEqual(fake_ws.pings, 1)

    def test_play_game_finish_retries_on_new_ws(self):
        # v4.5.8: finish tidak terjawab di WS pertama (mati di ujung)
        # -> coba sekali lagi lewat WS baru, encode ulang.
        class TimeoutExc(Exception):
            pass

        TimeoutExc.__name__ = "WebSocketTimeoutException"

        class FakeWS:
            def __init__(self, accept_on_end):
                self.accept_on_end = accept_on_end
                self.queue = [
                    json.dumps({"cmd": "games_data_response",
                                "cmdval": [{"game_number": 1,
                                            "level": {"level": 1},
                                            "cool_down": 0}]}),
                    json.dumps({"cmd": "game_start_response",
                                "cmdval": {"user_game_id": 777,
                                           "game_number": 1,
                                           "level": {"level": 1},
                                           "cool_down": 0}}),
                ]

            def send(self, raw):
                if json.loads(raw).get("cmd") == "game_end_request" \
                        and self.accept_on_end:
                    self.queue.append(json.dumps(
                        {"cmd": "game_finished_accepted",
                         "cmdval": {"power": 1200}}))

            def recv(self):
                if self.queue:
                    return self.queue.pop(0)
                raise TimeoutExc("timed out")

            def settimeout(self, _s):
                pass

            def ping(self):
                pass

            def close(self):
                pass

        def handler(method, url, **kwargs):
            if "user-profile-data" in url:
                return _rollercoin_api_json(
                    {"success": True,
                     "data": {"id": "12345", "name": "HENSON WALTER"}})
            return _rollercoin_api_json(
                {"success": True, "data": "enc-data-xyz"})

        client = self._client(handler)
        client.logged_in = True
        client.access_token = "tok-123"
        sockets = [FakeWS(False), FakeWS(True)]
        client._ws_game_connect = (
            lambda timeout=20: sockets.pop(0))
        orig_duration = server.ROLLERCOIN_GAME_DURATION_S[1]
        server.ROLLERCOIN_GAME_DURATION_S[1] = 0
        try:
            kind, detail = client.play_game(1)
        finally:
            server.ROLLERCOIN_GAME_DURATION_S[1] = orig_duration
        self.assertEqual(kind, "ok")
        self.assertEqual(sockets, [])

    def test_play_game_retries_finish_after_not_authorized(self):
        # v4.5.10: token mati SELAMA game berjalan — encode-data di
        # finish ditolak "Not authorized" padahal start lolos
        # (game 8 Coin Flip, 15:28:46 WIB). play_game harus refresh
        # + WS baru + finish ulang sekali, bukan langsung gagal.
        calls = {"encode_data": 0, "refresh": 0}

        class FakeWS:
            def __init__(self):
                self.queue = [
                    json.dumps({"cmd": "games_data_response",
                                "cmdval": [{"game_number": 1,
                                            "level": {"level": 1},
                                            "cool_down": 0}]}),
                    json.dumps({"cmd": "game_start_response",
                                "cmdval": {"user_game_id": 777,
                                           "game_number": 1,
                                           "level": {"level": 1},
                                           "cool_down": 0}}),
                    json.dumps({"cmd": "game_finished_accepted",
                                "cmdval": {"power": 1200}}),
                ]

            def send(self, _raw):
                pass

            def recv(self):
                return self.queue.pop(0)

            def settimeout(self, _s):
                pass

            def ping(self):
                pass

            def close(self):
                pass

        def handler(method, url, **kwargs):
            if "user-profile-data" in url:
                return _rollercoin_api_json(
                    {"success": True,
                     "data": {"id": "12345", "name": "HENSON WALTER"}})
            if "auth/refresh" in url:
                calls["refresh"] += 1
                return _rollercoin_api_json({
                    "success": True,
                    "data": {"access_token": "tok-2",
                             "refresh_token": "r-2"}})
            if "encode-data" in url and "encode-start" not in url:
                calls["encode_data"] += 1
                if calls["encode_data"] == 1:
                    return _rollercoin_api_json({
                        "success": False,
                        "error": "Not authorized to access "
                                 "this resource"}, status_code=401)
                return _rollercoin_api_json(
                    {"success": True, "data": "enc-data-xyz"})
            return _rollercoin_api_json(
                {"success": True, "data": "enc-data-xyz"})

        client = self._client(handler)
        client.logged_in = True
        client.access_token = "a" * 30
        client.refresh_token = "r" * 30
        client._ws_game_connect = lambda timeout=20: FakeWS()
        orig_duration = server.ROLLERCOIN_GAME_DURATION_S[1]
        server.ROLLERCOIN_GAME_DURATION_S[1] = 0
        try:
            kind, detail = client.play_game(1)
        finally:
            server.ROLLERCOIN_GAME_DURATION_S[1] = orig_duration
        self.assertEqual(kind, "ok")
        self.assertEqual(calls["refresh"], 1)
        self.assertEqual(calls["encode_data"], 2)
        self.assertEqual(client.access_token, "tok-2")

    def test_verify_power_delta(self):
        # Aturan yang sama seperti reward lain: VERIFIED hanya dari delta.
        self.assertEqual(
            server.verify_reward(1200, 0.0, 1200.0, "ok"), "VERIFIED")
        self.assertEqual(
            server.verify_reward(1200, 0.0, 0.0, "ok"), "UNVERIFIED")
        self.assertEqual(
            server.verify_reward(1200, None, 1200.0, "ok"), "UNVERIFIED")
        self.assertEqual(
            server.verify_reward(0, 0.0, 0.0, "ok"), "ZERO_REWARD")


class TestRollerCoinEngineControl(unittest.TestCase):
    def setUp(self):
        self._orig_token = server.Config.status_token
        self._orig_email = server.Config.rollercoin_email
        self._orig_enabled = server.Config.rollercoin_enabled
        self._orig_engine = server.rollercoin_engine
        server.Config.status_token = ""
        server.Config.rollercoin_email = "akhuncrypt005@gmail.com"
        server.Config.rollercoin_enabled = False
        # v4.5.15: isolasi file statistik per test — engine baru
        # memuat rollercoin_stats.json; tanpa direktori segar per
        # test, counter dari test sebelumnya terbaca lagi.
        self._tmp_stats = tempfile.TemporaryDirectory()
        self._orig_session_path = os.environ.get("ROLLERCOIN_SESSION_PATH")
        os.environ["ROLLERCOIN_SESSION_PATH"] = os.path.join(
            self._tmp_stats.name, "rollercoin_session.json")

    def tearDown(self):
        try:
            server.rollercoin_engine.request_stop()
        except Exception:
            pass
        server.rollercoin_engine = self._orig_engine
        server.Config.rollercoin_enabled = self._orig_enabled
        server.Config.rollercoin_email = self._orig_email
        server.Config.status_token = self._orig_token
        if self._orig_session_path is None:
            os.environ.pop("ROLLERCOIN_SESSION_PATH", None)
        else:
            os.environ["ROLLERCOIN_SESSION_PATH"] = self._orig_session_path
        self._tmp_stats.cleanup()

    def _stub_loop(self, eng):
        def loop():
            eng.running = True
            eng.stop_event.wait()
            eng.running = False
        eng.run_loop = loop

    def _wait(self, cond, timeout=3.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if cond():
                return True
            time.sleep(0.05)
        return cond()

    def test_default_stopped(self):
        eng = server.RollerCoinEngine()
        self.assertFalse(eng.running)
        self.assertEqual(eng.phase, "stopped")
        self.assertEqual(len(eng.enabled_games), 15)

    def test_start_without_email_400(self):
        server.Config.rollercoin_email = ""
        server.rollercoin_engine = server.RollerCoinEngine()
        client = server.app.test_client()
        r = client.post("/rollercoin/control", json={"action": "start"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("ROLLERCOIN_EMAIL", r.get_json()["message"])

    def test_start_stop_json(self):
        eng = server.RollerCoinEngine()
        self._stub_loop(eng)
        server.rollercoin_engine = eng
        client = server.app.test_client()
        r = client.post("/rollercoin/control", json={"action": "start"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(self._wait(lambda: eng.running))
        snap = r.get_json()["rollercoin"]
        self.assertEqual(snap["module"], "rollercoin")
        self.assertTrue(snap["enabled"])
        self.assertEqual(snap["email"], "ak*****@gmail.com")
        r2 = client.post("/rollercoin/control", json={"action": "stop"})
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(self._wait(lambda: not eng.running))

    def test_snapshot_shows_real_level_reward_duration_and_game_name(self):
        # v4.5.12: snapshot games.<id> membawa level + reward ASLI
        # (bukan Lv1 statis) + durasi ASLI semua 15 game; current_game
        # = NAMA game (bukan id angka). Level belum diketahui -> null
        # (APK tampil "Lv —"), bukan Lv1 palsu.
        eng = server.RollerCoinEngine()
        eng.game_levels = {2: 3, 14: 10}
        eng.current_game = 2
        snap = eng.snapshot()
        g2 = snap["games"]["2"]
        self.assertEqual(g2["level"], 3)
        self.assertEqual(g2["reward"], 7722)
        self.assertEqual(g2["reward_lv1"], 6552)
        self.assertEqual(g2["time_s"], 40)
        g14 = snap["games"]["14"]
        self.assertEqual(g14["level"], 10)
        self.assertEqual(g14["reward"], 16000)
        self.assertEqual(g14["time_s"], 45)
        # Durasi asli game 1-12 (dulu None / "—" di APK).
        self.assertEqual(snap["games"]["1"]["time_s"], 40)
        self.assertEqual(snap["games"]["4"]["time_s"], 60)
        self.assertEqual(snap["games"]["5"]["time_s"], 70)
        self.assertEqual(snap["games"]["15"]["time_s"], 30)
        # Belum pernah main -> level + reward null (jujur).
        self.assertIsNone(snap["games"]["1"]["level"])
        self.assertIsNone(snap["games"]["1"]["reward"])
        self.assertEqual(snap["current_game"], "Token Blaster")
        eng.current_game = None
        self.assertIsNone(eng.snapshot()["current_game"])

    def test_invalid_action_400(self):
        client = server.app.test_client()
        r = client.post("/rollercoin/control", json={"action": "pause"})
        self.assertEqual(r.status_code, 400)

    def test_code_action_when_not_waiting_400(self):
        eng = server.RollerCoinEngine()
        server.rollercoin_engine = eng
        client = server.app.test_client()
        r = client.post("/rollercoin/control",
                        json={"action": "code", "code": "123456"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("menunggu", r.get_json()["message"])

    def test_request_code_captcha_sets_waiting_captcha(self):
        eng = server.RollerCoinEngine()
        eng.client = server.RollerCoinClient(
            lambda m: None,
            session=FakeSession(
                lambda m, u, **k: _rollercoin_api_json(
                    ROLLERCOIN_CAPTCHA_REQUIRED)))
        server.rollercoin_engine = eng
        client = server.app.test_client()
        r = client.post("/rollercoin/control",
                        json={"action": "request_code"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("captcha", r.get_json()["message"].lower())
        self.assertEqual(eng.phase, "waiting_captcha")
        self.assertTrue(eng.needs_captcha)

    def test_set_games_and_toggle(self):
        eng = server.RollerCoinEngine()
        server.rollercoin_engine = eng
        client = server.app.test_client()
        r = client.post("/rollercoin/control",
                        json={"action": "set_games", "games": [1, 2]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(eng.enabled_games, {1, 2})
        r = client.post("/rollercoin/control",
                        json={"action": "toggle", "game": 3})
        self.assertEqual(r.status_code, 200)
        self.assertIn(3, eng.enabled_games)
        r = client.post("/rollercoin/control",
                        json={"action": "toggle", "game": 1})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(1, eng.enabled_games)

    def test_set_session_imports_web_login(self):
        # v4.5.5 (laporan "Udah login di web tapi masih begitu gk ke
        # save" 9 Des 2026 20:13 WIB): token localStorage Tab Web
        # dipakai engine lewat action set_session — diverifikasi
        # dengan user-power-data, snapshot logged_in True.
        eng = server.RollerCoinEngine()
        eng.client = server.RollerCoinClient(
            lambda m: None,
            session=FakeSession(
                lambda m, u, **k: _rollercoin_api_json(
                    ROLLERCOIN_POWER_OK if "user-power-data" in u
                    else ROLLERCOIN_PROFILE_OK)))
        server.rollercoin_engine = eng
        client = server.app.test_client()
        r = client.post("/rollercoin/control", json={
            "action": "set_session",
            "access_token": "a" * 30, "refresh_token": "r" * 30,
            "csrf_token": "csrf-1"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["rollercoin"]["logged_in"])
        self.assertEqual(eng.phase, "idle")

    def test_set_session_missing_token_400(self):
        eng = server.RollerCoinEngine()
        server.rollercoin_engine = eng
        client = server.app.test_client()
        r = client.post("/rollercoin/control",
                        json={"action": "set_session"})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.get_json()["rollercoin"]["logged_in"])

    def test_set_session_rejected_token_400(self):
        # Token ditolak RollerCoin (401 di user-power-data) -> 400,
        # engine TIDAK mengaku login.
        eng = server.RollerCoinEngine()
        eng.client = server.RollerCoinClient(
            lambda m: None,
            session=FakeSession(
                lambda m, u, **k: _rollercoin_api_json(
                    {"success": False, "error": "unauthorized"},
                    status_code=401)))
        server.rollercoin_engine = eng
        client = server.app.test_client()
        r = client.post("/rollercoin/control", json={
            "action": "set_session",
            "access_token": "a" * 30, "refresh_token": "r" * 30})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.get_json()["rollercoin"]["logged_in"])
        r = client.post("/rollercoin/control",
                        json={"action": "set_games", "games": []})
        self.assertEqual(r.status_code, 400)

    def test_set_session_rejected_while_engine_logged_in(self):
        # v4.5.17 (single-holder): engine masih login -> set_session
        # DITOLAK mentah-mentah, token engine tidak disentuh.
        # Mencegah token WebView basi mencabut token sehat (race
        # rotating refresh token, SESSION-LIFETIME.md).
        eng = server.RollerCoinEngine()
        eng.client = server.RollerCoinClient(
            lambda m: None,
            session=FakeSession(
                lambda m, u, **k: _rollercoin_api_json(
                    ROLLERCOIN_POWER_OK if "user-power-data" in u
                    else ROLLERCOIN_PROFILE_OK)))
        eng.client.access_token = "h" * 30
        eng.client.refresh_token = "o" * 30
        eng.client.logged_in = True
        server.rollercoin_engine = eng
        client = server.app.test_client()
        r = client.post("/rollercoin/control", json={
            "action": "set_session",
            "access_token": "a" * 30, "refresh_token": "r" * 30})
        self.assertEqual(r.status_code, 400)
        self.assertTrue(r.get_json()["rollercoin"]["logged_in"])
        self.assertEqual(eng.client.access_token, "h" * 30)
        self.assertEqual(eng.client.refresh_token, "o" * 30)

    def test_snapshot_has_token_diagnostics(self):
        # v4.5.17: snapshot memuat counter umur sesi (tanpa token).
        eng = server.RollerCoinEngine()
        eng.client = server.RollerCoinClient(
            lambda m: None,
            session=FakeSession(
                lambda m, u, **k: _rollercoin_api_json(
                    ROLLERCOIN_POWER_OK if "user-power-data" in u
                    else ROLLERCOIN_PROFILE_OK)))
        eng.client.token_refresh_count = 3
        eng.client.token_import_failed_count = 2
        eng.client.last_token_death_reason = "refresh token gagal: x"
        snap = eng.snapshot()
        self.assertEqual(snap["token_refresh_count"], 3)
        self.assertEqual(snap["token_import_failed_count"], 2)
        self.assertEqual(snap["last_token_death_reason"],
                         "refresh token gagal: x")

    def test_snapshot_token_diagnostics_default_without_client(self):
        # v4.5.17: tanpa client (belum pernah login) -> counter 0,
        # death reason None — snapshot tidak boleh crash.
        eng = server.RollerCoinEngine()
        snap = eng.snapshot()
        self.assertEqual(snap["token_refresh_count"], 0)
        self.assertEqual(snap["token_import_failed_count"], 0)
        self.assertIsNone(snap["last_token_death_reason"])

    def _engine_with_stub_client(self, reads):
        """Engine + client stub: reads = daftar (total, games) yang
        dikembalikan fetch_power() secara berurutan; play_game
        selalu 'ok' (submit diterima)."""

        class StubClient:
            def __init__(self, reads):
                self._reads = list(reads)
                self.last_total_power = None
                self.last_games_power = None
                self.logged_in = True

            def fetch_power(self):
                total, games = self._reads.pop(0)
                self.last_total_power = total
                self.last_games_power = games
                return (total, 0.0)

            def play_game(self, game_id, stop_fn=None,
                          score_pct=None, force_loss=False):
                self.last_score = None
                self.last_win_status = None
                return ("ok", "diterima")

        eng = server.RollerCoinEngine()
        eng.client = StubClient(reads)
        return eng

    def test_play_one_game_verifies_from_games_power_delta(self):
        # v4.5.7: games 0 -> 1200 = VERIFIED (metrik games, bukan total).
        eng = self._engine_with_stub_client([(0.0, 0.0), (1200.0, 1200.0)])
        self.assertEqual(eng._play_one_game(1), "ok")
        self.assertEqual(eng.total_verified_games, 1)
        info = eng.last_tasks["1"]
        self.assertEqual(info["outcome"], "verified")
        self.assertEqual(info["power_metric"], "games")
        self.assertEqual(info["power_before"], 0.0)
        self.assertEqual(info["power_after"], 1200.0)
        # v4.5.8: hasil game HARUS masuk recent_log (Activity Log APK
        # menampilkan log server — "log berhasil game" harus ada).
        recent = eng.snapshot()["recent_log"]
        self.assertTrue(any("Coin Click" in line and "VERIFIED" in line
                            for line in recent))
        self.assertTrue(any("+1200" in line for line in recent))

    def test_play_one_game_unit_mismatch_is_not_verified(self):
        # Delta 1.2e12 untuk reward 1200 = satuan tidak cocok
        # (mis. mentah H/s vs Gh/s) -> UNVERIFIED, bukan VERIFIED palsu.
        eng = self._engine_with_stub_client(
            [(0.0, 0.0), (1200000000000.0, 1200000000000.0)])
        self.assertEqual(eng._play_one_game(1), "unverified")
        self.assertEqual(eng.total_verified_games, 0)
        self.assertIn("satuan", eng.last_tasks["1"]["detail"])

    def test_play_one_game_unreadable_power_says_so(self):
        # Submit diterima tapi power tidak terbaca -> UNVERIFIED
        # dengan alasan yang jelas (bukan "tidak naik").
        eng = self._engine_with_stub_client([(None, None), (None, None)])
        self.assertEqual(eng._play_one_game(1), "unverified")
        self.assertIn("tidak terbaca", eng.last_tasks["1"]["detail"])
        # v4.5.8: kegagalan juga masuk recent_log.
        recent = eng.snapshot()["recent_log"]
        self.assertTrue(any("tidak terbaca" in line for line in recent))

    def test_play_one_game_retries_after_login_recovery(self):
        # v4.5.8: gagal "belum login" di tengah loop -> refresh +
        # coba sekali lagi sebelum dihitung gagal (game 6).
        class RetryStub:
            def __init__(self):
                self._reads = [(0.0, 0.0), (0.0, 0.0), (1200.0, 1200.0)]
                self.last_total_power = None
                self.last_games_power = None
                self.logged_in = True
                self._plays = 0

            def fetch_power(self):
                total, games = self._reads.pop(0)
                self.last_total_power = total
                self.last_games_power = games
                return (total, 0.0)

            def refresh_access_token(self):
                self.logged_in = True
                return True

            def play_game(self, game_id, stop_fn=None,
                          score_pct=None, force_loss=False):
                self.last_score = None
                self.last_win_status = None
                self._plays += 1
                if self._plays == 1:
                    return ("error", "Coin Click: belum login — login "
                                     "dulu dengan kode dari email.")
                return ("ok", "diterima")

        eng = server.RollerCoinEngine()
        eng.client = RetryStub()
        self.assertEqual(eng._play_one_game(1), "ok")
        self.assertEqual(eng.total_verified_games, 1)
        self.assertEqual(eng.consecutive_fails, 0)

    def test_play_one_game_retries_on_encode_not_authorized(self):
        # v4.5.10: play_game gagal "encode-data ditolak:
        # Not authorized" (token mati di tengah game, game 8) —
        # level engine juga harus refresh + coba sekali lagi,
        # bukan langsung dihitung gagal.
        class RetryStub:
            def __init__(self):
                self._reads = [(0.0, 0.0), (0.0, 0.0), (1200.0, 1200.0)]
                self.last_total_power = None
                self.last_games_power = None
                self.logged_in = True
                self._plays = 0

            def fetch_power(self):
                total, games = self._reads.pop(0)
                self.last_total_power = total
                self.last_games_power = games
                return (total, 0.0)

            def refresh_access_token(self):
                self.logged_in = True
                return True

            def play_game(self, game_id, stop_fn=None,
                          score_pct=None, force_loss=False):
                self.last_score = None
                self.last_win_status = None
                self._plays += 1
                if self._plays == 1:
                    return ("error", "Coin Click: encode-data ditolak: "
                                     "Not authorized to access "
                                     "this resource")
                return ("ok", "diterima")

        eng = server.RollerCoinEngine()
        eng.client = RetryStub()
        self.assertEqual(eng._play_one_game(1), "ok")
        self.assertEqual(eng.total_verified_games, 1)
        self.assertEqual(eng.consecutive_fails, 0)

    def test_health_json_has_rollercoin_and_version(self):
        client = server.app.test_client()
        data = client.get("/").get_json()
        self.assertEqual(data["version"], "4.5.19")
        self.assertIn("rollercoin", data)
        snap = data["rollercoin"]
        self.assertEqual(snap["module"], "rollercoin")
        self.assertEqual(snap["status"], "stopped")
        self.assertEqual(snap["loop_count"], 0)  # v4.5.8: hitungan loop
        # v4.5.9: breakdown power selalu ada di snapshot (None kalau
        # belum login / belum terbaca — bukan kunci yang hilang).
        self.assertIn("total_power", snap)
        self.assertIn("games_power", snap)
        self.assertIn("miners_power", snap)
        self.assertIsNone(snap["total_power"])
        self.assertIsNone(snap["games_power"])
        self.assertIsNone(snap["miners_power"])
        self.assertEqual(len(snap["games"]), 15)
        self.assertIn("withdraw", snap["unsupported"])
        self.assertIn("buy_miner", snap["unsupported"])
        self.assertTrue(any(u["key"] == "score-submit-endpoint"
                            for u in snap["unverified"]))
        # Engine lain tidak berubah.
        self.assertIn("wmrfast", data)
        self.assertIn("aviso", data)

    def test_snapshot_refreshes_power_live_when_logged_in(self):
        # v4.5.9 auto-update: snapshot() membaca ulang user-power-data
        # (bukan cache engine) selama engine sudah login — miner baru
        # langsung kebaca. Throttle 10 dtk: snapshot kedua langsung
        # tidak fetch lagi; setelah 11 dtk fetch lagi.
        import time as _time

        class LiveStub:
            def __init__(self):
                self.logged_in = True
                self.calls = 0
                self.last_games_power = 56000.0
                self.last_miners_power = 1357021044.0

            def fetch_power(self):
                self.calls += 1
                return (1357081044.0, 0.12)

        eng = server.RollerCoinEngine()
        stub = LiveStub()
        eng.client = stub
        eng.power = 1000.0  # bacaan lama (stale)
        snap = eng.snapshot()
        self.assertEqual(stub.calls, 1)
        self.assertEqual(snap["power_ghs"], 1357081044.0)
        self.assertEqual(snap["miners_power"], 1357021044.0)
        self.assertEqual(snap["games_power"], 56000.0)
        stub.last_miners_power = 9999999999.0
        snap2 = eng.snapshot()
        self.assertEqual(stub.calls, 1)  # throttle: belum 10 dtk
        self.assertEqual(snap2["miners_power"], 1357021044.0)
        eng._last_power_refresh_at = _time.time() - 11
        snap3 = eng.snapshot()
        self.assertEqual(stub.calls, 2)
        self.assertEqual(snap3["miners_power"], 9999999999.0)

    def test_snapshot_no_refresh_when_not_logged_in(self):
        # Belum login: snapshot() TIDAK memanggil fetch_power (tidak
        # ada sesi yang bisa dibaca) dan tidak crash.
        class LoggedOutStub:
            logged_in = False

            def fetch_power(self):
                raise AssertionError("fetch_power tidak boleh dipanggil")

        eng = server.RollerCoinEngine()
        eng.client = LoggedOutStub()
        snap = eng.snapshot()
        self.assertIsNone(snap["power_ghs"])
        self.assertIsNone(snap["miners_power"])

    def test_snapshot_survives_refresh_failure(self):
        # fetch_power melempar (mis. stub tes kehabisan bacaan):
        # snapshot() tetap jalan dengan bacaan terakhir, bukan 500.
        class RaisingStub:
            logged_in = True
            last_games_power = None
            last_miners_power = None

            def fetch_power(self):
                raise RuntimeError("jaringan putus")

        eng = server.RollerCoinEngine()
        eng.client = RaisingStub()
        eng.power = 1234.0
        snap = eng.snapshot()
        self.assertEqual(snap["power_ghs"], 1234.0)

    def test_snapshot_carries_power_breakdown(self):
        # v4.5.9: snapshot membawa total/games/miners power; power_ghs
        # dipertahankan (APK lama) dan total_power == power_ghs.
        eng = server.RollerCoinEngine()
        eng.power = 1357081044.0
        eng.games_power = 56000.0
        eng.miners_power = 1357021044.0
        snap = eng.snapshot()
        self.assertEqual(snap["power_ghs"], 1357081044.0)
        self.assertEqual(snap["total_power"], 1357081044.0)
        self.assertEqual(snap["games_power"], 56000.0)
        self.assertEqual(snap["miners_power"], 1357021044.0)
        # Engine baru (belum login): breakdown None, bukan 0.
        fresh = server.RollerCoinEngine().snapshot()
        self.assertIsNone(fresh["power_ghs"])
        self.assertIsNone(fresh["total_power"])
        self.assertIsNone(fresh["games_power"])
        self.assertIsNone(fresh["miners_power"])

    def test_status_page_shows_rollercoin_card(self):
        client = server.app.test_client()
        html = client.get("/status").data.decode()
        self.assertIn("ENGINE ROLLERCOIN", html)
        self.assertIn("START ROLLERCOIN", html)
        self.assertIn("KIRIM KODE LOGIN KE EMAIL", html)
        self.assertIn("TIDAK DIDUKUNG", html)

    def test_web_proxy_rewrites_urls(self):
        eng = server.RollerCoinEngine()
        eng.client = server.RollerCoinClient(
            lambda m: None,
            session=FakeSession(lambda m, u, **k: FakeResponse(
                '<a href="https://rollercoin.com/game">Game</a>'
                '<a href="/miners">Miners</a>'
                '<img src="/img/logo.png">',
                headers={"Content-Type": "text/html"})))
        server.rollercoin_engine = eng
        client = server.app.test_client()
        r = client.get("/rollercoin/web")
        self.assertEqual(r.status_code, 200)
        body = r.data.decode()
        self.assertIn("/rollercoin/web/game", body)
        self.assertIn("/rollercoin/web/miners", body)
        self.assertNotIn("https://rollercoin.com", body)

    def test_web_proxy_rewrite_no_double_prefix_and_cdn_via_host(self):
        html = (
            '<link rel="canonical" href="https://rollercoin.com/">'
            '<link rel="stylesheet" href="https://productionassets.'
            'rollercoin.com/next-app/x.css">'
            '<a href="/game">Game</a>'
            '<a href="/rollercoin/web/game">Sudah proxy</a>'
            # JSON-LD RollerCoin sendiri yang cacat (live 9 Des 2026).
            '"url":"https://rollercoin.comhttps://productionassets.'
            'rollercoin.com/next-app/y.jpeg"')
        out = server._rollercoin_rewrite_html(html)
        self.assertNotIn("https://rollercoin.com", out)
        self.assertNotIn("https://productionassets.rollercoin.com", out)
        self.assertNotIn("/rollercoin/web/rollercoin/web", out)
        self.assertIn('href="/rollercoin/web/"', out)
        self.assertIn(
            "/rollercoin/web/__host__/productionassets.rollercoin.com/"
            "next-app/x.css", out)
        self.assertIn('href="/rollercoin/web/game"', out)

    def test_web_proxy_rejects_non_rollercoin_host(self):
        server.rollercoin_engine = server.RollerCoinEngine()
        client = server.app.test_client()
        r = client.get("/rollercoin/web/__host__/evil.example.com/x")
        self.assertEqual(r.status_code, 400)

    def _stub_proxy_engine(self, handler):
        eng = server.RollerCoinEngine()
        eng.client = server.RollerCoinClient(
            lambda m: None, session=FakeSession(handler))
        server.rollercoin_engine = eng
        return eng

    def test_origin_api_proxy_forwards_to_rollercoin(self):
        # Tab Web "Gk merespon" 9 Des 2026: JS memanggil /api/*
        # relatif terhadap origin WebView (host Railway) — tanpa
        # route ini Flask menjawab 404 dan tombol CONTINUE spinner
        # selamanya (live: /api/auth/captcha-status via proxy root
        # = 404, via /rollercoin/web/api/... = 400 RollerCoin).
        seen = {}

        def handler(method, url, **kwargs):
            seen["method"] = method
            seen["url"] = url
            return FakeResponse('{"success":true,"data":{}}',
                                headers={"Content-Type":
                                         "application/json"})
        self._stub_proxy_engine(handler)
        client = server.app.test_client()
        r = client.get("/api/auth/captcha-status"
                       "?fingerprint=abc&action=auth")
        self.assertEqual(r.status_code, 200)
        self.assertIn("success", r.data.decode())
        self.assertEqual(seen["method"], "GET")
        self.assertEqual(
            seen["url"],
            "https://rollercoin.com/api/auth/captcha-status"
            "?fingerprint=abc&action=auth")

    def test_origin_locales_proxy_forwards(self):
        # Kunci i18n mentah (LOGIN.ROLLERCOINLOGIN, signUp.email):
        # file terjemahan di-fetch /locales/* relatif terhadap
        # origin — tanpa route ini Flask 404.
        def handler(method, url, **kwargs):
            return FakeResponse('{"signUp.email":"Email"}',
                                headers={"Content-Type":
                                         "application/json"})
        self._stub_proxy_engine(handler)
        client = server.app.test_client()
        r = client.get("/locales/auth/en.json?v=abc123")
        self.assertEqual(r.status_code, 200)
        self.assertIn("signUp.email", r.data.decode())

    def test_origin_next_data_and_fav_proxy(self):
        def handler(method, url, **kwargs):
            return FakeResponse('{"pageProps":{}}',
                                headers={"Content-Type":
                                         "application/json"})
        self._stub_proxy_engine(handler)
        client = server.app.test_client()
        r = client.get("/_next/data/abc123/en/sign-in.json")
        self.assertEqual(r.status_code, 200)
        r = client.get("/fav/rollercoin_favicon.ico")
        self.assertEqual(r.status_code, 200)

    def test_static_origin_proxy_via_before_request(self):
        # Route /static bawaan Flask membayangi route buatan
        # (terverifikasi: selalu 404) — /static/* dicegat di
        # before_request. Gambar hamster.svg relatif jadi rusak
        # di Tab Web tanpa ini.
        seen = {}

        def handler(method, url, **kwargs):
            seen["url"] = url
            return FakeResponse(
                "<svg></svg>",
                headers={"Content-Type": "image/svg+xml"})
        self._stub_proxy_engine(handler)
        client = server.app.test_client()
        r = client.get("/static/img/icon/hamster.svg?v=1.0.6")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(
            seen["url"],
            "https://rollercoin.com/static/img/icon/hamster.svg"
            "?v=1.0.6")

    def test_web_proxy_trailing_slash_200(self):
        # /rollercoin/web/ (trailing slash) sebelumnya Flask 404:
        # converter <path:> tidak cocok string kosong.
        def handler(method, url, **kwargs):
            return FakeResponse("<html></html>",
                                headers={"Content-Type": "text/html"})
        self._stub_proxy_engine(handler)
        client = server.app.test_client()
        r = client.get("/rollercoin/web/")
        self.assertEqual(r.status_code, 200)

    def test_catchall_root_relative_spa_paths_proxied(self):
        # "Setelah masuk kode malah gini" 9 Des 2026 18:39 WIB:
        # /thank-you-verify RollerCoin berisi
        # `setTimeout(() => { location.href = '/game'; }, 1000)` —
        # navigasi HARD root-relative. Di WebView (origin Railway)
        # '/game' jadi https://<railway>/game dan Flask 404 putih
        # (live: /game, /thank-you-verify, /sign-in, /market semua
        # 404; hanya /rollercoin/web/* yang 200). Catch-all v4.5.2
        # mem-proxy path tak dikenal itu ke rollercoin.com.
        seen = {}

        def handler(method, url, **kwargs):
            seen.setdefault("urls", []).append(url)
            return FakeResponse(
                "<html><body>game</body></html>",
                headers={"Content-Type": "text/html"})
        self._stub_proxy_engine(handler)
        client = server.app.test_client()
        r = client.get("/game?starters_quests=true")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(
            seen["urls"][0],
            "https://rollercoin.com/game?starters_quests=true")
        r = client.get("/thank-you-verify")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(seen["urls"][1],
                         "https://rollercoin.com/thank-you-verify")
        r = client.get("/market")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(seen["urls"][2],
                         "https://rollercoin.com/market")

    def test_catchall_denylist_stays_flask_404(self):
        # /telegram, /webhook, /start, /stop TETAP 404 Flask —
        # jangan di-proxy ke RollerCoin (keputusan tanpa Telegram;
        # test_no_telegram_routes juga mengunci ini).
        seen = {}

        def handler(method, url, **kwargs):
            seen["called"] = True
            return FakeResponse("<html></html>",
                                headers={"Content-Type": "text/html"})
        self._stub_proxy_engine(handler)
        client = server.app.test_client()
        for path in ("/telegram", "/webhook", "/start", "/stop"):
            r = client.get(path)
            self.assertEqual(r.status_code, 404)
        self.assertNotIn("called", seen)

    def test_catchall_thankyou_redirect_script_survives(self):
        # Isi /thank-you-verify yang sebenarnya: redirect lewat
        # VARIABEL (`let redirectPage = '/game'; ... location.href
        # = redirectPage;`) — rewrite HTML TIDAK menangkap ini
        # (rule href= hanya cocok kalau string '/...' langsung
        # mengikuti `href =`), jadi navigasi berikutnya mendarat
        # di /game root Railway dan HANYA catch-all yang
        # menyelamatkannya (test di atas). Sebaliknya, assignment
        # LANGSUNG `location.href = '/game'` SUDAH ditulis ulang
        # rule (3) menjadi /rollercoin/web/game — buktikan di sini
        # supaya perilaku rewrite ini terkunci.
        def handler(method, url, **kwargs):
            return FakeResponse(
                "<script>location.href = '/game';</script>",
                headers={"Content-Type": "text/html"})
        self._stub_proxy_engine(handler)
        client = server.app.test_client()
        r = client.get("/thank-you-verify")
        self.assertEqual(r.status_code, 200)
        self.assertIn("location.href = '/rollercoin/web/game';",
                      r.data.decode())

    def test_web_proxy_post_json_body_forwarded(self):
        # POST proxy v4.5.0 memakai request.form.to_dict() —
        # POST JSON email-auth jadi body kosong. Sekarang raw body
        # + Content-Type diteruskan apa adanya.
        seen = {}

        def handler(method, url, **kwargs):
            seen["data"] = kwargs.get("data")
            seen["ctype"] = kwargs.get("headers", {}).get("Content-Type")
            return FakeResponse('{"success":true,"data":{}}',
                                headers={"Content-Type":
                                         "application/json"})
        self._stub_proxy_engine(handler)
        client = server.app.test_client()
        payload = {"mail": "a@b.c", "action": "auth"}
        r = client.post("/rollercoin/web/api/auth/email-auth",
                        json=payload)
        self.assertEqual(r.status_code, 200)
        # Flask test client mengurutkan key JSON (sort_keys), jadi
        # bandingkan isi yang di-parse, bukan byte-per-byte.
        self.assertEqual(json.loads(seen["data"].decode()), payload)
        self.assertEqual(seen["ctype"], "application/json")

    def test_web_proxy_forwards_set_cookie_without_domain(self):
        # Set-Cookie ber-Domain=.rollercoin.com ditolak WebView
        # (origin-nya Railway) — sesi Tab Web tidak pernah
        # tersimpan. Domain= harus dibuang.
        def handler(method, url, **kwargs):
            return FakeResponse(
                "<html></html>",
                headers={"Content-Type": "text/html",
                         "Set-Cookie": ("sess=abc; Domain=.rollercoin"
                                        ".com; Path=/; Secure")})
        self._stub_proxy_engine(handler)
        client = server.app.test_client()
        r = client.get("/rollercoin/web/sign-in")
        self.assertEqual(r.status_code, 200)
        cookies = r.headers.getlist("Set-Cookie")
        self.assertEqual(len(cookies), 1)
        self.assertIn("sess=abc", cookies[0])
        self.assertNotIn("Domain=", cookies[0])

    def test_web_proxy_forwards_auth_headers(self):
        # REGRESI v4.5.4 (laporan "Balik ke login lagi dia" 9 Des
        # 2026 19:57 WIB — captcha + kode berhasil, loader hamster,
        # lalu balik ke halaman login): sesi RollerCoin ada di
        # localStorage + header `Authorization: Bearer <token>` dan
        # `CSRF-Token` di SETIAP panggilan API terautentikasi (helper
        # `j()` di bundle app-CqwYlGkp.js). Proxy sebelumnya hanya
        # meneruskan UA/Accept/Cookie/Content-Type, jadi
        # user-profile-data sampai tanpa auth -> 401 -> JS menghapus
        # token -> logout -> /sign-in. Header auth WAJIB diteruskan.
        seen = {}

        def handler(method, url, **kwargs):
            seen["headers"] = dict(kwargs.get("headers") or {})
            return FakeResponse('{"success":true,"data":{}}',
                                headers={"Content-Type":
                                         "application/json"})
        self._stub_proxy_engine(handler)
        client = server.app.test_client()
        r = client.get(
            "/api/profile/user-profile-data",
            headers={"Authorization": "Bearer TESTTOKEN123",
                     "CSRF-Token": "TESTCSRF",
                     "X-Timezone": "Asia/Jakarta"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(seen["headers"].get("Authorization"),
                         "Bearer TESTTOKEN123")
        self.assertEqual(seen["headers"].get("CSRF-Token"), "TESTCSRF")
        self.assertEqual(seen["headers"].get("X-Timezone"),
                         "Asia/Jakarta")

    def test_web_proxy_rewrites_js_absolute_hosts(self):
        # JS sebelumnya dilewat mentah: URL absolut static.* /
        # captcha.* di JS dimuat langsung dari HP (IP bocor) dan
        # widget captcha tidak lewat proxy.
        js = ('const a="https://static.rollercoin.com/img/x.gif";'
              'const b="https://captcha.rollercoin.com/api";'
              'const c="https://rollercoin.com/api/auth/x";'
              'const d="wss://relay.walletconnect.org/1";')
        out = server._rollercoin_rewrite_text(js)
        self.assertIn("/rollercoin/web/__host__/static.rollercoin.com/"
                      "img/x.gif", out)
        self.assertIn("/rollercoin/web/__host__/captcha.rollercoin.com/"
                      "api", out)
        self.assertIn("/rollercoin/web/api/auth/x", out)
        self.assertNotIn("https://static.rollercoin.com", out)
        self.assertNotIn("https://captcha.rollercoin.com", out)
        self.assertNotIn("https://rollercoin.com", out)
        self.assertIn("wss://relay.walletconnect.org/1", out)

    def test_web_proxy_rewrite_text_keeps_websocket_urls(self):
        # REGRESI v4.5.3 (laporan "Stuck sini terus" 9 Des 2026
        # 19:05 WIB — Tab Web stuck di loader hamster setelah login):
        # pola `//host` di rewrite cocok di dalam
        # "wss://ws.rollercoin.com/cmd" (substring
        # "//ws.rollercoin.com") dan merusaknya menjadi
        # "wss:/rollercoin/web/__host__/ws.rollercoin.com/cmd".
        # Akibatnya socket game tidak pernah connect dan
        # isSessionSocketChecked (hanya diset saat WS nws mengirim
        # profile_info) tetap false — app yang sudah login tidak
        # pernah lepas dari loading. wss:// harus tetap utuh.
        js = ('const a=new WebSocket("wss://ws.rollercoin.com/cmd");'
              'const b=new WebSocket("wss://nws.rollercoin.com");'
              'const c="https://static.rollercoin.com/img/x.gif";'
              'const d="//productionassets.rollercoin.com/x.js";'
              'const e="https://rollercoin.com/api/auth/x";')
        out = server._rollercoin_rewrite_text(js)
        self.assertIn('wss://ws.rollercoin.com/cmd', out)
        self.assertIn('wss://nws.rollercoin.com', out)
        self.assertNotIn('wss:/rollercoin/web', out)
        self.assertNotIn('/rollercoin/web/__host__/ws.rollercoin.com',
                         out)
        self.assertNotIn('/rollercoin/web/__host__/nws.rollercoin.com',
                         out)
        # URL lain tetap ditulis ulang lewat proxy.
        self.assertIn("/rollercoin/web/__host__/static.rollercoin.com/"
                      "img/x.gif", out)
        self.assertIn("/rollercoin/web/__host__/productionassets."
                      "rollercoin.com/x.js", out)
        self.assertIn("/rollercoin/web/api/auth/x", out)

    def test_web_proxy_rewrite_html_keeps_websocket_urls(self):
        # Sama seperti di atas, untuk jalur rewrite HTML: URL wss://
        # di atribut / inline script tidak boleh ditulis ulang.
        html = ('<script>var u="wss://ws.rollercoin.com/cmd";'
                'var v="wss://nws.rollercoin.com";</script>'
                '<script src="//productionassets.rollercoin.com/a.js">'
                '</script>'
                '<a href="https://rollercoin.com/game">x</a>')
        out = server._rollercoin_rewrite_html(html)
        self.assertIn('wss://ws.rollercoin.com/cmd', out)
        self.assertIn('wss://nws.rollercoin.com', out)
        self.assertNotIn('wss:/rollercoin/web', out)
        self.assertIn("/rollercoin/web/__host__/productionassets."
                      "rollercoin.com/a.js", out)
        self.assertIn('href="/rollercoin/web/game"', out)

    def test_web_proxy_rewrite_html_content_attr(self):
        html = ('<meta property="og:image" content="/fav/x.svg">'
                '<meta property="og:image" '
                'content="https://rollercoin.com/img.png">')
        out = server._rollercoin_rewrite_html(html)
        self.assertIn('content="/rollercoin/web/fav/x.svg"', out)
        self.assertIn('content="/rollercoin/web/img.png"', out)

    def test_web_proxy_host_captcha_allowed(self):
        # Widget captcha di captcha.rollercoin.com harus lewat
        # proxy __host__ (bukan diblokir sebagai host asing).
        def handler(method, url, **kwargs):
            return FakeResponse('{"ok":true}',
                                headers={"Content-Type":
                                         "application/json"})
        self._stub_proxy_engine(handler)
        client = server.app.test_client()
        r = client.get("/rollercoin/web/__host__/captcha.rollercoin.com"
                       "/api")
        self.assertEqual(r.status_code, 200)

    def test_snapshot_unsupported_and_health_ok(self):
        eng = server.RollerCoinEngine()
        snap = eng.snapshot()
        self.assertIn("withdraw", snap["unsupported"])
        self.assertIn("buy_miner", snap["unsupported"])
        self.assertEqual(snap["health"], "ok")
        self.assertEqual(snap["issues"], [])


class TestRollerCoinSessionDurability(unittest.TestCase):
    """v4.5.11 (sesi awet, permintaan NealZz 23:43 WIB: "sesi login
    simpan lebih awet jdi gk login melulu"): file sesi harus selamat
    dari redeploy (Railway Volume /data atau env path eksplisit),
    ditulis atomik, dan engine memulihkan login dari sesi tersimpan
    tanpa kode baru."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._path = os.path.join(self._tmp.name, "rollercoin_session.json")
        self._orig_env = os.environ.get("ROLLERCOIN_SESSION_PATH")
        os.environ["ROLLERCOIN_SESSION_PATH"] = self._path

    def tearDown(self):
        if self._orig_env is None:
            os.environ.pop("ROLLERCOIN_SESSION_PATH", None)
        else:
            os.environ["ROLLERCOIN_SESSION_PATH"] = self._orig_env
        self._tmp.cleanup()

    def _expired_jwt(self):
        payload = base64.urlsafe_b64encode(json.dumps(
            {"exp": int(time.time()) - 3600}).encode()).decode().rstrip("=")
        header = base64.urlsafe_b64encode(
            json.dumps({"alg": "none"}).encode()).decode().rstrip("=")
        return f"{header}.{payload}.sig"

    def _engine_with_tokens(self, access, refresh):
        eng = server.RollerCoinEngine()
        eng.client = server.RollerCoinClient(
            lambda m: None,
            session=FakeSession(
                lambda m, u, **k: _rollercoin_api_json(
                    ROLLERCOIN_POWER_OK)))
        eng.client.access_token = access
        eng.client.refresh_token = refresh
        eng.client.csrf_token = "csrf-1"
        return eng

    def test_session_path_env_var_wins(self):
        self.assertEqual(server.rollercoin_session_path(), self._path)

    def test_session_path_data_volume_fallback(self):
        os.environ.pop("ROLLERCOIN_SESSION_PATH", None)
        with mock.patch("os.path.isdir", return_value=True):
            self.assertEqual(server.rollercoin_session_path(),
                             "/data/rollercoin_session.json")

    def test_session_path_default_local(self):
        os.environ.pop("ROLLERCOIN_SESSION_PATH", None)
        with mock.patch("os.path.isdir", return_value=False):
            self.assertEqual(server.rollercoin_session_path(),
                             server.ROLLERCOIN_SESSION_FILE)

    def test_save_load_roundtrip_survives_restart(self):
        # Simpan sesi (engine 1) -> engine BARU muat dari file yang
        # sama: token harus sama persis (simulasi restart proses).
        eng1 = self._engine_with_tokens("a" * 30, "r" * 30)
        eng1._save_session()
        self.assertTrue(os.path.isfile(self._path))
        self.assertFalse(os.path.exists(self._path + ".tmp"))
        self.assertEqual(oct(os.stat(self._path).st_mode & 0o777), "0o600")
        eng2 = server.RollerCoinEngine()
        eng2.client = server.RollerCoinClient(lambda m: None)
        eng2._load_session()
        self.assertEqual(eng2.client.access_token, "a" * 30)
        self.assertEqual(eng2.client.refresh_token, "r" * 30)
        self.assertEqual(eng2.client.csrf_token, "csrf-1")

    def test_restore_saved_session_refreshes_and_logs_in(self):
        # Sesi tersimpan dengan access token JWT kedaluwarsa +
        # refresh token valid -> _restore_saved_session refresh
        # (tanpa header auth, v4.5.10) lalu fetch_power OK: engine
        # login TANPA kode baru, dan token baru tersimpan ke file.
        calls = {"refresh": 0}

        def handler(method, url, **kwargs):
            if "auth/refresh" in url:
                calls["refresh"] += 1
                self.assertEqual(
                    kwargs.get("json", {}).get("refresh_token"), "r" * 30)
                return _rollercoin_api_json({
                    "success": True,
                    "data": {"access_token": "new-access-token-1234567890",
                             "refresh_token": "new-refresh-token-1234567890"}})
            return _rollercoin_api_json(ROLLERCOIN_POWER_OK)

        eng = server.RollerCoinEngine()
        eng.client = server.RollerCoinClient(
            lambda m: None, session=FakeSession(handler))
        eng.client.access_token = self._expired_jwt()
        eng.client.refresh_token = "r" * 30
        eng.client.csrf_token = "csrf-1"
        eng._save_session()
        # Engine "baru" (simulasi restart setelah redeploy): muat
        # file, lalu pulihkan.
        eng2 = server.RollerCoinEngine()
        eng2.client = server.RollerCoinClient(
            lambda m: None, session=FakeSession(handler))
        eng2._load_session()
        self.assertEqual(eng2.client.refresh_token, "r" * 30)
        self.assertTrue(eng2._restore_saved_session())
        self.assertTrue(eng2.client.logged_in)
        self.assertEqual(calls["refresh"], 1)
        with open(self._path) as fh:
            saved = json.load(fh)
        self.assertEqual(saved["access_token"],
                         "new-access-token-1234567890")
        self.assertEqual(saved["refresh_token"],
                         "new-refresh-token-1234567890")

    def test_restore_saved_session_false_without_refresh_token(self):
        eng = server.RollerCoinEngine()
        eng.client = server.RollerCoinClient(lambda m: None)
        eng.client.access_token = "a" * 30
        eng.client.refresh_token = None
        self.assertFalse(eng._restore_saved_session())


class TestRollerCoin4515StatsPersistence(unittest.TestCase):
    """v4.5.15 (10 Des 2026): statistik kumulatif RollerCoin
    PERSISTEN (keluhan NealZz 16:29 WIB — "trus reset", "gak
    tersimpan smua data nya"). Counter total_verified_games /
    loop_count / total_verified_power selama ini hanya di memori
    engine — tiap redeploy/restart proses, snapshot kembali 0."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._path = os.path.join(self._tmp.name, "rollercoin_session.json")
        self._stats_path = os.path.join(self._tmp.name, "rollercoin_stats.json")
        self._orig_env = os.environ.get("ROLLERCOIN_SESSION_PATH")
        os.environ["ROLLERCOIN_SESSION_PATH"] = self._path

    def tearDown(self):
        if self._orig_env is None:
            os.environ.pop("ROLLERCOIN_SESSION_PATH", None)
        else:
            os.environ["ROLLERCOIN_SESSION_PATH"] = self._orig_env
        self._tmp.cleanup()

    def _engine_with_counters(self):
        eng = server.RollerCoinEngine()
        eng.total_verified_games = 49
        eng.total_verified_power = 59433.0
        eng.total_failed = 2
        eng.total_lost_games = 5
        eng.loop_count = 3
        eng.task_counts = {"1": {"verified": 4}, "5": {"verified": 3}}
        eng.game_levels = {1: 2, 5: 3}
        return eng

    def test_stats_path_next_to_session_file(self):
        self.assertEqual(server.rollercoin_stats_path(), self._stats_path)

    def test_stats_save_load_roundtrip_survives_restart(self):
        # Simpan counter (engine 1) -> engine BARU muat dari file yang
        # sama: counter harus sama persis (simulasi restart proses).
        eng1 = self._engine_with_counters()
        eng1._save_stats()
        self.assertTrue(os.path.isfile(self._stats_path))
        self.assertFalse(os.path.exists(self._stats_path + ".tmp"))
        self.assertEqual(oct(os.stat(self._stats_path).st_mode & 0o777), "0o600")
        eng2 = server.RollerCoinEngine()
        self.assertEqual(eng2.total_verified_games, 49)
        self.assertAlmostEqual(eng2.total_verified_power, 59433.0)
        self.assertEqual(eng2.total_failed, 2)
        self.assertEqual(eng2.total_lost_games, 5)
        self.assertEqual(eng2.loop_count, 3)
        self.assertEqual(eng2.task_counts["1"]["verified"], 4)
        self.assertEqual(eng2.game_levels[1], 2)
        self.assertEqual(eng2.game_levels[5], 3)
        # Snapshot engine baru membawa counter pulihan (bukan 0).
        snap = eng2.snapshot()
        self.assertEqual(snap["total_verified_games"], 49)
        self.assertEqual(snap["loop_count"], 3)

    def test_stats_missing_file_starts_at_zero(self):
        eng = server.RollerCoinEngine()
        self.assertEqual(eng.total_verified_games, 0)
        self.assertEqual(eng.loop_count, 0)
        self.assertEqual(eng.total_verified_power, 0.0)

    def test_stats_corrupt_file_starts_at_zero_no_crash(self):
        with open(self._stats_path, "w") as fh:
            fh.write("{bukan json valid")
        eng = server.RollerCoinEngine()
        self.assertEqual(eng.total_verified_games, 0)
        self.assertEqual(eng.loop_count, 0)

    def test_stats_file_has_no_tokens(self):
        eng1 = self._engine_with_counters()
        eng1._save_stats()
        with open(self._stats_path) as fh:
            raw = fh.read()
        self.assertNotIn("access_token", raw)
        self.assertNotIn("refresh_token", raw)

    def test_save_session_also_saves_stats(self):
        # _save_session (refresh/login/import) ikut menyimpan stats.
        eng = self._engine_with_counters()
        eng.client = server.RollerCoinClient(
            lambda m: None,
            session=FakeSession(
                lambda m, u, **k: _rollercoin_api_json(
                    ROLLERCOIN_POWER_OK)))
        eng.client.access_token = "a" * 30
        eng.client.refresh_token = "r" * 30
        eng.client.csrf_token = "csrf-1"
        eng._save_session()
        self.assertTrue(os.path.isfile(self._stats_path))
        eng2 = server.RollerCoinEngine()
        self.assertEqual(eng2.total_verified_games, 49)
        self.assertEqual(eng2.loop_count, 3)


class TestRollerCoin4513AntiDetectAndSessionSync(unittest.TestCase):
    """v4.5.13 (10 Des 2026): sesi Tab Web (get_session_tokens + log
    rotasi) + anti-detect manual (SATU persentase skor manual user,
    kalah disengaja, jeda acak, shuffle). RALAT NealZz 06:07 WIB:
    TIDAK ADA mode event/normal, TIDAK ADA deteksi event."""

    def setUp(self):
        self._orig_token = server.Config.status_token
        self._orig_email = server.Config.rollercoin_email
        self._orig_engine = server.rollercoin_engine
        server.Config.status_token = ""
        server.Config.rollercoin_email = "akhuncrypt005@gmail.com"
        # v4.5.15: isolasi file statistik per test (lihat
        # TestRollerCoinEngineControl — counter antar-test).
        self._tmp_stats = tempfile.TemporaryDirectory()
        self._orig_session_path = os.environ.get("ROLLERCOIN_SESSION_PATH")
        os.environ["ROLLERCOIN_SESSION_PATH"] = os.path.join(
            self._tmp_stats.name, "rollercoin_session.json")

    def tearDown(self):
        try:
            server.rollercoin_engine.request_stop()
        except Exception:
            pass
        server.rollercoin_engine = self._orig_engine
        server.Config.rollercoin_email = self._orig_email
        server.Config.status_token = self._orig_token
        if self._orig_session_path is None:
            os.environ.pop("ROLLERCOIN_SESSION_PATH", None)
        else:
            os.environ["ROLLERCOIN_SESSION_PATH"] = self._orig_session_path
        self._tmp_stats.cleanup()

    # -- persentase skor manual --------------------------------------
    def test_adjusted_score_follows_manual_pct(self):
        # Jitter 0 -> nilai eksak; jitter default (+/-2%) -> rentang.
        self.assertEqual(
            server.rollercoin_adjusted_score(6000, 85, jitter_pct=0),
            5100)
        self.assertEqual(
            server.rollercoin_adjusted_score(6000, 100, jitter_pct=0),
            6000)
        self.assertEqual(
            server.rollercoin_adjusted_score(6000, 50, jitter_pct=0),
            3000)
        for _ in range(50):
            s = server.rollercoin_adjusted_score(6000, 85)
            self.assertGreaterEqual(s, 4980)  # 6000 x 83%
            self.assertLessEqual(s, 5220)  # 6000 x 87%
        for _ in range(20):
            s = server.rollercoin_adjusted_score(32760, 100)
            self.assertGreaterEqual(s, 32104)  # 32760 x 98%
            self.assertLessEqual(s, 32760)

    def test_clamp_score_pct(self):
        self.assertEqual(server.rollercoin_clamp_score_pct(120), 100)
        self.assertEqual(server.rollercoin_clamp_score_pct(10), 50)
        self.assertEqual(server.rollercoin_clamp_score_pct(85), 85)
        self.assertEqual(server.rollercoin_clamp_score_pct(None), 85)
        self.assertEqual(server.rollercoin_clamp_score_pct("abc"), 85)
        self.assertEqual(server.rollercoin_clamp_score_pct("70"), 70)

    # -- kalah disengaja ----------------------------------------------
    def test_clamp_lose_pct(self):
        self.assertEqual(server.rollercoin_clamp_lose_pct(99), 30)
        self.assertEqual(server.rollercoin_clamp_lose_pct(-5), 0)
        self.assertEqual(server.rollercoin_clamp_lose_pct(15), 15)
        self.assertEqual(server.rollercoin_clamp_lose_pct(None), 15)
        self.assertEqual(server.rollercoin_clamp_lose_pct("x"), 15)

    def test_lose_score_is_low(self):
        for _ in range(100):
            s = server.rollercoin_lose_score(6000)
            self.assertGreaterEqual(s, 300)  # 6000 x 5%
            self.assertLessEqual(s, 900)  # 6000 x 15%

    def test_decide_loss_probability(self):
        self.assertFalse(server.rollercoin_decide_loss(0))
        self.assertTrue(server.rollercoin_decide_loss(100))
        results = [server.rollercoin_decide_loss(15)
                   for _ in range(200)]
        # 15% dari 200 ~ 30 kalah — pasti ada kalah DAN ada menang.
        self.assertGreater(sum(results), 0)
        self.assertLess(sum(results), 200)

    # -- shuffle ---------------------------------------------------------
    def test_shuffle_keeps_all_games_once(self):
        games = list(range(1, 16))
        for _ in range(50):
            order = server.rollercoin_shuffle_games(games)
            self.assertEqual(sorted(order), games)
            self.assertEqual(len(order), 15)
        # Input tidak diubah oleh shuffle.
        self.assertEqual(games, list(range(1, 16)))

    def test_shuffle_order_varies(self):
        orders = {tuple(server.rollercoin_shuffle_games(range(1, 16)))
                  for _ in range(20)}
        self.assertGreater(len(orders), 1)

    # -- set_anti_detect -------------------------------------------------
    def test_set_anti_detect_validation(self):
        eng = server.RollerCoinEngine()
        ok, _msg = eng.set_anti_detect(score_pct=120, lose_pct=99,
                                       delay_min_s=90, delay_max_s=30)
        self.assertTrue(ok)
        self.assertEqual(eng.score_pct, 100)
        self.assertEqual(eng.lose_pct, 30)
        # max dijepit ke min kalau min > max.
        self.assertEqual(eng.delay_min_s, 90.0)
        self.assertEqual(eng.delay_max_s, 90.0)
        ok, _msg = eng.set_anti_detect(score_pct=85, lose_pct=15,
                                       delay_min_s=10, delay_max_s=60)
        self.assertTrue(ok)
        self.assertEqual(eng.score_pct, 85)
        self.assertEqual(eng.lose_pct, 15)
        self.assertEqual(eng.delay_min_s, 10.0)
        self.assertEqual(eng.delay_max_s, 60.0)
        # None = tidak diubah.
        eng.set_anti_detect(score_pct=70)
        self.assertEqual(eng.score_pct, 70)
        self.assertEqual(eng.lose_pct, 15)
        self.assertEqual(eng.delay_min_s, 10.0)

    # -- backoff v4.5.14 -------------------------------------------------
    def test_rollercoin_backoff_ladder_defaults(self):
        # Default baru base 5 / cap 15 -> [5, 10, 15, 15, ...].
        self.assertEqual(
            [server.rollercoin_backoff_delay_min(i) for i in range(5)],
            [5.0, 10.0, 15.0, 15.0, 15.0])
        # Tangga ganda dari base lain, dijepit cap.
        self.assertEqual(
            [server.rollercoin_backoff_delay_min(i, 2, 6)
             for i in range(4)],
            [2.0, 4.0, 6.0, 6.0])
        # Jepit: base 0 -> 1; cap di bawah base -> base.
        self.assertEqual(
            server.rollercoin_backoff_delay_min(0, 0, 0), 1.0)
        self.assertEqual(
            server.rollercoin_backoff_delay_min(3, 60, 1), 60.0)

    def test_set_anti_detect_backoff_params(self):
        eng = server.RollerCoinEngine()
        self.assertEqual(eng.backoff_base_min, 5.0)
        self.assertEqual(eng.backoff_cap_min, 15.0)
        ok, _msg = eng.set_anti_detect(backoff_base_min=3,
                                       backoff_cap_min=9)
        self.assertTrue(ok)
        self.assertEqual(eng.backoff_base_min, 3.0)
        self.assertEqual(eng.backoff_cap_min, 9.0)
        # None = tidak diubah; nilai lain tetap.
        eng.set_anti_detect(score_pct=90)
        self.assertEqual(eng.backoff_base_min, 3.0)
        self.assertEqual(eng.backoff_cap_min, 9.0)
        # Jepit: base 200 -> 60; cap 1 dengan base 60 -> 60.
        eng.set_anti_detect(backoff_base_min=200, backoff_cap_min=1)
        self.assertEqual(eng.backoff_base_min, 60.0)
        self.assertEqual(eng.backoff_cap_min, 60.0)

    def test_snapshot_has_backoff_defaults(self):
        eng = server.RollerCoinEngine()
        snap = eng.snapshot()
        ad = snap["anti_detect"]
        self.assertEqual(ad["backoff_base_min"], 5.0)
        self.assertEqual(ad["backoff_cap_min"], 15.0)

    def test_control_set_anti_detect_backoff(self):
        eng = server.RollerCoinEngine()
        server.rollercoin_engine = eng
        client = server.app.test_client()
        r = client.post("/rollercoin/control",
                        json={"action": "set_anti_detect",
                              "backoff_base_min": 2,
                              "backoff_cap_min": 8})
        self.assertEqual(r.status_code, 200)
        snap = r.get_json()["rollercoin"]
        self.assertEqual(snap["anti_detect"]["backoff_base_min"], 2.0)
        self.assertEqual(snap["anti_detect"]["backoff_cap_min"], 8.0)
        self.assertIn("backoff 2-8 mnt", r.get_json()["message"])

    def test_play_one_game_cooldown_is_skip_not_fail(self):
        # v4.5.14: game cooldown -> outcome "cooldown", TIDAK
        # menambah total_failed / consecutive_fails, TIDAK memicu
        # backoff (backoff_cycle tetap 0).
        eng = server.RollerCoinEngine()

        class _StubClient:
            logged_in = True
            access_token = "tok-1234567890"
            refresh_token = "ref-1234567890"
            csrf_token = "csrf-1"
            last_games_power = 1000.0
            last_miners_power = 500.0
            last_score = None
            last_win_status = None
            game_levels = {}

            def fetch_power(self):
                return (1500.0, None)

            def play_game(self, game_id, **kwargs):
                return ("cooldown",
                        "Coin Click: masih cooling down (120 dtk).",
                        120)

        eng.client = _StubClient()
        eng.consecutive_fails = 2
        outcome = eng._play_one_game(1)
        self.assertEqual(outcome, "cooldown")
        self.assertEqual(eng.consecutive_fails, 2)
        self.assertEqual(eng.total_failed, 0)
        self.assertEqual(eng.backoff_cycle, 0)
        info = eng.last_tasks.get("1") or {}
        self.assertEqual(info.get("outcome"), "cooldown")
        self.assertEqual(info.get("cooldown_seconds"), 120)

    def test_snapshot_has_anti_detect_and_no_tokens(self):
        eng = server.RollerCoinEngine()
        snap = eng.snapshot()
        ad = snap["anti_detect"]
        self.assertEqual(ad["score_pct"], 85)
        self.assertEqual(ad["lose_pct"], 15)
        self.assertEqual(ad["delay_min_s"], 10.0)
        self.assertEqual(ad["delay_max_s"], 60.0)
        self.assertEqual(ad["loop_order"], [])
        self.assertEqual(snap["total_lost_games"], 0)
        self.assertNotIn("access_token", json.dumps(snap))
        self.assertNotIn("refresh_token", json.dumps(snap))

    # -- get_session_tokens ----------------------------------------------
    def _logged_in_engine(self):
        eng = server.RollerCoinEngine()

        class _StubClient:
            logged_in = True
            access_token = "acc-token-1234567890abcdef"
            refresh_token = "ref-token-1234567890abcdef"
            csrf_token = "csrf-token-1234"
            last_games_power = None
            last_miners_power = None

            def fetch_power(self):
                return (None, None)

        eng.client = _StubClient()
        return eng

    def test_get_session_tokens_requires_login(self):
        eng = server.RollerCoinEngine()
        ok, msg = eng.get_session_tokens()
        self.assertFalse(ok)
        self.assertIn("belum login", msg)

    def test_get_session_tokens_returns_pair(self):
        eng = self._logged_in_engine()
        ok, tokens = eng.get_session_tokens()
        self.assertTrue(ok)
        self.assertEqual(tokens["access_token"],
                         "acc-token-1234567890abcdef")
        self.assertEqual(tokens["refresh_token"],
                         "ref-token-1234567890abcdef")
        self.assertEqual(tokens["csrf_token"], "csrf-token-1234")

    def test_control_get_session_tokens_and_set_anti_detect(self):
        eng = self._logged_in_engine()
        server.rollercoin_engine = eng
        client = server.app.test_client()
        r = client.post("/rollercoin/control",
                        json={"action": "get_session_tokens"})
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["session_tokens"]["access_token"],
                         "acc-token-1234567890abcdef")
        # Token TIDAK BOLEH bocor ke GET / snapshot.
        body = client.get("/").get_data(as_text=True)
        self.assertNotIn("acc-token-1234567890abcdef", body)
        self.assertNotIn("ref-token-1234567890abcdef", body)
        r2 = client.post("/rollercoin/control",
                         json={"action": "set_anti_detect",
                               "score_pct": 70, "lose_pct": 20,
                               "delay_min_s": 5, "delay_max_s": 45})
        self.assertEqual(r2.status_code, 200)
        snap = r2.get_json()["rollercoin"]
        self.assertEqual(snap["anti_detect"]["score_pct"], 70)
        self.assertEqual(snap["anti_detect"]["lose_pct"], 20)
        self.assertEqual(snap["anti_detect"]["delay_min_s"], 5.0)
        self.assertEqual(snap["anti_detect"]["delay_max_s"], 45.0)
        self.assertIn("skor 70%", r2.get_json()["message"])

    # -- log rotasi token (tanpa nilai token) ------------------------------
    def test_refresh_logs_rotation_without_token_values(self):
        emitted = []

        def handler(method, url, **kwargs):
            return _rollercoin_api_json({
                "success": True,
                "data": {"access_token": "new-access-1234567890",
                         "refresh_token": "new-refresh-1234567890"}})

        client = server.RollerCoinClient(
            emitted.append, session=FakeSession(handler))
        client.refresh_token = "old-refresh-1234567890"
        self.assertTrue(client.refresh_access_token())
        joined = " ".join(emitted)
        self.assertIn("refresh_token rotated: yes", joined)
        self.assertNotIn("old-refresh-1234567890", joined)
        self.assertNotIn("new-refresh-1234567890", joined)
        self.assertNotIn("new-access-1234567890", joined)
        # Refresh yang TIDAK merotasi refresh_token -> "no".
        emitted.clear()

        def handler2(method, url, **kwargs):
            return _rollercoin_api_json({
                "success": True,
                "data": {"access_token": "new-access-2222222222"}})

        client2 = server.RollerCoinClient(
            emitted.append, session=FakeSession(handler2))
        client2.refresh_token = "same-refresh-1234567890"
        self.assertTrue(client2.refresh_access_token())
        self.assertIn("refresh_token rotated: no", " ".join(emitted))
        self.assertNotIn("same-refresh-1234567890", " ".join(emitted))

    # -- game kalah tercatat jujur -----------------------------------------
    def _fake_play_client(self, play_result, score, win_status,
                          games_before=1000.0, games_after=2020.0):
        class _FakeClient:
            def __init__(self):
                self.logged_in = True
                self.last_games_power = games_before
                self.last_miners_power = None
                self.last_score = None
                self.last_win_status = None
                self.game_levels = {}
                self._calls = 0

            def fetch_power(self):
                self._calls += 1
                if self._calls == 1:
                    self.last_games_power = games_before
                    return (games_before, None)
                self.last_games_power = games_after
                return (games_after, None)

            def play_game(self, game_id, stop_fn=None, score_pct=None,
                          force_loss=False):
                self.last_score = score
                self.last_win_status = win_status
                return play_result

            def refresh_access_token(self):
                return False

        return _FakeClient()

    def test_lost_game_recorded_as_lost_not_verified(self):
        eng = server.RollerCoinEngine()
        eng.client = self._fake_play_client(
            ("ok", "Coin Click: hasil diterima"), 450, 1)
        outcome = eng._play_one_game(1, force_loss=True)
        self.assertEqual(outcome, "lost")
        self.assertEqual(eng.total_lost_games, 1)
        self.assertEqual(eng.total_verified_games, 0)
        self.assertEqual(eng.total_failed, 0)
        self.assertEqual(eng.consecutive_fails, 0)
        info = eng.last_tasks["1"]
        self.assertEqual(info["outcome"], "lost")
        self.assertIn("KALAH", info["detail"])
        self.assertIn("bukan VERIFIED", info["detail"])
        self.assertEqual(info["score"], 450)

    def test_lost_game_rejected_still_lost_no_backoff(self):
        eng = server.RollerCoinEngine()
        eng.client = self._fake_play_client(
            ("error", "Coin Click: finish ditolak"), 450, 1)
        outcome = eng._play_one_game(1, force_loss=True)
        self.assertEqual(outcome, "lost")
        self.assertEqual(eng.total_lost_games, 1)
        self.assertEqual(eng.total_failed, 0)
        self.assertEqual(eng.consecutive_fails, 0)

    def test_win_game_verifies_against_adjusted_score(self):
        # Skor yang dikirim 5100 (85% dari 6000) -> reward yang
        # diharapkan 5100/5 = 1020, BUKAN 1200 (reward level penuh).
        eng = server.RollerCoinEngine()
        eng.score_pct = 85
        eng.client = self._fake_play_client(
            ("ok", "Coin Click: hasil diterima"), 5100, 3,
            games_before=1000.0, games_after=2020.0)
        outcome = eng._play_one_game(1)
        self.assertEqual(outcome, "ok")
        self.assertEqual(eng.total_verified_games, 1)
        self.assertEqual(eng.total_verified_power, 1020)
        self.assertEqual(eng.last_tasks["1"]["reported_power"], 1020)


# ---------------------------------------------------------------------------
# RollerCoin captcha solver via Waryono (v4.5.16)
# ---------------------------------------------------------------------------

_RC_CHALLENGE = "a" * 32  # 32 hex — challenge contoh
_RC_EMAIL = "akhuncrypt005@gmail.com"


class _StubRCClient:
    """Client RollerCoin tiruan untuk tes solver: TIDAK ada HTTP."""

    def __init__(self):
        self.fingerprint = "11111111-2222-3333-4444-555555555555"
        self.calls = []
        self.logged_in = False
        self.last_games_power = None
        self.last_miners_power = None
        # Atribut sesi (supaya _save_session engine tidak jatuh ke
        # jalur best-effort saat tes _ensure_login).
        self.user_id = None
        self.code_id = None
        self.access_token = None
        self.refresh_token = None
        self.csrf_token = None
        self.session = None
        self.request_code_result = ("code_sent", "kode dikirim")
        self.with_challenge_result = ("code_sent", "kode dikirim")

    def request_code(self, email):
        self.calls.append(("request_code", email))
        return self.request_code_result

    def request_code_with_challenge(self, email, challenge):
        self.calls.append(("with_challenge", email, challenge))
        if self.with_challenge_result[0] == "code_sent":
            self.logged_in = True  # kode diterima -> login (untuk tes)
        return self.with_challenge_result

    def fetch_power(self):
        return (1000.0, 0.0)


class TestRollerCoinWaryonoCaptcha(unittest.TestCase):
    def setUp(self):
        self._orig_enabled = server.Config.rollercaptcha_enabled
        self._orig_key = server.Config.waryono_key
        self._orig_email = server.Config.rollercoin_email
        server.Config.rollercaptcha_enabled = True
        server.Config.waryono_key = "TESTKEY"
        server.Config.rollercoin_email = _RC_EMAIL

    def tearDown(self):
        server.Config.rollercaptcha_enabled = self._orig_enabled
        server.Config.waryono_key = self._orig_key
        server.Config.rollercoin_email = self._orig_email

    # -- parser hasil res.php (11 kasus dari riset) ----------------------
    def test_parse_coordinates_multi(self):
        p = server.waryono_rollercoin.parse_result(
            "x:173,y:26, x:125,y:172")
        self.assertEqual(p["kind"], "coordinates")
        self.assertEqual(p["points"], [(173, 26), (125, 172)])

    def test_parse_coordinates_single(self):
        p = server.waryono_rollercoin.parse_result("x:192, y:28")
        self.assertEqual(p["kind"], "coordinates")
        self.assertEqual(p["points"], [(192, 28)])

    def test_parse_coordinate_equals_form(self):
        p = server.waryono_rollercoin.parse_result(
            "coordinate:x=170,y=35;x=60,y=140")
        self.assertEqual(p["kind"], "coordinates")
        self.assertEqual(p["points"], [(170, 35), (60, 140)])

    def test_parse_coordinates_ncc(self):
        p = server.waryono_rollercoin.parse_result(
            "x:148.5, y:42, ncc:0.9821")
        self.assertEqual(p["kind"], "coordinates")
        # round(148.5) == 148 di Python (banker's rounding).
        self.assertEqual(p["points"], [(148, 42)])
        self.assertAlmostEqual(p["confidence"], 0.9821)

    def test_parse_coordinates_with_challenge(self):
        p = server.waryono_rollercoin.parse_result(
            "x:170,y:35;x=60,y=140 " + _RC_CHALLENGE)
        self.assertEqual(p["kind"], "coordinates")
        self.assertEqual(p["challenge"], _RC_CHALLENGE)

    def test_parse_solved_words(self):
        for word in ("OK", "solved", "true", "done"):
            p = server.waryono_rollercoin.parse_result(word)
            self.assertEqual(p["kind"], "solved", word)

    def test_parse_token(self):
        p = server.waryono_rollercoin.parse_result(
            "CAPTCHA_SOLUTION_TOKEN")
        self.assertEqual(p["kind"], "token")

    def test_parse_error_not_token(self):
        p = server.waryono_rollercoin.parse_result(
            "ERROR_CAPTCHA_UNSOLVABLE")
        self.assertEqual(p["kind"], "unknown")

    def test_parse_empty_and_garbage(self):
        self.assertEqual(
            server.waryono_rollercoin.parse_result("")["kind"],
            "unknown")
        self.assertEqual(
            server.waryono_rollercoin.parse_result("!!!")["kind"],
            "unknown")

    def test_parse_short_string_not_token(self):
        self.assertEqual(
            server.waryono_rollercoin.parse_result("abc123")["kind"],
            "unknown")

    def test_parse_bare_challenge_hex(self):
        p = server.waryono_rollercoin.parse_result(_RC_CHALLENGE)
        self.assertEqual(p["challenge"], _RC_CHALLENGE)
        self.assertEqual(p["kind"], "token")

    # -- modul: kill-switch + 4x validate gagal berhenti -----------------
    def test_module_kill_switch_off_returns_manual(self):
        with mock.patch.dict(os.environ,
                             {"ROLLERCAPTCHA_ENABLED": "0"}):
            with mock.patch.object(
                    server.waryono_rollercoin, "submit_rollercoin",
                    side_effect=AssertionError("tidak boleh submit")):
                res = server.waryono_rollercoin.solve_rollercoin_captcha(
                    "fp-1", api_key="K")
        self.assertFalse(res["ok"])
        self.assertIn("kill-switch", res["error"])

    def test_module_validate_fails_4x_then_stops(self):
        calls = {"validate": 0}

        def _validate(challenge, points, captcha_session=None,
                      on_log=None):
            calls["validate"] += 1
            return (False, "is_valid=false")

        raw = "x:170,y:35;x:60,y:140 " + _RC_CHALLENGE
        with mock.patch.dict(os.environ,
                             {"ROLLERCAPTCHA_ENABLED": "1"}):
            with mock.patch.object(
                    server.waryono_rollercoin, "get_balance",
                    return_value=100.0):
                with mock.patch.object(
                        server.waryono_rollercoin, "submit_rollercoin",
                        return_value=("req-1", None)):
                    with mock.patch.object(
                            server.waryono_rollercoin, "poll_result",
                            return_value=(raw, None)):
                        with mock.patch.object(
                                server.waryono_rollercoin,
                                "validate_points",
                                side_effect=_validate):
                            with mock.patch.object(
                                    server.waryono_rollercoin.time,
                                    "sleep", lambda _s: None):
                                res = (server.waryono_rollercoin
                                       .solve_rollercoin_captcha(
                                           "fp-1", api_key="K",
                                           max_challenges=1,
                                           max_validate_fails=4))
        self.assertFalse(res["ok"])
        # Tepat 4x validate lalu BERHENTI — tidak infinite loop.
        self.assertEqual(calls["validate"], 4)

    # -- engine: kill-switch / key kosong -> manual, solver tak jalan ----
    def test_engine_solver_disabled_kill_switch_manual(self):
        server.Config.rollercaptcha_enabled = False
        eng = server.RollerCoinEngine()
        with mock.patch.object(
                server.waryono_rollercoin, "solve_rollercoin_captcha",
                side_effect=AssertionError("tidak boleh solve")):
            kind, _msg = eng._attempt_captcha_solver(_StubRCClient())
        self.assertEqual(kind, "manual")

    def test_engine_solver_empty_key_manual(self):
        server.Config.waryono_key = ""
        eng = server.RollerCoinEngine()
        with mock.patch.object(
                server.waryono_rollercoin, "solve_rollercoin_captcha",
                side_effect=AssertionError("tidak boleh solve")):
            kind, _msg = eng._attempt_captcha_solver(_StubRCClient())
        self.assertEqual(kind, "manual")

    # -- engine: koordinat + challenge -> validate -> email-auth ---------
    def test_engine_coordinates_with_challenge_solved(self):
        eng = server.RollerCoinEngine()
        stub = _StubRCClient()
        solved = {"ok": True, "kind": "coordinates",
                  "challenge": _RC_CHALLENGE,
                  "points": [(170, 35), (60, 140)],
                  "raw": "x:170,y:35;x:60,y:140 " + _RC_CHALLENGE}
        with mock.patch.object(
                server.waryono_rollercoin, "solve_rollercoin_captcha",
                return_value=solved) as m:
            kind, chal = eng._attempt_captcha_solver(stub)
        self.assertEqual(kind, "solved")
        self.assertEqual(chal, _RC_CHALLENGE)
        m.assert_called_once()
        self.assertEqual(m.call_args.kwargs["api_key"], "TESTKEY")
        self.assertIn(("with_challenge", _RC_EMAIL, _RC_CHALLENGE),
                      stub.calls)
        self.assertFalse(any(c[0] == "request_code"
                             for c in stub.calls))
        self.assertEqual(eng.phase, "waiting_code")
        self.assertFalse(eng.needs_captcha)

    # -- engine: solved/token -> request_code() biasa --------------------
    def test_engine_solved_token_uses_plain_request_code(self):
        eng = server.RollerCoinEngine()
        stub = _StubRCClient()
        solved = {"ok": True, "kind": "solved", "challenge": None,
                  "points": [], "raw": "OK"}
        with mock.patch.object(
                server.waryono_rollercoin, "solve_rollercoin_captcha",
                return_value=solved):
            kind, chal = eng._attempt_captcha_solver(stub)
        self.assertEqual(kind, "solved")
        self.assertIsNone(chal)
        self.assertIn(("request_code", _RC_EMAIL), stub.calls)
        self.assertFalse(any(c[0] == "with_challenge"
                             for c in stub.calls))
        self.assertEqual(eng.phase, "waiting_code")

    # -- engine: koordinat TANPA challenge -> fallback manual + log -----
    def test_engine_coordinates_without_challenge_manual(self):
        eng = server.RollerCoinEngine()
        stub = _StubRCClient()
        failed = {"ok": False, "kind": "coordinates",
                  "error": "Waryono mengembalikan koordinat TANPA "
                           "challenge — tidak bisa validate.",
                  "raw": "x:170,y:35", "points": [(170, 35)]}
        with mock.patch.object(
                server.waryono_rollercoin, "solve_rollercoin_captcha",
                return_value=failed):
            kind, _msg = eng._attempt_captcha_solver(stub)
        self.assertEqual(kind, "manual")
        self.assertFalse(any(c[0] == "with_challenge"
                             for c in stub.calls))
        self.assertNotEqual(eng.phase, "waiting_code")
        self.assertTrue(any("TANPA challenge" in line
                            for line in eng.log_lines))

    # -- engine: throttle — percobaan ke-2 dalam 5 menit diblok ---------
    def test_engine_solver_throttle_blocks_second_attempt(self):
        eng = server.RollerCoinEngine()
        stub = _StubRCClient()
        failed = {"ok": False, "error": "boom"}
        with mock.patch.object(
                server.waryono_rollercoin, "solve_rollercoin_captcha",
                return_value=failed) as m:
            kind1, _ = eng._attempt_captcha_solver(stub)
            kind2, msg2 = eng._attempt_captcha_solver(stub)
        self.assertEqual(kind1, "manual")
        self.assertEqual(kind2, "manual")
        self.assertIn("coba lagi dalam", msg2)
        m.assert_called_once()  # hanya 1 submit ke Waryono

    # -- engine: _ensure_login penuh — solver sukses -> tunggu kode -----
    def test_ensure_login_solver_success_waits_for_code(self):
        eng = server.RollerCoinEngine()
        stub = _StubRCClient()
        calls = {"request_code": 0}

        def _request_code_once(email):
            calls["request_code"] += 1
            if calls["request_code"] > 1:
                raise AssertionError(
                    "request_code() tidak boleh dipanggil lagi "
                    "setelah solver sukses")
            return ("needs_captcha", "captcha...")

        stub.request_code = _request_code_once
        solved = {"ok": True, "kind": "coordinates",
                  "challenge": _RC_CHALLENGE,
                  "points": [(170, 35), (60, 140)],
                  "raw": "x:170,y:35 " + _RC_CHALLENGE}
        eng.client = stub
        with mock.patch.object(
                server.waryono_rollercoin, "solve_rollercoin_captcha",
                return_value=solved):
            with mock.patch.object(eng.code_event, "wait",
                                   return_value=True):
                ok = eng._ensure_login()
        self.assertTrue(ok)
        self.assertEqual(eng.phase, "waiting_code")
        self.assertIn(("with_challenge", _RC_EMAIL, _RC_CHALLENGE),
                      stub.calls)

    # -- client: request_code_with_challenge tanpa captcha-status --------
    def test_request_code_with_challenge_skips_captcha_status(self):
        seen = {}

        def handler(method, url, **kwargs):
            if "captcha-status" in url:
                raise AssertionError(
                    "captcha-status TIDAK BOLEH dipanggil di sini")
            seen["body"] = kwargs.get("json")
            return _rollercoin_api_json(ROLLERCOIN_EMAIL_AUTH_OK)

        client = server.RollerCoinClient(
            lambda m: None, session=FakeSession(handler))
        kind, _msg = client.request_code_with_challenge(
            _RC_EMAIL, _RC_CHALLENGE)
        self.assertEqual(kind, "code_sent")
        self.assertEqual(client.user_id, 123)
        self.assertEqual(client.code_id, "cc-1")
        self.assertEqual(seen["body"]["challenge"], _RC_CHALLENGE)
        self.assertEqual(seen["body"]["mail"], _RC_EMAIL)
        self.assertFalse(any("captcha-status" in u
                             for _m, u in
                             client.session.calls))


class TestRollerCoin4518CaptchaFlag(unittest.TestCase):
    """v4.5.18 — flag captcha nyangkut + snapshot counter (live 10 Des
    2026 21:30 WIB: needs_captcha True + blocked_reason captcha
    padahal status running + game VERIFIED terus; widget mentok di 45
    karena key snapshot yang dibaca parent salah — key benar
    loop_count/total_verified_games adalah angka hidup, bukan None)."""

    def setUp(self):
        self._orig_enabled = server.Config.rollercaptcha_enabled
        server.Config.rollercaptcha_enabled = False

    def tearDown(self):
        server.Config.rollercaptcha_enabled = self._orig_enabled

    class _StubClient:
        """Client stub: fetch_power + play_game tanpa network."""

        def __init__(self, reads):
            self._reads = list(reads)
            self.last_total_power = None
            self.last_games_power = None
            self.last_miners_power = None
            self.logged_in = True

        def fetch_power(self):
            if self._reads:
                total, games = self._reads.pop(0)
            else:
                total, games = (self.last_total_power or 0.0,
                                self.last_games_power or 0.0)
            self.last_total_power = total
            self.last_games_power = games
            return (total, 0.0)

        def play_game(self, game_id, stop_fn=None,
                      score_pct=None, force_loss=False):
            self.last_score = None
            self.last_win_status = None
            return ("ok", "diterima")

    def test_snapshot_counters_are_live_ints(self):
        # Error 1 (koreksi diagnosis): snapshot TIDAK PERNAH punya
        # key "loop"/"verified_games" — key benar loop_count /
        # total_verified_games, dan keduanya angka hidup dari memori
        # engine (bukan None). Game VERIFIED -> counter naik dan
        # snapshot ikut naik; loop_count 0 = putaran pertama belum
        # selesai (bukan "0 palsu").
        eng = server.RollerCoinEngine()
        eng.client = self._StubClient([(0.0, 0.0), (1200.0, 1200.0)])
        self.assertEqual(eng._play_one_game(1), "ok")
        self.assertEqual(eng.total_verified_games, 1)
        snap = eng.snapshot()
        self.assertIsInstance(snap["loop_count"], int)
        self.assertIsInstance(snap["total_verified_games"], int)
        self.assertEqual(snap["total_verified_games"], 1)
        self.assertEqual(snap["loop_count"], 0)
        eng.total_verified_games = 6
        self.assertEqual(eng.snapshot()["total_verified_games"], 6)

    def test_ensure_login_clears_stale_captcha_flag(self):
        # Akar Error 2: _ensure_login hanya MENYALAKAN flag saat
        # login mati, tapi cabang "login hidup" tidak pernah
        # membersihkannya — episode captcha yang pulih sendiri
        # (refresh sukses di percobaan berikut) meninggalkan flag
        # basi selamanya. Skenario persis live 21:30 WIB.
        eng = server.RollerCoinEngine()
        eng.client = self._StubClient([(51728.0, 10069.0)])
        eng.needs_captcha = True
        eng.blocked_reason = ("captcha verifikasi (klik-gambar "
                              "hamster) sedang diwajibkan RollerCoin")
        eng.blocked_task = "rollercoin-login"
        eng.phase = "waiting_captcha"
        self.assertTrue(eng._ensure_login())
        self.assertFalse(eng.needs_captcha)
        self.assertIsNone(eng.blocked_reason)
        self.assertIsNone(eng.blocked_task)

    def test_ensure_login_keeps_captcha_flag_when_really_needed(self):
        # Kebalikan test di atas: login benar-benar mati + captcha
        # diwajibkan -> flag HARUS nyala (perbaikan tidak boleh
        # mematikan flag yang sah).
        def handler(method, url, **kwargs):
            if "captcha-status" in url:
                return _rollercoin_api_json(ROLLERCOIN_CAPTCHA_REQUIRED)
            return _rollercoin_api_json(
                {"success": False, "error": "unauthorized"},
                status_code=401)

        eng = server.RollerCoinEngine()
        eng.client = server.RollerCoinClient(
            lambda m: None, session=FakeSession(handler))
        self.assertFalse(eng._ensure_login())
        self.assertTrue(eng.needs_captcha)
        self.assertEqual(eng.phase, "waiting_captcha")
        self.assertEqual(eng.blocked_task, "rollercoin-login")

    def test_snapshot_needs_captcha_false_when_logged_in(self):
        # Sabuk pengaman kedua: walau flag internal basi True,
        # snapshot melaporkan False saat sesi hidup — APK tidak boleh
        # dipaksa ke /sign-in. Saat logout + flag nyala -> True.
        eng = server.RollerCoinEngine()
        eng.client = self._StubClient([(51728.0, 10069.0)])
        eng.needs_captcha = True
        snap = eng.snapshot()
        self.assertTrue(snap["logged_in"])
        self.assertFalse(snap["needs_captcha"])
        eng.client.logged_in = False
        self.assertTrue(eng.snapshot()["needs_captcha"])

    def test_clear_login_block_preserves_game_block(self):
        # _clear_login_block hanya membersihkan blokir LOGIN —
        # blokir game ("rollercoin-game") tidak boleh ikut terhapus.
        eng = server.RollerCoinEngine()
        eng.client = self._StubClient([(51728.0, 10069.0)])
        eng.needs_captcha = True
        eng.blocked_reason = "game 8 blocked"
        eng.blocked_task = "rollercoin-game"
        self.assertTrue(eng._ensure_login())
        self.assertFalse(eng.needs_captcha)
        self.assertEqual(eng.blocked_task, "rollercoin-game")
        self.assertEqual(eng.blocked_reason, "game 8 blocked")

    def test_last_token_death_reason_cleared_on_refresh_success(self):
        # Alasan basi "tidak ada refresh token" (dari fase sebelum
        # login) harus hilang begitu token hidup lagi.
        client = server.RollerCoinClient(
            lambda m: None,
            session=FakeSession(
                lambda m, u, **k: _rollercoin_api_json({
                    "success": True,
                    "data": {"access_token": "new-access-1234567890",
                             "refresh_token": "new-refresh-1234567890"}})))
        client.refresh_token = "o" * 30
        client.last_token_death_reason = ("refresh token gagal: "
                                          "tidak ada refresh token")
        self.assertTrue(client.refresh_access_token())
        self.assertIsNone(client.last_token_death_reason)

    def test_last_token_death_reason_cleared_on_import_success(self):
        client = server.RollerCoinClient(
            lambda m: None,
            session=FakeSession(
                lambda m, u, **k: _rollercoin_api_json(
                    ROLLERCOIN_POWER_OK if "user-power-data" in u
                    else ROLLERCOIN_PROFILE_OK)))
        client.last_token_death_reason = ("refresh token gagal: "
                                          "tidak ada refresh token")
        kind, _msg = client.import_web_session("a" * 30, "r" * 30)
        self.assertEqual(kind, "ok")
        self.assertIsNone(client.last_token_death_reason)

    def test_last_token_death_reason_cleared_on_submit_code(self):
        client = server.RollerCoinClient(
            lambda m: None,
            session=FakeSession(
                lambda m, u, **k: _rollercoin_api_json(
                    {"success": True,
                     "data": {"access_token": "a" * 30,
                              "refresh_token": "r" * 30,
                              "csrf_token": "c" * 10}})))
        client.user_id = 123
        client.code_id = "cc-1"
        client.last_token_death_reason = ("refresh token gagal: "
                                          "tidak ada refresh token")
        kind, _msg = client.submit_code("123456")
        self.assertEqual(kind, "ok")
        self.assertTrue(client.logged_in)
        self.assertIsNone(client.last_token_death_reason)


class TestRollerCoin4519LifetimeStats(unittest.TestCase):
    """v4.5.19 — statistik lifetime RollerCoin di snapshot (GET
    /api/profile/games-played-count -> games_won/games_lost/
    games_played_total; APK Admin v1.0.14 / User v1.0.13 sudah bisa
    baca field ini)."""

    _LIFETIME_OK = {"success": True,
                    "data": {"won": "498", "lost": "14", "total": "512"}}

    def _client(self, handler):
        return server.RollerCoinClient(
            lambda m: None, session=FakeSession(handler))

    def test_fetch_parses_string_values(self):
        # Bentuk respons asli: nilai STRING ("498"/"14"/"512").
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json(self._LIFETIME_OK))
        self.assertEqual(client.fetch_lifetime_game_stats(), (498, 14, 512))

    def test_fetch_parses_numeric_values(self):
        # Respons boleh angka (bukan string) — parse sama.
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json(
                {"success": True,
                 "data": {"won": 498, "lost": 14, "total": 512}}))
        self.assertEqual(client.fetch_lifetime_game_stats(), (498, 14, 512))

    def test_fetch_success_false_returns_none(self):
        # 401 tanpa `data` HARUS None — kalau tidak terbaca (0, 0, 0)
        # dan APK menampilkan 0.
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json(
                {"success": False, "error": "unauthorized"},
                status_code=401))
        self.assertIsNone(client.fetch_lifetime_game_stats())

    def test_fetch_network_error_returns_none(self):
        def handler(method, url, **kwargs):
            raise RuntimeError("jaringan putus")

        client = self._client(handler)
        self.assertIsNone(client.fetch_lifetime_game_stats())

    def test_fetch_non_dict_returns_none(self):
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json(["bukan", "dict"]))
        self.assertIsNone(client.fetch_lifetime_game_stats())

    def test_fetch_non_numeric_returns_none(self):
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json(
                {"success": True,
                 "data": {"won": "bukan-angka", "lost": "14",
                          "total": "512"}}))
        self.assertIsNone(client.fetch_lifetime_game_stats())

    def test_fetch_negative_returns_none(self):
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json(
                {"success": True,
                 "data": {"won": "-1", "lost": "14", "total": "512"}}))
        self.assertIsNone(client.fetch_lifetime_game_stats())

    def test_fetch_missing_data_returns_zeros(self):
        # Respons sukses tanpa `data` -> default 0 per key (akun
        # baru / bentuk respons kosong) — BUKAN None.
        client = self._client(
            lambda m, u, **k: _rollercoin_api_json({"success": True}))
        self.assertEqual(client.fetch_lifetime_game_stats(), (0, 0, 0))

    class _LifetimeStub:
        """Client stub: fetch_power + fetch_lifetime_game_stats
        tanpa network."""

        def __init__(self, stats, logged_in=True, raise_on_fetch=False):
            self.logged_in = logged_in
            self._stats = stats
            self._raise = raise_on_fetch
            self.lifetime_calls = 0
            self.last_games_power = 56000.0
            self.last_miners_power = 1357021044.0

        def fetch_power(self):
            return (1357081044.0, 0.12)

        def fetch_lifetime_game_stats(self):
            self.lifetime_calls += 1
            if self._raise:
                raise RuntimeError("API lambat")
            return self._stats

    def test_snapshot_carries_lifetime_keys_when_logged_in(self):
        eng = server.RollerCoinEngine()
        stub = self._LifetimeStub((498, 14, 512))
        eng.client = stub
        snap = eng.snapshot()
        self.assertEqual(snap["games_won"], 498)
        self.assertEqual(snap["games_lost"], 14)
        self.assertEqual(snap["games_played_total"], 512)
        self.assertEqual(stub.lifetime_calls, 1)

    def test_snapshot_no_lifetime_keys_when_fetch_fails(self):
        eng = server.RollerCoinEngine()
        eng.client = self._LifetimeStub(None)
        snap = eng.snapshot()
        self.assertNotIn("games_won", snap)
        self.assertNotIn("games_lost", snap)
        self.assertNotIn("games_played_total", snap)

    def test_snapshot_no_fetch_when_not_logged_in(self):
        # Belum login: snapshot() TIDAK memanggil fetch (tidak ada
        # sesi yang bisa dibaca) dan tidak crash.
        class LoggedOutStub(self._LifetimeStub):
            def fetch_lifetime_game_stats(self):
                raise AssertionError(
                    "fetch tidak boleh dipanggil saat belum login")

        eng = server.RollerCoinEngine()
        eng.client = LoggedOutStub((498, 14, 512), logged_in=False)
        snap = eng.snapshot()
        self.assertNotIn("games_won", snap)

    def test_snapshot_survives_lifetime_fetch_failure(self):
        # Fetch melempar: snapshot() tetap jalan dengan bacaan
        # terakhir, bukan 500.
        eng = server.RollerCoinEngine()
        eng.client = self._LifetimeStub((498, 14, 512),
                                        raise_on_fetch=True)
        snap = eng.snapshot()
        self.assertNotIn("games_won", snap)
        self.assertEqual(snap["power_ghs"], 1357081044.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

