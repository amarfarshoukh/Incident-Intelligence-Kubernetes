# casualty_extraction_fr.py

import re
import unicodedata


# =========================================
# NORMALIZATION
# =========================================

def normalize_french(text: str) -> str:

    if not text:
        return ""

    text = text.lower()

    text = unicodedata.normalize("NFKD", text)
    text = "".join(
        c for c in text
        if not unicodedata.combining(c)
    )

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
    r"aucun mort",
    r"aucune victime",
    r"sans victime",
    r"aucune perte humaine",
]

NEG_INJURED_PATTERNS = [
    r"pas de blesses",
    r"aucun blesse",
    r"sans blesses",
]

NEG_MISSING_PATTERNS = [
    r"aucun disparu",
    r"aucune personne disparue",
]


# =========================================
# EPIDEMIC CONTEXT
# =========================================

EPIDEMIC_WORDS = [
    "covid",
    "coronavirus",
    "virus",
    "pandemie",
    "epidemie",
    "cholera",
    "foyer epidemique",
]

REPORTAGE_WORDS_FR = [
    "historique",
    "archive",
    "documentaire",
    "pendant la guerre",
    "il y a des annees",
]
# =========================================
# MAIN EXTRACTION
# =========================================

def extract_structured_casualties_fr(text: str) -> list[str]:

    norm = normalize_french(text)

    if not norm:
        return []
    REPORTAGE_WORDS_FR = [
        "historique",
        "archive",
        "documentaire",
        "pendant la guerre",
        "il y a des annees",
    ]

    if any(w in norm for w in REPORTAGE_WORDS_FR):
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

            r"(\d+)\s*(?:personnes|civils|enfants|femmes)?\s*(?:morts|tues)",

            r"(\d+)\s*(?:deces|victimes|martyrs|martyrises)",

            r"(\d+)\s*martyrs",

            r"bilan .*? (\d+)\s*morts",

            r"(\d+)\s*personnes tuees",

            r"(\d+)\s*confirmes morts",
        ]

        for p in killed_numeric_patterns:
            for m in re.finditer(p, norm):

                value = int(m.group(1))

                if epidemic_context:

                    if re.search(
                        r"(total|cumulatif|nombre total|atteint|hausse a)",
                        norm
                    ):
                        continue

                _add_or_update(result, "killed", value)

    # =====================================
    # INJURED NUMERIC
    # =====================================

    if not injured_negated:

        injured_numeric_patterns = [

            r"(\d+)\s*(?:personnes|civils|enfants|femmes)?\s*(?:blesses|blesse)",

            r"(\d+)\s*personnes blessees",

            r"(\d+)\s*hospitalises",

            r"(\d+)\s*blessures",
        ]

        for p in injured_numeric_patterns:
            for m in re.finditer(p, norm):

                value = int(m.group(1))

                if epidemic_context:

                    if re.search(
                        r"(total|cumulatif|nombre total|atteint|hausse a)",
                        norm
                    ):
                        continue

                _add_or_update(result, "injured", value)

    # =====================================
    # MISSING NUMERIC
    # =====================================

    if not missing_negated:

        missing_numeric_patterns = [

            r"(\d+)\s*(?:personnes|civils|enfants|femmes|hommes)?\s*disparus",

            r"(\d+)\s*personnes disparues",

            r"(\d+)\s*portes disparus",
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

            r"une personne tuee",

            r"un civil tue",

            r"un enfant tue",

            r"une femme tuee",

            r"personne retrouvee morte",

            r"mort confirme",
            r"est mort",
            r"\bmartyr\b",
            r"\bmartyrise\b",
        
        ]

        killed_plural = [

            r"personnes tuees",

            r"civils tues",

            r"enfants tues",

            r"femmes tuees",

            r"victimes confirmees",

            r"plusieurs morts",

            r"perte de vies",
            r"ont ete tues",
            r"\bmartyrs\b",
            r"\bmartyrises\b",
                
                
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

            r"une personne blessee",

            r"un civil blesse",

            r"un enfant blesse",

            r"une femme blessee",

            r"blesse grave",

            r"hospitalise",
            r"blessure",
        ]

        injured_plural = [

            r"personnes blessees",

            r"civils blesses",

            r"enfants blesses",

            r"femmes blessees",

            r"plusieurs blesses",

            r"blessures graves",

            r"blessures legeres",
            r"blessures",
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

            r"personne disparue",

            r"enfant disparu",

            r"femme disparue",

            r"homme disparu",
        ]

        missing_plural = [

            r"personnes disparues",

            r"civils disparus",

            r"enfants disparus",

            r"portes disparus",

            r"personnes introuvables",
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