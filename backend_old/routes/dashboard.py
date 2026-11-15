from flask import Blueprint, jsonify, request, Response
from sqlalchemy import text
from config import db

from datetime import timedelta
from collections import defaultdict, Counter
import os
import re
import json
import math
import pickle


from pathlib import Path


def json_safe(value):
    """Convert Path objects and nested structures into JSON-safe values."""
    from pathlib import Path as _Path

    if isinstance(value, _Path):
        return str(value)

    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}

    if isinstance(value, list):
        return [json_safe(v) for v in value]

    if isinstance(value, tuple):
        return [json_safe(v) for v in value]

    if isinstance(value, set):
        return [json_safe(v) for v in value]

    return value

# ==========================================================
# BLUEPRINT
# ==========================================================

dashboard_bp = Blueprint("dashboard", __name__)

TABLE = "unified_incidents_dataset"
LAYER9_TABLE = "layer9_event_summaries"


# ==========================================================
# AI ASSISTANT REUSE
# ==========================================================

try:
    from routes.aiassistant import run_ai_assistant
except Exception:
    run_ai_assistant = None


# ==========================================================
# LAYER 8 CONFIG
# ==========================================================

LAYER8_EXPLICIT_PATH = (
    Path(os.getenv("RUNTIME_DATA_ROOT", "/app/data"))
    / "FYP-Operational-Intelligence"
    / "layer8"
    / "geojson_knowledge_base_v2.pkl"
)

CURRENT_FILE_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.abspath(os.path.join(CURRENT_FILE_DIR, ".."))
PROJECT_DIR = os.path.abspath(os.path.join(BACKEND_DIR, ".."))
PARENT_DIR = os.path.abspath(os.path.join(PROJECT_DIR, ".."))

LAYER8_CANDIDATE_PATHS = [
    LAYER8_EXPLICIT_PATH,
    os.path.join(os.getcwd(), "geojson_knowledge_base_v2.pkl"),
    os.path.join(os.getcwd(), "layer8", "geojson_knowledge_base_v2.pkl"),
    os.path.join(PROJECT_DIR, "layer8", "geojson_knowledge_base_v2.pkl"),
    os.path.join(PARENT_DIR, "FYP-Operational-Intelligence", "layer8", "geojson_knowledge_base_v2.pkl"),
    os.path.join(PARENT_DIR, "FYP-Operational-Intelligence", "layer8", "geojson_knowledge_base.pkl"),
]

LAYER8_KB = {}
LAYER8_ALIAS_DICTIONARY = {}
LAYER8_LOADED_PATH = None
_LOCATION_ALIAS_INDEX = {}


# ==========================================================
# CONSTANTS
# ==========================================================

THREAT_ORDER = {
    "critical": 5,
    "high": 4,
    "medium": 3,
    "low": 2,
    "very_low": 1,
}

THREAT_LABELS = {
    "critical": "Critical",
    "high": "High",
    "medium": "Medium",
    "low": "Low",
    "very_low": "Very Low",
}

THREAT_COLORS = {
    "critical": "red",
    "high": "orange",
    "medium": "yellow",
    "low": "blue",
    "very_low": "green",
}

CATEGORY_LABELS = {
    "military_airstrike": "Military Airstrike",
    "military_threat_warning": "Military Threat Warning",
    "armed_clash": "Armed Clash",
    "firearm_incident": "Firearm Incident",
    "industrial_explosion": "Industrial Explosion",
    "explosive_attack": "Explosive Attack",
    "urban_fire": "Urban Fire",
    "wildfire": "Wildfire",
    "road_transport_accident": "Road Accident",
    "vehicle_rollover": "Vehicle Rollover",
    "pedestrian_accident": "Pedestrian Accident",
    "heavy_vehicle_accident": "Heavy Vehicle Accident",
    "civil_unrest_protest": "Protest / Demonstration",
    "flood": "Flood",
    "storm": "Storm",
    "earthquake": "Earthquake",
    "epidemic": "Epidemic",
    "pollution_event": "Pollution Event",
    "structural_collapse": "Structural Collapse",
    "hazardous_material_release": "Hazardous Material Release",
    "mass_movement": "Mass Movement",
    "drought": "Drought",
    "dam_failure": "Dam Failure",
    "food_water_borne_outbreak": "Food / Water Outbreak",
}

CATEGORY_GROUP_COLORS = [
    "#ef4444",
    "#f97316",
    "#eab308",
    "#ec4899",
    "#d97706",
    "#3b82f6",
    "#22c55e",
    "#8b5cf6",
    "#14b8a6",
    "#64748b",
]


# ==========================================================
# BASIC HELPERS
# ==========================================================

def clean_text(value):
    if value is None:
        return ""

    value = str(value).strip()

    if value.lower() in ("", "none", "null", "nan"):
        return ""

    return re.sub(r"\s+", " ", value).strip()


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
        .replace("é", "e")
        .replace("è", "e")
        .replace("ê", "e")
        .replace("ï", "i")
        .replace("î", "i")
        .replace("à", "a")
        .replace("â", "a")
        .replace("ù", "u")
        .replace("û", "u")
        .replace("ç", "c")
    )

    value = re.sub(r"[^\w\s\u0600-\u06FF-]", " ", value)
    value = re.sub(r"\s+", " ", value).strip()

    return value


def contains_arabic(value):
    return bool(re.search(r"[\u0600-\u06FF]", clean_text(value)))


def safe_int(value, default=0):
    try:
        if value is None:
            return default

        return int(value)

    except Exception:
        return default


def safe_float(value, default=None):
    try:
        if value is None:
            return default

        value = float(value)

        if math.isnan(value):
            return default

        return value

    except Exception:
        return default


def iso_dt(value):
    if value is None:
        return ""

    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M")

    return str(value)


def short_time(value):
    if value is None:
        return ""

    if hasattr(value, "strftime"):
        return value.strftime("%H:%M")

    value = str(value)
    return value[11:16] if len(value) >= 16 else value


def humanize_category(value):
    value = clean_text(value)

    if not value:
        return "Unknown"

    return CATEGORY_LABELS.get(value, value.replace("_", " ").title())


def humanize_threat(value):
    value = clean_text(value).lower()

    if not value:
        return "Unknown"

    return THREAT_LABELS.get(value, value.replace("_", " ").title())


def threat_color(value):
    return THREAT_COLORS.get(clean_text(value).lower(), "slate")


def table_exists(table_name):
    try:
        return bool(
            db.session.execute(
                text("""
                    SELECT EXISTS (
                        SELECT 1
                        FROM information_schema.tables
                        WHERE table_schema = 'public'
                          AND table_name = :table_name
                    )
                """),
                {"table_name": table_name},
            ).scalar()
        )

    except Exception:
        db.session.rollback()
        return False


def db_scalar(sql, params=None, default=0):
    try:
        return db.session.execute(text(sql), params or {}).scalar()

    except Exception:
        db.session.rollback()
        return default


def db_rows(sql, params=None):
    try:
        return db.session.execute(text(sql), params or {}).mappings().all()

    except Exception:
        db.session.rollback()
        return []


def valid_coord(lat, lon):
    lat = safe_float(lat)
    lon = safe_float(lon)

    if lat is None or lon is None:
        return False

    return 33 <= lat <= 35.4 and 35 <= lon <= 37.2


# ==========================================================
# LAYER 8 LOCATION ENGINE
# ==========================================================

def load_layer8_knowledge_base():
    global LAYER8_KB
    global LAYER8_ALIAS_DICTIONARY
    global LAYER8_LOADED_PATH

    if LAYER8_KB and LAYER8_ALIAS_DICTIONARY:
        return True

    for path in LAYER8_CANDIDATE_PATHS:
        if not os.path.exists(path):
            continue

        try:
            with open(path, "rb") as f:
                data = pickle.load(f)

            LAYER8_KB = data.get("knowledge_base", {}) or {}
            LAYER8_ALIAS_DICTIONARY = data.get("alias_dictionary", {}) or {}
            LAYER8_LOADED_PATH = path

            print("[Dashboard] Layer 8 KB loaded")
            print("[Dashboard] Path:", path)
            print("[Dashboard] Canonicals:", len(LAYER8_KB))
            print("[Dashboard] Aliases:", len(LAYER8_ALIAS_DICTIONARY))

            return True

        except Exception as e:
            print("[Dashboard] Failed loading Layer 8:", path)
            print("[Dashboard] Error:", e)

    print("[Dashboard] WARNING: Layer 8 KB not found.")
    return False


def strip_location_prefix(name):
    name = clean_text(name)

    if not name:
        return ""

    prefixes = [
        "بلدية ",
        "مدينه ",
        "مدينة ",
        "بلده ",
        "بلدة ",
        "قضاء ",
        "محافظة ",
        "منطقة ",
        "منطقه ",
        "ناحية ",
        "ناحيه ",
        "municipality of ",
        "city of ",
        "town of ",
        "village of ",
        "district of ",
        "governorate of ",
        "commune de ",
        "ville de ",
        "municipalité de ",
        "district de ",
    ]

    lowered = name.lower()

    for prefix in prefixes:
        if lowered.startswith(prefix.lower()):
            return name[len(prefix):].strip()

    return name


def build_location_alias_index():
    global _LOCATION_ALIAS_INDEX

    if _LOCATION_ALIAS_INDEX:
        return _LOCATION_ALIAS_INDEX

    load_layer8_knowledge_base()

    index = {}

    for alias_key, canonical in LAYER8_ALIAS_DICTIONARY.items():
        alias_key = normalize_key(alias_key)
        canonical = clean_text(canonical)

        if alias_key and canonical:
            index[alias_key] = canonical

    for canonical, info in LAYER8_KB.items():
        canonical = clean_text(canonical)

        if not canonical:
            continue

        index.setdefault(normalize_key(canonical), canonical)

        for alias in info.get("aliases", []) or []:
            alias_key = normalize_key(alias)

            if alias_key:
                index.setdefault(alias_key, canonical)

    _LOCATION_ALIAS_INDEX = index
    return index


def canonical_location_key(name):
    name = strip_location_prefix(name)

    if not name:
        return ""

    key = normalize_key(name)
    index = build_location_alias_index()

    return index.get(key, "")


def canonical_location_info(canonical):
    canonical = clean_text(canonical)

    if not canonical:
        return {}

    return LAYER8_KB.get(canonical, {}) or {}


def is_lebanon_location(name=None, canonical=None):
    raw = normalize_key(name)
    canonical_norm = normalize_key(canonical)

    blocked = {
        "لبنان",
        "lebanon",
        "liban",
        "الجمهوريه اللبنانيه",
        "الجمهورية اللبنانية",
        "lebanese republic",
    }

    blocked_canonicals = {
        "LEBANON",
        "LIBAN",
        "الجمهوريه_اللبنانيه",
        "الجمهورية_اللبنانية",
    }

    return (
        raw in blocked
        or canonical_norm in {normalize_key(x) for x in blocked_canonicals}
        or clean_text(canonical).upper() in blocked_canonicals
    )


def alias_language(alias):
    alias = clean_text(alias)

    if not alias:
        return "unknown"

    if contains_arabic(alias):
        return "ar"

    lower = alias.lower()

    french_markers = [
        " de ",
        " du ",
        " des ",
        " la ",
        " le ",
        " les ",
        "é",
        "è",
        "ê",
        "à",
        "ç",
        "ô",
        "municipalité",
        "commune",
        "port de",
        "citadelle",
    ]

    if any(marker in f" {lower} " for marker in french_markers):
        return "fr"

    return "en"


def prettify_canonical(canonical):
    canonical = clean_text(canonical)

    if not canonical:
        return ""

    if contains_arabic(canonical):
        return canonical

    words = canonical.replace("_", " ").replace("-", " ")
    words = re.sub(r"\s+", " ", words).strip()

    if not words:
        return ""

    parts = words.split()

    if len(parts) >= 3 and parts[0].upper() == "PORT" and parts[1].upper() in ("DE", "OF"):
        city = " ".join(p.capitalize() for p in parts[2:])
        return f"Port of {city}"

    small_words = {"of", "de", "du", "el", "al", "and"}

    nice = []

    for part in parts:
        lower = part.lower()

        if lower in small_words:
            nice.append(lower)

        else:
            nice.append(part.capitalize())

    return " ".join(nice)


def choose_best_alias_for_dashboard(canonical):
    """
    Dashboard display rule:
    - Internal grouping uses Layer 8 canonical_location.
    - UI display prefers Arabic aliases for consistency in Lebanon dashboard.
    - If Arabic alias does not exist, fallback to English/Latin alias.
    """
    canonical = clean_text(canonical)

    if not canonical:
        return ""

    info = canonical_location_info(canonical)
    aliases = info.get("aliases", []) or []

    clean_aliases = []

    for alias in aliases:
        alias = strip_location_prefix(alias)

        if alias and alias not in clean_aliases:
            clean_aliases.append(alias)

    arabic_aliases = [
        a for a in clean_aliases
        if contains_arabic(a)
    ]

    latin_aliases = [
        a for a in clean_aliases
        if not contains_arabic(a)
    ]

    # Main rule: dashboard locations display in Arabic.
    if arabic_aliases:
        return sorted(
            arabic_aliases,
            key=lambda x: (len(x.split()), len(x))
        )[0]

    # Fallback only if no Arabic alias exists in Layer 8.
    if latin_aliases:
        return sorted(
            latin_aliases,
            key=lambda x: (len(x.split()), len(x))
        )[0]

    return prettify_canonical(canonical)


def localized_location_dashboard(raw_location):
    """
    Converts any raw location into the dashboard display name.

    Example:
    - Nabatieh El Fawqa -> النبطية الفوقا
    - النبطية الفوقا -> النبطية الفوقا
    - Tripoli -> طرابلس
    - مرفأ طرابلس -> مرفأ طرابلس

    Internal merging remains based on Layer 8 canonical key.
    """
    raw_location = strip_location_prefix(raw_location)

    if not raw_location:
        return "غير محدد"

    canonical = canonical_location_key(raw_location)

    if canonical:
        display = choose_best_alias_for_dashboard(canonical)

        if display:
            return display

    # If Layer 8 does not know it, keep raw location.
    return raw_location


def canonical_group_key(raw_location, lat=None, lon=None):
    raw_location = strip_location_prefix(raw_location)
    canonical = canonical_location_key(raw_location)

    if canonical:
        return f"canonical:{canonical}"

    if valid_coord(lat, lon):
        return f"geo:{round(float(lat), 4)}:{round(float(lon), 4)}"

    if raw_location:
        return f"raw:{normalize_key(raw_location)}"

    return "unknown"


# ==========================================================
# PERIOD HELPERS
# ==========================================================

def latest_incident_datetime():
    return db_scalar(
        f"""
        SELECT MAX(article_date)
        FROM {TABLE}
        WHERE is_incident = true
          AND article_date IS NOT NULL
        """,
        default=None,
    )


def get_period_range(period):
    latest = latest_incident_datetime()

    if latest is None:
        return None

    period = clean_text(period).lower()

    if period in ("hour", "hourly", "last_hour", "1h"):
        delta = timedelta(hours=1)
        label = "Last Hour"
        key = "hour"

    elif period in ("week", "weekly", "7d", "last_week"):
        delta = timedelta(days=7)
        label = "Last 7 Days"
        key = "week"

    else:
        delta = timedelta(days=1)
        label = "Last 24 Hours"
        key = "day"

    end_dt = latest
    start_dt = latest - delta
    prev_end = start_dt
    prev_start = start_dt - delta

    return {
        "key": key,
        "label": label,
        "start": start_dt,
        "end": end_dt,
        "previous_start": prev_start,
        "previous_end": prev_end,
        "latest": latest,
    }


def percentage_delta(current, previous):
    current = safe_int(current)
    previous = safe_int(previous)

    if previous == 0 and current == 0:
        return "0% vs previous"

    if previous == 0:
        return "+100% vs previous"

    delta = ((current - previous) / previous) * 100
    sign = "+" if delta >= 0 else ""

    return f"{sign}{round(delta)}% vs previous"


def count_query(period, extra_condition=""):
    current = db_scalar(
        f"""
        SELECT COUNT(*)
        FROM {TABLE}
        WHERE is_incident = true
          AND article_date >= :start
          AND article_date <= :end
          {extra_condition}
        """,
        {
            "start": period["start"],
            "end": period["end"],
        },
        default=0,
    )

    previous = db_scalar(
        f"""
        SELECT COUNT(*)
        FROM {TABLE}
        WHERE is_incident = true
          AND article_date >= :start
          AND article_date < :end
          {extra_condition}
        """,
        {
            "start": period["previous_start"],
            "end": period["previous_end"],
        },
        default=0,
    )

    return safe_int(current), safe_int(previous)


# ==========================================================
# LOCATION AGGREGATION USING LAYER 8
# ==========================================================

def fetch_location_rows(period, limit=5000):
    rows = db_rows(
        f"""
        SELECT
            location_name,
            COUNT(*) AS count,
            AVG(latitude) AS latitude,
            AVG(longitude) AS longitude,
            COUNT(*) FILTER (
                WHERE LOWER(threat_level) IN ('critical', 'high')
            ) AS high_critical,
            MAX(article_date) AS latest_seen
        FROM {TABLE}
        WHERE is_incident = true
          AND article_date >= :start
          AND article_date <= :end
          AND location_name IS NOT NULL
          AND TRIM(location_name) <> ''
          AND latitude IS NOT NULL
          AND longitude IS NOT NULL
        GROUP BY location_name
        ORDER BY count DESC
        LIMIT :limit
        """,
        {
            "start": period["start"],
            "end": period["end"],
            "limit": limit,
        },
    )

    return rows


def build_location_aggregates(period, limit=5000):
    """
    This is the important fix:
    raw multilingual location names are grouped by Layer 8 canonical_location.

    Example:
    النبطية الفوقا + Nabatieh El Fawqa => same canonical => one count.
    """
    load_layer8_knowledge_base()

    rows = fetch_location_rows(period, limit=limit)
    grouped = {}

    for row in rows:
        raw_name = strip_location_prefix(row.get("location_name"))
        count = safe_int(row.get("count"))
        lat = safe_float(row.get("latitude"))
        lon = safe_float(row.get("longitude"))
        high_critical = safe_int(row.get("high_critical"))
        canonical = canonical_location_key(raw_name)

        if is_lebanon_location(raw_name, canonical):
            continue

        key = canonical_group_key(raw_name, lat, lon)

        if key not in grouped:
            grouped[key] = {
                "canonical_location": canonical,
                "raw_names": Counter(),
                "count": 0,
                "high_critical": 0,
                "lat_weighted": 0.0,
                "lon_weighted": 0.0,
                "coord_weight": 0,
                "latest_seen": row.get("latest_seen"),
            }

        grouped[key]["raw_names"][raw_name] += count
        grouped[key]["count"] += count
        grouped[key]["high_critical"] += high_critical

        if valid_coord(lat, lon):
            grouped[key]["lat_weighted"] += lat * count
            grouped[key]["lon_weighted"] += lon * count
            grouped[key]["coord_weight"] += count

        if row.get("latest_seen") and (
            grouped[key]["latest_seen"] is None
            or row.get("latest_seen") > grouped[key]["latest_seen"]
        ):
            grouped[key]["latest_seen"] = row.get("latest_seen")

    aggregates = []

    for item in grouped.values():
        canonical = item["canonical_location"]

        if canonical:
            display_name = choose_best_alias_for_dashboard(canonical)
        else:
            display_name = item["raw_names"].most_common(1)[0][0] if item["raw_names"] else "Unspecified"

        if is_lebanon_location(display_name, canonical):
            continue

        if item["coord_weight"] > 0:
            latitude = item["lat_weighted"] / item["coord_weight"]
            longitude = item["lon_weighted"] / item["coord_weight"]
        else:
            latitude = None
            longitude = None

        aggregates.append({
            "name": display_name or "Unspecified",
            "canonical_location": canonical,
            "raw_names": [
                {"name": name, "count": count}
                for name, count in item["raw_names"].most_common(8)
            ],
            "count": item["count"],
            "high_critical": item["high_critical"],
            "latitude": latitude,
            "longitude": longitude,
            "latest_seen": iso_dt(item["latest_seen"]),
        })

    aggregates.sort(
        key=lambda x: (
            safe_int(x["high_critical"]),
            safe_int(x["count"]),
        ),
        reverse=True,
    )

    return aggregates


def build_canonical_location_lookup(period):
    aggregates = build_location_aggregates(period)
    lookup = {}

    for loc in aggregates:
        for raw in loc.get("raw_names", []):
            lookup[normalize_key(raw["name"])] = loc

        if loc.get("canonical_location"):
            lookup[f"canonical:{loc['canonical_location']}"] = loc

    return lookup


# ==========================================================
# DATA BUILDERS
# ==========================================================

def build_kpis(period):
    total, total_prev = count_query(period)

    critical, critical_prev = count_query(
        period,
        "AND LOWER(threat_level) = 'critical'",
    )

    current_locations = build_location_aggregates(period)
    previous_period = {
        **period,
        "start": period["previous_start"],
        "end": period["previous_end"],
    }
    previous_locations = build_location_aggregates(previous_period)

    categories = db_scalar(
        f"""
        SELECT COUNT(DISTINCT incident_subcategory)
        FROM {TABLE}
        WHERE is_incident = true
          AND article_date >= :start
          AND article_date <= :end
          AND incident_subcategory IS NOT NULL
          AND TRIM(incident_subcategory) <> ''
        """,
        {
            "start": period["start"],
            "end": period["end"],
        },
        default=0,
    )

    sources = db_scalar(
        f"""
        SELECT COUNT(DISTINCT COALESCE(NULLIF(source, ''), source_type))
        FROM {TABLE}
        WHERE is_incident = true
          AND article_date >= :start
          AND article_date <= :end
          AND COALESCE(NULLIF(source, ''), source_type) IS NOT NULL
        """,
        {
            "start": period["start"],
            "end": period["end"],
        },
        default=0,
    )

    return [
        {
            "id": "total_incidents",
            "label": "TOTAL INCIDENTS",
            "value": safe_int(total),
            "delta": percentage_delta(total, total_prev),
            "tone": "blue",
        },
        {
            "id": "critical_threats",
            "label": "CRITICAL THREATS",
            "value": safe_int(critical),
            "delta": percentage_delta(critical, critical_prev),
            "tone": "red",
        },
        {
            "id": "active_locations",
            "label": "ACTIVE LOCATIONS",
            "value": len(current_locations),
            "delta": percentage_delta(len(current_locations), len(previous_locations)),
            "tone": "purple",
        },
        {
            "id": "categories",
            "label": "CATEGORIES",
            "value": safe_int(categories),
            "delta": "Active incident types",
            "tone": "orange",
        },
        {
            "id": "data_sources",
            "label": "DATA SOURCES",
            "value": safe_int(sources),
            "delta": "Reporting sources",
            "tone": "emerald",
        },
    ]


def build_live_feed(period, limit=20):
    rows = db_rows(
        f"""
        SELECT
            id,
            incident_subcategory,
            threat_level,
            location_name,
            latitude,
            longitude,
            source,
            source_type,
            article_date,
            text
        FROM {TABLE}
        WHERE is_incident = true
          AND article_date >= :start
          AND article_date <= :end
        ORDER BY article_date DESC NULLS LAST, id DESC
        LIMIT :limit
        """,
        {
            "start": period["start"],
            "end": period["end"],
            "limit": limit * 4,
        },
    )

    items = []

    for row in rows:
        raw_location = strip_location_prefix(row.get("location_name"))
        canonical = canonical_location_key(raw_location)

        if is_lebanon_location(raw_location, canonical):
            continue

        threat = clean_text(row.get("threat_level")).lower()

        items.append({
            "id": row.get("id"),
            "time": short_time(row.get("article_date")),
            "date": iso_dt(row.get("article_date")),
            "type": humanize_category(row.get("incident_subcategory")),
            "subcategory": clean_text(row.get("incident_subcategory")),
            "location": localized_location_dashboard(raw_location) if raw_location else "Unspecified",
            "location_raw": raw_location,
            "canonical_location": canonical,
            "threat": humanize_threat(threat).upper(),
            "threat_key": threat,
            "color": threat_color(threat),
            "source": clean_text(row.get("source")),
            "source_type": clean_text(row.get("source_type")),
            "latitude": safe_float(row.get("latitude")),
            "longitude": safe_float(row.get("longitude")),
            "text_preview": clean_text(row.get("text"))[:220],
        })

        if len(items) >= limit:
            break

    return items


def build_category_distribution(period, limit=7):
    rows = db_rows(
        f"""
        SELECT
            incident_subcategory,
            COUNT(*) AS count
        FROM {TABLE}
        WHERE is_incident = true
          AND article_date >= :start
          AND article_date <= :end
          AND incident_subcategory IS NOT NULL
          AND TRIM(incident_subcategory) <> ''
        GROUP BY incident_subcategory
        ORDER BY count DESC
        LIMIT :limit
        """,
        {
            "start": period["start"],
            "end": period["end"],
            "limit": limit,
        },
    )

    total = sum(safe_int(r.get("count")) for r in rows) or 1
    items = []

    for i, row in enumerate(rows):
        count = safe_int(row.get("count"))
        pct = round((count / total) * 100)

        items.append({
            "label": humanize_category(row.get("incident_subcategory")),
            "subcategory": clean_text(row.get("incident_subcategory")),
            "count": count,
            "pct": pct,
            "color": CATEGORY_GROUP_COLORS[i % len(CATEGORY_GROUP_COLORS)],
        })

    return items


def build_threat_distribution(period):
    rows = db_rows(
        f"""
        SELECT
            LOWER(threat_level) AS threat_level,
            COUNT(*) AS count
        FROM {TABLE}
        WHERE is_incident = true
          AND article_date >= :start
          AND article_date <= :end
          AND threat_level IS NOT NULL
          AND TRIM(threat_level) <> ''
        GROUP BY LOWER(threat_level)
        """,
        {
            "start": period["start"],
            "end": period["end"],
        },
    )

    counts = {
        clean_text(r.get("threat_level")).lower(): safe_int(r.get("count"))
        for r in rows
    }

    ordered = ["critical", "high", "medium", "low", "very_low"]
    total = sum(counts.values()) or 1
    items = []

    for threat in ordered:
        count = counts.get(threat, 0)
        pct = round((count / total) * 100) if total else 0

        items.append({
            "label": humanize_threat(threat),
            "threat_level": threat,
            "count": count,
            "pct": pct,
            "color": threat_color(threat),
        })

    return items


def build_top_locations(period, limit=12):
    aggregates = build_location_aggregates(period)
    return aggregates[:limit]


def build_time_series(period):
    key = period["key"]

    if key == "hour":
        step_label_sql = "TO_CHAR(DATE_TRUNC('minute', article_date), 'HH24:MI')"
        date_trunc_sql = "DATE_TRUNC('minute', article_date)"

    elif key == "week":
        step_label_sql = "TO_CHAR(DATE_TRUNC('day', article_date), 'Mon DD')"
        date_trunc_sql = "DATE_TRUNC('day', article_date)"

    else:
        step_label_sql = "TO_CHAR(DATE_TRUNC('hour', article_date), 'HH24:00')"
        date_trunc_sql = "DATE_TRUNC('hour', article_date)"

    rows = db_rows(
        f"""
        SELECT
            {date_trunc_sql} AS bucket_time,
            {step_label_sql} AS label,
            LOWER(threat_level) AS threat_level,
            COUNT(*) AS count
        FROM {TABLE}
        WHERE is_incident = true
          AND article_date >= :start
          AND article_date <= :end
          AND threat_level IS NOT NULL
        GROUP BY bucket_time, label, LOWER(threat_level)
        ORDER BY bucket_time ASC
        """,
        {
            "start": period["start"],
            "end": period["end"],
        },
    )

    grouped = {}

    for row in rows:
        label = clean_text(row.get("label"))
        threat = clean_text(row.get("threat_level")).lower()
        count = safe_int(row.get("count"))

        if label not in grouped:
            grouped[label] = {
                "label": label,
                "critical": 0,
                "high": 0,
                "medium": 0,
                "low": 0,
                "very_low": 0,
                "total": 0,
            }

        if threat in grouped[label]:
            grouped[label][threat] += count

        grouped[label]["total"] += count

    return list(grouped.values())


def get_top_category_for_location(period, raw_names):
    if not raw_names:
        return "", ""

    params = {
        "start": period["start"],
        "end": period["end"],
    }

    clauses = []

    for i, raw in enumerate(raw_names[:20]):
        key = f"loc_{i}"
        params[key] = raw
        clauses.append(f"location_name = :{key}")

    rows = db_rows(
        f"""
        SELECT
            incident_subcategory,
            COUNT(*) AS count
        FROM {TABLE}
        WHERE is_incident = true
          AND article_date >= :start
          AND article_date <= :end
          AND ({' OR '.join(clauses)}))
        GROUP BY incident_subcategory
        ORDER BY count DESC
        LIMIT 1
        """,
        params,
    )

    if not rows:
        return "", "Unknown"

    sub = clean_text(rows[0].get("incident_subcategory"))
    return sub, humanize_category(sub)


def get_max_threat_for_location(period, raw_names):
    if not raw_names:
        return "low", "Low"

    params = {
        "start": period["start"],
        "end": period["end"],
    }

    clauses = []

    for i, raw in enumerate(raw_names[:20]):
        key = f"loc_{i}"
        params[key] = raw
        clauses.append(f"location_name = :{key}")

    rows = db_rows(
        f"""
        SELECT
            LOWER(threat_level) AS threat_level,
            COUNT(*) AS count
        FROM {TABLE}
        WHERE is_incident = true
          AND article_date >= :start
          AND article_date <= :end
          AND threat_level IS NOT NULL
          AND ({' OR '.join(clauses)}))
        GROUP BY LOWER(threat_level)
        """,
        params,
    )

    best = "low"
    best_score = 0

    for row in rows:
        threat = clean_text(row.get("threat_level")).lower()
        count = safe_int(row.get("count"))
        score = THREAT_ORDER.get(threat, 1) * 100000 + count

        if score > best_score:
            best_score = score
            best = threat

    return best, humanize_threat(best)


def build_map_markers(period, limit=80):
    aggregates = build_location_aggregates(period)
    markers = []

    for loc in aggregates[:limit]:
        if not valid_coord(loc.get("latitude"), loc.get("longitude")):
            continue

        raw_names = [x["name"] for x in loc.get("raw_names", [])]
        subcategory, category_label = get_top_category_for_location(period, raw_names)
        threat_key, threat_label = get_max_threat_for_location(period, raw_names)

        markers.append({
            "id": loc.get("canonical_location") or loc.get("name"),
            "type": category_label,
            "subcategory": subcategory,
            "threat": threat_key,
            "threat_label": threat_label,
            "location": loc.get("name"),
            "canonical_location": loc.get("canonical_location"),
            "raw_names": loc.get("raw_names", []),
            "latitude": loc.get("latitude"),
            "longitude": loc.get("longitude"),
            "date": loc.get("latest_seen"),
            "source": "Layer 8 canonical grouping",
            "color": threat_color(threat_key),
            "reports_count": loc.get("count"),
            "high_critical": loc.get("high_critical"),
        })

    return markers


def build_status(period):
    sources_online = db_scalar(
        f"""
        SELECT COUNT(DISTINCT COALESCE(NULLIF(source, ''), source_type))
        FROM {TABLE}
        WHERE is_incident = true
          AND article_date >= :start
          AND article_date <= :end
          AND COALESCE(NULLIF(source, ''), source_type) IS NOT NULL
        """,
        {
            "start": period["start"],
            "end": period["end"],
        },
        default=0,
    )

    active_alerts = db_scalar(
        f"""
        SELECT COUNT(*)
        FROM {TABLE}
        WHERE is_incident = true
          AND article_date >= :start
          AND article_date <= :end
          AND LOWER(threat_level) IN ('critical', 'high')
        """,
        {
            "start": period["start"],
            "end": period["end"],
        },
        default=0,
    )

    return {
        "system_status": "Operational",
        "last_data_update": iso_dt(period["latest"]),
        "active_alerts": safe_int(active_alerts),
        "sources_online": safe_int(sources_online),
        "sources_total": safe_int(sources_online),
        "layer8_kb_loaded": bool(LAYER8_KB and LAYER8_ALIAS_DICTIONARY),
        "layer8_path": str(LAYER8_LOADED_PATH) if LAYER8_LOADED_PATH else None,
    }


def build_dashboard_payload(period_key):
    load_layer8_knowledge_base()

    period = get_period_range(period_key)

    if not period:
        return {
            "success": False,
            "error": "No incident dates found in the database.",
        }

    categories = build_category_distribution(period)
    threats = build_threat_distribution(period)
    live_feed = build_live_feed(period)
    top_locations = build_top_locations(period)
    trends = build_time_series(period)
    map_markers = build_map_markers(period)

    total_incidents = sum(x["count"] for x in categories)

    return {
        "success": True,
        "period": {
            "key": period["key"],
            "label": period["label"],
            "start": iso_dt(period["start"]),
            "end": iso_dt(period["end"]),
            "latest": iso_dt(period["latest"]),
        },
        "kpis": build_kpis(period),
        "live_feed": live_feed,
        "incident_categories": categories,
        "threat_distribution": threats,
        "top_locations": top_locations,
        "incidents_over_time": trends,
        "map_markers": map_markers,
        "similar_incidents": [],
        "status": build_status(period),
        "totals": {
            "incidents": total_incidents,
            "latest_feed_count": len(live_feed),
            "map_marker_count": len(map_markers),
            "canonical_locations_count": len(top_locations),
        },
        "layer8": {
            "loaded": bool(LAYER8_KB and LAYER8_ALIAS_DICTIONARY),
            "path": str(LAYER8_LOADED_PATH) if LAYER8_LOADED_PATH else None,
            "canonicals": len(LAYER8_KB),
            "aliases": len(LAYER8_ALIAS_DICTIONARY),
        },
    }


# ==========================================================
# MINI DASHBOARD ASSISTANT
# ==========================================================

def detect_dashboard_period(question, fallback_period="day"):
    q = normalize_key(question)

    if any(x in q for x in ["hour", "hourly", "last hour", "past hour", "60 minutes"]):
        return "hour"

    if any(x in q for x in ["week", "weekly", "last week", "7 days", "past 7 days"]):
        return "week"

    if any(x in q for x in ["today", "day", "daily", "last 24", "24 hours"]):
        return "day"

    return fallback_period


def is_allowed_dashboard_question(question):
    q = normalize_key(question)

    allowed = [
        "hour",
        "hourly",
        "today",
        "day",
        "daily",
        "week",
        "weekly",
        "last 24",
        "last hour",
        "last week",
        "7 days",
        "summary",
        "brief",
        "report",
        "dashboard",
        "top",
        "highest",
        "critical",
        "high",
        "threat",
        "locations",
        "categories",
        "incidents",
        "hotspots",
        "latest",
        "recent",
        "trend",
        "trends",
        "map",
        "alerts",
    ]

    return any(x in q for x in allowed)


def dashboard_period_sentence(period):
    if period == "hour":
        return "for the last hour"

    if period == "week":
        return "for the last 7 days"

    return "for the last 24 hours"


def build_fast_dashboard_answer(question, period_key):
    payload = build_dashboard_payload(period_key)

    if not payload.get("success"):
        return {
            "answer": payload.get("error", "Dashboard data is unavailable."),
            "source": "dashboard_sql",
            "period": period_key,
            "cards": [],
        }

    kpis = {x["id"]: x for x in payload["kpis"]}
    top_category = payload["incident_categories"][0] if payload["incident_categories"] else None
    top_location = payload["top_locations"][0] if payload["top_locations"] else None

    critical = next(
        (x for x in payload["threat_distribution"] if x["threat_level"] == "critical"),
        {"count": 0},
    )

    high = next(
        (x for x in payload["threat_distribution"] if x["threat_level"] == "high"),
        {"count": 0},
    )

    answer = (
        f"Dashboard brief {dashboard_period_sentence(period_key)}:\n"
        f"- Total incidents: {kpis.get('total_incidents', {}).get('value', 0)}.\n"
        f"- Critical threats: {critical.get('count', 0)}.\n"
        f"- High threats: {high.get('count', 0)}.\n"
        f"- Active merged locations: {kpis.get('active_locations', {}).get('value', 0)}.\n"
    )

    if top_category:
        answer += f"- Most reported category: {top_category['label']} ({top_category['count']}).\n"

    if top_location:
        answer += (
            f"- Most affected location: {top_location['name']} "
            f"({top_location['count']} incidents after Layer 8 multilingual grouping; displayed in Arabic).\n"
        )

    answer += (
        "Operational note: dashboard locations are grouped using Layer 8 canonical aliases, "
        "so Arabic/English/French versions of the same place are counted together, while the dashboard displays Arabic location names for consistency."
    )

    return {
        "answer": answer,
        "source": "dashboard_sql_fast_brief_layer8",
        "period": period_key,
        "cards": [
            {"label": "Total Incidents", "value": kpis.get("total_incidents", {}).get("value", 0)},
            {"label": "Critical Threats", "value": critical.get("count", 0)},
            {"label": "High Threats", "value": high.get("count", 0)},
            {"label": "Active Canonical Locations", "value": kpis.get("active_locations", {}).get("value", 0)},
        ],
    }


# ==========================================================
# ROUTES
# ==========================================================

@dashboard_bp.route("/dashboard", methods=["GET"])
def get_dashboard():
    period_key = request.args.get("period", "day")
    payload = build_dashboard_payload(period_key)

    status = 200 if payload.get("success") else 500
    return jsonify(json_safe(payload)), status


@dashboard_bp.route("/dashboard/assistant", methods=["POST", "OPTIONS"])
def dashboard_assistant():
    if request.method == "OPTIONS":
        return Response(status=204)

    body = request.get_json(force=True, silent=True) or {}

    question = clean_text(body.get("question"))
    selected_period = clean_text(body.get("period")) or "day"
    use_ai_assistant = bool(body.get("use_ai_assistant", True))

    if not question:
        return jsonify(json_safe({
            "success": False,
            "error": "Question is required.",
        })), 400

    if not is_allowed_dashboard_question(question):
        return jsonify(json_safe({
            "success": True,
            "answer": (
                "This dashboard mini-assistant is limited to hourly, daily, and weekly operational dashboard questions. "
                "For full database exploration, multilingual analysis, historical searches, and general questions, use the full AI Assistant tab."
            ),
            "source": "dashboard_scope_guard",
            "period": selected_period,
            "top_matches": [],
        }))

    detected_period = detect_dashboard_period(
        question,
        fallback_period=selected_period,
    )

    q = normalize_key(question)

    fast_brief_words = [
        "summary",
        "brief",
        "dashboard",
        "status",
        "overview",
        "today",
        "daily",
        "weekly",
        "hourly",
        "top locations",
        "locations",
        "hotspots",
    ]

    if any(x in q for x in fast_brief_words):
        fast = build_fast_dashboard_answer(question, detected_period)

        return jsonify(json_safe({
            "success": True,
            "answer": fast["answer"],
            "source": fast["source"],
            "period": detected_period,
            "cards": fast["cards"],
            "top_matches": [],
        }))

    if use_ai_assistant and run_ai_assistant is not None:
        period_text = dashboard_period_sentence(detected_period)
        scoped_question = question

        if not any(x in q for x in ["hour", "daily", "day", "today", "week", "weekly", "7 days", "24 hours"]):
            scoped_question = f"{question} {period_text}"

        try:
            result = run_ai_assistant(
                scoped_question,
                display_language="en",
                use_qwen=False,
                session_id="dashboard-mini",
            )

            return jsonify(json_safe({
                "success": True,
                "answer": result.get("answer") or "No dashboard answer was generated.",
                "source": "mini_dashboard_aiassistant_preview",
                "period": detected_period,
                "top_matches": result.get("top_matches", []),
                "intelligence": result.get("intelligence", {}),
            }))

        except Exception as e:
            db.session.rollback()

            fast = build_fast_dashboard_answer(question, detected_period)

            return jsonify(json_safe({
                "success": True,
                "answer": fast["answer"],
                "source": "dashboard_sql_fallback_after_ai_error",
                "period": detected_period,
                "error_note": str(e),
                "top_matches": [],
            }))

    fast = build_fast_dashboard_answer(question, detected_period)

    return jsonify(json_safe({
        "success": True,
        "answer": fast["answer"],
        "source": fast["source"],
        "period": detected_period,
        "cards": fast["cards"],
        "top_matches": [],
    }))
