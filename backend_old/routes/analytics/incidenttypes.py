from flask import Blueprint, jsonify, request
from sqlalchemy import text
from config import db
import math

incident_types_bp = Blueprint("incident_types", __name__)


@incident_types_bp.route("/incident-types", methods=["GET"])
def get_incident_types():

    start_date   = request.args.get("start_date",   "2024-01-01")
    end_date     = request.args.get("end_date",     "2024-12-31")
    compare_year = request.args.get("compare_year", None)
    # "monthly" | "daily" | "yearly"
    granularity  = request.args.get("granularity",  "monthly")

    current_year  = int(start_date[:4])
    previous_year = int(compare_year) if compare_year else current_year - 1

    params = {"start_date": start_date, "end_date": end_date}

    # ── 1. Total incidents ────────────────────────────────────────────────────
    total_incidents = db.session.execute(
        text("""
            SELECT COUNT(*)
            FROM unified_incidents_dataset
            WHERE is_incident = true
              AND article_date BETWEEN :start_date AND :end_date
        """), params
    ).scalar() or 0

    # ── 2. Incidents by type (top 10) ─────────────────────────────────────────
    incidents_by_type = db.session.execute(
        text("""
            SELECT
                COALESCE(incident_subcategory, 'Other') AS type,
                COUNT(*) AS total
            FROM unified_incidents_dataset
            WHERE is_incident = true
              AND article_date BETWEEN :start_date AND :end_date
            GROUP BY type
            ORDER BY total DESC
            LIMIT 10
        """), params
    ).mappings().all()

    # ── 3. Type over time (top 3 types, respects granularity) ────────────────
    if granularity == "daily":
        date_expr  = "DATE(article_date)"
        label_expr = "DATE(article_date)::text"
    elif granularity == "yearly":
        date_expr  = "DATE_TRUNC('year', article_date)"
        label_expr = "EXTRACT(YEAR FROM article_date)::int::text"
    else:  # monthly (default)
        date_expr  = "DATE_TRUNC('month', article_date)"
        label_expr = "EXTRACT(MONTH FROM article_date)::int::text"

    type_over_time = db.session.execute(
    text(f"""
        WITH top_types AS (
            SELECT COALESCE(incident_subcategory, 'Other') AS type
            FROM unified_incidents_dataset
            WHERE is_incident = true
              AND article_date BETWEEN :start_date AND :end_date
            GROUP BY type
            ORDER BY COUNT(*) DESC
            LIMIT 3
        )
        SELECT
            {date_expr} AS period_sort,
            {label_expr} AS period,
            COALESCE(incident_subcategory, 'Other') AS type,
            COUNT(*) AS total
        FROM unified_incidents_dataset
        WHERE is_incident = true
          AND article_date BETWEEN :start_date AND :end_date
          AND COALESCE(incident_subcategory, 'Other') IN (SELECT type FROM top_types)
        GROUP BY period_sort, period, type
        ORDER BY period_sort, type
    """),
    params
).mappings().all()

    # ── 4. Threat distribution per type (top 7 types) ────────────────────────
    threat_by_type_raw = db.session.execute(
        text("""
            WITH top_types AS (
                SELECT COALESCE(incident_subcategory, 'Other') AS type
                FROM unified_incidents_dataset
                WHERE is_incident = true
                  AND article_date BETWEEN :start_date AND :end_date
                GROUP BY type
                ORDER BY COUNT(*) DESC
                LIMIT 7
            )
            SELECT
                COALESCE(incident_subcategory, 'Other')   AS type,
                COALESCE(threat_level, 'Unknown')          AS threat_level,
                COUNT(*)                                    AS total
            FROM unified_incidents_dataset
            WHERE is_incident = true
              AND article_date BETWEEN :start_date AND :end_date
              AND COALESCE(incident_subcategory, 'Other') IN (SELECT type FROM top_types)
            GROUP BY type, threat_level
            ORDER BY type, threat_level
        """), params
    ).mappings().all()

    # Reshape: per type → counts per threat level → percentages
    type_totals = {}
    type_threat_counts = {}
    for row in threat_by_type_raw:
        t = row["type"]
        tl = row["threat_level"].lower().replace(" ", "_")
        type_totals[t] = type_totals.get(t, 0) + row["total"]
        if t not in type_threat_counts:
            type_threat_counts[t] = {}
        type_threat_counts[t][tl] = row["total"]

    threat_by_type = []
    for typ, counts in type_threat_counts.items():
        total = type_totals[typ] or 1
        threat_by_type.append({
            "name":     typ,
            "critical": round((counts.get("critical", 0) / total) * 100, 1),
            "high":     round((counts.get("high",     0) / total) * 100, 1),
            "medium":   round((counts.get("medium",   0) / total) * 100, 1),
            "low":      round((counts.get("low",      0) / total) * 100, 1),
            "veryLow":  round((counts.get("very_low", 0) / total) * 100, 1),
        })

    # ── 5. Severity matrix ────────────────────────────────────────────────────
    severity_raw = db.session.execute(
        text("""
            SELECT
                COALESCE(incident_subcategory, 'Other') AS type,
                COUNT(*) AS frequency,
                ROUND(
                    SUM(CASE
                        WHEN LOWER(threat_level) = 'critical' THEN 5
                        WHEN LOWER(threat_level) = 'high'     THEN 4
                        WHEN LOWER(threat_level) = 'medium'   THEN 3
                        WHEN LOWER(threat_level) = 'low'      THEN 2
                        ELSE 1
                    END)::numeric / GREATEST(COUNT(*), 1),
                    3
                ) AS impact
            FROM unified_incidents_dataset
            WHERE is_incident = true
              AND article_date BETWEEN :start_date AND :end_date
            GROUP BY type
            ORDER BY frequency DESC
            LIMIT 10
        """), params
    ).mappings().all()

    # Normalise frequency (log scale) → x [5,95] and impact [1-5] → y [5,95]
    freqs   = [float(r["frequency"]) for r in severity_raw]
    impacts = [float(r["impact"])    for r in severity_raw]
    log_freqs   = [math.log10(max(f, 1)) for f in freqs]
    min_lf, max_lf = (min(log_freqs), max(log_freqs)) if log_freqs else (0, 1)
    min_imp, max_imp = (min(impacts), max(impacts)) if impacts else (1, 5)
    max_freq = max(freqs) if freqs else 1

    def norm(val, lo, hi, out_lo=5, out_hi=95):
        if hi == lo:
            return (out_lo + out_hi) / 2
        return out_lo + (val - lo) / (hi - lo) * (out_hi - out_lo)

    severity_matrix = []
    for i, row in enumerate(severity_raw):
        lf  = math.log10(max(float(row["frequency"]), 1))
        imp = float(row["impact"])
        severity_matrix.append({
            "label":     row["type"],
            "frequency": int(row["frequency"]),
            "impact":    float(row["impact"]),
            # SVG coords (x = frequency axis, y = impact axis)
            "x": round(norm(lf,  min_lf,  max_lf),  1),
            "y": round(norm(imp, min_imp, max_imp),  1),
            # bubble radius proportional to sqrt(frequency)
            "size": round(4 + (math.sqrt(float(row["frequency"])) / math.sqrt(max_freq)) * 54, 1),
        })

    # ── 6. Growth by type (current vs previous year) ─────────────────────────
    growth_raw = db.session.execute(
        text("""
            WITH current_data AS (
                SELECT COALESCE(incident_subcategory, 'Other') AS type,
                       COUNT(*) AS current_total
                FROM unified_incidents_dataset
                WHERE is_incident = true
                  AND EXTRACT(YEAR FROM article_date)::int = :current_year
                GROUP BY type
            ),
            previous_data AS (
                SELECT COALESCE(incident_subcategory, 'Other') AS type,
                       COUNT(*) AS previous_total
                FROM unified_incidents_dataset
                WHERE is_incident = true
                  AND EXTRACT(YEAR FROM article_date)::int = :previous_year
                GROUP BY type
            )
            SELECT
                COALESCE(c.type, p.type) AS type,
                COALESCE(c.current_total,  0) AS current_total,
                COALESCE(p.previous_total, 0) AS previous_total,
                CASE
                    WHEN COALESCE(p.previous_total, 0) = 0 AND COALESCE(c.current_total, 0) > 0 THEN 100.0
                    WHEN COALESCE(p.previous_total, 0) = 0 THEN 0.0
                    ELSE ROUND(
                        (COALESCE(c.current_total, 0) - COALESCE(p.previous_total, 0))::numeric
                        / COALESCE(p.previous_total, 1) * 100,
                        1
                    )
                END AS growth
            FROM current_data c
            FULL OUTER JOIN previous_data p ON c.type = p.type
            ORDER BY growth DESC
        """),
        {"current_year": current_year, "previous_year": previous_year}
    ).mappings().all()

    all_growth = [
        {
            "label":         row["type"],
            "current_count": int(row["current_total"]),
            "previous_count": int(row["previous_total"]),
            "growth":        float(row["growth"]),
        }
        for row in growth_raw
    ]

    # Top 4 emerging (highest positive growth with current data)
    emerging_list = [r for r in all_growth if r["growth"] > 0 and r["current_count"] > 0][:4]
    # Top 4 declining (most negative growth — sort ascending, take first 4)
    declining_list = sorted(
        [r for r in all_growth if r["growth"] < 0 and r["current_count"] > 0],
        key=lambda r: r["growth"]
    )[:4]

    # ── 7. Sparklines — monthly counts for emerging + declining types ─────────
    emerging_types  = [r["label"] for r in emerging_list]
    declining_types = [r["label"] for r in declining_list]
    sparkline_types = list(set(emerging_types + declining_types))

    sparkline_data: dict[str, list[int]] = {t: [0] * 12 for t in sparkline_types}

    if sparkline_types:
        sparkline_rows = db.session.execute(
            text("""
                SELECT
                    COALESCE(incident_subcategory, 'Other')   AS type,
                    EXTRACT(MONTH FROM article_date)::int      AS month,
                    COUNT(*)                                    AS total
                FROM unified_incidents_dataset
                WHERE is_incident = true
                  AND EXTRACT(YEAR FROM article_date)::int = :current_year
                  AND COALESCE(incident_subcategory, 'Other') = ANY(:types)
                GROUP BY type, month
                ORDER BY type, month
            """),
            {"current_year": current_year, "types": sparkline_types}
        ).mappings().all()

        for row in sparkline_rows:
            t = row["type"]
            if t in sparkline_data:
                sparkline_data[t][row["month"] - 1] = int(row["total"])

    # ── 8. Available years ────────────────────────────────────────────────────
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
    
    # ── Response ──────────────────────────────────────────────────────────────
    return jsonify({
        "meta": {
            "start_date":      start_date,
            "end_date":        end_date,
            "current_year":    current_year,
            "compare_year":    previous_year,
            "granularity":     granularity,
            "available_years": list(available_years),
            "total_incidents": total_incidents,
                "latest_incident_date": (
                latest_incident_date.strftime("%Y-%m-%d")
                if latest_incident_date
                else None
            ),
        },
        "incidents_by_type": [
            {
                "label": row["type"],
                "count": int(row["total"]),
                "pct":   round((row["total"] / total_incidents) * 100, 1) if total_incidents else 0,
            }
            for row in incidents_by_type
        ],
        "type_over_time":  [
            {
                "period": str(row["period"]),
                "type":   row["type"],
                "count":  int(row["total"]),
            }
            for row in type_over_time
        ],
        "threat_by_type":  threat_by_type,
        "severity_matrix": severity_matrix,
        "growth_by_type":  all_growth,
        "emerging":  [
            {
                "type":   r["label"],
                "count":  r["current_count"],
                "growth": r["growth"],
                "sparkline": sparkline_data.get(r["label"], [0] * 12),
            }
            for r in emerging_list
        ],
        "declining": [
            {
                "type":   r["label"],
                "count":  r["current_count"],
                "change": r["growth"],
                "sparkline": sparkline_data.get(r["label"], [0] * 12),
            }
            for r in declining_list
        ],
    })