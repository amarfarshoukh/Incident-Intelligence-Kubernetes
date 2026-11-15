// Run only against a disposable database named incident_demo_test.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const db = require("../db");
const app = require("../server");

test("authentication and database-backed pages", async () => {
  const database = (await db.query("SELECT current_database() AS name")).rows[0]
    .name;
  assert.equal(
    database,
    "incident_demo_test",
    "Smoke tests need the disposable test database.",
  );
  await db.query(
    "TRUNCATE password_reset_requests, app_sessions, app_users RESTART IDENTITY CASCADE",
  );

  const server = app.listen(0, "127.0.0.1");
  await new Promise((resolve) => server.once("listening", resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  let token = "";

  async function request(path, method = "GET", body, useToken = true) {
    const response = await fetch(base + path, {
      method,
      headers: {
        ...(body ? { "Content-Type": "application/json" } : {}),
        ...(useToken && token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
    return { status: response.status, data: await response.json() };
  }

  try {
    assert.equal((await request("/api/health")).data.database, "connected");
    assert.equal(
      (await request("/api/dashboard", "GET", undefined, false)).status,
      401,
    );
    assert.equal(
      (await request("/api/auth/status")).data.bootstrap_required,
      true,
    );

    const first = {
      name: "Test Admin",
      email: "admin@example.test",
      profession: "Student",
      password: "LongTestPassword1!",
      confirm_password: "LongTestPassword1!",
    };
    assert.equal(
      (await request("/api/auth/register", "POST", first)).status,
      409,
    );
    const bootstrap = await request("/api/auth/bootstrap", "POST", first);
    assert.equal(bootstrap.status, 200);
    token = bootstrap.data.token;
    assert.ok(token);
    assert.equal(
      (await request("/api/auth/bootstrap", "POST", first)).status,
      403,
    );
    assert.equal((await request("/api/auth/me")).data.user.email, first.email);
    assert.equal(
      (
        await request("/api/auth/login", "POST", {
          email: first.email,
          password: "wrong",
        })
      ).status,
      401,
    );

    const second = { ...first, name: "Test User", email: "user@example.test" };
    const registration = await request("/api/auth/register", "POST", second);
    assert.equal(registration.status, 200);
    assert.equal(
      (
        await request("/api/auth/login", "POST", {
          email: second.email,
          password: second.password,
        })
      ).status,
      403,
    );
    const userId = registration.data.user.id;
    assert.equal(
      (await request(`/api/auth/users/${userId}/approve`, "POST")).status,
      200,
    );
    assert.equal(
      (
        await request("/api/auth/forgot-password", "POST", {
          email: second.email,
        })
      ).status,
      200,
    );
    assert.equal(
      (await request("/api/auth/password-reset-requests")).data.items.length,
      1,
    );

    const dashboard = await request("/api/dashboard?period=day");
    assert.equal(dashboard.status, 200);
    assert.ok(dashboard.data.kpis[0].value > 0);
    assert.equal(
      dashboard.data.map_markers.length,
      dashboard.data.kpis[0].value,
    );
    assert.equal(
      dashboard.data.incident_categories.reduce(
        (sum, row) => sum + row.count,
        0,
      ),
      dashboard.data.kpis[0].value,
    );
    const hour = await request("/api/dashboard?period=hour");
    const week = await request("/api/dashboard?period=week");
    assert.equal(hour.status, 200);
    assert.equal(week.status, 200);
    assert.ok(hour.data.kpis[0].value < dashboard.data.kpis[0].value);
    assert.ok(week.data.kpis[0].value > dashboard.data.kpis[0].value);
    const assistant = await request("/api/dashboard/assistant", "POST", {
      question: "summary",
      period: "day",
    });
    assert.equal(assistant.data.source, "database_summary");

    const overview = await request("/api/analytics/overview");
    assert.equal(overview.status, 200);
    assert.ok(overview.data.summary.total_incidents > 0);
    const day = dashboard.data.period.end.slice(0, 10);
    const filtered = await request(
      `/api/analytics/overview?start_date=${day}&end_date=${day}`,
    );
    assert.equal(filtered.status, 200);
    const expectedDay = await db.query(
      `SELECT COUNT(*)::int AS count FROM unified_incidents_dataset
       WHERE is_incident=TRUE AND article_date >= $1::date
       AND article_date < ($1::date + INTERVAL '1 day')`,
      [day],
    );
    assert.equal(
      filtered.data.summary.total_incidents,
      expectedDay.rows[0].count,
    );
    assert.equal(
      (
        await request(
          "/api/analytics/overview?start_date=bad&end_date=2026-01-01",
        )
      ).status,
      400,
    );
    assert.equal(
      (
        await request(
          "/api/analytics/overview?start_date=2026-02-30&end_date=2026-03-01",
        )
      ).status,
      400,
    );
    const trends = await request("/api/analytics/incident-trends");
    assert.equal(trends.status, 200);
    assert.ok(trends.data.over_time.length > 0);
    assert.equal(
      (await request("/api/analytics/incident-trends?compare_year=9999"))
        .status,
      400,
    );
    const types = await request("/api/analytics/incident-types");
    assert.equal(types.status, 200);
    assert.ok(types.data.incidents_by_type.length > 0);
    const geo = await request("/api/analytics/geospatial");
    assert.equal(geo.status, 200);
    assert.equal(geo.data.locations.reduce((n, row) => n + row.count, 0), geo.data.meta.total_incidents);
    assert.ok(geo.data.markers.length > 0);
    const geoFire = await request("/api/analytics/geospatial?type=fire");
    assert.ok(geoFire.data.meta.total_incidents < geo.data.meta.total_incidents);
    assert.ok(geoFire.data.markers.every(row => row.incident_subcategory === "fire"));
    const heatmap = await request("/api/analytics/heatmap?range=Last%207%20Days&threat=high");
    assert.equal(heatmap.status, 200);
    assert.equal(heatmap.data.locations.reduce((n, row) => n + row.count, 0), heatmap.data.meta.total_incidents);
    const comparisons = await request("/api/analytics/comparisons");
    assert.equal(comparisons.status, 200);
    assert.equal(comparisons.data.category_threat.reduce((n, row) => n + row.count, 0), geo.data.meta.total_incidents);
    const sources = await request("/api/analytics/datasources");
    assert.equal(sources.status, 200);
    assert.equal(sources.data.sources.reduce((n, row) => n + row.records, 0), 1000);
    assert.ok(sources.data.daily.length > 0);
    const exportMeta = await request("/api/analytics/gis-export/meta");
    assert.equal(exportMeta.status, 200);
    assert.ok(exportMeta.data.categories.includes("fire"));
    const csvResponse = await fetch(base + "/api/analytics/gis-export.csv?type=fire", {
      headers: { Authorization: `Bearer ${token}` },
    });
    assert.equal(csvResponse.status, 200);
    const csv = await csvResponse.text();
    assert.ok(csv.includes("latitude,longitude"));
    assert.ok(csv.includes("synthetic-incidents") === false);
    assert.ok(csv.split("\r\n").length > 2);
    assert.equal(csv.split("\r\n").length - 2, 167);
    assert.equal((await request("/api/incidents/map", "GET", undefined, false)).status, 401);
    const incidentFilters = await request("/api/incidents/filters");
    assert.ok(incidentFilters.data.locations.includes("Beirut"));
    const map = await request("/api/incidents/map?location=Beirut&category=fire");
    assert.equal(map.status, 200);
    assert.ok(map.data.items.length > 0);
    assert.ok(map.data.items.every(row => row.location === "Beirut" && row.category === "fire"));
    const allIncidents = await request("/api/incidents?limit=12");
    assert.equal(allIncidents.status, 200);
    assert.equal(allIncidents.data.total, 1000);
    assert.equal(allIncidents.data.items.length, 12);
    const nextPage = await request("/api/incidents?page=2&limit=12");
    assert.notEqual(nextPage.data.items[0].id, allIncidents.data.items[0].id);
    const keyword = await request("/api/incidents?q=fire");
    assert.ok(keyword.data.total > 0 && keyword.data.total < 1000);
    assert.ok(keyword.data.items.every(row => row.text.toLowerCase().includes("fire")));
    const dated = await request(`/api/incidents?start_date=${day}&end_date=${day}`);
    const expectedUtcDay = await db.query(`SELECT COUNT(*)::int AS count
      FROM unified_incidents_dataset WHERE article_date AT TIME ZONE 'UTC' >= $1::date
      AND article_date AT TIME ZONE 'UTC' < ($1::date + INTERVAL '1 day')`, [day]);
    assert.equal(dated.data.total, expectedUtcDay.rows[0].count);
    const detail = await request(`/api/incidents/${allIncidents.data.items[0].id}`);
    assert.equal(detail.status, 200);
    assert.equal(detail.data.incident.is_synthetic, true);
    assert.equal((await request("/api/incidents?start_date=bad")).status, 400);
    assert.equal((await request("/api/incidents?start_date=2026-02-30")).status, 400);
    const ml = await request("/api/ml-pipeline");
    assert.equal(ml.status, 200);
    assert.equal(ml.data.overview.total_records, 1000);
    assert.equal(ml.data.synthetic, true);

    const userLogin = await request("/api/auth/login", "POST", {
      email: second.email,
      password: second.password,
    });
    assert.equal(userLogin.status, 200);
    const adminToken = token;
    token = userLogin.data.token;
    assert.equal((await request("/api/auth/users")).status, 403);
    assert.equal((await request("/api/auth/logout", "POST")).status, 200);
    assert.equal((await request("/api/auth/me")).status, 401);
    token = adminToken;
    assert.equal((await request("/api/auth/users")).status, 200);
    assert.equal(
      (
        await request(`/api/auth/users/${userId}/reset-password`, "POST", {
          new_password: "NewTestPassword1!",
          confirm_password: "NewTestPassword1!",
        })
      ).status,
      200,
    );
    assert.equal(
      (await request("/api/auth/password-reset-requests")).data.items.length,
      0,
    );
  } finally {
    await new Promise((resolve) => server.close(resolve));
    await db.end();
  }
});
