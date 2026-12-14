"""
CardWise — Secret Encryption, Password Hashing, JWT Signing & Secure File Shredding.

1. Secret Encryption (Fernet: AES-128-CBC + HMAC-SHA256, prefixed `enc:v1:`)
   Protects saved PDF statement passwords at rest using `CARDWISE_SECRET_KEY`
   or a locally persisted key at `backend/.cardwise_secret.key`.
2. Account Password Hashing (PBKDF2-HMAC-SHA256, 310,000 iterations, random 16-byte salt)
   OWASP-compliant password storage with constant-time verification.
3. Session Tokens (RFC 7519 HS256 JWT)
   Signed with `JWT_SECRET_KEY` for httpOnly session cookies and Bearer auth.
4. Secure File Shredding (`shred_file`)
   Overwrites staged bank statement PDFs with random bytes before deleting from disk.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any, Dict, Optional
from cryptography.fernet import Fernet, InvalidToken
from .config import JWT_SECRET_KEY, ACCESS_TOKEN_EXPIRE_SECONDS, BACKEND_DIR

ENC_PREFIX = "enc:v1:"
PW_PREFIX = "pbkdf2_sha256"
PW_ITERATIONS = 310_000
DEFAULT_KEY_PATH = os.path.join(BACKEND_DIR, ".cardwise_secret.key")

_cached_fernet: Optional[Fernet] = None


def _load_or_create_key() -> bytes:
    """Load key from CARDWISE_SECRET_KEY env var or backend/.cardwise_secret.key."""
    env_key = os.environ.get("CARDWISE_SECRET_KEY", "").strip()
    if env_key:
        return env_key.encode("utf-8")

    key_path = os.environ.get("CARDWISE_SECRET_KEY_PATH", DEFAULT_KEY_PATH)
    if os.path.isfile(key_path):
        with open(key_path, "rb") as f:
            raw = f.read().strip()
            if raw:
                return raw

    new_key = Fernet.generate_key()
    os.makedirs(os.path.dirname(os.path.abspath(key_path)), exist_ok=True)
    with open(key_path, "wb") as f:
        f.write(new_key)
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    return new_key


def _get_fernet() -> Fernet:
    global _cached_fernet
    if _cached_fernet is None:
        _cached_fernet = Fernet(_load_or_create_key())
    return _cached_fernet


def is_encrypted(value: Optional[str]) -> bool:
    return bool(value and isinstance(value, str) and value.startswith(ENC_PREFIX))


def encrypt_secret(plaintext: Optional[str]) -> Optional[str]:
    """Encrypt a secret string into `enc:v1:<fernet-token>`. Idempotent."""
    if plaintext is None or plaintext == "":
        return None
    if is_encrypted(plaintext):
        return plaintext
    token = _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")
    return f"{ENC_PREFIX}{token}"


def decrypt_secret(stored: Optional[str]) -> Optional[str]:
    """Decrypt an `enc:v1:` secret string (falls back gracefully for legacy plaintext)."""
    if stored is None or stored == "":
        return None
    if not is_encrypted(stored):
        return stored
    token = stored[len(ENC_PREFIX):].encode("utf-8")
    try:
        return _get_fernet().decrypt(token).decode("utf-8")
    except InvalidToken:
        return None


# --- Account Password Hashing (PBKDF2-HMAC-SHA256) ---

def hash_password(password: str) -> str:
    """Hash a user account password with PBKDF2-HMAC-SHA256 and a random 16-byte salt."""
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PW_ITERATIONS)
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    dk_b64 = base64.urlsafe_b64encode(dk).decode("ascii")
    return f"{PW_PREFIX}${PW_ITERATIONS}${salt_b64}${dk_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    if not password or not stored_hash:
        return False
    try:
        algo, iter_str, salt_b64, dk_b64 = stored_hash.split("$", 3)
        if algo != PW_PREFIX:
            return False
        iterations = int(iter_str)
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected_dk = base64.urlsafe_b64decode(dk_b64.encode("ascii"))
        candidate_dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(candidate_dk, expected_dk)
    except Exception:
        return False


# --- RFC 7519 HS256 JWT Session Tokens ---

def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * ((4 - len(segment) % 4) % 4)
    return base64.urlsafe_b64decode((segment + padding).encode("ascii"))


def create_access_token(
    user_id: int,
    email: str,
    expires_seconds: Optional[int] = None,
    secret_key: Optional[str] = None,
) -> str:
    """Create a signed HS256 JWT containing user ID, email, issued-at, and expiry."""
    now = int(time.time())
    ttl = expires_seconds if expires_seconds is not None else ACCESS_TOKEN_EXPIRE_SECONDS
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user_id),
        "email": email.lower(),
        "iat": now,
        "exp": now + ttl,
    }
    h_seg = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_seg = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_seg}.{p_seg}".encode("ascii")
    key = (secret_key or JWT_SECRET_KEY).encode("utf-8")
    sig = hmac.new(key, signing_input, hashlib.sha256).digest()
    return f"{h_seg}.{p_seg}.{_b64url_encode(sig)}"


def decode_access_token(token: str, secret_key: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Verify HS256 signature and expiration; return decoded payload or None."""
    if not token or token.count(".") != 2:
        return None
    try:
        h_seg, p_seg, s_seg = token.split(".")
        header = json.loads(_b64url_decode(h_seg).decode("utf-8"))
        if header.get("alg") != "HS256":
            return None
        signing_input = f"{h_seg}.{p_seg}".encode("ascii")
        key = (secret_key or JWT_SECRET_KEY).encode("utf-8")
        expected_sig = hmac.new(key, signing_input, hashlib.sha256).digest()
        provided_sig = _b64url_decode(s_seg)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        payload = json.loads(_b64url_decode(p_seg).decode("utf-8"))
        exp = payload.get("exp")
        if exp is None or int(exp) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def generate_forwarding_token() -> str:
    """Generate a unique opaque token for private statement-forwarding addresses."""
    return secrets.token_hex(6)


def shred_file(file_path: Optional[str]) -> bool:
    """Overwrite a staged statement PDF with random bytes before deleting it from disk."""
    if not file_path or not os.path.isfile(file_path):
        return False
    try:
        size = os.path.getsize(file_path)
        if size > 0:
            with open(file_path, "r+b") as f:
                f.seek(0)
                f.write(secrets.token_bytes(size))
                f.flush()
                os.fsync(f.fileno())
        os.remove(file_path)
        return True
    except OSError:
        try:
            os.remove(file_path)
            return True
        except OSError:
            return False
