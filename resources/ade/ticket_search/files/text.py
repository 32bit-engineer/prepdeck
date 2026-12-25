import unicodedata


def fold(text: str) -> str:
    """Lower case and without accents, so that "José" and "jose" are the same."""
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)).lower()
