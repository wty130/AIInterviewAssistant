import re
from datetime import datetime, timezone

_UNSAFE_FILE_NAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def safe_file_name(file_name: str, default: str) -> str:
    """Replace characters that are invalid in file names on Windows or POSIX."""
    return _UNSAFE_FILE_NAME_CHARS.sub("_", file_name).strip() or default
