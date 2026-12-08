#!/usr/bin/env python3
"""Test lokal server Satoshion Auto-Claim (Render).

Jalankan:  python3 -m unittest test_server -v
  (atau:  python3 test_server.py)

TIDAK ADA klaim sungguhan di sini: semua HTTP dimock. Tidak ada
kredensial asli — solver dimock penuh, Satoshion dimock penuh.
"""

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
from server import (  # noqa: E402
    Engine,
    SatoshionClient,
    SkipchaSolver,
    SolveError,
    WaryonoSolver,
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
    resolve_url,
    strip_tags,
    verify_reward,
    verify_task_reward,
)


# ---------------------------------------------------------------------------
# Fake HTTP layer
# ---------------------------------------------------------------------------


class FakeResponse:
    def __init__(self, text="", status_code=200, headers=None, url=""):
        self.text = text
        self.status_code = status_code
        self.headers = headers or {}
        self.url = url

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


class TestBackoff(unittest.TestCase):
    def test_backoff_sequence(self):
        self.assertEqual([backoff_delay_min(i) for i in range(6)],
                         [5, 10, 20, 30, 30, 30])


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

    def test_balance_string_decimal(self):
        def handler(method, url, **kwargs):
            return FakeResponse('{"status": 1, "balance": "9554.1"}')
        s = WaryonoSolver("key-dummy", FakeSession(handler),
                          poll_interval=0.01, timeout=5)
        self.assertEqual(s.balance(lambda m: None), 9554)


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

    def test_health_json_version_4_1(self):
        client = server.app.test_client()
        r = client.get("/")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["version"], "4.1.0")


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
        balances = iter([14.6916, 14.6916])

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
        self.assertEqual(data["version"], "4.1.0")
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
