"""
Backup Secret Redaction Helper (H3).

Redacts SNMP community strings, TACACS/RADIUS keys, and password/secret/cipher lines
before storing or displaying configuration backups, while keeping the raw text
encrypted with Fernet for surgical rollback.
"""

import re

_REDACTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Cisco/Arista/Huawei SNMP community
    (re.compile(r"^(\s*snmp-server\s+community\s+)\S+(.*)$", re.IGNORECASE), r"\1[REDACTED]\2"),
    (re.compile(r"^(\s*snmp-agent\s+community\s+(?:read|write)\s+(?:cipher\s+)?)\S+(.*)$", re.IGNORECASE), r"\1[REDACTED]\2"),
    # TACACS / RADIUS keys
    (re.compile(r"^(\s*(?:tacacs-server|radius-server)\s+(?:host\s+\S+\s+)?key(?:\s+\d+)?\s+)\S+(.*)$", re.IGNORECASE), r"\1[REDACTED]\2"),
    (re.compile(r"^(\s*(?:tacacs|radius)-server\s+shared-key\s+(?:cipher\s+)?)\S+(.*)$", re.IGNORECASE), r"\1[REDACTED]\2"),
    # Generic password / secret / cipher / encrypted-password lines
    (
        re.compile(r"^(\s*.*?\b(?:secret|password|encrypted-password|cipher|authentication-key)\s+(?:\d+\s+)?)\S+(.*)$", re.IGNORECASE),
        r"\1[REDACTED]\2",
    ),
]


def redact_config_secrets(config_text: str) -> str:
    """Redact secret-bearing lines from switch running-configuration text."""
    if not config_text:
        return config_text
    redacted_lines: list[str] = []
    for line in config_text.splitlines():
        out = line
        for pattern, repl in _REDACTION_PATTERNS:
            new_out, count = pattern.subn(repl, out)
            if count > 0:
                out = new_out
                break
        redacted_lines.append(out)
    return "\n".join(redacted_lines)
