import React, { useMemo } from 'react';
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  ExplainResponse,
  GridStressResponse,
  OptimizationResponse,
  RankedRecommendation,
  RenewablesForecastResponse,
  SimulationResponse,
} from '../../types/grid';
import { InteractiveGridMap } from '../map/InteractiveGridMap';
import { DEFAULT_SCENARIO_PARAMS, ScenarioParams } from './ScenarioSimulator';

interface Props {
  stress: GridStressResponse;
  renewables: RenewablesForecastResponse;
  simulation: SimulationResponse;
  optimization: OptimizationResponse;
  simParams: ScenarioParams;
  simRunning: boolean;
  explanation: ExplainResponse | null;
  explaining: boolean;
  selectedZoneId: number | 'all';
  onSimParamsChange: (next: ScenarioParams) => void;
  onSimulate: (params: ScenarioParams) => Promise<void>;
  onApplyRecommendation: (rec: RankedRecommendation) => Promise<void>;
  onApplyAllRecommendations: () => Promise<void>;
  onExplain: () => Promise<void>;
}

export const DashboardOverview: React.FC<Props> = ({
  stress,
  renewables,
  simulation,
  optimization,
  simParams,
  simRunning,
  explanation,
  explaining,
  selectedZoneId,
  onSimParamsChange,
  onSimulate,
  onApplyRecommendation,
  onApplyAllRecommendations,
  onExplain,
}) => {
  const renewableSharePct = useMemo(() => {
    const dem = simulation.scenario.total_demand_mwh;
    const ren = simulation.scenario.total_renewable_mwh;
    if (dem <= 0) return renewables.overall_renewable_share_pct;
    return Number(((ren / dem) * 100).toFixed(1));
  }, [simulation.scenario, renewables.overall_renewable_share_pct]);

  const forecastSeries = useMemo(() => {
    const grouped = new Map<string, { demand: number; renewable: number; net: number }>();
    for (const pt of renewables.points) {
      if (selectedZoneId !== 'all' && pt.zone_id !== selectedZoneId) continue;
      const cur = grouped.get(pt.timestamp) ?? { demand: 0, renewable: 0, net: 0 };
      cur.demand += pt.demand_mw;
      cur.renewable += pt.total_renewable_mw;
      cur.net += pt.net_load_mw;
      grouped.set(pt.timestamp, cur);
    }
    return Array.from(grouped.entries())
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([ts, v]) => ({
        label: new Date(ts).toLocaleString(undefined, {
          month: 'short',
          day: 'numeric',
          hour: '2-digit',
        }),
        demandMw: Number(v.demand.toFixed(2)),
        renewableMw: Number(v.renewable.toFixed(2)),
        netLoadMw: Number(v.net.toFixed(2)),
      }));
  }, [renewables.points, selectedZoneId]);

  const simSeries = useMemo(
    () =>
      simulation.timeline.map((pt) => ({
        label: new Date(pt.timestamp).toLocaleString(undefined, {
          month: 'short',
          day: 'numeric',
          hour: '2-digit',
        }),
        baselineNet: pt.baseline_net_load_mw,
        scenarioNet: pt.scenario_net_load_mw,
      })),
    [simulation.timeline]
  );

  const toggleAndRun = (next: ScenarioParams) => {
    onSimParamsChange(next);
    void onSimulate(next);
  };

  return (
    <div className="chart-stack">
      {/* KPI Cards: Peak Load, Renewable Share, CO2, Cost */}
      <div className="kpi-row">
        <div className="kpi-card">
          <span className="kpi-label">Peak Net Load</span>
          <span className="kpi-value">{simulation.scenario.peak_load_mw} MW</span>
          <span className="kpi-sub">
            Baseline: {simulation.baseline.peak_load_mw} MW (
            <span
              className={
                simulation.delta.peak_load_mw <= 0 ? 'kpi-delta-good' : 'kpi-delta-bad'
              }
            >
              {simulation.delta.peak_load_mw >= 0 ? '+' : ''}
              {simulation.delta.peak_load_mw} MW
            </span>
            )
          </span>
        </div>

        <div className="kpi-card">
          <span className="kpi-label">Renewable Share</span>
          <span className="kpi-value">{renewableSharePct}%</span>
          <span className="kpi-sub">
            {simulation.scenario.total_renewable_mwh.toLocaleString()} /{' '}
            {simulation.scenario.total_demand_mwh.toLocaleString()} MWh
          </span>
        </div>

        <div className="kpi-card">
          <span className="kpi-label">CO₂ Emissions</span>
          <span className="kpi-value">
            {simulation.scenario.co2_emissions_tons.toLocaleString()} t
          </span>
          <span className="kpi-sub">
            Baseline: {simulation.baseline.co2_emissions_tons.toLocaleString()} t (
            <span
              className={
                simulation.delta.co2_pct <= 0 ? 'kpi-delta-good' : 'kpi-delta-bad'
              }
            >
              {simulation.delta.co2_pct >= 0 ? '+' : ''}
              {simulation.delta.co2_pct}%
            </span>
            )
          </span>
        </div>

        <div className="kpi-card">
          <span className="kpi-label">Estimated Grid Cost</span>
          <span className="kpi-value">
            ₹{simulation.scenario.estimated_cost_usd.toLocaleString('en-IN')}
          </span>
          <span className="kpi-sub">
            Deficit: {simulation.scenario.deficit_hours}h (
            <span
              className={
                simulation.delta.cost_pct <= 0 ? 'kpi-delta-good' : 'kpi-delta-bad'
              }
            >
              {simulation.delta.cost_pct >= 0 ? '+' : ''}
              {simulation.delta.cost_pct}%
            </span>
            )
          </span>
        </div>
      </div>

      {/* Main Responsive 2-Column Grid */}
      <div className="dashboard-grid">
        {/* Left Column: Zone Stress Heatmap + Forecast Chart */}
        <div className="chart-stack" style={{ marginBottom: 0 }}>
          <section className="panel">
            <div className="panel-header">
              <h3>Zone Stress Heatmap</h3>
              <span className="badge">
                Max Stress: {stress.city_max_stress_score}/100 &bull; Overload:{' '}
                {stress.total_overload_hours}h
              </span>
            </div>
            <InteractiveGridMap data={stress} height={340} />
          </section>

          <section className="panel">
            <div className="panel-header">
              <h3>Demand &amp; Renewable Forecast</h3>
              <span className="muted">Hourly MW</span>
            </div>
            <div style={{ width: '100%', height: 270 }}>
              <ResponsiveContainer>
                <ComposedChart
                  data={forecastSeries}
                  margin={{ top: 8, right: 16, left: 0, bottom: 0 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="label" stroke="#94a3b8" tick={{ fontSize: 11 }} minTickGap={24} />
                  <YAxis stroke="#94a3b8" tick={{ fontSize: 11 }} unit=" MW" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      border: '1px solid #334155',
                      borderRadius: 8,
                    }}
                  />
                  <Legend />
                  <Area
                    type="monotone"
                    dataKey="renewableMw"
                    name="Renewables (MW)"
                    fill="#10b981"
                    stroke="#34d399"
                    fillOpacity={0.22}
                  />
                  <Line
                    type="monotone"
                    dataKey="demandMw"
                    name="Forecast Demand (MW)"
                    stroke="#38bdf8"
                    strokeWidth={2}
                    dot={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="netLoadMw"
                    name="Net Load (MW)"
                    stroke="#f59e0b"
                    strokeWidth={1.8}
                    dot={false}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </section>
        </div>

        {/* Right Column: Scenario Control Panel + Recommendations Panel */}
        <div className="chart-stack" style={{ marginBottom: 0 }}>
          <section className="panel">
            <div className="panel-header">
              <h3>Scenario Control Panel</h3>
              <span className="badge">
                {simRunning ? 'Re-simulating...' : simulation.active_scenarios.join(' • ')}
              </span>
            </div>

            <div className="toggle-group" style={{ marginBottom: 12 }}>
              <button
                className={simParams.heatwave ? 'active' : ''}
                onClick={() =>
                  toggleAndRun({
                    ...simParams,
                    heatwave: !simParams.heatwave,
                    cold_wave: !simParams.heatwave ? false : simParams.cold_wave,
                  })
                }
              >
                Heatwave (+8&deg;C)
              </button>
              <button
                className={simParams.cold_wave ? 'active' : ''}
                onClick={() =>
                  toggleAndRun({
                    ...simParams,
                    cold_wave: !simParams.cold_wave,
                    heatwave: !simParams.cold_wave ? false : simParams.heatwave,
                  })
                }
              >
                Cold Wave (-8&deg;C)
              </button>
              <button
                className={simParams.cloudy_week ? 'active' : ''}
                onClick={() =>
                  toggleAndRun({
                    ...simParams,
                    cloudy_week: !simParams.cloudy_week,
                  })
                }
              >
                Cloudy Week
              </button>
              <button
                className={simParams.demand_growth_pct === 30 ? 'active' : ''}
                onClick={() =>
                  toggleAndRun({
                    ...simParams,
                    demand_growth_pct: simParams.demand_growth_pct === 30 ? 0 : 30,
                  })
                }
              >
                +30% Demand
              </button>
              <button
                className={simParams.new_solar_farm_mw > 0 ? 'active' : ''}
                onClick={() =>
                  toggleAndRun({
                    ...simParams,
                    new_solar_farm_mw: simParams.new_solar_farm_mw > 0 ? 0 : 50,
                  })
                }
              >
                +Solar ({simParams.new_solar_farm_mw || 50} MW)
              </button>
              <button
                className={simParams.added_battery_mwh > 0 ? 'active' : ''}
                onClick={() =>
                  toggleAndRun({
                    ...simParams,
                    added_battery_mwh: simParams.added_battery_mwh > 0 ? 0 : 50,
                  })
                }
              >
                +Battery ({simParams.added_battery_mwh || 50} MWh)
              </button>
              <button
                className={simParams.ev_adoption_pct > 0 ? 'active' : ''}
                onClick={() =>
                  toggleAndRun({
                    ...simParams,
                    ev_adoption_pct: simParams.ev_adoption_pct > 0 ? 0 : 25,
                  })
                }
              >
                +EV ({simParams.ev_adoption_pct || 25}%)
              </button>
              <button
                disabled={simRunning}
                onClick={() => toggleAndRun(DEFAULT_SCENARIO_PARAMS)}
              >
                Reset
              </button>
            </div>

            <div style={{ width: '100%', height: 190 }}>
              <ResponsiveContainer>
                <ComposedChart
                  data={simSeries}
                  margin={{ top: 6, right: 12, left: 0, bottom: 0 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="label" stroke="#94a3b8" tick={{ fontSize: 10 }} minTickGap={24} />
                  <YAxis stroke="#94a3b8" tick={{ fontSize: 10 }} unit=" MW" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      border: '1px solid #334155',
                      borderRadius: 8,
                    }}
                  />
                  <Legend />
                  <Line
                    type="monotone"
                    dataKey="baselineNet"
                    name="Before (MW)"
                    stroke="#38bdf8"
                    strokeWidth={1.8}
                    strokeDasharray="4 4"
                    dot={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="scenarioNet"
                    name="After (MW)"
                    stroke="#f87171"
                    strokeWidth={2.2}
                    dot={false}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </section>

          <section className="panel">
            <div className="panel-header">
              <h3>AI Recommendations</h3>
              <div className="toggle-group">
                <button
                  disabled={explaining}
                  onClick={() => void onExplain()}
                >
                  {explaining ? 'Explaining...' : 'Explain'}
                </button>
                <button
                  className="btn-primary"
                  disabled={simRunning || optimization.recommendations.length === 0}
                  onClick={() => void onApplyAllRecommendations()}
                >
                  {simRunning ? 'Applying...' : 'Apply Top Plan & Re-simulate'}
                </button>
              </div>
            </div>

            {explanation && (
              <div
                style={{
                  background: 'rgba(11, 6, 26, 0.92)',
                  border: '1px solid #7c3aed',
                  borderRadius: 12,
                  padding: '14px 16px',
                  marginBottom: 14,
                }}
              >
                <div className="panel-header" style={{ marginBottom: 8 }}>
                  <strong style={{ fontSize: '0.98rem', color: '#f5f3ff' }}>
                    Plain-English City Planner Brief
                  </strong>
                  <span className="badge">
                    {explanation.provider === 'smart-brief'
                      ? 'Smart Summary'
                      : `AI Brief • ${explanation.provider}`}
                  </span>
                </div>
                <p
                  style={{
                    margin: '0 0 12px',
                    fontSize: '0.9rem',
                    lineHeight: 1.6,
                    color: '#e9d5ff',
                  }}
                >
                  {explanation.executive_summary}
                </p>
                <div className="rec-list" style={{ marginTop: 8, gap: 10 }}>
                  {explanation.top_actions.map((act) => (
                    <div
                      key={act.rank}
                      style={{
                        background: 'rgba(24, 14, 48, 0.7)',
                        borderLeft: '3px solid #22d3ee',
                        borderRadius: 8,
                        padding: '10px 12px',
                        fontSize: '0.86rem',
                      }}
                    >
                      <div style={{ color: '#f8fafc', fontWeight: 700 }}>
                        {act.rank}. {act.action}
                      </div>
                      <div style={{ marginTop: 4, color: '#cbd5e1', lineHeight: 1.45 }}>
                        <strong style={{ color: '#22d3ee' }}>Why:</strong> {act.why}
                      </div>
                      <div style={{ marginTop: 6, fontSize: '0.78rem', color: '#34d399', fontWeight: 600 }}>
                        {act.expected_impact}
                      </div>
                    </div>
                  ))}
                </div>
                {explanation.planner_notes && (
                  <p className="muted" style={{ margin: '12px 0 0', color: '#c4b5fd' }}>
                    {explanation.planner_notes}
                  </p>
                )}
              </div>
            )}

            <div className="rec-list">
              {optimization.recommendations.slice(0, 5).map((rec) => (
                <div className="rec-card" key={`${rec.rank}-${rec.title}`}>
                  <div style={{ flex: 1, minWidth: 200 }}>
                    <div>
                      <span className="pill">#{rec.rank} {rec.category.replace('_', ' ')}</span>
                      <strong>{rec.title}</strong>
                    </div>
                    <div className="rec-meta">
                      <span>Save: ₹{rec.expected_cost_savings_usd.toLocaleString('en-IN')}</span>
                      <span>CO₂: -{rec.expected_co2_reduction_tons} t</span>
                      <span>Peak: -{rec.expected_peak_reduction_mw} MW</span>
                    </div>
                  </div>
                  <button
                    className="btn-primary"
                    disabled={simRunning}
                    onClick={() => void onApplyRecommendation(rec)}
                  >
                    Apply and re-simulate
                  </button>
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
};
