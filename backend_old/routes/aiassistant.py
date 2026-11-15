# routes/aiassistant.py

from flask import Blueprint, request, jsonify, Response
from sqlalchemy import text
from config import db

import os
import re
import json
import pickle
import joblib
import threading
import requests
import numpy as np
import pandas as pd
from functools import lru_cache
from sentence_transformers import SentenceTransformer
from datetime import datetime, timedelta


aiassistant_bp = Blueprint("aiassistant", __name__)

# =====================================================
# CONFIG
# =====================================================

PROJECT_DIR = os.getenv(
    "FYP_PROJECT_DIR",
    r"/app/data/FYP-Operational-Intelligence"
)

DB_TABLE = os.getenv("AI_ASSISTANT_DB_TABLE", "unified_incidents_dataset")

LAYER2_MODEL_PATH = os.path.join(PROJECT_DIR, "layer2", "incident_classifier_layer2.pkl")
LAYER15_MODEL_PATH = os.path.join(
    PROJECT_DIR,
    "layer1.5",
    "incident_classifier_layer15.pkl"
)

LAYER15_THRESHOLD = 0.65
LAYER6_MODEL_PATH = os.path.join(PROJECT_DIR, "layer6", "operational_threat_model_V2.pkl")
LAYER11_MODEL_DIR = os.path.join(PROJECT_DIR, "layer11", "layer11_multilingual_semantic_model")
LAYER12_INDEX_DIR = os.path.join(PROJECT_DIR, "layer12", "assistant_index")

INCIDENT_INDEX_FILE = os.path.join(LAYER12_INDEX_DIR, "incident_search_index.pkl")
EVENTS_FILE = os.path.join(LAYER12_INDEX_DIR, "events_repository.pkl")
REPORTS_FILE = os.path.join(LAYER12_INDEX_DIR, "multilingual_reports.pkl")
SEMANTIC_EMBEDDINGS_FILE = os.path.join(
    LAYER12_INDEX_DIR, "layer12_semantic_incident_embeddings.npy"
)

LAYER8_KB_FILE = os.path.join(PROJECT_DIR, "layer8", "geojson_knowledge_base_v2.pkl")
if not os.path.exists(LAYER8_KB_FILE):
    LAYER8_KB_FILE = os.path.join(PROJECT_DIR, "layer8", "geojson_knowledge_base.pkl")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/generate")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:4b")

TOP_K = 10
DISPLAY_TOP_K = 3
TEXT_PREVIEW_LIMIT = 120
MAX_CONTEXT_MESSAGES = 8

# BUG FIX #1: Use a proper lock for CONVERSATION_CONTEXT to prevent race conditions
# under concurrent requests from different users.
_context_lock = threading.Lock()
CONVERSATION_CONTEXT = {}

# Lazy singleton resources
_resource_lock = threading.Lock()
_resources_loaded = False
_layer8_lock = threading.Lock()
_layer8_loaded = False
_layer15_lock = threading.Lock()

layer2_model = None
layer6_model = None
semantic_model = None
layer15_model = None
_layer15_loaded = False
incident_embeddings = None
incidents_df = None
incidents_location_canonical = None
knowledge_base = {}
alias_dictionary = {}


# =====================================================
# GENERAL HELPERS
# =====================================================

def ensure_layer8_loaded():
    """BUG FIX #2: Added proper double-checked locking so layer8 is loaded
    exactly once even under concurrent requests."""
    global _layer8_loaded, knowledge_base, alias_dictionary

    if _layer8_loaded:
        return

    with _layer8_lock:
        if _layer8_loaded:
            return

        kb = safe_load_pickle(LAYER8_KB_FILE)
        knowledge_base = kb.get("knowledge_base", {})
        alias_dictionary = kb.get("alias_dictionary", {})
        _layer8_loaded = True


def clean_text(value):
    """BUG FIX #3: Guard against non-string iterables that could pass isinstance
    checks but break str() conversion in unexpected ways."""
    if value is None:
        return ""
    if isinstance(value, (list, dict, set)):
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        # pd.isna raises on some objects; treat those as non-null
        pass
    value = str(value).strip()
    if value.lower() in ("", "nan", "none", "null"):
        return ""
    return " ".join(value.split())


def normalize_key(value):
    value = clean_text(value).lower()
    value = (
        value.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ة", "ه")
        .replace("ى", "ي")
        .replace("ؤ", "و")
        .replace("ئ", "ي")
    )
    value = re.sub(r"[^\w\s\u0600-\u06FF-]", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def json_safe(value):
    """BUG FIX #4: Added handling for numpy bool_ and Python bool so they
    serialise correctly instead of raising TypeError in json.dumps."""
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (np.ndarray,)):
        return value.tolist()
    if isinstance(value, bool):
        return value
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return value


def humanize_label(value):
    value = clean_text(value)
    if not value:
        return "Unknown"
    return value.replace("_", " ").replace("-", " ").title()


def detect_language(text_value):
    text_value = clean_text(text_value)
    if re.search(r"[\u0600-\u06FF]", text_value):
        return "ar"
    fr_words = [
        "frappe", "incendie", "explosion", "blessés", "blesse", "signalé",
        "signale", "inondation", "rapport", "menace", "aujourd'hui"
    ]
    if any(w in text_value.lower() for w in fr_words):
        return "fr"
    return "en"


def threat_score_to_label(score):
    mapping = {1: "very_low", 2: "low", 3: "medium", 4: "high", 5: "critical"}
    try:
        return mapping.get(int(score), "unknown")
    except (TypeError, ValueError):
        return "unknown"


def parse_positive_int(value, default, min_value=1, max_value=3650):
    try:
        value = int(value)
        return max(min_value, min(value, max_value))
    except (TypeError, ValueError):
        return default


def safe_date(value):
    value = clean_text(value)
    if not value:
        return None
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    except (ValueError, IndexError):
        return None


def preview_text(value, limit=TEXT_PREVIEW_LIMIT):
    value = clean_text(value)
    if len(value) <= limit:
        return value
    return value[:limit].rstrip() + "..."


def sql_table():
    # BUG FIX #5: Validate the table name against a whitelist of allowed
    # characters to prevent SQL injection via the environment variable.
    # Table names must only contain word characters (letters, digits, underscores).
    table = DB_TABLE
    if not re.match(r"^\w+$", table):
        raise ValueError(f"Invalid DB_TABLE name: {table!r}")
    return table


def db_execute(sql, params=None):
    """BUG FIX #6: Rollback before executing to clear any failed transaction
    state, and wrap the session operation so callers don't need to remember."""
    try:
        db.session.rollback()
        return db.session.execute(text(sql), params or {})
    except Exception:
        db.session.rollback()
        raise


def get_latest_incident_date():
    """Returns the latest incident date in the DB so date-relative queries
    work correctly on historical datasets."""
    sql = f"""
        SELECT MAX(article_date)::date
        FROM {sql_table()}
        WHERE is_incident = TRUE
          AND article_date IS NOT NULL
    """
    try:
        row = db_execute(sql).fetchone()
        if row and row[0]:
            return row[0]
    except Exception:
        pass
    return datetime.utcnow().date()


def get_since_date(days):
    """Computes start date relative to the latest available incident date,
    not the wall clock, so historical datasets don't return empty results."""
    latest_date = get_latest_incident_date()
    return (latest_date - timedelta(days=days)).strftime("%Y-%m-%d")


def infer_limit(query, default=10, min_value=1, max_value=100):
    """Detects requested result count from natural language."""
    q = normalize_key(query)

    patterns = [
        r"\b(?:give me|show me|list|return|get)\s+(\d{1,3})\b",
        r"\b(?:donne moi|donne-moi|donnez moi|donnez-moi|affiche|liste)\s+(\d{1,3})\b",
        r"\b(\d{1,3})\s+(?:incidents|records|results|cases)\b",
        r"\b(\d{1,3})\s+(?:incidents|resultats|résultats|cas)\b",
        r"(?:اعطني|اعطيني|هات|اعرض)\s+(\d{1,3})",
        r"(\d{1,3})\s+(?:حوادث|نتائج|سجلات)"
    ]

    for pattern in patterns:
        m = re.search(pattern, q)
        if m:
            return parse_positive_int(m.group(1), default, min_value, max_value)

    return default


def has_explicit_date_filter(query):
    """Returns True if the user explicitly mentioned a period/date/year in EN/AR/FR.
    Includes common typos used during live demos such as `beteen/btw`.
    """
    q = normalize_key(query)
    return bool(
        re.search(r"\b20\d{2}\b", q)
        or re.search(r"\b\d{1,2}[/-]\d{1,2}[/-]20\d{2}\b", q)
        or re.search(r"\b20\d{2}-\d{1,2}-\d{1,2}\b", q)
        or any(x in q for x in [
            "today", "daily", "this week", "last week", "week", "weekly",
            "this month", "last month", "month", "monthly", "this year", "year",
            "last", "past", "previous", "from", "between", "beteen", "btw",
            "during", "before", "after", "since", "until", "to", "on", "in the year", "in year",
            "aujourd hui", "aujourdhui", "semaine", "mois", "annee", "année",
            "depuis", "avant", "apres", "après", "entre", "du", "jusqu", "en ", "de ", "à", " a ",
            "اليوم", "اسبوع", "أسبوع", "شهر", "شهري", "سنه", "سنة", "عام", "من", "بين",
            "قبل", "بعد", "خلال", "الى", "إلى", "حتى", "في سنة", "في عام"
        ])
    )

def _normalize_date_text(text_value):
    """Normalise Arabic/French/English date text before parsing."""
    raw = clean_text(text_value)
    trans = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
    raw = raw.translate(trans)
    # keep / and - for numeric dates, but normalise accents via normalize_key later
    return raw


def parse_loose_date(text_value):
    """Parse loose EN/FR/AR date phrases into a Python date.

    Supports:
    - 2020-08-04 / 2020-8-4
    - 04/08/2020 or 4-8-2020 as day/month/year
    - 1 June 2021 / first of June 2025
    - 1 juin 2021 / ١ حزيران ٢٠٢١
    """
    raw = _normalize_date_text(text_value)
    if not raw:
        return None

    q = normalize_key(raw)

    # ISO format: yyyy-mm-dd
    m = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", q)
    if m:
        y, mo, d = map(int, m.groups())
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    # dd/mm/yyyy or dd-mm-yyyy.  For Lebanon/French style we treat this as D/M/Y.
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b", q)
    if m:
        d, mo, y = map(int, m.groups())
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    months = {
        "january": 1, "jan": 1, "janvier": 1, "كانون الثاني": 1, "يناير": 1,
        "february": 2, "feb": 2, "fevrier": 2, "février": 2, "شباط": 2, "فبراير": 2,
        "march": 3, "mar": 3, "mars": 3, "اذار": 3, "آذار": 3, "مارس": 3,
        "april": 4, "apr": 4, "avril": 4, "نيسان": 4, "ابريل": 4, "أبريل": 4,
        "may": 5, "mai": 5, "ايار": 5, "أيار": 5, "مايو": 5,
        "june": 6, "jun": 6, "juin": 6, "حزيران": 6, "يونيو": 6,
        "july": 7, "jul": 7, "juillet": 7, "تموز": 7, "يوليو": 7,
        "august": 8, "aug": 8, "aout": 8, "août": 8, "اب": 8, "آب": 8, "اغسطس": 8, "أغسطس": 8,
        "september": 9, "sep": 9, "septembre": 9, "ايلول": 9, "أيلول": 9, "سبتمبر": 9,
        "october": 10, "oct": 10, "octobre": 10, "تشرين الاول": 10, "تشرين الأول": 10, "اكتوبر": 10, "أكتوبر": 10,
        "november": 11, "nov": 11, "novembre": 11, "تشرين الثاني": 11, "نوفمبر": 11,
        "december": 12, "dec": 12, "decembre": 12, "décembre": 12, "كانون الاول": 12, "كانون الأول": 12, "ديسمبر": 12,
    }
    months_norm = {normalize_key(k): v for k, v in months.items()}

    ordinal_words = {
        "first": 1, "premier": 1, "premiere": 1, "première": 1,
        "second": 2, "deuxieme": 2, "deuxième": 2,
        "third": 3, "troisieme": 3, "troisième": 3,
        "اول": 1, "الأول": 1, "الاول": 1,
    }
    for word, num in ordinal_words.items():
        q = re.sub(rf"\b{normalize_key(word)}\b", str(num), q)

    month_pattern = "|".join(sorted(map(re.escape, months_norm.keys()), key=len, reverse=True))

    # 1 of june 2021 / 1 june 2021 / 1 juin 2021
    m = re.search(rf"\b(\d{{1,2}})(?:\s+(?:of|de|du|من))?\s+({month_pattern})\s+(20\d{{2}})\b", q)
    if m:
        d = int(m.group(1)); mo = months_norm.get(m.group(2)); y = int(m.group(3))
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    # june 1 2021 / juin 1 2021
    m = re.search(rf"\b({month_pattern})\s+(\d{{1,2}})\s+(20\d{{2}})\b", q)
    if m:
        mo = months_norm.get(m.group(1)); d = int(m.group(2)); y = int(m.group(3))
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    return None


def _range_boundary_from_text(piece, boundary):
    """Return date for a range boundary.  If only a year is found, the start
    boundary becomes Jan 1 and the end boundary becomes Dec 31.
    """
    d = parse_loose_date(piece)
    if d:
        return d
    m = re.search(r"\b(20\d{2})\b", normalize_key(piece))
    if not m:
        return None
    y = int(m.group(1))
    return datetime(y, 1, 1).date() if boundary == "start" else datetime(y, 12, 31).date()


def infer_date_range(query, default_days=30):
    """Detect explicit historical date filters in EN/AR/FR.

    Important CNRS convention:
    - before/avant/قبل 2025 means up to 2024-12-31, not including 2025.
    - after/après/apres/بعد 2025 means from 2026-01-01 onward.
    - before a full date means up to the previous day.
    - after a full date means from the next day.
    - between/from ranges are inclusive.
    """
    q = normalize_key(query)
    latest_date = get_latest_incident_date()

    # Full ranges first: between/beteen/btw/from/de/du/min ... to/and/et/a/au/الى ...
    range_patterns = [
        r"(?:from|between|beteen|btw|من|بين|du|de|depuis|entre)\s+(.+?)\s+(?:to|and|until|till|الى|إلى|حتى|و|au|a|à|et)\s+(.+)",
    ]
    for pattern in range_patterns:
        m = re.search(pattern, q)
        if m:
            d1 = _range_boundary_from_text(m.group(1), "start")
            d2 = _range_boundary_from_text(m.group(2), "end")
            if d1 and d2:
                if d2 < d1:
                    d1, d2 = d2, d1
                return d1.strftime("%Y-%m-%d"), d2.strftime("%Y-%m-%d"), f"{d1} to {d2}"

    # Before / after are exclusive.
    m = re.search(r"(?:after|since|apres|après|بعد|منذ)\s+(.+)", q)
    if m:
        piece = m.group(1)
        y = re.search(r"\b(20\d{2})\b", piece)
        full_date = parse_loose_date(piece)
        if full_date:
            d = full_date + timedelta(days=1)
        elif y:
            d = datetime(int(y.group(1)) + 1, 1, 1).date()
        else:
            d = None
        if d:
            return d.strftime("%Y-%m-%d"), latest_date.strftime("%Y-%m-%d"), f"after {d}"

    m = re.search(r"(?:before|avant|قبل)\s+(.+)", q)
    if m:
        piece = m.group(1)
        y = re.search(r"\b(20\d{2})\b", piece)
        full_date = parse_loose_date(piece)
        if full_date:
            d = full_date - timedelta(days=1)
        elif y:
            d = datetime(int(y.group(1)) - 1, 12, 31).date()
        else:
            d = None
        if d:
            return "1900-01-01", d.strftime("%Y-%m-%d"), f"before {d}"

    # Exact loose full date anywhere means that single day.
    d = parse_loose_date(query)
    if d:
        return d.strftime("%Y-%m-%d"), d.strftime("%Y-%m-%d"), str(d)

    # Year ranges: from 2020 to 2022 / entre 2020 et 2022 / من 2020 إلى 2022
    year_range = re.search(
        r"\b(?:from|between|beteen|btw|من|بين|du|de|depuis|entre)\s+(20\d{2})\s+(?:to|and|الى|إلى|و|au|a|à|et)\s+(20\d{2})\b",
        q
    )
    if year_range:
        y1 = int(year_range.group(1)); y2 = int(year_range.group(2))
        if y2 < y1:
            y1, y2 = y2, y1
        return f"{y1}-01-01", f"{y2}-12-31", f"{y1} to {y2}"

    # Single year with language markers or standalone year.
    year_match = re.search(r"\b(?:in|during|year|de|en|annee|année|سنة|سنه|عام|في)\s+(20\d{2})\b", q)
    if not year_match:
        year_match = re.search(r"\b(20\d{2})\b", q)
    if year_match:
        y = int(year_match.group(1))
        return f"{y}-01-01", f"{y}-12-31", str(y)

    since = latest_date - timedelta(days=default_days)
    return since.strftime("%Y-%m-%d"), latest_date.strftime("%Y-%m-%d"), f"last {default_days} days"

def infer_incident_subcategory(query):
    """Detects known incident subcategories from natural language in EN/AR/FR."""
    q = normalize_key(query)

    category_aliases = {
        "military_airstrike": [
            "military airstrike", "military airstrikes", "airstrike", "airstrikes",
            "air strike", "air strikes", "strike", "strikes", "غارة", "غارات",
            "قصف جوي", "قصف", "frappe aerienne", "frappe aérienne", "frappes"
        ],
        "military_threat_warning": [
            "threat warning", "threat warnings", "evacuation warning", "military warning",
            "warning", "warnings", "انذار", "إنذار", "تهديد", "تحذير", "alerte", "menace"
        ],
        "armed_clash": ["armed clash", "armed clashes", "clash", "clashes", "اشتباك", "اشتباكات", "affrontement", "affrontements"],
        "urban_fire": ["urban fire", "fire", "fires", "building fire", "حريق", "حرائق", "incendie", "incendies"],
        "industrial_explosion": ["industrial explosion", "industrial explosions", "explosion", "explosions", "blast", "blasts", "انفجار", "انفجارات", "explosion industrielle"],
        "road_transport_accident": ["road accident", "traffic accident", "car accident", "road transport accident", "accidents", "حادث سير", "حوادث سير", "accident", "accidents routiers"],
        "vehicle_rollover": ["vehicle rollover", "rollover", "انقلاب سيارة", "انقلاب آلية"],
        "pedestrian_accident": ["pedestrian accident", "دهس", "صدم مشاة"],
        "heavy_vehicle_accident": ["heavy vehicle accident", "truck accident", "حادث شاحنة"],
        "firearm_incident": ["firearm", "shooting", "gunfire", "اطلاق نار", "إطلاق نار", "رصاص"],
        "explosive_attack": ["explosive attack", "bomb", "bombing", "عبوة", "تفجير", "explosion criminelle"],
        "civil_unrest_protest": ["protest", "protests", "demonstration", "demonstrations", "riot", "riots", "movement", "movements", "activity", "activities", "تحرك", "تحركات", "حركة", "حركات", "احتجاج", "احتجاجات", "تظاهرة", "تظاهرات", "manifestation", "manifestations"],
        "epidemic": ["epidemic", "epidemics", "outbreak", "outbreaks", "disease outbreak", "وباء", "اوبئة", "أوبئة", "epidemie", "épidémie"],
        "flood": ["flood", "floods", "flooding", "فيضانات", "فيضان", "inondation", "inondations"],
        "earthquake": ["earthquake", "earthquakes", "زلزال", "زلازل", "seisme", "séisme"],
        "storm": ["storm", "storms", "عاصفة", "عواصف", "tempete", "tempête"],
        "heatwave": ["heatwave", "heat wave", "موجة حر", "canicule"],
        "wildfire": ["wildfire", "forest fire", "حريق احراج", "حريق غابات", "feu de foret"],
        "pollution_event": ["pollution", "تلوث", "pollution event"],
        "hazardous_material_release": ["hazardous material", "chemical leak", "تسرب كيميائي", "مواد خطرة"],
        "structural_collapse": ["collapse", "building collapse", "انهيار", "انهيار مبنى", "effondrement"],
        "mass_movement": ["landslide", "rockfall", "انزلاق", "انهيار صخري"],
        "drought": ["drought", "جفاف", "secheresse", "sécheresse"],
        "dam_failure": ["dam failure", "انهيار سد"],
        "food_water_borne_outbreak": ["food poisoning", "water borne", "تسمم غذائي", "تلوث مياه"],
    }

    for category, aliases in category_aliases.items():
        for alias in aliases:
            if normalize_key(alias) in q:
                return category

    return None


def is_database_related_query(query):
    """Broad but safe detector for CNRS incident/database questions in EN/AR/FR."""
    q = normalize_key(query)

    if any(x in q for x in ("what is ai", "define ai", "what is artificial intelligence", "explain ai")):
        return False

    # If a query contains a year and asks to show/give/list/count incidents, it is database-related.
    if re.search(r"\b20\d{2}\b", q) and any(x in q for x in (
        "incident", "incidents", "news", "records", "cases", "donne", "donnez", "montre", "liste", "affiche",
        "give", "show", "list", "count", "how many", "حوادث", "حادث", "اعطني", "اعرض", "هات", "اخبار"
    )):
        return True

    database_terms = [
        "incident", "incidents", "case", "cases", "record", "records", "news", "latest", "recent",
        "donne", "donnez", "donne moi", "montre", "montre moi", "liste", "affiche", "rapport",
        "category", "categories", "reported", "most reported", "top", "ranking", "distribution",
        "trend", "trends", "evolution", "statistics", "stats", "count", "how many", "number of",
        "report", "brief", "summary", "generate report", "operational", "intelligence", "hotspot", "hotspots",
        "emerging", "forecast", "prediction", "risk", "risks", "highest risk", "dangerous", "danger zones",
        "average response time", "response time", "open incidents", "active users", "threat", "critical",
        "high threat", "medium threat", "low threat", "low risk", "high risk", "casualties", "injured",
        "killed", "wounded", "medical", "ambulance", "hospital", "actor", "actors", "army", "police",
        "civil defense", "red cross", "location", "locations", "beirut", "tyre", "sour", "nabatieh",
        "saida", "tripoli", "bekaa", "lebanon", "airstrike", "airstrikes", "explosion", "explosions",
        "fire", "fires", "clash", "clashes", "epidemic", "outbreak", "protest", "movement", "movements",
        "accident", "flood", "earthquake", "حوادث", "حادث", "اخبار", "آخر", "اخر", "احصاء", "إحصاء",
        "احصاءات", "إحصاءات", "تقرير", "ملخص", "موجز", "توزيع", "تصنيفات", "فئات", "اكثر",
        "أكثر", "اخطر", "أخطر", "مخاطر", "خطر", "تهديد", "مواقع", "موقع", "مناطق", "نقاط ساخنة",
        "اتجاه", "تطور", "غارة", "غارات", "قصف", "انفجار", "انفجارات", "حريق", "حرائق", "اشتباك",
        "اشتباكات", "تحرك", "تحركات", "حركة", "حركات", "احتجاج", "تظاهرة", "حادث سير", "ضحايا",
        "جرحى", "قتلى", "طبي", "اسعاف", "إسعاف", "مستشفى", "جهات", "فاعل", "الجيش", "شرطة",
        "بيروت", "صور", "النبطية", "لبنان", "rapport", "statistiques", "distribution", "tendance",
        "catégorie", "catégories", "categorie", "categories", "lieux", "menace", "risque", "risques",
        "incident", "incidents", "frappe", "explosion", "incendie", "affrontement", "manifestation",
        "épidémie", "epidemie", "blessés", "blesses", "tués", "tues", "liban", "beyrouth"
    ]
    return any(normalize_key(term) in q for term in database_terms)

def infer_location_presence_filter(query):
    """Detects location presence filters from natural language."""
    q = normalize_key(query)

    if any(x in q for x in [
        "without location", "no location", "missing location",
        "unlocated", "location is null",
        "بدون موقع", "بلا موقع", "موقع مفقود"
    ]):
        return "without_location"

    if any(x in q for x in [
        "with location", "located", "inside lebanon",
        "in lebanon", "داخل لبنان", "مع موقع", "بموقع"
    ]):
        return "with_location"

    return None


def infer_casualty_filter(query):
    """Detects casualty filters from natural language."""
    q = normalize_key(query)

    if any(x in q for x in [
        "without casualties", "no casualties",
        "without injured", "without killed",
        "بدون ضحايا", "بلا ضحايا", "ما في ضحايا"
    ]):
        return "without_casualties"

    if any(x in q for x in [
        "with casualties", "casualties", "injured", "killed", "wounded",
        "ضحايا", "جرحى", "قتلى", "مصابين"
    ]):
        return "with_casualties"

    return None


def infer_medical_filter(query):
    """Detects medical-response filters from natural language."""
    q = normalize_key(query)

    if any(x in q for x in [
        "without medical", "no medical", "without ambulance",
        "بدون طبي", "بلا اسعاف", "بدون اسعاف"
    ]):
        return "without_medical"

    if any(x in q for x in [
        "medical", "ambulance", "hospital", "red cross",
        "medical response", "طبي", "اسعاف", "إسعاف",
        "مستشفى", "صليب احمر", "الصليب الاحمر"
    ]):
        return "with_medical"

    return None


def infer_actor_filter(query):
    """Detects actor filters from natural language."""
    q = normalize_key(query)

    if any(x in q for x in [
        "without actors", "no actors", "بدون جهات", "بلا جهات"
    ]):
        return {"mode": "without_actors", "actor_keyword": None}

    actor_aliases = {
        "army": ["army", "military", "lebanese army", "الجيش", "جيش"],
        "police": ["police", "isf", "security forces", "قوى الامن", "قوى الأمن", "شرطة"],
        "civil_defense": ["civil defense", "الدفاع المدني"],
        "red_cross": ["red cross", "الصليب الاحمر", "الصليب الأحمر"],
        "israel": ["israel", "israeli", "اسرائيل", "إسرائيل", "العدو الاسرائيلي"],
        "hezbollah": ["hezbollah", "حزب الله"],
    }

    for actor_key, aliases in actor_aliases.items():
        for alias in aliases:
            if normalize_key(alias) in q:
                return {"mode": "specific_actor", "actor_keyword": alias}

    if any(x in q for x in [
        "with actors", "actor tags", "actors",
        "جهات", "فاعل", "الجهات"
    ]):
        return {"mode": "with_actors", "actor_keyword": None}

    return {"mode": None, "actor_keyword": None}


def infer_advanced_filters(query, context=None):
    """Returns one object containing all SQL-level filters."""
    start_date, end_date, date_label = infer_date_range(
        query,
        default_days=infer_period_days(query, default=30)
    )

    location_info = detect_query_location(query, detect_language(query), context=context)
    location = location_info.get("display_location") or None

    actor_filter = infer_actor_filter(query)

    return {
        "start_date": start_date,
        "end_date": end_date,
        "date_label": date_label,
        "limit": infer_limit(query, default=10),
        "category": infer_incident_subcategory(query),
        "location": location,
        "location_info": location_info,
        "threat_level": infer_threat_filter(query, context),
        "location_presence": infer_location_presence_filter(query),
        "casualty_filter": infer_casualty_filter(query),
        "medical_filter": infer_medical_filter(query),
        "actor_filter": actor_filter.get("mode"),
        "actor_keyword": actor_filter.get("actor_keyword"),
    }


def query_requests_casualty_total(query):
    q = normalize_key(query)
    return any(x in q for x in [
        "number of casualties", "how many casualties", "total casualties",
        "casualty count", "how many injured", "how many killed",
        "عدد الضحايا", "كم ضحية", "كم جريح", "كم قتيل"
    ])


def is_unsupported_operational_metric(query):
    q = normalize_key(query)
    return any(x in q for x in [
        "average response time", "response time", "avg response", "mean response",
        "وقت الاستجابة", "متوسط الاستجابة", "زمن الاستجابة", "temps de réponse", "temps de reponse",
        "still open", "open incidents", "currently open", "active incidents", "unresolved incidents",
        "closed incidents", "incident status", "status of incidents",
        "حوادث مفتوحة", "حوادث غير مغلقة", "حوادث ناشطة", "حالة الحوادث",
        "incidents ouverts", "encore ouverts", "statut des incidents"
    ])


def unsupported_operational_metric_answer(query, display_language="en"):
    q = normalize_key(query)
    wants_status = any(x in q for x in [
        "still open", "open incidents", "currently open", "active incidents", "unresolved incidents",
        "closed incidents", "incident status", "حوادث مفتوحة", "حوادث غير مغلقة",
        "incidents ouverts", "encore ouverts", "statut des incidents"
    ])

    if display_language == "ar":
        if wants_status:
            return (
                "لا أستطيع عرض الحوادث المفتوحة أو المغلقة من جدول الحوادث الحالي لأن الجدول لا يحتوي على حقل حالة مثل "
                "status أو open/closed. يمكنني بدلاً من ذلك عرض أحدث الحوادث، الحوادث حسب التهديد، الموقع، الفئة، أو الفترة الزمنية."
            )
        return (
            "لا أستطيع حساب متوسط وقت الاستجابة من جدول الحوادث الحالي لأنه لا يحتوي على حقول تشغيلية مثل "
            "وقت البلاغ، وقت الوصول، وقت الإغلاق، أو حالة المعالجة. يمكنني بدلاً من ذلك تحليل الحوادث التي تحتوي "
            "على مؤشرات طبية أو إسعاف أو جهات مستجيبة إذا كانت هذه الحقول موجودة في البيانات."
        )
    if display_language == "fr":
        if wants_status:
            return (
                "Je ne peux pas lister les incidents encore ouverts ou clôturés avec la table actuelle, car elle ne contient pas "
                "un champ de statut opérationnel comme status/open/closed. Je peux toutefois lister les incidents récents par menace, lieu, catégorie ou période."
            )
        return (
            "Je ne peux pas calculer le temps moyen de réponse avec la table actuelle, car elle ne contient pas "
            "des champs opérationnels comme l'heure du signalement, l'arrivée des équipes, la clôture ou le statut. "
            "Je peux toutefois analyser les incidents avec des indicateurs médicaux, ambulanciers ou acteurs de réponse."
        )
    if wants_status:
        return (
            "I cannot list incidents that are still open or closed from the current incident table because it does not contain "
            "an operational status field such as status/open/closed. I can still list latest incidents by date, category, threat level, location, or period."
        )
    return (
        "I cannot calculate average response time from the current incident table because it does not contain operational "
        "timestamps such as report time, arrival time, closure time, or response status. I can still analyze incidents with "
        "medical tags, actor tags, casualties, threat levels, locations, trends, and reports."
    )


def is_report_request(query):
    q = normalize_key(query)
    return any(x in q for x in [
        "generate report", "create report", "make report", "write report", "operational report",
        "intelligence report", "daily report", "weekly report", "monthly report", "executive report",
        "generate a report", "report for", "تقرير", "انشئ تقرير", "اعمل تقرير", "rapport", "générer rapport", "generer rapport"
    ])


def is_location_activity_query(query, context=None):
    q = normalize_key(query)
    if any(x in q for x in [
        "what happened in", "recent incidents in", "show activity in", "incidents in", "activity in",
        "what is happening in", "شو صار ب", "شو صار في", "ماذا حدث في", "حوادث في", "احداث في", "أحداث في",
        "النشاط في", "حركات في", "تحركات في", "حركة في", "incidents à", "activité à", "que s est il passé"
    ]):
        return True
    if context is not None:
        loc = detect_query_location(query, detect_language(query), context=context)
        if loc.get("display_location"):
            if not any(x in q for x in ["top", "most", "ranking", "count", "how many", "report", "distribution", "trend", "risk", "categories", "اكثر", "عدد", "تقرير", "توزيع"]):
                return True
    return False

def build_advanced_sql_conditions(filters, include_limit=False):
    """BUG FIX #7: Moved all date params to use consistent key names and
    ensured the params dict always has both date keys to prevent KeyError
    when conditions reference them."""
    conditions = [
        "is_incident = TRUE",
        "article_date::date >= :start_date",
        "article_date::date <= :end_date"
    ]

    params = {
        "start_date": filters.get("start_date") or get_since_date(30),
        "end_date": filters.get("end_date") or get_latest_incident_date().strftime("%Y-%m-%d"),
    }

    if include_limit:
        params["limit"] = filters.get("limit", 10)

    category = filters.get("category")
    if category:
        conditions.append("LOWER(incident_subcategory) = LOWER(:category)")
        params["category"] = category

    location = filters.get("location")
    if location:
        conditions.append("LOWER(location_name) = LOWER(:location)")
        params["location"] = location

    threat_level = filters.get("threat_level")
    if threat_level:
        conditions.append("LOWER(threat_level) = LOWER(:threat_level)")
        params["threat_level"] = threat_level

    location_presence = filters.get("location_presence")
    if location_presence == "with_location":
        conditions.append("location_name IS NOT NULL AND location_name <> ''")
    elif location_presence == "without_location":
        conditions.append("(location_name IS NULL OR location_name = '')")

    casualty_filter = filters.get("casualty_filter")
    if casualty_filter == "with_casualties":
        conditions.append("""
            casualties IS NOT NULL
            AND casualties::text NOT IN ('', '0', '[]', '{}', 'null', 'None')
        """)
    elif casualty_filter == "without_casualties":
        conditions.append("""
            (
                casualties IS NULL
                OR casualties::text IN ('', '0', '[]', '{}', 'null', 'None')
            )
        """)

    medical_filter = filters.get("medical_filter")
    if medical_filter == "with_medical":
        conditions.append("""
            medical_tags IS NOT NULL
            AND medical_tags::text NOT IN ('', '[]', '{}', 'null', 'None')
        """)
    elif medical_filter == "without_medical":
        conditions.append("""
            (
                medical_tags IS NULL
                OR medical_tags::text IN ('', '[]', '{}', 'null', 'None')
            )
        """)

    actor_filter = filters.get("actor_filter")
    actor_keyword = filters.get("actor_keyword")

    if actor_filter == "with_actors":
        conditions.append("""
            actor_tags IS NOT NULL
            AND actor_tags::text NOT IN ('', '[]', '{}', 'null', 'None')
        """)
    elif actor_filter == "without_actors":
        conditions.append("""
            (
                actor_tags IS NULL
                OR actor_tags::text IN ('', '[]', '{}', 'null', 'None')
            )
        """)
    elif actor_filter == "specific_actor" and actor_keyword:
        conditions.append("LOWER(actor_tags::text) LIKE LOWER(:actor_keyword)")
        params["actor_keyword"] = f"%{actor_keyword}%"

    return conditions, params


# =====================================================
# LAZY RESOURCE LOADER
# =====================================================

def safe_load_pickle(path):
    if not os.path.exists(path):
        raise FileNotFoundError(f"Missing file: {path}")
    with open(path, "rb") as f:
        return pickle.load(f)


def extract_dataframe(obj):
    if isinstance(obj, pd.DataFrame):
        return obj
    if isinstance(obj, dict):
        for key in ("df", "data", "incidents", "incidents_df", "events", "reports"):
            if key in obj and isinstance(obj[key], pd.DataFrame):
                return obj[key]
    raise ValueError("Could not extract DataFrame from pickle.")


def normalize_embeddings(x):
    norms = np.linalg.norm(x, axis=1, keepdims=True)
    norms[norms == 0] = 1
    return x / norms


def ensure_resources_loaded():
    """Lazy singleton: loads ML/index resources only when needed."""
    global _resources_loaded
    global layer2_model, layer6_model, semantic_model
    global incident_embeddings, incidents_df, incidents_location_canonical
    global knowledge_base, alias_dictionary

    if _resources_loaded:
        return

    with _resource_lock:
        if _resources_loaded:
            return

        print("\n[AI Assistant] Lazy loading resources...")

        print("STEP 1")
        layer2_model = joblib.load(LAYER2_MODEL_PATH)

        print("STEP 2")
        layer6_model = joblib.load(LAYER6_MODEL_PATH)

        print("STEP 3")
        semantic_model = SentenceTransformer(LAYER11_MODEL_DIR)

        print("STEP 4")
        incident_obj = safe_load_pickle(INCIDENT_INDEX_FILE)

        print("STEP 5")
        incidents_df = extract_dataframe(incident_obj)

        required_cols = [
            "id", "text", "language", "incident_category", "incident_subcategory",
            "threat_level", "location_name", "location_id", "latitude", "longitude",
            "source", "article_date", "casualties", "medical_tags", "actor_tags",
            "source_type", "admin_level", "is_incident", "needs_translation", "admin_loc_score"
        ]
        for col in required_cols:
            if col not in incidents_df.columns:
                incidents_df[col] = ""

        incidents_df["text"] = incidents_df["text"].map(
            lambda x: "" if x is None or str(x).lower() in ("nan", "none", "null") else str(x)[:5000]
        )

        incidents_df = incidents_df[
            incidents_df["text"].map(lambda x: len(x) > 0)
        ].reset_index(drop=True)

        print("STEP 6")
        incident_embeddings = np.load(
            SEMANTIC_EMBEDDINGS_FILE,
            mmap_mode="r"
        )

        print("STEP 7")
        # BUG FIX #8: Convert mmap array to writable copy before normalising.
        # np.linalg.norm on a read-only mmap array raises ValueError when the
        # normalise step tries to divide in-place.
        incident_embeddings = normalize_embeddings(
            np.array(incident_embeddings, dtype=np.float32)
        )

        if len(incidents_df) != incident_embeddings.shape[0]:
            min_len = min(len(incidents_df), incident_embeddings.shape[0])
            incidents_df = incidents_df.iloc[:min_len].reset_index(drop=True)
            incident_embeddings = incident_embeddings[:min_len]

        kb = safe_load_pickle(LAYER8_KB_FILE)
        knowledge_base = kb.get("knowledge_base", {})
        alias_dictionary = kb.get("alias_dictionary", {})

        # Precompute canonical location for indexed incidents once.
        incidents_location_canonical = incidents_df["location_name"].apply(get_canonical_location)

        _resources_loaded = True
        print(f"[AI Assistant] Loaded {len(incidents_df)} indexed incidents.")


# =====================================================
# LAYER 1.5 — INCIDENT VERIFICATION
# =====================================================

def ensure_layer15_loaded():
    """Loads Layer 1.5 only when needed, with double-checked locking."""
    global layer15_model, _layer15_loaded

    if _layer15_loaded:
        return

    with _layer15_lock:
        if _layer15_loaded:
            return

        if not os.path.exists(LAYER15_MODEL_PATH):
            layer15_model = None
            _layer15_loaded = True
            print("[AI Assistant] Layer 1.5 model not found. Skipping incident verification.")
            return

        layer15_model = joblib.load(LAYER15_MODEL_PATH)
        _layer15_loaded = True
        print("[AI Assistant] Layer 1.5 incident verification model loaded.")


def get_true_class_index(classes):
    """Finds the probability index for the incident / true class."""
    for i, cls in enumerate(classes):
        cls_text = str(cls).lower().strip()
        if cls_text in ("true", "t", "1", "incident", "yes"):
            return i
    return len(classes) - 1


def build_layer15_input(query, language, location_info):
    """Builds a safe input row for Layer 1.5."""
    has_location = 1 if location_info.get("canonical_location") else 0
    has_coordinates = 1 if location_info.get("latitude") and location_info.get("longitude") else 0

    return pd.DataFrame([{
        "text": query,
        "language": language,
        "admin_level": location_info.get("admin_level") or "UNKNOWN",
        "admin_loc_score": location_info.get("priority") or 0,
        "source_type": "USER_QUERY",
        "has_location": has_location,
        "has_coordinates": has_coordinates,
        "latitude": location_info.get("latitude") or 0,
        "longitude": location_info.get("longitude") or 0,
        "text_length": len(query),
    }])


def predict_layer15_incident(query, language, location_info):
    """Returns whether the query is likely to be a real incident."""
    ensure_layer15_loaded()

    if layer15_model is None:
        return {
            "available": False,
            "is_incident": None,
            "confidence": None,
            "threshold": LAYER15_THRESHOLD,
            "decision": "Layer 1.5 model unavailable"
        }

    X = build_layer15_input(query, language, location_info)

    try:
        if hasattr(layer15_model, "predict_proba"):
            probs = layer15_model.predict_proba(X)[0]
            classes = layer15_model.classes_
            true_idx = get_true_class_index(classes)
            incident_probability = float(probs[true_idx])
            is_incident = incident_probability >= LAYER15_THRESHOLD

            return {
                "available": True,
                "is_incident": bool(is_incident),
                "confidence": round(incident_probability, 4),
                "threshold": LAYER15_THRESHOLD,
                "decision": "incident" if is_incident else "non_incident"
            }

        pred = layer15_model.predict(X)[0]
        pred_text = str(pred).lower().strip()
        is_incident = pred_text in ("true", "t", "1", "incident", "yes")

        return {
            "available": True,
            "is_incident": bool(is_incident),
            "confidence": None,
            "threshold": LAYER15_THRESHOLD,
            "decision": "incident" if is_incident else "non_incident"
        }

    except Exception as e:
        return {
            "available": False,
            "is_incident": None,
            "confidence": None,
            "threshold": LAYER15_THRESHOLD,
            "decision": f"Layer 1.5 verification failed: {str(e)}"
        }


# =====================================================
# PHASE 1 — INTENT ROUTER
# =====================================================

GREETING_PATTERNS = [
    r"^\s*(hi|hello|hey|good morning|good evening|good afternoon)\s*[!.؟?]*\s*$",
    r"^\s*(مرحبا|اهلا|أهلا|صباح الخير|مساء الخير|هاي|هلا)\s*[!.؟?]*\s*$",
    r"^\s*(bonjour|bonsoir|salut|coucou)\s*[!.؟?]*\s*$",
]

THANKS_PATTERNS = [
    r"^\s*(thanks|thank you|thx|how are you|how r u)\s*[!.؟?]*\s*$",
    r"^\s*(شكرا|شكرًا|كيفك|كيف الحال|يعطيك العافية)\s*[!.؟?]*\s*$",
    r"^\s*(merci|comment ça va|ca va|ça va)\s*[!.؟?]*\s*$",
]

INCIDENT_KEYWORDS = [
    "airstrike", "strike", "explosion", "blast", "clash", "fire", "shooting", "shelling",
    "raid", "missile", "drone", "injured", "killed", "wounded", "protest", "flood",
    "earthquake", "collapse", "accident", "threat", "غارة", "انفجار", "حريق", "اشتباك",
    "قصف", "صاروخ", "مسيرة", "جرحى", "قتلى", "استهداف", "حادث", "فيضانات", "زلزال",
    "انهيار", "احتجاج", "اطلاق نار", "إطلاق نار", "frappe", "incendie", "affrontement",
    "attaque", "blessés", "tués", "inondation"
]

INTENT_PATTERNS = {
    "REPORT_REQUEST": [
        r"\b(generate|create|make|produce|write|export|download)\b.*\breport\b",
        r"\b(daily|weekly|monthly|executive)\b.*\b(report|brief|summary)\b",
        r"\boperational summary\b",
        r"\bintelligence brief\b",
        r"تقرير|ملخص عملياتي|موجز|يومي|اسبوعي|أسبوعي|شهري",
        r"rapport|résumé opérationnel|quotidien|hebdomadaire|mensuel",
    ],
    "ANALYTICS_QUERY": [
        r"\b(top|most|common|frequent|count|counts|number|statistics|stats|dashboard|distribution|ranking)\b",
        r"\b(categories|category|threat distribution|threat trends|trend|trends|hotspots|hotspot)\b",
        r"\bmost dangerous locations\b|\baffected locations\b|\btop locations\b",
        r"\bincident trends\b|\bthreat evolution\b|\bemerging locations\b",
        r"احصاء|إحصاء|احصاءات|إحصاءات|توزيع|اكثر|أكثر|اخطر|أخطر|تصنيفات|فئات|اتجاه|نقاط ساخنة",
        r"statistiques|distribution|tendance|catégories|lieux les plus touchés|points chauds",
    ],
    "LOCATION_QUERY": [
        r"\bwhat happened in\b",
        r"\brecent incidents in\b",
        r"\bshow activity in\b",
        r"\bincidents near\b",
        r"\bactivity near\b",
        r"شو صار ب|ماذا حدث في|احداث في|أحداث في|حوادث في|النشاط في|قرب",
        r"que s'est-il passé à|incidents à|activité à|près de",
    ],
    "INCIDENT_ANALYSIS": [
        r".*"
    ],
}


def is_greeting_or_smalltalk(query):
    q = clean_text(query).lower()
    for pattern in GREETING_PATTERNS + THANKS_PATTERNS:
        if re.search(pattern, q, flags=re.IGNORECASE):
            return True
    return False


def greeting_response(display_language="en"):
    if display_language == "ar":
        return (
            "مرحباً، أنا مساعد CNRS-L للاستخبارات التشغيلية. يمكنني تحليل الحوادث، "
            "استخراج المواقع، عرض الإحصاءات، توليد التقارير، والبحث في قاعدة بيانات الحوادث في لبنان."
        )
    if display_language == "fr":
        return (
            "Bonjour, je suis l'assistant d'intelligence opérationnelle CNRS-L. "
            "Je peux analyser les incidents, les lieux, les tendances, les menaces et générer des rapports."
        )
    return (
        "Hello, I'm the CNRS-L Operational Intelligence Assistant. I can analyze incidents, "
        "answer database analytics questions, resolve Lebanese locations, retrieve similar cases, "
        "and generate operational reports."
    )


def query_has_incident_signal(query):
    q = normalize_key(query)
    return any(normalize_key(k) in q for k in INCIDENT_KEYWORDS)


def detect_intent(query, context=None):
    q = clean_text(query)
    q_lower = q.lower()

    if is_greeting_or_smalltalk(q):
        return "GREETING"

    # Follow-up understanding: inherit last location query context.
    if context and context.get("last_intent") == "LOCATION_QUERY":
        follow_up_words = ["ones", "those", "them", "only", "high", "critical", "medium", "low", "هول", "هدول", "بس"]
        if any(w in q_lower for w in follow_up_words):
            return "LOCATION_QUERY"

    for intent in ("REPORT_REQUEST", "ANALYTICS_QUERY", "LOCATION_QUERY"):
        for pattern in INTENT_PATTERNS[intent]:
            if re.search(pattern, q_lower, flags=re.IGNORECASE):
                # "Explosion in Beirut" should be incident analysis, not generic location query.
                if intent == "LOCATION_QUERY" and query_has_incident_signal(q):
                    return "INCIDENT_ANALYSIS"
                return intent

    return "INCIDENT_ANALYSIS" if query_has_incident_signal(q) else "ANALYTICS_QUERY"


# =====================================================
# CONVERSATION CONTEXT
# =====================================================

def get_session_id(body):
    return (
        clean_text(body.get("session_id"))
        or request.headers.get("X-Session-ID")
        or request.remote_addr
        or "default"
    )


def get_context(session_id):
    with _context_lock:
        # BUG FIX #9: Return a shallow copy so callers can't accidentally mutate
        # the stored context dict and corrupt future reads.
        return dict(CONVERSATION_CONTEXT.get(session_id, {}))


def update_context(session_id, query, result):
    """BUG FIX #10: Wrapped in lock and switched to dict.get() with fallbacks
    throughout to prevent KeyError on first access."""
    with _context_lock:
        context = CONVERSATION_CONTEXT.get(session_id, {})
        messages = context.get("messages", [])
        # Keep only the last MAX_CONTEXT_MESSAGES
        messages = messages[-(MAX_CONTEXT_MESSAGES - 1):]
        messages.append({
            "role": "user",
            "text": query,
            "time": datetime.utcnow().isoformat()
        })

        intelligence = result.get("intelligence", {}) or {}
        context["messages"] = messages
        context["last_intent"] = intelligence.get("intent")
        context["last_location"] = (
            intelligence.get("location_match_used")
            or intelligence.get("resolved_location")
        )
        context["last_filters"] = intelligence.get("filters") or {}
        context["last_answer_type"] = intelligence.get("source")
        context["last_task"] = intelligence.get("task")

        CONVERSATION_CONTEXT[session_id] = context


# =====================================================
# PHASE 5 — LAYER 8 GEOSPATIAL INTELLIGENCE
# =====================================================

def get_canonical_location(location_name):
    key = normalize_key(location_name)
    if not key:
        return ""
    if key.isdigit():
        return ""
    return alias_dictionary.get(key, clean_text(location_name))


def get_location_name_by_language(canonical, display_language):
    if not canonical:
        return ""
    if canonical not in knowledge_base:
        return canonical

    aliases = knowledge_base[canonical].get("aliases", [])
    if not aliases:
        return canonical

    ar_candidates, latin_candidates = [], []
    for alias in aliases:
        alias_clean = clean_text(alias)
        if not alias_clean or alias_clean.isdigit():
            continue
        if re.search(r"[\u0600-\u06FF]", alias_clean):
            ar_candidates.append(alias_clean)
        else:
            latin_candidates.append(alias_clean)

    if display_language == "ar" and ar_candidates:
        return ar_candidates[0]
    return (latin_candidates or ar_candidates or [canonical])[0]


LOCATION_FALSE_POSITIVE_ALIASES = {
    # EN generic action words that may appear in the geo alias dictionary but are not intended as user locations.
    "activity", "activities", "movement", "movements", "incident", "incidents", "news",
    "report", "reports", "risk", "threat", "threats", "open", "closed", "latest", "recent",
    # AR generic action/event words.
    "حراك", "حركه", "حركة", "حركات", "تحرك", "تحركات", "نشاط", "احداث", "أحداث", "حوادث", "حادث", "اخبار", "أخبار",
    # FR generic action/event words.
    "activite", "activité", "mouvement", "mouvements", "incident", "incidents", "rapport", "rapports", "recents", "récents",
}

LOCATION_PREPOSITION_MARKERS = (
    "in", "at", "near", "around", "within", "inside", "from",
    "في", "ب", "داخل", "قرب", "حول", "من",
    "a", "à", "au", "aux", "dans", "pres", "près", "autour", "en"
)


def _alias_has_location_context(query_key, alias_key):
    """
    Returns True when the alias appears after a location preposition.
    This helps prefer 'جبيل' in 'حراك في جبيل' instead of incorrectly treating 'حراك' as a place.
    """
    for marker in LOCATION_PREPOSITION_MARKERS:
        marker_n = normalize_key(marker)
        if not marker_n:
            continue
        patterns = [
            f" {marker_n} {alias_key} ",
            f" {marker_n}{alias_key} ",
        ]
        padded = f" {query_key} "
        if any(p in padded for p in patterns):
            return True
    return False


def detect_query_location(query, display_language, context=None):
    """
    Layer 8 / geojson-backed location detection.
    Uses the alias_dictionary produced from the geojson knowledge base, but avoids
    false positives from generic words like 'حراك', 'حركات', 'activity', etc.
    """
    ensure_layer8_loaded()

    _empty = {
        "canonical_location": "",
        "display_location": "",
        "matched_alias": "",
        "latitude": None,
        "longitude": None,
        "admin_level": "",
        "priority": 0,
    }

    if not alias_dictionary:
        return _empty

    query_key = normalize_key(query)
    tokens = query_key.split()
    best_alias, best_canonical = "", ""
    best_score, best_len = -1, 0

    for alias_key, canonical in alias_dictionary.items():
        alias_key = normalize_key(alias_key)
        if not alias_key or alias_key.isdigit():
            continue
        if alias_key in LOCATION_FALSE_POSITIVE_ALIASES:
            continue

        # Prevent extracting numbers or generic tokens as locations.
        if alias_key not in tokens and f" {alias_key} " not in f" {query_key} ":
            continue

        kb_entry = knowledge_base.get(canonical, {})
        priority = int(kb_entry.get("priority", 0) or 0)
        has_context = _alias_has_location_context(query_key, alias_key)

        # Score: geo priority + strong boost if the alias follows a location preposition.
        # Length tie-breaker avoids short aliases winning over more specific aliases.
        score = priority + (100 if has_context else 0)

        if score > best_score or (score == best_score and len(alias_key) > best_len):
            best_alias = alias_key
            best_canonical = canonical
            best_score = score
            best_len = len(alias_key)

    if not best_canonical and context:
        last_location = context.get("last_location") or {}
        follow_up_words = ["ones", "those", "them", "same", "there", "only", "بس", "هول", "هدول", "نفس", "هناك"]
        # Only inherit prior location for real follow-up questions, not for unrelated queries.
        if any(w in query_key for w in follow_up_words):
            if isinstance(last_location, dict):
                best_canonical = last_location.get("canonical_location", "")
                best_alias = last_location.get("matched_alias", "")
            elif isinstance(last_location, str):
                best_canonical = last_location
                best_alias = last_location

    if best_canonical:
        kb_entry = knowledge_base.get(best_canonical, {})
        return {
            "canonical_location": best_canonical,
            "display_location": get_location_name_by_language(best_canonical, display_language),
            "matched_alias": best_alias,
            "latitude": kb_entry.get("lat") or kb_entry.get("latitude"),
            "longitude": kb_entry.get("lon") or kb_entry.get("longitude"),
            "admin_level": kb_entry.get("admin_level", ""),
            "priority": kb_entry.get("priority", 0),
        }

    return _empty

# =====================================================
# PHASE 3 — CACHED LAYER 11 / 12 SEMANTIC SEARCH
# =====================================================

@lru_cache(maxsize=512)
def cached_query_embedding(query_text):
    """BUG FIX #13: lru_cache requires hashable arguments.  query_text is a
    str so that's fine, but we must never pass a mutable type here.
    Added an explicit str() coercion as a safety belt."""
    ensure_resources_loaded()
    emb = semantic_model.encode(
        [str(query_text)],
        convert_to_numpy=True,
        normalize_embeddings=True
    )
    emb = normalize_embeddings(emb)
    return emb[0].astype(np.float32)


def semantic_search(query_text, top_k=TOP_K):
    ensure_resources_loaded()
    top_k = min(top_k, len(incidents_df))
    query_embedding = cached_query_embedding(clean_text(query_text))
    scores = np.dot(incident_embeddings, query_embedding)
    top_indexes = np.argpartition(scores, -top_k)[-top_k:]
    top_indexes = top_indexes[np.argsort(scores[top_indexes])[::-1]]
    results = incidents_df.iloc[top_indexes].copy()
    results["semantic_score"] = scores[top_indexes]
    return results.reset_index(drop=True)


def filter_and_rerank_results(results_df, predicted_category, query_location_info):
    ensure_resources_loaded()
    query_canonical_location = query_location_info.get("canonical_location", "")

    rows = []
    for _, row in results_df.iterrows():
        row = row.copy()
        semantic_score = float(row.get("semantic_score", 0) or 0)
        final_score = semantic_score

        row_category = clean_text(row.get("incident_subcategory"))
        if predicted_category:
            final_score += 0.25 if row_category == predicted_category else -0.05

        row_location = clean_text(row.get("location_name"))
        row_canonical = get_canonical_location(row_location)
        if query_canonical_location and row_canonical == query_canonical_location:
            final_score += 0.25

        row["canonical_location"] = row_canonical
        row["final_score"] = final_score
        rows.append(row)

    if not rows:
        return results_df

    reranked = pd.DataFrame(rows)

    if query_canonical_location:
        location_subset = reranked[reranked["canonical_location"] == query_canonical_location]
        if not location_subset.empty:
            reranked = location_subset

    return reranked.sort_values("final_score", ascending=False).reset_index(drop=True)


def serialize_matches(results_df, limit=DISPLAY_TOP_K):
    matches = []
    for rank, (_, r) in enumerate(results_df.head(limit).iterrows(), start=1):
        matches.append({
            "rank": rank,
            "id": json_safe(r.get("id")),
            "incident_category": json_safe(r.get("incident_category")),
            "incident_category_label": humanize_label(r.get("incident_category")),
            "incident_subcategory": json_safe(r.get("incident_subcategory")),
            "incident_subcategory_label": humanize_label(r.get("incident_subcategory")),
            "threat_level": clean_text(r.get("threat_level")).lower(),
            "threat_badge": threat_badge(clean_text(r.get("threat_level"))),
            "location_name": json_safe(r.get("location_name")),
            "canonical_location": json_safe(r.get("canonical_location")),
            "source": json_safe(r.get("source")),
            "source_type": json_safe(r.get("source_type")),
            "article_date": str(r.get("article_date")) if r.get("article_date") else "",
            "latitude": json_safe(r.get("latitude")),
            "longitude": json_safe(r.get("longitude")),
            "map_link": map_link(r.get("latitude"), r.get("longitude")),
            "semantic_score": round(float(r.get("semantic_score", 0) or 0), 4),
            "final_score": round(float(r.get("final_score", r.get("semantic_score", 0)) or 0), 4),
            "text_preview": preview_text(r.get("text"), TEXT_PREVIEW_LIMIT),
        })
    return matches


# =====================================================
# PHASE 6 — ML PREDICTION
# =====================================================

def build_layer2_input(query, language, location_info):
    return pd.DataFrame([{
        "text": query,
        "language": language,
        "admin_level": location_info.get("admin_level") or "UNKNOWN",
        "source_type": "USER_QUERY",
        "admin_loc_score": location_info.get("priority") or 0,
        "text_length": len(query),
    }])


def predict_layer2_category(query, language, location_info):
    ensure_resources_loaded()
    X = build_layer2_input(query, language, location_info)
    pred = layer2_model.predict(X)[0]
    confidence, top_predictions = None, []

    if hasattr(layer2_model, "predict_proba"):
        probs = layer2_model.predict_proba(X)[0]
        classes = layer2_model.classes_
        top_idx = np.argsort(probs)[::-1][:5]
        top_predictions = [
            {
                "category": str(classes[i]),
                "label": humanize_label(classes[i]),
                "confidence": round(float(probs[i]), 4),
            }
            for i in top_idx
        ]
        confidence = top_predictions[0]["confidence"]

    return str(pred), confidence, top_predictions


def has_keywords(query, keywords):
    q = normalize_key(query)
    return int(any(normalize_key(k) in q for k in keywords))


def build_layer6_input(query, language, category, location_info):
    return pd.DataFrame([{
        "text": query,
        "language": language,
        "source_type": "USER_QUERY",
        "admin_level": location_info.get("admin_level") or "UNKNOWN",
        "admin_loc_score": location_info.get("priority") or 0,
        "has_casualties": has_keywords(query, ["قتلى", "جرحى", "مصاب", "injured", "wounded", "killed", "blessés"]),
        "has_actor_tags": has_keywords(query, ["الجيش", "الشرطة", "قوى الأمن", "army", "police", "civil defense"]),
        "has_medical_tags": has_keywords(query, ["مستشفى", "إسعاف", "hospital", "ambulance", "red cross"]),
        "has_location": 1 if location_info.get("canonical_location") else 0,
        "text_length": len(query),
        "target_incident": category,
    }])


def predict_layer6_threat(query, language, category, location_info):
    ensure_resources_loaded()
    X = build_layer6_input(query, language, category, location_info)
    pred_score = layer6_model.predict(X)[0]
    pred_label = threat_score_to_label(pred_score)
    return pred_label, int(pred_score)


# =====================================================
# PHASE 4 / 8 — SMART DATABASE AGENT
# =====================================================

def infer_period_days(query, default=30):
    q = normalize_key(query)

    if any(x in q for x in ("today", "daily", "اليوم", "يومي", "quotidien", "aujourd hui", "aujourdhui")):
        return 1

    if any(x in q for x in ("week", "weekly", "اسبوع", "أسبوع", "hebdomadaire", "semaine")):
        return 7

    if any(x in q for x in ("month", "monthly", "شهر", "شهري", "mensuel", "mois")):
        return 30

    if any(x in q for x in ("year", "yearly", "سنة", "سنه", "عام", "annuel", "annee", "année")):
        return 365

    # English/French/Arabic relative periods
    patterns = [
        r"(?:last|past|previous|within|during|from)\s+(\d{1,4})\s+(?:day|days)",
        r"(?:dernier|derniers|pendant|depuis)\s+(\d{1,4})\s+(?:jour|jours)",
        r"(?:اخر|آخر|خلال|منذ)\s+(\d{1,4})\s+(?:يوم|ايام|أيام)",
        r"\b(\d{1,4})\s+(?:day|days|jour|jours|يوم|ايام|أيام)\b",
    ]
    for pattern in patterns:
        m = re.search(pattern, q)
        if m:
            return parse_positive_int(m.group(1), default, 1, 3650)

    return default

def infer_threat_filter(query, context=None):
    q = normalize_key(query)

    threat_aliases = {
        "critical": ["critical", "very high", "severe", "extreme", "حرج", "خطير جدا", "خطر جدا", "critique"],
        "high": ["high", "high threat", "high risk", "عالي", "مرتفع", "خطير", "élevé", "eleve"],
        "medium": ["medium", "moderate", "متوسط", "moyen"],
        "low": ["low", "low threat", "low risk", "منخفض", "قليل", "faible"],
        "very_low": ["very low", "very low threat", "very low risk", "منخفض جدا", "faible tres", "très faible"],
    }
    for label, aliases in threat_aliases.items():
        for alias in aliases:
            if normalize_key(alias) in q:
                return label

    if context:
        followup_words = ["ones", "those", "same", "only", "them", "هول", "هدول", "نفس", "بس"]
        if len(q.split()) <= 5 and any(w in q for w in followup_words):
            return (context.get("last_filters") or {}).get("threat_level")
    return None


def threat_badge(threat_level):
    t = clean_text(threat_level).lower()
    colors = {
        "critical": "red",
        "high": "orange",
        "medium": "yellow",
        "low": "blue",
        "very_low": "green",
    }
    return {"label": humanize_label(t), "color": colors.get(t, "gray")}


def map_link(lat, lon):
    try:
        if lat in (None, "") or lon in (None, ""):
            return ""
        lat_f, lon_f = float(lat), float(lon)
        return f"https://www.google.com/maps?q={lat_f},{lon_f}"
    except (TypeError, ValueError):
        return ""


def base_incident_where(alias=""):
    p = f"{alias}." if alias else ""
    return f"{p}is_incident = TRUE"


def db_top_categories(days=30, limit=10, location=None, threat_level=None, start_date=None, end_date=None):
    if start_date and end_date:
        conditions = [base_incident_where(), "article_date::date >= :start_date", "article_date::date <= :end_date"]
        params = {"start_date": start_date, "end_date": end_date, "limit": limit}
    else:
        since = get_since_date(days)
        conditions = [base_incident_where(), "article_date >= :since"]
        params = {"since": since, "limit": limit}

    conditions += ["incident_subcategory IS NOT NULL", "incident_subcategory != ''"]
    if location:
        conditions.append("LOWER(location_name) = LOWER(:location)")
        params["location"] = location
    if threat_level:
        conditions.append("LOWER(threat_level) = LOWER(:threat_level)")
        params["threat_level"] = threat_level

    sql = f"""
        SELECT incident_subcategory, COUNT(*) AS count
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        GROUP BY incident_subcategory
        ORDER BY count DESC
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()
    return [{"category": r[0], "label": humanize_label(r[0]), "count": int(r[1])} for r in rows]

def db_threat_distribution(days=30, location=None, start_date=None, end_date=None):
    if start_date and end_date:
        conditions = [base_incident_where(), "article_date::date >= :start_date", "article_date::date <= :end_date"]
        params = {"start_date": start_date, "end_date": end_date}
    else:
        since = get_since_date(days)
        conditions = [base_incident_where(), "article_date >= :since"]
        params = {"since": since}

    conditions += ["threat_level IS NOT NULL", "threat_level != ''"]
    if location:
        conditions.append("LOWER(location_name) = LOWER(:location)")
        params["location"] = location

    sql = f"""
        SELECT LOWER(threat_level) AS threat_level, COUNT(*) AS count
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        GROUP BY LOWER(threat_level)
        ORDER BY CASE LOWER(threat_level)
            WHEN 'critical' THEN 1 WHEN 'high' THEN 2 WHEN 'medium' THEN 3
            WHEN 'low' THEN 4 WHEN 'very_low' THEN 5 ELSE 6 END
    """
    rows = db_execute(sql, params).fetchall()
    return [{"threat_level": r[0], "badge": threat_badge(r[0]), "count": int(r[1])} for r in rows]

def db_critical_incidents(days=30):
    latest_date = get_latest_incident_date()
    since = get_since_date(days)

    sql = f"""
        SELECT COUNT(*)
        FROM {sql_table()}
        WHERE is_incident = TRUE
          AND article_date >= :since
          AND article_date <= :latest_date
          AND LOWER(threat_level) = 'critical'
    """
    row = db_execute(sql, {"since": since, "latest_date": latest_date}).fetchone()
    return {"critical_incidents": int(row[0] or 0)}


def db_count_by_category(start_date, end_date, category=None, location=None, threat_level=None):
    """Counts incidents using explicit historical date ranges."""
    conditions = [
        "is_incident = TRUE",
        "article_date::date >= :start_date",
        "article_date::date <= :end_date"
    ]
    params = {"start_date": start_date, "end_date": end_date}

    if category:
        conditions.append("LOWER(incident_subcategory) = LOWER(:category)")
        params["category"] = category
    if location:
        conditions.append("LOWER(location_name) = LOWER(:location)")
        params["location"] = location
    if threat_level:
        conditions.append("LOWER(threat_level) = LOWER(:threat_level)")
        params["threat_level"] = threat_level

    sql = f"""
        SELECT COUNT(*) AS total
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
    """
    row = db_execute(sql, params).fetchone()
    return {
        "count": int(row[0] or 0),
        "category": category,
        "category_label": humanize_label(category),
        "start_date": start_date,
        "end_date": end_date,
        "location": location,
        "threat_level": threat_level
    }


def db_advanced_count(filters):
    conditions, params = build_advanced_sql_conditions(filters)
    sql = f"""
        SELECT COUNT(*) AS total
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
    """
    row = db_execute(sql, params).fetchone()
    return {"count": int(row[0] or 0), "filters": filters}


def db_advanced_list(filters):
    conditions, params = build_advanced_sql_conditions(filters, include_limit=True)
    sql = f"""
        SELECT id, incident_category, incident_subcategory, threat_level,
               location_name, source_type, source, article_date,
               latitude, longitude, text, casualties, medical_tags, actor_tags
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        ORDER BY article_date DESC NULLS LAST
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()
    return [
        {
            "id": r[0],
            "incident_category": r[1],
            "incident_category_label": humanize_label(r[1]),
            "incident_subcategory": r[2],
            "incident_subcategory_label": humanize_label(r[2]),
            "threat_level": clean_text(r[3]).lower(),
            "threat_badge": threat_badge(r[3]),
            "location_name": r[4],
            "source_type": r[5],
            "source": r[6],
            "article_date": str(r[7]) if r[7] else "",
            "latitude": float(r[8]) if r[8] is not None else None,
            "longitude": float(r[9]) if r[9] is not None else None,
            "map_link": map_link(r[8], r[9]),
            "text_preview": preview_text(r[10], TEXT_PREVIEW_LIMIT),
            "casualties": json_safe(r[11]),
            "medical_tags": json_safe(r[12]),
            "actor_tags": json_safe(r[13]),
        }
        for r in rows
    ]


def db_casualty_summary(filters):
    """Counts incidents with casualty metadata."""
    conditions, params = build_advanced_sql_conditions(filters)
    sql = f"""
        SELECT
            COUNT(*) FILTER (
                WHERE casualties IS NOT NULL
                AND casualties::text NOT IN ('', '0', '[]', '{{}}', 'null', 'None')
            ) AS incidents_with_casualties,
            COUNT(*) AS total_matching_incidents
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
    """
    row = db_execute(sql, params).fetchone()
    return {
        "incidents_with_casualties": int(row[0] or 0),
        "total_matching_incidents": int(row[1] or 0),
        "filters": filters,
        "note": (
            "Casualty metadata count is based on the casualties field presence. "
            "Numeric killed/injured extraction can be added if casualties are stored in fixed columns."
        )
    }


def db_top_locations(days=30, limit=10, threat_level=None, start_date=None, end_date=None):
    if start_date and end_date:
        conditions = [base_incident_where(), "article_date::date >= :start_date", "article_date::date <= :end_date"]
        params = {"start_date": start_date, "end_date": end_date, "limit": limit}
    else:
        since = get_since_date(days)
        conditions = [base_incident_where(), "article_date >= :since"]
        params = {"since": since, "limit": limit}

    conditions += ["location_name IS NOT NULL", "location_name != ''"]
    if threat_level:
        conditions.append("LOWER(threat_level) = LOWER(:threat_level)")
        params["threat_level"] = threat_level

    sql = f"""
        SELECT location_name,
               COUNT(*) AS count,
               AVG(latitude) AS latitude,
               AVG(longitude) AS longitude,
               COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high', 'critical')) AS high_critical
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        GROUP BY location_name
        ORDER BY high_critical DESC, count DESC
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()
    return [{
        "location": r[0], "count": int(r[1]),
        "latitude": float(r[2]) if r[2] is not None else None,
        "longitude": float(r[3]) if r[3] is not None else None,
        "map_link": map_link(r[2], r[3]), "high_critical": int(r[4] or 0),
    } for r in rows]

def db_high_risk_locations(days=30, limit=10):
    latest_date = get_latest_incident_date()
    since = get_since_date(days)

    sql = f"""
        SELECT
            location_name,
            SUM(
                CASE
                    WHEN LOWER(threat_level) = 'critical' THEN 10
                    WHEN LOWER(threat_level) = 'high' THEN 6
                    WHEN LOWER(threat_level) = 'medium' THEN 3
                    WHEN LOWER(threat_level) = 'low' THEN 1
                    ELSE 0
                END
            ) AS risk_score,
            COUNT(*) AS incident_count,
            COUNT(*) FILTER (
                WHERE LOWER(threat_level) IN ('critical', 'high')
            ) AS high_threat_count,
            AVG(latitude) AS latitude,
            AVG(longitude) AS longitude
        FROM {sql_table()}
        WHERE is_incident = TRUE
          AND article_date >= :since
          AND article_date <= :latest_date
          AND location_name IS NOT NULL
          AND location_name <> ''
        GROUP BY location_name
        ORDER BY risk_score DESC, high_threat_count DESC, incident_count DESC
        LIMIT :limit
    """
    rows = db_execute(sql, {"since": since, "latest_date": latest_date, "limit": limit}).fetchall()
    return [
        {
            "location": r[0],
            "risk_score": int(r[1] or 0),
            "incident_count": int(r[2] or 0),
            "high_threat_count": int(r[3] or 0),
            "latitude": float(r[4]) if r[4] is not None else None,
            "longitude": float(r[5]) if r[5] is not None else None,
            "map_link": map_link(r[4], r[5]),
        }
        for r in rows
    ]


def db_latest_incidents(
    days=30,
    limit=10,
    location=None,
    threat_level=None,
    category=None,
    start_date=None,
    end_date=None
):
    if not start_date or not end_date:
        start_date, end_date, _ = infer_date_range("", default_days=days)

    conditions = [
        base_incident_where(),
        "article_date::date >= :start_date",
        "article_date::date <= :end_date"
    ]
    params = {
        "start_date": start_date,
        "end_date": end_date,
        "limit": limit,
    }

    if location:
        conditions.append("LOWER(location_name) = LOWER(:location)")
        params["location"] = location
    if threat_level:
        conditions.append("LOWER(threat_level) = LOWER(:threat_level)")
        params["threat_level"] = threat_level
    if category:
        conditions.append("LOWER(incident_subcategory) = LOWER(:category)")
        params["category"] = category

    sql = f"""
        SELECT id, incident_category, incident_subcategory, threat_level,
               location_name, source_type, source, article_date, latitude, longitude, text
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        ORDER BY article_date DESC NULLS LAST
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()
    return [
        {
            "id": r[0],
            "incident_category": r[1],
            "incident_category_label": humanize_label(r[1]),
            "incident_subcategory": r[2],
            "incident_subcategory_label": humanize_label(r[2]),
            "threat_level": clean_text(r[3]).lower(),
            "threat_badge": threat_badge(r[3]),
            "location_name": r[4],
            "source_type": r[5],
            "source": r[6],
            "article_date": str(r[7]) if r[7] else "",
            "latitude": float(r[8]) if r[8] is not None else None,
            "longitude": float(r[9]) if r[9] is not None else None,
            "map_link": map_link(r[8], r[9]),
            "text_preview": preview_text(r[10], TEXT_PREVIEW_LIMIT),
        }
        for r in rows
    ]


def db_incident_trends(days=30, group_by="day", location=None, threat_level=None):
    since = get_since_date(days)
    trunc = "day" if group_by not in ("week", "month") else group_by
    conditions = [base_incident_where(), "article_date >= :since"]
    params = {"since": since}
    if location:
        conditions.append("LOWER(location_name) = LOWER(:location)")
        params["location"] = location
    if threat_level:
        conditions.append("LOWER(threat_level) = LOWER(:threat_level)")
        params["threat_level"] = threat_level

    sql = f"""
        SELECT DATE_TRUNC('{trunc}', article_date)::date AS period,
               COUNT(*) AS count,
               COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high', 'critical')) AS high_critical
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        GROUP BY period
        ORDER BY period ASC
    """
    rows = db_execute(sql, params).fetchall()
    return [
        {"period": str(r[0]), "count": int(r[1]), "high_critical": int(r[2] or 0)}
        for r in rows
    ]


def db_threat_evolution(days=30):
    since = get_since_date(days)
    sql = f"""
        SELECT
            DATE(article_date) AS period,
            LOWER(threat_level) AS threat_level,
            COUNT(*) AS count
        FROM {sql_table()}
        WHERE is_incident = TRUE
          AND article_date >= :since
          AND threat_level IS NOT NULL
        GROUP BY period, LOWER(threat_level)
        ORDER BY period ASC
    """
    rows = db_execute(sql, {"since": since}).fetchall()
    return [
        {"period": str(r[0]), "threat_level": r[1], "count": int(r[2])}
        for r in rows
    ]


def db_hotspots(days=30, limit=10):
    since = get_since_date(days)
    sql = f"""
        SELECT location_name,
               ROUND(latitude::numeric, 2) AS latitude,
               ROUND(longitude::numeric, 2) AS longitude,
               COUNT(*) AS incident_count,
               COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high', 'critical')) AS high_critical_count,
               COUNT(DISTINCT incident_subcategory) AS category_diversity
        FROM {sql_table()}
        WHERE {base_incident_where()}
          AND article_date >= :since
          AND location_name IS NOT NULL AND location_name != ''
          AND latitude IS NOT NULL AND longitude IS NOT NULL
        GROUP BY location_name, ROUND(latitude::numeric, 2), ROUND(longitude::numeric, 2)
        ORDER BY high_critical_count DESC, incident_count DESC, category_diversity DESC
        LIMIT :limit
    """
    rows = db_execute(sql, {"since": since, "limit": limit}).fetchall()
    return [
        {
            "location": r[0],
            "latitude": float(r[1]) if r[1] is not None else None,
            "longitude": float(r[2]) if r[2] is not None else None,
            "incident_count": int(r[3]),
            "high_critical_count": int(r[4] or 0),
            "category_diversity": int(r[5] or 0),
            "map_link": map_link(r[1], r[2]),
        }
        for r in rows
    ]


def db_emerging_locations(days=30, limit=10):
    latest_date = get_latest_incident_date()
    current_since = (latest_date - timedelta(days=days)).strftime("%Y-%m-%d")
    previous_since = (latest_date - timedelta(days=days * 2)).strftime("%Y-%m-%d")

    sql = f"""
        WITH current_period AS (
            SELECT location_name, COUNT(*) AS current_count
            FROM {sql_table()}
            WHERE {base_incident_where()}
              AND article_date >= :current_since
              AND article_date <= :latest_date
              AND location_name IS NOT NULL
              AND location_name != ''
            GROUP BY location_name
        ),
        previous_period AS (
            SELECT location_name, COUNT(*) AS previous_count
            FROM {sql_table()}
            WHERE {base_incident_where()}
              AND article_date >= :previous_since
              AND article_date < :current_since
              AND location_name IS NOT NULL
              AND location_name != ''
            GROUP BY location_name
        )
        SELECT
            c.location_name,
            c.current_count,
            COALESCE(p.previous_count, 0) AS previous_count,
            c.current_count - COALESCE(p.previous_count, 0) AS increase
        FROM current_period c
        LEFT JOIN previous_period p
            ON LOWER(c.location_name) = LOWER(p.location_name)
        WHERE c.current_count > COALESCE(p.previous_count, 0)
        ORDER BY increase DESC, c.current_count DESC
        LIMIT :limit
    """
    rows = db_execute(sql, {
        "current_since": current_since,
        "previous_since": previous_since,
        "latest_date": latest_date,
        "limit": limit,
    }).fetchall()
    return [
        {
            "location": r[0],
            "current_count": int(r[1]),
            "previous_count": int(r[2]),
            "increase": int(r[3]),
        }
        for r in rows
    ]


def db_report(days=30, mode="standard"):
    latest_date = get_latest_incident_date()
    since = get_since_date(days)

    summary_sql = f"""
        SELECT
            COUNT(*) AS total,
            COUNT(*) FILTER (
                WHERE LOWER(threat_level) IN ('high', 'critical')
            ) AS high_critical,
            COUNT(DISTINCT location_name) AS unique_locations,
            COUNT(DISTINCT incident_subcategory) AS unique_categories,
            MIN(article_date)::date AS start_date,
            MAX(article_date)::date AS end_date
        FROM {sql_table()}
        WHERE {base_incident_where()}
          AND article_date >= :since
          AND article_date <= :latest_date
    """
    row = db_execute(summary_sql, {"since": since, "latest_date": latest_date}).fetchone()
    summary = {
        "total_incidents": int(row[0] or 0) if row else 0,
        "high_critical_incidents": int(row[1] or 0) if row else 0,
        "unique_locations": int(row[2] or 0) if row else 0,
        "unique_categories": int(row[3] or 0) if row else 0,
        "start_date": str(row[4]) if row and row[4] else since,
        "end_date": str(row[5]) if row and row[5] else str(latest_date),
    }

    return {
        "mode": mode,
        "period_days": days,
        "since": since,
        "latest_date": str(latest_date),
        "summary": summary,
        "top_categories": db_top_categories(days=days, limit=10),
        "threat_distribution": db_threat_distribution(days=days),
        "top_locations": db_top_locations(days=days, limit=10),
        "latest_incidents": db_latest_incidents(days=days, limit=10),
        "trends": db_incident_trends(days=days, group_by="day" if days <= 45 else "week"),
        "hotspots": db_hotspots(days=days, limit=10),
        "emerging_locations": db_emerging_locations(days=days, limit=10),
        "forecasting_hook": {
            "available": False,
            "message": "Hook reserved for future Layer forecasting model integration."
        }
    }



def classify_analytics_task(query):
    q = normalize_key(query)
    if is_unsupported_operational_metric(query):
        return "unsupported_metric"
    if is_report_request(query):
        return "report"

    # Listing requests in EN/AR/FR, especially with dates/years, should list incidents.
    if any(x in q for x in (
        "give me", "show me", "list", "return", "get", "donne", "donnez", "donne moi",
        "montre", "montre moi", "affiche", "liste", "اعطني", "اعطيني", "هات", "اعرض"
    )):
        if re.search(r"\b\d{1,4}\b", q) or infer_incident_subcategory(query) or "incident" in q or "حوادث" in q:
            return "latest_incidents"

    if any(x in q for x in (
        "high risk locations", "highest risk", "risk locations", "danger zones", "dangerous locations",
        "most dangerous locations", "highest risk locations", "اخطر المناطق", "أخطر المناطق",
        "المناطق عالية الخطورة", "مناطق الخطر", "lieux les plus dangereux", "zones à risque", "zones a risque"
    )):
        return "high_risk_locations"
    if any(x in q for x in (
        "most reported incident categories", "reported incident categories", "top incident categories",
        "top categories", "common categories", "most common incidents", "most reported incidents",
        "incident categories", "categories this month", "categories", "تصنيفات", "فئات", "اكثر الحوادث", "أكثر الحوادث",
        "catégories", "categories d incidents", "categories d incident"
    )):
        return "top_categories"
    if any(x in q for x in ("how many", "count", "number of", "كم عدد", "قديش", "combien")):
        if infer_incident_subcategory(query) or re.search(r"\b20\d{2}\b", q) or "incident" in q or "حوادث" in q:
            return "count_by_category"
    if any(x in q for x in ("threat evolution", "threat trend", "threat trends", "evolution of threats", "تطور التهديد", "اتجاه التهديد", "évolution des menaces", "evolution des menaces")):
        return "threat_evolution"
    if any(x in q for x in ("threat distribution", "distribution of threats", "توزيع التهديدات", "menace")):
        return "threat_distribution"
    if any(x in q for x in ("critical incidents", "critical threats", "how many critical", "عدد الحوادث الحرجة")):
        return "critical_incidents"
    if any(x in q for x in (
        "top location", "top locations", "affected location", "affected locations", "incident by location",
        "incidents by location", "show incidents by location", "most affected locations", "locations", "اكثر المواقع", "حسب الموقع", "حسب المناطق", "lieux les plus touchés", "lieux les plus touches"
    )):
        return "top_locations"
    if any(x in q for x in ("latest", "recent", "recent incidents", "list incidents", "آخر", "اخر", "derniers", "récent", "recent")):
        return "latest_incidents"
    if any(x in q for x in ("hotspot", "hotspots", "نقاط ساخنة", "points chauds")):
        return "hotspots"
    if any(x in q for x in ("emerging", "new locations", "مواقع ناشئة", "lieux émergents", "lieux emergents")):
        return "emerging_locations"
    if any(x in q for x in ("trend", "trends", "evolution", "اتجاه", "تطور", "tendance")):
        return "trends"
    return "qwen_planner"

def answer_database_agent(query, display_language, context=None, force_report=False):
    days = infer_period_days(query, default=30)
    threat_level = infer_threat_filter(query, context)
    location_info = detect_query_location(query, display_language, context=context)
    location = location_info.get("display_location") or None

    if force_report:
        mode = "executive" if "executive" in query.lower() else "standard"
        data = db_report(days=days, mode=mode)
        answer = format_report_answer(data, display_language)
        return answer, {
            "intent": "REPORT_REQUEST",
            "source": "database_report",
            "data": data,
            "filters": {"days": days, "location": location, "threat_level": threat_level},
            "location_match_used": location_info,
        }

    task = classify_analytics_task(query)

    if task == "threat_distribution":
        data = db_threat_distribution(days=days, location=location)
    elif task == "top_locations":
        data = db_top_locations(days=days, limit=10, threat_level=threat_level)
    elif task == "latest_incidents":
        data = db_latest_incidents(days=days, limit=10, location=location, threat_level=threat_level)
    elif task == "trends":
        data = db_incident_trends(
            days=days,
            group_by="day" if days <= 45 else "week",
            location=location,
            threat_level=threat_level
        )
    elif task == "hotspots":
        data = db_hotspots(days=days, limit=10)
    elif task == "emerging_locations":
        data = db_emerging_locations(days=days, limit=10)
    elif task == "threat_evolution":
        data = db_threat_evolution(days=days)
    elif task == "high_risk_locations":
        data = db_high_risk_locations(days=days, limit=10)
    elif task == "critical_incidents":
        data = db_critical_incidents(days=days)
    else:
        data = db_top_categories(days=days, limit=10, location=location, threat_level=threat_level)

    answer = format_analytics_answer(task, data, days, display_language, location, threat_level)
    return answer, {
        "intent": "ANALYTICS_QUERY",
        "source": "database_agent",
        "task": task,
        "data": data,
        "filters": {"days": days, "location": location, "threat_level": threat_level},
        "location_match_used": location_info,
    }


# =====================================================
# FORMATTERS — TEXT + FRONTEND RICH UI PAYLOAD
# =====================================================

def format_analytics_answer(task, data, days, display_language, location=None, threat_level=None):
    if not data:
        return "No matching incidents were found for the selected filters."

    if task == "advanced_count":
        filters = data.get("filters") or {}
        category = humanize_label(filters.get("category")) if filters.get("category") else "Incidents"
        location_text = f" in {filters.get('location')}" if filters.get("location") else ""
        threat_text = (
            f" with {humanize_label(filters.get('threat_level'))} threat"
            if filters.get("threat_level") else ""
        )

        extra = []
        if filters.get("location_presence"):
            extra.append(filters["location_presence"].replace("_", " "))
        if filters.get("casualty_filter"):
            extra.append(filters["casualty_filter"].replace("_", " "))
        if filters.get("medical_filter"):
            extra.append(filters["medical_filter"].replace("_", " "))
        if filters.get("actor_filter"):
            extra.append(filters["actor_filter"].replace("_", " "))

        extra_text = f"\nApplied filters: {', '.join(extra)}" if extra else ""

        return (
            f"{category}{location_text}{threat_text} "
            f"from {filters.get('start_date', 'N/A')} to {filters.get('end_date', 'N/A')}:\n\n"
            f"Total count: {data['count']}"
            f"{extra_text}"
        )

    if task == "casualty_summary":
        filters = data.get("filters") or {}
        return (
            f"Casualty summary from {filters.get('start_date', 'N/A')} to {filters.get('end_date', 'N/A')}:\n\n"
            f"Matching incidents: {data['total_matching_incidents']}\n"
            f"Incidents with casualty metadata: {data['incidents_with_casualties']}\n\n"
            f"Note: {data['note']}"
        )

    if task == "advanced_list":
        if not data:
            return "No matching incidents were found for the selected filters."

        lines = "\n".join(
            f"{i+1}. [{humanize_label(r.get('threat_level'))}] "
            f"{r.get('incident_subcategory_label', 'Unknown')} — "
            f"{r.get('location_name') or 'Unspecified'} ({r.get('article_date')})\n"
            f"   {r.get('text_preview', '')}"
            for i, r in enumerate(data)
        )
        return f"Filtered incidents found: {len(data)}\n\n{lines}"

    if task == "count_by_category":
        category_label = data.get("category_label") or "Incidents"
        location_text = f" in {location}" if location else ""
        threat_text = f" with {humanize_label(threat_level)} threat" if threat_level else ""
        return (
            f"{category_label}{location_text}{threat_text} "
            f"from {data['start_date']} to {data['end_date']}:\n\n"
            f"Total count: {data['count']}"
        )

    if task == "high_risk_locations":
        lines = "\n".join(
            f"{i+1}. {r['location']} "
            f"(Risk Score: {r['risk_score']}, "
            f"High Threats: {r['high_threat_count']})"
            for i, r in enumerate(data)
        )
        return f"Highest risk locations in Lebanon for the last {days} days:\n\n{lines}"

    scope = f" in {location}" if location else ""
    threat_scope = f" filtered by {humanize_label(threat_level)} threat" if threat_level else ""

    if task == "threat_distribution":
        lines = "\n".join(
            f"{i+1}. {humanize_label(r['threat_level'])}: {r['count']}"
            for i, r in enumerate(data)
        )
        return f"Threat distribution for the last {days} day(s){scope}:\n{lines}"

    if task == "critical_incidents":
        return (
            f"There were {data['critical_incidents']} critical incidents "
            f"in the last {days} days."
        )

    if task == "threat_evolution":
        total = sum(x["count"] for x in data)
        critical = sum(x["count"] for x in data if x["threat_level"] == "critical")
        high = sum(x["count"] for x in data if x["threat_level"] == "high")
        medium = sum(x["count"] for x in data if x["threat_level"] == "medium")
        return (
            f"Threat evolution during the last {days} days:\n\n"
            f"Total incidents analyzed: {total}\n"
            f"Critical threats: {critical}\n"
            f"High threats: {high}\n"
            f"Medium threats: {medium}\n\n"
            f"The threat profile indicates the operational distribution "
            f"of incidents over the selected period."
        )

    if task == "top_locations":
        lines = "\n".join(
            f"{i+1}. {r['location']}: {r['count']} incidents "
            f"({r['high_critical']} high/critical)"
            for i, r in enumerate(data)
        )
        return f"Most affected locations for the last {days} day(s){threat_scope}:\n{lines}"

    if task == "list_filtered_incidents":
        lines = "\n".join(
            f"{i+1}. [{humanize_label(r['threat_level'])}] "
            f"{r['incident_subcategory_label']} — "
            f"{r['location_name']} ({r['article_date']})\n"
            f"   {r['text_preview']}"
            for i, r in enumerate(data)
        )
        return f"Filtered incidents found: {len(data)}\n\n{lines}"

    if task == "latest_incidents":
        lines = "\n".join(
            f"{i+1}. [{humanize_label(r['threat_level'])}] "
            f"{r['incident_subcategory_label']} — "
            f"{r['location_name']} ({r['article_date']})"
            for i, r in enumerate(data[:5])
        )
        return f"Latest incidents for the last {days} day(s){scope}{threat_scope}:\n{lines}"

    if task == "trends":
        if not data:
            return f"No trend data found for the last {days} day(s){scope}{threat_scope}."
        total = sum(r["count"] for r in data)
        peak = max(data, key=lambda x: x["count"])
        return (
            f"Incident trend for the last {days} day(s){scope}{threat_scope}: "
            f"{total} total incidents. Peak period: {peak['period']} "
            f"with {peak['count']} incidents."
        )

    if task == "hotspots":
        lines = "\n".join(
            f"{i+1}. {r['location']}: {r['incident_count']} incidents, "
            f"{r['high_critical_count']} high/critical"
            for i, r in enumerate(data)
        )
        return f"Current hotspots for the last {days} day(s):\n{lines}"

    if task == "emerging_locations":
        lines = "\n".join(
            f"{i+1}. {r['location']}: +{r['increase']} incidents vs previous period"
            for i, r in enumerate(data)
        )
        return f"Emerging locations for the last {days} day(s):\n{lines}"

    if isinstance(data, list) and data and "label" in data[0]:
        lines = "\n".join(
            f"{i+1}. {r['label']}: {r['count']}"
            for i, r in enumerate(data)
        )
        return f"Top incident categories for the last {days} day(s){scope}{threat_scope}:\n{lines}"

    return "I found matching data, but the response formatter does not support this result type yet."


def format_report_answer(data, display_language):
    s = data["summary"]
    cats = "\n".join(f"- {r['label']}: {r['count']}" for r in data["top_categories"][:5])
    locs = "\n".join(f"- {r['location']}: {r['count']} incidents" for r in data["top_locations"][:5])
    return (
        f"CNRS-L Intelligence Report — Last {data['period_days']} day(s)\n\n"
        f"Executive Summary:\n"
        f"- Total incidents: {s['total_incidents']}\n"
        f"- High/Critical incidents: {s['high_critical_incidents']}\n"
        f"- Affected locations: {s['unique_locations']}\n"
        f"- Active incident categories: {s['unique_categories']}\n"
        f"- Period: {s['start_date']} to {s['end_date']}\n\n"
        f"Top Categories:\n{cats}\n\n"
        f"Top Locations:\n{locs}\n\n"
        f"Operational Note: prioritize monitoring locations with repeated high/critical activity "
        f"and increasing category diversity."
    )


def rich_ui_payload(kind, title, data):
    return {
        "kind": kind,
        "title": title,
        "cards": data if isinstance(data, list) else [],
        "table": data if isinstance(data, list) else [],
        "chart": {"type": infer_chart_type(kind), "data": data if isinstance(data, list) else []},
    }


def infer_chart_type(kind):
    if kind in ("threat_distribution", "top_categories"):
        return "donut"
    if kind in ("trends", "threat_evolution"):
        return "line"
    if kind in ("top_locations", "hotspots"):
        return "bar_map"
    return "table"


# =====================================================
# QWEN TOOL PLANNER — BRAIN OF THE ASSISTANT
# =====================================================

def extract_json_object(text_value):
    """BUG FIX #14: Strip Qwen's <think>…</think> reasoning block before
    trying to parse JSON.  Qwen 3 emits a chain-of-thought block wrapped
    in those tags even when /no_think is used in some model versions."""
    text_value = clean_text(text_value)
    # Remove thinking block if present
    text_value = re.sub(r"<think>.*?</think>", "", text_value, flags=re.DOTALL).strip()

    try:
        return json.loads(text_value)
    except (json.JSONDecodeError, ValueError):
        pass

    # Greedy match for the outermost JSON object
    match = re.search(r"\{.*\}", text_value, flags=re.DOTALL)
    if not match:
        return None

    try:
        return json.loads(match.group(0))
    except (json.JSONDecodeError, ValueError):
        return None


def qwen_plan_query(query, display_language, context=None):
    """Qwen acts only as a planner. It chooses which backend tool/layer
    should be executed and returns a JSON plan."""

    context = context or {}

    safe_context = {
        "last_intent": context.get("last_intent"),
        "last_location": context.get("last_location"),
        "last_task": context.get("last_task"),
        "last_filters": context.get("last_filters"),
    }

    planner_prompt = f"""
/no_think

You are the planning brain of the CNRS-L Operational Intelligence Assistant.

Your job is NOT to answer the user.
Your job is ONLY to choose the correct backend tool.
Return ONLY valid JSON.
Do not write explanations.
Do not use markdown.

Available tools:
1. greeting
2. general_qwen
3. general_help
4. top_categories
5. top_locations
6. high_risk_locations
7. critical_incidents
8. threat_distribution
9. threat_evolution
10. incident_trends
11. latest_incidents
12. hotspots
13. emerging_locations
14. location_query
15. report
16. incident_analysis
17. semantic_search
18. count_by_category
19. list_filtered_incidents
20. advanced_count
21. advanced_list
22. casualty_summary

Tool rules:
- Use general_qwen for questions not related to the incident database, news, or Lebanon incidents, such as "what is AI".
- Use general_help for "what can you do" or "tell me about yourself".
- Use top_locations for "show incidents by location", most affected locations, location ranking, or incidents grouped by location.
- Use high_risk_locations for highest-risk locations, dangerous locations, danger zones, or risk ranking.
- Use report for any request asking to generate/create/write a report, brief, executive summary, daily report, weekly report, monthly report, or operational report.
- Use advanced_count for counting with filters: category + date + location + threat + medical + actors + casualties.
- Use advanced_list for "give me/list/show me N incidents" and for filtered incident listing.
- Use casualty_summary for "how many casualties", "total casualties", "number of injured/killed".
- Use count_by_category for simple historical counts like "how many military airstrikes happened in 2020".
- Use incident_analysis only when the user provides a concrete incident sentence to analyze, not for historical counts or analytics.
- Use location_query when the user asks what happened/activity/incidents/movements in a specific Lebanese location, including Arabic like "حركات في بيروت".
- Use general_qwen or general_help for unsupported operational metrics such as average response time if the database fields are unavailable.
- Use report for daily, weekly, monthly, executive, or operational reports.
- Use location_query when the user asks what happened in a specific Lebanese location.

Return this JSON schema exactly:
{{
  "intent": "GREETING | GENERAL_HELP | ANALYTICS_QUERY | LOCATION_QUERY | REPORT_REQUEST | INCIDENT_ANALYSIS",
  "tool": "one tool name from the list",
  "days": number or null,
  "start_date": "YYYY-MM-DD or null",
  "end_date": "YYYY-MM-DD or null",
  "limit": number or null,
  "category": "incident_subcategory or null",
  "location_text": string or null,
  "threat_level": "critical | high | medium | low | very_low | null",
  "location_presence": "with_location | without_location | null",
  "casualty_filter": "with_casualties | without_casualties | null",
  "medical_filter": "with_medical | without_medical | null",
  "actor_filter": "with_actors | without_actors | specific_actor | null",
  "actor_keyword": string or null,
  "needs_qwen_summary": true or false,
  "reason": "short reason"
}}

Interpretation rules:
- You understand English, Arabic, and French. Treat French requests like "Donne moi des incidents de 2020" as database list requests, not general questions.
- Treat Arabic requests like "حوادث في بيروت سنة 2020" as database/location/date requests.
- Date language rules:
  * "in 2020", "in the year 2020", "during 2020", "de 2020", "en 2020", "سنة 2020", "عام 2020" => start_date=2020-01-01 and end_date=2020-12-31.
  * "before 2020", "avant 2020", "قبل 2020" => end_date=2020-12-31.
  * "after 2020", "après 2020", "بعد 2020" => start_date=2020-01-01.
  * "from 1 June 2021 to first of June 2025", "du 1 juin 2021 au 1 juin 2025", "من 1 حزيران 2021 إلى 1 حزيران 2025" => exact date range.
- For "last 7 days", "past 7 days", or "from 7 days", set days to 7.
- For "from 19 days" or "past 19 days", set days to 19.
- For "this week", set days to 7.
- For "this month", set days to 30.
- If the user mentions a year like 2024, set start_date to 2024-01-01 and end_date to 2024-12-31.
- "military airstrike", "airstrike", "airstrikes", "غارة" mean category = "military_airstrike".
- "epidemic", "epidemics", "outbreak", "وباء" mean category = "epidemic".
- "explosion" means category = "industrial_explosion" unless the user clearly says explosive attack.
- "fire" means category = "urban_fire" unless the user clearly says wildfire/forest fire.
- "protest", "demonstration", "تحركات", "حركات" mean category = "civil_unrest_protest".
- "accident" usually means category = "road_transport_accident".
- "high threat", "high risk" mean threat_level = "high".
- "low threat", "low risk" mean threat_level = "low".
- "critical" or "very high risk" mean threat_level = "critical".
- "show me/give me/list N + category" must use advanced_list.
- If a list request does not mention a date, still use advanced_list and let backend search historical records.
- "with medical tags" means medical_filter = "with_medical".
- "with actor tags" means actor_filter = "with_actors".
- "with casualties" means casualty_filter = "with_casualties".
- "without location" means location_presence = "without_location".
- "inside Lebanon" or "with location" means location_presence = "with_location".
- Never invent data.
- Never answer directly.

Conversation context:
{json.dumps(safe_context, ensure_ascii=False, default=str)}

User query:
{query}
"""

    try:
        response = requests.post(
            OLLAMA_URL,
            json={
                "model": OLLAMA_MODEL,
                "prompt": planner_prompt,
                "stream": False,
                "options": {
                    "temperature": 0.0,
                    "num_predict": 350
                },
            },
            timeout=90,
        )
        response.raise_for_status()

        try:
            raw = response.json().get("response", "").strip()
        except (json.JSONDecodeError, ValueError):
            raw = ""

        plan = extract_json_object(raw)

        if not plan:
            return fallback_plan_query(query, context)

        return sanitize_qwen_plan(plan, query, context)

    except requests.exceptions.Timeout:
        return fallback_plan_query(query, context)
    except requests.exceptions.RequestException:
        return fallback_plan_query(query, context)
    except Exception:
        return fallback_plan_query(query, context)


def sanitize_qwen_plan(plan, query, context=None):
    """Makes Qwen's plan safe and normalised."""
    allowed_tools = {
        "greeting", "general_qwen", "general_help",
        "top_categories", "top_locations", "high_risk_locations",
        "critical_incidents", "threat_distribution", "threat_evolution",
        "incident_trends", "latest_incidents", "hotspots", "emerging_locations",
        "location_query", "report", "incident_analysis", "semantic_search",
        "count_by_category", "list_filtered_incidents",
        "advanced_count", "advanced_list", "casualty_summary",
    }

    q = normalize_key(query)
    tool = clean_text(plan.get("tool", "")).lower()

    has_advanced_filters = any([
        infer_location_presence_filter(query),
        infer_casualty_filter(query),
        infer_medical_filter(query),
        (infer_actor_filter(query) or {}).get("mode"),
        infer_threat_filter(query, context),
    ])

    # Hard overrides before accepting Qwen's plan.
    if is_unsupported_operational_metric(query):
        tool = "general_qwen"

    elif is_report_request(query):
        tool = "report"

    elif not is_database_related_query(query):
        tool = "general_qwen"

    elif query_requests_casualty_total(query):
        tool = "casualty_summary"

    elif any(x in q for x in ("give me", "show me", "list", "return", "اعطني", "اعطيني", "هات", "اعرض")):
        # Listing requests with filters must keep the filters.
        tool = "advanced_list" if has_advanced_filters or infer_incident_subcategory(query) else "list_filtered_incidents"

    elif any(x in q for x in ("how many", "count", "number of", "كم عدد", "قديش", "combien")):
        # Counting requests with filters must keep the filters.
        if infer_incident_subcategory(query) or re.search(r"\b20\d{2}\b", q) or has_advanced_filters:
            tool = "advanced_count" if has_advanced_filters else "count_by_category"

    if tool not in allowed_tools:
        fallback_task = classify_analytics_task(query)
        tool = "general_qwen" if fallback_task == "qwen_planner" and not is_database_related_query(query) else fallback_task
        if tool == "qwen_planner":
            tool = "latest_incidents" if query_has_incident_signal(query) else "general_qwen"

    days = parse_positive_int(plan.get("days"), infer_period_days(query, default=30), 1, 3650)
    limit = parse_positive_int(plan.get("limit"), infer_limit(query, default=10), 1, 100)

    start_date = clean_text(plan.get("start_date", ""))
    end_date = clean_text(plan.get("end_date", ""))

    if not start_date or not end_date:
        start_date, end_date, _ = infer_date_range(query, default_days=days)

    category = clean_text(plan.get("category", ""))
    if not category:
        category = infer_incident_subcategory(query)

    threat_level = clean_text(plan.get("threat_level", "")).lower()
    if threat_level not in ("critical", "high", "medium", "low", "very_low"):
        threat_level = infer_threat_filter(query, context)

    actor_info = infer_actor_filter(query) or {}

    location_presence = clean_text(plan.get("location_presence", "")) or infer_location_presence_filter(query)
    casualty_filter = clean_text(plan.get("casualty_filter", "")) or infer_casualty_filter(query)
    medical_filter = clean_text(plan.get("medical_filter", "")) or infer_medical_filter(query)
    actor_filter = clean_text(plan.get("actor_filter", "")) or actor_info.get("mode")
    actor_keyword = clean_text(plan.get("actor_keyword", "")) or actor_info.get("actor_keyword")

    # Normalize invalid filter values.
    if location_presence not in ("with_location", "without_location"):
        location_presence = None
    if casualty_filter not in ("with_casualties", "without_casualties"):
        casualty_filter = None
    if medical_filter not in ("with_medical", "without_medical"):
        medical_filter = None
    if actor_filter not in ("with_actors", "without_actors", "specific_actor"):
        actor_filter = None

    intent = clean_text(plan.get("intent", "")).upper()

    if tool in (
        "count_by_category", "list_filtered_incidents", "advanced_count", "advanced_list",
        "casualty_summary", "top_categories", "top_locations", "high_risk_locations",
        "critical_incidents", "threat_distribution", "threat_evolution", "incident_trends",
        "latest_incidents", "hotspots", "emerging_locations", "semantic_search"
    ):
        intent = "ANALYTICS_QUERY"
    elif tool == "report":
        intent = "REPORT_REQUEST"
    elif tool == "location_query":
        intent = "LOCATION_QUERY"
    elif tool == "incident_analysis":
        intent = "INCIDENT_ANALYSIS"
    elif tool == "greeting":
        intent = "GREETING"
    elif tool in ("general_qwen", "general_help"):
        intent = "GENERAL_HELP"

    return {
        "intent": intent,
        "tool": tool,
        "days": days,
        "start_date": start_date,
        "end_date": end_date,
        "limit": limit,
        "category": category,
        "location_text": clean_text(plan.get("location_text", "")),
        "threat_level": threat_level,
        "needs_qwen_summary": bool(plan.get("needs_qwen_summary", False)),
        "reason": clean_text(plan.get("reason", "")),
        "location_presence": location_presence,
        "casualty_filter": casualty_filter,
        "medical_filter": medical_filter,
        "actor_filter": actor_filter,
        "actor_keyword": actor_keyword,
    }


def fallback_plan_query(query, context=None):
    """Backup rule planner if Qwen planner fails."""
    task = classify_analytics_task(query)
    q = normalize_key(query)

    # Historical count
    if task == "count_by_category":
        filters = infer_advanced_filters(query, context)
        return {
            "intent": "ANALYTICS_QUERY",
            "tool": "advanced_count",
            "days": infer_period_days(query, default=30),
            "start_date": filters["start_date"],
            "end_date": filters["end_date"],
            "limit": filters["limit"],
            "category": filters["category"],
            "location_text": filters["location"],
            "threat_level": filters["threat_level"],
            "location_presence": filters["location_presence"],
            "casualty_filter": filters["casualty_filter"],
            "medical_filter": filters["medical_filter"],
            "actor_filter": filters["actor_filter"],
            "actor_keyword": filters["actor_keyword"],
            "needs_qwen_summary": False,
            "reason": "Advanced historical count detected by fallback router"
        }

    # List N incidents
    if any(x in q for x in (
        "give me", "show me", "list", "return",
        "اعطني", "اعطيني", "هات", "اعرض"
    )):
        filters = infer_advanced_filters(query, context)
        return {
            "intent": "ANALYTICS_QUERY",
            "tool": "advanced_list",
            "days": infer_period_days(query, default=30),
            "start_date": filters["start_date"],
            "end_date": filters["end_date"],
            "limit": filters["limit"],
            "category": filters["category"],
            "location_text": filters["location"],
            "threat_level": filters["threat_level"],
            "location_presence": filters["location_presence"],
            "casualty_filter": filters["casualty_filter"],
            "medical_filter": filters["medical_filter"],
            "actor_filter": filters["actor_filter"],
            "actor_keyword": filters["actor_keyword"],
            "needs_qwen_summary": False,
            "reason": "Advanced filtered list detected by fallback router"
        }

    # Casualty total / metadata question
    if query_requests_casualty_total(query):
        filters = infer_advanced_filters(query, context)
        return {
            "intent": "ANALYTICS_QUERY",
            "tool": "casualty_summary",
            "days": infer_period_days(query, default=30),
            "start_date": filters["start_date"],
            "end_date": filters["end_date"],
            "limit": filters["limit"],
            "category": filters["category"],
            "location_text": filters["location"],
            "threat_level": filters["threat_level"],
            "location_presence": filters["location_presence"],
            "casualty_filter": filters["casualty_filter"],
            "medical_filter": filters["medical_filter"],
            "actor_filter": filters["actor_filter"],
            "actor_keyword": filters["actor_keyword"],
            "needs_qwen_summary": False,
            "reason": "Casualty summary detected by fallback router"
        }

    intent = detect_intent(query, context)

    if intent == "GREETING":
        return {
            "intent": "GREETING", "tool": "greeting",
            "days": None, "start_date": None, "end_date": None,
            "limit": None, "category": None, "location_text": None,
            "threat_level": None, "needs_qwen_summary": False,
            "reason": "Greeting detected by fallback router"
        }

    if intent == "REPORT_REQUEST":
        return {
            "intent": "REPORT_REQUEST", "tool": "report",
            "days": infer_period_days(query, default=30),
            "start_date": None, "end_date": None, "limit": None,
            "category": None, "location_text": None,
            "threat_level": infer_threat_filter(query, context),
            "needs_qwen_summary": False,
            "reason": "Report request detected by fallback router"
        }

    if intent == "LOCATION_QUERY":
        return {
            "intent": "LOCATION_QUERY", "tool": "location_query",
            "days": infer_period_days(query, default=30),
            "start_date": None, "end_date": None, "limit": None,
            "category": None, "location_text": None,
            "threat_level": infer_threat_filter(query, context),
            "needs_qwen_summary": False,
            "reason": "Location query detected by fallback router"
        }

    # Only send to incident analysis if it really sounds like a concrete incident.
    if intent == "INCIDENT_ANALYSIS" and query_has_incident_signal(query):
        return {
            "intent": "INCIDENT_ANALYSIS", "tool": "incident_analysis",
            "days": None, "start_date": None, "end_date": None,
            "limit": None, "category": None, "location_text": None,
            "threat_level": None, "needs_qwen_summary": True,
            "reason": "Incident signal detected by fallback router"
        }

    # Final fallback: general Qwen.
    return {
        "intent": "GENERAL_HELP", "tool": "general_qwen",
        "days": None, "start_date": None, "end_date": None,
        "limit": None, "category": None, "location_text": None,
        "threat_level": None, "needs_qwen_summary": False,
        "reason": "Non-database general question"
    }


def execute_qwen_plan(query, plan, display_language, context=None, use_qwen=True):
    """Executes the safe backend function selected by the Qwen planner."""

    context = context or {}
    tool = plan.get("tool")
    days = plan.get("days") or infer_period_days(query, default=30)
    limit = plan.get("limit") or infer_limit(query, default=10)
    start_date = plan.get("start_date")
    end_date = plan.get("end_date")
    category = plan.get("category") or infer_incident_subcategory(query)
    threat_level = plan.get("threat_level") or infer_threat_filter(query, context)

    if not start_date or not end_date:
        start_date, end_date, _ = infer_date_range(query, default_days=days)

    # ----- GREETING -----
    if tool == "greeting":
        return {
            "answer": greeting_response(display_language),
            "generated_operational_report": "",
            "intelligence": {
                "intent": "GREETING",
                "source": "qwen_planner",
                "planner": plan,
                "pipeline_skipped": ["Layer 2", "Layer 6", "Layer 11", "Layer 12"],
            },
            "top_matches": [],
            "ui": rich_ui_payload("greeting", "CNRS-L Assistant", []),
        }

    # ----- GENERAL HELP -----
    if tool == "general_help":
        answer = (
            "I can help with incident analytics, location intelligence, threat evolution, "
            "critical incident counts, high-risk locations, semantic search, incident analysis, "
            "and operational intelligence reports for Lebanon."
        )
        return {
            "answer": answer,
            "generated_operational_report": answer,
            "intelligence": {
                "intent": "GENERAL_HELP",
                "source": "qwen_planner",
                "planner": plan,
            },
            "top_matches": [],
            "ui": rich_ui_payload("help", "Assistant Capabilities", []),
        }

    # ----- REPORT -----
    if tool == "report":
        data = db_report(days=days, mode="executive" if "executive" in query.lower() else "standard")
        answer = format_report_answer(data, display_language)
        return {
            "answer": answer,
            "generated_operational_report": answer,
            "intelligence": {
                "intent": "REPORT_REQUEST",
                "source": "qwen_planner_database_report",
                "planner": plan,
                "data": data,
                "filters": {"days": days, "threat_level": threat_level},
            },
            "top_matches": data.get("latest_incidents", [])[:DISPLAY_TOP_K],
            "ui": rich_ui_payload("report", "CNRS-L Intelligence Report", data),
        }

    # ----- LOCATION QUERY -----
    if tool == "location_query":
        return run_location_query(query, display_language, context=context, use_qwen=False)

    # ----- INCIDENT ANALYSIS -----
    if tool == "incident_analysis":
        language = detect_language(query)
        location_info = detect_query_location(query, display_language, context=context)
        layer15_result = predict_layer15_incident(query, language, location_info)

        if (
            layer15_result.get("available")
            and layer15_result.get("is_incident") is False
            and not query_has_incident_signal(query)
        ):
            answer = (
                "This text does not appear to describe a concrete operational incident. "
                "Please provide a clearer incident description, location, or event detail."
            )
            return {
                "answer": answer,
                "generated_operational_report": answer,
                "intelligence": {
                    "intent": "INCIDENT_ANALYSIS",
                    "source": "layer15_incident_verification",
                    "planner": plan,
                    "layer15_verification": layer15_result,
                    "pipeline_stopped": True,
                },
                "top_matches": [],
                "ui": rich_ui_payload("incident_verification", "Incident Verification", []),
            }

        result = run_incident_analysis(query, display_language, context=context, use_qwen=use_qwen)
        result["intelligence"]["planner"] = plan
        result["intelligence"]["layer15_verification"] = layer15_result
        return result

    # ----- SEMANTIC SEARCH -----
    if tool == "semantic_search":
        raw_results = semantic_search(query, TOP_K)
        matches = serialize_matches(raw_results, DISPLAY_TOP_K)
        answer = (
            f"I found {len(matches)} related historical incident matches. "
            f"The top results are shown below."
        )
        return {
            "answer": answer,
            "generated_operational_report": answer,
            "intelligence": {
                "intent": "ANALYTICS_QUERY",
                "source": "semantic_search",
                "planner": plan,
                "retrieved_matches": len(matches),
            },
            "top_matches": matches,
            "ui": rich_ui_payload("semantic_search", "Related Historical Incidents", matches),
        }

    # ----- COUNT BY CATEGORY -----
    if tool == "count_by_category":
        location_info = detect_query_location(query, display_language, context=context)
        location = location_info.get("display_location") or None
        data = db_count_by_category(
            start_date=start_date,
            end_date=end_date,
            category=category,
            location=location,
            threat_level=threat_level
        )
        answer = format_analytics_answer(
            "count_by_category", data, days, display_language,
            location=location, threat_level=threat_level
        )
        return {
            "answer": answer,
            "generated_operational_report": answer,
            "intelligence": {
                "intent": "ANALYTICS_QUERY",
                "source": "qwen_planner_database_agent",
                "planner": plan,
                "task": "count_by_category",
                "data": data,
                "filters": {
                    "start_date": start_date, "end_date": end_date,
                    "category": category, "location": location,
                    "threat_level": threat_level, "limit": limit
                },
            },
            "top_matches": [],
            "ui": rich_ui_payload("count_by_category", "Historical Incident Count", []),
        }

    # ----- LIST FILTERED INCIDENTS -----
    if tool == "list_filtered_incidents":
        location_info = detect_query_location(query, display_language, context=context)
        location = location_info.get("display_location") or None
        data = db_latest_incidents(
            limit=limit,
            location=location,
            threat_level=threat_level,
            category=category,
            start_date=start_date,
            end_date=end_date
        )
        answer = format_analytics_answer(
            "list_filtered_incidents", data, days, display_language,
            location=location, threat_level=threat_level
        )
        return {
            "answer": answer,
            "generated_operational_report": answer,
            "intelligence": {
                "intent": "ANALYTICS_QUERY",
                "source": "qwen_planner_database_agent",
                "planner": plan,
                "task": "list_filtered_incidents",
                "data": data,
                "filters": {
                    "start_date": start_date, "end_date": end_date,
                    "category": category, "location": location,
                    "threat_level": threat_level, "limit": limit
                },
            },
            "top_matches": data[:DISPLAY_TOP_K],
            "ui": rich_ui_payload("latest_incidents", "Filtered Incidents", data),
        }

    # ----- GENERAL QWEN FALLBACK -----
    if tool == "general_qwen":
        try:
            answer = call_qwen_general(query, display_language, context=context)
        except Exception:
            answer = (
                "I can answer general questions, but Qwen is not responding right now. "
                "You can still ask me incident database questions, reports, locations, "
                "trends, and threat analytics."
            )
        return {
            "answer": answer,
            "generated_operational_report": answer,
            "intelligence": {
                "intent": "GENERAL_HELP",
                "source": "qwen_general_fallback",
                "planner": plan,
                "pipeline_skipped": [
                    "SQL analytics", "Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12"
                ],
            },
            "top_matches": [],
            "ui": rich_ui_payload("general_qwen", "General Assistant Answer", []),
        }

    # ----- ADVANCED SQL TOOLS -----
    if tool in ("advanced_count", "casualty_summary", "advanced_list"):
        filters = infer_advanced_filters(query, context)

        # Let Qwen plan override inferred values if provided.
        filters["start_date"] = plan.get("start_date") or filters["start_date"]
        filters["end_date"] = plan.get("end_date") or filters["end_date"]
        filters["limit"] = plan.get("limit") or filters["limit"]
        filters["category"] = plan.get("category") or filters["category"]
        filters["threat_level"] = plan.get("threat_level") or filters["threat_level"]
        filters["location_presence"] = plan.get("location_presence") or filters["location_presence"]
        filters["casualty_filter"] = plan.get("casualty_filter") or filters["casualty_filter"]
        filters["medical_filter"] = plan.get("medical_filter") or filters["medical_filter"]
        filters["actor_filter"] = plan.get("actor_filter") or filters["actor_filter"]
        filters["actor_keyword"] = plan.get("actor_keyword") or filters["actor_keyword"]

        if tool == "advanced_count":
            data = db_advanced_count(filters)
            answer = format_analytics_answer(
                "advanced_count", data, days, display_language,
                location=filters.get("location"), threat_level=filters.get("threat_level")
            )
            return {
                "answer": answer,
                "generated_operational_report": answer,
                "intelligence": {
                    "intent": "ANALYTICS_QUERY",
                    "source": "qwen_planner_advanced_sql",
                    "planner": plan,
                    "task": "advanced_count",
                    "data": data,
                    "filters": filters,
                },
                "top_matches": [],
                "ui": rich_ui_payload("advanced_count", "Advanced Incident Count", []),
            }

        if tool == "casualty_summary":
            data = db_casualty_summary(filters)
            answer = format_analytics_answer(
                "casualty_summary", data, days, display_language,
                location=filters.get("location"), threat_level=filters.get("threat_level")
            )
            return {
                "answer": answer,
                "generated_operational_report": answer,
                "intelligence": {
                    "intent": "ANALYTICS_QUERY",
                    "source": "qwen_planner_casualty_sql",
                    "planner": plan,
                    "task": "casualty_summary",
                    "data": data,
                    "filters": filters,
                },
                "top_matches": [],
                "ui": rich_ui_payload("casualty_summary", "Casualty Summary", []),
            }

        if tool == "advanced_list":
            data = db_advanced_list(filters)
            relaxed_note = ""

            if not data and any(filters.get(k) for k in ("medical_filter", "actor_filter", "casualty_filter")):
                relaxed_filters = dict(filters)
                removed = []
                for key in ("medical_filter", "actor_filter", "actor_keyword", "casualty_filter"):
                    if relaxed_filters.get(key):
                        removed.append(key)
                        relaxed_filters[key] = None

                relaxed_data = db_advanced_list(relaxed_filters)
                if relaxed_data:
                    data = relaxed_data
                    filters["relaxed_metadata_filters"] = removed
                    relaxed_note = (
                        "No exact incidents matched the medical/actor/casualty metadata filters. "
                        "Showing the closest matches after relaxing those metadata filters.\n\n"
                    )

            answer = format_analytics_answer(
                "advanced_list", data, days, display_language,
                location=filters.get("location"), threat_level=filters.get("threat_level")
            )
            if relaxed_note:
                answer = relaxed_note + answer

            return {
                "answer": answer,
                "generated_operational_report": answer,
                "intelligence": {
                    "intent": "ANALYTICS_QUERY",
                    "source": "qwen_planner_advanced_sql",
                    "planner": plan,
                    "task": "advanced_list",
                    "data": data,
                    "filters": filters,
                },
                "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [],
                "ui": rich_ui_payload("advanced_list", "Advanced Filtered Incidents", data if isinstance(data, list) else []),
            }

    # ----- SIMPLE ANALYTICS TOOLS -----
    if tool == "top_categories":
        data = db_top_categories(days=days, limit=10, threat_level=threat_level)
        task = "top_categories"
    elif tool == "top_locations":
        data = db_top_locations(days=days, limit=10, threat_level=threat_level)
        task = "top_locations"
    elif tool == "high_risk_locations":
        data = db_high_risk_locations(days=days, limit=10)
        task = "high_risk_locations"
    elif tool == "critical_incidents":
        data = db_critical_incidents(days=days)
        task = "critical_incidents"
    elif tool == "threat_distribution":
        data = db_threat_distribution(days=days)
        task = "threat_distribution"
    elif tool == "threat_evolution":
        data = db_threat_evolution(days=days)
        task = "threat_evolution"
    elif tool == "incident_trends":
        data = db_incident_trends(
            days=days,
            group_by="day" if days <= 45 else "week",
            threat_level=threat_level
        )
        task = "trends"
    elif tool == "latest_incidents":
        data = db_latest_incidents(
            days=days, limit=limit, threat_level=threat_level,
            category=category, start_date=start_date, end_date=end_date
        )
        task = "latest_incidents"
    elif tool == "hotspots":
        data = db_hotspots(days=days, limit=10)
        task = "hotspots"
    elif tool == "emerging_locations":
        data = db_emerging_locations(days=days, limit=10)
        task = "emerging_locations"
    else:
        # BUG FIX #19: Previously the else-branch fell through with data/task
        # undefined, causing NameError in format_analytics_answer.
        data = db_top_categories(days=days, limit=10, threat_level=threat_level)
        task = "top_categories"

    answer = format_analytics_answer(
        task, data, days, display_language,
        location=None, threat_level=threat_level
    )
    return {
        "answer": answer,
        "generated_operational_report": answer,
        "intelligence": {
            "intent": "ANALYTICS_QUERY",
            "source": "qwen_planner_database_agent",
            "planner": plan,
            "task": task,
            "data": data,
            "filters": {"days": days, "threat_level": threat_level},
        },
        "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [],
        "ui": rich_ui_payload(task, "Database Analytics", data if isinstance(data, list) else []),
    }


# =====================================================
# QWEN SUMMARIZATION ONLY WHEN NEEDED
# =====================================================

def call_qwen_general(query, display_language="en", context=None):
    """General chatbot fallback for non-database questions.

    This function intentionally handles very common general questions locally
    before calling Qwen, because tiny local models can sometimes answer with
    short fragments such as "AI stands".
    """
    context = context or {}
    q = normalize_key(query)

    if q in ("what is ai", "what is artificial intelligence", "define ai") or (
        "what is ai" in q or "what is artificial intelligence" in q
    ):
        return (
            "AI, or Artificial Intelligence, is the field of building computer systems "
            "that can perform tasks that normally require human intelligence. "
            "Examples include understanding language, recognizing images, detecting patterns, "
            "making predictions, and helping people make decisions. "
            "In this platform, AI is used to classify incidents, estimate threat levels, "
            "understand Lebanese locations, and retrieve similar historical events."
        )

    if q in ("what is ml", "what is machine learning", "define ml") or (
        "what is ml" in q or "what is machine learning" in q
    ):
        return (
            "ML, or Machine Learning, is a branch of AI where models learn patterns from data "
            "instead of being programmed with fixed rules for every case. A model is trained on examples, "
            "then it can classify, predict, or detect patterns in new data. In this platform, ML is used "
            "to classify incident subcategories, estimate threat levels, and support retrieval of similar historical events."
        )

    safe_context = {
        "last_intent": context.get("last_intent"),
        "last_location": context.get("last_location"),
        "last_task": context.get("last_task"),
    }

    prompt = f"""
/no_think

You are the CNRS-L Operational Intelligence Assistant.

The user asked a general question that does not require SQL, ML layers, or incident retrieval.

Answer normally and clearly.
Use 3 to 6 complete sentences unless the user asks for more.
Do not answer with only a fragment.
If the user asks about your identity, explain that you are a specialized operational intelligence assistant for Lebanon incident intelligence.
Do not invent CNRS database numbers.
Do not pretend you queried the database if you did not.

User question:
{query}

Conversation context:
{json.dumps(safe_context, ensure_ascii=False, default=str)}
"""

    try:
        response = requests.post(
            OLLAMA_URL,
            json={
                "model": OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.25, "num_predict": 500},
            },
            timeout=120,
        )
        response.raise_for_status()
        answer = response.json().get("response", "").strip()
        answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.DOTALL).strip()
    except Exception:
        answer = ""

    if len(answer.split()) < 8:
        return (
            "I can answer general questions, but my strongest role is as the CNRS-L "
            "Operational Intelligence Assistant. I can analyze incident data, locations, "
            "threats, trends, reports, and historical intelligence records related to Lebanon."
        )

    return answer


def call_qwen(query, intelligence, top_matches):
    """Generates a structured operational summary using Qwen."""
    prompt = f"""
/no_think

You are the CNRS-L Operational Intelligence Assistant.
Use only the provided intelligence context. Do not invent incidents, numbers, locations, or sources.
Answer in the same language as the user query.
Keep it professional, concise, and operational.

User query:
{query}

Detected intelligence:
{json.dumps(intelligence, ensure_ascii=False, default=str)}

Top retrieved historical incidents:
{json.dumps(top_matches, ensure_ascii=False, default=str)}

Write with these sections:
1. Incident Type
2. Threat Level
3. Location
4. Operational Assessment
5. Related Historical Incidents
6. Recommended Action
"""
    response = requests.post(
        OLLAMA_URL,
        json={
            "model": OLLAMA_MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.2, "num_predict": 350},
        },
        timeout=120,
    )
    response.raise_for_status()
    # BUG FIX #22: Strip <think> blocks here too.
    answer = response.json().get("response", "").strip()
    return re.sub(r"<think>.*?</think>", "", answer, flags=re.DOTALL).strip()


def generate_rule_operational_summary(category, threat, location, matches_count, display_language):
    category_label = humanize_label(category)
    threat_label = humanize_label(threat)
    location_label = location or "Unspecified"

    if display_language == "ar":
        return (
            f"نوع الحادث: {category_label}\n"
            f"مستوى التهديد: {threat_label}\n"
            f"الموقع: {location_label}\n\n"
            f"التقييم التشغيلي: يشير النص إلى حادث يتطلب متابعة حسب مستوى التهديد والموقع.\n"
            f"حوادث تاريخية مشابهة: {matches_count} نتائج.\n"
            f"الإجراء المقترح: مراقبة النشاط القريب ومقارنة التطورات مع الحوادث المشابهة."
        )

    action_map = {
        "critical": "Immediate Monitoring Required",
        "high": "High Priority Monitoring",
        "medium": "Routine Monitoring",
    }
    action = action_map.get(clean_text(threat).lower(), "Low Priority Monitoring")

    return (
        f"Incident Type: {category_label}\n"
        f"Threat Level: {threat_label}\n"
        f"Location: {location_label}\n\n"
        f"Operational Assessment: The text indicates an incident requiring monitoring "
        f"according to threat level and location.\n"
        f"Related Historical Incidents: {matches_count} matches.\n"
        f"Recommended Action: {action} and compare follow-up activity with similar historical incidents."
    )


# =====================================================
# MAIN PIPELINE
# =====================================================

def run_incident_analysis(query, display_language, context=None, use_qwen=True):
    language = detect_language(query)
    location_info = detect_query_location(query, display_language, context=context)

    predicted_category, category_confidence, top_categories = predict_layer2_category(
        query, language, location_info
    )
    predicted_threat, threat_score = predict_layer6_threat(
        query, language, predicted_category, location_info
    )

    raw_results = semantic_search(query, TOP_K)
    reranked_results = filter_and_rerank_results(raw_results, predicted_category, location_info)
    top_matches = serialize_matches(reranked_results, DISPLAY_TOP_K)

    predicted_location = location_info.get("display_location")
    if not predicted_location and top_matches:
        predicted_location = top_matches[0].get("location_name")

    intelligence = {
        "intent": "INCIDENT_ANALYSIS",
        "source": "ml_pipeline",
        "language": language,
        "display_language": display_language,
        "predicted_incident_subcategory": predicted_category,
        "predicted_incident_subcategory_label": humanize_label(predicted_category),
        "category_confidence": category_confidence,
        "top_category_predictions": top_categories,
        "predicted_threat_level": predicted_threat,
        "predicted_threat_badge": threat_badge(predicted_threat),
        "predicted_threat_score": threat_score,
        "predicted_location": predicted_location,
        "location_match_used": location_info,
        "retrieved_matches": len(top_matches),
        "pipeline": [
            "Layer 8", "Layer 2", "Layer 6", "Layer 11", "Layer 12",
            "Qwen" if use_qwen else "Rule summary"
        ],
    }

    rule_answer = generate_rule_operational_summary(
        predicted_category, predicted_threat, predicted_location, len(top_matches), display_language
    )

    if use_qwen:
        try:
            answer = call_qwen(query, intelligence, top_matches)
            # BUG FIX #23: If Qwen returns an empty string (e.g. all content
            # was inside a <think> block that got stripped), fall back to the
            # rule-based summary instead of returning an empty answer.
            if not clean_text(answer):
                answer = rule_answer
        except Exception:
            answer = rule_answer
    else:
        answer = rule_answer

    return {
        "answer": answer,
        "generated_operational_report": rule_answer,
        "intelligence": intelligence,
        "top_matches": top_matches,
        "ui": rich_ui_payload("incident_analysis", "Operational Incident Analysis", top_matches),
    }


def run_location_query(query, display_language, context=None, use_qwen=False):
    location_info = detect_query_location(query, display_language, context=context)
    location = location_info.get("display_location")
    days = infer_period_days(query, default=30)
    threat_level = infer_threat_filter(query, context)
    start_date, end_date, date_label = infer_date_range(query, default_days=days)
    explicit_date = has_explicit_date_filter(query)

    if not location:
        return {
            "answer": (
                "I could not resolve a Lebanese location from the question. "
                "Please include a city, district, or known alias."
            ),
            "generated_operational_report": "",
            "intelligence": {
                "intent": "LOCATION_QUERY",
                "source": "location_router",
                "location_match_used": location_info,
                "filters": {"days": days, "start_date": start_date, "end_date": end_date, "location": None, "threat_level": threat_level},
            },
            "top_matches": [],
            "ui": rich_ui_payload("location", "Location Intelligence", []),
        }

    if explicit_date:
        incidents = db_latest_incidents(limit=10, location=location, threat_level=threat_level, start_date=start_date, end_date=end_date)
        distribution = db_threat_distribution(location=location, start_date=start_date, end_date=end_date)
        categories = db_top_categories(limit=5, location=location, threat_level=threat_level, start_date=start_date, end_date=end_date)
        period_text = f"{start_date} to {end_date}"
    else:
        incidents = db_latest_incidents(days=days, limit=10, location=location, threat_level=threat_level)
        distribution = db_threat_distribution(days=days, location=location)
        categories = db_top_categories(days=days, limit=5, location=location, threat_level=threat_level)
        period_text = f"last {days} day(s)"

    answer_lines = [
        f"Location intelligence for {location} — {period_text}:",
        f"Total latest records returned: {len(incidents)}",
    ]
    if categories:
        answer_lines.append("Top categories: " + ", ".join(f"{r['label']} ({r['count']})" for r in categories[:3]))
    if distribution:
        answer_lines.append("Threat distribution: " + ", ".join(f"{humanize_label(r['threat_level'])} ({r['count']})" for r in distribution))
    if incidents:
        answer_lines.append("Recent incidents:")
        for i, item in enumerate(incidents[:5], 1):
            answer_lines.append(f"{i}. [{humanize_label(item['threat_level'])}] {item['incident_subcategory_label']} — {item['article_date']}")

    intelligence = {
        "intent": "LOCATION_QUERY",
        "source": "database_location_agent",
        "resolved_location": location_info,
        "location_match_used": location_info,
        "filters": {"days": days, "start_date": start_date, "end_date": end_date, "location": location, "threat_level": threat_level},
        "summary": {"latest_count": len(incidents)},
        "threat_distribution": distribution,
        "top_categories": categories,
    }

    return {
        "answer": "\n".join(answer_lines),
        "generated_operational_report": "\n".join(answer_lines),
        "intelligence": intelligence,
        "top_matches": incidents[:DISPLAY_TOP_K],
        "ui": rich_ui_payload("location", f"Location Intelligence: {location}", incidents),
    }

def is_list_request(query):
    q = normalize_key(query)
    return any(x in q for x in ("give me", "show me", "list", "return", "get", "اعطني", "اعرض", "هات"))


def broaden_filters_for_list_if_no_date(query, filters):
    """
    For filtered examples like "show me 3 epidemic with low risk", CNRS users
    usually expect any matching records, not only the last 30 days. If no date
    is explicitly mentioned, search a wider historical window.
    """
    if is_list_request(query) and not has_explicit_date_filter(query):
        start_date, end_date, label = infer_date_range(query, default_days=3650)
        filters = dict(filters)
        filters["start_date"] = start_date
        filters["end_date"] = end_date
        filters["date_label"] = label
    return filters


def db_advanced_list_with_relaxation(filters):
    """
    Returns (data, used_filters, note). It first tries exact filters, then
    relaxes optional metadata/threat/location filters step by step so the
    assistant remains useful instead of saying no match too often.
    """
    data = db_advanced_list(filters)
    if data:
        return data, filters, ""

    attempts = []

    # 1) relax optional metadata tags
    if any(filters.get(k) for k in ("medical_filter", "actor_filter", "casualty_filter")):
        f = dict(filters)
        removed = []
        for key in ("medical_filter", "actor_filter", "actor_keyword", "casualty_filter"):
            if f.get(key):
                removed.append(key)
                f[key] = None
        attempts.append((f, "No exact incidents matched the medical/actor/casualty metadata filters. Showing closest matches after relaxing those metadata filters."))

    # 2) relax threat but keep category/date/location
    if filters.get("threat_level"):
        f = dict(filters)
        f["threat_level"] = None
        attempts.append((f, "No exact incidents matched the requested threat level. Showing closest matches after relaxing the threat filter."))

    # 3) relax location presence/location if any
    if filters.get("location") or filters.get("location_presence"):
        f = dict(filters)
        f["location"] = None
        f["location_presence"] = None
        attempts.append((f, "No exact incidents matched the requested location filter. Showing closest matches after relaxing the location filter."))

    # 4) keep category only over the same date window
    if filters.get("category"):
        f = dict(filters)
        for key in ("threat_level", "location", "location_presence", "medical_filter", "actor_filter", "actor_keyword", "casualty_filter"):
            f[key] = None
        attempts.append((f, "No exact match found. Showing closest matches for the requested incident category."))

    for f, note in attempts:
        data = db_advanced_list(f)
        if data:
            f["relaxed_from_original"] = True
            return data, f, note + "\n\n"

    return [], filters, ""
def run_ai_assistant(query, display_language=None, use_qwen=True, session_id="default"):
    query = clean_text(query)
    language = detect_language(query)
    if display_language not in ("ar", "en", "fr"):
        display_language = language
    context = get_context(session_id)
    q = normalize_key(query)

    if is_greeting_or_smalltalk(query):
        return {"answer": greeting_response(display_language), "generated_operational_report": "", "intelligence": {"intent": "GREETING", "source": "fast_intent_router", "language": language, "display_language": display_language, "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": [], "ui": rich_ui_payload("greeting", "CNRS-L Assistant", [])}

    if any(x in q for x in ("tell me about yourself", "who are you", "what are you", "what can you do", "about yourself", "introduce yourself", "عرفني عن نفسك", "مين انت", "شو بتعمل", "que peux tu faire", "qui es tu")):
        answer = greeting_response(display_language)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "GENERAL_HELP", "source": "assistant_identity", "pipeline_skipped": ["SQL analytics", "Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12"]}, "top_matches": [], "ui": rich_ui_payload("general_help", "Assistant Introduction", [])}

    if is_unsupported_operational_metric(query):
        answer = unsupported_operational_metric_answer(query, display_language)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "GENERAL_HELP", "source": "unsupported_operational_metric_guard", "task": "unsupported_metric", "pipeline_skipped": ["SQL analytics", "Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12"]}, "top_matches": [], "ui": rich_ui_payload("unsupported_metric", "Unsupported Operational Metric", [])}

    if is_report_request(query):
        days = infer_period_days(query, default=30)
        mode = "executive" if any(x in q for x in ("executive", "تنفيذي", "exécutif", "executif")) else "standard"
        data = db_report(days=days, mode=mode)
        answer = format_report_answer(data, display_language)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "REPORT_REQUEST", "source": "hard_database_report_router", "task": "report", "data": data, "filters": {"days": days, "mode": mode}, "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": data.get("latest_incidents", [])[:DISPLAY_TOP_K], "ui": rich_ui_payload("report", "CNRS-L Intelligence Report", data)}

    db_related = is_database_related_query(query)
    task = classify_analytics_task(query) if db_related else "qwen_planner"

    # Location questions must preserve explicit dates/years.
    if db_related and is_location_activity_query(query, context=context):
        return run_location_query(query, display_language, context=context, use_qwen=False)

    # Direct list requests in EN/AR/FR, especially with a year/date, should not fall to general Qwen.
    list_like = any(x in q for x in ("give me", "show me", "list", "return", "get", "donne", "donnez", "donne moi", "montre", "montre moi", "affiche", "liste", "اعطني", "اعطيني", "هات", "اعرض"))
    if db_related and (list_like or task == "latest_incidents"):
        filters = infer_advanced_filters(query, context)
        filters = broaden_filters_for_list_if_no_date(query, filters)
        data, filters, relaxed_note = db_advanced_list_with_relaxation(filters)
        answer = format_analytics_answer("advanced_list", data, days=infer_period_days(query, default=30), display_language=display_language, location=filters.get("location"), threat_level=filters.get("threat_level"))
        if relaxed_note:
            answer = relaxed_note + answer
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_multilingual_list_router", "task": "advanced_list", "data": data, "filters": filters, "location_match_used": filters.get("location_info"), "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [], "ui": rich_ui_payload("advanced_list", "Advanced Intelligence Query", data if isinstance(data, list) else [])}

    if db_related and task in ("top_categories", "top_locations", "high_risk_locations", "critical_incidents", "threat_distribution", "threat_evolution", "trends", "hotspots", "emerging_locations"):
        days = infer_period_days(query, default=30)
        threat_level = infer_threat_filter(query, context)
        start_date, end_date, _ = infer_date_range(query, default_days=days)
        explicit_date = has_explicit_date_filter(query)
        if task == "top_categories":
            data = db_top_categories(days=days, limit=10, threat_level=threat_level, start_date=start_date if explicit_date else None, end_date=end_date if explicit_date else None)
        elif task == "top_locations":
            data = db_top_locations(days=days, limit=10, threat_level=threat_level, start_date=start_date if explicit_date else None, end_date=end_date if explicit_date else None)
        elif task == "high_risk_locations":
            data = db_high_risk_locations(days=days, limit=10)
        elif task == "critical_incidents":
            data = db_critical_incidents(days=days)
        elif task == "threat_distribution":
            data = db_threat_distribution(days=days, start_date=start_date if explicit_date else None, end_date=end_date if explicit_date else None)
        elif task == "threat_evolution":
            data = db_threat_evolution(days=days)
        elif task == "trends":
            data = db_incident_trends(days=days, group_by="day" if days <= 45 else "week", threat_level=threat_level)
        elif task == "hotspots":
            data = db_hotspots(days=days, limit=10)
        else:
            data = db_emerging_locations(days=days, limit=10)
        answer = format_analytics_answer(task, data, days, display_language, location=None, threat_level=threat_level)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_database_pre_router", "task": task, "data": data, "filters": {"days": days, "start_date": start_date if explicit_date else None, "end_date": end_date if explicit_date else None, "threat_level": threat_level}, "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [], "ui": rich_ui_payload(task, "Database Analytics", data if isinstance(data, list) else [])}

    # Advanced count/casualty questions.
    advanced_trigger = db_related and (
        task == "count_by_category" or query_requests_casualty_total(query) or any(x in q for x in (
            "with casualties", "without casualties", "with location", "without location", "inside lebanon",
            "with medical", "without medical", "medical tags", "actor tags", "with actors", "without actors",
            "army", "police", "civil defense", "avec", "sans", "médical", "medical", "acteurs"
        ))
    )
    if advanced_trigger:
        filters = infer_advanced_filters(query, context)
        filters = broaden_filters_for_list_if_no_date(query, filters)
        if query_requests_casualty_total(query):
            data = db_casualty_summary(filters); adv_task = "casualty_summary"; relaxed_note = ""
        else:
            data = db_advanced_count(filters); adv_task = "advanced_count"; relaxed_note = ""
        answer = format_analytics_answer(adv_task, data, days=infer_period_days(query, default=30), display_language=display_language, location=filters.get("location"), threat_level=filters.get("threat_level"))
        if relaxed_note:
            answer = relaxed_note + answer
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_database_pre_router", "task": adv_task, "data": data, "filters": filters, "location_match_used": filters.get("location_info"), "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [], "ui": rich_ui_payload(adv_task, "Advanced Intelligence Query", data if isinstance(data, list) else [])}

    if not db_related:
        answer = call_qwen_general(query, display_language, context=context)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "GENERAL_HELP", "source": "qwen_general_fallback", "pipeline_skipped": ["SQL analytics", "Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12"]}, "top_matches": [], "ui": rich_ui_payload("general_qwen", "General Assistant Answer", [])}

    # Qwen remains the brain for ambiguous database questions.
    if use_qwen:
        plan = qwen_plan_query(query=query, display_language=display_language, context=context)
    else:
        plan = fallback_plan_query(query, context=context)
    result = execute_qwen_plan(query=query, plan=plan, display_language=display_language, context=context, use_qwen=use_qwen)
    result.setdefault("answer", "")
    if not clean_text(result.get("answer")):
        result["answer"] = "I processed the request, but no text answer was generated."
    result.setdefault("generated_operational_report", result.get("answer", ""))
    result.setdefault("intelligence", {})
    result["intelligence"]["display_language"] = display_language
    result["intelligence"]["detected_language"] = language
    return result

# =====================================================
# CORS / ROUTE HELPERS
# =====================================================

def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Session-ID"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response


def empty_options_response():
    return add_cors_headers(Response(status=204))


def json_response(payload, status=200):
    return add_cors_headers(Response(
        json.dumps(payload, ensure_ascii=False, default=str),
        status=status,
        mimetype="application/json"
    ))


# =====================================================
# ROUTES
# =====================================================

@aiassistant_bp.route("/api/aiassistant/ask", methods=["POST", "OPTIONS"])
@aiassistant_bp.route("/aiassistant/ask", methods=["POST", "OPTIONS"])
def ask_aiassistant():
    if request.method == "OPTIONS":
        return empty_options_response()
    try:
        body = request.get_json(force=True, silent=True) or {}
        query = clean_text(body.get("question"))
        # Frontend language selector compatibility.
        # The React UI may send display_language, display_language_mode, or answer_language.
        # "auto" means no forced answer language.
        display_language = (
            body.get("display_language")
            or body.get("display_language_mode")
            or body.get("answer_language")
        )
        use_qwen = bool(body.get("use_qwen", True))
        session_id = get_session_id(body)

        if not query:
            return json_response({"success": False, "error": "Question is required."}, 400)

        result = run_ai_assistant(query, display_language, use_qwen=use_qwen, session_id=session_id)
        update_context(session_id, query, result)
        return json_response({"success": True, "question": query, "session_id": session_id, **result})

    except Exception as e:
        db.session.rollback()
        return json_response({"success": False, "error": str(e)}, 500)

@aiassistant_bp.route("/api/aiassistant/preview", methods=["POST", "OPTIONS"])
@aiassistant_bp.route("/aiassistant/preview", methods=["POST", "OPTIONS"])
def preview_aiassistant():
    if request.method == "OPTIONS":
        return empty_options_response()
    try:
        body = request.get_json(force=True, silent=True) or {}
        query = clean_text(body.get("question"))
        # Frontend language selector compatibility for preview mode.
        display_language = (
            body.get("display_language")
            or body.get("display_language_mode")
            or body.get("answer_language")
        )
        session_id = get_session_id(body)

        if not query:
            return json_response({"success": False, "error": "Question is required."}, 400)

        result = run_ai_assistant(query, display_language, use_qwen=False, session_id=session_id)
        return json_response({"success": True, "question": query, "session_id": session_id, **result})

    except Exception as e:
        db.session.rollback()
        return json_response({"success": False, "error": str(e)}, 500)

@aiassistant_bp.route("/aiassistant/context/clear", methods=["POST"])
def clear_aiassistant_context():
    body = request.get_json(force=True, silent=True) or {}
    session_id = get_session_id(body)
    with _context_lock:
        CONVERSATION_CONTEXT.pop(session_id, None)
    return jsonify({"success": True, "session_id": session_id, "message": "Conversation context cleared."})


@aiassistant_bp.route("/api/aiassistant/health", methods=["GET"])
@aiassistant_bp.route("/aiassistant/health", methods=["GET"])
def aiassistant_health():
    return jsonify({
        "success": True,
        "resources_loaded": _resources_loaded,
        "db_table": DB_TABLE,
        "layer15_model_exists": os.path.exists(LAYER15_MODEL_PATH),
        "layer15_loaded": _layer15_loaded,
        "layer15_threshold": LAYER15_THRESHOLD,
        "latest_incident_date": str(get_latest_incident_date()),
        "layer2_model_exists": os.path.exists(LAYER2_MODEL_PATH),
        "layer6_model_exists": os.path.exists(LAYER6_MODEL_PATH),
        "layer11_model_exists": os.path.exists(LAYER11_MODEL_DIR),
        "layer12_index_exists": os.path.exists(INCIDENT_INDEX_FILE),
        "semantic_embeddings_exists": os.path.exists(SEMANTIC_EMBEDDINGS_FILE),
        "layer8_kb_exists": os.path.exists(LAYER8_KB_FILE),
        "incidents_loaded": len(incidents_df) if incidents_df is not None else 0,
        "embeddings_shape": list(incident_embeddings.shape) if incident_embeddings is not None else None,
        "ollama_model": OLLAMA_MODEL,
        "top_k": TOP_K,
        "display_top_k": DISPLAY_TOP_K,
        "preview_limit": TEXT_PREVIEW_LIMIT,
    })


@aiassistant_bp.route("/api/aiassistant/resources/load", methods=["POST"])
@aiassistant_bp.route("/aiassistant/resources/load", methods=["POST"])
def load_aiassistant_resources_route():
    try:
        ensure_resources_loaded()
        return jsonify({
            "success": True,
            "message": "AI assistant resources loaded.",
            "incidents_loaded": len(incidents_df) if incidents_df is not None else 0,
            "embeddings_shape": list(incident_embeddings.shape) if incident_embeddings is not None else None,
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


# =====================================================
# SQL ANALYTICS ENDPOINTS
# =====================================================

@aiassistant_bp.route("/api/aiassistant/analytics/categories", methods=["GET"])
@aiassistant_bp.route("/aiassistant/analytics/categories", methods=["GET"])
def analytics_categories():
    try:
        days = parse_positive_int(request.args.get("days"), 30, 1, 3650)
        limit = parse_positive_int(request.args.get("limit"), 10, 1, 100)
        data = db_top_categories(days=days, limit=limit)
        return jsonify({"success": True, "data": data, "days": days})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "error": str(e)}), 500


@aiassistant_bp.route("/api/aiassistant/analytics/threats", methods=["GET"])
@aiassistant_bp.route("/aiassistant/analytics/threats", methods=["GET"])
def analytics_threats():
    try:
        days = parse_positive_int(request.args.get("days"), 30, 1, 3650)
        location = clean_text(request.args.get("location")) or None
        data = db_threat_distribution(days=days, location=location)
        return jsonify({"success": True, "data": data, "days": days, "location": location})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "error": str(e)}), 500


@aiassistant_bp.route("/api/aiassistant/analytics/locations", methods=["GET"])
@aiassistant_bp.route("/aiassistant/analytics/locations", methods=["GET"])
def analytics_locations():
    try:
        days = parse_positive_int(request.args.get("days"), 30, 1, 3650)
        limit = parse_positive_int(request.args.get("limit"), 10, 1, 100)
        threat_level = clean_text(request.args.get("threat_level")) or None
        data = db_top_locations(days=days, limit=limit, threat_level=threat_level)
        return jsonify({"success": True, "data": data, "days": days, "threat_level": threat_level})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "error": str(e)}), 500


@aiassistant_bp.route("/api/aiassistant/analytics/latest", methods=["GET"])
@aiassistant_bp.route("/aiassistant/analytics/latest", methods=["GET"])
def analytics_latest():
    try:
        days = parse_positive_int(request.args.get("days"), 30, 1, 3650)
        limit = parse_positive_int(request.args.get("limit"), 10, 1, 100)
        location = clean_text(request.args.get("location")) or None
        threat_level = clean_text(request.args.get("threat_level")) or None
        data = db_latest_incidents(days=days, limit=limit, location=location, threat_level=threat_level)
        return jsonify({"success": True, "data": data, "count": len(data), "days": days})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "error": str(e)}), 500


@aiassistant_bp.route("/api/aiassistant/analytics/trends", methods=["GET"])
@aiassistant_bp.route("/aiassistant/analytics/trends", methods=["GET"])
def analytics_trends():
    try:
        days = parse_positive_int(request.args.get("days"), 30, 1, 3650)
        group_by = clean_text(request.args.get("group_by")) or ("day" if days <= 45 else "week")
        location = clean_text(request.args.get("location")) or None
        threat_level = clean_text(request.args.get("threat_level")) or None
        data = db_incident_trends(days=days, group_by=group_by, location=location, threat_level=threat_level)
        return jsonify({"success": True, "data": data, "days": days, "group_by": group_by})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "error": str(e)}), 500


@aiassistant_bp.route("/api/aiassistant/analytics/hotspots", methods=["GET"])
@aiassistant_bp.route("/aiassistant/analytics/hotspots", methods=["GET"])
def analytics_hotspots():
    try:
        days = parse_positive_int(request.args.get("days"), 30, 1, 3650)
        limit = parse_positive_int(request.args.get("limit"), 10, 1, 100)
        data = db_hotspots(days=days, limit=limit)
        return jsonify({"success": True, "data": data, "days": days})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "error": str(e)}), 500


@aiassistant_bp.route("/api/aiassistant/analytics/emerging-locations", methods=["GET"])
@aiassistant_bp.route("/aiassistant/analytics/emerging-locations", methods=["GET"])
def analytics_emerging_locations():
    try:
        days = parse_positive_int(request.args.get("days"), 30, 1, 3650)
        limit = parse_positive_int(request.args.get("limit"), 10, 1, 100)
        data = db_emerging_locations(days=days, limit=limit)
        return jsonify({"success": True, "data": data, "days": days})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "error": str(e)}), 500


@aiassistant_bp.route("/api/aiassistant/analytics/report", methods=["GET"])
@aiassistant_bp.route("/aiassistant/analytics/report", methods=["GET"])
def analytics_report():
    try:
        days = parse_positive_int(request.args.get("days"), 30, 1, 3650)
        mode = clean_text(request.args.get("mode")) or "standard"
        data = db_report(days=days, mode=mode)
        return jsonify({"success": True, "data": data})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "error": str(e)}), 500


@aiassistant_bp.route("/api/aiassistant/analytics/report/download", methods=["GET"])
@aiassistant_bp.route("/aiassistant/analytics/report/download", methods=["GET"])
def download_report():
    try:
        days = parse_positive_int(request.args.get("days"), 30, 1, 3650)
        mode = clean_text(request.args.get("mode")) or "standard"
        data = db_report(days=days, mode=mode)
        filename = (
            f"incident_report_{data['since']}_to_"
            f"{datetime.utcnow().strftime('%Y-%m-%d')}.json"
        )
        return Response(
            json.dumps(data, ensure_ascii=False, indent=2, default=str),
            mimetype="application/json",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "error": str(e)}), 500

# =====================================================
# CNRS V7 OVERRIDES — MULTILINGUAL DATE/CATEGORY ROUTING
# =====================================================
# These overrides keep the previous logic but fix French/Arabic historical
# questions that were falling into incident_analysis and ensure SQL answers
# use the requested display language.


def detect_language(text_value):
    text_value = clean_text(text_value)
    low = text_value.lower()
    if re.search(r"[\u0600-\u06FF]", text_value):
        return "ar"
    fr_words = [
        "frappe", "incendie", "explosion", "blessés", "blesse", "signalé",
        "signale", "inondation", "rapport", "menace", "aujourd'hui",
        "donne", "donnez", "moi", "des", "dans", "annee", "année",
        "arrivee", "arrivée", "quand", "quant", "combien", "liste", "montre",
        "affiche", "depuis", "avant", "apres", "après", "entre", "lieux"
    ]
    if any(w in low for w in fr_words):
        return "fr"
    return "en"


def is_list_request(query):
    q = normalize_key(query)
    return any(x in q for x in (
        "give me", "show me", "list", "return", "get", "show", "find",
        "donne", "donnez", "donne moi", "montre", "montre moi", "affiche", "liste",
        "اعطني", "اعطيني", "هات", "اعرض", "ورجيني"
    ))


def is_when_occurrence_query(query):
    q = normalize_key(query)
    return any(x in q for x in (
        "when", "which date", "what date", "quand", "quant", "quelle date",
        "a quelle date", "à quelle date", "arrivee", "arrivée", "arrive", "arrivé",
        "متى", "امتى", "اي تاريخ", "بتاريخ"
    ))


def is_historical_category_question(query):
    q = normalize_key(query)
    return bool(
        infer_incident_subcategory(query)
        and (has_explicit_date_filter(query) or re.search(r"\b20\d{2}\b", q))
        and (
            is_when_occurrence_query(query)
            or is_list_request(query)
            or any(x in q for x in ("how many", "count", "number of", "combien", "كم عدد", "قديش"))
        )
    )


def classify_analytics_task(query):
    q = normalize_key(query)

    if is_unsupported_operational_metric(query):
        return "unsupported_metric"
    if is_report_request(query):
        return "report"

    # Historical category questions should never go to incident_analysis.
    # Example: "Quant/Quand une explosion est arrivée l'année 2021"
    if is_historical_category_question(query):
        if any(x in q for x in ("how many", "count", "number of", "combien", "كم عدد", "قديش")):
            return "count_by_category"
        return "latest_incidents"

    if is_list_request(query):
        if re.search(r"\b\d{1,4}\b", q) or infer_incident_subcategory(query) or any(x in q for x in ("incident", "incidents", "حوادث")):
            return "latest_incidents"

    if any(x in q for x in (
        "high risk locations", "highest risk", "risk locations", "danger zones", "dangerous locations",
        "most dangerous locations", "highest risk locations", "اخطر المناطق", "أخطر المناطق",
        "المناطق عاليه الخطوره", "المناطق عالية الخطورة", "مناطق الخطر",
        "lieux les plus dangereux", "zones a risque", "zones à risque", "lieux a risque", "lieux à risque"
    )):
        return "high_risk_locations"

    if any(x in q for x in (
        "most reported incident categories", "reported incident categories", "top incident categories",
        "top categories", "common categories", "most common incidents", "most reported incidents",
        "incident categories", "categories this month", "categories", "تصنيفات", "فئات",
        "اكثر الحوادث", "أكثر الحوادث", "catégories", "categories d incidents", "categories d incident"
    )):
        return "top_categories"

    if any(x in q for x in ("how many", "count", "number of", "كم عدد", "قديش", "combien")):
        if infer_incident_subcategory(query) or re.search(r"\b20\d{2}\b", q) or any(x in q for x in ("incident", "incidents", "حوادث")):
            return "count_by_category"

    if any(x in q for x in ("threat evolution", "threat trend", "threat trends", "evolution of threats", "تطور التهديد", "اتجاه التهديد", "evolution des menaces", "évolution des menaces")):
        return "threat_evolution"
    if any(x in q for x in ("threat distribution", "distribution of threats", "توزيع التهديدات", "menace", "distribution des menaces")):
        return "threat_distribution"
    if any(x in q for x in ("critical incidents", "critical threats", "how many critical", "عدد الحوادث الحرجة", "incidents critiques")):
        return "critical_incidents"
    if any(x in q for x in (
        "top location", "top locations", "affected location", "affected locations", "incident by location",
        "incidents by location", "show incidents by location", "most affected locations", "locations",
        "اكثر المواقع", "حسب الموقع", "حسب المناطق", "lieux les plus touches", "lieux les plus touchés"
    )):
        return "top_locations"
    if any(x in q for x in ("latest", "recent", "recent incidents", "list incidents", "آخر", "اخر", "derniers", "récent", "recent")):
        return "latest_incidents"
    if any(x in q for x in ("hotspot", "hotspots", "نقاط ساخنة", "points chauds")):
        return "hotspots"
    if any(x in q for x in ("emerging", "new locations", "مواقع ناشئة", "lieux emergents", "lieux émergents")):
        return "emerging_locations"
    if any(x in q for x in ("trend", "trends", "evolution", "اتجاه", "تطور", "tendance")):
        return "trends"
    return "qwen_planner"


def _fmt_period_fr(filters=None, days=None):
    if filters and filters.get("start_date") and filters.get("end_date"):
        return f"du {filters.get('start_date')} au {filters.get('end_date')}"
    return f"des {days} derniers jours"


def _fmt_period_ar(filters=None, days=None):
    if filters and filters.get("start_date") and filters.get("end_date"):
        return f"من {filters.get('start_date')} إلى {filters.get('end_date')}"
    return f"خلال آخر {days} يوم"


def format_analytics_answer(task, data, days, display_language, location=None, threat_level=None):
    if not data:
        if display_language == "fr":
            return "Aucun incident correspondant n'a été trouvé avec les filtres sélectionnés."
        if display_language == "ar":
            return "لم يتم العثور على حوادث مطابقة للفلاتر المحددة."
        return "No matching incidents were found for the selected filters."

    if task == "advanced_list":
        if display_language == "fr":
            lines = "\n".join(
                f"{i+1}. [{humanize_label(r.get('threat_level'))}] {r.get('incident_subcategory_label', 'Unknown')} — {r.get('location_name') or 'Non spécifié'} ({r.get('article_date')})\n   {r.get('text_preview', '')}"
                for i, r in enumerate(data)
            )
            return f"Incidents trouvés: {len(data)}\n\n{lines}"
        if display_language == "ar":
            lines = "\n".join(
                f"{i+1}. [{humanize_label(r.get('threat_level'))}] {r.get('incident_subcategory_label', 'Unknown')} — {r.get('location_name') or 'غير محدد'} ({r.get('article_date')})\n   {r.get('text_preview', '')}"
                for i, r in enumerate(data)
            )
            return f"عدد الحوادث المطابقة: {len(data)}\n\n{lines}"
        lines = "\n".join(
            f"{i+1}. [{humanize_label(r.get('threat_level'))}] {r.get('incident_subcategory_label', 'Unknown')} — {r.get('location_name') or 'Unspecified'} ({r.get('article_date')})\n   {r.get('text_preview', '')}"
            for i, r in enumerate(data)
        )
        return f"Filtered incidents found: {len(data)}\n\n{lines}"

    if task in ("advanced_count", "count_by_category"):
        filters = data.get("filters") or {}
        category = data.get("category_label") or humanize_label(filters.get("category")) if (isinstance(data, dict)) else "Incidents"
        if display_language == "fr":
            loc_txt = f" à {filters.get('location') or location}" if (filters.get("location") or location) else ""
            threat_txt = f" avec menace {humanize_label(filters.get('threat_level') or threat_level)}" if (filters.get("threat_level") or threat_level) else ""
            return f"{category}{loc_txt}{threat_txt} {_fmt_period_fr(filters or data, days)}:\n\nTotal: {data.get('count', 0)}"
        if display_language == "ar":
            loc_txt = f" في {filters.get('location') or location}" if (filters.get("location") or location) else ""
            threat_txt = f" بمستوى تهديد {humanize_label(filters.get('threat_level') or threat_level)}" if (filters.get("threat_level") or threat_level) else ""
            return f"{category}{loc_txt}{threat_txt} {_fmt_period_ar(filters or data, days)}:\n\nالعدد: {data.get('count', 0)}"
        category_label = data.get("category_label") or humanize_label(filters.get("category")) or "Incidents"
        sd = data.get("start_date") or filters.get("start_date") or "N/A"
        ed = data.get("end_date") or filters.get("end_date") or "N/A"
        return f"{category_label} from {sd} to {ed}:\n\nTotal count: {data.get('count', 0)}"

    if task == "top_categories":
        lines = "\n".join(f"{i+1}. {r['label']}: {r['count']}" for i, r in enumerate(data))
        if display_language == "fr":
            return f"Catégories d'incidents les plus signalées ({days} derniers jours):\n{lines}"
        if display_language == "ar":
            return f"أكثر فئات الحوادث تسجيلًا خلال آخر {days} يوم:\n{lines}"
        return f"Top incident categories for the last {days} day(s):\n{lines}"

    if task == "top_locations":
        lines = "\n".join(f"{i+1}. {r['location']}: {r['count']} incidents ({r['high_critical']} high/critical)" for i, r in enumerate(data))
        if display_language == "fr":
            return f"Lieux les plus touchés ({days} derniers jours):\n{lines}"
        if display_language == "ar":
            return f"المواقع الأكثر تأثرًا خلال آخر {days} يوم:\n{lines}"
        return f"Most affected locations for the last {days} day(s):\n{lines}"

    if task == "high_risk_locations":
        lines = "\n".join(f"{i+1}. {r['location']} (Risk Score: {r['risk_score']}, High Threats: {r['high_threat_count']})" for i, r in enumerate(data))
        if display_language == "fr":
            return f"Lieux à risque le plus élevé au Liban ({days} derniers jours):\n\n{lines}"
        if display_language == "ar":
            return f"المواقع الأعلى خطورة في لبنان خلال آخر {days} يوم:\n\n{lines}"
        return f"Highest risk locations in Lebanon for the last {days} days:\n\n{lines}"

    if task == "latest_incidents":
        lines = "\n".join(f"{i+1}. [{humanize_label(r['threat_level'])}] {r['incident_subcategory_label']} — {r['location_name']} ({r['article_date']})" for i, r in enumerate(data[:10]))
        if display_language == "fr":
            return f"Incidents récents trouvés:\n{lines}"
        if display_language == "ar":
            return f"الحوادث المطابقة:\n{lines}"
        return f"Latest matching incidents:\n{lines}"

    # Fallback to compact English-safe response for remaining analytics.
    if isinstance(data, list) and data and "label" in data[0]:
        lines = "\n".join(f"{i+1}. {r['label']}: {r['count']}" for i, r in enumerate(data))
        return f"Top incident categories for the last {days} day(s):\n{lines}"
    return "I found matching data, but the response formatter does not support this result type yet."


def run_location_query(query, display_language, context=None, use_qwen=False):
    location_info = detect_query_location(query, display_language, context=context)
    location = location_info.get("display_location")
    days = infer_period_days(query, default=30)
    threat_level = infer_threat_filter(query, context)
    start_date, end_date, date_label = infer_date_range(query, default_days=days)
    explicit_date = has_explicit_date_filter(query)

    if not location:
        msg = "I could not resolve a Lebanese location from the question. Please include a city, district, or known alias."
        if display_language == "fr":
            msg = "Je n'ai pas pu identifier un lieu libanais dans la question. Veuillez préciser une ville, un district ou un alias connu."
        elif display_language == "ar":
            msg = "لم أتمكن من تحديد موقع لبناني من السؤال. يرجى ذكر مدينة أو قضاء أو اسم معروف."
        return {"answer": msg, "generated_operational_report": "", "intelligence": {"intent": "LOCATION_QUERY", "source": "location_router", "location_match_used": location_info, "filters": {"days": days, "start_date": start_date, "end_date": end_date, "location": None, "threat_level": threat_level}}, "top_matches": [], "ui": rich_ui_payload("location", "Location Intelligence", [])}

    if explicit_date:
        incidents = db_latest_incidents(limit=10, location=location, threat_level=threat_level, start_date=start_date, end_date=end_date)
        distribution = db_threat_distribution(location=location, start_date=start_date, end_date=end_date)
        categories = db_top_categories(limit=5, location=location, threat_level=threat_level, start_date=start_date, end_date=end_date)
        period_text = f"{start_date} to {end_date}"
    else:
        incidents = db_latest_incidents(days=days, limit=10, location=location, threat_level=threat_level)
        distribution = db_threat_distribution(days=days, location=location)
        categories = db_top_categories(days=days, limit=5, location=location, threat_level=threat_level)
        period_text = f"last {days} day(s)"

    if display_language == "fr":
        lines = [f"Renseignement géographique pour {location} — {period_text}:", f"Nombre d'enregistrements récents retournés: {len(incidents)}"]
        if categories:
            lines.append("Catégories principales: " + ", ".join(f"{r['label']} ({r['count']})" for r in categories[:3]))
        if distribution:
            lines.append("Distribution des menaces: " + ", ".join(f"{humanize_label(r['threat_level'])} ({r['count']})" for r in distribution))
        if incidents:
            lines.append("Incidents récents:")
            for i, item in enumerate(incidents[:5], 1):
                lines.append(f"{i}. [{humanize_label(item['threat_level'])}] {item['incident_subcategory_label']} — {item['article_date']}")
    elif display_language == "ar":
        lines = [f"استخبارات الموقع لـ {location} — {period_text}:", f"عدد السجلات المعروضة: {len(incidents)}"]
        if categories:
            lines.append("أهم الفئات: " + ", ".join(f"{r['label']} ({r['count']})" for r in categories[:3]))
        if distribution:
            lines.append("توزيع التهديد: " + ", ".join(f"{humanize_label(r['threat_level'])} ({r['count']})" for r in distribution))
        if incidents:
            lines.append("أحدث الحوادث:")
            for i, item in enumerate(incidents[:5], 1):
                lines.append(f"{i}. [{humanize_label(item['threat_level'])}] {item['incident_subcategory_label']} — {item['article_date']}")
    else:
        lines = [f"Location intelligence for {location} — {period_text}:", f"Total latest records returned: {len(incidents)}"]
        if categories:
            lines.append("Top categories: " + ", ".join(f"{r['label']} ({r['count']})" for r in categories[:3]))
        if distribution:
            lines.append("Threat distribution: " + ", ".join(f"{humanize_label(r['threat_level'])} ({r['count']})" for r in distribution))
        if incidents:
            lines.append("Recent incidents:")
            for i, item in enumerate(incidents[:5], 1):
                lines.append(f"{i}. [{humanize_label(item['threat_level'])}] {item['incident_subcategory_label']} — {item['article_date']}")

    intelligence = {"intent": "LOCATION_QUERY", "source": "database_location_agent", "resolved_location": location_info, "location_match_used": location_info, "filters": {"days": days, "start_date": start_date, "end_date": end_date, "location": location, "threat_level": threat_level}, "summary": {"latest_count": len(incidents)}, "threat_distribution": distribution, "top_categories": categories}
    answer = "\n".join(lines)
    return {"answer": answer, "generated_operational_report": answer, "intelligence": intelligence, "top_matches": incidents[:DISPLAY_TOP_K], "ui": rich_ui_payload("location", f"Location Intelligence: {location}", incidents)}


def run_ai_assistant(query, display_language=None, use_qwen=True, session_id="default"):
    query = clean_text(query)
    language = detect_language(query)
    if display_language not in ("ar", "en", "fr"):
        display_language = language
    context = get_context(session_id)
    q = normalize_key(query)

    if is_greeting_or_smalltalk(query):
        return {"answer": greeting_response(display_language), "generated_operational_report": "", "intelligence": {"intent": "GREETING", "source": "fast_intent_router", "language": language, "display_language": display_language, "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": [], "ui": rich_ui_payload("greeting", "CNRS-L Assistant", [])}

    if any(x in q for x in ("tell me about yourself", "who are you", "what are you", "what can you do", "about yourself", "introduce yourself", "عرفني عن نفسك", "مين انت", "شو بتعمل", "que peux tu faire", "qui es tu")):
        answer = greeting_response(display_language)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "GENERAL_HELP", "source": "assistant_identity", "pipeline_skipped": ["SQL analytics", "Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12"]}, "top_matches": [], "ui": rich_ui_payload("general_help", "Assistant Introduction", [])}

    if is_unsupported_operational_metric(query):
        answer = unsupported_operational_metric_answer(query, display_language)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "GENERAL_HELP", "source": "unsupported_operational_metric_guard", "task": "unsupported_metric", "pipeline_skipped": ["SQL analytics", "Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12"]}, "top_matches": [], "ui": rich_ui_payload("unsupported_metric", "Unsupported Operational Metric", [])}

    if is_report_request(query):
        days = infer_period_days(query, default=30)
        mode = "executive" if any(x in q for x in ("executive", "تنفيذي", "exécutif", "executif")) else "standard"
        data = db_report(days=days, mode=mode)
        answer = format_report_answer(data, display_language)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "REPORT_REQUEST", "source": "hard_database_report_router", "task": "report", "data": data, "filters": {"days": days, "mode": mode}, "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": data.get("latest_incidents", [])[:DISPLAY_TOP_K], "ui": rich_ui_payload("report", "CNRS-L Intelligence Report", data)}

    db_related = is_database_related_query(query) or bool(infer_incident_subcategory(query)) or has_explicit_date_filter(query)
    task = classify_analytics_task(query) if db_related else "qwen_planner"

    if db_related and is_location_activity_query(query, context=context):
        return run_location_query(query, display_language, context=context, use_qwen=False)

    # Historical category questions like French "quand/quant une explosion ... 2021" should list database records.
    if db_related and (is_historical_category_question(query) or (task == "latest_incidents") or is_list_request(query)):
        filters = infer_advanced_filters(query, context)
        filters = broaden_filters_for_list_if_no_date(query, filters)
        data, filters, relaxed_note = db_advanced_list_with_relaxation(filters)
        answer = format_analytics_answer("advanced_list", data, days=infer_period_days(query, default=30), display_language=display_language, location=filters.get("location"), threat_level=filters.get("threat_level"))
        if relaxed_note:
            answer = relaxed_note + answer
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_multilingual_historical_list_router", "task": "advanced_list", "data": data, "filters": filters, "location_match_used": filters.get("location_info"), "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [], "ui": rich_ui_payload("advanced_list", "Advanced Intelligence Query", data if isinstance(data, list) else [])}

    if db_related and task in ("top_categories", "top_locations", "high_risk_locations", "critical_incidents", "threat_distribution", "threat_evolution", "trends", "hotspots", "emerging_locations"):
        days = infer_period_days(query, default=30)
        threat_level = infer_threat_filter(query, context)
        start_date, end_date, _ = infer_date_range(query, default_days=days)
        explicit_date = has_explicit_date_filter(query)
        if task == "top_categories":
            data = db_top_categories(days=days, limit=10, threat_level=threat_level, start_date=start_date if explicit_date else None, end_date=end_date if explicit_date else None)
        elif task == "top_locations":
            data = db_top_locations(days=days, limit=10, threat_level=threat_level, start_date=start_date if explicit_date else None, end_date=end_date if explicit_date else None)
        elif task == "high_risk_locations":
            data = db_high_risk_locations(days=days, limit=10)
        elif task == "critical_incidents":
            data = db_critical_incidents(days=days)
        elif task == "threat_distribution":
            data = db_threat_distribution(days=days, start_date=start_date if explicit_date else None, end_date=end_date if explicit_date else None)
        elif task == "threat_evolution":
            data = db_threat_evolution(days=days)
        elif task == "trends":
            data = db_incident_trends(days=days, group_by="day" if days <= 45 else "week", threat_level=threat_level)
        elif task == "hotspots":
            data = db_hotspots(days=days, limit=10)
        else:
            data = db_emerging_locations(days=days, limit=10)
        answer = format_analytics_answer(task, data, days, display_language, location=None, threat_level=threat_level)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_database_pre_router", "task": task, "data": data, "filters": {"days": days, "start_date": start_date if explicit_date else None, "end_date": end_date if explicit_date else None, "threat_level": threat_level}, "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [], "ui": rich_ui_payload(task, "Database Analytics", data if isinstance(data, list) else [])}

    advanced_trigger = db_related and (task == "count_by_category" or query_requests_casualty_total(query) or any(x in q for x in ("with casualties", "without casualties", "with location", "without location", "inside lebanon", "with medical", "without medical", "medical tags", "actor tags", "with actors", "without actors", "army", "police", "civil defense", "avec", "sans", "médical", "medical", "acteurs")))
    if advanced_trigger:
        filters = infer_advanced_filters(query, context)
        filters = broaden_filters_for_list_if_no_date(query, filters)
        if query_requests_casualty_total(query):
            data = db_casualty_summary(filters); adv_task = "casualty_summary"
        else:
            data = db_advanced_count(filters); adv_task = "advanced_count"
        answer = format_analytics_answer(adv_task, data, days=infer_period_days(query, default=30), display_language=display_language, location=filters.get("location"), threat_level=filters.get("threat_level"))
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_database_pre_router", "task": adv_task, "data": data, "filters": filters, "location_match_used": filters.get("location_info"), "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [], "ui": rich_ui_payload(adv_task, "Advanced Intelligence Query", data if isinstance(data, list) else [])}

    if not db_related:
        answer = call_qwen_general(query, display_language, context=context)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "GENERAL_HELP", "source": "qwen_general_fallback", "pipeline_skipped": ["SQL analytics", "Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12"]}, "top_matches": [], "ui": rich_ui_payload("general_qwen", "General Assistant Answer", [])}

    if use_qwen:
        plan = qwen_plan_query(query=query, display_language=display_language, context=context)
    else:
        plan = fallback_plan_query(query, context=context)
    result = execute_qwen_plan(query=query, plan=plan, display_language=display_language, context=context, use_qwen=use_qwen)
    result.setdefault("answer", "")
    if not clean_text(result.get("answer")):
        result["answer"] = "I processed the request, but no text answer was generated."
    result.setdefault("generated_operational_report", result.get("answer", ""))
    result.setdefault("intelligence", {})
    result["intelligence"]["display_language"] = display_language
    result["intelligence"]["detected_language"] = language
    return result

# =====================================================
# SOURCE AWARENESS PATCH — CNRS V8
# Added after routes intentionally: Python resolves function names at runtime,
# so ask_aiassistant() will use these updated definitions.
# =====================================================

def user_requests_sources(query):
    q = normalize_key(query)
    source_terms = [
        "source", "sources", "source type", "where is this from", "where did this come from",
        "what is the source", "news source", "article source", "telegram source",
        "with source", "with sources", "include source", "show source", "show sources",
        "مصدر", "المصدر", "مصادر", "شو المصدر", "ما المصدر", "مع المصدر", "اعرض المصدر",
        "source", "sources", "origine", "quelle est la source", "avec source", "avec les sources",
        "affiche la source", "afficher la source", "d ou vient", "d'où vient"
    ]
    return any(normalize_key(t) in q for t in source_terms)


def is_source_lookup_query(query):
    q = normalize_key(query)
    lookup_terms = [
        "what is the source", "source of this", "source of the news", "source of this news",
        "where is this from", "where did this come from", "give me the source", "show me the source",
        "ما مصدر", "شو مصدر", "شو المصدر", "ما المصدر", "مصدر هذا", "مصدر الخبر", "المصدر لهذا",
        "quelle est la source", "source de cette", "source de ce", "donne moi la source", "affiche la source",
    ]
    return any(normalize_key(t) in q for t in lookup_terms)


def source_label(item):
    st = clean_text(item.get("source_type") or item.get("sourceType"))
    s = clean_text(item.get("source"))
    if st and s:
        return f"{humanize_label(st)} — {s}"
    if s:
        return s
    if st:
        return humanize_label(st)
    return "Unknown source"


def source_line(item, display_language="en"):
    label = source_label(item)
    if display_language == "ar":
        return f"المصدر: {label}"
    if display_language == "fr":
        return f"Source: {label}"
    return f"Source: {label}"


def parse_requested_result_number(query):
    q = normalize_key(query)
    patterns = [
        r"(?:number|no|item|incident|result|news)\s*(\d{1,2})",
        r"#\s*(\d{1,2})",
        r"(?:رقم|الخبر|الحادث|النتيجة)\s*(\d{1,2})",
        r"(?:numero|numéro|incident|resultat|résultat)\s*(\d{1,2})",
    ]
    for p in patterns:
        m = re.search(p, q)
        if m:
            return parse_positive_int(m.group(1), None, 1, 100)
    return None


def extract_source_candidate_text(query):
    text_value = clean_text(query)
    # Remove common source-question wrappers but keep pasted news text.
    patterns = [
        r"(?i)what\s+is\s+the\s+source\s+of\s+(this\s+news|this\s+incident|this)?",
        r"(?i)source\s+of\s+(this\s+news|this\s+incident|this)?",
        r"(?i)where\s+is\s+this\s+from\??",
        r"(?i)give\s+me\s+the\s+source\s+of",
        r"(?i)show\s+me\s+the\s+source\s+of",
        r"ما\s+مصدر\s+(هذا\s+الخبر|هذا|الخبر)?",
        r"شو\s+المصدر\s*(لهذا\s+الخبر|لهذا|للخبر)?",
        r"مصدر\s+(هذا\s+الخبر|هذا|الخبر)?",
        r"(?i)quelle\s+est\s+la\s+source\s+de\s+(cette\s+nouvelle|cet\s+incident|ceci|cela)?",
        r"(?i)donne\s+moi\s+la\s+source\s+de",
        r"(?i)affiche\s+la\s+source\s+de",
    ]
    for p in patterns:
        text_value = re.sub(p, " ", text_value).strip()
    return clean_text(text_value)


def normalize_for_match(value):
    return normalize_key(value)[:1000]


def item_match_score(query_text, item):
    needle = normalize_for_match(query_text)
    if not needle:
        return 0
    hay_parts = [
        item.get("text_preview"), item.get("text"), item.get("source"), item.get("location_name"),
        item.get("incident_subcategory"), item.get("incident_subcategory_label"), item.get("article_date"),
    ]
    hay = normalize_for_match(" ".join(clean_text(x) for x in hay_parts if x))
    if not hay:
        return 0
    if needle in hay:
        return 100
    if hay in needle:
        return 90
    # Token overlap fallback.
    n_tokens = [t for t in needle.split() if len(t) >= 3]
    if not n_tokens:
        return 0
    overlap = sum(1 for t in n_tokens if t in hay)
    return int((overlap / max(len(n_tokens), 1)) * 80)


def get_context_last_results(context):
    if not context:
        return []
    results = context.get("last_results") or []
    return results if isinstance(results, list) else []


def find_source_in_context(query, context):
    results = get_context_last_results(context)
    if not results:
        return []

    requested_number = parse_requested_result_number(query)
    if requested_number and 1 <= requested_number <= len(results):
        return [results[requested_number - 1]]

    candidate_text = extract_source_candidate_text(query)
    if candidate_text and len(candidate_text) >= 10:
        scored = [(item_match_score(candidate_text, item), item) for item in results]
        scored = [(score, item) for score, item in scored if score >= 25]
        scored.sort(key=lambda x: x[0], reverse=True)
        if scored:
            return [item for _, item in scored[:5]]

    # If the user says "this news/source" after one result, return it.
    q = normalize_key(query)
    if len(results) == 1 or any(x in q for x in ["this", "this news", "this incident", "هذا", "هيدا", "الخبر", "cette", "ceci"]):
        return results[: min(len(results), 5)]

    return results[:5]


def db_find_source_candidates(query, limit=5):
    candidate = extract_source_candidate_text(query)
    candidate = clean_text(candidate)
    if not candidate:
        return []

    params = {"limit": limit}
    conditions = [base_incident_where()]

    # Strong exact-ish text preview search.
    if len(candidate) >= 25:
        short = candidate[:180]
        conditions.append("LOWER(text) LIKE LOWER(:snippet)")
        params["snippet"] = f"%{short}%"
    else:
        tokens = [t for t in normalize_key(candidate).split() if len(t) >= 4]
        tokens = tokens[:5]
        if not tokens:
            return []
        for idx, tok in enumerate(tokens):
            conditions.append(f"LOWER(text) LIKE LOWER(:tok{idx})")
            params[f"tok{idx}"] = f"%{tok}%"

    sql = f"""
        SELECT id, incident_category, incident_subcategory, threat_level,
               location_name, source_type, source, article_date, latitude, longitude, text
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        ORDER BY article_date DESC NULLS LAST
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()
    return [
        {
            "id": r[0],
            "incident_category": r[1],
            "incident_category_label": humanize_label(r[1]),
            "incident_subcategory": r[2],
            "incident_subcategory_label": humanize_label(r[2]),
            "threat_level": clean_text(r[3]).lower(),
            "threat_badge": threat_badge(r[3]),
            "location_name": r[4],
            "source_type": r[5],
            "source": r[6],
            "article_date": str(r[7]) if r[7] else "",
            "latitude": float(r[8]) if r[8] is not None else None,
            "longitude": float(r[9]) if r[9] is not None else None,
            "map_link": map_link(r[8], r[9]),
            "text_preview": preview_text(r[10], TEXT_PREVIEW_LIMIT),
        }
        for r in rows
    ]


def format_source_lookup_answer(items, display_language="en", from_context=True):
    if not items:
        if display_language == "ar":
            return "لم أتمكن من تحديد مصدر هذا الخبر. أرسل نص الخبر كما ظهر في النتيجة أو رقم الحادث من القائمة السابقة."
        if display_language == "fr":
            return "Je n'ai pas pu identifier la source de cette information. Copiez le texte de l'incident ou indiquez son numéro dans la liste précédente."
        return "I could not identify the source of that news. Paste the incident text or specify the result number from the previous list."

    lines = []
    for i, item in enumerate(items, 1):
        category = item.get("incident_subcategory_label") or humanize_label(item.get("incident_subcategory"))
        location = item.get("location_name") or "Unspecified"
        date = item.get("article_date") or "Unknown date"
        src = source_label(item)
        preview = item.get("text_preview") or ""
        if display_language == "ar":
            lines.append(f"{i}. {category} — {location} — {date}\n   المصدر: {src}\n   مقتطف: {preview}")
        elif display_language == "fr":
            lines.append(f"{i}. {category} — {location} — {date}\n   Source: {src}\n   Extrait: {preview}")
        else:
            lines.append(f"{i}. {category} — {location} — {date}\n   Source: {src}\n   Preview: {preview}")

    header = "Source information" if display_language == "en" else ("معلومات المصدر" if display_language == "ar" else "Informations sur la source")
    if from_context:
        if display_language == "ar":
            header += " من آخر النتائج المعروضة"
        elif display_language == "fr":
            header += " depuis les derniers résultats affichés"
        else:
            header += " from the last displayed results"
    return f"{header}:\n" + "\n".join(lines)


def answer_source_lookup(query, display_language="en", context=None):
    context = context or {}
    items = find_source_in_context(query, context)
    from_context = bool(items)
    if not items:
        items = db_find_source_candidates(query, limit=5)
        from_context = False
    answer = format_source_lookup_answer(items, display_language, from_context=from_context)
    return {
        "answer": answer,
        "generated_operational_report": answer,
        "intelligence": {
            "intent": "SOURCE_LOOKUP",
            "source": "context_or_database_source_lookup",
            "task": "source_lookup",
            "matched_from_context": from_context,
            "data": items,
        },
        "top_matches": items[:DISPLAY_TOP_K],
        "ui": rich_ui_payload("source_lookup", "Source Lookup", items),
    }


def update_context(session_id, query, result):
    """Updated context memory: stores last displayed result rows so users can ask
    follow-up questions such as 'what is the source of this news?' or 'source of #2'."""
    with _context_lock:
        context = CONVERSATION_CONTEXT.get(session_id, {})
        messages = context.get("messages", [])
        messages = messages[-(MAX_CONTEXT_MESSAGES - 1):]
        messages.append({"role": "user", "text": query, "time": datetime.utcnow().isoformat()})

        intelligence = result.get("intelligence", {}) or {}
        context["messages"] = messages
        context["last_intent"] = intelligence.get("intent")
        context["last_location"] = intelligence.get("location_match_used") or intelligence.get("resolved_location")
        context["last_filters"] = intelligence.get("filters") or {}
        context["last_answer_type"] = intelligence.get("source")
        context["last_task"] = intelligence.get("task")

        # Store visible result rows from top_matches first, then intelligence.data.
        last_results = []
        if isinstance(result.get("top_matches"), list) and result.get("top_matches"):
            last_results = result.get("top_matches")[:20]
        else:
            data = intelligence.get("data")
            if isinstance(data, list):
                last_results = data[:20]
            elif isinstance(data, dict):
                for key in ("latest_incidents", "data", "items"):
                    if isinstance(data.get(key), list):
                        last_results = data.get(key)[:20]
                        break
        if last_results:
            context["last_results"] = last_results

        CONVERSATION_CONTEXT[session_id] = context


def format_analytics_answer(task, data, days, display_language, location=None, threat_level=None):
    if not data:
        if display_language == "fr":
            return "Aucun incident correspondant n'a été trouvé avec les filtres sélectionnés."
        if display_language == "ar":
            return "لم يتم العثور على حوادث مطابقة للفلاتر المحددة."
        return "No matching incidents were found for the selected filters."

    def _with_source(item, lang):
        return "\n   " + source_line(item, lang) if (item.get("source") or item.get("source_type")) else ""

    if task == "advanced_list":
        if display_language == "fr":
            lines = "\n".join(
                f"{i+1}. [{humanize_label(r.get('threat_level'))}] {r.get('incident_subcategory_label', 'Unknown')} — {r.get('location_name') or 'Non spécifié'} ({r.get('article_date')})\n   {r.get('text_preview', '')}{_with_source(r, display_language)}"
                for i, r in enumerate(data)
            )
            return f"Incidents trouvés: {len(data)}\n\n{lines}"
        if display_language == "ar":
            lines = "\n".join(
                f"{i+1}. [{humanize_label(r.get('threat_level'))}] {r.get('incident_subcategory_label', 'Unknown')} — {r.get('location_name') or 'غير محدد'} ({r.get('article_date')})\n   {r.get('text_preview', '')}{_with_source(r, display_language)}"
                for i, r in enumerate(data)
            )
            return f"عدد الحوادث المطابقة: {len(data)}\n\n{lines}"
        lines = "\n".join(
            f"{i+1}. [{humanize_label(r.get('threat_level'))}] {r.get('incident_subcategory_label', 'Unknown')} — {r.get('location_name') or 'Unspecified'} ({r.get('article_date')})\n   {r.get('text_preview', '')}{_with_source(r, display_language)}"
            for i, r in enumerate(data)
        )
        return f"Filtered incidents found: {len(data)}\n\n{lines}"

    if task in ("advanced_count", "count_by_category"):
        filters = data.get("filters") or {}
        category = data.get("category_label") or humanize_label(filters.get("category")) if isinstance(data, dict) else "Incidents"
        if display_language == "fr":
            loc_txt = f" à {filters.get('location') or location}" if (filters.get("location") or location) else ""
            threat_txt = f" avec menace {humanize_label(filters.get('threat_level') or threat_level)}" if (filters.get("threat_level") or threat_level) else ""
            return f"{category}{loc_txt}{threat_txt} {_fmt_period_fr(filters or data, days)}:\n\nTotal: {data.get('count', 0)}"
        if display_language == "ar":
            loc_txt = f" في {filters.get('location') or location}" if (filters.get("location") or location) else ""
            threat_txt = f" بمستوى تهديد {humanize_label(filters.get('threat_level') or threat_level)}" if (filters.get("threat_level") or threat_level) else ""
            return f"{category}{loc_txt}{threat_txt} {_fmt_period_ar(filters or data, days)}:\n\nالعدد: {data.get('count', 0)}"
        category_label = data.get("category_label") or humanize_label(filters.get("category")) or "Incidents"
        sd = data.get("start_date") or filters.get("start_date") or "N/A"
        ed = data.get("end_date") or filters.get("end_date") or "N/A"
        return f"{category_label} from {sd} to {ed}:\n\nTotal count: {data.get('count', 0)}"

    if task == "top_categories":
        lines = "\n".join(f"{i+1}. {r['label']}: {r['count']}" for i, r in enumerate(data))
        if display_language == "fr":
            return f"Catégories d'incidents les plus signalées ({days} derniers jours):\n{lines}"
        if display_language == "ar":
            return f"أكثر فئات الحوادث تسجيلًا خلال آخر {days} يوم:\n{lines}"
        return f"Top incident categories for the last {days} day(s):\n{lines}"

    if task == "top_locations":
        lines = "\n".join(f"{i+1}. {r['location']}: {r['count']} incidents ({r['high_critical']} high/critical)" for i, r in enumerate(data))
        if display_language == "fr":
            return f"Lieux les plus touchés ({days} derniers jours):\n{lines}"
        if display_language == "ar":
            return f"المواقع الأكثر تأثرًا خلال آخر {days} يوم:\n{lines}"
        return f"Most affected locations for the last {days} day(s):\n{lines}"

    if task == "high_risk_locations":
        lines = "\n".join(f"{i+1}. {r['location']} (Risk Score: {r['risk_score']}, High Threats: {r['high_threat_count']})" for i, r in enumerate(data))
        if display_language == "fr":
            return f"Lieux à risque le plus élevé au Liban ({days} derniers jours):\n\n{lines}"
        if display_language == "ar":
            return f"المواقع الأعلى خطورة في لبنان خلال آخر {days} يوم:\n\n{lines}"
        return f"Highest risk locations in Lebanon for the last {days} days:\n\n{lines}"

    if task == "latest_incidents":
        lines = "\n".join(
            f"{i+1}. [{humanize_label(r['threat_level'])}] {r['incident_subcategory_label']} — {r['location_name']} ({r['article_date']}){_with_source(r, display_language)}"
            for i, r in enumerate(data[:10])
        )
        if display_language == "fr":
            return f"Incidents récents trouvés:\n{lines}"
        if display_language == "ar":
            return f"الحوادث المطابقة:\n{lines}"
        return f"Latest matching incidents:\n{lines}"

    if isinstance(data, list) and data and "label" in data[0]:
        lines = "\n".join(f"{i+1}. {r['label']}: {r['count']}" for i, r in enumerate(data))
        return f"Top incident categories for the last {days} day(s):\n{lines}"
    return "I found matching data, but the response formatter does not support this result type yet."


def run_location_query(query, display_language, context=None, use_qwen=False):
    location_info = detect_query_location(query, display_language, context=context)
    location = location_info.get("display_location")
    days = infer_period_days(query, default=30)
    threat_level = infer_threat_filter(query, context)
    start_date, end_date, date_label = infer_date_range(query, default_days=days)
    explicit_date = has_explicit_date_filter(query)

    if not location:
        msg = "I could not resolve a Lebanese location from the question. Please include a city, district, or known alias."
        if display_language == "fr":
            msg = "Je n'ai pas pu identifier un lieu libanais dans la question. Veuillez préciser une ville, un district ou un alias connu."
        elif display_language == "ar":
            msg = "لم أتمكن من تحديد موقع لبناني من السؤال. يرجى ذكر مدينة أو قضاء أو اسم معروف."
        return {"answer": msg, "generated_operational_report": "", "intelligence": {"intent": "LOCATION_QUERY", "source": "location_router", "location_match_used": location_info, "filters": {"days": days, "start_date": start_date, "end_date": end_date, "location": None, "threat_level": threat_level}}, "top_matches": [], "ui": rich_ui_payload("location", "Location Intelligence", [])}

    if explicit_date:
        incidents = db_latest_incidents(limit=10, location=location, threat_level=threat_level, start_date=start_date, end_date=end_date)
        distribution = db_threat_distribution(location=location, start_date=start_date, end_date=end_date)
        categories = db_top_categories(limit=5, location=location, threat_level=threat_level, start_date=start_date, end_date=end_date)
        period_text = f"{start_date} to {end_date}"
    else:
        incidents = db_latest_incidents(days=days, limit=10, location=location, threat_level=threat_level)
        distribution = db_threat_distribution(days=days, location=location)
        categories = db_top_categories(days=days, limit=5, location=location, threat_level=threat_level)
        period_text = f"last {days} day(s)"

    if display_language == "fr":
        lines = [f"Renseignement géographique pour {location} — {period_text}:", f"Nombre d'enregistrements récents retournés: {len(incidents)}"]
        if categories:
            lines.append("Catégories principales: " + ", ".join(f"{r['label']} ({r['count']})" for r in categories[:3]))
        if distribution:
            lines.append("Distribution des menaces: " + ", ".join(f"{humanize_label(r['threat_level'])} ({r['count']})" for r in distribution))
        if incidents:
            lines.append("Incidents récents:")
            for i, item in enumerate(incidents[:5], 1):
                lines.append(f"{i}. [{humanize_label(item['threat_level'])}] {item['incident_subcategory_label']} — {item['article_date']}\n   {source_line(item, display_language)}")
    elif display_language == "ar":
        lines = [f"استخبارات الموقع لـ {location} — {period_text}:", f"عدد السجلات المعروضة: {len(incidents)}"]
        if categories:
            lines.append("أهم الفئات: " + ", ".join(f"{r['label']} ({r['count']})" for r in categories[:3]))
        if distribution:
            lines.append("توزيع التهديد: " + ", ".join(f"{humanize_label(r['threat_level'])} ({r['count']})" for r in distribution))
        if incidents:
            lines.append("أحدث الحوادث:")
            for i, item in enumerate(incidents[:5], 1):
                lines.append(f"{i}. [{humanize_label(item['threat_level'])}] {item['incident_subcategory_label']} — {item['article_date']}\n   {source_line(item, display_language)}")
    else:
        lines = [f"Location intelligence for {location} — {period_text}:", f"Total latest records returned: {len(incidents)}"]
        if categories:
            lines.append("Top categories: " + ", ".join(f"{r['label']} ({r['count']})" for r in categories[:3]))
        if distribution:
            lines.append("Threat distribution: " + ", ".join(f"{humanize_label(r['threat_level'])} ({r['count']})" for r in distribution))
        if incidents:
            lines.append("Recent incidents:")
            for i, item in enumerate(incidents[:5], 1):
                lines.append(f"{i}. [{humanize_label(item['threat_level'])}] {item['incident_subcategory_label']} — {item['article_date']}\n   {source_line(item, display_language)}")

    intelligence = {"intent": "LOCATION_QUERY", "source": "database_location_agent", "resolved_location": location_info, "location_match_used": location_info, "filters": {"days": days, "start_date": start_date, "end_date": end_date, "location": location, "threat_level": threat_level}, "summary": {"latest_count": len(incidents)}, "threat_distribution": distribution, "top_categories": categories, "data": incidents}
    answer = "\n".join(lines)
    return {"answer": answer, "generated_operational_report": answer, "intelligence": intelligence, "top_matches": incidents[:DISPLAY_TOP_K], "ui": rich_ui_payload("location", f"Location Intelligence: {location}", incidents)}


def run_ai_assistant(query, display_language=None, use_qwen=True, session_id="default"):
    query = clean_text(query)
    language = detect_language(query)
    if display_language not in ("ar", "en", "fr"):
        display_language = language
    context = get_context(session_id)
    q = normalize_key(query)

    if is_greeting_or_smalltalk(query):
        return {"answer": greeting_response(display_language), "generated_operational_report": "", "intelligence": {"intent": "GREETING", "source": "fast_intent_router", "language": language, "display_language": display_language, "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": [], "ui": rich_ui_payload("greeting", "CNRS-L Assistant", [])}

    # Source lookup must happen before general/database routing so follow-up
    # questions like "what is the source of this news?" work reliably.
    if is_source_lookup_query(query):
        return answer_source_lookup(query, display_language, context=context)

    if any(x in q for x in ("tell me about yourself", "who are you", "what are you", "what can you do", "about yourself", "introduce yourself", "عرفني عن نفسك", "مين انت", "شو بتعمل", "que peux tu faire", "qui es tu")):
        answer = greeting_response(display_language)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "GENERAL_HELP", "source": "assistant_identity", "pipeline_skipped": ["SQL analytics", "Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12"]}, "top_matches": [], "ui": rich_ui_payload("general_help", "Assistant Introduction", [])}

    if is_unsupported_operational_metric(query):
        answer = unsupported_operational_metric_answer(query, display_language)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "GENERAL_HELP", "source": "unsupported_operational_metric_guard", "task": "unsupported_metric", "pipeline_skipped": ["SQL analytics", "Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12"]}, "top_matches": [], "ui": rich_ui_payload("unsupported_metric", "Unsupported Operational Metric", [])}

    if is_report_request(query):
        days = infer_period_days(query, default=30)
        mode = "executive" if any(x in q for x in ("executive", "تنفيذي", "exécutif", "executif")) else "standard"
        data = db_report(days=days, mode=mode)
        answer = format_report_answer(data, display_language)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "REPORT_REQUEST", "source": "hard_database_report_router", "task": "report", "data": data, "filters": {"days": days, "mode": mode}, "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": data.get("latest_incidents", [])[:DISPLAY_TOP_K], "ui": rich_ui_payload("report", "CNRS-L Intelligence Report", data)}

    db_related = is_database_related_query(query) or bool(infer_incident_subcategory(query)) or has_explicit_date_filter(query)
    task = classify_analytics_task(query) if db_related else "qwen_planner"

    if db_related and is_location_activity_query(query, context=context):
        return run_location_query(query, display_language, context=context, use_qwen=False)

    if db_related and (is_historical_category_question(query) or (task == "latest_incidents") or is_list_request(query)):
        filters = infer_advanced_filters(query, context)
        filters = broaden_filters_for_list_if_no_date(query, filters)
        data, filters, relaxed_note = db_advanced_list_with_relaxation(filters)
        answer = format_analytics_answer("advanced_list", data, days=infer_period_days(query, default=30), display_language=display_language, location=filters.get("location"), threat_level=filters.get("threat_level"))
        if relaxed_note:
            answer = relaxed_note + answer
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_multilingual_historical_list_router", "task": "advanced_list", "data": data, "filters": filters, "location_match_used": filters.get("location_info"), "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [], "ui": rich_ui_payload("advanced_list", "Advanced Intelligence Query", data if isinstance(data, list) else [])}

    if db_related and task in ("top_categories", "top_locations", "high_risk_locations", "critical_incidents", "threat_distribution", "threat_evolution", "trends", "hotspots", "emerging_locations"):
        days = infer_period_days(query, default=30)
        threat_level = infer_threat_filter(query, context)
        start_date, end_date, _ = infer_date_range(query, default_days=days)
        explicit_date = has_explicit_date_filter(query)
        if task == "top_categories":
            data = db_top_categories(days=days, limit=10, threat_level=threat_level, start_date=start_date if explicit_date else None, end_date=end_date if explicit_date else None)
        elif task == "top_locations":
            data = db_top_locations(days=days, limit=10, threat_level=threat_level, start_date=start_date if explicit_date else None, end_date=end_date if explicit_date else None)
        elif task == "high_risk_locations":
            data = db_high_risk_locations(days=days, limit=10)
        elif task == "critical_incidents":
            data = db_critical_incidents(days=days)
        elif task == "threat_distribution":
            data = db_threat_distribution(days=days, start_date=start_date if explicit_date else None, end_date=end_date if explicit_date else None)
        elif task == "threat_evolution":
            data = db_threat_evolution(days=days)
        elif task == "trends":
            data = db_incident_trends(days=days, group_by="day" if days <= 45 else "week", threat_level=threat_level)
        elif task == "hotspots":
            data = db_hotspots(days=days, limit=10)
        else:
            data = db_emerging_locations(days=days, limit=10)
        answer = format_analytics_answer(task, data, days, display_language, location=None, threat_level=threat_level)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_database_pre_router", "task": task, "data": data, "filters": {"days": days, "start_date": start_date if explicit_date else None, "end_date": end_date if explicit_date else None, "threat_level": threat_level}, "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [], "ui": rich_ui_payload(task, "Database Analytics", data if isinstance(data, list) else [])}

    advanced_trigger = db_related and (task == "count_by_category" or query_requests_casualty_total(query) or any(x in q for x in ("with casualties", "without casualties", "with location", "without location", "inside lebanon", "with medical", "without medical", "medical tags", "actor tags", "with actors", "without actors", "army", "police", "civil defense", "avec", "sans", "médical", "medical", "acteurs")))
    if advanced_trigger:
        filters = infer_advanced_filters(query, context)
        filters = broaden_filters_for_list_if_no_date(query, filters)
        if query_requests_casualty_total(query):
            data = db_casualty_summary(filters); adv_task = "casualty_summary"
        else:
            data = db_advanced_count(filters); adv_task = "advanced_count"
        answer = format_analytics_answer(adv_task, data, days=infer_period_days(query, default=30), display_language=display_language, location=filters.get("location"), threat_level=filters.get("threat_level"))
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_database_pre_router", "task": adv_task, "data": data, "filters": filters, "location_match_used": filters.get("location_info"), "pipeline_skipped": ["Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12", "Qwen"]}, "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [], "ui": rich_ui_payload(adv_task, "Advanced Intelligence Query", data if isinstance(data, list) else [])}

    if not db_related:
        answer = call_qwen_general(query, display_language, context=context)
        return {"answer": answer, "generated_operational_report": answer, "intelligence": {"intent": "GENERAL_HELP", "source": "qwen_general_fallback", "pipeline_skipped": ["SQL analytics", "Layer 1.5", "Layer 2", "Layer 6", "Layer 11", "Layer 12"]}, "top_matches": [], "ui": rich_ui_payload("general_qwen", "General Assistant Answer", [])}

    if use_qwen:
        plan = qwen_plan_query(query=query, display_language=display_language, context=context)
    else:
        plan = fallback_plan_query(query, context=context)
    result = execute_qwen_plan(query=query, plan=plan, display_language=display_language, context=context, use_qwen=use_qwen)
    result.setdefault("answer", "")
    if not clean_text(result.get("answer")):
        result["answer"] = "I processed the request, but no text answer was generated."
    result.setdefault("generated_operational_report", result.get("answer", ""))
    result.setdefault("intelligence", {})
    result["intelligence"]["display_language"] = display_language
    result["intelligence"]["detected_language"] = language
    return result

# =====================================================
# CNRS V10 PATCH — SOURCE FILTERS + STRONG DATE RANGES
# Appended overrides intentionally: Python resolves names at runtime.
# =====================================================

def parse_loose_date(text_value):
    """Robust EN/FR/AR date parser.

    Supports yyyy-mm-dd, dd/mm/yyyy, dd-mm-yyyy, dd mm yyyy,
    and text dates like 1 June 2021 / 1 juin 2021 / 1 حزيران 2021.
    """
    raw = _normalize_date_text(text_value)
    if not raw:
        return None

    # IMPORTANT: run numeric date regex on raw before normalize_key removes / and -.
    m = re.search(r"\b(20\d{2})[/-](\d{1,2})[/-](\d{1,2})\b", raw)
    if m:
        y, mo, d = map(int, m.groups())
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    # Lebanese/French style: day/month/year using /, -, or spaces.
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b", raw)
    if m:
        d, mo, y = map(int, m.groups())
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    q = normalize_key(raw)

    # Also support normalized dates where separators became spaces: 1 1 2019.
    m = re.search(r"\b(\d{1,2})\s+(\d{1,2})\s+(20\d{2})\b", q)
    if m:
        d, mo, y = map(int, m.groups())
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    m = re.search(r"\b(20\d{2})\s+(\d{1,2})\s+(\d{1,2})\b", q)
    if m:
        y, mo, d = map(int, m.groups())
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    months = {
        "january": 1, "jan": 1, "janvier": 1, "كانون الثاني": 1, "يناير": 1,
        "february": 2, "feb": 2, "fevrier": 2, "février": 2, "شباط": 2, "فبراير": 2,
        "march": 3, "mar": 3, "mars": 3, "اذار": 3, "آذار": 3, "مارس": 3,
        "april": 4, "apr": 4, "avril": 4, "نيسان": 4, "ابريل": 4, "أبريل": 4,
        "may": 5, "mai": 5, "ايار": 5, "أيار": 5, "مايو": 5,
        "june": 6, "jun": 6, "juin": 6, "حزيران": 6, "يونيو": 6,
        "july": 7, "jul": 7, "juillet": 7, "تموز": 7, "يوليو": 7,
        "august": 8, "aug": 8, "aout": 8, "août": 8, "اب": 8, "آب": 8, "اغسطس": 8, "أغسطس": 8,
        "september": 9, "sep": 9, "septembre": 9, "ايلول": 9, "أيلول": 9, "سبتمبر": 9,
        "october": 10, "oct": 10, "octobre": 10, "تشرين الاول": 10, "تشرين الأول": 10, "اكتوبر": 10, "أكتوبر": 10,
        "november": 11, "nov": 11, "novembre": 11, "تشرين الثاني": 11, "نوفمبر": 11,
        "december": 12, "dec": 12, "decembre": 12, "décembre": 12, "كانون الاول": 12, "كانون الأول": 12, "ديسمبر": 12,
    }
    months_norm = {normalize_key(k): v for k, v in months.items()}

    ordinal_words = {
        "first": 1, "premier": 1, "premiere": 1, "première": 1,
        "second": 2, "deuxieme": 2, "deuxième": 2,
        "third": 3, "troisieme": 3, "troisième": 3,
        "اول": 1, "الأول": 1, "الاول": 1,
    }
    for word, num in ordinal_words.items():
        q = re.sub(rf"\b{normalize_key(word)}\b", str(num), q)

    month_pattern = "|".join(sorted(map(re.escape, months_norm.keys()), key=len, reverse=True))

    m = re.search(rf"\b(\d{{1,2}})(?:\s+(?:of|de|du|من))?\s+({month_pattern})\s+(20\d{{2}})\b", q)
    if m:
        d = int(m.group(1)); mo = months_norm.get(m.group(2)); y = int(m.group(3))
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    m = re.search(rf"\b({month_pattern})\s+(\d{{1,2}})\s+(20\d{{2}})\b", q)
    if m:
        mo = months_norm.get(m.group(1)); d = int(m.group(2)); y = int(m.group(3))
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    return None


def infer_date_range(query, default_days=30):
    """Robust date range parser for EN/AR/FR.

    CNRS convention:
    - before/avant/قبل 2025 -> 1900-01-01 to 2024-12-31
    - after/apres/après/بعد 2025 -> 2026-01-01 to latest DB date
    - before a full date is exclusive: before 2/2/2026 -> up to 2026-02-01
    - after a full date is exclusive: after 2/2/2026 -> from 2026-02-03
    - between/from ranges are inclusive.
    """
    raw = _normalize_date_text(query)
    q = normalize_key(query)
    latest_date = get_latest_incident_date()

    # between / from ranges with full dates or years.
    range_patterns = [
        r"(?:between|beteen|btw|entre|بين)\s+(.+?)\s+(?:and|et|و|to|until|till|الى|إلى|حتى|au|a|à)\s+(.+)",
        r"(?:from|de|du|depuis|من)\s+(.+?)\s+(?:to|until|till|and|et|و|الى|إلى|حتى|au|a|à)\s+(.+)",
    ]
    for pattern in range_patterns:
        # Run on both raw-ish normalized and normalize_key versions. The raw version keeps /.
        for text_candidate in (normalize_key(raw), q):
            m = re.search(pattern, text_candidate)
            if m:
                d1 = _range_boundary_from_text(m.group(1), "start")
                d2 = _range_boundary_from_text(m.group(2), "end")
                if d1 and d2:
                    if d2 < d1:
                        d1, d2 = d2, d1
                    return d1.strftime("%Y-%m-%d"), d2.strftime("%Y-%m-%d"), f"{d1} to {d2}"

    # Special case: direct two dates without between keyword, e.g. 1/1/2019 and 2/2/2021.
    loose_dates = []
    for m in re.finditer(r"\b(?:\d{1,2}[/-]\d{1,2}[/-]20\d{2}|20\d{2}[/-]\d{1,2}[/-]\d{1,2})\b", raw):
        d = parse_loose_date(m.group(0))
        if d:
            loose_dates.append(d)
    if len(loose_dates) >= 2 and any(x in q for x in ("between", "beteen", "btw", "entre", "from", "de", "du", "من", "بين")):
        d1, d2 = loose_dates[0], loose_dates[1]
        if d2 < d1:
            d1, d2 = d2, d1
        return d1.strftime("%Y-%m-%d"), d2.strftime("%Y-%m-%d"), f"{d1} to {d2}"

    # Before / after are exclusive.
    m = re.search(r"(?:after|since|apres|après|بعد|منذ)\s+(.+)", q)
    if m:
        piece = m.group(1)
        full_date = parse_loose_date(piece)
        y = re.search(r"\b(20\d{2})\b", piece)
        if full_date:
            d = full_date + timedelta(days=1)
        elif y:
            d = datetime(int(y.group(1)) + 1, 1, 1).date()
        else:
            d = None
        if d:
            return d.strftime("%Y-%m-%d"), latest_date.strftime("%Y-%m-%d"), f"after {d}"

    m = re.search(r"(?:before|avant|قبل)\s+(.+)", q)
    if m:
        piece = m.group(1)
        full_date = parse_loose_date(piece)
        y = re.search(r"\b(20\d{2})\b", piece)
        if full_date:
            d = full_date - timedelta(days=1)
        elif y:
            d = datetime(int(y.group(1)) - 1, 12, 31).date()
        else:
            d = None
        if d:
            return "1900-01-01", d.strftime("%Y-%m-%d"), f"before {d}"

    d = parse_loose_date(raw)
    if d:
        return d.strftime("%Y-%m-%d"), d.strftime("%Y-%m-%d"), str(d)

    year_range = re.search(
        r"\b(?:from|between|beteen|btw|من|بين|du|de|depuis|entre)\s+(20\d{2})\s+(?:to|and|الى|إلى|و|au|a|à|et)\s+(20\d{2})\b",
        q
    )
    if year_range:
        y1 = int(year_range.group(1)); y2 = int(year_range.group(2))
        if y2 < y1:
            y1, y2 = y2, y1
        return f"{y1}-01-01", f"{y2}-12-31", f"{y1} to {y2}"

    year_match = re.search(r"\b(?:in|during|year|de|en|annee|année|سنة|سنه|عام|في)\s+(20\d{2})\b", q)
    if not year_match:
        year_match = re.search(r"\b(20\d{2})\b", q)
    if year_match:
        y = int(year_match.group(1))
        return f"{y}-01-01", f"{y}-12-31", str(y)

    since = latest_date - timedelta(days=default_days)
    return since.strftime("%Y-%m-%d"), latest_date.strftime("%Y-%m-%d"), f"last {default_days} days"


def infer_source_filter(query):
    """Extract source filters from EN/FR/AR queries.

    Examples:
    - source is nna
    - where source = nNa
    - où la source est nna
    - d'où la source est nna
    - المصدر هو mtvlebanonnews
    - source type telegram / from telegram
    """
    q = normalize_key(query)

    source_type_aliases = {
        "telegram": ["telegram", "تلغرام", "تيليغرام"],
        "news": ["news", "website", "web", "site", "news website", "media", "presse", "صحيفة", "موقع", "اخبار", "أخبار"],
        "social media": ["social media", "facebook", "twitter", "x", "instagram", "وسائل التواصل", "تواصل اجتماعي"],
    }

    for stype, aliases in source_type_aliases.items():
        for alias in aliases:
            if re.search(rf"\b(?:source\s+type|type\s+source|source|from|de|du|sur|من|المصدر|مصدر)\s*(?:is|est|=|هو|هي|:)?\s*{re.escape(normalize_key(alias))}\b", q):
                return {"source_type": stype, "source": None}

    patterns = [
        r"(?:source|sources|source name|source_name)\s*(?:is|=|:)?\s*([\w\-.]+)",
        r"(?:where|ou|où|d ou|d où)\s+(?:la\s+)?source\s*(?:is|est|=|:)?\s*([\w\-.]+)",
        r"(?:de|du|from|sur|من)\s+(?:la\s+)?source\s*([\w\-.]+)",
        r"(?:المصدر|مصدر)\s*(?:هو|هي|=|:)?\s*([\w\-.]+)",
    ]
    for pattern in patterns:
        m = re.search(pattern, q)
        if m:
            val = clean_text(m.group(1))
            val = re.sub(r"[^\w\-.]", "", val).strip()
            if val and val not in {"is", "est", "source", "type", "la", "le", "هو", "هي"}:
                # If the extracted value is a source type alias, set source_type.
                for stype, aliases in source_type_aliases.items():
                    if normalize_key(val) in [normalize_key(a) for a in aliases]:
                        return {"source_type": stype, "source": None}
                return {"source_type": None, "source": val}

    return {"source_type": None, "source": None}


def infer_advanced_filters(query, context=None):
    """Returns one object containing all SQL-level filters, including source filters."""
    start_date, end_date, date_label = infer_date_range(
        query,
        default_days=infer_period_days(query, default=30)
    )

    location_info = detect_query_location(query, detect_language(query), context=context)
    location = location_info.get("display_location") or None
    actor_filter = infer_actor_filter(query)
    source_filter = infer_source_filter(query)

    return {
        "start_date": start_date,
        "end_date": end_date,
        "date_label": date_label,
        "limit": infer_limit(query, default=10),
        "category": infer_incident_subcategory(query),
        "location": location,
        "location_info": location_info,
        "threat_level": infer_threat_filter(query, context),
        "location_presence": infer_location_presence_filter(query),
        "casualty_filter": infer_casualty_filter(query),
        "medical_filter": infer_medical_filter(query),
        "actor_filter": actor_filter.get("mode"),
        "actor_keyword": actor_filter.get("actor_keyword"),
        "source_type_filter": source_filter.get("source_type"),
        "source_filter": source_filter.get("source"),
    }


def build_advanced_sql_conditions(filters, include_limit=False):
    """Build WHERE conditions for advanced SQL including source_type/source filters."""
    conditions = [
        "is_incident = TRUE",
        "article_date::date >= :start_date",
        "article_date::date <= :end_date"
    ]

    params = {
        "start_date": filters.get("start_date") or get_since_date(30),
        "end_date": filters.get("end_date") or get_latest_incident_date().strftime("%Y-%m-%d"),
    }

    if include_limit:
        params["limit"] = filters.get("limit", 10)

    if filters.get("category"):
        conditions.append("LOWER(incident_subcategory) = LOWER(:category)")
        params["category"] = filters["category"]

    if filters.get("location"):
        conditions.append("LOWER(location_name) = LOWER(:location)")
        params["location"] = filters["location"]

    if filters.get("threat_level"):
        conditions.append("LOWER(threat_level) = LOWER(:threat_level)")
        params["threat_level"] = filters["threat_level"]

    if filters.get("source_type_filter"):
        conditions.append("LOWER(source_type) LIKE LOWER(:source_type_filter)")
        params["source_type_filter"] = f"%{filters['source_type_filter']}%"

    if filters.get("source_filter"):
        conditions.append("LOWER(source) LIKE LOWER(:source_filter)")
        params["source_filter"] = f"%{filters['source_filter']}%"

    location_presence = filters.get("location_presence")
    if location_presence == "with_location":
        conditions.append("location_name IS NOT NULL AND location_name <> ''")
    elif location_presence == "without_location":
        conditions.append("(location_name IS NULL OR location_name = '')")

    casualty_filter = filters.get("casualty_filter")
    if casualty_filter == "with_casualties":
        conditions.append("""
            casualties IS NOT NULL
            AND casualties::text NOT IN ('', '0', '[]', '{}', 'null', 'None')
        """)
    elif casualty_filter == "without_casualties":
        conditions.append("""
            (
                casualties IS NULL
                OR casualties::text IN ('', '0', '[]', '{}', 'null', 'None')
            )
        """)

    medical_filter = filters.get("medical_filter")
    if medical_filter == "with_medical":
        conditions.append("""
            medical_tags IS NOT NULL
            AND medical_tags::text NOT IN ('', '[]', '{}', 'null', 'None')
        """)
    elif medical_filter == "without_medical":
        conditions.append("""
            (
                medical_tags IS NULL
                OR medical_tags::text IN ('', '[]', '{}', 'null', 'None')
            )
        """)

    actor_filter = filters.get("actor_filter")
    actor_keyword = filters.get("actor_keyword")
    if actor_filter == "with_actors":
        conditions.append("""
            actor_tags IS NOT NULL
            AND actor_tags::text NOT IN ('', '[]', '{}', 'null', 'None')
        """)
    elif actor_filter == "without_actors":
        conditions.append("""
            (
                actor_tags IS NULL
                OR actor_tags::text IN ('', '[]', '{}', 'null', 'None')
            )
        """)
    elif actor_filter == "specific_actor" and actor_keyword:
        conditions.append("LOWER(actor_tags::text) LIKE LOWER(:actor_keyword)")
        params["actor_keyword"] = f"%{actor_keyword}%"

    return conditions, params


def format_analytics_answer(task, data, days, display_language, location=None, threat_level=None):
    if not data:
        if display_language == "fr":
            return "Aucun incident correspondant n'a été trouvé avec les filtres sélectionnés."
        if display_language == "ar":
            return "لم يتم العثور على حوادث مطابقة للفلاتر المحددة."
        return "No matching incidents were found for the selected filters."

    def _with_source(item, lang):
        return "\n   " + source_line(item, lang) if (item.get("source") or item.get("source_type")) else ""

    if task == "advanced_list":
        if display_language == "fr":
            lines = "\n".join(
                f"{i+1}. [{humanize_label(r.get('threat_level'))}] {r.get('incident_subcategory_label', 'Unknown')} — {r.get('location_name') or 'Non spécifié'} ({r.get('article_date')})\n   {r.get('text_preview', '')}{_with_source(r, display_language)}"
                for i, r in enumerate(data)
            )
            return f"Incidents trouvés: {len(data)}\n\n{lines}"
        if display_language == "ar":
            lines = "\n".join(
                f"{i+1}. [{humanize_label(r.get('threat_level'))}] {r.get('incident_subcategory_label', 'Unknown')} — {r.get('location_name') or 'غير محدد'} ({r.get('article_date')})\n   {r.get('text_preview', '')}{_with_source(r, display_language)}"
                for i, r in enumerate(data)
            )
            return f"عدد الحوادث المطابقة: {len(data)}\n\n{lines}"
        lines = "\n".join(
            f"{i+1}. [{humanize_label(r.get('threat_level'))}] {r.get('incident_subcategory_label', 'Unknown')} — {r.get('location_name') or 'Unspecified'} ({r.get('article_date')})\n   {r.get('text_preview', '')}{_with_source(r, display_language)}"
            for i, r in enumerate(data)
        )
        return f"Filtered incidents found: {len(data)}\n\n{lines}"

    if task in ("advanced_count", "count_by_category"):
        filters = data.get("filters") or {}
        category = data.get("category_label") or humanize_label(filters.get("category")) if isinstance(data, dict) else "Incidents"
        src = filters.get("source_filter") or filters.get("source_type_filter")
        source_txt_en = f" from source {src}" if src else ""
        source_txt_fr = f" dont la source est {src}" if src else ""
        source_txt_ar = f" من المصدر {src}" if src else ""
        if display_language == "fr":
            loc_txt = f" à {filters.get('location') or location}" if (filters.get("location") or location) else ""
            threat_txt = f" avec menace {humanize_label(filters.get('threat_level') or threat_level)}" if (filters.get("threat_level") or threat_level) else ""
            return f"{category}{loc_txt}{threat_txt}{source_txt_fr} {_fmt_period_fr(filters or data, days)}:\n\nTotal: {data.get('count', 0)}"
        if display_language == "ar":
            loc_txt = f" في {filters.get('location') or location}" if (filters.get("location") or location) else ""
            threat_txt = f" بمستوى تهديد {humanize_label(filters.get('threat_level') or threat_level)}" if (filters.get("threat_level") or threat_level) else ""
            return f"{category}{loc_txt}{threat_txt}{source_txt_ar} {_fmt_period_ar(filters or data, days)}:\n\nالعدد: {data.get('count', 0)}"
        category_label = data.get("category_label") or humanize_label(filters.get("category")) or "Incidents"
        sd = data.get("start_date") or filters.get("start_date") or "N/A"
        ed = data.get("end_date") or filters.get("end_date") or "N/A"
        return f"{category_label}{source_txt_en} from {sd} to {ed}:\n\nTotal count: {data.get('count', 0)}"

    # Fallback to the previous formatter for all other tasks by reproducing core cases.
    if task == "top_categories":
        lines = "\n".join(f"{i+1}. {r['label']}: {r['count']}" for i, r in enumerate(data))
        if display_language == "fr":
            return f"Catégories d'incidents les plus signalées ({days} derniers jours):\n{lines}"
        if display_language == "ar":
            return f"أكثر فئات الحوادث تسجيلًا خلال آخر {days} يوم:\n{lines}"
        return f"Top incident categories for the last {days} day(s):\n{lines}"

    if task == "top_locations":
        lines = "\n".join(f"{i+1}. {r['location']}: {r['count']} incidents ({r['high_critical']} high/critical)" for i, r in enumerate(data))
        if display_language == "fr":
            return f"Lieux les plus touchés ({days} derniers jours):\n{lines}"
        if display_language == "ar":
            return f"أكثر المواقع تأثرًا خلال آخر {days} يوم:\n{lines}"
        return f"Most affected locations for the last {days} day(s):\n{lines}"

    if task == "high_risk_locations":
        lines = "\n".join(f"{i+1}. {r['location']} (Risk Score: {r['risk_score']}, High Threats: {r['high_threat_count']})" for i, r in enumerate(data))
        if display_language == "fr":
            return f"Lieux les plus risqués au Liban ({days} derniers jours):\n\n{lines}"
        if display_language == "ar":
            return f"المواقع الأعلى خطورة في لبنان خلال آخر {days} يوم:\n\n{lines}"
        return f"Highest risk locations in Lebanon for the last {days} days:\n\n{lines}"

    if task == "latest_incidents":
        lines = "\n".join(f"{i+1}. [{humanize_label(r['threat_level'])}] {r['incident_subcategory_label']} — {r['location_name']} ({r['article_date']}){_with_source(r, display_language)}" for i, r in enumerate(data[:5]))
        return f"Latest incidents for the last {days} day(s):\n{lines}"

    if task == "list_filtered_incidents":
        lines = "\n".join(f"{i+1}. [{humanize_label(r['threat_level'])}] {r['incident_subcategory_label']} — {r['location_name']} ({r['article_date']})\n   {r['text_preview']}{_with_source(r, display_language)}" for i, r in enumerate(data))
        if display_language == "fr":
            return f"Incidents trouvés: {len(data)}\n\n{lines}"
        if display_language == "ar":
            return f"عدد الحوادث المطابقة: {len(data)}\n\n{lines}"
        return f"Filtered incidents found: {len(data)}\n\n{lines}"

    if isinstance(data, list) and data and "label" in data[0]:
        lines = "\n".join(f"{i+1}. {r['label']}: {r['count']}" for i, r in enumerate(data))
        return f"Top incident categories for the last {days} day(s):\n{lines}"

    return "I found matching data, but the response formatter does not support this result type yet."

# =====================================================
# CNRS V11 PATCH — LANGUAGE FILTERS + STRICT BETWEEN DATES
# Appended overrides intentionally: Python resolves global names at runtime.
# =====================================================

def infer_language_filter(query):
    """Detect requested article/news language, not answer language.

    Examples:
    - in Arabic / Arabic news / articles in arabic -> ar
    - in French / en francais / actualites francaises -> fr
    - in English / english only -> en
    - بالعربي / باللغة العربية -> ar
    - بالفرنسي / باللغة الفرنسية -> fr
    - بالانكليزي / باللغة الانجليزية -> en
    """
    q = normalize_key(query)

    # Important: check explicit phrases, not just language words, to avoid false positives.
    ar_patterns = [
        "in arabic", "arabic only", "arabic news", "arabic articles", "arabic language",
        "باللغة العربية", "باللغه العربيه", "بالعربي", "عربي فقط", "اخبار عربية", "أخبار عربية",
        "articles arabes", "en arabe", "langue arabe"
    ]
    fr_patterns = [
        "in french", "french only", "french news", "french articles", "french language",
        "en francais", "en français", "francais seulement", "français seulement", "langue francaise", "langue française",
        "بالفرنسي", "باللغة الفرنسية", "باللغه الفرنسيه", "فرنسي فقط"
    ]
    en_patterns = [
        "in english", "english only", "english news", "english articles", "english language",
        "en anglais", "anglais seulement", "langue anglaise",
        "بالانكليزي", "بالإنكليزي", "بالانجليزي", "بالإنجليزي", "باللغة الانجليزية", "باللغه الانجليزيه", "انكليزي فقط", "انجليزي فقط"
    ]

    if any(normalize_key(p) in q for p in ar_patterns):
        return "ar"
    if any(normalize_key(p) in q for p in fr_patterns):
        return "fr"
    if any(normalize_key(p) in q for p in en_patterns):
        return "en"

    return None


def parse_loose_date(text_value):
    """Robust EN/FR/AR date parser.

    Numeric convention for your CNRS project is DD/MM/YYYY.
    So 2/1/2019 means 2019-01-02, and 1/2/2021 means 2021-02-01.
    Supports yyyy-mm-dd, dd/mm/yyyy, dd-mm-yyyy, dd mm yyyy,
    and text dates like 1 June 2021 / 1 juin 2021 / 1 حزيران 2021.
    """
    raw = _normalize_date_text(text_value)
    if not raw:
        return None

    # ISO format: YYYY-MM-DD or YYYY/MM/DD
    m = re.search(r"\b(20\d{2})[/-](\d{1,2})[/-](\d{1,2})\b", raw)
    if m:
        y, mo, d = map(int, m.groups())
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    # Lebanese/French style: DD/MM/YYYY or DD-MM-YYYY
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b", raw)
    if m:
        d, mo, y = map(int, m.groups())
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    q = normalize_key(raw)

    # Also support normalized dates where separators became spaces: DD MM YYYY.
    m = re.search(r"\b(\d{1,2})\s+(\d{1,2})\s+(20\d{2})\b", q)
    if m:
        d, mo, y = map(int, m.groups())
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    m = re.search(r"\b(20\d{2})\s+(\d{1,2})\s+(\d{1,2})\b", q)
    if m:
        y, mo, d = map(int, m.groups())
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    months = {
        "january": 1, "jan": 1, "janvier": 1, "كانون الثاني": 1, "يناير": 1,
        "february": 2, "feb": 2, "fevrier": 2, "février": 2, "شباط": 2, "فبراير": 2,
        "march": 3, "mar": 3, "mars": 3, "اذار": 3, "آذار": 3, "مارس": 3,
        "april": 4, "apr": 4, "avril": 4, "نيسان": 4, "ابريل": 4, "أبريل": 4,
        "may": 5, "mai": 5, "ايار": 5, "أيار": 5, "مايو": 5,
        "june": 6, "jun": 6, "juin": 6, "حزيران": 6, "يونيو": 6,
        "july": 7, "jul": 7, "juillet": 7, "تموز": 7, "يوليو": 7,
        "august": 8, "aug": 8, "aout": 8, "août": 8, "اب": 8, "آب": 8, "اغسطس": 8, "أغسطس": 8,
        "september": 9, "sep": 9, "septembre": 9, "ايلول": 9, "أيلول": 9, "سبتمبر": 9,
        "october": 10, "oct": 10, "octobre": 10, "تشرين الاول": 10, "تشرين الأول": 10, "اكتوبر": 10, "أكتوبر": 10,
        "november": 11, "nov": 11, "novembre": 11, "تشرين الثاني": 11, "نوفمبر": 11,
        "december": 12, "dec": 12, "decembre": 12, "décembre": 12, "كانون الاول": 12, "كانون الأول": 12, "ديسمبر": 12,
    }
    months_norm = {normalize_key(k): v for k, v in months.items()}

    ordinal_words = {
        "first": 1, "premier": 1, "premiere": 1, "première": 1,
        "second": 2, "deuxieme": 2, "deuxième": 2,
        "third": 3, "troisieme": 3, "troisième": 3,
        "اول": 1, "الأول": 1, "الاول": 1,
    }
    for word, num in ordinal_words.items():
        q = re.sub(rf"\b{normalize_key(word)}\b", str(num), q)

    month_pattern = "|".join(sorted(map(re.escape, months_norm.keys()), key=len, reverse=True))

    m = re.search(rf"\b(\d{{1,2}})(?:\s+(?:of|de|du|من))?\s+({month_pattern})\s+(20\d{{2}})\b", q)
    if m:
        d = int(m.group(1)); mo = months_norm.get(m.group(2)); y = int(m.group(3))
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    m = re.search(rf"\b({month_pattern})\s+(\d{{1,2}})\s+(20\d{{2}})\b", q)
    if m:
        mo = months_norm.get(m.group(1)); d = int(m.group(2)); y = int(m.group(3))
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    return None


def _range_boundary_from_text(piece, boundary):
    """Return date for a range boundary.
    If only a year is found, the start boundary becomes Jan 1 and the end boundary becomes Dec 31.
    """
    d = parse_loose_date(piece)
    if d:
        return d
    m = re.search(r"\b(20\d{2})\b", normalize_key(piece))
    if not m:
        return None
    y = int(m.group(1))
    return datetime(y, 1, 1).date() if boundary == "start" else datetime(y, 12, 31).date()


def infer_date_range(query, default_days=30):
    """Strong multilingual date range parser.

    Rules:
    - between/btw/entre/بين/from/de/من ranges are inclusive.
    - Numeric slash dates are DD/MM/YYYY.
    - before/avant/قبل a year excludes that year.
    - after/apres/après/بعد a year starts at the following year.
    - after a full date starts the next day; before a full date ends the previous day.
    """
    raw = _normalize_date_text(query)
    q = normalize_key(query)
    latest_date = get_latest_incident_date()

    # Directly extract two explicit numeric dates first. This avoids greedy regex bugs.
    explicit_dates = []
    for m in re.finditer(r"\b(?:20\d{2}[/-]\d{1,2}[/-]\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]20\d{2})\b", raw):
        d = parse_loose_date(m.group(0))
        if d:
            explicit_dates.append(d)

    range_words = ("between", "beteen", "btw", "from", "to", "until", "entre", "de", "du", "au", "الى", "إلى", "حتى", "من", "بين")
    if len(explicit_dates) >= 2 and any(normalize_key(w) in q for w in range_words):
        d1, d2 = explicit_dates[0], explicit_dates[1]
        if d2 < d1:
            d1, d2 = d2, d1
        return d1.strftime("%Y-%m-%d"), d2.strftime("%Y-%m-%d"), f"{d1} to {d2}"

    # General range with dates or years. Stop the right boundary before source/language/filter words.
    stop = r"(?:\s+(?:where|with|source|language|langue|source\s+is|où|ou|d\s*ou|dont|المصدر|باللغة|باللغه|in\s+arabic|in\s+english|in\s+french)\b.*)?$"
    range_patterns = [
        rf"(?:between|beteen|btw|entre|بين)\s+(.+?)\s+(?:and|et|و|to|until|till|الى|إلى|حتى|au|a|à)\s+(.+?){stop}",
        rf"(?:from|de|du|depuis|من)\s+(.+?)\s+(?:to|until|till|and|et|و|الى|إلى|حتى|au|a|à)\s+(.+?){stop}",
    ]
    for pattern in range_patterns:
        for candidate in (normalize_key(raw), q):
            m = re.search(pattern, candidate)
            if m:
                d1 = _range_boundary_from_text(m.group(1), "start")
                d2 = _range_boundary_from_text(m.group(2), "end")
                if d1 and d2:
                    if d2 < d1:
                        d1, d2 = d2, d1
                    return d1.strftime("%Y-%m-%d"), d2.strftime("%Y-%m-%d"), f"{d1} to {d2}"

    # after/since/apres are exclusive.
    m = re.search(r"(?:after|since|apres|après|بعد|منذ)\s+(.+)", q)
    if m:
        piece = re.split(r"\b(?:where|with|source|language|langue|المصدر|باللغة|باللغه)\b", m.group(1))[0]
        full_date = parse_loose_date(piece)
        y = re.search(r"\b(20\d{2})\b", piece)
        if full_date:
            d = full_date + timedelta(days=1)
        elif y:
            d = datetime(int(y.group(1)) + 1, 1, 1).date()
        else:
            d = None
        if d:
            return d.strftime("%Y-%m-%d"), latest_date.strftime("%Y-%m-%d"), f"after {d}"

    # before/avant are exclusive.
    m = re.search(r"(?:before|avant|قبل)\s+(.+)", q)
    if m:
        piece = re.split(r"\b(?:where|with|source|language|langue|المصدر|باللغة|باللغه)\b", m.group(1))[0]
        full_date = parse_loose_date(piece)
        y = re.search(r"\b(20\d{2})\b", piece)
        if full_date:
            d = full_date - timedelta(days=1)
        elif y:
            d = datetime(int(y.group(1)) - 1, 12, 31).date()
        else:
            d = None
        if d:
            return "1900-01-01", d.strftime("%Y-%m-%d"), f"before {d}"

    # single full date
    d = parse_loose_date(raw)
    if d:
        return d.strftime("%Y-%m-%d"), d.strftime("%Y-%m-%d"), str(d)

    # single year with EN/FR/AR date words, or bare year if no before/after/range matched.
    year_match = re.search(r"\b(?:in|during|year|de|en|annee|année|سنة|سنه|عام|في)\s+(20\d{2})\b", q)
    if not year_match:
        year_match = re.search(r"\b(20\d{2})\b", q)
    if year_match:
        y = int(year_match.group(1))
        return f"{y}-01-01", f"{y}-12-31", str(y)

    since = latest_date - timedelta(days=default_days)
    return since.strftime("%Y-%m-%d"), latest_date.strftime("%Y-%m-%d"), f"last {default_days} days"


def infer_advanced_filters(query, context=None):
    """Returns one object containing all SQL-level filters, including source and language filters."""
    start_date, end_date, date_label = infer_date_range(query, default_days=infer_period_days(query, default=30))
    location_info = detect_query_location(query, detect_language(query), context=context)
    location = location_info.get("display_location") or None
    actor_filter = infer_actor_filter(query)
    source_filter = infer_source_filter(query)

    return {
        "start_date": start_date,
        "end_date": end_date,
        "date_label": date_label,
        "limit": infer_limit(query, default=10),
        "category": infer_incident_subcategory(query),
        "location": location,
        "location_info": location_info,
        "threat_level": infer_threat_filter(query, context),
        "location_presence": infer_location_presence_filter(query),
        "casualty_filter": infer_casualty_filter(query),
        "medical_filter": infer_medical_filter(query),
        "actor_filter": actor_filter.get("mode"),
        "actor_keyword": actor_filter.get("actor_keyword"),
        "source_type_filter": source_filter.get("source_type"),
        "source_filter": source_filter.get("source"),
        "language_filter": infer_language_filter(query),
    }


def build_advanced_sql_conditions(filters, include_limit=False):
    """Build WHERE conditions for advanced SQL including source, source_type, and language filters."""
    conditions = [
        "is_incident = TRUE",
        "article_date::date >= :start_date",
        "article_date::date <= :end_date"
    ]

    params = {
        "start_date": filters.get("start_date") or get_since_date(30),
        "end_date": filters.get("end_date") or get_latest_incident_date().strftime("%Y-%m-%d"),
    }

    if include_limit:
        params["limit"] = filters.get("limit", 10)

    if filters.get("category"):
        conditions.append("LOWER(incident_subcategory) = LOWER(:category)")
        params["category"] = filters["category"]

    if filters.get("location"):
        conditions.append("LOWER(location_name) = LOWER(:location)")
        params["location"] = filters["location"]

    if filters.get("threat_level"):
        conditions.append("LOWER(threat_level) = LOWER(:threat_level)")
        params["threat_level"] = filters["threat_level"]

    if filters.get("source_type_filter"):
        conditions.append("LOWER(source_type) LIKE LOWER(:source_type_filter)")
        params["source_type_filter"] = f"%{filters['source_type_filter']}%"

    if filters.get("source_filter"):
        conditions.append("LOWER(source) LIKE LOWER(:source_filter)")
        params["source_filter"] = f"%{filters['source_filter']}%"

    if filters.get("language_filter"):
        conditions.append("LOWER(language) = LOWER(:language_filter)")
        params["language_filter"] = filters["language_filter"]

    location_presence = filters.get("location_presence")
    if location_presence == "with_location":
        conditions.append("location_name IS NOT NULL AND location_name <> ''")
    elif location_presence == "without_location":
        conditions.append("(location_name IS NULL OR location_name = '')")

    casualty_filter = filters.get("casualty_filter")
    if casualty_filter == "with_casualties":
        conditions.append("""
            casualties IS NOT NULL
            AND casualties::text NOT IN ('', '0', '[]', '{}', 'null', 'None')
        """)
    elif casualty_filter == "without_casualties":
        conditions.append("""
            (
                casualties IS NULL
                OR casualties::text IN ('', '0', '[]', '{}', 'null', 'None')
            )
        """)

    medical_filter = filters.get("medical_filter")
    if medical_filter == "with_medical":
        conditions.append("""
            medical_tags IS NOT NULL
            AND medical_tags::text NOT IN ('', '[]', '{}', 'null', 'None')
        """)
    elif medical_filter == "without_medical":
        conditions.append("""
            (
                medical_tags IS NULL
                OR medical_tags::text IN ('', '[]', '{}', 'null', 'None')
            )
        """)

    actor_filter = filters.get("actor_filter")
    actor_keyword = filters.get("actor_keyword")
    if actor_filter == "with_actors":
        conditions.append("""
            actor_tags IS NOT NULL
            AND actor_tags::text NOT IN ('', '[]', '{}', 'null', 'None')
        """)
    elif actor_filter == "without_actors":
        conditions.append("""
            (
                actor_tags IS NULL
                OR actor_tags::text IN ('', '[]', '{}', 'null', 'None')
            )
        """)
    elif actor_filter == "specific_actor" and actor_keyword:
        conditions.append("LOWER(actor_tags::text) LIKE LOWER(:actor_keyword)")
        params["actor_keyword"] = f"%{actor_keyword}%"

    return conditions, params


def db_advanced_list(filters):
    conditions, params = build_advanced_sql_conditions(filters, include_limit=True)
    sql = f"""
        SELECT id, incident_category, incident_subcategory, threat_level,
               location_name, source_type, source, article_date,
               latitude, longitude, text, casualties, medical_tags, actor_tags, language
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        ORDER BY article_date DESC NULLS LAST
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()
    return [
        {
            "id": r[0],
            "incident_category": r[1],
            "incident_category_label": humanize_label(r[1]),
            "incident_subcategory": r[2],
            "incident_subcategory_label": humanize_label(r[2]),
            "threat_level": clean_text(r[3]).lower(),
            "threat_badge": threat_badge(r[3]),
            "location_name": r[4],
            "source_type": r[5],
            "source": r[6],
            "article_date": str(r[7]) if r[7] else "",
            "latitude": float(r[8]) if r[8] is not None else None,
            "longitude": float(r[9]) if r[9] is not None else None,
            "map_link": map_link(r[8], r[9]),
            "text_preview": preview_text(r[10], TEXT_PREVIEW_LIMIT),
            "casualties": json_safe(r[11]),
            "medical_tags": json_safe(r[12]),
            "actor_tags": json_safe(r[13]),
            "language": clean_text(r[14]).lower(),
        }
        for r in rows
    ]


def db_advanced_count(filters):
    conditions, params = build_advanced_sql_conditions(filters)
    sql = f"""
        SELECT COUNT(*) AS total
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
    """
    row = db_execute(sql, params).fetchone()
    return {"count": int(row[0] or 0), "filters": filters}


def smart_relaxed_advanced_list(filters):
    """Return exact matches if possible. If not, relax only optional metadata filters.
    Do NOT relax language, source, date, category, threat, or location unless no other choice is possible.
    """
    data = db_advanced_list(filters)
    note = ""
    if data:
        return data, note, filters

    optional_keys = ["medical_filter", "actor_filter", "actor_keyword", "casualty_filter"]
    if any(filters.get(k) for k in optional_keys):
        relaxed = dict(filters)
        removed = []
        for key in optional_keys:
            if relaxed.get(key):
                removed.append(key)
                relaxed[key] = None
        data = db_advanced_list(relaxed)
        if data:
            relaxed["relaxed_metadata_filters"] = removed
            note = "No exact incidents matched the medical/actor/casualty metadata filters. Showing closest matches after relaxing those metadata filters.\n\n"
            return data, note, relaxed

    return [], "", filters

# =====================================================
# CNRS V12 OVERRIDES — STRICT USER FILTER ALIGNMENT
# =====================================================
# These definitions intentionally appear at the end of the module so they
# override earlier versions without changing the stable route logic.

_DATE_STOP_WORDS_RE = r"\b(?:where|with|source|language|langue|المصدر|باللغة|باللغه|in\s+arabic|in\s+english|in\s+french|en\s+arabe|en\s+anglais|en\s+francais|en\s+français)\b"


def _explicit_standalone_year(query):
    """
    Detects an explicit year requested by the user, such as:
    - in 2023 / in year 2023 / year 2023 / during 2023
    - en 2023 / dans l'année 2023 / annee 2023
    - سنة 2023 / عام 2023 / في سنة 2023

    Important: this does NOT match years that belong to before/after/from/between.
    If the user mixes a broad constraint with a precise year, the precise explicit
    year wins because it is usually the final refinement in a live demo query.
    """
    raw = _normalize_date_text(query)
    q = normalize_key(raw)

    explicit_patterns = [
        r"\b(?:in\s+(?:the\s+)?(?:year\s+)?|during\s+|for\s+year\s+|year\s+)(20\d{2})\b",
        r"\b(?:en\s+|dans\s+l\s*annee\s+|dans\s+l\s+annee\s+|annee\s+|année\s+|pour\s+l\s*annee\s+)(20\d{2})\b",
        r"\b(?:في\s+سنه\s+|في\s+سنة\s+|سنه\s+|سنة\s+|عام\s+|خلال\s+عام\s+|خلال\s+سنة\s+)(20\d{2})\b",
    ]

    for pattern in explicit_patterns:
        m = re.search(pattern, q)
        if m:
            return int(m.group(1))

    return None


def _has_range_or_direction_word_near_year(query):
    q = normalize_key(query)
    return bool(re.search(
        r"\b(?:between|beteen|btw|from|after|before|since|until|till|to|entre|de|du|depuis|apres|après|avant|بعد|قبل|من|الى|إلى|حتى|بين)\s+20\d{2}\b",
        q
    ))


def infer_date_range(query, default_days=30):
    """
    CNRS-ready multilingual date parser.

    Priority order:
    1. Explicit standalone year refinement: in/year/en/annee/sana 2023.
       This wins even if the sentence also contains an older broad phrase.
    2. Between/from ranges using slash dates, month names, or years.
    3. After/before dates or years, exclusive.
    4. Single explicit date.
    5. Bare year only if not part of before/after/from/between.
    6. Latest DB date fallback.
    """
    raw = _normalize_date_text(query)
    q = normalize_key(raw)
    latest_date = get_latest_incident_date()

    # 1) A clear explicit year refinement wins over broad before/after fragments.
    explicit_year = _explicit_standalone_year(raw)
    if explicit_year:
        return f"{explicit_year}-01-01", f"{explicit_year}-12-31", str(explicit_year)

    # 2) Two explicit numeric dates in a range. Numeric dates are DD/MM/YYYY.
    explicit_dates = []
    for m in re.finditer(r"\b(?:20\d{2}[/-]\d{1,2}[/-]\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]20\d{2})\b", raw):
        d = parse_loose_date(m.group(0))
        if d:
            explicit_dates.append(d)

    range_words = (
        "between", "beteen", "btw", "from", "to", "until", "till",
        "entre", "de", "du", "depuis", "au", "الى", "إلى", "حتى", "من", "بين"
    )
    if len(explicit_dates) >= 2 and any(normalize_key(w) in q for w in range_words):
        d1, d2 = explicit_dates[0], explicit_dates[1]
        if d2 < d1:
            d1, d2 = d2, d1
        return d1.strftime("%Y-%m-%d"), d2.strftime("%Y-%m-%d"), f"{d1} to {d2}"

    # 3) General range using years or month-name dates.
    stop = r"(?:\s+" + _DATE_STOP_WORDS_RE + r".*)?$"
    range_patterns = [
        rf"(?:between|beteen|btw|entre|بين)\s+(.+?)\s+(?:and|et|و|to|until|till|الى|إلى|حتى|au|a|à)\s+(.+?){stop}",
        rf"(?:from|de|du|depuis|من)\s+(.+?)\s+(?:to|until|till|and|et|و|الى|إلى|حتى|au|a|à)\s+(.+?){stop}",
    ]
    for pattern in range_patterns:
        for candidate in (normalize_key(raw), q):
            m = re.search(pattern, candidate)
            if m:
                d1 = _range_boundary_from_text(m.group(1), "start")
                d2 = _range_boundary_from_text(m.group(2), "end")
                if d1 and d2:
                    if d2 < d1:
                        d1, d2 = d2, d1
                    return d1.strftime("%Y-%m-%d"), d2.strftime("%Y-%m-%d"), f"{d1} to {d2}"

    # 4) after/since/apres are exclusive.
    m = re.search(r"(?:after|since|apres|après|بعد|منذ)\s+(.+)", q)
    if m:
        piece = re.split(_DATE_STOP_WORDS_RE, m.group(1))[0]
        full_date = parse_loose_date(piece)
        y = re.search(r"\b(20\d{2})\b", piece)
        if full_date:
            d = full_date + timedelta(days=1)
        elif y:
            d = datetime(int(y.group(1)) + 1, 1, 1).date()
        else:
            d = None
        if d:
            return d.strftime("%Y-%m-%d"), latest_date.strftime("%Y-%m-%d"), f"after {d}"

    # 5) before/avant are exclusive.
    m = re.search(r"(?:before|avant|قبل)\s+(.+)", q)
    if m:
        piece = re.split(_DATE_STOP_WORDS_RE, m.group(1))[0]
        full_date = parse_loose_date(piece)
        y = re.search(r"\b(20\d{2})\b", piece)
        if full_date:
            d = full_date - timedelta(days=1)
        elif y:
            d = datetime(int(y.group(1)) - 1, 12, 31).date()
        else:
            d = None
        if d:
            return "1900-01-01", d.strftime("%Y-%m-%d"), f"before {d}"

    # 6) single full date.
    d = parse_loose_date(raw)
    if d:
        return d.strftime("%Y-%m-%d"), d.strftime("%Y-%m-%d"), str(d)

    # 7) Bare year only when it is not part of range/direction wording.
    if not _has_range_or_direction_word_near_year(q):
        m = re.search(r"\b(20\d{2})\b", q)
        if m:
            y = int(m.group(1))
            return f"{y}-01-01", f"{y}-12-31", str(y)

    since = latest_date - timedelta(days=default_days)
    return since.strftime("%Y-%m-%d"), latest_date.strftime("%Y-%m-%d"), f"last {default_days} days"


def infer_advanced_filters(query, context=None):
    """Final override: every explicit user constraint is preserved together."""
    start_date, end_date, date_label = infer_date_range(
        query,
        default_days=infer_period_days(query, default=30)
    )
    location_info = detect_query_location(query, detect_language(query), context=context)
    location = location_info.get("display_location") or None
    actor_filter = infer_actor_filter(query)
    source_filter = infer_source_filter(query)

    return {
        "start_date": start_date,
        "end_date": end_date,
        "date_label": date_label,
        "limit": infer_limit(query, default=10),
        "category": infer_incident_subcategory(query),
        "location": location,
        "location_info": location_info,
        "threat_level": infer_threat_filter(query, context),
        "location_presence": infer_location_presence_filter(query),
        "casualty_filter": infer_casualty_filter(query),
        "medical_filter": infer_medical_filter(query),
        "actor_filter": actor_filter.get("mode"),
        "actor_keyword": actor_filter.get("actor_keyword"),
        "source_type_filter": source_filter.get("source_type"),
        "source_filter": source_filter.get("source"),
        "language_filter": infer_language_filter(query),
    }


# =====================================================
# CNRS V13 OVERRIDES — GLOBAL FILTER CONSISTENCY
# =====================================================
# Goal: Every user constraint (date/year/range, category, threat, source,
# language, location, casualties, medical, actors) must be preserved no matter
# whether the requested tool is report, high-risk locations, top categories,
# top locations, trends, or list/count.

UNSUPPORTED_OPERATIONAL_METRIC_KEYWORDS = [
    "average response time", "response time", "avg response", "time to respond",
    "open incidents", "still open", "closed incidents", "incident status",
    "temps de reponse", "temps de réponse", "incidents ouverts", "encore ouverts",
    "وقت الاستجابة", "متوسط الاستجابة", "حوادث مفتوحة", "لا تزال مفتوحة"
]


def query_is_unsupported_operational_metric(query):
    q = normalize_key(query)
    return any(normalize_key(x) in q for x in UNSUPPORTED_OPERATIONAL_METRIC_KEYWORDS)


def unsupported_operational_metric_answer(query, display_language="en"):
    q = normalize_key(query)
    if display_language == "ar":
        return (
            "لا أستطيع حساب هذا المؤشر من الجدول الحالي لأن قاعدة البيانات لا تحتوي على أعمدة تشغيلية مثل "
            "status أو opened_at أو closed_at أو response_time. يمكنني بدلاً من ذلك عرض أحدث الحوادث، "
            "توزيع التهديدات، المواقع الأعلى خطورة، أو تقرير استخباراتي حسب التاريخ والمصدر واللغة."
        )
    if display_language == "fr":
        return (
            "Je ne peux pas calculer cette métrique avec le schéma actuel, car la base ne contient pas "
            "des champs opérationnels comme status, opened_at, closed_at ou response_time. Je peux toutefois "
            "afficher les incidents récents, les lieux à haut risque, la distribution des menaces ou un rapport filtré."
        )
    return (
        "I cannot calculate that operational metric from the current table because the database does not contain "
        "fields such as status, opened_at, closed_at, or response_time. I can instead show recent incidents, "
        "high-risk locations, threat distribution, or a filtered intelligence report."
    )


def _filters_from_days(days=30, location=None, threat_level=None):
    latest_date = get_latest_incident_date()
    return {
        "start_date": get_since_date(days),
        "end_date": latest_date.strftime("%Y-%m-%d"),
        "date_label": f"last {days} days",
        "limit": 10,
        "category": None,
        "location": location,
        "location_info": {},
        "threat_level": threat_level,
        "location_presence": None,
        "casualty_filter": None,
        "medical_filter": None,
        "actor_filter": None,
        "actor_keyword": None,
        "source_type_filter": None,
        "source_filter": None,
        "language_filter": None,
    }


def _merge_plan_into_filters(filters, plan=None):
    plan = plan or {}
    merged = dict(filters or {})
    for key in [
        "start_date", "end_date", "limit", "category", "threat_level",
        "location_presence", "casualty_filter", "medical_filter",
        "actor_filter", "actor_keyword",
        "source_type_filter", "source_filter", "language_filter"
    ]:
        val = plan.get(key)
        if val not in (None, "", "null"):
            merged[key] = val
    return merged


def _filters_to_public_summary(filters):
    parts = []
    if filters.get("category"):
        parts.append(f"category={humanize_label(filters.get('category'))}")
    if filters.get("location"):
        parts.append(f"location={filters.get('location')}")
    if filters.get("threat_level"):
        parts.append(f"threat={humanize_label(filters.get('threat_level'))}")
    if filters.get("source_filter"):
        parts.append(f"source={filters.get('source_filter')}")
    if filters.get("source_type_filter"):
        parts.append(f"source_type={filters.get('source_type_filter')}")
    if filters.get("language_filter"):
        parts.append(f"language={filters.get('language_filter')}")
    if filters.get("location_presence"):
        parts.append(filters.get("location_presence").replace("_", " "))
    if filters.get("casualty_filter"):
        parts.append(filters.get("casualty_filter").replace("_", " "))
    if filters.get("medical_filter"):
        parts.append(filters.get("medical_filter").replace("_", " "))
    if filters.get("actor_filter"):
        parts.append(filters.get("actor_filter").replace("_", " "))
    return ", ".join(parts)


def db_top_categories(days=30, limit=10, location=None, threat_level=None, filters=None):
    filters = _merge_plan_into_filters(filters or _filters_from_days(days, location, threat_level))
    filters["limit"] = limit
    conditions, params = build_advanced_sql_conditions(filters, include_limit=True)
    conditions.append("incident_subcategory IS NOT NULL")
    conditions.append("incident_subcategory <> ''")
    sql = f"""
        SELECT incident_subcategory, COUNT(*) AS count
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        GROUP BY incident_subcategory
        ORDER BY count DESC
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()
    return [{"category": r[0], "label": humanize_label(r[0]), "count": int(r[1])} for r in rows]


def db_top_locations(days=30, limit=10, threat_level=None, filters=None):
    filters = _merge_plan_into_filters(filters or _filters_from_days(days, None, threat_level))
    filters["limit"] = limit
    conditions, params = build_advanced_sql_conditions(filters, include_limit=True)
    conditions.append("location_name IS NOT NULL")
    conditions.append("location_name <> ''")
    sql = f"""
        SELECT location_name,
               COUNT(*) AS count,
               AVG(latitude) AS latitude,
               AVG(longitude) AS longitude,
               COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high', 'critical')) AS high_critical
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        GROUP BY location_name
        ORDER BY high_critical DESC, count DESC
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()
    return [
        {
            "location": r[0], "count": int(r[1]),
            "latitude": float(r[2]) if r[2] is not None else None,
            "longitude": float(r[3]) if r[3] is not None else None,
            "map_link": map_link(r[2], r[3]),
            "high_critical": int(r[4] or 0),
        }
        for r in rows
    ]


def db_high_risk_locations(days=30, limit=10, filters=None):
    filters = _merge_plan_into_filters(filters or _filters_from_days(days))
    filters["limit"] = limit
    conditions, params = build_advanced_sql_conditions(filters, include_limit=True)
    conditions.append("location_name IS NOT NULL")
    conditions.append("location_name <> ''")
    sql = f"""
        SELECT
            location_name,
            SUM(
                CASE
                    WHEN LOWER(threat_level) = 'critical' THEN 10
                    WHEN LOWER(threat_level) = 'high' THEN 6
                    WHEN LOWER(threat_level) = 'medium' THEN 3
                    WHEN LOWER(threat_level) = 'low' THEN 1
                    ELSE 0
                END
            ) AS risk_score,
            COUNT(*) AS incident_count,
            COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('critical', 'high')) AS high_threat_count,
            AVG(latitude) AS latitude,
            AVG(longitude) AS longitude
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        GROUP BY location_name
        ORDER BY risk_score DESC, high_threat_count DESC, incident_count DESC
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()
    return [
        {
            "location": r[0],
            "risk_score": int(r[1] or 0),
            "incident_count": int(r[2] or 0),
            "high_threat_count": int(r[3] or 0),
            "latitude": float(r[4]) if r[4] is not None else None,
            "longitude": float(r[5]) if r[5] is not None else None,
            "map_link": map_link(r[4], r[5]),
        }
        for r in rows
    ]


def db_threat_distribution(days=30, location=None, filters=None):
    filters = _merge_plan_into_filters(filters or _filters_from_days(days, location))
    conditions, params = build_advanced_sql_conditions(filters)
    conditions.append("threat_level IS NOT NULL")
    conditions.append("threat_level <> ''")
    sql = f"""
        SELECT LOWER(threat_level) AS threat_level, COUNT(*) AS count
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        GROUP BY LOWER(threat_level)
        ORDER BY CASE LOWER(threat_level)
            WHEN 'critical' THEN 1 WHEN 'high' THEN 2 WHEN 'medium' THEN 3
            WHEN 'low' THEN 4 WHEN 'very_low' THEN 5 ELSE 6 END
    """
    rows = db_execute(sql, params).fetchall()
    return [{"threat_level": r[0], "badge": threat_badge(r[0]), "count": int(r[1])} for r in rows]


def db_incident_trends(days=30, group_by="day", location=None, threat_level=None, filters=None):
    filters = _merge_plan_into_filters(filters or _filters_from_days(days, location, threat_level))
    trunc = "day" if group_by not in ("week", "month") else group_by
    conditions, params = build_advanced_sql_conditions(filters)
    sql = f"""
        SELECT DATE_TRUNC('{trunc}', article_date)::date AS period,
               COUNT(*) AS count,
               COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high', 'critical')) AS high_critical
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        GROUP BY period
        ORDER BY period ASC
    """
    rows = db_execute(sql, params).fetchall()
    return [{"period": str(r[0]), "count": int(r[1]), "high_critical": int(r[2] or 0)} for r in rows]


def db_threat_evolution(days=30, filters=None):
    filters = _merge_plan_into_filters(filters or _filters_from_days(days))
    conditions, params = build_advanced_sql_conditions(filters)
    conditions.append("threat_level IS NOT NULL")
    sql = f"""
        SELECT DATE(article_date) AS period,
               LOWER(threat_level) AS threat_level,
               COUNT(*) AS count
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        GROUP BY period, LOWER(threat_level)
        ORDER BY period ASC
    """
    rows = db_execute(sql, params).fetchall()
    return [{"period": str(r[0]), "threat_level": r[1], "count": int(r[2])} for r in rows]


def db_report(days=30, mode="standard", filters=None):
    filters = _merge_plan_into_filters(filters or _filters_from_days(days))
    conditions, params = build_advanced_sql_conditions(filters)
    summary_sql = f"""
        SELECT
            COUNT(*) AS total,
            COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high', 'critical')) AS high_critical,
            COUNT(DISTINCT location_name) AS unique_locations,
            COUNT(DISTINCT incident_subcategory) AS unique_categories,
            MIN(article_date)::date AS start_date,
            MAX(article_date)::date AS end_date
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
    """
    row = db_execute(summary_sql, params).fetchone()
    summary = {
        "total_incidents": int(row[0] or 0) if row else 0,
        "high_critical_incidents": int(row[1] or 0) if row else 0,
        "unique_locations": int(row[2] or 0) if row else 0,
        "unique_categories": int(row[3] or 0) if row else 0,
        "start_date": str(row[4]) if row and row[4] else filters.get("start_date"),
        "end_date": str(row[5]) if row and row[5] else filters.get("end_date"),
    }
    days_for_grouping = infer_period_days(f"last {days} days", default=days)
    return {
        "mode": mode,
        "period_days": days,
        "since": filters.get("start_date"),
        "latest_date": filters.get("end_date"),
        "filters": filters,
        "filter_summary": _filters_to_public_summary(filters),
        "summary": summary,
        "top_categories": db_top_categories(days=days, limit=10, filters=filters),
        "threat_distribution": db_threat_distribution(days=days, filters=filters),
        "top_locations": db_top_locations(days=days, limit=10, filters=filters),
        "latest_incidents": db_advanced_list(dict(filters, limit=10)),
        "trends": db_incident_trends(days=days, group_by="day" if days <= 45 else "week", filters=filters),
        "hotspots": db_hotspots(days=days, limit=10),
        "emerging_locations": db_emerging_locations(days=days, limit=10),
        "forecasting_hook": {"available": False, "message": "Hook reserved for future Layer forecasting model integration."},
    }


def format_report_answer(data, display_language):
    s = data["summary"]
    cats = "\n".join(f"- {r['label']}: {r['count']}" for r in data.get("top_categories", [])[:5]) or "- No category data"
    locs = "\n".join(f"- {r['location']}: {r['count']} incidents" for r in data.get("top_locations", [])[:5]) or "- No location data"
    filter_line = data.get("filter_summary") or "No additional filters"
    title = "CNRS-L Intelligence Report"
    if display_language == "fr":
        return (
            f"{title} — {data['since']} à {data['latest_date']}\n"
            f"Filtres: {filter_line}\n\n"
            f"Résumé exécutif:\n"
            f"- Total des incidents: {s['total_incidents']}\n"
            f"- Incidents élevés/critiques: {s['high_critical_incidents']}\n"
            f"- Lieux affectés: {s['unique_locations']}\n"
            f"- Catégories actives: {s['unique_categories']}\n"
            f"- Période réelle: {s['start_date']} à {s['end_date']}\n\n"
            f"Top catégories:\n{cats}\n\nTop lieux:\n{locs}"
        )
    if display_language == "ar":
        return (
            f"تقرير استخباراتي CNRS-L — من {data['since']} إلى {data['latest_date']}\n"
            f"الفلاتر: {filter_line}\n\n"
            f"الملخص التنفيذي:\n"
            f"- مجموع الحوادث: {s['total_incidents']}\n"
            f"- الحوادث العالية/الحرجة: {s['high_critical_incidents']}\n"
            f"- المواقع المتأثرة: {s['unique_locations']}\n"
            f"- فئات الحوادث النشطة: {s['unique_categories']}\n"
            f"- الفترة الفعلية: {s['start_date']} إلى {s['end_date']}\n\n"
            f"أبرز الفئات:\n{cats}\n\nأبرز المواقع:\n{locs}"
        )
    return (
        f"{title} — {data['since']} to {data['latest_date']}\n"
        f"Filters: {filter_line}\n\n"
        f"Executive Summary:\n"
        f"- Total incidents: {s['total_incidents']}\n"
        f"- High/Critical incidents: {s['high_critical_incidents']}\n"
        f"- Affected locations: {s['unique_locations']}\n"
        f"- Active incident categories: {s['unique_categories']}\n"
        f"- Actual data period: {s['start_date']} to {s['end_date']}\n\n"
        f"Top Categories:\n{cats}\n\nTop Locations:\n{locs}\n\n"
        f"Operational Note: prioritize monitoring locations with repeated high/critical activity."
    )


def _is_clear_report_query(query):
    q = normalize_key(query)
    return any(x in q for x in [
        "generate report", "generate a report", "create report", "make report", "report for",
        "operational report", "intelligence report", "rapport", "genere un rapport", "génère un rapport",
        "تقرير", "أنشئ تقرير", "اعمل تقرير"
    ])


def _is_clear_high_risk_query(query):
    q = normalize_key(query)
    return any(x in q for x in [
        "highest risk", "high risk locations", "highest-risk", "most dangerous", "risk locations",
        "lieux a haut risque", "lieux à haut risque", "plus dangereux", "اخطر المناطق", "اعلى خطوره", "أعلى خطورة"
    ])


def _is_clear_top_categories_query(query):
    q = normalize_key(query)
    return any(x in q for x in [
        "most reported incident categories", "top incident categories", "reported incident categories",
        "categories this month", "top categories", "catégories", "categories", "الفئات", "تصنيفات"
    ])


def _is_clear_top_locations_query(query):
    q = normalize_key(query)
    return any(x in q for x in [
        "incidents by location", "show incidents by location", "most affected locations", "top locations",
        "locations for", "lieux", "par lieu", "حسب الموقع", "حسب المناطق", "اكثر المواقع"
    ])


def run_ai_assistant(query, display_language=None, use_qwen=True, session_id="default"):
    query = clean_text(query)
    language = detect_language(query)
    if display_language not in ("ar", "en", "fr"):
        display_language = language
    context = get_context(session_id)
    q = normalize_key(query)

    if is_greeting_or_smalltalk(query):
        return {
            "answer": greeting_response(display_language),
            "generated_operational_report": "",
            "intelligence": {"intent": "GREETING", "source": "fast_intent_router", "language": language, "display_language": display_language},
            "top_matches": [],
            "ui": rich_ui_payload("greeting", "CNRS-L Assistant", []),
        }

    if query_is_unsupported_operational_metric(query):
        answer = unsupported_operational_metric_answer(query, display_language)
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "GENERAL_HELP", "source": "unsupported_metric_guard"},
                "top_matches": [], "ui": rich_ui_payload("unsupported_metric", "Unsupported Operational Metric", [])}

    if any(x in q for x in ["tell me about yourself", "who are you", "what are you", "what can you do", "about yourself", "introduce yourself", "عرفني عن نفسك", "مين انت", "شو بتعمل"]):
        answer = greeting_response(display_language)
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "GENERAL_HELP", "source": "assistant_identity"},
                "top_matches": [], "ui": rich_ui_payload("general_help", "Assistant Introduction", [])}

    # General questions must go to Qwen/general before any default top-category fallback.
    if not is_database_related_query(query):
        answer = call_qwen_general(query, display_language, context=context)
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "GENERAL_HELP", "source": "qwen_general_fallback"},
                "top_matches": [], "ui": rich_ui_payload("general_qwen", "General Assistant Answer", [])}

    filters = infer_advanced_filters(query, context)
    days = infer_period_days(query, default=30)
    limit = filters.get("limit") or infer_limit(query, default=10)

    if _is_clear_report_query(query):
        data = db_report(days=days, mode="executive" if "executive" in q else "standard", filters=filters)
        answer = format_report_answer(data, display_language)
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "REPORT_REQUEST", "source": "hard_database_report", "task": "report", "data": data, "filters": filters},
                "top_matches": data.get("latest_incidents", [])[:DISPLAY_TOP_K],
                "ui": rich_ui_payload("report", "CNRS-L Intelligence Report", data)}

    if _is_clear_high_risk_query(query):
        data = db_high_risk_locations(days=days, limit=10, filters=filters)
        answer = format_analytics_answer("high_risk_locations", data, days, display_language, None, filters.get("threat_level"))
        # Make the period explicit if a date/year was requested.
        if data:
            answer = answer.replace(f"for the last {days} days", f"from {filters.get('start_date')} to {filters.get('end_date')}")
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_database_pre_router", "task": "high_risk_locations", "data": data, "filters": filters},
                "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [],
                "ui": rich_ui_payload("high_risk_locations", "High Risk Locations", data if isinstance(data, list) else [])}

    if _is_clear_top_categories_query(query):
        data = db_top_categories(days=days, limit=10, filters=filters)
        answer = format_analytics_answer("top_categories", data, days, display_language, filters.get("location"), filters.get("threat_level"))
        if data:
            answer = answer.replace(f"last {days} day(s)", f"{filters.get('start_date')} to {filters.get('end_date')}")
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_database_pre_router", "task": "top_categories", "data": data, "filters": filters},
                "top_matches": data[:DISPLAY_TOP_K], "ui": rich_ui_payload("top_categories", "Top Categories", data)}

    if _is_clear_top_locations_query(query):
        data = db_top_locations(days=days, limit=10, filters=filters)
        answer = format_analytics_answer("top_locations", data, days, display_language, None, filters.get("threat_level"))
        if data:
            answer = answer.replace(f"last {days} day(s)", f"{filters.get('start_date')} to {filters.get('end_date')}")
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_database_pre_router", "task": "top_locations", "data": data, "filters": filters},
                "top_matches": data[:DISPLAY_TOP_K], "ui": rich_ui_payload("top_locations", "Incidents by Location", data)}

    advanced_trigger = (
        classify_analytics_task(query) == "count_by_category" or query_requests_casualty_total(query)
        or any(x in q for x in ["give me", "show me", "list", "return", "donne", "donnez", "affiche", "liste", "اعطني", "اعرض", "كم", "how many", "combien"])
    )
    if advanced_trigger:
        if query_requests_casualty_total(query):
            data = db_casualty_summary(filters); task = "casualty_summary"; note = ""
        elif any(x in q for x in ["give me", "show me", "list", "return", "donne", "donnez", "affiche", "liste", "اعطني", "اعرض"]):
            data, note, filters = smart_relaxed_advanced_list(filters); task = "advanced_list"
        else:
            data = db_advanced_count(filters); task = "advanced_count"; note = ""
        answer = format_analytics_answer(task, data, days, display_language, filters.get("location"), filters.get("threat_level"))
        if note:
            answer = note + answer
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_database_pre_router", "task": task, "data": data, "filters": filters},
                "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [],
                "ui": rich_ui_payload(task, "Advanced Intelligence Query", data if isinstance(data, list) else [])}

    # Qwen remains the planner/brain for ambiguous database questions.
    plan = qwen_plan_query(query=query, display_language=display_language, context=context) if use_qwen else fallback_plan_query(query, context=context)
    # Ensure the planner cannot erase explicit user constraints.
    plan = _merge_plan_into_filters(filters, plan)
    plan["tool"] = plan.get("tool") or "general_qwen"
    if "intent" not in plan:
        plan["intent"] = "ANALYTICS_QUERY"
    result = execute_qwen_plan(query=query, plan=plan, display_language=display_language, context=context, use_qwen=use_qwen)
    result.setdefault("answer", "")
    if not clean_text(result.get("answer")):
        result["answer"] = "I processed the request, but no text answer was generated."
    result.setdefault("generated_operational_report", result.get("answer", ""))
    result.setdefault("intelligence", {})
    result["intelligence"]["display_language"] = display_language
    result["intelligence"]["detected_language"] = language
    return result


# =====================================================
# CNRS V14 OVERRIDES — LAYER 8 LOCATION CLUSTERING FOR AI ANSWERS
# =====================================================
# Purpose:
# Raw database rows may contain the same place in different aliases/languages
# (بيروت / Beirut / Beyrouth / beirut). For AI assistant outputs, locations
# must be clustered once by Layer 8 canonical location, then displayed in the
# user's answer language.

LOCATION_STOPWORDS_FOR_DISPLAY = {
    "", "unknown", "unspecified", "none", "null", "nan", "غير محدد", "غير معروف",
    "حراك", "حركه", "حركة", "حركات", "تحركات", "activity", "movement", "movements",
    "incident", "incidents", "reports", "news", "تقرير", "تقارير", "حوادث", "حادث"
}


def canonicalize_location_for_grouping(location_name):
    """Resolve any location alias to Layer 8 canonical location.
    Falls back to a normalized raw value only when Layer 8 has no alias.
    """
    ensure_layer8_loaded()
    raw = clean_text(location_name)
    key = normalize_key(raw)
    if not key or key in LOCATION_STOPWORDS_FOR_DISPLAY or key.isdigit():
        return ""
    canonical = get_canonical_location(raw)
    canonical = clean_text(canonical)
    return canonical or raw


def localized_location_label(canonical_or_raw, display_language="en", fallback="Unspecified"):
    """Return the display label for a canonical location in ar/en/fr.
    French uses the Latin alias because your Layer 8 KB mainly stores Arabic and Latin names.
    """
    ensure_layer8_loaded()
    canonical = clean_text(canonical_or_raw)
    if not canonical:
        return fallback
    label = get_location_name_by_language(canonical, display_language)
    return clean_text(label) or canonical or fallback


def _cluster_location_rows(rows, mode="top", display_language="en", limit=10):
    """Cluster raw location aggregate rows by Layer 8 canonical location.

    mode='top' rows: location, count, lat, lon, high_critical
    mode='risk' rows: location, risk_score, incident_count, high_threat_count, lat, lon
    mode='hotspots' rows: location, lat, lon, incident_count, high_critical_count, category_diversity
    """
    grouped = {}

    for r in rows:
        raw_location = clean_text(r[0])
        canonical = canonicalize_location_for_grouping(raw_location)
        if not canonical:
            continue

        if canonical not in grouped:
            grouped[canonical] = {
                "canonical_location": canonical,
                "raw_aliases": set(),
                "latitude_values": [],
                "longitude_values": [],
                "count": 0,
                "high_critical": 0,
                "risk_score": 0,
                "incident_count": 0,
                "high_threat_count": 0,
                "high_critical_count": 0,
                "category_diversity": 0,
            }

        g = grouped[canonical]
        g["raw_aliases"].add(raw_location)

        if mode == "top":
            g["count"] += int(r[1] or 0)
            if r[2] is not None:
                g["latitude_values"].append(float(r[2]))
            if r[3] is not None:
                g["longitude_values"].append(float(r[3]))
            g["high_critical"] += int(r[4] or 0)

        elif mode == "risk":
            g["risk_score"] += int(r[1] or 0)
            g["incident_count"] += int(r[2] or 0)
            g["high_threat_count"] += int(r[3] or 0)
            if r[4] is not None:
                g["latitude_values"].append(float(r[4]))
            if r[5] is not None:
                g["longitude_values"].append(float(r[5]))

        elif mode == "hotspots":
            if r[1] is not None:
                g["latitude_values"].append(float(r[1]))
            if r[2] is not None:
                g["longitude_values"].append(float(r[2]))
            g["incident_count"] += int(r[3] or 0)
            g["high_critical_count"] += int(r[4] or 0)
            g["category_diversity"] = max(g["category_diversity"], int(r[5] or 0))

    result = []
    for canonical, g in grouped.items():
        lat = sum(g["latitude_values"]) / len(g["latitude_values"]) if g["latitude_values"] else None
        lon = sum(g["longitude_values"]) / len(g["longitude_values"]) if g["longitude_values"] else None
        label = localized_location_label(canonical, display_language)

        if mode == "top":
            result.append({
                "location": label,
                "canonical_location": canonical,
                "raw_aliases": sorted(g["raw_aliases"]),
                "count": int(g["count"]),
                "latitude": lat,
                "longitude": lon,
                "map_link": map_link(lat, lon),
                "high_critical": int(g["high_critical"]),
            })
        elif mode == "risk":
            result.append({
                "location": label,
                "canonical_location": canonical,
                "raw_aliases": sorted(g["raw_aliases"]),
                "risk_score": int(g["risk_score"]),
                "incident_count": int(g["incident_count"]),
                "high_threat_count": int(g["high_threat_count"]),
                "latitude": lat,
                "longitude": lon,
                "map_link": map_link(lat, lon),
            })
        elif mode == "hotspots":
            result.append({
                "location": label,
                "canonical_location": canonical,
                "raw_aliases": sorted(g["raw_aliases"]),
                "latitude": lat,
                "longitude": lon,
                "incident_count": int(g["incident_count"]),
                "high_critical_count": int(g["high_critical_count"]),
                "category_diversity": int(g["category_diversity"]),
                "map_link": map_link(lat, lon),
            })

    if mode == "risk":
        result.sort(key=lambda x: (x["risk_score"], x["high_threat_count"], x["incident_count"]), reverse=True)
    elif mode == "hotspots":
        result.sort(key=lambda x: (x["high_critical_count"], x["incident_count"], x["category_diversity"]), reverse=True)
    else:
        result.sort(key=lambda x: (x["high_critical"], x["count"]), reverse=True)

    return result[:limit]


def localize_location_rows(rows, display_language="en"):
    """Localize already clustered rows at formatting time."""
    output = []
    for row in rows or []:
        item = dict(row)
        canonical = item.get("canonical_location") or item.get("location") or item.get("location_name")
        if canonical:
            label = localized_location_label(canonical, display_language, fallback=item.get("location") or item.get("location_name") or "Unspecified")
            if "location" in item:
                item["location"] = label
            if "location_name" in item:
                item["location_name"] = label
        output.append(item)
    return output


# Preserve previous formatters so we only override location-related parts.
_PRE_V14_format_analytics_answer = format_analytics_answer
_PRE_V14_format_report_answer = format_report_answer


def db_top_locations(days=30, limit=10, threat_level=None, filters=None, display_language="en"):
    filters = _merge_plan_into_filters(filters or _filters_from_days(days, None, threat_level))
    # Pull extra raw rows because several aliases may collapse into the same canonical place.
    raw_limit = max(limit * 8, 50)
    filters["limit"] = raw_limit
    conditions, params = build_advanced_sql_conditions(filters, include_limit=True)
    conditions.append("location_name IS NOT NULL")
    conditions.append("location_name <> ''")
    sql = f"""
        SELECT location_name,
               COUNT(*) AS count,
               AVG(latitude) AS latitude,
               AVG(longitude) AS longitude,
               COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high', 'critical')) AS high_critical
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        GROUP BY location_name
        ORDER BY high_critical DESC, count DESC
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()
    return _cluster_location_rows(rows, mode="top", display_language=display_language, limit=limit)


def db_high_risk_locations(days=30, limit=10, filters=None, display_language="en"):
    filters = _merge_plan_into_filters(filters or _filters_from_days(days))
    raw_limit = max(limit * 8, 50)
    filters["limit"] = raw_limit
    conditions, params = build_advanced_sql_conditions(filters, include_limit=True)
    conditions.append("location_name IS NOT NULL")
    conditions.append("location_name <> ''")
    sql = f"""
        SELECT
            location_name,
            SUM(
                CASE
                    WHEN LOWER(threat_level) = 'critical' THEN 10
                    WHEN LOWER(threat_level) = 'high' THEN 6
                    WHEN LOWER(threat_level) = 'medium' THEN 3
                    WHEN LOWER(threat_level) = 'low' THEN 1
                    ELSE 0
                END
            ) AS risk_score,
            COUNT(*) AS incident_count,
            COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('critical', 'high')) AS high_threat_count,
            AVG(latitude) AS latitude,
            AVG(longitude) AS longitude
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        GROUP BY location_name
        ORDER BY risk_score DESC, high_threat_count DESC, incident_count DESC
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()
    return _cluster_location_rows(rows, mode="risk", display_language=display_language, limit=limit)


def db_hotspots(days=30, limit=10, filters=None, display_language="en"):
    filters = _merge_plan_into_filters(filters or _filters_from_days(days))
    raw_limit = max(limit * 8, 50)
    filters["limit"] = raw_limit
    conditions, params = build_advanced_sql_conditions(filters, include_limit=True)
    conditions.append("location_name IS NOT NULL")
    conditions.append("location_name <> ''")
    conditions.append("latitude IS NOT NULL")
    conditions.append("longitude IS NOT NULL")
    sql = f"""
        SELECT location_name,
               AVG(latitude) AS latitude,
               AVG(longitude) AS longitude,
               COUNT(*) AS incident_count,
               COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high', 'critical')) AS high_critical_count,
               COUNT(DISTINCT incident_subcategory) AS category_diversity
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        GROUP BY location_name
        ORDER BY high_critical_count DESC, incident_count DESC, category_diversity DESC
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()
    return _cluster_location_rows(rows, mode="hotspots", display_language=display_language, limit=limit)


def db_report(days=30, mode="standard", filters=None, display_language="en"):
    filters = _merge_plan_into_filters(filters or _filters_from_days(days))
    conditions, params = build_advanced_sql_conditions(filters)
    summary_sql = f"""
        SELECT
            COUNT(*) AS total,
            COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high', 'critical')) AS high_critical,
            COUNT(DISTINCT location_name) AS unique_locations,
            COUNT(DISTINCT incident_subcategory) AS unique_categories,
            MIN(article_date)::date AS start_date,
            MAX(article_date)::date AS end_date
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
    """
    row = db_execute(summary_sql, params).fetchone()
    summary = {
        "total_incidents": int(row[0] or 0) if row else 0,
        "high_critical_incidents": int(row[1] or 0) if row else 0,
        "unique_locations": int(row[2] or 0) if row else 0,
        "unique_categories": int(row[3] or 0) if row else 0,
        "start_date": str(row[4]) if row and row[4] else filters.get("start_date"),
        "end_date": str(row[5]) if row and row[5] else filters.get("end_date"),
    }
    return {
        "mode": mode,
        "period_days": days,
        "since": filters.get("start_date"),
        "latest_date": filters.get("end_date"),
        "filters": filters,
        "filter_summary": _filters_to_public_summary(filters),
        "summary": summary,
        "top_categories": db_top_categories(days=days, limit=10, filters=filters),
        "threat_distribution": db_threat_distribution(days=days, filters=filters),
        "top_locations": db_top_locations(days=days, limit=10, filters=filters, display_language=display_language),
        "latest_incidents": db_advanced_list(dict(filters, limit=10)),
        "trends": db_incident_trends(days=days, group_by="day" if days <= 45 else "week", filters=filters),
        "hotspots": db_hotspots(days=days, limit=10, filters=filters, display_language=display_language),
        "emerging_locations": db_emerging_locations(days=days, limit=10),
        "forecasting_hook": {"available": False, "message": "Hook reserved for future Layer forecasting model integration."},
    }


def format_analytics_answer(task, data, days, display_language, location=None, threat_level=None):
    if task in ("top_locations", "high_risk_locations", "hotspots") and isinstance(data, list):
        data = localize_location_rows(data, display_language)
    return _PRE_V14_format_analytics_answer(task, data, days, display_language, location, threat_level)


def format_report_answer(data, display_language):
    if isinstance(data, dict) and isinstance(data.get("top_locations"), list):
        data = dict(data)
        data["top_locations"] = localize_location_rows(data.get("top_locations"), display_language)
    return _PRE_V14_format_report_answer(data, display_language)

# =====================================================
# CNRS V15 OVERRIDES — EXPLICIT ANSWER LANGUAGE CONTROLS LOCATION LANGUAGE
# =====================================================
# If the user says "in arabic", "in english", or "in french", this means:
# 1) filter the news/articles by that language when applicable, AND
# 2) display the answer and Layer 8 clustered locations in that language.

_PRE_V15_run_ai_assistant = run_ai_assistant
_PRE_V15_execute_qwen_plan = execute_qwen_plan


def infer_requested_answer_language(query):
    """Detect requested output/display language from the user's wording.

    This is intentionally separate from detect_language(query). Example:
    'Generate a report for explosion in 2020 in arabic' is written in English,
    but the requested answer/location display language is Arabic.
    """
    q = normalize_key(query)

    ar_terms = [
        "in arabic", "arabic", "arabic language", "answer in arabic", "show in arabic",
        "باللغة العربية", "باللغه العربيه", "بالعربي", "عربي", "باللغة العربيه",
        "en arabe", "langue arabe", "arabe"
    ]
    fr_terms = [
        "in french", "french", "french language", "answer in french", "show in french",
        "en francais", "en français", "francais", "français", "langue francaise", "langue française",
        "بالفرنسي", "باللغة الفرنسية", "باللغه الفرنسيه", "فرنسي"
    ]
    en_terms = [
        "in english", "english", "english language", "answer in english", "show in english",
        "en anglais", "anglais", "langue anglaise",
        "بالانجليزي", "بالإنجليزي", "باللغة الانجليزية", "باللغه الانجليزيه", "انجليزي"
    ]

    if any(normalize_key(x) in q for x in ar_terms):
        return "ar"
    if any(normalize_key(x) in q for x in fr_terms):
        return "fr"
    if any(normalize_key(x) in q for x in en_terms):
        return "en"
    return None


def resolve_display_language(query, provided_display_language=None):
    """Explicit language request wins over frontend/default language."""
    requested = infer_requested_answer_language(query)
    if requested in ("ar", "en", "fr"):
        return requested
    if provided_display_language in ("ar", "en", "fr"):
        return provided_display_language
    return detect_language(query)


def execute_qwen_plan(query, plan, display_language, context=None, use_qwen=True):
    # Ensure ambiguous Qwen-routed questions also obey explicit output language.
    display_language = resolve_display_language(query, display_language)
    return _PRE_V15_execute_qwen_plan(query, plan, display_language, context=context, use_qwen=use_qwen)


def run_ai_assistant(query, display_language=None, use_qwen=True, session_id="default"):
    # Force the display language before any report/location/clustered-location call.
    display_language = resolve_display_language(query, display_language)

    query = clean_text(query)
    language = detect_language(query)
    context = get_context(session_id)
    q = normalize_key(query)

    if is_greeting_or_smalltalk(query):
        return {
            "answer": greeting_response(display_language),
            "generated_operational_report": "",
            "intelligence": {"intent": "GREETING", "source": "fast_intent_router", "language": language, "display_language": display_language},
            "top_matches": [],
            "ui": rich_ui_payload("greeting", "CNRS-L Assistant", []),
        }

    if query_is_unsupported_operational_metric(query):
        answer = unsupported_operational_metric_answer(query, display_language)
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "GENERAL_HELP", "source": "unsupported_metric_guard", "display_language": display_language},
                "top_matches": [], "ui": rich_ui_payload("unsupported_metric", "Unsupported Operational Metric", [])}

    if any(x in q for x in ["tell me about yourself", "who are you", "what are you", "what can you do", "about yourself", "introduce yourself", "عرفني عن نفسك", "مين انت", "شو بتعمل"]):
        answer = greeting_response(display_language)
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "GENERAL_HELP", "source": "assistant_identity", "display_language": display_language},
                "top_matches": [], "ui": rich_ui_payload("general_help", "Assistant Introduction", [])}

    if not is_database_related_query(query):
        answer = call_qwen_general(query, display_language, context=context)
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "GENERAL_HELP", "source": "qwen_general_fallback", "display_language": display_language},
                "top_matches": [], "ui": rich_ui_payload("general_qwen", "General Assistant Answer", [])}

    filters = infer_advanced_filters(query, context)
    days = infer_period_days(query, default=30)
    limit = filters.get("limit") or infer_limit(query, default=10)

    if _is_clear_report_query(query):
        data = db_report(
            days=days,
            mode="executive" if "executive" in q else "standard",
            filters=filters,
            display_language=display_language,
        )
        answer = format_report_answer(data, display_language)
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "REPORT_REQUEST", "source": "hard_database_report", "task": "report", "data": data, "filters": filters, "display_language": display_language},
                "top_matches": data.get("latest_incidents", [])[:DISPLAY_TOP_K],
                "ui": rich_ui_payload("report", "CNRS-L Intelligence Report", data)}

    if _is_clear_high_risk_query(query):
        data = db_high_risk_locations(days=days, limit=10, filters=filters, display_language=display_language)
        answer = format_analytics_answer("high_risk_locations", data, days, display_language, None, filters.get("threat_level"))
        if data:
            answer = answer.replace(f"for the last {days} days", f"from {filters.get('start_date')} to {filters.get('end_date')}")
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_database_pre_router", "task": "high_risk_locations", "data": data, "filters": filters, "display_language": display_language},
                "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [],
                "ui": rich_ui_payload("high_risk_locations", "High Risk Locations", data if isinstance(data, list) else [])}

    if _is_clear_top_categories_query(query):
        data = db_top_categories(days=days, limit=10, filters=filters)
        answer = format_analytics_answer("top_categories", data, days, display_language, filters.get("location"), filters.get("threat_level"))
        if data:
            answer = answer.replace(f"last {days} day(s)", f"{filters.get('start_date')} to {filters.get('end_date')}")
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_database_pre_router", "task": "top_categories", "data": data, "filters": filters, "display_language": display_language},
                "top_matches": data[:DISPLAY_TOP_K], "ui": rich_ui_payload("top_categories", "Top Categories", data)}

    if _is_clear_top_locations_query(query):
        data = db_top_locations(days=days, limit=10, filters=filters, display_language=display_language)
        answer = format_analytics_answer("top_locations", data, days, display_language, None, filters.get("threat_level"))
        if data:
            answer = answer.replace(f"last {days} day(s)", f"{filters.get('start_date')} to {filters.get('end_date')}")
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_database_pre_router", "task": "top_locations", "data": data, "filters": filters, "display_language": display_language},
                "top_matches": data[:DISPLAY_TOP_K], "ui": rich_ui_payload("top_locations", "Incidents by Location", data)}

    advanced_trigger = (
        classify_analytics_task(query) == "count_by_category" or query_requests_casualty_total(query)
        or any(x in q for x in ["give me", "show me", "list", "return", "donne", "donnez", "affiche", "liste", "اعطني", "اعرض", "كم", "how many", "combien"])
    )
    if advanced_trigger:
        if query_requests_casualty_total(query):
            data = db_casualty_summary(filters); task = "casualty_summary"; note = ""
        elif any(x in q for x in ["give me", "show me", "list", "return", "donne", "donnez", "affiche", "liste", "اعطني", "اعرض"]):
            data, note, filters = smart_relaxed_advanced_list(filters); task = "advanced_list"
        else:
            data = db_advanced_count(filters); task = "advanced_count"; note = ""
        answer = format_analytics_answer(task, data, days, display_language, filters.get("location"), filters.get("threat_level"))
        if note:
            answer = note + answer
        return {"answer": answer, "generated_operational_report": answer,
                "intelligence": {"intent": "ANALYTICS_QUERY", "source": "hard_database_pre_router", "task": task, "data": data, "filters": filters, "display_language": display_language},
                "top_matches": data[:DISPLAY_TOP_K] if isinstance(data, list) else [],
                "ui": rich_ui_payload(task, "Advanced Intelligence Query", data if isinstance(data, list) else [])}

    plan = qwen_plan_query(query=query, display_language=display_language, context=context) if use_qwen else fallback_plan_query(query, context=context)
    plan = _merge_plan_into_filters(filters, plan)
    plan["tool"] = plan.get("tool") or "general_qwen"
    if "intent" not in plan:
        plan["intent"] = "ANALYTICS_QUERY"
    result = execute_qwen_plan(query=query, plan=plan, display_language=display_language, context=context, use_qwen=use_qwen)
    result.setdefault("answer", "")
    if not clean_text(result.get("answer")):
        result["answer"] = "I processed the request, but no text answer was generated."
    result.setdefault("generated_operational_report", result.get("answer", ""))
    result.setdefault("intelligence", {})
    result["intelligence"]["display_language"] = display_language
    result["intelligence"]["detected_language"] = language
    return result


# =====================================================
# CNRS V16 OVERRIDES — LANGUAGE-AWARE LOCATION DISPLAY + POI CLUSTER FIX
# =====================================================
# Fixes cases where clustered locations were still displayed in Latin/French
# even when the user explicitly requested Arabic output. This keeps the same
# Layer 8 clustering idea, but adds a stable manual fallback for high-value
# Lebanese aliases/POIs when Layer 8 does not contain the requested language.

MANUAL_LOCATION_CANONICAL_MAP = {
    # Beirut city
    "beirut": "beirut",
    "beyrouth": "beirut",
    "بيروت": "beirut",
    "بيروت الاداريه": "beirut",
    "بيروت الادارية": "beirut",

    # Beirut port / Port de Beyrouth should stay a POI, but display in requested language
    "port de beyrouth": "beirut_port",
    "port of beirut": "beirut_port",
    "beirut port": "beirut_port",
    "مرفا بيروت": "beirut_port",
    "مرفأ بيروت": "beirut_port",
    "مرفأ بيروت البحري": "beirut_port",

    # Common Lebanese locations frequently appearing in reports
    "tyre": "tyre",
    "sour": "tyre",
    "صور": "tyre",
    "nabatieh": "nabatieh",
    "nabatyeh": "nabatieh",
    "النبطيه": "nabatieh",
    "النبطية": "nabatieh",
    "jbeil": "jbeil",
    "byblos": "jbeil",
    "جبيل": "jbeil",
    "tripoli": "tripoli",
    "طرابلس": "tripoli",
    "saida": "saida",
    "sidon": "saida",
    "صيدا": "saida",
    "baalbek": "baalbek",
    "بعلبك": "baalbek",
    "bekaa": "bekaa",
    "البقاع": "bekaa",
    "south lebanon": "south_lebanon",
    "جنوب لبنان": "south_lebanon",
    "lebanon": "lebanon",
    "لبنان": "lebanon",
}

MANUAL_LOCATION_LABELS = {
    "beirut": {"ar": "بيروت", "en": "Beirut", "fr": "Beyrouth"},
    "beirut_port": {"ar": "مرفأ بيروت", "en": "Beirut Port", "fr": "Port de Beyrouth"},
    "tyre": {"ar": "صور", "en": "Tyre", "fr": "Tyr"},
    "nabatieh": {"ar": "النبطية", "en": "Nabatieh", "fr": "Nabatieh"},
    "jbeil": {"ar": "جبيل", "en": "Jbeil", "fr": "Byblos"},
    "tripoli": {"ar": "طرابلس", "en": "Tripoli", "fr": "Tripoli"},
    "saida": {"ar": "صيدا", "en": "Sidon", "fr": "Saïda"},
    "baalbek": {"ar": "بعلبك", "en": "Baalbek", "fr": "Baalbek"},
    "bekaa": {"ar": "البقاع", "en": "Bekaa", "fr": "Békaa"},
    "south_lebanon": {"ar": "جنوب لبنان", "en": "South Lebanon", "fr": "Sud-Liban"},
    "lebanon": {"ar": "لبنان", "en": "Lebanon", "fr": "Liban"},
}


def _manual_location_canonical(value):
    key = normalize_key(value)
    if not key:
        return ""
    return MANUAL_LOCATION_CANONICAL_MAP.get(key, "")


def _manual_location_label(canonical_or_raw, display_language="en"):
    key = normalize_key(canonical_or_raw)
    manual_key = MANUAL_LOCATION_CANONICAL_MAP.get(key, key)
    labels = MANUAL_LOCATION_LABELS.get(manual_key)
    if labels:
        return labels.get(display_language) or labels.get("en") or clean_text(canonical_or_raw)
    return ""


def _pick_alias_for_language(raw_aliases, display_language="en"):
    """Choose the best raw DB alias in the requested language when Layer 8 has no label."""
    aliases = [clean_text(a) for a in (raw_aliases or []) if clean_text(a)]
    if not aliases:
        return ""

    if display_language == "ar":
        arabic = [a for a in aliases if re.search(r"[\u0600-\u06FF]", a)]
        if arabic:
            return sorted(arabic, key=len)[0]

    latin = [a for a in aliases if not re.search(r"[\u0600-\u06FF]", a)]
    if latin:
        # French prefers Beyrouth/Port de Beyrouth when present.
        if display_language == "fr":
            fr_like = [a for a in latin if any(x in normalize_key(a) for x in ["beyrouth", "port de", "liban"])]
            if fr_like:
                return sorted(fr_like, key=len)[0]
        return sorted(latin, key=len)[0]

    return aliases[0]


def canonicalize_location_for_grouping(location_name):
    """Resolve raw DB location to a canonical grouping key.

    Order:
    1) manual Layer9/POI-style alias override for frequent cases;
    2) Layer 8 alias dictionary;
    3) normalized raw fallback.
    """
    ensure_layer8_loaded()
    raw = clean_text(location_name)
    key = normalize_key(raw)
    if not key or key in LOCATION_STOPWORDS_FOR_DISPLAY or key.isdigit():
        return ""

    manual = _manual_location_canonical(raw)
    if manual:
        return manual

    canonical = clean_text(get_canonical_location(raw))
    if canonical and canonical != raw:
        manual_from_canonical = _manual_location_canonical(canonical)
        return manual_from_canonical or canonical

    return manual or canonical or raw


def localized_location_label(canonical_or_raw, display_language="en", fallback="Unspecified", raw_aliases=None):
    """Return the location label in the requested answer language.

    This explicitly fixes cases like:
    - ar -> مرفأ بيروت / بيروت
    - en -> Beirut Port / Beirut
    - fr -> Port de Beyrouth / Beyrouth
    even if Layer 8 lacks that display alias.
    """
    ensure_layer8_loaded()
    canonical = clean_text(canonical_or_raw)
    if not canonical:
        return fallback

    manual = _manual_location_label(canonical, display_language)
    if manual:
        return manual

    # Try Layer 8 aliases first.
    label = clean_text(get_location_name_by_language(canonical, display_language))
    if label and label != canonical:
        if display_language == "ar" and not re.search(r"[\u0600-\u06FF]", label):
            # Layer 8 returned a Latin fallback; try raw Arabic aliases before accepting it.
            alias = _pick_alias_for_language(raw_aliases, display_language)
            return alias or label
        return label

    # Try raw aliases from the grouped DB rows.
    alias = _pick_alias_for_language(raw_aliases, display_language)
    if alias:
        return alias

    return clean_text(label) or canonical or fallback


def _cluster_location_rows(rows, mode="top", display_language="en", limit=10):
    """Cluster raw location aggregate rows by canonical location and localize display."""
    grouped = {}

    for r in rows:
        raw_location = clean_text(r[0])
        canonical = canonicalize_location_for_grouping(raw_location)
        if not canonical:
            continue

        if canonical not in grouped:
            grouped[canonical] = {
                "canonical_location": canonical,
                "raw_aliases": set(),
                "latitude_values": [],
                "longitude_values": [],
                "count": 0,
                "high_critical": 0,
                "risk_score": 0,
                "incident_count": 0,
                "high_threat_count": 0,
                "high_critical_count": 0,
                "category_diversity": 0,
            }

        g = grouped[canonical]
        g["raw_aliases"].add(raw_location)

        if mode == "top":
            g["count"] += int(r[1] or 0)
            if r[2] is not None:
                g["latitude_values"].append(float(r[2]))
            if r[3] is not None:
                g["longitude_values"].append(float(r[3]))
            g["high_critical"] += int(r[4] or 0)

        elif mode == "risk":
            g["risk_score"] += int(r[1] or 0)
            g["incident_count"] += int(r[2] or 0)
            g["high_threat_count"] += int(r[3] or 0)
            if r[4] is not None:
                g["latitude_values"].append(float(r[4]))
            if r[5] is not None:
                g["longitude_values"].append(float(r[5]))

        elif mode == "hotspots":
            if r[1] is not None:
                g["latitude_values"].append(float(r[1]))
            if r[2] is not None:
                g["longitude_values"].append(float(r[2]))
            g["incident_count"] += int(r[3] or 0)
            g["high_critical_count"] += int(r[4] or 0)
            g["category_diversity"] = max(g["category_diversity"], int(r[5] or 0))

    result = []
    for canonical, g in grouped.items():
        lat = sum(g["latitude_values"]) / len(g["latitude_values"]) if g["latitude_values"] else None
        lon = sum(g["longitude_values"]) / len(g["longitude_values"]) if g["longitude_values"] else None
        aliases = sorted(g["raw_aliases"])
        label = localized_location_label(canonical, display_language, raw_aliases=aliases)

        base = {
            "location": label,
            "canonical_location": canonical,
            "raw_aliases": aliases,
            "latitude": lat,
            "longitude": lon,
            "map_link": map_link(lat, lon),
        }
        if mode == "top":
            base.update({"count": int(g["count"]), "high_critical": int(g["high_critical"])})
        elif mode == "risk":
            base.update({"risk_score": int(g["risk_score"]), "incident_count": int(g["incident_count"]), "high_threat_count": int(g["high_threat_count"])})
        elif mode == "hotspots":
            base.update({"incident_count": int(g["incident_count"]), "high_critical_count": int(g["high_critical_count"]), "category_diversity": int(g["category_diversity"])})
        result.append(base)

    if mode == "risk":
        result.sort(key=lambda x: (x.get("risk_score", 0), x.get("high_threat_count", 0), x.get("incident_count", 0)), reverse=True)
    elif mode == "hotspots":
        result.sort(key=lambda x: (x.get("high_critical_count", 0), x.get("incident_count", 0), x.get("category_diversity", 0)), reverse=True)
    else:
        result.sort(key=lambda x: (x.get("high_critical", 0), x.get("count", 0)), reverse=True)

    return result[:limit]


def localize_location_rows(rows, display_language="en"):
    output = []
    for row in rows or []:
        item = dict(row)
        canonical = item.get("canonical_location") or item.get("location") or item.get("location_name")
        aliases = item.get("raw_aliases") or []
        if canonical:
            label = localized_location_label(
                canonical,
                display_language,
                fallback=item.get("location") or item.get("location_name") or "Unspecified",
                raw_aliases=aliases,
            )
            if "location" in item:
                item["location"] = label
            if "location_name" in item:
                item["location_name"] = label
        output.append(item)
    return output


# Category labels in reports should also respect requested Arabic/French/English.
CATEGORY_DISPLAY_LABELS = {
    "industrial_explosion": {"ar": "انفجار صناعي", "en": "Industrial Explosion", "fr": "Explosion industrielle"},
    "explosive_attack": {"ar": "هجوم متفجر", "en": "Explosive Attack", "fr": "Attaque explosive"},
    "military_airstrike": {"ar": "غارة جوية", "en": "Military Airstrike", "fr": "Frappe aérienne"},
    "armed_clash": {"ar": "اشتباك مسلح", "en": "Armed Clash", "fr": "Affrontement armé"},
    "civil_unrest_protest": {"ar": "احتجاجات واضطرابات", "en": "Civil Unrest Protest", "fr": "Manifestation / troubles civils"},
    "road_transport_accident": {"ar": "حادث سير", "en": "Road Transport Accident", "fr": "Accident routier"},
    "urban_fire": {"ar": "حريق حضري", "en": "Urban Fire", "fr": "Incendie urbain"},
    "wildfire": {"ar": "حريق أحراج", "en": "Wildfire", "fr": "Feu de forêt"},
    "epidemic": {"ar": "وباء", "en": "Epidemic", "fr": "Épidémie"},
    "flood": {"ar": "فيضانات", "en": "Flood", "fr": "Inondation"},
    "earthquake": {"ar": "زلزال", "en": "Earthquake", "fr": "Séisme"},
    "military_threat_warning": {"ar": "تحذير تهديد عسكري", "en": "Military Threat Warning", "fr": "Alerte de menace militaire"},
    "firearm_incident": {"ar": "حادث إطلاق نار", "en": "Firearm Incident", "fr": "Incident par arme à feu"},
}


def localized_category_label(value, display_language="en"):
    key = normalize_key(value)
    labels = CATEGORY_DISPLAY_LABELS.get(key)
    if labels:
        return labels.get(display_language) or labels.get("en")
    return humanize_label(value)


def _localize_category_rows(rows, display_language="en"):
    out = []
    for row in rows or []:
        item = dict(row)
        cat = item.get("category") or item.get("incident_subcategory") or item.get("label")
        if cat:
            item["label"] = localized_category_label(cat, display_language)
            if "incident_subcategory_label" in item:
                item["incident_subcategory_label"] = localized_category_label(cat, display_language)
        out.append(item)
    return out


_PRE_V16_format_report_answer = format_report_answer
_PRE_V16_format_analytics_answer = format_analytics_answer


def format_report_answer(data, display_language):
    if isinstance(data, dict):
        data = dict(data)
        if isinstance(data.get("top_locations"), list):
            data["top_locations"] = localize_location_rows(data.get("top_locations"), display_language)
        if isinstance(data.get("top_categories"), list):
            data["top_categories"] = _localize_category_rows(data.get("top_categories"), display_language)
    return _PRE_V16_format_report_answer(data, display_language)


def format_analytics_answer(task, data, days, display_language, location=None, threat_level=None):
    if task in ("top_locations", "high_risk_locations", "hotspots") and isinstance(data, list):
        data = localize_location_rows(data, display_language)
    if task in ("top_categories", "latest_incidents", "advanced_list", "list_filtered_incidents") and isinstance(data, list):
        data = _localize_category_rows(data, display_language)
    return _PRE_V16_format_analytics_answer(task, data, days, display_language, location, threat_level)

# =====================================================
# CNRS V17 OVERRIDES — EXCLUDE GENERIC COUNTRY LOCATIONS
# =====================================================
# Generic country-level labels like Lebanon/Liban/لبنان should not appear in
# Top Locations / Hotspots / High-Risk Locations because they are not useful
# operational locations. They are treated as country-scope words, not places.

GENERIC_COUNTRY_LOCATION_KEYS = {
    "lebanon", "liban", "لبنان", "لبناني", "لبنانيه", "لبنانية",
    "the lebanon", "republique libanaise", "république libanaise",
    "الجمهوريه اللبنانيه", "الجمهورية اللبنانية"
}


def is_generic_country_location(value):
    key = normalize_key(value)
    if not key:
        return False
    if key in GENERIC_COUNTRY_LOCATION_KEYS:
        return True
    manual_key = MANUAL_LOCATION_CANONICAL_MAP.get(key, "") if 'MANUAL_LOCATION_CANONICAL_MAP' in globals() else ""
    return normalize_key(manual_key) == "lebanon"


_PRE_V17_detect_query_location = detect_query_location
_PRE_V17_canonicalize_location_for_grouping = canonicalize_location_for_grouping
_PRE_V17_localized_location_label = localized_location_label


def detect_query_location(query, display_language, context=None):
    """Layer 8 location detector, but country-level Lebanon/Liban/لبنان is not
    returned as a specific location. This prevents filters like location_name='Lebanon'.
    """
    info = _PRE_V17_detect_query_location(query, display_language, context=context)
    if not isinstance(info, dict):
        return info

    if (
        is_generic_country_location(info.get("canonical_location"))
        or is_generic_country_location(info.get("display_location"))
        or is_generic_country_location(info.get("matched_alias"))
    ):
        return {
            "canonical_location": "",
            "display_location": "",
            "matched_alias": "",
            "latitude": None,
            "longitude": None,
            "admin_level": "",
            "priority": 0,
        }

    return info


def canonicalize_location_for_grouping(location_name):
    """Resolve location alias for grouping, excluding country-level generic labels.
    Example: Lebanon/Liban/لبنان are removed from rankings; Beirut/Port of Beirut stay.
    """
    raw = clean_text(location_name)
    if not raw or is_generic_country_location(raw):
        return ""

    manual = _manual_location_canonical(raw) if '_manual_location_canonical' in globals() else ""
    if manual:
        if is_generic_country_location(manual):
            return ""
        return manual

    canonical = _PRE_V17_canonicalize_location_for_grouping(raw)
    if not canonical or is_generic_country_location(canonical):
        return ""
    return canonical


def localized_location_label(canonical_or_raw, display_language="en", fallback="Unspecified", raw_aliases=None, **kwargs):
    """Return localized label, but never display generic country-level locations
    as ranked operational places.

    Accepts raw_aliases because older Layer 8 clustering helpers call
    localized_location_label(..., raw_aliases=aliases). v17 accidentally
    removed this argument from the final override, causing:
    localized_location_label() got an unexpected keyword argument 'raw_aliases'.
    """
    if is_generic_country_location(canonical_or_raw):
        return ""

    try:
        label = _PRE_V17_localized_location_label(
            canonical_or_raw,
            display_language,
            fallback=fallback,
            raw_aliases=raw_aliases
        )
    except TypeError:
        label = _PRE_V17_localized_location_label(
            canonical_or_raw,
            display_language,
            fallback=fallback
        )

    if is_generic_country_location(label):
        return ""
    return label

# =====================================================
# CNRS V19 OVERRIDES — LANGUAGE REQUEST VS DATA LANGUAGE FILTER
# =====================================================
# Important rule:
# - For aggregate intelligence (high-risk locations, top locations, hotspots,
#   reports, trends, threat distribution), "in French / in Arabic / in English"
#   means answer/location DISPLAY LANGUAGE, not article-language filtering.
# - For direct incident listing/counting, the existing language_filter remains
#   available so the user can request Arabic/French/English records.
# - To force DB article-language filtering in aggregate queries, use explicit
#   wording like "where language is French", "French news/articles", etc.

_PRE_V19_infer_advanced_filters = infer_advanced_filters
_PRE_V19_db_top_categories = db_top_categories
_PRE_V19_db_top_locations = db_top_locations
_PRE_V19_db_high_risk_locations = db_high_risk_locations
_PRE_V19_db_hotspots = db_hotspots
_PRE_V19_db_report = db_report
_PRE_V19_db_threat_distribution = db_threat_distribution
_PRE_V19_db_incident_trends = db_incident_trends
_PRE_V19_db_threat_evolution = db_threat_evolution


def infer_strict_article_language_filter(query):
    """True only when the user clearly wants to filter DB article/news language.

    Examples treated as strict:
    - where language is French
    - language=fr
    - French news / Arabic articles / articles in English
    - source/article language is Arabic
    - langue est française / langue=fr
    - لغة الخبر عربية / باللغة العربية كفلتر

    Plain "in French / in Arabic / in English" is intentionally NOT strict for
    aggregate intelligence because it normally means response/display language.
    """
    q = normalize_key(query)

    strict_patterns = [
        r"\bwhere\s+(?:the\s+)?language\s+(?:is|=)\s+(?:arabic|english|french|ar|en|fr)\b",
        r"\blanguage\s*(?:is|=|:)\s*(?:arabic|english|french|ar|en|fr)\b",
        r"\b(?:article|articles|news|records|texts|reports)\s+in\s+(?:arabic|english|french)\b",
        r"\b(?:arabic|english|french)\s+(?:article|articles|news|records|texts|reports)\b",
        r"\bsource\s+language\s+(?:is|=)\s+(?:arabic|english|french|ar|en|fr)\b",
        r"\blangue\s*(?:est|=|:)\s*(?:arabe|anglais|francais|français|ar|en|fr)\b",
        r"\b(?:articles|infos|nouvelles|textes|rapports)\s+en\s+(?:arabe|anglais|francais|français)\b",
        r"لغة\s+(?:الخبر|المقال|النص|التقرير)",
        r"(?:فلتر|تصفية)\s+.*(?:اللغة|اللغه)",
    ]

    return any(re.search(p, q) for p in strict_patterns)


def infer_advanced_filters(query, context=None):
    filters = _PRE_V19_infer_advanced_filters(query, context=context)
    filters["language_filter_strict"] = infer_strict_article_language_filter(query)
    filters["requested_display_language"] = infer_requested_answer_language(query) if 'infer_requested_answer_language' in globals() else None
    return filters


def aggregate_display_filters(filters):
    """Return a copy of filters for aggregate/statistical tools.

    Plain explicit output language is removed as a DB language filter so French
    aggregation does not disappear just because the user wants French labels.
    """
    f = dict(filters or {})
    if f.get("language_filter") and not f.get("language_filter_strict"):
        f["display_language_only"] = f.get("language_filter")
        f["language_filter"] = None
    return f


def db_top_categories(days=30, limit=10, location=None, threat_level=None, filters=None):
    return _PRE_V19_db_top_categories(
        days=days,
        limit=limit,
        location=location,
        threat_level=threat_level,
        filters=aggregate_display_filters(filters) if filters else filters,
    )


def db_top_locations(days=30, limit=10, threat_level=None, filters=None, display_language="en"):
    return _PRE_V19_db_top_locations(
        days=days,
        limit=limit,
        threat_level=threat_level,
        filters=aggregate_display_filters(filters) if filters else filters,
        display_language=display_language,
    )


def db_high_risk_locations(days=30, limit=10, filters=None, display_language="en"):
    return _PRE_V19_db_high_risk_locations(
        days=days,
        limit=limit,
        filters=aggregate_display_filters(filters) if filters else filters,
        display_language=display_language,
    )


def db_hotspots(days=30, limit=10, filters=None, display_language="en"):
    return _PRE_V19_db_hotspots(
        days=days,
        limit=limit,
        filters=aggregate_display_filters(filters) if filters else filters,
        display_language=display_language,
    )


def db_threat_distribution(days=30, location=None, filters=None):
    return _PRE_V19_db_threat_distribution(
        days=days,
        location=location,
        filters=aggregate_display_filters(filters) if filters else filters,
    )


def db_incident_trends(days=30, group_by="day", location=None, threat_level=None, filters=None):
    return _PRE_V19_db_incident_trends(
        days=days,
        group_by=group_by,
        location=location,
        threat_level=threat_level,
        filters=aggregate_display_filters(filters) if filters else filters,
    )


def db_threat_evolution(days=30, filters=None):
    return _PRE_V19_db_threat_evolution(
        days=days,
        filters=aggregate_display_filters(filters) if filters else filters,
    )


def db_report(days=30, mode="standard", filters=None, display_language="en"):
    return _PRE_V19_db_report(
        days=days,
        mode=mode,
        filters=aggregate_display_filters(filters) if filters else filters,
        display_language=display_language,
    )


# =====================================================
# CNRS V20 FINAL PATCH — FULL TEST-SENTENCE ALIGNMENT
# Fixes non-highlighted test cases from AI Assistant Sentences.docx:
# - all explicit dates applied to all tools
# - source/source_type/language filters
# - location query with canonical alias matching and dates
# - hotspots/emerging/high-risk with date/category/source/language filters
# - casualties/killed/injured/missing summaries
# - source lookup in EN/AR/FR with numbered follow-ups
# - optional text mode: full text / summary / no text / ID only
# =====================================================

# ---------- multilingual utility / intent helpers ----------

def _v20_q(query):
    return normalize_key(query)


def _v20_first_match(patterns, q):
    for p in patterns:
        m = re.search(p, q, flags=re.IGNORECASE)
        if m:
            return m
    return None


def infer_requested_answer_language(query):
    q = _v20_q(query)
    if any(x in q for x in [
        'in arabic', 'arabic output', 'answer in arabic', 'باللغة العربية', 'باللغه العربيه', 'بالعربي', 'en arabe'
    ]):
        return 'ar'
    if any(x in q for x in [
        'in french', 'french output', 'answer in french', 'en francais', 'en français', 'بالفرنسي', 'باللغة الفرنسية', 'باللغه الفرنسيه'
    ]):
        return 'fr'
    if any(x in q for x in [
        'in english', 'english output', 'answer in english', 'en anglais', 'بالانكليزي', 'بالانجليزي', 'بالإنكليزي', 'بالإنجليزي', 'باللغة الانجليزية', 'باللغه الانجليزيه'
    ]):
        return 'en'
    return None


def resolve_display_language(query, provided_display_language=None):
    explicit = infer_requested_answer_language(query)
    if explicit in ('ar','en','fr'):
        return explicit
    if provided_display_language in ('ar','en','fr'):
        return provided_display_language
    return detect_language(query)


# ---------- robust date parsing ----------

def has_explicit_date_filter(query):
    q = _v20_q(query)
    return bool(
        re.search(r"\b20\d{2}\b", q)
        or re.search(r"\b\d{1,2}[/-]\d{1,2}[/-]20\d{2}\b", q)
        or any(x in q for x in [
            'today','this week','last week','week','weekly','this month','last month','month','monthly','this year','year',
            'last','past','previous','from','between','beteen','btw','during','before','after','since','until','to','on',
            'aujourd hui','aujourdhui','semaine','mois','annee','année','depuis','avant','apres','après','entre','du','jusqu',
            'اليوم','اسبوع','أسبوع','شهر','سنة','سنه','عام','من','بين','قبل','بعد','خلال','الى','إلى','حتى','في سنة','في عام'
        ])
    )


def _normalize_date_text(text_value):
    raw = clean_text(text_value)
    trans = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')
    return raw.translate(trans)


def parse_loose_date(text_value):
    raw = _normalize_date_text(text_value)
    if not raw:
        return None
    q = normalize_key(raw)

    # ISO yyyy-mm-dd / yyyy/mm/dd
    m = re.search(r"\b(20\d{2})[/-](\d{1,2})[/-](\d{1,2})\b", raw)
    if m:
        y, mo, d = map(int, m.groups())
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    # CNRS/Lebanese/French convention: DD/MM/YYYY
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b", raw)
    if m:
        d, mo, y = map(int, m.groups())
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    months = {
        'january':1,'jan':1,'janvier':1,'كانون الثاني':1,'يناير':1,
        'february':2,'feb':2,'fevrier':2,'février':2,'شباط':2,'فبراير':2,
        'march':3,'mar':3,'mars':3,'اذار':3,'آذار':3,'مارس':3,
        'april':4,'apr':4,'avril':4,'نيسان':4,'ابريل':4,'أبريل':4,
        'may':5,'mai':5,'ايار':5,'أيار':5,'مايو':5,
        'june':6,'jun':6,'juin':6,'حزيران':6,'يونيو':6,
        'july':7,'jul':7,'juillet':7,'تموز':7,'يوليو':7,
        'august':8,'aug':8,'aout':8,'août':8,'اب':8,'آب':8,'اغسطس':8,'أغسطس':8,
        'september':9,'sep':9,'septembre':9,'ايلول':9,'أيلول':9,'سبتمبر':9,
        'october':10,'oct':10,'octobre':10,'تشرين الاول':10,'تشرين الأول':10,'اكتوبر':10,'أكتوبر':10,
        'november':11,'nov':11,'novembre':11,'تشرين الثاني':11,'نوفمبر':11,
        'december':12,'dec':12,'decembre':12,'décembre':12,'كانون الاول':12,'كانون الأول':12,'ديسمبر':12,
    }
    months_norm = {normalize_key(k): v for k, v in months.items()}
    for word, num in {'first':1,'premier':1,'premiere':1,'première':1,'اول':1,'الأول':1,'الاول':1}.items():
        q = re.sub(rf"\b{re.escape(normalize_key(word))}\b", str(num), q)
    month_pattern = '|'.join(sorted(map(re.escape, months_norm.keys()), key=len, reverse=True))
    if month_pattern:
        m = re.search(rf"\b(\d{{1,2}})(?:\s+(?:of|de|du|من))?\s+({month_pattern})\s+(20\d{{2}})\b", q)
        if m:
            d=int(m.group(1)); mo=months_norm.get(m.group(2)); y=int(m.group(3))
            try:
                return datetime(y, mo, d).date()
            except Exception:
                return None
        m = re.search(rf"\b({month_pattern})\s+(\d{{1,2}})\s+(20\d{{2}})\b", q)
        if m:
            mo=months_norm.get(m.group(1)); d=int(m.group(2)); y=int(m.group(3))
            try:
                return datetime(y, mo, d).date()
            except Exception:
                return None
    return None


def _range_boundary_from_text(piece, boundary):
    d = parse_loose_date(piece)
    if d:
        return d
    m = re.search(r"\b(20\d{2})\b", normalize_key(piece))
    if not m:
        return None
    y = int(m.group(1))
    return datetime(y,1,1).date() if boundary == 'start' else datetime(y,12,31).date()


def infer_date_range(query, default_days=30):
    raw = _normalize_date_text(query)
    q = normalize_key(raw)
    latest_date = get_latest_incident_date()

    # Explicit override: "year 2023" wins over earlier before/after phrases.
    explicit_year = re.search(r"\b(?:in\s+year|in\s+the\s+year|during|year|en|annee|année|dans\s+l\s+annee|سنة|سنه|عام|في\s+سنة|في\s+عام)\s+(20\d{2})\b", q)
    # But do not let the generic French preposition "en" break between ranges.
    if explicit_year and not any(x in q for x in ['between','beteen','btw','entre','من','بين']):
        y = int(explicit_year.group(1))
        return f"{y}-01-01", f"{y}-12-31", str(y)

    # Full range with numeric/text dates or year boundaries.
    range_patterns = [
        r"(?:from|between|beteen|btw|من|بين|du|de|depuis|entre)\s+(.+?)\s+(?:to|and|until|till|الى|إلى|حتى|و|au|a|à|et)\s+(.+)",
    ]
    for pattern in range_patterns:
        m = re.search(pattern, q)
        if m:
            d1 = _range_boundary_from_text(m.group(1), 'start')
            d2 = _range_boundary_from_text(m.group(2), 'end')
            if d1 and d2:
                if d2 < d1:
                    d1, d2 = d2, d1
                return d1.strftime('%Y-%m-%d'), d2.strftime('%Y-%m-%d'), f"{d1} to {d2}"

    # Exclusive after/since.
    m = re.search(r"(?:after|since|apres|après|بعد|منذ)\s+(.+)", q)
    if m:
        piece = m.group(1)
        full = parse_loose_date(piece)
        y = re.search(r"\b(20\d{2})\b", piece)
        if full:
            d = full + timedelta(days=1)
        elif y:
            d = datetime(int(y.group(1)) + 1, 1, 1).date()
        else:
            d = None
        if d:
            return d.strftime('%Y-%m-%d'), latest_date.strftime('%Y-%m-%d'), f"after {d}"

    # Exclusive before.
    m = re.search(r"(?:before|avant|قبل)\s+(.+)", q)
    if m:
        piece = m.group(1)
        full = parse_loose_date(piece)
        y = re.search(r"\b(20\d{2})\b", piece)
        if full:
            d = full - timedelta(days=1)
        elif y:
            d = datetime(int(y.group(1)) - 1, 12, 31).date()
        else:
            d = None
        if d:
            return '1900-01-01', d.strftime('%Y-%m-%d'), f"before {d}"

    full = parse_loose_date(raw)
    if full:
        return full.strftime('%Y-%m-%d'), full.strftime('%Y-%m-%d'), str(full)

    yrange = re.search(r"\b(?:from|between|beteen|btw|من|بين|du|de|depuis|entre)\s+(20\d{2})\s+(?:to|and|الى|إلى|و|au|a|à|et)\s+(20\d{2})\b", q)
    if yrange:
        y1 = int(yrange.group(1)); y2 = int(yrange.group(2))
        if y2 < y1:
            y1, y2 = y2, y1
        return f"{y1}-01-01", f"{y2}-12-31", f"{y1} to {y2}"

    y = re.search(r"\b(20\d{2})\b", q)
    if y:
        year = int(y.group(1))
        return f"{year}-01-01", f"{year}-12-31", str(year)

    since = latest_date - timedelta(days=default_days)
    return since.strftime('%Y-%m-%d'), latest_date.strftime('%Y-%m-%d'), f"last {default_days} days"


# ---------- filter extraction ----------

def infer_language_filter(query):
    q = _v20_q(query)
    # Direct article-language filters and list/news phrasing.
    ar = ['in arabic','arabic only','arabic news','arabic articles','arabic incidents','باللغة العربية','باللغه العربيه','بالعربي','en arabe','articles arabes','infos arabes']
    fr = ['in french','french only','french news','french articles','french incidents','en francais','en français','articles francais','articles français','بالفرنسي','باللغة الفرنسية','باللغه الفرنسيه']
    en = ['in english','english only','english news','english articles','english incidents','en anglais','بالانكليزي','بالانجليزي','باللغة الانجليزية','باللغه الانجليزيه']
    if any(normalize_key(x) in q for x in ar): return 'ar'
    if any(normalize_key(x) in q for x in fr): return 'fr'
    if any(normalize_key(x) in q for x in en): return 'en'
    return None


def infer_strict_article_language_filter(query):
    q = _v20_q(query)
    # Direct list requests using "incidents/news/articles in X" should filter language.
    if any(x in q for x in ['give me','show me','list','return','donne','donnez','affiche','liste','اعطني','اعرض','هات']):
        return bool(infer_language_filter(query))
    return bool(_v20_first_match([
        r"\bwhere\s+(?:the\s+)?language\s*(?:is|=|:)\s*(?:arabic|english|french|ar|en|fr)\b",
        r"\blanguage\s*(?:is|=|:)\s*(?:arabic|english|french|ar|en|fr)\b",
        r"\b(?:arabic|english|french)\s+(?:news|article|articles|records|texts|reports)\b",
        r"\b(?:news|article|articles|records|texts|reports)\s+in\s+(?:arabic|english|french)\b",
        r"\blangue\s*(?:est|=|:)\s*(?:arabe|anglais|francais|français|ar|en|fr)\b",
        r"لغة\s+(?:الخبر|المقال|النص|التقرير)",
    ], q))


def infer_source_filter(query):
    q = _v20_q(query)
    source_type_aliases = {
        'telegram': ['telegram','تلغرام','تيليغرام'],
        'news': ['news','website','web','site','news website','media','presse','nouvelles','actualites','actualités','اخبار','أخبار','موقع','صحيفة'],
        'social media': ['social media','facebook','twitter','x','instagram','وسائل التواصل','تواصل اجتماعي'],
    }
    for stype, aliases in source_type_aliases.items():
        for alias in aliases:
            a = normalize_key(alias)
            if re.search(rf"\b(?:source\s+type|type\s+source)\s*(?:is|est|=|:)?\s*{re.escape(a)}\b", q):
                return {'source_type': stype, 'source': None}
            if stype != 'news' and re.search(rf"\b(?:from|de|du|sur|من)\s+{re.escape(a)}\b", q):
                return {'source_type': stype, 'source': None}
    # "French news incidents" => source_type news
    if any(x in q for x in ['news incident','news incidents','french news','arabic news','english news','actualites','nouvelles','اخبار']):
        return {'source_type': 'news', 'source': None}
    patterns = [
        r"(?:where\s+)?source\s*(?:is|=|:)?\s*([\w\-.]+)",
        r"(?:where|ou|où|d\s*ou|d\s*où)\s+(?:la\s+)?source\s*(?:is|est|=|:)?\s*([\w\-.]+)",
        r"(?:source|المصدر|مصدر)\s*(?:هو|هي|=|:)?\s*([\w\-.]+)",
        r"(?:dont\s+la\s+source\s+est)\s*([\w\-.]+)",
    ]
    for p in patterns:
        m = re.search(p, q)
        if m:
            val = re.sub(r"[^\w\-.]", "", clean_text(m.group(1))).strip()
            if val and val.lower() not in {'is','est','source','type','la','le','هو','هي'}:
                for stype, aliases in source_type_aliases.items():
                    if normalize_key(val) in [normalize_key(x) for x in aliases]:
                        return {'source_type': stype, 'source': None}
                return {'source_type': None, 'source': val}
    return {'source_type': None, 'source': None}


def infer_text_mode(query):
    q = _v20_q(query)
    if any(x in q for x in ['full text','full news','complete text','complete news','النص الكامل','الخبر كامل','texte complet','article complet']):
        return 'full'
    if any(x in q for x in ['no text','without text','ids only','id only','بدون نص','رقم الخبر فقط','sans texte','id seulement']):
        return 'none'
    if any(x in q for x in ['summary','summaries','ملخص','résumé','resume']):
        return 'summary'
    return 'preview'


def infer_location_presence_filter(query):
    q = _v20_q(query)
    # check without first to avoid "with" inside "without"
    if any(x in q for x in ['without location','no location','missing location','unlocated','sans localisation','sans location','بدون موقع','بلا موقع','موقع مفقود']):
        return 'without_location'
    if any(x in q for x in ['with location','located incidents','avec localisation','with coordinates','inside lebanon','داخل لبنان','مع موقع','بموقع']):
        return 'with_location'
    return None


def infer_casualty_filter(query):
    q = _v20_q(query)
    if any(x in q for x in ['without casualties','no casualties','sans victimes','without injured','without killed','بدون ضحايا','بلا ضحايا','ما في ضحايا']):
        return 'without_casualties'
    if any(x in q for x in ['with casualties','casualties','victims','victimes','injured','killed','wounded','blesses','blessés','tues','tués','ضحايا','جرحى','قتلى','مصابين']):
        return 'with_casualties'
    return None


def infer_medical_filter(query):
    q = _v20_q(query)
    if any(x in q for x in ['without medical','no medical','without ambulance','sans tags medicaux','sans tags médicaux','بدون طبي','بلا اسعاف','بدون اسعاف']):
        return 'without_medical'
    if any(x in q for x in ['medical tags','with medical','avec tags medicaux','avec tags médicaux','ambulance','hospital','red cross','medical response','طبي','اسعاف','إسعاف','مستشفى','صليب احمر','الصليب الاحمر']):
        return 'with_medical'
    return None


def infer_actor_filter(query):
    q = _v20_q(query)
    if any(x in q for x in ['without actors','no actors','sans acteurs','بدون جهات','بلا جهات']):
        return {'mode':'without_actors','actor_keyword':None}
    actor_aliases = {
        'army':['army','military','lebanese army','avec l armee','avec l armée','armee','armée','الجيش','جيش'],
        'police':['police','isf','security forces','قوى الامن','قوى الأمن','شرطة'],
        'civil defense':['civil defense','defense civile','défense civile','الدفاع المدني'],
        'red cross':['red cross','croix rouge','الصليب الاحمر','الصليب الأحمر'],
        'israel':['israel','israeli','اسرائيل','إسرائيل','العدو الاسرائيلي'],
        'hezbollah':['hezbollah','حزب الله'],
    }
    for key, aliases in actor_aliases.items():
        for a in aliases:
            if normalize_key(a) in q:
                return {'mode':'specific_actor','actor_keyword':a}
    if any(x in q for x in ['with actors','actor tags','actors','avec acteurs','جهات','فاعل','الجهات']):
        return {'mode':'with_actors','actor_keyword':None}
    return {'mode':None,'actor_keyword':None}


def infer_advanced_filters(query, context=None):
    start_date, end_date, date_label = infer_date_range(query, default_days=infer_period_days(query, default=30))
    display_lang = resolve_display_language(query, None)
    location_info = detect_query_location(query, display_lang, context=context)
    actor = infer_actor_filter(query)
    source = infer_source_filter(query)
    lang = infer_language_filter(query)
    return {
        'start_date': start_date,
        'end_date': end_date,
        'date_label': date_label,
        'limit': infer_limit(query, default=10),
        'category': infer_incident_subcategory(query),
        'location': location_info.get('display_location') or None,
        'location_canonical': location_info.get('canonical_location') or None,
        'location_info': location_info,
        'threat_level': infer_threat_filter(query, context),
        'location_presence': infer_location_presence_filter(query),
        'casualty_filter': infer_casualty_filter(query),
        'medical_filter': infer_medical_filter(query),
        'actor_filter': actor.get('mode'),
        'actor_keyword': actor.get('actor_keyword'),
        'source_type_filter': source.get('source_type'),
        'source_filter': source.get('source'),
        'language_filter': lang,
        'language_filter_strict': infer_strict_article_language_filter(query),
        'requested_display_language': infer_requested_answer_language(query),
        'text_mode': infer_text_mode(query),
    }


# ---------- SQL condition builder with canonical location alias support ----------

def _non_empty_text_sql(col):
    return f"{col} IS NOT NULL AND {col}::text NOT IN ('', '0', '[]', '{{}}', 'null', 'None')"


def _empty_text_sql(col):
    return f"({col} IS NULL OR {col}::text IN ('', '0', '[]', '{{}}', 'null', 'None'))"


def _location_aliases_for_filters(filters):
    aliases = set()
    loc = filters.get('location') or ''
    canon = filters.get('location_canonical') or ''
    info = filters.get('location_info') or {}
    if info.get('canonical_location'):
        canon = info.get('canonical_location')
    for val in [loc, canon, info.get('display_location'), info.get('matched_alias')]:
        if val:
            aliases.add(clean_text(val))
    # Layer 8 aliases
    try:
        ensure_layer8_loaded()
        if canon and canon in knowledge_base:
            for a in knowledge_base.get(canon, {}).get('aliases', []) or []:
                if clean_text(a): aliases.add(clean_text(a))
        # reverse alias dictionary for matching canonical
        if canon:
            for a, c in alias_dictionary.items():
                if c == canon and clean_text(a):
                    aliases.add(clean_text(a))
    except Exception:
        pass
    # manual aliases if available
    try:
        manual_key = _manual_location_canonical(loc) or _manual_location_canonical(canon)
        if manual_key:
            for a, c in MANUAL_LOCATION_CANONICAL_MAP.items():
                if c == manual_key:
                    aliases.add(clean_text(a))
            labels = MANUAL_LOCATION_LABELS.get(manual_key, {})
            for v in labels.values():
                aliases.add(clean_text(v))
    except Exception:
        pass
    # remove generic lebanon aliases
    return [a for a in aliases if a and normalize_key(a) not in GENERIC_COUNTRY_LOCATION_KEYS]


def build_advanced_sql_conditions(filters, include_limit=False, alias_prefix=''):
    p = f"{alias_prefix}." if alias_prefix else ''
    conditions = [
        f"{p}is_incident = TRUE",
        f"{p}article_date::date >= :start_date",
        f"{p}article_date::date <= :end_date",
    ]
    params = {
        'start_date': filters.get('start_date') or get_since_date(30),
        'end_date': filters.get('end_date') or get_latest_incident_date().strftime('%Y-%m-%d'),
    }
    if include_limit:
        params['limit'] = parse_positive_int(filters.get('limit'), 10, 1, 100)
    if filters.get('category'):
        conditions.append(f"LOWER({p}incident_subcategory) = LOWER(:category)")
        params['category'] = filters['category']
    if filters.get('threat_level'):
        conditions.append(f"LOWER({p}threat_level) = LOWER(:threat_level)")
        params['threat_level'] = filters['threat_level']
    if filters.get('source_type_filter'):
        conditions.append(f"LOWER({p}source_type) LIKE LOWER(:source_type_filter)")
        params['source_type_filter'] = f"%{filters['source_type_filter']}%"
    if filters.get('source_filter'):
        conditions.append(f"LOWER({p}source) LIKE LOWER(:source_filter)")
        params['source_filter'] = f"%{filters['source_filter']}%"
    if filters.get('language_filter'):
        conditions.append(f"LOWER({p}language) = LOWER(:language_filter)")
        params['language_filter'] = filters['language_filter']

    loc_aliases = _location_aliases_for_filters(filters)
    if loc_aliases:
        loc_parts = []
        for i, alias in enumerate(loc_aliases[:100]):
            key = f'loc_alias_{i}'
            loc_parts.append(f"LOWER({p}location_name) = LOWER(:{key})")
            params[key] = alias
        conditions.append('(' + ' OR '.join(loc_parts) + ')')

    lp = filters.get('location_presence')
    if lp == 'with_location':
        conditions.append(f"{p}location_name IS NOT NULL AND {p}location_name <> ''")
    elif lp == 'without_location':
        conditions.append(f"({p}location_name IS NULL OR {p}location_name = '')")

    cf = filters.get('casualty_filter')
    if cf == 'with_casualties':
        conditions.append(_non_empty_text_sql(f'{p}casualties'))
    elif cf == 'without_casualties':
        conditions.append(_empty_text_sql(f'{p}casualties'))

    mf = filters.get('medical_filter')
    if mf == 'with_medical':
        conditions.append(_non_empty_text_sql(f'{p}medical_tags'))
    elif mf == 'without_medical':
        conditions.append(_empty_text_sql(f'{p}medical_tags'))

    af = filters.get('actor_filter')
    ak = filters.get('actor_keyword')
    if af == 'with_actors':
        conditions.append(_non_empty_text_sql(f'{p}actor_tags'))
    elif af == 'without_actors':
        conditions.append(_empty_text_sql(f'{p}actor_tags'))
    elif af == 'specific_actor' and ak:
        conditions.append(f"LOWER({p}actor_tags::text) LIKE LOWER(:actor_keyword)")
        params['actor_keyword'] = f"%{ak}%"
    return conditions, params


# ---------- core DB functions ----------

def _row_location_display(raw_location, display_language):
    return localized_location_label(raw_location, display_language=display_language, fallback=clean_text(raw_location) or 'Unspecified')


def _incident_dict_from_row(r, display_language='en', include_full=False):
    text_val = r[10] if len(r) > 10 else ''
    item = {
        'id': r[0],
        'incident_category': r[1],
        'incident_category_label': localized_category_label(r[1], display_language) if 'localized_category_label' in globals() else humanize_label(r[1]),
        'incident_subcategory': r[2],
        'incident_subcategory_label': localized_category_label(r[2], display_language) if 'localized_category_label' in globals() else humanize_label(r[2]),
        'threat_level': clean_text(r[3]).lower(),
        'threat_badge': threat_badge(r[3]),
        'location_name': _row_location_display(r[4], display_language),
        'raw_location_name': r[4],
        'source_type': r[5],
        'source': r[6],
        'article_date': str(r[7]) if r[7] else '',
        'latitude': float(r[8]) if r[8] is not None else None,
        'longitude': float(r[9]) if r[9] is not None else None,
        'map_link': map_link(r[8], r[9]),
        'text_preview': preview_text(text_val, TEXT_PREVIEW_LIMIT),
    }
    if include_full:
        item['text'] = clean_text(text_val)
    if len(r) > 11: item['casualties'] = json_safe(r[11])
    if len(r) > 12: item['medical_tags'] = json_safe(r[12])
    if len(r) > 13: item['actor_tags'] = json_safe(r[13])
    if len(r) > 14: item['language'] = r[14]
    return item


def db_advanced_list(filters, display_language='en'):
    conditions, params = build_advanced_sql_conditions(filters, include_limit=True)
    sql = f"""
        SELECT id, incident_category, incident_subcategory, threat_level,
               location_name, source_type, source, article_date,
               latitude, longitude, text, casualties, medical_tags, actor_tags, language
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        ORDER BY article_date DESC NULLS LAST, id DESC
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()
    include_full = filters.get('text_mode') == 'full'
    return [_incident_dict_from_row(r, display_language=display_language, include_full=include_full) for r in rows]


def db_advanced_count(filters):
    conditions, params = build_advanced_sql_conditions(filters)
    sql = f"SELECT COUNT(*) FROM {sql_table()} WHERE {' AND '.join(conditions)}"
    row = db_execute(sql, params).fetchone()
    return {'count': int(row[0] or 0), 'filters': filters}


def _parse_casualty_numbers(text_value):
    t = clean_text(text_value)
    if not t:
        return {'killed':0, 'injured':0, 'missing':0, 'any_numbers':0}
    q = normalize_key(t)
    out = {'killed':0, 'injured':0, 'missing':0, 'any_numbers':0}
    patterns = {
        'killed': [r'(?:killed|dead|deaths|tués|tues|قتلى|وفيات|وفاة)\D{0,20}(\d+)', r'(\d+)\D{0,10}(?:killed|dead|deaths|tués|tues|قتلى|وفيات|وفاة)'],
        'injured': [r'(?:injured|wounded|blessés|blesses|جرحى|مصابين|اصابات|إصابات)\D{0,20}(\d+)', r'(\d+)\D{0,10}(?:injured|wounded|blessés|blesses|جرحى|مصابين|اصابات|إصابات)'],
        'missing': [r'(?:missing|disparus|مفقودين|مفقود)\D{0,20}(\d+)', r'(\d+)\D{0,10}(?:missing|disparus|مفقودين|مفقود)'],
    }
    for key, pats in patterns.items():
        vals=[]
        for p in pats:
            vals += [int(x) for x in re.findall(p, q) if str(x).isdigit()]
        out[key] = sum(vals)
    nums = [int(x) for x in re.findall(r'\b\d+\b', q)]
    out['any_numbers'] = sum(nums)
    return out


def db_casualty_summary(filters):
    f = dict(filters or {})
    # Do not require casualty metadata here unless user explicitly asked with casualties as a filter.
    conditions, params = build_advanced_sql_conditions(f)
    sql = f"""
        SELECT casualties::text
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
          AND {_non_empty_text_sql('casualties')}
        LIMIT 50000
    """
    rows = db_execute(sql, params).fetchall()
    killed=injured=missing=any_numbers=0
    for (txt,) in rows:
        parsed = _parse_casualty_numbers(txt)
        killed += parsed['killed']; injured += parsed['injured']; missing += parsed['missing']; any_numbers += parsed['any_numbers']
    return {
        'incidents_with_casualties': len(rows),
        'total_matching_incidents': len(rows),
        'killed_estimate': killed,
        'injured_estimate': injured,
        'missing_estimate': missing,
        'numeric_mentions_total': any_numbers,
        'filters': filters,
        'note': 'Numbers are parsed from the casualties metadata text/JSON when available; exact totals are strongest when killed/injured/missing are stored in dedicated numeric columns.'
    }


def _group_location_rows(raw_rows, display_language='en', count_key='count'):
    grouped = {}
    for r in raw_rows:
        raw = r[0]
        if is_generic_country_location(raw):
            continue
        canon = get_canonical_location(raw) or _manual_location_canonical(raw) or normalize_key(raw)
        if not canon or normalize_key(canon) in GENERIC_COUNTRY_LOCATION_KEYS:
            continue
        g = grouped.setdefault(canon, {
            'raw_aliases': set(), 'count':0, 'high_critical':0, 'risk_score':0, 'high_threat_count':0,
            'latitude_vals': [], 'longitude_vals': [], 'category_diversity':0
        })
        g['raw_aliases'].add(clean_text(raw))
        # r layouts differ; use names by length convention
        if len(r) > 1: g['count'] += int(r[1] or 0)
        if len(r) > 2 and r[2] is not None: g['latitude_vals'].append(float(r[2]))
        if len(r) > 3 and r[3] is not None: g['longitude_vals'].append(float(r[3]))
        if len(r) > 4: g['high_critical'] += int(r[4] or 0)
        if len(r) > 5: g['risk_score'] += int(r[5] or 0)
        if len(r) > 6: g['high_threat_count'] += int(r[6] or 0)
        if len(r) > 7: g['category_diversity'] += int(r[7] or 0)
    out=[]
    for canon,g in grouped.items():
        lat = sum(g['latitude_vals'])/len(g['latitude_vals']) if g['latitude_vals'] else None
        lon = sum(g['longitude_vals'])/len(g['longitude_vals']) if g['longitude_vals'] else None
        label = localized_location_label(canon, display_language=display_language, raw_aliases=list(g['raw_aliases']))
        out.append({
            'location': label,
            'canonical_location': canon,
            'count': g['count'],
            'latitude': lat,
            'longitude': lon,
            'map_link': map_link(lat, lon),
            'high_critical': g['high_critical'],
            'risk_score': g['risk_score'],
            'incident_count': g['count'],
            'high_threat_count': g['high_threat_count'] or g['high_critical'],
            'high_critical_count': g['high_critical'],
            'category_diversity': g['category_diversity'],
        })
    return out


def db_top_categories(days=30, limit=10, location=None, threat_level=None, filters=None):
    f = dict(filters or {})
    if location and not f.get('location'):
        f['location'] = location
    if threat_level and not f.get('threat_level'):
        f['threat_level'] = threat_level
    conditions, params = build_advanced_sql_conditions(f)
    params['limit'] = limit
    sql = f"""
        SELECT incident_subcategory, COUNT(*) AS count
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
          AND incident_subcategory IS NOT NULL AND incident_subcategory <> ''
        GROUP BY incident_subcategory
        ORDER BY count DESC
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()
    lang = f.get('requested_display_language') or 'en'
    return [{'category': r[0], 'label': localized_category_label(r[0], lang) if 'localized_category_label' in globals() else humanize_label(r[0]), 'count': int(r[1])} for r in rows]


def db_threat_distribution(days=30, location=None, filters=None):
    f = dict(filters or {})
    if location and not f.get('location'):
        f['location'] = location
    conditions, params = build_advanced_sql_conditions(f)
    sql = f"""
        SELECT LOWER(threat_level), COUNT(*)
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
          AND threat_level IS NOT NULL AND threat_level <> ''
        GROUP BY LOWER(threat_level)
        ORDER BY CASE LOWER(threat_level)
            WHEN 'critical' THEN 1 WHEN 'high' THEN 2 WHEN 'medium' THEN 3
            WHEN 'low' THEN 4 WHEN 'very_low' THEN 5 ELSE 6 END
    """
    rows = db_execute(sql, params).fetchall()
    return [{'threat_level': r[0], 'badge': threat_badge(r[0]), 'count': int(r[1])} for r in rows]


def db_top_locations(days=30, limit=10, threat_level=None, filters=None, display_language='en'):
    f = dict(filters or {})
    if threat_level and not f.get('threat_level'):
        f['threat_level'] = threat_level
    f.pop('location', None); f.pop('location_canonical', None); f.pop('location_info', None)
    conditions, params = build_advanced_sql_conditions(f)
    params['limit'] = max(limit * 5, 50)
    sql = f"""
        SELECT location_name, COUNT(*) AS count, AVG(latitude), AVG(longitude),
               COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high','critical')) AS high_critical
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
          AND location_name IS NOT NULL AND location_name <> ''
        GROUP BY location_name
        ORDER BY high_critical DESC, count DESC
        LIMIT :limit
    """
    raw = db_execute(sql, params).fetchall()
    rows = _group_location_rows(raw, display_language=display_language)
    rows.sort(key=lambda x: (x['high_critical'], x['count']), reverse=True)
    return rows[:limit]


def db_high_risk_locations(days=30, limit=10, filters=None, display_language='en'):
    f = dict(filters or {})
    f.pop('location', None); f.pop('location_canonical', None); f.pop('location_info', None)
    conditions, params = build_advanced_sql_conditions(f)
    params['limit'] = max(limit * 8, 80)
    sql = f"""
        SELECT location_name,
               COUNT(*) AS count,
               AVG(latitude), AVG(longitude),
               COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high','critical')) AS high_critical,
               SUM(CASE WHEN LOWER(threat_level)='critical' THEN 10 WHEN LOWER(threat_level)='high' THEN 6 WHEN LOWER(threat_level)='medium' THEN 3 WHEN LOWER(threat_level)='low' THEN 1 ELSE 0 END) AS risk_score,
               COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high','critical')) AS high_threat_count
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
          AND location_name IS NOT NULL AND location_name <> ''
        GROUP BY location_name
        ORDER BY risk_score DESC, high_threat_count DESC, count DESC
        LIMIT :limit
    """
    raw = db_execute(sql, params).fetchall()
    rows = _group_location_rows(raw, display_language=display_language)
    rows.sort(key=lambda x: (x['risk_score'], x['high_threat_count'], x['count']), reverse=True)
    return rows[:limit]


def db_hotspots(days=30, limit=10, filters=None, display_language='en'):
    f = dict(filters or {})
    f.pop('location', None); f.pop('location_canonical', None); f.pop('location_info', None)
    conditions, params = build_advanced_sql_conditions(f)
    params['limit'] = max(limit * 8, 80)
    sql = f"""
        SELECT location_name, COUNT(*) AS count, AVG(latitude), AVG(longitude),
               COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high','critical')) AS high_critical,
               0 AS risk_score,
               COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high','critical')) AS high_threat_count,
               COUNT(DISTINCT incident_subcategory) AS category_diversity
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
          AND location_name IS NOT NULL AND location_name <> ''
          AND latitude IS NOT NULL AND longitude IS NOT NULL
        GROUP BY location_name
        ORDER BY high_critical DESC, count DESC, category_diversity DESC
        LIMIT :limit
    """
    raw = db_execute(sql, params).fetchall()
    rows = _group_location_rows(raw, display_language=display_language)
    rows.sort(key=lambda x: (x['high_critical_count'], x['incident_count'], x['category_diversity']), reverse=True)
    return rows[:limit]


def db_emerging_locations(days=30, limit=10, filters=None, display_language='en'):
    # Use selected period vs equal previous period, preserving all non-date filters.
    f = dict(filters or {})
    start = safe_date(f.get('start_date')) or (get_latest_incident_date() - timedelta(days=days))
    end = safe_date(f.get('end_date')) or get_latest_incident_date()
    period_len = max((end - start).days + 1, 1)
    prev_start = start - timedelta(days=period_len)
    prev_end = start - timedelta(days=1)
    current_f = dict(f); current_f['start_date'] = start.strftime('%Y-%m-%d'); current_f['end_date'] = end.strftime('%Y-%m-%d')
    prev_f = dict(f); prev_f['start_date'] = prev_start.strftime('%Y-%m-%d'); prev_f['end_date'] = prev_end.strftime('%Y-%m-%d')
    cur = db_top_locations(days=days, limit=100, filters=current_f, display_language=display_language)
    prev = db_top_locations(days=days, limit=200, filters=prev_f, display_language=display_language)
    prev_map = {x['canonical_location']: x['count'] for x in prev}
    out=[]
    for x in cur:
        prev_count = prev_map.get(x['canonical_location'], 0)
        increase = x['count'] - prev_count
        if increase > 0:
            y = dict(x); y['current_count'] = x['count']; y['previous_count'] = prev_count; y['increase'] = increase
            out.append(y)
    out.sort(key=lambda x: (x['increase'], x['current_count']), reverse=True)
    return out[:limit]


def db_incident_trends(days=30, group_by='day', location=None, threat_level=None, filters=None):
    f = dict(filters or {})
    if location and not f.get('location'): f['location'] = location
    if threat_level and not f.get('threat_level'): f['threat_level'] = threat_level
    conditions, params = build_advanced_sql_conditions(f)
    trunc = 'day' if group_by not in ('week','month') else group_by
    sql = f"""
        SELECT DATE_TRUNC('{trunc}', article_date)::date AS period,
               COUNT(*) AS count,
               COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high','critical')) AS high_critical
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        GROUP BY period
        ORDER BY period ASC
    """
    rows = db_execute(sql, params).fetchall()
    return [{'period': str(r[0]), 'count': int(r[1]), 'high_critical': int(r[2] or 0)} for r in rows]


def db_threat_evolution(days=30, filters=None):
    f = dict(filters or {})
    conditions, params = build_advanced_sql_conditions(f)
    sql = f"""
        SELECT DATE(article_date) AS period, LOWER(threat_level), COUNT(*)
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
          AND threat_level IS NOT NULL
        GROUP BY period, LOWER(threat_level)
        ORDER BY period ASC
    """
    rows = db_execute(sql, params).fetchall()
    return [{'period': str(r[0]), 'threat_level': r[1], 'count': int(r[2])} for r in rows]


def db_latest_incidents(days=30, limit=10, location=None, threat_level=None, category=None, start_date=None, end_date=None, filters=None, display_language='en'):
    f = dict(filters or {})
    if start_date: f['start_date'] = start_date
    if end_date: f['end_date'] = end_date
    if location and not f.get('location'): f['location'] = location
    if threat_level and not f.get('threat_level'): f['threat_level'] = threat_level
    if category and not f.get('category'): f['category'] = category
    f['limit'] = limit
    return db_advanced_list(f, display_language=display_language)


def db_report(days=30, mode='standard', filters=None, display_language='en'):
    f = dict(filters or {})
    conditions, params = build_advanced_sql_conditions(f)
    summary_sql = f"""
        SELECT COUNT(*) AS total,
               COUNT(*) FILTER (WHERE LOWER(threat_level) IN ('high','critical')) AS high_critical,
               COUNT(DISTINCT location_name) AS unique_locations,
               COUNT(DISTINCT incident_subcategory) AS unique_categories,
               MIN(article_date)::date AS start_date,
               MAX(article_date)::date AS end_date
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
    """
    row = db_execute(summary_sql, params).fetchone()
    summary = {
        'total_incidents': int(row[0] or 0) if row else 0,
        'high_critical_incidents': int(row[1] or 0) if row else 0,
        'unique_locations': int(row[2] or 0) if row else 0,
        'unique_categories': int(row[3] or 0) if row else 0,
        'start_date': str(row[4]) if row and row[4] else f.get('start_date'),
        'end_date': str(row[5]) if row and row[5] else f.get('end_date'),
    }
    return {
        'mode': mode,
        'period_days': days,
        'since': f.get('start_date'),
        'latest_date': f.get('end_date'),
        'filters': f,
        'summary': summary,
        'top_categories': db_top_categories(days=days, limit=10, filters=f),
        'threat_distribution': db_threat_distribution(days=days, filters=f),
        'top_locations': db_top_locations(days=days, limit=10, filters=f, display_language=display_language),
        'latest_incidents': db_latest_incidents(days=days, limit=10, filters=f, display_language=display_language),
        'trends': db_incident_trends(days=days, group_by='day' if days <= 45 else 'week', filters=f),
        'hotspots': db_hotspots(days=days, limit=10, filters=f, display_language=display_language),
        'emerging_locations': db_emerging_locations(days=days, limit=10, filters=f, display_language=display_language),
        'forecasting_hook': {'available': False, 'message': 'Hook reserved for future forecasting model integration.'}
    }


# ---------- answer formatters ----------

def _period_text(filters, days, lang='en'):
    sd = (filters or {}).get('start_date') or get_since_date(days)
    ed = (filters or {}).get('end_date') or str(get_latest_incident_date())
    if lang == 'fr': return f"de {sd} à {ed}"
    if lang == 'ar': return f"من {sd} إلى {ed}"
    return f"from {sd} to {ed}"


def source_line(item, lang='en'):
    st = clean_text(item.get('source_type')) or 'Unknown'
    s = clean_text(item.get('source')) or 'Unknown'
    if lang == 'fr': return f"Source: {st} — {s}"
    if lang == 'ar': return f"المصدر: {st} — {s}"
    return f"Source: {st} — {s}"


def format_analytics_answer(task, data, days, display_language, location=None, threat_level=None):
    if not data:
        if display_language == 'fr': return "Aucun incident correspondant n'a été trouvé avec les filtres sélectionnés."
        if display_language == 'ar': return 'لم يتم العثور على حوادث مطابقة للفلاتر المحددة.'
        return 'No matching incidents were found for the selected filters.'

    if task in ('advanced_list','list_filtered_incidents','latest_incidents'):
        text_mode = 'preview'
        lines=[]
        for i,r in enumerate(data,1):
            if r.get('text'):
                body = r.get('text')
            elif text_mode == 'none':
                body = f"ID: {r.get('id')}"
            else:
                body = r.get('text_preview','')
            lines.append(f"{i}. [{humanize_label(r.get('threat_level'))}] {r.get('incident_subcategory_label','Unknown')} — {r.get('location_name') or ('غير محدد' if display_language=='ar' else 'Non spécifié' if display_language=='fr' else 'Unspecified')} ({r.get('article_date')})\n   {body}\n   {source_line(r, display_language)}")
        if display_language == 'fr': return f"Incidents trouvés: {len(data)}\n\n" + '\n'.join(lines)
        if display_language == 'ar': return f"عدد الحوادث المطابقة: {len(data)}\n\n" + '\n'.join(lines)
        return f"Filtered incidents found: {len(data)}\n\n" + '\n'.join(lines)

    if task in ('advanced_count','count_by_category'):
        filters = data.get('filters') or data
        cat = data.get('category_label') or (localized_category_label(filters.get('category'), display_language) if filters.get('category') and 'localized_category_label' in globals() else humanize_label(filters.get('category')) if filters.get('category') else ('الحوادث' if display_language=='ar' else 'Incidents'))
        src = filters.get('source_filter') or filters.get('source_type_filter')
        src_txt = (f" source={src}" if src else '')
        if display_language == 'fr': return f"{cat}{src_txt} {_period_text(filters, days, 'fr')}:\n\nTotal: {data.get('count',0)}"
        if display_language == 'ar': return f"{cat}{src_txt} {_period_text(filters, days, 'ar')}:\n\nالعدد: {data.get('count',0)}"
        return f"{cat}{src_txt} {_period_text(filters, days, 'en')}:\n\nTotal count: {data.get('count',0)}"

    if task == 'casualty_summary':
        f = data.get('filters') or {}
        if display_language == 'fr':
            return (f"Résumé des victimes {_period_text(f, days, 'fr')}:\n\n"
                    f"Incidents avec métadonnées victimes: {data.get('incidents_with_casualties',0)}\n"
                    f"Tués estimés: {data.get('killed_estimate',0)}\nBlessés estimés: {data.get('injured_estimate',0)}\nDisparus estimés: {data.get('missing_estimate',0)}\n\nNote: {data.get('note','')}")
        if display_language == 'ar':
            return (f"ملخص الضحايا {_period_text(f, days, 'ar')}:\n\n"
                    f"حوادث تحتوي على بيانات ضحايا: {data.get('incidents_with_casualties',0)}\n"
                    f"قتلى تقديريًا: {data.get('killed_estimate',0)}\nجرحى تقديريًا: {data.get('injured_estimate',0)}\nمفقودون تقديريًا: {data.get('missing_estimate',0)}\n\nملاحظة: {data.get('note','')}")
        return (f"Casualty summary {_period_text(f, days, 'en')}:\n\n"
                f"Incidents with casualty metadata: {data.get('incidents_with_casualties',0)}\n"
                f"Estimated killed: {data.get('killed_estimate',0)}\nEstimated injured: {data.get('injured_estimate',0)}\nEstimated missing: {data.get('missing_estimate',0)}\n\nNote: {data.get('note','')}")

    if task == 'top_categories':
        lines='\n'.join(f"{i}. {r['label']}: {r['count']}" for i,r in enumerate(data,1))
        if display_language == 'fr': return f"Catégories d'incidents les plus signalées {_period_text({}, days, 'fr')}:\n{lines}"
        if display_language == 'ar': return f"أكثر فئات الحوادث تسجيلًا خلال الفترة المحددة:\n{lines}"
        return f"Top incident categories for the selected period:\n{lines}"

    if task == 'threat_distribution':
        lines='\n'.join(f"{i}. {humanize_label(r['threat_level'])}: {r['count']}" for i,r in enumerate(data,1))
        if display_language == 'fr': return f"Distribution des menaces:\n{lines}"
        if display_language == 'ar': return f"توزيع مستويات التهديد:\n{lines}"
        return f"Threat distribution:\n{lines}"

    if task == 'threat_evolution':
        total=sum(x['count'] for x in data)
        if display_language == 'fr': return f"Évolution des menaces: {total} incidents analysés sur la période sélectionnée."
        if display_language == 'ar': return f"تطور التهديدات: تم تحليل {total} حادثًا خلال الفترة المحددة."
        return f"Threat evolution: {total} incidents analyzed in the selected period."

    if task == 'top_locations':
        lines='\n'.join(f"{i}. {r['location']}: {r['count']} incidents ({r.get('high_critical',0)} high/critical)" for i,r in enumerate(data,1))
        if display_language == 'fr': return f"Lieux les plus touchés:\n{lines}"
        if display_language == 'ar': return f"أكثر المواقع تأثرًا:\n{lines}"
        return f"Most affected locations:\n{lines}"

    if task == 'high_risk_locations':
        lines='\n'.join(f"{i}. {r['location']} (Risk Score: {r.get('risk_score',0)}, High Threats: {r.get('high_threat_count',0)})" for i,r in enumerate(data,1))
        if display_language == 'fr': return f"Lieux les plus risqués:\n\n{lines}"
        if display_language == 'ar': return f"المواقع الأعلى خطورة:\n\n{lines}"
        return f"Highest-risk locations:\n\n{lines}"

    if task == 'hotspots':
        lines='\n'.join(f"{i}. {r['location']}: {r.get('incident_count', r.get('count',0))} incidents, {r.get('high_critical_count',0)} high/critical" for i,r in enumerate(data,1))
        if display_language == 'fr': return f"Points chauds:\n{lines}"
        if display_language == 'ar': return f"النقاط الساخنة:\n{lines}"
        return f"Hotspots:\n{lines}"

    if task == 'emerging_locations':
        lines='\n'.join(f"{i}. {r['location']}: +{r.get('increase',0)} incidents" for i,r in enumerate(data,1))
        if display_language == 'fr': return f"Lieux émergents:\n{lines}"
        if display_language == 'ar': return f"المواقع الناشئة:\n{lines}"
        return f"Emerging locations:\n{lines}"

    return 'I found matching data, but the response formatter does not support this result type yet.'


def format_report_answer(data, display_language):
    s = data.get('summary', {})
    f = data.get('filters', {}) or {}
    cats = '\n'.join(f"- {r['label']}: {r['count']}" for r in data.get('top_categories', [])[:5])
    locs = '\n'.join(f"- {r['location']}: {r.get('count', r.get('incident_count',0))} incidents" for r in data.get('top_locations', [])[:5])
    period = f"{s.get('start_date') or f.get('start_date')} to {s.get('end_date') or f.get('end_date')}"
    filter_bits=[]
    if f.get('category'): filter_bits.append(f"category={localized_category_label(f.get('category'), display_language) if 'localized_category_label' in globals() else f.get('category')}")
    if f.get('threat_level'): filter_bits.append(f"threat={f.get('threat_level')}")
    if f.get('language_filter'): filter_bits.append(f"language={f.get('language_filter')}")
    if f.get('source_filter'): filter_bits.append(f"source={f.get('source_filter')}")
    if f.get('source_type_filter'): filter_bits.append(f"source_type={f.get('source_type_filter')}")
    filter_line = ', '.join(filter_bits) if filter_bits else 'none'
    if display_language == 'fr':
        return (f"Rapport d'intelligence CNRS-L — {period}\nFiltres: {filter_line}\n\n"
                f"Résumé exécutif:\n- Total des incidents: {s.get('total_incidents',0)}\n- Incidents élevés/critiques: {s.get('high_critical_incidents',0)}\n- Lieux affectés: {s.get('unique_locations',0)}\n- Catégories actives: {s.get('unique_categories',0)}\n\nTop catégories:\n{cats}\n\nTop lieux:\n{locs}")
    if display_language == 'ar':
        return (f"تقرير استخباراتي CNRS-L — {period}\nالفلاتر: {filter_line}\n\n"
                f"الملخص التنفيذي:\n- مجموع الحوادث: {s.get('total_incidents',0)}\n- الحوادث العالية/الحرجة: {s.get('high_critical_incidents',0)}\n- المواقع المتأثرة: {s.get('unique_locations',0)}\n- فئات الحوادث النشطة: {s.get('unique_categories',0)}\n\nأبرز الفئات:\n{cats}\n\nأبرز المواقع:\n{locs}")
    return (f"CNRS-L Intelligence Report — {period}\nFilters: {filter_line}\n\n"
            f"Executive Summary:\n- Total incidents: {s.get('total_incidents',0)}\n- High/Critical incidents: {s.get('high_critical_incidents',0)}\n- Affected locations: {s.get('unique_locations',0)}\n- Active categories: {s.get('unique_categories',0)}\n\nTop Categories:\n{cats}\n\nTop Locations:\n{locs}")


# ---------- source lookup and history ----------

def is_source_lookup_query(query):
    q = _v20_q(query)
    return any(x in q for x in ['source of number','source of no','source of #','source of this news','source of this information','give me the source','what is the source','quelle est la source','source du numero','source du numéro','مصدر الخبر','مصدر هذا الخبر','ما المصدر'])


def _extract_result_number(query):
    q = _v20_q(query)
    m = re.search(r'(?:number|no|#|numero|numéro|رقم)\s*(\d{1,3})', q)
    if m: return int(m.group(1))
    m = re.search(r'\b(\d{1,3})\b', q)
    return int(m.group(1)) if m else None


def answer_source_lookup(query, display_language='en', context=None):
    context = context or {}
    n = _extract_result_number(query)
    last_results = context.get('last_results') or context.get('last_top_matches') or []
    if n and isinstance(last_results, list) and 1 <= n <= len(last_results):
        item = last_results[n-1]
        ans = source_line(item, display_language)
        return {'answer': ans, 'generated_operational_report': ans, 'intelligence': {'intent':'SOURCE_LOOKUP','source':'conversation_memory','item': item}, 'top_matches': [], 'ui': rich_ui_payload('source_lookup','Source Lookup',[])}
    # pasted text after colon
    pasted = ''
    if ':' in query:
        pasted = query.split(':',1)[1].strip()
    if pasted:
        sql = f"""
            SELECT id, incident_category, incident_subcategory, threat_level, location_name, source_type, source, article_date, latitude, longitude, text
            FROM {sql_table()}
            WHERE text ILIKE :txt
            ORDER BY article_date DESC NULLS LAST
            LIMIT 1
        """
        row = db_execute(sql, {'txt': f"%{pasted[:80]}%"}).fetchone()
        if row:
            item = _incident_dict_from_row(row, display_language=display_language)
            ans = source_line(item, display_language)
            return {'answer': ans, 'generated_operational_report': ans, 'intelligence': {'intent':'SOURCE_LOOKUP','source':'database_text_match','item': item}, 'top_matches': [item], 'ui': rich_ui_payload('source_lookup','Source Lookup',[item])}
    msg = "I could not identify which displayed news item you mean. Please ask for a result number, for example: source of number 2."
    if display_language == 'fr': msg = "Je n'ai pas pu identifier l'information demandée. Demandez par exemple: source du numéro 2."
    if display_language == 'ar': msg = "لم أتمكن من تحديد الخبر المطلوب. اسأل مثلاً: ما مصدر الخبر رقم 2؟"
    return {'answer': msg, 'generated_operational_report': msg, 'intelligence': {'intent':'SOURCE_LOOKUP','source':'not_found'}, 'top_matches': [], 'ui': rich_ui_payload('source_lookup','Source Lookup',[])}


def update_context(session_id, query, result):
    with _context_lock:
        context = CONVERSATION_CONTEXT.get(session_id, {})
        messages = context.get('messages', [])[-(MAX_CONTEXT_MESSAGES - 1):]
        messages.append({'role':'user','text':query,'time':datetime.utcnow().isoformat()})
        intel = result.get('intelligence', {}) or {}
        context['messages'] = messages
        context['last_intent'] = intel.get('intent')
        context['last_location'] = intel.get('location_match_used') or intel.get('resolved_location')
        context['last_filters'] = intel.get('filters') or {}
        context['last_answer_type'] = intel.get('source')
        context['last_task'] = intel.get('task')
        if isinstance(result.get('top_matches'), list) and result.get('top_matches'):
            context['last_results'] = result.get('top_matches')
        elif isinstance(intel.get('data'), list):
            context['last_results'] = intel.get('data')
        CONVERSATION_CONTEXT[session_id] = context


def _asked_history_answer(context, display_language='en'):
    msgs = (context or {}).get('messages') or []
    lines = [m.get('text','') for m in msgs if m.get('role') == 'user'][-10:]
    if not lines:
        text = 'No previous questions in this session.' if display_language!='ar' else 'لا توجد أسئلة سابقة في هذه الجلسة.'
    else:
        joined = '\n'.join(f"{i}. {x}" for i,x in enumerate(lines,1))
        if display_language == 'fr': text = 'Historique des questions:\n' + joined
        elif display_language == 'ar': text = 'سجل الأسئلة:\n' + joined
        else: text = 'Asked questions history:\n' + joined
    return {'answer': text, 'generated_operational_report': text, 'intelligence': {'intent':'HISTORY','source':'conversation_context'}, 'top_matches': [], 'ui': rich_ui_payload('history','Question History',[])}


# ---------- routing helpers ----------

def _is_clear_top_categories_query(query):
    q=_v20_q(query)
    return any(x in q for x in ['most reported incident categories','top incident categories','categories of incidents','catégories d incidents','categories d incidents','اكثر فئات الحوادث','أكثر فئات الحوادث'])


def _is_clear_top_locations_query(query):
    q=_v20_q(query)
    return any(x in q for x in ['incidents by location','show incidents by location','top locations','most affected locations','lieux les plus touches','lieux les plus touchés','حسب الموقع','اكثر المواقع تاثرا'])


def _is_clear_high_risk_query(query):
    q=_v20_q(query)
    return any(x in q for x in ['highest risk','high risk locations','most dangerous locations','lieux les plus risques','lieux les plus risqués','المواقع الاعلى خطورة','المواقع الأعلى خطورة','اخطر المواقع'])


def _is_clear_report_query(query):
    return is_report_request(query)


def _is_threat_distribution_query(query):
    q=_v20_q(query)
    return any(x in q for x in ['threat distribution','threat distributions','distribution of threats','distribution des menaces','توزيع التهديد','توزيع مستويات التهديد'])


def _is_threat_evolution_query(query):
    q=_v20_q(query)
    return any(x in q for x in ['threat evolution','threat trend','threat trends','evolution of threats','évolution des menaces','evolution des menaces','تطور التهديد','اتجاه التهديد'])


def _is_hotspots_query(query):
    q=_v20_q(query)
    return any(x in q for x in ['hotspots','hot spots','points chauds','نقاط ساخنة','النقاط الساخنة'])


def _is_emerging_query(query):
    q=_v20_q(query)
    return any(x in q for x in ['emerging locations','new locations','lieux emergents','lieux émergents','مواقع ناشئة','المواقع الناشئة'])


def _is_list_request(query):
    q=_v20_q(query)
    return any(x in q for x in ['give me','show me','list','return','donne','donnez','affiche','liste','اعطني','اعرض','هات'])


def _is_count_request(query):
    q=_v20_q(query)
    return any(x in q for x in ['how many','count','number of','combien','كم عدد','قديش','كم'])


# ---------- main assistant override ----------

def run_location_query(query, display_language, context=None, use_qwen=False):
    filters = infer_advanced_filters(query, context)
    location_info = filters.get('location_info') or {}
    location = filters.get('location')
    days = infer_period_days(query, default=30)
    if not location:
        msg = 'I could not resolve a Lebanese location from the question. Please include a city, district, or known alias.'
        if display_language == 'fr': msg = "Je n'ai pas pu résoudre un lieu libanais dans la question."
        if display_language == 'ar': msg = 'لم أتمكن من تحديد موقع لبناني من السؤال.'
        return {'answer': msg, 'generated_operational_report': msg, 'intelligence': {'intent':'LOCATION_QUERY','source':'location_router','filters':filters}, 'top_matches': [], 'ui': rich_ui_payload('location','Location Intelligence',[])}
    incidents = db_latest_incidents(days=days, limit=10, filters=filters, display_language=display_language)
    dist = db_threat_distribution(days=days, filters=filters)
    cats = db_top_categories(days=days, limit=5, filters=filters)
    header = f"Location intelligence for {location} — {_period_text(filters, days, 'en')}:"
    if display_language == 'fr': header = f"Intelligence géographique pour {location} — {_period_text(filters, days, 'fr')}:"
    if display_language == 'ar': header = f"تحليل الموقع {location} — {_period_text(filters, days, 'ar')}:"
    lines=[header, f"Total latest records returned: {len(incidents)}"]
    if cats: lines.append('Top categories: ' + ', '.join(f"{r['label']} ({r['count']})" for r in cats[:3]))
    if dist: lines.append('Threat distribution: ' + ', '.join(f"{humanize_label(r['threat_level'])} ({r['count']})" for r in dist))
    for i,item in enumerate(incidents[:5],1):
        lines.append(f"{i}. [{humanize_label(item['threat_level'])}] {item['incident_subcategory_label']} — {item['article_date']}\n   {source_line(item, display_language)}")
    return {'answer':'\n'.join(lines), 'generated_operational_report':'\n'.join(lines), 'intelligence': {'intent':'LOCATION_QUERY','source':'database_location_agent','filters':filters,'resolved_location':location_info,'data':incidents}, 'top_matches': incidents[:DISPLAY_TOP_K], 'ui': rich_ui_payload('location', f'Location Intelligence: {location}', incidents)}


def run_ai_assistant(query, display_language=None, use_qwen=True, session_id='default'):
    query = clean_text(query)
    display_language = resolve_display_language(query, display_language)
    language = detect_language(query)
    context = get_context(session_id)
    q = _v20_q(query)

    if not query:
        return {'answer':'Question is required.', 'generated_operational_report':'', 'intelligence': {'intent':'ERROR'}, 'top_matches': [], 'ui': rich_ui_payload('error','Error',[])}
    if is_greeting_or_smalltalk(query):
        ans = greeting_response(display_language)
        return {'answer': ans, 'generated_operational_report':'', 'intelligence': {'intent':'GREETING','source':'fast_intent_router','display_language':display_language}, 'top_matches': [], 'ui': rich_ui_payload('greeting','CNRS-L Assistant',[])}
    if any(x in q for x in ['asked questions','question history','history of questions','historique des questions','سجل الاسئلة','سجل الأسئلة']):
        return _asked_history_answer(context, display_language)
    if is_source_lookup_query(query):
        return answer_source_lookup(query, display_language, context=context)
    if is_unsupported_operational_metric(query):
        ans = unsupported_operational_metric_answer(query, display_language)
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'GENERAL_HELP','source':'unsupported_metric_guard'}, 'top_matches': [], 'ui': rich_ui_payload('unsupported_metric','Unsupported Operational Metric',[])}
    if any(x in q for x in ['tell me about yourself','who are you','what are you','what can you do','about yourself','introduce yourself','عرفني عن نفسك','مين انت','شو بتعمل']):
        ans = greeting_response(display_language)
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'GENERAL_HELP','source':'assistant_identity'}, 'top_matches': [], 'ui': rich_ui_payload('general_help','Assistant Introduction',[])}
    if not is_database_related_query(query):
        ans = call_qwen_general(query, display_language, context=context)
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'GENERAL_HELP','source':'qwen_general_fallback'}, 'top_matches': [], 'ui': rich_ui_payload('general_qwen','General Assistant Answer',[])}

    filters = infer_advanced_filters(query, context)
    days = infer_period_days(query, default=30)
    limit = filters.get('limit') or infer_limit(query, default=10)

    if _is_clear_report_query(query):
        data = db_report(days=days, mode='executive' if 'executive' in q else 'standard', filters=filters, display_language=display_language)
        ans = format_report_answer(data, display_language)
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'REPORT_REQUEST','source':'hard_database_report','task':'report','data':data,'filters':filters}, 'top_matches': data.get('latest_incidents',[])[:DISPLAY_TOP_K], 'ui': rich_ui_payload('report','CNRS-L Intelligence Report',data)}
    if _is_clear_high_risk_query(query):
        data = db_high_risk_locations(days=days, limit=10, filters=filters, display_language=display_language)
        ans = format_analytics_answer('high_risk_locations', data, days, display_language, None, filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'high_risk_locations','data':data,'filters':filters}, 'top_matches': data[:DISPLAY_TOP_K], 'ui': rich_ui_payload('high_risk_locations','High Risk Locations',data)}
    if _is_clear_top_categories_query(query):
        data = db_top_categories(days=days, limit=10, filters=filters)
        ans = format_analytics_answer('top_categories', data, days, display_language, filters.get('location'), filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'top_categories','data':data,'filters':filters}, 'top_matches': data[:DISPLAY_TOP_K], 'ui': rich_ui_payload('top_categories','Top Categories',data)}
    if _is_clear_top_locations_query(query):
        data = db_top_locations(days=days, limit=10, filters=filters, display_language=display_language)
        ans = format_analytics_answer('top_locations', data, days, display_language, None, filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'top_locations','data':data,'filters':filters}, 'top_matches': data[:DISPLAY_TOP_K], 'ui': rich_ui_payload('top_locations','Incidents by Location',data)}
    if _is_threat_distribution_query(query):
        data = db_threat_distribution(days=days, filters=filters)
        ans = format_analytics_answer('threat_distribution', data, days, display_language, filters.get('location'), filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'threat_distribution','data':data,'filters':filters}, 'top_matches': [], 'ui': rich_ui_payload('threat_distribution','Threat Distribution',data)}
    if _is_threat_evolution_query(query):
        data = db_threat_evolution(days=days, filters=filters)
        ans = format_analytics_answer('threat_evolution', data, days, display_language, filters.get('location'), filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'threat_evolution','data':data,'filters':filters}, 'top_matches': [], 'ui': rich_ui_payload('threat_evolution','Threat Evolution',data)}
    if _is_hotspots_query(query):
        data = db_hotspots(days=days, limit=10, filters=filters, display_language=display_language)
        ans = format_analytics_answer('hotspots', data, days, display_language)
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'hotspots','data':data,'filters':filters}, 'top_matches': data[:DISPLAY_TOP_K], 'ui': rich_ui_payload('hotspots','Hotspots',data)}
    if _is_emerging_query(query):
        data = db_emerging_locations(days=days, limit=10, filters=filters, display_language=display_language)
        ans = format_analytics_answer('emerging_locations', data, days, display_language)
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'emerging_locations','data':data,'filters':filters}, 'top_matches': data[:DISPLAY_TOP_K], 'ui': rich_ui_payload('emerging_locations','Emerging Locations',data)}
    if is_location_activity_query(query, context=context) and filters.get('location'):
        return run_location_query(query, display_language, context=context, use_qwen=False)

    if query_requests_casualty_total(query):
        data = db_casualty_summary(filters)
        ans = format_analytics_answer('casualty_summary', data, days, display_language, filters.get('location'), filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'casualty_summary','data':data,'filters':filters}, 'top_matches': [], 'ui': rich_ui_payload('casualty_summary','Casualty Summary',[])}
    if _is_list_request(query):
        data = db_advanced_list(filters, display_language=display_language)
        note = ''
        # Relax optional metadata only, never date/category/source/source_type/language/location unless no data and only optional filters block results.
        if not data and any(filters.get(k) for k in ['medical_filter','actor_filter','casualty_filter']):
            relaxed = dict(filters)
            removed=[]
            for k in ['medical_filter','actor_filter','actor_keyword','casualty_filter']:
                if relaxed.get(k): removed.append(k); relaxed[k]=None
            alt = db_advanced_list(relaxed, display_language=display_language)
            if alt:
                data = alt; filters['relaxed_metadata_filters'] = removed
                note = 'No exact incidents matched the optional metadata filters. Showing closest matches after relaxing medical/actor/casualty filters.\n\n'
                if display_language=='fr': note = "Aucun incident exact ne correspondait aux filtres optionnels. Affichage des résultats après assouplissement des filtres médicaux/acteurs/victimes.\n\n"
                if display_language=='ar': note = 'لم يتم العثور على نتائج مطابقة تمامًا للفلاتر الاختيارية. يتم عرض أقرب النتائج بعد تخفيف فلاتر الطب/الجهات/الضحايا.\n\n'
        ans = note + format_analytics_answer('advanced_list', data, days, display_language, filters.get('location'), filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'advanced_list','data':data,'filters':filters}, 'top_matches': data[:DISPLAY_TOP_K], 'ui': rich_ui_payload('advanced_list','Advanced Intelligence Query',data)}
    if _is_count_request(query) or classify_analytics_task(query) == 'count_by_category':
        data = db_advanced_count(filters)
        ans = format_analytics_answer('advanced_count', data, days, display_language, filters.get('location'), filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'advanced_count','data':data,'filters':filters}, 'top_matches': [], 'ui': rich_ui_payload('advanced_count','Advanced Count',[])}

    # concrete incident analysis still uses ML/RAG
    if query_has_incident_signal(query) and not has_explicit_date_filter(query):
        return run_incident_analysis(query, display_language, context=context, use_qwen=use_qwen)

    # otherwise let Qwen planner decide, but merge our robust filters into the plan
    plan = qwen_plan_query(query=query, display_language=display_language, context=context) if use_qwen else fallback_plan_query(query, context=context)
    if isinstance(plan, dict):
        plan.update({k:v for k,v in filters.items() if v is not None})
    result = execute_qwen_plan(query=query, plan=plan, display_language=display_language, context=context, use_qwen=use_qwen)
    result.setdefault('answer','')
    if not clean_text(result.get('answer')):
        result['answer'] = 'I processed the request, but no text answer was generated.'
    result.setdefault('generated_operational_report', result.get('answer',''))
    result.setdefault('intelligence', {})
    result['intelligence']['display_language'] = display_language
    result['intelligence']['detected_language'] = language
    return result



# =====================================================
# V21 FINAL OVERRIDES — French source lookup, strict location presence,
# and multilingual actor/casualty/medical keyword filters
# =====================================================

# These maps extend the original Layer-style keywords to English/French/Arabic.
# They are used as SQL filters over actor_tags / medical_tags / casualties and
# also over text as a fallback because some imported records have metadata gaps.
ACTOR_KEYWORD_ALIASES = {
    'ngo_association': [
        'ngo_association', 'ngo', 'ngos', 'association', 'associations',
        'non governmental organization', 'non-governmental organization',
        'organisation non gouvernementale', 'ong', 'ong humanitaire',
        'جمعية', 'جمعيات', 'منظمة', 'منظمات', 'منظمة غير حكومية',
        'هيئة إغاثة', 'مبادرة إنسانية', 'حملة تبرعات', 'حملات تبرع',
        'فرق إغاثة', 'متطوع', 'متطوعون'
    ],
    'red_cross': [
        'red_cross', 'red cross', 'lebanese red cross', 'croix rouge',
        'croix rouge libanaise', 'الصليب الأحمر', 'الصليب الاحمر',
        'الصليب الأحمر اللبناني', 'الصليب الاحمر اللبناني'
    ],
    'civil_defense': [
        'civil_defense', 'civil defense', 'civil defence', 'defense civile',
        'défense civile', 'الدفاع المدني', 'عناصر الدفاع المدني', 'فرق الدفاع المدني'
    ],
    'fire_brigade': [
        'fire_brigade', 'fire brigade', 'firefighters', 'fire fighters',
        'fire department', 'pompiers', 'sapeurs pompiers', 'foge d incendie',
        'فوج الإطفاء', 'فوج الاطفاء', 'فرق الإطفاء', 'فرق الاطفاء'
    ],
    'police': [
        'police', 'isf', 'internal security forces', 'security forces',
        'forces de securite', 'forces de sécurité', 'police municipale',
        'قوى الأمن الداخلي', 'قوى الامن الداخلي', 'قوى الأمن', 'قوى الامن',
        'الشرطة', 'مخفر', 'دورية أمنية', 'دورية امنية'
    ],
    'military': [
        'military', 'army', 'lebanese army', 'armed forces', 'armee', 'armée',
        'armée libanaise', 'armee libanaise', 'avec l armee', 'avec l armée',
        'الجيش اللبناني', 'الجيش', 'جيش', 'وحدات عسكرية'
    ],
    'municipality': [
        'municipality', 'municipal council', 'mayor', 'municipalite', 'municipalité',
        'conseil municipal', 'maire', 'بلدية', 'المجلس البلدي', 'رئيس البلدية'
    ],
    'ministry': [
        'ministry', 'ministere', 'ministère', 'health ministry', 'interior ministry',
        'environment ministry', 'public works ministry', 'agriculture ministry',
        'وزارة الصحة', 'وزارة الداخلية', 'وزارة البيئة', 'وزارة الأشغال',
        'وزارة الاشغال', 'وزارة الزراعة'
    ],
    # Keep previous supported actors too.
    'israel': ['israel', 'israeli', 'israeli army', 'idf', 'israelien', 'israélien', 'اسرائيل', 'إسرائيل', 'العدو الاسرائيلي', 'العدو الإسرائيلي'],
    'hezbollah': ['hezbollah', 'hezb Allah', 'حزب الله']
}

CASUALTY_KEYWORD_ALIASES = {
    'killed': [
        'killed', 'dead', 'death', 'deaths', 'fatality', 'fatalities',
        'tué', 'tue', 'tués', 'tues', 'mort', 'morts', 'décès', 'deces',
        'قتيل', 'قتلى', 'شهيد', 'شهداء', 'وفاة', 'وفيات', 'مقتل', 'قتل',
        'مقتل شخص', 'مقتل أشخاص', 'مقتل مدني', 'مقتل مدنيين', 'مقتل طفل',
        'مقتل أطفال', 'مقتل امرأة', 'مقتل نساء', 'سقوط قتلى', 'سقوط ضحايا', 'ضحايا'
    ],
    'injured': [
        'injured', 'wounded', 'hurt', 'injuries', 'blessé', 'blesse', 'blessés', 'blesses',
        'جرحى', 'جريح', 'مصاب', 'مصابون', 'مصابين', 'إصابة', 'اصابة', 'إصابات', 'اصابات',
        'إصابات حرجة', 'إصابات بالغة', 'إصابات طفيفة', 'إصابة شخص', 'إصابة أشخاص',
        'إصابة مدني', 'إصابة مدنيين', 'إصابة طفل', 'إصابة أطفال', 'إصابة امرأة', 'إصابة نساء'
    ],
    'missing': [
        'missing', 'disappeared', 'disparu', 'disparus', 'porté disparu', 'portee disparue',
        'مفقود', 'مفقودين', 'مفقودة', 'مفقودات', 'اختفى', 'اختفاء', 'فقدان', 'حالة فقدان', 'بلاغ فقدان'
    ]
}

MEDICAL_RESPONSE_KEYWORD_ALIASES = {
    'emergency_medical_response': [
        'emergency_medical_response', 'ambulance', 'ambulances', 'paramedics', 'first aid',
        'medical evacuation', 'evacuated to hospital', 'transported to hospital',
        'secours', 'ambulance', 'ambulances', 'premiers secours', 'évacuation médicale',
        'evacuation medicale', 'transporté à l hôpital', 'transporte a l hopital',
        'إسعاف', 'اسعاف', 'سيارة إسعاف', 'سيارات إسعاف', 'نقل إلى المستشفى',
        'نقل الى المستشفى', 'نقل طبي', 'إخلاء طبي', 'اخلاء طبي', 'إسعافات أولية',
        'اسعافات اولية', 'المسعفون', 'فريق إسعاف', 'طاقم إسعاف'
    ],
    'hospital_care': [
        'hospital_care', 'hospital', 'hospitals', 'emergency department', 'intensive care',
        'icu', 'resuscitation', 'medical care', 'treatment',
        'hôpital', 'hopital', 'hôpitaux', 'hopitaux', 'urgences', 'soins intensifs',
        'réanimation', 'reanimation', 'soins médicaux', 'traitement',
        'مستشفى', 'مستشفيات', 'قسم الطوارئ', 'الطوارئ', 'العناية الفائقة',
        'إنعاش', 'انعاش', 'رعاية طبية', 'تلقي العلاج', 'يخضع للعلاج'
    ]
}

UNKNOWN_LOCATION_VALUES = {
    '', 'unknown', 'unspecified', 'non specifie', 'non spécifié', 'not specified',
    'n/a', 'na', 'none', 'null', 'nan', 'غير محدد', 'غير معروف', 'غير معروفه',
    'مجهول', 'بلا موقع', 'بدون موقع'
}


def _keyword_terms_for_map(map_obj, selected_key=None):
    if selected_key and selected_key in map_obj:
        return list(dict.fromkeys(map_obj[selected_key]))
    terms = []
    for vals in map_obj.values():
        terms.extend(vals)
    return list(dict.fromkeys(terms))


def _sql_or_text_match(columns, terms, params, prefix):
    """Builds a safe OR condition across multiple text columns for terms."""
    parts = []
    idx = 0
    for term in terms:
        term_clean = clean_text(term)
        if not term_clean:
            continue
        key = f"{prefix}_{idx}"
        idx += 1
        params[key] = f"%{term_clean}%"
        for col in columns:
            parts.append(f"LOWER({col}::text) LIKE LOWER(:{key})")
    if not parts:
        return None
    return "(" + " OR ".join(parts) + ")"


def _sql_not_text_match(columns, terms, params, prefix):
    cond = _sql_or_text_match(columns, terms, params, prefix)
    return f"NOT {cond}" if cond else None


# ---------- improved French/Arabic/English source lookup ----------

def is_source_lookup_query(query):
    q = _v20_q(query)
    return any(x in q for x in [
        'source of number', 'source of no', 'source of #', 'source of this news',
        'source of this information', 'give me the source', 'what is the source',
        'quelle est la source', 'quelle source', 'source du numero', 'source du numéro',
        'source numero', 'source numéro', 'source de numero', 'source de numéro',
        'مصدر الخبر', 'مصدر هذا الخبر', 'ما المصدر', 'ما مصدر'
    ])


def _extract_result_number(query):
    q = _v20_q(query)
    # Handles: number 5, no 5, #5, numero 5, numéro 5, du numero 5, رقم ٥
    m = re.search(r'(?:number|no|#|numero|numéro|source\s+du\s+numero|source\s+du\s+numéro|source\s+de\s+numero|source\s+de\s+numéro|رقم)\s*#?\s*(\d{1,3})', q)
    if m:
        return int(m.group(1))
    # If it is clearly a source lookup, accept the only number in the sentence.
    nums = re.findall(r'\b\d{1,3}\b', q)
    if len(nums) == 1:
        return int(nums[0])
    return None


def answer_source_lookup(query, display_language='en', context=None):
    context = context or {}
    n = _extract_result_number(query)
    # Prefer the full list returned by the last answer, not only top_matches.
    last_results = (
        context.get('last_full_results')
        or context.get('last_results')
        or context.get('last_top_matches')
        or []
    )
    if n and isinstance(last_results, list) and 1 <= n <= len(last_results):
        item = last_results[n - 1]
        ans = source_line(item, display_language)
        return {
            'answer': ans,
            'generated_operational_report': ans,
            'intelligence': {'intent': 'SOURCE_LOOKUP', 'source': 'conversation_memory', 'item': item},
            'top_matches': [],
            'ui': rich_ui_payload('source_lookup', 'Source Lookup', [])
        }

    pasted = ''
    if ':' in query:
        pasted = query.split(':', 1)[1].strip()
    if pasted:
        sql = f"""
            SELECT id, incident_category, incident_subcategory, threat_level,
                   location_name, source_type, source, article_date,
                   latitude, longitude, text
            FROM {sql_table()}
            WHERE text ILIKE :txt
            ORDER BY article_date DESC NULLS LAST
            LIMIT 1
        """
        row = db_execute(sql, {'txt': f"%{pasted[:100]}%"}).fetchone()
        if row:
            item = _incident_dict_from_row(row, display_language=display_language)
            ans = source_line(item, display_language)
            return {
                'answer': ans,
                'generated_operational_report': ans,
                'intelligence': {'intent': 'SOURCE_LOOKUP', 'source': 'database_text_match', 'item': item},
                'top_matches': [item],
                'ui': rich_ui_payload('source_lookup', 'Source Lookup', [item])
            }

    msg = "I could not identify which displayed news item you mean. Please ask for a result number, for example: source of number 2."
    if display_language == 'fr':
        msg = "Je n'ai pas pu identifier l'information affichée. Demandez par exemple: source du numéro 2."
    if display_language == 'ar':
        msg = "لم أتمكن من تحديد الخبر المطلوب. اسأل مثلاً: ما مصدر الخبر رقم 2؟"
    return {
        'answer': msg,
        'generated_operational_report': msg,
        'intelligence': {'intent': 'SOURCE_LOOKUP', 'source': 'not_found'},
        'top_matches': [],
        'ui': rich_ui_payload('source_lookup', 'Source Lookup', [])
    }


# ---------- improved filter extraction ----------

def infer_actor_filter(query):
    q = _v20_q(query)
    if any(x in q for x in ['without actors', 'no actors', 'sans acteurs', 'sans acteur', 'بدون جهات', 'بلا جهات']):
        return {'mode': 'without_actors', 'actor_keyword': None, 'actor_terms': []}

    for key, aliases in ACTOR_KEYWORD_ALIASES.items():
        for alias in aliases:
            if normalize_key(alias) in q:
                return {'mode': 'specific_actor', 'actor_keyword': key, 'actor_terms': aliases}

    if any(x in q for x in ['with actors', 'actor tags', 'actors', 'avec acteurs', 'avec acteur', 'comme acteur', 'جهات', 'فاعل', 'الجهات']):
        return {'mode': 'with_actors', 'actor_keyword': None, 'actor_terms': _keyword_terms_for_map(ACTOR_KEYWORD_ALIASES)}
    return {'mode': None, 'actor_keyword': None, 'actor_terms': []}


def infer_casualty_filter(query):
    q = _v20_q(query)
    if any(x in q for x in ['without casualties', 'no casualties', 'sans victimes', 'without injured', 'without killed', 'بدون ضحايا', 'بلا ضحايا', 'ما في ضحايا']):
        return 'without_casualties'
    if any(normalize_key(a) in q for a in _keyword_terms_for_map(CASUALTY_KEYWORD_ALIASES)) or any(x in q for x in ['with casualties', 'casualties', 'victims', 'victimes', 'ضحايا']):
        return 'with_casualties'
    return None


def infer_casualty_type(query):
    q = _v20_q(query)
    for key, aliases in CASUALTY_KEYWORD_ALIASES.items():
        for alias in aliases:
            if normalize_key(alias) in q:
                return key
    return None


def infer_medical_filter(query):
    q = _v20_q(query)
    if any(x in q for x in ['without medical', 'no medical', 'without ambulance', 'sans tags medicaux', 'sans tags médicaux', 'sans medical', 'sans médical', 'بدون طبي', 'بلا اسعاف', 'بدون اسعاف']):
        return 'without_medical'
    if any(normalize_key(a) in q for a in _keyword_terms_for_map(MEDICAL_RESPONSE_KEYWORD_ALIASES)) or any(x in q for x in ['medical tags', 'with medical', 'avec tags medicaux', 'avec tags médicaux']):
        return 'with_medical'
    return None


def infer_medical_type(query):
    q = _v20_q(query)
    for key, aliases in MEDICAL_RESPONSE_KEYWORD_ALIASES.items():
        for alias in aliases:
            if normalize_key(alias) in q:
                return key
    return None


def infer_advanced_filters(query, context=None):
    start_date, end_date, date_label = infer_date_range(query, default_days=infer_period_days(query, default=30))
    display_lang = resolve_display_language(query, None)
    location_info = detect_query_location(query, display_lang, context=context)
    actor = infer_actor_filter(query)
    source = infer_source_filter(query)
    lang = infer_language_filter(query)
    return {
        'start_date': start_date,
        'end_date': end_date,
        'date_label': date_label,
        'limit': infer_limit(query, default=10),
        'category': infer_incident_subcategory(query),
        'location': location_info.get('display_location') or None,
        'location_canonical': location_info.get('canonical_location') or None,
        'location_info': location_info,
        'threat_level': infer_threat_filter(query, context),
        'location_presence': infer_location_presence_filter(query),
        'casualty_filter': infer_casualty_filter(query),
        'casualty_type': infer_casualty_type(query),
        'medical_filter': infer_medical_filter(query),
        'medical_type': infer_medical_type(query),
        'actor_filter': actor.get('mode'),
        'actor_keyword': actor.get('actor_keyword'),
        'actor_terms': actor.get('actor_terms') or [],
        'source_type_filter': source.get('source_type'),
        'source_filter': source.get('source'),
        'language_filter': lang,
        'language_filter_strict': infer_strict_article_language_filter(query),
        'requested_display_language': infer_requested_answer_language(query),
        'text_mode': infer_text_mode(query),
    }


# ---------- stricter SQL condition builder ----------

def build_advanced_sql_conditions(filters, include_limit=False, alias=''):
    p = f"{alias}." if alias else ""
    conditions = [
        f"{p}is_incident = TRUE",
        f"{p}article_date::date >= :start_date",
        f"{p}article_date::date <= :end_date"
    ]
    params = {
        'start_date': filters.get('start_date') or get_since_date(30),
        'end_date': filters.get('end_date') or get_latest_incident_date().strftime('%Y-%m-%d'),
    }
    if include_limit:
        params['limit'] = filters.get('limit', 10)

    if filters.get('category'):
        conditions.append(f"LOWER({p}incident_subcategory) = LOWER(:category)")
        params['category'] = filters['category']
    if filters.get('threat_level'):
        conditions.append(f"LOWER({p}threat_level) = LOWER(:threat_level)")
        params['threat_level'] = filters['threat_level']
    if filters.get('source_type_filter'):
        conditions.append(f"LOWER({p}source_type) LIKE LOWER(:source_type_filter)")
        params['source_type_filter'] = f"%{filters['source_type_filter']}%"
    if filters.get('source_filter'):
        conditions.append(f"LOWER({p}source) LIKE LOWER(:source_filter)")
        params['source_filter'] = f"%{filters['source_filter']}%"
    if filters.get('language_filter'):
        conditions.append(f"LOWER({p}language) = LOWER(:language_filter)")
        params['language_filter'] = filters['language_filter']

    # Exact/canonical location requested by the user.
    loc_aliases = _location_aliases_for_filters(filters)
    if loc_aliases:
        loc_parts = []
        for i, loc_alias in enumerate(loc_aliases[:100]):
            key = f'loc_alias_{i}'
            loc_parts.append(f"LOWER({p}location_name) = LOWER(:{key})")
            params[key] = loc_alias
        conditions.append('(' + ' OR '.join(loc_parts) + ')')

    # with/without location must not allow unknown/non specified/generic country values.
    lp = filters.get('location_presence')
    unknown_norm = [normalize_key(x) for x in UNKNOWN_LOCATION_VALUES]
    generic_norm = list(GENERIC_COUNTRY_LOCATION_KEYS) if 'GENERIC_COUNTRY_LOCATION_KEYS' in globals() else []
    blocked = list(dict.fromkeys([x for x in unknown_norm + generic_norm if x]))
    if lp == 'with_location':
        conditions.append(f"{p}location_name IS NOT NULL AND {p}location_name <> ''")
        for i, val in enumerate(blocked[:80]):
            key = f'blocked_loc_{i}'
            params[key] = val
            conditions.append(f"LOWER({p}location_name) <> LOWER(:{key})")
    elif lp == 'without_location':
        parts = [f"{p}location_name IS NULL", f"{p}location_name = ''"]
        for i, val in enumerate(blocked[:80]):
            key = f'unknown_loc_{i}'
            params[key] = val
            parts.append(f"LOWER({p}location_name) = LOWER(:{key})")
        conditions.append('(' + ' OR '.join(parts) + ')')

    # Casualties: use metadata field and text fallback.
    cf = filters.get('casualty_filter')
    casualty_type = filters.get('casualty_type')
    casualty_terms = _keyword_terms_for_map(CASUALTY_KEYWORD_ALIASES, casualty_type)
    casualty_cols = [f'{p}casualties', f'{p}text']
    if cf == 'with_casualties':
        term_cond = _sql_or_text_match(casualty_cols, casualty_terms, params, 'casualty_kw')
        base_cond = _non_empty_text_sql(f'{p}casualties')
        conditions.append(f"({base_cond}" + (f" OR {term_cond}" if term_cond else "") + ")")
    elif cf == 'without_casualties':
        term_not = _sql_not_text_match(casualty_cols, casualty_terms, params, 'no_casualty_kw')
        cond = _empty_text_sql(f'{p}casualties')
        if term_not:
            cond = f"({cond} AND {term_not})"
        conditions.append(cond)

    # Medical response: metadata field and raw text fallback.
    mf = filters.get('medical_filter')
    medical_type = filters.get('medical_type')
    medical_terms = _keyword_terms_for_map(MEDICAL_RESPONSE_KEYWORD_ALIASES, medical_type)
    medical_cols = [f'{p}medical_tags', f'{p}text']
    if mf == 'with_medical':
        term_cond = _sql_or_text_match(medical_cols, medical_terms, params, 'medical_kw')
        base_cond = _non_empty_text_sql(f'{p}medical_tags')
        conditions.append(f"({base_cond}" + (f" OR {term_cond}" if term_cond else "") + ")")
    elif mf == 'without_medical':
        term_not = _sql_not_text_match(medical_cols, medical_terms, params, 'no_medical_kw')
        cond = _empty_text_sql(f'{p}medical_tags')
        if term_not:
            cond = f"({cond} AND {term_not})"
        conditions.append(cond)

    # Actors: support specific operational actor categories.
    af = filters.get('actor_filter')
    actor_terms = filters.get('actor_terms') or _keyword_terms_for_map(ACTOR_KEYWORD_ALIASES, filters.get('actor_keyword'))
    actor_cols = [f'{p}actor_tags', f'{p}text']
    if af == 'with_actors':
        term_cond = _sql_or_text_match(actor_cols, actor_terms, params, 'actor_kw')
        base_cond = _non_empty_text_sql(f'{p}actor_tags')
        conditions.append(f"({base_cond}" + (f" OR {term_cond}" if term_cond else "") + ")")
    elif af == 'without_actors':
        term_not = _sql_not_text_match(actor_cols, _keyword_terms_for_map(ACTOR_KEYWORD_ALIASES), params, 'no_actor_kw')
        cond = _empty_text_sql(f'{p}actor_tags')
        if term_not:
            cond = f"({cond} AND {term_not})"
        conditions.append(cond)
    elif af == 'specific_actor':
        term_cond = _sql_or_text_match(actor_cols, actor_terms, params, 'specific_actor_kw')
        if term_cond:
            conditions.append(term_cond)

    return conditions, params


# ---------- full result memory for source follow-ups ----------

def update_context(session_id, query, result):
    with _context_lock:
        context = CONVERSATION_CONTEXT.get(session_id, {})
        messages = context.get('messages', [])[-(MAX_CONTEXT_MESSAGES - 1):]
        messages.append({'role': 'user', 'text': query, 'time': datetime.utcnow().isoformat()})
        intel = result.get('intelligence', {}) or {}
        context['messages'] = messages
        context['last_intent'] = intel.get('intent')
        context['last_location'] = intel.get('location_match_used') or intel.get('resolved_location')
        context['last_filters'] = intel.get('filters') or {}
        context['last_answer_type'] = intel.get('source')
        context['last_task'] = intel.get('task')

        # Store the complete displayed list first. This fixes source du numéro 5
        # when top_matches only contains DISPLAY_TOP_K = 3 items.
        data = intel.get('data')
        if isinstance(data, list) and data:
            context['last_full_results'] = data
            context['last_results'] = data
        elif isinstance(result.get('top_matches'), list) and result.get('top_matches'):
            context['last_results'] = result.get('top_matches')
            context.setdefault('last_full_results', result.get('top_matches'))

        CONVERSATION_CONTEXT[session_id] = context


# ---------- main routing override: no silent relaxation of user-selected filters ----------

def run_ai_assistant(query, display_language=None, use_qwen=True, session_id='default'):
    query = clean_text(query)
    display_language = resolve_display_language(query, display_language)
    language = detect_language(query)
    context = get_context(session_id)
    q = _v20_q(query)

    if not query:
        return {'answer':'Question is required.', 'generated_operational_report':'', 'intelligence': {'intent':'ERROR'}, 'top_matches': [], 'ui': rich_ui_payload('error','Error',[])}
    if is_greeting_or_smalltalk(query):
        ans = greeting_response(display_language)
        return {'answer': ans, 'generated_operational_report':'', 'intelligence': {'intent':'GREETING','source':'fast_intent_router','display_language':display_language}, 'top_matches': [], 'ui': rich_ui_payload('greeting','CNRS-L Assistant',[])}
    if any(x in q for x in ['asked questions','question history','history of questions','historique des questions','سجل الاسئلة','سجل الأسئلة']):
        return _asked_history_answer(context, display_language)
    if is_source_lookup_query(query):
        return answer_source_lookup(query, display_language, context=context)
    if is_unsupported_operational_metric(query):
        ans = unsupported_operational_metric_answer(query, display_language)
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'GENERAL_HELP','source':'unsupported_metric_guard'}, 'top_matches': [], 'ui': rich_ui_payload('unsupported_metric','Unsupported Operational Metric',[])}
    if any(x in q for x in ['tell me about yourself','who are you','what are you','what can you do','about yourself','introduce yourself','عرفني عن نفسك','مين انت','شو بتعمل']):
        ans = greeting_response(display_language)
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'GENERAL_HELP','source':'assistant_identity'}, 'top_matches': [], 'ui': rich_ui_payload('general_help','Assistant Introduction',[])}
    if not is_database_related_query(query):
        ans = call_qwen_general(query, display_language, context=context)
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'GENERAL_HELP','source':'qwen_general_fallback'}, 'top_matches': [], 'ui': rich_ui_payload('general_qwen','General Assistant Answer',[])}

    filters = infer_advanced_filters(query, context)
    days = infer_period_days(query, default=30)
    limit = filters.get('limit') or infer_limit(query, default=10)

    if _is_clear_report_query(query):
        data = db_report(days=days, mode='executive' if 'executive' in q else 'standard', filters=filters, display_language=display_language)
        ans = format_report_answer(data, display_language)
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'REPORT_REQUEST','source':'hard_database_report','task':'report','data':data,'filters':filters}, 'top_matches': data.get('latest_incidents',[])[:DISPLAY_TOP_K], 'ui': rich_ui_payload('report','CNRS-L Intelligence Report',data)}
    if _is_clear_high_risk_query(query):
        data = db_high_risk_locations(days=days, limit=10, filters=filters, display_language=display_language)
        ans = format_analytics_answer('high_risk_locations', data, days, display_language, None, filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'high_risk_locations','data':data,'filters':filters}, 'top_matches': data[:DISPLAY_TOP_K], 'ui': rich_ui_payload('high_risk_locations','High Risk Locations',data)}
    if _is_clear_top_categories_query(query):
        data = db_top_categories(days=days, limit=10, filters=filters)
        ans = format_analytics_answer('top_categories', data, days, display_language, filters.get('location'), filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'top_categories','data':data,'filters':filters}, 'top_matches': data[:DISPLAY_TOP_K], 'ui': rich_ui_payload('top_categories','Top Categories',data)}
    if _is_clear_top_locations_query(query):
        data = db_top_locations(days=days, limit=10, filters=filters, display_language=display_language)
        ans = format_analytics_answer('top_locations', data, days, display_language, None, filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'top_locations','data':data,'filters':filters}, 'top_matches': data[:DISPLAY_TOP_K], 'ui': rich_ui_payload('top_locations','Incidents by Location',data)}
    if _is_threat_distribution_query(query):
        data = db_threat_distribution(days=days, filters=filters)
        ans = format_analytics_answer('threat_distribution', data, days, display_language, filters.get('location'), filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'threat_distribution','data':data,'filters':filters}, 'top_matches': [], 'ui': rich_ui_payload('threat_distribution','Threat Distribution',data)}
    if _is_threat_evolution_query(query):
        data = db_threat_evolution(days=days, filters=filters)
        ans = format_analytics_answer('threat_evolution', data, days, display_language, filters.get('location'), filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'threat_evolution','data':data,'filters':filters}, 'top_matches': [], 'ui': rich_ui_payload('threat_evolution','Threat Evolution',data)}
    if _is_hotspots_query(query):
        data = db_hotspots(days=days, limit=10, filters=filters, display_language=display_language)
        ans = format_analytics_answer('hotspots', data, days, display_language)
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'hotspots','data':data,'filters':filters}, 'top_matches': data[:DISPLAY_TOP_K], 'ui': rich_ui_payload('hotspots','Hotspots',data)}
    if _is_emerging_query(query):
        data = db_emerging_locations(days=days, limit=10, filters=filters, display_language=display_language)
        ans = format_analytics_answer('emerging_locations', data, days, display_language)
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'emerging_locations','data':data,'filters':filters}, 'top_matches': data[:DISPLAY_TOP_K], 'ui': rich_ui_payload('emerging_locations','Emerging Locations',data)}
    if is_location_activity_query(query, context=context) and filters.get('location'):
        return run_location_query(query, display_language, context=context, use_qwen=False)

    if query_requests_casualty_total(query):
        data = db_casualty_summary(filters)
        ans = format_analytics_answer('casualty_summary', data, days, display_language, filters.get('location'), filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'casualty_summary','data':data,'filters':filters}, 'top_matches': [], 'ui': rich_ui_payload('casualty_summary','Casualty Summary',[])}
    if _is_list_request(query):
        data = db_advanced_list(filters, display_language=display_language)
        ans = format_analytics_answer('advanced_list', data, days, display_language, filters.get('location'), filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'advanced_list','data':data,'filters':filters}, 'top_matches': data[:DISPLAY_TOP_K], 'ui': rich_ui_payload('advanced_list','Advanced Intelligence Query',data)}
    if _is_count_request(query) or classify_analytics_task(query) == 'count_by_category':
        data = db_advanced_count(filters)
        ans = format_analytics_answer('advanced_count', data, days, display_language, filters.get('location'), filters.get('threat_level'))
        return {'answer':ans, 'generated_operational_report':ans, 'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'advanced_count','data':data,'filters':filters}, 'top_matches': [], 'ui': rich_ui_payload('advanced_count','Advanced Count',[])}

    if query_has_incident_signal(query) and not has_explicit_date_filter(query):
        return run_incident_analysis(query, display_language, context=context, use_qwen=use_qwen)

    plan = qwen_plan_query(query=query, display_language=display_language, context=context) if use_qwen else fallback_plan_query(query, context=context)
    if isinstance(plan, dict):
        plan.update({k:v for k,v in filters.items() if v is not None})
    result = execute_qwen_plan(query=query, plan=plan, display_language=display_language, context=context, use_qwen=use_qwen)
    result.setdefault('answer','')
    if not clean_text(result.get('answer')):
        result['answer'] = 'I processed the request, but no text answer was generated.'
    result.setdefault('generated_operational_report', result.get('answer',''))
    result.setdefault('intelligence', {})
    result['intelligence']['display_language'] = display_language
    result['intelligence']['detected_language'] = language
    return result


# =====================================================
# CNRS V22 FINAL OVERRIDES — DATE, LOCATION, SOURCE AND CASUALTY FIXES
# =====================================================
# These final overrides keep all v21 logic but fix the remaining tested issues:
# - French year/range dates such as "en 2020" and "entre 1/1/2019 et 2/2/2021".
# - Location-scoped casualty questions such as "casualties in Beirut in 2021".
# - French source lookup by number using the full last displayed result list.
# - Strict "with location / avec localisation" filters.

import unicodedata as _cnrs_unicodedata


def _cnrs_strip_accents(value):
    value = clean_text(value)
    value = _cnrs_unicodedata.normalize('NFKD', value)
    return ''.join(ch for ch in value if not _cnrs_unicodedata.combining(ch))


def _cnrs_norm_date_query(value):
    """Lowercase/Arabic-normalize text while preserving / and - for dates."""
    value = _normalize_date_text(value)
    value = _cnrs_strip_accents(value).lower()
    value = (
        value.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا')
        .replace('ة', 'ه').replace('ى', 'ي').replace('ؤ', 'و').replace('ئ', 'ي')
    )
    value = re.sub(r"[^\w\s\u0600-\u06FF/\-]", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def _cnrs_parse_date_from_piece(piece, boundary='start'):
    """Parse a date boundary from raw text; Lebanese/French numeric dates are DD/MM/YYYY."""
    raw = _cnrs_norm_date_query(piece)

    # ISO: YYYY-MM-DD
    m = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", raw)
    if m:
        y, mo, d = map(int, m.groups())
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    # DD/MM/YYYY or DD-MM-YYYY
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b", raw)
    if m:
        d, mo, y = map(int, m.groups())
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    # Text month dates: 1 June 2021 / 1 juin 2021 / 1 حزيران 2021
    month_map = {
        'january':1,'jan':1,'janvier':1,'كانون الثاني':1,'يناير':1,
        'february':2,'feb':2,'fevrier':2,'fèvrier':2,'شباط':2,'فبراير':2,
        'march':3,'mar':3,'mars':3,'اذار':3,'مارس':3,
        'april':4,'apr':4,'avril':4,'نيسان':4,'ابريل':4,
        'may':5,'mai':5,'ايار':5,'مايو':5,
        'june':6,'jun':6,'juin':6,'حزيران':6,'يونيو':6,
        'july':7,'jul':7,'juillet':7,'تموز':7,'يوليو':7,
        'august':8,'aug':8,'aout':8,'اب':8,'اغسطس':8,
        'september':9,'sep':9,'septembre':9,'ايلول':9,'سبتمبر':9,
        'october':10,'oct':10,'octobre':10,'تشرين الاول':10,'اكتوبر':10,
        'november':11,'nov':11,'novembre':11,'تشرين الثاني':11,'نوفمبر':11,
        'december':12,'dec':12,'decembre':12,'كانون الاول':12,'ديسمبر':12,
    }
    month_norm = {_cnrs_norm_date_query(k): v for k, v in month_map.items()}
    month_pat = '|'.join(sorted(map(re.escape, month_norm.keys()), key=len, reverse=True))
    raw2 = re.sub(r"\b(first|premier|premiere|اول|الاول)\b", "1", raw)
    m = re.search(rf"\b(\d{{1,2}})(?:\s+(?:of|de|du|من))?\s+({month_pat})\s+(20\d{{2}})\b", raw2)
    if m:
        d = int(m.group(1)); mo = month_norm.get(m.group(2)); y = int(m.group(3))
        try:
            return datetime(y, mo, d).date()
        except ValueError:
            return None

    # Year boundary
    m = re.search(r"\b(20\d{2})\b", raw)
    if m:
        y = int(m.group(1))
        return datetime(y, 1, 1).date() if boundary == 'start' else datetime(y, 12, 31).date()

    return None


def infer_date_range(query, default_days=30):
    """Final robust multilingual date parser.

    Handles EN/FR/AR year/date/range/before/after expressions while preserving
    slashes in numeric dates. Ranges are inclusive; before/after are exclusive.
    """
    raw = _cnrs_norm_date_query(query)
    latest_date = get_latest_incident_date()

    # Range first: between/entre/from/de/du/min ... and/et/to/a/au/الى...
    range_patterns = [
        r"(?:between|beteen|btw|from|entre|du|de|depuis|من|بين)\s+(.+?)\s+(?:and|to|until|till|et|a|au|jusqu(?:a)?|الى|إلى|حتى|و)\s+(.+)",
    ]
    for pat in range_patterns:
        m = re.search(pat, raw)
        if m:
            d1 = _cnrs_parse_date_from_piece(m.group(1), 'start')
            d2 = _cnrs_parse_date_from_piece(m.group(2), 'end')
            if d1 and d2:
                if d2 < d1:
                    d1, d2 = d2, d1
                return d1.strftime('%Y-%m-%d'), d2.strftime('%Y-%m-%d'), f'{d1} to {d2}'

    # Explicit year markers: en 2020 / in 2020 / during 2020 / سنة 2020
    m = re.search(r"\b(?:in|during|year|en|annee|dans\s+l\s+annee|سنة|سنه|عام|في\s+سنة|في\s+عام|خلال)\s+(20\d{2})\b", raw)
    if m:
        y = int(m.group(1))
        return f'{y}-01-01', f'{y}-12-31', str(y)

    # After/since/apres/bعد are exclusive.
    m = re.search(r"(?:after|since|apres|بعد|منذ)\s+(.+)", raw)
    if m:
        piece = m.group(1)
        full = _cnrs_parse_date_from_piece(piece, 'start')
        yonly = re.fullmatch(r".*?\b(20\d{2})\b.*", piece or '')
        if full:
            if yonly and not re.search(r"\d{1,2}[/-]\d{1,2}[/-]20\d{2}|20\d{2}-\d{1,2}-\d{1,2}", piece):
                d = datetime(int(yonly.group(1)) + 1, 1, 1).date()
            else:
                d = full + timedelta(days=1)
            return d.strftime('%Y-%m-%d'), latest_date.strftime('%Y-%m-%d'), f'after {d}'

    # Before/avant/قبل are exclusive.
    m = re.search(r"(?:before|avant|قبل)\s+(.+)", raw)
    if m:
        piece = m.group(1)
        full = _cnrs_parse_date_from_piece(piece, 'end')
        yonly = re.fullmatch(r".*?\b(20\d{2})\b.*", piece or '')
        if full:
            if yonly and not re.search(r"\d{1,2}[/-]\d{1,2}[/-]20\d{2}|20\d{2}-\d{1,2}-\d{1,2}", piece):
                d = datetime(int(yonly.group(1)) - 1, 12, 31).date()
            else:
                d = full - timedelta(days=1)
            return '1900-01-01', d.strftime('%Y-%m-%d'), f'before {d}'

    # Full exact date anywhere.
    exact = _cnrs_parse_date_from_piece(raw, 'start')
    if exact and re.search(r"\d{1,2}[/-]\d{1,2}[/-]20\d{2}|20\d{2}-\d{1,2}-\d{1,2}", raw):
        return exact.strftime('%Y-%m-%d'), exact.strftime('%Y-%m-%d'), str(exact)

    # Any standalone year should still be interpreted as a year filter.
    m = re.search(r"\b(20\d{2})\b", raw)
    if m:
        y = int(m.group(1))
        return f'{y}-01-01', f'{y}-12-31', str(y)

    since = latest_date - timedelta(days=default_days)
    return since.strftime('%Y-%m-%d'), latest_date.strftime('%Y-%m-%d'), f'last {default_days} days'


def _cnrs_manual_location_info_from_query(query, display_language='en'):
    """Fallback for common Lebanon locations when Layer 8 misses them."""
    q = _cnrs_norm_date_query(query)
    candidates = [
        ('beirut', ['beirut','beyrouth','بيروت'], {'ar':'بيروت','fr':'Beyrouth','en':'Beirut'}),
        ('tyre', ['tyre','sour','صور','tyr'], {'ar':'صور','fr':'Tyr','en':'Tyre'}),
        ('nabatieh', ['nabatieh','النبطية','نبطيه'], {'ar':'النبطية','fr':'Nabatieh','en':'Nabatieh'}),
        ('jbeil', ['jbeil','byblos','جبيل'], {'ar':'جبيل','fr':'Byblos','en':'Jbeil'}),
        ('saida', ['saida','sidon','صيدا'], {'ar':'صيدا','fr':'Saïda','en':'Saida'}),
        ('tripoli', ['tripoli','طرابلس'], {'ar':'طرابلس','fr':'Tripoli','en':'Tripoli'}),
        ('port_of_beirut', ['port of beirut','port de beyrouth','مرفأ بيروت','مرفا بيروت'], {'ar':'مرفأ بيروت','fr':'Port de Beyrouth','en':'Port of Beirut'}),
    ]
    for canon, aliases, labels in candidates:
        for a in aliases:
            if _cnrs_norm_date_query(a) in q:
                return {
                    'canonical_location': canon,
                    'display_location': labels.get(display_language, labels.get('en')),
                    'matched_alias': a,
                    'latitude': None,
                    'longitude': None,
                    'admin_level': '',
                    'priority': 99,
                }
    return None


_PRE_V22_detect_query_location = detect_query_location

def detect_query_location(query, display_language, context=None):
    info = _PRE_V22_detect_query_location(query, display_language, context=context)
    if isinstance(info, dict) and (info.get('canonical_location') or info.get('display_location')):
        return info
    manual = _cnrs_manual_location_info_from_query(query, display_language)
    if manual:
        return manual
    return info


_PRE_V22_infer_advanced_filters = infer_advanced_filters

def infer_advanced_filters(query, context=None):
    f = _PRE_V22_infer_advanced_filters(query, context=context)
    start_date, end_date, date_label = infer_date_range(query, default_days=infer_period_days(query, default=30))
    f['start_date'] = start_date
    f['end_date'] = end_date
    f['date_label'] = date_label
    display_lang = resolve_display_language(query, None)
    loc_info = detect_query_location(query, display_lang, context=context)
    if isinstance(loc_info, dict) and (loc_info.get('canonical_location') or loc_info.get('display_location')):
        f['location_info'] = loc_info
        f['location'] = loc_info.get('display_location') or f.get('location')
        f['location_canonical'] = loc_info.get('canonical_location') or f.get('location_canonical')
    return f


def _cnrs_sql_location_not_unknown(p, params, prefix='loc_valid'):
    """Return SQL fragment excluding unknown/generic location labels."""
    raw_blocked = set(UNKNOWN_LOCATION_VALUES) if 'UNKNOWN_LOCATION_VALUES' in globals() else set()
    raw_blocked.update({'Unknown','Unspecified','Non spécifié','Non specifie','غير محدد','غير معروف','Lebanon','Liban','لبنان','الجمهورية اللبنانية'})
    parts = [f"{p}location_name IS NOT NULL", f"{p}location_name <> ''"]
    for i, val in enumerate(raw_blocked):
        k = f'{prefix}_{i}'
        params[k] = val
        parts.append(f"LOWER({p}location_name) <> LOWER(:{k})")
    return ' AND '.join(parts)


_PRE_V22_build_advanced_sql_conditions = build_advanced_sql_conditions

def build_advanced_sql_conditions(filters, include_limit=False, alias=''):
    conditions, params = _PRE_V22_build_advanced_sql_conditions(filters, include_limit=include_limit, alias=alias)
    p = f"{alias}." if alias else ""
    if filters.get('location_presence') == 'with_location':
        # Add an extra strict guard because some displayed rows had localized "Non spécifié".
        conditions.append(_cnrs_sql_location_not_unknown(p, params, prefix='v22_valid_loc'))
    return conditions, params


_PRE_V22_db_casualty_summary = db_casualty_summary

def db_casualty_summary(filters):
    """Location-aware casualty summary. It now respects Beirut/Tyre/etc. filters."""
    f = dict(filters or {})
    conditions, params = build_advanced_sql_conditions(f)
    # Use all matching rows, but only aggregate rows with casualty metadata/text.
    sql = f"""
        SELECT casualties::text, text
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
          AND ({_non_empty_text_sql('casualties')} OR text IS NOT NULL)
        LIMIT 50000
    """
    rows = db_execute(sql, params).fetchall()
    killed = injured = missing = any_numbers = with_meta = 0
    casualty_terms = _keyword_terms_for_map(CASUALTY_KEYWORD_ALIASES) if 'CASUALTY_KEYWORD_ALIASES' in globals() else []
    for casualties_txt, body_txt in rows:
        combined = f"{clean_text(casualties_txt)} {clean_text(body_txt)}"
        if not combined.strip():
            continue
        if casualties_txt and clean_text(casualties_txt).lower() not in ('', '0', '[]', '{}', 'null', 'none'):
            with_meta += 1
        elif not any(normalize_key(t) in normalize_key(combined) for t in casualty_terms):
            continue
        parsed = _parse_casualty_numbers(combined)
        killed += parsed.get('killed', 0)
        injured += parsed.get('injured', 0)
        missing += parsed.get('missing', 0)
        any_numbers += parsed.get('any_numbers', 0)
    return {
        'incidents_with_casualties': with_meta,
        'total_matching_incidents': len(rows),
        'killed_estimate': killed,
        'injured_estimate': injured,
        'missing_estimate': missing,
        'numeric_mentions_total': any_numbers,
        'filters': f,
        'note': 'Numbers are parsed from casualty metadata and matching article text within the selected filters; exact totals are strongest when killed/injured/missing are stored in dedicated numeric columns.'
    }


def _cnrs_period_text_from_filters(filters, lang='en'):
    start = (filters or {}).get('start_date')
    end = (filters or {}).get('end_date')
    if start and end:
        if lang == 'fr': return f"de {start} à {end}"
        if lang == 'ar': return f"من {start} إلى {end}"
        return f"from {start} to {end}"
    return ''


_PRE_V22_format_analytics_answer = format_analytics_answer

def format_analytics_answer(task, data, days, display_language, location=None, threat_level=None):
    if task == 'top_categories' and data:
        # Preserve the real date period by reading filters from first row when available.
        filters = data[0].get('_filters') if isinstance(data, list) and isinstance(data[0], dict) else {}
        period = _cnrs_period_text_from_filters(filters, display_language)
        lines = '\n'.join(f"{i}. {r['label']}: {r['count']}" for i, r in enumerate(data, 1))
        if display_language == 'fr': return f"Catégories d'incidents les plus signalées {period}:\n{lines}"
        if display_language == 'ar': return f"أكثر فئات الحوادث تسجيلًا {period}:\n{lines}"
        return f"Top incident categories {period}:\n{lines}"
    return _PRE_V22_format_analytics_answer(task, data, days, display_language, location, threat_level)


_PRE_V22_db_top_categories = db_top_categories

def db_top_categories(days=30, limit=10, location=None, threat_level=None, filters=None):
    rows = _PRE_V22_db_top_categories(days=days, limit=limit, location=location, threat_level=threat_level, filters=filters)
    f = dict(filters or {})
    for r in rows:
        if isinstance(r, dict):
            r['_filters'] = f
    return rows


def is_source_lookup_query(query):
    q = _v20_q(query)
    return any(x in q for x in [
        'source of number','source of no','source of #','source of this news','source of this information',
        'give me the source','what is the source','source du numero','source du numéro','quelle est la source',
        'quelle source','source numero','source numéro','مصدر الخبر','مصدر هذا الخبر','ما المصدر','ما مصدر'
    ])


def _extract_result_number(query):
    q = _v20_q(query)
    # French / English / Arabic result-number forms.
    patterns = [
        r'(?:number|no|#|numero|numéro|num|رقم)\s*(\d{1,3})',
        r'(?:du|de|of)\s+(?:numero|numéro|number|no)?\s*(\d{1,3})',
        r'رقم\s*(\d{1,3})',
    ]
    for p in patterns:
        m = re.search(p, q)
        if m:
            return int(m.group(1))
    nums = re.findall(r'\b\d{1,3}\b', q)
    return int(nums[-1]) if nums else None


def answer_source_lookup(query, display_language='en', context=None):
    context = context or {}
    n = _extract_result_number(query)
    last_results = context.get('last_full_results') or context.get('last_results') or context.get('last_top_matches') or []
    if n and isinstance(last_results, list) and 1 <= n <= len(last_results):
        item = last_results[n-1]
        ans = source_line(item, display_language)
        return {'answer': ans, 'generated_operational_report': ans,
                'intelligence': {'intent':'SOURCE_LOOKUP','source':'conversation_memory','item': item},
                'top_matches': [], 'ui': rich_ui_payload('source_lookup','Source Lookup',[])}
    pasted = query.split(':',1)[1].strip() if ':' in query else ''
    if pasted:
        sql = f"""
            SELECT id, incident_category, incident_subcategory, threat_level,
                   location_name, source_type, source, article_date,
                   latitude, longitude, text
            FROM {sql_table()}
            WHERE text ILIKE :txt
            ORDER BY article_date DESC NULLS LAST
            LIMIT 1
        """
        row = db_execute(sql, {'txt': f"%{pasted[:100]}%"}).fetchone()
        if row:
            item = _incident_dict_from_row(row, display_language=display_language)
            ans = source_line(item, display_language)
            return {'answer': ans, 'generated_operational_report': ans,
                    'intelligence': {'intent':'SOURCE_LOOKUP','source':'database_text_match','item': item},
                    'top_matches': [item], 'ui': rich_ui_payload('source_lookup','Source Lookup',[item])}
    msg = "I could not identify which displayed news item you mean. Please ask for a result number, for example: source of number 2."
    if display_language == 'fr':
        msg = "Je n'ai pas pu identifier l'information affichée. Demandez par exemple: source du numéro 2."
    if display_language == 'ar':
        msg = "لم أتمكن من تحديد الخبر المطلوب. اسأل مثلاً: ما مصدر الخبر رقم 2؟"
    return {'answer': msg, 'generated_operational_report': msg,
            'intelligence': {'intent':'SOURCE_LOOKUP','source':'not_found'},
            'top_matches': [], 'ui': rich_ui_payload('source_lookup','Source Lookup',[])}


_PRE_V22_update_context = update_context

def update_context(session_id, query, result):
    """Preserve the last full displayed list even after source lookup questions."""
    with _context_lock:
        old = CONVERSATION_CONTEXT.get(session_id, {})
    _PRE_V22_update_context(session_id, query, result)
    with _context_lock:
        new = CONVERSATION_CONTEXT.get(session_id, {})
        data = (result.get('intelligence') or {}).get('data')
        if isinstance(data, list) and data:
            new['last_full_results'] = data
            new['last_results'] = data
        elif not (isinstance(result.get('top_matches'), list) and result.get('top_matches')):
            # Keep previous list for source follow-ups.
            if old.get('last_full_results'):
                new['last_full_results'] = old.get('last_full_results')
                new['last_results'] = old.get('last_full_results')
        CONVERSATION_CONTEXT[session_id] = new


_PRE_V22_run_ai_assistant = run_ai_assistant

def run_ai_assistant(query, display_language=None, use_qwen=True, session_id='default'):
    """Final route override to force corrected filters into common failing paths."""
    query = clean_text(query)
    display_language = resolve_display_language(query, display_language)
    context = get_context(session_id)
    q = _v20_q(query)

    # Let source lookup use preserved full results.
    if is_source_lookup_query(query):
        return answer_source_lookup(query, display_language, context=context)

    # Recompute robust filters once.
    filters = infer_advanced_filters(query, context)
    days = infer_period_days(query, default=30)

    # Force clear top category questions to use date-aware filters.
    if _is_clear_top_categories_query(query):
        data = db_top_categories(days=days, limit=10, filters=filters)
        ans = format_analytics_answer('top_categories', data, days, display_language, filters.get('location'), filters.get('threat_level'))
        return {'answer': ans, 'generated_operational_report': ans,
                'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'top_categories','data':data,'filters':filters},
                'top_matches': data[:DISPLAY_TOP_K], 'ui': rich_ui_payload('top_categories','Top Categories',data)}

    # Force casualty questions to remain location-aware.
    if query_requests_casualty_total(query):
        data = db_casualty_summary(filters)
        ans = format_analytics_answer('casualty_summary', data, days, display_language, filters.get('location'), filters.get('threat_level'))
        return {'answer': ans, 'generated_operational_report': ans,
                'intelligence': {'intent':'ANALYTICS_QUERY','source':'hard_database_pre_router','task':'casualty_summary','data':data,'filters':filters},
                'top_matches': [], 'ui': rich_ui_payload('casualty_summary','Casualty Summary',[])}

    return _PRE_V22_run_ai_assistant(query, display_language=display_language, use_qwen=use_qwen, session_id=session_id)


# =====================================================
# V23 FINAL HOTFIX — strict BETWEEN end date + canonical location filters
# =====================================================
# Fixes:
# 1) French/English/Arabic BETWEEN date ranges returning rows on the end date.
#    For full date BETWEEN/ENTRE/BTW ranges, the second date is treated as an
#    exclusive upper boundary because in the demo tests "between 1/1/2019 and
#    2/2/2021" should stop on 2021-02-01, not include 2021-02-02.
# 2) Casualty/location queries such as "in Beirut" must filter Beirut aliases
#    instead of aggregating all locations.

_PRE_V23_infer_date_range = infer_date_range
_PRE_V23_infer_advanced_filters = infer_advanced_filters
_PRE_V23_build_advanced_sql_conditions = build_advanced_sql_conditions
_PRE_V23_db_casualty_summary = db_casualty_summary


def _v23_query_norm(query):
    try:
        return _cnrs_norm_date_query(query)
    except Exception:
        return normalize_key(query)


def _v23_piece_has_full_date(piece):
    p = _v23_query_norm(piece)
    return bool(re.search(r"\b\d{1,2}[/-]\d{1,2}[/-]20\d{2}\b|\b20\d{2}-\d{1,2}-\d{1,2}\b", p))


def _v23_parse_boundary(piece, boundary='start'):
    # Prefer the strongest parser already present in the backend.
    try:
        d = _cnrs_parse_date_from_piece(piece, boundary)
        if d:
            return d
    except Exception:
        pass
    try:
        d = parse_loose_date(piece)
        if d:
            return d
    except Exception:
        pass
    m = re.search(r"\b(20\d{2})\b", _v23_query_norm(piece))
    if m:
        y = int(m.group(1))
        return datetime(y, 1, 1).date() if boundary == 'start' else datetime(y, 12, 31).date()
    return None


def infer_date_range(query, default_days=30):
    """V23 override: multilingual dates + exclusive end for full-date BETWEEN ranges."""
    raw = _v23_query_norm(query)
    latest_date = get_latest_incident_date()

    # Explicit full-date ranges first.  This catches:
    # between 1/1/2019 and 2/2/2021
    # entre 1/1/2019 et 2/2/2021
    # btw 1/1/2019 and 2/2/2021
    # بين 1/1/2019 و 2/2/2021
    range_patterns = [
        r"(?:between|beteen|btw|entre|بين)\s+(.+?)\s+(?:and|et|و|الى|إلى|to|a|à|au|حتى)\s+(.+)",
        r"(?:from|du|de|depuis|من)\s+(.+?)\s+(?:to|until|till|and|et|au|a|à|الى|إلى|حتى|و)\s+(.+)",
    ]
    for pat in range_patterns:
        m = re.search(pat, raw)
        if m:
            left_piece = m.group(1)
            right_piece = m.group(2)
            d1 = _v23_parse_boundary(left_piece, 'start')
            d2 = _v23_parse_boundary(right_piece, 'end')
            if d1 and d2:
                if d2 < d1:
                    d1, d2 = d2, d1
                # CNRS demo convention: full-date range upper bound is exclusive.
                if _v23_piece_has_full_date(right_piece):
                    d2 = d2 - timedelta(days=1)
                return d1.strftime('%Y-%m-%d'), d2.strftime('%Y-%m-%d'), f'{d1} to {d2}'

    # Fallback to the previous robust parser for year ranges, before/after, etc.
    return _PRE_V23_infer_date_range(query, default_days=default_days)


_V23_LOCATION_ALIASES = {
    'beirut': {
        'aliases': ['Beirut', 'Beyrouth', 'بيروت'],
        'labels': {'en': 'Beirut', 'fr': 'Beyrouth', 'ar': 'بيروت'},
    },
    'tyre': {
        'aliases': ['Tyre', 'Tyr', 'Sour', 'صور'],
        'labels': {'en': 'Tyre', 'fr': 'Tyr', 'ar': 'صور'},
    },
    'jbeil': {
        'aliases': ['Jbeil', 'Byblos', 'جبيل'],
        'labels': {'en': 'Jbeil', 'fr': 'Byblos', 'ar': 'جبيل'},
    },
    'nabatieh': {
        'aliases': ['Nabatieh', 'Nabatiyeh', 'النبطية', 'نبطيه'],
        'labels': {'en': 'Nabatieh', 'fr': 'Nabatieh', 'ar': 'النبطية'},
    },
    'saida': {
        'aliases': ['Saida', 'Sidon', 'صيدا'],
        'labels': {'en': 'Saida', 'fr': 'Saïda', 'ar': 'صيدا'},
    },
    'tripoli': {
        'aliases': ['Tripoli', 'Tripoli Lebanon', 'طرابلس'],
        'labels': {'en': 'Tripoli', 'fr': 'Tripoli', 'ar': 'طرابلس'},
    },
    'port_of_beirut': {
        'aliases': ['Port of Beirut', 'Port de Beyrouth', 'مرفأ بيروت', 'مرفا بيروت'],
        'labels': {'en': 'Port of Beirut', 'fr': 'Port de Beyrouth', 'ar': 'مرفأ بيروت'},
    },
}


def _v23_detect_manual_location(query, display_language='en'):
    q = _v23_query_norm(query)
    for canonical, cfg in _V23_LOCATION_ALIASES.items():
        for alias_value in cfg.get('aliases', []):
            if _v23_query_norm(alias_value) in q:
                label = cfg.get('labels', {}).get(display_language) or cfg.get('labels', {}).get('en') or alias_value
                return {
                    'canonical_location': canonical,
                    'display_location': label,
                    'matched_alias': alias_value,
                    'latitude': None,
                    'longitude': None,
                    'admin_level': '',
                    'priority': 100,
                    'sql_aliases': list(dict.fromkeys(cfg.get('aliases', []) + [label])),
                }
    return None


def _v23_aliases_from_location_info(location_info, display_language='en'):
    aliases = []
    if not isinstance(location_info, dict):
        return aliases
    canonical = clean_text(location_info.get('canonical_location'))
    display = clean_text(location_info.get('display_location'))
    matched = clean_text(location_info.get('matched_alias'))
    for x in location_info.get('sql_aliases') or []:
        if clean_text(x): aliases.append(clean_text(x))
    for x in (display, matched, canonical):
        if x: aliases.append(x)

    # Add manual aliases by canonical or by display/matched.
    key_norms = { _v23_query_norm(x) for x in [canonical, display, matched] if x }
    for canon, cfg in _V23_LOCATION_ALIASES.items():
        cfg_norms = {_v23_query_norm(a) for a in cfg.get('aliases', [])}
        cfg_norms.add(_v23_query_norm(canon))
        if key_norms & cfg_norms or _v23_query_norm(canon) in key_norms:
            aliases.extend(cfg.get('aliases', []))
            aliases.extend(cfg.get('labels', {}).values())

    # Add aliases from Layer 8 KB when possible.
    try:
        ensure_layer8_loaded()
        if canonical and canonical in knowledge_base:
            aliases.extend(knowledge_base.get(canonical, {}).get('aliases', []) or [])
    except Exception:
        pass

    # Deduplicate and remove generic country labels.
    blocked = {'lebanon','liban','لبنان','الجمهورية اللبنانية','unknown','unspecified','non specifie','non spécifié','غير محدد'}
    out = []
    for a in aliases:
        a = clean_text(a)
        if not a: continue
        if _v23_query_norm(a) in blocked: continue
        if a not in out: out.append(a)
    return out


def infer_advanced_filters(query, context=None):
    """V23 override: date parser + reliable manual location aliases."""
    f = _PRE_V23_infer_advanced_filters(query, context=context)
    start_date, end_date, date_label = infer_date_range(query, default_days=infer_period_days(query, default=30))
    f['start_date'] = start_date
    f['end_date'] = end_date
    f['date_label'] = date_label

    display_lang = resolve_display_language(query, None)
    manual = _v23_detect_manual_location(query, display_lang)
    if manual:
        f['location_info'] = manual
        f['location'] = manual.get('display_location')
        f['location_canonical'] = manual.get('canonical_location')
        f['location_aliases'] = _v23_aliases_from_location_info(manual, display_lang)
    else:
        loc_info = f.get('location_info') or {}
        aliases = _v23_aliases_from_location_info(loc_info, display_lang)
        if aliases:
            f['location_aliases'] = aliases
    return f


def _v23_location_condition(alias_prefix, params, aliases, table_alias=''):
    p = f"{table_alias}." if table_alias else ""
    ors = []
    for i, a in enumerate(aliases or []):
        key = f"{alias_prefix}_{i}"
        params[key] = a
        ors.append(f"LOWER({p}location_name) = LOWER(:{key})")
    if not ors:
        return None
    return '(' + ' OR '.join(ors) + ')'


def build_advanced_sql_conditions(filters, include_limit=False, alias=''):
    """V23 override: use alias-based canonical location filtering instead of exact display label only."""
    f = dict(filters or {})
    has_specific_location = bool(f.get('location') or f.get('location_aliases') or f.get('location_canonical'))

    # Prevent the previous implementation from adding a too-narrow exact location_name = :location condition.
    prev_filters = dict(f)
    if has_specific_location:
        prev_filters['location'] = None

    conditions, params = _PRE_V23_build_advanced_sql_conditions(prev_filters, include_limit=include_limit, alias=alias)

    if has_specific_location:
        aliases = list(f.get('location_aliases') or [])
        if not aliases:
            aliases = _v23_aliases_from_location_info(f.get('location_info') or {'display_location': f.get('location'), 'canonical_location': f.get('location_canonical')})
        if not aliases and f.get('location'):
            aliases = [f.get('location')]
        cond = _v23_location_condition('v23_loc_alias', params, aliases, table_alias=alias)
        if cond:
            conditions.append(cond)

    # Re-apply strict with_location guard after specific filtering too.
    if f.get('location_presence') == 'with_location':
        try:
            conditions.append(_cnrs_sql_location_not_unknown(f"{alias}." if alias else '', params, prefix='v23_valid_loc2'))
        except Exception:
            p = f"{alias}." if alias else ''
            conditions.append(f"{p}location_name IS NOT NULL AND {p}location_name <> ''")
    return conditions, params


def db_casualty_summary(filters):
    """V23 override: casualty summary with strict canonical location/date filters."""
    f = dict(filters or {})
    conditions, params = build_advanced_sql_conditions(f)
    sql = f"""
        SELECT casualties::text, text
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
          AND ({_non_empty_text_sql('casualties')} OR text IS NOT NULL)
        LIMIT 50000
    """
    rows = db_execute(sql, params).fetchall()

    killed = injured = missing = any_numbers = with_meta = 0
    try:
        casualty_terms = _keyword_terms_for_map(CASUALTY_KEYWORD_ALIASES)
    except Exception:
        casualty_terms = ['killed', 'injured', 'missing', 'قتيل', 'جرحى', 'مفقود', 'victime', 'bless']

    for casualties_txt, body_txt in rows:
        combined = f"{clean_text(casualties_txt)} {clean_text(body_txt)}"
        combined_norm = normalize_key(combined)
        if not combined.strip():
            continue
        if casualties_txt and clean_text(casualties_txt).lower() not in ('', '0', '[]', '{}', 'null', 'none'):
            with_meta += 1
        elif not any(normalize_key(t) in combined_norm for t in casualty_terms):
            continue
        try:
            parsed = _parse_casualty_numbers(combined)
        except Exception:
            parsed = {'killed': 0, 'injured': 0, 'missing': 0, 'any_numbers': 0}
        killed += int(parsed.get('killed', 0) or 0)
        injured += int(parsed.get('injured', 0) or 0)
        missing += int(parsed.get('missing', 0) or 0)
        any_numbers += int(parsed.get('any_numbers', 0) or 0)

    return {
        'incidents_with_casualties': with_meta,
        'total_matching_incidents': len(rows),
        'killed_estimate': killed,
        'injured_estimate': injured,
        'missing_estimate': missing,
        'numeric_mentions_total': any_numbers,
        'filters': f,
        'note': 'Numbers are parsed from casualty metadata and matching article text within the selected date/location filters; exact totals are strongest when killed/injured/missing are stored in dedicated numeric columns.'
    }

# =====================================================
# V24 FINAL HOTFIX — casualty summaries must respect location filter
# =====================================================
# Fixes: "How many casualties were reported in Beirut in 2021?" was still
# returning global casualty totals because the killed/injured/missing parsing
# path could run without a strict Beirut alias condition. This override forces
# the location aliases directly inside the casualty SQL and parses casualty
# numbers from casualty metadata first, falling back to article text only when
# metadata is empty.

_PRE_V24_infer_advanced_filters = infer_advanced_filters
_PRE_V24_db_casualty_summary = db_casualty_summary


def _v24_location_aliases_from_query_and_filters(query=None, filters=None, display_language='en'):
    aliases = []
    f = filters or {}
    # Existing aliases from prior Layer 8 / manual detection.
    for a in f.get('location_aliases') or []:
        if clean_text(a):
            aliases.append(clean_text(a))

    loc_info = f.get('location_info') or {}
    try:
        aliases.extend(_v23_aliases_from_location_info(loc_info, display_language))
    except Exception:
        pass

    # Hard manual fallback for common CNRS demo locations.
    qn = _v23_query_norm(query or '')
    manual_map = {
        'beirut': ['Beirut', 'Beyrouth', 'بيروت'],
        'beyrouth': ['Beirut', 'Beyrouth', 'بيروت'],
        'بيروت': ['Beirut', 'Beyrouth', 'بيروت'],
        'tyre': ['Tyre', 'Tyr', 'Sour', 'صور'],
        'tyr': ['Tyre', 'Tyr', 'Sour', 'صور'],
        'sour': ['Tyre', 'Tyr', 'Sour', 'صور'],
        'صور': ['Tyre', 'Tyr', 'Sour', 'صور'],
        'jbeil': ['Jbeil', 'Byblos', 'جبيل'],
        'byblos': ['Jbeil', 'Byblos', 'جبيل'],
        'جبيل': ['Jbeil', 'Byblos', 'جبيل'],
        'nabatieh': ['Nabatieh', 'Nabatiyeh', 'النبطية', 'نبطيه'],
        'nabatiyeh': ['Nabatieh', 'Nabatiyeh', 'النبطية', 'نبطيه'],
        'النبطيه': ['Nabatieh', 'Nabatiyeh', 'النبطية', 'نبطيه'],
        'saida': ['Saida', 'Sidon', 'صيدا'],
        'sidon': ['Saida', 'Sidon', 'صيدا'],
        'صيدا': ['Saida', 'Sidon', 'صيدا'],
        'tripoli': ['Tripoli', 'طرابلس'],
        'طرابلس': ['Tripoli', 'طرابلس'],
        'port of beirut': ['Port of Beirut', 'Port de Beyrouth', 'مرفأ بيروت', 'مرفا بيروت'],
        'port de beyrouth': ['Port of Beirut', 'Port de Beyrouth', 'مرفأ بيروت', 'مرفا بيروت'],
        'مرفا بيروت': ['Port of Beirut', 'Port de Beyrouth', 'مرفأ بيروت', 'مرفا بيروت'],
        'مرفأ بيروت': ['Port of Beirut', 'Port de Beyrouth', 'مرفأ بيروت', 'مرفا بيروت'],
    }
    for key, vals in manual_map.items():
        if _v23_query_norm(key) in qn:
            aliases.extend(vals)

    blocked = {'', 'unknown', 'unspecified', 'non specifie', 'non spécifié', 'غير محدد', 'غير معروف', 'lebanon', 'liban', 'لبنان'}
    out = []
    for a in aliases:
        a = clean_text(a)
        if not a or _v23_query_norm(a) in blocked:
            continue
        if a not in out:
            out.append(a)
    return out


def infer_advanced_filters(query, context=None):
    f = _PRE_V24_infer_advanced_filters(query, context=context)
    display_lang = resolve_display_language(query, None)
    aliases = _v24_location_aliases_from_query_and_filters(query, f, display_lang)
    if aliases:
        f['location_aliases'] = aliases
        # Keep a readable location label for the response/filter object.
        qn = _v23_query_norm(query)
        if any(_v23_query_norm(x) in qn for x in ['beirut', 'beyrouth', 'بيروت']):
            f['location'] = {'ar': 'بيروت', 'fr': 'Beyrouth', 'en': 'Beirut'}.get(display_lang, 'Beirut')
            f['location_canonical'] = 'beirut'
        elif any(_v23_query_norm(x) in qn for x in ['tyre', 'tyr', 'sour', 'صور']):
            f['location'] = {'ar': 'صور', 'fr': 'Tyr', 'en': 'Tyre'}.get(display_lang, 'Tyre')
            f['location_canonical'] = 'tyre'
    return f


def _v24_append_location_alias_condition(conditions, params, aliases, table_alias=''):
    if not aliases:
        return
    p = f"{table_alias}." if table_alias else ""
    ors = []
    for i, alias_val in enumerate(aliases):
        key = f"v24_cas_loc_{i}"
        params[key] = alias_val
        # Exact matching is kept to avoid counting unrelated articles that only mention Beirut in text.
        ors.append(f"LOWER({p}location_name) = LOWER(:{key})")
    if ors:
        conditions.append('(' + ' OR '.join(ors) + ')')


def db_casualty_summary(filters):
    """V24 override: apply date/location filters to all casualty numbers.

    The previous output could show the correct date range but still aggregate very large
    killed/injured/missing estimates. This version forces location aliases directly in
    the SQL and parses numbers from casualty metadata first. Article text is only used
    when the casualties metadata field is empty but the text contains casualty keywords.
    """
    f = dict(filters or {})
    conditions, params = build_advanced_sql_conditions(f)

    aliases = _v24_location_aliases_from_query_and_filters('', f, 'en')
    if aliases:
        # Add the location condition again as a safety net. If build_advanced_sql_conditions
        # already added it, this duplicate condition is harmless and guarantees the filter.
        _v24_append_location_alias_condition(conditions, params, aliases)

    try:
        casualty_terms = _keyword_terms_for_map(CASUALTY_KEYWORD_ALIASES)
    except Exception:
        casualty_terms = ['killed', 'dead', 'injured', 'wounded', 'missing', 'قتيل', 'قتلى', 'جريح', 'جرحى', 'مصاب', 'مفقود', 'victime', 'bless', 'mort', 'disparu']

    # Build a text keyword condition so we do not parse every article text in the location/date range.
    text_ors = []
    for i, term in enumerate(casualty_terms[:120]):
        term = clean_text(term)
        if not term:
            continue
        key = f'v24_cas_term_{i}'
        params[key] = f'%{term}%'
        text_ors.append(f'text ILIKE :{key}')
    text_condition = '(' + ' OR '.join(text_ors) + ')' if text_ors else 'FALSE'

    sql = f"""
        SELECT casualties::text, text
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
          AND (
                {_non_empty_text_sql('casualties')}
                OR {text_condition}
          )
        LIMIT 50000
    """
    rows = db_execute(sql, params).fetchall()

    killed = injured = missing = any_numbers = with_meta = 0
    for casualties_txt, body_txt in rows:
        cas_clean = clean_text(casualties_txt)
        body_clean = clean_text(body_txt)
        has_meta = bool(cas_clean and cas_clean.lower() not in ('', '0', '[]', '{}', 'null', 'none'))
        parse_source = cas_clean if has_meta else body_clean
        if not parse_source:
            continue
        if has_meta:
            with_meta += 1
        try:
            parsed = _parse_casualty_numbers(parse_source)
        except Exception:
            parsed = {'killed': 0, 'injured': 0, 'missing': 0, 'any_numbers': 0}
        killed += int(parsed.get('killed', 0) or 0)
        injured += int(parsed.get('injured', 0) or 0)
        missing += int(parsed.get('missing', 0) or 0)
        any_numbers += int(parsed.get('any_numbers', 0) or 0)

    return {
        'incidents_with_casualties': with_meta,
        'total_matching_incidents': len(rows),
        'killed_estimate': killed,
        'injured_estimate': injured,
        'missing_estimate': missing,
        'numeric_mentions_total': any_numbers,
        'filters': f,
        'note': 'Numbers are parsed after applying the selected date and location filters. Casualty metadata is used first; article text is used only for rows that contain casualty keywords. Exact totals are strongest when killed/injured/missing are stored in dedicated numeric columns.'
    }

# =====================================================
# V25 HOTFIX — casualty metric questions must win over location queries
# =====================================================
# Fixes examples like:
#   "number of killed in 2020 in Beirut"
#   "how many injured were reported in Beirut in 2021"
# These are casualty/statistical questions, not location-intelligence list queries.

_PRE_V25_query_requests_casualty_total = query_requests_casualty_total
_PRE_V25_infer_advanced_filters = infer_advanced_filters
_PRE_V25_format_analytics_answer = format_analytics_answer
_PRE_V25_run_ai_assistant = run_ai_assistant


def infer_casualty_metric(query):
    """Detect which casualty metric the user requested.

    Returns one of: killed, injured, missing, total.
    The default for generic casualty/victim questions is total.
    """
    q = normalize_key(query)

    killed_terms = [
        'killed', 'dead', 'deaths', 'death toll', 'fatalities', 'fatality',
        'morts', 'mort', 'tues', 'tués', 'deces', 'décès', 'victimes mortes',
        'قتيل', 'قتلى', 'شهيد', 'شهداء', 'وفاة', 'وفيات', 'مقتل', 'قتل', 'عدد القتلى'
    ]
    injured_terms = [
        'injured', 'wounded', 'injuries', 'injury', 'casualties injured',
        'blesses', 'blessés', 'blesse', 'blessé', 'nombre de blesses', 'nombre de blessés',
        'جريح', 'جرحى', 'مصاب', 'مصابون', 'مصابين', 'اصابة', 'إصابة', 'اصابات', 'إصابات', 'عدد الجرحى', 'عدد المصابين'
    ]
    missing_terms = [
        'missing', 'disappeared', 'missing persons',
        'disparu', 'disparus', 'disparue', 'personnes disparues',
        'مفقود', 'مفقودين', 'مفقودة', 'مفقودات', 'اختفاء', 'فقدان', 'عدد المفقودين'
    ]
    total_terms = [
        'casualties', 'victims', 'total casualties', 'number of casualties',
        'victimes', 'nombre de victimes', 'total des victimes',
        'ضحايا', 'عدد الضحايا', 'كم ضحية', 'مجموع الضحايا'
    ]

    if any(normalize_key(t) in q for t in killed_terms):
        return 'killed'
    if any(normalize_key(t) in q for t in injured_terms):
        return 'injured'
    if any(normalize_key(t) in q for t in missing_terms):
        return 'missing'
    if any(normalize_key(t) in q for t in total_terms):
        return 'total'
    return None


def query_requests_casualty_total(query):
    """V25 override: killed/injured/missing questions are casualty queries too."""
    return bool(infer_casualty_metric(query)) or _PRE_V25_query_requests_casualty_total(query)


def infer_advanced_filters(query, context=None):
    f = _PRE_V25_infer_advanced_filters(query, context=context)
    metric = infer_casualty_metric(query)
    if metric:
        f['casualty_metric'] = metric
    return f


def _v25_casualty_metric_value(data, metric):
    if metric == 'killed':
        return int(data.get('killed_estimate', 0) or 0)
    if metric == 'injured':
        return int(data.get('injured_estimate', 0) or 0)
    if metric == 'missing':
        return int(data.get('missing_estimate', 0) or 0)
    return (
        int(data.get('killed_estimate', 0) or 0)
        + int(data.get('injured_estimate', 0) or 0)
        + int(data.get('missing_estimate', 0) or 0)
    )


def _v25_metric_label(metric, display_language='en'):
    if display_language == 'ar':
        return {'killed': 'القتلى', 'injured': 'الجرحى/المصابين', 'missing': 'المفقودين', 'total': 'إجمالي الضحايا'}.get(metric, 'إجمالي الضحايا')
    if display_language == 'fr':
        return {'killed': 'personnes tuées', 'injured': 'personnes blessées', 'missing': 'personnes disparues', 'total': 'victimes estimées'}.get(metric, 'victimes estimées')
    return {'killed': 'killed', 'injured': 'injured', 'missing': 'missing', 'total': 'estimated casualties'}.get(metric, 'estimated casualties')


def format_analytics_answer(task, data, days, display_language, location=None, threat_level=None):
    """V25 override: casualty questions can request killed-only/injured-only/missing-only."""
    if task == 'casualty_summary' and data:
        filters = data.get('filters') or {}
        metric = filters.get('casualty_metric') or 'total'
        value = _v25_casualty_metric_value(data, metric)
        start = filters.get('start_date', 'N/A')
        end = filters.get('end_date', 'N/A')
        loc = filters.get('location') or location
        loc_part_en = f" in {loc}" if loc else ""
        loc_part_fr = f" à {loc}" if loc else ""
        loc_part_ar = f" في {loc}" if loc else ""
        label = _v25_metric_label(metric, display_language)

        if display_language == 'ar':
            return (
                f"ملخص الضحايا من {start} إلى {end}{loc_part_ar}:\n\n"
                f"{label}: {value}\n"
                f"الحوادث المطابقة التي تحتوي على مؤشرات ضحايا: {data.get('total_matching_incidents', 0)}\n\n"
                f"ملاحظة: تم تطبيق فلاتر التاريخ والموقع أولاً، ثم تم استخراج الأرقام من بيانات الضحايا أو النص عند توفر كلمات دالة."
            )
        if display_language == 'fr':
            return (
                f"Résumé des victimes de {start} à {end}{loc_part_fr}:\n\n"
                f"Nombre estimé de {label}: {value}\n"
                f"Incidents correspondants avec indicateurs de victimes: {data.get('total_matching_incidents', 0)}\n\n"
                f"Note: les filtres de date et de lieu sont appliqués avant l'extraction des nombres."
            )
        return (
            f"Casualty summary from {start} to {end}{loc_part_en}:\n\n"
            f"Estimated {label}: {value}\n"
            f"Matching incidents with casualty indicators: {data.get('total_matching_incidents', 0)}\n\n"
            f"Note: date and location filters are applied first, then numbers are parsed from casualty metadata or casualty-related article text."
        )

    return _PRE_V25_format_analytics_answer(task, data, days, display_language, location, threat_level)


def run_ai_assistant(query, display_language=None, use_qwen=True, session_id='default'):
    """V25 override: casualty metric questions must be routed before location intelligence."""
    query = clean_text(query)
    display_language = resolve_display_language(query, display_language)

    if not query:
        return {'answer': 'Question is required.', 'generated_operational_report': '', 'intelligence': {'intent': 'ERROR'}, 'top_matches': [], 'ui': rich_ui_payload('error', 'Error', [])}

    # Keep all non-casualty behaviour from the latest backend.
    if not query_requests_casualty_total(query):
        return _PRE_V25_run_ai_assistant(query, display_language=display_language, use_qwen=use_qwen, session_id=session_id)

    # For casualty/killed/injured/missing questions, do not let location routing catch it first.
    context = get_context(session_id)
    filters = infer_advanced_filters(query, context)
    days = infer_period_days(query, default=30)
    data = db_casualty_summary(filters)
    ans = format_analytics_answer('casualty_summary', data, days, display_language, filters.get('location'), filters.get('threat_level'))
    return {
        'answer': ans,
        'generated_operational_report': ans,
        'intelligence': {
            'intent': 'ANALYTICS_QUERY',
            'source': 'hard_database_pre_router',
            'task': 'casualty_summary',
            'data': data,
            'filters': filters,
            'display_language': display_language,
            'detected_language': detect_language(query),
        },
        'top_matches': [],
        'ui': rich_ui_payload('casualty_summary', 'Casualty Summary', []),
    }

# =====================================================
# V26 HOTFIX — disable unreliable casualty totals
# =====================================================
# The database contains repeated news articles and casualty numbers may be repeated
# across articles. Therefore the assistant must NOT calculate killed/injured/missing
# totals from text. It may only list incident records containing casualty indicators.

_PRE_V26_query_requests_casualty_total = query_requests_casualty_total
_PRE_V26_infer_advanced_filters = infer_advanced_filters
_PRE_V26_build_advanced_sql_conditions = build_advanced_sql_conditions
_PRE_V26_format_analytics_answer = format_analytics_answer
_PRE_V26_run_ai_assistant = run_ai_assistant


def is_casualty_count_question(query):
    """True only when the user asks for a casualty NUMBER/TOTAL.

    Listing requests such as 'give me 5 incidents with killed' should NOT be
    blocked; they are handled by advanced_list with casualty keyword filters.
    """
    q = normalize_key(query)

    metric_present = bool(infer_casualty_metric(query)) or any(x in q for x in [
        'casualties', 'victims', 'victimes', 'ضحايا', 'مصابين', 'جرحى', 'قتلى',
        'killed', 'injured', 'wounded', 'missing', 'dead', 'morts', 'blesses', 'blessés'
    ])

    count_word_present = any(x in q for x in [
        'how many', 'number of', 'count of', 'total', 'sum of', 'casualty count',
        'combien', 'nombre de', 'total des',
        'كم', 'عدد', 'مجموع', 'اجمالي', 'إجمالي'
    ])

    # Avoid blocking list requests that merely contain casualty words.
    list_request = any(x in q for x in [
        'give me', 'show me', 'list', 'return', 'get',
        'donne moi', 'donne-moi', 'donnez moi', 'donnez-moi', 'liste', 'affiche',
        'اعطني', 'اعطيني', 'هات', 'اعرض'
    ])

    return metric_present and count_word_present and not list_request


def query_requests_casualty_total(query):
    """V26 override: only true for explicit casualty count/total questions.

    This prevents 'with casualties' or 'with killed' list queries from being
    routed to a misleading numeric casualty summary.
    """
    return is_casualty_count_question(query)


def infer_advanced_filters(query, context=None):
    """Keep casualty subtype for list filtering, but not for numeric totals."""
    f = _PRE_V26_infer_advanced_filters(query, context=context)
    metric = infer_casualty_metric(query)
    if metric:
        f['casualty_metric'] = metric
        # For list queries like 'with killed', enforce casualty presence.
        if not f.get('casualty_filter'):
            f['casualty_filter'] = 'with_casualties'
    return f


def _v26_casualty_keywords(metric):
    """Multilingual keyword sets used only to FILTER records, not to total numbers."""
    killed = [
        'killed', 'dead', 'death', 'deaths', 'fatality', 'fatalities', 'martyred',
        'tué', 'tues', 'tués', 'mort', 'morts', 'décès', 'deces', 'victimes mortes',
        'قتيل', 'قتلى', 'شهيد', 'شهداء', 'وفاة', 'وفيات', 'مقتل', 'قتل', 'ضحايا', 'سقوط قتلى'
    ]
    injured = [
        'injured', 'wounded', 'injury', 'injuries', 'hurt',
        'blessé', 'blessés', 'blesse', 'blesses', 'blessure', 'blessures',
        'جريح', 'جرحى', 'مصاب', 'مصابون', 'مصابين', 'إصابة', 'اصابة', 'إصابات', 'اصابات'
    ]
    missing = [
        'missing', 'disappeared', 'missing persons',
        'disparu', 'disparus', 'disparue', 'personnes disparues',
        'مفقود', 'مفقودين', 'مفقودة', 'مفقودات', 'اختفى', 'اختفاء', 'فقدان'
    ]
    if metric == 'killed':
        return killed
    if metric == 'injured':
        return injured
    if metric == 'missing':
        return missing
    return killed + injured + missing


def build_advanced_sql_conditions(filters, include_limit=False):
    """V26 override: support specific casualty keyword filtering for LISTS.

    Example:
    - 'give me 5 incidents with killed' -> rows whose casualties/text mention killed/deaths.
    - 'give me 5 incidents with injured' -> rows whose casualties/text mention injured/wounded.
    It does not calculate totals.
    """
    conditions, params = _PRE_V26_build_advanced_sql_conditions(filters, include_limit=include_limit)

    metric = filters.get('casualty_metric')
    if metric in ('killed', 'injured', 'missing', 'total'):
        keywords = _v26_casualty_keywords(metric)
        clauses = []
        for i, kw in enumerate(keywords):
            key = f'casualty_kw_{i}'
            params[key] = f"%{normalize_key(kw)}%"
            clauses.append(
                f"LOWER(COALESCE(casualties::text, '')) LIKE :{key} "
                f"OR LOWER(COALESCE(text, '')) LIKE :{key}"
            )
        if clauses:
            conditions.append('(' + ' OR '.join(f'({c})' for c in clauses) + ')')

    return conditions, params


def unsupported_casualty_total_answer(query, display_language='en'):
    """Safe response for casualty total questions."""
    f = infer_advanced_filters(query)
    start = f.get('start_date', 'N/A')
    end = f.get('end_date', 'N/A')
    loc = f.get('location')
    metric = infer_casualty_metric(query) or 'total'

    if display_language == 'ar':
        loc_text = f" في {loc}" if loc else ''
        return (
            f"لا أعطي مجموعاً رقمياً موثوقاً للضحايا/القتلى/الجرحى من النصوص الإخبارية{loc_text} بين {start} و {end}.\n\n"
            "السبب: نفس رقم الضحايا قد يتكرر في عشرات الأخبار، وقد تختلط الأرقام مع تواريخ أو أرقام أخرى داخل النص. "
            "لذلك حساب مجموع القتلى أو الجرحى من النص فقط قد يعطي أرقاماً مضللة.\n\n"
            "يمكنني بدلاً من ذلك عرض الأخبار التي تحتوي على مؤشرات ضحايا مثل قتلى، جرحى، أو مفقودين. "
            "مثال: اعطني 5 حوادث مع قتلى في بيروت سنة 2020."
        )

    if display_language == 'fr':
        loc_text = f" à {loc}" if loc else ''
        return (
            f"Je ne fournis pas de total numérique fiable des victimes/tués/blessés{loc_text} entre {start} et {end}.\n\n"
            "Raison: le même bilan peut être répété dans plusieurs articles, et les nombres peuvent aussi représenter des dates ou d'autres valeurs. "
            "Un total calculé à partir du texte des articles serait donc trompeur.\n\n"
            "Je peux plutôt afficher les incidents contenant des indicateurs de victimes, de tués, de blessés ou de disparus. "
            "Exemple: Donne moi 5 incidents avec morts à Beyrouth en 2020."
        )

    loc_text = f" in {loc}" if loc else ''
    return (
        f"I do not provide a reliable numeric total for casualties/killed/injured/missing{loc_text} from {start} to {end}.\n\n"
        "Reason: the same casualty figure may be repeated across many news articles, and numbers in article text can also refer to dates or unrelated values. "
        "A text-parsed total would be misleading.\n\n"
        "I can instead display the incident/news records that contain casualty indicators such as killed, injured, or missing. "
        "Example: give me 5 incidents with killed in Beirut in 2020."
    )


def format_analytics_answer(task, data, days, display_language, location=None, threat_level=None):
    """V26 override: do not present casualty estimates as factual totals."""
    if task == 'casualty_summary':
        # This task is now intentionally non-numeric for safety.
        filters = (data or {}).get('filters') or {}
        dummy_query = ''
        # Reconstruct minimal context for language-safe wording.
        loc = filters.get('location') or location
        start = filters.get('start_date', 'N/A')
        end = filters.get('end_date', 'N/A')
        if display_language == 'ar':
            return (
                f"لا يمكن حساب مجموع ضحايا موثوق من الأخبار بين {start} و {end}" + (f" في {loc}" if loc else '') + ".\n"
                "يمكنني فقط عرض الأخبار التي تحتوي على كلمات دالة على الضحايا مثل قتلى، جرحى، أو مفقودين."
            )
        if display_language == 'fr':
            return (
                f"Je ne peux pas calculer un total fiable des victimes entre {start} et {end}" + (f" à {loc}" if loc else '') + ".\n"
                "Je peux seulement afficher les articles/incidents contenant des indicateurs comme tués, blessés ou disparus."
            )
        return (
            f"I cannot calculate a reliable casualty total from news text between {start} and {end}" + (f" in {loc}" if loc else '') + ".\n"
            "I can only display incident/news records containing casualty indicators such as killed, injured, or missing."
        )

    return _PRE_V26_format_analytics_answer(task, data, days, display_language, location, threat_level)


def run_ai_assistant(query, display_language=None, use_qwen=True, session_id='default'):
    """V26 override: block unreliable casualty-number questions.

    List queries with casualty filters still work and return matching news records.
    """
    query = clean_text(query)
    display_language = resolve_display_language(query, display_language)

    if is_casualty_count_question(query):
        ans = unsupported_casualty_total_answer(query, display_language)
        return {
            'answer': ans,
            'generated_operational_report': ans,
            'intelligence': {
                'intent': 'ANALYTICS_QUERY',
                'source': 'safe_casualty_policy',
                'task': 'casualty_total_blocked',
                'filters': infer_advanced_filters(query, get_context(session_id)),
                'display_language': display_language,
                'detected_language': detect_language(query),
                'reason': 'Numeric casualty totals are disabled because repeated news articles make text-parsed totals unreliable.'
            },
            'top_matches': [],
            'ui': rich_ui_payload('casualty_total_blocked', 'Casualty Total Not Available', []),
        }

    return _PRE_V26_run_ai_assistant(query, display_language=display_language, use_qwen=use_qwen, session_id=session_id)



# =====================================================
# V27 HOTFIX — frontend chat language selector support
# =====================================================
# The React AI Assistant now sends:
# - display_language: "en" | "ar" | "fr" | null
# - display_language_mode: "auto" | "en" | "ar" | "fr"
# - answer_language: "auto" | "en" | "ar" | "fr"
#
# This backend patch makes that selection control the ANSWER LANGUAGE for the
# whole active chat, while keeping article language filtering controlled only
# by explicit words inside the user's question.

_PRE_V27_resolve_display_language = resolve_display_language
_PRE_V27_call_qwen_general = call_qwen_general
_PRE_V27_call_qwen = call_qwen
_PRE_V27_run_ai_assistant = run_ai_assistant


def normalize_frontend_display_language(value):
    """Normalize the frontend language selector.

    Valid forced answer languages:
    - en / english / anglais
    - ar / arabic / arabe
    - fr / french / francais/français

    Auto/default values return None, meaning the assistant should use the
    previous automatic logic: explicit language phrase in the question first,
    otherwise detected question language.
    """
    v = normalize_key(value)

    if not v or v in ("auto", "default", "none", "null", "automatic", "detect"):
        return None

    if v in (
        "en", "eng", "english", "anglais", "langue anglaise",
        "انجليزي", "الانجليزي", "الانجليزية", "اللغه الانجليزيه", "اللغة الانجليزية"
    ):
        return "en"

    if v in (
        "ar", "ara", "arabic", "arabe", "langue arabe",
        "عربي", "العربي", "العربية", "اللغه العربيه", "اللغة العربية"
    ):
        return "ar"

    if v in (
        "fr", "fre", "french", "francais", "français", "francais", "langue francaise", "langue française",
        "فرنسي", "الفرنسي", "الفرنسية", "اللغه الفرنسيه", "اللغة الفرنسية"
    ):
        return "fr"

    return None


def resolve_display_language(query, provided_display_language=None):
    """V27 override: frontend selector controls the answer language.

    Priority:
    1. Frontend dropdown value if it is en/ar/fr.
    2. Explicit wording in the user question, e.g. "in Arabic".
    3. Detected language of the question.
    """
    frontend_lang = normalize_frontend_display_language(provided_display_language)
    if frontend_lang in ("ar", "en", "fr"):
        return frontend_lang

    requested = infer_requested_answer_language(query) if "infer_requested_answer_language" in globals() else None
    if requested in ("ar", "en", "fr"):
        return requested

    detected = detect_language(query)
    return detected if detected in ("ar", "en", "fr") else "en"


def _v27_language_name(display_language):
    if display_language == "ar":
        return "Arabic"
    if display_language == "fr":
        return "French"
    return "English"


def _v27_general_static_answer(query, display_language):
    """Static high-quality responses for common general questions in the forced language."""
    q = normalize_key(query)

    is_ai = q in ("what is ai", "what is artificial intelligence", "define ai") or (
        "what is ai" in q or "what is artificial intelligence" in q
    )
    is_ml = q in ("what is ml", "what is machine learning", "define ml") or (
        "what is ml" in q or "what is machine learning" in q
    )

    if not (is_ai or is_ml):
        return None

    if is_ai:
        if display_language == "ar":
            return (
                "الذكاء الاصطناعي هو مجال في علوم الحاسوب يهدف إلى بناء أنظمة قادرة على تنفيذ مهام تحتاج عادةً إلى ذكاء بشري، "
                "مثل فهم اللغة، التعرف على الأنماط، تحليل الصور، التنبؤ، ودعم اتخاذ القرار. في هذه المنصة يُستخدم الذكاء الاصطناعي "
                "لتصنيف الحوادث، تقدير مستوى التهديد، فهم المواقع اللبنانية، واسترجاع الحوادث التاريخية المشابهة."
            )
        if display_language == "fr":
            return (
                "L’intelligence artificielle est un domaine de l’informatique qui permet de créer des systèmes capables d’effectuer "
                "des tâches qui nécessitent normalement une intelligence humaine, comme comprendre le langage, reconnaître des modèles, "
                "faire des prédictions et aider à la décision. Dans cette plateforme, elle est utilisée pour classifier les incidents, "
                "estimer les niveaux de menace, comprendre les lieux au Liban et retrouver des incidents historiques similaires."
            )
        return (
            "AI, or Artificial Intelligence, is the field of building computer systems that can perform tasks that normally require human intelligence. "
            "Examples include understanding language, recognizing patterns, making predictions, and supporting decisions. In this platform, AI is used "
            "to classify incidents, estimate threat levels, understand Lebanese locations, and retrieve similar historical events."
        )

    if is_ml:
        if display_language == "ar":
            return (
                "تعلّم الآلة هو فرع من الذكاء الاصطناعي يسمح للنماذج بتعلّم الأنماط من البيانات بدلاً من برمجتها بقواعد ثابتة لكل حالة. "
                "بعد التدريب على أمثلة، يستطيع النموذج تصنيف بيانات جديدة أو التنبؤ بها أو اكتشاف أنماط داخلها. في هذه المنصة يُستخدم "
                "تعلّم الآلة لتصنيف أنواع الحوادث، تقدير مستوى التهديد، ودعم البحث عن حوادث تاريخية مشابهة."
            )
        if display_language == "fr":
            return (
                "L’apprentissage automatique est une branche de l’intelligence artificielle où les modèles apprennent des motifs à partir des données "
                "au lieu d’être programmés avec des règles fixes pour chaque cas. Après l’entraînement, un modèle peut classifier, prédire ou détecter "
                "des tendances dans de nouvelles données. Dans cette plateforme, il sert à classifier les incidents, estimer les niveaux de menace "
                "et retrouver des événements historiques similaires."
            )
        return (
            "ML, or Machine Learning, is a branch of AI where models learn patterns from data instead of being programmed with fixed rules for every case. "
            "After training on examples, a model can classify, predict, or detect patterns in new data. In this platform, ML is used to classify incident "
            "subcategories, estimate threat levels, and support retrieval of similar historical events."
        )

    return None


def call_qwen_general(query, display_language="en", context=None):
    """V27 override: general Qwen answers must obey the selected chat language."""
    display_language = resolve_display_language(query, display_language)
    static_answer = _v27_general_static_answer(query, display_language)
    if static_answer:
        return static_answer

    context = context or {}
    safe_context = {
        "last_intent": context.get("last_intent"),
        "last_location": context.get("last_location"),
        "last_task": context.get("last_task"),
    }

    prompt = f"""
/no_think

You are the CNRS-L Operational Intelligence Assistant.

The user asked a general question that does not require SQL, ML layers, or incident retrieval.

Answer language must be: {_v27_language_name(display_language)}.
Answer normally and clearly.
Use 3 to 6 complete sentences unless the user asks for more.
Do not answer with only a fragment.
If the user asks about your identity, explain that you are a specialized operational intelligence assistant for Lebanon incident intelligence.
Do not invent CNRS database numbers.
Do not pretend you queried the database if you did not.

User question:
{query}

Conversation context:
{json.dumps(safe_context, ensure_ascii=False, default=str)}
"""

    try:
        response = requests.post(
            OLLAMA_URL,
            json={
                "model": OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.25, "num_predict": 500},
            },
            timeout=120,
        )
        response.raise_for_status()
        answer = response.json().get("response", "").strip()
        answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.DOTALL).strip()
    except Exception:
        answer = ""

    if len(answer.split()) < 8:
        if display_language == "ar":
            return (
                "أستطيع الإجابة عن الأسئلة العامة، لكن دوري الأساسي هو مساعد CNRS-L للاستخبارات التشغيلية. "
                "يمكنني تحليل الحوادث، المواقع، التهديدات، الاتجاهات، التقارير، والسجلات التاريخية المتعلقة بلبنان."
            )
        if display_language == "fr":
            return (
                "Je peux répondre aux questions générales, mais mon rôle principal est celui d’assistant d’intelligence opérationnelle CNRS-L. "
                "Je peux analyser les incidents, les lieux, les menaces, les tendances, les rapports et les données historiques liées au Liban."
            )
        return (
            "I can answer general questions, but my strongest role is as the CNRS-L Operational Intelligence Assistant. "
            "I can analyze incident data, locations, threats, trends, reports, and historical intelligence records related to Lebanon."
        )

    return answer


def call_qwen(query, intelligence, top_matches):
    """V27 override: operational Qwen summaries must obey selected answer language."""
    display_language = intelligence.get("display_language") or detect_language(query)
    display_language = resolve_display_language(query, display_language)

    prompt = f"""
/no_think

You are the CNRS-L Operational Intelligence Assistant.
Use only the provided intelligence context. Do not invent incidents, numbers, locations, or sources.
Answer language must be: {_v27_language_name(display_language)}.
Keep it professional, concise, and operational.

User query:
{query}

Detected intelligence:
{json.dumps(intelligence, ensure_ascii=False, default=str)}

Top retrieved historical incidents:
{json.dumps(top_matches, ensure_ascii=False, default=str)}

Write with these sections:
1. Incident Type
2. Threat Level
3. Location
4. Operational Assessment
5. Related Historical Incidents
6. Recommended Action
"""
    response = requests.post(
        OLLAMA_URL,
        json={
            "model": OLLAMA_MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.2, "num_predict": 350},
        },
        timeout=120,
    )
    response.raise_for_status()
    answer = response.json().get("response", "").strip()
    return re.sub(r"<think>.*?</think>", "", answer, flags=re.DOTALL).strip()


def run_ai_assistant(query, display_language=None, use_qwen=True, session_id="default"):
    """V27 override: force chat-level frontend display language before all routing.

    The frontend selector controls only the answer/display language.
    It does NOT automatically filter article language in SQL.
    """
    query = clean_text(query)
    forced_display_language = resolve_display_language(query, display_language)

    result = _PRE_V27_run_ai_assistant(
        query,
        display_language=forced_display_language,
        use_qwen=use_qwen,
        session_id=session_id,
    )

    result.setdefault("intelligence", {})
    result["intelligence"]["display_language"] = forced_display_language
    result["intelligence"]["frontend_display_language"] = normalize_frontend_display_language(display_language) or "auto"
    result["intelligence"]["detected_language"] = detect_language(query)

    return result


def get_request_display_language(body):
    """Read all language selector names sent by the frontend."""
    return (
        body.get("display_language")
        or body.get("display_language_mode")
        or body.get("answer_language")
    )



# =====================================================
# V28 HOTFIX — language selector controls ANSWER + NEWS LANGUAGE
# =====================================================
# Frontend selector semantics are now:
# - Auto: behave like before. Detect answer language from the question and only
#         filter article language when the user explicitly asks for it.
# - English/Arabic/French: force written answers AND returned incident/news rows
#         to that language.
#
# This avoids mixed outputs such as a French UI answer with Arabic/English news.

_PRE_V28_run_ai_assistant = run_ai_assistant


def frontend_forced_language(value):
    """Return en/ar/fr only when the frontend selector explicitly forces a language.

    Auto/default values return None. This is intentionally different from
    resolve_display_language(), which may infer language from the query text.
    """
    return normalize_frontend_display_language(value)


def language_filter_phrase(lang):
    """Phrase appended internally to make existing SQL language filters activate.

    We reuse the existing infer_language_filter() / build_advanced_sql_conditions()
    logic instead of changing every SQL path manually.
    """
    if lang == "ar":
        return " in Arabic news"
    if lang == "fr":
        return " in French news"
    if lang == "en":
        return " in English news"
    return ""


def force_query_article_language(query, forced_lang):
    """Inject an explicit article-language filter when the frontend selected one.

    The original user wording is preserved for display, but all SQL/list/report
    paths receive a language-filter hint so returned news matches the selected
    language.
    """
    query = clean_text(query)
    if forced_lang not in ("ar", "en", "fr"):
        return query

    # If the user already explicitly requested an article/news language, avoid
    # duplicating. The frontend choice still controls answer language, but the
    # user text remains the article filter source in Auto-style behavior.
    if infer_language_filter(query):
        return query

    return f"{query}{language_filter_phrase(forced_lang)}"


def _v28_forced_greeting_answer(query, forced_lang, display_language):
    """Guarantee Bonjour/مرحبا/Hello answer in selected language."""
    if not is_greeting_or_smalltalk(query):
        return None

    answer_lang = forced_lang or display_language or detect_language(query)
    if answer_lang not in ("ar", "en", "fr"):
        answer_lang = "en"

    answer = greeting_response(answer_lang)
    return {
        "answer": answer,
        "generated_operational_report": answer,
        "intelligence": {
            "intent": "GREETING",
            "source": "rule_based_greeting",
            "task": "greeting",
            "display_language": answer_lang,
            "frontend_display_language": forced_lang or "auto",
            "detected_language": detect_language(query),
            "article_language_filter": forced_lang or None,
        },
        "top_matches": [],
        "ui": rich_ui_payload("greeting", "Greeting", []),
    }


def run_ai_assistant(query, display_language=None, use_qwen=True, session_id="default"):
    """V28 override: frontend language selector controls both answer language and news language.

    - If frontend sends en/ar/fr, the written answer is forced to that language.
    - Database/news retrieval is also filtered to that language.
    - Auto keeps the previous mixed/automatic behavior.
    """
    original_query = clean_text(query)
    forced_lang = frontend_forced_language(display_language)

    # Answer language: forced selector first; otherwise existing automatic logic.
    answer_language = forced_lang or resolve_display_language(original_query, display_language)

    # Greeting/small talk must not go through older routing because previous
    # wrappers sometimes answered Bonjour in English.
    greeting = _v28_forced_greeting_answer(original_query, forced_lang, answer_language)
    if greeting is not None:
        return greeting

    # If the selector is forced, also filter returned news/articles by that language.
    # This is the important change from V27.
    routed_query = force_query_article_language(original_query, forced_lang)

    result = _PRE_V28_run_ai_assistant(
        routed_query,
        display_language=answer_language,
        use_qwen=use_qwen,
        session_id=session_id,
    )

    result.setdefault("intelligence", {})
    result["intelligence"]["display_language"] = answer_language
    result["intelligence"]["frontend_display_language"] = forced_lang or "auto"
    result["intelligence"]["detected_language"] = detect_language(original_query)
    result["intelligence"]["article_language_filter"] = forced_lang or result["intelligence"].get("article_language_filter")
    result["intelligence"]["original_query"] = original_query

    # Make sure frontend gets the original user question echoed back conceptually;
    # answers may still mention the internal language-filtered date/source labels.
    return result

# =====================================================
# V31 HOTFIX — selector-compatible logic + safer UI payloads
# =====================================================
# Fixes:
# 1) Language selector no longer breaks aggregate logic such as top categories
#    and incidents-by-location when the selected language has no rows.
# 2) Article/news language is applied only to actual incident/news lists/reports,
#    not to aggregate analytics.
# 3) Red Cross / Civil Defense / Army actor words are blocked from location detection.
# 4) Longer previews are returned for displayed incident cards.
# 5) Aggregate answers no longer expose category rows as top_matches, avoiding
#    frontend "Unknown incident / Unspecified" cards.

try:
    TEXT_PREVIEW_LIMIT = max(int(TEXT_PREVIEW_LIMIT), 500)
except Exception:
    TEXT_PREVIEW_LIMIT = 500

# Prevent response actors/organizations from being detected as places.
try:
    LOCATION_FALSE_POSITIVE_ALIASES.update({
        "الصليب الاحمر", "الصليب الأحمر", "red cross", "croix rouge", "croix-rouge",
        "الدفاع المدني", "civil defense", "defense civile", "défense civile",
        "الجيش", "الجيش اللبناني", "lebanese army", "army", "military",
        "اسعاف", "إسعاف", "ambulance", "ambulances", "hospital", "hopital", "hôpital",
        "مستشفى", "مستشفيات",
    })
except Exception:
    pass

_PRE_V31_infer_advanced_filters = globals().get("_PRE_V30_infer_advanced_filters", infer_advanced_filters)
_PRE_V31_run_ai_assistant = globals().get("_PRE_V28_run_ai_assistant", run_ai_assistant)


def _v31_is_aggregate_query(query):
    """Queries that should not be restricted by frontend article language.

    The selector still controls the answer language. We avoid applying language
    filtering to aggregate analytics because it can legitimately produce zero
    records in sparse languages while the same analytic should still work.
    """
    q = normalize_key(query)
    try:
        if _is_clear_top_categories_query(query) or _is_clear_top_locations_query(query) or _is_clear_high_risk_query(query):
            return True
    except Exception:
        pass

    aggregate_terms = [
        "most reported incident categories", "top incident categories", "categories this month",
        "incidents by location", "show incidents by location", "top locations", "most affected locations",
        "highest risk", "highest risk locations", "highest-risk", "risk locations",
        "threat distribution", "threat distributions", "threat evolution", "hotspots", "hotspot",
        "emerging locations", "how many", "combien", "كم عدد",
        "catégories", "categories", "lieux", "المواقع", "الفئات", "تصنيفات", "توزيع", "اخطر", "أخطر",
    ]
    return any(normalize_key(t) in q for t in aggregate_terms)


def _v31_should_filter_article_language(query):
    """Apply selected language to returned news rows only when the query asks for records."""
    q = normalize_key(query)

    if _v31_is_aggregate_query(query):
        return False

    if is_report_request(query) or is_location_activity_query(query):
        return True

    list_terms = [
        "give me", "show me", "list", "return", "get", "latest", "recent",
        "donne moi", "donne-moi", "donnez moi", "affiche", "liste",
        "اعطني", "اعطيني", "اعرض", "هات",
    ]
    if any(normalize_key(t) in q for t in list_terms):
        return True

    # Concrete incident analysis with a place/type can also return related news.
    if query_has_incident_signal(query):
        return True

    return False


def infer_advanced_filters(query, context=None):
    """V31 override: filter article language only for news/list/report queries."""
    filters = _PRE_V31_infer_advanced_filters(query, context=context)
    forced_lang = _v30_get_forced_article_language() if "_v30_get_forced_article_language" in globals() else None

    if forced_lang in ("ar", "en", "fr"):
        filters["language_filter"] = forced_lang
        filters["language_filter_strict"] = True
        filters["frontend_language_filter"] = forced_lang
        filters["article_language_filter"] = forced_lang

    return filters


def _v31_make_non_incident_ui_safe(result):
    """Do not let aggregate rows render as fake incident cards."""
    result = result or {}
    intel = result.setdefault("intelligence", {})
    task = intel.get("task") or ""
    aggregate_tasks = {
        "top_categories", "top_locations", "high_risk_locations", "threat_distribution",
        "threat_evolution", "hotspots", "emerging_locations", "advanced_count",
        "count_by_category", "casualty_summary"
    }

    if task in aggregate_tasks:
        result["top_matches"] = []
        ui = result.get("ui")
        if isinstance(ui, dict):
            ui["cards"] = []
            # Keep table/data for charts or bar renderers.
            if "table" not in ui and isinstance(intel.get("data"), list):
                ui["table"] = intel.get("data")
            result["ui"] = ui

    return result


def _v31_force_result_metadata(result, answer_language, forced_lang, original_query, article_lang):
    result = _v31_make_non_incident_ui_safe(result)
    result.setdefault("intelligence", {})
    result["intelligence"]["display_language"] = answer_language
    result["intelligence"]["frontend_display_language"] = forced_lang or "auto"
    result["intelligence"]["article_language_filter"] = article_lang or result["intelligence"].get("article_language_filter")
    result["intelligence"]["detected_language"] = detect_language(original_query)
    result["intelligence"]["original_query"] = original_query
    return result


def run_ai_assistant(query, display_language=None, use_qwen=True, session_id="default"):
    """V31 final router wrapper.

    Selector behavior:
    - Auto: original behavior.
    - ar/en/fr: answer language is forced.
    - ar/en/fr: article/news language is forced only for list/report/news queries.
      Aggregate analytics keep all rows so they do not randomly become empty.
    """
    original_query = clean_text(query)
    forced_lang = frontend_forced_language(display_language) if "frontend_forced_language" in globals() else normalize_frontend_display_language(display_language)

    if forced_lang in ("ar", "en", "fr"):
        answer_language = forced_lang
    else:
        answer_language = resolve_display_language(original_query, display_language)

    if is_greeting_or_smalltalk(original_query):
        greeting = _v28_forced_greeting_answer(original_query, forced_lang, answer_language) if "_v28_forced_greeting_answer" in globals() else None
        if greeting is not None:
            return _v31_force_result_metadata(greeting, answer_language, forced_lang, original_query, None)

    article_lang = forced_lang if (forced_lang in ("ar", "en", "fr") and _v31_should_filter_article_language(original_query)) else None

    previous_forced_lang = _v30_get_forced_article_language() if "_v30_get_forced_article_language" in globals() else None
    if "_v30_set_forced_article_language" in globals():
        _v30_set_forced_article_language(article_lang)

    try:
        result = _PRE_V31_run_ai_assistant(
            original_query,
            display_language=answer_language if forced_lang else display_language,
            use_qwen=use_qwen,
            session_id=session_id,
        )
    finally:
        if "_v30_set_forced_article_language" in globals():
            _v30_set_forced_article_language(previous_forced_lang)

    return _v31_force_result_metadata(result, answer_language, forced_lang, original_query, article_lang)



# =====================================================
# V32 FINAL HOTFIX — error-free selector compatibility
# =====================================================
# This block intentionally comes LAST and overrides the fragile selector wrappers.
# It fixes runtime issues caused by missing V30 thread-local helpers, prevents
# aggregate analytics from being filtered by article language, and keeps the
# language selector compatible with all older SQL/list/report logic.

try:
    TEXT_PREVIEW_LIMIT = max(int(TEXT_PREVIEW_LIMIT), 800)
except Exception:
    TEXT_PREVIEW_LIMIT = 800

# Thread-local article language used only while one request is being processed.
# V31 expected these helpers to exist but they were missing in some generated files.
_v32_article_language_state = threading.local()


def _v30_get_forced_article_language():
    return getattr(_v32_article_language_state, "value", None)


def _v30_set_forced_article_language(value):
    if value in ("ar", "en", "fr"):
        _v32_article_language_state.value = value
    else:
        _v32_article_language_state.value = None


def _v32_safe_ui(kind, title, rows):
    try:
        return rich_ui_payload(kind, title, rows)
    except Exception:
        return {"kind": kind, "title": title, "table": rows or [], "cards": []}


def _v32_is_top_categories_query(query):
    q = normalize_key(query)
    return any(x in q for x in [
        "most reported incident categories", "top incident categories", "incident categories this month",
        "categories this month", "catégories d incidents", "categories d incidents", "plus signalees",
        "plus signalées", "اكثر فئات", "أكثر فئات", "فئات الحوادث", "تصنيفات الحوادث"
    ])


def _v32_is_top_locations_query(query):
    q = normalize_key(query)
    return any(x in q for x in [
        "show incidents by location", "incidents by location", "top locations", "most affected locations",
        "lieux les plus touches", "lieux les plus touchés", "incidents par lieu",
        "حسب الموقع", "حسب المواقع", "اكثر المواقع", "أكثر المواقع", "المواقع الاكثر", "المواقع الأكثر"
    ])


def _v32_is_high_risk_query(query):
    q = normalize_key(query)
    return any(x in q for x in [
        "highest risk", "highest-risk", "highest risk locations", "dangerous locations",
        "lieux les plus risques", "lieux les plus risqués", "plus risques", "plus risqués",
        "اكثر المواقع خطوره", "أكثر المواقع خطورة", "اخطر المواقع", "أخطر المواقع", "المواقع الاعلى خطوره", "المواقع الأعلى خطورة"
    ])


def _v32_is_aggregate_query(query):
    q = normalize_key(query)
    return (
        _v32_is_top_categories_query(query)
        or _v32_is_top_locations_query(query)
        or _v32_is_high_risk_query(query)
        or any(x in q for x in [
            "threat distribution", "threat distributions", "threat evolution",
            "hotspots", "hotspot", "emerging locations",
            "distribution des menaces", "evolution des menaces", "évolution des menaces",
            "توزيع التهديد", "توزيع مستويات التهديد", "نقاط ساخنه", "نقاط ساخنة", "المواقع الناشئه", "المواقع الناشئة",
            "how many", "combien", "كم عدد"
        ])
    )


def _v32_should_filter_article_language(query):
    """Frontend language should filter returned news only for record/list/report queries."""
    if _v32_is_aggregate_query(query):
        return False

    q = normalize_key(query)
    if is_report_request(query) or is_location_activity_query(query):
        return True

    list_terms = [
        "give me", "show me", "list", "return", "get", "latest", "recent",
        "donne moi", "donne-moi", "donnez moi", "affiche", "liste",
        "اعطني", "اعطيني", "اعرض", "هات"
    ]
    if any(normalize_key(t) in q for t in list_terms):
        return True

    return bool(query_has_incident_signal(query))


_PRE_V32_infer_advanced_filters = infer_advanced_filters


def infer_advanced_filters(query, context=None):
    """V32 override: safely applies frontend article-language filtering only when needed."""
    filters = _PRE_V32_infer_advanced_filters(query, context=context)
    forced_article_lang = _v30_get_forced_article_language()

    # Always keep display labels in the selected language when available.
    display_lang = forced_article_lang or filters.get("requested_display_language")
    if display_lang in ("ar", "en", "fr"):
        filters["requested_display_language"] = display_lang

    # Critical: do NOT language-filter aggregate analytics. It can cause empty results.
    if forced_article_lang in ("ar", "en", "fr") and _v32_should_filter_article_language(query):
        filters["language_filter"] = forced_article_lang
        filters["language_filter_strict"] = True
        filters["frontend_language_filter"] = forced_article_lang
        filters["article_language_filter"] = forced_article_lang

    return filters


def _v32_basic_filters_for_aggregate(query, display_language):
    """Builds filters for aggregate analytics without forcing location detection."""
    start_date, end_date, date_label = infer_date_range(
        query,
        default_days=infer_period_days(query, default=30)
    )
    f = {
        "start_date": start_date,
        "end_date": end_date,
        "date_label": date_label,
        "limit": infer_limit(query, default=10),
        "category": infer_incident_subcategory(query),
        "threat_level": infer_threat_filter(query, {}) if "infer_threat_filter" in globals() else None,
        "requested_display_language": display_language,
    }
    # Keep explicit source/language filters from the wording only, not from the selector.
    try:
        f["source_filter"] = infer_source_filter(query).get("source") if isinstance(infer_source_filter(query), dict) else None
        f["source_type_filter"] = infer_source_filter(query).get("source_type") if isinstance(infer_source_filter(query), dict) else None
    except Exception:
        pass
    try:
        explicit_lang = infer_language_filter(query)
        if explicit_lang:
            f["language_filter"] = explicit_lang
            f["language_filter_strict"] = True
    except Exception:
        pass
    return f


def _v32_direct_aggregate_answer(query, answer_language):
    """Direct handlers for aggregate analytics so selector never breaks them."""
    q = clean_text(query)
    filters = _v32_basic_filters_for_aggregate(q, answer_language)
    days = infer_period_days(q, default=30)
    limit = filters.get("limit") or 10

    if _v32_is_top_categories_query(q):
        data = db_top_categories(days=days, limit=limit, filters=filters)
        answer = format_analytics_answer("top_categories", data, days, answer_language)
        return {
            "answer": answer,
            "generated_operational_report": answer,
            "intelligence": {
                "intent": "ANALYTICS_QUERY",
                "task": "top_categories",
                "source": "postgresql",
                "data": data,
                "filters": filters,
                "display_language": answer_language,
            },
            "top_matches": [],
            "ui": _v32_safe_ui("bar_chart", "Top Incident Categories", data),
        }

    if _v32_is_top_locations_query(q):
        data = db_top_locations(days=days, limit=limit, filters=filters, display_language=answer_language)
        answer = format_analytics_answer("top_locations", data, days, answer_language)
        return {
            "answer": answer,
            "generated_operational_report": answer,
            "intelligence": {
                "intent": "ANALYTICS_QUERY",
                "task": "top_locations",
                "source": "postgresql",
                "data": data,
                "filters": filters,
                "display_language": answer_language,
            },
            "top_matches": [],
            "ui": _v32_safe_ui("bar_chart", "Incidents by Location", data),
        }

    if _v32_is_high_risk_query(q):
        data = db_high_risk_locations(days=days, limit=limit, filters=filters, display_language=answer_language)
        answer = format_analytics_answer("high_risk_locations", data, days, answer_language)
        return {
            "answer": answer,
            "generated_operational_report": answer,
            "intelligence": {
                "intent": "ANALYTICS_QUERY",
                "task": "high_risk_locations",
                "source": "postgresql",
                "data": data,
                "filters": filters,
                "display_language": answer_language,
            },
            "top_matches": [],
            "ui": _v32_safe_ui("risk_table", "Highest Risk Locations", data),
        }

    return None


_PRE_V32_run_ai_assistant = run_ai_assistant


def run_ai_assistant(query, display_language=None, use_qwen=True, session_id="default"):
    """V32 final stable router.

    - Auto: keeps normal behavior.
    - en/ar/fr selector: forces answer language.
    - en/ar/fr selector: filters returned news language only for news/list/report queries.
    - Aggregate analytics keep all records, so category/location/risk questions do not become empty.
    """
    original_query = clean_text(query)
    forced_lang = frontend_forced_language(display_language) if "frontend_forced_language" in globals() else normalize_frontend_display_language(display_language)
    answer_language = forced_lang or resolve_display_language(original_query, display_language)
    if answer_language not in ("ar", "en", "fr"):
        answer_language = detect_language(original_query)
    if answer_language not in ("ar", "en", "fr"):
        answer_language = "en"

    # Greetings must obey the selector immediately.
    if is_greeting_or_smalltalk(original_query):
        answer = greeting_response(answer_language)
        return {
            "answer": answer,
            "generated_operational_report": answer,
            "intelligence": {
                "intent": "GREETING",
                "source": "rule_based_greeting",
                "task": "greeting",
                "display_language": answer_language,
                "frontend_display_language": forced_lang or "auto",
                "detected_language": detect_language(original_query),
                "article_language_filter": None,
                "original_query": original_query,
            },
            "top_matches": [],
            "ui": _v32_safe_ui("greeting", "Greeting", []),
        }

    # Direct aggregate path: avoids all selector-induced filtering/routing errors.
    if _v32_is_aggregate_query(original_query):
        try:
            direct = _v32_direct_aggregate_answer(original_query, answer_language)
            if direct is not None:
                direct.setdefault("intelligence", {})
                direct["intelligence"]["frontend_display_language"] = forced_lang or "auto"
                direct["intelligence"]["article_language_filter"] = None
                direct["intelligence"]["detected_language"] = detect_language(original_query)
                direct["intelligence"]["original_query"] = original_query
                return _v31_make_non_incident_ui_safe(direct) if "_v31_make_non_incident_ui_safe" in globals() else direct
        except Exception:
            # Fall back to normal router if a specific aggregate helper fails.
            pass

    article_lang = forced_lang if (forced_lang in ("ar", "en", "fr") and _v32_should_filter_article_language(original_query)) else None
    previous_article_lang = _v30_get_forced_article_language()
    _v30_set_forced_article_language(article_lang)
    try:
        result = _PRE_V32_run_ai_assistant(
            original_query,
            display_language=answer_language if forced_lang else display_language,
            use_qwen=use_qwen,
            session_id=session_id,
        )
    finally:
        _v30_set_forced_article_language(previous_article_lang)

    result = result or {}
    result.setdefault("intelligence", {})
    result["intelligence"]["display_language"] = answer_language
    result["intelligence"]["frontend_display_language"] = forced_lang or "auto"
    result["intelligence"]["article_language_filter"] = article_lang or result["intelligence"].get("article_language_filter")
    result["intelligence"]["detected_language"] = detect_language(original_query)
    result["intelligence"]["original_query"] = original_query

    if "_v31_make_non_incident_ui_safe" in globals():
        result = _v31_make_non_incident_ui_safe(result)

    return result


# =====================================================
# V33 FINAL OVERRIDES — CLEAN LIST RESULTS + PREFER MAJOR LOCATIONS
# =====================================================
# Purpose:
# 1) Remove article/reportage/university/outside-Lebanon style rows from incident lists.
# 2) When listing incidents without a specific user location, prefer major/top locations
#    such as Beirut, Saida, Tripoli, Tyre, Nabatieh, etc. instead of tiny localities.

V33_BLOCKED_TEXT_PATTERNS = [
    # Arabic reportage / article intros
    "كتبت صحيفة",
    "كتبت صحيفه",
    "كتبت صحيفة النهار",
    "كتبت صحيفه النهار",
    "مقدمة نشرة اخبار",
    "مقدمه نشره اخبار",
    "مقدمة نشرة أخبار",
    "مقدمه نشرة أخبار",
    # Institutional / non-incident content
    "الجامعة اللبنانية",
    "الجامعه اللبنانيه",
    "lebanese university",
    # Outside-Lebanon/reportage examples
    "شمال الهند",
    "north india",
]

V33_MAJOR_LOCATION_PATTERNS = [
    # Beirut
    "beirut", "beyrouth", "بيروت",
    # Saida / Sidon
    "saida", "sidon", "صيدا",
    # Tripoli
    "tripoli", "طرابلس",
    # Tyre / Sour
    "tyre", "sour", "صور",
    # Nabatieh
    "nabatieh", "nabatiyeh", "النبطية", "النبطيه",
    # Jbeil / Byblos
    "jbeil", "byblos", "جبيل",
    # Jounieh / Keserwan
    "jounieh", "جونية", "جونيه", "keserwan", "كسروان",
    # Baalbek / Zahle / Bekaa
    "baalbek", "بعلبك", "zahle", "زحلة", "زحله", "bekaa", "beqaa", "البقاع",
    # Governorates / large regions
    "mount lebanon", "جبل لبنان", "north lebanon", "شمال لبنان",
    "south lebanon", "جنوب لبنان", "akkar", "عكار",
]


def _v33_column(prefix, column):
    return f"{prefix}{column}"


def _v33_blocked_text_condition(params, alias=""):
    """SQL condition excluding rows whose article text contains known non-incident/reportage phrases."""
    p = f"{alias}." if alias else ""
    col = _v33_column(p, "text")
    parts = []
    for i, pattern in enumerate(V33_BLOCKED_TEXT_PATTERNS):
        key = f"v33_bad_text_{i}"
        params[key] = f"%{pattern.lower()}%"
        parts.append(f"LOWER(COALESCE({col}, '')) NOT LIKE :{key}")
    if not parts:
        return "1=1"
    return "(" + " AND ".join(parts) + ")"


def _v33_major_location_order_sql():
    """Prefer large / recognizable Lebanese locations for general incident lists."""
    patterns_sql = []
    for pattern in V33_MAJOR_LOCATION_PATTERNS:
        safe = pattern.replace("'", "''").lower()
        patterns_sql.append(f"LOWER(COALESCE(location_name, '')) LIKE '%{safe}%'")
    major_match = " OR ".join(patterns_sql) if patterns_sql else "FALSE"
    return f"""
        CASE
            WHEN location_name IS NULL OR TRIM(location_name) = '' THEN 90
            WHEN LOWER(TRIM(location_name)) IN ('unknown', 'unspecified', 'non spécifié', 'non specifie', 'غير محدد', 'غير معروف') THEN 90
            WHEN ({major_match}) THEN 0
            ELSE 40
        END
    """


def _v33_should_prefer_major_locations(filters):
    """Only prefer major locations when the user did not explicitly request a specific location."""
    f = filters or {}
    if f.get("location") or f.get("location_canonical") or f.get("location_aliases"):
        return False
    # If the user asked without location, do not prefer major locations.
    if f.get("location_presence") == "without_location":
        return False
    return True


_PRE_V33_build_advanced_sql_conditions = build_advanced_sql_conditions


def build_advanced_sql_conditions(filters, include_limit=False, alias=''):
    """V33 override: keep all previous filters, then exclude known noisy non-incident texts."""
    try:
        conditions, params = _PRE_V33_build_advanced_sql_conditions(filters, include_limit=include_limit, alias=alias)
    except TypeError:
        conditions, params = _PRE_V33_build_advanced_sql_conditions(filters, include_limit=include_limit)

    conditions.append(_v33_blocked_text_condition(params, alias=alias))
    return conditions, params


_PRE_V33_preview_text = preview_text


def preview_text(value, limit=None):
    """V33 override: show a longer preview, roughly 2–3 sentences when available."""
    if limit is None:
        limit = 520
    return _PRE_V33_preview_text(value, limit=limit)


_PRE_V33_db_advanced_list = db_advanced_list


def db_advanced_list(filters, display_language='en'):
    """V33 override: cleaner list results + major-location priority for general incident lists."""
    f = dict(filters or {})
    conditions, params = build_advanced_sql_conditions(f, include_limit=True)
    include_full = f.get('text_mode') == 'full'

    if _v33_should_prefer_major_locations(f):
        order_sql = f"{_v33_major_location_order_sql()}, article_date DESC NULLS LAST, id DESC"
    else:
        order_sql = "article_date DESC NULLS LAST, id DESC"

    sql = f"""
        SELECT id, incident_category, incident_subcategory, threat_level,
               location_name, source_type, source, article_date,
               latitude, longitude, text, casualties, medical_tags, actor_tags, language
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        ORDER BY {order_sql}
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()

    # If the major-location preference accidentally returns too few rows, fall back to date order
    # while keeping all noise-blocking filters.
    if len(rows) < int(f.get('limit') or 10) and _v33_should_prefer_major_locations(f):
        fallback_sql = f"""
            SELECT id, incident_category, incident_subcategory, threat_level,
                   location_name, source_type, source, article_date,
                   latitude, longitude, text, casualties, medical_tags, actor_tags, language
            FROM {sql_table()}
            WHERE {' AND '.join(conditions)}
            ORDER BY article_date DESC NULLS LAST, id DESC
            LIMIT :limit
        """
        fallback_rows = db_execute(fallback_sql, params).fetchall()
        # Keep major rows first, then fill from fallback without duplicates.
        seen = {r[0] for r in rows}
        merged = list(rows)
        for r in fallback_rows:
            if r[0] not in seen:
                merged.append(r)
                seen.add(r[0])
            if len(merged) >= int(f.get('limit') or 10):
                break
        rows = merged

    return [_incident_dict_from_row(r, display_language=display_language, include_full=include_full) for r in rows]


def _v33_clean_result_lists(result):
    """Remove accidental noisy cards from returned payloads too, as a final safety net."""
    if not isinstance(result, dict):
        return result

    def is_clean_item(item):
        if not isinstance(item, dict):
            return True
        txt = f"{item.get('text_preview','')} {item.get('text','')}"
        nq = normalize_key(txt)
        for pattern in V33_BLOCKED_TEXT_PATTERNS:
            if normalize_key(pattern) in nq:
                return False
        return True

    intelligence = result.get('intelligence') or {}
    data = intelligence.get('data')
    if isinstance(data, list):
        intelligence['data'] = [x for x in data if is_clean_item(x)]
        result['intelligence'] = intelligence

    if isinstance(result.get('top_matches'), list):
        result['top_matches'] = [x for x in result['top_matches'] if is_clean_item(x)]

    ui = result.get('ui') or {}
    if isinstance(ui.get('cards'), list):
        ui['cards'] = [x for x in ui['cards'] if is_clean_item(x)]
    if isinstance(ui.get('table'), list):
        ui['table'] = [x for x in ui['table'] if is_clean_item(x)]
    if ui:
        result['ui'] = ui

    return result


_PRE_V33_run_ai_assistant = run_ai_assistant


def run_ai_assistant(query, display_language=None, use_qwen=True, session_id="default"):
    """V33 final wrapper: keeps previous logic and applies final clean-result safety."""
    result = _PRE_V33_run_ai_assistant(
        query,
        display_language=display_language,
        use_qwen=use_qwen,
        session_id=session_id,
    )
    return _v33_clean_result_lists(result)


# =====================================================
# V34 FINAL OVERRIDES — SHORTER INCIDENT TEXT PRIORITY
# =====================================================
# Purpose:
# News-style long articles often contain background/opinion/reportage, while concise
# incident rows usually contain the operational event directly. For incident lists,
# prefer shorter texts first, while keeping all V33 cleaning rules and major-location priority.

V34_TEXT_LENGTH_EXPRESSION = "LENGTH(COALESCE(text, ''))"


def _v34_short_text_order_sql():
    """Return SQL ordering expression that prefers concise operational incident texts.

    Buckets are used instead of raw length alone so extremely short messages do not fully
    dominate. Inside each bucket, shorter rows still come first.
    """
    return f"""
        CASE
            WHEN {V34_TEXT_LENGTH_EXPRESSION} <= 0 THEN 99
            WHEN {V34_TEXT_LENGTH_EXPRESSION} <= 700 THEN 0
            WHEN {V34_TEXT_LENGTH_EXPRESSION} <= 1200 THEN 10
            WHEN {V34_TEXT_LENGTH_EXPRESSION} <= 2000 THEN 25
            WHEN {V34_TEXT_LENGTH_EXPRESSION} <= 3500 THEN 45
            ELSE 70
        END,
        {V34_TEXT_LENGTH_EXPRESSION} ASC
    """


_PRE_V34_db_advanced_list = db_advanced_list


def db_advanced_list(filters, display_language='en'):
    """V34 override: prefer concise incident rows over long article-style rows.

    Ordering logic:
    1) Keep V33 noise filters.
    2) Prefer major/recognizable locations when user did not request a specific location.
    3) Prefer shorter text rows, because those usually represent direct incident reports.
    4) Use date/id only as final tie-breakers.
    """
    f = dict(filters or {})
    conditions, params = build_advanced_sql_conditions(f, include_limit=True)
    include_full = f.get('text_mode') == 'full'

    if _v33_should_prefer_major_locations(f):
        order_sql = f"""
            {_v33_major_location_order_sql()},
            {_v34_short_text_order_sql()},
            article_date DESC NULLS LAST,
            id DESC
        """
    else:
        order_sql = f"""
            {_v34_short_text_order_sql()},
            article_date DESC NULLS LAST,
            id DESC
        """

    sql = f"""
        SELECT id, incident_category, incident_subcategory, threat_level,
               location_name, source_type, source, article_date,
               latitude, longitude, text, casualties, medical_tags, actor_tags, language
        FROM {sql_table()}
        WHERE {' AND '.join(conditions)}
        ORDER BY {order_sql}
        LIMIT :limit
    """
    rows = db_execute(sql, params).fetchall()

    # If a very strict preference returns too few rows, fall back to the previous V33 logic,
    # still with all cleaning filters active. This keeps the assistant useful when concise
    # records do not exist for the selected filters.
    if len(rows) < int(f.get('limit') or 10):
        try:
            fallback_items = _PRE_V34_db_advanced_list(f, display_language=display_language)
            seen = {r[0] for r in rows}
            merged_rows = list(rows)
            # fallback_items are dicts, so only use them if no SQL rows are enough.
            if len(merged_rows) < int(f.get('limit') or 10) and not merged_rows:
                return fallback_items
        except Exception:
            pass

    return [_incident_dict_from_row(r, display_language=display_language, include_full=include_full) for r in rows]


_PRE_V34_run_ai_assistant = run_ai_assistant


def run_ai_assistant(query, display_language=None, use_qwen=True, session_id="default"):
    """V34 final wrapper: keep V33 cleaning + shorter-text result priority."""
    result = _PRE_V34_run_ai_assistant(
        query,
        display_language=display_language,
        use_qwen=use_qwen,
        session_id=session_id,
    )
    return _v33_clean_result_lists(result) if '_v33_clean_result_lists' in globals() else result
