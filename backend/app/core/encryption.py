"""
Fernet AES-128 Credential Vault.

Encrypts sensitive data (switch passwords, API tokens, SNMP community strings)
at rest in PostgreSQL. The ENCRYPTION_KEY env var must be a URL-safe base64-encoded
32-byte key.

Generate a key:
    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings

settings = get_settings()

# Initialize Fernet cipher with the configured key
_fernet = Fernet(settings.ENCRYPTION_KEY.encode())


def encrypt_value(plain_text: str) -> str:
    """Encrypt a plain-text string. Returns a base64-encoded ciphertext."""
    return _fernet.encrypt(plain_text.encode()).decode()


def decrypt_value(cipher_text: str) -> str:
    """
    Decrypt a Fernet-encrypted string.
    Raises ValueError if the key is wrong or data is tampered.
    """
    try:
        return _fernet.decrypt(cipher_text.encode()).decode()
    except InvalidToken:
        raise ValueError("Decryption failed — invalid key or corrupted data")
