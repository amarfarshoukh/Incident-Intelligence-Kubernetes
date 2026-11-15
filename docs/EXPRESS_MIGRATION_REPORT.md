# Express migration report (Phase 2)

## What was built

The existing CNRS-L React design is still the frontend. Its active pages are Login, Dashboard, Analytics Overview, Incident Trends, Incident Types, and ML Pipeline. The new backend in `backend/` uses Express and the `pg` library. It reads a small PostgreSQL database. The original Flask implementation and research files remain in `backend_old/` for reference.

```text
Browser / React frontend  →  /api requests  →  Express backend  →  PostgreSQL
       Vite (local)             proxy             port 3000        incident_demo
```

React builds the visible interface and calls the API with `fetch`. The Vite development server forwards `/api` to Express, so the browser does not need a hardcoded backend address. Later, a reverse proxy can forward the same path. Express matches the URL to a route, validates the request and login token, runs a parameterized SQL query through the PostgreSQL connection pool, and returns JSON. React uses that JSON to draw cards, charts, lists, and maps.

The database contains **1,000 invented records** created by `database/seed.sql`. They cover Lebanese locations, English/Arabic/French text, six incident categories, five threat levels, four source labels, and recent and older dates. Every row has `is_synthetic = true`; its text also says it is synthetic demonstration data. A banner appears on every active private page. The record counts are queried from PostgreSQL and are never copied into the application code. The historical FYP model percentages on the ML page are fixed reference results, labeled historical; no model is running.

## Files to explain in a presentation

| File | Purpose |
| --- | --- |
| `database/schema.sql` | Creates the incident, user, session, and password reset request tables with simple indexes and keys. |
| `database/seed.sql` | Generates reproducible demonstration records with PostgreSQL `generate_series`. A second run does not duplicate a nonempty incident table. |
| `backend/db.js` | Reads `DATABASE_URL` from the environment and creates one `pg.Pool` for database queries. |
| `backend/server.js` | Creates Express, accepts JSON, mounts routes, checks database health, and handles errors. |
| `backend/middleware/auth.js` | Looks up the bearer token's SHA-256 hash in the session table and rejects expired or revoked sessions. |
| `backend/routes/auth.js` | First-user setup, registration, login, logout, account approval, and password reset requests. Passwords use Node's built-in `crypto.scrypt` with a random salt. |
| `backend/routes/dashboard.js` | Uses SQL `COUNT`, `GROUP BY`, date bounds, and ordering for KPI cards, feed, map, chart, and a database-generated summary. |
| `backend/routes/analytics.js` | Uses SQL aggregates for the three Analytics tabs and applies requested date filters. |
| `backend/routes/ml.js` | Queries live demonstration dataset counts and language distribution, then supplies clearly marked historical FYP metrics. |
| `backend/test/smoke.test.js` | A Node test of the main API flows against a disposable `incident_demo_test` database. |
| `frontend/src/services/apiFetch.js` | Small `fetch` wrapper that adds the saved bearer token to private API calls. |
| `frontend/src/App.jsx` | Checks `/api/auth/me` before showing private routes. |
| `frontend/src/pages/LoginPortal.jsx` | Existing login design wired to Express authentication routes. |
| `frontend/src/components/TopNavbar.jsx` | Existing header appearance, active navigation, logout, and first-user account requests. |
| `frontend/src/layouts/MainLayout.jsx` | Shared layout and synthetic data notice. |
| `frontend/src/pages/Dashboard.jsx`, `ML.jsx`, `Analytics.jsx` | Existing page designs connected to the new API. |
| `frontend/src/analytics/OverviewPage.jsx`, `IncidentTrendsPage.jsx`, `IncidentTypesPage.jsx` | Existing chart pages connected to the new Analytics endpoints. |
| `frontend/vite.config.js` | Local `/api` proxy to Express port 3000. |

Other inactive Analytics reference components had their old localhost:5000 URLs changed to portable `/api` URLs. `.gitignore` excludes local database test files. No file in `backend_old/` was changed.

The active Analytics menu has only the three implemented tabs. Other FYP files remain as references, but their links and buttons are removed from active navigation. Notifications, scraping, data export, semantic search, Ollama, live model training/inference, and the full research database are unavailable in this assignment version. The Dashboard summary is computed from SQL and explicitly says it is not an AI response.

## Database and SQL

`unified_incidents_dataset` stores text, language, category, subcategory, threat, location, coordinates, source, date, and the synthetic flag. `app_users` stores user profiles and salted password hashes. `app_sessions` stores **hashes** of random login tokens and 12-hour expiration times. `password_reset_requests` stores requests for first-user review. Foreign keys connect sessions to users. No PostGIS extension is needed because the supplied coordinates are enough for Leaflet markers.

Examples of the queries:

- `SELECT COUNT(*) ... WHERE article_date > $1 AND article_date <= $2` counts dashboard incidents for Hour, Day, or Week. The bounds are relative to the newest demonstration record.
- `GROUP BY incident_subcategory` produces category counts.
- `GROUP BY threat_level` produces the threat chart.
- `date_trunc('day', article_date)` groups records on a timeline.
- `COUNT(DISTINCT location_name)` counts affected places.
- `EXTRACT(HOUR FROM article_date)` produces the 24-hour distribution.

`$1` and `$2` are parameters supplied separately to `pg`. This keeps user input out of the SQL text. The trend granularity is selected from a fixed list before it is inserted into a SQL expression.

## Authentication flow

On a fresh database, `GET /api/auth/status` tells the login page that first-user setup is needed. The form sends `POST /api/auth/bootstrap`. A database table lock allows exactly one first user, who is approved automatically. Later registration creates pending accounts, which that first user can approve from **Account requests** in the header. A forgotten-password submission creates a request; the first user can reset the password there. This is a local handoff, not an email reset service.

Login verifies the salted `scrypt` hash. The backend generates a random token, stores only its SHA-256 hash with a 12-hour expiry, and returns the token to React. React saves it in localStorage and sends `Authorization: Bearer <token>`. Each private request checks the session and user in PostgreSQL. Logout revokes the session. The route guard in React improves navigation, but server protection is the actual security boundary. The first-user approval and reset routes check first-user privilege on the server.

## REST API

| Method and path | Result |
| --- | --- |
| `GET /api/health` | Database connection status. |
| `GET /api/auth/status` | Whether first-user setup is needed. |
| `POST /api/auth/bootstrap` | Create the first approved user. |
| `POST /api/auth/register` | Request a later account. |
| `POST /api/auth/login` | Verify password and issue a session token. |
| `GET /api/auth/me` | Verify the token and return the user. |
| `POST /api/auth/logout` | Revoke the session. |
| `POST /api/auth/forgot-password` | Save a reset request. |
| `GET /api/auth/users` | First-user account list. |
| `POST /api/auth/users/:id/approve` | First-user approval. |
| `GET /api/auth/password-reset-requests` | First-user pending reset requests. |
| `POST /api/auth/users/:id/reset-password` | First-user password reset and session revocation. |
| `GET /api/dashboard?period=hour|day|week` | Dashboard data. |
| `POST /api/dashboard/assistant` | SQL-generated summary. |
| `GET /api/analytics/overview` | Summary, hours, geography, monthly counts. |
| `GET /api/analytics/incident-trends` | Date, threat, category, and comparison trends. |
| `GET /api/analytics/incident-types` | Category distribution, severity, and comparison. |
| `GET /api/ml-pipeline` | Dataset statistics and historical FYP reference metrics. |

All routes except health, status, registration, login, first-user setup, and forgot-password require a valid session. Reading data uses GET. Actions and forms use POST. Responses are JSON.

### API examples

After starting the app, a PowerShell GET request:

```powershell
Invoke-RestMethod http://localhost:3000/api/health
```

A POST example after signing in and copying the token from the login response:

```powershell
$login = Invoke-RestMethod -Method Post -Uri http://localhost:3000/api/auth/login -ContentType 'application/json' -Body '{"email":"you@example.com","password":"your-password"}'
Invoke-RestMethod -Uri http://localhost:3000/api/dashboard?period=day -Headers @{Authorization = "Bearer $($login.token)"}
Invoke-RestMethod -Method Post -Uri http://localhost:3000/api/dashboard/assistant -Headers @{Authorization = "Bearer $($login.token)"} -ContentType 'application/json' -Body '{"question":"daily summary","period":"day"}'
```

## Run locally on Windows PowerShell

These commands assume Node.js and PostgreSQL are installed, PostgreSQL is running on port 5432, and its administrator user is `postgres`. Use the PostgreSQL version/path installed on your laptop. Start its Windows service first if it is stopped. The scripts do not need Flask, Python, Ollama, model files, or the original research database.

```powershell
Set-Location 'C:\Users\user\OneDrive - Lebanese University\Documents\GitHub\Incident-Intelligence-DevOps'
$psql = 'C:\Program Files\PostgreSQL\18\bin\psql.exe'
& $psql -h localhost -U postgres -d postgres -W -c 'CREATE DATABASE incident_demo'
& $psql -h localhost -U postgres -d incident_demo -W -v ON_ERROR_STOP=1 -f database/schema.sql
& $psql -h localhost -U postgres -d incident_demo -W -v ON_ERROR_STOP=1 -f database/seed.sql
Copy-Item backend/.env.example backend/.env
notepad backend/.env
```

In `backend/.env`, replace `YOUR_PASSWORD` with the PostgreSQL password. If the password contains URL punctuation such as `@`, URL-encode it in the connection string. The `.env` file is ignored by Git. Then open two PowerShell windows:

```powershell
# Window 1
Set-Location 'C:\Users\user\OneDrive - Lebanese University\Documents\GitHub\Incident-Intelligence-DevOps\backend'
npm ci
npm start
```

```powershell
# Window 2
Set-Location 'C:\Users\user\OneDrive - Lebanese University\Documents\GitHub\Incident-Intelligence-DevOps\frontend'
npm ci
npm run dev
```

Open the URL printed by Vite (usually `http://localhost:5173`). On the first run, create the first user on the existing login page. The seed script may be run again without duplicating rows. The new database name and password are laptop-specific and are not committed.

To reproduce the smoke test, create a separate database named `incident_demo_test`, run the same schema and seed files against it, set `DATABASE_URL` to that test database for the test command, and run `npm test` inside `backend/`. The test checks the database name before it runs and clears only the **test database's** user, session, and reset-request tables.

## Verification performed

- Backend `npm install --no-audit --no-fund`: passed, 80 packages installed.
- A temporary local PostgreSQL 18 database was initialized with UTF-8 encoding. `schema.sql` completed and `seed.sql` inserted exactly 1,000 records; all 1,000 have `is_synthetic = true`.
- `npm test --prefix backend` passed against a separate disposable `incident_demo_test` database. It checked health, first-user setup, registration approval, password verification, session protection, logout, reset requests, Hour/Day/Week dashboard routes, SQL summary, three Analytics routes, date validation, and ML counts.
- `npm run build` in `frontend/`: passed. Vite reported a large JavaScript chunk and an old Browserslist data warning; neither stopped the build.
- `node --check` on the new backend files and `git diff --check`: passed.
- Browser checks at 1366 px and 390 px: Login, Dashboard, Analytics Overview, Incident Trends, Incident Types, ML Pipeline, header navigation, and first-user account requests rendered. The active pages had no document-level horizontal overflow at 390 px. The Dashboard map loaded OpenStreetMap tiles with the dark style and plotted demonstration markers.

## Limits for this phase

The maps use external map tiles, so the base map needs internet access. The app uses invented records and historical ML reference metrics; it does not produce real operational alerts or live predictions. Registration and password reset are local first-user workflows with no email delivery. Docker images, multi-service deployment, registry publishing, and AWS are reserved for later phases.

## Questions my professor might ask

1. **Why React?** It updates cards, charts, filters, and navigation in the browser without reloading a whole page for every change.
2. **Why Node.js?** It lets us run the backend in JavaScript, the same language as our React frontend, with a small runtime.
3. **What is Express.js?** It is a Node.js library that maps HTTP paths and methods to functions. For example, `GET /api/dashboard` runs the dashboard route.
4. **What is an API?** It is a defined way for two programs to communicate. Here the browser asks for data and Express returns JSON.
5. **What does REST mean here?** We use familiar HTTP methods and resource paths: GET reads, POST creates or performs an action.
6. **What is PostgreSQL?** A relational database that stores rows in tables and uses SQL for queries, grouping, and filtering.
7. **How does React reach Express?** React calls `fetch('/api/...')`. During development, Vite forwards that request to Express on port 3000.
8. **How does Express reach PostgreSQL?** The `pg.Pool` in `db.js` uses `DATABASE_URL`; route functions call `db.query(sql, values)`.
9. **How are the dashboard counts made?** SQL `COUNT`, `GROUP BY`, and a selected date range calculate them from incident rows each time.
10. **How does login work?** The server checks a salted password hash, issues a random token, stores its hash and expiry, then checks that session for private requests.
11. **Why use environment variables?** They keep the database address and password outside committed source code and allow different settings on another computer.
12. **Why separate frontend, backend, and database services later?** Each has a different job and can be started, configured, or replaced independently.
13. **Why use Docker in the next phase?** It will package the runtime and dependencies so the same setup can be started on Windows, Ubuntu, or EC2.
14. **What is an image versus a container?** An image is the saved recipe/files; a container is a running instance made from that image.
15. **Is the data real, and does the ML page run models?** No. The 1,000 incidents are synthetic; the ML counts come from those rows, while labeled percentages are historical FYP results.
