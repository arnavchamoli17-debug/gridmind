[README.md](https://github.com/user-attachments/files/36606516/README.md)
# GRIDMIND

**AI-Powered Urban Energy Intelligence Platform & Grid Digital Twin**

GRIDMIND is a full-stack urban energy intelligence platform that models city-scale electricity demand, distributed renewable generation, utility-scale battery storage (BESS), substation/feeder stress, multi-objective LP optimization, and plain-English LLM planner briefs in an interactive geospatial digital twin (seeded for Dehradun, India).

---

## Tech Stack

- **Backend:** Python 3.11+, FastAPI, SQLAlchemy, SQLite (`gridmind.db`), Pydantic, SciPy (HiGHS LP), scikit-learn (`HistGradientBoostingRegressor`), NumPy, httpx
- **Frontend:** React 18, TypeScript, Vite, Leaflet (`react-leaflet`), Recharts

---

## Core Intelligence Modules

1. **Demand Forecasting (`/api/v1/forecast/demand`)** — 24h & 7d per-zone load forecasting with temperature, humidity, and calendar features plus holdout validation metrics (MAE / MAPE).
2. **Renewable Generation (`/api/v1/forecast/renewables`)** — Solar PV (temperature-derated irradiance model) and Wind generation vs. demand per zone.
3. **Grid Stress Analysis (`/api/v1/grid/stress`)** — Hourly net load, surplus/deficit/overload flags, and 0–100 thermal/congestion stress scoring mapped to city zones.
4. **Battery Storage Simulation (`/api/v1/battery/simulate`)** — BESS charge/discharge scheduling, State-of-Charge (SoC) tracking, and peak shaving.
5. **Digital Twin Scenario Simulator (`/simulate`, `/api/v1/simulate`)** — Interactive "what-if" simulator for heatwave (+8°C), cold wave (-8°C), cloudy week (-70% solar), +30% demand growth, new solar farm, added battery, and EV adoption increase with before/after comparison of peak load, deficit hours, cost, and CO₂ emissions.
6. **Multi-Objective Optimization Engine (`/optimize`, `/api/v1/optimize`)** — SciPy HiGHS Linear Programming solver minimizing weighted electricity cost, peak load, CO₂ emissions, and unmet demand subject to CapEx budget and capacity limits; outputs per-zone solar/wind additions, battery sizing/dispatch, flexible load shifting, and ranked recommendations.
7. **Plain-English Planner Brief (`/explain`, `/api/v1/explain`)** — Translates simulation and optimization results into an executive summary and top 3 actions with "why" explanations (uses `GEMINI_API_KEY` or `OPENAI_API_KEY` if set, with a deterministic fallback).

---

## Setup Steps

### 1. Backend Setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate        # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Start the FastAPI server:

```bash
uvicorn app.main:app --reload --port 8000
```

Optional LLM configuration (for `/explain`; works without a key via built-in deterministic fallback):

```bash
export GEMINI_API_KEY="your-gemini-key"
# or
export OPENAI_API_KEY="your-openai-key"
```

Seed demo data (Dehradun — 6 urban zones, 2 years of hourly weather & consumption):

```bash
curl -X POST "http://localhost:8000/api/v1/data/seed?city=Dehradun&force=true"
```

Run backend tests:

```bash
cd backend
pytest -q
```

### 2. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173** in your browser. Vite proxies `/api` requests to `http://localhost:8000`.

---

## 2-Minute Demo Script

1. **Command Center Overview (0:00 – 0:25)**
   - Open **http://localhost:5173** on the **Command Center** tab.
   - Point out the four top KPI cards (**Peak Net Load**, **Renewable Share**, **CO₂ Emissions**, **Estimated Grid Cost**), the **Zone Stress Heatmap** (6 Dehradun zones color-coded by 0–100 stress), and the **Demand & Renewable Forecast** chart.

2. **Stress-Test with the Digital Twin Simulator (0:25 – 0:55)**
   - In the **Scenario Control Panel**, click **Heatwave (+8°C)** and **+30% Demand** (and optionally **+EV (25%)**).
   - Show how the simulator immediately re-runs forecasting, renewables, battery dispatch, and stress analysis, updating the KPI deltas and the Before/After Net Load chart.
   - Switch briefly to the **Digital Twin Simulator** tab to show the full Before/After Comparison Summary table (peak load, deficit hours, overload hours, cost, CO₂).

3. **Optimize Under Budget & Trade-offs (0:55 – 1:30)**
   - Open the **Optimization Engine** tab.
   - Adjust the **Carbon Emissions Weight** and **Peak Load Weight** sliders and set a **CapEx Budget ($M)** (e.g., `$15M`).
   - Show the SciPy HiGHS LP solution: optimal solar/wind additions per zone, battery sizing & dispatch bar chart, flexible load shifted from peak to off-peak hours, and ranked recommendations with payback years.

4. **Explain & Apply (1:30 – 2:00)**
   - Return to **Command Center** and click **Explain** in the **AI Recommendations** panel to generate the plain-English **City Planner Brief** with the top 3 actions and why.
   - Click **Apply and re-simulate** on the #1 recommendation (or **Apply Top Plan & Re-simulate**) to watch peak load, cost, and CO₂ drop live on the dashboard.
