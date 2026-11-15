from flask import Blueprint, jsonify, request
from config import db

from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from datetime import datetime, timedelta
import secrets
import hashlib
import re
import json
from sqlalchemy import text

auth_bp = Blueprint("auth", __name__)

SESSION_HOURS = 12
MAX_FAILED_ATTEMPTS = 5
LOCK_MINUTES = 10

_AUTH_TABLES_READY = False


# ==========================================================
# MODELS
# ==========================================================

class AppUser(db.Model):
    __tablename__ = "app_users"

    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    profession = db.Column(db.String(255), nullable=False)

    password_hash = db.Column(db.String(255), nullable=False)

    privilege_level = db.Column(db.Integer, nullable=False, default=3)
    can_access_admin = db.Column(db.Boolean, nullable=False, default=False)

    is_active = db.Column(db.Boolean, nullable=False, default=True)
    is_approved = db.Column(db.Boolean, nullable=False, default=False)

    must_change_password = db.Column(db.Boolean, nullable=False, default=False)

    failed_attempts = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime, nullable=True)

    created_by_user_id = db.Column(db.Integer, nullable=True)
    updated_by_user_id = db.Column(db.Integer, nullable=True)
    approved_by_user_id = db.Column(db.Integer, nullable=True)
    admin_authorized_by_user_id = db.Column(db.Integer, nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    approved_at = db.Column(db.DateTime, nullable=True)
    last_login_at = db.Column(db.DateTime, nullable=True)


class AppSession(db.Model):
    __tablename__ = "app_sessions"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(db.Integer, nullable=False, index=True)
    token_hash = db.Column(db.String(128), unique=True, nullable=False, index=True)

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    revoked_at = db.Column(db.DateTime, nullable=True)

    user_agent = db.Column(db.Text, nullable=True)
    ip_address = db.Column(db.String(80), nullable=True)


class PasswordResetRequest(db.Model):
    __tablename__ = "password_reset_requests"

    id = db.Column(db.Integer, primary_key=True)

    email = db.Column(db.String(255), nullable=False, index=True)
    user_id = db.Column(db.Integer, nullable=True)

    status = db.Column(db.String(30), nullable=False, default="pending")
    requested_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    resolved_at = db.Column(db.DateTime, nullable=True)
    resolved_by_user_id = db.Column(db.Integer, nullable=True)

    note = db.Column(db.Text, nullable=True)

class DownloadAuthorizationRequest(db.Model):
    __tablename__ = "download_authorization_requests"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(db.Integer, nullable=False, index=True)
    user_name = db.Column(db.String(150), nullable=False)
    user_email = db.Column(db.String(255), nullable=False)

    export_type = db.Column(db.String(30), nullable=False)
    data_mode = db.Column(db.String(50), nullable=True)
    filename = db.Column(db.String(255), nullable=True)

    filters_hash = db.Column(db.String(128), nullable=False, index=True)
    filters_json = db.Column(db.Text, nullable=True)

    status = db.Column(db.String(30), nullable=False, default="pending")
    requested_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    resolved_at = db.Column(db.DateTime, nullable=True)
    resolved_by_user_id = db.Column(db.Integer, nullable=True)

    used_at = db.Column(db.DateTime, nullable=True)
    note = db.Column(db.Text, nullable=True)
# ==========================================================
# INIT
# ==========================================================

def ensure_auth_tables():
    global _AUTH_TABLES_READY

    if _AUTH_TABLES_READY:
        return

    db.create_all()

    # Lightweight migration for existing app_users table.
    # db.create_all() creates missing tables but does not add new columns
    # to an already existing table, so we safely add them here.
    migration_sql = """
        CREATE TABLE IF NOT EXISTS download_authorization_requests (
        id SERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL,
        user_name VARCHAR(150) NOT NULL,
        user_email VARCHAR(255) NOT NULL,
        export_type VARCHAR(30) NOT NULL,
        data_mode VARCHAR(50),
        filename VARCHAR(255),
        filters_hash VARCHAR(128) NOT NULL,
        filters_json TEXT,
        status VARCHAR(30) NOT NULL DEFAULT 'pending',
        requested_at TIMESTAMP NOT NULL DEFAULT NOW(),
        resolved_at TIMESTAMP,
        resolved_by_user_id INTEGER,
        used_at TIMESTAMP,
        note TEXT
    );

    CREATE INDEX IF NOT EXISTS idx_download_auth_user_id
    ON download_authorization_requests(user_id);

    CREATE INDEX IF NOT EXISTS idx_download_auth_filters_hash
    ON download_authorization_requests(filters_hash);
    ALTER TABLE app_users
    ADD COLUMN IF NOT EXISTS is_approved BOOLEAN NOT NULL DEFAULT TRUE;

    ALTER TABLE app_users
    ADD COLUMN IF NOT EXISTS approved_by_user_id INTEGER;

    ALTER TABLE app_users
    ADD COLUMN IF NOT EXISTS approved_at TIMESTAMP;

    ALTER TABLE app_users
    ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN NOT NULL DEFAULT FALSE;

    ALTER TABLE app_users
    ADD COLUMN IF NOT EXISTS failed_attempts INTEGER NOT NULL DEFAULT 0;

    ALTER TABLE app_users
    ADD COLUMN IF NOT EXISTS locked_until TIMESTAMP;

    ALTER TABLE app_users
    ADD COLUMN IF NOT EXISTS created_by_user_id INTEGER;

    ALTER TABLE app_users
    ADD COLUMN IF NOT EXISTS updated_by_user_id INTEGER;

    ALTER TABLE app_users
    ADD COLUMN IF NOT EXISTS admin_authorized_by_user_id INTEGER;

    ALTER TABLE app_users
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT NOW();

    ALTER TABLE app_users
    ADD COLUMN IF NOT EXISTS last_login_at TIMESTAMP;

    UPDATE app_users
    SET is_approved = TRUE
    WHERE is_approved IS NULL;

    UPDATE app_users
    SET
        can_access_admin = TRUE,
        is_approved = TRUE,
        approved_at = COALESCE(approved_at, NOW())
    WHERE privilege_level = 1;
    """

    try:
        db.session.execute(text(migration_sql))
        db.session.commit()

    except Exception:
        db.session.rollback()
        raise

    _AUTH_TABLES_READY = True
def stable_filters_hash(payload):
    raw = json.dumps(
        payload or {},
        ensure_ascii=False,
        sort_keys=True,
        default=str
    )

    return hashlib.sha256(
        raw.encode("utf-8")
    ).hexdigest()


def serialize_download_request(item):
    return {
        "id": item.id,
        "user_id": item.user_id,
        "user_name": item.user_name,
        "user_email": item.user_email,
        "export_type": item.export_type,
        "data_mode": item.data_mode,
        "filename": item.filename,
        "filters_hash": item.filters_hash,
        "filters": json.loads(item.filters_json or "{}"),
        "status": item.status,
        "requested_at": item.requested_at.strftime("%Y-%m-%d %H:%M:%S") if item.requested_at else None,
        "resolved_at": item.resolved_at.strftime("%Y-%m-%d %H:%M:%S") if item.resolved_at else None,
        "resolved_by_user_id": item.resolved_by_user_id,
        "used_at": item.used_at.strftime("%Y-%m-%d %H:%M:%S") if item.used_at else None,
        "note": item.note,
    }


def create_or_get_download_request(user, export_type, data_mode, filename, payload):
    filters_hash = stable_filters_hash({
        "export_type": export_type,
        "data_mode": data_mode,
        "payload": payload or {},
    })

    existing = (
        DownloadAuthorizationRequest.query
        .filter_by(
            user_id=user.id,
            export_type=export_type,
            data_mode=data_mode,
            filters_hash=filters_hash,
            status="pending"
        )
        .first()
    )

    if existing:
        return existing

    item = DownloadAuthorizationRequest(
        user_id=user.id,
        user_name=user.name,
        user_email=user.email,
        export_type=export_type,
        data_mode=data_mode,
        filename=filename,
        filters_hash=filters_hash,
        filters_json=json.dumps(payload or {}, ensure_ascii=False, default=str),
        status="pending",
        note="Level 3 download authorization request."
    )

    db.session.add(item)
    db.session.commit()

    return item


def find_approved_download_request(user, export_type, data_mode, payload):
    filters_hash = stable_filters_hash({
        "export_type": export_type,
        "data_mode": data_mode,
        "payload": payload or {},
    })

    return (
        DownloadAuthorizationRequest.query
        .filter_by(
            user_id=user.id,
            export_type=export_type,
            data_mode=data_mode,
            filters_hash=filters_hash,
            status="approved"
        )
        .filter(DownloadAuthorizationRequest.used_at.is_(None))
        .order_by(DownloadAuthorizationRequest.resolved_at.desc())
        .first()
    )
@auth_bp.before_app_request
def _before_any_request():
    ensure_auth_tables()


# ==========================================================
# HELPERS
# ==========================================================

def now():
    return datetime.utcnow()


def clean_text(value):
    if value is None:
        return ""

    value = str(value).strip()

    if value.lower() in ["", "none", "null", "nan"]:
        return ""

    return re.sub(r"\s+", " ", value)


def normalize_email(email):
    return clean_text(email).lower()


def valid_email(email):
    return bool(
        re.match(
            r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
            normalize_email(email)
        )
    )


def password_policy_errors(password):
    errors = []
    password = str(password or "")

    if len(password) < 8:
        errors.append("Password must contain at least 8 characters.")

    if not re.search(r"[A-Z]", password):
        errors.append("Password must contain at least one uppercase letter.")

    if not re.search(r"[a-z]", password):
        errors.append("Password must contain at least one lowercase letter.")

    if not re.search(r"\d", password):
        errors.append("Password must contain at least one number.")

    return errors


def hash_token(token):
    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def make_session(user):
    raw_token = secrets.token_urlsafe(48)

    session = AppSession(
        user_id=user.id,
        token_hash=hash_token(raw_token),
        expires_at=now() + timedelta(hours=SESSION_HOURS),
        user_agent=request.headers.get("User-Agent", ""),
        ip_address=request.remote_addr,
    )

    db.session.add(session)
    db.session.commit()

    return raw_token


def serialize_user(user):
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "profession": user.profession,
        "privilege_level": user.privilege_level,
        "level_label": f"Level {user.privilege_level}",
        "can_access_admin": bool(user.can_access_admin or user.privilege_level == 1),
        "is_active": bool(user.is_active),
        "is_approved": bool(user.is_approved),
        "must_change_password": bool(user.must_change_password),
        "created_at": user.created_at.strftime("%Y-%m-%d %H:%M:%S") if user.created_at else None,
        "updated_at": user.updated_at.strftime("%Y-%m-%d %H:%M:%S") if user.updated_at else None,
        "approved_at": user.approved_at.strftime("%Y-%m-%d %H:%M:%S") if user.approved_at else None,
        "last_login_at": user.last_login_at.strftime("%Y-%m-%d %H:%M:%S") if user.last_login_at else None,
    }


def serialize_reset_request(item):
    return {
        "id": item.id,
        "email": item.email,
        "user_id": item.user_id,
        "status": item.status,
        "requested_at": item.requested_at.strftime("%Y-%m-%d %H:%M:%S") if item.requested_at else None,
        "resolved_at": item.resolved_at.strftime("%Y-%m-%d %H:%M:%S") if item.resolved_at else None,
        "resolved_by_user_id": item.resolved_by_user_id,
        "note": item.note,
    }


def get_bearer_token():
    auth_header = request.headers.get("Authorization", "")

    if auth_header.startswith("Bearer "):
        return auth_header.replace("Bearer ", "").strip()

    token = request.headers.get("X-Auth-Token", "")
    return clean_text(token)


def get_current_user():
    ensure_auth_tables()

    token = get_bearer_token()

    if not token:
        return None

    session = AppSession.query.filter_by(
        token_hash=hash_token(token)
    ).first()

    if not session:
        return None

    if session.revoked_at is not None:
        return None

    if session.expires_at < now():
        return None

    user = AppUser.query.get(session.user_id)

    if not user:
        return None

    if not user.is_active:
        return None

    return user


def require_auth(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_user()

        if not user:
            return jsonify({
                "success": False,
                "error": "Authentication required."
            }), 401

        request.current_user = user
        return fn(*args, **kwargs)

    return wrapper


def require_level1(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_user()

        if not user:
            return jsonify({
                "success": False,
                "error": "Authentication required."
            }), 401

        if user.privilege_level != 1:
            return jsonify({
                "success": False,
                "error": "Only Level 1 users can perform this action."
            }), 403

        request.current_user = user
        return fn(*args, **kwargs)

    return wrapper


def user_can_access_admin(user):
    if not user:
        return False

    return bool(
        user.is_active
        and user.is_approved
        and (
            user.privilege_level == 1
            or user.can_access_admin
        )
    )


def require_admin_access(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_user()

        if not user:
            return jsonify({
                "success": False,
                "error": "Authentication required."
            }), 401

        if not user_can_access_admin(user):
            return jsonify({
                "success": False,
                "error": "Admin access requires Level 1 authorization."
            }), 403

        request.current_user = user
        return fn(*args, **kwargs)

    return wrapper


def require_admin_access_for_request():
    if request.method == "OPTIONS":
        return None

    user = get_current_user()

    if not user:
        return jsonify({
            "success": False,
            "error": "Authentication required."
        }), 401

    if not user_can_access_admin(user):
        return jsonify({
            "success": False,
            "error": "Admin access requires Level 1 authorization."
        }), 403

    request.current_user = user
    return None


# ==========================================================
# PUBLIC AUTH ROUTES
# ==========================================================

@auth_bp.route("/auth/status", methods=["GET"])
def auth_status():
    ensure_auth_tables()

    user_count = AppUser.query.count()

    return jsonify({
        "success": True,
        "user_count": user_count,
        "bootstrap_required": user_count == 0,
    })


@auth_bp.route("/auth/bootstrap", methods=["POST"])
def bootstrap_first_level1_user():
    ensure_auth_tables()

    if AppUser.query.count() > 0:
        return jsonify({
            "success": False,
            "error": "Bootstrap is disabled because users already exist."
        }), 403

    body = request.get_json(force=True, silent=True) or {}

    name = clean_text(body.get("name"))
    email = normalize_email(body.get("email"))
    profession = clean_text(body.get("profession"))
    password = str(body.get("password") or "")
    confirm_password = str(body.get("confirm_password") or "")

    if not name or not email or not profession:
        return jsonify({
            "success": False,
            "error": "Name, email, and profession are required."
        }), 400

    if not valid_email(email):
        return jsonify({
            "success": False,
            "error": "Invalid email address."
        }), 400

    if password != confirm_password:
        return jsonify({
            "success": False,
            "error": "Passwords do not match."
        }), 400

    errors = password_policy_errors(password)

    if errors:
        return jsonify({
            "success": False,
            "error": " ".join(errors)
        }), 400

    user = AppUser(
        name=name,
        email=email,
        profession=profession,
        password_hash=generate_password_hash(password),
        privilege_level=1,
        can_access_admin=True,
        is_active=True,
        is_approved=True,
        approved_at=now(),
    )

    db.session.add(user)
    db.session.commit()

    token = make_session(user)

    return jsonify({
        "success": True,
        "message": "First Level 1 user created successfully.",
        "token": token,
        "user": serialize_user(user),
    })


@auth_bp.route("/auth/register", methods=["POST"])
def register():
    ensure_auth_tables()

    body = request.get_json(force=True, silent=True) or {}

    name = clean_text(body.get("name"))
    email = normalize_email(body.get("email"))
    profession = clean_text(body.get("profession"))
    password = str(body.get("password") or "")
    confirm_password = str(body.get("confirm_password") or "")

    if AppUser.query.count() == 0:
        return bootstrap_first_level1_user()

    if not name or not email or not profession:
        return jsonify({
            "success": False,
            "error": "Name, email, and profession are required."
        }), 400

    if not valid_email(email):
        return jsonify({
            "success": False,
            "error": "Invalid email address."
        }), 400

    if AppUser.query.filter_by(email=email).first():
        return jsonify({
            "success": False,
            "error": "A user with this email already exists."
        }), 409

    if password != confirm_password:
        return jsonify({
            "success": False,
            "error": "Passwords do not match."
        }), 400

    errors = password_policy_errors(password)

    if errors:
        return jsonify({
            "success": False,
            "error": " ".join(errors)
        }), 400

    user = AppUser(
        name=name,
        email=email,
        profession=profession,
        password_hash=generate_password_hash(password),
        privilege_level=3,
        can_access_admin=False,
        is_active=True,
        is_approved=False,
    )

    db.session.add(user)
    db.session.commit()

    return jsonify({
        "success": True,
        "message": "Account request submitted. A Level 1 user must approve it before login.",
        "user": serialize_user(user),
    })


@auth_bp.route("/auth/login", methods=["POST"])
def login():
    ensure_auth_tables()

    body = request.get_json(force=True, silent=True) or {}

    email = normalize_email(body.get("email"))
    password = str(body.get("password") or "")

    if not email or not password:
        return jsonify({
            "success": False,
            "error": "Email and password are required."
        }), 400

    user = AppUser.query.filter_by(email=email).first()

    if not user:
        return jsonify({
            "success": False,
            "error": "Invalid email or password."
        }), 401

    if not user.is_active:
        return jsonify({
            "success": False,
            "error": "This account is inactive."
        }), 403

    if not user.is_approved:
        return jsonify({
            "success": False,
            "error": "Your account is waiting for Level 1 approval."
        }), 403

    if user.locked_until and user.locked_until > now():
        return jsonify({
            "success": False,
            "error": "Account temporarily locked. Try again later."
        }), 423

    if not check_password_hash(user.password_hash, password):
        user.failed_attempts += 1

        if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
            user.locked_until = now() + timedelta(minutes=LOCK_MINUTES)

        db.session.commit()

        return jsonify({
            "success": False,
            "error": "Invalid email or password."
        }), 401

    user.failed_attempts = 0
    user.locked_until = None
    user.last_login_at = now()
    db.session.commit()

    token = make_session(user)

    return jsonify({
        "success": True,
        "message": "Login successful.",
        "token": token,
        "user": serialize_user(user),
    })


@auth_bp.route("/auth/me", methods=["GET"])
@require_auth
def me():
    return jsonify({
        "success": True,
        "user": serialize_user(request.current_user),
    })


@auth_bp.route("/auth/logout", methods=["POST"])
def logout():
    token = get_bearer_token()

    if token:
        session = AppSession.query.filter_by(
            token_hash=hash_token(token)
        ).first()

        if session:
            session.revoked_at = now()
            db.session.commit()

    return jsonify({
        "success": True,
        "message": "Logged out."
    })


@auth_bp.route("/auth/forgot-password", methods=["POST"])
def forgot_password():
    ensure_auth_tables()

    body = request.get_json(force=True, silent=True) or {}
    email = normalize_email(body.get("email"))

    if not email:
        return jsonify({
            "success": False,
            "error": "Please enter your email first."
        }), 400

    user = AppUser.query.filter_by(email=email).first()

    # Do not create unlimited duplicate pending requests for the same email.
    # This also fixes the case where the user was deleted and recreated with
    # the same email: the old pending request is updated to the current user id.
    existing_pending = (
        PasswordResetRequest.query
        .filter_by(email=email, status="pending")
        .order_by(PasswordResetRequest.requested_at.desc())
        .first()
    )

    if existing_pending:
        existing_pending.user_id = user.id if user else existing_pending.user_id
        existing_pending.requested_at = now()
        existing_pending.note = "Password reset requested again from login page."
        db.session.commit()

        return jsonify({
            "success": True,
            "message": "Password reset request already exists and was refreshed. A Level 1 user can reset or clear it from user management.",
            "request": serialize_reset_request(existing_pending),
        })

    reset_request = PasswordResetRequest(
        email=email,
        user_id=user.id if user else None,
        status="pending",
        note="Password reset requested from login page."
    )

    db.session.add(reset_request)
    db.session.commit()

    return jsonify({
        "success": True,
        "message": "Password reset request sent. A Level 1 user can reset your password from user management.",
        "request": serialize_reset_request(reset_request),
    })


@auth_bp.route("/auth/change-password", methods=["POST"])
@require_auth
def change_password():
    user = request.current_user
    body = request.get_json(force=True, silent=True) or {}

    old_password = str(body.get("old_password") or "")
    new_password = str(body.get("new_password") or "")
    confirm_password = str(body.get("confirm_password") or "")

    if not check_password_hash(user.password_hash, old_password):
        return jsonify({
            "success": False,
            "error": "Old password is incorrect."
        }), 400

    if new_password != confirm_password:
        return jsonify({
            "success": False,
            "error": "Passwords do not match."
        }), 400

    errors = password_policy_errors(new_password)

    if errors:
        return jsonify({
            "success": False,
            "error": " ".join(errors)
        }), 400

    user.password_hash = generate_password_hash(new_password)
    user.must_change_password = False
    user.updated_at = now()

    db.session.commit()

    return jsonify({
        "success": True,
        "message": "Password changed successfully."
    })


# ==========================================================
# LEVEL 1 USER MANAGEMENT
# ==========================================================

@auth_bp.route("/auth/users", methods=["GET"])
@require_level1
def list_users():
    users = AppUser.query.order_by(
        AppUser.is_approved.asc(),
        AppUser.privilege_level.asc(),
        AppUser.created_at.desc()
    ).all()

    return jsonify({
        "success": True,
        "users": [serialize_user(user) for user in users],
    })


@auth_bp.route("/auth/users", methods=["POST"])
@require_level1
def create_user():
    current = request.current_user
    body = request.get_json(force=True, silent=True) or {}

    name = clean_text(body.get("name"))
    email = normalize_email(body.get("email"))
    profession = clean_text(body.get("profession"))
    password = str(body.get("password") or "")
    confirm_password = str(body.get("confirm_password") or "")
    privilege_level = int(body.get("privilege_level") or 3)
    can_access_admin = bool(body.get("can_access_admin", False))

    if privilege_level not in [1, 2, 3]:
        return jsonify({
            "success": False,
            "error": "Privilege level must be 1, 2, or 3."
        }), 400

    if not name or not email or not profession:
        return jsonify({
            "success": False,
            "error": "Name, email, and profession are required."
        }), 400

    if not valid_email(email):
        return jsonify({
            "success": False,
            "error": "Invalid email address."
        }), 400

    if AppUser.query.filter_by(email=email).first():
        return jsonify({
            "success": False,
            "error": "A user with this email already exists."
        }), 409

    if password != confirm_password:
        return jsonify({
            "success": False,
            "error": "Passwords do not match."
        }), 400

    errors = password_policy_errors(password)

    if errors:
        return jsonify({
            "success": False,
            "error": " ".join(errors)
        }), 400

    user = AppUser(
        name=name,
        email=email,
        profession=profession,
        password_hash=generate_password_hash(password),
        privilege_level=privilege_level,
        can_access_admin=(can_access_admin or privilege_level == 1),
        is_active=True,
        is_approved=True,
        approved_by_user_id=current.id,
        approved_at=now(),
        created_by_user_id=current.id,
        admin_authorized_by_user_id=current.id if can_access_admin or privilege_level == 1 else None,
    )

    db.session.add(user)
    db.session.commit()

    return jsonify({
        "success": True,
        "message": "User created successfully.",
        "user": serialize_user(user),
    })


@auth_bp.route("/auth/users/<int:user_id>", methods=["PATCH"])
@require_level1
def update_user(user_id):
    current = request.current_user
    body = request.get_json(force=True, silent=True) or {}

    user = AppUser.query.get(user_id)

    if not user:
        return jsonify({
            "success": False,
            "error": "User not found."
        }), 404

    if "name" in body:
        user.name = clean_text(body.get("name")) or user.name

    if "profession" in body:
        user.profession = clean_text(body.get("profession")) or user.profession

    if "privilege_level" in body:
        level = int(body.get("privilege_level"))

        if level not in [1, 2, 3]:
            return jsonify({
                "success": False,
                "error": "Privilege level must be 1, 2, or 3."
            }), 400

        user.privilege_level = level

        if level == 1:
            user.can_access_admin = True
            user.admin_authorized_by_user_id = current.id

    if "is_active" in body:
        user.is_active = bool(body.get("is_active"))

    user.updated_by_user_id = current.id
    user.updated_at = now()

    db.session.commit()

    return jsonify({
        "success": True,
        "message": "User updated successfully.",
        "user": serialize_user(user),
    })


@auth_bp.route("/auth/users/<int:user_id>", methods=["DELETE"])
@require_level1
def deactivate_user(user_id):
    current = request.current_user

    user = AppUser.query.get(user_id)

    if not user:
        return jsonify({
            "success": False,
            "error": "User not found."
        }), 404

    if user.id == current.id:
        return jsonify({
            "success": False,
            "error": "You cannot deactivate your own account."
        }), 400

    user.is_active = False
    user.updated_by_user_id = current.id
    user.updated_at = now()

    db.session.commit()

    return jsonify({
        "success": True,
        "message": "User deactivated successfully.",
        "user": serialize_user(user),
    })

@auth_bp.route("/auth/users/<int:user_id>/approve", methods=["POST"])
@require_level1
def approve_user(user_id):
    current = request.current_user
    body = request.get_json(force=True, silent=True) or {}

    user = AppUser.query.get(user_id)

    if not user:
        return jsonify({
            "success": False,
            "error": "User not found."
        }), 404

    if not user.is_active:
        return jsonify({
            "success": False,
            "error": "Cannot approve an inactive user."
        }), 400

    privilege_level = int(body.get("privilege_level") or 3)

    if privilege_level not in [1, 2, 3]:
        return jsonify({
            "success": False,
            "error": "Privilege level must be 1, 2, or 3."
        }), 400

    can_access_admin = bool(body.get("can_access_admin", False))

    user.privilege_level = privilege_level
    user.can_access_admin = bool(can_access_admin or privilege_level == 1)
    user.is_approved = True
    user.approved_by_user_id = current.id
    user.approved_at = now()
    user.updated_by_user_id = current.id
    user.updated_at = now()

    if user.can_access_admin:
        user.admin_authorized_by_user_id = current.id
    else:
        user.admin_authorized_by_user_id = None

    db.session.commit()

    return jsonify({
        "success": True,
        "message": "User approved successfully.",
        "user": serialize_user(user),
    })
@auth_bp.route("/auth/users/<int:user_id>/authorize-admin", methods=["POST"])
@require_level1
def authorize_admin(user_id):
    current = request.current_user
    body = request.get_json(force=True, silent=True) or {}

    user = AppUser.query.get(user_id)

    if not user:
        return jsonify({
            "success": False,
            "error": "User not found."
        }), 404

    can_access_admin = bool(body.get("can_access_admin", True))

    user.can_access_admin = can_access_admin
    user.admin_authorized_by_user_id = current.id if can_access_admin else None
    user.updated_by_user_id = current.id
    user.updated_at = now()

    db.session.commit()

    return jsonify({
        "success": True,
        "message": "Admin authorization updated.",
        "user": serialize_user(user),
    })


@auth_bp.route("/auth/users/<int:user_id>/reset-password", methods=["POST"])
@require_level1
def reset_user_password(user_id):
    current = request.current_user
    body = request.get_json(force=True, silent=True) or {}

    user = AppUser.query.get(user_id)

    if not user:
        return jsonify({
            "success": False,
            "error": "User not found."
        }), 404

    new_password = str(body.get("new_password") or "")
    confirm_password = str(body.get("confirm_password") or "")

    if new_password != confirm_password:
        return jsonify({
            "success": False,
            "error": "Passwords do not match."
        }), 400

    errors = password_policy_errors(new_password)

    if errors:
        return jsonify({
            "success": False,
            "error": " ".join(errors)
        }), 400

    user.password_hash = generate_password_hash(new_password)
    user.must_change_password = True
    user.failed_attempts = 0
    user.locked_until = None
    user.updated_by_user_id = current.id
    user.updated_at = now()

    PasswordResetRequest.query.filter_by(
        user_id=user.id,
        status="pending"
    ).update({
        "status": "resolved",
        "resolved_at": now(),
        "resolved_by_user_id": current.id,
        "note": "Password reset by Level 1 user."
    })

    db.session.commit()

    return jsonify({
        "success": True,
        "message": "Password reset successfully.",
        "user": serialize_user(user),
    })


@auth_bp.route("/auth/password-reset-requests", methods=["GET"])
@require_level1
def list_password_reset_requests():
    status = clean_text(request.args.get("status"))

    query = PasswordResetRequest.query

    if status:
        query = query.filter_by(status=status)

    items = (
        query
        .order_by(PasswordResetRequest.requested_at.desc())
        .limit(100)
        .all()
    )

    return jsonify({
        "success": True,
        "items": [serialize_reset_request(item) for item in items],
    })


@auth_bp.route("/auth/password-reset-requests/<int:request_id>/clear", methods=["POST"])
@require_level1
def clear_password_reset_request(request_id):
    current = request.current_user

    item = PasswordResetRequest.query.get(request_id)

    if not item:
        return jsonify({
            "success": False,
            "error": "Password reset request not found."
        }), 404

    if item.status != "pending":
        return jsonify({
            "success": True,
            "message": "Password reset request is already cleared or resolved.",
            "request": serialize_reset_request(item),
        })

    item.status = "cleared"
    item.resolved_at = now()
    item.resolved_by_user_id = current.id
    item.note = "Password reset request cleared by Level 1 user."

    db.session.commit()

    return jsonify({
        "success": True,
        "message": "Password reset request cleared.",
        "request": serialize_reset_request(item),
    })


@auth_bp.route("/auth/password-reset-requests/clear-by-email", methods=["POST"])
@require_level1
def clear_password_reset_requests_by_email():
    current = request.current_user
    body = request.get_json(force=True, silent=True) or {}
    email = normalize_email(body.get("email"))

    if not email:
        return jsonify({
            "success": False,
            "error": "Email is required."
        }), 400

    items = (
        PasswordResetRequest.query
        .filter_by(email=email, status="pending")
        .all()
    )

    for item in items:
        item.status = "cleared"
        item.resolved_at = now()
        item.resolved_by_user_id = current.id
        item.note = "Password reset request cleared by Level 1 user."

    db.session.commit()

    return jsonify({
        "success": True,
        "message": f"Cleared {len(items)} pending password reset request(s).",
        "cleared_count": len(items),
    })
@auth_bp.route("/auth/download-requests", methods=["GET"])
@require_level1
def list_download_requests():
    status = clean_text(request.args.get("status"))

    query = DownloadAuthorizationRequest.query

    if status:
        query = query.filter_by(status=status)

    items = (
        query
        .order_by(DownloadAuthorizationRequest.requested_at.desc())
        .limit(100)
        .all()
    )

    return jsonify({
        "success": True,
        "items": [serialize_download_request(item) for item in items],
    })


@auth_bp.route("/auth/download-requests", methods=["POST"])
@require_auth
def request_download_authorization():
    user = request.current_user
    body = request.get_json(force=True, silent=True) or {}

    export_type = clean_text(body.get("export_type")) or "csv"
    data_mode = clean_text(body.get("data_mode")) or "realdata"
    filename = clean_text(body.get("filename")) or "export"
    payload = body.get("payload") or {}

    if user.privilege_level <= 2:
        return jsonify({
            "success": True,
            "message": "Download allowed for this user level.",
            "allowed": True,
        })

    item = create_or_get_download_request(
        user=user,
        export_type=export_type,
        data_mode=data_mode,
        filename=filename,
        payload=payload,
    )

    return jsonify({
        "success": True,
        "allowed": False,
        "message": "Download request sent to Level 1 for authorization.",
        "request": serialize_download_request(item),
    })


@auth_bp.route("/auth/download-requests/<int:request_id>/decision", methods=["POST"])
@require_level1
def decide_download_request(request_id):
    current = request.current_user
    body = request.get_json(force=True, silent=True) or {}

    decision = clean_text(body.get("decision")).lower()
    note = clean_text(body.get("note"))

    if decision not in ["approved", "denied"]:
        return jsonify({
            "success": False,
            "error": "Decision must be approved or denied."
        }), 400

    item = DownloadAuthorizationRequest.query.get(request_id)

    if not item:
        return jsonify({
            "success": False,
            "error": "Download request not found."
        }), 404

    if item.status != "pending":
        return jsonify({
            "success": False,
            "error": "This request was already resolved."
        }), 400

    item.status = decision
    item.resolved_at = now()
    item.resolved_by_user_id = current.id
    item.note = note or f"Request {decision} by Level 1."

    db.session.commit()

    return jsonify({
        "success": True,
        "message": f"Download request {decision}.",
        "request": serialize_download_request(item),
    })
