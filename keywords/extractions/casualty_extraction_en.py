# casualty_extraction_en.py

import re


# =========================================
# NORMALIZATION
# =========================================

def normalize_english(text: str) -> str:

    if not text:
        return ""

    text = text.lower()

    text = re.sub(r"[,\.;:\(\)\[\]\{\}!?\-_/]", " ", text)

    text = re.sub(r"\s+", " ", text).strip()

    return text


# =========================================
# HELPERS
# =========================================

def _add_or_update(result: dict, key: str, value):

    if value == 0:
        return

    if key not in result:
        result[key] = value
        return

    old = result[key]

    if old == "many":
        return

    if value == "many":
        result[key] = "many"
        return

    try:
        result[key] = max(int(old), int(value))
    except Exception:
        result[key] = value


def _has_any(text: str, patterns: list[str]) -> bool:
    return any(re.search(p, text) for p in patterns)


# =========================================
# NEGATIONS
# =========================================

NEG_KILLED_PATTERNS = [
    r"no deaths",
    r"no fatalities",
    r"no casualties",
    r"without casualties",
    r"no one killed",
]

NEG_INJURED_PATTERNS = [
    r"no injuries",
    r"without injuries",
    r"no one injured",
]

NEG_MISSING_PATTERNS = [
    r"no missing persons",
    r"no missing people",
]


# =========================================
# EPIDEMIC CONTEXT
# =========================================

EPIDEMIC_WORDS = [
    "covid",
    "coronavirus",
    "virus",
    "pandemic",
    "epidemic",
    "cholera",
    "outbreak",
]

# =========================================
# MAIN EXTRACTION
# =========================================

def extract_structured_casualties_en(text: str) -> list[str]:


    norm = normalize_english(text)

    if not norm:
        return []

    # =====================================
    # REPORTAGE / HISTORICAL FILTER
    # =====================================

    REPORTAGE_WORDS_EN = [
        "historical",
        "archive",
        "documentary",
        "during the war",
        "years ago",
        "in history",
    ]

    if any(w in norm for w in REPORTAGE_WORDS_EN):
        return []

    result = {}

    epidemic_context = any(w in norm for w in EPIDEMIC_WORDS)

    killed_negated = _has_any(norm, NEG_KILLED_PATTERNS)
    injured_negated = _has_any(norm, NEG_INJURED_PATTERNS)
    missing_negated = _has_any(norm, NEG_MISSING_PATTERNS)

    # =====================================
    # KILLED NUMERIC
    # =====================================

    if not killed_negated:

        killed_numeric_patterns = [

            r"(\d+)\s*(?:people|civilians|children|women)?\s*(?:killed|dead)",

            r"(\d+)\s*(?:fatalities|deaths|martyrs)",

            r"(\d+)\s*martyrs",

            r"death toll (?:reaches|hits|at)?\s*(\d+)",

            r"(\d+)\s*confirmed dead",

            r"(\d+)\s*people died",
        ]

        for p in killed_numeric_patterns:
            for m in re.finditer(p, norm):

                value = int(m.group(1))

                if epidemic_context:

                    if re.search(
                        r"(total|cumulative|overall|reaches|rose to|increased to)",
                        norm
                    ):
                        continue

                _add_or_update(result, "killed", value)

    # =====================================
    # INJURED NUMERIC
    # =====================================

    if not injured_negated:

        injured_numeric_patterns = [

            r"(\d+)\s*(?:people|civilians|children|women)?\s*(?:injured|wounded)",

            r"(\d+)\s*people injured",

            r"(\d+)\s*hospitalized",

            r"(\d+)\s*suffered injuries",

            r"(\d+)\s*injuries",
        ]

        for p in injured_numeric_patterns:
            for m in re.finditer(p, norm):

                value = int(m.group(1))

                if epidemic_context:

                    if re.search(
                        r"(total|cumulative|overall|reaches|rose to|increased to)",
                        norm
                    ):
                        continue

                _add_or_update(result, "injured", value)

    # =====================================
    # MISSING NUMERIC
    # =====================================

    if not missing_negated:

        missing_numeric_patterns = [

            r"(\d+)\s*(?:people|persons|children|women|men)?\s*missing",

            r"(\d+)\s*(?:people|persons)?\s*disappeared",

            r"(\d+)\s*missing persons",
        ]

        for p in missing_numeric_patterns:
            for m in re.finditer(p, norm):

                value = int(m.group(1))

                _add_or_update(result, "missing", value)

    # =====================================
    # SINGULAR / PLURAL KILLED
    # =====================================

    if not killed_negated and "killed" not in result:

        killed_singular = [

            r"one person killed",
            r"one civilian killed",
            r"one child killed",
            r"one woman killed",

            r"person found dead",
            r"civilian found dead",

            r"confirmed dead",
            r"was killed",
            r"\bmartyr\b",
        ]

        killed_plural = [

            r"people killed",
            r"civilians killed",
            r"children killed",
            r"women killed",

            r"confirmed fatalities",

            r"multiple deaths",

            r"loss of life",
            r"were killed",
            r"\bmartyrs\b",
        ]

        if _has_any(norm, killed_singular):
            _add_or_update(result, "killed", 1)

        elif _has_any(norm, killed_plural):
            _add_or_update(result, "killed", "many")

    # =====================================
    # SINGULAR / PLURAL INJURED
    # =====================================

    if not injured_negated and "injured" not in result:

        injured_singular = [

            r"one person injured",
            r"one civilian injured",
            r"one child injured",
            r"one woman injured",

            r"person wounded",
            r"civilian wounded",

            r"seriously injured",
            
        ]

        injured_plural = [

            r"people injured",
            r"civilians injured",
            r"children injured",
            r"women injured",

            r"multiple injuries",

            r"several injured",

            r"critical injuries",

            r"minor injuries",
            
        ]

        if _has_any(norm, injured_singular):
            _add_or_update(result, "injured", 1)

        elif _has_any(norm, injured_plural):
            _add_or_update(result, "injured", "many")

    # =====================================
    # SINGULAR / PLURAL MISSING
    # =====================================

    if not missing_negated and "missing" not in result:

        missing_singular = [

            r"missing person",

            r"missing child",

            r"missing woman",

            r"missing man",

            r"person disappeared",
            
            r"man disappeared",
            
            r"woman disappeared",
            
            r"child disappeared",
        ]

        missing_plural = [

            r"missing persons",

            r"missing people",

            r"missing children",

            r"people went missing",

            r"unaccounted for",
        ]

        if _has_any(norm, missing_singular):
            _add_or_update(result, "missing", 1)

        elif _has_any(norm, missing_plural):
            _add_or_update(result, "missing", "many")

    # =====================================
    # OUTPUT
    # =====================================

    output = []

    for key in ["killed", "injured", "missing"]:

        if key in result:
            output.append(f"{key} {result[key]}")

    return output