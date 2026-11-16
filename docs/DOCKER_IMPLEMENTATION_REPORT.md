# Docker implementation report (Phase 3)

## What runs

The CNRS-L application runs as **three containers**:

```text
Browser → localhost:8080 → frontend (Nginx + built React)
                              │ /api
                              ▼
                         backend (Express on port 3000)
                              │ PostgreSQL connection
                              ▼
                         database (PostgreSQL on port 5432)
                              │
                              ▼
                         named volume: incident_data
```

Docker packages an application and its dependencies. An **image** is the saved package; a **container** is a running copy of an image. **Docker Compose** reads `docker-compose.yml` and starts the three related containers together. Compose creates a private network, so Express reaches PostgreSQL by the service name `database`, and Nginx reaches Express by `backend`. Only Nginx publishes a host port. The database and backend ports remain internal.

React uses relative `/api` URLs. Nginx serves React files, returns `index.html` for React Router paths, and forwards `/api` to `http://backend:3000`. Express uses `PGHOST=database` and the other standard PostgreSQL environment variables. The existing local `DATABASE_URL` option still works outside Docker. No Python, model, PostGIS, or research dataset is in these images.

## Files and simple Docker instructions

| File | Purpose |
| --- | --- |
| `frontend/Dockerfile` | `FROM node:22-alpine` builds React with `npm ci` and `npm run build`. A second `FROM nginx:1.27-alpine` keeps only the compiled files and Nginx. `COPY` moves files between stages. `EXPOSE 80` documents Nginx's internal port. |
| `frontend/nginx.conf` | Serves React Router and forwards `/api` unchanged to `backend:3000`. |
| `backend/Dockerfile` | Uses Node Alpine, installs production packages with `npm ci --omit=dev`, copies Express code, runs as the `node` user, and starts with `npm start`. |
| `database/Dockerfile` | Extends official PostgreSQL Alpine and copies `schema.sql` and `seed.sql` to `/docker-entrypoint-initdb.d/`. PostgreSQL runs them **only when the data volume is empty**. |
| `docker-compose.yml` | Builds and names the three images, supplies environment variables, health checks, startup order, restart policy, private service network, and persistent volume. |
| `docker-compose.images.yml` | Starts the same three services from image tags **without a build context**. A future EC2 host can pull images and use this file without the source repository. |
| `.env.example` | Lists the host port, required database password, and three image tags. Copy it to ignored `.env` and fill the password. |
| `.dockerignore` files | Keep local dependencies, secrets, tests, temporary PostgreSQL data, dumps, and generated files out of build contexts. |

`docker compose config` checks that Compose can read the configuration. `docker compose up -d --build` builds and starts containers in the background. The database health check uses `pg_isready`. The backend health check calls `/api/health` with Node's built-in `fetch`. The frontend health check requests `/` with `wget`. `depends_on` waits for the prior service to become healthy. `restart: unless-stopped` restarts a failed container unless it was deliberately stopped.

The named volume stores PostgreSQL files outside its container. `docker compose down` removes this project's containers and network but **keeps the volume**. `docker compose down -v` would remove the volume and must not be used for normal restarts. The first startup inserted exactly 1,000 synthetic incidents; later restarts did not run the seed again or duplicate rows.

## Local PowerShell commands

From the repository root, create the ignored local configuration once. The generated password is random hexadecimal text and is not printed:

```powershell
if (-not (Test-Path .env)) {
    $secret = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(24))
    (Get-Content .env.example) -replace '^POSTGRES_PASSWORD=.*$', "POSTGRES_PASSWORD=$secret" | Set-Content .env
}
docker compose config
docker compose up -d --build
docker compose ps
```

Open `http://localhost:8080`. On a fresh volume, the login page offers first-user setup. The current local test volume already has a test account; use your own account workflow when preparing a clean presentation environment. Do not remove an existing volume to reset it without first preserving or approving the data.

To inspect, stop, and restart:

```powershell
docker compose logs --tail=100
docker stats --no-stream
docker compose down
docker compose up -d
docker compose ps
```

Set `FRONTEND_PORT=80` in `.env` on a future EC2 host to use `http://EC2_PUBLIC_IP` on port 80. The EC2 firewall/security group must allow HTTP then. No AWS resources were created in this phase.

## API examples through Nginx

These commands use the **frontend** host port; backend and database ports are not published. Replace the example credentials with an account created on your own volume.

```powershell
Invoke-RestMethod http://localhost:8080/api/health
$login = Invoke-RestMethod -Method Post -Uri http://localhost:8080/api/auth/login -ContentType 'application/json' -Body '{"email":"YOUR_EMAIL","password":"YOUR_PASSWORD"}'
$headers = @{ Authorization = "Bearer $($login.token)" }
Invoke-RestMethod -Uri http://localhost:8080/api/dashboard -Headers $headers
Invoke-RestMethod -Uri http://localhost:8080/api/analytics/overview -Headers $headers
Invoke-RestMethod -Uri http://localhost:8080/api/incidents -Headers $headers
```

An unauthenticated `GET /api/dashboard` returned HTTP **401** in the local test. `GET /api/health` returned `status=ok, database=connected`. This demonstrates that the Nginx proxy reaches Express and Express reaches PostgreSQL.

## Images and future registries

All three locally tested images have `:local` tags. Set `DATABASE_IMAGE`, `BACKEND_IMAGE`, and `FRONTEND_IMAGE` in `.env` to registry image names when deploying elsewhere. The same image can receive additional tags for Docker Hub, GitHub Container Registry, and GitLab Container Registry; tagging does not rebuild it. Registry login, `docker tag`, and `docker push` belong to the next assignment stage. **Nothing was pushed in Phase 3.**

| Future registry | Tag pattern for each of `frontend`, `backend`, and `database` |
| --- | --- |
| Docker Hub | `YOUR_DOCKERHUB_USER/incident-intelligence-SERVICE:v1` |
| GitHub Container Registry | `ghcr.io/YOUR_GITHUB_USER/incident-intelligence-SERVICE:v1` |
| GitLab Container Registry | `registry.gitlab.com/YOUR_GITLAB_PATH/incident-intelligence-SERVICE:v1` |

Replace `SERVICE` with one of the three service names. For example, `docker tag incident-intelligence-frontend:local YOUR_DOCKERHUB_USER/incident-intelligence-frontend:v1` assigns an additional name to the tested frontend image. The other tags follow the same pattern. Do not run `docker push` until the next stage.

On a host with the image-only Compose file and `.env`:

```powershell
docker compose -f docker-compose.images.yml config
docker compose -f docker-compose.images.yml pull
docker compose -f docker-compose.images.yml up -d --no-build
```

The database image carries `schema.sql` and `seed.sql`, so a fresh pulled database image initializes a fresh volume without a repository bind mount. This local phase verified `docker-compose.images.yml` with the already built images and `--no-build`. It did not verify a registry pull or an EC2 deployment.

## Actual local verification (16 November 2026)

| Check | Observed result |
| --- | --- |
| `docker compose config` and image-only `config` | Both exit 0. |
| `docker compose up -d --build` | Three images built and three containers started. PostgreSQL became healthy before Express; frontend then started. |
| `docker compose ps` | All three services healthy. Only frontend publishes `8080:80`. |
| Database initialization | Log shows `schema.sql` and `seed.sql`, `INSERT 0 1000`; SQL counted `1000` incident rows and `1000` synthetic rows. |
| API through Nginx | Health connected; unauthenticated Dashboard returned 401. First-user bootstrap and login returned success. Authenticated Dashboard, Overview, Incident Explorer, Geospatial, Heatmaps, count comparisons, Data Sources, and ML endpoints returned data. |
| Date and CSV API | Geospatial default range returned 201 incidents; latest UTC day returned 80. Filtered comparison returned 30 category/threat groups. Fire CSV had 167 rows. |
| Browser | First-time setup page, login, Dashboard, Week filter (84 → 179 visible markers), Live Map (1,000 → 42 with Beirut/fire), Explorer (42 results, page 2/4, details), all eight Analytics tabs, Geospatial eight location markers and date filter (201 → 80), Heatmaps range (201 → 180), Correlations, Data Sources, CSV status, ML page, logout, and login again loaded. At 390 px, checked pages had no document-level horizontal overflow. |
| Map cleanup | Rapid navigation after resizing initially exposed a Leaflet zoom-transition error. Cancelling the Dashboard's pending map timer and disabling map zoom animation fixed it; a fresh browser pass showed no console errors. |
| Persistence | After `docker compose down` and `docker compose up -d` **without `-v`**, SQL still counted 1,000 incidents and one test account; login succeeded with the same account. |
| Image-only startup | `docker compose -f docker-compose.images.yml up -d --no-build` started all three local images. The same volume still had 1,000 incidents and one user, and the browser session still worked. |
| Recent logs | No unexpected application errors after the final build. PostgreSQL printed normal Alpine locale/trust initialization warnings on the first empty-volume start. |

Measured image sizes from `docker images`:

| Image | Size |
| --- | ---: |
| `incident-intelligence-frontend:local` | 74.8 MB |
| `incident-intelligence-backend:local` | 252 MB |
| `incident-intelligence-database:local` | 420 MB |

`docker stats --no-stream` showed about **6.99 MiB** frontend, **40.78 MiB** backend, and **19.98 MiB** database after the image-only restart (about **67.75 MiB combined**). An earlier startup sample was about 86.6 MiB combined. These are short, lightly loaded observations on Docker Desktop. The application appears plausible for a small 1–2 GB EC2 demonstration instance, but Docker, Linux, database cache, and traffic also use memory. Measure again on the actual instance before claiming it fits under real load. Images also need disk space; their displayed sizes share some base layers.

## Security and remaining limits

The password is generated into ignored `.env`, not committed. PostgreSQL and Express have no host port mappings. Nginx is the only published service. Backend `.dockerignore` excludes `.env`, local `node_modules`, and tests; database `.dockerignore` excludes `database/local-pg-test/` and dumps. The older FYP research files were untouched and are outside the build contexts. The ignored `database/local-pg-test/` directory from Phase 2.5 remains on the host; it was not deleted.

Map tiles still require an external OpenStreetMap connection. The incidents are synthetic, Live Map is not a real live feed, the Correlations tab shows count comparisons, and the ML percentages are historical reference results. Vite warned about an old Browserslist database and a JavaScript chunk above 500 kB during the successful build. No registry, GitHub, or AWS deployment was performed.

## Questions my professor might ask

1. **What is Docker?** A way to package and run software with its dependencies in isolated containers.
2. **What is an image?** The saved package used to create a container.
3. **What is a container?** A running instance of an image.
4. **What does Compose do?** It starts and connects the three related containers from one configuration file.
5. **Why three containers?** React/Nginx serves pages, Express handles API logic, and PostgreSQL stores data. Each has one clear job.
6. **Why build React separately?** Node builds static files; the final frontend image only needs Nginx to serve them.
7. **How does React reach Express?** React requests `/api/...`; Nginx forwards it to `backend:3000` on the Compose network.
8. **How does Express reach PostgreSQL?** The `pg` library uses `PGHOST=database` and other connection settings.
9. **What is Docker networking?** Compose gives the containers a private network and service names they can use as hostnames.
10. **What is a volume?** Storage that remains after a container is removed; it holds PostgreSQL's data files.
11. **When do schema and seed scripts run?** Only when the PostgreSQL data volume is empty on first initialization.
12. **What is a health check?** A small repeated command that reports whether a service is ready, so dependent services can wait.
13. **Why use environment variables?** They configure the password, ports, and image tags without changing application source code.
14. **How do I read logs and memory?** `docker compose logs --tail=100` shows logs; `docker stats --no-stream` shows a memory/CPU snapshot.
15. **How will AWS deployment work later?** Build and publish these tested images to registries, then pull them on EC2 and run the image-only Compose file with port 80. This phase did not create EC2 or publish images.
