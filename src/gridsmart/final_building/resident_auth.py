"""Resident authentication, PBKDF2 password hashing, and signed session tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

PBKDF2_ITERATIONS = 12_000
TOKEN_TTL_SECONDS = 60 * 60 * 12  # 12 hours


def _hash_password(password: str, salt_hex: str | None = None) -> str:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iters_s, salt_hex, expected_hex = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iters_s),
        )
        return hmac.compare_digest(digest.hex(), expected_hex)
    except Exception:
        return False


class ResidentAuthStore:
    """SQLite-backed credential store for all 200 flat resident accounts."""

    def __init__(self, metadata_dir: Path, flats_df: pd.DataFrame | None = None) -> None:
        self.metadata_dir = metadata_dir
        self.metadata_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.metadata_dir / "resident_accounts.db"
        self.secret_path = self.metadata_dir / ".auth_secret"
        self._init_db()
        if flats_df is not None:
            self.ensure_seeded(flats_df)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS resident_accounts (
                    flat_id TEXT PRIMARY KEY,
                    flat_number TEXT UNIQUE NOT NULL,
                    resident_name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _get_secret(self) -> bytes:
        env_secret = os.getenv("GRIDSMART_AUTH_SECRET")
        if env_secret:
            return env_secret.encode("utf-8")
        if self.secret_path.exists():
            return self.secret_path.read_text(encoding="utf-8").strip().encode("utf-8")
        generated = secrets.token_urlsafe(48)
        self.secret_path.write_text(generated, encoding="utf-8")
        return generated.encode("utf-8")

    def ensure_seeded(self, flats_df: pd.DataFrame) -> int:
        """Seed missing resident accounts for all 200 flats without overwriting existing hashes."""
        default_pw = os.getenv("GRIDSMART_RESIDENT_PASSWORD", "Resident@2026")
        now_iso = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            existing_ids = {
                str(r["flat_id"])
                for r in conn.execute("SELECT flat_id FROM resident_accounts").fetchall()
            }
            to_insert: list[tuple[str, str, str, str, str, str]] = []
            for row in flats_df.to_dict(orient="records"):
                fid = str(row["Flat_ID"])
                if fid in existing_ids:
                    continue
                fno = str(row["Flat_Number"]).strip()
                rname = str(row.get("Resident_Name") or f"Resident {fno}").strip()
                raw_em = str(row.get("Resident_Email_ID") or "").strip()
                fallback = f"flat_{fno}@gridsmart.local"
                email = raw_em if raw_em and raw_em.lower() != "nan" else fallback
                to_insert.append(
                    (fid, fno, rname, email, _hash_password(default_pw), now_iso)
                )
            if to_insert:
                conn.executemany(
                    """
                    INSERT INTO resident_accounts (
                        flat_id, flat_number, resident_name, email, password_hash, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    to_insert,
                )
                conn.commit()
            return len(to_insert)

    def count_accounts(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM resident_accounts").fetchone()
            return int(row["cnt"]) if row else 0

    def update_account_contact(self, flat_id: str, resident_name: str, email: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE resident_accounts SET resident_name = ?, email = ? WHERE flat_id = ?",
                (resident_name.strip(), email.strip(), flat_id),
            )
            conn.commit()

    def authenticate_resident(self, identifier: str, password: str) -> dict[str, Any] | None:
        clean = identifier.strip()
        clean_lower = clean.lower()
        lookup_flat = clean_lower[5:] if clean_lower.startswith("flat_") else clean_lower
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT flat_id, flat_number, resident_name, email, password_hash
                FROM resident_accounts
                WHERE LOWER(flat_number) = ? OR LOWER(flat_id) = ? OR LOWER(email) = ?
                LIMIT 1
                """,
                (lookup_flat, clean_lower, clean_lower),
            ).fetchone()
        if not row or not verify_password(password, str(row["password_hash"])):
            return None
        return {
            "flat_id": str(row["flat_id"]),
            "flat_number": str(row["flat_number"]),
            "resident_name": str(row["resident_name"]),
            "email": str(row["email"]),
        }

    def change_password(self, flat_id: str, current_password: str, new_password: str) -> bool:
        if len(new_password) < 6:
            raise ValueError("New password must be at least 6 characters.")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT password_hash FROM resident_accounts WHERE flat_id = ?",
                (flat_id,),
            ).fetchone()
            if not row or not verify_password(current_password, str(row["password_hash"])):
                return False
            conn.execute(
                "UPDATE resident_accounts SET password_hash = ? WHERE flat_id = ?",
                (_hash_password(new_password), flat_id),
            )
            conn.commit()
            return True

    def create_session_token(
        self,
        *,
        role: str,
        email: str,
        resident_name: str,
        flat_id: str | None = None,
        flat_number: str | None = None,
    ) -> str:
        payload = {
            "role": role,
            "email": email,
            "resident_name": resident_name,
            "flat_id": flat_id,
            "flat_number": flat_number,
            "exp": int(time.time()) + TOKEN_TTL_SECONDS,
        }
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        body_b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        sig = hmac.new(self._get_secret(), body_b64.encode("ascii"), hashlib.sha256).digest()
        sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
        return f"{body_b64}.{sig_b64}"

    def verify_session_token(self, token: str) -> dict[str, Any] | None:
        try:
            body_b64, sig_b64 = token.strip().split(".", 1)
            expected_sig = hmac.new(
                self._get_secret(), body_b64.encode("ascii"), hashlib.sha256
            ).digest()
            expected_b64 = base64.urlsafe_b64encode(expected_sig).decode("ascii").rstrip("=")
            if not hmac.compare_digest(sig_b64, expected_b64):
                return None
            padded = body_b64 + "=" * (-len(body_b64) % 4)
            payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
            if int(payload.get("exp", 0)) < int(time.time()):
                return None
            return payload
        except Exception:
            return None
