const express = require("express");
const db = require("../db");
const router = express.Router();

function isDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(value + "T00:00:00Z");
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

function searchFilters(query) {
  const values = [
    String(query.q || "").trim().slice(0, 100),
    String(query.location || ""),
    String(query.category || ""),
    String(query.threat || ""),
    String(query.start_date || ""),
    String(query.end_date || ""),
  ];
  for (const date of values.slice(4)) {
    if (date && !isDate(date)) {
      throw Object.assign(new Error("Choose a valid date."), { status: 400 });
    }
  }
  if (values[4] && values[5] && values[4] > values[5]) {
    throw Object.assign(new Error("Start date must be on or before end date."), { status: 400 });
  }
  const where = `is_incident=TRUE
    AND ($1='' OR text ILIKE '%' || $1 || '%')
    AND ($2='' OR location_name=$2)
    AND ($3='' OR incident_subcategory=$3)
    AND ($4='' OR threat_level=$4)
    AND ($5='' OR article_date AT TIME ZONE 'UTC' >= NULLIF($5, '')::date)
    AND ($6='' OR article_date AT TIME ZONE 'UTC' < (NULLIF($6, '')::date + INTERVAL '1 day'))`;
  return { values, where };
}

router.get("/filters", async (req, res, next) => {
  try {
    const [locations, categories, threats] = await Promise.all([
      db.query("SELECT DISTINCT location_name AS name FROM unified_incidents_dataset ORDER BY name"),
      db.query("SELECT DISTINCT incident_subcategory AS name FROM unified_incidents_dataset ORDER BY name"),
      db.query("SELECT DISTINCT threat_level AS name FROM unified_incidents_dataset ORDER BY name"),
    ]);
    res.json({ synthetic: true, locations: locations.rows.map(row => row.name),
      categories: categories.rows.map(row => row.name), threats: threats.rows.map(row => row.name) });
  } catch (error) { next(error); }
});

const fields = `id, text, language, incident_subcategory AS category, threat_level AS threat,
  location_name AS location, latitude, longitude, source,
  to_char(article_date AT TIME ZONE 'UTC', 'YYYY-MM-DD') AS date, is_synthetic`;

router.get("/map", async (req, res, next) => {
  try {
    const { values, where } = searchFilters(req.query);
    const result = await db.query(`SELECT ${fields} FROM unified_incidents_dataset
      WHERE ${where} ORDER BY article_date DESC, id DESC LIMIT 1000`, values);
    res.json({ synthetic: true, items: result.rows });
  } catch (error) { next(error); }
});

router.get("/", async (req, res, next) => {
  try {
    const { values, where } = searchFilters(req.query);
    const page = Math.max(1, Number.parseInt(req.query.page, 10) || 1);
    const limit = Math.min(50, Math.max(1, Number.parseInt(req.query.limit, 10) || 12));
    const total = (await db.query(`SELECT COUNT(*)::int AS count FROM unified_incidents_dataset WHERE ${where}`, values)).rows[0].count;
    const items = (await db.query(`SELECT ${fields} FROM unified_incidents_dataset WHERE ${where}
      ORDER BY article_date DESC, id DESC LIMIT $7 OFFSET $8`, [...values, limit, (page - 1) * limit])).rows;
    res.json({ synthetic: true, total, page, pages: Math.ceil(total / limit), items });
  } catch (error) { next(error); }
});

router.get("/:id", async (req, res, next) => {
  try {
    if (!/^\d+$/.test(req.params.id)) return res.status(400).json({ error: "Invalid incident ID." });
    const result = await db.query(`SELECT ${fields}, incident_category, source_type
      FROM unified_incidents_dataset WHERE id=$1 AND is_incident=TRUE`, [req.params.id]);
    if (!result.rows.length) return res.status(404).json({ error: "Incident not found." });
    res.json({ synthetic: true, incident: result.rows[0] });
  } catch (error) { next(error); }
});

module.exports = router;
