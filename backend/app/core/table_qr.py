import re
import secrets


def generate_table_qr_token() -> str:
    return secrets.token_urlsafe(32)


def valid_table_qr_token(value: object) -> bool:
    return (
        isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", value) is not None
    )
