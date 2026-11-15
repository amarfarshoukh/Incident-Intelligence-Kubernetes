from flask import Blueprint, jsonify, request
import os
import json
import re
from datetime import datetime
from copy import deepcopy


notifications_bp = Blueprint("notifications", __name__)

PROJECT_ROOT = r"/app/data/Incident_Project"

ADMIN_WORK_DIR = os.path.join(PROJECT_ROOT, "admin_work")

LOGS_DIR = os.path.join(ADMIN_WORK_DIR, "logs")

ADMIN_CHANGE_LOG_PATH = os.path.join(
    LOGS_DIR,
    "admin_change_log.json"
)

NOTIFICATION_EVENTS_PATH = os.path.join(
    LOGS_DIR,
    "notifications_events.json"
)

NOTIFICATION_READ_PATH = os.path.join(
    LOGS_DIR,
    "notifications_read.json"
)


# ==========================================================
# BASIC HELPERS
# ==========================================================

def ensure_dir(path):
    os.makedirs(path, exist_ok=True)


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def now_file_str():
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def clean_text(value):
    if value is None:
        return ""

    value = str(value).strip()

    if value.lower() in ["", "none", "null", "nan"]:
        return ""

    return re.sub(r"\s+", " ", value).strip()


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
        json.dump(
            data,
            f,
            ensure_ascii=False,
            indent=2
        )

    os.replace(temp_path, path)


def init_notification_files():
    ensure_dir(LOGS_DIR)

    if not os.path.exists(ADMIN_CHANGE_LOG_PATH):
        atomic_write_json(
            ADMIN_CHANGE_LOG_PATH,
            []
        )

    if not os.path.exists(NOTIFICATION_EVENTS_PATH):
        atomic_write_json(
            NOTIFICATION_EVENTS_PATH,
            []
        )

    if not os.path.exists(NOTIFICATION_READ_PATH):
        atomic_write_json(
            NOTIFICATION_READ_PATH,
            {
                "read_ids": [],
                "updated_at": now_str()
            }
        )


def load_read_ids():
    init_notification_files()

    data = read_json(
        NOTIFICATION_READ_PATH,
        {
            "read_ids": []
        }
    )

    return set(data.get("read_ids", []))


def save_read_ids(read_ids):
    init_notification_files()

    atomic_write_json(
        NOTIFICATION_READ_PATH,
        {
            "read_ids": sorted(list(read_ids)),
            "updated_at": now_str()
        }
    )


def notification_time_key(item):
    value = (
        item.get("created_at")
        or item.get("deleted_at")
        or item.get("restored_at")
        or ""
    )

    try:
        return datetime.strptime(
            value,
            "%Y-%m-%d %H:%M:%S"
        )

    except Exception:
        return datetime.min


def get_optional_current_user():
    """
    Optional auth:
    - If no token exists, normal notifications still work.
    - If token belongs to Level 1, add user approval notifications.
    """
    try:
        from routes.auth import get_current_user

        return get_current_user()

    except Exception:
        return None


# ==========================================================
# PUBLIC FUNCTION USED BY OTHER BACKENDS
# ==========================================================

def create_notification(
    kind,
    title,
    message,
    level="info",
    source="system",
    metadata=None
):
    init_notification_files()

    events = read_json(
        NOTIFICATION_EVENTS_PATH,
        []
    )

    event = {
        "id": f"event_{now_file_str()}_{len(events) + 1}",
        "created_at": now_str(),
        "kind": clean_text(kind),
        "title": clean_text(title),
        "message": clean_text(message),
        "level": clean_text(level) or "info",
        "source": clean_text(source) or "system",
        "metadata": metadata or {}
    }

    events.append(event)
    events = events[-500:]

    atomic_write_json(
        NOTIFICATION_EVENTS_PATH,
        events
    )

    return event


# ==========================================================
# ADMIN CHANGE LOG → NOTIFICATIONS
# ==========================================================

def format_admin_notification(log_item):
    action = clean_text(log_item.get("action"))
    details = log_item.get("details") or {}

    created_at = clean_text(log_item.get("created_at")) or now_str()
    log_id = clean_text(log_item.get("id")) or f"admin_{created_at}_{action}"

    title = "Admin activity"
    message = "Configuration was updated."
    level = "info"
    icon = "settings"

    if action == "save_location":
        names = details.get("names") or {}

        location_name = (
            names.get("ar")
            or names.get("en")
            or names.get("fr")
            or details.get("filename")
            or "location"
        )

        title = "Location saved"
        message = f"{location_name} was added or edited."
        level = "success"
        icon = "map-pin"

    elif action == "delete_location":
        names = details.get("names") or {}

        location_name = (
            names.get("ar")
            or names.get("en")
            or names.get("fr")
            or details.get("filename")
            or "location"
        )

        title = "Location deleted"
        message = f"{location_name} was moved to the restore log."
        level = "warning"
        icon = "trash"

    elif action == "restore_location":
        filename = details.get("filename") or "location file"

        title = "Location restored"
        message = f"A deleted location was restored into {filename}."
        level = "success"
        icon = "restore"

    elif action == "save_taxonomy":
        category = details.get("category") or ""
        subcategory = details.get("subcategory") or ""

        title = "Taxonomy saved"
        message = f"{category}.{subcategory} was added or edited."
        level = "success"
        icon = "tag"

    elif action == "delete_taxonomy":
        category = details.get("category") or ""
        subcategory = details.get("subcategory") or ""

        title = "Taxonomy deleted"
        message = f"{category}.{subcategory} was moved to the restore log."
        level = "warning"
        icon = "trash"

    elif action == "restore_taxonomy":
        category = details.get("category") or ""
        subcategory = details.get("subcategory") or ""

        title = "Taxonomy restored"
        message = f"{category}.{subcategory} was restored."
        level = "success"
        icon = "restore"

    else:
        title = action.replace("_", " ").title() if action else "Admin activity"
        message = "An admin configuration change was recorded."

    return {
        "id": f"admin:{log_id}",
        "created_at": created_at,
        "kind": action,
        "title": title,
        "message": message,
        "level": level,
        "source": "admin",
        "icon": icon,
        "action": None,
        "metadata": details,
    }


def build_admin_notifications():
    init_notification_files()

    logs = read_json(
        ADMIN_CHANGE_LOG_PATH,
        []
    )

    notifications = []

    for item in logs[-100:]:
        notifications.append(
            format_admin_notification(item)
        )

    return notifications


def build_event_notifications():
    init_notification_files()

    events = read_json(
        NOTIFICATION_EVENTS_PATH,
        []
    )

    notifications = []

    for event in events[-100:]:
        notifications.append({
            "id": f"event:{event.get('id')}",
            "created_at": event.get("created_at") or now_str(),
            "kind": event.get("kind") or "event",
            "title": event.get("title") or "System event",
            "message": event.get("message") or "",
            "level": event.get("level") or "info",
            "source": event.get("source") or "system",
            "icon": event.get("metadata", {}).get("icon") or "bell",
            "action": event.get("metadata", {}).get("action"),
            "metadata": event.get("metadata") or {},
        })

    return notifications


# ==========================================================
# LEVEL 1 USER MANAGEMENT NOTIFICATIONS
# ==========================================================

def build_level1_user_notifications(user):
    """
    Notifications based on current logged-in user:
    - Level 1 sees pending user approvals, password resets, and Level 3 download requests.
    - Level 3 sees whether their own download request was approved or denied, including the exact filename.
    """

    if not user:
        return []

    notifications = []

    try:
        from routes.auth import (
            AppUser,
            PasswordResetRequest,
            DownloadAuthorizationRequest,
        )

        # ==========================================================
        # LEVEL 1: pending account approvals, password resets,
        # and Level 3 download authorization requests
        # ==========================================================

        if getattr(user, "privilege_level", None) == 1:
            pending_users = (
                AppUser.query
                .filter_by(is_approved=False, is_active=True)
                .order_by(AppUser.created_at.desc())
                .limit(20)
                .all()
            )

            for item in pending_users:
                created_at = (
                    item.created_at.strftime("%Y-%m-%d %H:%M:%S")
                    if item.created_at
                    else now_str()
                )

                notifications.append({
                    "id": f"user-approval:{item.id}",
                    "created_at": created_at,
                    "kind": "pending_user_approval",
                    "title": "New account request",
                    "message": f"{item.name} requested access as {item.profession}.",
                    "level": "warning",
                    "source": "user_management",
                    "icon": "user-plus",
                    "action": "open_user_management",
                    "metadata": {
                        "user_id": item.id,
                        "name": item.name,
                        "email": item.email,
                        "profession": item.profession,
                    },
                })

            pending_resets = (
                PasswordResetRequest.query
                .filter_by(status="pending")
                .order_by(PasswordResetRequest.requested_at.desc())
                .limit(20)
                .all()
            )

            for item in pending_resets:
                created_at = (
                    item.requested_at.strftime("%Y-%m-%d %H:%M:%S")
                    if item.requested_at
                    else now_str()
                )

                notifications.append({
                    "id": f"password-reset:{item.id}",
                    "created_at": created_at,
                    "kind": "password_reset_request",
                    "title": "Password reset request",
                    "message": f"{item.email} requested password reset.",
                    "level": "warning",
                    "source": "user_management",
                    "icon": "key",
                    "action": "open_user_management",
                    "metadata": {
                        "reset_request_id": item.id,
                        "user_id": item.user_id,
                        "email": item.email,
                    },
                })

            pending_downloads = (
                DownloadAuthorizationRequest.query
                .filter_by(status="pending")
                .order_by(DownloadAuthorizationRequest.requested_at.desc())
                .limit(20)
                .all()
            )

            for item in pending_downloads:
                created_at = (
                    item.requested_at.strftime("%Y-%m-%d %H:%M:%S")
                    if item.requested_at
                    else now_str()
                )

                filename = item.filename or "Unnamed export"

                notifications.append({
                    "id": f"download-authorization:{item.id}",
                    "created_at": created_at,
                    "kind": "download_authorization_request",
                    "title": "Download authorization request",
                    "message": (
                        f"{item.user_name} requested authorization for "
                        f"{item.export_type.upper()} file: {filename}."
                    ),
                    "level": "warning",
                    "source": "user_management",
                    "icon": "download",
                    "action": "open_user_management",
                    "metadata": {
                        "download_request_id": item.id,
                        "user_id": item.user_id,
                        "user_name": item.user_name,
                        "user_email": item.user_email,
                        "export_type": item.export_type,
                        "data_mode": item.data_mode,
                        "filename": filename,
                    },
                })

        # ==========================================================
        # LEVEL 3: own approved / denied download decisions
        # ==========================================================

        if getattr(user, "privilege_level", None) == 3:
            resolved_downloads = (
                DownloadAuthorizationRequest.query
                .filter(
                    DownloadAuthorizationRequest.user_id == user.id,
                    DownloadAuthorizationRequest.status.in_(["approved", "denied"]),
                )
                .order_by(DownloadAuthorizationRequest.resolved_at.desc())
                .limit(20)
                .all()
            )

            for item in resolved_downloads:
                created_at = (
                    item.resolved_at.strftime("%Y-%m-%d %H:%M:%S")
                    if item.resolved_at
                    else now_str()
                )

                filename = item.filename or "Unnamed export"
                approved = item.status == "approved"

                if approved:
                    title = "Download request approved"
                    message = (
                        f"Approved file: {filename}. "
                        f"Open Analytics and retry the same download once."
                    )
                    level = "success"
                    action = "retry_download"
                else:
                    title = "Download request denied"
                    message = (
                        f"Denied file: {filename}. "
                        f"Level 1 did not authorize this export."
                    )
                    level = "error"
                    action = None

                notifications.append({
                    "id": f"download-decision:{item.id}:{item.status}",
                    "created_at": created_at,
                    "kind": "download_authorization_decision",
                    "title": title,
                    "message": message,
                    "level": level,
                    "source": "user_management",
                    "icon": "download",
                    "action": action,
                    "metadata": {
                        "download_request_id": item.id,
                        "export_type": item.export_type,
                        "data_mode": item.data_mode,
                        "filename": filename,
                        "status": item.status,
                    },
                })

    except Exception:
        pass

    return notifications

def build_all_notifications(limit=20):
    read_ids = load_read_ids()
    user = get_optional_current_user()

    notifications = []

    notifications.extend(
        build_admin_notifications()
    )

    notifications.extend(
        build_event_notifications()
    )

    notifications.extend(
        build_level1_user_notifications(user)
    )

    unique = {}

    for item in notifications:
        item_id = item.get("id")

        if not item_id:
            continue

        unique[item_id] = item

    notifications = list(unique.values())

    notifications.sort(
        key=notification_time_key,
        reverse=True
    )

    for item in notifications:
        item["read"] = item["id"] in read_ids

    unread_count = sum(
        1 for item in notifications
        if not item.get("read")
    )

    return {
        "items": notifications[:limit],
        "unread_count": unread_count,
        "total": len(notifications)
    }


# ==========================================================
# ROUTES
# ==========================================================

@notifications_bp.route("/notifications", methods=["GET"])
def get_notifications():
    init_notification_files()

    limit = request.args.get("limit", 20)

    try:
        limit = int(limit)

    except Exception:
        limit = 20

    limit = max(
        1,
        min(limit, 50)
    )

    data = build_all_notifications(limit=limit)

    return jsonify({
        "success": True,
        "items": data["items"],
        "unread_count": data["unread_count"],
        "total": data["total"],
    })


@notifications_bp.route("/notifications/read-all", methods=["POST"])
def mark_all_notifications_read():
    init_notification_files()

    data = build_all_notifications(limit=500)
    read_ids = load_read_ids()

    for item in data["items"]:
        read_ids.add(
            item["id"]
        )

    save_read_ids(read_ids)

    return jsonify({
        "success": True,
        "message": "All notifications marked as read.",
        "unread_count": 0,
    })


@notifications_bp.route("/notifications/read/<path:notification_id>", methods=["POST"])
def mark_single_notification_read(notification_id):
    init_notification_files()

    notification_id = clean_text(notification_id)

    if not notification_id:
        return jsonify({
            "success": False,
            "error": "Notification id is required."
        }), 400

    read_ids = load_read_ids()
    read_ids.add(notification_id)
    save_read_ids(read_ids)

    return jsonify({
        "success": True,
        "message": "Notification marked as read.",
    })


@notifications_bp.route("/notifications/create", methods=["POST"])
def create_notification_from_request():
    body = request.get_json(force=True, silent=True) or {}

    event = create_notification(
        kind=body.get("kind") or "manual",
        title=body.get("title") or "Notification",
        message=body.get("message") or "",
        level=body.get("level") or "info",
        source=body.get("source") or "frontend",
        metadata=body.get("metadata") or {},
    )

    return jsonify({
        "success": True,
        "event": event,
    })