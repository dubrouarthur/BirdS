"""Owner-defined command settings for a private project. Never read shell settings from a repository."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from birds.envs import model
from birds.workshop.policy import secret_looking

KEY = "atelier_runtime"
RESERVED_PORTS = {3128, 8080, 47613}
_RESERVED = re.compile(
    r"^(?:PORT$|BASH|ENV$|IFS$|SHELLOPTS|PS[0-9]|PROMPT_COMMAND$|CDPATH$|SHELL$|ZDOTDIR$|"
    r"PROXY|.*_PROXY$|PYTHON|NODE_|NPM_|YARN_|PNPM_|BUN_|DENO_|GIT_|GITHUB_|SSH_|"
    r"XDG_|PATH$|.*_PATH$|OPENSSL_|SSL_|CURL_|REQUESTS_|AWS_|AZURE_|GOOGLE_|GCP_|"
    r"RUBY|GEM_|PERL|JAVA_|JAVA_TOOL|_JAVA|JDK_|BUNDLER_|COMPOSER_|RUST|CARGO_|"
    r"GOPATH|GOROOT|GOFLAGS|BROWSER$|DISPLAY$|SUDO_|TMP|TEMP$|PWD$|SHELLOPTS$|CI$|"
    r"EDITOR$|VISUAL$|PAGER$|.*_COMMAND$|USER$|LOGNAME$|LANGUAGE$|LIBC_|GLIBC_|SYSTEMD_|"
    r"CLAUDE_|QWEN_|OPENAI_|HF_|MCP_|CODEX_|RAILWAY_|VERCEL_|SUPABASE_|DOCKER_|KUBECONFIG|"
    r".*(?:BEARER|COOKIE|PRIVATE|SIGNING|CREDENTIAL|DATABASE_URL|ACCESS_ID))"
)


@dataclass(frozen=True)
class Runtime:
    variables: dict[str, str] = field(default_factory=dict, repr=False)
    ports: tuple[int, ...] = ()


def _checked(raw):
    if not isinstance(raw, dict):
        raise ValueError("invalid_variable")
    ports = raw.get("ports", [])
    if (not isinstance(ports, list) or len(ports) > 5
            or any(type(p) is not int or p in RESERVED_PORTS or not 1024 <= p <= 65535 for p in ports)
            or len(set(ports)) != len(ports)):
        raise ValueError("invalid_ports")
    try:
        values = dict(model.clean_variables(raw.get("variables", {})))
        if any(_RESERVED.match(k) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", k) or secret_looking(v)
               or not v.isprintable() or "\r" in v for k, v in values.items()):
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("invalid_variable") from None
    return Runtime(values, tuple(ports))


def runtime(meta) -> Runtime:
    raw = meta.get(KEY, {}) if isinstance(meta, dict) else {}
    try:
        return _checked(raw)
    except ValueError:
        # A corrupt record must never enable a port or load variables.
        if raw:
            raise
        return Runtime()


def updated(meta, variables=None, ports=None):
    existing = runtime(meta)
    values = dict(existing.variables)
    if variables is not None:
        if not isinstance(variables, dict) or len(variables) > 40:
            raise ValueError("invalid_variable")
        for key, value in variables.items():
            if value is None:
                values.pop(key, None)
            else:
                values[key] = value
    record = {"variables": values, "ports": list(existing.ports) if ports is None else ports}
    _checked(record)
    return record
