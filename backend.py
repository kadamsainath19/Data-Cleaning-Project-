import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator


DATABASE_PATH = Path(
    os.environ.get("DATA_QUALITY_DB", str(Path(__file__).with_name("data_quality.db")))
)
PASSWORD_ITERATIONS = 600_000
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _connect(db_path: str | Path = DATABASE_PATH) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def _connection(
    db_path: str | Path = DATABASE_PATH,
) -> Generator[sqlite3.Connection, None, None]:
    connection = _connect(db_path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return f"{salt.hex()}:{digest.hex()}"


def _password_matches(password: str, stored_hash: str) -> bool:
    salt_hex, digest_hex = stored_hash.split(":", maxsplit=1)
    candidate = _password_hash(password, bytes.fromhex(salt_hex)).split(":", maxsplit=1)[1]
    return hmac.compare_digest(candidate, digest_hex)


def _normalize_email(email: str) -> str:
    normalized = email.strip().lower()
    if not EMAIL_PATTERN.fullmatch(normalized):
        raise ValueError("Enter a valid email address.")
    return normalized


def _validate_password(password: str) -> None:
    if len(password) < 12:
        raise ValueError("Password must be at least 12 characters long.")


def init_db(db_path: str | Path = DATABASE_PATH) -> None:
    with _connection(db_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('user', 'admin')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS uploads (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                file_name TEXT NOT NULL,
                file_size INTEGER NOT NULL,
                content BLOB NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS uploads_user_id_idx ON uploads(user_id);
            """
        )

        admin_email = os.environ.get("ADMIN_EMAIL", "").strip()
        admin_password = os.environ.get("ADMIN_PASSWORD", "")
        if bool(admin_email) != bool(admin_password):
            raise RuntimeError(
                "Set both ADMIN_EMAIL and ADMIN_PASSWORD to configure the admin account."
            )
        if not admin_email:
            return

        normalized_email = _normalize_email(admin_email)
        _validate_password(admin_password)
        existing = connection.execute(
            "SELECT role FROM users WHERE email = ?", (normalized_email,)
        ).fetchone()
        if existing:
            if existing["role"] != "admin":
                raise RuntimeError(
                    "ADMIN_EMAIL already belongs to a user account. Configure a different admin email."
                )
            return

        connection.execute(
            "INSERT INTO users (email, password_hash, role) VALUES (?, ?, 'admin')",
            (normalized_email, _password_hash(admin_password)),
        )


def register_user(email: str, password: str, db_path: str | Path = DATABASE_PATH) -> int:
    normalized_email = _normalize_email(email)
    _validate_password(password)
    try:
        with _connection(db_path) as connection:
            cursor = connection.execute(
                "INSERT INTO users (email, password_hash, role) VALUES (?, ?, 'user')",
                (normalized_email, _password_hash(password)),
            )
            return int(cursor.lastrowid)
    except sqlite3.IntegrityError as error:
        if "users.email" in str(error):
            raise ValueError("An account with this email already exists.") from error
        raise


def authenticate_user(
    email: str, password: str, db_path: str | Path = DATABASE_PATH
) -> dict[str, Any] | None:
    try:
        normalized_email = _normalize_email(email)
    except ValueError:
        normalized_email = ""

    with _connection(db_path) as connection:
        user = connection.execute(
            "SELECT id, email, password_hash, role FROM users WHERE email = ?",
            (normalized_email,),
        ).fetchone()
    if user is None:
        _password_hash(password, b"\x00" * 16)
        return None
    if not _password_matches(password, user["password_hash"]):
        return None
    return {
        "id": int(user["id"]),
        "email": user["email"],
        "role": user["role"],
    }


def get_user(user_id: int, db_path: str | Path = DATABASE_PATH) -> dict[str, Any] | None:
    with _connection(db_path) as connection:
        user = connection.execute(
            "SELECT id, email, role FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    if user is None:
        return None
    return {"id": int(user["id"]), "email": user["email"], "role": user["role"]}


def save_upload(
    user_id: int,
    file_name: str,
    content: bytes,
    db_path: str | Path = DATABASE_PATH,
) -> int:
    safe_name = Path(file_name).name
    with _connection(db_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO uploads (user_id, file_name, file_size, content)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, safe_name, len(content), sqlite3.Binary(content)),
        )
        return int(cursor.lastrowid)


def list_user_uploads(
    user_id: int, db_path: str | Path = DATABASE_PATH
) -> list[dict[str, Any]]:
    with _connection(db_path) as connection:
        rows = connection.execute(
            """
            SELECT id, file_name, file_size, created_at
            FROM uploads WHERE user_id = ? ORDER BY id DESC
            """,
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_user_upload(
    user_id: int, upload_id: int, db_path: str | Path = DATABASE_PATH
) -> dict[str, Any] | None:
    with _connection(db_path) as connection:
        row = connection.execute(
            """
            SELECT id, file_name, file_size, created_at, content
            FROM uploads WHERE id = ? AND user_id = ?
            """,
            (upload_id, user_id),
        ).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["content"] = bytes(result["content"])
    return result


def list_admin_users(db_path: str | Path = DATABASE_PATH) -> list[dict[str, Any]]:
    with _connection(db_path) as connection:
        rows = connection.execute(
            "SELECT id, email, role, created_at FROM users ORDER BY id"
        ).fetchall()
    return [dict(row) for row in rows]


def list_admin_uploads(db_path: str | Path = DATABASE_PATH) -> list[dict[str, Any]]:
    with _connection(db_path) as connection:
        rows = connection.execute(
            """
            SELECT uploads.id, users.email, uploads.file_name,
                   uploads.file_size, uploads.created_at
            FROM uploads JOIN users ON users.id = uploads.user_id
            ORDER BY uploads.id DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def has_admin(db_path: str | Path = DATABASE_PATH) -> bool:
    with _connection(db_path) as connection:
        row = connection.execute(
            "SELECT 1 FROM users WHERE role = 'admin' LIMIT 1"
        ).fetchone()
    return row is not None
