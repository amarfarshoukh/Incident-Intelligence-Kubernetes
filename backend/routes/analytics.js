const express = require("express");
const db = require("../db");
const router = express.Router();

function dateOnly(value) {
  return new Date(value).toISOString().slice(0, 10);
}
function validDate(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value))
    return false;
  const date = new Date(value + "T00:00:00Z");
  return (
    !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value
  );
}
async function dateRange(query) {
  const latest = (
    await db.query(
      "SELECT MAX(article_date) AS latest FROM unified_incidents_dataset WHERE is_incident=TRUE",
    )
  ).rows[0].latest;
  if (!latest) throw new Error("The demonstration database has no incidents.");
  const end = query.end_date || dateOnly(latest);
  const start =
    query.start_date ||
    dateOnly(new Date(new Date(latest).getTime() - 30 * 86400000));
  if (!validDate(start) || !validDate(end) || start > end) {
    const error = new Error("Choose a valid start and end date.");
    error.status = 400;
    throw error;
  }
  return { start, end, latest: dateOnly(latest), args: [start, end] };
}
const filter =
  "is_incident=TRUE AND article_date >= $1::date AND article_date < ($2::date + INTERVAL '1 day')";
// These two date parameters keep user input separate from SQL text.
async function years() {
  return (
    await db.query(
      "SELECT DISTINCT EXTRACT(YEAR FROM article_date)::int AS year FROM unified_incidents_dataset WHERE is_incident=TRUE ORDER BY year DESC",
    )
  ).rows.map((r) => r.year);
}

router.get("/overview", async (req, res, next) => {
  try {
    const d = await dateRange(req.query);
    const [stats, hours, places, monthly, quality] = await Promise.all([
      db.query(
        `SELECT COUNT(*)::int AS total_incidents,COUNT(DISTINCT incident_subcategory)::int AS incident_types,COUNT(DISTINCT location_name)::int AS locations_affected,COUNT(DISTINCT article_date::date)::int AS active_days FROM unified_incidents_dataset WHERE ${filter}`,
        d.args,
      ),
      db.query(
        `SELECT EXTRACT(HOUR FROM article_date)::int AS hour,COUNT(*)::int AS count FROM unified_incidents_dataset WHERE ${filter} GROUP BY hour ORDER BY hour`,
        d.args,
      ),
      db.query(
        `SELECT AVG(latitude) AS lat,AVG(longitude) AS lon,COUNT(*)::int AS density FROM unified_incidents_dataset WHERE ${filter} GROUP BY location_name ORDER BY density DESC`,
        d.args,
      ),
      db.query(
        `SELECT EXTRACT(YEAR FROM article_date)::int AS year,EXTRACT(MONTH FROM article_date)::int AS month,COUNT(*)::int AS count FROM unified_incidents_dataset WHERE is_incident=TRUE AND EXTRACT(YEAR FROM article_date)::int IN ($1,$2) GROUP BY year,month ORDER BY year,month`,
        [
          Number(d.start.slice(0, 4)) === Number(d.end.slice(0, 4))
            ? Number(d.end.slice(0, 4)) - 1
            : Number(d.start.slice(0, 4)),
          Number(d.end.slice(0, 4)),
        ],
      ),
      db.query(
        `SELECT COUNT(*)::int AS total_rows,COUNT(*) FILTER (WHERE latitude BETWEEN 33 AND 35 AND longitude BETWEEN 35 AND 37)::int AS high_quality_rows FROM unified_incidents_dataset WHERE ${filter}`,
        d.args,
      ),
    ]);
    const s = stats.rows[0],
      q = quality.rows[0];
    res.json({
      latest_incident_date: d.latest,
      start_date: d.start,
      end_date: d.end,
      synthetic: true,
      summary: {
        total_incidents: s.total_incidents,
        daily_average: s.active_days
          ? Math.round(s.total_incidents / s.active_days)
          : 0,
        incident_types: s.incident_types,
        locations_affected: s.locations_affected,
      },
      hour_of_day: hours.rows,
      density_map: places.rows,
      heatmap: places.rows,
      comparison_years: {
        start_year:
          Number(d.start.slice(0, 4)) === Number(d.end.slice(0, 4))
            ? Number(d.end.slice(0, 4)) - 1
            : Number(d.start.slice(0, 4)),
        end_year: Number(d.end.slice(0, 4)),
      },
      monthly_comparison: monthly.rows,
      monthly_by_year: monthly.rows,
      data_quality: {
        total_rows: q.total_rows,
        high_quality_rows: q.high_quality_rows,
        medium_quality_rows: 0,
        low_quality_rows: q.total_rows - q.high_quality_rows,
      },
    });
  } catch (e) {
    next(e);
  }
});

router.get("/incident-trends", async (req, res, next) => {
  try {
    const d = await dateRange(req.query),
      available = await years();
    if (
      req.query.compare_year &&
      !available.includes(Number(req.query.compare_year))
    ) {
      const error = new Error("Choose an available comparison year.");
      error.status = 400;
      throw error;
    }
    const current = Number(d.end.slice(0, 4)),
      compare =
        Number(req.query.compare_year) ||
        available.find((y) => y !== current) ||
        current - 1;
    const granularity = ["daily", "monthly", "yearly"].includes(
      req.query.granularity,
    )
      ? req.query.granularity
      : "daily";
    const unit = { daily: "day", monthly: "month", yearly: "year" }[
      granularity
    ];
    const [over, comparison, types, days, hours, seasonal, peaks] =
      await Promise.all([
        db.query(
          `SELECT to_char(date_trunc('${unit}',article_date),'YYYY-MM-DD') AS period,threat_level,COUNT(*)::int AS count FROM unified_incidents_dataset WHERE ${filter} GROUP BY period,threat_level ORDER BY period`,
          d.args,
        ),
        db.query(
          `SELECT EXTRACT(YEAR FROM article_date)::int AS year,EXTRACT(MONTH FROM article_date)::int AS month,COUNT(*)::int AS count FROM unified_incidents_dataset WHERE is_incident=TRUE AND EXTRACT(YEAR FROM article_date)::int IN ($1,$2) GROUP BY year,month ORDER BY year,month`,
          [current, compare],
        ),
        db.query(
          `SELECT incident_subcategory AS label,COUNT(*)::int AS value FROM unified_incidents_dataset WHERE ${filter} GROUP BY incident_subcategory ORDER BY value DESC LIMIT 8`,
          d.args,
        ),
        db.query(
          `SELECT EXTRACT(DOW FROM article_date)::int AS day,COUNT(*)::int AS value FROM unified_incidents_dataset WHERE ${filter} GROUP BY day ORDER BY day`,
          d.args,
        ),
        db.query(
          `SELECT EXTRACT(DOW FROM article_date)::int AS day,EXTRACT(HOUR FROM article_date)::int AS hour,COUNT(*)::int AS count FROM unified_incidents_dataset WHERE ${filter} GROUP BY day,hour`,
          d.args,
        ),
        db.query(
          `SELECT article_date::date AS date,COUNT(*)::int AS count FROM unified_incidents_dataset WHERE ${filter} GROUP BY date ORDER BY date`,
          d.args,
        ),
        db.query(
          `SELECT article_date::date AS period,COUNT(*)::int AS count,(ARRAY_AGG(threat_level ORDER BY article_date DESC))[1] AS dominant_threat FROM unified_incidents_dataset WHERE ${filter} GROUP BY period ORDER BY count DESC LIMIT 8`,
          d.args,
        ),
      ]);
    const seasons = ["Winter", "Spring", "Summer", "Fall"].map((name, i) => {
      const months = [
        [12, 1, 2],
        [3, 4, 5],
        [6, 7, 8],
        [9, 10, 11],
      ][i];
      const count = comparison.rows
        .filter((r) => r.year === current && months.includes(r.month))
        .reduce((n, r) => n + r.count, 0);
      const old = comparison.rows
        .filter((r) => r.year === compare && months.includes(r.month))
        .reduce((n, r) => n + r.count, 0);
      return {
        season: name,
        count,
        prev_count: old,
        pct_change: old ? Math.round(((count - old) * 100) / old) : null,
      };
    });
    res.json({
      meta: {
        current_year: current,
        compare_year: compare,
        available_years: available,
        granularity,
        latest_incident_date: d.latest,
      },
      over_time: over.rows,
      trend_comparison: comparison.rows,
      trend_by_type: types.rows,
      trend_by_day: days.rows,
      trend_by_time_of_day: hours.rows,
      seasonal_trend: seasonal.rows.map((r) => ({
        date: dateOnly(r.date),
        count: r.count,
      })),
      seasonal_summary: seasons,
      peak_periods: peaks.rows.map((r) => ({
        period: dateOnly(r.period),
        count: r.count,
        dominant_threat: r.dominant_threat,
      })),
    });
  } catch (e) {
    next(e);
  }
});

router.get("/incident-types", async (req, res, next) => {
  try {
    const d = await dateRange(req.query),
      available = await years();
    if (
      req.query.compare_year &&
      !available.includes(Number(req.query.compare_year))
    ) {
      const error = new Error("Choose an available comparison year.");
      error.status = 400;
      throw error;
    }
    const current = Number(d.end.slice(0, 4)),
      compare =
        Number(req.query.compare_year) ||
        available.find((y) => y !== current) ||
        current - 1;
    const [counts, monthly, yearCounts] = await Promise.all([
      db.query(
        `SELECT incident_subcategory AS label,COUNT(*)::int AS count,AVG(CASE threat_level WHEN 'critical' THEN 5 WHEN 'high' THEN 4 WHEN 'medium' THEN 3 WHEN 'low' THEN 2 ELSE 1 END) AS impact FROM unified_incidents_dataset WHERE ${filter} GROUP BY incident_subcategory ORDER BY count DESC`,
        d.args,
      ),
      db.query(
        `SELECT incident_subcategory AS type,EXTRACT(MONTH FROM article_date)::int AS month,COUNT(*)::int AS count FROM unified_incidents_dataset WHERE is_incident=TRUE AND EXTRACT(YEAR FROM article_date)::int=$1 GROUP BY type,month`,
        [current],
      ),
      db.query(
        `SELECT incident_subcategory AS type,EXTRACT(YEAR FROM article_date)::int AS year,COUNT(*)::int AS count FROM unified_incidents_dataset WHERE is_incident=TRUE AND EXTRACT(YEAR FROM article_date)::int IN ($1,$2) GROUP BY type,year`,
        [current, compare],
      ),
    ]);
    const total = counts.rows.reduce((n, r) => n + r.count, 0);
    const types = counts.rows.map((r) => ({
      label: r.label,
      count: r.count,
      pct: total ? Math.round((r.count * 1000) / total) / 10 : 0,
    }));
    const growth = counts.rows.map((r) => {
      const a =
        yearCounts.rows.find((x) => x.type === r.label && x.year === current)
          ?.count || 0;
      const b =
        yearCounts.rows.find((x) => x.type === r.label && x.year === compare)
          ?.count || 0;
      return {
        label: r.label,
        count: a,
        growth: b ? Math.round(((a - b) * 100) / b) : a ? 100 : 0,
        sparkline: Array.from(
          { length: 12 },
          (_, i) =>
            monthly.rows.find((x) => x.type === r.label && x.month === i + 1)
              ?.count || 0,
        ),
      };
    });
    res.json({
      meta: {
        start_date: d.start,
        end_date: d.end,
        current_year: current,
        compare_year: compare,
        available_years: available,
        total_incidents: total,
        latest_incident_date: d.latest,
      },
      incidents_by_type: types,
      type_over_time: monthly.rows,
      threat_by_type: [],
      severity_matrix: counts.rows.map((r) => ({
        label: r.label,
        x: total ? Math.round((r.count * 100) / total) : 0,
        y: Math.round(Number(r.impact) * 20),
        size: Math.max(15, Math.round((r.count * 100) / Math.max(1, total))),
      })),
      growth_by_type: growth,
      emerging: growth
        .filter((r) => r.growth > 0)
        .slice(0, 5)
        .map((r) => ({
          type: r.label,
          count: r.count,
          growth: r.growth,
          sparkline: r.sparkline,
        })),
      declining: growth
        .filter((r) => r.growth < 0)
        .slice(0, 5)
        .map((r) => ({
          type: r.label,
          count: r.count,
          change: r.growth,
          sparkline: r.sparkline,
        })),
    });
  } catch (e) {
    next(e);
  }
});
module.exports = router;
