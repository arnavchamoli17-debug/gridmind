import {
  BatterySimulationResponse,
  DemandForecastResponse,
  ExplainResponse,
  GridStressResponse,
  OptimizationResponse,
  RenewablesForecastResponse,
  SimulationResponse,
  Zone,
} from '../types/grid';

const API_BASE = '/api/v1';

export async function fetchZones(city = 'Dehradun'): Promise<Zone[]> {
  const res = await fetch(`${API_BASE}/data/zones?city=${encodeURIComponent(city)}`);
  if (!res.ok) throw new Error(`Failed to load zones: ${res.status}`);
  return res.json();
}

export async function fetchDemandForecast(
  city = 'Dehradun',
  zoneId?: number,
  horizon: '24h' | '7d' | 'both' = 'both'
): Promise<DemandForecastResponse> {
  const params = new URLSearchParams({ city, horizon });
  if (zoneId !== undefined) params.set('zone_id', String(zoneId));
  const res = await fetch(`${API_BASE}/forecast/demand?${params.toString()}`);
  if (!res.ok) throw new Error(`Failed to load demand forecast: ${res.status}`);
  return res.json();
}

export async function fetchRenewablesForecast(
  city = 'Dehradun',
  horizon: '24h' | '7d' = '24h',
  zoneId?: number
): Promise<RenewablesForecastResponse> {
  const params = new URLSearchParams({ city, horizon });
  if (zoneId !== undefined) params.set('zone_id', String(zoneId));
  const res = await fetch(`${API_BASE}/forecast/renewables?${params.toString()}`);
  if (!res.ok) throw new Error(`Failed to load renewables forecast: ${res.status}`);
  return res.json();
}

export async function updateZoneCapacities(
  zoneId: number,
  solarCapacityMw: number,
  windCapacityMw: number
): Promise<Zone> {
  const res = await fetch(`${API_BASE}/data/zones/${zoneId}/capacities`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      solar_capacity_mw: solarCapacityMw,
      wind_capacity_mw: windCapacityMw,
    }),
  });
  if (!res.ok) throw new Error(`Failed to update zone capacities: ${res.status}`);
  return res.json();
}

export async function fetchGridStress(
  city = 'Dehradun',
  horizon: '24h' | '7d' = '24h',
  zoneId?: number
): Promise<GridStressResponse> {
  const params = new URLSearchParams({ city, horizon });
  if (zoneId !== undefined) params.set('zone_id', String(zoneId));
  const res = await fetch(`${API_BASE}/grid/stress?${params.toString()}`);
  if (!res.ok) throw new Error(`Failed to load grid stress: ${res.status}`);
  return res.json();
}

export async function simulateBattery(payload: {
  city?: string;
  zone_id?: number;
  horizon?: '24h' | '7d';
  capacity_mwh: number;
  charge_rate_mw: number;
  discharge_rate_mw: number;
  efficiency: number;
}): Promise<BatterySimulationResponse> {
  const res = await fetch(`${API_BASE}/battery/simulate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ city: 'Dehradun', horizon: '24h', ...payload }),
  });
  if (!res.ok) throw new Error(`Failed to simulate battery: ${res.status}`);
  return res.json();
}

export async function runSimulation(payload: {
  city?: string;
  zone_id?: number;
  horizon?: '24h' | '7d';
  heatwave?: boolean;
  cold_wave?: boolean;
  cloudy_week?: boolean;
  demand_growth_pct?: number;
  new_solar_farm_mw?: number;
  added_battery_mwh?: number;
  ev_adoption_pct?: number;
}): Promise<SimulationResponse> {
  const res = await fetch(`${API_BASE}/simulate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ city: 'Dehradun', horizon: '24h', ...payload }),
  });
  if (!res.ok) throw new Error(`Failed to run simulation: ${res.status}`);
  return res.json();
}

export async function runOptimization(payload: {
  city?: string;
  zone_id?: number;
  horizon?: '24h' | '7d';
  budget_usd?: number;
  weight_cost?: number;
  weight_peak?: number;
  weight_carbon?: number;
  weight_unmet?: number;
  max_add_solar_per_zone_mw?: number;
  max_add_wind_per_zone_mw?: number;
  max_add_battery_mwh?: number;
  flexible_load_pct?: number;
}): Promise<OptimizationResponse> {
  const res = await fetch(`${API_BASE}/optimize`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ city: 'Dehradun', horizon: '24h', ...payload }),
  });
  if (!res.ok) throw new Error(`Failed to run optimization: ${res.status}`);
  return res.json();
}

export async function explainPlan(payload: {
  city?: string;
  horizon: '24h' | '7d';
  simulation: SimulationResponse;
  optimization: OptimizationResponse;
}): Promise<ExplainResponse> {
  const res = await fetch(`${API_BASE}/explain`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ city: 'Dehradun', ...payload }),
  });
  if (!res.ok) throw new Error(`Failed to generate explanation: ${res.status}`);
  return res.json();
}
