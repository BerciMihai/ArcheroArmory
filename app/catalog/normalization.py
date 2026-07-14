import re
import unicodedata


_QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "`": "'", "´": "'"})


def normalize_name(value: str) -> str:
    """Normalize for exact matching without introducing fuzzy merges."""
    value = normalize_display_name(value).casefold()
    value = re.sub(r"[\"'.,:;!?·•]+", "", value)
    return re.sub(r"\s+", " ", value).strip()


def normalize_display_name(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).translate(_QUOTES)
    return re.sub(r"\s+", " ", value.strip())
