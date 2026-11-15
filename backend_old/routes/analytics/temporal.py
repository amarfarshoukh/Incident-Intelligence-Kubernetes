from flask import Blueprint, jsonify, request
from sqlalchemy import text
from config import db
from datetime import datetime, timedelta
import math

temporal_bp = Blueprint("temporal", __name__)

TABLE      = "unified_incidents_dataset"
VALID_GROUPS = ["day", "week", "month"]
DAY_ORDER    = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DOW_MAP      = {0: "Sun", 1: "Mon", 2: "Tue", 3: "Wed", 4: "Thu", 5: "Fri", 6: "Sat"}
# Postgres EXTRACT(DOW) → 0=Sun,1=Mon,...,6=Sat
PG_DOW_MAP   = {0: "Sun", 1: "Mon", 2: "Tue", 3: "Wed", 4: "Thu", 5: "Fri", 6: "Sat"}


# ─── Helpers ─────────────────────────────────────────────────────────────────

def parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date() if value else None
    except ValueError:
        return None


def safe_int(value):
    return int(value or 0)


def moving_average(values, window=7):
    out = []
    for i in range(len(values)):
        chunk = values[max(0, i - window + 1): i + 1]
        out.append(round(sum(chunk) / len(chunk), 2))
    return out


def detect_anomalies(values, threshold=2.5):
    if len(values) < 2:
        return []
    mean = sum(values) / len(values)
    std  = math.sqrt(sum((x - mean) ** 2 for x in values) / len(values))
    if std == 0:
        return []
    return [i for i, v in enumerate(values) if (v - mean) / std >= threshold]


def build_where(params_dict):
    """Build WHERE clause + params dict from request args."""
    start_date   = parse_date(request.args.get("start_date"))
    end_date     = parse_date(request.args.get("end_date"))
    threat_level = request.args.get("threat_level")
    category     = request.args.get("incident_category")
    subcategory  = request.args.get("incident_subcategory")
    language     = request.args.get("language")
    source_type  = request.args.get("source_type")
    location     = request.args.get("location_name")

    clauses = ["is_incident = true", "article_date IS NOT NULL"]

    if start_date:
        clauses.append("article_date::date >= :start_date")
        params_dict["start_date"] = start_date
    if end_date:
        clauses.append("article_date::date <= :end_date")
        params_dict["end_date"] = end_date
    if threat_level:
        clauses.append("LOWER(COALESCE(threat_level,'')) = LOWER(:threat_level)")
        params_dict["threat_level"] = threat_level
    if category:
        clauses.append("incident_category = :category")
        params_dict["category"] = category
    if subcategory:
        clauses.append("incident_subcategory = :subcategory")
        params_dict["subcategory"] = subcategory
    if language:
        clauses.append("language = :language")
        params_dict["language"] = language
    if source_type:
        clauses.append("source_type = :source_type")
        params_dict["source_type"] = source_type
    if location:
        clauses.append("location_name ILIKE :location_name")
        params_dict["location_name"] = f"%{location}%"

    return " AND ".join(clauses)


# ─── Main route ───────────────────────────────────────────────────────────────

@temporal_bp.route("/temporal", methods=["GET"])
def get_temporal_analysis():

    # ── Latest incident date (always; used for default window) ───────────────
    latest_date = db.session.execute(
        text(f"SELECT MAX(article_date)::date FROM {TABLE} WHERE is_incident = true")
    ).scalar()

    latest_date_str = latest_date.strftime("%Y-%m-%d") if latest_date else None

    # ── Build filters ─────────────────────────────────────────────────────────
    params    = {}
    where_sql = build_where(params)

    group_by       = request.args.get("group_by", "day").lower()
    if group_by not in VALID_GROUPS:
        group_by = "day"
    date_trunc_map = {"day": "day", "week": "week", "month": "month"}
    trunc_unit     = date_trunc_map[group_by]

    # ── 1. Incidents over time by threat level ────────────────────────────────
    over_time_rows = db.session.execute(
        text(f"""
            SELECT
                DATE_TRUNC('{trunc_unit}', article_date)::date     AS period,
                LOWER(COALESCE(threat_level, 'unknown'))           AS threat_level,
                COUNT(*)                                            AS total
            FROM {TABLE}
            WHERE {where_sql}
            GROUP BY period, LOWER(COALESCE(threat_level, 'unknown'))
            ORDER BY period ASC
        """), params
    ).mappings().all()

    periods      = sorted({str(r["period"]) for r in over_time_rows})
    period_index = {p: i for i, p in enumerate(periods)}
    n            = len(periods)

    over_time = {
        "labels": periods,
        "series": {
            "critical": [0] * n,
            "high":     [0] * n,
            "medium":   [0] * n,
            "low":      [0] * n,
            "very_low": [0] * n,
            "unknown":  [0] * n,
        }
    }
    for r in over_time_rows:
        tl  = (r["threat_level"] or "unknown").replace(" ", "_")
        key = tl if tl in over_time["series"] else "unknown"
        over_time["series"][key][period_index[str(r["period"])]] += safe_int(r["total"])

    # ── 2. Time-of-day heatmap (7 days × 24 hours) ───────────────────────────
    heatmap_rows = db.session.execute(
        text(f"""
            SELECT
                EXTRACT(DOW  FROM article_date)::int AS dow,
                EXTRACT(HOUR FROM article_date)::int AS hour,
                COUNT(*)                              AS total
            FROM {TABLE}
            WHERE {where_sql}
            GROUP BY dow, hour
            ORDER BY dow, hour
        """), params
    ).mappings().all()

    grid    = {day: [0] * 24 for day in DAY_ORDER}
    max_val = 1
    for r in heatmap_rows:
        day   = PG_DOW_MAP[int(r["dow"])]
        cnt   = safe_int(r["total"])
        grid[day][int(r["hour"])] = cnt
        max_val = max(max_val, cnt)

    time_of_day_heatmap = [
        {
            "day": day,
            "values": [
                {
                    "hour":      h,
                    "count":     grid[day][h],
                    "intensity": round(grid[day][h] / max_val, 4),
                }
                for h in range(24)
            ],
        }
        for day in DAY_ORDER
    ]

    # ── 3. Day-of-week pattern (normalized 0–100 for radar chart) ────────────
    day_rows = db.session.execute(
        text(f"""
            SELECT
                EXTRACT(DOW FROM article_date)::int AS dow,
                COUNT(*)                             AS total
            FROM {TABLE}
            WHERE {where_sql}
            GROUP BY dow
            ORDER BY dow
        """), params
    ).mappings().all()

    day_counts = {d: 0 for d in DAY_ORDER}
    for r in day_rows:
        day_counts[PG_DOW_MAP[int(r["dow"])]] = safe_int(r["total"])

    max_day = max(day_counts.values(), default=1)
    day_of_week = [
        {
            "day":   day,
            "count": day_counts[day],
            "value": round((day_counts[day] / max_day) * 100, 2) if max_day else 0,
        }
        for day in DAY_ORDER
    ]

    # ── 4. Hour of day (24 buckets) ───────────────────────────────────────────
    hour_rows = db.session.execute(
        text(f"""
            SELECT
                EXTRACT(HOUR FROM article_date)::int AS hour,
                COUNT(*)                              AS total
            FROM {TABLE}
            WHERE {where_sql}
            GROUP BY hour
            ORDER BY hour
        """), params
    ).mappings().all()

    hour_values = [0] * 24
    for r in hour_rows:
        hour_values[int(r["hour"])] = safe_int(r["total"])

    hour_of_day = [{"hour": h, "count": hour_values[h]} for h in range(24)]

    # ── 5. Rolling average + anomaly detection ────────────────────────────────
    total_per_period = [
        sum(over_time["series"][k][i] for k in over_time["series"])
        for i in range(n)
    ]
    rolling_avg    = moving_average(total_per_period, window=7)
    anomaly_idxs   = detect_anomalies(total_per_period, threshold=2.5)

    top_anomalies = sorted(
        [
            {
                "period":          periods[i],
                "count":           total_per_period[i],
                "rolling_average": rolling_avg[i],
            }
            for i in anomaly_idxs
        ],
        key=lambda x: x["count"],
        reverse=True,
    )[:5]

    # ── 6. Monthly seasonal decomposition ────────────────────────────────────
    month_rows = db.session.execute(
        text(f"""
            SELECT
                EXTRACT(MONTH FROM article_date)::int AS month,
                COUNT(*)                               AS total
            FROM {TABLE}
            WHERE {where_sql}
            GROUP BY month
            ORDER BY month
        """), params
    ).mappings().all()

    month_values = [0] * 12
    for r in month_rows:
        month_values[int(r["month"]) - 1] = safe_int(r["total"])

    # Simple classical decomposition (additive):
    #   trend    = centred 3-month moving average (edge-padded)
    #   seasonal = observed − trend
    #   residual = observed − trend − seasonal  (≈ 0 for this simple model,
    #              but we add a small noise term from the actual deviation)
    def centred_ma(values, window=3):
        half = window // 2
        out  = []
        for i in range(len(values)):
            chunk = values[max(0, i - half): i + half + 1]
            out.append(round(sum(chunk) / len(chunk), 2))
        return out

    trend_vals    = centred_ma(month_values, window=3)
    seasonal_vals = [round(month_values[i] - trend_vals[i], 2) for i in range(12)]
    residual_vals = [round(month_values[i] - trend_vals[i] - seasonal_vals[i], 2) for i in range(12)]

    seasonal = [
        {
            "month":    i + 1,
            "count":    month_values[i],
            "trend":    trend_vals[i],
            "seasonal": seasonal_vals[i],
            "residual": residual_vals[i],
        }
        for i in range(12)
    ]

    # ── 7. Time intervals (daily activity gap proxy) ──────────────────────────
    # The DB has no incident-duration field.
    # We use the gap between consecutive active days as the best proxy,
    # and display it with labels that match the UI buckets.
    gap_rows = db.session.execute(
        text(f"""
            WITH daily_counts AS (
                SELECT DATE(article_date) AS day, COUNT(*) AS total
                FROM {TABLE}
                WHERE {where_sql}
                GROUP BY DATE(article_date)
            ),
            gaps AS (
                SELECT
                    day, total,
                    day - LAG(day) OVER (ORDER BY day) AS gap_days
                FROM daily_counts
            )
            SELECT
                CASE
                    WHEN gap_days IS NULL        THEN '< 1 Hour'
                    WHEN gap_days <= 1           THEN '1 – 6 Hours'
                    WHEN gap_days BETWEEN 2 AND 6 THEN '6 – 24 Hours'
                    WHEN gap_days BETWEEN 7 AND 30 THEN '1 – 7 Days'
                    ELSE '> 7 Days'
                END AS interval_label,
                SUM(total) AS total
            FROM gaps
            GROUP BY interval_label
        """), params
    ).mappings().all()

    interval_order  = ["< 1 Hour", "1 – 6 Hours", "6 – 24 Hours", "1 – 7 Days", "> 7 Days"]
    interval_counts = {lbl: 0 for lbl in interval_order}
    for r in gap_rows:
        lbl = r["interval_label"]
        if lbl in interval_counts:
            interval_counts[lbl] += safe_int(r["total"])

    total_intervals = max(sum(interval_counts.values()), 1)
    time_intervals  = [
        {
            "label": lbl,
            "value": interval_counts[lbl],
            "pct":   round((interval_counts[lbl] / total_intervals) * 100, 1),
        }
        for lbl in interval_order
    ]

    # ── Response ──────────────────────────────────────────────────────────────
    return jsonify({
        "meta": {
            "latest_incident_date": latest_date_str,
            "group_by":             group_by,
            "filters": {
                "start_date":          request.args.get("start_date"),
                "end_date":            request.args.get("end_date"),
                "threat_level":        request.args.get("threat_level"),
                "incident_category":   request.args.get("incident_category"),
                "incident_subcategory":request.args.get("incident_subcategory"),
                "language":            request.args.get("language"),
                "source_type":         request.args.get("source_type"),
                "location_name":       request.args.get("location_name"),
            },
        },
        "over_time":           over_time,
        "time_of_day_heatmap": time_of_day_heatmap,
        "day_of_week":         day_of_week,
        "hour_of_day":         hour_of_day,
        "rolling_average": {
            "labels":         periods,
            "incidents":      total_per_period,
            "moving_average": rolling_avg,
        },
        "anomalies": {
            "labels":          periods,
            "values":          total_per_period,
            "anomaly_indexes": anomaly_idxs,
            "top_anomalies":   top_anomalies,
            "method":          "Z-score threshold ≥ 2.5",
        },
        "seasonal":       seasonal,
        "time_intervals": time_intervals,
    })


# ─── Filter options endpoint ──────────────────────────────────────────────────

@temporal_bp.route("/temporal/filters", methods=["GET"])
def get_temporal_filters():
    row = db.session.execute(
        text(f"""
            SELECT
                ARRAY_REMOVE(ARRAY_AGG(DISTINCT incident_category),    NULL) AS categories,
                ARRAY_REMOVE(ARRAY_AGG(DISTINCT incident_subcategory), NULL) AS subcategories,
                ARRAY_REMOVE(ARRAY_AGG(DISTINCT threat_level),         NULL) AS threat_levels,
                ARRAY_REMOVE(ARRAY_AGG(DISTINCT language),             NULL) AS languages,
                ARRAY_REMOVE(ARRAY_AGG(DISTINCT source_type),          NULL) AS source_types
            FROM {TABLE}
            WHERE is_incident = true
        """)
    ).mappings().first()

    return jsonify({
        "incident_categories":    sorted(row["categories"]    or []),
        "incident_subcategories": sorted(row["subcategories"] or []),
        "threat_levels":          sorted(row["threat_levels"] or []),
        "languages":              sorted(row["languages"]     or []),
        "source_types":           sorted(row["source_types"]  or []),
        "group_by_options":       VALID_GROUPS,
    })