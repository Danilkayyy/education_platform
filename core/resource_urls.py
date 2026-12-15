"""Validation for links supplied by equipment editors."""
from urllib.parse import urlsplit


def safe_resource_url(value):
    if not value or not isinstance(value, str):
        return ""
    value = value.strip()
    if not value or any(ord(char) < 32 or ord(char) == 127 for char in value) or chr(92) in value:
        return ""
    try:
        parts = urlsplit(value)
        if value.startswith('/') and not value.startswith('//') and not parts.netloc:
            return value
        if parts.scheme.lower() in {'http', 'https'} and parts.hostname and not parts.username and not parts.password:
            _ = parts.port  # Reject invalid port syntax.
            return value
    except ValueError:
        pass
    return ""
