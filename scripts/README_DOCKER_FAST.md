# CNRS-L Operational Intelligence Platform — Fast Docker Setup

This package Dockerizes the current React + Flask application.

It uses:
- frontend container: React/Vite build served by Nginx
- backend container: Flask API served by Gunicorn
- your existing PostgreSQL/PostGIS database through DATABASE_URL

## 1. Put these files in the project root

Extract/copy the files into:

Website_Design_Final_FYP/

## 2. Create .env

Copy .env.example to .env.

For your current laptop, keep:

DATABASE_URL=postgresql://postgres:postgres@host.docker.internal:5433/LEBANON_unified_incidents

Later at CNRS, change only this line to the CNRS PostgreSQL server.

## 3. Replace backend config.py

Replace:

backend/config.py

with the content of:

backend/config_docker_replacement.py

This makes the database configurable instead of hardcoded.

## 4. Patch frontend API URLs

Run this once from the project root:

python scripts\patch_frontend_api_base.py

It replaces:

"http://localhost:5000/api"

with:

"/api"

This lets the Docker frontend call the backend through Nginx.

## 5. Check hardcoded Windows paths

Run:

python scripts\check_hardcoded_windows_paths.py

If it prints paths like C:\Users\..., those routes may still fail inside Docker until those paths are moved into .env or into the backend folder.

This especially matters for:
- Admin keyword/GeoJSON files
- Intelligence Explorer Layer 8/11/12 files
- AI Assistant ML model files

## 6. Build and run

From the project root:

docker compose up --build

Open:

http://localhost:8080

Backend API:

http://localhost:5000/api

## 7. Stop

docker compose down
