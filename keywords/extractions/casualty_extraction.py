import re

RE_DIACRITICS = re.compile("[\u0610-\u061A\u064B-\u065F\u06D6-\u06ED]+")

def normalize_arabic(text: str) -> str:
    if not text:
        return ""
    text = RE_DIACRITICS.sub("", text)
    text = text.replace("\u0640", "")
    text = re.sub(r"[إأٱآا]", "ا", text)
    text = re.sub(r"[ؤ]", "و", text)
    text = re.sub(r"[ئ]", "ي", text)
    text = text.replace("ة", "ه")
    text = re.sub(r"[يى]", "ي", text)
    text = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    ARABIC_DIGITS = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩",
    "0123456789"
)

    text = text.translate(ARABIC_DIGITS)
    text = text.replace("/", " / ")
    text = text.replace("،", " , ")
    text = text.replace("الحصيله", " حصيله ")
    text = re.sub(r"و(\d)", r" و \1", text)
    # =====================================
    # ARABIC NUMBER WORD NORMALIZATION
    # =====================================

    AR_NUMBERS = {

        # 1
        "واحد": "1",
        "واحده": "1",
        "احد": "1",
        "احدى": "1",

        # 2
        "اثنان": "2",
        "اثنين": "2",
        "اثنتان": "2",
        "اثنتين": "2",
        "اثنانِ": "2",
        "اثنينِ": "2",
        "شخصين": "2",
        "شخصان": "2",
        "قتيلين": "2 قتيل",
        "قتيلان": "2 قتيل",

        "شهيدين": "2 شهيد",
        "شهيدان": "2 شهيد",

        "جريحين": "2 جريح",
        "جريحان": "2 جريح",

        # 3
        "ثلاثه": "3",
        "ثلاث": "3",

        # 4
        "اربعه": "4",
        "اربعه": "4",
        "اربع": "4",

        # 5
        "خمسه": "5",
        "خمسه": "5",
        "خمس": "5",

        # 6
        "سته": "6",
        "ست": "6",

        # 7
        "سبعه": "7",
        "سبع": "7",

        # 8
        "ثمانيه": "8",
        "ثمان": "8",

        # 9
        "تسعه": "9",
        "تسع": "9",

        # 10
        "عشره": "10",
        "عشر": "10",

        # 11
        "احد عشر": "11",
        "احدى عشره": "11",

        # 12
        "اثنا عشر": "12",
        "اثني عشر": "12",

        # 13
        "ثلاثه عشر": "13",

        # 14
        "اربعه عشر": "14",

        # 15
        "خمسه عشر": "15",

        # 16
        "سته عشر": "16",

        # 17
        "سبعه عشر": "17",

        # 18
        "ثمانيه عشر": "18",

        # 19
        "تسعه عشر": "19",

        # 20
        "عشرون": "20",
        "عشرين": "20",

        # dozens
        "ثلاثون": "30",
        "ثلاثين": "30",

        "اربعون": "40",
        "اربعين": "40",

        "خمسون": "50",
        "خمسين": "50",

        "ستون": "60",
        "ستين": "60",

        "سبعون": "70",
        "سبعين": "70",

        "ثمانون": "80",
        "ثمانين": "80",

        "تسعون": "90",
        "تسعين": "90",

        # 100
        "مئه": "100",
        "مائه": "100",
    }

    # replace longest first
    for word in sorted(AR_NUMBERS.keys(), key=len, reverse=True):
        text = re.sub(
            rf"\b{re.escape(word)}\b",
            AR_NUMBERS[word],
            text
        )
    # =====================================
    # TELEGRAM ABBREVIATION EXPANSION
    # =====================================

    ABBREVIATIONS = {
        "شهـ": "شهيد",
        "جرحـ": "جرحى",
        "مصـ": "مصاب",
        "اصـ": "اصابه",
        "اصابـ": "اصابات",
        "مفقـ": "مفقود",
        "شهـد": "شهداء",
        "مصـاب": "مصاب",
        "جريحـ": "جريح",
        "ضحيـ": "ضحيه",
        "الشهـ": "الشهيد",
        "شه...": "شهيد",
        "استشهـ": "استشهد",
    }

    for short, full in ABBREVIATIONS.items():
        text = text.replace(short, full)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _add_or_update(result: dict, key: str, value):
    """
    Keeps strongest value:
    - numeric beats many only if numeric is larger logic-relevant
    - many beats 1
    """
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


NEG_KILLED_PATTERNS = [
    r"دون\s+وقوع\s+قتلى",
    r"دون\s+قتلى",
    r"من\s+دون\s+قتلى",
    r"لا\s+قتلى",
    r"لم\s+يسجل\s+قتلى",
    r"لم\s+يسجل\s+سقوط\s+قتلى",
    r"نفي\s+سقوط\s+قتلى",
    r"دون\s+سقوط\s+ضحايا",
    r"لا\s+ضحايا",
    r"نفي\s+سقوط\s+ضحايا",
]

NEG_INJURED_PATTERNS = [
    r"دون\s+اصابات",
    r"من\s+دون\s+اصابات",
    r"لا\s+اصابات",
    r"لم\s+تسجل\s+اصابات",
    r"لم\s+يسجل\s+اصابات",
    r"نفي\s+وقوع\s+اصابات",
    r"دون\s+وقوع\s+اصابات",
]

NEG_MISSING_PATTERNS = [
    r"دون\s+مفقودين",
    r"لا\s+مفقودين",
    r"لم\s+يسجل\s+مفقودين",
    r"نفي\s+وجود\s+مفقودين",
]


def extract_structured_casualties(text: str) -> list[str]:
    """
    Returns TEXT[] compatible list:
    ["killed 1"], ["injured 7"], ["missing many"], etc.
    """
    norm = normalize_arabic(text)
    if not norm:
        return []

    result = {}

    killed_negated = _has_any(norm, NEG_KILLED_PATTERNS)
    injured_negated = _has_any(norm, NEG_INJURED_PATTERNS)
    missing_negated = _has_any(norm, NEG_MISSING_PATTERNS)

    # =========================
    # 1. NUMERIC KILLED CASES
    # =========================
    if not killed_negated:
        killed_numeric_patterns = [
            r"(\d+)\s*(?:قتيل|قتيلا|قتلي|شهيد|شهداء|شه|ضحيه|ضحايا|وفاه|وفيات)",
            r"مقتل\s+(\d+)\s*(?:شخص|اشخاص|مدني|مدنيين|طفل|اطفال|امراه|نساء)?",
            r"استشهاد\s+(\d+)\s*(?:شخص|اشخاص|مدني|مدنيين|طفل|اطفال|امراه|نساء)?",
            r"سقوط\s+(\d+)\s*(?:قتيل|قتلي|شهيد|شهداء|شه|ضحيه|ضحايا)",
            r"(\d+)\s*ضحيه",
            r"وفاه\s+(\d+)",
            r"توفي\s+(\d+)",
        ]

        for p in killed_numeric_patterns:
            for m in re.finditer(p, norm):
                _add_or_update(result, "killed", int(m.group(1)))

    # =========================
    # 2. NUMERIC INJURED CASES
    # =========================
    if not injured_negated:
        injured_numeric_patterns = [
            r"(\d+)\s*(?:جريح|جريحا|جرحي|مصابا|مصاب|مصابون|مصابين|اصابه|اصابات)",
            r"اصابه\s+(\d+)\s*(?:شخص|اشخاص|مدني|مدنيين|طفل|اطفال|امراه|نساء)?",
            r"سقوط\s+(\d+)\s*(?:جريح|جرحي|مصاب|مصابين|اصابه|اصابات)",
            r"اصيب\s+(\d+)",
        ]

        for p in injured_numeric_patterns:
            for m in re.finditer(p, norm):
                _add_or_update(result, "injured", int(m.group(1)))

    # =========================
    # 3. NUMERIC MISSING CASES
    # =========================
    if not missing_negated:
        missing_numeric_patterns = [
            r"(\d+)\s*(?:مفقود|مفقودين|مفقوده|مفقودات)",
            r"فقدان\s+(\d+)\s*(?:شخص|اشخاص)?",
            r"اختفاء\s+(\d+)\s*(?:شخص|اشخاص)?",
            r"بلاغ\s+فقدان\s+(\d+)\s*(?:شخص|اشخاص)?",
        ]

        for p in missing_numeric_patterns:
            for m in re.finditer(p, norm):
                _add_or_update(result, "missing", int(m.group(1)))

    # =========================
    # 4. SINGULAR / PLURAL KILLED
    # =========================
    if not killed_negated and "killed" not in result:
        killed_singular = [  
            r"\bقتيل\b",
            r"\bشهيد\b",
             r"\bاستشهاد\b",
            r"\bوفاه\b",
            r"\bضحيه\b",
            r"\bمقتل\b",
            r"\bقتل\b",
            r"مقتل\s+شخص",
            r"مقتل\s+مدني",
            r"مقتل\s+طفل",
            r"مقتل\s+امراه",
            r"\bفارق\s+الحياه\b",
            r"\bتوفي\b",
            r"\bلفظ\s+انفاسه\b",
            r"\bقضى\b",
            r"\bقضى\s+نحبه\b",
            r"متاثرا\s+بجراحه",
            r"\bاستشهد\b",
            r"لقي\s+مصرعه",
            r"ارتقاء\s+شهيد",
            r"ارتقاء\s+الشهيد",
            r"ارتقاء\s+ضحيه",
        ]

        killed_plural = [
            r"\bقتلى\b",
            r"\bشهداء\b",
            r"\bشه\b",
            r"\bوفيات\b",
            r"مقتل\s+اشخاص",
            r"مقتل\s+مدنيين",
            r"مقتل\s+اطفال",
            r"مقتل\s+نساء",
            r"سقوط\s+قتلى",
            r"سقوط\s+ضحايا",
            r"\bضحايا\b",
            r"\bقتلي\b",
            r"\bشهدا\b",
            r"لقوا\s+مصرعهم",
            r"عدد\s+من\s+الضحايا",
            r"عدد\s+من\s+القتلى",
            r"عدد\s+من\s+الشهداء",
            r"ارتقاء\s+شهداء",
            r"ارتقاء\s+ضحايا",
        ]

        if _has_any(norm, killed_singular):
            _add_or_update(result, "killed", 1)
        elif _has_any(norm, killed_plural):
            _add_or_update(result, "killed", "many")

    # =========================
    # 5. SINGULAR / PLURAL INJURED
    # =========================
    if not injured_negated and "injured" not in result:
        injured_singular = [
            r"\bجريح\b",
            r"\bمصاب\b",
            r"\bاصابه\b",
            r"اصابه\s+شخص",
            r"اصابه\s+مدني",
            r"اصابه\s+طفل",
            r"اصابه\s+امراه",
            r"\bاصيب\b",
            r"\bتعرض\s+لاصابه\b",
            r"اصيب\s+بجروح",
        ]

        injured_plural = [
            r"\bجرحي\b",
            r"\bمصابون\b",
            r"\bمصابين\b",
            r"\bاصابات\b",
            r"اصابات\s+حرجه",
            r"اصابات\s+بالغه",
            r"اصابات\s+طفيفه",
            r"اصابه\s+اشخاص",
            r"اصابه\s+مدنيين",
            r"اصابه\s+اطفال",
            r"اصابه\s+نساء",
            r"\bاصيبوا\b",
            r"\bمصابون\s+بجروح\b",
            r"\bجرحي\s+بجروح\b",
            r"عدد\s+من\s+الجرحي",
            r"عدد\s+من\s+المصابين",
            r"العشرات\s+من\s+المصابين",
        ]

        if _has_any(norm, injured_singular):
            _add_or_update(result, "injured", 1)
        elif _has_any(norm, injured_plural):
            _add_or_update(result, "injured", "many")

    # =========================
    # 6. SINGULAR / PLURAL MISSING
    # =========================
    if not missing_negated and "missing" not in result:
        missing_singular = [
            r"\bمفقود\b",
            r"\bمفقوده\b",
            r"\bاختفى\b",
            r"\bاختفاء\b",
            r"\bفقدان\b",
            r"حاله\s+فقدان",
            r"بلاغ\s+فقدان",
        ]

        missing_plural = [
            r"\bمفقودين\b",
            r"\bمفقودات\b",
            r"عدد\s+من\s+المفقودين",
        ]

        if _has_any(norm, missing_singular):
            _add_or_update(result, "missing", 1)
        elif _has_any(norm, missing_plural):
            _add_or_update(result, "missing", "many")

    # =========================
    # 7. RETURN SAME FORMAT AS OLD CODE
    # =========================
    output = []

    for key in ["killed", "injured", "missing"]:
        if key in result:
            output.append(f"{key} {result[key]}")

    return output