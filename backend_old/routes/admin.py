from flask import Blueprint, jsonify, request
import os
import json
import shutil
import ast
import pprint
import re
from datetime import datetime
from copy import deepcopy
from routes.auth import require_admin_access_for_request

admin_bp = Blueprint("admin", __name__)


@admin_bp.before_request
def protect_admin_routes():
    """
    Protect every /api/admin route.

    This version is Docker-safe because it always returns JSON on auth errors.
    Without this, React can receive an HTML Flask error page and crash with:
    Unexpected token '<'
    """
    if request.method == "OPTIONS":
        return None

    try:
        auth_result = require_admin_access_for_request()

        if auth_result is not None:
            return auth_result

        return None

    except Exception as e:
        return jsonify({
            "success": False,
            "error": "Admin access denied. Please sign in as an admin.",
            "details": str(e),
        }), 401


# ==========================================================
# PATHS
# ==========================================================

def path_has_project_data(root):
    if not root:
        return False

    checks = [
        os.path.join(root, "geojson_output"),
        os.path.join(root, "geojson_output_en"),
        os.path.join(root, "geojson_output_fr"),
        os.path.join(root, "keywords"),
    ]

    return any(os.path.exists(path) for path in checks)


def detect_project_root():
    r"""
    Detect the Incident_Project folder in both local Windows mode and Docker mode.

    IMPORTANT:
    Docker cannot read the Windows C:\ path directly unless it is mounted.
    The recommended docker-compose volume is:
        ../:/app/data/Incident_Project

    Since docker-compose.yml is inside Website_Design_Final_FYP, '..' points to:
        C:\Users\user\OneDrive - Lebanese University\Documents\GitHub\Incident_Project

    Inside Docker, that becomes:
        /app/data/Incident_Project
    """
    candidates = [
        os.getenv("INCIDENT_PROJECT_ROOT"),
        "/app/data/Incident_Project",
        "/app/data",
        "/app/Incident_Project",
        "/host/Incident_Project",
        r"C:\Users\user\OneDrive - Lebanese University\Documents\GitHub\Incident_Project",
    ]

    backend_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    candidates.extend([
        os.path.join(backend_root, "data", "Incident_Project"),
        os.path.join(backend_root, "data"),
        os.path.abspath(os.path.join(backend_root, "..")),
    ])

    seen = set()

    for candidate in candidates:
        if not candidate:
            continue

        root = os.path.abspath(candidate)

        if root in seen:
            continue

        seen.add(root)

        if path_has_project_data(root):
            print(f"[Admin] Using PROJECT_ROOT: {root}", flush=True)
            return root

    fallback = "/app/data/Incident_Project"
    print(
        "[Admin] WARNING: Incident_Project data folders were not detected. "
        f"Falling back to {fallback}. Check docker-compose volume mapping.",
        flush=True,
    )
    return fallback


PROJECT_ROOT = detect_project_root()

ADMIN_WORK_DIR = os.path.join(PROJECT_ROOT, "admin_work")

GEOJSON_DIRS = {
    "ar": os.path.join(PROJECT_ROOT, "geojson_output"),
    "en": os.path.join(PROJECT_ROOT, "geojson_output_en"),
    "fr": os.path.join(PROJECT_ROOT, "geojson_output_fr"),
}

KEYWORD_FILES = {
    "ar": os.path.join(PROJECT_ROOT, "keywords", "IncidentKeywords using UNDRR and HIP standarization.txt"),
    "en": os.path.join(PROJECT_ROOT, "keywords", "IncidentKeywords in ENGLISH.txt"),
    "fr": os.path.join(PROJECT_ROOT, "keywords", "IncidentKeywords in FRENCH.txt"),
}

READ_ONLY_GEOJSON_FILES = {
    "lbn_admbnda_adm0_cdr_20241113.json",
}

DEFAULT_PAGE_SIZE = 5


# ==========================================================
# BASIC HELPERS
# ==========================================================

def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def now_file_str():
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def ensure_dir(path):
    os.makedirs(path, exist_ok=True)


def init_admin_dirs():
    folders = [
        ADMIN_WORK_DIR,
        os.path.join(ADMIN_WORK_DIR, "backups"),
        os.path.join(ADMIN_WORK_DIR, "backups", "geojson"),
        os.path.join(ADMIN_WORK_DIR, "backups", "keywords"),
        os.path.join(ADMIN_WORK_DIR, "logs"),
        os.path.join(ADMIN_WORK_DIR, "deleted_locations"),
        os.path.join(ADMIN_WORK_DIR, "deleted_taxonomy"),
        os.path.join(ADMIN_WORK_DIR, "restored_locations"),
        os.path.join(ADMIN_WORK_DIR, "restored_taxonomy"),
    ]

    for folder in folders:
        ensure_dir(folder)

    write_json_if_missing(change_log_path(), [])
    write_json_if_missing(all_deleted_locations_path(), [])
    write_json_if_missing(all_restored_locations_path(), [])
    write_json_if_missing(all_deleted_taxonomy_path(), [])
    write_json_if_missing(all_restored_taxonomy_path(), [])


def clean_text(value):
    if value is None:
        return ""

    value = str(value).strip()

    if value.lower() in ["", "none", "null", "nan"]:
        return ""

    return re.sub(r"\s+", " ", value).strip()


def normalize_key(value):
    value = clean_text(value).lower()

    value = (
        value.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ة", "ه")
        .replace("ى", "ي")
        .replace("ؤ", "و")
        .replace("ئ", "ي")
        .replace("é", "e")
        .replace("è", "e")
        .replace("ê", "e")
        .replace("à", "a")
        .replace("ç", "c")
    )

    value = re.sub(r"[^\w\s\u0600-\u06FF-]", " ", value)
    value = re.sub(r"\s+", " ", value).strip()

    return value


def safe_int(value, default=0):
    try:
        return int(value)
    except Exception:
        return default


def safe_float(value, default=None):
    try:
        if value is None:
            return default

        return float(value)
    except Exception:
        return default


def write_json_if_missing(path, default):
    if not os.path.exists(path):
        atomic_write_json(path, default)


def read_json(path, default=None):
    if default is None:
        default = []

    if not os.path.exists(path):
        return deepcopy(default)

    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return deepcopy(default)


def atomic_write_json(path, data):
    ensure_dir(os.path.dirname(path))

    temp_path = path + ".tmp"

    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    os.replace(temp_path, path)


def change_log_path():
    return os.path.join(ADMIN_WORK_DIR, "logs", "admin_change_log.json")


def append_change_log(action, entity_type, details):
    init_admin_dirs()

    path = change_log_path()
    log = read_json(path, [])

    log.append({
        "id": f"log_{now_file_str()}_{len(log) + 1}",
        "created_at": now_str(),
        "action": action,
        "entity_type": entity_type,
        "details": details,
    })

    atomic_write_json(path, log)


def backup_file(path, backup_type):
    init_admin_dirs()

    if not os.path.exists(path):
        return None

    filename = os.path.basename(path)

    backup_dir = os.path.join(
        ADMIN_WORK_DIR,
        "backups",
        backup_type,
        now_file_str()
    )

    ensure_dir(backup_dir)

    backup_path = os.path.join(backup_dir, filename)
    shutil.copy2(path, backup_path)

    return backup_path


def paginate(items, page, page_size):
    page = max(safe_int(page, 1), 1)
    page_size = max(safe_int(page_size, DEFAULT_PAGE_SIZE), 1)

    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)

    if page > pages:
        page = pages

    start = (page - 1) * page_size
    end = start + page_size

    return {
        "items": items[start:end],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": pages,
    }


# ==========================================================
# GEOJSON HELPERS
# ==========================================================

def geojson_path(lang, filename):
    lang = clean_text(lang).lower()

    if lang not in GEOJSON_DIRS:
        raise ValueError("Invalid language.")

    safe_filename = os.path.basename(clean_text(filename))

    return os.path.join(GEOJSON_DIRS[lang], safe_filename)


def detect_geojson_type(filename):
    name = filename.lower()

    if "adm0" in name:
        return "admn0"

    if "adm1" in name:
        return "admn1"

    if "adm2" in name:
        return "admn2"

    if "adm3" in name:
        return "admn3"

    if "places" in name:
        return "place"

    if "pois" in name or "pofw" in name:
        return "poi"

    if "roads" in name or "traffic" in name or "transport" in name:
        return "transport"

    if "natural" in name or "water" in name or "waterways" in name:
        return "natural"

    if "buildings" in name:
        return "building"

    return "location"


def list_geojson_files():
    """
    List GeoJSON files from the Arabic folder.
    The Arabic folder is used as the reference because the same filenames
    should exist in EN and FR folders.
    """
    ar_dir = GEOJSON_DIRS["ar"]

    if not os.path.exists(ar_dir):
        print(f"[Admin] GeoJSON directory not found: {ar_dir}", flush=True)
        print(f"[Admin] Current PROJECT_ROOT: {PROJECT_ROOT}", flush=True)
        return []

    files = []

    for filename in sorted(os.listdir(ar_dir)):
        if not filename.lower().endswith(".json"):
            continue

        files.append({
            "filename": filename,
            "type": detect_geojson_type(filename),
            "read_only": filename in READ_ONLY_GEOJSON_FILES,
        })

    return files


def read_geojson_list(path):
    data = read_json(path, [])

    if isinstance(data, list):
        return data

    if isinstance(data, dict) and isinstance(data.get("features"), list):
        simplified = []

        for feature in data["features"]:
            props = feature.get("properties", {}) or {}
            geometry = feature.get("geometry", {}) or {}

            simplified.append({
                "name": props.get("name") or props.get("NAME") or props.get("Name") or "",
                "coordinates": geometry.get("coordinates"),
                "_original_feature": feature,
            })

        return simplified

    return []


def write_geojson_list(path, data):
    atomic_write_json(path, data)


def is_point_coordinates(coords):
    return (
        isinstance(coords, list)
        and len(coords) >= 2
        and isinstance(coords[0], (int, float))
        and isinstance(coords[1], (int, float))
    )


def collect_coord_pairs(coords, output):
    if is_point_coordinates(coords):
        output.append(coords)
        return

    if isinstance(coords, list):
        for item in coords:
            collect_coord_pairs(item, output)


def centroid_from_coordinates(coords):
    pairs = []
    collect_coord_pairs(coords, pairs)

    if not pairs:
        return None, None

    lon = sum(float(p[0]) for p in pairs) / len(pairs)
    lat = sum(float(p[1]) for p in pairs) / len(pairs)

    return lat, lon


def location_delete_file_path(filename):
    stem = os.path.basename(filename).replace(".json", "")

    return os.path.join(
        ADMIN_WORK_DIR,
        "deleted_locations",
        f"{stem}_delete_loc.json"
    )


def location_restore_file_path(filename):
    stem = os.path.basename(filename).replace(".json", "")

    return os.path.join(
        ADMIN_WORK_DIR,
        "restored_locations",
        f"{stem}_restore_loc.json"
    )


def all_deleted_locations_path():
    return os.path.join(
        ADMIN_WORK_DIR,
        "deleted_locations",
        "all_deleted_locations.json"
    )


def all_restored_locations_path():
    return os.path.join(
        ADMIN_WORK_DIR,
        "restored_locations",
        "all_restored_locations.json"
    )


def find_geojson_item_index(items, name):
    target = normalize_key(name)

    if not target:
        return -1

    for i, item in enumerate(items):
        if normalize_key(item.get("name")) == target:
            return i

    return -1


def get_location_rows(filename, display_lang="en"):
    paths = {
        lang: geojson_path(lang, filename)
        for lang in ["ar", "en", "fr"]
    }

    data = {
        lang: read_geojson_list(path)
        for lang, path in paths.items()
    }

    max_len = max(len(data["ar"]), len(data["en"]), len(data["fr"]), 0)

    rows = []

    for i in range(max_len):
        ar_item = data["ar"][i] if i < len(data["ar"]) else {}
        en_item = data["en"][i] if i < len(data["en"]) else {}
        fr_item = data["fr"][i] if i < len(data["fr"]) else {}

        display_item = {
            "ar": ar_item,
            "en": en_item,
            "fr": fr_item,
        }.get(display_lang, en_item)

        coords = (
            display_item.get("coordinates")
            or en_item.get("coordinates")
            or ar_item.get("coordinates")
            or fr_item.get("coordinates")
        )

        lat, lon = centroid_from_coordinates(coords)

        rows.append({
            "id": f"{filename}::{i}",
            "index": i,
            "filename": filename,
            "type": detect_geojson_type(filename),
            "name": clean_text(display_item.get("name")) or clean_text(en_item.get("name")) or clean_text(ar_item.get("name")),
            "names": {
                "ar": clean_text(ar_item.get("name")),
                "en": clean_text(en_item.get("name")),
                "fr": clean_text(fr_item.get("name")),
            },
            "latitude": lat,
            "longitude": lon,
            "coordinates": coords,
            "read_only": filename in READ_ONLY_GEOJSON_FILES,
        })

    return rows


def save_location_to_files(payload):
    filename = os.path.basename(clean_text(payload.get("filename")))
    names = payload.get("names") or {}
    old_names = payload.get("old_names") or {}
    coordinates = payload.get("coordinates")

    lat = safe_float(payload.get("latitude"))
    lon = safe_float(payload.get("longitude"))

    if not filename:
        raise ValueError("GeoJSON file is required.")

    if filename in READ_ONLY_GEOJSON_FILES:
        raise ValueError("admn0 / Lebanon-level file is read-only and cannot be edited.")

    if not coordinates:
        if lat is None or lon is None:
            raise ValueError("Latitude and longitude are required.")

        coordinates = [lon, lat]

    backups = {}

    for lang in ["ar", "en", "fr"]:
        path = geojson_path(lang, filename)

        if not os.path.exists(path):
            raise ValueError(f"Missing geojson file for {lang}: {path}")

        backups[lang] = backup_file(path, "geojson")

    changed = {}

    for lang in ["ar", "en", "fr"]:
        path = geojson_path(lang, filename)
        items = read_geojson_list(path)

        new_name = clean_text(names.get(lang))
        old_name = clean_text(old_names.get(lang))

        if not new_name:
            continue

        idx = -1

        if old_name:
            idx = find_geojson_item_index(items, old_name)

        if idx == -1:
            idx = find_geojson_item_index(items, new_name)

        if idx >= 0:
            old_item = deepcopy(items[idx])
            items[idx]["name"] = new_name
            items[idx]["coordinates"] = coordinates

            changed[lang] = {
                "mode": "edited",
                "old": old_item,
                "new": items[idx],
            }

        else:
            new_item = {
                "name": new_name,
                "coordinates": coordinates,
            }

            items.append(new_item)

            changed[lang] = {
                "mode": "added",
                "old": None,
                "new": new_item,
            }

        write_geojson_list(path, items)

    append_change_log(
        "save_location",
        "location",
        {
            "filename": filename,
            "names": names,
            "old_names": old_names,
            "coordinates": coordinates,
            "backups": backups,
            "changed": changed,
        },
    )

    return {
        "filename": filename,
        "changed": changed,
        "backups": backups,
    }


def delete_location_from_files(payload):
    filename = os.path.basename(clean_text(payload.get("filename")))
    names = payload.get("names") or {}

    if not filename:
        raise ValueError("GeoJSON file is required.")

    if filename in READ_ONLY_GEOJSON_FILES:
        raise ValueError("admn0 / Lebanon-level file is read-only and cannot be deleted from Admin.")

    backups = {}
    removed_by_lang = {}

    for lang in ["ar", "en", "fr"]:
        path = geojson_path(lang, filename)

        if os.path.exists(path):
            backups[lang] = backup_file(path, "geojson")

    for lang in ["ar", "en", "fr"]:
        path = geojson_path(lang, filename)
        items = read_geojson_list(path)
        target_name = clean_text(names.get(lang))

        if not target_name:
            removed_by_lang[lang] = None
            continue

        idx = find_geojson_item_index(items, target_name)

        if idx == -1:
            removed_by_lang[lang] = None
            continue

        removed = items.pop(idx)
        removed_by_lang[lang] = removed

        write_geojson_list(path, items)

    if not any(removed_by_lang.values()):
        raise ValueError("Location was not found in any language file.")

    delete_record = {
        "id": f"deleted_loc_{now_file_str()}",
        "deleted_at": now_str(),
        "filename": filename,
        "type": detect_geojson_type(filename),
        "names": names,
        "removed_by_lang": removed_by_lang,
        "backups": backups,
        "restored": False,
    }

    file_log_path = location_delete_file_path(filename)
    all_log_path = all_deleted_locations_path()

    file_log = read_json(file_log_path, [])
    all_log = read_json(all_log_path, [])

    file_log.append(delete_record)
    all_log.append(delete_record)

    atomic_write_json(file_log_path, file_log)
    atomic_write_json(all_log_path, all_log)

    append_change_log("delete_location", "location", delete_record)

    return delete_record


def restore_location_record(restore_id):
    all_path = all_deleted_locations_path()
    deleted = read_json(all_path, [])

    record = None

    for item in deleted:
        if item.get("id") == restore_id:
            record = item
            break

    if not record:
        raise ValueError("Deleted location record not found.")

    if record.get("restored"):
        raise ValueError("This location has already been restored.")

    filename = record.get("filename")

    if filename in READ_ONLY_GEOJSON_FILES:
        raise ValueError("Cannot restore into read-only admn0 file.")

    backups = {}

    for lang in ["ar", "en", "fr"]:
        path = geojson_path(lang, filename)

        if os.path.exists(path):
            backups[lang] = backup_file(path, "geojson")

    restored_by_lang = {}

    for lang in ["ar", "en", "fr"]:
        removed = record.get("removed_by_lang", {}).get(lang)

        if not removed:
            restored_by_lang[lang] = None
            continue

        path = geojson_path(lang, filename)
        items = read_geojson_list(path)
        name = clean_text(removed.get("name"))

        if find_geojson_item_index(items, name) == -1:
            items.append(removed)
            write_geojson_list(path, items)
            restored_by_lang[lang] = removed
        else:
            restored_by_lang[lang] = {
                "skipped": True,
                "reason": "Already exists",
                "name": name,
            }

    for item in deleted:
        if item.get("id") == restore_id:
            item["restored"] = True
            item["restored_at"] = now_str()

    atomic_write_json(all_path, deleted)

    file_delete_path = location_delete_file_path(filename)
    file_deleted = read_json(file_delete_path, [])

    for item in file_deleted:
        if item.get("id") == restore_id:
            item["restored"] = True
            item["restored_at"] = now_str()

    atomic_write_json(file_delete_path, file_deleted)

    restore_record = {
        "id": f"restored_loc_{now_file_str()}",
        "restore_source_id": restore_id,
        "restored_at": now_str(),
        "filename": filename,
        "restored_by_lang": restored_by_lang,
        "backups": backups,
    }

    file_restore_path = location_restore_file_path(filename)
    all_restore_path = all_restored_locations_path()

    file_restore = read_json(file_restore_path, [])
    all_restore = read_json(all_restore_path, [])

    file_restore.append(restore_record)
    all_restore.append(restore_record)

    atomic_write_json(file_restore_path, file_restore)
    atomic_write_json(all_restore_path, all_restore)

    append_change_log("restore_location", "location", restore_record)

    return restore_record


# ==========================================================
# KEYWORD TEXT PARSER — FIXED
# ==========================================================

def keyword_delete_file_path(lang):
    return os.path.join(
        ADMIN_WORK_DIR,
        "deleted_taxonomy",
        f"{lang}_delete_taxonomy.json"
    )


def keyword_restore_file_path(lang):
    return os.path.join(
        ADMIN_WORK_DIR,
        "restored_taxonomy",
        f"{lang}_restore_taxonomy.json"
    )


def all_deleted_taxonomy_path():
    return os.path.join(
        ADMIN_WORK_DIR,
        "deleted_taxonomy",
        "all_deleted_taxonomy.json"
    )


def all_restored_taxonomy_path():
    return os.path.join(
        ADMIN_WORK_DIR,
        "restored_taxonomy",
        "all_restored_taxonomy.json"
    )


def remove_python_comments(text_value):
    cleaned_lines = []

    for line in text_value.splitlines():
        output = []
        in_single = False
        in_double = False
        escaped = False

        for ch in line:
            if ch == "\\" and not escaped:
                escaped = True
                output.append(ch)
                continue

            if ch == "'" and not in_double and not escaped:
                in_single = not in_single
                output.append(ch)
                continue

            if ch == '"' and not in_single and not escaped:
                in_double = not in_double
                output.append(ch)
                continue

            if ch == "#" and not in_single and not in_double:
                break

            output.append(ch)
            escaped = False

        cleaned_lines.append("".join(output))

    return "\n".join(cleaned_lines)


def extract_dict_after_assignment(content, assignment_name):
    """
    Robust parser for your .txt keyword files.

    It does not import the file.
    It looks for:
        self.incident_keywords = {
        self.casualty_keywords = {
        self.medical_response_keywords = {
        self.actor_keywords = {

    Then it extracts the matching {...} block with brace counting.
    """
    pattern = re.compile(
        rf"self\.{re.escape(assignment_name)}\s*=\s*",
        re.MULTILINE,
    )

    match = pattern.search(content)

    if not match:
        return {}

    start = content.find("{", match.end())

    if start == -1:
        return {}

    depth = 0
    in_single = False
    in_double = False
    escaped = False

    for i in range(start, len(content)):
        ch = content[i]

        if ch == "\\" and not escaped:
            escaped = True
            continue

        if ch == "'" and not in_double and not escaped:
            in_single = not in_single

        elif ch == '"' and not in_single and not escaped:
            in_double = not in_double

        elif not in_single and not in_double:
            if ch == "{":
                depth += 1

            elif ch == "}":
                depth -= 1

                if depth == 0:
                    block = content[start:i + 1]
                    block = remove_python_comments(block)

                    try:
                        value = ast.literal_eval(block)

                        if isinstance(value, dict):
                            return value

                        return {}

                    except Exception as e:
                        raise ValueError(
                            f"Could not parse {assignment_name}: {str(e)}"
                        )

        escaped = False

    return {}


def read_keyword_file(lang):
    lang = clean_text(lang).lower()

    if lang not in KEYWORD_FILES:
        raise ValueError("Invalid keyword language.")

    path = KEYWORD_FILES[lang]

    if not os.path.exists(path):
        raise ValueError(f"Keyword file not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        content = f.read()

    return {
        "incident_keywords": extract_dict_after_assignment(content, "incident_keywords"),
        "casualty_keywords": extract_dict_after_assignment(content, "casualty_keywords"),
        "medical_response_keywords": extract_dict_after_assignment(content, "medical_response_keywords"),
        "actor_keywords": extract_dict_after_assignment(content, "actor_keywords"),
    }


def write_keyword_file(lang, data):
    lang = clean_text(lang).lower()

    if lang not in KEYWORD_FILES:
        raise ValueError("Invalid keyword language.")

    path = KEYWORD_FILES[lang]
    backup = backup_file(path, "keywords")

    incident_keywords = data.get("incident_keywords", {})
    casualty_keywords = data.get("casualty_keywords", {})
    medical_response_keywords = data.get("medical_response_keywords", {})
    actor_keywords = data.get("actor_keywords", {})

    content = []
    content.append("class IncidentKeywords:")
    content.append("    def __init__(self):")
    content.append("")
    content.append(
        "        self.incident_keywords = "
        + pprint.pformat(incident_keywords, width=120, sort_dicts=False).replace("\n", "\n        ")
    )
    content.append("")
    content.append(
        "        self.casualty_keywords = "
        + pprint.pformat(casualty_keywords, width=120, sort_dicts=False).replace("\n", "\n        ")
    )
    content.append("")
    content.append(
        "        self.medical_response_keywords = "
        + pprint.pformat(medical_response_keywords, width=120, sort_dicts=False).replace("\n", "\n        ")
    )
    content.append("")
    content.append(
        "        self.actor_keywords = "
        + pprint.pformat(actor_keywords, width=120, sort_dicts=False).replace("\n", "\n        ")
    )
    content.append("")

    temp_path = path + ".tmp"

    with open(temp_path, "w", encoding="utf-8") as f:
        f.write("\n".join(content))

    os.replace(temp_path, path)

    return backup


def split_keywords(value):
    if isinstance(value, list):
        values = value
    else:
        text_value = str(value or "")
        values = re.split(r"[\n,;]+", text_value)

    cleaned = []
    seen = set()

    for item in values:
        item = clean_text(item)

        if not item:
            continue

        key = normalize_key(item)

        if key in seen:
            continue

        seen.add(key)
        cleaned.append(item)

    return cleaned


def build_taxonomy_rows(display_lang="en"):
    lang_data = {}

    for lang in ["ar", "en", "fr"]:
        try:
            lang_data[lang] = read_keyword_file(lang)
        except Exception as e:
            print(f"[Admin] Keyword parse failed for {lang}: {e}")
            lang_data[lang] = {
                "incident_keywords": {},
                "casualty_keywords": {},
                "medical_response_keywords": {},
                "actor_keywords": {},
            }

    all_pairs = set()

    for lang in ["ar", "en", "fr"]:
        incident_keywords = lang_data.get(lang, {}).get("incident_keywords", {})

        for category, subcats in incident_keywords.items():
            if not isinstance(subcats, dict):
                continue

            for subcategory in subcats.keys():
                all_pairs.add((category, subcategory))

    rows = []

    for category, subcategory in sorted(all_pairs):
        counts = {}
        keywords = {}

        for lang in ["ar", "en", "fr"]:
            lang_incidents = lang_data.get(lang, {}).get("incident_keywords", {})
            kw = lang_incidents.get(category, {}).get(subcategory, []) or []

            if not isinstance(kw, list):
                kw = []

            counts[lang] = len(kw)
            keywords[lang] = kw

        rows.append({
            "id": f"{category}::{subcategory}",
            "category": category,
            "subcategory": subcategory,
            "keywords_count": counts.get(display_lang, 0),
            "counts": counts,
            "keywords": keywords,
        })

    return rows


def save_taxonomy_entry(payload):
    category = clean_text(payload.get("category"))
    subcategory = clean_text(payload.get("subcategory"))
    keywords_by_lang = payload.get("keywords") or {}

    if not category or not subcategory:
        raise ValueError("Category and subcategory are required.")

    backups = {}
    changed = {}

    for lang in ["ar", "en", "fr"]:
        data = read_keyword_file(lang)

        if category not in data["incident_keywords"]:
            data["incident_keywords"][category] = {}

        old_keywords = data["incident_keywords"][category].get(subcategory, [])

        new_keywords = split_keywords(keywords_by_lang.get(lang, old_keywords))

        data["incident_keywords"][category][subcategory] = new_keywords

        backup = write_keyword_file(lang, data)

        backups[lang] = backup

        changed[lang] = {
            "old_keywords": old_keywords,
            "new_keywords": new_keywords,
            "count": len(new_keywords),
        }

    append_change_log(
        "save_taxonomy",
        "taxonomy",
        {
            "category": category,
            "subcategory": subcategory,
            "changed": changed,
            "backups": backups,
        },
    )

    return {
        "category": category,
        "subcategory": subcategory,
        "changed": changed,
        "backups": backups,
    }


def delete_taxonomy_entry(payload):
    category = clean_text(payload.get("category"))
    subcategory = clean_text(payload.get("subcategory"))

    if not category or not subcategory:
        raise ValueError("Category and subcategory are required.")

    deleted_keywords = {}
    backups = {}

    for lang in ["ar", "en", "fr"]:
        data = read_keyword_file(lang)

        old_keywords = (
            data.get("incident_keywords", {})
            .get(category, {})
            .get(subcategory, [])
        )

        if category in data["incident_keywords"] and subcategory in data["incident_keywords"][category]:
            del data["incident_keywords"][category][subcategory]

            if not data["incident_keywords"][category]:
                del data["incident_keywords"][category]

            backup = write_keyword_file(lang, data)
            backups[lang] = backup

        deleted_keywords[lang] = old_keywords

    if not any(deleted_keywords.values()):
        raise ValueError("Taxonomy entry was not found.")

    delete_record = {
        "id": f"deleted_taxonomy_{now_file_str()}",
        "deleted_at": now_str(),
        "category": category,
        "subcategory": subcategory,
        "keywords": deleted_keywords,
        "backups": backups,
        "restored": False,
    }

    all_path = all_deleted_taxonomy_path()
    all_deleted = read_json(all_path, [])
    all_deleted.append(delete_record)
    atomic_write_json(all_path, all_deleted)

    for lang in ["ar", "en", "fr"]:
        lang_path = keyword_delete_file_path(lang)
        lang_deleted = read_json(lang_path, [])
        lang_deleted.append({
            "id": delete_record["id"],
            "deleted_at": delete_record["deleted_at"],
            "category": category,
            "subcategory": subcategory,
            "keywords": deleted_keywords.get(lang, []),
            "restored": False,
        })
        atomic_write_json(lang_path, lang_deleted)

    append_change_log("delete_taxonomy", "taxonomy", delete_record)

    return delete_record


def restore_taxonomy_record(restore_id):
    all_path = all_deleted_taxonomy_path()
    deleted = read_json(all_path, [])

    record = None

    for item in deleted:
        if item.get("id") == restore_id:
            record = item
            break

    if not record:
        raise ValueError("Deleted taxonomy record not found.")

    if record.get("restored"):
        raise ValueError("This taxonomy entry has already been restored.")

    category = record.get("category")
    subcategory = record.get("subcategory")
    keywords_by_lang = record.get("keywords") or {}

    backups = {}
    restored = {}

    for lang in ["ar", "en", "fr"]:
        data = read_keyword_file(lang)

        if category not in data["incident_keywords"]:
            data["incident_keywords"][category] = {}

        current_keywords = data["incident_keywords"][category].get(subcategory, [])
        restored_keywords = split_keywords(keywords_by_lang.get(lang, []))
        merged = split_keywords(current_keywords + restored_keywords)

        data["incident_keywords"][category][subcategory] = merged

        backup = write_keyword_file(lang, data)

        backups[lang] = backup
        restored[lang] = merged

    for item in deleted:
        if item.get("id") == restore_id:
            item["restored"] = True
            item["restored_at"] = now_str()

    atomic_write_json(all_path, deleted)

    for lang in ["ar", "en", "fr"]:
        lang_path = keyword_delete_file_path(lang)
        lang_deleted = read_json(lang_path, [])

        for item in lang_deleted:
            if item.get("id") == restore_id:
                item["restored"] = True
                item["restored_at"] = now_str()

        atomic_write_json(lang_path, lang_deleted)

    restore_record = {
        "id": f"restored_taxonomy_{now_file_str()}",
        "restore_source_id": restore_id,
        "restored_at": now_str(),
        "category": category,
        "subcategory": subcategory,
        "restored_keywords": restored,
        "backups": backups,
    }

    all_restore_path = all_restored_taxonomy_path()
    all_restored = read_json(all_restore_path, [])
    all_restored.append(restore_record)
    atomic_write_json(all_restore_path, all_restored)

    for lang in ["ar", "en", "fr"]:
        lang_restore_path = keyword_restore_file_path(lang)
        lang_restored = read_json(lang_restore_path, [])
        lang_restored.append({
            "id": restore_record["id"],
            "restore_source_id": restore_id,
            "restored_at": restore_record["restored_at"],
            "category": category,
            "subcategory": subcategory,
            "keywords": restored.get(lang, []),
        })
        atomic_write_json(lang_restore_path, lang_restored)

    append_change_log("restore_taxonomy", "taxonomy", restore_record)

    return restore_record


# ==========================================================
# SUMMARY
# ==========================================================

def build_summary():
    taxonomy_rows = build_taxonomy_rows("en")
    files = list_geojson_files()

    total_locations = 0
    admin_levels = set()

    for f in files:
        try:
            rows = get_location_rows(f["filename"], "en")
            total_locations += len(rows)
            admin_levels.add(f["type"])
        except Exception:
            continue

    categories = set(row["category"] for row in taxonomy_rows)
    subcategories = set(row["subcategory"] for row in taxonomy_rows)

    deleted_locations = [
        item for item in read_json(all_deleted_locations_path(), [])
        if not item.get("restored")
    ]

    deleted_taxonomy = [
        item for item in read_json(all_deleted_taxonomy_path(), [])
        if not item.get("restored")
    ]

    return {
        "total_categories": len(categories),
        "total_subcategories": len(subcategories),
        "total_locations": total_locations,
        "total_admin_levels": len(admin_levels),
        "deleted_locations": len(deleted_locations),
        "deleted_taxonomy": len(deleted_taxonomy),
        "geojson_files": len(files),
        "admin_work_dir": ADMIN_WORK_DIR,
    }


# ==========================================================
# ROUTES
# ==========================================================

@admin_bp.route("/admin/summary", methods=["GET"])
def admin_summary():
    init_admin_dirs()

    try:
        return jsonify({
            "success": True,
            "summary": build_summary(),
        })

    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e),
        }), 500


@admin_bp.route("/admin/geojson-files", methods=["GET"])
def admin_geojson_files():
    init_admin_dirs()

    return jsonify({
        "success": True,
        "files": list_geojson_files(),
    })


@admin_bp.route("/admin/locations", methods=["GET"])
def admin_locations():
    init_admin_dirs()

    try:
        lang = request.args.get("lang", "en")
        filename = request.args.get("file") or ""
        page = request.args.get("page", 1)
        page_size = request.args.get("page_size", DEFAULT_PAGE_SIZE)
        q = clean_text(request.args.get("q"))

        files = list_geojson_files()

        if not filename:
            filename = files[0]["filename"] if files else ""

        if not filename:
            return jsonify({
                "success": True,
                "rows": [],
                "pagination": {
                    "page": 1,
                    "page_size": safe_int(page_size, DEFAULT_PAGE_SIZE),
                    "total": 0,
                    "pages": 1,
                },
                "selected_file": "",
            })

        rows = get_location_rows(filename, lang)

        if q:
            q_norm = normalize_key(q)

            rows = [
                row for row in rows
                if q_norm in normalize_key(row.get("name"))
                or q_norm in normalize_key(row.get("names", {}).get("ar"))
                or q_norm in normalize_key(row.get("names", {}).get("en"))
                or q_norm in normalize_key(row.get("names", {}).get("fr"))
            ]

        paged = paginate(rows, page, page_size)

        return jsonify({
            "success": True,
            "rows": paged["items"],
            "pagination": {
                "page": paged["page"],
                "page_size": paged["page_size"],
                "total": paged["total"],
                "pages": paged["pages"],
            },
            "selected_file": filename,
            "lang": lang,
        })

    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e),
        }), 500


@admin_bp.route("/admin/locations", methods=["POST"])
def admin_save_location():
    init_admin_dirs()

    try:
        payload = request.get_json(force=True, silent=True) or {}
        result = save_location_to_files(payload)

        return jsonify({
            "success": True,
            "message": "Location saved successfully.",
            "result": result,
        })

    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e),
        }), 400


@admin_bp.route("/admin/locations", methods=["DELETE"])
def admin_delete_location():
    init_admin_dirs()

    try:
        payload = request.get_json(force=True, silent=True) or {}
        result = delete_location_from_files(payload)

        return jsonify({
            "success": True,
            "message": "Location deleted and saved to restore log.",
            "result": result,
        })

    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e),
        }), 400


@admin_bp.route("/admin/locations/deleted", methods=["GET"])
def admin_deleted_locations():
    init_admin_dirs()

    items = read_json(all_deleted_locations_path(), [])
    active_only = request.args.get("active_only", "true").lower() == "true"

    if active_only:
        items = [item for item in items if not item.get("restored")]

    return jsonify({
        "success": True,
        "items": items,
    })


@admin_bp.route("/admin/locations/restore", methods=["POST"])
def admin_restore_location():
    init_admin_dirs()

    try:
        payload = request.get_json(force=True, silent=True) or {}
        restore_id = clean_text(payload.get("id"))

        if not restore_id:
            raise ValueError("Restore id is required.")

        result = restore_location_record(restore_id)

        return jsonify({
            "success": True,
            "message": "Location restored successfully.",
            "result": result,
        })

    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e),
        }), 400


@admin_bp.route("/admin/taxonomy", methods=["GET"])
def admin_taxonomy():
    init_admin_dirs()

    try:
        lang = request.args.get("lang", "en")
        page = request.args.get("page", 1)
        page_size = request.args.get("page_size", DEFAULT_PAGE_SIZE)
        q = clean_text(request.args.get("q"))

        rows = build_taxonomy_rows(lang)

        if q:
            q_norm = normalize_key(q)

            rows = [
                row for row in rows
                if q_norm in normalize_key(row.get("category"))
                or q_norm in normalize_key(row.get("subcategory"))
                or any(
                    q_norm in normalize_key(keyword)
                    for keyword in row.get("keywords", {}).get(lang, [])
                )
            ]

        paged = paginate(rows, page, page_size)

        return jsonify({
            "success": True,
            "rows": paged["items"],
            "pagination": {
                "page": paged["page"],
                "page_size": paged["page_size"],
                "total": paged["total"],
                "pages": paged["pages"],
            },
            "lang": lang,
        })

    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e),
        }), 500


@admin_bp.route("/admin/taxonomy", methods=["POST"])
def admin_save_taxonomy():
    init_admin_dirs()

    try:
        payload = request.get_json(force=True, silent=True) or {}
        result = save_taxonomy_entry(payload)

        return jsonify({
            "success": True,
            "message": "Taxonomy entry saved successfully.",
            "result": result,
        })

    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e),
        }), 400


@admin_bp.route("/admin/taxonomy", methods=["DELETE"])
def admin_delete_taxonomy():
    init_admin_dirs()

    try:
        payload = request.get_json(force=True, silent=True) or {}
        result = delete_taxonomy_entry(payload)

        return jsonify({
            "success": True,
            "message": "Taxonomy entry deleted and saved to restore log.",
            "result": result,
        })

    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e),
        }), 400


@admin_bp.route("/admin/taxonomy/deleted", methods=["GET"])
def admin_deleted_taxonomy():
    init_admin_dirs()

    items = read_json(all_deleted_taxonomy_path(), [])
    active_only = request.args.get("active_only", "true").lower() == "true"

    if active_only:
        items = [item for item in items if not item.get("restored")]

    return jsonify({
        "success": True,
        "items": items,
    })


@admin_bp.route("/admin/taxonomy/restore", methods=["POST"])
def admin_restore_taxonomy():
    init_admin_dirs()

    try:
        payload = request.get_json(force=True, silent=True) or {}
        restore_id = clean_text(payload.get("id"))

        if not restore_id:
            raise ValueError("Restore id is required.")

        result = restore_taxonomy_record(restore_id)

        return jsonify({
            "success": True,
            "message": "Taxonomy entry restored successfully.",
            "result": result,
        })

    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e),
        }), 400


@admin_bp.route("/admin/change-log", methods=["GET"])
def admin_change_log():
    init_admin_dirs()

    log = read_json(change_log_path(), [])

    return jsonify({
        "success": True,
        "items": list(reversed(log[-100:])),
    })
