#hon need layer8 from ML 
from flask import Blueprint, jsonify, request
from sqlalchemy import text
from config import db
from collections import defaultdict
from datetime import timedelta
import math
import os
import pickle
import re

risk_bp = Blueprint("risk", __name__)

TABLE = "unified_incidents_dataset"

# OR CHOOSE V3 BHES BETTER
GEOJSON_KB_FILE = r"/app/data/FYP-Operational-Intelligence/layer8/geojson_knowledge_base_v2.pkl"

LEBANON_BBOX = {
    "min_lon": 35.05,
    "max_lon": 36.70,
    "min_lat": 33.05,
    "max_lat": 34.75,
}

MAP_W = 260
MAP_H = 260

# Default analysis window length when no dates are supplied:
# last 30 days counted back from the most recent incident in the DB.
DEFAULT_WINDOW_DAYS = 30

THREAT_SCORE = {
    "very_low": 1,
    "very low": 1,
    "low": 2,
    "medium": 3,
    "high": 4,
    "critical": 5,
}

RISK_COLORS = {
    "Very Low": "#16a34a",
    "Low": "#22c55e",
    "Medium": "#eab308",
    "High": "#f97316",
    "Very High": "#ef4444",
}

REGION_COLORS = {
    "Akkar": "#22c55e",
    "North": "#eab308",
    "Mount Lebanon": "#eab308",
    "Beirut": "#f97316",
    "Beqaa": "#f97316",
    "Baalbek-Hermel": "#f97316",
    "South": "#ef4444",
    "Nabatieh": "#ef4444",
    "Other": "#94a3b8",
}

RISK_REGION_PATHS = [
    {"name": "Akkar", "path": "M210,15 L300,10 L320,75 L260,95 L215,70 Z"},
    {"name": "North", "path": "M150,75 L260,95 L255,150 L175,165 L130,120 Z"},
    {"name": "Mount Lebanon", "path": "M130,120 L175,165 L165,210 L95,215 L80,165 Z"},
    {"name": "Beirut", "path": "M95,215 L165,210 L160,235 L100,240 Z"},
    {"name": "Beqaa", "path": "M165,165 L255,150 L270,230 L195,260 L160,235 Z"},
    {"name": "South", "path": "M60,240 L100,240 L160,235 L155,300 L90,330 L55,290 Z"},
    {"name": "Nabatieh", "path": "M90,330 L155,300 L195,260 L185,320 L130,360 Z"},
]

EXCLUDED_LOCATIONS = {
    "لبنان",
    "lebanon",
    "south lebanon",
    "north lebanon",
    "southern lebanon",
    "northern lebanon",
}

PALESTINE_BORDER = [
    (35.10, 33.10), (35.18, 33.13), (35.32, 33.15),
    (35.44, 33.19), (35.52, 33.24), (35.56, 33.31),
]

SYRIA_BORDER = [
    (35.62, 33.12), (35.72, 33.35), (35.83, 33.62),
    (36.00, 33.85), (36.15, 34.10), (36.30, 34.35),
    (36.48, 34.55), (36.62, 34.68),
]


def normalize_key(name):
    if name is None:
        return None

    name = str(name).strip().lower()

    name = name.replace("أ", "ا")
    name = name.replace("إ", "ا")
    name = name.replace("آ", "ا")
    name = name.replace("ة", "ه")
    name = name.replace("ى", "ي")

    name = re.sub(r"[^\w\s\u0600-\u06FF-]", "", name)
    name = re.sub(r"\s+", " ", name).strip()

    return name or None


def load_geojson_kb():
    if not os.path.exists(GEOJSON_KB_FILE):
        return {}, {}

    try:
        with open(GEOJSON_KB_FILE, "rb") as f:
            kb = pickle.load(f)

        return (
            kb.get("knowledge_base", {}),
            kb.get("alias_dictionary", {}),
        )
    except Exception:
        return {}, {}


KNOWLEDGE_BASE, ALIAS_DICTIONARY = load_geojson_kb()


def canonical_location(name):
    key = normalize_key(name)

    if key is None:
        return "UNKNOWN"

    return ALIAS_DICTIONARY.get(key, name)


def safe_float(v):
    try:
        return float(v)
    except Exception:
        return None


def norm_threat(v):
    return str(v or "").strip().lower().replace(" ", "_")


def threat_score(v):
    return THREAT_SCORE.get(norm_threat(v), 1)


def map_xy(lon, lat):
    x = ((lon - LEBANON_BBOX["min_lon"]) / (LEBANON_BBOX["max_lon"] - LEBANON_BBOX["min_lon"])) * MAP_W
    y = MAP_H - ((lat - LEBANON_BBOX["min_lat"]) / (LEBANON_BBOX["max_lat"] - LEBANON_BBOX["min_lat"])) * MAP_H

    return (
        round(max(5, min(MAP_W - 5, x)), 1),
        round(max(5, min(MAP_H - 5, y)), 1),
    )


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)

    a = (
        math.sin(dp / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    )

    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def min_distance_to_border(lat, lon, border):
    return min(
        haversine_km(lat, lon, b_lat, b_lon)
        for b_lon, b_lat in border
    )


def region_from_location(location):
    loc = str(location or "").lower()

    if any(x in loc for x in ["beirut", "بيروت", "beyrouth"]):
        return "Beirut"

    if any(x in loc for x in ["bint", "بنت جبيل", "nabatieh", "نبطية", "marjayoun", "مرجعيون"]):
        return "Nabatieh"

    if any(x in loc for x in ["tyre", "صور", "saida", "صيدا", "south", "جنوب"]):
        return "South"

    if any(x in loc for x in ["baalbek", "بعلبك", "hermel", "هرمل"]):
        return "Baalbek-Hermel"

    if any(x in loc for x in ["zahle", "زحلة", "beqaa", "bekaa", "بقاع"]):
        return "Beqaa"

    if any(x in loc for x in ["tripoli", "طرابلس", "north", "شمال"]):
        return "North"

    if any(x in loc for x in ["akkar", "عكار"]):
        return "Akkar"

    if any(x in loc for x in ["jounieh", "جونية", "baabda", "بعبدا", "aley", "عاليه", "metn", "المتن"]):
        return "Mount Lebanon"

    return "Other"


def risk_level(score):
    if score >= 81:
        return "Very High"
    if score >= 61:
        return "High"
    if score >= 41:
        return "Medium"
    if score >= 21:
        return "Low"
    return "Very Low"


def clamp(v, lo=0, hi=100):
    return max(lo, min(hi, v))


def pct(part, total):
    if total == 0:
        return 0.0
    return round((part / total) * 100, 1)


def get_default_window():
    """
    Returns (default_start, default_end, previous_start, previous_end)
    using DEFAULT_WINDOW_DAYS counted back from the latest incident
    date in the database (not from today's real-world date).
    """
    latest_incident_date = db.session.execute(
        text(f"""
            SELECT MAX(article_date)::date
            FROM {TABLE}
            WHERE is_incident = true
        """)
    ).scalar()

    if latest_incident_date:
        default_end = latest_incident_date.strftime("%Y-%m-%d")
        default_start = (
            latest_incident_date - timedelta(days=DEFAULT_WINDOW_DAYS)
        ).strftime("%Y-%m-%d")
        previous_start = (
            latest_incident_date - timedelta(days=DEFAULT_WINDOW_DAYS * 2)
        ).strftime("%Y-%m-%d")
        previous_end = default_start
    else:
        default_end = "2024-12-31"
        default_start = "2024-12-01"
        previous_start = "2024-11-01"
        previous_end = "2024-12-01"

    return latest_incident_date, default_start, default_end, previous_start, previous_end


@risk_bp.route("/risk/filters", methods=["GET"])
def get_risk_filter_options():
    """
    Populates the Filters dropdown with real distinct values from the DB
    instead of a hardcoded list - incident types and threat levels that
    actually occur in unified_incidents_dataset.
    """
    type_rows = db.session.execute(
        text(f"""
            SELECT DISTINCT incident_subcategory
            FROM {TABLE}
            WHERE is_incident = true
              AND incident_subcategory IS NOT NULL
            ORDER BY incident_subcategory
        """)
    ).scalars().all()

    threat_rows = db.session.execute(
        text(f"""
            SELECT DISTINCT threat_level
            FROM {TABLE}
            WHERE is_incident = true
              AND threat_level IS NOT NULL
            ORDER BY threat_level
        """)
    ).scalars().all()

    return jsonify({
        "incident_types": list(type_rows),
        "threat_levels": list(threat_rows),
    })


@risk_bp.route("/risk", methods=["GET"])
def get_risk_assessment():

    latest_incident_date, default_start, default_end, previous_start, previous_end = get_default_window()

    start_date = request.args.get("start_date", default_start)
    end_date = request.args.get("end_date", default_end)

    filter_type = request.args.get("type")
    filter_threat = request.args.get("threat")

    if filter_type:
        filter_type = filter_type.strip().lower().replace(" ", "_")

    if filter_threat:
        filter_threat = filter_threat.strip().lower().replace(" ", "_")

    type_clause = """
        AND REPLACE(LOWER(COALESCE(incident_subcategory,'')), ' ', '_') = :filter_type
    """ if filter_type else ""

    threat_clause = """
        AND REPLACE(LOWER(COALESCE(threat_level,'')), ' ', '_') = :filter_threat
    """ if filter_threat else ""

    params = {
        "start_date": start_date,
        "end_date": end_date,
        **({"filter_type": filter_type} if filter_type else {}),
        **({"filter_threat": filter_threat} if filter_threat else {}),
    }

    rows = db.session.execute(
        text(f"""
            SELECT
                id,
                location_name,
                incident_category,
                incident_subcategory,
                threat_level,
                latitude,
                longitude,
                admin_loc_score,
                article_date
            FROM {TABLE}
            WHERE is_incident = true
              AND article_date BETWEEN :start_date AND :end_date
              AND latitude IS NOT NULL
              AND longitude IS NOT NULL
              AND latitude BETWEEN 33.0 AND 34.8
              AND longitude BETWEEN 35.0 AND 36.8
              {type_clause}
              {threat_clause}
        """),
        params,
    ).mappings().all()

    total_incidents = len(rows)

    location_map = defaultdict(lambda: {
        "count": 0,
        "threat_sum": 0,
        "high_critical": 0,
        "precision_sum": 0,
        "lat_sum": 0,
        "lon_sum": 0,
        "types": defaultdict(int),
        "region": "Other",
    })

    region_map = defaultdict(lambda: {
        "count": 0,
        "threat_sum": 0,
        "high_critical": 0,
        "precision_sum": 0,
    })

    sector_map = defaultdict(lambda: {
        "count": 0,
        "threat_sum": 0,
    })

    border_high_count = 0

    for r in rows:
        lat = safe_float(r["latitude"])
        lon = safe_float(r["longitude"])

        if lat is None or lon is None:
            continue

        raw_loc = r["location_name"] or "UNKNOWN"
        loc_key = normalize_key(raw_loc)

        if loc_key in EXCLUDED_LOCATIONS:
            continue

        canon = canonical_location(raw_loc)
        region = region_from_location(canon)

        score = threat_score(r["threat_level"])
        precision = safe_float(r["admin_loc_score"]) or 5
        incident_type = str(r["incident_subcategory"] or "other").lower().replace(" ", "_")

        is_high_critical = 1 if score >= 4 else 0

        location_map[canon]["count"] += 1
        location_map[canon]["threat_sum"] += score
        location_map[canon]["high_critical"] += is_high_critical
        location_map[canon]["precision_sum"] += precision
        location_map[canon]["lat_sum"] += lat
        location_map[canon]["lon_sum"] += lon
        location_map[canon]["types"][incident_type] += 1
        location_map[canon]["region"] = region

        region_map[region]["count"] += 1
        region_map[region]["threat_sum"] += score
        region_map[region]["high_critical"] += is_high_critical
        region_map[region]["precision_sum"] += precision

        sector = "Other"
        if incident_type in ["military_airstrike", "armed_clash", "military_threat_warning", "explosive_attack", "firearm_incident"]:
            sector = "Security"
        elif incident_type in ["epidemic", "food_water_borne_outbreak"]:
            sector = "Health"
        elif incident_type in ["urban_fire", "industrial_explosion", "structural_collapse", "hazardous_material_release"]:
            sector = "Infrastructure"
        elif incident_type in ["flood", "storm", "wildfire", "earthquake", "pollution_event", "heatwave", "drought"]:
            sector = "Environment"
        elif incident_type in ["road_transport_accident", "vehicle_rollover", "pedestrian_accident", "heavy_vehicle_accident"]:
            sector = "Transport"
        elif incident_type in ["civil_unrest_protest"]:
            sector = "Social"

        sector_map[sector]["count"] += 1
        sector_map[sector]["threat_sum"] += score

        border_distance = min(
            min_distance_to_border(lat, lon, PALESTINE_BORDER),
            min_distance_to_border(lat, lon, SYRIA_BORDER),
        )

        if border_distance <= 20 and score >= 4:
            border_high_count += 1

    # Location risk table
    locations = []

    max_location_count = max(
        [v["count"] for v in location_map.values()] or [1]
    )

    for loc, v in location_map.items():
        count = v["count"]

        if count == 0:
            continue

        avg_threat = v["threat_sum"] / count
        high_pct = pct(v["high_critical"], count)
        avg_precision = v["precision_sum"] / count

        frequency_score = (count / max_location_count) * 100
        threat_score_component = (avg_threat / 5) * 100
        high_component = high_pct
        precision_component = (avg_precision / 9) * 100

        risk_score = (
            frequency_score * 0.35
            + threat_score_component * 0.35
            + high_component * 0.20
            + precision_component * 0.10
        )

        risk_score = round(clamp(risk_score), 1)

        lat = v["lat_sum"] / count
        lon = v["lon_sum"] / count
        x, y = map_xy(lon, lat)

        level = risk_level(risk_score)

        locations.append({
            "name": loc,
            "region": v["region"],
            "incident_count": int(count),
            "avg_threat": round(avg_threat, 2),
            "high_critical_percent": high_pct,
            "risk_score": risk_score,
            "risk_level": level,
            "color": RISK_COLORS[level],
            "lat": lat,
            "lon": lon,
            "x": x,
            "y": y,
        })

    locations.sort(key=lambda x: x["risk_score"], reverse=True)

    # Regional risk
    max_region_count = max(
        [v["count"] for v in region_map.values()] or [1]
    )

    region_scores = {}

    for region, v in region_map.items():
        count = v["count"]

        if count == 0:
            continue

        avg_threat = v["threat_sum"] / count
        high_pct = pct(v["high_critical"], count)
        avg_precision = v["precision_sum"] / count

        score = (
            ((count / max_region_count) * 100) * 0.35
            + ((avg_threat / 5) * 100) * 0.35
            + high_pct * 0.20
            + ((avg_precision / 9) * 100) * 0.10
        )

        score = round(clamp(score), 1)
        level = risk_level(score)

        region_scores[region] = {
            "name": region,
            "score": score,
            "level": level,
            "color": RISK_COLORS[level],
            "incidents": int(count),
        }

    risk_by_area = []

    for item in RISK_REGION_PATHS:
        region = item["name"]
        data = region_scores.get(region, {
            "score": 0,
            "level": "Very Low",
            "color": RISK_COLORS["Very Low"],
            "incidents": 0,
        })

        risk_by_area.append({
            **item,
            "score": data["score"],
            "level": data["level"],
            "color": data["color"],
            "incidents": data["incidents"],
        })

    # Overall score
    if total_incidents > 0:
        overall_avg_threat = sum(threat_score(r["threat_level"]) for r in rows) / total_incidents
        overall_high_pct = pct(
            sum(1 for r in rows if threat_score(r["threat_level"]) >= 4),
            total_incidents,
        )
    else:
        overall_avg_threat = 0
        overall_high_pct = 0

    overall_score = round(clamp(
        (overall_avg_threat / 5) * 55
        + overall_high_pct * 0.35
        + min(total_incidents / 10000, 1) * 10
    ), 1)

    overall_level = risk_level(overall_score)

    # Risk drivers
    armed_count = sum(
        1 for r in rows
        if str(r["incident_subcategory"] or "").lower().replace(" ", "_")
        in ["military_airstrike", "armed_clash", "military_threat_warning", "explosive_attack", "firearm_incident"]
    )

    medical_count = sum(
        1 for r in rows
        if str(r["incident_subcategory"] or "").lower().replace(" ", "_")
        in ["epidemic", "food_water_borne_outbreak"]
    )

    infra_count = sum(
        1 for r in rows
        if str(r["incident_subcategory"] or "").lower().replace(" ", "_")
        in ["urban_fire", "industrial_explosion", "structural_collapse", "hazardous_material_release"]
    )

    risk_drivers = [
        {
            "label": "Armed Conflict Activity",
            "value": round(min(1, armed_count / max(total_incidents, 1)), 2),
            "color": "bg-red-500",
        },
        {
            "label": "Incident Frequency",
            "value": round(min(1, total_incidents / 10000), 2),
            "color": "bg-red-500",
        },
        {
            "label": "High/Critical Share",
            "value": round(overall_high_pct / 100, 2),
            "color": "bg-red-500",
        },
        {
            "label": "Border Proximity Risk",
            "value": round(min(1, border_high_count / max(total_incidents, 1)), 2),
            "color": "bg-red-500",
        },
        {
            "label": "Infrastructure Vulnerability",
            "value": round(min(1, infra_count / max(total_incidents, 1)), 2),
            "color": "bg-red-500",
        },
        {
            "label": "Health Risk Activity",
            "value": round(min(1, medical_count / max(total_incidents, 1)), 2),
            "color": "bg-blue-500",
        },
        {
            "label": "Location Precision",
            "value": round(sum(v["precision_sum"] for v in location_map.values()) / max(sum(v["count"] for v in location_map.values()) * 9, 1), 2),
            "color": "bg-blue-500",
        },
    ]

    # Sector radar
    sector_names = ["Security", "Health", "Infrastructure", "Environment", "Transport", "Social", "Other"]

    sector_radar = []

    for s in sector_names:
        v = sector_map.get(s, {"count": 0, "threat_sum": 0})
        count = v["count"]
        avg = v["threat_sum"] / count if count else 0

        current = round(clamp((avg / 5) * 65 + min(count / max(total_incidents, 1), 1) * 35), 1)

        sector_radar.append({
            "label": s,
            "current": current,
            "threshold": 55 if s != "Security" else 70,
        })

    # Risk terrain points
    terrain_points = []

    for loc in locations[:20]:
        terrain_points.append({
            "x": loc["x"],
            "y": loc["y"],
            "r": round(8 + (loc["risk_score"] / 100) * 22, 1),
            "color": loc["color"],
            "name": loc["name"],
            "score": loc["risk_score"],
        })

    # Previous-window trend by region (window immediately preceding
    # the current start_date/end_date, same length, anchored to the
    # latest incident date rather than calendar years)
    prev_params = {
        "previous_start": previous_start,
        "previous_end": previous_end,
    }

    prev_rows = db.session.execute(
        text(f"""
            SELECT
                location_name,
                threat_level
            FROM {TABLE}
            WHERE is_incident = true
              AND article_date BETWEEN :previous_start AND :previous_end
              AND location_name IS NOT NULL
        """),
        prev_params,
    ).mappings().all()

    prev_region = defaultdict(lambda: {
        "count": 0,
        "threat_sum": 0,
        "high": 0,
    })

    for r in prev_rows:
        region = region_from_location(canonical_location(r["location_name"]))
        ts = threat_score(r["threat_level"])
        prev_region[region]["count"] += 1
        prev_region[region]["threat_sum"] += ts
        prev_region[region]["high"] += 1 if ts >= 4 else 0

    max_prev_count = max([v["count"] for v in prev_region.values()] or [1])

    risk_trend_by_area = []

    for region, now in region_scores.items():
        prev = prev_region.get(region, {"count": 0, "threat_sum": 0, "high": 0})

        if prev["count"]:
            prev_avg = prev["threat_sum"] / prev["count"]
            prev_score = round(clamp(
                ((prev["count"] / max_prev_count) * 100) * 0.4
                + ((prev_avg / 5) * 100) * 0.4
                + pct(prev["high"], prev["count"]) * 0.2
            ), 1)
        else:
            prev_score = 0

        change = round(now["score"] - prev_score, 1)

        risk_trend_by_area.append({
            "area": region,
            "score_current": now["score"],
            "score_previous": prev_score,
            "change": f"{change:+.1f}",
            "trend": "up" if change >= 0 else "down",
        })

    risk_trend_by_area.sort(key=lambda x: x["score_current"], reverse=True)

    # Population exposure approximation
    population_exposure = [
        {
            "label": "High Risk Exposure",
            "value": f"{int(sum(r['incidents'] for r in region_scores.values() if r['score'] >= 61)):,}",
            "pct": f"{pct(sum(r['incidents'] for r in region_scores.values() if r['score'] >= 61), total_incidents)}%",
            "color": "#ef4444",
        },
        {
            "label": "Medium Risk Exposure",
            "value": f"{int(sum(r['incidents'] for r in region_scores.values() if 41 <= r['score'] < 61)):,}",
            "pct": f"{pct(sum(r['incidents'] for r in region_scores.values() if 41 <= r['score'] < 61), total_incidents)}%",
            "color": "#eab308",
        },
        {
            "label": "Low Risk Exposure",
            "value": f"{int(sum(r['incidents'] for r in region_scores.values() if r['score'] < 41)):,}",
            "pct": f"{pct(sum(r['incidents'] for r in region_scores.values() if r['score'] < 41), total_incidents)}%",
            "color": "#22c55e",
        },
    ]

    # Alerts
    risk_alerts = []

    for loc in locations[:8]:
        trend_label = "Rising Fast ↑" if loc["risk_score"] >= 81 else "Rising" if loc["risk_score"] >= 61 else "Stable"

        risk_alerts.append({
            "area": loc["name"],
            "level": f"{loc['risk_level']} Risk",
            "score": loc["risk_score"],
            "trend": trend_label,
            "color": (
                "text-red-400"
                if loc["risk_score"] >= 81
                else "text-orange-400"
                if loc["risk_score"] >= 61
                else "text-yellow-400"
            ),
        })

    # Scenario simulation
    scenarios = [
        {
            "name": "Current Trend",
            "sub": "(Baseline)",
            "score": overall_score,
            "color": RISK_COLORS[overall_level],
            "points": "0,18 15,15 30,17 45,12 60,14 75,9 90,11",
        },
        {
            "name": "Escalation Scenario",
            "sub": "(+25% Incidents)",
            "score": round(clamp(overall_score * 1.25), 1),
            "color": "#ef4444",
            "points": "0,20 15,17 30,15 45,10 60,8 75,4 90,2",
        },
        {
            "name": "Improvement Scenario",
            "sub": "(+30% Mitigation)",
            "score": round(clamp(overall_score * 0.70), 1),
            "color": "#22c55e",
            "points": "0,15 15,16 30,14 45,16 60,18 75,17 90,20",
        },
    ]

    return jsonify({
        "meta": {
            "start_date": start_date,
            "end_date": end_date,
            "total_incidents": total_incidents,
            "overall_risk_score": overall_score,
            "overall_risk_level": overall_level,
            "active_type_filter": filter_type,
            "active_threat_filter": filter_threat,
            "latest_incident_date": latest_incident_date.strftime("%Y-%m-%d") if latest_incident_date else None,
            "geojson_aliases_loaded": len(ALIAS_DICTIONARY),
            "default_window_days": DEFAULT_WINDOW_DAYS,
        },
        "risk_by_area": risk_by_area,
        "risk_score_distribution": {
            "score": overall_score,
            "level": overall_level,
            "color": RISK_COLORS[overall_level],
        },
        "risk_guide": [
            {"range": "0 – 20", "level": "Very Low Risk", "color": "text-green-400"},
            {"range": "21 – 40", "level": "Low Risk", "color": "text-lime-400"},
            {"range": "41 – 60", "level": "Medium Risk", "color": "text-yellow-400"},
            {"range": "61 – 80", "level": "High Risk", "color": "text-orange-400"},
            {"range": "81 – 100", "level": "Very High Risk", "color": "text-red-400"},
        ],
        "risk_drivers": risk_drivers,
        "sector_radar": sector_radar,
        "risk_trend_by_area": risk_trend_by_area,
        "scenarios": scenarios,
        "population_exposure": population_exposure,
        "risk_alerts": risk_alerts,
        "terrain_points": terrain_points,
        "top_risk_locations": locations[:20],
    })
