from flask import Blueprint, jsonify, request
from sqlalchemy import text
from config import db
from datetime import timedelta

overview_bp = Blueprint("overview", __name__)

TABLE = "unified_incidents_dataset"


def parse_date(value):
    if not value:
        return None

    value = str(value).strip()

    if len(value) >= 10:
        return value[:10]

    return None


def safe_int(value):
    try:
        return int(value or 0)
    except Exception:
        return 0


@overview_bp.route("/overview", methods=["GET"])
def get_overview():
    latest_incident_date = db.session.execute(
        text(f"""
            SELECT MAX(article_date)::date
            FROM {TABLE}
            WHERE is_incident = true
              AND article_date IS NOT NULL
        """)
    ).scalar()

    if latest_incident_date:
        default_end = latest_incident_date
        default_start = latest_incident_date - timedelta(days=30)
    else:
        default_end = None
        default_start = None

    start_date = parse_date(request.args.get("start_date"))
    end_date = parse_date(request.args.get("end_date"))

    if not start_date and default_start:
        start_date = default_start.strftime("%Y-%m-%d")

    if not end_date and default_end:
        end_date = default_end.strftime("%Y-%m-%d")

    params = {
        "start_date": start_date,
        "end_date": end_date,
    }

    date_filter = """
        article_date >= CAST(:start_date AS timestamp)
        AND article_date < (CAST(:end_date AS date) + INTERVAL '1 day')
    """

    summary = db.session.execute(
        text(f"""
            SELECT
                COUNT(*) FILTER (
                    WHERE is_incident = true
                ) AS total_incidents,

                COUNT(DISTINCT incident_subcategory) FILTER (
                    WHERE is_incident = true
                      AND incident_subcategory IS NOT NULL
                      AND incident_subcategory <> ''
                ) AS incident_types,

                COUNT(DISTINCT location_name) FILTER (
                    WHERE is_incident = true
                      AND location_name IS NOT NULL
                      AND location_name <> ''
                      AND location_name <> 'لبنان'
                      AND LOWER(location_name) <> 'lebanon'
                ) AS locations_affected
            FROM {TABLE}
            WHERE {date_filter}
        """),
        params
    ).mappings().first()

    daily_average = db.session.execute(
        text(f"""
            SELECT ROUND(
                COUNT(*)::numeric /
                GREATEST(COUNT(DISTINCT DATE(article_date)), 1),
                0
            )
            FROM {TABLE}
            WHERE is_incident = true
              AND {date_filter}
        """),
        params
    ).scalar()

    hour_rows = db.session.execute(
        text(f"""
            SELECT
                EXTRACT(HOUR FROM article_date)::int AS hour,
                COUNT(*) AS total
            FROM {TABLE}
            WHERE is_incident = true
              AND article_date IS NOT NULL
              AND {date_filter}
            GROUP BY hour
            ORDER BY hour
        """),
        params
    ).mappings().all()

    density_rows = db.session.execute(
        text(f"""
            SELECT
                ROUND(latitude::numeric, 3) AS lat,
                ROUND(longitude::numeric, 3) AS lon,
                COUNT(*) AS density
            FROM {TABLE}
            WHERE is_incident = true
              AND latitude IS NOT NULL
              AND longitude IS NOT NULL
              AND latitude BETWEEN 33.05 AND 34.75
              AND longitude BETWEEN 35.05 AND 36.65
              AND {date_filter}
            GROUP BY
                ROUND(latitude::numeric, 3),
                ROUND(longitude::numeric, 3)
            ORDER BY density DESC
            LIMIT 900
        """),
        params
    ).mappings().all()

    monthly_rows = db.session.execute(
        text(f"""
            SELECT
                EXTRACT(YEAR FROM article_date)::int AS year,
                EXTRACT(MONTH FROM article_date)::int AS month,
                COUNT(*) AS total
            FROM {TABLE}
            WHERE is_incident = true
              AND article_date IS NOT NULL
              AND {date_filter}
            GROUP BY year, month
            ORDER BY year, month
        """),
        params
    ).mappings().all()

    data_quality = db.session.execute(
        text(f"""
            SELECT
                COUNT(*) AS total_rows,

                COUNT(*) FILTER (
                    WHERE location_name IS NOT NULL
                      AND location_name <> ''
                      AND location_name <> 'لبنان'
                      AND LOWER(location_name) <> 'lebanon'
                      AND latitude IS NOT NULL
                      AND longitude IS NOT NULL
                ) AS high_quality_rows,

                COUNT(*) FILTER (
                    WHERE location_name IS NOT NULL
                      AND location_name <> ''
                      AND location_name <> 'لبنان'
                      AND LOWER(location_name) <> 'lebanon'
                      AND (latitude IS NULL OR longitude IS NULL)
                ) AS medium_quality_rows,

                COUNT(*) FILTER (
                    WHERE location_name IS NULL
                       OR location_name = ''
                       OR location_name = 'لبنان'
                       OR LOWER(location_name) = 'lebanon'
                ) AS low_quality_rows
            FROM {TABLE}
            WHERE is_incident = true
              AND {date_filter}
        """),
        params
    ).mappings().first()

    start_year = int(start_date[:4]) if start_date else None
    end_year = int(end_date[:4]) if end_date else None

    return jsonify({
        "latest_incident_date": str(latest_incident_date) if latest_incident_date else None,
        "start_date": start_date,
        "end_date": end_date,

        "summary": {
            "total_incidents": safe_int(summary["total_incidents"]),
            "daily_average": safe_int(daily_average),
            "incident_types": safe_int(summary["incident_types"]),
            "locations_affected": safe_int(summary["locations_affected"]),
        },

        "hour_of_day": [
            {
                "hour": int(row["hour"]),
                "count": safe_int(row["total"]),
            }
            for row in hour_rows
        ],

        "density_map": [
            {
                "lat": float(row["lat"]),
                "lon": float(row["lon"]),
                "density": safe_int(row["density"]),
            }
            for row in density_rows
        ],

        "heatmap": [
            {
                "lat": float(row["lat"]),
                "lon": float(row["lon"]),
                "density": safe_int(row["density"]),
            }
            for row in density_rows
        ],

        "comparison_years": {
            "start_year": start_year,
            "end_year": end_year,
        },

        "monthly_comparison": [
            {
                "year": int(row["year"]),
                "month": int(row["month"]),
                "count": safe_int(row["total"]),
            }
            for row in monthly_rows
        ],

        "monthly_by_year": [
            {
                "year": int(row["year"]),
                "month": int(row["month"]),
                "count": safe_int(row["total"]),
            }
            for row in monthly_rows
        ],

        "data_quality": {
            "total_rows": safe_int(data_quality["total_rows"]),
            "high_quality_rows": safe_int(data_quality["high_quality_rows"]),
            "medium_quality_rows": safe_int(data_quality["medium_quality_rows"]),
            "low_quality_rows": safe_int(data_quality["low_quality_rows"]),
        },
    })