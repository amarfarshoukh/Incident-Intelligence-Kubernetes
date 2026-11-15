from flask import Blueprint, jsonify, request
from sqlalchemy import text
from config import db
import math
from collections import defaultdict
import re
import json
import os
from pathlib import Path

LAYER8_PREVIEW_PATH = os.getenv(
    "LAYER8_PREVIEW_PATH",
    str(Path(__file__).resolve().parents[2] / "data" / "layer8" / "geojson_knowledge_base_preview.json")
)
with open(
    LAYER8_PREVIEW_PATH,
    "r",
    encoding="utf-8"
) as f:
    KB = json.load(f)
with open(
    r"/app/data/FYP-Operational-Intelligence/layer8/geojson_alias_dictionary_v2.json",
    "r",
    encoding="utf-8"
) as f:
    ALIAS_DICT = json.load(f)
geospatial_bp = Blueprint("geospatial", __name__)

TABLE = "unified_incidents_dataset"

LEBANON_BBOX = {
    "min_lon": 35.05, "max_lon": 36.70,
    "min_lat": 33.05, "max_lat": 34.75,
}

THREAT_SCORE = {
    "very low": 1, "very_low": 1,
    "low": 2, "medium": 3,
    "high": 4, "critical": 5,
}

TYPE_COLORS = {
    "military airstrike":        "#ef4444",
    "military_airstrike":        "#ef4444",
    "armed clash":               "#f97316",
    "armed_clash":               "#f97316",
    "industrial explosion":      "#eab308",
    "industrial_explosion":      "#eab308",
    "explosive attack":          "#f97316",
    "explosive_attack":          "#f97316",
    "road accident":             "#22c55e",
    "road transport accident":   "#22c55e",
    "road_transport_accident":   "#22c55e",
    "urban fire":                "#a855f7",
    "urban_fire":                "#a855f7",
    "fire":                      "#a855f7",
    "flood":                     "#1d4ed8",
    "storm":                     "#94a3b8",
    "protest":                   "#14b8a6",
    "protest / demonstration":   "#14b8a6",
    "civil unrest protest":      "#14b8a6",
    "civil_unrest_protest":      "#14b8a6",
    "firearm incident":          "#ec4899",
    "firearm_incident":          "#ec4899",
    "epidemic":                  "#06b6d4",
    "other":                     "#64748b",
}

REGION_COLORS = {
    "South":           "#ef4444",
    "Nabatieh":        "#f97316",
    "Beqaa":           "#eab308",
    "Mount Lebanon":   "#22c55e",
    "North":           "#3b82f6",
    "Beirut":          "#6366f1",
    "Akkar":           "#a855f7",
    "Baalbek-Hermel":  "#14b8a6",
    "Other":           "#94a3b8",
}

RANK_COLORS = [
    "bg-red-500", "bg-orange-500", "bg-yellow-500", "bg-green-500",
    "bg-blue-500", "bg-purple-500", "bg-pink-500", "bg-cyan-500",
    "bg-teal-500", "bg-slate-400",
]

LEBANON_REGION_PATHS = [
    {"name": "North",        "color": "#3b82f6", "path": "M150,10 L250,15 L260,75 L175,90 L140,55 Z"},
    {"name": "Akkar",        "color": "#a855f7", "path": "M150,10 L80,30 L75,70 L140,55 Z"},
    {"name": "Mount Lebanon","color": "#22c55e", "path": "M140,55 L175,90 L165,150 L95,160 L80,100 Z"},
    {"name": "Beqaa",        "color": "#eab308", "path": "M175,90 L260,75 L270,160 L195,190 L165,150 Z"},
    {"name": "Beirut",       "color": "#6366f1", "path": "M80,100 L95,160 L75,165 L65,120 Z"},
    {"name": "South",        "color": "#ef4444", "path": "M65,165 L95,160 L165,150 L195,190 L160,250 L80,260 L50,210 Z"},
    {"name": "Nabatieh",     "color": "#f97316", "path": "M80,260 L160,250 L195,190 L185,235 L120,280 Z"},
]

# Border polylines (lon, lat) pairs
PALESTINE_BORDER = [
    (35.10, 33.10), (35.18, 33.13), (35.32, 33.15),
    (35.44, 33.19), (35.52, 33.24), (35.56, 33.31),
]
SYRIA_BORDER = [
    (35.62, 33.12), (35.72, 33.35), (35.83, 33.62),
    (36.00, 33.85), (36.15, 34.10), (36.30, 34.35),
    (36.48, 34.55), (36.62, 34.68),
]

MAP_W, MAP_H = 260, 280


# ─── Utility functions ────────────────────────────────────────────────────────
def normalize_alias(name):

    if not name:
        return "UNKNOWN"

    key = str(name).strip().lower()

    key = (
        key.replace("أ", "ا")
           .replace("إ", "ا")
           .replace("آ", "ا")
           .replace("ة", "ه")
           .replace("ى", "ي")
    )

    key = re.sub(r"\s+", " ", key)

    return ALIAS_DICT.get(
        key,
        name
    )

def get_arabic_name(canonical):

    item = KB.get(canonical)

    if not item:
        return canonical

    aliases = item.get("aliases", [])

    for alias in aliases:

        if re.search(r"[\u0600-\u06FF]", alias):
            return alias

    return canonical

def norm_type(value):
    return (value or "other").strip().lower()


def threat_to_score(value):
    return THREAT_SCORE.get((value or "").strip().lower(), 1)


def safe_float(value):
    try:
        return float(value)
    except Exception:
        return None


def map_xy(lon, lat):
    """Project (lon, lat) → SVG (x, y) within MAP_W × MAP_H."""
    x = ((lon - LEBANON_BBOX["min_lon"]) /
         (LEBANON_BBOX["max_lon"] - LEBANON_BBOX["min_lon"])) * MAP_W
    y = MAP_H - ((lat - LEBANON_BBOX["min_lat"]) /
                 (LEBANON_BBOX["max_lat"] - LEBANON_BBOX["min_lat"])) * MAP_H
    return round(max(5, min(MAP_W - 5, x)), 1), round(max(5, min(MAP_H - 5, y)), 1)


def haversine_km(lat1, lon1, lat2, lon2):
    r  = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a  = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def min_distance_to_border(lat, lon, border_points):
    return min(haversine_km(lat, lon, b_lat, b_lon) for b_lon, b_lat in border_points)


def region_from_location(location):
    loc = (location or "").lower()
    if any(x in loc for x in ["beirut", "بيروت", "beyrouth"]):
        return "Beirut"
    if any(x in loc for x in ["bint", "بنت جبيل", "nabatieh", "نبطية", "marjayoun", "مرجعيون"]):
        return "Nabatieh"
    if any(x in loc for x in ["tyre", "صور", "saida", "صيدا", "south", "جنوب"]):
        return "South"
    if any(x in loc for x in ["baalbek", "بعلبك", "hermel", "هرمل"]):
        return "Baalbek-Hermel"
    if any(x in loc for x in ["zahle", "زحلة", "beqaa", "بقاع"]):
        return "Beqaa"
    if any(x in loc for x in ["tripoli", "طرابلس", "north", "شمال"]):
        return "North"
    if any(x in loc for x in ["akkar", "عكار"]):
        return "Akkar"
    if any(x in loc for x in ["jounieh", "جونية", "baabda", "بعبدا", "aley", "عاليه", "metn", "المتن"]):
        return "Mount Lebanon"
    return "Other"


def bin_distance(d):
    if d <= 5:   return "0 – 5 km"
    if d <= 10:  return "5 – 10 km"
    if d <= 20:  return "10 – 20 km"
    if d <= 50:  return "20 – 50 km"
    return "50+ km"


DISTANCE_COLORS = {
    "0 – 5 km":  "#ef4444",
    "5 – 10 km": "#f97316",
    "10 – 20 km":"#eab308",
    "20 – 50 km":"#22c55e",
    "50+ km":    "#3b82f6",
}
DISTANCE_KEYS = list(DISTANCE_COLORS.keys())


def format_distance_bins(bins, border_name):
    total = sum(bins.values()) or 1
    return {
        "border": border_name,
        "total":  total,
        "items": [
            {
                "label":     label,
                "value":     f"{bins[label]:,}",
                "raw_value": int(bins[label]),
                "pct":       f"{round((bins[label] / total) * 100, 1)}%",
                "color":     DISTANCE_COLORS[label],
            }
            for label in DISTANCE_KEYS
        ],
    }


# ─── Route ────────────────────────────────────────────────────────────────────

@geospatial_bp.route("/geospatial", methods=["GET"])
def get_geospatial_analysis():

    latest_incident_date = db.session.execute(
        text(f"SELECT MAX(article_date)::date FROM {TABLE} WHERE is_incident = true")
    ).scalar()

    if latest_incident_date:
        default_end = latest_incident_date.strftime("%Y-%m-%d")
        from datetime import timedelta
        default_start = (latest_incident_date - timedelta(days=30)).strftime("%Y-%m-%d")
    else:
        default_end = "2026-12-31"
        default_start = "2024-01-01"

    start_date = request.args.get("start_date", default_start)
    end_date = request.args.get("end_date", default_end)
    border_mode = request.args.get("border", "palestine")

    filter_type = request.args.get("type")
    filter_threat = request.args.get("threat")
    density_mode = request.args.get("density_mode", "all")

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

    total_incidents = db.session.execute(
        text(f"""
            SELECT COUNT(*)
            FROM {TABLE}
            WHERE is_incident = true
              AND article_date BETWEEN :start_date AND :end_date
              {type_clause}
              {threat_clause}
        """),
        params
    ).scalar() or 0

    rows = db.session.execute(
        text(f"""
            SELECT
                id,
                COALESCE(location_name, 'Unknown') AS location_name,
                incident_subcategory,
                threat_level,
                latitude,
                longitude,
                admin_level,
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
        params
    ).mappings().all()

    hotspot_map = defaultdict(lambda: {
        "count": 0,
        "threat_sum": 0,
        "lat_sum": 0,
        "lon_sum": 0,
        "types": defaultdict(int),
        "region": "Other",
    })

    region_map = defaultdict(int)
    points = []
    type_counts = defaultdict(int)
    dist_bins_palestine = defaultdict(int, {k: 0 for k in DISTANCE_KEYS})
    dist_bins_syria = defaultdict(int, {k: 0 for k in DISTANCE_KEYS})

    excluded_locations = {
        "لبنان",
        "lebanon",
        "south lebanon",
        "northern lebanon",
        "southern lebanon",
        "north lebanon",
    }

    mapped_rows_count = 0

    for r in rows:
        lat = safe_float(r["latitude"])
        lon = safe_float(r["longitude"])
        if lat is None or lon is None:
            continue

        display_loc = normalize_alias(
                r["location_name"]
            )
        loc_key = display_loc.strip().lower()

        if loc_key in excluded_locations:
            continue

        typ = norm_type(r["incident_subcategory"]).replace(" ", "_")

        if density_mode != "all" and typ != density_mode:
            continue

        mapped_rows_count += 1

        threat_score = threat_to_score(r["threat_level"])
        region = region_from_location(display_loc)

        hm = hotspot_map[display_loc]
        hm["count"] += 1
        hm["threat_sum"] += threat_score
        hm["lat_sum"] += lat
        hm["lon_sum"] += lon
        hm["types"][typ] += 1
        hm["region"] = region

        region_map[region] += 1
        type_counts[typ] += 1

        if len(points) < 650:
            x, y = map_xy(lon, lat)
            points.append({
                "x": x,
                "y": y,
                "color": TYPE_COLORS.get(typ, TYPE_COLORS["other"]),
                "type": typ,
            })

        d_pal = min_distance_to_border(lat, lon, PALESTINE_BORDER)
        d_syr = min_distance_to_border(lat, lon, SYRIA_BORDER)

        dist_bins_palestine[bin_distance(d_pal)] += 1
        dist_bins_syria[bin_distance(d_syr)] += 1

    hotspots = []

    for loc, v in hotspot_map.items():
        count = v["count"]
        if count == 0:
            continue

        lat = v["lat_sum"] / count
        lon = v["lon_sum"] / count
        x, y = map_xy(lon, lat)

        avg_threat = v["threat_sum"] / count
        dominant_type = max(v["types"].items(), key=lambda i: i[1])[0] if v["types"] else "other"

        hotspots.append({
            "name": get_arabic_name(loc),
            "x": x,
            "y": y,
            "lat": lat,
            "lon": lon,
            "incidents": count,
            "region": v["region"],
            "density": round(count / 5.0, 1),
            "avg_threat": round(avg_threat, 2),
            "dominant_type": dominant_type,
            "color": TYPE_COLORS.get(dominant_type, TYPE_COLORS["other"]),
        })

    hotspots.sort(
        key=lambda h: h["incidents"],
        reverse=True
)

    global_scale = max(total_incidents, 1)

    density_hotspots = []

    for h in hotspots[:10]:

        avg_threat = h["avg_threat"]

        if filter_threat:

            if avg_threat >= 4.5:
                hotspot_color = "#ef4444"      # Critical
            elif avg_threat >= 3.5:
                hotspot_color = "#f97316"      # High
            elif avg_threat >= 2.5:
                hotspot_color = "#eab308"      # Medium
            elif avg_threat >= 1.5:
                hotspot_color = "#3b82f6"      # Low
            else:
                hotspot_color = "#1e3a8a"      # Very Low

        else:

            hotspot_color = TYPE_COLORS.get(
                h["dominant_type"],
                TYPE_COLORS["other"]
            )

        density_hotspots.append({
            "name": h["name"],
            "x": h["x"],
            "y": h["y"],
            "r": round(
                8 + (h["incidents"] / global_scale) * 150,
                1
            ),
            "color": hotspot_color,
            "avg_threat": avg_threat,
            "incidents": h["incidents"],
        })

    regions = [
        {
            "name": name,
            "value": int(val),
            "color": REGION_COLORS.get(name, REGION_COLORS["Other"]),
        }
        for name, val in sorted(region_map.items(), key=lambda x: x[1], reverse=True)
    ]

    top_hotspots = [
        {
            "rank": i + 1,
            "name": h["name"],
            "region": h["region"],
            "incidents": int(h["incidents"]),
            "density": int(h["density"]),
            "color": RANK_COLORS[i % len(RANK_COLORS)],
        }
        for i, h in enumerate(hotspots[:10])
    ]

    point_map_types = [
        {
            "label": typ.replace("_", " ").title(),
            "value": typ,
            "color": TYPE_COLORS.get(typ, TYPE_COLORS["other"]),
        }
        for typ, _ in sorted(type_counts.items(), key=lambda x: x[1], reverse=True)[:8]
    ] or [{"label": "Other", "value": "other", "color": TYPE_COLORS["other"]}]

    clusters = []

    try:
        from sklearn.cluster import DBSCAN
        import numpy as np

        coords = [[h["lat"], h["lon"]] for h in hotspots[:2500]]
        meta_h = hotspots[:2500]

        if len(coords) >= 4:
            kms_per_radian = 6371.0088
            epsilon = 12.0 / kms_per_radian

            X = np.radians(np.array(coords))
            min_samples = 2 if len(coords) < 10 else 3

            labels = DBSCAN(
                eps=epsilon,
                min_samples=min_samples,
                metric="haversine"
            ).fit_predict(X)

            cluster_map = defaultdict(list)

            for label, item in zip(labels, meta_h):
                if label != -1:
                    cluster_map[int(label)].append(item)

            cluster_items = []

            for label, items in cluster_map.items():
                total = sum(i["incidents"] for i in items)
                lat_c = sum(i["lat"] * i["incidents"] for i in items) / total
                lon_c = sum(i["lon"] * i["incidents"] for i in items) / total
                avg_th = sum(i["avg_threat"] * i["incidents"] for i in items) / total
                main = max(items, key=lambda i: i["incidents"])

                cluster_items.append({
                    "name": f"{main['name']} Cluster",
                    "incidents": total,
                    "lat": lat_c,
                    "lon": lon_c,
                    "avg_threat": avg_th,
                })

            cluster_items.sort(key=lambda c: c["incidents"], reverse=True)
            cluster_items = cluster_items[:6]

            CLUSTER_COLORS = ["#ef4444", "#f97316", "#22c55e", "#3b82f6", "#a855f7", "#14b8a6"]
            max_cl = max((c["incidents"] for c in cluster_items), default=1)

            for i, c in enumerate(cluster_items):

                avg_threat = c["avg_threat"]

                if filter_threat:

                    if avg_threat >= 4.5:
                        cluster_color = "#ef4444"
                    elif avg_threat >= 3.5:
                        cluster_color = "#f97316"
                    elif avg_threat >= 2.5:
                        cluster_color = "#eab308"
                    elif avg_threat >= 1.5:
                        cluster_color = "#3b82f6"
                    else:
                        cluster_color = "#1e3a8a"

                else:

                    cluster_color = CLUSTER_COLORS[
                        i % len(CLUSTER_COLORS)
                    ]

                x, y = map_xy(c["lon"], c["lat"])

                clusters.append({
                    "id": i + 1,
                    "name": c["name"],
                    "density": (
                        "High Density"
                        if c["incidents"] > max_cl * 0.6
                        else "Moderate Density"
                    ),
                    "count": f"{int(c['incidents']):,}",
                    "x": x,
                    "y": y,
                    "r": round(
                        14 + (c["incidents"] / max_cl) * 18,
                        1
                    ),
                    "color": cluster_color,
                    "avg_threat": round(c["avg_threat"], 2),
                })

    except Exception:
        pass

    if not clusters:
        CLUSTER_COLORS = ["#ef4444", "#f97316", "#22c55e", "#3b82f6"]
        max_cl = max((h["incidents"] for h in hotspots[:4]), default=1)

        for i, h in enumerate(hotspots[:4]):
            clusters.append({
                "id": i + 1,
                "name": f"{h['name']} Cluster",
                "density": "High Density" if i < 2 else "Moderate Density",
                "count": f"{h['incidents']:,}",
                "x": h["x"],
                "y": h["y"],
                "r": round(14 + (h["incidents"] / max_cl) * 18, 1),
                "color": CLUSTER_COLORS[i % len(CLUSTER_COLORS)],
                "avg_threat": h["avg_threat"],
            })

    dist_all = {
        "palestine": format_distance_bins(dist_bins_palestine, "Lebanon–Palestine Border"),
        "syria": format_distance_bins(dist_bins_syria, "Lebanon–Syria Border"),
    }

    active_dist = dist_all["syria"] if border_mode == "syria" else dist_all["palestine"]

    return jsonify({
        "meta": {
            "start_date": start_date,
            "end_date": end_date,
            "total_incidents": int(total_incidents),
            "mapped_incidents": mapped_rows_count,
            "active_border": border_mode,
            "active_threat_filter": filter_threat,
            "active_type_filter": filter_type,
            "latest_incident_date": latest_incident_date.strftime("%Y-%m-%d") if latest_incident_date else None,
        },
        "density_hotspots": density_hotspots,
        "regions": regions,
        "lebanon_region_paths": LEBANON_REGION_PATHS,
        "top_hotspots": top_hotspots,
        "point_map_types": point_map_types,
        "point_dots": points,
        "clusters": clusters,
        "distance_from_border": active_dist["items"],
        "distance_from_border_all": dist_all,
    })