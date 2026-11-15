from flask import Blueprint, jsonify, request
from sqlalchemy import text
from config import db

incident_trends_bp = Blueprint("incident_trends", __name__)


# ---------------------------------------------------------------------------
# Helper: threat level ordering for consistent display
# ---------------------------------------------------------------------------
THREAT_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3, "Very Low": 4}


@incident_trends_bp.route("/incident-trends", methods=["GET"])
def get_incident_trends():

    start_date   = request.args.get("start_date",   "2024-01-01")
    end_date     = request.args.get("end_date",     "2024-12-31")
    # "daily" | "monthly" | "yearly"  — drives the Incidents Over Time chart
    granularity  = request.args.get("granularity",  "daily")
    # year to compare against (default: start_date year - 1)
    compare_year = request.args.get("compare_year", None)

    params       = {"start_date": start_date, "end_date": end_date}
    current_year = int(start_date[:4])
    prev_year    = int(compare_year) if compare_year else current_year - 1

    # ── Date-trunc expression for the over-time chart ─────────────────────────
    if granularity == "monthly":
        date_expr    = "DATE_TRUNC('month', article_date)"
        view_label   = "Monthly View"
    elif granularity == "yearly":
        date_expr    = "DATE_TRUNC('year', article_date)"
        view_label   = "Yearly View"
    else:
        date_expr    = "DATE(article_date)"
        view_label   = "Daily View"

    # ── 1. Incidents over time by threat level ────────────────────────────────
    over_time = db.session.execute(
        text(f"""
            SELECT
                {date_expr}       AS period,
                threat_level,
                COUNT(*)          AS total
            FROM unified_incidents_dataset
            WHERE is_incident = true
              AND article_date BETWEEN :start_date AND :end_date
            GROUP BY period, threat_level
            ORDER BY period
        """), params
    ).mappings().all()

    # ── 2. Trend comparison: current year vs compare_year (monthly) ───────────
    comparison = db.session.execute(
        text("""
            SELECT
                EXTRACT(YEAR  FROM article_date)::int AS year,
                EXTRACT(MONTH FROM article_date)::int AS month,
                COUNT(*)                               AS total
            FROM unified_incidents_dataset
            WHERE is_incident = true
              AND EXTRACT(YEAR FROM article_date) IN (:current_year, :prev_year)
            GROUP BY year, month
            ORDER BY year, month
        """),
        {"current_year": current_year, "prev_year": prev_year}
    ).mappings().all()

    # ── 3. Trend by incident type ─────────────────────────────────────────────
    trend_by_type = db.session.execute(
        text("""
            SELECT incident_subcategory, COUNT(*) AS total
            FROM unified_incidents_dataset
            WHERE is_incident = true
              AND article_date BETWEEN :start_date AND :end_date
            GROUP BY incident_subcategory
            ORDER BY total DESC
            LIMIT 8
        """), params
    ).mappings().all()

    # ── 4. Trend by day of week (average incidents per occurrence of that day) ─
    trend_by_day = db.session.execute(
        text("""
            SELECT
                EXTRACT(DOW FROM article_date)::int AS day,
                ROUND(
                    COUNT(*)::numeric /
                    GREATEST(COUNT(DISTINCT DATE(article_date)), 1),
                    2
                ) AS avg_incidents
            FROM unified_incidents_dataset
            WHERE is_incident = true
              AND article_date BETWEEN :start_date AND :end_date
            GROUP BY day
            ORDER BY day
        """), params
    ).mappings().all()

    # ── 5. Trend by time of day  (day-of-week × hour matrix) ─────────────────
    trend_by_hour = db.session.execute(
        text("""
            SELECT
                EXTRACT(DOW  FROM article_date)::int AS day,
                EXTRACT(HOUR FROM article_date)::int AS hour,
                COUNT(*)                              AS total
            FROM unified_incidents_dataset
            WHERE is_incident = true
              AND article_date BETWEEN :start_date AND :end_date
            GROUP BY day, hour
            ORDER BY day, hour
        """), params
    ).mappings().all()

    # ── 6. Seasonal trend  (daily totals for the area/line chart) ────────────
    seasonal_trend = db.session.execute(
        text("""
            SELECT
                DATE(article_date) AS day,
                COUNT(*)           AS total
            FROM unified_incidents_dataset
            WHERE is_incident = true
              AND article_date BETWEEN :start_date AND :end_date
            GROUP BY day
            ORDER BY day
        """), params
    ).mappings().all()

    # ── 7. Seasonal summary with YoY comparison ────────────────────────────────
    # Current period
    seasonal_current = db.session.execute(
        text("""
            SELECT
                CASE
                    WHEN EXTRACT(MONTH FROM article_date) IN (12,1,2) THEN 'Winter'
                    WHEN EXTRACT(MONTH FROM article_date) IN (3,4,5)  THEN 'Spring'
                    WHEN EXTRACT(MONTH FROM article_date) IN (6,7,8)  THEN 'Summer'
                    ELSE 'Fall'
                END AS season,
                COUNT(*) AS total
            FROM unified_incidents_dataset
            WHERE is_incident = true
              AND article_date BETWEEN :start_date AND :end_date
            GROUP BY season
        """), params
    ).mappings().all()

    # Same seasons but for the comparison year
    prev_start = f"{prev_year}-01-01"
    prev_end   = f"{prev_year}-12-31"
    seasonal_prev = db.session.execute(
        text("""
            SELECT
                CASE
                    WHEN EXTRACT(MONTH FROM article_date) IN (12,1,2) THEN 'Winter'
                    WHEN EXTRACT(MONTH FROM article_date) IN (3,4,5)  THEN 'Spring'
                    WHEN EXTRACT(MONTH FROM article_date) IN (6,7,8)  THEN 'Summer'
                    ELSE 'Fall'
                END AS season,
                COUNT(*) AS total
            FROM unified_incidents_dataset
            WHERE is_incident = true
              AND article_date BETWEEN :prev_start AND :prev_end
            GROUP BY season
        """),
        {"prev_start": prev_start, "prev_end": prev_end}
    ).mappings().all()

    prev_season_map = {row["season"]: row["total"] for row in seasonal_prev}

    seasonal_summary = []
    for row in seasonal_current:
        season      = row["season"]
        count       = row["total"]
        prev_count  = prev_season_map.get(season, 0)
        if prev_count and prev_count > 0:
            pct_change = ((count - prev_count) / prev_count) * 100
        else:
            pct_change = None
        seasonal_summary.append({
            "season":      season,
            "count":       count,
            "prev_count":  prev_count,
            "pct_change":  round(pct_change, 1) if pct_change is not None else None,
        })

    # ── 8. Peak periods  (top-4 days with dominant threat level) ─────────────
    peak_periods_raw = db.session.execute(
        text("""
            WITH daily_counts AS (
                SELECT
                    DATE(article_date) AS period,
                    COUNT(*) AS total
                FROM unified_incidents_dataset
                WHERE is_incident = true
                AND article_date BETWEEN :start_date AND :end_date
                GROUP BY DATE(article_date)
            ),
            threat_counts AS (
                SELECT
                    DATE(article_date) AS period,
                    threat_level,
                    COUNT(*) AS threat_total,
                    ROW_NUMBER() OVER (
                        PARTITION BY DATE(article_date)
                        ORDER BY COUNT(*) DESC
                    ) AS rn
                FROM unified_incidents_dataset
                WHERE is_incident = true
                AND article_date BETWEEN :start_date AND :end_date
                AND threat_level IS NOT NULL
                GROUP BY DATE(article_date), threat_level
            )
            SELECT
                d.period,
                d.total,
                t.threat_level AS dominant_threat
            FROM daily_counts d
            LEFT JOIN threat_counts t
                ON d.period = t.period
            AND t.rn = 1
            ORDER BY d.total DESC
            LIMIT 50
        """),
        params
    ).mappings().all()

    # ── 9. Available years for the "compare to" dropdown ─────────────────────
    available_years = db.session.execute(
        text("""
            SELECT DISTINCT EXTRACT(YEAR FROM article_date)::int AS year
            FROM unified_incidents_dataset
            WHERE is_incident = true
            ORDER BY year DESC
        """)
    ).scalars().all()
    latest_incident_date = db.session.execute(
        text("""
            SELECT MAX(article_date)::date
            FROM unified_incidents_dataset
            WHERE is_incident = true
        """)
    ).scalar()
    # ── Response ───────────────────────────────────────────────────────────────
    return jsonify({

        "meta": {
            "current_year":  current_year,
            "compare_year":  prev_year,
            "granularity":   granularity,
            "view_label":    view_label,
            "available_years": list(available_years),
            "latest_incident_date": (
            latest_incident_date.strftime("%Y-%m-%d")
            if latest_incident_date
            else None
            ),
        },

        "over_time": [
            {
                "period":      str(row["period"]),
                "threat_level": row["threat_level"],
                "count":        row["total"],
            }
            for row in over_time
        ],

        "trend_comparison": [
            {
                "year":  row["year"],
                "month": row["month"],
                "count": row["total"],
            }
            for row in comparison
        ],

        "trend_by_type": [
            {
                "label": row["incident_subcategory"],
                "value": row["total"],
            }
            for row in trend_by_type
        ],
        
        "trend_by_day": [
            {
                "day":   row["day"],        # 0 = Sun … 6 = Sat
                "value": float(row["avg_incidents"]),
            }
            for row in trend_by_day
        ],

        "trend_by_time_of_day": [
            {
                "day":   row["day"],
                "hour":  row["hour"],
                "count": row["total"],
            }
            for row in trend_by_hour
        ],

        "seasonal_trend": [
            {
                "date":  str(row["day"]),
                "count": row["total"],
            }
            for row in seasonal_trend
        ],

        "seasonal_summary": seasonal_summary,

        "peak_periods": [
            {
                "period":          str(row["period"]),
                "count":           row["total"],
                "dominant_threat": row["dominant_threat"],
            }
            for row in peak_periods_raw
        ],
    })
