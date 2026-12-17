# RouteShield — Weather-Aware Truck Routing

A full-stack **React + Django** web application that helps truck drivers and dispatchers choose the safest route by evaluating **3 real road routes** against **arrival-time weather forecasts**, **truck load weight escalation rules**, and an interactive **0–48 hour corridor weather heatmap**.

---

## Core Capabilities

- **3 Route Generation (`OSRM`)**: Generates 3 distinct navigable road routes between origin and destination (using OSRM alternatives + perpendicular corridor waypoint generation when fewer than 3 distinct corridors exist).
- **ETA-Based Weather Sampling (`Open-Meteo`)**: Samples weather every **10 / 25 / 50 miles** along each route using step-aware estimated arrival times (`ETA = departure + elapsed_time`) at each checkpoint.
- **Exact Risk & Load Weight Engine**:
  - Evaluates **Wind (mph)**, **Rain (in/hr)**, and **Snow (in/hr)** at every checkpoint.
  - Applies load-weight escalation rules:
    - `≥ 55 mph` → **No Travel** for any load
    - `45–54 mph` + `> 30,000 lb` → **No Travel**
    - `35–44 mph` + `> 40,000 lb` → **Severe**
- **Deterministic Route Recommendation**:
  Ranks routes by:
  1. Fewest **No Travel** & **Severe** miles
  2. Fewest **High** miles
  3. Lowest distance-weighted **average risk**
  4. Shortest **travel time**
- **60 FPS WebGL Map & 0–48h Corridor Heatmap (`MapLibre GL JS`)**:
  - Displays all 3 routes (click any route to focus), color-coded risk segments, clickable checkpoint telemetry popups, and a simulated truck position marker.
  - Precomputed 49-frame (`0h..48h`) corridor weather heatmap with Play/Pause animation and metric toggles (**Combined Risk**, **Wind**, **Rain**, **Snow**).
  - Includes optional **Winter Storm** and **High Crosswind** overlay test modes for verifying Severe/No-Travel behavior regardless of current real-world weather.

---

## Risk Classification Rules

| Condition | Low | Moderate | High | Severe | No Travel |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Wind (mph)** | `< 25` | `25–34` | `35–44` | `45–54` | `≥ 55` |
| **Rain (in/hr)** | `< 0.10` | `0.10–0.25` | `0.25–0.50` | `0.50–1.00` | `> 1.00` |
| **Snow (in/hr)** | `< 0.5` | `0.5–1.0` | `1.0–2.0` | `2.0–3.0` | `> 3.0` |

**Load Rules:**
- Wind `≥ 55 mph` → **No Travel** for any load
- Wind `45–54 mph` + load `> 30,000 lb` → **No Travel**
- Wind `35–44 mph` + load `> 40,000 lb` → **Severe**

---

## Architecture

```
Weather aware/
├── backend/
│   ├── config/                # Django project settings, URLs, WSGI
│   ├── routing/
│   │   ├── risk_engine.py     # Pure weather + load risk & ranking logic
│   │   ├── services/
│   │   │   ├── geocoding.py   # Nominatim + Photon + Open-Meteo geocoding
│   │   │   ├── geometry.py    # Haversine, 10/25/50mi sampling, corridor grid
│   │   │   ├── routing.py     # OSRM 3-route generator
│   │   │   └── weather.py     # Batched Open-Meteo forecast & 0-48h heatmap
│   │   ├── views.py           # /api/health/, /api/geocode/, /api/routes/analyze/
│   │   └── tests.py           # Unit & integration test suite
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/client.ts      # Typed API client
│   │   ├── components/
│   │   │   ├── WeatherMap.tsx            # MapLibre GL + WebGL heatmap + routes
│   │   │   ├── ForecastSliderOverlay.tsx # 0-48h slider + animation + metrics
│   │   │   ├── RouteCard.tsx             # Route comparison & risk bar
│   │   │   ├── CheckpointList.tsx        # Milepost ETA & weather inspector
│   │   │   ├── LocationAutocomplete.tsx  # Place search dropdown
│   │   │   └── RiskRulesPanel.tsx        # Threshold reference table
│   │   └── App.tsx
│   └── package.json
└── render.yaml                # Render deployment blueprint for Django API
```

---

## Local Setup & Running

### 1. Backend (Django)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver 8000
```

Run backend tests:

```powershell
backend\.venv\Scripts\python.exe backend\manage.py test routing --verbosity=2
```

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api/*` requests directly to `http://127.0.0.1:8000`.

---

## API Endpoints

- `GET /api/health/` — Health check
- `GET /api/geocode/?q=Chicago&limit=5` — Place autocomplete & coordinate resolution
- `POST /api/routes/analyze/` — Analyze 3 routes, checkpoint ETAs/risks, recommendation, and 0–48h heatmap frames

Example request body:
```json
{
  "origin": "Chicago, IL",
  "destination": "Denver, CO",
  "departure_time": "2026-12-17T14:00:00Z",
  "load_weight_lbs": 42000,
  "sample_interval_miles": 25,
  "scenario": "live"
}
```

---

## Deployment Guide

1. **Backend (Render)**:
   - Connect this GitHub repository to Render using `render.yaml` (or create a Python Web Service with root dir `backend`, build `pip install -r requirements.txt && python manage.py collectstatic --noinput`, start `gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 60`).
2. **Frontend (Vercel / Netlify)**:
   - Root directory: `frontend`
   - Build command: `npm run build`
   - Output directory: `dist`
   - Environment variable: `VITE_API_BASE_URL=https://<your-render-api>.onrender.com`
