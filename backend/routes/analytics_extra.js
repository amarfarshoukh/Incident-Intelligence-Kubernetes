const express = require("express");
const db = require("../db");
const router = express.Router();

function isDate(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(value + "T00:00:00Z");
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

async function dateRange(query, days = 30) {
  const latest = (await db.query("SELECT MAX(article_date) AS date FROM unified_incidents_dataset")).rows[0].date;
  if (!latest) throw Object.assign(new Error("Seed the demonstration database first."), { status: 400 });
  const end = query.end_date || latest.toISOString().slice(0, 10);
  const start = query.start_date || new Date(latest.getTime() - days * 86400000).toISOString().slice(0, 10);
  if (!isDate(start) || !isDate(end) || start > end) {
    throw Object.assign(new Error("Choose a valid start and end date."), { status: 400 });
  }
  return { start, end, latest: latest.toISOString().slice(0, 10) };
}

// Every filter value is passed separately to pg; no request text becomes SQL code.
const where = `is_incident=TRUE
  AND article_date AT TIME ZONE 'UTC' >= $1::date
  AND article_date AT TIME ZONE 'UTC' < ($2::date + INTERVAL '1 day')
  AND ($3='' OR incident_subcategory=$3)
  AND ($4='' OR threat_level=$4)`;

function filters(query, range) {
  return [range.start, range.end, String(query.type || ""), String(query.threat || "").toLowerCase()];
}

router.get("/geospatial", async (req, res, next) => {
  try {
    const range = await dateRange(req.query);
    const values = filters(req.query, range);
    const [locations, categories, markers] = await Promise.all([
      db.query(`SELECT location_name AS name, AVG(latitude) AS latitude, AVG(longitude) AS longitude,
        COUNT(*)::int AS count, COUNT(*) FILTER (WHERE threat_level IN ('high','critical'))::int AS high_threat
        FROM unified_incidents_dataset WHERE ${where}
        GROUP BY location_name ORDER BY count DESC`, values),
      db.query(`SELECT incident_subcategory AS name, COUNT(*)::int AS count
        FROM unified_incidents_dataset WHERE ${where}
        GROUP BY incident_subcategory ORDER BY count DESC`, values),
      db.query(`SELECT id, location_name, latitude, longitude, incident_subcategory, threat_level
        FROM unified_incidents_dataset WHERE ${where} ORDER BY article_date DESC LIMIT 1000`, values),
    ]);
    res.json({
      synthetic: true,
      meta: { start_date: range.start, end_date: range.end, latest_incident_date: range.latest,
        total_incidents: categories.rows.reduce((sum, row) => sum + row.count, 0) },
      locations: locations.rows,
      categories: categories.rows,
      markers: markers.rows,
    });
  } catch (error) { next(error); }
});

router.get("/heatmap", async (req, res, next) => {
  try {
    const days = { "Last 7 Days": 7, "Last 30 Days": 30, "Last Year": 365 }[req.query.range] || 30;
    const range = await dateRange(req.query, days);
    const values = filters(req.query, range);
    const [locations, monthly, categories] = await Promise.all([
      db.query(`SELECT location_name AS name, AVG(latitude) AS latitude, AVG(longitude) AS longitude,
        COUNT(*)::int AS count FROM unified_incidents_dataset WHERE ${where}
        GROUP BY location_name ORDER BY count DESC`, values),
      db.query(`SELECT to_char(date_trunc('month', article_date), 'YYYY-MM') AS month, COUNT(*)::int AS count
        FROM unified_incidents_dataset WHERE ${where} GROUP BY month ORDER BY month`, values),
      db.query(`SELECT incident_subcategory AS name, COUNT(*)::int AS count
        FROM unified_incidents_dataset WHERE ${where} GROUP BY incident_subcategory ORDER BY count DESC`, values),
    ]);
    res.json({
      synthetic: true,
      meta: { start_date: range.start, end_date: range.end, latest_incident_date: range.latest,
        total_incidents: locations.rows.reduce((sum, row) => sum + row.count, 0) },
      locations: locations.rows,
      monthly: monthly.rows,
      categories: categories.rows,
    });
  } catch (error) { next(error); }
});

router.get("/comparisons", async (req, res, next) => {
  try {
    const range = await dateRange(req.query);
    const values = [range.start, range.end];
    const dateWhere = "is_incident=TRUE AND article_date AT TIME ZONE 'UTC' >= $1::date AND article_date AT TIME ZONE 'UTC' < ($2::date + INTERVAL '1 day')";
    const [categoryThreat, locationCategory, sources] = await Promise.all([
      db.query(`SELECT incident_subcategory AS category, threat_level AS threat, COUNT(*)::int AS count
        FROM unified_incidents_dataset WHERE ${dateWhere}
        GROUP BY incident_subcategory, threat_level ORDER BY category, threat`, values),
      db.query(`SELECT location_name AS location, incident_subcategory AS category, COUNT(*)::int AS count
        FROM unified_incidents_dataset WHERE ${dateWhere}
        GROUP BY location_name, incident_subcategory ORDER BY location, category`, values),
      db.query(`SELECT source, COUNT(*)::int AS count FROM unified_incidents_dataset WHERE ${dateWhere}
        GROUP BY source ORDER BY count DESC`, values),
    ]);
    res.json({ synthetic: true, meta: { start_date: range.start, end_date: range.end },
      category_threat: categoryThreat.rows, location_category: locationCategory.rows, sources: sources.rows });
  } catch (error) { next(error); }
});

router.get("/datasources", async (req, res, next) => {
  try {
    const [sources, daily] = await Promise.all([
      db.query(`SELECT source AS name, source_type AS type, COUNT(*)::int AS records,
        COUNT(DISTINCT location_name)::int AS locations, COUNT(DISTINCT incident_subcategory)::int AS categories,
        COUNT(*) FILTER (WHERE threat_level IN ('high','critical'))::int AS high_threat,
        MAX(article_date) AS latest_date
        FROM unified_incidents_dataset WHERE is_incident=TRUE
        GROUP BY source, source_type ORDER BY records DESC`),
      db.query(`SELECT to_char(article_date AT TIME ZONE 'UTC', 'YYYY-MM-DD') AS date, COUNT(*)::int AS count
        FROM unified_incidents_dataset WHERE is_incident=TRUE
        GROUP BY date ORDER BY date DESC LIMIT 30`),
    ]);
    res.json({ synthetic: true, sources: sources.rows,
      daily: daily.rows.reverse() });
  } catch (error) { next(error); }
});

router.get("/gis-export/meta", async (req, res, next) => {
  try {
    const [categories, sources, latest] = await Promise.all([
      db.query("SELECT DISTINCT incident_subcategory AS name FROM unified_incidents_dataset ORDER BY name"),
      db.query("SELECT DISTINCT source AS name FROM unified_incidents_dataset ORDER BY name"),
      db.query("SELECT MAX(article_date) AS date FROM unified_incidents_dataset"),
    ]);
    res.json({ synthetic: true, categories: categories.rows.map(row => row.name),
      sources: sources.rows.map(row => row.name),
      latest_date: latest.rows[0].date?.toISOString().slice(0,10) || null });
  } catch (error) { next(error); }
});

function csvCell(value) {
  let text = String(value ?? "");
  if (/^[=+@-]/.test(text)) text = "'" + text; // Avoid spreadsheet formula execution.
  return '"' + text.replaceAll('"', '""') + '"';
}

router.get("/gis-export.csv", async (req, res, next) => {
  try {
    const range = await dateRange(req.query, 3650);
    const values = [range.start, range.end, String(req.query.type || ""), String(req.query.source || "")];
    const rows = (await db.query(`SELECT id, text, language, incident_subcategory, threat_level,
      location_name, latitude, longitude, source,
      to_char(article_date AT TIME ZONE 'UTC', 'YYYY-MM-DD') AS article_date, is_synthetic
      FROM unified_incidents_dataset
      WHERE is_incident=TRUE AND article_date AT TIME ZONE 'UTC' >= $1::date
        AND article_date AT TIME ZONE 'UTC' < ($2::date + INTERVAL '1 day')
        AND ($3='' OR incident_subcategory=$3) AND ($4='' OR source=$4)
      ORDER BY article_date DESC LIMIT 1000`, values)).rows;
    const columns = ["id","text","language","incident_subcategory","threat_level",
      "location_name","latitude","longitude","source","article_date","is_synthetic"];
    const lines = [columns.join(","), ...rows.map(row => columns.map(key => csvCell(row[key])).join(","))];
    res.set("Content-Disposition", 'attachment; filename="synthetic-incidents.csv"');
    res.type("text/csv").send("\uFEFF" + lines.join("\r\n") + "\r\n");
  } catch (error) { next(error); }
});

module.exports = router;
