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
    format_sats,
    json_number_field,
    json_string_field,
    mask_email,
    parse_decimal_lenient,
    verify_reward,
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
