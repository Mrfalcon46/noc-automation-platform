"""
Unit tests for Fernet credential encryption vault.
"""

import pytest
from app.core.encryption import decrypt_value, encrypt_value


def test_encryption_and_decryption_cycle():
    secret_text = "CiscoSwitchEnablePassword2026!"
    encrypted = encrypt_value(secret_text)

    assert encrypted != secret_text
    decrypted = decrypt_value(encrypted)
    assert decrypted == secret_text


def test_decryption_with_corrupted_data_fails():
    with pytest.raises(ValueError, match="Decryption failed"):
        decrypt_value("invalid_corrupted_ciphertext_data")
