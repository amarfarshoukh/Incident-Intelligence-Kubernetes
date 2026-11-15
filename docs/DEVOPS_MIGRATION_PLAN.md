# DevOps Migration Inspection Report

**Repository:** `Incident-Intelligence-DevOps`  
**Inspection date:** 2026-11-15  
**Scope:** Read-only inspection of the existing application, followed by creation of this report only. No application, Docker, database, or source files were changed.

## Finding labels

- **Confirmed** means the finding is directly supported by a file or directory in this checkout.
- **Inferred** means it is derived from SQL queries, frontend field access, or runtime configuration because the original database schema/data is absent.
- **Proposed** means it is a migration recommendation and does not describe the current repository.

## Executive recommendation

**Proposed:** Preserve the React application and its visual components, keep `backend_old/` unchanged as the Flask reference implementation, and build a new lightweight Express API in the currently empty `backend/` directory. Use a compact, reproducible PostgreSQL database initialized by files in the currently empty `database/` directory. The first graded version should make Login, Dashboard, Analytics, and ML Pipeline genuinely functional, while deferring the very large AI Assistant, semantic Intelligence Explorer, mutable Admin data tools, and shapefile export.

This is the lowest-risk path because the core Dashboard and several Analytics views are ordinary SQL aggregations over one table. They do not require trained models. The original AI/semantic stack, by contrast, references several gigabytes of local artifacts and an external Ollama service.

The current checkout is **not runnable through its root Compose file**: `docker-compose.yml` builds `./backend`, but `backend/` is empty; it defines no database service; and it relies on a host-specific external database and Windows bind mount. See [docker-compose.yml](../docker-compose.yml), [backend/](../backend/), and [database/](../database/).

---

## 1. Existing architecture

### 1.1 Confirmed repository layout

| Path | Confirmed contents and role |
|---|---|
| `frontend/` | React 19 + Vite 8 single-page application, Tailwind/PostCSS styling, React Router, Leaflet/React-Leaflet, Lucide and React Icons. See [frontend/package.json](../frontend/package.json). |
| `backend/` | Empty. The root Compose file nevertheless uses it as the backend build context. |
| `backend_old/` | The only complete Flask implementation. It contains `app.py`, route modules, a Python Dockerfile, requirements, ignored runtime data, and file-backed admin/notification state. See [backend_old/app.py](../backend_old/app.py) and [backend_old/routes](../backend_old/routes). |
| `backend_old/data/` | Present locally but ignored by Git; approximately 7.98 GiB. It includes GeoJSON, keywords, model files, semantic indexes, embeddings, and other runtime artifacts. It is not a portable source-controlled dependency. |
| `reference/flask_backend/` | Empty; it is not the Flask reference despite its name. |
| `database/` | Empty. There are no SQL schema, migration, dump, or seed files in the repository. |
| `docker/` | Empty. Docker assets currently live at the root and inside `frontend/` and `backend_old/`. |
| `geospatial/` | About 317 MiB of tracked GeoJSON. It has Arabic, English, and French trees plus a duplicate backup tree. See [geospatial/](../geospatial/). |
| `keywords/` | Multilingual taxonomy/location keyword files and Python casualty-extraction helpers. See [keywords/](../keywords/). |
| `reference_ml/` | Three Layer 1.5 pickle models, about 7.4 MiB. `reference_ml/ml_connector/` is empty. |
| `scripts/` | Historical Docker/path-patching and runtime-copy scripts targeted at the old project layout. Several assume `backend/` already contains Flask. See [scripts/README_DOCKER_FAST.md](../scripts/README_DOCKER_FAST.md). |

`backend_old/models/`, `backend_old/services/`, and `backend_old/utils/` are also empty. The backend logic is concentrated in the route modules rather than separated into controllers/services/models.

### 1.2 Confirmed runtime architecture represented by the source

```text
Browser
  -> React/Vite UI
  -> Nginx in the frontend image
       /       -> static React build
       /api/*  -> backend:5000/api/*
  -> Flask/Gunicorn reference backend
  -> external PostgreSQL database via DATABASE_URL
  -> optional local GeoJSON/keyword/model/index files
  -> optional host Ollama/Qwen service
```

The Nginx proxy is defined in [frontend/nginx.conf](../frontend/nginx.conf). The Flask blueprints and `/api` prefixes are registered in [backend_old/app.py](../backend_old/app.py). Database configuration is environment-driven with a host-specific fallback in [backend_old/config.py](../backend_old/config.py).

### 1.3 Important architectural mismatches

- **Confirmed:** The root Compose architecture has only `frontend` and `backend`; the assignment requires `frontend`, `backend`, and `database` services.
- **Confirmed:** The Compose backend points at empty `backend/`, while the Flask Dockerfile is under `backend_old/`.
- **Confirmed:** The database is expected to exist outside Compose. No reproducible database artifacts are provided.
- **Confirmed:** The frontend image is served by Nginx on container port 80 but published as host port 8080. AWS requires the website on public HTTP port 80.
- **Confirmed:** The root Compose file uses a developer-specific absolute Windows bind mount, so it is not portable to Ubuntu, EC2, another Windows account, or CI.
- **Confirmed:** The frontend mixes relative `/api` requests with hard-coded `http://localhost:5000/api/...` requests. Only the relative form uses the Nginx proxy correctly.

---

## 2. Existing frontend

### 2.1 Routing, navigation, and components

Routes are declared in [frontend/src/App.jsx](../frontend/src/App.jsx). The active application navigation is in [frontend/src/components/TopNavbar.jsx](../frontend/src/components/TopNavbar.jsx). `MainLayout` wraps protected routes with that top navigation. `Sidebar.jsx` exists but is not used by the active layout; its Dashboard link points to `/`, which currently redirects to Login. `Navbar.jsx` is empty.

The application uses no dedicated hooks directory. API calls are embedded in page/components rather than centralized. [frontend/src/services/api.js](../frontend/src/services/api.js) is unused and imports `axios`, but `axios` is not declared in `package.json`; this currently does not affect pages because nothing imports that service.

### 2.2 Page inventory

| Route/view | Navigation | Confirmed behavior | Data/API dependency | Assignment usefulness |
|---|---|---|---|---|
| `/login` | Root redirect | Login, first-user bootstrap, registration request, forgot-password request; saves bearer token/user in local storage. | Auth API + PostgreSQL auth tables. | High; keep. |
| `/dashboard` | Top nav | Period switcher, KPI cards, incident feed, category/threat charts, Leaflet map, top locations, status, mini-assistant. | `/api/dashboard` and `/api/dashboard/assistant`; unified incidents DB; optional Layer 8 and AI. | Highest; preserve UI and implement a SQL-only core. |
| `/map` | Top nav | Embeds and refreshes an external Surge-hosted map in an iframe. | Internet and third-party deployment, not this backend/database. | Keep as optional view, but do not count as the core database demonstration. |
| `/intelligence` | Top nav | Multilingual query, filters, investigation summary, entities/evidence, similar incidents, map and history. | Unified DB plus optional Layers 8/9/10/11/12, model, and Ollama behavior. | Visually valuable but high-cost; defer or implement a clearly labeled SQL-only search later. |
| `/assistant` | Top nav | Multi-chat UI, local chat history, language choice, prepared questions, structured results. | `/api/aiassistant/ask`; DB, multiple models/indexes, sentence transformers, and optional Ollama. | Defer for the lightweight assignment build. |
| `/analytics` | Top nav | Internal tab navigation for eight enabled views. | Primarily PostgreSQL; several hard-code browser `localhost:5000`. | Highest; preserve selected tabs. |
| `/ml` | Top nav | Pipeline overview, layer cards, language distribution, workflow, reported accuracy/retrieval metrics. | `/api/ml-pipeline`; DB counts plus many hard-coded report metrics. It does not execute training. | Good third functional page if explicitly described as pipeline status, not live ML training. |
| `/admin` | Conditional top nav | Authenticated CRUD over taxonomy keyword files and GeoJSON locations, including delete/restore. | Auth DB + mutable local files and admin logs. | Defer; risky and host-path-dependent. |
| `/pipeline` | Route only; no current top-nav entry | Static operational-control cards. Buttons have no handlers. | None. | Placeholder; cannot be claimed as functional. |
| `/timeline` | Route only | Static seven-step workflow list. | None. | Informational only. |
| `/knowledge` | Route only | Static examples; search input has no state/handler. | None. | Placeholder. |
| `/quality` | Route only | Static counts and control list. | None. | Placeholder. |

### 2.3 Analytics view inventory

The Analytics container is [frontend/src/pages/Analytics.jsx](../frontend/src/pages/Analytics.jsx).

| Analytics tab | Enabled in UI | Interactivity and backend |
|---|---:|---|
| Overview | Yes | Date range, summary KPIs, hourly distribution, map density, year/month comparisons; `/analytics/overview`. |
| Incident Trends | Yes | Date range, comparison year, granularity, trends/heatmaps/peaks; `/analytics/incident-trends`. |
| Incident Types | Yes | Date range, comparison and type filters; `/analytics/incident-types`. |
| Geospatial Analysis | Yes | Date/type/threat/border filters, Leaflet, hotspots and clustering; `/analytics/geospatial`. |
| Heatmaps | Yes | Range/threat/language controls, timeline playback, Leaflet heatmap; `/analytics/heatmap`. |
| Correlations | Yes | Date/filter controls, correlation matrix, event/source network; `/analytics/correlation` and `/correlation/meta`. |
| Data Sources | Yes | Search/filter/view/edit/hide/reset sources; `/analytics/datasources*`. |
| GIS Data Export | Yes | Filter, estimate, language selection, CSV/SHP download and authorization flow; `/analytics/gis-export*`. |
| Temporal Analysis | No | Source exists and calls `/analytics/temporal*`, but import/tab are commented out. A dormant conditional still references `TemporalPage`. |
| Risk Assessment | No | Source exists and calls `/analytics/risk*`, but import/tab are commented out. A dormant conditional still references `RiskPage`. |

### 2.4 Frontend-backend portability findings

- **Confirmed:** Dashboard, Login, Admin, Intelligence Explorer, AI Assistant, ML Pipeline, notifications, and protected-layout checks use relative `/api` URLs.
- **Confirmed:** Every enabled Analytics tab except none uses one or more hard-coded `http://localhost:5000` URLs; these must become relative `/api/analytics/...` or use one environment-aware API client before Docker/EC2 deployment. See [frontend/src/analytics](../frontend/src/analytics).
- **Confirmed:** The live map is external (`lebanon-weekly-incidents.surge.sh`), while Leaflet maps use OpenStreetMap, CARTO, Esri, and Google Maps links. An internet connection and the providers' availability/terms remain external dependencies.
- **Confirmed:** Most complex desktop screens use fixed full-screen layouts and have little or no responsive breakpoint logic. The top navigation hides overflow rather than offering a mobile menu. The UI is visually rich, but assignment-level responsiveness is not yet demonstrated.

### 2.5 Authentication findings

- **Confirmed strength:** The Flask auth implementation hashes passwords, applies a password policy, hashes random session tokens before storage, expires/revokes sessions, supports approval levels, and applies login lockout. See [backend_old/routes/auth.py](../backend_old/routes/auth.py).
- **Confirmed critical gap:** `ProtectedLayout` treats any matching local/session-storage value as proof of authentication. If no value exists, it calls `/api/auth/status` and accepts `json.success === true`; the Flask status route always returns `success: true` without authenticating a bearer token. Therefore the client route guard is bypassable by design.
- **Confirmed:** The main Dashboard, Analytics, Intelligence, ML, AI Assistant, and notification routes are not protected by a common auth middleware. Admin and user-management routes are protected; GIS downloads perform their own authorization checks.
- **Confirmed:** Global Flask CORS is unrestricted, and AI Assistant responses explicitly use `Access-Control-Allow-Origin: *`.

---

## 3. Flask API inventory and React compatibility

Difficulty legend: **L** = direct Express translation; **M** = stateful/auth/file/query work; **H** = model, geospatial export, or complex hybrid search.

### 3.1 React-consumed endpoints

| Existing Flask endpoint | Method | React consumer | Input | Expected output | Database dependency | Difficulty |
|---|---|---|---|---|---|---:|
| `/api/auth/status` | GET | `App.jsx`, `LoginPortal.jsx` | None | `{success,user_count,bootstrap_required}`; currently not an authenticated-session status | Auth tables | L |
| `/api/auth/bootstrap` | POST | `LoginPortal.jsx` | name, email, profession, password, confirmation | token + serialized Level 1 user | Auth tables | M |
| `/api/auth/register` | POST | `LoginPortal.jsx` | Registration form | approval-pending user/message | Auth tables | M |
| `/api/auth/login` | POST | `LoginPortal.jsx` | email/password | bearer token + serialized user | Auth/session tables | M |
| `/api/auth/forgot-password` | POST | `LoginPortal.jsx` | email | pending reset request/message | Auth/reset tables | M |
| `/api/auth/me` | GET | `TopNavbar.jsx` | Bearer token | `{success,user}` | Auth/session tables | M |
| `/api/auth/logout` | POST | `TopNavbar.jsx` | Bearer token | success/message | Auth/session tables | M |
| `/api/auth/users` | GET | `TopNavbar.jsx` user modal | Bearer token | `{success,users}` | Auth tables | M |
| `/api/auth/users/:id` | PATCH | `TopNavbar.jsx` user modal | `is_active` and/or supported fields | updated user | Auth tables | M |
| `/api/auth/users/:id/approve` | POST | `TopNavbar.jsx` user modal | privilege level, admin flag | approved user | Auth tables | M |
| `/api/auth/users/:id/authorize-admin` | POST | `TopNavbar.jsx` user modal | `can_access_admin` | updated user | Auth tables | M |
| `/api/auth/users/:id/reset-password` | POST | `TopNavbar.jsx` user modal | new password + confirmation | success/user | Auth tables | M |
| `/api/auth/password-reset-requests?status=pending` | GET | `TopNavbar.jsx` user modal | status query | `{success,items}` | Reset table | M |
| `/api/auth/password-reset-requests/:id/clear` | POST | `TopNavbar.jsx` user modal | Bearer token | success/message | Reset table | M |
| `/api/auth/download-requests?status=pending` | GET | `TopNavbar.jsx` user modal | status query | `{success,items}` | Download authorization table | M |
| `/api/auth/download-requests/:id/decision` | POST | `TopNavbar.jsx` user modal | `decision` | updated request/message | Download authorization table | M |
| `/api/notifications?limit=50` | GET | `TopNavbar.jsx` | limit, optional bearer token | items, unread count, total | File logs; auth optional | M |
| `/api/notifications/read-all` | POST | `TopNavbar.jsx` | optional bearer token | success + zero unread | File state | M |
| `/api/notifications/read/:id` | POST | `TopNavbar.jsx` | notification id | success/message | File state | M |
| `/api/dashboard?period=...` | GET | `Dashboard.jsx` | `hour`, `day`, or `week` | period, KPIs, live feed, categories, threats, locations, time series, markers, status | `unified_incidents_dataset`; Layer 8 optional | M |
| `/api/dashboard/assistant` | POST | `Dashboard.jsx` | question, period, AI flag | answer/source/period/cards | Unified DB; optional AI Assistant | H if full AI, L/M for SQL-only brief |
| `/api/intelligence/meta` | GET | `IntelligenceExplorer.jsx` | None | dates/examples/recent investigations/layer availability | Unified DB; optional Layer 8/9/12 | H |
| `/api/intelligence/search` | POST | `IntelligenceExplorer.jsx` | query, display language, dates, category, fast mode/current id | investigation, entities, evidence, summary, cluster, matches | Unified DB + optional Layer 8/9/10/11/12, model, Ollama | H |
| `/api/aiassistant/ask` | POST | `AIAssistant.jsx` | question, session id, Qwen flag, display language | answer, intelligence, top matches, UI metadata | Unified DB + large model/index files + optional Ollama | H |
| `/api/ml-pipeline` | GET | `ML.jsx` | None | overview, language counts, table status, layer/report metrics, workflow | Unified/layer table counts; many metrics are static fallback values | L/M |
| `/api/admin/summary` | GET | `Admin.jsx` | Bearer token | file/taxonomy/location/deletion counts | Auth DB + local files | M |
| `/api/admin/geojson-files` | GET | `Admin.jsx` | Bearer token | available GeoJSON files | Auth DB + GeoJSON files | M |
| `/api/admin/locations` | GET/POST/DELETE | `Admin.jsx` | GET filters/paging; write/delete JSON payloads | rows/pagination or mutation result | Auth DB + mutable GeoJSON/files | H |
| `/api/admin/locations/deleted` | GET | `Admin.jsx` | active-only flag | deleted items | Auth DB + JSON logs | M |
| `/api/admin/locations/restore` | POST | `Admin.jsx` | restore id | mutation result | Auth DB + backups/logs/GeoJSON | H |
| `/api/admin/taxonomy` | GET/POST/DELETE | `Admin.jsx` | GET filters/paging; write/delete taxonomy payloads | rows/pagination or mutation result | Auth DB + keyword files | H |
| `/api/admin/taxonomy/deleted` | GET | `Admin.jsx` | active-only flag | deleted items | Auth DB + JSON logs | M |
| `/api/admin/taxonomy/restore` | POST | `Admin.jsx` | restore id | mutation result | Auth DB + backups/logs/keyword files | H |
| `/api/analytics/overview` | GET | `OverviewPage.jsx` | optional start/end dates | summary, hourly counts, density/heatmap, monthly comparisons | Unified DB | L |
| `/api/analytics/incident-trends` | GET | `IncidentTrendsPage.jsx` | start/end, granularity, compare year | metadata, type/threat trends, heatmap, seasons, peaks | Unified DB | M |
| `/api/analytics/incident-types` | GET | `IncidentTypesPage.jsx` | start/end, compare year | metadata, type counts/time series, matrix, growth/emerging/declining | Unified DB | M |
| `/api/analytics/geospatial` | GET | `GeospatialPage.jsx` | dates, border, type, threat, density mode | hotspots, regions, points, clusters, border distances | Unified DB; optional Layer 8; sklearn clustering | M/H |
| `/api/analytics/heatmap` | GET | `HeatmapsPage.jsx` | range/dates/threat/language controls | metadata, map blobs/hotspots/timeline/language labels | Unified DB + GeoJSON alias/KB files | M/H |
| `/api/analytics/correlation/meta` | GET | `CorrelationPage.jsx` | None | default/latest dates | Unified DB | L |
| `/api/analytics/correlation` | GET | `CorrelationPage.jsx` | start/end dates | matrix, network, source reliability | Unified DB; Layer 9 contributes if available | M |
| `/api/analytics/datasources` | GET | `DataSourcesPage.jsx` | None | summary cards, type/status series, sources | Unified DB + registry overrides | M |
| `/api/analytics/datasources/:key` | PUT | `DataSourcesPage.jsx` | display name, reliability, feed URL | success/message | Unified DB + registry table | M |
| `/api/analytics/datasources/:key/remove` | POST | `DataSourcesPage.jsx` | source key | hidden status/message | Registry table | M |
| `/api/analytics/datasources/reset` | POST | `DataSourcesPage.jsx` | None | reset message | Registry table | L |
| `/api/analytics/gis-export` | GET | `GISExport.jsx` | optional bearer token | defaults, type/source options, Layer 9 flag, download policy | Unified/Layer 9/auth tables | M |
| `/api/analytics/gis-export/estimate` | POST | `GISExport.jsx` | data mode, dates, types, sources, languages/options | count and estimated size | Unified/Layer 9 DB | M |
| `/api/analytics/gis-export/languages` | POST | `GISExport.jsx` | selected filters/data mode | available language counts/options | Unified/Layer 9 DB | M |
| `/api/analytics/gis-export/download/csv` | POST | `GISExport.jsx` | filters/options + bearer token | downloadable CSV/ZIP or authorization request | Unified/Layer 9/auth tables | H |
| `/api/analytics/gis-export/download/shp` | POST | `GISExport.jsx` | filters/options + bearer token | downloadable shapefile ZIP or error | PostGIS data + GeoPandas/Shapely + auth | H |

### 3.2 Implemented but not currently consumed by active React code

| Endpoint(s) | Method | Purpose/output | Dependency | Migration recommendation |
|---|---|---|---|---|
| `/api/auth/change-password` | POST | Authenticated password update | Auth DB | Keep in Express security API even though current UI does not expose it. |
| `/api/auth/users` | POST | Level 1 creates a user | Auth DB | Optional phase 2. |
| `/api/auth/users/:id` | DELETE | Deactivates a user | Auth DB | Optional; prefer soft deactivation semantics. |
| `/api/auth/password-reset-requests/clear-by-email` | POST | Clears matching reset requests | Auth DB | Optional. |
| `/api/auth/download-requests` | POST | Authenticated explicit download request | Auth DB | Keep only if GIS export is migrated. |
| `/api/intelligence/recent` | GET | Recent Layer 9 investigations | Layer 9 | Defer with Intelligence Explorer. |
| `/api/ml-pipeline/layers` | GET | Layer definitions only | Mostly static | Can be folded into `/ml-pipeline`. |
| `/api/admin/change-log` | GET | Last 100 file admin actions | Auth DB + file logs | Defer with Admin. |
| `/api/notifications/create` | POST | Creates a file-backed event notification | File state | Replace with DB-backed notification creation only if needed. |
| `/api/analytics/temporal`, `/temporal/filters` | GET | Temporal charts and filter lists | Unified DB | Source exists but UI tab is disabled; optional phase 2. |
| `/api/analytics/risk`, `/risk/filters` | GET | Risk view/filter data | Unified DB + Layer 8 pickle | Source exists but UI tab is disabled; defer. |
| `/api/aiassistant/preview`, `/context/clear`, `/health`, `/resources/load` | POST/GET | Preview, session clearing, diagnostics, resource loading | AI files/models | Defer. Do not expose resource loading publicly. |
| `/api/aiassistant/analytics/categories`, `/threats`, `/locations`, `/latest`, `/trends`, `/hotspots`, `/emerging-locations`, `/report`, `/report/download` | GET | Assistant-specific SQL analytics/reporting | Unified DB, optional models | Defer; equivalent core analytics already exists. |
| `/api/api/aiassistant/...` aliases | GET/POST | Accidental double-`/api` aliases caused by blueprint prefix plus route literals | Same as AI endpoints | Do not reproduce in Express; keep one canonical `/api/aiassistant/...` contract. |

### 3.3 Required Express endpoint set

**Proposed graded core (P0):**

| Express endpoint | Why it is required |
|---|---|
| `GET /api/health` | Container health check and API demonstration. Return service and DB readiness without secrets. |
| `GET /api/auth/status` | Return bootstrap state and, when a bearer token is supplied, a real `authenticated` boolean. |
| `POST /api/auth/bootstrap`, `/register`, `/login`, `/logout`; `GET /api/auth/me` | Preserve Login UI and enforce real server-side authentication. |
| `GET /api/dashboard` | Preserve the strongest original page with real DB aggregation. |
| `POST /api/dashboard/assistant` | Implement only deterministic SQL-based operational summaries initially; no model/Ollama requirement. |
| `GET /api/analytics/overview` | Preserve the Overview analytics tab. |
| `GET /api/analytics/incident-trends` | Preserve trends with real database filters. |
| `GET /api/analytics/incident-types` | Preserve type analysis with real database filters. |
| `GET /api/ml-pipeline` | Preserve ML Pipeline UI using actual DB counts and clearly labeled static project metrics. |

This provides at least three functional protected views—Dashboard, Analytics, and ML Pipeline—plus Login, working navigation, API usage, and database communication.

**Proposed P1:** Geospatial/Heatmap/Correlation/Data Sources, notifications, Level 1 user management, and a lightweight SQL-only Intelligence search.

**Proposed deferred:** Full AI Assistant, semantic indexes/embeddings, Ollama, mutable GeoJSON/taxonomy Admin, Layer 9/10/11/12 integration, shapefile export, and risk-model behavior.

---

## 4. Database analysis

### 4.1 Confirmed configuration and availability

- Flask uses `DATABASE_URL` through Flask-SQLAlchemy/psycopg2. A host-specific fallback exists and must not be used in the new backend.
- `database/` is empty and the repository contains no `.sql`, `.dump`, `.backup`, `.csv`, or other database seed/export artifact outside ignored runtime data.
- The GeoJSON files are geographic reference layers, not a replacement for the incident database.
- Therefore this checkout does **not** contain enough information to reproduce the original research database.

### 4.2 Inferred tables

| Table | Inferred purpose | Source evidence |
|---|---|---|
| `unified_incidents_dataset` | Primary raw/normalized incident table used by nearly all pages. | Constants/SQL throughout [backend_old/routes](../backend_old/routes). |
| `layer9_event_summaries` | Fused events with summaries, counts, sources, threat/confidence and geometry. | Intelligence, Dashboard, Correlation and GIS export routes. |
| `layer10_translation_training_pairs` | Multilingual translation/training pairs. | Intelligence and ML Pipeline table checks. |
| `layer11_retrieval_results` | Retrieval results/evaluation. | Intelligence and ML Pipeline table checks. |
| `layer12_assistant_results` | Assistant evaluation rows. | ML Pipeline table checks. |
| `data_source_registry` | UI overrides for source name, reliability, feed URL and hidden state; created at runtime by Flask. | [backend_old/routes/analytics/datasource.py](../backend_old/routes/analytics/datasource.py). |
| `app_users` | User profile, password hash, role/approval/admin flags, lockout and audit timestamps. | [backend_old/routes/auth.py](../backend_old/routes/auth.py). |
| `app_sessions` | Hashed bearer token sessions with expiry/revocation and client metadata. | Same auth module. |
| `password_reset_requests` | Admin-mediated reset requests. | Same auth module. |
| `download_authorization_requests` | Level 3 GIS download approval workflow. | Auth and GIS export modules. |

The auth models store user IDs as integers but do not declare ORM foreign-key relationships. Relationships to layer tables are also not documented by a schema file.

### 4.3 Inferred primary incident columns

The queries require at least:

`id`, `article_date`, `is_incident`, `language`, `incident_category`, `incident_subcategory`, `threat_level`, `severity_level`, `location_name`, `location_id`, `latitude`, `longitude`, `admin_level`, `admin_loc_score`, `source`, `source_type`, `text`, `casualties`, `medical_tags`, `actor_tags`, `created_at`, `needs_translation`, and optional `geom`.

PostGIS is directly used by GIS export through `ST_AsText(geom)`. Most Dashboard and core Analytics queries can run on normal latitude/longitude columns, so PostGIS is not required for the smallest core queries, but keeping a PostGIS database satisfies the original architecture and makes later GIS work possible.

### 4.4 Proposed reproducible database

Create versioned initialization/migration assets under `database/`:

1. Enable PostGIS if the selected image supports it.
2. Create a deliberately reduced `unified_incidents_dataset` schema containing only fields needed by P0/P1 endpoints.
3. Create auth/session tables with real foreign keys and indexes.
4. Add indexes on `article_date`, `is_incident`, `incident_subcategory`, `threat_level`, `location_name`, `source`, and `language`; add a spatial index only if `geom` is included.
5. Add a small deterministic seed dataset suitable for coursework. Use synthetic or explicitly approved/anonymized records; do not copy the original multi-gigabyte research dataset by default.
6. Make the seed large and varied enough to demonstrate date filters, multiple categories/threats/languages/locations/sources, and non-empty maps/charts.

**Assumption requiring confirmation during implementation:** the university assignment does not require the original production incident corpus. The supplied repository does not include it reproducibly, so a compact demonstration dataset is the only portable default.

---

## 5. Docker compatibility assessment

### 5.1 Current containers, ports, volumes, and network

| Item | Confirmed current state |
|---|---|
| Frontend image | Multi-stage `node:22-alpine` build, then `nginx:1.27-alpine`; `npm install` and Vite build. See [frontend/Dockerfile](../frontend/Dockerfile). |
| Backend image | Flask/Gunicorn Dockerfile exists only under `backend_old/`; large scientific/AI dependency set. See [backend_old/Dockerfile](../backend_old/Dockerfile) and [backend_old/requirements.txt](../backend_old/requirements.txt). |
| Compose services | `frontend` and `backend` only. No database. |
| Ports | Frontend `8080:80`; backend `5000:5000`. |
| Network | Compose-generated default bridge network; service DNS name `backend`. |
| Volumes | Source bind mounts plus `admin_work`, `models`, and a developer-specific absolute Windows Incident_Project path. |
| Environment | Root `.env.example` is empty; Compose requires `.env`. A more complete historical example is under `scripts/`, but it describes Flask/AI rather than the target Express app. |
| Restart | `unless-stopped` on frontend/backend, already useful for the bonus requirement. |
| Health checks | None. `depends_on` checks only container start, not API/DB readiness. |

### 5.2 Confirmed blockers

1. `backend/Dockerfile` and backend package/source files do not exist.
2. No database service, persistent database volume, initialization, or health check exists.
3. Compose is tied to one Windows path and external data/database services.
4. Analytics browser requests bypass Nginx and target the viewer's own `localhost:5000`.
5. Port 80 is not published for EC2.
6. `backend_old/.dockerignore` excludes the model/data/admin assets that many old routes expect; mounting those assets makes the deployment host-specific and very large.
7. The Python requirements install heavyweight ML packages even when only SQL pages are needed. The locally present ignored model/index data is about 8 GiB, including multi-gigabyte semantic index files.
8. Shapefile code optionally imports GeoPandas/Shapely, but they are not listed in `backend_old/requirements.txt`, so the current backend image reports shapefile support unavailable.

### 5.3 Proposed target Compose architecture

```text
frontend (Nginx + built React, host 80)
    -> /api proxy
backend (Node.js + Express, internal 3000)
    -> DATABASE_URL
database (PostgreSQL/PostGIS, internal 5432, named volume)
```

Use service health checks, `depends_on` health conditions where supported, a named DB volume, no host-specific bind mounts in production, and environment substitution for image names/tags. Development overrides may bind source directories, but the registry/VM/EC2 Compose file should run immutable images.

---

## 6. Assignment compliance matrix

| Requirement | Current repository | Status | Required change/evidence |
|---|---|---:|---|
| React.js frontend | React/Vite app exists. | Partial pass | Keep UI; normalize API URLs and verify build/browser. |
| Node.js + Express backend | No Node backend; only Flask reference. | Fail | Implement new `backend/` Express service. |
| Database | External DB is assumed; no reproducible schema/data/service. | Fail | Add Postgres/PostGIS service, migrations/init and seed. |
| At least three functional pages/views | Many views exist, but several are static and all DB views are blocked in this checkout. | Fail today | Make Dashboard, Analytics, ML Pipeline (plus Login) work end to end. |
| Working navigation | React Router and top nav exist. | Partial pass | Fix auth guard; add responsive navigation and verify all included links. |
| Responsive UI | Some grid breakpoints exist, but most main screens and top nav are desktop-fixed. | Partial/fail | Add a mobile nav and responsive overflow/stacking without redesigning visual style. |
| Interactive functionality | Rich UI controls exist; some pages are placeholders. | Partial | Demonstrate date/period/filter controls backed by DB/API. |
| Meaningful content | Strong CNRS-L operational content exists. | Pass conceptually | Seed portable, safe demonstration data. |
| Windows browser execution/testing | No evidence in repo; current Compose cannot start. | Fail today | Record build, Compose, API, navigation and browser tests on Windows. |
| Dockerfile/images/containers | Frontend and old Flask Dockerfiles exist. | Partial | Add Express Dockerfile and DB image/service. |
| Three-service Compose | Only two services; backend target empty. | Fail | Implement frontend/backend/database Compose. |
| Docker Hub private registry | No workflow/docs/tags. | Not started | Push versioned private images and document authenticated pull/run. |
| GHCR private registry | No workflow/docs/tags. | Not started | Push the same image digests/tags and authenticate with scoped token. |
| GitLab private registry | No workflow/docs/tags. | Not started | Push the same images and document login/pull. |
| Ubuntu VirtualBox deployment | No installation/deployment guide. | Not started | Document Docker Engine install and run/pull evidence for all registries. |
| AWS Ubuntu EC2 deployment | No EC2/SSH/security-group/deploy guide. | Not started | Publish port 80, verify public IPv4, repeat per registry, then terminate resources. |
| API usage demonstration | Frontend contains extensive Fetch API use. | Partial | Show at least one browser interaction and direct health/data API request. |
| Security considerations | Password/session/approval logic exists, but client guard/API/CORS/secrets are weak. | Partial | Enforce auth server-side, restrict CORS or use same-origin, validate input, protect secrets/registries. |
| GitHub Actions bonus | No workflow. | Not started | Add after manual build is stable. |
| Image scanning bonus | None. | Not started | Add Trivy or equivalent in CI. |
| ECR bonus | None. | Not started | Optional after three required registries. |
| Restart/log/monitor/version bonus | `unless-stopped` exists; no health/log/monitor/version strategy. | Partial | Add health checks, structured logs, immutable version tags and recreate instructions. |

---

## 7. Proposed directory structure

```text
Incident-Intelligence-DevOps/
├─ frontend/                    # preserve React UI; only compatibility/responsive edits
├─ backend/                     # new Node/Express runtime
│  ├─ src/
│  │  ├─ app.js
│  │  ├─ server.js
│  │  ├─ config/
│  │  ├─ db/
│  │  ├─ middleware/            # auth, validation, errors, logging
│  │  ├─ routes/
│  │  ├─ controllers/
│  │  └─ services/              # SQL/query services
│  ├─ test/
│  ├─ package.json
│  ├─ package-lock.json
│  ├─ Dockerfile
│  └─ .dockerignore
├─ backend_old/                 # unchanged Flask reference; not in runtime Compose
├─ database/
│  ├─ migrations/ or init/
│  ├─ seed/
│  └─ README.md
├─ docker/                      # optional shared deployment/override assets
├─ docs/
│  ├─ DEVOPS_MIGRATION_PLAN.md
│  ├─ WINDOWS_DOCKER_GUIDE.md
│  ├─ REGISTRY_GUIDE.md
│  ├─ UBUNTU_VM_GUIDE.md
│  └─ AWS_EC2_GUIDE.md
├─ .env.example                 # names/placeholders only; no credentials
├─ docker-compose.yml           # three portable services
└─ README.md                    # assignment entry point
```

Keep the root Compose file as the canonical deployment file. Use an optional `compose.dev.yml` only if live source mounts are useful during development.

---

## 8. Recommended migration steps

1. **Define the graded vertical slice.** Confirm Dashboard, Analytics Overview/Trends/Types, ML Pipeline, and Login as P0. Treat other pages as retained UI/reference, not promised functionality.
2. **Create a reproducible database.** Add reduced schema, indexes and deterministic safe seed. Start with columns actually used by P0.
3. **Create the Express skeleton.** Add configuration validation, pooled `pg` access, `/api/health`, JSON/error middleware, structured logs, graceful shutdown and tests.
4. **Port authentication safely.** Preserve password hashing, session expiry/revocation, bootstrap and approval concepts. Change `/auth/status` so it reports authentication accurately. Add server-side middleware to every protected route.
5. **Port P0 SQL contracts.** Reproduce response keys expected by the existing React components instead of rewriting their visual layers. Begin with `/dashboard`, the three Analytics endpoints, and `/ml-pipeline`.
6. **Remove model coupling from P0.** Implement the Dashboard assistant as deterministic SQL summaries. Clearly label ML Pipeline's report metrics as project/reference metrics while database counts are live.
7. **Normalize frontend API access.** Replace every browser `localhost:5000` URL with same-origin `/api`; optionally centralize `fetch` helpers. Remove or fix the unused Axios service. Preserve component markup/colors/layout unless responsiveness requires a small layout change.
8. **Fix route protection and responsiveness.** Validate bearer tokens with `/auth/me`, do not trust local storage, add a compact mobile navigation, and test the included screens at desktop and phone widths.
9. **Build portable containers.** Use an Express runtime image, the existing Nginx pattern, a pinned PostgreSQL/PostGIS image, named volume, health checks, and host port 80. Do not mount developer-specific paths.
10. **Verify on Windows.** Run clean builds and Compose from PowerShell; test health, login, navigation, data filters, DB persistence, logs, restart and recreation in a browser.
11. **Publish identical versioned images.** Tag a single tested frontend/backend build for Docker Hub, GHCR and GitLab. Record digests so demonstrations prove the same application was used.
12. **Verify Ubuntu VirtualBox.** Install Docker Engine/Compose plugin, authenticate to each private registry, pull and run the same Compose deployment, and capture commands/results without exposing tokens.
13. **Deploy to EC2.** Use Ubuntu, SSH from Windows PowerShell, a security group limited to SSH and HTTP, deploy on port 80, verify public IPv4 for each registry source, then stop/terminate billable resources.
14. **Add bonus automation last.** GitHub Actions build/test/push, image scanning, optional ECR, health/log documentation and immutable version tags should follow a proven manual workflow.

---

## 9. Risks and dependencies

| Risk/dependency | Evidence | Impact | Mitigation |
|---|---|---|---|
| Original DB is absent | Empty `database/`; no dump/seed/schema | No data-driven page is reproducible | Create reduced schema + safe deterministic seed before backend work. |
| Current Compose targets empty backend | [docker-compose.yml](../docker-compose.yml), `backend/` | Compose build fails | Build Express in `backend/`; keep Flask reference separate. |
| Multi-gigabyte local runtime artifacts | Ignored `backend_old/data/` is about 8 GiB | Slow images, high RAM/storage, non-portable registry/EC2 deployment | Exclude all models/indexes from P0 images. |
| Hard-coded browser localhost | Analytics source files | Fails from container, VM, EC2 and remote browser | Use same-origin `/api`. |
| Host-specific Windows paths | Compose, old docs/scripts, Admin path detection | Fails on another machine/Linux | Remove from runtime config; use service paths/env vars/named volumes. |
| Auth guard is bypassable | `App.jsx` + `/auth/status` behavior | Unauthorized UI/API access | Validate bearer token server-side and protect APIs. |
| Unrestricted CORS/public data APIs | Flask app and AI route headers | Inappropriate cross-origin access | Same-origin Nginx deployment; restricted CORS only if separately hosted. |
| Secrets/config examples are inconsistent | Root `.env.example` empty; Compose requires `.env` | Setup failure or accidental secrets in files | Add complete placeholder-only root example and startup validation. |
| Mutable Admin data is file-backed | Admin routes/GeoJSON/keyword files | Concurrency, backups, immutable-container conflict | Defer or redesign as DB-backed admin data with audit records. |
| Shapefile dependencies absent | GIS export import guard vs requirements | SHP export fails in current image | Defer; later add tested geospatial dependencies in a separate feature/image. |
| Third-party maps/live map | External tile/iframe URLs | Offline demo or provider outage/licensing risk | Do not make external iframe the only functional map; document internet requirement and attribution. |
| Static placeholder pages | Pipeline/Timeline/Knowledge/Data Quality source | Could be challenged as non-functional | Do not count them toward the required three pages. |
| Desktop-first layout | Fixed `h-screen` pages/top nav overflow | Responsive requirement at risk | Add targeted responsive behavior without changing branding/design. |
| No automated tests or CI | No test/workflow files | Regression and registry inconsistency | Add API contract/integration tests, then CI bonus. |
| Data privacy/licensing | Original incident corpus and GeoJSON provenance not documented here | Unsafe public seed/image distribution | Use synthetic/anonymized data and document dataset/map licenses. |
| Registry credentials and EC2 cost | Requirements, no current workflow | Secret exposure or lingering charges | Use scoped tokens, secret stores, `docker login --password-stdin`, and a written cleanup checklist. |

---

## 10. Exact recommended changes

### Change in the first implementation phase

1. Populate `backend/` with a new Node.js/Express application; do not replace or move `backend_old/`.
2. Populate `database/` with a minimal versioned Postgres/PostGIS schema and safe seed.
3. Replace the root Compose definition with three portable services and named volumes; publish frontend on port 80.
4. Add a complete placeholder-only root `.env.example` and validate required environment values at backend startup.
5. Port the P0 endpoint contracts listed in section 3.3, preserving response shapes consumed by the React pages.
6. Change Analytics calls from `http://localhost:5000/...` to same-origin `/api/...`.
7. Correct client/server authentication and add backend authorization to protected APIs.
8. Add targeted mobile navigation/layout adjustments while retaining the existing CNRS-L visual design.
9. Add backend contract/integration tests and a Windows browser test checklist.
10. Replace empty root README content with build/run/demo instructions after the application works.

### Preserve or defer

- Preserve the existing React visuals, routing components, maps and charts where their P0 data contracts can be reproduced.
- Preserve `backend_old/`, `keywords/`, `geospatial/`, and `reference_ml/` as reference assets; do not make large artifacts part of P0 runtime images.
- Defer full AI Assistant, semantic Intelligence Explorer, mutable Admin, Risk, Layer 9+ fusion, and SHP export until after the assignment core is proven.
- Do not claim Pipeline, Timeline, Knowledge Base, Data Quality, or the external Live Map as the three required end-to-end pages in their current form.

## Inspection conclusion

The repository contains a strong, reusable React presentation layer and a detailed Flask reference implementation, but it does not yet contain the reproducible Node/Express/database/container architecture required by the assignment. The most practical migration is a contract-compatible Express rewrite of a small SQL-backed feature set, not a full reimplementation of the research ML system. That approach preserves the original design, proves real frontend-backend-database communication, creates small registry-friendly images, and remains realistic for Windows, Ubuntu VirtualBox, and AWS EC2 demonstrations.
