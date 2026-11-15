from flask import Blueprint, jsonify, request
from sqlalchemy import text
from config import db

from datetime import datetime, timedelta
from collections import defaultdict
import os
import re
import json
import math
import pickle
import unicodedata
import ast
import urllib.request
import urllib.error

from pathlib import Path


def json_safe(value):
    """Convert Path/numpy/date-like/nested objects into values Flask can jsonify."""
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

    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:
            pass

    if hasattr(value, "strftime"):
        try:
            return value.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass

    return value
# Optional Layer 1.5 verification for evidence filtering.
# The backend still runs if the model is not present on a server.
try:
    import joblib
    import pandas as pd
except Exception:
    joblib = None
    pd = None


# ==========================================================
# BLUEPRINT
# ==========================================================

intelligence_bp = Blueprint("intelligence", __name__)

UNIFIED_TABLE = "unified_incidents_dataset"
LAYER9_TABLE = "layer9_event_summaries"
LAYER10_TABLE = "layer10_translation_training_pairs"
LAYER11_TABLE = "layer11_retrieval_results"


# ==========================================================
# OPTIONAL LAYER 1.5 INCIDENT VERIFICATION CONFIG
# ==========================================================

LAYER15_THRESHOLD = float(os.getenv("LAYER15_THRESHOLD", "0.60"))
LAYER15_CANDIDATE_PATHS = [
    os.getenv("LAYER15_MODEL_PATH", ""),
    os.path.join(os.getcwd(), "layer1.5", "incident_classifier_layer15.pkl"),
]
_LAYER15_MODEL = None
_LAYER15_MODEL_AVAILABLE = None
_LAYER15_PROB_CACHE = {}


# ==========================================================
# LAYER 8 FILE CONFIG
# ==========================================================

# Main path on your machine.
LAYER8_EXPLICIT_PATH = (
    Path(os.getenv("RUNTIME_DATA_ROOT", "/app/data"))
    / "FYP-Operational-Intelligence"
    / "layer8"
    / "geojson_knowledge_base_v2.pkl"
)  # FROM LAYER8

# Backup paths in case you move the project.
CURRENT_FILE_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.abspath(os.path.join(CURRENT_FILE_DIR, "..", ".."))
PROJECT_DIR = os.path.abspath(os.path.join(BACKEND_DIR, ".."))
GITHUB_DIR = os.path.abspath(os.path.join(PROJECT_DIR, "..", ".."))

LAYER8_CANDIDATE_PATHS = [
    LAYER8_EXPLICIT_PATH,
    os.path.join(os.getcwd(), "geojson_knowledge_base_v2.pkl"),
    os.path.join(os.getcwd(), "layer8", "geojson_knowledge_base_v2.pkl"),
    os.path.join(PROJECT_DIR, "layer8", "geojson_knowledge_base_v2.pkl"),
    os.path.join(GITHUB_DIR, "FYP-Operational-Intelligence", "layer8", "geojson_knowledge_base_v2.pkl"),
    os.path.join(GITHUB_DIR, "FYP-Operational-Intelligence", "layer8", "geojson_knowledge_base.pkl"),
]

LAYER8_KB = {}
LAYER8_ALIAS_DICTIONARY = {}
LAYER8_LOADED_PATH = None
_LOCATION_ALIAS_INDEX = {}
_LOCATION_ALIAS_CANDIDATE_INDEX = {}
_LOCATION_RESOLVE_CACHE = {}

# ==========================================================
# OPTIONAL QWEN LOCATION DISAMBIGUATION CONFIG
# ==========================================================
# Qwen is intentionally a LAST RESORT. The backend first uses deterministic
# Layer 8 coordinates/priority. Qwen is called only when an alias has multiple
# close candidates and the deterministic score is still ambiguous.
QWEN_LOCATION_DISAMBIGUATION_ENABLED = (
    os.getenv("QWEN_LOCATION_DISAMBIGUATION_ENABLED", "true").lower()
    not in ["0", "false", "no", "off"]
)
QWEN_OLLAMA_URL = os.getenv("QWEN_OLLAMA_URL", "http://localhost:11434/api/generate")
QWEN_MODEL = os.getenv("QWEN_MODEL", "qwen3:4b")
QWEN_LOCATION_TIMEOUT = float(os.getenv("QWEN_LOCATION_TIMEOUT", "1.8"))
QWEN_LOCATION_MAX_CANDIDATES = int(os.getenv("QWEN_LOCATION_MAX_CANDIDATES", "5"))

# ==========================================================
# LAYER 12 SEARCH INDEX CONFIG
# ==========================================================

LAYER12_INDEX_CANDIDATE_PATHS = [
    os.getenv("LAYER12_INDEX_PATH", ""),
    os.path.join(os.getcwd(), "layer12", "assistant_index", "incident_search_index.pkl"),
    os.path.join(os.getcwd(), "assistant_index", "incident_search_index.pkl"),
    os.path.join(PROJECT_DIR, "layer12", "assistant_index", "incident_search_index.pkl"),
    os.path.join(GITHUB_DIR, "FYP-Operational-Intelligence", "layer12", "assistant_index", "incident_search_index.pkl"),
]

_LAYER12_INDEX = None
_LAYER12_INDEX_AVAILABLE = None
_LAYER12_LOADED_PATH = None
_LAYER12_SEARCH_CACHE = {}

# ==========================================================
# PERFORMANCE CACHES
# ==========================================================

# The Intelligence Explorer calls Layer 8 and database location resolution many
# times for the same location while building one response. These caches keep the
# exact same logic but prevent repeated DB queries / repeated alias scans.
_TABLE_EXISTS_CACHE = {}
_LAYER8_NAMES_LANG_CACHE = {}
_ALL_LAYER8_NAMES_CACHE = {}
_REVERSE_ALIAS_LANG_CACHE = {}
_CANONICAL_CONTEXT_CACHE = {}
_LOCATION_DISPLAY_CACHE = {}
_LOCALIZED_LOCATION_CACHE = {}

_LOCATION_FILTER_VARIANTS_CACHE = {}

# ==========================================================
# COUNTRY-LEVEL LOCATION FILTERS
# ==========================================================

COUNTRY_CANONICALS = {
    "LEBANON",
    "LIBAN",
    "LBN",
}

COUNTRY_NAME_KEYS = {
    "lebanon",
    "liban",
    "لبنان",
    "الجمهوريه اللبنانيه",
    "الجمهورية اللبنانية",
    "republique libanaise",
    "république libanaise",
}

# ==========================================================
# CUSTOM LOCATION EXCLUSION LIST
# ==========================================================
# Add any wrong / unwanted standalone location names here.
# The values are compared after normalize_key(), so write Latin names in lowercase.
# Example later:
#     "wrong location",
#     "fake area",
#
# IMPORTANT:
# - This blocks exact standalone display/raw names such as "United".
# - It does NOT block useful locations that merely contain the word as part
#   of a longer real name unless you add that full name here.
CUSTOM_EXCLUDED_LOCATION_NAMES = {
    "united",
}

# Add Layer 8 canonical keys here if you want to block a full canonical in all
# languages/aliases. Use uppercase canonical keys exactly as they appear in Layer 8.
# Example later:
#     "WRONG_CANONICAL_KEY",
CUSTOM_EXCLUDED_LOCATION_CANONICALS = {
    "UNITED",
}


GENERIC_AR_LOCATION_NAMES = {
    "لبنان",
    "بيروت",
    "مرفا",
    "مرفأ",
    "ميناء",
}

GENERIC_LATIN_LOCATION_NAMES = {
    "lebanon",
    "liban",
    "beirut",
    "beyrouth",
    "port",
    "harbor",
    "harbour",
}

# These are not valid standalone operational locations. They appeared in the
# Layer 8 alias dictionary because some GeoJSON POI names contained generic words
# such as "مصرف" or "مرفا". Keeping them as standalone aliases makes the backend
# jump from a precise raw location to a wrong POI/country/city.
WEAK_GENERIC_ALIAS_KEYS = {
    "مصرف",
    "بنك",
    "مرفا",
    "مرفأ",
    "ميناء",
    "port",
    "harbor",
    "harbour",
    "bank",
    "banque",
    "hospital",
    "hopital",
    "hôpital",
    "school",
    "university",
    "universite",
    "université",
    "road",
    "street",
    "rue",
}

LOCATION_FILTER_SAFE_ADMIN_LEVELS = {
    "admin_all",
    "place",
    "adm3",
    "adm2",
    "adm1",
    "adm0",
    "road",
    "traffic",
    "natural",
}


# ==========================================================
# LAYER 8 PRIORITY / ADMIN LEVEL INFERENCE
# ==========================================================

LAYER8_LAYER_PRIORITY_RULES = [
    ("admbndp_admall", 9, "admin_all"),
    ("places", 9, "place"),
    ("roads", 8, "road"),
    ("traffic", 7, "traffic"),
    ("adm3", 6, "adm3"),
    ("adm2", 5, "adm2"),
    ("adm1", 4, "adm1"),
    ("natural", 3, "natural"),
    ("pois", 2, "poi"),
    ("poi", 2, "poi"),
    ("adm0", 1, "adm0"),
]


def infer_priority_from_layer_name(layer_name):
    """
    Reuse the exact Layer 8 priority logic designed during the GIS phase.
    """
    text_value = normalize_key(layer_name)

    if not text_value:
        return 1, "other"

    for marker, priority, admin_level in LAYER8_LAYER_PRIORITY_RULES:
        if marker in text_value:
            return priority, admin_level

    return 1, "other"


def collect_layer8_layer_names(info):
    values = []

    for key in [
        "layer_name",
        "layer",
        "source_layer",
        "source_layers",
        "source_file",
        "source_files",
        "geojson_layer",
        "geojson_layers",
        "file",
        "files",
        "source",
    ]:
        if key not in info:
            continue

        value = info.get(key)

        if isinstance(value, str):
            values.append(value)

        elif isinstance(value, (list, tuple, set)):
            values.extend([clean_text(x) for x in value if clean_text(x)])

        elif isinstance(value, dict):
            values.extend([clean_text(x) for x in value.values() if clean_text(x)])

    return values


def infer_layer8_priority_metadata(canonical):
    """
    Return `(priority, admin_level)` using stored Layer 8 values first and then
    the source-layer priority rules.
    """
    info = canonical_location_info(canonical)

    if not info:
        return 1, "other"

    stored_admin = clean_text(info.get("admin_level")).lower()
    stored_priority = safe_int(info.get("priority"), 0)

    best_priority = stored_priority if stored_priority > 0 else 1
    best_admin = stored_admin if stored_admin else "other"

    admin_priority = {
        "admin_all": 9,
        "place": 9,
        "road": 8,
        "traffic": 7,
        "adm3": 6,
        "adm2": 5,
        "adm1": 4,
        "natural": 3,
        "poi": 2,
        "adm0": 1,
        "other": 1,
    }

    if stored_admin in admin_priority and admin_priority[stored_admin] > best_priority:
        best_priority = admin_priority[stored_admin]

    for layer_name in collect_layer8_layer_names(info):
        p, level = infer_priority_from_layer_name(layer_name)

        if p > best_priority:
            best_priority = p
            best_admin = level

        elif p == best_priority and best_admin in ["", "other"]:
            best_admin = level

    if not best_admin:
        best_admin = "other"

    return best_priority, best_admin


# Layer 8 can contain administrative polygons (governorate/district/area) in
# addition to point locations. These must still be accepted as explicit query
# locations. Example: عكار may exist as an admin polygon, not a point; it must
# not be ignored and replaced by the strongest category-only Layer 9 event.
ADMIN_OR_AREA_LEVELS = {
    "admin_all",
    "place",
    "adm3",
    "adm2",
    "adm1",
    "adm0",
    "natural",
}

# Lebanon-focused safety boundary.
# The Intelligence Explorer is a CNRS-L Lebanon platform, so a Layer 8 alias
# must not resolve to a foreign administrative polygon/POI if its coordinates
# are outside Lebanon. This fixes cases such as Arabic عكار being attached to
# a foreign admin polygon and then displayed as Jakarta in EN/FR.
LEBANON_LAT_MIN = 32.95
LEBANON_LAT_MAX = 34.85
LEBANON_LON_MIN = 35.00
LEBANON_LON_MAX = 36.85

FOREIGN_DISPLAY_BLOCKLIST = {
    "jakarta",
    "indonesia",
    "special capital region",
    "daerah khusus ibukota",
    "java",
    "malaysia",
    "syria",
    "damascus",
    "palestine",
    "gaza",
    "israel",
}


def is_exact_country_name(name):
    key = normalize_key(name)
    return key in COUNTRY_NAME_KEYS


def is_country_canonical(canonical):
    return clean_text(canonical).upper() in COUNTRY_CANONICALS


def should_exclude_location(name=None, canonical=None):
    """
    Exclude true country-level labels and custom unwanted location names.

    Important: do NOT exclude specific POIs containing the word Lebanon,
    such as مصرف لبنان or Electricité du Liban. Those are not country-level
    incident locations even if a noisy alias dictionary maps them to LIBAN.

    To block future bad locations, edit CUSTOM_EXCLUDED_LOCATION_NAMES or
    CUSTOM_EXCLUDED_LOCATION_CANONICALS above.
    """
    name_key = normalize_key(name)
    canonical_key = clean_text(canonical).upper()

    # Custom standalone wrong location names.
    # Example: "United" from noisy aliases becomes name_key == "united".
    if name_key in CUSTOM_EXCLUDED_LOCATION_NAMES:
        return True

    # Custom Layer 8 canonical keys.
    if canonical_key in CUSTOM_EXCLUDED_LOCATION_CANONICALS:
        return True

    if is_exact_country_name(name):
        return True

    if canonical and is_country_canonical(canonical) and not clean_text(name):
        return True

    if canonical and is_country_canonical(canonical) and is_exact_country_name(name):
        return True

    return False


def is_weak_generic_alias(alias_key):
    alias_key = normalize_key(alias_key)

    if not alias_key:
        return True

    if alias_key in WEAK_GENERIC_ALIAS_KEYS:
        return True

    tokens = alias_key.split()

    # One-word generic institutional terms are not enough to identify a location.
    if len(tokens) == 1 and alias_key in {
        "مصرف", "بنك", "مرفا", "مرفأ", "ميناء",
        "bank", "banque", "port", "harbor", "harbour",
        "hospital", "school", "university", "road", "street", "rue",
    }:
        return True

    return False





def alias_too_broad_for_canonical(alias_key, canonical):
    """
    Decide whether an alias is too broad for a canonical key.

    It respects the Layer 8 priority system:
    - one-word aliases are allowed for high-priority administrative/place layers;
    - one-word aliases are blocked for POIs/institutions/businesses.
    """
    alias_key = normalize_key(alias_key)
    canonical = clean_text(canonical).upper()

    if not alias_key or not canonical:
        return True

    if len(alias_key.split()) > 1:
        return False

    priority, admin_level = infer_layer8_priority_metadata(canonical)

    if canonical_is_poi(canonical):
        return True

    if admin_level in ADMIN_OR_AREA_LEVELS:
        return False

    if priority >= 6:
        return False

    canonical_simple = normalize_key(canonical.replace("_", " ").replace("-", " "))
    canonical_tokens = canonical_simple.split()

    if len(canonical_tokens) <= 1:
        return False

    return True


def canonical_admin_level(canonical):
    _priority, admin_level = infer_layer8_priority_metadata(canonical)
    return clean_text(admin_level).lower()


def canonical_priority(canonical):
    priority, _admin_level = infer_layer8_priority_metadata(canonical)
    return safe_int(priority, 1)

def canonical_source_layers(canonical):
    info = canonical_location_info(canonical)
    layers = info.get("source_layers", []) or []

    if isinstance(layers, str):
        return [layers]

    if isinstance(layers, list):
        return [clean_text(x) for x in layers if clean_text(x)]

    return []


def canonical_is_poi(canonical):
    admin_level = canonical_admin_level(canonical)

    if admin_level == "poi":
        return True

    joined_layers = " ".join(canonical_source_layers(canonical)).lower()
    return "pois" in joined_layers


def canonical_is_operational_location(canonical):
    """
    True when a Layer 8 canonical is safe to display as an incident location.

    Operational rule for the Intelligence Explorer:
    - Use cities, villages, governorates, districts, roads, borders, ports,
      airports, and other operational geographic areas.
    - Do NOT use POIs/institutions/actors as incident locations.

    This fixes cases where "Red Cross" / "الصليب الأحمر" was correctly
    detected as an actor/medical responder, but was also incorrectly displayed
    as a second location beside Port of Beirut.
    """
    canonical = clean_text(canonical)

    if not canonical:
        return False

    if is_country_canonical(canonical):
        return False

    if not canonical_is_lebanon_scoped(canonical):
        return False

    if canonical_is_poi(canonical):
        return False

    return True


def raw_location_is_operational(raw_name, canonical=None):
    raw_name = strip_location_prefix(raw_name)
    canonical = clean_text(canonical) or canonical_location_key(raw_name)

    if not raw_name and not canonical:
        return False

    if should_exclude_location(raw_name, canonical):
        return False

    if canonical:
        return canonical_is_operational_location(canonical)

    # Unknown raw explicit locations are allowed because they may be local
    # administrative names not present in Layer 8 yet. Known POIs are blocked
    # above through their canonical.
    return True


def canonical_safe_for_broad_filter(canonical):
    if not canonical or is_country_canonical(canonical):
        return False

    admin_level = canonical_admin_level(canonical)

    if canonical_is_poi(canonical):
        return False

    if admin_level in LOCATION_FILTER_SAFE_ADMIN_LEVELS:
        return True

    # Keep unknown non-POI canonicals usable, but never use them to expand to
    # hundreds of unrelated POI aliases.
    return canonical_priority(canonical) >= 6


def canonical_distance_km(a_lat, a_lon, b_lat, b_lon):
    if a_lat is None or a_lon is None or b_lat is None or b_lon is None:
        return None

    try:
        return math.sqrt(((float(a_lat) - float(b_lat)) * 111) ** 2 + ((float(a_lon) - float(b_lon)) * 90) ** 2)
    except Exception:
        return None


def is_inside_lebanon_bbox(lat, lon):
    lat = safe_float(lat)
    lon = safe_float(lon)

    if lat is None or lon is None:
        return False

    return (
        LEBANON_LAT_MIN <= lat <= LEBANON_LAT_MAX
        and LEBANON_LON_MIN <= lon <= LEBANON_LON_MAX
    )


def iter_numeric_coordinate_pairs(value):
    """
    Walk an unknown Layer 8 coordinate payload and return numeric coordinate
    pairs. It supports simple [lon, lat] points and nested polygon rings.
    """
    pairs = []

    if isinstance(value, (list, tuple)):
        if (
            len(value) >= 2
            and isinstance(value[0], (int, float))
            and isinstance(value[1], (int, float))
        ):
            pairs.append((value[0], value[1]))
            return pairs

        for item in value:
            pairs.extend(iter_numeric_coordinate_pairs(item))

    elif isinstance(value, dict):
        for item in value.values():
            pairs.extend(iter_numeric_coordinate_pairs(item))

    return pairs


def canonical_coordinate_payload_status(canonical):
    """
    Returns one of:
    - 'lebanon': at least one representative coordinate lies inside Lebanon.
    - 'foreign': coordinates exist, but none of them are inside Lebanon.
    - 'unknown': no usable coordinates were found.

    This is a safety filter, not a translation rule. It prevents Layer 8 alias
    collisions from showing foreign places in the Lebanon operational platform.
    """
    info = canonical_location_info(canonical)

    if not info:
        return "unknown"

    pairs = []

    for key in [
        "coordinates",
        "geometry",
        "geom",
        "centroid",
        "center",
        "point",
        "representative_point",
        "bbox",
    ]:
        if key in info:
            pairs.extend(iter_numeric_coordinate_pairs(info.get(key)))

    for lat_key, lon_key in [
        ("latitude", "longitude"),
        ("lat", "lon"),
        ("lat", "lng"),
        ("center_lat", "center_lon"),
        ("centroid_lat", "centroid_lon"),
        ("mean_lat", "mean_lon"),
    ]:
        if lat_key in info and lon_key in info:
            pairs.append((info.get(lat_key), info.get(lon_key)))

    if not pairs:
        return "unknown"

    for a, b in pairs:
        lat, lon = infer_lebanon_lat_lon_pair(a, b)
        if lat is not None and lon is not None and is_inside_lebanon_bbox(lat, lon):
            return "lebanon"

    return "foreign"


def canonical_is_lebanon_scoped(canonical):
    """
    True if a Layer 8 canonical is safe to use inside the Lebanon platform.
    Unknown-coordinate Lebanese admin records are allowed, but records with
    explicit foreign coordinates or known foreign labels are rejected.
    """
    canonical = clean_text(canonical)

    if not canonical:
        return False

    if is_country_canonical(canonical):
        return False

    key = normalize_key(canonical.replace("_", " ").replace("-", " "))
    if any(bad in key for bad in FOREIGN_DISPLAY_BLOCKLIST):
        return False

    status = canonical_coordinate_payload_status(canonical)

    if status == "foreign":
        return False

    return True


def display_candidate_safe_for_canonical(candidate, canonical):
    candidate = strip_location_prefix(candidate)
    canonical = clean_text(canonical)

    if not candidate:
        return False

    if is_exact_country_name(candidate):
        return False

    key = normalize_key(candidate)

    if any(bad in key for bad in FOREIGN_DISPLAY_BLOCKLIST):
        return False

    target = clean_text(LAYER8_ALIAS_DICTIONARY.get(key))

    # If Layer 8 explicitly says this alias belongs to another canonical, do not
    # use it as a display name for the current canonical. This prevents mixed
    # alias groups from leaking a foreign/nearby name into Akkar/Beirut/etc.
    if target and canonical and target.upper() != canonical.upper():
        return False

    return True


def safe_display_candidates_for_canonical(candidates, canonical):
    return [
        item
        for item in unique_names(candidates or [])
        if display_candidate_safe_for_canonical(item, canonical)
    ]


# ==========================================================
# LABELS / CONSTANTS
# ==========================================================

THREAT_ORDER = {
    "VERY_LOW": 1,
    "LOW": 2,
    "MEDIUM": 3,
    "HIGH": 4,
    "CRITICAL": 5,
}

THREAT_LABELS = {
    "VERY_LOW": {
        "en": "Very Low",
        "ar": "منخفض جدًا",
        "fr": "Très faible",
    },
    "LOW": {
        "en": "Low",
        "ar": "منخفض",
        "fr": "Faible",
    },
    "MEDIUM": {
        "en": "Medium",
        "ar": "متوسط",
        "fr": "Moyen",
    },
    "HIGH": {
        "en": "High",
        "ar": "مرتفع",
        "fr": "Élevé",
    },
    "CRITICAL": {
        "en": "Critical",
        "ar": "حرج",
        "fr": "Critique",
    },
}

CATEGORY_LABELS = {
    "military_airstrike": {
        "en": "Military Airstrike",
        "ar": "غارة عسكرية",
        "fr": "Frappe militaire",
    },
    "military_threat_warning": {
        "en": "Military Threat Warning",
        "ar": "تحذير عسكري",
        "fr": "Alerte militaire",
    },
    "armed_clash": {
        "en": "Armed Clash",
        "ar": "اشتباك مسلح",
        "fr": "Affrontement armé",
    },
    "firearm_incident": {
        "en": "Firearm Incident",
        "ar": "إطلاق نار",
        "fr": "Incident par arme à feu",
    },
    "industrial_explosion": {
        "en": "Industrial Explosion",
        "ar": "انفجار صناعي",
        "fr": "Explosion industrielle",
    },
    "explosive_attack": {
        "en": "Explosive Attack",
        "ar": "هجوم انفجاري",
        "fr": "Attaque explosive",
    },
    "urban_fire": {
        "en": "Urban Fire",
        "ar": "حريق حضري",
        "fr": "Incendie urbain",
    },
    "wildfire": {
        "en": "Wildfire",
        "ar": "حريق أحراج",
        "fr": "Feu de forêt",
    },
    "flood": {
        "en": "Flood",
        "ar": "فيضان",
        "fr": "Inondation",
    },
    "storm": {
        "en": "Storm",
        "ar": "عاصفة",
        "fr": "Tempête",
    },
    "road_transport_accident": {
        "en": "Road Transport Accident",
        "ar": "حادث سير",
        "fr": "Accident de la route",
    },
    "civil_unrest_protest": {
        "en": "Civil Unrest / Protest",
        "ar": "احتجاج أو اضطراب مدني",
        "fr": "Manifestation / trouble civil",
    },
    "earthquake": {
        "en": "Earthquake",
        "ar": "زلزال",
        "fr": "Séisme",
    },
    "epidemic": {
        "en": "Epidemic",
        "ar": "وباء",
        "fr": "Épidémie",
    },
    "pollution_event": {
        "en": "Pollution Event",
        "ar": "حادث تلوث",
        "fr": "Événement de pollution",
    },
    "structural_collapse": {
        "en": "Structural Collapse",
        "ar": "انهيار مبنى",
        "fr": "Effondrement structurel",
    },
    "hazardous_material_release": {
        "en": "Hazardous Material Release",
        "ar": "تسرب مواد خطرة",
        "fr": "Rejet de matières dangereuses",
    },
}

CATEGORY_KEYWORDS = {
    "military_airstrike": [
        "غارة",
        "قصف",
        "استهداف",
        "طيران",
        "مسيرة",
        "airstrike",
        "strike",
        "raid",
        "frappe",
        "bombardement",
    ],
    "military_threat_warning": [
        "انذار",
        "إنذار",
        "تحذير",
        "تهديد",
        "اخلاء",
        "warning",
        "threat",
        "evacuation",
        "alerte",
    ],
    "armed_clash": [
        "اشتباك",
        "اشتباكات",
        "مواجهات",
        "clash",
        "clashes",
        "fighting",
        "affrontement",
    ],
    "firearm_incident": [
        "اطلاق نار",
        "إطلاق نار",
        "رصاص",
        "shooting",
        "gunfire",
        "fusillade",
    ],
    "industrial_explosion": [
        "انفجار",
        "دوي انفجار",
        "explosion",
        "blast",
        "déflagration",
    ],
    "explosive_attack": [
        "عبوة",
        "تفجير",
        "قنبلة",
        "bomb",
        "ied",
        "explosive attack",
    ],
    "urban_fire": [
        "حريق",
        "النيران",
        "الدخان",
        "fire",
        "blaze",
        "incendie",
    ],
    "wildfire": [
        "حريق احراج",
        "حريق أحراج",
        "حريق غابات",
        "wildfire",
        "forest fire",
    ],
    "flood": [
        "سيول",
        "فيضانات",
        "فيضان",
        "flood",
        "flooding",
        "inondation",
    ],
    "storm": [
        "عاصفة",
        "رياح",
        "امطار غزيرة",
        "storm",
        "heavy rain",
        "tempête",
    ],
    "road_transport_accident": [
        "حادث سير",
        "تصادم",
        "دهس",
        "road accident",
        "car accident",
        "collision",
        "crash",
    ],
    "civil_unrest_protest": [
        "احتجاج",
        "تظاهرة",
        "اعتصام",
        "قطع طريق",
        "protest",
        "demonstration",
        "manifestation",
    ],
    "earthquake": [
        "زلزال",
        "هزة",
        "earthquake",
        "tremor",
        "séisme",
    ],
    "epidemic": [
        "وباء",
        "فيروس",
        "epidemic",
        "outbreak",
        "virus",
    ],
    "pollution_event": [
        "تلوث",
        "تسرب",
        "نفايات",
        "pollution",
        "contamination",
    ],
    "structural_collapse": [
        "انهيار مبنى",
        "انهيار",
        "collapse",
        "building collapse",
        "effondrement",
    ],
    "hazardous_material_release": [
        "مواد خطرة",
        "تسرب غاز",
        "غاز",
        "hazardous",
        "chemical leak",
        "gas leak",
    ],
}

ACTOR_KEYWORDS = {
    "Israel": [
        "اسرائيل",
        "إسرائيل",
        "العدو الاسرائيلي",
        "الجيش الاسرائيلي",
        "الجيش الإسرائيلي",
        "israel",
        "israeli",
        "israeli army",
        "idf",
        "tsahal",
    ],
    "Hezbollah": [
        "حزب الله",
        "المقاومة الاسلامية",
        "hezbollah",
    ],
    "Lebanese Army": [
        # Keep this specific. Do NOT use generic words like "military" or
        # standalone "army", because queries such as "Military airstrike" were
        # being incorrectly displayed as actor = Lebanese Army.
        "الجيش اللبناني",
        "lebanese army",
        "l’armée libanaise",
        "armee libanaise",
    ],
    "Police": [
        "قوى الامن",
        "الشرطة",
        "police",
        "security forces",
    ],
    "Civil Defense": [
        "الدفاع المدني",
        "civil defense",
    ],
    "Red Cross": [
        "الصليب الاحمر",
        "صليب احمر",
        "red cross",
    ],
}

CASUALTY_KEYWORDS = {
    "killed": [
        "قتيل",
        "قتلى",
        "استشهد",
        "شهيد",
        "dead",
        "killed",
        "fatalities",
        "deaths",
        "mort",
        "morts",
        "tué",
        "tués",
        "tue",
        "tues",
    ],
    "injured": [
        "جريح",
        "جرحى",
        "جرحي",
        "مصاب",
        "مصابين",
        "اصابة",
        "إصابة",
        "اصابات",
        "إصابات",
        "injured",
        "injury",
        "injuries",
        "wounded",
        "wounds",
        "hurt",
        "blessé",
        "blessés",
        "blesse",
        "blesses",
    ],
    "missing": [
        "مفقود",
        "مفقودين",
        "missing",
        "disparu",
    ],
}

MEDICAL_KEYWORDS = {
    "ambulance": [
        "اسعاف",
        "إسعاف",
        "صليب احمر",
        "red cross",
        "ambulance",
    ],
    "hospital": [
        "مستشفى",
        "مستشفيات",
        "hospital",
        "hôpital",
    ],
    "civil_defense": [
        "الدفاع المدني",
        "civil defense",
    ],
}


# ==========================================================
# OPTIONAL MULTILINGUAL KEYWORD FILE ENGINE
# ==========================================================

# These files are the same keyword dictionaries used in the data pipeline.
# They are optional at runtime: if the project is deployed on a server without
# the local OneDrive path, the backend keeps working using the built-in fallback
# dictionaries above.
KEYWORD_FILE_CANDIDATE_PATHS = [
    os.getenv("INCIDENT_KEYWORDS_EN_PATH", ""),
    os.getenv("INCIDENT_KEYWORDS_FR_PATH", ""),
    os.getenv("INCIDENT_KEYWORDS_AR_PATH", ""),
    r"/app/data/Incident_Project/keywords/IncidentKeywords in ENGLISH.txt",
    r"/app/data/Incident_Project/keywords/IncidentKeywords in FRENCH.txt",
    r"/app/data/Incident_Project/keywords/IncidentKeywords using UNDRR and HIP standarization.txt",
    os.path.join(os.getcwd(), "IncidentKeywords in ENGLISH.txt"),
    os.path.join(os.getcwd(), "IncidentKeywords in FRENCH.txt"),
    os.path.join(os.getcwd(), "IncidentKeywords using UNDRR and HIP standarization.txt"),
    os.path.join(os.getcwd(), "keywords", "IncidentKeywords in ENGLISH.txt"),
    os.path.join(os.getcwd(), "keywords", "IncidentKeywords in FRENCH.txt"),
    os.path.join(os.getcwd(), "keywords", "IncidentKeywords using UNDRR and HIP standarization.txt"),
]

_EXTERNAL_KEYWORDS_LOADED = False
_EXTERNAL_INCIDENT_KEYWORDS = {}
_EXTERNAL_CASUALTY_KEYWORDS = {}
_EXTERNAL_MEDICAL_KEYWORDS = {}
_EXTERNAL_ACTOR_KEYWORDS = {}

ENTITY_LABELS = {
    "ngo_association": {"en": "NGO / Association", "ar": "جمعية أو منظمة", "fr": "ONG / association"},
    "red_cross": {"en": "Red Cross", "ar": "الصليب الأحمر", "fr": "Croix-Rouge"},
    "civil_defense": {"en": "Civil Defense", "ar": "الدفاع المدني", "fr": "Défense civile"},
    "fire_brigade": {"en": "Firefighting Teams", "ar": "فرق الإطفاء", "fr": "Équipes de pompiers"},
    "police": {"en": "Police / Security Forces", "ar": "الشرطة أو قوى الأمن", "fr": "Police / forces de sécurité"},
    "military": {"en": "Lebanese Army", "ar": "الجيش اللبناني", "fr": "Armée libanaise"},
    "municipality": {"en": "Municipality", "ar": "بلدية", "fr": "Municipalité"},
    "ministry": {"en": "Ministry", "ar": "وزارة", "fr": "Ministère"},
    "emergency_medical_response": {"en": "Emergency Medical Response", "ar": "استجابة إسعافية", "fr": "Réponse médicale d’urgence"},
    "hospital_care": {"en": "Hospital Care", "ar": "رعاية مستشفوية", "fr": "Soins hospitaliers"},
    "ambulance": {"en": "Ambulance", "ar": "إسعاف", "fr": "Ambulance"},
    "hospital": {"en": "Hospital", "ar": "مستشفى", "fr": "Hôpital"},
    "killed": {"en": "Fatalities Mentioned", "ar": "إشارة إلى قتلى", "fr": "Décès mentionnés"},
    "injured": {"en": "Injuries Mentioned", "ar": "إشارة إلى جرحى", "fr": "Blessés mentionnés"},
    "missing": {"en": "Missing Persons Mentioned", "ar": "إشارة إلى مفقودين", "fr": "Disparus mentionnés"},
}


ENTITY_TYPE_PRIORITY = {
    "Detected Actor": 100,
    "Medical / Response": 90,
    "Casualty Signal": 80,
    "Database Actor Tag": 50,
}

ENTITY_IDENTITY_ALIASES = {
    "civil_defense": [
        "civil_defense", "civil defense", "defense civile", "défense civile",
        "الدفاع المدني", "دفاع مدني"
    ],
    "fire_brigade": [
        "fire_brigade", "fire brigade", "firefighting teams", "firefighters",
        "fire department", "pompiers", "equipes de pompiers", "équipes de pompiers",
        "فرق الاطفاء", "فرق الإطفاء", "اطفاء", "إطفاء"
    ],
    "red_cross": [
        "red_cross", "red cross", "lebanese red cross", "croix rouge", "croix-rouge",
        "الصليب الاحمر", "الصليب الأحمر"
    ],
    "emergency_medical_response": [
        "emergency_medical_response", "emergency medical response", "ambulance", "paramedics",
        "medical team", "medical response", "اسعاف", "إسعاف", "استجابة اسعافية", "استجابة إسعافية"
    ],
    "hospital_care": [
        "hospital_care", "hospital care", "hospital", "hôpital", "hopital", "مستشفى", "رعاية مستشفوية"
    ],
    "killed": [
        "killed", "fatalities mentioned", "fatalities", "dead", "deaths", "victims",
        "قتلى", "قتيل", "ضحايا", "إشارة إلى قتلى", "اشارة الى قتلى"
    ],
    "injured": [
        "injured", "injuries mentioned", "injuries", "wounded", "blessed", "blessés", "blesses",
        "جرحى", "جريح", "مصاب", "مصابين", "إشارة إلى جرحى", "اشارة الى جرحى"
    ],
    "missing": [
        "missing", "missing persons mentioned", "disappeared", "disparu", "disparus",
        "مفقود", "مفقودين", "إشارة إلى مفقودين", "اشارة الى مفقودين"
    ],
    "military": [
        "military", "lebanese army", "army", "armée libanaise", "armee libanaise", "الجيش اللبناني"
    ],
    "police": [
        "police", "police security forces", "security forces", "internal security forces",
        "الشرطة", "قوى الامن", "قوى الأمن"
    ],
    "ministry": [
        "ministry", "ministere", "ministère", "وزارة"
    ],
    "municipality": [
        "municipality", "municipal council", "municipalite", "municipalité", "بلدية"
    ],
    "ngo_association": [
        "ngo_association", "ngo association", "association", "organization", "organisation",
        "جمعية", "منظمة"
    ],
}


def canonical_entity_identity(value):
    """
    Return one stable entity identity independent of label language or source.

    This prevents the frontend from showing duplicated cards such as:
    - Civil Defense as Detected Actor
    - Civil Defense again as Medical / Response
    - civil_defense again as Database Actor Tag

    The displayed type still uses the highest-priority source, but the entity
    appears only once.
    """
    raw = clean_text(value)

    if not raw:
        return ""

    key = normalize_key(raw)

    # Direct key / known alias mapping.
    for canonical, aliases in ENTITY_IDENTITY_ALIASES.items():
        if key == normalize_key(canonical):
            return canonical
        for alias in aliases:
            if key == normalize_key(alias):
                return canonical

    # Match labels from ENTITY_LABELS in all supported languages.
    for canonical, labels in ENTITY_LABELS.items():
        if key == normalize_key(canonical):
            return canonical
        for label in labels.values():
            if key == normalize_key(label):
                return canonical

    return key


def entity_type_priority(entity_type):
    return ENTITY_TYPE_PRIORITY.get(clean_text(entity_type), 10)


def label_entity_from_identity(identity, fallback_name, lang="en"):
    if identity in ENTITY_LABELS:
        return label_entity(identity, lang)
    return clean_text(fallback_name)


def merge_keyword_dict(target, source):
    if not isinstance(source, dict):
        return target

    for key, values in source.items():
        key = clean_text(key)
        if not key:
            continue

        if isinstance(values, dict):
            if key not in target or not isinstance(target.get(key), dict):
                target[key] = {}
            merge_keyword_dict(target[key], values)
        elif isinstance(values, (list, tuple, set)):
            target.setdefault(key, [])
            for item in values:
                item = clean_text(item)
                if item and normalize_key(item) not in [normalize_key(x) for x in target[key]]:
                    target[key].append(item)

    return target


def flatten_incident_keyword_tree(tree):
    flat = {}
    if not isinstance(tree, dict):
        return flat

    for _level1, subcats in tree.items():
        if not isinstance(subcats, dict):
            continue
        for subcat, keywords in subcats.items():
            if isinstance(keywords, (list, tuple, set)):
                flat.setdefault(clean_text(subcat), [])
                for kw in keywords:
                    kw = clean_text(kw)
                    if kw and normalize_key(kw) not in [normalize_key(x) for x in flat[clean_text(subcat)]]:
                        flat[clean_text(subcat)].append(kw)
    return flat


def extract_assignment_literal(file_text, attr_name):
    """Extract a self.<attr_name> = {...} dictionary literal from a txt/python file."""
    pattern = f"self.{attr_name}"
    pos = file_text.find(pattern)
    if pos < 0:
        return None

    eq = file_text.find("=", pos)
    if eq < 0:
        return None

    start = file_text.find("{", eq)
    if start < 0:
        return None

    depth = 0
    quote = None
    escape = False

    for i in range(start, len(file_text)):
        ch = file_text[i]

        if quote:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == quote:
                quote = None
            continue

        if ch in ["'", '"']:
            quote = ch
            continue

        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return file_text[start:i + 1]

    return None


def parse_keyword_file(path):
    result = {
        "incident_keywords": {},
        "casualty_keywords": {},
        "medical_response_keywords": {},
        "actor_keywords": {},
    }

    try:
        with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
            content = f.read()
    except Exception:
        return result

    # Normalize invisible hyphens that may break literal_eval in copied txt files.
    content = content.replace("\u2011", "-").replace("\u2010", "-").replace("\u2013", "-").replace("\u2014", "-")

    for attr in result.keys():
        literal = extract_assignment_literal(content, attr)
        if not literal:
            continue
        try:
            parsed = ast.literal_eval(literal)
            if isinstance(parsed, dict):
                result[attr] = parsed
        except Exception as e:
            print(f"[Intelligence] Could not parse {attr} from {path}: {e}")

    return result


def load_external_keyword_files():
    global _EXTERNAL_KEYWORDS_LOADED
    global _EXTERNAL_INCIDENT_KEYWORDS
    global _EXTERNAL_CASUALTY_KEYWORDS
    global _EXTERNAL_MEDICAL_KEYWORDS
    global _EXTERNAL_ACTOR_KEYWORDS

    if _EXTERNAL_KEYWORDS_LOADED:
        return

    _EXTERNAL_KEYWORDS_LOADED = True

    for path in KEYWORD_FILE_CANDIDATE_PATHS:
        if not path or not os.path.exists(path):
            continue

        parsed = parse_keyword_file(path)
        incident_flat = flatten_incident_keyword_tree(parsed.get("incident_keywords", {}))

        merge_keyword_dict(_EXTERNAL_INCIDENT_KEYWORDS, incident_flat)
        merge_keyword_dict(_EXTERNAL_CASUALTY_KEYWORDS, parsed.get("casualty_keywords", {}))
        merge_keyword_dict(_EXTERNAL_MEDICAL_KEYWORDS, parsed.get("medical_response_keywords", {}))
        merge_keyword_dict(_EXTERNAL_ACTOR_KEYWORDS, parsed.get("actor_keywords", {}))

        print("[Intelligence] Loaded keyword file:", path)


def merged_incident_keywords():
    load_external_keyword_files()
    merged = {}
    merge_keyword_dict(merged, CATEGORY_KEYWORDS)
    merge_keyword_dict(merged, _EXTERNAL_INCIDENT_KEYWORDS)
    return merged


def merged_casualty_keywords():
    load_external_keyword_files()
    merged = {}
    merge_keyword_dict(merged, CASUALTY_KEYWORDS)
    merge_keyword_dict(merged, _EXTERNAL_CASUALTY_KEYWORDS)
    return merged


def merged_medical_keywords():
    load_external_keyword_files()
    merged = {}
    merge_keyword_dict(merged, MEDICAL_KEYWORDS)
    merge_keyword_dict(merged, _EXTERNAL_MEDICAL_KEYWORDS)
    return merged


def merged_actor_keywords():
    load_external_keyword_files()
    merged = {}
    merge_keyword_dict(merged, ACTOR_KEYWORDS)
    merge_keyword_dict(merged, _EXTERNAL_ACTOR_KEYWORDS)
    return merged


def keyword_in_text(keyword, text_norm):
    keyword_norm = normalize_key(keyword)
    if not keyword_norm:
        return False

    # Word-boundary style matching after normalization.
    return f" {keyword_norm} " in f" {text_norm} "


def is_safe_actor_keyword(actor_key, keyword, query_norm):
    actor_key_norm = normalize_key(actor_key)
    keyword_norm = normalize_key(keyword)

    # Avoid the previous embarrassing mistake: generic "military" or "army"
    # in an incident type should not create a Lebanese Army actor.
    if actor_key_norm in {"military", "lebanese army", "الجيش اللبناني"}:
        safe_military_terms = {
            normalize_key("Lebanese Army"),
            normalize_key("الجيش اللبناني"),
            normalize_key("l'armée libanaise"),
            normalize_key("armée libanaise"),
            normalize_key("armee libanaise"),
        }
        if keyword_norm not in safe_military_terms:
            return False

    return keyword_in_text(keyword, query_norm)


def label_entity(entity_key, lang="en"):
    entity_key = clean_text(entity_key)
    labels = ENTITY_LABELS.get(entity_key)

    if labels:
        return labels.get(lang) or labels.get("en") or entity_key.replace("_", " ").title()

    return entity_key.replace("_", " ").title()


def detect_entities_from_keyword_files(query, context_text="", lang="en"):
    """
    Detect actors/responders/medical/casualty signals using the same multilingual
    keyword files as the extraction pipeline. These are entities, not locations.

    Important quality rule:
    - Actors/responders may be detected from the query + short selected context.
    - Casualty signals are detected from the query only. Otherwise an old
      historical evidence row can add unrelated "Fatalities Mentioned" or
      "Injuries Mentioned" to a query that never asked about casualties.
    - Entity identity is deduplicated independent of type/source.
    """
    lang = lang if lang in ["ar", "en", "fr"] else "en"
    query_clean = clean_text(query)
    context_clean = clean_text(context_text)

    combined_text_norm = normalize_key(f"{query_clean} {context_clean}")
    query_norm = normalize_key(query_clean)

    entities = []
    by_identity = {}

    def add_entity(key, type_label, color):
        identity = canonical_entity_identity(key)
        if not identity:
            return

        display_name = label_entity_from_identity(identity, key, lang)
        priority = entity_type_priority(type_label)
        existing = by_identity.get(identity)

        # Keep one entity card only. If the same entity appears from multiple
        # sources, keep the highest-priority interpretation.
        if existing and existing.get("priority", 0) >= priority:
            return

        by_identity[identity] = {
            "identity": identity,
            "name": display_name,
            "type": type_label,
            "color": color,
            "priority": priority,
        }

    for actor_key, keywords in merged_actor_keywords().items():
        for kw in keywords:
            if is_safe_actor_keyword(actor_key, kw, combined_text_norm):
                add_entity(actor_key, "Detected Actor", "text-red-400" if actor_key in ["Israel", "Hezbollah", "israel", "hezbollah"] else "text-teal-400")
                break

    for med_key, keywords in merged_medical_keywords().items():
        for kw in keywords:
            if keyword_in_text(kw, combined_text_norm):
                add_entity(med_key, "Medical / Response", "text-cyan-400")
                break

    for casualty_key, keywords in merged_casualty_keywords().items():
        for kw in keywords:
            if keyword_in_text(kw, query_norm):
                add_entity(casualty_key, "Casualty Signal", "text-orange-400")
                break

    for item in sorted(by_identity.values(), key=lambda x: x.get("priority", 0), reverse=True):
        item.pop("priority", None)
        item.pop("identity", None)
        entities.append(item)

    return entities


# ==========================================================
# BASIC HELPERS
# ==========================================================

def clean_text(value):
    if value is None:
        return ""

    value = str(value).strip()

    if value.lower() in ["", "none", "null", "nan"]:
        return ""

    value = re.sub(r"\s+", " ", value)

    return value.strip()


def normalize_key(value):
    """
    Layer-compatible normalizer used by Layer 8, Layer 12 ranking, and evidence filtering.

    It keeps the same Arabic light-normalization behavior used in the Layer 8 scripts,
    while also stripping Latin/French accents so queries such as blessés / blesses
    and Saïda / Saida match more reliably.
    """
    value = clean_text(value)

    if not value:
        return ""

    key = value.lower()

    # Strip French/Latin accents without breaking Arabic letters.
    key = "".join(
        ch for ch in unicodedata.normalize("NFKD", key)
        if not unicodedata.combining(ch)
    )

    # Arabic light normalization exactly in the spirit of Layer 8.
    key = key.replace("أ", "ا")
    key = key.replace("إ", "ا")
    key = key.replace("آ", "ا")
    key = key.replace("ٱ", "ا")
    key = key.replace("ة", "ه")
    key = key.replace("ى", "ي")
    key = key.replace("ؤ", "و")
    key = key.replace("ئ", "ي")
    key = key.replace("ـ", "")

    key = re.sub(r"[\u0610-\u061A\u064B-\u065F\u06D6-\u06ED]+", "", key)
    key = re.sub(r"[^\w\s\u0600-\u06FF-]", " ", key)
    key = re.sub(r"\s+", " ", key).strip()

    return key


def contains_arabic(value):
    return bool(re.search(r"[\u0600-\u06FF]", clean_text(value)))


def safe_float(value, default=None):
    try:
        if value is None:
            return default

        if isinstance(value, float) and math.isnan(value):
            return default

        return float(value)

    except Exception:
        return default


def safe_int(value, default=0):
    try:
        if value is None:
            return default

        return int(value)

    except Exception:
        return default


def iso_date(value):
    if value is None:
        return None

    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M")

    return str(value)


def safe_datetime(value):
    """Return a datetime object for stable sorting across SQL rows and Layer 12 pickle rows."""
    if value is None:
        return datetime.min

    if isinstance(value, datetime):
        return value

    if hasattr(value, "to_pydatetime"):
        try:
            return value.to_pydatetime()
        except Exception:
            pass

    text_value = clean_text(value)

    if not text_value:
        return datetime.min

    for fmt in [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%Y-%m-%dT%H:%M:%S",
    ]:
        try:
            return datetime.strptime(text_value[:19], fmt)
        except Exception:
            continue

    try:
        return datetime.fromisoformat(text_value.replace("Z", ""))
    except Exception:
        return datetime.min


def table_exists(table_name):
    cached = _TABLE_EXISTS_CACHE.get(table_name)

    if cached is not None:
        return cached

    try:
        exists = bool(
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

        _TABLE_EXISTS_CACHE[table_name] = exists
        return exists

    except Exception:
        db.session.rollback()
        _TABLE_EXISTS_CACHE[table_name] = False
        return False

def safe_scalar(sql, params=None, default=None):
    try:
        return db.session.execute(
            text(sql),
            params or {},
        ).scalar()

    except Exception:
        db.session.rollback()
        return default


def safe_rows(sql, params=None):
    try:
        return db.session.execute(
            text(sql),
            params or {},
        ).mappings().all()

    except Exception:
        db.session.rollback()
        return []


def parse_jsonish(value):
    value = clean_text(value)

    if not value:
        return []

    try:
        parsed = json.loads(value)

        if isinstance(parsed, list):
            return parsed

        return [parsed]

    except Exception:
        pass

    cleaned = value.strip("{}[]")

    if not cleaned:
        return []

    return [
        x.strip().strip('"').strip("'")
        for x in cleaned.split(",")
        if x.strip()
    ]


# ==========================================================
# LAYER 8 KNOWLEDGE BASE ENGINE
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

            print("[Intelligence] Layer 8 KB loaded")
            print("[Intelligence] Path:", path)
            print("[Intelligence] Canonicals:", len(LAYER8_KB))
            print("[Intelligence] Aliases:", len(LAYER8_ALIAS_DICTIONARY))

            return True

        except Exception as e:
            print("[Intelligence] Failed to load Layer 8 KB:", path)
            print("[Intelligence] Error:", e)

    print("[Intelligence] WARNING: Layer 8 KB was not found.")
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
    """
    Builds a fast lookup: normalized alias -> canonical_location.

    Uses Layer 8 priority/admin-level logic when the same alias appears in
    multiple GeoJSON objects. This prevents weak POIs or noisy objects from
    winning over the intended operational location.
    """
    global _LOCATION_ALIAS_INDEX

    if _LOCATION_ALIAS_INDEX:
        return _LOCATION_ALIAS_INDEX

    load_layer8_knowledge_base()

    index = {}

    def canonical_quality_score(canonical, alias_key):
        priority = canonical_priority(canonical)
        admin_level = canonical_admin_level(canonical)
        score = priority * 100

        if canonical_is_poi(canonical):
            score -= 500

        if admin_level in ADMIN_OR_AREA_LEVELS:
            score += 80
        elif admin_level in {"road", "traffic"}:
            score += 40

        # A short alias is safe only when it belongs to an admin/place layer.
        if len(normalize_key(alias_key).split()) == 1 and admin_level not in ADMIN_OR_AREA_LEVELS and priority < 6:
            score -= 120

        return score

    def add_alias(alias_value, canonical, allow_override=True):
        alias_key = normalize_key(alias_value)
        canonical = clean_text(canonical)

        if not alias_key or not canonical:
            return

        if not canonical_is_lebanon_scoped(canonical):
            return

        if is_weak_generic_alias(alias_key):
            return

        if alias_too_broad_for_canonical(alias_key, canonical):
            return

        if is_country_canonical(canonical) and not is_exact_country_name(alias_key):
            return

        existing = index.get(alias_key)

        if not existing:
            index[alias_key] = canonical
            return

        if not allow_override:
            return

        new_score = canonical_quality_score(canonical, alias_key)
        existing_score = canonical_quality_score(existing, alias_key)

        if new_score > existing_score:
            index[alias_key] = canonical

    # 1) KB canonical and aliases first.
    for canonical, info in LAYER8_KB.items():
        canonical = clean_text(canonical)

        if not canonical or not canonical_is_lebanon_scoped(canonical):
            continue

        add_alias(canonical, canonical, allow_override=True)

        for alias in info.get("aliases", []) or []:
            add_alias(alias, canonical, allow_override=True)

    # 2) Alias dictionary as fallback, but still allowed to replace a weaker
    # existing alias if its Layer 8 priority is clearly better.
    for alias_key, canonical in LAYER8_ALIAS_DICTIONARY.items():
        add_alias(alias_key, canonical, allow_override=True)

    _LOCATION_ALIAS_INDEX = index
    return index

def canonical_location_key(name):
    """
    Raw location -> Layer 8 canonical.
    Example:
    الضاحية -> DAHIEH
    مرفأ طرابلس -> PORT_DE_TRIPOLI
    ميناء طرابلس -> PORT_DE_TRIPOLI
    قلعة طرابلس -> QALAAT_TARABLUS
    """
    name = strip_location_prefix(name)

    if not name:
        return ""

    index = build_location_alias_index()
    key = normalize_key(name)

    if key in index:
        canonical = index[key]
        if canonical_is_lebanon_scoped(canonical):
            return canonical

    return ""


def canonical_location_info(canonical):
    canonical = clean_text(canonical)

    if not canonical:
        return {}

    return LAYER8_KB.get(canonical, {}) or {}


def infer_lebanon_lat_lon_pair(a, b):
    """
    Layer 8 may store coordinates as [lon, lat] (GeoJSON style) or as
    separate latitude/longitude fields. Infer the order safely for Lebanon.
    """
    a = safe_float(a)
    b = safe_float(b)

    if a is None or b is None:
        return None, None

    # Lebanon lat ≈ 33-35, lon ≈ 35-37.
    if 32.0 <= a <= 35.5 and 34.0 <= b <= 37.5:
        return a, b

    if 34.0 <= a <= 37.5 and 32.0 <= b <= 35.5:
        return b, a

    return None, None


def canonical_lat_lon(canonical):
    """
    Return a representative coordinate for a Layer 8 canonical.

    Works for both point locations and administrative polygons. If a polygon is
    stored as nested GeoJSON coordinates, we average only coordinate pairs that
    are inside Lebanon, so foreign alias collisions cannot produce display/map
    points such as Jakarta.
    """
    info = canonical_location_info(canonical)

    if not info:
        return None, None

    # Direct numeric fields first.
    for lat_key, lon_key in [
        ("latitude", "longitude"),
        ("lat", "lon"),
        ("lat", "lng"),
        ("center_lat", "center_lon"),
        ("centroid_lat", "centroid_lon"),
        ("mean_lat", "mean_lon"),
    ]:
        lat = safe_float(info.get(lat_key))
        lon = safe_float(info.get(lon_key))
        if lat is not None and lon is not None and is_inside_lebanon_bbox(lat, lon):
            return lat, lon

    # Simple point or nested polygon payload.
    lebanon_points = []

    for key in [
        "coordinates",
        "geometry",
        "geom",
        "centroid",
        "center",
        "point",
        "representative_point",
    ]:
        if key not in info:
            continue

        for a, b in iter_numeric_coordinate_pairs(info.get(key)):
            lat, lon = infer_lebanon_lat_lon_pair(a, b)
            if lat is not None and lon is not None and is_inside_lebanon_bbox(lat, lon):
                lebanon_points.append((lat, lon))

    if lebanon_points:
        lat = sum(p[0] for p in lebanon_points) / len(lebanon_points)
        lon = sum(p[1] for p in lebanon_points) / len(lebanon_points)
        return lat, lon

    return None, None


# ==========================================================
# LAYER 8 RAW-NAME / COORDINATE SAFETY
# ==========================================================

MAX_LAYER9_COORD_MISMATCH_KM = 6.0


def canonical_coordinate_mismatch(canonical, lat=None, lon=None, max_km=MAX_LAYER9_COORD_MISMATCH_KM):
    """
    Detect when a Layer 9/database coordinate disagrees with the Layer 8
    canonical point/polygon.

    This protects cases like raw_name='bchamoun' being displayed as a nearby
    place (Ain Saade) only because Layer 9 stored a wrong/nearby coordinate.
    If a raw name exists, Layer 8 alias/name is the authority; coordinates are
    only supporting evidence, not a translation source.
    """
    canonical = clean_text(canonical)

    if not canonical or lat is None or lon is None:
        return False

    c_lat, c_lon = canonical_lat_lon(canonical)

    if c_lat is None or c_lon is None:
        return False

    d = canonical_distance_km(c_lat, c_lon, lat, lon)

    return d is not None and d > max_km


def preferred_layer8_coordinates(canonical, lat=None, lon=None):
    """
    Prefer Layer 8 representative coordinates when Layer 9/database coordinates
    are missing or clearly inconsistent with the canonical location.
    """
    canonical = clean_text(canonical)
    lat = safe_float(lat)
    lon = safe_float(lon)

    if not canonical:
        return lat, lon

    c_lat, c_lon = canonical_lat_lon(canonical)

    if c_lat is None or c_lon is None:
        return lat, lon

    if lat is None or lon is None:
        return c_lat, c_lon

    d = canonical_distance_km(c_lat, c_lon, lat, lon)

    if d is None or d > MAX_LAYER9_COORD_MISMATCH_KM:
        return c_lat, c_lon

    return lat, lon


def raw_name_is_explicit_specific(raw_name):
    raw_name = strip_location_prefix(raw_name)

    if not raw_name:
        return False

    if is_exact_country_name(raw_name):
        return False

    if is_weak_generic_alias(normalize_key(raw_name)):
        return False

    return True


def safe_raw_fallback_display(raw_name, canonical, lang='en'):
    """
    Last safe fallback for a known raw location.

    If Layer 8 cannot provide a clean alias in the selected language, keeping
    the raw location is safer than borrowing a name from nearby coordinates.
    """
    raw_name = strip_location_prefix(raw_name)

    if raw_name:
        return raw_name

    if canonical:
        return prettify_canonical(canonical, lang)

    return ''


def prettify_canonical(canonical, lang="en"):
    canonical = clean_text(canonical)

    if not canonical:
        return ""

    if contains_arabic(canonical):
        return canonical

    words = canonical.replace("_", " ").replace("-", " ")
    words = re.sub(r"\s+", " ", words).strip()

    parts = words.split()

    if not parts:
        return ""

    # Generic canonical cleanup.
    # PORT_DE_TRIPOLI:
    #   EN -> Port of Tripoli
    #   FR -> Port de Tripoli
    if len(parts) >= 3 and parts[0].upper() == "PORT" and parts[1].upper() in ["DE", "OF"]:
        city = " ".join(p.capitalize() for p in parts[2:])

        if lang == "fr":
            return f"Port de {city}"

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


def alias_language(alias):
    """
    Lightweight language detector for Layer 8 aliases.

    The preferred solution is NOT manual translation. The system first tries
    explicit multilingual fields inside geojson_knowledge_base_v2.pkl, then
    uses language-specific names already present in the unified database at
    the same canonical location / coordinates.
    """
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
        " d'",
        " l'",
        "é",
        "è",
        "ê",
        "ë",
        "à",
        "â",
        "ç",
        "î",
        "ï",
        "ô",
        "ù",
        "û",
        "saint-",
        "sainte-",
        "eglise",
        "église",
        "municipalité",
        "commune",
        "arrondissement",
        "gouvernorat",
        "port de",
        "route de",
        "rue ",
        "avenue ",
    ]

    if any(marker in f" {lower} " for marker in french_markers):
        return "fr"

    return "en"


def collect_text_values(value):
    """
    Extract text values from unknown Layer 8 structures.

    The Layer 8 pickle may contain direct strings, lists, or nested dictionaries
    for multilingual names. This helper keeps the backend compatible with future
    KB structures without hard-coding locations.
    """
    values = []

    if value is None:
        return values

    if isinstance(value, str):
        v = strip_location_prefix(value)

        if v:
            values.append(v)

        return values

    if isinstance(value, (list, tuple, set)):
        for item in value:
            values.extend(collect_text_values(item))

        return values

    if isinstance(value, dict):
        for item in value.values():
            values.extend(collect_text_values(item))

        return values

    return values


def unique_names(values):
    clean_values = []
    seen = set()

    for value in values:
        value = strip_location_prefix(value)
        key = normalize_key(value)

        if value and key not in seen:
            clean_values.append(value)
            seen.add(key)

    return clean_values



def reverse_alias_names_for_language(canonical, lang="en"):
    """
    Return aliases from Layer 8 alias_dictionary that point to a canonical key.

    Important: geojson_knowledge_base_v2.pkl sometimes has a canonical entry
    whose aliases list is missing one language. Example from the user's KB:
    BEIRUT has aliases [Beirut, Beyrouth], but alias_dictionary still contains
    بيروت -> BEIRUT. Therefore the backend must use BOTH sources:
    - knowledge_base[canonical]["aliases"]
    - reverse(alias_dictionary)[canonical]

    This is not manual translation. It uses Layer 8's own multilingual alias
    dictionary as the language authority.
    """
    canonical = clean_text(canonical)
    lang = lang if lang in ["ar", "en", "fr"] else "en"

    if not canonical:
        return []

    cache_key = (canonical, lang)

    if cache_key in _REVERSE_ALIAS_LANG_CACHE:
        return _REVERSE_ALIAS_LANG_CACHE[cache_key]

    values = []

    for alias_key, target in LAYER8_ALIAS_DICTIONARY.items():
        if clean_text(target).upper() != canonical.upper():
            continue

        alias = strip_location_prefix(alias_key)

        if not alias or is_weak_generic_alias(normalize_key(alias)):
            continue

        if should_exclude_location(alias, target):
            continue

        if lang == "ar" and contains_arabic(alias):
            values.append(alias)

        elif lang in ["en", "fr"] and not contains_arabic(alias):
            if alias_language(alias) == lang:
                values.append(alias)

    # For EN/FR, the alias language detector can be conservative. Keep a Latin
    # fallback so French still has Beyrouth and English still has Beirut when
    # the marker-based detector is not enough.
    if not values and lang in ["en", "fr"]:
        for alias_key, target in LAYER8_ALIAS_DICTIONARY.items():
            if clean_text(target).upper() != canonical.upper():
                continue

            alias = strip_location_prefix(alias_key)

            if alias and not contains_arabic(alias) and not is_weak_generic_alias(normalize_key(alias)):
                values.append(alias)

    result = safe_display_candidates_for_canonical(values, canonical)
    _REVERSE_ALIAS_LANG_CACHE[cache_key] = result
    return result

def layer8_names_for_language(canonical, lang="en"):
    """
    Read multilingual names from Layer 8.

    Long-term rule:
    Layer 8 is the language authority, but the language evidence is split in
    two places:
    1. knowledge_base[canonical]["aliases"]
    2. alias_dictionary entries that point back to the same canonical.

    Example:
    - BEIRUT aliases list may contain only Beirut/Beyrouth.
    - alias_dictionary still contains بيروت -> BEIRUT.
    So Arabic display must use reverse alias_dictionary, not manual fixes.
    """
    canonical = clean_text(canonical)
    lang = lang if lang in ["ar", "en", "fr"] else "en"

    if not canonical:
        return []

    cache_key = (canonical, lang)

    if cache_key in _LAYER8_NAMES_LANG_CACHE:
        return _LAYER8_NAMES_LANG_CACHE[cache_key]

    info = canonical_location_info(canonical)
    values = []

    if info:
        direct_field_candidates = {
            "ar": [
                "name_ar",
                "arabic_name",
                "nameArabic",
                "arabic",
                "ar_name",
                "display_name_ar",
                "label_ar",
            ],
            "en": [
                "name_en",
                "english_name",
                "nameEnglish",
                "english",
                "en_name",
                "display_name_en",
                "label_en",
            ],
            "fr": [
                "name_fr",
                "french_name",
                "nameFrench",
                "french",
                "fr_name",
                "display_name_fr",
                "label_fr",
            ],
        }

        nested_field_candidates = [
            "names",
            "name",
            "labels",
            "label",
            "display_names",
            "display_name",
            "localized_names",
            "translations",
            "multilingual_names",
            "name_variants",
        ]

        for field in direct_field_candidates[lang]:
            if field in info:
                values.extend(collect_text_values(info.get(field)))

        for field in nested_field_candidates:
            block = info.get(field)

            if isinstance(block, dict):
                for lang_key in [
                    lang,
                    lang.upper(),
                    f"name_{lang}",
                    f"{lang}_name",
                    f"display_name_{lang}",
                    f"label_{lang}",
                ]:
                    if lang_key in block:
                        values.extend(collect_text_values(block.get(lang_key)))

        # Aliases stored directly inside KB.
        for alias in unique_names(info.get("aliases", []) or []):
            if lang == "ar" and contains_arabic(alias):
                values.append(alias)
            elif lang in ["en", "fr"] and not contains_arabic(alias) and alias_language(alias) == lang:
                values.append(alias)

    # Critical fallback: reverse Layer 8 alias dictionary.
    # This recovers Arabic names when the KB aliases list lacks Arabic entries.
    values.extend(reverse_alias_names_for_language(canonical, lang))

    result = safe_display_candidates_for_canonical(values, canonical)
    _LAYER8_NAMES_LANG_CACHE[cache_key] = result
    return result

def all_layer8_names(canonical):
    """
    Return every known Layer 8 display name/alias for a canonical location.
    Includes both KB aliases and reverse alias_dictionary aliases.
    """
    canonical = clean_text(canonical)

    if not canonical:
        return []

    if canonical in _ALL_LAYER8_NAMES_CACHE:
        return _ALL_LAYER8_NAMES_CACHE[canonical]

    info = canonical_location_info(canonical)

    values = [canonical]

    if info:
        for key, value in info.items():
            if key in [
                "aliases",
                "names",
                "name",
                "labels",
                "label",
                "display_names",
                "display_name",
                "localized_names",
                "translations",
                "multilingual_names",
                "name_variants",
                "name_ar",
                "name_en",
                "name_fr",
                "arabic_name",
                "english_name",
                "french_name",
            ]:
                values.extend(collect_text_values(value))

    for alias_key, target in LAYER8_ALIAS_DICTIONARY.items():
        if clean_text(target).upper() == canonical.upper():
            alias = strip_location_prefix(alias_key)
            if alias and not is_weak_generic_alias(normalize_key(alias)):
                values.append(alias)

    result = safe_display_candidates_for_canonical(values, canonical)
    _ALL_LAYER8_NAMES_CACHE[canonical] = result
    return result


def best_name_from_candidates(candidates, lang="en", raw_name="", canonical=""):
    """
    Pick the cleanest display name from Layer 8 candidates.

    Fixes the Port of Beirut / merefa issue without manually translating places:
    it prefers the alias whose semantic type matches the Layer 8 canonical/query.
    """
    candidates = safe_display_candidates_for_canonical(candidates, canonical)
    raw_key = normalize_key(raw_name)
    canonical_key = normalize_key(clean_text(canonical).replace("_", " ").replace("-", " "))
    pretty_key = normalize_key(prettify_canonical(canonical, lang))

    if not candidates:
        return ""

    if lang == "ar":
        arabic = [x for x in candidates if contains_arabic(x)]

        if arabic:
            for alias in arabic:
                if normalize_key(alias) == raw_key:
                    return alias

            raw_tokens = [t for t in raw_key.split() if t]
            raw_is_simple_place = (
                raw_key
                and not contains_arabic(raw_name)
                and len(raw_tokens) <= 2
                and not any(x in raw_key for x in [
                    "port", "harbor", "harbour", "airport", "bank", "banque",
                    "university", "hospital", "road", "street", "highway", "mall",
                    "embassy", "museum", "municipality", "ministry",
                ])
            )

            if raw_is_simple_place:
                place_like = [
                    x for x in arabic
                    if not is_exact_country_name(x)
                    and normalize_key(x) not in {"مرفا", "مرفأ", "ميناء", "مصرف", "بنك"}
                ]

                if place_like:
                    return sorted(
                        place_like,
                        key=lambda x: (
                            len(normalize_key(x).split()),
                            len(normalize_key(x)),
                        ),
                    )[0]

            raw_is_port = any(x in raw_key or x in canonical_key for x in ["port", "harbor", "harbour", "مرفا", "مرفأ", "ميناء"])
            raw_is_airport = any(x in raw_key or x in canonical_key for x in ["airport", "مطار"])
            raw_is_road = any(x in raw_key or x in canonical_key for x in ["road", "street", "highway", "route", "طريق", "شارع", "اوتوستراد"])

            def ar_score(x):
                key = normalize_key(x)
                tokens = key.split()

                country_penalty = 50 if is_exact_country_name(x) else 0
                generic_penalty = 20 if key in {"مرفا", "مرفأ", "ميناء", "مصرف", "بنك"} else 0

                specificity_bonus = min(len(tokens), 4) * 3
                length_bonus = min(len(x), 35) / 10

                port_bonus = 18 if raw_is_port and ("مرف" in key or "ميناء" in key) else 0
                port_city_bonus = 10 if raw_is_port and ("بيروت" in key or "طرابلس" in key or "صيدا" in key) else 0
                airport_bonus = 16 if raw_is_airport and "مطار" in key else 0
                road_bonus = 14 if raw_is_road and any(w in key for w in ["طريق", "شارع", "اوتوستراد"]) else 0

                return (
                    specificity_bonus
                    + length_bonus
                    + port_bonus
                    + port_city_bonus
                    + airport_bonus
                    + road_bonus
                    - generic_penalty
                    - country_penalty
                )

            return sorted(arabic, key=ar_score, reverse=True)[0]

        return candidates[0]

    latin = [x for x in candidates if not contains_arabic(x)]

    if latin:
        raw_is_port = any(x in raw_key or x in canonical_key for x in ["port", "harbor", "harbour", "merefa", "merfa", "marfa", "mrefa"])
        raw_is_airport = any(x in raw_key or x in canonical_key for x in ["airport"])
        raw_is_road = any(x in raw_key or x in canonical_key for x in ["road", "street", "highway", "route"])
        raw_is_bank = any(x in raw_key or x in canonical_key for x in ["bank", "banque", "central bank"])
        raw_is_hospital = any(x in raw_key or x in canonical_key for x in ["hospital", "hopital", "hôpital"])

        def latin_score(x):
            key = normalize_key(x)
            tokens = key.split()
            score = 0.0

            if pretty_key and key == pretty_key:
                score += 70

            raw_tokens = [t for t in raw_key.split() if len(t) >= 3]
            shared = len(set(raw_tokens).intersection(set(tokens)))
            score += shared * 8

            if raw_is_port:
                if "port" in tokens:
                    score += 45
                else:
                    score -= 35

            if raw_is_airport:
                if "airport" in tokens:
                    score += 40
                else:
                    score -= 25

            if raw_is_road:
                if any(t in tokens for t in ["road", "street", "highway", "route"]):
                    score += 32
                else:
                    score -= 18

            if raw_is_bank and any(t in tokens for t in ["bank", "banque"]):
                score += 28

            if raw_is_hospital and any(t in tokens for t in ["hospital", "hopital", "hôpital"]):
                score += 28

            if lang == "fr":
                if alias_language(x) == "fr":
                    score += 18
                if "beyrouth" in key:
                    score += 10
                if " de " in f" {key} " or " du " in f" {key} ":
                    score += 6
            else:
                if alias_language(x) == "en":
                    score += 18
                if "beirut" in key:
                    score += 10
                if " of " in f" {key} ":
                    score += 6

            if len(tokens) == 1:
                score -= 18

            if key in GENERIC_LATIN_LOCATION_NAMES or is_exact_country_name(x):
                score -= 50

            if key in {"merefa", "merefe", "marfa", "merfa", "mrefa"}:
                score -= 45

            if 2 <= len(tokens) <= 5:
                score += 8
            elif len(tokens) > 7:
                score -= 10

            return score

        best = sorted(latin, key=latin_score, reverse=True)[0]
        best_key = normalize_key(best)

        if (
            raw_is_port
            and ("port" not in best_key)
            and clean_text(canonical)
            and "port" in canonical_key
        ):
            return prettify_canonical(canonical, lang)

        return best

    return candidates[0]

def lookup_location_display_names_from_db(
    canonical=None,
    name=None,
    lat=None,
    lon=None,
    location_id=None,
    lang="en",
    limit=40,
):
    """
    Find the display name already used by the database in the requested language.

    Cached because this was the slowest part of the multilingual Layer 8 display:
    the same canonical/coordinate can be requested many times while building one
    Intelligence Explorer answer.
    """
    cache_key = (
        clean_text(canonical),
        normalize_key(name),
        round(float(lat), 4) if lat is not None else None,
        round(float(lon), 4) if lon is not None else None,
        clean_text(location_id),
        clean_text(lang),
        int(limit),
    )

    if cache_key in _LOCATION_DISPLAY_CACHE:
        return _LOCATION_DISPLAY_CACHE[cache_key]

    params = {
        "limit": limit,
    }

    clauses = []

    if location_id:
        clauses.append("location_id = :location_id")
        params["location_id"] = location_id

    if lat is not None and lon is not None:
        clauses.append("""
            (
                latitude IS NOT NULL
                AND longitude IS NOT NULL
                AND ABS(latitude - :lat) <= 0.015
                AND ABS(longitude - :lon) <= 0.015
            )
        """)
        params["lat"] = lat
        params["lon"] = lon

    alias_values = []

    if canonical:
        alias_values.extend(all_layer8_names(canonical))

    if name:
        alias_values.append(name)

    alias_values = safe_display_candidates_for_canonical(alias_values, canonical)[:60]

    if alias_values:
        alias_clauses = []

        for i, alias in enumerate(alias_values):
            key = f"alias_raw_{i}"
            params[key] = alias
            alias_clauses.append(f"LOWER(location_name) = LOWER(:{key})")

        clauses.append("(" + " OR ".join(alias_clauses) + ")")

    if not clauses:
        _LOCATION_DISPLAY_CACHE[cache_key] = []
        return []

    language_clause = ""

    if lang in ["ar", "en", "fr"]:
        language_clause = "AND LOWER(COALESCE(language, '')) = :display_lang"
        params["display_lang"] = lang

    rows = safe_rows(
        f"""
        SELECT
            location_name,
            COUNT(*) AS records
        FROM {UNIFIED_TABLE}
        WHERE is_incident = true
          AND location_name IS NOT NULL
          AND TRIM(location_name) <> ''
          {language_clause}
          AND (
              {" OR ".join(clauses)}
          )
        GROUP BY location_name
        ORDER BY COUNT(*) DESC
        LIMIT :limit
        """,
        params,
    )

    values = [
        strip_location_prefix(row.get("location_name"))
        for row in rows
        if strip_location_prefix(row.get("location_name"))
    ]

    if values:
        result = [v for v in unique_names(values) if not is_exact_country_name(v)]
        _LOCATION_DISPLAY_CACHE[cache_key] = result
        return result

    # Fallback without language filter: still useful if the language column is sparse.
    params.pop("display_lang", None)

    rows = safe_rows(
        f"""
        SELECT
            location_name,
            COUNT(*) AS records
        FROM {UNIFIED_TABLE}
        WHERE is_incident = true
          AND location_name IS NOT NULL
          AND TRIM(location_name) <> ''
          AND (
              {" OR ".join(clauses)}
          )
        GROUP BY location_name
        ORDER BY COUNT(*) DESC
        LIMIT :limit
        """,
        params,
    )

    result = [
        v for v in unique_names(
            [
                strip_location_prefix(row.get("location_name"))
                for row in rows
                if strip_location_prefix(row.get("location_name"))
            ]
        )
        if not is_exact_country_name(v)
    ]

    _LOCATION_DISPLAY_CACHE[cache_key] = result
    return result

def resolve_canonical_from_context(name=None, lat=None, lon=None, location_id=None):
    """
    Resolve a Layer 8 canonical key.

    Important rule:
    - Exact raw alias / location_id match has priority.
    - Coordinates must not override a specific raw name. This prevents cases
      like مصرف لبنان being displayed as لبنان, or Port of Beirut falling back
      to a nearby district because the coordinate is close.
    """
    raw_name = strip_location_prefix(name)

    cache_key = (
        normalize_key(raw_name),
        round(float(lat), 4) if lat is not None else None,
        round(float(lon), 4) if lon is not None else None,
        clean_text(location_id),
    )

    if cache_key in _CANONICAL_CONTEXT_CACHE:
        return _CANONICAL_CONTEXT_CACHE[cache_key]

    if location_id:
        loc_id = clean_text(location_id)

        if loc_id in LAYER8_KB and canonical_is_lebanon_scoped(loc_id):
            _CANONICAL_CONTEXT_CACHE[cache_key] = loc_id
            return loc_id

        loc_id_key = canonical_location_key(loc_id)

        if loc_id_key:
            _CANONICAL_CONTEXT_CACHE[cache_key] = loc_id_key
            return loc_id_key

    # 1) Exact Layer 8 alias/name match.
    canonical = canonical_location_key(raw_name)

    if canonical:
        _CANONICAL_CONTEXT_CACHE[cache_key] = canonical
        return canonical

    # 2) If a specific raw name exists, do NOT infer another canonical from
    # nearby coordinates. Keep the raw name instead of producing wrong aliases.
    if raw_name:
        _CANONICAL_CONTEXT_CACHE[cache_key] = ""
        return ""

    # 3) Only when there is no raw name, use DB variants around the coordinate.
    variants = lookup_location_variants_from_db(
        name=raw_name,
        lat=lat,
        lon=lon,
        location_id=location_id,
    )

    for variant in variants:
        canonical = canonical_location_key(variant)

        if canonical and not should_exclude_location(variant, canonical):
            _CANONICAL_CONTEXT_CACHE[cache_key] = canonical
            return canonical

    _CANONICAL_CONTEXT_CACHE[cache_key] = ""
    return ""

def choose_best_alias_for_language(
    canonical,
    lang="en",
    lat=None,
    lon=None,
    location_id=None,
    raw_name=None,
):
    """
    Choose display name using Layer 8 + database multilingual evidence.

    Critical safety rule:
    If a raw Layer 8/Layer 9 name is present (example: "bchamoun"), do NOT use
    nearby coordinates to translate/display it. Coordinates can be noisy in
    Layer 9. This was the reason bchamoun appeared as عين سعادة: the raw name
    was correct, but the coordinate fallback found another Arabic name nearby.

    Priority:
    1. Language-specific names inside geojson_knowledge_base_v2.pkl.
    2. Reverse Layer 8 alias dictionary names for the same canonical.
    3. Database names only by exact alias/canonical when raw_name is present.
       No coordinate lookup is allowed in that strict mode.
    4. Clean Layer 8 alias fallback.
    5. Raw-name fallback, then prettified canonical.
    """
    canonical = clean_text(canonical)

    if not canonical:
        return ""

    if not canonical_is_lebanon_scoped(canonical):
        return strip_location_prefix(raw_name) or ""

    lang = lang if lang in ["ar", "en", "fr"] else "en"
    raw_name = strip_location_prefix(raw_name)
    strict_raw_mode = raw_name_is_explicit_specific(raw_name)

    # 1) Direct language names from Layer 8 / reverse alias dictionary.
    layer8_lang_names = layer8_names_for_language(canonical, lang)

    if layer8_lang_names:
        return best_name_from_candidates(
            layer8_lang_names,
            lang,
            raw_name=raw_name,
            canonical=canonical,
        )

    # 2) Database names in the requested language.
    # If raw_name exists, DO NOT use lat/lon. Exact aliases are allowed;
    # coordinate-based language lookup is not, because it can jump to nearby
    # villages/POIs such as bchamoun -> عين سعادة.
    db_lang_names = lookup_location_display_names_from_db(
        canonical=canonical,
        name=raw_name,
        lat=None if strict_raw_mode else lat,
        lon=None if strict_raw_mode else lon,
        location_id=None if strict_raw_mode else location_id,
        lang=lang,
    )

    db_lang_names = [
        x
        for x in db_lang_names
        if (lang == "ar" and contains_arabic(x))
        or (lang in ["en", "fr"] and not contains_arabic(x))
    ]

    if db_lang_names:
        return best_name_from_candidates(
            db_lang_names,
            lang,
            raw_name=raw_name,
            canonical=canonical,
        )

    # 3) Alias language fallback from Layer 8.
    all_names = all_layer8_names(canonical)

    if lang == "ar":
        ar_aliases = [x for x in all_names if contains_arabic(x)]

        if ar_aliases:
            return best_name_from_candidates(
                ar_aliases,
                lang,
                raw_name=raw_name,
                canonical=canonical,
            )

    else:
        lang_aliases = [
            x
            for x in all_names
            if alias_language(x) == lang
            and not contains_arabic(x)
        ]

        if lang_aliases:
            return best_name_from_candidates(
                lang_aliases,
                lang,
                raw_name=raw_name,
                canonical=canonical,
            )

        latin_aliases = [
            x
            for x in all_names
            if not contains_arabic(x)
        ]

        if latin_aliases:
            return best_name_from_candidates(
                latin_aliases,
                lang,
                raw_name=raw_name,
                canonical=canonical,
            )

    # 4) Safe fallback.
    if strict_raw_mode:
        return safe_raw_fallback_display(raw_name, canonical, lang)

    return prettify_canonical(canonical, lang)

def localized_location(name, lang="en", lat=None, lon=None, location_id=None):
    """
    Main location display function.

    Long-term Layer 8 logic:
    1. Exact Layer 8 alias -> canonical -> language-specific alias.
    2. Country-level Lebanon/Liban/لبنان is excluded by returning "".
    3. If the raw name is specific but not in Layer 8, keep the raw name rather
       than replacing it using nearby coordinates.
    """
    name = strip_location_prefix(name)
    lang = lang if lang in ["ar", "en", "fr"] else "en"

    cache_key = (
        normalize_key(name),
        lang,
        round(float(lat), 4) if lat is not None else None,
        round(float(lon), 4) if lon is not None else None,
        clean_text(location_id),
    )

    if cache_key in _LOCALIZED_LOCATION_CACHE:
        return _LOCALIZED_LOCATION_CACHE[cache_key]

    if not name and not location_id and (lat is None or lon is None):
        _LOCALIZED_LOCATION_CACHE[cache_key] = ""
        return ""

    exact_canonical = canonical_location_key(name)

    if exact_canonical and not canonical_is_lebanon_scoped(exact_canonical):
        result = name
        _LOCALIZED_LOCATION_CACHE[cache_key] = result
        return result

    if exact_canonical:
        # True country-level Lebanon should not appear as an incident location.
        if should_exclude_location(name, exact_canonical):
            _LOCALIZED_LOCATION_CACHE[cache_key] = ""
            return ""

        # Noisy Layer 8 aliases sometimes map specific Lebanese institutions to
        # LIBAN. If the raw name is not exactly Lebanon, keep the raw specific
        # name instead of displaying country-level لبنان/Liban/Lebanon.
        if is_country_canonical(exact_canonical) and not is_exact_country_name(name):
            result = name
            _LOCALIZED_LOCATION_CACHE[cache_key] = result
            return result

        result = choose_best_alias_for_language(
            exact_canonical,
            lang,
            lat=lat,
            lon=lon,
            location_id=location_id,
            raw_name=name,
        )
        _LOCALIZED_LOCATION_CACHE[cache_key] = result
        return result

    # If no exact canonical is found, preserve specific raw Arabic names.
    # This avoids replacing مصرف لبنان by لبنان from a coordinate fallback.
    if name:
        # If Layer 8 has no safe canonical for this raw name, keep the raw
        # location instead of inventing a translated/foreign one. This is safer
        # for admin polygons that may lack EN/FR aliases.
        result = name

        _LOCALIZED_LOCATION_CACHE[cache_key] = result
        return result

    canonical = resolve_canonical_from_context(
        name=name,
        lat=lat,
        lon=lon,
        location_id=location_id,
    )

    if canonical and not is_country_canonical(canonical):
        result = choose_best_alias_for_language(
            canonical,
            lang,
            lat=lat,
            lon=lon,
            location_id=location_id,
            raw_name=name,
        )
        _LOCALIZED_LOCATION_CACHE[cache_key] = result
        return result

    _LOCALIZED_LOCATION_CACHE[cache_key] = ""
    return ""

def canonical_location_aliases(canonical):
    canonical = clean_text(canonical)

    if not canonical:
        return []

    values = all_layer8_names(canonical)

    return unique_names(values)


def location_group_key(name, lat=None, lon=None, location_id=None):
    """
    Used for cluster grouping.
    Same exact Layer 8 canonical = same map point.
    Country-level Lebanon is never used as a grouping key.
    """
    name = strip_location_prefix(name)

    canonical = canonical_location_key(name)

    if canonical and not should_exclude_location(name, canonical):
        if is_country_canonical(canonical) and not is_exact_country_name(name):
            return f"name:{normalize_key(name)}"
        return f"canonical:{canonical}"

    if location_id and not is_country_canonical(location_id):
        return f"id:{location_id}"

    if name:
        return f"name:{normalize_key(name)}"

    if lat is not None and lon is not None:
        return f"geo:{round(float(lat), 4)}:{round(float(lon), 4)}"

    return "unknown"

def location_group_key_fast(name, lat=None, lon=None, location_id=None):
    """
    Fast equivalent used during reranking over hundreds of rows.
    It avoids DB lookups inside the ranking loop.
    """
    name = strip_location_prefix(name)

    canonical = canonical_location_key(name)

    if canonical and not should_exclude_location(name, canonical):
        if is_country_canonical(canonical) and not is_exact_country_name(name):
            return f"name:{normalize_key(name)}"
        return f"canonical:{canonical}"

    if location_id and not is_country_canonical(location_id):
        return f"id:{location_id}"

    if name:
        return f"name:{normalize_key(name)}"

    if lat is not None and lon is not None:
        return f"geo:{round(float(lat), 4)}:{round(float(lon), 4)}"

    return "unknown"

def build_location_variants_for_filter(name):
    """
    Safe location expansion for SQL WHERE clauses.

    This is the main fix for the messy map behavior:
    - General Beirut should not expand to every Beirut POI/business that happened
      to appear in Layer 8.
    - Port of Beirut should expand only to aliases belonging to the Port of
      Beirut canonical point.
    - Lebanon / Liban / لبنان are never used as operational filters.

    The function uses Layer 8 canonical aliases only. It intentionally avoids
    broad DB expansion because DB variants can contain noisy source phrases and
    unrelated POIs.
    """
    name = strip_location_prefix(name)

    if not name:
        return []

    cache_key = normalize_key(name)

    if cache_key in _LOCATION_FILTER_VARIANTS_CACHE:
        return _LOCATION_FILTER_VARIANTS_CACHE[cache_key]

    variants = []

    def add_variant(value):
        value = strip_location_prefix(value)

        if not value:
            return

        if is_exact_country_name(value):
            return

        if normalize_key(value) not in [normalize_key(x) for x in variants]:
            variants.append(value)

    canonical = canonical_location_key(name)

    if should_exclude_location(name, canonical):
        _LOCATION_FILTER_VARIANTS_CACHE[cache_key] = []
        return []

    # Always include the raw requested name.
    add_variant(name)

    if canonical and canonical_safe_for_broad_filter(canonical):
        for alias in canonical_location_aliases(canonical):
            alias_key = normalize_key(alias)

            if is_weak_generic_alias(alias_key):
                continue

            # Do not use country-level aliases or unrelated weak aliases.
            if is_exact_country_name(alias):
                continue

            add_variant(alias)

    cleaned = variants[:40]
    _LOCATION_FILTER_VARIANTS_CACHE[cache_key] = cleaned
    return cleaned


def lookup_location_variants_from_db(name=None, lat=None, lon=None, location_id=None):
    """
    Lightweight fallback only.
    Main truth remains Layer 8.
    """
    cache_key = (
        normalize_key(name),
        round(float(lat), 4) if lat is not None else None,
        round(float(lon), 4) if lon is not None else None,
        clean_text(location_id),
    )

    if cache_key in _LOCATION_RESOLVE_CACHE:
        return _LOCATION_RESOLVE_CACHE[cache_key]

    params = {}
    clauses = []

    if location_id:
        clauses.append("location_id = :location_id")
        params["location_id"] = location_id

    if lat is not None and lon is not None:
        clauses.append("""
            (
                latitude IS NOT NULL
                AND longitude IS NOT NULL
                AND ABS(latitude - :lat) <= 0.004
                AND ABS(longitude - :lon) <= 0.004
            )
        """)
        params["lat"] = lat
        params["lon"] = lon

    if not clauses and name:
        clauses.append("LOWER(location_name) = LOWER(:name)")
        params["name"] = strip_location_prefix(name)

    if not clauses:
        _LOCATION_RESOLVE_CACHE[cache_key] = []
        return []

    rows = safe_rows(
        f"""
        SELECT
            location_name,
            COUNT(*) AS records
        FROM {UNIFIED_TABLE}
        WHERE is_incident = true
          AND location_name IS NOT NULL
          AND TRIM(location_name) <> ''
          AND (
              {" OR ".join(clauses)}
          )
        GROUP BY location_name
        ORDER BY COUNT(*) DESC
        LIMIT 40
        """,
        params,
    )

    variants = []
    seen = set()

    for row in rows:
        loc = strip_location_prefix(row.get("location_name"))
        key = normalize_key(loc)

        if not loc or key in seen:
            continue

        seen.add(key)
        variants.append(loc)

    _LOCATION_RESOLVE_CACHE[cache_key] = variants

    return variants


# ==========================================================
# LANGUAGE / LABEL HELPERS
# ==========================================================

def detect_language(text_value):
    text_value = clean_text(text_value)

    if re.search(r"[\u0600-\u06FF]", text_value):
        return "ar"

    lowered = f" {text_value.lower()} "

    french_markers = [
        " une ",
        " des ",
        " les ",
        " avec ",
        " dans ",
        "près",
        "blessé",
        "blessés",
        "frappe",
        "signalé",
        "explosion au",
    ]

    if any(marker in lowered for marker in french_markers):
        return "fr"

    return "en"


def label_category(category, lang="en"):
    category = clean_text(category)

    fallback = category.replace("_", " ").title()

    return CATEGORY_LABELS.get(
        category,
        {
            "en": fallback,
            "ar": fallback,
            "fr": fallback,
        },
    ).get(lang) or fallback


def label_threat(threat, lang="en"):
    threat = clean_text(threat).upper()
    fallback = threat.title()

    return THREAT_LABELS.get(
        threat,
        {
            "en": fallback,
            "ar": fallback,
            "fr": fallback,
        },
    ).get(lang) or fallback


def label_cluster_title(category, lang="en"):
    category_label = label_category(category, lang)

    if lang == "ar":
        return f"عنقود {category_label}"

    if lang == "fr":
        return f"Cluster de {category_label}"

    return f"{category_label} Cluster"


def ar_report_phrase(count):
    count = safe_int(count, 1)

    return "تقرير واحد" if count == 1 else f"{count} تقارير"


def ar_source_phrase(count):
    count = safe_int(count, 1)

    return "مصدر واحد" if count == 1 else f"{count} مصادر"


def en_report_phrase(count):
    count = safe_int(count, 1)

    if count == 1:
        return "1 report was fused into one operational event"

    return f"{count} reports were fused into one operational event"


def en_source_phrase(count):
    count = safe_int(count, 1)

    if count == 1:
        return "from 1 source"

    return f"from {count} sources"


def fr_report_phrase(count):
    count = safe_int(count, 1)

    if count == 1:
        return "Un rapport a été fusionné en un seul événement opérationnel"

    return f"{count} rapports ont été fusionnés en un seul événement opérationnel"


def fr_source_phrase(count):
    count = safe_int(count, 1)

    if count == 1:
        return "à partir d’une source"

    return f"à partir de {count} sources"


def build_clean_ai_summary(
    category,
    threat,
    location,
    lang="en",
    reports_count=1,
    sources_count=1,
    casualties=None,
    lat=None,
    lon=None,
    location_id=None,
):
    casualties = casualties or []

    reports_count = safe_int(reports_count, 1)
    sources_count = safe_int(sources_count, 1)

    if clean_text(location_id) == "__DISPLAY__":
        loc = clean_text(location)
    else:
        loc = localized_location(
            location,
            lang,
            lat=lat,
            lon=lon,
            location_id=location_id,
        )

    if not loc or loc == "Unknown location":
        loc = {
            "ar": "موقع غير محدد",
            "fr": "un lieu non spécifié",
            "en": "an unspecified location",
        }.get(lang, "an unspecified location")

    cat = label_category(category, lang)
    threat_label = label_threat(threat, lang)

    casualty_norm = " ".join(
        normalize_key(x)
        for x in casualties
    )

    has_killed = any(
        x in casualty_norm
        for x in [
            "killed",
            "dead",
            "fatal",
            "قتيل",
            "قتلى",
            "شهيد",
            "استشهد",
        ]
    )

    has_injured = any(
        x in casualty_norm
        for x in [
            "injured",
            "wounded",
            "جريح",
            "جرحى",
            "مصاب",
            "اصابة",
        ]
    )

    has_missing = any(
        x in casualty_norm
        for x in [
            "missing",
            "مفقود",
        ]
    )

    if lang == "ar":
        extras = []

        if has_killed:
            extras.append("تم تسجيل معلومات عن قتلى")

        if has_injured:
            extras.append("تم تسجيل معلومات عن جرحى")

        if has_missing:
            extras.append("تم تسجيل معلومات عن مفقودين")

        casualty_text = f". {'، و'.join(extras)}" if extras else ""

        return (
            f"تم رصد {cat} في {loc}. "
            f"تم دمج {ar_report_phrase(reports_count)} ضمن حدث تشغيلي واحد من {ar_source_phrase(sources_count)}. "
            f"مستوى التهديد الأقصى هو {threat_label}"
            f"{casualty_text}."
        )

    if lang == "fr":
        extras = []

        if has_killed:
            extras.append("des décès ont été signalés")

        if has_injured:
            extras.append("des blessés ont été signalés")

        if has_missing:
            extras.append("des personnes disparues ont été signalées")

        casualty_text = f". De plus, {', et '.join(extras)}" if extras else ""

        return (
            f"Un événement de type {cat} a été détecté à {loc}. "
            f"{fr_report_phrase(reports_count)} {fr_source_phrase(sources_count)}. "
            f"Le niveau de menace maximal est {threat_label}"
            f"{casualty_text}."
        )

    extras = []

    if has_killed:
        extras.append("fatalities were reported")

    if has_injured:
        extras.append("injuries were reported")

    if has_missing:
        extras.append("missing persons were reported")

    casualty_text = f". Additionally, {', and '.join(extras)}" if extras else ""
    article = "An" if cat and cat[0].lower() in "aeiou" else "A"

    return (
        f"{article} {cat} was detected in {loc}. "
        f"{en_report_phrase(reports_count)} {en_source_phrase(sources_count)}. "
        f"The maximum threat level is {threat_label}"
        f"{casualty_text}."
    )


# ==========================================================
# SUMMARY CASUALTY CONTROL
# ==========================================================

def build_summary_casualties(query_casualties, query, best_row=None, layer9_event=None):
    """
    Decide which casualty tags are safe to mention in the AI Summary.

    Strong operational rule:
    - If the user explicitly asks about injured/blessés/جرحى, mention injured.
    - If the user explicitly asks about killed/deaths/قتلى, mention killed.
    - If the user does not ask for casualties, do NOT import Layer 9 fused-event
      casualties into the summary.

    Why this exists:
    Layer 9 fused events can combine older reports with multiple casualty states.
    For example, an event may contain both killed and injured metadata, but the
    current query may only ask for injuries, or may not ask for casualties at all.
    Showing "قتلى وجرحى" automatically was creating wrong/embarrassing summaries.
    """
    query_casualties = list(dict.fromkeys([clean_text(x) for x in (query_casualties or []) if clean_text(x)]))

    if query_casualties:
        return query_casualties

    # Extra query-level safety in case the keyword detector missed a morphology.
    query_norm = normalize_key(query)
    inferred = []

    injured_terms = [
        "injured", "injury", "injuries", "wounded", "wounds", "hurt",
        "blessé", "blessés", "blesse", "blesses",
        "جريح", "جرحى", "جرحي", "مصاب", "مصابين", "اصابه", "اصابات",
    ]
    killed_terms = [
        "killed", "dead", "deaths", "fatalities", "fatality",
        "mort", "morts", "tué", "tués", "tue", "tues",
        "قتيل", "قتلى", "قتلي", "شهيد", "شهداء", "استشهد",
    ]
    missing_terms = [
        "missing", "disappeared", "disparu", "disparus", "مفقود", "مفقودين",
    ]

    if any(normalize_key(t) in query_norm for t in injured_terms):
        inferred.append("injured")
    if any(normalize_key(t) in query_norm for t in killed_terms):
        inferred.append("killed")
    if any(normalize_key(t) in query_norm for t in missing_terms):
        inferred.append("missing")

    if inferred:
        return inferred

    # Conservative default: no casualty sentence unless the user asked for it.
    # The raw casualty metadata remains available in Source Evidence/details.
    return []


# ==========================================================
# QUERY UNDERSTANDING
# ==========================================================


def detect_category(query):
    """
    Category detector using built-in + external multilingual keyword files.

    This detector is intentionally stronger than semantic retrieval for the first
    routing decision. If the user clearly writes "fire broke out", the search
    must be routed to urban_fire instead of letting Layer 12 retrieve an older
    armed-clash article just because it has high semantic similarity.
    """
    query_norm = normalize_key(query)
    best_category = ""
    best_score = 0.0
    matched = []

    # High-precision operational overrides for common confusing cases.
    wildfire_markers = [
        "wildfire", "forest fire", "brush fire", "bushfire", "حريق احراج", "حريق أحراج", "حريق غابات", "feu de foret", "feu de forêt",
    ]
    urban_fire_markers = [
        "fire broke out", "major fire", "building fire", "house fire", "warehouse fire", "factory fire", "car fire",
        "incendie", "un incendie", "حريق", "اندلاع حريق", "شب حريق",
    ]
    gunfire_markers = [
        "gunfire", "shooting", "shots fired", "exchange of fire", "اطلاق نار", "إطلاق نار", "رصاص", "اشتباك", "اشتباكات",
    ]

    if any(keyword_in_text(x, query_norm) for x in wildfire_markers):
        return "wildfire", [x for x in wildfire_markers if keyword_in_text(x, query_norm)][:3]

    if any(keyword_in_text(x, query_norm) for x in urban_fire_markers) and not any(keyword_in_text(x, query_norm) for x in gunfire_markers):
        return "urban_fire", [x for x in urban_fire_markers if keyword_in_text(x, query_norm)][:3]

    all_keywords = merged_incident_keywords()

    for category, keywords in all_keywords.items():
        local_matches = []
        score = 0.0

        for keyword in keywords:
            keyword_norm = normalize_key(keyword)
            if not keyword_norm:
                continue
            if keyword_in_text(keyword, query_norm):
                local_matches.append(keyword)
                # Longer, more specific phrases are more reliable than one word.
                score += 1.0 + min(len(keyword_norm.split()), 5) * 0.35 + min(len(keyword_norm), 40) / 80

        # Penalize urban_fire when the context is clearly weapons fire.
        if category == "urban_fire" and any(keyword_in_text(x, query_norm) for x in gunfire_markers):
            score -= 2.0

        if score > best_score:
            best_score = score
            best_category = category
            matched = local_matches

    return best_category, matched[:8]


def detect_keyword_groups(query, dictionary):
    query_norm = normalize_key(query)
    found = []

    for group, keywords in dictionary.items():
        for keyword in keywords:
            if keyword_in_text(keyword, query_norm):
                found.append(group)
                break

    return sorted(list(set(found)))


def detect_actors(query):
    query_norm = normalize_key(query)
    found = []

    for actor, keywords in merged_actor_keywords().items():
        for keyword in keywords:
            if is_safe_actor_keyword(actor, keyword, query_norm):
                found.append(label_entity(actor, "en"))
                break

    return sorted(list(set(found)))


def detect_casualties(query):
    return detect_keyword_groups(query, merged_casualty_keywords())


def detect_medical_response(query):
    return detect_keyword_groups(query, merged_medical_keywords())



def split_location_phrase_candidates(phrase):
    """
    Split one prepositional phrase into possible multiple locations.

    Handles multilingual connectors:
    - English:  Bchamoun and Aramoun
    - French:  Tyr et Saïda
    - Arabic:  صيدا والنبطية / صور و صيدا / بشامون وعرمون

    Important Arabic detail:
    The conjunction و is often attached to the next location. We detach it only
    when it appears AFTER another token, so locations that really start with و
    such as وادي خالد are not broken when they are the first location.
    """
    phrase = clean_text(phrase).strip(" -،,.;:")

    if not phrase:
        return []

    stop_words = {
        "كبير", "كبيرة", "جراء", "بسبب", "مع", "بعد", "قبل", "ادى", "أدى",
        "جرحى", "جرحي", "مصابين", "اصابات", "إصابات", "قتلى", "قتلي",
        "big", "large", "major", "with", "after", "before", "because", "due",
        "caused", "causing", "injuries", "injury", "injured", "wounded", "killed",
        "came", "intervened", "reported", "around",
        "grand", "grande", "avec", "apres", "après", "avant", "cause", "causant",
        "blesses", "blessés", "blesse", "blessé", "morts", "mort",
    }

    # Cut the phrase at operational stop words, but keep connectors before that.
    raw_tokens = phrase.split()
    kept = []
    normalized_stop = {normalize_key(x) for x in stop_words}

    for tok in raw_tokens:
        if normalize_key(tok) in normalized_stop:
            break
        kept.append(tok)

    phrase = " ".join(kept).strip(" -،,.;:")

    if not phrase:
        return []

    # Normalize visible connector variants without damaging the actual words.
    connector_ready = phrase

    # Arabic attached conjunction after an existing token:
    #   "صيدا والنبطية" -> "صيدا و النبطية"
    #   "بشامون وعرمون" -> "بشامون و عرمون"
    # Does not affect a phrase that starts with وادي.
    connector_ready = re.sub(
        r"(?<=[\u0600-\u06FFA-Za-zÀ-ÿ])\s+و(?=[\u0600-\u06FF]{2,})",
        " و ",
        connector_ready,
    )

    pieces = re.split(
        r"\s+(?:and|et)\s+|\s+و\s+|[،,;/]+",
        connector_ready,
        flags=re.IGNORECASE,
    )

    results = []
    for piece in pieces:
        piece = clean_text(piece).strip(" -،,.;:")
        piece = re.sub(r"\s+(?:and|et|و)$", "", piece, flags=re.IGNORECASE).strip()

        # If the split produced an Arabic token still starting with attached و,
        # detach it only when the remaining part is long enough.
        if contains_arabic(piece) and normalize_key(piece).startswith("و") and len(normalize_key(piece)) >= 4:
            without_waw = piece[1:].strip()
            if without_waw:
                piece = without_waw

        if len(normalize_key(piece)) >= 2 and not is_exact_country_name(piece):
            results.append(piece)

    return unique_names(results)


# ==========================================================
# LOCATION INTENT GUARDS FOR MULTI-LOCATION QUERIES
# ==========================================================

def raw_location_mentions_transport_feature(raw_name):
    """
    True when the raw phrase is clearly a road/traffic feature.
    In that case road/traffic Layer 8 candidates are allowed.
    """
    key = normalize_key(raw_name)
    terms = [
        "road", "street", "highway", "route", "autoroute", "junction", "intersection",
        "crossing", "traffic", "checkpoint", "roundabout", "bridge", "tunnel",
        "طريق", "شارع", "اوتوستراد", "أوتوستراد", "تقاطع", "مفرق", "جسر", "نفق", "حاجز",
        "route", "rue", "autoroute", "carrefour", "intersection", "pont", "tunnel",
    ]
    return any(normalize_key(t) in key for t in terms)


def raw_location_mentions_special_facility(raw_name):
    """
    Ports/airports/hospitals can be valid operational locations, so they should
    not be treated like simple village/city names.
    """
    key = normalize_key(raw_name)
    terms = [
        "port", "harbor", "harbour", "airport", "aeroport", "aéroport", "hospital", "hopital", "hôpital",
        "مرفا", "مرفأ", "ميناء", "مطار", "مستشفى",
    ]
    return any(normalize_key(t) in key for t in terms)


def raw_location_looks_like_simple_area(raw_name):
    """
    Simple city/village/admin names like Tyr, Saida, صيدا, النبطية, عرمون.
    For these, Layer 8 place/admin candidates must beat road/traffic candidates.
    """
    key = normalize_key(raw_name)

    if not key or is_exact_country_name(raw_name):
        return False

    if raw_location_mentions_transport_feature(raw_name):
        return False

    if raw_location_mentions_special_facility(raw_name):
        return False

    tokens = key.split()
    return 1 <= len(tokens) <= 3


def candidate_is_area_like(candidate):
    admin_level = clean_text(candidate.get("admin_level")).lower()
    canonical = clean_text(candidate.get("canonical"))

    if admin_level in {"admin_all", "place", "adm3", "adm2", "adm1", "adm0", "natural"}:
        return True

    if canonical and canonical_admin_level(canonical) in {"admin_all", "place", "adm3", "adm2", "adm1", "adm0", "natural"}:
        return True

    return False


def candidate_is_transport_like(candidate):
    admin_level = clean_text(candidate.get("admin_level")).lower()
    canonical = clean_text(candidate.get("canonical"))

    if admin_level in {"road", "traffic"}:
        return True

    if canonical and canonical_admin_level(canonical) in {"road", "traffic"}:
        return True

    return False


def bounded_levenshtein(a, b, max_distance=1):
    """Small edit-distance helper for short Latin/French aliases such as Tyr/Tyre."""
    a = normalize_key(a)
    b = normalize_key(b)

    if a == b:
        return 0

    if abs(len(a) - len(b)) > max_distance:
        return max_distance + 1

    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        row_min = i
        for j, cb in enumerate(b, 1):
            insert = current[j - 1] + 1
            delete = previous[j] + 1
            replace = previous[j - 1] + (ca != cb)
            value = min(insert, delete, replace)
            current.append(value)
            row_min = min(row_min, value)
        if row_min > max_distance:
            return max_distance + 1
        previous = current

    return previous[-1]


def fuzzy_layer8_alias_candidates_for_raw(raw_name, index, max_results=10):
    """
    Fuzzy fallback for short Latin/French city spellings.

    Example:
    - User writes "Tyr".
    - Layer 8 may contain "Tyre" or "Sour" while a traffic object contains a
      noisy exact alias.
    - This function adds close area-like candidates so the resolver can choose
      the real place/admin location instead of a road/traffic POI.
    """
    raw_key = normalize_key(raw_name)

    if not raw_key or contains_arabic(raw_name):
        return []

    # Only short/simple names. Do not fuzzy-match full road/facility names.
    if not raw_location_looks_like_simple_area(raw_name):
        return []

    if len(raw_key) > 12:
        return []

    found = []
    seen = set()

    for alias_key, items in index.items():
        if not alias_key or contains_arabic(alias_key):
            continue

        alias_tokens = alias_key.split()
        if len(alias_tokens) > 2:
            continue

        distance = bounded_levenshtein(raw_key, alias_key, max_distance=1 if len(raw_key) <= 5 else 2)

        prefix_close = (
            len(raw_key) >= 4
            and (alias_key.startswith(raw_key) or raw_key.startswith(alias_key))
            and abs(len(alias_key) - len(raw_key)) <= 3
        )

        if distance > (1 if len(raw_key) <= 5 else 2) and not prefix_close:
            continue

        for item in items:
            if not candidate_is_area_like(item):
                continue
            canonical = clean_text(item.get("canonical"))
            if not canonical or canonical in seen:
                continue
            seen.add(canonical)
            cand = dict(item)
            cand["matched_alias"] = raw_name
            cand["fuzzy_alias_match"] = alias_key
            cand["score"] = safe_float(cand.get("score"), 0) + 85 - (distance * 18)
            cand["disambiguation"] = "layer8_fuzzy_area_alias"
            found.append(cand)

    found.sort(
        key=lambda x: (
            safe_float(x.get("score"), 0),
            safe_int(x.get("priority"), 0),
        ),
        reverse=True,
    )
    return found[:max_results]


def apply_raw_location_intent_filter(candidates, raw_name):
    """
    For simple city/village/admin names, do not allow traffic/road candidates to
    win over real area candidates. This fixes:
    - Tyr et Saïda -> Tyr + Saïda, not traffic intersections/parking names.
    - صيدا والنبطية -> both locations, not only one city.

    If the raw phrase itself mentions a road/intersection/highway, road/traffic
    candidates are kept normally.
    """
    if not candidates:
        return []

    if not raw_location_looks_like_simple_area(raw_name):
        return candidates

    area_like = [c for c in candidates if candidate_is_area_like(c)]

    if area_like:
        return area_like

    # No clean area candidate exists. Keep raw identity safer by penalizing
    # transport candidates heavily instead of allowing their display names to
    # replace the user-written place name.
    adjusted = []
    for c in candidates:
        c = dict(c)
        if candidate_is_transport_like(c):
            c["score"] = safe_float(c.get("score"), 0) - 450
            c["force_raw_display"] = True
        adjusted.append(c)

    return adjusted

def extract_explicit_location_phrases_from_query(query):
    """
    Extract raw explicit location phrases after location prepositions in Arabic,
    English, and French.
    """
    q = clean_text(query)
    if not q:
        return []

    patterns = [
        r"(?:\bفي\b|\bداخل\b|\bقرب\b|\bبمنطقة\b|\bببلدة\b|\bبمدينة\b|\bب)\s+([\u0600-\u06FF]{2,}(?:\s+[\u0600-\u06FF]{2,}){0,7})",
        r"\b(?:in|at|near|around|across)\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\-']+(?:\s+[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\-']+){0,7})",
        r"\b(?:à|au|aux|dans|près de|autour de)\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\-']+(?:\s+[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\-']+){0,7})",
    ]

    extracted = []

    for pattern in patterns:
        for m in re.finditer(pattern, q, flags=re.IGNORECASE):
            phrase = clean_text(m.group(1))
            for part in split_location_phrase_candidates(phrase):
                extracted.append((m.start(), part))

    final = []
    seen = set()
    for _pos, part in sorted(extracted, key=lambda x: x[0]):
        key = normalize_key(part)
        if key and key not in seen:
            final.append(part)
            seen.add(key)

    return final


def lookup_location_from_db_exact(raw_name):
    """
    Exact DB fallback for an explicit raw location missing from Layer 8 alias
    index. It does not use ILIKE, so it does not invent wrong places.
    """
    raw_name = strip_location_prefix(raw_name)

    if not raw_name or is_exact_country_name(raw_name):
        return None

    rows = safe_rows(
        f"""
        SELECT
            location_name,
            location_id,
            latitude,
            longitude,
            admin_level,
            admin_loc_score,
            COUNT(*) AS records
        FROM {UNIFIED_TABLE}
        WHERE is_incident = true
          AND location_name IS NOT NULL
          AND TRIM(location_name) <> ''
          AND LOWER(location_name) = LOWER(:raw_name)
        GROUP BY
            location_name,
            location_id,
            latitude,
            longitude,
            admin_level,
            admin_loc_score
        ORDER BY
            COUNT(*) DESC,
            COALESCE(admin_loc_score, 0) DESC
        LIMIT 1
        """,
        {"raw_name": raw_name},
    )

    if not rows:
        return None

    row = dict(rows[0])
    lat = safe_float(row.get("latitude"))
    lon = safe_float(row.get("longitude"))
    canonical = canonical_location_key(row.get("location_name")) or clean_text(row.get("location_id"))

    if canonical and not canonical_is_operational_location(canonical):
        canonical = ""

    return {
        "detected": True,
        "canonical_key": canonical,
        "name": strip_location_prefix(row.get("location_name")) or raw_name,
        "matched_alias": raw_name,
        "latitude": lat,
        "longitude": lon,
        "location_id": canonical or clean_text(row.get("location_id")) or raw_name,
        "admin_level": clean_text(row.get("admin_level")) or canonical_admin_level(canonical) or "db_exact_location",
        "admin_loc_score": safe_int(row.get("admin_loc_score"), canonical_priority(canonical) or 1),
    }


def make_query_location_context_from_raw(raw_name):
    raw_name = strip_location_prefix(raw_name)

    if not raw_name or is_exact_country_name(raw_name):
        return None

    resolved = resolve_explicit_location_names([raw_name], query=raw_name, max_locations=1)

    if resolved:
        return resolved[0]

    return lookup_location_from_db_exact(raw_name)
def fallback_raw_location_from_query(query):
    """
    Last-resort explicit-location guard that preserves multiple locations.
    """
    results = []

    for raw in extract_explicit_location_phrases_from_query(query):
        ctx = make_query_location_context_from_raw(raw)
        if not ctx:
            continue

        key = ctx.get("canonical_key") or normalize_key(ctx.get("name") or ctx.get("matched_alias"))
        if key and not any((x.get("canonical_key") or normalize_key(x.get("name") or x.get("matched_alias"))) == key for x in results):
            results.append(ctx)

    return results



# ==========================================================
# LAYER 8 MULTI-CANDIDATE / COORDINATE DISAMBIGUATION
# ==========================================================

def build_location_alias_candidate_index():
    """
    Build alias -> [candidate canonicals] without collapsing duplicates.

    build_location_alias_index() is still useful for fast single-canonical lookup,
    but ambiguous names such as Bchamoun can exist more than once in Layer 8.
    For explicit user queries, we need all candidates so coordinates can decide
    which one is correct.
    """
    global _LOCATION_ALIAS_CANDIDATE_INDEX

    if _LOCATION_ALIAS_CANDIDATE_INDEX:
        return _LOCATION_ALIAS_CANDIDATE_INDEX

    load_layer8_knowledge_base()

    index = {}

    def candidate_base_score(canonical, alias_value):
        priority = canonical_priority(canonical)
        admin_level = canonical_admin_level(canonical)
        alias_key = normalize_key(alias_value)

        score = priority * 100

        if admin_level in ADMIN_OR_AREA_LEVELS:
            score += 70
        elif admin_level in {"road", "traffic"}:
            score += 30

        if canonical_is_poi(canonical):
            score -= 500

        if len(alias_key.split()) >= 2:
            score += 35
        else:
            score += 8

        score += min(len(alias_key), 40) / 2

        lat, lon = canonical_lat_lon(canonical)
        if lat is not None and lon is not None:
            score += 20

        return round(score, 4)

    def add_candidate(alias_value, canonical):
        alias_value = strip_location_prefix(alias_value)
        alias_key = normalize_key(alias_value)
        canonical = clean_text(canonical)

        if not alias_key or not canonical:
            return

        if should_exclude_location(alias_value, canonical):
            return

        if is_weak_generic_alias(alias_key):
            return

        if not canonical_is_lebanon_scoped(canonical):
            return

        if not canonical_is_operational_location(canonical):
            return

        if alias_too_broad_for_canonical(alias_key, canonical):
            return

        lat, lon = canonical_lat_lon(canonical)
        priority, admin_level = infer_layer8_priority_metadata(canonical)

        item = {
            "canonical": canonical,
            "alias": alias_value,
            "alias_norm": alias_key,
            "priority": priority,
            "admin_level": admin_level or "other",
            "latitude": lat,
            "longitude": lon,
            "score": candidate_base_score(canonical, alias_value),
        }

        bucket = index.setdefault(alias_key, [])
        existing = next(
            (x for x in bucket if clean_text(x.get("canonical")).upper() == canonical.upper()),
            None,
        )

        if existing is None:
            bucket.append(item)
        elif item["score"] > existing.get("score", 0):
            existing.update(item)

    for canonical, info in LAYER8_KB.items():
        canonical = clean_text(canonical)

        if not canonical:
            continue

        add_candidate(canonical, canonical)

        for alias in info.get("aliases", []) or []:
            add_candidate(alias, canonical)

        # Support future Layer 8 structures that may have explicit multilingual
        # name fields or nested localized names.
        for field in [
            "name", "names", "labels", "label", "display_name", "display_names",
            "localized_names", "translations", "multilingual_names",
            "name_variants",
            "name_ar", "name_en", "name_fr",
            "arabic_name", "english_name", "french_name",
        ]:
            if field in info:
                for value in collect_text_values(info.get(field)):
                    add_candidate(value, canonical)

    # Reverse alias_dictionary is critical because some KB entries have aliases
    # split across knowledge_base and alias_dictionary.
    for alias_value, canonical in LAYER8_ALIAS_DICTIONARY.items():
        add_candidate(alias_value, canonical)

    for key in list(index.keys()):
        index[key].sort(
            key=lambda x: (
                safe_float(x.get("score"), 0),
                safe_int(x.get("priority"), 0),
                len(normalize_key(x.get("alias"))),
            ),
            reverse=True,
        )
        index[key] = index[key][:8]

        if not index[key]:
            index.pop(key, None)

    _LOCATION_ALIAS_CANDIDATE_INDEX = index
    return index


def location_candidate_to_context(candidate, raw_name=None):
    """
    Convert an ambiguous Layer 8 candidate into the normal location context used
    by the rest of the backend.
    """
    if not candidate:
        return None

    canonical = clean_text(candidate.get("canonical") or candidate.get("canonical_key"))
    raw = strip_location_prefix(raw_name or candidate.get("matched_alias") or candidate.get("alias") or candidate.get("name"))

    if canonical and not canonical_is_operational_location(canonical):
        return None

    if should_exclude_location(raw, canonical):
        return None

    lat = safe_float(candidate.get("latitude"))
    lon = safe_float(candidate.get("longitude"))

    if canonical and (lat is None or lon is None):
        lat, lon = canonical_lat_lon(canonical)

    display_name = choose_best_alias_for_language(canonical, "en", raw_name=raw) if canonical else raw

    # If the only candidate for a simple city/village phrase is a road/traffic
    # object, keep the user-written raw name as the display identity. Coordinates
    # may still support the map, but the UI must not rename Tyr/Saida into a
    # parking lot/intersection.
    if candidate.get("force_raw_display") and raw:
        display_name = raw

    return {
        "detected": True,
        "canonical_key": canonical,
        "name": display_name,
        "matched_alias": raw or strip_location_prefix(candidate.get("alias")),
        "latitude": lat,
        "longitude": lon,
        "location_id": canonical or raw,
        "admin_level": clean_text(candidate.get("admin_level")) or canonical_admin_level(canonical) or "Layer 8 detected location",
        "admin_loc_score": safe_int(candidate.get("priority"), canonical_priority(canonical) or 1),
        "force_raw_display": bool(candidate.get("force_raw_display")),
        "disambiguation": clean_text(candidate.get("disambiguation")) or "layer8_coordinate_priority",
    }


def collect_layer8_candidates_for_raw_location(raw_name, position=0):
    """
    Return all possible Layer 8 candidates for one raw location phrase.
    """
    raw_name = strip_location_prefix(raw_name)
    raw_key = normalize_key(raw_name)

    if not raw_key or is_exact_country_name(raw_name):
        return []

    index = build_location_alias_candidate_index()
    candidates = []

    def add_from_item(item, extra_score=0):
        item = dict(item)
        item["matched_alias"] = raw_name
        item["position"] = position
        item["score"] = safe_float(item.get("score"), 0) + extra_score
        item["end"] = position + len(raw_key)
        candidates.append(item)

    # Exact alias match first.
    for item in index.get(raw_key, []):
        add_from_item(item, extra_score=120)

    # For short Latin/French place names, add fuzzy area-like aliases too.
    # This protects cases such as Tyr/Tyre and prevents traffic objects from
    # winning only because they contain a noisy exact alias.
    for item in fuzzy_layer8_alias_candidates_for_raw(raw_name, index):
        add_from_item(item, extra_score=60)

    # If no exact candidate exists, keep the older single-canonical resolver as a
    # fallback. This preserves all existing behavior for non-ambiguous names.
    if not candidates:
        canonical = canonical_location_key(raw_name)
        if canonical and canonical_is_operational_location(canonical):
            lat, lon = canonical_lat_lon(canonical)
            priority, admin_level = infer_layer8_priority_metadata(canonical)
            add_from_item({
                "canonical": canonical,
                "alias": raw_name,
                "alias_norm": raw_key,
                "priority": priority,
                "admin_level": admin_level,
                "latitude": lat,
                "longitude": lon,
                "score": priority * 100 + len(raw_key),
            }, extra_score=80)

    # Exact DB fallback if Layer 8 lacks this raw name.
    if not candidates:
        db_ctx = lookup_location_from_db_exact(raw_name)
        if db_ctx:
            canonical = clean_text(db_ctx.get("canonical_key"))
            candidates.append({
                "canonical": canonical,
                "alias": raw_name,
                "alias_norm": raw_key,
                "matched_alias": raw_name,
                "position": position,
                "end": position + len(raw_key),
                "priority": safe_int(db_ctx.get("admin_loc_score"), 1),
                "admin_level": clean_text(db_ctx.get("admin_level")) or "db_exact_location",
                "latitude": safe_float(db_ctx.get("latitude")),
                "longitude": safe_float(db_ctx.get("longitude")),
                "score": safe_int(db_ctx.get("admin_loc_score"), 1) * 60 + len(raw_key),
                "disambiguation": "database_exact_fallback",
            })

    # Deduplicate by canonical/key.
    deduped = {}
    for item in candidates:
        canonical = clean_text(item.get("canonical"))
        key = canonical or normalize_key(item.get("alias"))
        if not key:
            continue

        existing = deduped.get(key)
        if existing is None or safe_float(item.get("score"), 0) > safe_float(existing.get("score"), 0):
            deduped[key] = item

    result = list(deduped.values())

    # Apply multilingual location intent guard after all candidates are collected.
    # For simple location names, prefer area/place/admin candidates over
    # road/traffic candidates.
    result = apply_raw_location_intent_filter(result, raw_name)

    result.sort(
        key=lambda x: (
            safe_float(x.get("score"), 0),
            1 if candidate_is_area_like(x) else 0,
            safe_int(x.get("priority"), 0),
            -safe_float(x.get("position"), 0),
        ),
        reverse=True,
    )
    return result[:QWEN_LOCATION_MAX_CANDIDATES]


def candidate_distance_km(a, b):
    return canonical_distance_km(
        safe_float(a.get("latitude")),
        safe_float(a.get("longitude")),
        safe_float(b.get("latitude")),
        safe_float(b.get("longitude")),
    )


def spatial_combination_score(combo):
    """
    Score a full combination of one candidate per explicit location.

    When multiple locations are in the same query, the correct candidates should
    usually be geographically coherent. Example:
    "Bchamoun and Khalde" should choose the Bchamoun candidate near Khalde.
    """
    if not combo:
        return -999999

    score = sum(safe_float(c.get("score"), 0) for c in combo)

    distances = []
    for i in range(len(combo)):
        for j in range(i + 1, len(combo)):
            d = candidate_distance_km(combo[i], combo[j])
            if d is not None:
                distances.append(d)

    if distances:
        avg_d = sum(distances) / len(distances)
        max_d = max(distances)

        # Reward coherence, penalize far candidate combinations.
        score += max(0, 35 - avg_d) * 18
        score -= min(avg_d, 120) * 6
        score -= min(max_d, 120) * 2
    elif len(combo) > 1:
        score -= 80

    # Different raw location names should not collapse to the same canonical.
    seen = {}
    for c in combo:
        canonical = clean_text(c.get("canonical"))
        raw = normalize_key(c.get("matched_alias") or c.get("alias"))
        if canonical:
            if canonical in seen and seen[canonical] != raw:
                score -= 500
            seen[canonical] = raw

    # Prefer candidates with real Lebanon coordinates in multi-location queries.
    for c in combo:
        if safe_float(c.get("latitude")) is not None and safe_float(c.get("longitude")) is not None:
            score += 30
        else:
            score -= 15

    return round(score, 4)


def enumerate_candidate_combinations(candidate_groups, limit_per_group=5):
    combos = [[]]

    for group in candidate_groups:
        next_combos = []
        candidates = (group.get("candidates") or [])[:limit_per_group]

        if not candidates:
            continue

        for combo in combos:
            for cand in candidates:
                next_combos.append(combo + [cand])

        combos = next_combos[:4000]

    return combos


def deterministic_location_disambiguation(candidate_groups):
    """
    Deterministic coordinate/priority disambiguation. Returns:
    (selected_combo, margin, best_score, second_score)
    """
    if not candidate_groups:
        return [], 999999, 0, 0

    combos = enumerate_candidate_combinations(candidate_groups)

    if not combos:
        return [], 999999, 0, 0

    scored = [
        (spatial_combination_score(combo), combo)
        for combo in combos
        if len(combo) == len(candidate_groups)
    ]

    if not scored:
        return [], 999999, 0, 0

    scored.sort(key=lambda x: x[0], reverse=True)
    best_score, best_combo = scored[0]
    second_score = scored[1][0] if len(scored) > 1 else -999999
    margin = best_score - second_score

    for cand in best_combo:
        cand["disambiguation"] = "layer8_coordinate_disambiguation"

    return best_combo, margin, best_score, second_score


def should_call_qwen_location_disambiguation(candidate_groups, margin):
    """
    Qwen is a last resort only. It is not called for normal, obvious cases.
    """
    if not QWEN_LOCATION_DISAMBIGUATION_ENABLED:
        return False

    ambiguous_groups = [
        g for g in candidate_groups
        if len(g.get("candidates") or []) > 1
    ]

    if not ambiguous_groups:
        return False

    # Multi-location ambiguity with close deterministic score is where Qwen helps.
    if len(candidate_groups) >= 2 and margin < 90:
        return True

    # Single-location tie only.
    if len(candidate_groups) == 1 and margin < 35:
        return True

    return False


def parse_qwen_choice_response(text_value, group_count):
    text_value = clean_text(text_value)

    if not text_value:
        return None

    # Remove possible think tags from Qwen-style outputs.
    text_value = re.sub(r"<think>.*?</think>", "", text_value, flags=re.S | re.I).strip()

    # Try JSON object first.
    try:
        start = text_value.find("{")
        end = text_value.rfind("}")
        if start >= 0 and end > start:
            parsed = json.loads(text_value[start:end + 1])
            choices = parsed.get("choices") or parsed.get("selected") or parsed.get("indices")
            if isinstance(choices, list) and len(choices) == group_count:
                return [safe_int(x, -1) for x in choices]
    except Exception:
        pass

    # Try simple list: [0, 1]
    try:
        start = text_value.find("[")
        end = text_value.rfind("]")
        if start >= 0 and end > start:
            parsed = json.loads(text_value[start:end + 1])
            if isinstance(parsed, list) and len(parsed) == group_count:
                return [safe_int(x, -1) for x in parsed]
    except Exception:
        pass

    nums = re.findall(r"-?\d+", text_value)
    if len(nums) >= group_count:
        return [safe_int(x, -1) for x in nums[:group_count]]

    return None


def qwen_location_disambiguation(query, candidate_groups):
    """
    Optional final tie-breaker using local Qwen via Ollama.

    The prompt forces Qwen to choose only among already-detected Layer 8
    candidates. It cannot invent coordinates, names, or new locations.
    """
    if not QWEN_LOCATION_DISAMBIGUATION_ENABLED:
        return None

    compact_groups = []

    for group in candidate_groups:
        items = []
        for idx, cand in enumerate((group.get("candidates") or [])[:QWEN_LOCATION_MAX_CANDIDATES]):
            display = (
                choose_best_alias_for_language(cand.get("canonical"), "en", raw_name=group.get("raw"))
                if cand.get("canonical") else strip_location_prefix(cand.get("alias"))
            )
            items.append({
                "index": idx,
                "canonical": clean_text(cand.get("canonical")),
                "display": display,
                "raw_alias": strip_location_prefix(group.get("raw")),
                "admin_level": clean_text(cand.get("admin_level")),
                "priority": safe_int(cand.get("priority"), 0),
                "latitude": safe_float(cand.get("latitude")),
                "longitude": safe_float(cand.get("longitude")),
            })

        compact_groups.append({
            "raw_location": strip_location_prefix(group.get("raw")),
            "candidates": items,
        })

    prompt = (
        "You are a geographic disambiguation assistant for a Lebanon incident intelligence platform. "
        "Choose exactly one candidate index for each raw location. "
        "Use coordinates, proximity between locations mentioned in the same query, and Lebanese geography. "
        "Do not invent new locations. Return JSON only like {\"choices\":[0,1]}.\n\n"
        f"Query: {query}\n"
        f"Candidate groups: {json.dumps(compact_groups, ensure_ascii=False)}"
    )

    body = {
        "model": QWEN_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0,
            "num_predict": 80,
        },
    }

    try:
        req = urllib.request.Request(
            QWEN_OLLAMA_URL,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        with urllib.request.urlopen(req, timeout=QWEN_LOCATION_TIMEOUT) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore"))

        response_text = clean_text(payload.get("response"))
        choices = parse_qwen_choice_response(response_text, len(candidate_groups))

        if not choices:
            return None

        selected = []
        for group, choice in zip(candidate_groups, choices):
            candidates = (group.get("candidates") or [])[:QWEN_LOCATION_MAX_CANDIDATES]
            if choice < 0 or choice >= len(candidates):
                return None
            cand = dict(candidates[choice])
            cand["disambiguation"] = "qwen_last_resort_coordinate_tiebreak"
            selected.append(cand)

        return selected

    except Exception as e:
        print("[Intelligence] Qwen location disambiguation skipped:", e)
        return None


def resolve_location_candidate_groups(candidate_groups, query, max_locations=5):
    """
    Resolve candidate groups using deterministic Layer 8 coordinates first,
    Qwen only as last resort for ambiguous ties.
    """
    candidate_groups = [
        g for g in candidate_groups
        if g.get("candidates")
    ][:max_locations]

    if not candidate_groups:
        return []

    selected_combo, margin, _best_score, _second_score = deterministic_location_disambiguation(candidate_groups)

    if should_call_qwen_location_disambiguation(candidate_groups, margin):
        qwen_combo = qwen_location_disambiguation(query, candidate_groups)
        if qwen_combo:
            selected_combo = qwen_combo

    results = []
    seen = set()

    for group, cand in zip(candidate_groups, selected_combo):
        ctx = location_candidate_to_context(cand, raw_name=group.get("raw"))

        if not ctx:
            continue

        key = clean_text(ctx.get("canonical_key")) or normalize_key(ctx.get("matched_alias") or ctx.get("name"))

        if key in seen:
            continue

        seen.add(key)
        results.append(ctx)

    return results[:max_locations]


def resolve_explicit_location_names(raw_names, query="", max_locations=5):
    """
    Resolve a list of raw explicit locations into final contexts.
    """
    groups = []
    query_norm = normalize_key(query)

    for raw in unique_names(raw_names):
        raw = strip_location_prefix(raw)
        raw_norm = normalize_key(raw)

        if not raw_norm:
            continue

        pos = f" {query_norm} ".find(f" {raw_norm} ")
        if pos < 0:
            pos = len(query_norm) + len(groups)

        candidates = collect_layer8_candidates_for_raw_location(raw, position=pos)

        if not candidates:
            continue

        groups.append({
            "raw": raw,
            "position": pos,
            "candidates": candidates,
        })

    return resolve_location_candidate_groups(groups, query, max_locations=max_locations)

def detect_locations_from_query(query, max_locations=5):
    """
    Detect ALL explicit locations written in the user query using Layer 8 + exact
    DB fallback + coordinate disambiguation.

    New behavior:
    - If an alias exists more than once in Layer 8, keep all candidates.
    - If multiple locations are mentioned, select the combination whose
      coordinates make sense together.
    - Qwen3:4B is only called as a last-resort tie-breaker.
    """
    query_norm = normalize_key(query)

    # 1) Strongest path: locations explicitly attached to prepositions.
    #    Example: "Earthquake felt in Bchamoun and Khalde".
    explicit_raws = extract_explicit_location_phrases_from_query(query)
    if explicit_raws:
        resolved = resolve_explicit_location_names(
            explicit_raws,
            query=query,
            max_locations=max_locations,
        )
        if resolved:
            return resolved

    # 2) Fallback path: scan the full query for Layer 8 aliases even without
    #    a preposition. This keeps older behavior for short examples like
    #    "Wildfire روميه".
    candidate_index = build_location_alias_candidate_index()
    groups = []

    for alias_norm, alias_candidates in candidate_index.items():
        if not alias_norm:
            continue

        needle = f" {alias_norm} "
        haystack = f" {query_norm} "

        pos = haystack.find(needle)
        if pos < 0:
            continue

        # Keep the raw matched text as the normalized alias; display still comes
        # from Layer 8 in the selected language later.
        candidates = []
        for item in alias_candidates:
            cand = dict(item)
            cand["matched_alias"] = cand.get("alias") or alias_norm
            cand["position"] = pos
            cand["end"] = pos + len(needle)
            # Longer alias hit inside query gets a boost.
            cand["score"] = safe_float(cand.get("score"), 0) + 80 + len(alias_norm)
            candidates.append(cand)

        groups.append({
            "raw": alias_candidates[0].get("alias") if alias_candidates else alias_norm,
            "alias_norm": alias_norm,
            "position": pos,
            "end": pos + len(needle),
            "candidates": candidates,
        })

    if not groups:
        return fallback_raw_location_from_query(query)[:max_locations]

    groups.sort(
        key=lambda x: (
            x["position"],
            -(x.get("end", 0) - x.get("position", 0)),
            -max([safe_float(c.get("score"), 0) for c in x.get("candidates", [])] or [0]),
        )
    )

    # Remove overlapping shorter aliases.
    non_overlapping = []

    for group in groups:
        item_start = group["position"]
        item_end = group.get("end", item_start)
        item_len = item_end - item_start
        keep = True

        for existing in non_overlapping:
            ex_start = existing["position"]
            ex_end = existing.get("end", ex_start)
            ex_len = ex_end - ex_start

            overlaps = not (item_end <= ex_start or item_start >= ex_end)

            if not overlaps:
                continue

            item_score = max([safe_float(c.get("score"), 0) for c in group.get("candidates", [])] or [0])
            existing_score = max([safe_float(c.get("score"), 0) for c in existing.get("candidates", [])] or [0])

            if item_len > ex_len or (item_len == ex_len and item_score > existing_score):
                existing["_drop"] = True
            else:
                keep = False

        non_overlapping = [x for x in non_overlapping if not x.get("_drop")]

        if keep:
            non_overlapping.append(group)

    # Deduplicate same raw/alias.
    deduped = {}
    for group in non_overlapping:
        key = normalize_key(group.get("raw") or group.get("alias_norm"))
        existing = deduped.get(key)
        group_score = max([safe_float(c.get("score"), 0) for c in group.get("candidates", [])] or [0])

        if existing is None:
            deduped[key] = group
        else:
            existing_score = max([safe_float(c.get("score"), 0) for c in existing.get("candidates", [])] or [0])
            if group_score > existing_score:
                deduped[key] = group

    final_groups = list(deduped.values())
    final_groups.sort(key=lambda x: x.get("position", 0))

    resolved = resolve_location_candidate_groups(
        final_groups,
        query=query,
        max_locations=max_locations,
    )

    if resolved:
        return resolved

    return fallback_raw_location_from_query(query)[:max_locations]
def detect_location_from_query(query):
    locations = detect_locations_from_query(query, max_locations=1)

    if locations:
        return locations[0]

    return {
        "detected": False,
        "canonical_key": "",
        "name": "",
        "latitude": None,
        "longitude": None,
        "location_id": None,
        "admin_level": "",
        "admin_loc_score": 0,
    }


def display_for_location_context(location, lang="en"):
    if not location or not location.get("detected"):
        return ""

    canonical = clean_text(location.get("canonical_key"))
    raw = clean_text(location.get("matched_alias")) or clean_text(location.get("name"))

    if location.get("force_raw_display") and raw:
        return raw

    if canonical:
        return choose_best_alias_for_language(
            canonical,
            lang,
            lat=location.get("latitude"),
            lon=location.get("longitude"),
            location_id=location.get("location_id") or canonical,
            raw_name=raw,
        )

    return localized_location(
        raw,
        lang,
        lat=location.get("latitude"),
        lon=location.get("longitude"),
        location_id=location.get("location_id"),
    )


def join_location_displays(locations, lang="en"):
    names = []

    for loc in locations:
        name = display_for_location_context(loc, lang)
        if name and normalize_key(name) not in [normalize_key(x) for x in names]:
            names.append(name)

    if lang == "ar":
        return " / ".join(names)

    return " / ".join(names)


def make_display_location_context(display_name, lang="en"):
    return {
        "detected": bool(display_name),
        "canonical_key": "",
        "name": display_name,
        "matched_alias": display_name,
        "latitude": None,
        "longitude": None,
        "location_id": "__DISPLAY__",
        "admin_level": "combined_location",
        "admin_loc_score": 0,
    }

def build_tokens(query):
    query_norm = normalize_key(query)

    stop_words = {
        "في",
        "من",
        "على",
        "الى",
        "إلى",
        "عن",
        "مع",
        "the",
        "and",
        "for",
        "with",
        "near",
        "out",
        "broke",
        "dans",
        "avec",
        "les",
        "des",
        "une",
        "un",
        "au",
        "du",
        "de",
    }

    tokens = [
        token
        for token in query_norm.split()
        if len(token) >= 3
        and not token.isdigit()
        and token not in stop_words
    ]

    return tokens[:8]


# ==========================================================
# DATABASE + LAYER 12 RETRIEVAL
# ==========================================================

def load_layer12_index():
    """
    Load Layer 12 TF-IDF / nearest-neighbor assistant index if present.

    The backend remains production-safe: if the pickle is missing or incompatible,
    it falls back to PostgreSQL retrieval without crashing the website.
    """
    global _LAYER12_INDEX
    global _LAYER12_INDEX_AVAILABLE
    global _LAYER12_LOADED_PATH

    if _LAYER12_INDEX_AVAILABLE is not None:
        return _LAYER12_INDEX

    _LAYER12_INDEX_AVAILABLE = False

    for path in LAYER12_INDEX_CANDIDATE_PATHS:
        if not path or not os.path.exists(path):
            continue

        try:
            with open(path, "rb") as f:
                payload = pickle.load(f)

            if not isinstance(payload, dict):
                continue

            required = {"vectorizer", "nearest_model", "incidents"}
            if not required.issubset(set(payload.keys())):
                continue

            _LAYER12_INDEX = payload
            _LAYER12_INDEX_AVAILABLE = True
            _LAYER12_LOADED_PATH = path
            print("[Intelligence] Layer 12 search index loaded:", path)
            return _LAYER12_INDEX

        except Exception as e:
            print("[Intelligence] Layer 12 index load failed:", path, e)

    return None


def row_passes_category_location_date(row, category=None, location=None, start_date=None, end_date=None):
    if category and clean_text(row.get("incident_subcategory")) != clean_text(category):
        return False

    if start_date:
        if safe_datetime(row.get("article_date")).date() < safe_datetime(start_date).date():
            return False

    if end_date:
        if safe_datetime(row.get("article_date")).date() > safe_datetime(end_date).date():
            return False

    if location and location.get("detected"):
        query_key = location_context_key(location)
        row_key = row_location_key(row)
        if query_key and row_key != query_key:
            return False

    return True


def fetch_layer12_candidates(query, category=None, location=None, start_date=None, end_date=None, limit=250):
    """Semantic retrieval from Layer 12 assistant index, filtered by Layer 2/8/date."""
    payload = load_layer12_index()

    if not payload:
        return []

    cache_key = (normalize_key(query), clean_text(category), location_context_key(location), start_date, end_date, limit)
    if cache_key in _LAYER12_SEARCH_CACHE:
        return _LAYER12_SEARCH_CACHE[cache_key]

    try:
        vectorizer = payload["vectorizer"]
        nearest_model = payload["nearest_model"]
        incidents = payload["incidents"]

        q_vec = vectorizer.transform([query])
        ask_k = min(max(limit * 3, 50), len(incidents))
        distances, indices = nearest_model.kneighbors(q_vec, n_neighbors=ask_k)

        results = []
        for dist, idx in zip(distances[0], indices[0]):
            row = incidents.iloc[int(idx)].to_dict()
            row = {k: (None if str(v) == "nan" else v) for k, v in row.items()}
            row["layer12_score"] = round(float(max(0.0, 1.0 - float(dist))), 4)
            if row_passes_category_location_date(row, category, location, start_date, end_date):
                results.append(row)
            if len(results) >= limit:
                break

        _LAYER12_SEARCH_CACHE[cache_key] = results
        return results

    except Exception as e:
        print("[Intelligence] Layer 12 semantic search failed:", e)
        _LAYER12_SEARCH_CACHE[cache_key] = []
        return []


def merge_candidate_rows(*row_groups, limit=900):
    merged = []
    seen = set()

    for group in row_groups:
        for row in group or []:
            d = dict(row)
            rid = clean_text(d.get("id"))
            fallback = normalize_key(clean_text(d.get("text"))[:220])
            key = rid or fallback
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            merged.append(d)
            if len(merged) >= limit:
                return merged

    return merged


def fetch_candidates(
    query,
    category,
    location,
    start_date=None,
    end_date=None,
    forced_category=None,
    limit=900,
):
    """
    Hybrid retrieval:
    1. Layer 12 semantic search index when available.
    2. PostgreSQL analytical retrieval as guaranteed fallback.

    The result is still reranked later, but this stage prevents the tab from
    behaving like a simple SQL filter only.
    """
    final_category = forced_category or category

    layer12_rows = fetch_layer12_candidates(
        query=query,
        category=final_category,
        location=location,
        start_date=start_date,
        end_date=end_date,
        limit=min(max(limit // 2, 120), 450),
    )

    params = {
        "limit": limit,
    }

    where = [
        "is_incident = true",
        "article_date IS NOT NULL",
        "text IS NOT NULL",
    ]

    if final_category:
        where.append("incident_subcategory = :category")
        params["category"] = final_category

    if location.get("detected"):
        variants = build_location_variants_for_filter(
            location.get("matched_alias") or location.get("name")
        )

        canonical = location.get("canonical_key")

        if canonical:
            for alias in canonical_location_aliases(canonical):
                variants.append(alias)

        variants = unique_names(v for v in variants if clean_text(v))

        if variants:
            loc_clauses = []

            for i, loc in enumerate(variants[:50]):
                key = f"loc_{i}"
                params[key] = loc
                # Exact location match is safer than broad ILIKE for Intelligence Explorer.
                loc_clauses.append(f"LOWER(location_name) = LOWER(:{key})")

            where.append("(" + " OR ".join(loc_clauses) + ")")

    if start_date:
        where.append("article_date::date >= :start_date")
        params["start_date"] = start_date

    if end_date:
        where.append("article_date::date <= :end_date")
        params["end_date"] = end_date

    tokens = build_tokens(query)
    token_filters = []

    for i, token in enumerate(tokens[:5]):
        key = f"token_{i}"
        params[key] = f"%{token}%"
        token_filters.append(f"text ILIKE :{key}")

    if token_filters and not final_category and not location.get("detected"):
        where.append("(" + " OR ".join(token_filters) + ")")

    sql_rows = safe_rows(
        f"""
        SELECT
            id,
            text,
            language,
            incident_category,
            incident_subcategory,
            threat_level,
            location_name,
            latitude,
            longitude,
            casualties,
            medical_tags,
            actor_tags,
            source,
            source_type,
            article_date,
            location_id,
            admin_level,
            admin_loc_score
        FROM {UNIFIED_TABLE}
        WHERE {" AND ".join(where)}
        ORDER BY
            article_date DESC NULLS LAST,
            COALESCE(admin_loc_score, 0) DESC,
            id DESC
        LIMIT :limit
        """,
        params,
    )

    combined = merge_candidate_rows(layer12_rows, sql_rows, limit=limit)

    if combined:
        return combined

    latest = safe_scalar(
        f"""
        SELECT MAX(article_date)::date
        FROM {UNIFIED_TABLE}
        WHERE is_incident = true
          AND article_date IS NOT NULL
        """
    )

    fallback_start = (
        latest - timedelta(days=30)
    ).strftime("%Y-%m-%d") if latest else None

    params = {
        "limit": limit,
        "fallback_start": fallback_start,
    }

    date_clause = "AND article_date::date >= :fallback_start" if fallback_start else ""

    fallback_rows = safe_rows(
        f"""
        SELECT
            id,
            text,
            language,
            incident_category,
            incident_subcategory,
            threat_level,
            location_name,
            latitude,
            longitude,
            casualties,
            medical_tags,
            actor_tags,
            source,
            source_type,
            article_date,
            location_id,
            admin_level,
            admin_loc_score
        FROM {UNIFIED_TABLE}
        WHERE is_incident = true
          AND article_date IS NOT NULL
          AND text IS NOT NULL
          {date_clause}
        ORDER BY
            article_date DESC NULLS LAST,
            COALESCE(admin_loc_score, 0) DESC,
            id DESC
        LIMIT :limit
        """,
        params,
    )

    return merge_candidate_rows(layer12_rows, fallback_rows, limit=limit)


def score_row(row, query, category, location):
    score = 0.0
    row = dict(row)

    text_value = clean_text(row.get("text"))
    text_norm = normalize_key(text_value)
    tokens = build_tokens(query)

    if tokens:
        hits = sum(
            1
            for token in tokens
            if token in text_norm
        )

        score += min(
            hits / max(len(tokens), 1),
            1.0,
        ) * 0.30

    # True Layer 12 semantic score when the assistant index is available.
    score += min(safe_float(row.get("layer12_score"), 0) or 0, 1.0) * 0.30

    if category and row.get("incident_subcategory") == category:
        score += 0.28

    if location.get("detected") and clean_text(row.get("location_name")):
        row_key = location_group_key_fast(
            row.get("location_name"),
            safe_float(row.get("latitude")),
            safe_float(row.get("longitude")),
            clean_text(row.get("location_id")),
        )

        query_key = (
            f"canonical:{location.get('canonical_key')}"
            if location.get("canonical_key")
            else location_group_key_fast(
                location.get("name"),
                location.get("latitude"),
                location.get("longitude"),
                location.get("location_id"),
            )
        )

        if row_key == query_key:
            score += 0.18

    threat = clean_text(row.get("threat_level")).upper()
    score += min(THREAT_ORDER.get(threat, 1) / 5, 1) * 0.08

    admin_score = safe_float(row.get("admin_loc_score"), 0) or 0
    score += min(admin_score / 9, 1) * 0.06

    if row.get("article_date"):
        score += 0.05

    return round(score, 4)


def rerank(rows, query, category, location):
    ranked = []

    for row in rows:
        d = dict(row)
        d["final_score"] = score_row(
            d,
            query,
            category,
            location,
        )
        ranked.append(d)

    ranked.sort(
        key=lambda x: (
            x.get("final_score", 0),
            safe_datetime(x.get("article_date")),
            safe_int(x.get("admin_loc_score"), 0),
        ),
        reverse=True,
    )

    return ranked


def majority(rows, key):
    scores = defaultdict(float)

    for row in rows:
        value = clean_text(row.get(key))

        if value:
            scores[value] += safe_float(row.get("final_score"), 0.1) or 0.1

    if not scores:
        return ""

    return max(
        scores.items(),
        key=lambda x: x[1],
    )[0]


def majority_threat(rows):
    scores = defaultdict(float)

    for row in rows:
        threat = clean_text(row.get("threat_level")).upper()

        if threat:
            scores[threat] += safe_float(row.get("final_score"), 0.1) or 0.1

    if not scores:
        return "LOW"

    return max(
        scores.items(),
        key=lambda x: x[1],
    )[0]


def max_threat_level(*levels):
    best = "VERY_LOW"

    for level in levels:
        level = clean_text(level).upper()
        if level and THREAT_ORDER.get(level, 0) > THREAT_ORDER.get(best, 0):
            best = level

    return best


def casualty_minimum_threat(casualties=None, medical=None, query=""):
    """
    Operational threat calibration. Layer 6/database threat remains the base,
    but casualty intent/evidence can raise the displayed minimum threat.

    Rules:
    - injuries/blessés/جرحى -> at least MEDIUM
    - deaths/قتلى -> at least HIGH
    - missing persons -> at least MEDIUM
    - medical response alone does not force an upgrade unless casualty terms are
      also present, because responders can appear in non-casualty reports.
    """
    values = []
    values.extend(casualties or [])
    values.extend(medical or [])
    values.append(query or "")
    combined = normalize_key(" ".join(clean_text(x) for x in values))

    killed_terms = [
        "killed", "dead", "death", "deaths", "fatal", "fatalities",
        "mort", "morts", "tue", "tues",
        "قتيل", "قتلى", "قتلي", "شهيد", "شهداء", "استشهد",
    ]
    injured_terms = [
        "injured", "injury", "injuries", "wounded", "hurt",
        "blesse", "blesses", "blessure",
        "جريح", "جرحى", "جرحي", "مصاب", "مصابين", "اصابه", "اصابات",
    ]
    missing_terms = ["missing", "disparu", "disparus", "مفقود", "مفقودين"]

    if any(normalize_key(t) in combined for t in killed_terms):
        return "HIGH"

    if any(normalize_key(t) in combined for t in injured_terms):
        return "MEDIUM"

    if any(normalize_key(t) in combined for t in missing_terms):
        return "MEDIUM"

    return ""


def calibrate_final_threat(base_threat, layer9_threat=None, casualties=None, medical=None, query=""):
    """
    Final displayed threat = Layer 6/database/Layer9 threat with casualty-aware
    minimum calibration. It only upgrades; it never downgrades a higher ML/Layer9
    threat.
    """
    minimum = casualty_minimum_threat(casualties=casualties, medical=medical, query=query)
    return max_threat_level(base_threat or "VERY_LOW", layer9_threat or "", minimum or "")


def empty_location_context():
    return {
        "detected": False,
        "canonical_key": "",
        "name": "",
        "latitude": None,
        "longitude": None,
        "location_id": None,
        "admin_level": "",
        "admin_loc_score": 0,
    }


def same_location_as_context(row, location):
    """
    True when a candidate row belongs to the same Layer 8 location as the
    currently opened investigation/query location.

    Used only for Similar Incidents mode to avoid opening the same operational
    event again. The card should explore other incidents in the same category,
    not repeat the already selected incident/location.
    """
    if not location or not location.get("detected"):
        return False

    query_key = (
        f"canonical:{location.get('canonical_key')}"
        if location.get("canonical_key")
        else location_group_key_fast(
            location.get("name"),
            location.get("latitude"),
            location.get("longitude"),
            location.get("location_id"),
        )
    )

    row_key = location_group_key_fast(
        row.get("location_name"),
        safe_float(row.get("latitude")),
        safe_float(row.get("longitude")),
        clean_text(row.get("location_id")),
    )

    return bool(query_key and row_key and query_key == row_key)


def reorder_similar_category_results(ranked, original_location=None, current_id=None):
    """
    Similar Incidents mode:
    - keep Layer 2 category filtering,
    - keep Layer 8 location understanding,
    - but prioritize OTHER incidents in the same category.

    This restores the old useful behavior: clicking Similar Incidents should not
    return the exact same incident again. It should open another operational
    result from the same incident category. If no other location exists, we keep
    the same-location rows as fallback instead of returning empty results.
    """
    current_id = clean_text(current_id)

    different_location = []
    same_location = []

    for row in ranked:
        if current_id and clean_text(row.get("id")) == current_id:
            continue

        if same_location_as_context(row, original_location):
            same_location.append(row)
        else:
            different_location.append(row)

    if different_location:
        return different_location + same_location

    return same_location



# ==========================================================
# SOURCE EVIDENCE / RELEVANCE RANKING
# ==========================================================

DIRECT_INCIDENT_TERMS = {
    "industrial_explosion": [
        "explosion", "blast", "déflagration", "explosion au", "port explosion",
        "injured", "wounded", "blessé", "blessés", "victims", "casualties",
        "انفجار", "انفجارا", "دوي", "جرحى", "جريح", "مصاب", "ضحايا", "مرفا", "مرفأ",
    ],
    "military_airstrike": [
        "airstrike", "strike", "raid", "bombardment", "frappe", "bombardement",
        "targeted", "target", "غاره", "غارة", "قصف", "استهداف", "مسيره", "مسيرة",
    ],
    "civil_unrest_protest": [
        "protest", "demonstration", "sit-in", "blocked", "road blocked", "manifestation",
        "اعتصام", "احتجاج", "تظاهره", "تظاهرة", "قطع طريق", "اقفال طريق",
    ],
    "urban_fire": [
        "fire", "blaze", "smoke", "incendie", "flames", "حريق", "النيران", "دخان",
    ],
    "wildfire": [
        "wildfire", "forest fire", "bushfire", "feu de forêt", "حريق احراج", "حريق أحراج", "حريق غابات",
    ],
    "flood": [
        "flood", "flooding", "inondation", "سيول", "فيضانات", "فيضان", "مياه", "امطار",
    ],
    "earthquake": [
        "earthquake", "tremor", "quake", "séisme", "زلزال", "هزه", "هزة", "ارتجاج",
    ],
    "road_transport_accident": [
        "accident", "crash", "collision", "road accident", "حادث سير", "تصادم", "دهس", "انقلاب",
    ],
    "armed_clash": [
        "clash", "clashes", "armed", "fighting", "affrontement", "اشتباك", "اشتباكات", "مواجهات",
    ],
    "firearm_incident": [
        "shooting", "gunfire", "fusillade", "اطلاق نار", "إطلاق نار", "رصاص", "مسلح",
    ],
}

INDIRECT_FOLLOWUP_TERMS = [
    # EN
    "anniversary", "mass service", "memorial", "commemoration", "tribute",
    "judicial", "judge", "court", "lawsuit", "investigation committee",
    "minister receives", "delegation", "political", "parliament", "speech",
    "reject that", "accused", "detained", "moral", "legal",
    # FR
    "anniversaire", "messe", "commémoration", "hommage", "judiciaire", "juge",
    "tribunal", "enquête", "délégation", "ministre reçoit", "politique",
    # AR
    "ذكرى", "قداس", "تأبين", "تكريم", "قضائي", "قاضي", "تحقيق قضائي",
    "وفد", "استقبل", "سياسي", "مجلس النواب", "كلمه", "كلمة", "المتهمين", "موقوفين",
]



def row_location_key(row):
    return location_group_key_fast(
        row.get("location_name"),
        safe_float(row.get("latitude")),
        safe_float(row.get("longitude")),
        clean_text(row.get("location_id")),
    )


def location_context_key(location):
    if not location or not location.get("detected"):
        return ""

    canonical = clean_text(location.get("canonical_key"))
    if canonical:
        return f"canonical:{canonical}"

    return location_group_key_fast(
        location.get("name") or location.get("matched_alias"),
        location.get("latitude"),
        location.get("longitude"),
        location.get("location_id"),
    )


def row_matches_location_context(row, location):
    key = location_context_key(location)
    if not key:
        return False
    return row_location_key(row) == key


def row_matches_any_location(row, locations):
    return any(row_matches_location_context(row, loc) for loc in (locations or []))


def make_location_context_from_raw(raw_name, lat=None, lon=None, location_id=None):
    raw_name = strip_location_prefix(raw_name)
    canonical = canonical_location_key(raw_name) or clean_text(location_id)

    if not raw_name and not canonical:
        return empty_location_context()

    if should_exclude_location(raw_name, canonical):
        return empty_location_context()

    if canonical and not canonical_is_operational_location(canonical):
        return empty_location_context()

    return {
        "detected": True,
        "canonical_key": canonical if canonical and not is_country_canonical(canonical) else "",
        "name": raw_name,
        "matched_alias": raw_name,
        "latitude": lat,
        "longitude": lon,
        "location_id": canonical or location_id,
        "admin_level": canonical_admin_level(canonical) or "Location",
        "admin_loc_score": canonical_priority(canonical),
    }


# ==========================================================
# EVIDENCE QUALITY / FALSE-POSITIVE FILTERS
# ==========================================================

DIRECT_INCIDENT_VERBS = [
    # English
    "exploded", "explosion occurred", "blast occurred", "broke out", "caught fire",
    "was hit", "was targeted", "crashed", "collapsed", "flooded", "injured", "wounded", "killed",
    # French
    "a explosé", "explosion au", "explosion à", "s'est produit", "incendie", "blessé", "blessés", "tué", "tués",
    # Arabic
    "وقع", "وقعت", "اندلع", "اندلعت", "انفجر", "انفجار", "استهدف", "استهدفت",
    "ادى الى", "أدى إلى", "اسفر", "أسفر", "اصيب", "أصيب", "جرح", "جرحى", "قتلى",
]

EVIDENCE_REJECTION_PATTERNS = [
    # English/French political/legal/follow-up or background, not direct incident evidence
    r"\bthe debate\b", r"can lebanon reform", r"pressure builds", r"president is returning",
    r"mass service", r"memorial", r"anniversary", r"commemoration", r"tribute",
    r"minister .* receives", r"delegation of families", r"appointing alternate judicial investigator",
    r"judicial investigator", r"court", r"lawsuit", r"we reject that", r"accused", r"detained",
    r"débat", r"réforme", r"anniversaire", r"commémoration", r"messe", r"hommage",
    r"enquête judiciaire", r"juge", r"tribunal", r"délégation",
    # Arabic follow-up/background
    r"ذكرى", r"قداس", r"تأبين", r"تكريم", r"قضائي", r"قاضي", r"تحقيق قضائي",
    r"استقبل", r"وفد", r"سياسي", r"مجلس النواب", r"المتهمين", r"الموقوفين",
    r"من هو", r"ما هو", r"هل", r"لماذا", r"كيف", r"ماذا", r"تحليل", r"تقرير عن", r"خلفيات", r"تداعيات",
]

EVIDENCE_DENIAL_PATTERNS = [
    r"denies? (that )?(an? )?(explosion|fire|clash|shooting)",
    r"no injuries", r"no casualties", r"not true", r"false report", r"rumou?r",
    r"nie .* explosion", r"aucun bless", r"pas de bless", r"fausse information",
    r"ينفي\s+وقوع", r"ينفي\s+حصول", r"ينفي\s+اندلاع", r"لا\s+صحه", r"لا\s+صحة",
    r"غير\s+صحيح", r"اشاعه", r"إشاعة", r"لم\s+تسجل\s+اصابات", r"دون\s+اصابات",
]

# Evidence cards must be direct operational records, not follow-up / condolences / politics.
EVIDENCE_CONTEXT_REJECTION_PATTERNS = [
    # English
    r"\bcondolences?\b", r"\bmourn", r"\btribute\b", r"\bdonation", r"medical supplies",
    r"victims of .*explosion", r"families of .*victims", r"anniversary", r"years? after", r"months? after",
    r"one month after", r"two years after", r"reform itself", r"pressure builds", r"president.*returning",
    r"minister.*receives", r"delegation", r"appointing .* investigator", r"judicial", r"court", r"mass service",
    # French
    r"condoléances", r"deuil", r"hommage", r"anniversaire", r"dons?", r"aide médicale",
    r"victimes de .*explosion", r"familles des victimes", r"mois après", r"ans après",
    # Arabic
    r"يعزي", r"تعزيه", r"تعزية", r"عزاء", r"ينعي", r"نعي", r"حداد", r"نكسا", r"منكسا",
    r"ضحايا\s+انفجار", r"ضحايا\s+الانفجار", r"اهالي\s+الضحايا", r"أهالي\s+الضحايا",
    r"مناسبه\s+مرور", r"مناسبة\s+مرور", r"مرور\s+عام", r"مرور\s+عامين", r"ذكرى",
    r"تبرع", r"تبرعات", r"مساعدات", r"معدات\s+طبيه", r"معدات\s+طبية", r"مستلزمات\s+طبيه",
    r"وفد", r"استقبل", r"قضائي", r"قاضي", r"تحقيق", r"محكمه", r"محكمة",
]

OUTSIDE_OPERATIONAL_LOCATION_HINTS = [
    r"\biran\b", r"\btehran\b", r"\brussia\b", r"\bqatar\b", r"\bras laffan\b", r"\bgaza\b",
    r"ايران", r"إيران", r"طهران", r"قطر", r"راس\s+لفان", r"غزه", r"غزة",
]


def text_has_any_pattern(text_value, patterns):
    text_value = clean_text(text_value)
    text_norm = normalize_key(text_value)
    raw_lower = text_value.lower()

    for pattern in patterns:
        try:
            if re.search(pattern, raw_lower, flags=re.IGNORECASE):
                return True
            if re.search(normalize_key(pattern), text_norm):
                return True
        except Exception:
            p = normalize_key(pattern)
            if p and p in text_norm:
                return True

    return False


def incident_term_positions(text_value, category=""):
    text_norm = normalize_key(text_value)
    terms = []
    terms.extend(DIRECT_INCIDENT_TERMS.get(category, []))
    terms.extend(DIRECT_INCIDENT_VERBS)

    positions = []
    for term in terms:
        term_norm = normalize_key(term)
        if not term_norm:
            continue
        start = 0
        while True:
            idx = text_norm.find(term_norm, start)
            if idx < 0:
                break
            positions.append(idx)
            start = idx + len(term_norm)

    return positions


def aliases_for_evidence_locations(evidence_locations):
    values = []
    for loc in evidence_locations or []:
        raw = clean_text(loc.get("matched_alias")) or clean_text(loc.get("name"))
        canonical = clean_text(loc.get("canonical_key")) or canonical_location_key(raw)
        if raw:
            values.append(raw)
        if canonical:
            values.extend(canonical_location_aliases(canonical))
    return [x for x in unique_names(values) if x and not is_exact_country_name(x) and not is_weak_generic_alias(normalize_key(x))]


def row_has_location_incident_context(row, evidence_locations, category=""):
    """
    Evidence must support the selected operational location, not merely the same category.

    A row passes when:
    - it belongs to the same Layer 8 location, AND
    - the text mentions one alias of that location close to direct incident wording.

    This blocks cases like:
    "من بعبدا إلى الدوحة عون يعزي ضحايا انفجار مصنع بإيران"
    because it is a condolence/follow-up item, not a Baabda explosion report.
    """
    if not evidence_locations:
        return True

    if not row_matches_any_location(row, evidence_locations):
        return False

    text_value = clean_text(row.get("text"))
    text_norm = normalize_key(text_value)

    if not text_norm:
        return False

    aliases = aliases_for_evidence_locations(evidence_locations)
    alias_positions = []
    for alias in aliases:
        alias_norm = normalize_key(alias)
        if not alias_norm:
            continue
        start = 0
        while True:
            idx = text_norm.find(alias_norm, start)
            if idx < 0:
                break
            alias_positions.append(idx)
            start = idx + len(alias_norm)

    # If the location name is not written in the text, we still accept only very
    # short direct messages from trusted structured rows.
    if not alias_positions:
        return len(text_norm) <= 180 and has_direct_incident_language(row, category)

    term_positions = incident_term_positions(text_value, category)
    if not term_positions:
        return False

    # Location and incident wording should be in the same operational sentence/window.
    return any(abs(a - t) <= 180 for a in alias_positions for t in term_positions)


def has_direct_incident_language(row, category=""):
    text_value = clean_text(row.get("text"))
    text_norm = normalize_key(text_value)

    category_terms = DIRECT_INCIDENT_TERMS.get(category, [])
    category_hit = any(normalize_key(t) and normalize_key(t) in text_norm for t in category_terms)
    active_hit = any(normalize_key(t) and normalize_key(t) in text_norm for t in DIRECT_INCIDENT_VERBS)

    casualty_hit = bool(parse_jsonish(row.get("casualties")))
    medical_hit = bool(parse_jsonish(row.get("medical_tags")))

    return bool(category_hit and (active_hit or casualty_hit or medical_hit))


def load_layer15_model_optional():
    global _LAYER15_MODEL
    global _LAYER15_MODEL_AVAILABLE

    if _LAYER15_MODEL_AVAILABLE is not None:
        return _LAYER15_MODEL

    _LAYER15_MODEL_AVAILABLE = False

    if joblib is None or pd is None:
        return None

    # Add project-relative candidates after PROJECT_DIR exists.
    candidates = []
    for p in LAYER15_CANDIDATE_PATHS:
        if p and p not in candidates:
            candidates.append(p)

    for p in [
        os.path.join(PROJECT_DIR, "layer1.5", "incident_classifier_layer15.pkl"),
        os.path.join(GITHUB_DIR, "FYP-Operational-Intelligence", "layer1.5", "incident_classifier_layer15.pkl"),
    ]:
        if p and p not in candidates:
            candidates.append(p)

    for path in candidates:
        if not path or not os.path.exists(path):
            continue

        try:
            _LAYER15_MODEL = joblib.load(path)
            _LAYER15_MODEL_AVAILABLE = True
            print("[Intelligence] Layer 1.5 model loaded for evidence filtering:", path)
            return _LAYER15_MODEL
        except Exception as e:
            print("[Intelligence] Layer 1.5 evidence model load failed:", e)

    return None


def layer15_probability_for_row(row):
    model = load_layer15_model_optional()

    if model is None or pd is None:
        return None

    rid = clean_text(row.get("id")) or normalize_key(clean_text(row.get("text"))[:120])
    if rid in _LAYER15_PROB_CACHE:
        return _LAYER15_PROB_CACHE[rid]

    try:
        lat = safe_float(row.get("latitude"), 0) or 0
        lon = safe_float(row.get("longitude"), 0) or 0
        loc = clean_text(row.get("location_name"))

        feature_row = pd.DataFrame([{
            "text": clean_text(row.get("text")),
            "language": clean_text(row.get("language")) or detect_language(clean_text(row.get("text"))),
            "admin_level": clean_text(row.get("admin_level")) or "UNKNOWN",
            "source_type": clean_text(row.get("source_type")) or "UNKNOWN",
            "admin_loc_score": float(safe_float(row.get("admin_loc_score"), 0) or 0),
            "latitude": float(lat),
            "longitude": float(lon),
            "has_location": int(bool(loc)),
            "has_coordinates": int(lat != 0 and lon != 0),
        }])

        classes = list(getattr(model, "classes_", []))
        if "t" in classes:
            idx = classes.index("t")
        elif "true" in classes:
            idx = classes.index("true")
        elif True in classes:
            idx = classes.index(True)
        else:
            _LAYER15_PROB_CACHE[rid] = None
            return None

        prob = float(model.predict_proba(feature_row)[0][idx])
        _LAYER15_PROB_CACHE[rid] = prob
        return prob

    except Exception:
        _LAYER15_PROB_CACHE[rid] = None
        return None


def passes_layer15_evidence_gate(row):
    prob = layer15_probability_for_row(row)

    # If model is unavailable, do not break the backend. The rule-based gate below
    # still protects evidence quality.
    if prob is None:
        return True

    return prob >= LAYER15_THRESHOLD


def is_evidence_false_positive(row, category=""):
    text_value = clean_text(row.get("text"))

    if not text_value:
        return True

    if text_has_any_pattern(text_value, EVIDENCE_DENIAL_PATTERNS):
        return True

    if text_has_any_pattern(text_value, EVIDENCE_CONTEXT_REJECTION_PATTERNS):
        return True

    # If the article clearly says the incident happened outside the operational
    # Lebanon location, do not use it as evidence for a Lebanon point.
    if text_has_any_pattern(text_value, OUTSIDE_OPERATIONAL_LOCATION_HINTS):
        # Keep only if the row location itself is also outside/unknown; otherwise
        # this is usually a wrongly geocoded evidence item such as Baabda -> Iran.
        row_loc = normalize_key(row.get("location_name"))
        if row_loc and not any(x in row_loc for x in ["iran", "ايران", "qatar", "قطر", "ras laffan"]):
            return True

    # Follow-up articles are not useful evidence cards unless they are a direct
    # short report and not commentary. The direct language check is intentionally
    # conservative to avoid embarrassing Source Evidence.
    if text_has_any_pattern(text_value, EVIDENCE_REJECTION_PATTERNS) and not has_direct_incident_language(row, category):
        return True

    return False


def evidence_row_is_usable(row, category="", evidence_locations=None, strict_location=False):
    if category and clean_text(row.get("incident_subcategory")) != clean_text(category):
        return False

    raw_loc = strip_location_prefix(row.get("location_name"))
    canonical = canonical_location_key(raw_loc)
    if should_exclude_location(raw_loc, canonical):
        return False

    if strict_location:
        if not row_matches_any_location(row, evidence_locations):
            return False
        if not row_has_location_incident_context(row, evidence_locations, category):
            return False

    if is_evidence_false_positive(row, category):
        return False

    if not passes_layer15_evidence_gate(row):
        return False

    # Source Evidence must be direct. If this removes all rows, the UI should show
    # fewer evidence cards instead of wrong cards.
    if not has_direct_incident_language(row, category):
        return False

    return True


def build_location_sql_exact_clauses(evidence_locations, params):
    clauses = []
    seen = set()

    for loc in evidence_locations or []:
        canonical = clean_text(loc.get("canonical_key"))
        aliases = []

        raw = clean_text(loc.get("matched_alias")) or clean_text(loc.get("name"))
        if raw:
            aliases.append(raw)

        if canonical:
            aliases.extend(canonical_location_aliases(canonical))

        for alias in unique_names(aliases):
            if not alias or is_exact_country_name(alias):
                continue
            key_norm = normalize_key(alias)
            if not key_norm or key_norm in seen:
                continue
            seen.add(key_norm)
            key = f"evloc_{len(params)}"
            params[key] = alias
            clauses.append(f"LOWER(location_name) = LOWER(:{key})")

    return clauses


def fetch_evidence_candidates_from_db(category, evidence_locations=None, start_date=None, end_date=None, limit=300):
    params = {"limit": limit}
    where = [
        "is_incident = true",
        "text IS NOT NULL",
        "article_date IS NOT NULL",
    ]

    if category:
        where.append("incident_subcategory = :ev_category")
        params["ev_category"] = category

    loc_clauses = build_location_sql_exact_clauses(evidence_locations or [], params)
    if loc_clauses:
        where.append("(" + " OR ".join(loc_clauses) + ")")

    if start_date:
        where.append("article_date::date >= :ev_start_date")
        params["ev_start_date"] = start_date

    if end_date:
        where.append("article_date::date <= :ev_end_date")
        params["ev_end_date"] = end_date

    return safe_rows(
        f"""
        SELECT
            id,
            text,
            language,
            incident_category,
            incident_subcategory,
            threat_level,
            location_name,
            latitude,
            longitude,
            casualties,
            medical_tags,
            actor_tags,
            source,
            source_type,
            article_date,
            location_id,
            admin_level,
            admin_loc_score
        FROM {UNIFIED_TABLE}
        WHERE {" AND ".join(where)}
        ORDER BY
            article_date DESC NULLS LAST,
            COALESCE(admin_loc_score, 0) DESC,
            id DESC
        LIMIT :limit
        """,
        params,
    )


def direct_incident_score(row, query, category, evidence_locations=None):
    """
    Rank source evidence so the visible cards are direct operational reports,
    not unrelated same-category reports or indirect follow-up articles.
    """
    score = 0.0
    text_value = clean_text(row.get("text"))
    text_norm = normalize_key(text_value)
    source = clean_text(row.get("source"))
    source_type = clean_text(row.get("source_type")).lower()
    row_category = clean_text(row.get("incident_subcategory"))

    if category and row_category == category:
        score += 45

    if evidence_locations and row_matches_any_location(row, evidence_locations):
        score += 150

    if has_direct_incident_language(row, category):
        score += 75

    query_tokens = build_tokens(query)
    if query_tokens:
        hits = sum(1 for token in query_tokens if token in text_norm)
        score += min(hits / max(len(query_tokens), 1), 1.0) * 35

    terms = DIRECT_INCIDENT_TERMS.get(category, [])
    for term in terms:
        term_norm = normalize_key(term)
        if term_norm and term_norm in text_norm:
            score += 8

    if parse_jsonish(row.get("casualties")):
        score += 16
    if parse_jsonish(row.get("medical_tags")):
        score += 8
    if parse_jsonish(row.get("actor_tags")):
        score += 3

    row_loc = strip_location_prefix(row.get("location_name"))
    if row_loc:
        loc_variants = build_location_variants_for_filter(row_loc)[:12]
        for loc in loc_variants:
            loc_norm = normalize_key(loc)
            if loc_norm and loc_norm in text_norm:
                score += 8
                break

    if text_has_any_pattern(text_value, EVIDENCE_REJECTION_PATTERNS):
        score -= 80

    text_len = len(text_value)
    if 30 <= text_len <= 650:
        score += 12
    elif text_len > 1800:
        score -= 30
    elif text_len > 900:
        score -= 15

    if "telegram" in source_type or "telegram" in source.lower():
        score += 8
    if "news" in source_type or source_type in ["media", "website"]:
        score += 2

    prob = layer15_probability_for_row(row)
    if prob is not None:
        score += prob * 30

    score += safe_float(row.get("final_score"), 0) * 20
    score += THREAT_ORDER.get(clean_text(row.get("threat_level")).upper(), 1) * 1.5

    return round(score, 4)


def build_evidence_location_contexts(query_has_explicit_locations, query_locations, operational_location_raw, operational_lat, operational_lon, operational_location_id):
    if query_has_explicit_locations:
        return query_locations or []

    ctx = make_location_context_from_raw(
        operational_location_raw,
        lat=operational_lat,
        lon=operational_lon,
        location_id=operational_location_id,
    )

    return [ctx] if ctx.get("detected") else []


def select_source_evidence_rows(ranked, query, category, evidence_locations=None, limit=8, start_date=None, end_date=None):
    """
    Select evidence shown in the Source Evidence box.

    Strong rule after testing:
    - If a final Layer 8 location exists, evidence must match that same location.
      Showing fewer cards is better than showing a wrong city/location.
    - Evidence is filtered by direct incident wording + rule-based filters + optional
      Layer 1.5 probability when the model exists.
    """
    rows = []
    seen = set()

    def add_rows(items):
        for item in items or []:
            d = dict(item)
            rid = clean_text(d.get("id")) or normalize_key(clean_text(d.get("text"))[:140])
            if rid and rid in seen:
                continue
            if rid:
                seen.add(rid)
            rows.append(d)

    # First fetch a dedicated evidence pool from the DB using exact Layer 8 aliases.
    add_rows(fetch_evidence_candidates_from_db(
        category=category,
        evidence_locations=evidence_locations,
        start_date=start_date,
        end_date=end_date,
        limit=350,
    ))

    # Then add the already-ranked Layer 12 candidates as backup.
    add_rows(ranked or [])

    if not rows:
        return []

    strict_location = bool(evidence_locations)

    usable = [
        row for row in rows
        if evidence_row_is_usable(
            row,
            category=category,
            evidence_locations=evidence_locations,
            strict_location=strict_location,
        )
    ]

    # If strict evidence is empty, keep it empty. Showing one correct evidence item
    # is better than showing eight wrong-location or false-positive items.
    if not usable and not strict_location:
        usable = [
            row for row in rows
            if evidence_row_is_usable(row, category=category, evidence_locations=None, strict_location=False)
        ]

    for row in usable:
        row["evidence_score"] = direct_incident_score(
            row,
            query=query,
            category=category,
            evidence_locations=evidence_locations,
        )

    usable.sort(
        key=lambda x: (
            x.get("evidence_score", 0),
            safe_datetime(x.get("article_date")),
            safe_int(x.get("admin_loc_score", 0)),
        ),
        reverse=True,
    )

    selected = []
    seen_ids = set()
    seen_text = set()

    for row in usable:
        rid = clean_text(row.get("id"))
        text_key = normalize_key(clean_text(row.get("text"))[:220])

        if rid and rid in seen_ids:
            continue
        if text_key and text_key in seen_text:
            continue

        selected.append(row)
        if rid:
            seen_ids.add(rid)
        if text_key:
            seen_text.add(text_key)

        if len(selected) >= limit:
            break

    return selected

# ==========================================================
# RESPONSE BUILDERS
# ==========================================================

def build_source_evidence(rows, lang="en"):
    evidence = []

    for row in rows[:8]:
        source = (
            clean_text(row.get("source"))
            or clean_text(row.get("source_type"))
            or "Unknown"
        )

        source_type = clean_text(row.get("source_type")).lower()

        icon_type = "telegram"
        readable_type = "Telegram"

        if "news" in source_type or source_type in ["media", "website"]:
            icon_type = "news"
            readable_type = "News"

        elif "whatsapp" in source.lower() or "whatsapp" in source_type:
            icon_type = "whatsapp"
            readable_type = "WhatsApp"

        evidence.append({
            "id": row.get("id"),
            "type": readable_type,
            "iconType": icon_type,
            "title": source,
            "sub": iso_date(row.get("article_date")) or "—",
            "body": clean_text(row.get("text"))[:700],
            "language": clean_text(row.get("language")).upper(),
            "threat_level": clean_text(row.get("threat_level")).upper(),
            "location_name": localized_location(
                row.get("location_name"),
                lang,
                lat=safe_float(row.get("latitude")),
                lon=safe_float(row.get("longitude")),
                location_id=clean_text(row.get("location_id")),
            ),
            "location_name_raw": strip_location_prefix(row.get("location_name")),
        })

    return evidence


def build_similar(rows, category, lang="en"):
    counts = defaultdict(
        lambda: {
            "count": 0,
            "score": 0.0,
        }
    )

    for row in rows:
        cat = clean_text(row.get("incident_subcategory"))

        if not cat:
            continue

        counts[cat]["count"] += 1
        counts[cat]["score"] += safe_float(row.get("final_score"), 0) or 0

    items = []

    for cat, values in counts.items():
        avg = values["score"] / max(values["count"], 1)

        if cat == category:
            avg += 0.15

        similarity = max(
            45,
            min(98, round(avg * 100)),
        )

        items.append({
            "title": label_category(cat, lang),
            "incident_subcategory": cat,
            "count": values["count"],
            "similarity": f"{similarity}%",
            "score": round(avg, 4),
        })

    items.sort(
        key=lambda x: (x["score"], x["count"]),
        reverse=True,
    )

    return items[:6]



def build_path_threat_label(threat, lang="en"):
    threat = clean_text(threat).upper()
    if threat:
        value = label_threat(threat, lang)
        if lang == "ar":
            return f"التهديد: {value}"
        if lang == "fr":
            return f"Menace : {value}"
        return f"Threat: {value}"

    return {
        "ar": "تقييم التهديد",
        "fr": "Menace",
        "en": "Threat",
    }.get(lang, "Threat")


def build_path_location_label(location, lang="en"):
    location = clean_text(location)
    if location:
        if lang == "ar":
            return f"الموقع: {location}"
        if lang == "fr":
            return f"Localisation : {location}"
        return f"Location: {location}"

    return {
        "ar": "الموقع",
        "fr": "Localisation",
        "en": "Location",
    }.get(lang, "Location")


def build_path_event_label(reports_count=None, sources_count=None, lang="en"):
    reports = safe_int(reports_count, 0)
    sources = safe_int(sources_count, 0)

    if reports or sources:
        if lang == "ar":
            parts = []
            if reports:
                parts.append(ar_report_phrase(reports))
            if sources:
                parts.append(ar_source_phrase(sources))
            return "دمج الحدث: " + " / ".join(parts)

        if lang == "fr":
            parts = []
            if reports:
                parts.append(f"{reports} rapport" + ("s" if reports != 1 else ""))
            if sources:
                parts.append(f"{sources} source" + ("s" if sources != 1 else ""))
            return "Fusion : " + " / ".join(parts)

        parts = []
        if reports:
            parts.append(f"{reports} report" + ("s" if reports != 1 else ""))
        if sources:
            parts.append(f"{sources} source" + ("s" if sources != 1 else ""))
        return "Fusion: " + " / ".join(parts)

    return {
        "ar": "دمج الحدث",
        "fr": "Fusion événement",
        "en": "Event Fusion",
    }.get(lang, "Event Fusion")


def build_classification_path(category, lang="en", threat="", location="", reports_count=None, sources_count=None):
    """
    Full Intelligence Explorer decision flow.

    The frontend title says Layer 1 → Layer 12, so the backend must not stop at
    Layer 4.1. Layer 4.1 is the final category-classification model, but the
    website result is produced after the later operational layers:

    L5/L11 retrieval, L6 threat intelligence, L8 location intelligence,
    L9 event fusion, L10 multilingual report templates, and L12 assistant
    orchestration.
    """
    lang = lang if lang in ["ar", "en", "fr"] else "en"

    family = "Operational Incident"

    if category in [
        "military_airstrike",
        "military_threat_warning",
        "armed_clash",
        "firearm_incident",
        "explosive_attack",
    ]:
        family = "Societal Hazard"

    elif category in [
        "urban_fire",
        "industrial_explosion",
        "structural_collapse",
        "hazardous_material_release",
        "pollution_event",
        "road_transport_accident",
        "vehicle_rollover",
        "pedestrian_accident",
        "heavy_vehicle_accident",
        "dam_failure",
    ]:
        family = "Technological Hazard"

    elif category in [
        "flood",
        "storm",
        "earthquake",
        "wildfire",
        "drought",
        "heatwave",
        "mass_movement",
    ]:
        family = "Natural Hazard"

    elif category in ["epidemic", "food_water_borne_outbreak"]:
        family = "Biological / Health Hazard"

    if not category:
        category_label = {
            "ar": "غير مصنف",
            "fr": "Non classifié",
            "en": "Unclassified",
        }.get(lang, "Unclassified")
    else:
        category_label = label_category(category, lang)

    return [
        {
            "level": "L1",
            "label": "Incident",
            "active": False,
        },
        {
            "level": "L1.5",
            "label": "Validated",
            "active": False,
        },
        {
            "level": "L2",
            "label": family,
            "active": False,
        },
        {
            "level": "L4.1",
            "label": category_label,
            "active": False,
        },
        {
            "level": "L6",
            "label": build_path_threat_label(threat, lang),
            "active": False,
        },
        {
            "level": "L8",
            "label": build_path_location_label(location, lang),
            "active": False,
        },
        {
            "level": "L9",
            "label": build_path_event_label(reports_count, sources_count, lang),
            "active": False,
        },
        {
            "level": "L10",
            "label": {
                "ar": "قالب التقرير",
                "fr": "Rapport",
                "en": "Report",
            }.get(lang, "Report"),
            "active": False,
        },
        {
            "level": "L11",
            "label": {
                "ar": "استرجاع دلالي",
                "fr": "Recherche sémantique",
                "en": "Retrieval",
            }.get(lang, "Retrieval"),
            "active": False,
        },
        {
            "level": "L12",
            "label": {
                "ar": "نتيجة المساعد",
                "fr": "Résultat assistant",
                "en": "Assistant Result",
            }.get(lang, "Assistant Result"),
            "active": True,
        },
    ]

# ==========================================================
# LAYER 9 HELPERS
# ==========================================================

def get_layer9_event(
    category,
    location,
    lang="en",
    lat=None,
    lon=None,
    location_id=None,
    allow_category_fallback=True,
):
    """
    Select the best Layer 9 event without letting broad aliases create false
    matches. Layer 9 gives the fused operational event; Layer 8 is still used to
    normalize/display its location.
    """
    if not table_exists(LAYER9_TABLE):
        return None

    params = {"limit": 80}
    where = ["1 = 1"]

    if category:
        where.append("incident_subcategory = :category")
        params["category"] = category

    requested_canonical = canonical_location_key(location) if location else ""
    variants = build_location_variants_for_filter(location) if location else []

    if variants:
        location_clauses = []

        for i, loc in enumerate(variants):
            key = f"location_{i}"
            params[key] = loc
            location_clauses.append(f"LOWER(main_location) = LOWER(:{key})")

        # Exact match first. If the Layer 9 table has only slight variants, the
        # candidate scoring below can still use canonical matching, but the SQL
        # should not broaden to unrelated POIs using ILIKE.
        where.append("(" + " OR ".join(location_clauses) + ")")

    rows = safe_rows(
        f"""
        SELECT
            event_id,
            incident_category,
            incident_subcategory,
            first_seen,
            last_seen,
            main_location,
            latitude,
            longitude,
            master_source,
            all_sources,
            reports_count,
            sources_count,
            max_threat_level,
            confidence_level,
            casualties,
            medical_tags,
            actor_tags
        FROM {LAYER9_TABLE}
        WHERE {" AND ".join(where)}
        ORDER BY
            reports_count DESC NULLS LAST,
            sources_count DESC NULLS LAST,
            last_seen DESC NULLS LAST
        LIMIT :limit
        """,
        params,
    )

    # If exact location returned nothing, allow category-only fallback. This is
    # needed for Similar Incidents where we want another event in the same Layer 2
    # category even if it is not the same location.
    if not rows and location and allow_category_fallback:
        params = {"limit": 80}
        where = ["1 = 1"]

        if category:
            where.append("incident_subcategory = :category")
            params["category"] = category

        rows = safe_rows(
            f"""
            SELECT
                event_id,
                incident_category,
                incident_subcategory,
                first_seen,
                last_seen,
                main_location,
                latitude,
                longitude,
                master_source,
                all_sources,
                reports_count,
                sources_count,
                max_threat_level,
                confidence_level,
                casualties,
                medical_tags,
                actor_tags
            FROM {LAYER9_TABLE}
            WHERE {" AND ".join(where)}
            ORDER BY
                reports_count DESC NULLS LAST,
                sources_count DESC NULLS LAST,
                last_seen DESC NULLS LAST
            LIMIT :limit
            """,
            params,
        )

    if not rows:
        return None

    best_row = None
    best_score = -999999

    for candidate in rows:
        candidate = dict(candidate)
        raw_location = strip_location_prefix(candidate.get("main_location"))
        row_lat = safe_float(candidate.get("latitude"))
        row_lon = safe_float(candidate.get("longitude"))
        row_canonical = canonical_location_key(raw_location)

        if should_exclude_location(raw_location, row_canonical):
            continue

        score = 0
        score += safe_int(candidate.get("reports_count"), 1)
        score += safe_int(candidate.get("sources_count"), 1) * 2
        score += THREAT_ORDER.get(clean_text(candidate.get("max_threat_level")).upper(), 1) * 3

        if requested_canonical and row_canonical == requested_canonical:
            score += 100000

        if location and normalize_key(raw_location) == normalize_key(location):
            score += 50000

        # When both coordinates are present, use closeness only as a tie-breaker;
        # never let coordinates override exact names.
        d = canonical_distance_km(lat, lon, row_lat, row_lon)
        if d is not None and d <= 2:
            score += max(0, 200 - d * 50)

        if canonical_is_poi(row_canonical) and requested_canonical and row_canonical != requested_canonical:
            score -= 500

        if score > best_score:
            best_score = score
            best_row = candidate

    if best_row is None:
        return None

    raw_location = strip_location_prefix(best_row.get("main_location"))
    row_lat = safe_float(best_row.get("latitude"))
    row_lon = safe_float(best_row.get("longitude"))
    canonical = canonical_location_key(raw_location)

    row_lat, row_lon = preferred_layer8_coordinates(canonical, row_lat, row_lon)

    return {
        "event_id": best_row.get("event_id"),
        "main_location": localized_location(
            raw_location,
            lang,
            lat=None if raw_name_is_explicit_specific(raw_location) else row_lat,
            lon=None if raw_name_is_explicit_specific(raw_location) else row_lon,
            location_id=canonical,
        ),
        "main_location_raw": raw_location,
        "canonical_location": canonical,
        "latitude": row_lat,
        "longitude": row_lon,
        "reports_count": safe_int(best_row.get("reports_count"), 1),
        "sources_count": safe_int(best_row.get("sources_count"), 1),
        "max_threat_level": clean_text(best_row.get("max_threat_level")).upper(),
        "confidence_level": clean_text(best_row.get("confidence_level")).upper(),
        "all_sources": parse_jsonish(best_row.get("all_sources")),
        "casualties": parse_jsonish(best_row.get("casualties")),
        "medical_tags": parse_jsonish(best_row.get("medical_tags")),
        "actor_tags": parse_jsonish(best_row.get("actor_tags")),
    }


def get_cluster(
    category,
    location,
    lang="en",
    fallback_lat=None,
    fallback_lon=None,
    location_id=None,
    allow_category_fallback=True,
):
    if not table_exists(LAYER9_TABLE):
        return {
            "title": label_cluster_title(category, lang),
            "description": "Layer 9 event table is not available.",
            "incidents": 0,
            "reports": 0,
            "sources": 0,
            "map_points": [],
        }

    params = {"limit": 250}
    where = ["1 = 1"]

    if category:
        where.append("incident_subcategory = :category")
        params["category"] = category

    requested_canonical = canonical_location_key(location) if location else ""
    variants = build_location_variants_for_filter(location) if location else []

    if variants:
        location_clauses = []

        for i, loc in enumerate(variants):
            key = f"location_{i}"
            params[key] = loc
            location_clauses.append(f"LOWER(main_location) = LOWER(:{key})")

        where.append("(" + " OR ".join(location_clauses) + ")")

    raw_points = safe_rows(
        f"""
        SELECT
            event_id,
            main_location,
            latitude,
            longitude,
            reports_count,
            sources_count,
            confidence_level,
            max_threat_level,
            last_seen
        FROM {LAYER9_TABLE}
        WHERE {" AND ".join(where)}
          AND latitude IS NOT NULL
          AND longitude IS NOT NULL
        ORDER BY
            reports_count DESC NULLS LAST,
            sources_count DESC NULLS LAST,
            last_seen DESC NULLS LAST
        LIMIT :limit
        """,
        params,
    )

    # Fallback: category-only if exact location variant did not return points.
    if not raw_points and location and allow_category_fallback:
        params = {"limit": 250}
        where = ["1 = 1"]

        if category:
            where.append("incident_subcategory = :category")
            params["category"] = category

        raw_points = safe_rows(
            f"""
            SELECT
                event_id,
                main_location,
                latitude,
                longitude,
                reports_count,
                sources_count,
                confidence_level,
                max_threat_level,
                last_seen
            FROM {LAYER9_TABLE}
            WHERE {" AND ".join(where)}
              AND latitude IS NOT NULL
              AND longitude IS NOT NULL
            ORDER BY
                reports_count DESC NULLS LAST,
                sources_count DESC NULLS LAST,
                last_seen DESC NULLS LAST
            LIMIT :limit
            """,
            params,
        )

    grouped = {}

    for point in raw_points:
        raw_name = strip_location_prefix(point.get("main_location"))
        lat = safe_float(point.get("latitude"))
        lon = safe_float(point.get("longitude"))
        canonical = canonical_location_key(raw_name)

        if should_exclude_location(raw_name, canonical):
            continue

        if requested_canonical and canonical and canonical != requested_canonical and variants:
            # If the query explicitly selected Beirut/Port/etc., do not include
            # unrelated POIs or locations that only arrived through noisy data.
            continue

        key = location_group_key(raw_name, lat, lon)

        if key not in grouped:
            grouped[key] = {
                "raw_name": raw_name,
                "canonical": canonical,
                "latitude": lat,
                "longitude": lon,
                "reports": 0,
                "sources": 0,
                "events": 0,
                "confidence": clean_text(point.get("confidence_level")),
                "last_seen": point.get("last_seen"),
            }

        grouped[key]["events"] += 1
        grouped[key]["reports"] += safe_int(point.get("reports_count"), 1)
        grouped[key]["sources"] += safe_int(point.get("sources_count"), 1)

        if clean_text(point.get("confidence_level")).upper() == "HIGH":
            grouped[key]["confidence"] = "HIGH"

    map_points = []

    for item in grouped.values():
        point_lat, point_lon = preferred_layer8_coordinates(
            item.get("canonical"),
            item.get("latitude"),
            item.get("longitude"),
        )

        display_name = localized_location(
            item["raw_name"],
            lang,
            lat=None if raw_name_is_explicit_specific(item["raw_name"]) else point_lat,
            lon=None if raw_name_is_explicit_specific(item["raw_name"]) else point_lon,
            location_id=item["canonical"],
        )

        if not display_name or should_exclude_location(item["raw_name"], item.get("canonical")):
            continue

        map_points.append({
            "location": display_name,
            "location_raw": item["raw_name"],
            "canonical_location": item["canonical"],
            "latitude": point_lat,
            "longitude": point_lon,
            "reports": item["reports"],
            "sources": item["sources"],
            "confidence": item["confidence"],
        })

    map_points.sort(key=lambda x: x["reports"], reverse=True)
    map_points = map_points[:12]

    if (
        not map_points
        and location
        and not should_exclude_location(location, canonical_location_key(location))
    ):
        fallback_display = localized_location(
            location,
            lang,
            lat=fallback_lat,
            lon=fallback_lon,
            location_id=location_id,
        )

        if fallback_display:
            fallback_canonical = canonical_location_key(location)
            point_lat, point_lon = preferred_layer8_coordinates(
                fallback_canonical,
                fallback_lat,
                fallback_lon,
            )
            map_points.append({
                "location": fallback_display,
                "location_raw": strip_location_prefix(location),
                "canonical_location": fallback_canonical,
                "latitude": point_lat,
                "longitude": point_lon,
                "reports": 1,
                "sources": 1,
                "confidence": "SEARCH_RESULT",
            })

    total_events = sum(safe_int(x.get("events"), 1) for x in grouped.values())
    total_reports = sum(safe_int(x.get("reports"), 0) for x in grouped.values())
    total_sources = sum(safe_int(x.get("sources"), 0) for x in grouped.values())

    title_location = localized_location(
        location,
        lang,
        lat=fallback_lat,
        lon=fallback_lon,
        location_id=location_id,
    )

    if lang == "ar":
        description = f"أحداث مدمجة من الطبقة 9 حول {title_location}" if title_location else "عنقود أحداث مدمجة من الطبقة 9"
    elif lang == "fr":
        description = f"Événements fusionnés de la couche 9 autour de {title_location}" if title_location else "Cluster d’événements fusionnés de la couche 9"
    else:
        description = f"Layer 9 fused events around {title_location}" if title_location else "Layer 9 fused operational event cluster"

    return {
        "title": label_cluster_title(category, lang),
        "description": description,
        "incidents": total_events,
        "reports": total_reports,
        "sources": total_sources,
        "last_seen": None,
        "map_points": map_points,
    }




def fetch_candidates_for_locations(
    query,
    category,
    locations,
    start_date=None,
    end_date=None,
    forced_category=None,
    limit=900,
):
    """
    Fetch candidates for one or more explicit Layer 8 locations.

    If the query contains multiple locations, we query each location separately
    and merge the results. This prevents one unrelated high-report Layer 9 event
    from taking over the result.
    """
    if not locations:
        return fetch_candidates(
            query=query,
            category=category,
            location=empty_location_context(),
            start_date=start_date,
            end_date=end_date,
            forced_category=forced_category,
            limit=limit,
        )

    combined = []
    seen = set()
    per_location_limit = max(100, int(limit / max(len(locations), 1)))

    for loc in locations:
        rows = fetch_candidates(
            query=query,
            category=category,
            location=loc,
            start_date=start_date,
            end_date=end_date,
            forced_category=forced_category,
            limit=per_location_limit,
        )

        for row in rows:
            row_id = clean_text(row.get("id"))
            if row_id and row_id in seen:
                continue
            if row_id:
                seen.add(row_id)
            combined.append(row)

    if combined:
        return combined[:limit]

    # Last-resort fallback: keep category/date but do not invent a wrong final
    # location. The detected query locations remain the displayed locations.
    return fetch_candidates(
        query=query,
        category=category,
        location=empty_location_context(),
        start_date=start_date,
        end_date=end_date,
        forced_category=forced_category,
        limit=limit,
    )


def get_best_matching_layer9_event_for_locations(category, locations, lang="en"):
    """
    Layer 9 may enrich explicit query locations only if it matches one of them.
    It cannot replace the user-specified location with a category-only cluster.
    """
    best = None
    best_score = -1

    for loc in locations:
        event = get_layer9_event(
            category,
            loc.get("matched_alias") or loc.get("name"),
            lang,
            lat=loc.get("latitude"),
            lon=loc.get("longitude"),
            location_id=loc.get("location_id"),
            allow_category_fallback=False,
        )

        if not event:
            continue

        score = safe_int(event.get("reports_count"), 0) + safe_int(event.get("sources_count"), 0) * 2

        if score > best_score:
            best = event
            best_score = score

    return best


def get_cluster_for_locations(category, locations, lang="en"):
    """
    Combine Layer 9/fallback map points for explicit multi-location queries.
    The map should show exactly the locations the user asked for unless Layer 9
    has matching fused events for those same locations.
    """
    if not locations:
        return get_cluster(category, "", lang)

    combined_points = []
    seen = set()
    total_events = 0
    total_reports = 0
    total_sources = 0

    for loc in locations:
        loc_name = loc.get("matched_alias") or loc.get("name")
        cluster = get_cluster(
            category,
            loc_name,
            lang,
            fallback_lat=loc.get("latitude"),
            fallback_lon=loc.get("longitude"),
            location_id=loc.get("location_id"),
            allow_category_fallback=False,
        )

        total_events += safe_int(cluster.get("incidents"), 0)
        total_reports += safe_int(cluster.get("reports"), 0)
        total_sources += safe_int(cluster.get("sources"), 0)

        expected_canonical = clean_text(loc.get("canonical_key"))

        for point in cluster.get("map_points", []) or []:
            point_canonical = clean_text(point.get("canonical_location"))

            if expected_canonical and point_canonical and point_canonical != expected_canonical:
                continue

            loc_key = location_context_key(loc)
            point_key = (
                f"canonical:{point_canonical}"
                if point_canonical
                else location_group_key_fast(
                    point.get("location_raw") or point.get("location"),
                    safe_float(point.get("latitude")),
                    safe_float(point.get("longitude")),
                    point.get("canonical_location"),
                )
            )

            # For explicit multi-location queries, a Layer 9 point is allowed
            # only when it represents the same requested location. This blocks
            # nearby/wrong names from entering the map panel.
            if loc_key and point_key and point_key != loc_key:
                continue

            key = point_canonical or normalize_key(point.get("location") or point.get("location_raw"))
            if key in seen:
                continue

            display = display_for_location_context(loc, lang)
            point_lat, point_lon = preferred_layer8_coordinates(
                expected_canonical,
                loc.get("latitude") or point.get("latitude"),
                loc.get("longitude") or point.get("longitude"),
            )

            if display:
                point["location"] = display
            point["location_raw"] = loc.get("matched_alias") or loc.get("name") or point.get("location_raw")
            point["canonical_location"] = expected_canonical or point_canonical
            point["latitude"] = point_lat
            point["longitude"] = point_lon

            seen.add(key)
            combined_points.append(point)

    # If Layer 9 has no matching point for one of the explicitly requested
    # locations, add the Layer 8 point so the map still shows the user's query.
    existing_keys = {
        p.get("canonical_location") or normalize_key(p.get("location") or p.get("location_raw"))
        for p in combined_points
    }

    for loc in locations:
        canonical = clean_text(loc.get("canonical_key"))
        key = canonical or normalize_key(loc.get("name"))
        if key in existing_keys:
            continue

        display = display_for_location_context(loc, lang)
        if not display:
            continue

        combined_points.append({
            "location": display,
            "location_raw": loc.get("matched_alias") or loc.get("name"),
            "canonical_location": canonical,
            "latitude": loc.get("latitude"),
            "longitude": loc.get("longitude"),
            "reports": 1,
            "sources": 1,
            "confidence": "QUERY_LOCATION",
        })
        existing_keys.add(key)

    combined_points = [
        p for p in combined_points
        if not should_exclude_location(p.get("location_raw") or p.get("location"), p.get("canonical_location"))
    ]

    combined_points.sort(key=lambda x: safe_int(x.get("reports"), 0), reverse=True)

    title_location = join_location_displays(locations, lang)

    if lang == "ar":
        description = f"أحداث مدمجة من الطبقة 9 حول {title_location}" if title_location else "عنقود أحداث مدمجة من الطبقة 9"
    elif lang == "fr":
        description = f"Événements fusionnés de la couche 9 autour de {title_location}" if title_location else "Cluster d’événements fusionnés de la couche 9"
    else:
        description = f"Layer 9 fused events around {title_location}" if title_location else "Layer 9 fused operational event cluster"

    return {
        "title": label_cluster_title(category, lang),
        "description": description,
        "incidents": total_events or len(combined_points),
        "reports": total_reports or len(combined_points),
        "sources": total_sources or len(combined_points),
        "last_seen": None,
        "map_points": combined_points[:12],
    }

# ==========================================================
# SUMMARY / RECENT
# ==========================================================

def get_recent_investigations(limit=10):
    if not table_exists(LAYER9_TABLE):
        return []

    rows = safe_rows(
        f"""
        SELECT
            event_id,
            incident_subcategory,
            main_location,
            latitude,
            longitude,
            last_seen,
            reports_count,
            sources_count,
            max_threat_level,
            confidence_level
        FROM {LAYER9_TABLE}
        ORDER BY
            last_seen DESC NULLS LAST,
            reports_count DESC NULLS LAST
        LIMIT :limit
        """,
        {
            "limit": limit,
        },
    )

    return [
        {
            "id": row["event_id"],
            "title": (
                f"{label_category(row['incident_subcategory'], 'en')} - "
                f"{localized_location(row['main_location'], 'en', lat=safe_float(row.get('latitude')), lon=safe_float(row.get('longitude')))}"
            ),
            "time": iso_date(row["last_seen"]) or "—",
            "event_id": row["event_id"],
            "incident_subcategory": row["incident_subcategory"],
            "location_name": strip_location_prefix(row["main_location"]),
            "reports_count": safe_int(row["reports_count"], 1),
            "sources_count": safe_int(row["sources_count"], 1),
            "threat_level": clean_text(row["max_threat_level"]).upper(),
            "confidence_level": clean_text(row["confidence_level"]).upper(),
        }
        for row in rows
    ]


# ==========================================================
# ROUTES
# ==========================================================

@intelligence_bp.route("/intelligence/meta", methods=["GET"])
def intelligence_meta():
    layer8_loaded = load_layer8_knowledge_base()

    latest = safe_scalar(
        f"""
        SELECT MAX(article_date)::date
        FROM {UNIFIED_TABLE}
        WHERE article_date IS NOT NULL
          AND is_incident = true
        """
    )

    return jsonify(json_safe({
        "latest_date": latest.strftime("%Y-%m-%d") if latest else None,
        "quick_examples": [
            
            "غارة إسرائيلية استهدفت بنت جبيل",
            "Explosion au port de Beyrouth avec plusieurs blessés",
            "Armed clashes in Tripoli caused injuries",
        ],
        "recent_investigations": get_recent_investigations(),
        "supported_languages": ["ar", "en", "fr"],
        "tables": {
            "unified": table_exists(UNIFIED_TABLE),
            "layer8_kb_loaded": layer8_loaded,
            "layer8_path": str(LAYER8_LOADED_PATH) if LAYER8_LOADED_PATH else None,
            "layer8_canonicals": len(LAYER8_KB),
            "layer8_aliases": len(LAYER8_ALIAS_DICTIONARY),
            "layer12_index_loaded": bool(load_layer12_index()),
            "layer12_index_path": str(_LAYER12_LOADED_PATH) if _LAYER12_LOADED_PATH else None,
            "layer9": table_exists(LAYER9_TABLE),
            "layer10": table_exists(LAYER10_TABLE),
            "layer11": table_exists(LAYER11_TABLE),
        },
    }))


@intelligence_bp.route("/intelligence/recent", methods=["GET"])
def intelligence_recent():
    load_layer8_knowledge_base()

    limit = min(
        max(
            safe_int(request.args.get("limit"), 10),
            1,
        ),
        30,
    )

    return jsonify(json_safe({
        "recent_investigations": get_recent_investigations(limit)
    }))


@intelligence_bp.route("/intelligence/search", methods=["POST"])
def intelligence_search():
    load_layer8_knowledge_base()

    payload = request.get_json(silent=True) or {}

    query = clean_text(payload.get("query"))
    display_language = clean_text(payload.get("display_language")) or detect_language(query)
    start_date = clean_text(payload.get("start_date"))
    end_date = clean_text(payload.get("end_date"))
    forced_category = clean_text(payload.get("incident_subcategory"))
    fast_mode = bool(payload.get("fast_mode"))

    current_id = clean_text(
        payload.get("current_id")
        or payload.get("current_incident_id")
        or payload.get("exclude_id")
    )

    similar_mode = bool(fast_mode and forced_category)
    search_limit = 500 if similar_mode else (300 if fast_mode else 900)

    if display_language not in ["ar", "en", "fr"]:
        display_language = "en"

    if not query:
        return jsonify({"error": "Query is required."}), 400

    detected_category, matched_keywords = detect_category(query)

    # NEW: keep ALL explicit Layer 8 locations from the query.
    query_locations = detect_locations_from_query(query, max_locations=5)
    query_has_explicit_locations = bool(query_locations) and not similar_mode

    original_location = query_locations[0] if query_locations else empty_location_context()
    location = original_location

    # Similar Incidents: category-wide exploration, not current-location filtering.
    if similar_mode:
        location = empty_location_context()
        detected_category = forced_category

    actors = detect_actors(query)
    casualties = detect_casualties(query)
    medical = detect_medical_response(query)

    search_query = label_category(forced_category, "en") if similar_mode else query

    if query_has_explicit_locations:
        rows = fetch_candidates_for_locations(
            query=search_query,
            category=detected_category,
            locations=query_locations,
            start_date=start_date or None,
            end_date=end_date or None,
            forced_category=forced_category or None,
            limit=search_limit,
        )
    else:
        rows = fetch_candidates(
            query=search_query,
            category=detected_category,
            location=location,
            start_date=start_date or None,
            end_date=end_date or None,
            forced_category=forced_category or None,
            limit=search_limit,
        )

    ranked = rerank(
        rows,
        search_query,
        forced_category or detected_category,
        location,
    )

    if similar_mode:
        ranked = reorder_similar_category_results(
            ranked,
            original_location=original_location,
            current_id=current_id,
        )

    if not ranked:
        return jsonify(json_safe({
            "query": query,
            "display_language": display_language,
            "empty": True,
            "message": "No matching operational incidents were found.",
        }))

    top_rows = ranked[:20]
    best = ranked[0]

    category = forced_category or detected_category or majority(top_rows, "incident_subcategory")
    threat = majority_threat(top_rows)

    best_lat = safe_float(best.get("latitude"))
    best_lon = safe_float(best.get("longitude"))
    best_location_id = clean_text(best.get("location_id"))

    if query_has_explicit_locations:
        # The user explicitly named locations. These locations are the final
        # operational locations. Layer 9 may enrich matching events only; it must
        # not replace them with a stronger unrelated category cluster.
        operational_location_display = join_location_displays(query_locations, display_language)
        operational_location_raw = " / ".join([
            clean_text(loc.get("matched_alias")) or clean_text(loc.get("name"))
            for loc in query_locations
            if clean_text(loc.get("matched_alias")) or clean_text(loc.get("name"))
        ])
        operational_canonical = " / ".join([
            clean_text(loc.get("canonical_key"))
            for loc in query_locations
            if clean_text(loc.get("canonical_key"))
        ])
        operational_lat = query_locations[0].get("latitude")
        operational_lon = query_locations[0].get("longitude")
        operational_location_id = "__DISPLAY__" if len(query_locations) > 1 else (query_locations[0].get("location_id") or query_locations[0].get("canonical_key"))

        layer9_event = get_best_matching_layer9_event_for_locations(
            category,
            query_locations,
            display_language,
        )

    else:
        predicted_location_raw = (
            location["name"]
            if location.get("detected")
            else clean_text(best.get("location_name"))
        )

        predicted_location_raw = strip_location_prefix(predicted_location_raw)

        if location.get("detected"):
            location_lat = location.get("latitude") or best_lat
            location_lon = location.get("longitude") or best_lon
            location_id = location.get("location_id") or best_location_id
        else:
            location_lat = best_lat
            location_lon = best_lon
            location_id = best_location_id

        predicted_location_display = localized_location(
            predicted_location_raw,
            display_language,
            lat=location_lat,
            lon=location_lon,
            location_id=location_id,
        )

        predicted_canonical = canonical_location_key(predicted_location_raw)

        layer9_event = get_layer9_event(
            category,
            predicted_location_raw,
            display_language,
            lat=location_lat,
            lon=location_lon,
            location_id=location_id,
            allow_category_fallback=True,
        )

        operational_location_raw = predicted_location_raw
        operational_location_display = predicted_location_display
        operational_canonical = predicted_canonical
        operational_lat = location_lat
        operational_lon = location_lon
        operational_location_id = location_id

        if layer9_event:
            layer9_raw_location = strip_location_prefix(
                layer9_event.get("main_location_raw")
                or layer9_event.get("main_location")
            )

            layer9_lat = safe_float(layer9_event.get("latitude"))
            layer9_lon = safe_float(layer9_event.get("longitude"))

            if layer9_raw_location:
                operational_location_raw = layer9_raw_location

            if layer9_lat is not None:
                operational_lat = layer9_lat

            if layer9_lon is not None:
                operational_lon = layer9_lon

            operational_canonical = (
                layer9_event.get("canonical_location")
                or canonical_location_key(operational_location_raw)
                or predicted_canonical
            )

            operational_location_id = operational_canonical or location_id

            operational_location_display = localized_location(
                operational_location_raw,
                display_language,
                lat=operational_lat,
                lon=operational_lon,
                location_id=operational_location_id,
            )

    summary_reports = layer9_event.get("reports_count", 1) if layer9_event else (len(ranked[:10]) if query_has_explicit_locations else 1)
    summary_sources = layer9_event.get("sources_count", 1) if layer9_event else len(set(clean_text(r.get("source")) for r in ranked[:10]))
    summary_threat = layer9_event.get("max_threat_level") if layer9_event else threat
    # Casualty wording in the AI Summary must follow the query intent, not the
    # broad Layer 9 fused-event metadata. Layer 9 can contain old mixed casualty
    # states, so importing it blindly was producing "killed + injured" even when
    # the user only asked for injuries or did not ask for casualties at all.
    summary_casualties = build_summary_casualties(
        casualties,
        query,
        best_row=best,
        layer9_event=layer9_event,
    )

    final_threat = calibrate_final_threat(
        base_threat=threat,
        layer9_threat=summary_threat,
        casualties=summary_casualties,
        medical=medical,
        query=query,
    )

    # Keep the investigation card and AI Summary consistent. Previously the
    # card could show VERY_LOW while the summary used Layer 9 CRITICAL.
    threat = final_threat
    summary_threat = final_threat

    ai_summary = build_clean_ai_summary(
        category=category,
        threat=summary_threat or threat,
        location=operational_location_display if query_has_explicit_locations else operational_location_raw,
        lang=display_language,
        reports_count=summary_reports,
        sources_count=summary_sources,
        casualties=summary_casualties,
        lat=operational_lat,
        lon=operational_lon,
        location_id="__DISPLAY__" if query_has_explicit_locations else operational_location_id,
    )

    detected_locations = []

    def add_detected_location(display_name, raw_name, loc_type, color, lat, lon, canonical):
        raw_name = strip_location_prefix(raw_name)
        canonical = clean_text(canonical) or canonical_location_key(raw_name)

        # Final guard: POIs/institutions/responders must not be displayed as
        # incident locations. They belong in Detected Entities / medical response.
        if canonical and not canonical_is_operational_location(canonical):
            return

        if not display_name and raw_name:
            display_name = localized_location(
                raw_name,
                display_language,
                lat=lat,
                lon=lon,
                location_id=canonical,
            )

        if not display_name and not raw_name:
            return

        key = canonical or normalize_key(display_name or raw_name)

        if any((x.get("canonical_location") or normalize_key(x.get("name"))) == key for x in detected_locations):
            return

        detected_locations.append({
            "name": display_name or raw_name,
            "name_raw": raw_name,
            "type": loc_type or "Location",
            "color": color,
            "latitude": lat,
            "longitude": lon,
            "canonical_location": canonical,
        })

    if query_has_explicit_locations:
        # Exactly what the user typed: one detected location if one was listed,
        # multiple detected locations if multiple were listed.
        for loc in query_locations:
            display = display_for_location_context(loc, display_language)
            add_detected_location(
                display,
                loc.get("matched_alias") or loc.get("name"),
                loc.get("admin_level") or "Layer 8 detected location",
                "text-red-400",
                loc.get("latitude"),
                loc.get("longitude"),
                loc.get("canonical_key"),
            )
    else:
        if layer9_event and operational_location_raw:
            add_detected_location(
                operational_location_display,
                operational_location_raw,
                "Layer 9 fused event location",
                "text-purple-400",
                operational_lat,
                operational_lon,
                operational_canonical,
            )

        if location.get("detected"):
            add_detected_location(
                localized_location(
                    location["name"],
                    display_language,
                    lat=location.get("latitude") or best_lat,
                    lon=location.get("longitude") or best_lon,
                    location_id=location.get("location_id") or best_location_id,
                ),
                location["name"],
                location.get("admin_level") or "Layer 8 detected location",
                "text-red-400",
                location.get("latitude") or best_lat,
                location.get("longitude") or best_lon,
                location.get("canonical_key") or canonical_location_key(location["name"]),
            )

        best_location_raw = strip_location_prefix(best.get("location_name"))
        best_canonical = canonical_location_key(best_location_raw)

        if best_location_raw:
            add_detected_location(
                localized_location(
                    best_location_raw,
                    display_language,
                    lat=best_lat,
                    lon=best_lon,
                    location_id=best_location_id,
                ),
                best_location_raw,
                clean_text(best.get("admin_level")) or "Unified incident location",
                "text-orange-400",
                best_lat,
                best_lon,
                best_canonical,
            )

    detected_locations = [
        loc for loc in detected_locations
        if not should_exclude_location(loc.get("name_raw") or loc.get("name"), loc.get("canonical_location"))
        and clean_text(loc.get("name"))
        and (not clean_text(loc.get("canonical_location")) or canonical_is_operational_location(loc.get("canonical_location")))
    ]

    detected_entities = []
    entity_by_identity = {}

    def add_entity(name, entity_type, color):
        name = clean_text(name)
        entity_type = clean_text(entity_type)
        if not name:
            return

        identity = canonical_entity_identity(name)
        if not identity:
            return

        priority = entity_type_priority(entity_type)
        display_name = label_entity_from_identity(identity, name, display_language)
        existing = entity_by_identity.get(identity)

        if existing and existing.get("priority", 0) >= priority:
            return

        entity_by_identity[identity] = {
            "name": display_name,
            "type": entity_type,
            "color": color,
            "priority": priority,
        }

    # 1) Entities directly detected from the user query and best context using
    # the multilingual keyword files. This catches response actors such as
    # firefighting teams / défense civile / فرق الإطفاء even when the DB actor
    # tags are empty.
    for ent in detect_entities_from_keyword_files(query, clean_text(best.get("text"))[:600], display_language):
        add_entity(ent.get("name"), ent.get("type"), ent.get("color", "text-teal-400"))

    # 2) Backward-compatible actor list used by older frontend cards.
    for actor in actors:
        add_entity(
            actor,
            "Detected Actor",
            "text-red-400" if normalize_key(actor) in [normalize_key("Israel"), normalize_key("Hezbollah")] else "text-teal-400",
        )

    # 3) Database actor tags, but keep generic/empty noise out.
    actor_tags = parse_jsonish(best.get("actor_tags"))

    for tag in actor_tags:
        tag = clean_text(tag)
        if not tag:
            continue
        if normalize_key(tag) in {"none", "null", "[]", "{}"}:
            continue
        add_entity(tag, "Database Actor Tag", "text-orange-400")

    detected_entities = sorted(
        [
            {
                "name": item.get("name"),
                "type": item.get("type"),
                "color": item.get("color"),
            }
            for item in entity_by_identity.values()
        ],
        key=lambda item: entity_type_priority(item.get("type")),
        reverse=True,
    )

    confidence = round(
        max(
            55,
            min(
                98,
                (safe_float(best.get("final_score"), 0.5) * 100)
                + (15 if layer9_event else 0)
                + (8 if query_has_explicit_locations or location.get("detected") else 0),
            ),
        )
    )

    evidence_locations = build_evidence_location_contexts(
        query_has_explicit_locations,
        query_locations,
        operational_location_raw,
        operational_lat,
        operational_lon,
        operational_location_id,
    )

    evidence_rows = select_source_evidence_rows(
        ranked,
        query=search_query if similar_mode else query,
        category=category,
        evidence_locations=evidence_locations,
        limit=8,
        start_date=start_date or None,
        end_date=end_date or None,
    )

    source_evidence = build_source_evidence(evidence_rows, display_language)
    similar_incidents = build_similar(ranked, category, display_language)

    if query_has_explicit_locations:
        cluster = get_cluster_for_locations(category, query_locations, display_language)
    else:
        cluster = get_cluster(
            category,
            operational_location_raw,
            display_language,
            fallback_lat=operational_lat,
            fallback_lon=operational_lon,
            location_id=operational_location_id,
            allow_category_fallback=True,
        )

    response = {
        "query": query,
        "query_language": detect_language(query),
        "display_language": display_language,
        "empty": False,
        "fast_mode": fast_mode,
        "similar_mode": similar_mode,
        "explicit_locations": query_has_explicit_locations,
        "investigation": {
            "id": best.get("id"),
            "event_id": layer9_event.get("event_id") if layer9_event else None,
            "title": (
                f"{label_category(category, display_language)} - {operational_location_display}"
                if operational_location_display
                else label_category(category, display_language)
            ),
            "title_en": (
                f"{label_category(category, 'en')} - "
                f"{join_location_displays(query_locations, 'en') if query_has_explicit_locations else localized_location(operational_location_raw, 'en', lat=operational_lat, lon=operational_lon, location_id=operational_location_id)}"
                if operational_location_raw
                else label_category(category, "en")
            ),
            "subtitle": clean_text(best.get("text"))[:220],
            "article_date": iso_date(best.get("article_date")),
            "language": clean_text(best.get("language")).upper(),
            "threat_level": threat,
            "threat_label": label_threat(threat, display_language),
            "confidence_score": confidence,
            "sources_count": summary_sources,
            "reports_count": summary_reports,
            "classification": category,
            "classification_label": label_category(category, display_language),
            "classification_label_en": label_category(category, "en"),
            "location_name": operational_location_display,
            "location_name_raw": operational_location_raw,
            "canonical_location": operational_canonical,
            "latitude": operational_lat,
            "longitude": operational_lon,
            "source": clean_text(best.get("source")),
            "source_type": clean_text(best.get("source_type")),
            "best_match_score": safe_float(best.get("final_score"), 0),
            "status": "VERIFIED" if confidence >= 75 else "REVIEW",
        },
        "detected_locations": detected_locations[:5],
        "detected_entities": detected_entities[:8],
        "detected_casualties": casualties,
        "detected_medical_response": medical,
        "ai_tags": [
            x for x in [
                label_category(category, display_language) if category else "",
                operational_location_display,
                *actors[:2],
                *casualties[:2],
            ]
            if x
        ][:6],
        "ai_summary": ai_summary,
        "source_evidence": source_evidence,
        "similar_incidents": similar_incidents,
        "matched_keywords": matched_keywords,
        "semantic_signals": [
            x for x in [
                label_category(category, display_language) if category else "",
                *matched_keywords[:4],
                "geographic match" if operational_location_display else "",
                "actor indicators" if actors else "",
                "casualty indicators" if casualties else "",
            ]
            if x
        ][:8],
        "classification_path": build_classification_path(
            category,
            display_language,
            threat=threat,
            location=operational_location_display,
            reports_count=summary_reports,
            sources_count=summary_sources,
        ),
        "cluster": cluster,
        "layer9_event": layer9_event,
        "method": {
            "Controller": "Layer 12 Operational Intelligence Assistant",
            "Location": "Layer 8 Geographic Intelligence",
            "Events": "Layer 9 Event Fusion",
            "Multilingual": "Layer 10 Report Templates",
            "Retrieval": "Layer 12 semantic index + PostgreSQL hybrid retrieval",
            "EvidenceGate": "Rule-based operational filter + optional Layer 1.5 verification",
            "Database": UNIFIED_TABLE,
            "Layer8_KB": "layer8\\geojson_knowledge_base_v2.pkl" if LAYER8_LOADED_PATH else "Not loaded",
            "Layer12_Index": "layer12\\assistant_index\\incident_search_index.pkl" if _LAYER12_LOADED_PATH else "Not loaded",
        },
        "top_matches": [
            {
                "id": row.get("id"),
                "incident_subcategory": row.get("incident_subcategory"),
                "incident_subcategory_label": label_category(row.get("incident_subcategory"), display_language),
                "threat_level": row.get("threat_level"),
                "location_name": localized_location(
                    row.get("location_name"),
                    display_language,
                    lat=safe_float(row.get("latitude")),
                    lon=safe_float(row.get("longitude")),
                    location_id=clean_text(row.get("location_id")),
                ),
                "location_name_raw": strip_location_prefix(row.get("location_name")),
                "canonical_location": canonical_location_key(row.get("location_name")),
                "source": row.get("source"),
                "source_type": row.get("source_type"),
                "article_date": iso_date(row.get("article_date")),
                "score": row.get("final_score"),
                "text_preview": clean_text(row.get("text"))[:700],
            }
            for row in ranked[:12]
        ],
    }

    return jsonify(json_safe(response))
