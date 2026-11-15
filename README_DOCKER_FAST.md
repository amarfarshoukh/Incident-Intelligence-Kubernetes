# CNRS-L Operational Intelligence Platform — Fast Docker Setup

This Docker setup runs the CNRS-L Operational Intelligence Platform using:

- Frontend container: React/Vite build served by Nginx
- Backend container: Flask API served by Gunicorn
- Existing PostgreSQL/PostGIS database through `DATABASE_URL`
- Local project runtime files such as GeoJSON, keywords, and ML artifacts mounted into Docker

---

## 1. Important project location

Always run Docker commands from the real website folder:

Open Docker Desktop first!
Wait until it says Docker Desktop is running.

```powershell
cd "C:\Users\user\OneDrive - Lebanese University\Documents\GitHub\Incident_Project\Website_Design_Final_FYP"
```

docker compose up

open: http://localhost:8080
