const express = require("express");
const db = require("../db");
const router = express.Router();
const colors = [
  "#ef4444",
  "#f97316",
  "#eab308",
  "#3b82f6",
  "#22c55e",
  "#8b5cf6",
];
const threats = ["critical", "high", "medium", "low", "very_low"];

function periodHours(value) {
  return { hour: 1, day: 24, week: 168 }[value] || 24;
}
async function summary(period) {
  const hours = periodHours(period);
  // Use the latest demo row as the end so filters still work after seeding.
  const latest = (
    await db.query(
      "SELECT MAX(article_date) AS latest FROM unified_incidents_dataset WHERE is_incident=TRUE",
    )
  ).rows[0].latest;
  if (!latest) return null;
  const end = new Date(latest),
    start = new Date(end.getTime() - hours * 3600000);
  const bounds = [start, end];
  const where = "is_incident=TRUE AND article_date>$1 AND article_date<=$2";
  // Each query calculates one chart or card from the same selected time range.
  const [totals, categories, levels, feed, locations, timeline, sources, maps] =
    await Promise.all([
      db.query(
        `SELECT COUNT(*)::int AS count,COUNT(DISTINCT location_name)::int AS places,COUNT(DISTINCT source)::int AS sources FROM unified_incidents_dataset WHERE ${where}`,
        bounds,
      ),
      db.query(
        `SELECT incident_subcategory AS label,COUNT(*)::int AS count FROM unified_incidents_dataset WHERE ${where} GROUP BY incident_subcategory ORDER BY count DESC`,
        bounds,
      ),
      db.query(
        `SELECT threat_level,COUNT(*)::int AS count FROM unified_incidents_dataset WHERE ${where} GROUP BY threat_level`,
        bounds,
      ),
      db.query(
        `SELECT id,text,incident_subcategory,threat_level,location_name,latitude,longitude,source,article_date FROM unified_incidents_dataset WHERE ${where} ORDER BY article_date DESC LIMIT 30`,
        bounds,
      ),
      db.query(
        `SELECT location_name AS name,COUNT(*)::int AS count,COUNT(*) FILTER (WHERE threat_level IN ('critical','high'))::int AS high_critical,AVG(latitude) AS latitude,AVG(longitude) AS longitude FROM unified_incidents_dataset WHERE ${where} GROUP BY location_name ORDER BY count DESC LIMIT 12`,
        bounds,
      ),
      db.query(
        `SELECT date_trunc($3,article_date) AS bucket,threat_level,COUNT(*)::int AS count FROM unified_incidents_dataset WHERE ${where} GROUP BY bucket,threat_level ORDER BY bucket`,
        [...bounds, hours === 1 ? "minute" : hours === 24 ? "hour" : "day"],
      ),
      db.query(
        `SELECT COUNT(*)::int AS count FROM unified_incidents_dataset WHERE ${where} AND threat_level IN ('critical','high')`,
        bounds,
      ),
      db.query(
        `SELECT id,incident_subcategory,threat_level,location_name AS location,latitude,longitude,source,article_date FROM unified_incidents_dataset WHERE ${where} ORDER BY article_date DESC`,
        bounds,
      ),
    ]);
  const total = totals.rows[0].count;
  const categoryRows = categories.rows.map((r, i) => ({
    ...r,
    pct: total ? Math.round((r.count * 100) / total) : 0,
    color: colors[i % colors.length],
  }));
  const threatRows = threats.map((t) => {
    const count = levels.rows.find((r) => r.threat_level === t)?.count || 0;
    return {
      threat_level: t,
      label: t.replace("_", " ").replace(/\b\w/g, (c) => c.toUpperCase()),
      count,
      pct: total ? Math.round((count * 100) / total) : 0,
    };
  });
  const incidents = feed.rows.map((r) => ({
    id: r.id,
    type: r.incident_subcategory.replaceAll("_", " "),
    subcategory: r.incident_subcategory,
    threat: r.threat_level.toUpperCase(),
    threat_key: r.threat_level,
    location: r.location_name,
    source: r.source,
    date: new Date(r.article_date).toISOString().slice(0, 10),
    time: new Date(r.article_date).toISOString().slice(11, 16),
    text_preview: r.text,
    latitude: r.latitude,
    longitude: r.longitude,
  }));
  const series = new Map();
  for (const row of timeline.rows) {
    const stamp = new Date(row.bucket).toISOString();
    const label = hours === 168 ? stamp.slice(0, 10) : stamp.slice(11, 16);
    if (!series.has(label))
      series.set(label, {
        label,
        total: 0,
        critical: 0,
        high: 0,
        medium: 0,
        low: 0,
        very_low: 0,
      });
    const item = series.get(label);
    item[row.threat_level] = row.count;
    item.total += row.count;
  }
  const kpi = (id, label, value) => ({
    id,
    label,
    value,
    delta: "Synthetic demo data",
  });
  return {
    success: true,
    synthetic: true,
    period: {
      key: period,
      label: period,
      start: start.toISOString(),
      end: end.toISOString(),
      latest: end.toISOString(),
    },
    kpis: [
      kpi("total_incidents", "Total Incidents", total),
      kpi("active_locations", "Active Locations", totals.rows[0].places),
      kpi("incident_types", "Incident Types", categoryRows.length),
      kpi("critical_threats", "Critical Threats", threatRows[0].count),
      kpi("sources_online", "Demo Sources", totals.rows[0].sources),
    ],
    live_feed: incidents,
    incident_categories: categoryRows,
    threat_distribution: threatRows,
    top_locations: locations.rows,
    incidents_over_time: [...series.values()],
    map_markers: maps.rows.map((r) => ({
      id: r.id,
      type: r.incident_subcategory.replaceAll("_", " "),
      location: r.location,
      latitude: r.latitude,
      longitude: r.longitude,
      source: r.source,
      date: new Date(r.article_date).toISOString().slice(0, 10),
      threat: r.threat_level,
      threat_label: r.threat_level.toUpperCase(),
    })),
    status: {
      system_status: "Synthetic demo",
      last_data_update: end.toISOString(),
      active_alerts: sources.rows[0].count,
      sources_online: totals.rows[0].sources,
      sources_total: totals.rows[0].sources,
    },
  };
}
router.get("/", async (req, res, next) => {
  try {
    const result = await summary(req.query.period || "day");
    if (!result)
      return res
        .status(404)
        .json({ success: false, error: "No demonstration incidents found." });
    res.json(result);
  } catch (e) {
    next(e);
  }
});
router.post("/assistant", async (req, res, next) => {
  try {
    const question = String(req.body?.question || "").trim();
    if (!question || question.length > 300)
      return res
        .status(400)
        .json({
          success: false,
          error: "Enter a question up to 300 characters.",
        });
    const period = ["hour", "day", "week"].includes(req.body.period)
      ? req.body.period
      : "day";
    const data = await summary(period);
    if (!data)
      return res.status(404).json({ success: false, error: "No data found." });
    const total = data.kpis[0].value,
      top = data.top_locations[0];
    res.json({
      success: true,
      source: "database_summary",
      period,
      answer: `Database summary for the selected ${period}: ${total} synthetic demonstration incidents, ${data.threat_distribution[0].count} critical, and ${data.threat_distribution[1].count} high. Top location: ${top?.name || "none"} (${top?.count || 0}). This is a SQL-generated summary, not an AI response.`,
      cards: [],
    });
  } catch (e) {
    next(e);
  }
});
module.exports = router;
