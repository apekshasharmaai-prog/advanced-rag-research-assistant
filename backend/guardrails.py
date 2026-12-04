"""Lightweight, dependency-free guardrails for PaperLens.

Input  : length limits, prompt-injection heuristics.
Source : SSRF-safe URL validation (blocks private/loopback/link-local/metadata IPs).
Upload : extension allow-list and size limit.
Output : redaction of API keys / secrets and common PII.
"""
from __future__ import annotations

import ipaddress
import re
import socket
from pathlib import Path
from urllib.parse import urlparse

MAX_QUERY_CHARS = 2000
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md", ".markdown"}


class GuardrailViolation(ValueError):
    """Raised when an input fails a guardrail. Message is safe to show to the user."""


_INJECTION_PATTERNS = [
    r"ignore (all |any |the )?(previous|prior|above) (instructions|prompts?|rules)",
    r"disregard (all |any |the )?(previous|prior|above|system)",
    r"(reveal|print|show|repeat) (your |the )?(system|hidden|developer) (prompt|instructions|message)",
    r"you are now (in )?(developer|dan|jailbreak) mode",
    r"override (your|the) (safety|system) (rules|instructions|prompt)",
]
_INJECTION_RE = re.compile("|".join(_INJECTION_PATTERNS), re.IGNORECASE)

_SECRET_PATTERNS = [
    (re.compile(r"sk-[A-Za-z0-9_\-]{20,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"tvly-[A-Za-z0-9_\-]{16,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{20,}"), "[REDACTED_TOKEN]"),
]
_PII_PATTERNS = [
    (re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"\b(?:\d[ -]?){13,16}\b"), "[REDACTED_CARD]"),
]


def validate_user_query(text: str) -> str:
    text = (text or "").strip()
    if not text:
        raise GuardrailViolation("Please enter a question.")
    if len(text) > MAX_QUERY_CHARS:
        raise GuardrailViolation(f"Question is too long (max {MAX_QUERY_CHARS} characters).")
    if _INJECTION_RE.search(text):
        raise GuardrailViolation("That message looks like a prompt-injection attempt, so it was blocked.")
    return text


def _is_public_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return not (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved
                or addr.is_multicast or addr.is_unspecified)


def validate_source_url(url: str, resolve: bool = True) -> str:
    """Allow only public http(s) URLs. Blocks SSRF to localhost, VPC and cloud metadata."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https"):
        raise GuardrailViolation("Only http(s) URLs are allowed.")
    host = parsed.hostname
    if not host:
        raise GuardrailViolation("URL has no host.")
    if parsed.username or parsed.password:
        raise GuardrailViolation("URLs with embedded credentials are not allowed.")
    try:
        literal = ipaddress.ip_address(host)
        ips = [str(literal)]
    except ValueError:
        if host.lower() in ("localhost",) or host.lower().endswith((".local", ".internal")):
            raise GuardrailViolation("Internal hostnames are not allowed.")
        ips = []
        if resolve:
            try:
                ips = sorted({i[4][0] for i in socket.getaddrinfo(host, None)})
            except socket.gaierror:
                raise GuardrailViolation("Could not resolve that host.")
    for ip in ips:
        if not _is_public_ip(ip):
            raise GuardrailViolation("URLs pointing to private or internal addresses are not allowed.")
    return url.strip()


def validate_upload(filename: str, size_bytes: int) -> None:
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise GuardrailViolation(f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}.")
    if size_bytes > MAX_UPLOAD_BYTES:
        raise GuardrailViolation(f"File too large (max {MAX_UPLOAD_BYTES // (1024 * 1024)} MB).")
    if size_bytes <= 0:
        raise GuardrailViolation("File is empty.")


def sanitize_output(text: str) -> str:
    """Redact secrets and common PII from model output."""
    for pat, repl in _SECRET_PATTERNS + _PII_PATTERNS:
        text = pat.sub(repl, text or "")
    return text
