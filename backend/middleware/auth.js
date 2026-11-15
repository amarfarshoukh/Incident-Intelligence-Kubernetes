const crypto = require("node:crypto");
const db = require("../db");

async function currentUser(req) {
  // Only the hash of the random login token is stored in PostgreSQL.
  const token = (req.get("Authorization") || "")
    .replace(/^Bearer /i, "")
    .trim();
  if (!token) return null;
  const hash = crypto.createHash("sha256").update(token).digest("hex");
  const result = await db.query(
    `SELECT u.id,u.name,u.email,u.profession,u.privilege_level,u.can_access_admin,
    u.is_active,u.is_approved FROM app_sessions s JOIN app_users u ON u.id=s.user_id
    WHERE s.token_hash=$1 AND s.revoked_at IS NULL AND s.expires_at>NOW()
      AND u.is_active=TRUE AND u.is_approved=TRUE`,
    [hash],
  );
  return result.rows[0] || null;
}

async function requireAuth(req, res, next) {
  // The React route guard is for navigation; this check protects the API itself.
  try {
    req.user = await currentUser(req);
    if (!req.user)
      return res.status(401).json({ success: false, error: "Please sign in." });
    next();
  } catch (error) {
    next(error);
  }
}

module.exports = { currentUser, requireAuth };
