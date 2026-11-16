# Incident Intelligence DevOps — Development Work Log (Phases 1–3)

**Last updated:** 16 November 2026  
**Purpose:** Internal continuity notes for the student and future Codex/ChatGPT sessions.  
**Repository:** `Incident-Intelligence-DevOps`  
**Local repository:** `C:\Users\user\OneDrive - Lebanese University\Documents\GitHub\Incident-Intelligence-DevOps`  
**Basis:** Codex inspection/migration/Docker reports, the Codex progress messages, the configuration pasted in chat, and the manual commands/results shared after Phase 3. **This is a history of reported and observed work, not an independent audit of the live laptop repository.**

---

## 0. Preparation — separate the DevOps assignment from the original FYP

| Step | Performed                | What happened / why                                                                                                                                                                                                                                                                                                               |
| ---- | ------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 0.1  | Manual                   | Created a separate GitHub repository and local project folder. Kept the original FYP project independent so assignment changes would not overwrite the research project.                                                                                                                                                          |
| 0.2  | Manual                   | Copied the React website to `frontend/`, the original Flask code to `backend_old/`, original Docker and supporting files, and reference resources (`geospatial/`, `keywords/`, `reference_ml/`, `scripts/`). Kept an initially empty `backend/` for Express and an initially empty `database/` for a small reproducible database. |
| 0.3  | Manual / troubleshooting | Git initially failed with `.git/index.lock` held by a `git.exe` process. The repository was under OneDrive, which could contribute to repeated Git file contention.                                                                                                                                                               |
| 0.4  | Manual / troubleshooting | A push then failed on a ~4.93-GB Git object. Very large files were found under `backend_old/data/`. The approach was to ignore the large runtime files, preserve local source/data, and rebuild clean Git history for this new assignment repository. User subsequently reported this preparation complete.                       |
| 0.5  | Precaution               | Large research datasets, ML models, indexes, virtual environments, generated output, and real `.env` files are not intended for the remote repository or deployment images.                                                                                                                                                       |

### Starting layout, before Codex changed the application

```text
Incident-Intelligence-DevOps/
├── frontend/                    # Reused FYP React website
├── backend/                     # Empty initially; target Express backend
├── backend_old/                 # Working FYP Flask backend, retained as reference
├── database/                    # Empty initially
├── docker/
├── geospatial/
├── keywords/
├── reference/flask_backend/     # Empty at initial inspection
├── reference_ml/
├── scripts/
├── docker-compose.yml          # Old two-service version
├── .env.example
└── README.md
```

---

## 1. Phase 1 — Codex read-only inspection and migration plan (15 November 2026)

| Step | Actor        | Action / finding                                                                                                                                                                                                                          |
| ---- | ------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1.1  | User → Codex | Asked Codex to inspect the whole repository **without changing application code**, inventory frontend pages/API calls, identify the actual Flask/backend/database files, review Docker, and compare with the professor's assignment.      |
| 1.2  | Codex        | Created `docs/DEVOPS_MIGRATION_PLAN.md` (inspection report). No application code was changed during this phase.                                                                                                                           |
| 1.3  | Codex        | Confirmed React 19 + Vite 8; the reusable visual frontend already contained the Dashboard, Login, map, Analytics, ML, and more.                                                                                                           |
| 1.4  | Codex        | Confirmed `backend_old/` was the **real Flask source**; `backend/` and `reference/flask_backend/` were empty. `backend_old/data/` held ~7.98 GiB of ignored, non-portable research artifacts.                                             |
| 1.5  | Codex        | Confirmed `database/` had no portable SQL schema, seed, or full database dump. The original Postgres server was a separate local service, not part of the deployment.                                                                     |
| 1.6  | Codex        | Confirmed original root Compose had only **frontend + backend** (no database container), referred to empty `backend/`, and used host-specific Windows paths.                                                                              |
| 1.7  | Codex        | Found Analytics URLs hard-coded to `localhost:5000`, which would fail when the website was opened from Docker, a virtual machine, or EC2. Recommended relative `/api/...` URLs.                                                           |
| 1.8  | Codex        | Found a client-side auth weakness: storage values and `/api/auth/status` were being treated as proof of login. Recommended real server-side session checks.                                                                               |
| 1.9  | Decision     | Do **not** rebuild the advanced FYP ML stack. Keep the React design; create a **simple JavaScript + Express + PostgreSQL** application with a small synthetic dataset. Preserve heavyweight Flask/ML/GeoJSON resources as reference only. |

**Artifact:** `docs/DEVOPS_MIGRATION_PLAN.md`  
**Initial target scope:** Login, Dashboard, Analytics Overview/Trends/Types, ML Pipeline; other features to be reviewed later.

---

## 2. Phase 2 — build the simple Express application (15–16 November 2026)

### 2A. Backend, database, frontend integration

| Step | Actor        | What was done                                                                                                                                                                                                                                                                      |
| ---- | ------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 2.1  | User → Codex | Instructed Codex to use **student-level, readable JavaScript**, basic Express routes and `pg` queries: no TypeScript, ORM, heavy architecture, unnecessary dependencies, or FYP ML runtime. The code must be explainable to the professor.                                         |
| 2.2  | Codex        | Built the new `backend/`: `server.js`, `db.js`, `middleware/auth.js`, `routes/auth.js`, `routes/dashboard.js`, `routes/analytics.js`, `routes/ml.js`, `package.json`/lockfile, environment example, and smoke test. Kept `backend_old/` unchanged.                                 |
| 2.3  | Codex        | Created `database/schema.sql` with the small incident table plus user, session, and password-reset tables; created `database/seed.sql` with **1,000 deterministic synthetic incidents**. Re-running the seed avoids duplicating rows in a populated dataset.                       |
| 2.4  | Codex        | Kept incidents clearly labeled synthetic (`is_synthetic = true` and an interface disclaimer). The data covers Lebanese locations, Arabic/English/French, six categories, five threat levels, different sources, and recent/older dates.                                            |
| 2.5  | Codex        | Rewired React to Express `/api` endpoints, added a small authenticated fetch helper, fixed Vite development proxy, removed hard-coded `localhost:5000` calls from active frontend, and retained the original dark theme and key visual design.                                     |
| 2.6  | Codex        | Implemented server-side auth: first-user bootstrap, registration/approval flow, password hashing with `crypto.scrypt`, hashed bearer sessions in PostgreSQL (12-hour expiration), token verification on private routes, and logout revocation.                                     |
| 2.7  | Codex        | Implemented database-backed Dashboard KPIs/filters, three initial Analytics tabs, and ML Pipeline dataset counts. Historical FYP performance percentages remain **historical reference numbers**, not live inference. Dashboard summary is SQL-generated, **not** an LLM response. |
| 2.8  | Codex        | Created `docs/EXPRESS_MIGRATION_REPORT.md`. Reported passing database/API smoke tests, frontend build and browser checks.                                                                                                                                                          |

### 2B. Manual Windows run (before Docker)

1. Windows PostgreSQL 18 was already installed. The working **Windows server port is `5433`**, not `5432` as initially assumed in generated commands.
2. Created a **separate database named `incident_demo` on that Windows PostgreSQL server**, using `database/schema.sql` and `database/seed.sql`. This local database was for running React/Vite and Express directly, **not** the Docker database.
3. Seeding initially failed on Arabic text with:

   ```text
   character with byte sequence 0x81 in encoding "WIN1252" has no equivalent in encoding "UTF8"
   ```

4. Corrected the PowerShell/psql client encoding and reran the seed:

   ```powershell
   $env:PGCLIENTENCODING = 'UTF8'
   & $psql -h localhost -p 5433 -U postgres -d incident_demo -W -v ON_ERROR_STOP=1 -f database/seed.sql
   ```

5. Configured `backend/.env` (ignored by Git) for the **Windows database on port `5433`**. Do not publish this file or its password.
6. Ran backend and frontend in separate terminals:

   ```powershell
   # In backend/
   npm ci
   npm start             # Express: localhost:3000

   # In frontend/ (second terminal)
   npm ci
   npm run dev           # Vite: normally localhost:5173
   ```

7. Checked `http://localhost:3000/api/health` and `http://localhost:5173`; user confirmed the website worked. A personal Level 1 account was created in the **Windows `incident_demo` database**. This account does not automatically exist in Docker.

### 2C. Phase 2.5 — restore more of the website without restoring heavyweight ML

The user wanted more than three Analytics tabs because the assignment requires a _minimum_, not a maximum, of three views. Codex was asked to retain simple, understandable SQL-backed functionality.

| Step | Codex changes / result                                                                                                                                                                                                                  |
| ---- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 2.9  | Restored all **eight Analytics tabs**: Overview, Incident Trends, Incident Types, Geospatial Analysis, Heatmaps, Correlations, Data Sources, and GIS Data Export.                                                                       |
| 2.10 | Added `backend/routes/analytics_extra.js` and `backend/routes/incidents.js`; registered new routes in `backend/server.js`.                                                                                                              |
| 2.11 | Restored a **database-backed Live Map** using Leaflet markers and location/category/threat filters. It is labeled as demonstration data **not a real live feed**. No external Surge-hosted map is required for the incident data.       |
| 2.12 | Restored **Incident Explorer** as a straightforward PostgreSQL text/location/category/date search with 12-result pages and details, not semantic search or an LLM.                                                                      |
| 2.13 | Geospatial Analysis and Heatmaps now show map circles and SQL counts by place/category/threat/date instead of unsupported DBSCAN clustering, border distances, or a real density raster.                                                |
| 2.14 | Correlations was intentionally simplified to **count comparisons**, not a statistical correlation coefficient. Data Sources became read-only. GIS Data Export downloads CSV only (no SHP).                                              |
| 2.15 | Fixed date/CSV **UTC consistency**; a smoke test checked that a filtered fire CSV included all **167 matching rows**. Added validation/guard for temporarily invalid start/end date combinations.                                       |
| 2.16 | Codex tested filtered geospatial counts (190 → 38), the Live Map (1,000 markers; Beirut + fire → 42), Explorer pagination/details, CSV download, and a 390-pixel mobile viewport. Reported browser console clear during final checks.   |
| 2.17 | Backend smoke tests and frontend build passed. Targeted lint on restored pages passed; **repository-wide frontend lint still reported pre-existing/unrelated React Hooks issues** (28 errors, 7 warnings as documented).                |
| 2.18 | Codex generated a disposable PostgreSQL test cluster under `database/local-pg-test/`. An automated cleanup command was declined; the folder was left in place and ignored. Do not confuse it with the live Windows or Docker databases. |

**Important design note:** Codex significantly shortened/replaced some original advanced Analytics/Explorer components. Visual styling was retained, but these are simplified educational implementations; they are not feature-for-feature copies of the research system.

### Phase 2 output files to know

```text
backend/
├── server.js                    # Express startup, /api endpoints, health
├── db.js                        # pg connection pool
├── middleware/auth.js           # Session validation
├── routes/
│   ├── auth.js
│   ├── dashboard.js
│   ├── analytics.js
│   ├── analytics_extra.js
│   ├── incidents.js
│   └── ml.js
└── test/smoke.test.js

database/
├── schema.sql                   # Reproducible tables and indexes
└── seed.sql                     # 1,000 synthetic incident rows

frontend/
├── src/...                      # Existing UI + simplified restored pages
├── src/services/apiFetch.js     # Authenticated fetch wrapper
└── vite.config.js               # /api proxy to local Express for Vite
```

---

## 3. Phase 3 — Docker containerization (16 November 2026)

### 3A. Build the portable three-service application

| Step | Actor        | What was done                                                                                                                                                                                                                                            |
| ---- | ------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 3.1  | User → Codex | Asked Codex to containerize the **current expanded website**, without removing tabs, using simple Dockerfiles/Compose; prepare for future private registries, VirtualBox and small EC2 deployments; do **not** publish anything or create AWS resources. |
| 3.2  | Codex        | Created `backend/Dockerfile` and `.dockerignore`. Node Alpine image, production packages (`npm ci --omit=dev`), runs `npm start` as `node`, internal port **3000**.                                                                                      |
| 3.3  | Codex        | Updated `frontend/Dockerfile` for a two-stage build: Node builds Vite React, then Nginx serves the compiled files on internal port **80**. Updated `frontend/nginx.conf` to proxy `/api` to `backend:3000`.                                              |
| 3.4  | Codex        | Created `database/Dockerfile` and `.dockerignore`. Extends PostgreSQL Alpine and copies `schema.sql`/`seed.sql` into `/docker-entrypoint-initdb.d/`. No PostGIS needed in this smaller assignment version.                                               |
| 3.5  | Codex        | Replaced the old two-service Compose setup with `frontend`, `backend`, and `database`. Set health checks, startup order, restart policies, environment variables, and named PostgreSQL volume **`incident_data`**.                                       |
| 3.6  | Codex        | Created `docker-compose.images.yml` for **image-only** deployment: later pull images from a registry and start without locally rebuilding source.                                                                                                        |
| 3.7  | Codex        | Updated root `.env.example`; root `.env` contains a locally generated `POSTGRES_PASSWORD` and is ignored by Git. Within Docker, Express uses `PGHOST=database`, `PGPORT=5432`, `PGDATABASE=incident_demo`, `PGUSER=incident_app`.                        |
| 3.8  | Codex        | Updated four map components after finding a Leaflet error on rapid route navigation; timer cleanup and disabling the problematic zoom animation removed the observed browser error.                                                                      |
| 3.9  | Codex        | Created `docs/DOCKER_IMPLEMENTATION_REPORT.md` with commands, implementation explanation, tests, image sizes, memory measurements and oral-exam notes.                                                                                                   |

### 3B. How the Docker application works

```text
Browser (Windows)  http://localhost:8080
            │
            ▼
   frontend container — React static files + Nginx, port 80
            │  /api → backend:3000 on Docker network
            ▼
   backend container — Express, internal port 3000
            │  PGHOST=database, PGPORT=5432
            ▼
   database container — PostgreSQL, internal port 5432
            │
            ▼
   named Docker volume — incident_data
```

- **Three services** satisfy the assignment's container architecture.
- `docker compose up -d --build` builds/starts them; `docker compose ps` checks health.
- The frontend is reached on **Windows port `8080`**, which maps to container port 80.
- Docker Compose service names, **not** `localhost`, are used for inter-container connections.
- `schema.sql`/`seed.sql` run automatically on the **first initialization of an empty Docker database volume**; they do not rerun on every container restart.
- Image-only deployment (`docker-compose.images.yml`) was tested locally without building; actual registry pulls were **not** yet tested.

### 3C. Verified outcomes reported by Codex

| Check                     | Result                                                                                      |
| ------------------------- | ------------------------------------------------------------------------------------------- |
| Builds and Compose syntax | Passed for build Compose and image-only Compose                                             |
| Three Docker services     | Healthy in local tests                                                                      |
| Database initialization   | 1,000 incidents; all `is_synthetic=true`                                                    |
| API proxy and DB access   | `/api/health` connected; protected Dashboard returned HTTP 401 without token                |
| Auth                      | First-user setup, login, logout and persisted test user worked                              |
| Frontend                  | Dashboard, Live Map, Explorer, all eight Analytics tabs, CSV, ML worked in browser          |
| Filtering                 | Live Map Beirut + fire returned 42 markers; fire CSV had 167 rows in the tested data        |
| Responsive check          | 390 px browser checks without document-level horizontal overflow on checked pages           |
| Database persistence      | **`docker compose down` then `docker compose up -d` retained 1,000 incidents and the user** |
| Image-only start          | Three locally built images started with `--no-build`                                        |

**Docker image sizes reported:**

| Image                                             |    Size |
| ------------------------------------------------- | ------: |
| Frontend (`incident-intelligence-frontend:local`) | 74.8 MB |
| Backend (`incident-intelligence-backend:local`)   |  252 MB |
| Database (`incident-intelligence-database:local`) |  420 MB |

**Observed combined container memory:** approximately **67.75 MiB** in a lightly loaded sample; an earlier startup sample was **86.6 MiB**. These are Docker Desktop observations, **not** full host/EC2 RAM demand.

### 3D. Manual follow-up: separate Docker DB from Windows FYP DB and access it in pgAdmin

1. The user attempted to sign in to the Docker website with the account previously created using Vite/Windows PostgreSQL. Login failed because **the Docker PostgreSQL volume is a different database**, even though both databases are named `incident_demo`.
2. The new Docker database had already been bootstrapped with a **temporary first-user test administrator** created in Codex's tests. Later registrations remained pending until this Level 1 account approved them. The user was able to sign in using the temporary test account from the Codex report. **Do not retain or publish its known test password for public deployment.**
3. The user chose to keep the two projects **fully separate**: original Windows FYP PostgreSQL on `5433`, Docker assignment PostgreSQL on its own container and a separate host port for pgAdmin access.
4. A **local-only** port mapping was added under the `database` service in the root `docker-compose.yml`:

   ```yaml
   ports:
     - "127.0.0.1:5434:5432"
   ```

5. Applied the change with `docker compose up -d --no-build`. The user's later `docker compose ps` showed the three services healthy, including `127.0.0.1:5434->5432/tcp` for `database` and `0.0.0.0:8080->80/tcp` for `frontend`.
6. In **pgAdmin 4**, registered a **new server** (not a new database) with:

   | pgAdmin setting      | Docker DevOps connection                                                          |
   | -------------------- | --------------------------------------------------------------------------------- |
   | Server display name  | `Incident Intelligence DevOps - Docker`                                           |
   | Host                 | `127.0.0.1`                                                                       |
   | Port                 | `5434`                                                                            |
   | Maintenance database | `incident_demo`                                                                   |
   | Username             | `incident_app`                                                                    |
   | Password             | `POSTGRES_PASSWORD` from the root project `.env`; **not included in this report** |

7. The original pgAdmin PostgreSQL 18 server (Windows port `5433`) still contains the separately created `incident_demo` database and the personal user account. That account **cannot be used to log into the Docker application** unless separately registered/approved in Docker.
8. The Docker pgAdmin connection gives direct visibility into its four tables: `app_users`, `app_sessions`, `password_reset_requests`, and `unified_incidents_dataset`.

### Current port/database lookup table — **after the pgAdmin fix**

| Purpose                                    | Where it runs                   | Address/port                                      | Database / user                                                               |
| ------------------------------------------ | ------------------------------- | ------------------------------------------------- | ----------------------------------------------------------------------------- |
| Original FYP PostgreSQL                    | Windows installation            | `localhost:5433`                                  | Original FYP databases and a **separate** Windows `incident_demo`             |
| DevOps Express + Vite (non-Docker test)    | Windows processes               | API `localhost:3000`, UI usually `localhost:5173` | Points to Windows `incident_demo` on `5433` when configured in `backend/.env` |
| DevOps website **in Docker**               | Frontend Nginx container        | `http://localhost:8080`                           | Uses Docker PostgreSQL, **not** Windows PostgreSQL                            |
| DevOps backend **in Docker**               | Express container               | `backend:3000` (internal)                         | Connects to `database:5432`                                                   |
| DevOps PostgreSQL **inside Docker**        | Database container              | `database:5432` (internal)                        | `incident_demo`, user `incident_app`                                          |
| DevOps PostgreSQL **from Windows pgAdmin** | Loopback-only published mapping | `127.0.0.1:5434` → container `5432`               | Same Docker `incident_demo`, user `incident_app`                              |

### Basic commands worth keeping

From the repository root (Windows PowerShell):

```powershell
# Validate, build/start, check
 docker compose config
 docker compose up -d --build
 docker compose ps

# Normal daily startup (if the images are already built)
 docker compose up -d --no-build

# Observe logs, health and resource consumption
 docker compose logs --tail=100
 docker stats --no-stream

# Stop containers but KEEP the PostgreSQL volume/data
 docker compose down

# Health endpoint through frontend Nginx proxy
 Invoke-RestMethod http://localhost:8080/api/health

# Inspect Docker database counts WITHOUT a password in the command
 docker compose exec -T database psql -U incident_app -d incident_demo -c "SELECT COUNT(*) FROM unified_incidents_dataset;"

# List registered users' non-secret metadata
 docker compose exec -T database psql -U incident_app -d incident_demo -c "SELECT id, email FROM app_users ORDER BY id;"
```

**Warning:** `docker compose down -v` deletes the named database volume; **do not use it for ordinary stopping/restarting or troubleshooting**. Avoid copying database credentials, tokens, or password hashes into reports or Git.

---

## 4. Phase 1–3 artifacts and where to find things

| Location                                    | Role / ownership                                                                                                          |
| ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| `docs/DEVOPS_MIGRATION_PLAN.md`             | Phase 1 read-only findings, original API inventory, risk list and migration plan.                                         |
| `docs/EXPRESS_MIGRATION_REPORT.md`          | Phase 2 + 2.5 details, SQL/API mapping, app tests, restored views.                                                        |
| `docs/DOCKER_IMPLEMENTATION_REPORT.md`      | Phase 3 container build, Compose, tests, image metrics, operations. **Written before the manual pgAdmin `5434` mapping.** |
| `backend_old/`                              | Unmodified original Flask backend. **Reference only**, not used at runtime.                                               |
| `backend/`                                  | Actual new Express backend.                                                                                               |
| `frontend/`                                 | Actual React UI, built and served by Nginx in Docker.                                                                     |
| `database/schema.sql`, `database/seed.sql`  | Database tables and safe sample data; used to initialize Docker volume on first creation.                                 |
| `database/local-pg-test/`                   | Temporary, ignored PostgreSQL test cluster left from Codex; **not the active database**.                                  |
| `docker-compose.yml`                        | Main local build/run configuration; **currently includes loopback-only `5434` mapping** for pgAdmin.                      |
| `docker-compose.images.yml`                 | Pull/start deployment using prebuilt image tags; no build context.                                                        |
| `.env.example`                              | Safe sample variable names/placeholders.                                                                                  |
| Root `.env`                                 | **Local secret configuration for Docker; do not commit.**                                                                 |
| `backend/.env`                              | **Separate local secret configuration for non-Docker Express**; can reference Windows `5433`.                             |
| `geospatial/`, `keywords/`, `reference_ml/` | Retained original FYP resources; excluded from the minimal runtime images.                                                |

---

## 5. Notes for all future work (carry forward into Phase 4 and later)

1. **Two PostgreSQL instances, same database name:** `incident_demo` on Windows PostgreSQL **5433** is a different database from `incident_demo` inside Docker. Keep them separate; don't copy or assume accounts/data are synchronized.
2. **Use the right ports:** Windows FYP DB `5433`; Docker DB internally `5432`; Docker DB from Windows pgAdmin `127.0.0.1:5434`; Docker website `8080`; Express internal `3000`; Vite development usually `5173`. `5434` is not a separate PostgreSQL server inside Docker—just a local host-to-container mapping.
3. **Use the correct Docker credentials:** Docker database is `incident_demo` with user **`incident_app`**, not `postgres`; take the password from the **root** `.env`. Never paste it into reports or commits.
4. **Keep pgAdmin access local only.** `127.0.0.1:5434:5432` was manually added to **local `docker-compose.yml` after Codex's Phase 3 report**. Before VirtualBox/EC2/public deployment, omit this published DB port entirely. Prefer moving this mapping to a local-only Compose override later so the production config remains private by default.
5. **Do not confuse the two `.env` files:** `backend/.env` is for Express running on Windows against local Postgres; root `.env` is for Docker Compose and image variables. The application's runtime wiring changes with how it is launched.
6. **Docker users differ from Windows users.** The test Level 1 administrator was created in Docker, while the user's personal account was created in the Windows `incident_demo`. Docker registered accounts require Docker-side approval. Before public deployment, create/secure the desired Docker administrator and replace/disable the known temporary test account/password.
7. **Never delete the database volume casually.** `docker compose down` preserves the named `incident_data` volume; `docker compose down -v` removes it. Back up/confirm data before resets or changing volume/project names.
8. **Database initialization only runs on first empty volume.** Changing `schema.sql` or `seed.sql` does not automatically update an existing database. Future schema changes need a clear migration or an explicitly approved fresh-volume reset.
9. **UTF-8 Arabic seed fix:** On Windows, set `$env:PGCLIENTENCODING = 'UTF8'` before executing the seed through `psql` on port `5433` if WIN1252 errors recur. The Docker initialization uses the image's own PostgreSQL environment and already passed.
10. **Use relative `/api` paths.** The browser must not call `localhost:5000` or `localhost:3000` directly when deployed; Nginx routes requests to `backend:3000` inside the Docker network. The database hostname inside Docker is `database`, not `localhost`.
11. **This is an educational demonstration, not the FYP research stack.** All 1,000 records are synthetic; Live Map isn't a live feed; ML metrics shown are historical; Dashboard summaries are SQL-generated; Correlations are labeled count comparisons; Heatmaps use count circles; CSV is supported, SHP isn't. Do not claim live ML, real incidents or semantic search during demonstrations.
12. **Preserve simple, explainable code.** JavaScript + Express + `pg`, React, PostgreSQL, basic Docker Compose. No extra complexity or frameworks unless an assignment requirement genuinely demands it.
13. **Preserve original FYP and references.** Do not delete or modify `backend_old/` or research data. The large dataset and embeddings are intentionally omitted from containers/registry images. Review confidentiality/licensing before pushing any supporting data.
14. **Git caution:** This repo previously hit a stale `.git/index.lock` and a ~4.93-GB object in Git history; avoid committing giant research files and secrets. OneDrive may be a recurring cause of Git lock problems. Check `git status`, `.gitignore`, tracked file sizes, and secret exclusions before a push.
15. **Containerization checkpoint:** Three images have been built locally, tested with `docker-compose.images.yml`, and are tagged `:local`. **No Docker Hub, GHCR or GitLab registry push has yet been verified**. Phase 4 should tag/push the **same tested three images**, with private repositories and scoped authentication; record image digests.
16. **EC2/VirtualBox are still pending.** Future phase: pull images on Ubuntu VirtualBox, then Ubuntu EC2. For EC2 set `FRONTEND_PORT=80`, publish only HTTP 80 and SSH 22 (limit SSH source IP), do **not** publish Postgres 5434. Pull images instead of building on a tiny EC2 VM.
17. **AWS Free plan is not automatic free-for-all usage.** At account creation check current Free plan/credit balance, instance eligibility, storage/public IPv4/transfer charges and budgets. Two months of use is a plan, not proof of zero charges. Terminate EC2 and clean EBS/Elastic IPs after testing.
18. **Performance checkpoint:** Local images were ~74.8/252/420 MB; light-load container memory samples totaled ~68–87 MiB. These are not guarantees for EC2 memory or disk. Re-measure CPU, memory, storage and page response time on the target instance.
19. **Frontend tests/lint:** Frontend build and browser checks passed, but repository-wide ESLint still had recorded pre-existing Hook-related errors. Fix or document before claiming all lint checks pass. Geo/Map views also depend on external OpenStreetMap tiles and an internet connection.
20. **Temporary tests:** `database/local-pg-test/` was left on the laptop and excluded by ignore files. Confirm it is stopped before any cleanup; do not confuse it with the Docker named volume or the live Windows PostgreSQL server.
21. **Use current configuration as the source of truth:** The Phase 3 Codex report predates the later pgAdmin local mapping; future Codex instructions should mention **both** the original report and this follow-up configuration change.
22. **Next milestone:** Phase 4 = Docker Hub + GitHub Container Registry + GitLab Container Registry (private image repositories, authentication, identical image tags/digests, pull tests). Phase 5 = Ubuntu VirtualBox. Phase 6 = AWS EC2 with public IPv4/HTTP 80 and cleanup. Bonus automation/security work follows if needed.
