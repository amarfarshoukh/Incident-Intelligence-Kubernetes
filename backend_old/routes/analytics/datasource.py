from flask import Blueprint, jsonify, request
from sqlalchemy import text
from config import db
from collections import defaultdict
from datetime import timedelta, datetime
import hashlib
import re

datasource_bp = Blueprint("datasource", __name__)

TABLE = "unified_incidents_dataset"
REGISTRY_TABLE = "data_source_registry"


# ==========================================================
# HELPERS
# ==========================================================

def clean(value):
    if value is None:
        return "Unknown"
    value = str(value).strip()
    return value if value else "Unknown"


def normalize(value):
    return clean(value).lower().replace("_", " ")


def source_key(source, source_type):
    raw = f"{clean(source)}||{clean(source_type)}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def ensure_registry_table():
    db.session.execute(
        text(f"""
            CREATE TABLE IF NOT EXISTS {REGISTRY_TABLE} (
                source_key TEXT PRIMARY KEY,
                original_source TEXT NOT NULL,
                original_source_type TEXT NOT NULL,
                display_name TEXT,
                reliability_override DOUBLE PRECISION,
                feed_url TEXT,
                hidden BOOLEAN DEFAULT FALSE,
                updated_at TIMESTAMP DEFAULT NOW()
            )
        """)
    )
    db.session.commit()


def classify_source_type(source, source_type):
    joined = f"{normalize(source)} {normalize(source_type)}"

    if "telegram" in joined:
        return "Telegram"

    if any(x in joined for x in [
        "whatsapp",
        "twitter",
        "x.com",
        "facebook",
        "instagram",
        "social",
    ]):
        return "Social Media"

    return "News & Media"


def source_icon_key(source_type):
    return {
        "News & Media": "Globe",
        "Social Media": "MessageCircle",
        "Telegram": "MessageCircle",
    }.get(source_type, "Database")


def status_from_last_ingested(last_date, total_rows):
    if last_date is None or total_rows == 0:
        return "Inactive"

    delta_days = (datetime.utcnow().date() - last_date).days

    if delta_days <= 7:
        return "Active"
    if delta_days <= 60:
        return "Degraded"

    return "Inactive"


def reliability_score(incident_count, total_count):
    if total_count == 0:
        return 0

    rate = incident_count / total_count

    if total_count >= 10000 and rate >= 0.60:
        return 5
    if total_count >= 3000 and rate >= 0.50:
        return 4.5
    if total_count >= 1000 and rate >= 0.40:
        return 4
    if total_count >= 300 and rate >= 0.30:
        return 3.5
    if total_count >= 100:
        return 3
    if total_count >= 30:
        return 2.5

    return 2


def status_style(status):
    return {
        "Active": {
            "statusColor": "text-emerald-400",
            "statusDot": "bg-emerald-500",
        },
        "Degraded": {
            "statusColor": "text-amber-400",
            "statusDot": "bg-amber-500",
        },
        "Inactive": {
            "statusColor": "text-red-400",
            "statusDot": "bg-red-500",
        },
    }.get(
        status,
        {
            "statusColor": "text-red-400",
            "statusDot": "bg-red-500",
        },
    )


def type_style(source_type):
    styles = {
        "News & Media": {
            "typeColor": "bg-pink-500/20 text-pink-400",
            "iconColor": "text-pink-400",
            "iconBg": "bg-pink-500/15",
            "hex": "#ec4899",
            "color": "bg-pink-500",
        },
        "Social Media": {
            "typeColor": "bg-green-500/20 text-green-400",
            "iconColor": "text-green-400",
            "iconBg": "bg-green-500/15",
            "hex": "#22c55e",
            "color": "bg-green-500",
        },
        "Telegram": {
            "typeColor": "bg-blue-500/20 text-blue-400",
            "iconColor": "text-blue-400",
            "iconBg": "bg-blue-500/15",
            "hex": "#3b82f6",
            "color": "bg-blue-500",
        },
        "Other": {
            "typeColor": "bg-slate-500/20 text-slate-400",
            "iconColor": "text-slate-400",
            "iconBg": "bg-slate-500/15",
            "hex": "#94a3b8",
            "color": "bg-slate-400",
        },
    }

    return styles.get(source_type, styles["Other"])


def format_datetime(value):
    if value is None:
        return "Never"

    if hasattr(value, "strftime"):
        return value.strftime("%b %d, %Y %I:%M %p")

    return str(value)


def estimate_frequency(first_date, last_date, total_count):
    if first_date is None or last_date is None or total_count <= 1:
        return "Unknown"

    days = max((last_date - first_date).days, 1)
    per_day = total_count / days

    if per_day >= 96:
        return "Every 15 min"
    if per_day >= 48:
        return "Every 30 min"
    if per_day >= 24:
        return "Every 1 hour"
    if per_day >= 12:
        return "Every 2 hours"
    if per_day >= 1:
        return "Daily"

    return "Occasional"


def default_feed_url(source, source_type):
    src = clean(source)
    lower = src.lower()
    joined = f"{lower} {normalize(source_type)}"
    if "whatsapp" in lower:
        return ""
    
    known_urls = {
    # Official / agencies
    "nna": "https://www.nna-leb.gov.lb",
    "unifil": "https://unifil.unmissions.org/en",
    "un peacekeeping": "https://unifil.unmissions.org/en",
    "اليونيفيل": "https://unifil.unmissions.org/en",

    # Lebanese news
    "lbci": "https://www.lbcgroup.tv",
    "lbci_news": "https://www.lbcgroup.tv",
    "lbcinews": "https://www.lbcgroup.tv",

    "mtv": "https://www.mtv.com.lb",
    "mtv lebanon news": "https://www.mtv.com.lb",
    "mtvlebanonnews": "https://www.mtv.com.lb",

    "annahar": "https://www.annahar.com",
    "النهار": "https://www.annahar.com",

    "aljadeed": "https://www.aljadeed.tv",
    "jadeed": "https://www.aljadeed.tv",
    "الجديد": "https://www.aljadeed.tv",
    "aljadeednews قناة الجديد jadeed news": "https://www.aljadeed.tv",

    "lebanon24": "https://www.lebanon24.com",

    "lebanon news": "https://lebanonews.net",
    "lebanon news 🇱🇧 أخبار لبنان والعالم": "https://lebanonews.net",
    "ليبانون نيوز": "https://lebanonews.net",

    "bintjbeil.org - موقع بنت جبيل": "https://bintjbeil.org",
    "bintjbeil": "https://bintjbeil.org",
    "بنت جبيل": "https://bintjbeil.org",

    "ليبانون ديبايت": "https://www.lebanondebate.com",
    "lebanon debate": "https://www.lebanondebate.com",

    # Regional / international
    "france24": "https://www.france24.com",
    "almayadeen": "https://www.almayadeen.net",
    "قناة الميادين | عاجل": "https://www.almayadeen.net",
    "الميادين": "https://www.almayadeen.net",

    "lorient": "https://www.lorientlejour.com",
    "l'orient": "https://www.lorientlejour.com",

    "sky news arabia": "https://www.skynewsarabia.com",
    "الحدث": "https://www.alhadath.net",
}
    for key, url in known_urls.items():
        if key in lower:
            return url

    if "telegram" in joined:
        cleaned = src.replace("@", "").strip()

        if re.fullmatch(r"[A-Za-z0-9_]{4,}", cleaned):
            return f"https://t.me/{cleaned}"

        if "MTVLebanonNews".lower() in lower:
            return "https://t.me/MTVLebanonNews"

        if "LBCI_NEWS".lower() in lower:
            return "https://t.me/LBCI_NEWS"

    return ""


def get_registry():
    ensure_registry_table()

    rows = db.session.execute(
        text(f"""
            SELECT
                source_key,
                display_name,
                reliability_override,
                feed_url,
                hidden
            FROM {REGISTRY_TABLE}
        """)
    ).mappings().all()

    return {
        row["source_key"]: dict(row)
        for row in rows
    }


# ==========================================================
# GET DATASOURCES
# ==========================================================

@datasource_bp.route("/datasources", methods=["GET"])
def get_datasources():
    ensure_registry_table()
    registry = get_registry()

    rows = db.session.execute(
        text(f"""
            SELECT
                COALESCE(source, 'Unknown') AS source,
                COALESCE(source_type, 'Unknown') AS source_type,
                COUNT(*) AS total_records,
                COUNT(*) FILTER (
                    WHERE is_incident = true
                ) AS incident_records,
                MIN(article_date)::date AS first_article_date,
                MAX(article_date)::date AS last_article_date,
                MAX(created_at) AS last_created_at
            FROM {TABLE}
            GROUP BY
                COALESCE(source, 'Unknown'),
                COALESCE(source_type, 'Unknown')
            ORDER BY total_records DESC
        """)
    ).mappings().all()

    sources = []

    for r in rows:
        source_name = clean(r["source"])
        raw_type = clean(r["source_type"])
        key = source_key(source_name, raw_type)
        override = registry.get(key, {})

        if override.get("hidden") is True:
            continue

        final_type = classify_source_type(source_name, raw_type)
        total = int(r["total_records"] or 0)
        incidents = int(r["incident_records"] or 0)
        last_date = r["last_article_date"]
        first_date = r["first_article_date"]
        status = status_from_last_ingested(last_date, total)

        computed_reliability = reliability_score(incidents, total)
        reliability = override.get("reliability_override")

        if reliability is None:
            reliability = computed_reliability

        try:
            reliability = max(0, min(5, float(reliability)))
        except Exception:
            reliability = computed_reliability

        feed_url = override.get("feed_url") or default_feed_url(
            source_name,
            raw_type,
        )

        display_name = override.get("display_name") or source_name

        sources.append({
            "key": key,
            "name": source_name,
            "display_name": display_name,
            "type": final_type,
            "raw_type": raw_type,
            "desc": f"{total:,} records, {incidents:,} confirmed incidents",
            "freq": estimate_frequency(first_date, last_date, total),
            "status": status,
            "lastIngested": format_datetime(r["last_created_at"] or last_date),
            "reliability": reliability,
            "computed_reliability": computed_reliability,
            "records": total,
            "incidents": incidents,
            "feed_url": feed_url,
            "icon": source_icon_key(final_type),
            **status_style(status),
            **type_style(final_type),
        })

    total_sources = len(sources)
    active_sources = sum(1 for s in sources if s["status"] == "Active")
    degraded_sources = sum(1 for s in sources if s["status"] == "Degraded")
    inactive_sources = sum(1 for s in sources if s["status"] == "Inactive")

    summary_cards = [
        {
            "label": "Total Sources",
            "value": str(total_sources),
            "sub": "Visible monitored sources",
            "icon": "Database",
            "iconBg": "bg-blue-500/15",
            "iconColor": "text-blue-400",
        },
        {
            "label": "Active Sources",
            "value": str(active_sources),
            "sub": "Recently ingesting data",
            "icon": "CheckCircle2",
            "iconBg": "bg-emerald-500/15",
            "iconColor": "text-emerald-400",
        },
        {
            "label": "Degraded Sources",
            "value": str(degraded_sources),
            "sub": "Older or partial data",
            "icon": "AlertTriangle",
            "iconBg": "bg-amber-500/15",
            "iconColor": "text-amber-400",
        },
        {
            "label": "Inactive Sources",
            "value": str(inactive_sources),
            "sub": "No recent ingestion",
            "icon": "XCircle",
            "iconBg": "bg-red-500/15",
            "iconColor": "text-red-400",
        },
    ]

    type_counts = defaultdict(int)

    for s in sources:
        type_counts[s["type"]] += 1

    sources_by_type = []

    for label in ["News & Media", "Social Media", "Telegram"]:
        count = type_counts[label]
        pct = round((count / total_sources * 100) if total_sources > 0 else 0)
        style = type_style(label)

        sources_by_type.append({
            "label": label,
            "count": count,
            "pct": f"{pct}%",
            "color": style["color"],
            "hex": style["hex"],
        })

    latest_date = db.session.execute(
        text(f"""
            SELECT MAX(article_date)::date
            FROM {TABLE}
            WHERE article_date IS NOT NULL
        """)
    ).scalar()

    ingestion_dates = []
    active_line = []
    degraded_line = []
    inactive_line = []

    if latest_date:
        num_points = 7
        end_day = latest_date
        start_day = latest_date - timedelta(days=30)
        step_days = 30 / (num_points - 1)

        sample_days = [
            start_day + timedelta(days=round(i * step_days))
            for i in range(num_points)
        ]

        all_counts = db.session.execute(
            text(f"""
                SELECT
                    article_date::date AS day,
                    COALESCE(source, 'Unknown') AS source,
                    COUNT(*) AS records_count
                FROM {TABLE}
                WHERE article_date::date BETWEEN :start_day AND :end_day
                GROUP BY
                    article_date::date,
                    COALESCE(source, 'Unknown')
            """),
            {
                "start_day": start_day.strftime("%Y-%m-%d"),
                "end_day": end_day.strftime("%Y-%m-%d"),
            },
        ).mappings().all()

        daily_by_source = defaultdict(lambda: defaultdict(int))

        for cr in all_counts:
            daily_by_source[cr["source"]][cr["day"]] += int(
                cr["records_count"]
            )

        for day in sample_days:
            src_totals = {}

            for src, daily in daily_by_source.items():
                src_totals[src] = sum(
                    v for d, v in daily.items()
                    if d <= day
                )

            act = 0
            deg = 0
            inact = 0

            for _, total in src_totals.items():
                if total >= 100:
                    act += 1
                elif total >= 10:
                    deg += 1
                else:
                    inact += 1

            ingestion_dates.append(day.strftime("%b %d"))
            active_line.append(act)
            degraded_line.append(deg)
            inactive_line.append(inact)

    return jsonify({
        "summaryCards": summary_cards,
        "sourcesByType": sources_by_type,
        "ingestionStatus": {
            "dates": ingestion_dates,
            "activeLine": active_line,
            "degradedLine": degraded_line,
            "inactiveLine": inactive_line,
            "maxIngestion": max(
                active_line + degraded_line + inactive_line + [20]
            ),
        },
        "sources": sources,
    })


# ==========================================================
# UPDATE SOURCE OVERRIDE
# ==========================================================

@datasource_bp.route("/datasources/<path:key>", methods=["PUT"])
def update_datasource(key):
    ensure_registry_table()

    payload = request.json or {}

    display_name = clean(payload.get("display_name"))
    reliability = payload.get("reliability")
    feed_url = payload.get("feed_url")

    try:
        reliability = float(reliability)
        reliability = max(0, min(5, reliability))
    except Exception:
        return jsonify({
            "error": "Reliability must be a number between 0 and 5."
        }), 400

    source_row = db.session.execute(
        text(f"""
            SELECT
                COALESCE(source, 'Unknown') AS source,
                COALESCE(source_type, 'Unknown') AS source_type
            FROM {TABLE}
            GROUP BY
                COALESCE(source, 'Unknown'),
                COALESCE(source_type, 'Unknown')
        """)
    ).mappings().all()

    original_source = None
    original_type = None

    for row in source_row:
        if source_key(row["source"], row["source_type"]) == key:
            original_source = clean(row["source"])
            original_type = clean(row["source_type"])
            break

    if original_source is None:
        return jsonify({
            "error": "Source not found."
        }), 404

    db.session.execute(
        text(f"""
            INSERT INTO {REGISTRY_TABLE} (
                source_key,
                original_source,
                original_source_type,
                display_name,
                reliability_override,
                feed_url,
                hidden,
                updated_at
            )
            VALUES (
                :source_key,
                :original_source,
                :original_source_type,
                :display_name,
                :reliability_override,
                :feed_url,
                FALSE,
                NOW()
            )
            ON CONFLICT (source_key)
            DO UPDATE SET
                display_name = EXCLUDED.display_name,
                reliability_override = EXCLUDED.reliability_override,
                feed_url = EXCLUDED.feed_url,
                hidden = FALSE,
                updated_at = NOW()
        """),
        {
            "source_key": key,
            "original_source": original_source,
            "original_source_type": original_type,
            "display_name": display_name,
            "reliability_override": reliability,
            "feed_url": feed_url,
        },
    )

    db.session.commit()

    return jsonify({
        "success": True,
        "message": "Source updated."
    })


# ==========================================================
# REMOVE SOURCE FROM DASHBOARD ONLY
# ==========================================================

@datasource_bp.route("/datasources/<path:key>/remove", methods=["POST"])
def remove_datasource(key):
    ensure_registry_table()

    source_row = db.session.execute(
        text(f"""
            SELECT
                COALESCE(source, 'Unknown') AS source,
                COALESCE(source_type, 'Unknown') AS source_type
            FROM {TABLE}
            GROUP BY
                COALESCE(source, 'Unknown'),
                COALESCE(source_type, 'Unknown')
        """)
    ).mappings().all()

    original_source = None
    original_type = None

    for row in source_row:
        if source_key(row["source"], row["source_type"]) == key:
            original_source = clean(row["source"])
            original_type = clean(row["source_type"])
            break

    if original_source is None:
        return jsonify({
            "error": "Source not found."
        }), 404

    db.session.execute(
        text(f"""
            INSERT INTO {REGISTRY_TABLE} (
                source_key,
                original_source,
                original_source_type,
                hidden,
                updated_at
            )
            VALUES (
                :source_key,
                :original_source,
                :original_source_type,
                TRUE,
                NOW()
            )
            ON CONFLICT (source_key)
            DO UPDATE SET
                hidden = TRUE,
                updated_at = NOW()
        """),
        {
            "source_key": key,
            "original_source": original_source,
            "original_source_type": original_type,
        },
    )

    db.session.commit()

    return jsonify({
        "success": True,
        "message": "Source hidden from dashboard."
    })


# ==========================================================
# RESTORE ALL DEFAULTS
# ==========================================================

@datasource_bp.route("/datasources/reset", methods=["POST"])
def reset_datasources():
    ensure_registry_table()

    db.session.execute(
        text(f"DELETE FROM {REGISTRY_TABLE}")
    )

    db.session.commit()

    return jsonify({
        "success": True,
        "message": "All datasource display overrides were reset."
    })