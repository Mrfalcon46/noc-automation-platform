"""
Command Guardrails Service (N5).

Validates raw CLI commands, rendered template outputs, and rollback commands
before they are accepted by the API or sent to any network device over SSH.
"""

import re

# Destructive, lockout, or shell-escape patterns blocked across vendors
_BLOCKED_COMMAND_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^\s*(reload|reboot)\b", re.IGNORECASE), "device reload/reboot is forbidden"),
    (
        re.compile(r"^\s*request\s+system\s+(reboot|halt|power-off|zeroize)\b", re.IGNORECASE),
        "Junos destructive system operation is forbidden",
    ),
    (re.compile(r"^\s*write\s+erase\b", re.IGNORECASE), "write erase is forbidden"),
    (
        re.compile(r"^\s*erase\s+(startup-config|nvram|flash|bootflash)\b", re.IGNORECASE),
        "erase configuration/storage is forbidden",
    ),
    (re.compile(r"^\s*reset\s+saved-configuration\b", re.IGNORECASE), "reset saved-configuration is forbidden"),
    (re.compile(r"^\s*format\s+(flash|bootflash|disk|cf)\b", re.IGNORECASE), "storage format is forbidden"),
    (
        re.compile(r"^\s*delete\s+(/force|/unreserved|flash:|bootflash:|nvram:)", re.IGNORECASE),
        "destructive file deletion is forbidden",
    ),
    (re.compile(r"^\s*(factory-reset|reset\s+factory)\b", re.IGNORECASE), "factory reset is forbidden"),
    (re.compile(r"^\s*crypto\s+key\s+zeroize\b", re.IGNORECASE), "SSH/crypto key zeroize is forbidden"),
    (
        re.compile(r"^\s*(tclsh|kron\b|event\s+manager|run\s+shell|start\s+shell|request\s+shell|!sh\b|bash\b|/bin/)", re.IGNORECASE),
        "shell escape or scripting interpreter is forbidden",
    ),
    (re.compile(r"(;|&&|\|\||`|\$\()"), "command chaining or subshell metacharacters are forbidden"),
]


def validate_commands(commands: str | list[str]) -> list[str]:
    """
    Validate CLI commands against safety guardrails.
    Returns normalized non-empty command lines, or raises ValueError on blocked/unsafe input.
    """
    if isinstance(commands, str):
        lines = [line.strip() for line in commands.splitlines() if line.strip()]
    else:
        lines = [str(line).strip() for line in commands if str(line).strip()]

    for idx, line in enumerate(lines, start=1):
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in line):
            raise ValueError(f"Command guardrail blocked line {idx}: disallowed control character")
        for pattern, reason in _BLOCKED_COMMAND_RULES:
            if pattern.search(line):
                raise ValueError(f"Command guardrail blocked line {idx} ('{line}'): {reason}")

    return lines
