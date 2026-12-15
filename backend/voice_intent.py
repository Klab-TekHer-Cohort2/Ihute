"""Shared Kinyarwanda conversational intent routing for voice turns."""

import re
import unicodedata

RETRY_PROMPT_RW = "Ntabwo numvise neza ikibazo cyanyu. Nyamuneka muvuge neza nyuma y'ijwi."
UNAVAILABLE_PROMPT_RW = "Serivisi y'ijwi ntiboneka ubu. Nyamuneka mwongere mugerageze mukanya."

CONVERSATIONAL_PROMPTS: dict[str, tuple[str, bool, str]] = {
    "goodbye": (
        "Murakoze guhamagara IHUTE! Mugire umunsi mwiza n'umusaruro mwiza!",
        True,
        "ihute_goodbye.wav",
    ),
    "thanks": (
        "Murakaza neza! Nishimiye kubafasha. Niba hari ikindi kibazo mwakibaza nyuma y'ijwi, cyangwa mugire umunsi mwiza!",
        False,
        "ihute_thanks.wav",
    ),
    "greeting": (
        "Muraho neza! Ikaze kuri IHUTE. Nyamuneka mubaze ikibazo cyanyu kijyanye n'ubuhinzi cyangwa indwara z'ibihingwa.",
        False,
        "ihute_greeting_reply.wav",
    ),
    "listen": (
        "Ndaguteze amatwi. Nyamuneka mubaze ikibazo cyanyu cy'ubuhinzi.",
        False,
        "ihute_listen.wav",
    ),
}

_QUESTION_OR_FARM_HINTS = {
    "iki", "gute", "ryari", "kuki", "he", "hehe", "angahe", "kangahe", "nde",
    "indwara", "ibigori", "ibishyimbo", "imyumbati", "ibirayi", "ibihingwa",
    "igihingwa", "ibibabi", "ikibabi", "imbuto", "ifumbire", "umuti", "imiti",
    "udukoko", "isuri", "ubutaka", "umuhinzi", "ubuhinzi", "umusaruro",
    "utuduma", "ibibara", "kurwara", "guhinga", "kugira", "nakora", "mbigenza",
    "mfite", "byanjye", "yanjye", "cyanjye", "zanjye",
}

_GOODBYE_PHRASES = {
    "murabeho", "turabeho", "bye", "goodbye", "nta kindi", "ntakindi",
    "nta kibazo", "ntakibazo", "oya murakoze", "murakoze murabeho",
    "byarangiye", "ndagiye",
}

_THANKS_PHRASES = {
    "murakoze", "murakoze cyane", "urakoze", "urakoze cyane",
    "mwakoze", "mwakoze cyane", "ndabashimiye", "turabashimiye",
    "imana ibahe umugisha", "asante", "thank you", "thanks",
}

_GREETING_PHRASES = {
    "muraho", "muraho neza", "mwaramutse", "mwiriwe", "amakuru",
    "bite", "yego muraho", "allo", "hello", "hi", "mumeze mute",
}


def normalize_kinyarwanda(text: str) -> str:
    """Normalize punctuation and whitespace for intent matching."""
    cleaned = unicodedata.normalize("NFKC", text).lower()
    cleaned = re.sub(r"[^\w\s']", " ", cleaned)
    return " ".join(cleaned.split())


def classify_conversational_turn(transcript: str) -> tuple[str, str, bool, str] | None:
    """Return (intent_key, reply_rw, end_call, sound_filename) or None for RAG."""
    normalized = normalize_kinyarwanda(transcript)
    if not normalized:
        return None

    words = normalized.split()
    if len(words) <= 6 and not any(word in _QUESTION_OR_FARM_HINTS for word in words):
        if normalized in _GOODBYE_PHRASES or any(
            phrase in normalized for phrase in ("murabeho", "nta kindi", "ntakindi", "byarangiye")
        ):
            text, end_call, filename = CONVERSATIONAL_PROMPTS["goodbye"]
            return ("goodbye", text, end_call, filename)
        if normalized in _THANKS_PHRASES or (
            any(word in {"murakoze", "urakoze", "mwakoze", "ndabashimiye"} for word in words)
            and len(words) <= 4
        ):
            text, end_call, filename = CONVERSATIONAL_PROMPTS["thanks"]
            return ("thanks", text, end_call, filename)
        if normalized in _GREETING_PHRASES or (
            any(word in {"muraho", "mwaramutse", "mwiriwe", "amakuru", "allo", "hello"} for word in words)
            and len(words) <= 3
        ):
            text, end_call, filename = CONVERSATIONAL_PROMPTS["greeting"]
            return ("greeting", text, end_call, filename)
        if normalized in {"oya", "no"}:
            text, end_call, filename = CONVERSATIONAL_PROMPTS["goodbye"]
            return ("goodbye", text, end_call, filename)
        if normalized in {"yego", "ok", "okay"}:
            text, end_call, filename = CONVERSATIONAL_PROMPTS["listen"]
            return ("listen", text, end_call, filename)

    return None
