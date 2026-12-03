"""Lightweight, dependency-free language tagging based on Unicode script.

Speech engines write Hindi in Devanagari and English in Latin script, so the
script of each word is a reliable signal for mixed Hindi-English (Hinglish)
transcripts. Romanised Hindi ("kya haal hai") is counted as Latin/English;
when the Deepgram engine is used, its per-word language tags are stored instead.
"""

# (start, end, language code) for the Indian scripts we care about
_SCRIPT_RANGES = [
    (0x0900, 0x097F, "hi"),  # Devanagari (Hindi, Marathi, Nepali...) -> tagged as Hindi
    (0x0980, 0x09FF, "bn"),  # Bengali
    (0x0A00, 0x0A7F, "pa"),  # Gurmukhi
    (0x0A80, 0x0AFF, "gu"),  # Gujarati
    (0x0B80, 0x0BFF, "ta"),  # Tamil
    (0x0C00, 0x0C7F, "te"),  # Telugu
    (0x0C80, 0x0CFF, "kn"),  # Kannada
    (0x0D00, 0x0D7F, "ml"),  # Malayalam
    (0x0600, 0x06FF, "ur"),  # Arabic script (Urdu)
]

LANGUAGE_NAMES = {
    "en": "English", "hi": "Hindi", "bn": "Bengali", "pa": "Punjabi", "gu": "Gujarati",
    "ta": "Tamil", "te": "Telugu", "kn": "Kannada", "ml": "Malayalam", "ur": "Urdu",
    "mr": "Marathi",
}


def _char_language(ch: str) -> str | None:
    cp = ord(ch)
    if ("a" <= ch.lower() <= "z"):
        return "en"
    for start, end, code in _SCRIPT_RANGES:
        if start <= cp <= end:
            return code
    return None


def detect_languages(text: str) -> list[str]:
    """Return language codes present in `text`, most frequent first (by word count)."""
    counts: dict[str, int] = {}
    for word in text.split():
        for ch in word:
            lang = _char_language(ch)
            if lang:
                counts[lang] = counts.get(lang, 0) + 1
                break
    return [lang for lang, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def normalise_codes(codes: str | list[str] | None) -> list[str]:
    """Clean a user/engine supplied list like 'hi-IN, en' -> ['hi', 'en']."""
    if not codes:
        return []
    if isinstance(codes, str):
        codes = codes.split(",")
    out: list[str] = []
    for c in codes:
        c = c.strip().lower().split("-")[0]
        if c.isalpha() and 2 <= len(c) <= 3 and c not in out:
            out.append(c)
    return out


def word_count(text: str) -> int:
    return len(text.split())


def auto_title(text: str, max_words: int = 7) -> str:
    words = text.split()
    title = " ".join(words[:max_words])
    if len(words) > max_words:
        title += "…"
    return title[:200] or "Untitled transcription"
