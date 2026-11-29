import re
import unicodedata

ILLEGAL_FS_CHARS = re.compile(r'[/\\:*?"<>|]+')
EXTRA_WHITESPACE = re.compile(r'\s+')

def sanitize_filename(name: str, max_length: int = 120) -> str:
    """Sanitize string for safe use in file/folder names across Mac/Linux/Windows.

    Preserves IAST Roman diacritics and Devanagari.
    """
    if not name:
        return "untitled"
    name = unicodedata.normalize("NFC", name)
    name = ILLEGAL_FS_CHARS.sub("_", name)
    name = EXTRA_WHITESPACE.sub(" ", name).strip(". ")
    if len(name) > max_length:
        name = name[:max_length].rstrip(". _")
    return name or "untitled"
