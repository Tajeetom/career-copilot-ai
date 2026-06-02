"""
Read saved credentials from Chrome's Login Data on macOS.
Passwords are AES-CBC encrypted with a key stored in the macOS Keychain
under the entry "Chrome Safe Storage".

This module is only called when the user explicitly requests it and
confirms consent in the frontend.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import tempfile
from dataclasses import dataclass


@dataclass
class SavedCredential:
    url: str
    username: str
    password: str


def get_chrome_credentials(site_filter: str = "") -> list[SavedCredential]:
    """
    Return saved credentials from Chrome, optionally filtered by site URL.
    Raises RuntimeError if Keychain access is denied or Chrome DB is unavailable.
    """
    key = _get_chrome_key()
    db_path = _chrome_login_data_path()
    return _read_credentials(db_path, key, site_filter)


# ── private ───────────────────────────────────────────────────────────────────

def _get_chrome_key() -> bytes:
    """Retrieve the AES key Chrome stored in macOS Keychain."""
    try:
        result = subprocess.run(
            [
                "security", "find-generic-password",
                "-w",                        # print password only
                "-a", "Chrome",
                "-s", "Chrome Safe Storage",
            ],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode != 0:
            raise RuntimeError(
                "Keychain access denied or 'Chrome Safe Storage' not found. "
                "Chrome must be installed and have been used at least once."
            )
        raw_key = result.stdout.strip().encode()
        # Derive AES key: PBKDF2-HMAC-SHA1, salt="saltysalt", iterations=1003, length=16
        import hashlib
        key = hashlib.pbkdf2_hmac("sha1", raw_key, b"saltysalt", 1003, dklen=16)
        return key
    except FileNotFoundError:
        raise RuntimeError("'security' command not found. macOS only.")


def _chrome_login_data_path() -> str:
    profiles = [
        os.path.expanduser("~/Library/Application Support/Google/Chrome/Default/Login Data"),
        os.path.expanduser("~/Library/Application Support/Google/Chrome/Profile 1/Login Data"),
        os.path.expanduser("~/Library/Application Support/Chromium/Default/Login Data"),
        os.path.expanduser("~/Library/Application Support/BraveSoftware/Brave-Browser/Default/Login Data"),
        os.path.expanduser("~/Library/Application Support/Microsoft Edge/Default/Login Data"),
    ]
    for p in profiles:
        if os.path.exists(p):
            return p
    raise RuntimeError(
        "Chrome Login Data file not found. "
        "Supported browsers: Chrome, Chromium, Brave, Edge (macOS)."
    )


def _decrypt_password(ciphertext: bytes, key: bytes) -> str:
    """Decrypt a Chrome-encrypted password (macOS AES-CBC, v10 prefix)."""
    try:
        from Crypto.Cipher import AES
        # Chrome prefixes with b'v10' (3 bytes), then 16-byte IV of spaces
        if ciphertext[:3] == b"v10":
            iv = b" " * 16
            payload = ciphertext[3:]
            cipher = AES.new(key, AES.MODE_CBC, iv)
            decrypted = cipher.decrypt(payload)
            # PKCS7 unpad
            pad_len = decrypted[-1]
            return decrypted[:-pad_len].decode("utf-8", errors="replace")
        # Fallback for unencrypted (empty/placeholder) entries
        return ciphertext.decode("utf-8", errors="replace")
    except Exception:
        return ""


def _read_credentials(db_path: str, key: bytes, site_filter: str) -> list[SavedCredential]:
    # Copy the DB to a temp file — Chrome may have it locked
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_path = tmp.name
    shutil.copy2(db_path, tmp_path)

    creds: list[SavedCredential] = []
    try:
        conn = sqlite3.connect(tmp_path)
        cursor = conn.execute(
            "SELECT origin_url, username_value, password_value FROM logins"
        )
        for url, username, password_bytes in cursor.fetchall():
            if site_filter and site_filter.lower() not in url.lower():
                continue
            password = _decrypt_password(password_bytes, key) if password_bytes else ""
            if username or password:
                creds.append(SavedCredential(url=url, username=username, password=password))
        conn.close()
    finally:
        os.unlink(tmp_path)

    return creds
