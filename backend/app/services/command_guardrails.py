"""
Command Guardrails Service (N5).

Validates raw CLI commands, rendered template outputs, and rollback commands
before they are accepted by the API or sent to any network device over SSH.
"""

import re

_DO_PREFIX_RE = re.compile(r"^\s*do\s+", re.IGNORECASE)

# Destructive, lockout, or shell-escape patterns matched at command START (after optional "do ")
_BLOCKED_START_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^(rel|reload|reb|reboot)\b", re.IGNORECASE), "device reload/reboot is forbidden"),
    (
        re.compile(r"^request\s+system\s+(reboot|halt|power-off|zeroize)\b", re.IGNORECASE),
        "Junos destructive system operation is forbidden",
    ),
    (re.compile(r"^(write\s+erase|wr\s+er(ase)?)\b", re.IGNORECASE), "write erase is forbidden"),
    (
        re.compile(r"^erase\s+(startup-config|nvram|flash:|bootflash:)", re.IGNORECASE),
        "erase configuration/storage is forbidden",
    ),
    (re.compile(r"^reset\s+saved-configuration\b", re.IGNORECASE), "reset saved-configuration is forbidden"),
    (re.compile(r"^format\s+(flash|bootflash|disk|cf)", re.IGNORECASE), "storage format is forbidden"),
    (
        re.compile(r"^delete\s+(/force|/unreserved|flash:|bootflash:|nvram:)", re.IGNORECASE),
        "destructive file deletion is forbidden",
    ),
    (re.compile(r"^(factory-reset|reset\s+factory)\b", re.IGNORECASE), "factory reset is forbidden"),
    (re.compile(r"^crypto\s+key\s+zeroize\b", re.IGNORECASE), "SSH/crypto key zeroize is forbidden"),
    (re.compile(r"^copy\s+\S+\s+startup-config\b", re.IGNORECASE), "overwriting startup-config via copy is forbidden"),
    (re.compile(r"^configure\s+replace\b", re.IGNORECASE), "configure replace is forbidden"),
    (re.compile(r"^boot\s+system\b", re.IGNORECASE), "boot system modification is forbidden"),
    (
        re.compile(r"^(tclsh|kron\b|event\s+manager|run\s+shell|start\s+shell|request\s+shell|!sh\b|bash\b|/bin/)", re.IGNORECASE),
        "shell escape or scripting interpreter is forbidden",
    ),
]

_CHAINING_RE = re.compile(r"(;|&&|\|\||`|\$\()")

# Risky-but-legal commands requiring ADMIN role + explicit confirm_risky=true
_RISKY_START_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^username\s+\S+.*\bprivilege\s+15\b", re.IGNORECASE), "privilege 15 user creation/modification"),
    (re.compile(r"^snmp-server\s+community\s+\S+\s+RW\b", re.IGNORECASE), "SNMP RW community"),
    (re.compile(r"^no\s+aaa\s+new-model\b", re.IGNORECASE), "disabling AAA new-model"),
    (re.compile(r"^no\s+ip\s+ssh\b", re.IGNORECASE), "disabling SSH"),
    (re.compile(r"^line\s+vty\b", re.IGNORECASE), "VTY line modification"),
]


def _normalize_cmd(line: str) -> str:
    """Collapse internal tabs/spaces and strip optional leading 'do ' prefix."""
    collapsed = re.sub(r"\s+", " ", line.strip())
    return _DO_PREFIX_RE.sub("", collapsed, count=1).strip()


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
        if any((ord(ch) < 32 and ch != "\t") or ord(ch) == 127 for ch in line):
            raise ValueError(f"Command guardrail blocked line {idx}: disallowed control character")
        if _CHAINING_RE.search(line):
            raise ValueError(f"Command guardrail blocked line {idx} ('{line}'): command chaining or subshell metacharacters are forbidden")
        cmd = _normalize_cmd(line)
        for pattern, reason in _BLOCKED_START_RULES:
            if pattern.search(cmd):
                raise ValueError(f"Command guardrail blocked line {idx} ('{line}'): {reason}")

    return lines


def find_risky_commands(commands: str | list[str]) -> list[tuple[str, str]]:
    """Return list of (line, reason) for risky-but-legal commands requiring ADMIN confirm_risky=true."""
    if isinstance(commands, str):
        lines = [line.strip() for line in commands.splitlines() if line.strip()]
    else:
        lines = [str(line).strip() for line in commands if str(line).strip()]

    risky: list[tuple[str, str]] = []
    for line in lines:
        cmd = _normalize_cmd(line)
        for pattern, reason in _RISKY_START_RULES:
            if pattern.search(cmd):
                risky.append((line, reason))
                break
    return risky
