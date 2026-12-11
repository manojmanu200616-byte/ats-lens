"""SQLite user authentication and audit history store for ATS Lens."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "ats_lens.db"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    salt_bytes = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt_bytes, n=16384, r=8, p=1)
    return salt_bytes.hex(), digest.hex()


def _verify_password(password: str, salt_hex: str, digest_hex: str) -> bool:
    try:
        salt_bytes = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt_bytes, n=16384, r=8, p=1)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


class AuthStore:
    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = str(db_path)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    salt TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role_focus TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    expires_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS audit_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    job_title TEXT NOT NULL,
                    overall_score REAL NOT NULL,
                    ceiling_score REAL NOT NULL,
                    word_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                """
            )

    def create_user(self, name: str, email: str, password: str, role_focus: str = "") -> dict[str, Any]:
        clean_email = email.strip().lower()
        clean_name = name.strip()
        if len(clean_name) < 2:
            return {"ok": False, "error": "Name must be at least 2 characters."}
        if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
            return {"ok": False, "error": "Please enter a valid email address."}
        if len(password) < 6:
            return {"ok": False, "error": "Password must be at least 6 characters."}

        salt_hex, hash_hex = _hash_password(password)
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    "INSERT INTO users (name, email, salt, password_hash, role_focus, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (clean_name, clean_email, salt_hex, hash_hex, role_focus.strip(), _utc_now()),
                )
                user_id = cur.lastrowid
        except sqlite3.IntegrityError:
            return {"ok": False, "error": "An account with this email already exists."}

        token = self._create_session(int(user_id))
        return {
            "ok": True,
            "token": token,
            "user": {"id": user_id, "name": clean_name, "email": clean_email, "role_focus": role_focus.strip()},
        }

    def authenticate(self, email: str, password: str) -> dict[str, Any]:
        clean_email = email.strip().lower()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (clean_email,)).fetchone()
        if not row or not _verify_password(password, row["salt"], row["password_hash"]):
            return {"ok": False, "error": "Invalid email or password."}

        token = self._create_session(int(row["id"]))
        return {
            "ok": True,
            "token": token,
            "user": {
                "id": row["id"],
                "name": row["name"],
                "email": row["email"],
                "role_focus": row["role_focus"],
            },
        }

    def _create_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        expires = (datetime.now(timezone.utc) + timedelta(days=14)).isoformat()
        with self._connect() as conn:
            conn.execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)", (token, user_id, expires))
        return token

    def get_user_by_token(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.id, u.name, u.email, u.role_focus, s.expires_at
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token = ?
                """,
                (token,),
            ).fetchone()
            if not row:
                return None
            if row["expires_at"] < _utc_now():
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                return None
            return {"id": row["id"], "name": row["name"], "email": row["email"], "role_focus": row["role_focus"]}

    def delete_session(self, token: str | None) -> None:
        if not token:
            return
        with self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))

    def record_audit(
        self,
        user_id: int,
        job_title: str,
        overall_score: float,
        ceiling_score: float,
        word_count: int,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_history (user_id, job_title, overall_score, ceiling_score, word_count, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, job_title[:120] or "Untitled Role", float(overall_score), float(ceiling_score), int(word_count), _utc_now()),
            )

    def get_history(self, user_id: int, limit: int = 8) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, job_title, overall_score, ceiling_score, word_count, created_at
                FROM audit_history
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]
