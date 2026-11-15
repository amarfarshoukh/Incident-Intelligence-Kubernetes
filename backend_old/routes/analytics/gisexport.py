from flask import Blueprint, jsonify, request, send_file, make_response
from sqlalchemy import text
from config import db
from datetime import timedelta
import pandas as pd
import tempfile
import zipfile
import os
import re

try:
    import geopandas as gpd
    from shapely.geometry import Point
    GIS_AVAILABLE = True
except Exception:
    GIS_AVAILABLE = False

try:
    from routes.notifications import create_notification
except Exception:
    create_notification = None

try:
    from routes.auth import get_current_user
except Exception:
    get_current_user = None


gisexport_bp = Blueprint("gisexport", __name__)

TABLE = "unified_incidents_dataset"
LAYER9_TABLE = "layer9_event_summaries"

COLORS = [
    "bg-red-500",
    "bg-orange-500",
    "bg-orange-400",
    "bg-teal-500",
    "bg-green-500",
    "bg-blue-500",
    "bg-purple-500",
    "bg-yellow-500",
    "bg-pink-500",
    "bg-indigo-500",
]

EXPORT_OPTIONS = [
    {"id": "geometry", "label": "Include Geometry Coordinates"},
    {"id": "source", "label": "Include Source Information"},
    {"id": "confidence", "label": "Include Confidence / Location Score"},
    {"id": "compress", "label": "Compress Output (ZIP)"},
]


# ==========================================================
# BASIC HELPERS
# ==========================================================

def _table_exists(table_name):
    result = db.session.execute(
        text("SELECT to_regclass(:table_name)"),
        {"table_name": table_name}
    ).scalar()

    return result is not None


def _source_icon_color(name):
    lower = (name or "").lower()

    if "telegram" in lower:
        return "📨", "text-blue-400"

    if any(x in lower for x in ["news", "aljazeera", "reuters", "ap", "lbci", "mtv", "naharnet", "nna"]):
        return "📰", "text-red-400"

    if any(x in lower for x in ["official", "ministry", "army", "police", "authority"]):
        return "🏛", "text-slate-400"

    if any(x in lower for x in ["social", "twitter", "facebook", "instagram"]):
        return "💬", "text-teal-400"

    return "🌐", "text-green-400"


def _safe_filename_part(value, max_len=30):
    value = str(value or "").strip()
    value = value.replace("societal_hazard.", "")
    value = re.sub(r"[^A-Za-z0-9_-]+", "-", value)
    value = re.sub(r"-+", "-", value)

    return value.strip("-")[:max_len] or "ALL"


def _display_mode_name(data_mode):
    data_mode = (data_mode or "realdata").lower()

    if data_mode == "realdata":
        return "RealData"

    if data_mode == "realdata_text":
        return "RealData-Text"

    if data_mode == "layer9":
        return "Layer9"

    if data_mode == "both":
        return "Both"

    return _safe_filename_part(data_mode)


def _build_export_filename(payload, data_mode, extension):
    start_date = (payload.get("start_date") or "START").replace("-", "")
    end_date = (payload.get("end_date") or "END").replace("-", "")

    incident_types = payload.get("incident_types") or []
    sources = payload.get("sources") or []
    languages = payload.get("languages") or []

    if len(incident_types) == 1:
        type_part = _safe_filename_part(incident_types[0]).upper()
    elif len(incident_types) > 1:
        type_part = f"{len(incident_types)}TYPES"
    else:
        type_part = "ALLTYPES"

    if len(sources) == 1:
        source_part = _safe_filename_part(sources[0]).upper()
    elif len(sources) > 1:
        source_part = f"{len(sources)}SRC"
    else:
        source_part = "ALLSRC"

    if languages:
        lang_part = "-".join(sorted(x.upper() for x in languages))
    else:
        lang_part = "ALLLANG"

    mode_part = _display_mode_name(data_mode)

    return (
        f"cnrs_{start_date}_{end_date}_"
        f"{type_part}_{source_part}_{lang_part}_{mode_part}.{extension}"
    )


def _safe_notify_download(export_type, filename, payload=None, data_mode=None):
    if create_notification is None:
        return

    payload = payload or {}

    try:
        user = get_current_user() if get_current_user else None

        incident_types = payload.get("incident_types") or []
        sources = payload.get("sources") or []
        languages = payload.get("languages") or []

        filters = []

        if incident_types:
            filters.append(f"{len(incident_types)} incident type(s)")

        if sources:
            filters.append(f"{len(sources)} source(s)")

        if languages:
            filters.append(f"{'/'.join(languages).upper()} language(s)")

        filter_text = ", ".join(filters) if filters else "all filters"

        user_text = ""
        if user:
            user_text = f" by {user.name}"

        create_notification(
            kind=f"download_{export_type.lower()}",
            title=f"{export_type.upper()} export downloaded",
            message=f"{filename} was generated{user_text} using {filter_text}.",
            level="success",
            source="gis_export",
            metadata={
                "filename": filename,
                "export_type": export_type,
                "data_mode": data_mode,
                "user_id": getattr(user, "id", None),
                "user_name": getattr(user, "name", None),
                "filters": {
                    "incident_types": incident_types,
                    "sources": sources,
                    "languages": languages,
                    "start_date": payload.get("start_date"),
                    "end_date": payload.get("end_date"),
                },
                "icon": "download",
            },
        )

    except Exception:
        pass


def _require_download_permission(export_type, data_mode, filename, payload):
    """
    Level 1: allowed
    Level 2: allowed
    Level 3: creates a Level 1 authorization request.
    If Level 1 approved the exact request, the download is allowed once.
    """

    if get_current_user is None:
        return jsonify({
            "error": "Authentication system is unavailable."
        }), 401

    user = get_current_user()

    if not user:
        return jsonify({
            "error": "Authentication required for downloads."
        }), 401

    if not getattr(user, "is_active", False):
        return jsonify({
            "error": "Inactive accounts cannot download exports."
        }), 403

    if not getattr(user, "is_approved", False):
        return jsonify({
            "error": "Account approval is required before downloading."
        }), 403

    if int(getattr(user, "privilege_level", 3)) <= 2:
        return None

    try:
        from routes.auth import (
            find_approved_download_request,
            create_or_get_download_request,
            serialize_download_request,
            db as auth_db,
            now,
        )

        approved_request = find_approved_download_request(
            user=user,
            export_type=export_type,
            data_mode=data_mode,
            payload=payload,
        )

        if approved_request:
            approved_request.used_at = now()
            auth_db.session.commit()
            return None

        pending_request = create_or_get_download_request(
            user=user,
            export_type=export_type,
            data_mode=data_mode,
            filename=filename,
            payload=payload,
        )

        return jsonify({
            "error": "Download authorization required. A request was sent to Level 1.",
            "authorization_required": True,
            "request": serialize_download_request(pending_request),
        }), 403

    except Exception as e:
        return jsonify({
            "error": f"Could not create download authorization request: {str(e)}"
        }), 500


def _get_options(payload):
    opts = payload.get("options") or {}

    return {
        "geometry": bool(opts.get("geometry", True)),
        "source": bool(opts.get("source", True)),
        "confidence": bool(opts.get("confidence", True)),
        "compress": bool(opts.get("compress", False)),
    }


def _get_data_mode(payload):
    return (payload.get("data_mode") or "realdata").lower()


# ==========================================================
# FILTER BUILDERS
# ==========================================================

def _build_unified_filters(payload, prefix="u"):
    incident_types = payload.get("incident_types") or []
    sources = payload.get("sources") or []
    languages = payload.get("languages") or []
    start_date = payload.get("start_date")
    end_date = payload.get("end_date")

    clauses = [f"{prefix}.is_incident = true"]
    params = {}

    if start_date and end_date:
        clauses.append(
            f"{prefix}.article_date >= CAST(:start_date AS timestamp) "
            f"AND {prefix}.article_date < "
            f"(CAST(:end_date AS date) + INTERVAL '1 day')"
        )
        params["start_date"] = start_date
        params["end_date"] = end_date

    if incident_types:
        clauses.append(f"{prefix}.incident_subcategory = ANY(:incident_types)")
        params["incident_types"] = incident_types

    if sources:
        clauses.append(f"{prefix}.source = ANY(:sources)")
        params["sources"] = sources

    if languages:
        clauses.append(f"{prefix}.language = ANY(:languages)")
        params["languages"] = languages

    return clauses, params


def _build_layer9_filters(payload, prefix="l9"):
    incident_types = payload.get("incident_types") or []
    sources = payload.get("sources") or []
    start_date = payload.get("start_date")
    end_date = payload.get("end_date")

    clauses = ["1 = 1"]
    params = {}

    if start_date and end_date:
        clauses.append(
            f"{prefix}.first_seen < "
            f"(CAST(:end_date AS date) + INTERVAL '1 day') "
            f"AND {prefix}.last_seen >= CAST(:start_date AS timestamp)"
        )
        params["start_date"] = start_date
        params["end_date"] = end_date

    if incident_types:
        clauses.append(f"{prefix}.incident_subcategory = ANY(:incident_types)")
        params["incident_types"] = incident_types

    if sources:
        clauses.append(f"{prefix}.master_source = ANY(:sources)")
        params["sources"] = sources

    return clauses, params


# ==========================================================
# DATAFRAME HELPERS
# ==========================================================

def _query_dataframe(query, params):
    rows = db.session.execute(text(query), params).mappings().all()
    return pd.DataFrame([dict(r) for r in rows])


def _clean_dataframe(df):
    if df.empty:
        return df

    for col in df.columns:
        if df[col].dtype == object:
            df[col] = df[col].where(df[col].notna(), "")

    return df


def _build_realdata_dataframe(payload, opts, include_text=False):
    clauses, params = _build_unified_filters(payload, "u")

    select_cols = [
        "u.id",
        "u.article_date",
        "u.language",
        "u.incident_category",
        "u.incident_subcategory",
        "u.threat_level",
        "u.location_name",
        "u.latitude",
        "u.longitude",
        "u.casualties",
        "u.medical_tags",
        "u.actor_tags",
        "u.admin_level",
        "u.admin_loc_score",
        "u.location_id",
        "u.is_incident",
        "u.created_at",
    ]

    if include_text:
        select_cols.append("u.text AS real_news_text")

    if opts["geometry"]:
        select_cols.append("ST_AsText(u.geom) AS geom_wkt")

    if opts["source"]:
        select_cols += [
            "u.source",
            "u.source_type",
        ]

    if opts["confidence"]:
        select_cols.append("u.needs_translation")

    query = f"""
        SELECT {', '.join(select_cols)}
        FROM {TABLE} u
        WHERE {' AND '.join(clauses)}
        ORDER BY u.article_date DESC
    """

    df = _query_dataframe(query, params)
    return _clean_dataframe(df)


def _build_layer9_dataframe(payload, opts):
    if not _table_exists(LAYER9_TABLE):
        raise RuntimeError(
            "Layer 9 table is missing. Import layer9_event_summaries first."
        )

    clauses, params = _build_layer9_filters(payload, "l9")

    select_cols = [
        "l9.event_id",
        "l9.first_seen",
        "l9.last_seen",
        "l9.incident_category",
        "l9.incident_subcategory",
        "l9.max_threat_level",
        "l9.confidence_level",
        "l9.main_location",
        "l9.latitude",
        "l9.longitude",
        "l9.casualties",
        "l9.medical_tags",
        "l9.actor_tags",
        "l9.reports_count",
        "l9.sources_count",
        "l9.master_source",
        "l9.all_sources",
        "l9.event_summary_ar",
        "l9.event_summary_en",
        "l9.master_summary",
    ]

    if opts["geometry"]:
        select_cols.append("ST_AsText(l9.geom) AS geom_wkt")

    query = f"""
        SELECT {', '.join(select_cols)}
        FROM {LAYER9_TABLE} l9
        WHERE {' AND '.join(clauses)}
        ORDER BY l9.first_seen DESC
    """

    df = _query_dataframe(query, params)
    return _clean_dataframe(df)


def _build_both_dataframe(payload, opts):
    df_real = _build_realdata_dataframe(payload, opts, include_text=False)
    df_l9 = _build_layer9_dataframe(payload, opts)

    if df_real.empty and df_l9.empty:
        raise RuntimeError("No records found for your filters.")

    if df_real.empty:
        df_l9.columns = [f"l9_{c}" for c in df_l9.columns]
        return df_l9

    if df_l9.empty:
        return df_real

    df_real = df_real.copy()
    df_l9 = df_l9.copy()

    df_real["_match_date"] = pd.to_datetime(
        df_real["article_date"],
        errors="coerce"
    ).dt.date

    df_real["_match_sub"] = df_real["incident_subcategory"].astype(str)

    df_l9["_match_date_start"] = pd.to_datetime(
        df_l9["first_seen"],
        errors="coerce"
    ).dt.date

    df_l9["_match_date_end"] = pd.to_datetime(
        df_l9["last_seen"],
        errors="coerce"
    ).dt.date

    df_l9["_match_sub"] = df_l9["incident_subcategory"].astype(str)

    l9_lookup = {}

    for _, row in df_l9.iterrows():
        sub = row["_match_sub"]
        d_s = row["_match_date_start"]
        d_e = row["_match_date_end"]
        key = (sub, d_s, d_e)

        if key not in l9_lookup:
            l9_lookup[key] = row

    l9_cols_raw = [
        c for c in df_l9.columns
        if not c.startswith("_match")
    ]

    l9_prefixed = {
        f"l9_{c}": []
        for c in l9_cols_raw
    }

    for _, real_row in df_real.iterrows():
        sub = real_row["_match_sub"]
        real_date = real_row["_match_date"]
        matched = None

        for (l9_sub, d_s, d_e), l9_row in l9_lookup.items():
            if l9_sub == sub and d_s is not None and d_e is not None:
                if d_s <= real_date <= d_e:
                    matched = l9_row
                    break
            elif l9_sub == sub and d_s == real_date:
                matched = l9_row
                break

        for col in l9_cols_raw:
            l9_prefixed[f"l9_{col}"].append(
                matched[col] if matched is not None else ""
            )

    df_real = df_real.drop(columns=["_match_date", "_match_sub"])

    for prefixed_col, values in l9_prefixed.items():
        df_real[prefixed_col] = values

    return df_real


# ==========================================================
# META ROUTES
# ==========================================================

@gisexport_bp.route("/gis-export", methods=["GET"])
def get_gis_export():
    latest_date = db.session.execute(
        text(f"""
            SELECT MAX(article_date)::date
            FROM {TABLE}
            WHERE article_date IS NOT NULL
        """)
    ).scalar()

    default_end = latest_date.strftime("%Y-%m-%d") if latest_date else None
    default_start = (
        (latest_date - timedelta(days=30)).strftime("%Y-%m-%d")
        if latest_date
        else None
    )

    incident_rows = db.session.execute(
        text(f"""
            SELECT incident_subcategory, COUNT(*) AS cnt
            FROM {TABLE}
            WHERE is_incident = true
              AND incident_subcategory IS NOT NULL
            GROUP BY incident_subcategory
            ORDER BY cnt DESC
        """)
    ).mappings().all()

    incident_types = [
        {
            "id": row["incident_subcategory"],
            "label": row["incident_subcategory"].replace("_", " ").title(),
            "count": int(row["cnt"]),
            "color": COLORS[i % len(COLORS)],
        }
        for i, row in enumerate(incident_rows)
    ]

    source_rows = db.session.execute(
        text(f"""
            SELECT COALESCE(source, 'Unknown') AS source, COUNT(*) AS cnt
            FROM {TABLE}
            WHERE source IS NOT NULL AND source != ''
            GROUP BY source
            ORDER BY cnt DESC
        """)
    ).mappings().all()

    sources = []

    for row in source_rows:
        icon, color = _source_icon_color(row["source"])

        sources.append({
            "id": row["source"],
            "label": row["source"],
            "icon": icon,
            "count": int(row["cnt"]),
            "color": color,
        })

    user = get_current_user() if get_current_user else None

    can_download = bool(
        user
        and getattr(user, "is_active", False)
        and getattr(user, "is_approved", False)
        and int(getattr(user, "privilege_level", 3)) <= 2
    )

    return jsonify({
        "latest_date": default_end,
        "default_start": default_start,
        "default_end": default_end,
        "incidentTypes": incident_types,
        "sources": sources,
        "exportOptions": EXPORT_OPTIONS,
        "layer9_available": _table_exists(LAYER9_TABLE),
        "user_download_policy": {
            "authenticated": bool(user),
            "privilege_level": int(getattr(user, "privilege_level", 3)) if user else None,
            "can_download": can_download,
            "level3_requires_authorization": bool(
                user and int(getattr(user, "privilege_level", 3)) == 3
            ),
        },
    })


@gisexport_bp.route("/gis-export/estimate", methods=["POST"])
def estimate_export():
    payload = request.json or {}
    data_mode = _get_data_mode(payload)

    total = 0

    if data_mode in ("realdata", "realdata_text", "both"):
        clauses, params = _build_unified_filters(payload, "u")

        total += db.session.execute(
            text(f"""
                SELECT COUNT(*)
                FROM {TABLE} u
                WHERE {' AND '.join(clauses)}
            """),
            params
        ).scalar() or 0

    if data_mode in ("layer9", "both"):
        if _table_exists(LAYER9_TABLE):
            clauses, params = _build_layer9_filters(payload, "l9")

            l9_count = db.session.execute(
                text(f"""
                    SELECT COUNT(*)
                    FROM {LAYER9_TABLE} l9
                    WHERE {' AND '.join(clauses)}
                """),
                params
            ).scalar() or 0

            if data_mode == "layer9":
                total += l9_count

    estimated_mb = round((int(total) * 250) / 1024 / 1024, 2)

    return jsonify({
        "records": int(total),
        "estimated_size_mb": estimated_mb,
    })


@gisexport_bp.route("/gis-export/languages", methods=["POST", "OPTIONS"])
def get_available_languages():
    if request.method == "OPTIONS":
        return make_response("", 204)

    payload = request.json or {}
    data_mode = _get_data_mode(payload)

    available = {
        "ar": 0,
        "en": 0,
        "fr": 0,
    }

    if data_mode in ("realdata", "realdata_text", "both"):
        payload_no_lang = dict(payload)
        payload_no_lang["languages"] = []

        clauses, params = _build_unified_filters(payload_no_lang, "u")

        rows = db.session.execute(
            text(f"""
                SELECT LOWER(COALESCE(u.language, '')) AS language, COUNT(*) AS count
                FROM {TABLE} u
                WHERE {' AND '.join(clauses)}
                GROUP BY LOWER(COALESCE(u.language, ''))
            """),
            params
        ).mappings().all()

        for row in rows:
            lang = str(row["language"] or "").strip().lower()
            count = int(row["count"])

            if lang.startswith("ar") or lang in ["عربي", "العربية"]:
                available["ar"] += count
            elif lang.startswith("en"):
                available["en"] += count
            elif lang.startswith("fr") or lang in ["fra", "fre", "français", "francais"]:
                available["fr"] += count

    if data_mode in ("layer9", "both") and _table_exists(LAYER9_TABLE):
        payload_no_lang = dict(payload)
        payload_no_lang["languages"] = []

        clauses, params = _build_layer9_filters(payload_no_lang, "l9")

        layer9_count = db.session.execute(
            text(f"""
                SELECT COUNT(*)
                FROM {LAYER9_TABLE} l9
                WHERE {' AND '.join(clauses)}
            """),
            params
        ).scalar() or 0

        if layer9_count > 0:
            available["ar"] += int(layer9_count)
            available["en"] += int(layer9_count)

    return jsonify({
        "available_languages": available
    })


# ==========================================================
# SHAPEFILE HELPERS
# ==========================================================

_SHP_RENAME = {
    "article_date": "art_date",
    "language": "lang",
    "incident_category": "inc_cat",
    "incident_subcategory": "inc_sub",
    "threat_level": "threat",
    "location_name": "loc_name",
    "casualties": "casualties",
    "medical_tags": "med_tags",
    "actor_tags": "act_tags",
    "admin_level": "adm_lvl",
    "admin_loc_score": "loc_score",
    "location_id": "loc_id",
    "is_incident": "is_inc",
    "created_at": "created_at",
    "needs_translation": "needs_trns",
    "real_news_text": "news_text",
    "source_type": "src_type",
    "geom_wkt": "geom_wkt",
    "event_id": "event_id",
    "first_seen": "first_seen",
    "last_seen": "last_seen",
    "max_threat_level": "max_thrt",
    "confidence_level": "conf_lvl",
    "main_location": "main_loc",
    "reports_count": "rep_cnt",
    "sources_count": "src_cnt",
    "master_source": "m_source",
    "all_sources": "all_src",
    "event_summary_ar": "sum_ar",
    "event_summary_en": "sum_en",
    "master_summary": "m_sum",
}


def _shorten_colname(name, used):
    short = _SHP_RENAME.get(name, name[:10])

    if short in used:
        base = short[:8]
        idx = 1

        while f"{base}{idx}" in used:
            idx += 1

        short = f"{base}{idx}"

    used.add(short)

    return short


def _prepare_shp_df(df):
    if df.empty:
        return df

    used = set()
    rename_map = {}

    for col in df.columns:
        rename_map[col] = _shorten_colname(col, used)

    df = df.rename(columns=rename_map)

    for col in df.columns:
        if df[col].dtype == object:
            df[col] = (
                df[col]
                .astype(str)
                .replace("nan", "")
                .replace("None", "")
                .str.slice(0, 250)
            )

    return df


def _write_shapefile(df, temp_dir, folder_name, lat_col="latitude", lon_col="longitude"):
    if df.empty:
        raise RuntimeError("No records found for shapefile export.")

    if lat_col not in df.columns or lon_col not in df.columns:
        raise RuntimeError(
            f"Latitude/longitude columns ('{lat_col}', '{lon_col}') are required for shapefile export."
        )

    df = df.copy()

    original_lat = pd.to_numeric(df[lat_col], errors="coerce")
    original_lon = pd.to_numeric(df[lon_col], errors="coerce")

    df[lat_col] = original_lat
    df[lon_col] = original_lon
    df = df.dropna(subset=[lat_col, lon_col])

    if df.empty:
        raise RuntimeError("No valid coordinates found for shapefile export.")

    geometries = [
        Point(lon, lat)
        for lon, lat in zip(df[lon_col], df[lat_col])
    ]

    df = _prepare_shp_df(df)

    gdf = gpd.GeoDataFrame(
        df,
        geometry=geometries,
        crs="EPSG:4326"
    )

    drop_cols = [
        c for c in gdf.columns
        if c in (
            "latitude",
            "longitude",
            "geom_wkt",
            "lat",
            "lon",
            "lng",
            lat_col,
            lon_col,
        )
    ]

    gdf = gdf.drop(columns=drop_cols, errors="ignore")

    shp_dir = os.path.join(temp_dir, folder_name)
    os.makedirs(shp_dir, exist_ok=True)

    shp_path = os.path.join(shp_dir, f"{folder_name}.shp")

    gdf.to_file(
        shp_path,
        driver="ESRI Shapefile",
        encoding="UTF-8"
    )

    return shp_dir


def _zip_folders(folders, zip_path):
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for folder in folders:
            for fname in os.listdir(folder):
                full = os.path.join(folder, fname)
                arcname = os.path.join(os.path.basename(folder), fname)
                z.write(full, arcname=arcname)


# ==========================================================
# CSV EXPORT
# ==========================================================

@gisexport_bp.route("/gis-export/download/csv", methods=["POST"])
def download_csv():
    payload = request.json or {}
    opts = _get_options(payload)
    data_mode = _get_data_mode(payload)

    preview_filename = _build_export_filename(
        payload,
        data_mode,
        "csv"
    )

    permission_error = _require_download_permission(
        export_type="csv",
        data_mode=data_mode,
        filename=preview_filename,
        payload=payload,
    )

    if permission_error:
        return permission_error

    try:
        temp_dir = tempfile.mkdtemp()

        if data_mode == "realdata":
            df = _build_realdata_dataframe(
                payload,
                opts,
                include_text=False
            )

        elif data_mode == "realdata_text":
            df = _build_realdata_dataframe(
                payload,
                opts,
                include_text=True
            )

        elif data_mode == "layer9":
            df = _build_layer9_dataframe(
                payload,
                opts
            )

        elif data_mode == "both":
            df = _build_both_dataframe(
                payload,
                opts
            )

        else:
            return jsonify({
                "error": f"Unknown data_mode: {data_mode}"
            }), 400

        if df.empty:
            return jsonify({
                "error": "No records found for your filters."
            }), 404

        filename = _build_export_filename(
            payload,
            data_mode,
            "csv"
        )

        path = os.path.join(
            temp_dir,
            filename
        )

        df.to_csv(
            path,
            index=False,
            encoding="utf-8-sig"
        )

        if opts["compress"]:
            zip_name = _build_export_filename(
                payload,
                data_mode,
                "zip"
            )

            zip_path = os.path.join(
                temp_dir,
                zip_name
            )

            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(
                    path,
                    arcname=filename
                )

            _safe_notify_download(
                "zip",
                zip_name,
                payload,
                data_mode
            )

            return send_file(
                zip_path,
                as_attachment=True,
                download_name=zip_name
            )

        _safe_notify_download(
            "csv",
            filename,
            payload,
            data_mode
        )

        return send_file(
            path,
            as_attachment=True,
            download_name=filename
        )

    except Exception as e:
        return jsonify({
            "error": str(e)
        }), 500


# ==========================================================
# SHAPEFILE EXPORT
# ==========================================================

@gisexport_bp.route("/gis-export/download/shp", methods=["POST"])
def download_shp():
    if not GIS_AVAILABLE:
        return jsonify({
            "error": "geopandas / shapely not installed on this server."
        }), 500

    payload = request.json or {}
    opts = _get_options(payload)
    data_mode = _get_data_mode(payload)

    preview_filename = _build_export_filename(
        payload,
        data_mode,
        "zip"
    )

    permission_error = _require_download_permission(
        export_type="shp",
        data_mode=data_mode,
        filename=preview_filename,
        payload=payload,
    )

    if permission_error:
        return permission_error

    try:
        temp_dir = tempfile.mkdtemp()
        shp_dirs = []

        if data_mode == "realdata":
            df = _build_realdata_dataframe(
                payload,
                opts,
                include_text=False
            )

            shp_dirs.append(
                _write_shapefile(
                    df,
                    temp_dir,
                    "realdata_incidents"
                )
            )

            zip_name = _build_export_filename(
                payload,
                "realdata",
                "zip"
            )

        elif data_mode == "realdata_text":
            df = _build_realdata_dataframe(
                payload,
                opts,
                include_text=True
            )

            shp_dirs.append(
                _write_shapefile(
                    df,
                    temp_dir,
                    "realdata_text_incidents"
                )
            )

            zip_name = _build_export_filename(
                payload,
                "realdata_text",
                "zip"
            )

        elif data_mode == "layer9":
            df = _build_layer9_dataframe(
                payload,
                opts
            )

            shp_dirs.append(
                _write_shapefile(
                    df,
                    temp_dir,
                    "layer9_events",
                    lat_col="latitude",
                    lon_col="longitude"
                )
            )

            zip_name = _build_export_filename(
                payload,
                "layer9",
                "zip"
            )

        elif data_mode == "both":
            df_real = _build_realdata_dataframe(
                payload,
                opts,
                include_text=False
            )

            df_l9 = _build_layer9_dataframe(
                payload,
                opts
            )

            if df_real.empty and df_l9.empty:
                return jsonify({
                    "error": "No records found for your filters."
                }), 404

            if not df_real.empty:
                shp_dirs.append(
                    _write_shapefile(
                        df_real,
                        temp_dir,
                        "realdata_incidents"
                    )
                )

            if not df_l9.empty:
                shp_dirs.append(
                    _write_shapefile(
                        df_l9,
                        temp_dir,
                        "layer9_events",
                        lat_col="latitude",
                        lon_col="longitude"
                    )
                )

            zip_name = _build_export_filename(
                payload,
                "both",
                "zip"
            )

        else:
            return jsonify({
                "error": f"Unknown data_mode: {data_mode}"
            }), 400

        if not shp_dirs:
            return jsonify({
                "error": "No shapefiles were generated."
            }), 404

        zip_path = os.path.join(
            temp_dir,
            zip_name
        )

        _zip_folders(
            shp_dirs,
            zip_path
        )

        _safe_notify_download(
            "shp",
            zip_name,
            payload,
            data_mode
        )

        return send_file(
            zip_path,
            as_attachment=True,
            download_name=zip_name
        )

    except Exception as e:
        return jsonify({
            "error": str(e)
        }), 500