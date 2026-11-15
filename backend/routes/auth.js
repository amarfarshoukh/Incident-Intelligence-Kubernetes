const express = require("express");
const crypto = require("node:crypto");
const { promisify } = require("node:util");
const db = require("../db");
const { currentUser, requireAuth } = require("../middleware/auth");
const router = express.Router();
const scrypt = promisify(crypto.scrypt);

function publicUser(user) {
  return {
    id: user.id,
    name: user.name,
    email: user.email,
    profession: user.profession,
    privilege_level: user.privilege_level,
    level_label: `Level ${user.privilege_level}`,
    can_access_admin: user.can_access_admin,
    is_active: user.is_active,
    is_approved: user.is_approved,
  };
}
function validRegistration(body) {
  return (
    body &&
    typeof body.name === "string" &&
    body.name.trim().length <= 150 &&
    body.name.trim().length > 0 &&
    typeof body.email === "string" &&
    /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(body.email) &&
    body.email.length <= 255 &&
    typeof body.profession === "string" &&
    body.profession.trim().length <= 255 &&
    body.profession.trim().length > 0 &&
    typeof body.password === "string" &&
    body.password.length >= 8 &&
    body.password.length <= 128 &&
    body.password === body.confirm_password
  );
}
async function hashPassword(password) {
  // A new salt makes identical passwords produce different stored hashes.
  const salt = crypto.randomBytes(16).toString("hex");
  const hash = await scrypt(password, salt, 64);
  return `${salt}:${hash.toString("hex")}`;
}
async function checkPassword(password, stored) {
  if (typeof stored !== "string") return false;
  const [salt, hex] = stored.split(":");
  if (!salt || !/^[a-f0-9]{128}$/.test(hex)) return false;
  const expected = Buffer.from(hex, "hex");
  const actual = await scrypt(password, salt, expected.length);
  return crypto.timingSafeEqual(actual, expected);
}
async function makeSession(userId) {
  // The browser receives the token, while the database keeps only its hash.
  const token = crypto.randomBytes(32).toString("hex");
  const hash = crypto.createHash("sha256").update(token).digest("hex");
  await db.query(
    "INSERT INTO app_sessions(user_id,token_hash,expires_at) VALUES($1,$2,NOW()+INTERVAL '12 hours')",
    [userId, hash],
  );
  return token;
}
router.get("/status", async (req, res, next) => {
  try {
    const count = Number(
      (await db.query("SELECT COUNT(*) AS count FROM app_users")).rows[0].count,
    );
    res.json({
      success: true,
      user_count: count,
      bootstrap_required: count === 0,
      authenticated: Boolean(await currentUser(req)),
    });
  } catch (e) {
    next(e);
  }
});
router.post("/bootstrap", async (req, res, next) => {
  try {
    if (!validRegistration(req.body))
      return res
        .status(400)
        .json({
          success: false,
          error:
            "Complete all fields and use a matching password of at least 8 characters.",
        });
    // The database lock prevents two simultaneous requests from creating two first users.
    const client = await db.connect();
    let user;
    try {
      await client.query("BEGIN");
      await client.query("LOCK TABLE app_users IN EXCLUSIVE MODE");
      if (
        Number(
          (await client.query("SELECT COUNT(*) AS count FROM app_users"))
            .rows[0].count,
        ) > 0
      ) {
        await client.query("ROLLBACK");
        return res
          .status(403)
          .json({ success: false, error: "First-user setup is closed." });
      }
      user = (
        await client.query(
          `INSERT INTO app_users(name,email,profession,password_hash,privilege_level,can_access_admin,is_approved)
      VALUES($1,$2,$3,$4,1,TRUE,TRUE) RETURNING *`,
          [
            req.body.name.trim(),
            req.body.email.trim().toLowerCase(),
            req.body.profession.trim(),
            await hashPassword(req.body.password),
          ],
        )
      ).rows[0];
      await client.query("COMMIT");
    } catch (e) {
      await client.query("ROLLBACK");
      throw e;
    } finally {
      client.release();
    }
    res.json({
      success: true,
      token: await makeSession(user.id),
      user: publicUser(user),
    });
  } catch (e) {
    next(e);
  }
});
router.post("/register", async (req, res, next) => {
  try {
    if (!validRegistration(req.body))
      return res
        .status(400)
        .json({
          success: false,
          error:
            "Complete all fields and use a matching password of at least 8 characters.",
        });
    const client = await db.connect();
    let user;
    try {
      await client.query("BEGIN");
      await client.query("LOCK TABLE app_users IN EXCLUSIVE MODE");
      if (
        Number(
          (await client.query("SELECT COUNT(*) AS count FROM app_users"))
            .rows[0].count,
        ) === 0
      ) {
        await client.query("ROLLBACK");
        return res
          .status(409)
          .json({
            success: false,
            error: "Create the first account with the first-user setup form.",
          });
      }
      user = (
        await client.query(
          `INSERT INTO app_users(name,email,profession,password_hash) VALUES($1,$2,$3,$4) RETURNING *`,
          [
            req.body.name.trim(),
            req.body.email.trim().toLowerCase(),
            req.body.profession.trim(),
            await hashPassword(req.body.password),
          ],
        )
      ).rows[0];
      await client.query("COMMIT");
    } catch (e) {
      await client.query("ROLLBACK");
      throw e;
    } finally {
      client.release();
    }
    res.json({
      success: true,
      message: "Account request submitted. The first user must approve it.",
      user: publicUser(user),
    });
  } catch (e) {
    if (e.code === "23505")
      return res
        .status(409)
        .json({ success: false, error: "This email is already registered." });
    next(e);
  }
});
router.post("/login", async (req, res, next) => {
  try {
    const email = String(req.body?.email || "")
      .trim()
      .toLowerCase();
    const password = String(req.body?.password || "");
    if (!email || !password || password.length > 128)
      return res
        .status(400)
        .json({ success: false, error: "Email and password are required." });
    const user = (
      await db.query("SELECT * FROM app_users WHERE email=$1", [email])
    ).rows[0];
    if (!user || !(await checkPassword(password, user.password_hash)))
      return res
        .status(401)
        .json({ success: false, error: "Invalid email or password." });
    if (!user.is_active || !user.is_approved)
      return res
        .status(403)
        .json({
          success: false,
          error: "Account is inactive or awaiting approval.",
        });
    res.json({
      success: true,
      token: await makeSession(user.id),
      user: publicUser(user),
    });
  } catch (e) {
    next(e);
  }
});
router.get("/me", requireAuth, (req, res) =>
  res.json({ success: true, user: publicUser(req.user) }),
);
router.post("/logout", requireAuth, async (req, res, next) => {
  try {
    const token = req
      .get("Authorization")
      .replace(/^Bearer /i, "")
      .trim();
    await db.query(
      "UPDATE app_sessions SET revoked_at=NOW() WHERE token_hash=$1",
      [crypto.createHash("sha256").update(token).digest("hex")],
    );
    res.json({ success: true });
  } catch (e) {
    next(e);
  }
});
router.post("/forgot-password", async (req, res, next) => {
  try {
    const email = String(req.body?.email || "")
      .trim()
      .toLowerCase();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email))
      return res
        .status(400)
        .json({ success: false, error: "Enter a valid email." });
    await db.query(
      "INSERT INTO password_reset_requests(email) SELECT email FROM app_users WHERE email=$1",
      [email],
    );
    res.json({
      success: true,
      message:
        "If this account exists, its reset request is available to the first user.",
    });
  } catch (e) {
    next(e);
  }
});
function requireFirstUser(req, res, next) {
  if (req.user.privilege_level !== 1 || !req.user.can_access_admin)
    return res
      .status(403)
      .json({ success: false, error: "First-user access required." });
  next();
}
router.get("/users", requireAuth, requireFirstUser, async (req, res, next) => {
  try {
    res.json({
      success: true,
      users: (await db.query("SELECT * FROM app_users ORDER BY id")).rows.map(
        publicUser,
      ),
    });
  } catch (e) {
    next(e);
  }
});
router.post(
  "/users/:id/approve",
  requireAuth,
  requireFirstUser,
  async (req, res, next) => {
    try {
      const id = Number(req.params.id);
      if (!Number.isInteger(id) || id < 1)
        return res
          .status(400)
          .json({ success: false, error: "Invalid user ID." });
      const result = await db.query(
        "UPDATE app_users SET is_approved=TRUE WHERE id=$1 RETURNING *",
        [id],
      );
      if (!result.rowCount)
        return res
          .status(404)
          .json({ success: false, error: "User not found." });
      res.json({ success: true, user: publicUser(result.rows[0]) });
    } catch (e) {
      next(e);
    }
  },
);
router.get(
  "/password-reset-requests",
  requireAuth,
  requireFirstUser,
  async (req, res, next) => {
    try {
      res.json({
        success: true,
        items: (
          await db.query(
            "SELECT * FROM password_reset_requests WHERE status=$1 ORDER BY requested_at DESC",
            ["pending"],
          )
        ).rows,
      });
    } catch (e) {
      next(e);
    }
  },
);
router.post(
  "/users/:id/reset-password",
  requireAuth,
  requireFirstUser,
  async (req, res, next) => {
    try {
      const password = req.body?.new_password;
      if (
        typeof password !== "string" ||
        password.length < 8 ||
        password.length > 128 ||
        password !== req.body.confirm_password
      )
        return res
          .status(400)
          .json({
            success: false,
            error: "Use a matching password of 8 to 128 characters.",
          });
      const id = Number(req.params.id);
      if (!Number.isInteger(id) || id < 1)
        return res
          .status(400)
          .json({ success: false, error: "Invalid user ID." });
      const result = await db.query(
        "UPDATE app_users SET password_hash=$1 WHERE id=$2 RETURNING email",
        [await hashPassword(password), id],
      );
      if (!result.rowCount)
        return res
          .status(404)
          .json({ success: false, error: "User not found." });
      await db.query("DELETE FROM app_sessions WHERE user_id=$1", [id]);
      await db.query(
        "UPDATE password_reset_requests SET status=$1 WHERE email=$2",
        ["resolved", result.rows[0].email],
      );
      res.json({ success: true });
    } catch (e) {
      next(e);
    }
  },
);
module.exports = router;
