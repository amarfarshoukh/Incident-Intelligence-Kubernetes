from flask import Blueprint, jsonify, request
from sqlalchemy import text
from config import db
from collections import defaultdict
from datetime import timedelta, datetime as dt
import json
import re
import os


heatmap_bp = Blueprint("heatmap", __name__)

TABLE = "unified_incidents_dataset"


# ==========================================================
# LAYER 8 FILE LOADING
# ==========================================================

def load_json_file(path_candidates, default):
    for path in path_candidates:
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception as e:
            print(f"[Heatmap] Failed loading {path}: {e}")

    print("[Heatmap] Layer 8 file not found. Using empty fallback.")
    return default


BASE_DIR = os.path.abspath(
    os.path.join(
        os.path.dirname(__file__),
        "..",
        "..",
        ".."
    )
)

KB = load_json_file(
    [
        r"/app/data/FYP-Operational-Intelligence/layer8/geojson_knowledge_base_preview.json",
        os.path.join(BASE_DIR, "FYP-Operational-Intelligence", "layer8", "geojson_knowledge_base_preview.json"),
        os.path.join(BASE_DIR, "layer8", "geojson_knowledge_base_preview.json"),
        os.path.join(os.getcwd(), "layer8", "geojson_knowledge_base_preview.json"),
    ],
    {}
)

ALIAS_DICT = load_json_file(
    [
        r"/app/data/FYP-Operational-Intelligence/layer8/geojson_alias_dictionary_v2.json",
        os.path.join(BASE_DIR, "FYP-Operational-Intelligence", "layer8", "geojson_alias_dictionary_v2.json"),
        os.path.join(BASE_DIR, "layer8", "geojson_alias_dictionary_v2.json"),
        os.path.join(os.getcwd(), "layer8", "geojson_alias_dictionary_v2.json"),
    ],
    {}
)


# ==========================================================
# CONSTANTS
# ==========================================================

LEBANON_BBOX = {
    "min_lon": 35.05,
    "max_lon": 36.70,
    "min_lat": 33.05,
    "max_lat": 34.75,
}

MAP_W = 300
MAP_H = 280

THREAT_SCORE = {
    "very_low": 1,
    "very low": 1,
    "low": 2,
    "medium": 3,
    "high": 4,
    "critical": 5,
}

THREAT_COLORS = {
    "critical": "#ef4444",
    "high": "#f97316",
    "medium": "#eab308",
    "low": "#22c55e",
    "very_low": "#2563eb",
}

TYPE_COLORS = {
    "military_airstrike": "#ef4444",
    "armed_clash": "#f97316",
    "road_transport_accident": "#eab308",
    "urban_fire": "#3b82f6",
    "explosive_attack": "#f97316",
    "civil_unrest_protest": "#14b8a6",
    "military_threat_warning": "#64748b",
    "industrial_explosion": "#eab308",
    "firearm_incident": "#ec4899",
    "flood": "#1d4ed8",
    "storm": "#94a3b8",
    "other": "#64748b",
}

CATEGORY_LABELS = {
    "military_airstrike": "Airstrikes",
    "armed_clash": "Armed Clashes",
    "road_transport_accident": "Road Accidents",
    "urban_fire": "Fires",
}

EXCLUDED_LOCATIONS = {
    "LEBANON",
    "SOUTH_LEBANON",
    "NORTH_LEBANON",
    "UNITED",
    "UNITED_NATIONS",
    "الكنيسه",
    "كنيسه",
    "لبنان",
}


# ==========================================================
# HELPERS
# ==========================================================

def parse_date(value):
    if not value:
        return None

    try:
        return dt.strptime(str(value)[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def normalize_alias_key(name):
    if not name:
        return ""

    key = str(name).strip().lower()

    key = (
        key.replace("أ", "ا")
           .replace("إ", "ا")
           .replace("آ", "ا")
           .replace("ة", "ه")
           .replace("ى", "ي")
    )

    key = re.sub(r"\s+", " ", key)

    return key.strip()


def normalize_alias(name):
    if not name:
        return "UNKNOWN"

    key = normalize_alias_key(name)

    return ALIAS_DICT.get(
        key,
        name
    )


def get_display_name(canonical, language="en"):
    item = KB.get(canonical)

    if not item:
        if canonical and canonical != "UNKNOWN":
            return str(canonical).replace("_", " ").title()

        return None

    aliases = item.get("aliases", [])

    arabic = []
    latin = []

    for alias in aliases:
        if re.search(r"[\u0600-\u06FF]", str(alias)):
            arabic.append(alias)
        else:
            latin.append(alias)

    if language == "ar":
        if arabic:
            return arabic[0]

        if latin:
            return latin[0]

        return str(canonical).replace("_", " ").title()

    if language == "fr":
        if len(latin) >= 2:
            return latin[1]

        if latin:
            return latin[0]

        return str(canonical).replace("_", " ").title()

    if latin:
        return latin[0]

    if arabic:
        return arabic[0]

    return str(canonical).replace("_", " ").title()


def normalize(value):
    return (value or "").strip().lower().replace(" ", "_")


def threat_to_score(value):
    return THREAT_SCORE.get(
        normalize(value),
        1
    )


def score_to_color(score):
    if score >= 4.5:
        return THREAT_COLORS["critical"]

    if score >= 3.5:
        return THREAT_COLORS["high"]

    if score >= 2.5:
        return THREAT_COLORS["medium"]

    if score >= 1.5:
        return THREAT_COLORS["low"]

    return THREAT_COLORS["very_low"]


def type_to_color(value):
    return TYPE_COLORS.get(
        normalize(value),
        TYPE_COLORS["other"]
    )


def map_xy(lon, lat):
    x = (
        (lon - LEBANON_BBOX["min_lon"]) /
        (LEBANON_BBOX["max_lon"] - LEBANON_BBOX["min_lon"])
    ) * MAP_W

    y = MAP_H - (
        (lat - LEBANON_BBOX["min_lat"]) /
        (LEBANON_BBOX["max_lat"] - LEBANON_BBOX["min_lat"])
    ) * MAP_H

    return (
        round(max(8, min(MAP_W - 8, x)), 1),
        round(max(8, min(MAP_H - 8, y)), 1),
    )


def get_first_incident_date():
    first_date = db.session.execute(
        text(f"""
            SELECT MIN(article_date)::date
            FROM {TABLE}
            WHERE is_incident = true
              AND article_date IS NOT NULL
        """)
    ).scalar()

    if first_date:
        return first_date

    return dt.strptime("2024-01-01", "%Y-%m-%d").date()


def get_latest_incident_date():
    latest_date = db.session.execute(
        text(f"""
            SELECT MAX(article_date)::date
            FROM {TABLE}
            WHERE is_incident = true
              AND article_date IS NOT NULL
        """)
    ).scalar()

    return latest_date


def calculate_range_from_anchor(range_name, anchor_date):
    first_date = get_first_incident_date()

    if not anchor_date:
        anchor_date = get_latest_incident_date()

    if not anchor_date:
        anchor_date = dt.strptime("2026-12-31", "%Y-%m-%d").date()

    if range_name == "Last 24h":
        start_date = anchor_date - timedelta(days=1)

    elif range_name == "Last 7 Days":
        start_date = anchor_date - timedelta(days=7)

    elif range_name == "Last 30 Days":
        start_date = anchor_date - timedelta(days=30)

    elif range_name == "All Time":
        start_date = first_date

    else:
        start_date = anchor_date - timedelta(days=30)

    return (
        start_date.strftime("%Y-%m-%d"),
        anchor_date.strftime("%Y-%m-%d")
    )


def resolve_requested_dates(latest_date):
    density_range = request.args.get(
        "range",
        "Last 30 Days"
    )

    requested_start = parse_date(
        request.args.get("start_date")
    )

    requested_end = parse_date(
        request.args.get("end_date")
    )

    # ------------------------------------------------------
    # IMPORTANT:
    # If the user already selected an end date, the range
    # buttons become relative to this selected end date.
    #
    # Example:
    # selected end_date = 2026-06-30
    # Last 7 Days = 2026-06-23 → 2026-06-30
    # Last 30 Days = 2026-05-31 → 2026-06-30
    # ------------------------------------------------------

    if requested_end:
        start_date, end_date = calculate_range_from_anchor(
            density_range,
            requested_end
        )

        return (
            start_date,
            end_date,
            "selected_period_range"
        )

    if requested_start and requested_end:
        if requested_start > requested_end:
            requested_start, requested_end = requested_end, requested_start

        return (
            requested_start.strftime("%Y-%m-%d"),
            requested_end.strftime("%Y-%m-%d"),
            "custom"
        )

    start_date, end_date = calculate_range_from_anchor(
        density_range,
        latest_date
    )

    return (
        start_date,
        end_date,
        "latest_period_range"
    )


def build_blobs(
    rows,
    color_mode="threat",
    limit=12,
    display_lang="en"
):
    grouped = defaultdict(
        lambda: {
            "count": 0,
            "lat_sum": 0,
            "lon_sum": 0,
            "threat_sum": 0,
            "types": defaultdict(int),
        }
    )

    for row in rows:
        loc = normalize_alias(
            row["location_name"]
        )

        if str(loc).upper() in EXCLUDED_LOCATIONS:
            continue

        lat = float(row["latitude"])
        lon = float(row["longitude"])

        typ = normalize(
            row["incident_subcategory"]
        )

        threat_score = threat_to_score(
            row["threat_level"]
        )

        g = grouped[loc]

        g["count"] += 1
        g["lat_sum"] += lat
        g["lon_sum"] += lon
        g["threat_sum"] += threat_score
        g["types"][typ] += 1

    hotspots = []

    for loc, g in grouped.items():
        count = g["count"]

        if count <= 0:
            continue

        lat = g["lat_sum"] / count
        lon = g["lon_sum"] / count

        x, y = map_xy(
            lon,
            lat
        )

        avg_threat = g["threat_sum"] / count

        dominant_type = max(
            g["types"].items(),
            key=lambda item: item[1]
        )[0]

        display_name = get_display_name(
            loc,
            display_lang
        )

        if not display_name:
            continue

        hotspots.append(
            {
                "canonical": loc,
                "name": display_name,
                "x": x,
                "y": y,
                "lat": lat,
                "lon": lon,
                "count": count,
                "avg_threat": avg_threat,
                "dominant_type": dominant_type,
            }
        )

    hotspots.sort(
        key=lambda h: h["count"],
        reverse=True
    )

    max_count = max(
        (h["count"] for h in hotspots),
        default=1
    )

    blobs = []

    for h in hotspots[:limit]:
        if color_mode == "type":
            color = type_to_color(
                h["dominant_type"]
            )
        else:
            color = score_to_color(
                h["avg_threat"]
            )

        blobs.append(
            {
                "name": h["name"],
                "x": h["x"],
                "y": h["y"],
                "lat": h["lat"],
                "lon": h["lon"],
                "r": round(
                    10 + (h["count"] / max_count) * 28,
                    1
                ),
                "color": color,
                "incidents": int(h["count"]),
                "count": int(h["count"]),
                "avg_threat": round(
                    h["avg_threat"],
                    2
                ),
                "type": h["dominant_type"],
            }
        )

    return blobs, hotspots


BASE_QUERY = f"""
    SELECT
        id,
        location_name,
        latitude,
        longitude,
        incident_subcategory,
        threat_level,
        article_date,
        admin_loc_score
    FROM {TABLE}
    WHERE is_incident = true
      AND article_date >= CAST(:start_date AS timestamp)
      AND article_date < (CAST(:end_date AS date) + INTERVAL '1 day')
      AND latitude IS NOT NULL
      AND longitude IS NOT NULL
      AND latitude BETWEEN 33.0 AND 34.8
      AND longitude BETWEEN 35.0 AND 36.8
      AND COALESCE(admin_loc_score, 0) >= 6
"""


# ==========================================================
# ROUTE
# ==========================================================

@heatmap_bp.route("/heatmap", methods=["GET"])
def get_heatmap_data():
    latest_date = get_latest_incident_date()

    density_range = request.args.get(
        "range",
        "Last 30 Days"
    )

    threat_filter = request.args.get(
        "threat",
        "Critical"
    )

    display_lang = request.args.get(
        "lang",
        "en"
    )

    start_date, end_date, date_mode = resolve_requested_dates(
        latest_date
    )

    threat_param = None

    if threat_filter and threat_filter.lower() != "all":
        threat_param = normalize(
            threat_filter
        )

    threat_clause = """
        AND REPLACE(
            LOWER(
                COALESCE(threat_level, '')
            ),
            ' ',
            '_'
        ) = :threat
    """ if threat_param else ""

    base_params = {
        "start_date": start_date,
        "end_date": end_date,
    }

    threat_params = {
        **base_params,
        **({"threat": threat_param} if threat_param else {}),
    }

    rows = db.session.execute(
        text(BASE_QUERY),
        base_params
    ).mappings().all()

    threat_rows = db.session.execute(
        text(BASE_QUERY + threat_clause),
        threat_params
    ).mappings().all()

    density_blobs, all_hotspots = build_blobs(
        rows,
        color_mode="type",
        limit=12,
        display_lang=display_lang
    )

    threat_blobs, threat_hotspots = build_blobs(
        threat_rows,
        color_mode="threat",
        limit=12,
        display_lang=display_lang
    )

    label_source = all_hotspots[:12]

    hotspots = [
        {
            "name": h["name"],
            "x": h["x"],
            "y": h["y"],
            "lat": h["lat"],
            "lon": h["lon"],
            "incidents": int(h["count"]),
            "count": int(h["count"]),
        }
        for h in label_source
    ]

    category_maps = []

    for cat, label in CATEGORY_LABELS.items():
        cat_rows = [
            row for row in rows
            if normalize(row["incident_subcategory"]) == cat
        ]

        blobs, _ = build_blobs(
            cat_rows,
            color_mode="type",
            limit=6,
            display_lang=display_lang
        )

        category_maps.append(
            {
                "name": label,
                "value": cat,
                "blobs": blobs,
            }
        )

    monthly = defaultdict(list)

    for row in rows:
        if row["article_date"]:
            month = row["article_date"].strftime("%b")
            monthly[month].append(row)

    month_labels = [
        "Jan", "Feb", "Mar", "Apr", "May", "Jun",
        "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"
    ]

    timeline = []

    for month in month_labels:
        month_blobs, _ = build_blobs(
            monthly.get(month, []),
            color_mode="threat",
            limit=4,
            display_lang=display_lang
        )

        timeline.append(
            {
                "month": month,
                "blobs": month_blobs,
                "count": len(monthly.get(month, [])),
            }
        )

    current_start = dt.strptime(
        start_date,
        "%Y-%m-%d"
    ).date()

    current_end = dt.strptime(
        end_date,
        "%Y-%m-%d"
    ).date()

    period_days = max(
        1,
        (current_end - current_start).days
    )

    previous_end_dt = current_start
    previous_start_dt = current_start - timedelta(
        days=period_days
    )

    previous_start = previous_start_dt.strftime(
        "%Y-%m-%d"
    )

    previous_end = previous_end_dt.strftime(
        "%Y-%m-%d"
    )

    prev_rows = db.session.execute(
        text(f"""
            SELECT
                location_name,
                latitude,
                longitude,
                incident_subcategory,
                threat_level,
                article_date,
                admin_loc_score
            FROM {TABLE}
            WHERE is_incident = true
              AND article_date >= CAST(:previous_start AS timestamp)
              AND article_date < CAST(:previous_end AS timestamp)
              AND latitude IS NOT NULL
              AND longitude IS NOT NULL
              AND latitude BETWEEN 33.0 AND 34.8
              AND longitude BETWEEN 35.0 AND 36.8
              AND COALESCE(admin_loc_score, 0) >= 6
        """),
        {
            "previous_start": previous_start,
            "previous_end": previous_end,
        }
    ).mappings().all()

    prev_counts = defaultdict(int)

    for row in prev_rows:
        loc = normalize_alias(
            row["location_name"]
        )

        if str(loc).upper() not in EXCLUDED_LOCATIONS:
            prev_counts[loc] += 1

    top_hotspots = []

    for i, h in enumerate(all_hotspots):
        current = h["count"]
        previous = prev_counts.get(
            h["canonical"],
            0
        )

        if current > previous:
            trend = "up"
        elif current < previous:
            trend = "down"
        else:
            trend = "flat"

        top_hotspots.append(
            {
                "rank": i + 1,
                "name": h["name"],
                "incidents": int(current),
                "trend": trend,
            }
        )

    return jsonify(
        {
            "meta": {
                "start_date": start_date,
                "end_date": end_date,
                "date_mode": date_mode,
                "density_range": density_range,
                "threat_filter": threat_filter,
                "total_rows": len(rows),
                "threat_rows": len(threat_rows),
                "latest_incident_date": (
                    latest_date.strftime("%Y-%m-%d")
                    if latest_date
                    else None
                ),
            },
            "hotspots": hotspots,
            "density_blobs": density_blobs,
            "threat_blobs": threat_blobs,
            "category_maps": category_maps,
            "timeline_months": month_labels,
            "timeline": timeline,
            "top_hotspots": top_hotspots[:8],
            "all_hotspots": top_hotspots,
        }
    )