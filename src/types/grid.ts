export interface Zone {
  id: number;
  city_id: number;
  name: string;
  zone_type: 'residential' | 'commercial' | 'industrial';
  lat: number;
  lng: number;
  radius_km: number;
  polygon: number[][];
  population: number;
  base_load_mw: number;
  solar_capacity_mw: number;
  wind_capacity_mw: number;
  latest_load_mw: number | null;
  latest_timestamp: string | null;
}

export interface ForecastPoint {
  timestamp: string;
  zone_id: number;
  zone_name: string;
  zone_type: string;
  predicted_mw: number;
  lower_mw: number;
  upper_mw: number;
  temperature_c: number;
  humidity_pct: number;
}

export interface ValidationPoint {
  timestamp: string;
  zone_id: number;
  zone_name: string;
  actual_mw: number;
  predicted_mw: number;
  error_mw: number;
}

export interface ZoneForecastMetrics {
  zone_id: number;
  zone_name: string;
  zone_type: string;
  mae_mw: number;
  mape_pct: number;
  next_24h_peak_mw: number;
  next_24h_avg_mw: number;
  next_7d_peak_mw: number;
  next_7d_avg_mw: number;
}

export interface DemandForecastResponse {
  city: string;
  model_name: string;
  features: string[];
  train_samples: number;
  test_samples: number;
  overall_mae_mw: number;
  overall_mape_pct: number;
  horizon_requested: '24h' | '7d' | 'both';
  zone_metrics: ZoneForecastMetrics[];
  validation_comparison: ValidationPoint[];
  forecast_24h: ForecastPoint[];
  forecast_7d: ForecastPoint[];
}

export interface RenewablePoint {
  timestamp: string;
  zone_id: number;
  zone_name: string;
  irradiance_wm2: number;
  wind_speed_ms: number;
  temperature_c: number;
  solar_mw: number;
  wind_mw: number;
  total_renewable_mw: number;
  demand_mw: number;
  net_load_mw: number;
  curtailment_mw: number;
  temp_derating_factor: number;
}

export interface ZoneRenewableSummary {
  zone_id: number;
  zone_name: string;
  zone_type: string;
  solar_capacity_mw: number;
  wind_capacity_mw: number;
  panel_area_m2: number;
  panel_efficiency: number;
  total_solar_mwh: number;
  total_wind_mwh: number;
  total_renewable_mwh: number;
  total_demand_mwh: number;
  renewable_share_pct: number;
  peak_renewable_mw: number;
}

export interface RenewablesForecastResponse {
  city: string;
  horizon: '24h' | '7d';
  total_solar_capacity_mw: number;
  total_wind_capacity_mw: number;
  total_renewable_mwh: number;
  total_demand_mwh: number;
  overall_renewable_share_pct: number;
  peak_renewable_mw: number;
  zone_summaries: ZoneRenewableSummary[];
  points: RenewablePoint[];
}

export interface ZoneStressSummary {
  zone_id: number;
  zone_name: string;
  zone_type: string;
  lat: number;
  lng: number;
  polygon: number[][];
  grid_capacity_mw: number;
  avg_net_load_mw: number;
  peak_net_load_mw: number;
  min_net_load_mw: number;
  avg_stress_score: number;
  max_stress_score: number;
  surplus_hours: number;
  deficit_hours: number;
  overload_hours: number;
  risk_tier: 'low' | 'moderate' | 'high' | 'critical';
}

export interface GridStressResponse {
  city: string;
  horizon: '24h' | '7d';
  city_avg_stress_score: number;
  city_max_stress_score: number;
  total_overload_hours: number;
  total_surplus_hours: number;
  total_deficit_hours: number;
  zone_summaries: ZoneStressSummary[];
}

export interface BatteryPoint {
  timestamp: string;
  net_load_before_mw: number;
  net_load_after_mw: number;
  battery_power_mw: number;
  action: 'charge' | 'discharge' | 'idle';
  soc_pct: number;
  soc_mwh: number;
  stress_before: number;
  stress_after: number;
}

export interface BatterySimulationResponse {
  city: string;
  horizon: '24h' | '7d';
  capacity_mwh: number;
  charge_rate_mw: number;
  discharge_rate_mw: number;
  efficiency: number;
  peak_before_mw: number;
  peak_after_mw: number;
  peak_shaving_mw: number;
  total_charged_mwh: number;
  total_discharged_mwh: number;
  overload_hours_before: number;
  overload_hours_after: number;
  avg_stress_before: number;
  avg_stress_after: number;
  points: BatteryPoint[];
}

export interface ScenarioMetrics {
  peak_load_mw: number;
  total_demand_mwh: number;
  total_renewable_mwh: number;
  deficit_hours: number;
  overload_hours: number;
  avg_stress_score: number;
  max_stress_score: number;
  estimated_cost_usd: number;
  co2_emissions_tons: number;
}

export interface ScenarioDelta {
  peak_load_mw: number;
  peak_load_pct: number;
  deficit_hours: number;
  overload_hours: number;
  avg_stress_score: number;
  estimated_cost_usd: number;
  cost_pct: number;
  co2_emissions_tons: number;
  co2_pct: number;
}

export interface ScenarioTimelinePoint {
  timestamp: string;
  baseline_demand_mw: number;
  scenario_demand_mw: number;
  baseline_renewable_mw: number;
  scenario_renewable_mw: number;
  baseline_net_load_mw: number;
  scenario_net_load_mw: number;
  baseline_stress: number;
  scenario_stress: number;
}

export interface SimulationResponse {
  city: string;
  horizon: '24h' | '7d';
  active_scenarios: string[];
  baseline: ScenarioMetrics;
  scenario: ScenarioMetrics;
  delta: ScenarioDelta;
  timeline: ScenarioTimelinePoint[];
}


export interface ZoneExpansionDecision {
  zone_id: number;
  zone_name: string;
  zone_type: string;
  existing_solar_mw: number;
  add_solar_mw: number;
  existing_wind_mw: number;
  add_wind_mw: number;
  shifted_load_mwh: number;
  peak_hours_shifted_from: number[];
  off_peak_hours_shifted_to: number[];
}

export interface OptimizedBatteryDecision {
  base_capacity_mwh: number;
  added_capacity_mwh: number;
  total_capacity_mwh: number;
  power_rating_mw: number;
  total_charged_mwh: number;
  total_discharged_mwh: number;
}

export interface OptimizedTimelinePoint {
  timestamp: string;
  baseline_net_load_mw: number;
  optimized_net_load_mw: number;
  battery_dispatch_mw: number;
  soc_mwh: number;
  shifted_out_mw: number;
  shifted_in_mw: number;
  unmet_demand_mw: number;
}

export interface RankedRecommendation {
  rank: number;
  category: 'solar' | 'wind' | 'battery' | 'load_shifting';
  title: string;
  description: string;
  zone_name: string | null;
  expected_cost_savings_usd: number;
  expected_co2_reduction_tons: number;
  expected_peak_reduction_mw: number;
  capex_usd: number;
  payback_years: number | null;
}

export interface OptimizationSummary {
  baseline_cost_usd: number;
  optimized_cost_usd: number;
  cost_savings_usd: number;
  cost_savings_pct: number;
  baseline_peak_mw: number;
  optimized_peak_mw: number;
  peak_reduction_mw: number;
  peak_reduction_pct: number;
  baseline_co2_tons: number;
  optimized_co2_tons: number;
  co2_reduction_tons: number;
  co2_reduction_pct: number;
  baseline_unmet_mwh: number;
  optimized_unmet_mwh: number;
  budget_used_usd: number;
  budget_usd: number;
}

export interface OptimizationResponse {
  city: string;
  horizon: '24h' | '7d';
  solver_status: string;
  weights: Record<string, number>;
  summary: OptimizationSummary;
  zone_decisions: ZoneExpansionDecision[];
  battery_decision: OptimizedBatteryDecision;
  recommendations: RankedRecommendation[];
  timeline: OptimizedTimelinePoint[];
}


export interface ExplainAction {
  rank: number;
  action: string;
  why: string;
  expected_impact: string;
}

export interface ExplainResponse {
  provider: string;
  model: string;
  executive_summary: string;
  top_actions: ExplainAction[];
  planner_notes: string;
}