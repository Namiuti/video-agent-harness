"""Portable security and PII sanitizer for staging public portfolio repositories."""

from __future__ import annotations

import ipaddress
import os
import re
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 524_288
MIN_MARKDOWN_CHARS = 80

FORBIDDEN_EXTENSIONS = frozenset({
    ".mp4", ".mov", ".mkv", ".avi", ".webm",
    ".wav", ".mp3", ".m4a", ".ogg", ".flac",
    ".zip", ".tar", ".gz", ".7z", ".rar",
    ".sqlite", ".sqlite3", ".db",
    ".docx", ".doc", ".xlsx", ".pptx", ".pdf",
    ".pem", ".key", ".p12", ".pfx", ".jks",
    ".env", ".bak",
})

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".svg", ".webp"})
ALLOWED_IMAGE_PARENTS = frozenset({"assets", "images"})
FORBIDDEN_PATH_SEGMENTS = frozenset({".git", ".ssh"})

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openai_or_sk_key", re.compile(r"sk-[A-Za-z0-9_-]{16,}")),
    ("anthropic_api_key", re.compile(r"sk-ant-[A-Za-z0-9_-]{16,}")),
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z_-]{30,}")),
    ("stripe_key", re.compile(r"\b(?:sk|rk)_(?:live|test)_[0-9A-Za-z]{16,}\b")),
    ("telegram_bot_token", re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}\b")),
    ("github_pat_classic", re.compile(r"ghp_[A-Za-z0-9]{20,}")),
    ("github_oauth_token", re.compile(r"gho_[A-Za-z0-9]{20,}")),
    ("github_pat_fine", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("aws_access_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("slack_token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
    ("jwt_token", re.compile(r"eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}")),
    ("private_key_block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    (
        "generic_secret_assignment",
        re.compile(r"(?:api[_-]?key|secret|token|password)\s*[:=]\s*[\"']?[A-Za-z0-9_\-/+=]{16,}", re.IGNORECASE),
    ),
    ("bearer_token", re.compile(r"Bearer\s+[A-Za-z0-9_\-\.=]{20,}", re.IGNORECASE)),
    (
        "webhook_url",
        re.compile(
            r"https?://(?:hooks\.slack\.com/services/|discord(?:app)?\.com/api/webhooks/|[^/\s]+/webhook/[A-Za-z0-9_-]{12,})",
            re.IGNORECASE,
        ),
    ),
)

INFRA_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("internal_tailscale_host", re.compile(r"\b[a-z0-9-]+\.ts\.net\b", re.IGNORECASE)),
    ("internal_agent_uuid", re.compile(r"\bagent-[0-9a-f]{8}-[0-9a-f]{4}-", re.IGNORECASE)),
)

PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("whatsapp_jid", re.compile(r"\b\d{8,15}@(?:s\.whatsapp\.net|g\.us|lid)\b", re.IGNORECASE)),
    ("brazilian_cpf_formatted", re.compile(r"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)")),
    ("brazilian_cpf_labeled", re.compile(r"\bcpf\b\s*[:=#\-]?\s*\d[\d.\-\s]{9,14}\d\b", re.IGNORECASE)),
    ("brazilian_cnpj_formatted", re.compile(r"(?<!\d)\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?!\d)")),
    ("brazilian_cnpj_labeled", re.compile(r"\bcnpj\b\s*[:=#\-]?\s*\d[\d./\-\s]{12,18}\d\b", re.IGNORECASE)),
    (
        "personal_id_document",
        re.compile(
            r"\b(?:rg|r\.g\.|ra|r\.a\.|cnh|passaporte|passport|ssn|matr[ií]cula)\b\s*[:=#\-]\s*[A-Za-z0-9.\-/]{4,20}",
            re.IGNORECASE,
        ),
    ),
    ("us_ssn_formatted", re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")),
    ("phone_international", re.compile(r"(?<!\d)\+\d{1,3}[\s\-().]*\d{2,3}[\s\-().]*\d{4,5}[\s\-]?\d{4}(?!\d)")),
    ("phone_br_ddd", re.compile(r"(?<!\d)\(\d{2}\)\s*9?\d{4}[\s\-]?\d{4}(?!\d)")),
    (
        "phone_labeled",
        re.compile(
            r"\b(?:telefone|celular|whatsapp|fone|tel\.?|phone|mobile)\b\s*[:=#\-]\s*\+?\d[\d\s().\-]{6,18}\d",
            re.IGNORECASE,
        ),
    ),
    ("brazilian_cep_labeled", re.compile(r"\bcep\b\s*[:=#\-]?\s*\d{5}-?\d{3}\b", re.IGNORECASE)),
    (
        "street_address_br",
        re.compile(
            r"\b(?:rua|avenida|av\.|travessa|alameda|rodovia|estrada)\s+[A-Za-z\u00C0-\u00FF0-9.\s]{3,45},\s*(?:n[º°.]?\s*)?\d{1,5}\b",
            re.IGNORECASE,
        ),
    ),
    (
        "personal_address_field",
        re.compile(
            r"^\s*(?:[-*+>]\s*|\*\*|__)?(?:endere[cç]o(?:\s+(?:residencial|comercial|completo))?|domic[ií]lio|resid[eê]ncia|home\s+address|street\s+address|billing\s+address)(?:\*\*|__)?\s*[:=]\s*\S+",
            re.IGNORECASE,
        ),
    ),
    (
        "personal_record_field",
        re.compile(
            r"^\s*(?:[-*+>]\s*|\*\*|__)?(?:nome\s+completo|full\s+name|data\s+de\s+nascimento|birth\s*date|date\s+of\s+birth|paciente|patient|cliente|client\s+name|titular|aluno|estudante|filia[cç][aã]o)(?:\*\*|__)?\s*[:=]\s*\S+",
            re.IGNORECASE,
        ),
    ),
    (
        "payment_or_bank_field",
        re.compile(
            r"\b(?:chave\s+pix|conta\s+corrente|ag[eê]ncia|iban|routing\s+number|card\s+number|cart[aã]o\s+de\s+cr[eé]dito|cvv|cvc)\b\s*[:=#\-]\s*\S+",
            re.IGNORECASE,
        ),
    ),
    ("card_number_grouped", re.compile(r"(?<!\d)(?:\d{4}[\s\-]){3}\d{4}(?!\d)")),
)

EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-/])([A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+))(?![A-Za-z0-9._%+-])"
)
SAFE_EMAIL_DOMAINS = frozenset({
    "example.com",
    "example.org",
    "example.net",
    "example.edu",
    "example.test",
    "localhost",
    "invalid",
    "test",
    "users.noreply.github.com",
    "noreply.github.com",
})
SSH_GIT_HOSTS = frozenset({"github.com", "gitlab.com", "bitbucket.org"})

HOME_PATH_RE = re.compile(
    r"(?:/home/([A-Za-z0-9._-]+)/|/Users/([A-Za-z0-9._-]+)/|[A-Za-z]:\\Users\\([A-Za-z0-9._-]+)\\)"
)
SAFE_HOME_USERS = frozenset({
    "user", "username", "your-user", "your_user", "youruser", "example", "demo", "placeholder", "runner"
})

PRIVATE_IPV4_RE = re.compile(
    r"\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01])|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7]))\.\d{1,3}\.\d{1,3}\b"
)
STANDALONE_IPV4_RE = re.compile(r"(?<![A-Za-z0-9_.\-])(\d{1,3}(?:\.\d{1,3}){3})(?![A-Za-z0-9_.\-])")
VERSION_PREFIX_RE = re.compile(r"(?i)(?:\b(?:version|ver|release|tag)|[vV])\s*[:=]?\s*$")

EXAMPLE_IPV4_NETWORKS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
)


def _redact(raw: str, is_secret: bool) -> str:
    if is_secret:
        prefix = raw[:4] if len(raw) >= 8 else ""
        return f"{prefix}***[REDACTED]***" if prefix else "***[REDACTED]***"
    if len(raw) > 28:
        return f"{raw[:10]}...{raw[-6:]}"
    return raw


def _check_emails(line: str, line_no: int, path_str: str) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for match in EMAIL_RE.finditer(line):
        full = match.group(1)
        domain = match.group(2).lower()
        local = full.split("@", 1)[0].lower()
        next_char = line[match.end(1):match.end(1) + 1]
        if local == "git" and domain in SSH_GIT_HOSTS and next_char == ":":
            continue
        if domain in {"s.whatsapp.net", "g.us"}:
            continue
        if domain in SAFE_EMAIL_DOMAINS or any(domain.endswith(f".{safe}") for safe in SAFE_EMAIL_DOMAINS):
            continue
        issues.append({
            "file": path_str,
            "line": line_no,
            "rule": "personal_email",
            "snippet": _redact(full, is_secret=True),
        })
    return issues


def _check_home_paths(line: str, line_no: int, path_str: str) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for match in HOME_PATH_RE.finditer(line):
        username = match.group(1) or match.group(2) or match.group(3) or ""
        if username.lower() in SAFE_HOME_USERS:
            continue
        issues.append({
            "file": path_str,
            "line": line_no,
            "rule": "internal_home_path",
            "snippet": _redact(match.group(0), is_secret=False),
        })
    return issues


def _check_ipv4(line: str, line_no: int, path_str: str) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    seen_spans: set[tuple[int, int]] = set()

    for match in PRIVATE_IPV4_RE.finditer(line):
        candidate = match.group(0)
        try:
            ip = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if ip.version == 4:
            seen_spans.add(match.span())
            issues.append({
                "file": path_str,
                "line": line_no,
                "rule": "private_ipv4",
                "snippet": _redact(candidate, is_secret=True),
            })

    for match in STANDALONE_IPV4_RE.finditer(line):
        if match.span(1) in seen_spans:
            continue
        candidate = match.group(1)
        if VERSION_PREFIX_RE.search(line[:match.start(1)]):
            continue
        try:
            ip = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if any(ip in net for net in EXAMPLE_IPV4_NETWORKS):
            continue
        rule = "private_ipv4" if (ip.is_private or ip.is_reserved or ip.is_link_local or ip.is_multicast) else "public_ipv4"
        issues.append({
            "file": path_str,
            "line": line_no,
            "rule": rule,
            "snippet": _redact(candidate, is_secret=True),
        })

    return issues


def scan_file(path: Path) -> list[dict[str, Any]]:
    """Scan one file for forbidden extensions, large binaries, secrets, PII, and internal identifiers."""
    issues: list[dict[str, Any]] = []
    path_str = str(path)
    name = path.name
    name_lower = name.lower()
    suffix_lower = path.suffix.lower()

    if any(seg in FORBIDDEN_PATH_SEGMENTS for seg in path.parts):
        return [{"file": path_str, "line": None, "rule": "forbidden_path_segment", "snippet": name}]

    if name_lower == ".keep":
        return issues

    if name_lower == ".env" or (name_lower.startswith(".env.") and name_lower != ".env.example"):
        return [{"file": path_str, "line": None, "rule": "forbidden_env_file", "snippet": name}]

    if suffix_lower in FORBIDDEN_EXTENSIONS:
        return [{"file": path_str, "line": None, "rule": "forbidden_extension", "snippet": suffix_lower}]

    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        return [{"file": path_str, "line": None, "rule": "file_too_large", "snippet": f"{size} bytes > {MAX_FILE_BYTES}"}]

    is_image = suffix_lower in IMAGE_EXTENSIONS
    if is_image:
        parent_names = {part.lower() for part in path.parts[:-1]}
        if not (parent_names & ALLOWED_IMAGE_PARENTS):
            return [{"file": path_str, "line": None, "rule": "image_outside_assets_dir", "snippet": name}]
        if suffix_lower != ".svg":
            return issues

    with path.open("rb") as fh:
        head = fh.read(8192)
    if not is_image and b"\x00" in head:
        return [{"file": path_str, "line": None, "rule": "binary_file_blocked", "snippet": name}]

    text = path.read_text(encoding="utf-8", errors="replace")
    if suffix_lower == ".md":
        non_ws = len(re.sub(r"\s+", "", text))
        if non_ws < MIN_MARKDOWN_CHARS:
            issues.append({
                "file": path_str,
                "line": None,
                "rule": "trivial_markdown",
                "snippet": f"{non_ws} non-whitespace chars < {MIN_MARKDOWN_CHARS}",
            })

    for line_no, line in enumerate(text.splitlines(), start=1):
        for rule, pattern in SECRET_PATTERNS:
            for match in pattern.finditer(line):
                issues.append({
                    "file": path_str,
                    "line": line_no,
                    "rule": rule,
                    "snippet": _redact(match.group(0), is_secret=True),
                })
        for rule, pattern in INFRA_PATTERNS:
            for match in pattern.finditer(line):
                issues.append({
                    "file": path_str,
                    "line": line_no,
                    "rule": rule,
                    "snippet": _redact(match.group(0), is_secret=False),
                })
        for rule, pattern in PII_PATTERNS:
            for match in pattern.finditer(line):
                issues.append({
                    "file": path_str,
                    "line": line_no,
                    "rule": rule,
                    "snippet": _redact(match.group(0), is_secret=True),
                })
        issues.extend(_check_emails(line, line_no, path_str))
        issues.extend(_check_home_paths(line, line_no, path_str))
        issues.extend(_check_ipv4(line, line_no, path_str))

    return issues


def scan_paths(targets: list[str]) -> dict[str, Any]:
    """Scan files and directories and return a structured pass/fail report."""
    files: list[Path] = []
    issues: list[dict[str, Any]] = []

    for raw in targets:
        target = Path(raw)
        if not target.exists():
            issues.append({"file": raw, "line": None, "rule": "missing_path", "snippet": raw})
            continue
        if target.is_file():
            files.append(target)
        elif target.is_dir():
            for root, dirnames, filenames in os.walk(target):
                root_path = Path(root)
                for dirname in list(dirnames):
                    if dirname == "__pycache__":
                        dirnames.remove(dirname)
                        continue
                    if dirname == ".git":
                        dirnames.remove(dirname)
                        continue
                    if dirname in FORBIDDEN_PATH_SEGMENTS:
                        issues.append({
                            "file": str(root_path / dirname),
                            "line": None,
                            "rule": "forbidden_path_segment",
                            "snippet": dirname,
                        })
                        dirnames.remove(dirname)
                for filename in sorted(filenames):
                    files.append(root_path / filename)

    if not files and not issues:
        issues.append({"file": ",".join(targets), "line": None, "rule": "no_files_found", "snippet": "No files"})

    for file_path in files:
        issues.extend(scan_file(file_path))

    return {
        "passed": len(issues) == 0,
        "files_scanned": len(files),
        "violations_count": len(issues),
        "violations": issues,
    }
