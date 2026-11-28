#!/usr/bin/env python3
"""Otopark Otomasyon Sistemi API ve mantık testleri."""

from __future__ import annotations

from http.cookiejar import CookieJar
from http.server import ThreadingHTTPServer
import json
import os
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

os.environ["OTOPARK_QUIET"] = "1"
import app  # noqa: E402


class OtoparkTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        app.DB_PATH = app.Path(self.tmpdir.name) / "test_otopark.db"
        app.SESSIONS.clear()
        app.init_db()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), app.ParkingHandler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

        self.cookies = CookieJar()
        self.opener = build_opener(HTTPCookieProcessor(self.cookies))

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmpdir.cleanup()

    def request_json(self, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if payload is not None else {}
        req = Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_plate_entry_lookup_and_checkout(self) -> None:
        status, created = self.request_json("POST", "/api/tickets", {"plate": "34 abc 123", "note": "A1"})
        self.assertEqual(status, 201)
        ticket = created["ticket"]
        self.assertEqual(ticket["plate"], "34 ABC 123")
        self.assertEqual(ticket["status"], "INSIDE")
        self.assertTrue(ticket["barcode"].isdigit())
        self.assertEqual(len(ticket["barcode"]), 12)

        # Aynı plaka içerideyken tekrar giriş engellenmeli
        dup_status, dup_body = self.request_json("POST", "/api/tickets", {"plate": "34ABC123"})
        self.assertEqual(dup_status, 409)
        self.assertIn("existing_ticket", dup_body)

        # Barkod ile sorgulama
        l_status, l_body = self.request_json("GET", f"/api/tickets/lookup?code={ticket['barcode']}")
        self.assertEqual(l_status, 200)
        self.assertEqual(l_body["ticket"]["plate"], "34 ABC 123")

        # Barkod ile çıkış (giriş-çıkış hemen yapılsa bile en az 1 saat = 50 TL ücret alınmalı)
        c_status, c_body = self.request_json("POST", "/api/tickets/checkout", {"code": ticket["barcode"]})
        self.assertEqual(c_status, 200)
        self.assertEqual(c_body["ticket"]["status"], "EXITED")
        self.assertEqual(c_body["ticket"]["fee_amount"], 50.0)
        self.assertIsNotNone(c_body["ticket"]["exit_time"])

        # Çok saatli hesaplama kontrolü
        dur_2h, fee_2h = app.calculate_fee(
            "2026-11-28T10:00:00+03:00",
            "2026-11-28T11:05:00+03:00",
            {"hourly_rate": "50", "free_minutes": "0"},
        )
        self.assertEqual(dur_2h, 65)
        self.assertEqual(fee_2h, 100.0)

    def test_admin_auth_dashboard_settings_and_delete(self) -> None:
        # Yetkisiz erişim 401 dönmeli
        unauth_status, _ = self.request_json("GET", "/api/admin/dashboard")
        self.assertEqual(unauth_status, 401)

        # Hatalı şifre reddedilmeli
        bad_status, _ = self.request_json(
            "POST", "/api/admin/login", {"username": "admin", "password": "wrong"}
        )
        self.assertEqual(bad_status, 401)

        # Doğru giriş: admin / admin123
        ok_status, ok_body = self.request_json(
            "POST", "/api/admin/login", {"username": "admin", "password": "admin123"}
        )
        self.assertEqual(ok_status, 200)
        self.assertTrue(ok_body["ok"])

        # Önce araç ekle
        _, created = self.request_json("POST", "/api/tickets", {"plate": "06ANK06"})
        ticket_id = created["ticket"]["id"]

        # Dashboard kontrolü
        d_status, d_body = self.request_json("GET", "/api/admin/dashboard")
        self.assertEqual(d_status, 200)
        self.assertEqual(d_body["stats"]["inside_count"], 1)
        self.assertEqual(len(d_body["tickets"]), 1)

        # Ayar güncelleme
        s_status, s_body = self.request_json(
            "POST",
            "/api/admin/settings",
            {
                "park_name": "BTK OTOPARK",
                "hourly_rate": 80,
                "free_minutes": 10,
                "receipt_footer": "İyi yolculuklar.",
            },
        )
        self.assertEqual(s_status, 200)
        self.assertEqual(s_body["settings"]["park_name"], "BTK OTOPARK")
        self.assertEqual(s_body["settings"]["hourly_rate"], "80")

        # Kayıt silme
        del_status, _ = self.request_json("POST", "/api/admin/tickets/delete", {"id": ticket_id})
        self.assertEqual(del_status, 200)

        # Çıkış yapma
        out_status, _ = self.request_json("POST", "/api/admin/logout", {})
        self.assertEqual(out_status, 200)
        after_status, _ = self.request_json("GET", "/api/admin/dashboard")
        self.assertEqual(after_status, 401)


if __name__ == "__main__":
    unittest.main()
