"""
Jinja2 Configuration Template Engine & Diff Generator.

Provides:
  - Strict Jinja2 template rendering with custom network filters
  - Template variable validation
  - Unified configuration diff generation (difflib)
  - Built-in templates for multi-vendor network operations
"""

import difflib
from typing import Any

import jinja2
from jinja2 import sandbox as jinja2_sandbox

from app.core.logging import get_logger

logger = get_logger("template_engine")


# ── Built-in Starter Templates ───────────────────────────────────
DEFAULT_TEMPLATES = {
    "cisco_ios_vlan": {
        "name": "Cisco IOS - Create / Update VLAN",
        "vendor": "cisco_ios",
        "description": "Standard VLAN creation and name assignment for Cisco IOS switches",
        "content": """vlan {{ vlan_id }}
 name {{ vlan_name }}
 state active
{% if ip_address and subnet_mask %}
interface Vlan{{ vlan_id }}
 description Gateway for {{ vlan_name }}
 ip address {{ ip_address }} {{ subnet_mask }}
 no shutdown
{% endif %}
""",
        "variables_schema": {
            "vlan_id": {"type": "integer", "required": True, "description": "VLAN ID (1-4094)"},
            "vlan_name": {"type": "string", "required": True, "description": "VLAN Name (alphanumeric)"},
            "ip_address": {"type": "string", "required": False, "description": "Optional SVI IP address"},
            "subnet_mask": {"type": "string", "required": False, "description": "Optional SVI Subnet mask"},
        },
    },
    "cisco_ios_port_description": {
        "name": "Cisco IOS - Interface Configuration",
        "vendor": "cisco_ios",
        "description": "Configure switchport access/trunk, description, and admin state",
        "content": """interface {{ interface_name }}
 description {{ description }}
{% if port_mode == 'access' %}
 switchport mode access
 switchport access vlan {{ vlan_id }}
{% elif port_mode == 'trunk' %}
 switchport mode trunk
{% if allowed_vlans %}
 switchport trunk allowed vlan {{ allowed_vlans }}
{% endif %}
{% endif %}
{% if admin_down %}
 shutdown
{% else %}
 no shutdown
{% endif %}
""",
        "variables_schema": {
            "interface_name": {"type": "string", "required": True, "description": "e.g. GigabitEthernet0/1"},
            "description": {"type": "string", "required": True, "description": "Port description"},
            "port_mode": {"type": "string", "required": False, "description": "access or trunk"},
            "vlan_id": {"type": "integer", "required": False, "description": "Access VLAN ID"},
            "allowed_vlans": {"type": "string", "required": False, "description": "Trunk allowed VLANs list"},
            "admin_down": {"type": "boolean", "required": False, "description": "Shutdown port if true"},
        },
    },
    "cisco_ios_syslog_ntp": {
        "name": "Cisco IOS - NTP & Syslog Provisioning",
        "vendor": "cisco_ios",
        "description": "Configure centralized NTP and Syslog server logging targets",
        "content": """ntp server {{ ntp_server }}
logging buffered 64000 informational
logging trap warnings
logging host {{ syslog_server }}
service timestamps log datetime msec
service timestamps debug datetime msec
""",
        "variables_schema": {
            "ntp_server": {"type": "string", "required": True, "description": "NTP server IP or hostname"},
            "syslog_server": {"type": "string", "required": True, "description": "Syslog server IP"},
        },
    },
}


class TemplateEngine:
    """Jinja2 rendering engine for network device configuration automation.

    Security (C-1): uses ``jinja2.sandbox.SandboxedEnvironment`` which blocks
    access to private/dunder attributes (``__class__``, ``__globals__``,
    ``__subclasses__`` ...), preventing Server-Side Template Injection / RCE.
    ``range``/``cycler`` introspection payloads therefore raise instead of execute.
    """

    def __init__(self):
        self.env = jinja2_sandbox.SandboxedEnvironment(
            undefined=jinja2.StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
            keep_trailing_newline=True,
        )
        self._register_custom_filters()

    def _register_custom_filters(self):
        """Register custom Jinja2 filters for networking."""
        self.env.filters["strip_lines"] = lambda text: "\n".join(
            line.strip() for line in text.splitlines() if line.strip()
        )

    def render(self, template_content: str, variables: dict[str, Any] | None = None) -> str:
        """
        Render a Jinja2 template string using the supplied variables dictionary.
        Raises ValueError with descriptive context if undefined variables or syntax errors occur.
        """
        variables = variables or {}
        try:
            template = self.env.from_string(template_content)
            rendered = template.render(**variables)
            # Ensure trailing newline and clean formatting
            return rendered.strip() + "\n"
        except jinja2.UndefinedError as exc:
            logger.error(f"Template rendering failed due to missing variable: {exc}")
            raise ValueError(f"Missing required template variable: {exc}") from exc
        except jinja2.TemplateSyntaxError as exc:
            logger.error(f"Template syntax error at line {exc.lineno}: {exc}")
            raise ValueError(f"Template syntax error on line {exc.lineno}: {exc.message}") from exc

    def validate_variables(
        self, variables: dict[str, Any], schema: dict[str, Any] | None
    ) -> list[str]:
        """
        Validate supplied variables against schema definitions.
        Returns a list of error message strings (empty list means valid).
        """
        if not schema:
            return []

        errors = []
        for var_name, rules in schema.items():
            is_required = rules.get("required", False)
            if is_required and (var_name not in variables or variables[var_name] is None or variables[var_name] == ""):
                errors.append(f"Required variable '{var_name}' is missing or empty")

        return errors

    @staticmethod
    def generate_diff(
        baseline_config: str,
        candidate_config: str,
        from_file: str = "running-config",
        to_file: str = "candidate-config",
    ) -> str:
        """
        Generate standard unified diff between running-config and candidate-config.
        """
        baseline_lines = baseline_config.splitlines(keepends=True)
        candidate_lines = candidate_config.splitlines(keepends=True)

        diff = difflib.unified_diff(
            baseline_lines,
            candidate_lines,
            fromfile=from_file,
            tofile=to_file,
            lineterm="\n",
        )
        return "".join(diff)
