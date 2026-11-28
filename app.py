#!/usr/bin/env python3
"""Basit ve sade Otopark Otomasyon Sistemi backend sunucusu."""

from __future__ import annotations

from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DB_PATH = Path(os.environ.get("OTOPARK_DB_PATH", str(BASE_DIR / "otopark.db")))

SESSION_COOKIE = "otopark_session"
SESSIONS = {}  # token -> {"username": str, "created_at": str}


def now_local_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000
    ).hex()


def normalize_plate(raw_plate: str) -> str:
    cleaned = re.sub(r"[^A-Z0-9\s]", "", raw_plate.upper().strip())
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


def validate_plate(plate: str) -> bool:
    compact = plate.replace(" ", "")
    return 4 <= len(compact) <= 12 and any(c.isdigit() for c in compact) and any(
        c.isalpha() for c in compact
    )


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS admins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_no TEXT UNIQUE NOT NULL,
                plate TEXT NOT NULL,
                plate_compact TEXT NOT NULL,
                barcode TEXT UNIQUE NOT NULL,
                status TEXT NOT NULL DEFAULT 'INSIDE',
                entry_time TEXT NOT NULL,
                exit_time TEXT,
                duration_minutes INTEGER DEFAULT 0,
                fee_amount REAL DEFAULT 0.0,
                note TEXT DEFAULT ''
            );

            CREATE INDEX IF NOT EXISTS idx_tickets_barcode ON tickets(barcode);
            CREATE INDEX IF NOT EXISTS idx_tickets_plate_compact ON tickets(plate_compact);
            CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status);
            """
        )

        # Varsayılan admin hesabı: admin / admin123
        existing_admin = conn.execute(
            "SELECT id FROM admins WHERE username = ?", ("admin",)
        ).fetchone()
        if not existing_admin:
            salt = secrets.token_hex(16)
            pw_hash = hash_password("admin123", salt)
            conn.execute(
                "INSERT INTO admins (username, password_hash, salt, created_at) VALUES (?, ?, ?, ?)",
                ("admin", pw_hash, salt, now_local_iso()),
            )

        defaults = {
            "park_name": "MERKEZ OTOPARK",
            "hourly_rate": "50",
            "free_minutes": "0",
            "currency": "TL",
            "receipt_footer": "Lütfen çıkışta barkodlu fişinizi görevliye okutunuz.",
        }
        for key, value in defaults.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (key, value),
            )
        conn.commit()


def get_settings(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return {r["key"]: r["value"] for r in rows}


def generate_barcode_and_ticket_no(conn: sqlite3.Connection) -> tuple[str, str]:
    now = datetime.now()
    date_prefix = now.strftime("%y%m%d")
    today_prefix = now.strftime("%Y%m%d")

    row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM tickets WHERE ticket_no LIKE ?",
        (f"{today_prefix}-%",),
    ).fetchone()
    seq = (row["cnt"] if row else 0) + 1

    while True:
        ticket_no = f"{today_prefix}-{seq:04d}"
        # 12 haneli sayısal barkod: YYMMDD + 4 hane sıra + 2 hane kontrol/rastgele
        rand_tail = secrets.randbelow(90) + 10
        barcode = f"{date_prefix}{seq:04d}{rand_tail}"
        dup = conn.execute(
            "SELECT 1 FROM tickets WHERE barcode = ? OR ticket_no = ?",
            (barcode, ticket_no),
        ).fetchone()
        if not dup:
            return ticket_no, barcode
        seq += 1


def calculate_fee(entry_iso: str, exit_iso: str, settings: dict) -> tuple[int, float]:
    entry_dt = datetime.fromisoformat(entry_iso)
    exit_dt = datetime.fromisoformat(exit_iso)
    diff_seconds = max(0, int((exit_dt - entry_dt).total_seconds()))
    duration_minutes = (diff_seconds + 59) // 60 if diff_seconds > 0 else 1

    free_minutes = int(float(settings.get("free_minutes", "0") or 0))
    hourly_rate = float(settings.get("hourly_rate", "50") or 0)

    if free_minutes > 0 and duration_minutes <= free_minutes:
        return duration_minutes, 0.0

    billable_hours = max(1, (duration_minutes + 59) // 60)
    return duration_minutes, round(billable_hours * hourly_rate, 2)


def row_to_dict(row: sqlite3.Row) -> dict:
    return dict(row) if row is not None else {}


class ParkingHandler(SimpleHTTPRequestHandler):
    server_version = "OtoparkOtomasyon/1.0"

    def log_message(self, format: str, *args) -> None:
        if os.environ.get("OTOPARK_QUIET") == "1":
            return
        super().log_message(format, *args)

    def send_json(self, status: int, payload: dict, headers: dict | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if headers:
            for k, v in headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def read_json_body(self) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if length <= 0 or length > 1_000_000:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def get_session_user(self) -> str | None:
        cookie_header = self.headers.get("Cookie", "")
        if not cookie_header:
            return None
        cookie = SimpleCookie()
        try:
            cookie.load(cookie_header)
        except Exception:
            return None
        if SESSION_COOKIE not in cookie:
            return None
        token = cookie[SESSION_COOKIE].value
        session = SESSIONS.get(token)
        return session["username"] if session else None

    def require_admin(self) -> str | None:
        user = self.get_session_user()
        if not user:
            self.send_json(
                HTTPStatus.UNAUTHORIZED,
                {"error": "Bu işlem için yönetici girişi gereklidir."},
            )
            return None
        return user

    def serve_static(self, rel_path: str) -> None:
        safe_path = (STATIC_DIR / rel_path.lstrip("/")).resolve()
        if not str(safe_path).startswith(str(STATIC_DIR.resolve())) or not safe_path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Dosya bulunamadı")
            return
        ctype, _ = mimetypes.guess_type(str(safe_path))
        if not ctype:
            ctype = "application/octet-stream"
        data = safe_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8" if ctype.startswith("text/") or ctype == "application/javascript" else ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            self.serve_static("index.html")
            return
        if path == "/admin" or path == "/admin.html":
            self.serve_static("admin.html")
            return
        if path.startswith("/static/"):
            self.serve_static(path[len("/static/"):])
            return

        if path == "/api/health":
            self.send_json(HTTPStatus.OK, {"ok": True, "time": now_local_iso()})
            return

        if path == "/api/public-config":
            with get_db() as conn:
                settings = get_settings(conn)
                inside_count = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM tickets WHERE status = 'INSIDE'"
                ).fetchone()["cnt"]
            self.send_json(
                HTTPStatus.OK,
                {
                    "park_name": settings.get("park_name", "MERKEZ OTOPARK"),
                    "hourly_rate": settings.get("hourly_rate", "50"),
                    "free_minutes": settings.get("free_minutes", "0"),
                    "currency": settings.get("currency", "TL"),
                    "receipt_footer": settings.get("receipt_footer", ""),
                    "inside_count": inside_count,
                },
            )
            return

        if path == "/api/tickets/recent":
            with get_db() as conn:
                rows = conn.execute(
                    """
                    SELECT id, ticket_no, plate, barcode, status, entry_time, exit_time, duration_minutes, fee_amount
                    FROM tickets
                    ORDER BY id DESC
                    LIMIT 8
                    """
                ).fetchall()
            self.send_json(HTTPStatus.OK, {"tickets": [row_to_dict(r) for r in rows]})
            return

        if path == "/api/tickets/lookup":
            qs = parse_qs(parsed.query)
            code = (qs.get("code", [""])[0]).strip()
            if not code:
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Barkod veya plaka giriniz."})
                return
            compact_plate = normalize_plate(code).replace(" ", "")
            with get_db() as conn:
                settings = get_settings(conn)
                row = conn.execute(
                    """
                    SELECT * FROM tickets
                    WHERE barcode = ? OR ticket_no = ? OR (plate_compact = ? AND status = 'INSIDE')
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (code, code, compact_plate),
                ).fetchone()
                if not row:
                    self.send_json(HTTPStatus.NOT_FOUND, {"error": "Kayıt bulunamadı."})
                    return
                ticket = row_to_dict(row)
                if ticket["status"] == "INSIDE":
                    dur, fee = calculate_fee(ticket["entry_time"], now_local_iso(), settings)
                    ticket["estimated_duration_minutes"] = dur
                    ticket["estimated_fee_amount"] = fee
                else:
                    ticket["estimated_duration_minutes"] = ticket["duration_minutes"]
                    ticket["estimated_fee_amount"] = ticket["fee_amount"]
            self.send_json(HTTPStatus.OK, {"ticket": ticket, "settings": settings})
            return

        if path == "/api/admin/me":
            user = self.get_session_user()
            self.send_json(
                HTTPStatus.OK,
                {"authenticated": bool(user), "username": user},
            )
            return

        if path == "/api/admin/dashboard":
            if not self.require_admin():
                return
            qs = parse_qs(parsed.query)
            q = (qs.get("q", [""])[0]).strip()
            status_filter = (qs.get("status", ["ALL"])[0]).strip().upper()
            today_prefix = datetime.now().strftime("%Y-%m-%d")

            with get_db() as conn:
                settings = get_settings(conn)
                inside_count = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM tickets WHERE status = 'INSIDE'"
                ).fetchone()["cnt"]
                today_entries = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM tickets WHERE entry_time LIKE ?",
                    (f"{today_prefix}%",),
                ).fetchone()["cnt"]
                today_exits = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM tickets WHERE status = 'EXITED' AND exit_time LIKE ?",
                    (f"{today_prefix}%",),
                ).fetchone()["cnt"]
                today_revenue = conn.execute(
                    "SELECT COALESCE(SUM(fee_amount), 0) AS total FROM tickets WHERE status = 'EXITED' AND exit_time LIKE ?",
                    (f"{today_prefix}%",),
                ).fetchone()["total"]

                sql = "SELECT * FROM tickets WHERE 1=1"
                params: list = []
                if status_filter in ("INSIDE", "EXITED"):
                    sql += " AND status = ?"
                    params.append(status_filter)
                if q:
                    q_upper = q.upper().replace(" ", "")
                    sql += " AND (plate_compact LIKE ? OR barcode LIKE ? OR ticket_no LIKE ?)"
                    params.extend([f"%{q_upper}%", f"%{q}%", f"%{q}%"])
                sql += " ORDER BY id DESC LIMIT 200"

                rows = conn.execute(sql, params).fetchall()
                tickets = []
                now_iso = now_local_iso()
                for r in rows:
                    item = row_to_dict(r)
                    if item["status"] == "INSIDE":
                        dur, fee = calculate_fee(item["entry_time"], now_iso, settings)
                        item["estimated_duration_minutes"] = dur
                        item["estimated_fee_amount"] = fee
                    else:
                        item["estimated_duration_minutes"] = item["duration_minutes"]
                        item["estimated_fee_amount"] = item["fee_amount"]
                    tickets.append(item)

            self.send_json(
                HTTPStatus.OK,
                {
                    "stats": {
                        "inside_count": inside_count,
                        "today_entries": today_entries,
                        "today_exits": today_exits,
                        "today_revenue": round(float(today_revenue or 0), 2),
                    },
                    "settings": settings,
                    "tickets": tickets,
                },
            )
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Sayfa bulunamadı")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        body = self.read_json_body()
        if body is None:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Geçersiz JSON verisi."})
            return

        if path == "/api/tickets":
            raw_plate = str(body.get("plate", ""))
            note = str(body.get("note", "")).strip()[:120]
            plate = normalize_plate(raw_plate)
            if not validate_plate(plate):
                self.send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "Lütfen geçerli bir plaka giriniz (örn: 34 ABC 123)."},
                )
                return
            plate_compact = plate.replace(" ", "")

            with get_db() as conn:
                existing_inside = conn.execute(
                    "SELECT * FROM tickets WHERE plate_compact = ? AND status = 'INSIDE' ORDER BY id DESC LIMIT 1",
                    (plate_compact,),
                ).fetchone()
                if existing_inside:
                    self.send_json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": f"{plate} plakalı araç zaten otoparkta (Barkod: {existing_inside['barcode']}).",
                            "existing_ticket": row_to_dict(existing_inside),
                        },
                    )
                    return

                ticket_no, barcode = generate_barcode_and_ticket_no(conn)
                entry_time = now_local_iso()
                cur = conn.execute(
                    """
                    INSERT INTO tickets (ticket_no, plate, plate_compact, barcode, status, entry_time, note)
                    VALUES (?, ?, ?, ?, 'INSIDE', ?, ?)
                    """,
                    (ticket_no, plate, plate_compact, barcode, entry_time, note),
                )
                conn.commit()
                created = conn.execute(
                    "SELECT * FROM tickets WHERE id = ?", (cur.lastrowid,)
                ).fetchone()
                settings = get_settings(conn)

            self.send_json(
                HTTPStatus.CREATED,
                {"ticket": row_to_dict(created), "settings": settings},
            )
            return

        if path == "/api/tickets/checkout":
            code = str(body.get("code", "")).strip()
            ticket_id = body.get("id")
            if not code and not ticket_id:
                self.send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "Çıkış için barkod veya fiş seçilmelidir."},
                )
                return

            with get_db() as conn:
                settings = get_settings(conn)
                if ticket_id:
                    row = conn.execute(
                        "SELECT * FROM tickets WHERE id = ?", (ticket_id,)
                    ).fetchone()
                else:
                    compact = normalize_plate(code).replace(" ", "")
                    row = conn.execute(
                        """
                        SELECT * FROM tickets
                        WHERE barcode = ? OR ticket_no = ? OR (plate_compact = ? AND status = 'INSIDE')
                        ORDER BY id DESC
                        LIMIT 1
                        """,
                        (code, code, compact),
                    ).fetchone()

                if not row:
                    self.send_json(HTTPStatus.NOT_FOUND, {"error": "Araç kaydı bulunamadı."})
                    return

                if row["status"] == "EXITED":
                    self.send_json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": "Bu fiş ile daha önce çıkış yapılmış.",
                            "ticket": row_to_dict(row),
                        },
                    )
                    return

                exit_time = now_local_iso()
                duration_minutes, fee_amount = calculate_fee(
                    row["entry_time"], exit_time, settings
                )
                conn.execute(
                    """
                    UPDATE tickets
                    SET status = 'EXITED', exit_time = ?, duration_minutes = ?, fee_amount = ?
                    WHERE id = ?
                    """,
                    (exit_time, duration_minutes, fee_amount, row["id"]),
                )
                conn.commit()
                updated = conn.execute(
                    "SELECT * FROM tickets WHERE id = ?", (row["id"],)
                ).fetchone()

            self.send_json(
                HTTPStatus.OK,
                {"ticket": row_to_dict(updated), "settings": settings},
            )
            return

        if path == "/api/admin/login":
            username = str(body.get("username", "")).strip()
            password = str(body.get("password", ""))
            with get_db() as conn:
                admin = conn.execute(
                    "SELECT * FROM admins WHERE username = ?", (username,)
                ).fetchone()
            if not admin or hash_password(password, admin["salt"]) != admin["password_hash"]:
                self.send_json(
                    HTTPStatus.UNAUTHORIZED,
                    {"error": "Kullanıcı adı veya şifre hatalı."},
                )
                return

            token = secrets.token_urlsafe(32)
            SESSIONS[token] = {"username": username, "created_at": now_local_iso()}
            self.send_json(
                HTTPStatus.OK,
                {"ok": True, "username": username},
                headers={
                    "Set-Cookie": f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax"
                },
            )
            return

        if path == "/api/admin/logout":
            cookie_header = self.headers.get("Cookie", "")
            cookie = SimpleCookie()
            try:
                cookie.load(cookie_header)
                if SESSION_COOKIE in cookie:
                    SESSIONS.pop(cookie[SESSION_COOKIE].value, None)
            except Exception:
                pass
            self.send_json(
                HTTPStatus.OK,
                {"ok": True},
                headers={
                    "Set-Cookie": f"{SESSION_COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"
                },
            )
            return

        if path == "/api/admin/settings":
            if not self.require_admin():
                return
            park_name = str(body.get("park_name", "")).strip() or "MERKEZ OTOPARK"
            receipt_footer = str(body.get("receipt_footer", "")).strip()
            try:
                hourly_rate = max(0.0, float(body.get("hourly_rate", 50)))
                free_minutes = max(0, int(float(body.get("free_minutes", 0))))
            except (TypeError, ValueError):
                self.send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "Ücret ve dakika değerleri geçerli sayı olmalıdır."},
                )
                return

            updates = {
                "park_name": park_name[:60],
                "hourly_rate": str(int(hourly_rate) if hourly_rate.is_integer() else hourly_rate),
                "free_minutes": str(free_minutes),
                "receipt_footer": receipt_footer[:140],
            }
            with get_db() as conn:
                for k, v in updates.items():
                    conn.execute(
                        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        (k, v),
                    )
                conn.commit()
                settings = get_settings(conn)
            self.send_json(HTTPStatus.OK, {"ok": True, "settings": settings})
            return

        if path == "/api/admin/tickets/delete":
            if not self.require_admin():
                return
            ticket_id = body.get("id")
            if not ticket_id:
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Kayıt ID gereklidir."})
                return
            with get_db() as conn:
                cur = conn.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,))
                conn.commit()
                if cur.rowcount == 0:
                    self.send_json(HTTPStatus.NOT_FOUND, {"error": "Kayıt bulunamadı."})
                    return
            self.send_json(HTTPStatus.OK, {"ok": True})
            return

        self.send_json(HTTPStatus.NOT_FOUND, {"error": "İstek adresi bulunamadı."})


def run_server(host: str = "127.0.0.1", port: int = 8080) -> None:
    init_db()
    server = ThreadingHTTPServer((host, port), ParkingHandler)
    print(f"Otopark Otomasyon Sistemi çalışıyor: http://{host}:{port}", flush=True)
    print(f"Admin Paneli: http://{host}:{port}/admin (admin / admin123)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSunucu durduruluyor...")
    finally:
        server.server_close()


if __name__ == "__main__":
    port_arg = int(os.environ.get("PORT", sys.argv[1] if len(sys.argv) > 1 else 8080))
    host_arg = os.environ.get("HOST", "127.0.0.1")
    run_server(host=host_arg, port=port_arg)
