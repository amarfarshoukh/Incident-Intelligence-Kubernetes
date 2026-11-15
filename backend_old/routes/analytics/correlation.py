from flask import Blueprint, jsonify, request
from sqlalchemy import text
from config import db
from collections import defaultdict
from datetime import timedelta

correlation_bp = Blueprint("correlation", __name__)

TABLE = "unified_incidents_dataset"

THREAT_LEVELS = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "VERY_LOW"]

THREAT_LABELS = {
    "CRITICAL": "Critical",
    "HIGH": "High",
    "MEDIUM": "Medium",
    "LOW": "Low",
    "VERY_LOW": "Very Low",
}

TYPE_LABELS = {
    "military_airstrike": "Military\nAirstrike",
    "armed_clash": "Armed Clash",
    "industrial_explosion": "Explosion",
    "explosive_attack": "Explosion",
    "civil_unrest_protest": "Protest",
    "road_transport_accident": "Road Accident",
    "flood": "Flood",
    "urban_fire": "Fire",
    "wildfire": "Fire",
}

TYPE_COLORS = {
    "military_airstrike": "#ef4444",
    "armed_clash": "#f97316",
    "industrial_explosion": "#f97316",
    "explosive_attack": "#f97316",
    "civil_unrest_protest": "#a855f7",
    "road_transport_accident": "#eab308",
    "flood": "#3b82f6",
    "urban_fire": "#eab308",
    "wildfire": "#eab308",
    "other": "#64748b",
}

STRENGTH_COLORS = {
    "very-strong": "#ef4444",
    "strong": "#f97316",
    "moderate": "#eab308",
    "weak": "#3b82f6",
    "very-weak": "#14b8a6",
}


def normalize(value):
    return (value or "").strip().lower().replace(" ", "_")


def clean_source(value):
    value = (value or "Unknown").strip()
    return value[:35] if value else "Unknown"


def cell_color(v):
    if v >= 0.8: return "#ef4444"
    if v >= 0.65: return "#dc2626"
    if v >= 0.5: return "#be185d"
    if v >= 0.35: return "#9333ea"
    if v >= 0.2: return "#7c3aed"
    if v >= 0.1: return "#4f46e5"
    return "#1d4ed8"


def edge_strength(value):
    if value >= 0.80: return "very-strong"
    if value >= 0.60: return "strong"
    if value >= 0.40: return "moderate"
    if value >= 0.20: return "weak"
    return "very-weak"


def get_latest_date():
    result = db.session.execute(
        text(f"SELECT MAX(article_date)::date FROM {TABLE} WHERE article_date IS NOT NULL")
    ).scalar()
    return result


@correlation_bp.route("/correlation/meta", methods=["GET"])
def get_meta():
    """Returns latest date in DB so frontend can initialise the date picker."""
    latest_date = get_latest_date()
    if latest_date:
        default_end = latest_date.strftime("%Y-%m-%d")
        default_start = (latest_date - timedelta(days=30)).strftime("%Y-%m-%d")
    else:
        default_end = "2026-12-31"
        default_start = "2026-12-01"
    return jsonify({
        "latest_date": default_end,
        "default_start": default_start,
        "default_end": default_end,
    })


@correlation_bp.route("/correlation", methods=["GET"])
def get_correlation_data():
    latest_date = get_latest_date()

    if latest_date:
        default_end = latest_date.strftime("%Y-%m-%d")
        default_start = (latest_date - timedelta(days=30)).strftime("%Y-%m-%d")
    else:
        default_start = "2024-01-01"
        default_end = "2026-12-31"

    start_date = request.args.get("start_date", default_start)
    end_date = request.args.get("end_date", default_end)

    rows = db.session.execute(
        text(f"""
            SELECT
                id,
                incident_subcategory,
                threat_level,
                severity_level,
                location_name,
                source,
                source_type,
                is_incident,
                article_date
            FROM {TABLE}
            WHERE article_date BETWEEN :start_date AND :end_date
              AND incident_subcategory IS NOT NULL
              AND threat_level IS NOT NULL
        """),
        {"start_date": start_date, "end_date": end_date}
    ).mappings().all()

    incident_rows = [r for r in rows if r["is_incident"] is True]

    # ── 1) TYPE vs THREAT MATRIX ────────────────────────────────
    type_counts = defaultdict(int)
    for r in incident_rows:
        typ = normalize(r["incident_subcategory"])
        if typ in TYPE_LABELS:
            type_counts[typ] += 1

    top_types = [t for t, _ in sorted(type_counts.items(), key=lambda x: x[1], reverse=True)[:7]]
    if not top_types:
        top_types = list(TYPE_LABELS.keys())[:7]

    matrix_raw = defaultdict(lambda: defaultdict(int))
    for r in incident_rows:
        typ = normalize(r["incident_subcategory"])
        threat = normalize(r["threat_level"]).upper()
        if typ not in top_types or threat not in THREAT_LEVELS:
            continue
        matrix_raw[threat][typ] += 1

    matrix_cells = []
    for threat in THREAT_LEVELS:
        max_in_row = max([matrix_raw[threat][typ] for typ in top_types], default=1) or 1
        row = []
        for typ in top_types:
            v = round(matrix_raw[threat][typ] / max_in_row, 2)
            row.append({
                "value": v,
                "color": cell_color(v),
                "count": int(matrix_raw[threat][typ]),
            })
        matrix_cells.append(row)

    columns = [TYPE_LABELS.get(t, t.replace("_", " ").title()) for t in top_types]
    threat_rows_labels = [THREAT_LABELS[t] for t in THREAT_LEVELS]

    # ── 2) CO-OCCURRENCE NETWORK ────────────────────────────────
    grouped = defaultdict(set)
    for r in incident_rows:
        loc = (r["location_name"] or "UNKNOWN").strip().lower()
        date = r["article_date"]
        if not loc or not date:
            continue
        typ = normalize(r["incident_subcategory"])
        if typ not in TYPE_LABELS:
            continue
        date_str = date.strftime("%Y-%m-%d") if hasattr(date, "strftime") else str(date)[:10]
        grouped[(loc, date_str)].add(typ)

    pair_counts = defaultdict(int)
    node_counts = defaultdict(int)
    for _, types in grouped.items():
        types = sorted(list(types))
        for t in types:
            node_counts[t] += 1
        for i in range(len(types)):
            for j in range(i + 1, len(types)):
                pair_counts[(types[i], types[j])] += 1

    max_node_count = max(node_counts.values(), default=1)
    max_pair_count = max(pair_counts.values(), default=1)

    selected_nodes = [t for t, _ in sorted(node_counts.items(), key=lambda x: x[1], reverse=True)[:10]]
    if not selected_nodes:
        selected_nodes = top_types[:10]

    fixed_positions = [
        (195, 140), (295, 95), (165, 210), (345, 175), (270, 220),
        (380, 130), (360, 65), (295, 35), (150, 75), (110, 100),
    ]

    network_nodes = []
    for i, typ in enumerate(selected_nodes):
        count = node_counts.get(typ, 1)
        size = 8 + (count / max_node_count) * 24
        x, y = fixed_positions[i % len(fixed_positions)]
        network_nodes.append({
            "id": typ,
            "label": TYPE_LABELS.get(typ, typ.replace("_", " ").title()).replace("\n", " "),
            "x": x, "y": y, "r": round(size, 1),
            "color": TYPE_COLORS.get(typ, TYPE_COLORS["other"]),
            "count": int(count),
        })

    selected_set = set(selected_nodes)
    network_edges = []
    for (a, b), count in sorted(pair_counts.items(), key=lambda x: x[1], reverse=True):
        if a not in selected_set or b not in selected_set:
            continue
        value = count / max_pair_count
        strength = edge_strength(value)
        network_edges.append({
            "from": a, "to": b,
            "count": int(count),
            "value": round(value, 2),
            "strength": strength,
            "color": STRENGTH_COLORS[strength],
        })
        if len(network_edges) >= 14:
            break

    # ── 3) SOURCE CONFIRMATION RATE (LAYER 9) ──────────────────

    reliability_sources = []

    try:

        stats = db.session.execute(
            text("""
                SELECT
                    master_source,
                    COUNT(*) AS total_events,
                    COUNT(*) FILTER (
                        WHERE reports_count > 1
                    ) AS confirmed_events
                FROM layer9_event_summaries
                WHERE first_seen BETWEEN :start_date AND :end_date
                GROUP BY master_source
                HAVING COUNT(*) >= 20
                ORDER BY total_events DESC
               
            """),
            {
                "start_date": start_date,
                "end_date": end_date
            }
        ).mappings().all()

        palette = [
            "#22d3ee",
            "#ffffff",
            "#92400e",
            "#1e3a8a",
            "#ef4444",
            "#22c55e",
            "#a855f7",
            "#f59e0b",
            "#e11d48",
            "#9ca3af",
            "#14b8a6",
            "#64748b",
        ]

        for i, row in enumerate(stats):

            total = row["total_events"] or 0
            confirmed = row["confirmed_events"] or 0

            confirmation_rate = (
                confirmed / total * 100
                if total > 0 else 0
            )

            reliability_sources.append({
                "name": clean_source(
                    row["master_source"]
                ),
                "reports": int(total),
                "confirmed": int(confirmed),
                "confirmation": round(
                    confirmation_rate,
                    1
                ),
                "color": palette[
                    i % len(palette)
                ],
            })

    except Exception as e:

        print(
            "SOURCE RELIABILITY ERROR:",
            e
        )

        reliability_sources = []
    return jsonify({
        "meta": {
            "start_date": start_date,
            "end_date": end_date,
            "latest_incident_date":
                latest_date.strftime("%Y-%m-%d")
                if latest_date else None,
            "total_rows": len(rows),
            "incident_rows": len(incident_rows),
        },

        "correlation_matrix": {
            "columns": columns,
            "rows": threat_rows_labels,
            "cells": matrix_cells,
        },

        "network": {
            "nodes": network_nodes,
            "edges": network_edges,
        },

        "source_reliability": reliability_sources,
    })