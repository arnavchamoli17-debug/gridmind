import React, { useEffect, useRef } from 'react';
import {
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { SimulationResponse } from '../../types/grid';

export interface ScenarioParams {
  heatwave: boolean;
  cold_wave: boolean;
  cloudy_week: boolean;
  demand_growth_pct: number;
  new_solar_farm_mw: number;
  added_battery_mwh: number;
  ev_adoption_pct: number;
}

export const DEFAULT_SCENARIO_PARAMS: ScenarioParams = {
  heatwave: false,
  cold_wave: false,
  cloudy_week: false,
  demand_growth_pct: 0,
  new_solar_farm_mw: 0,
  added_battery_mwh: 0,
  ev_adoption_pct: 0,
};

interface Props {
  data: SimulationResponse;
  params: ScenarioParams;
  running: boolean;
  onParamsChange: (next: ScenarioParams) => void;
  onSimulate: (params: ScenarioParams) => Promise<void>;
}

export const ScenarioSimulator: React.FC<Props> = ({
  data,
  params,
  running,
  onParamsChange,
  onSimulate,
}) => {
  const debounceRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (debounceRef.current !== null) {
        window.clearTimeout(debounceRef.current);
      }
    };
  }, []);

  const applyImmediate = (next: ScenarioParams) => {
    if (debounceRef.current !== null) {
      window.clearTimeout(debounceRef.current);
      debounceRef.current = null;
    }
    onParamsChange(next);
    void onSimulate(next);
  };

  const applyDebounced = (next: ScenarioParams) => {
    onParamsChange(next);
    if (debounceRef.current !== null) {
      window.clearTimeout(debounceRef.current);
    }
    debounceRef.current = window.setTimeout(() => {
      debounceRef.current = null;
      void onSimulate(next);
    }, 250);
  };

  const chartData = data.timeline.map((pt) => ({
    label: new Date(pt.timestamp).toLocaleString(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
    }),
    baselineNet: pt.baseline_net_load_mw,
    scenarioNet: pt.scenario_net_load_mw,
    baselineStress: pt.baseline_stress,
    scenarioStress: pt.scenario_stress,
  }));

  const fmtDelta = (val: number, unit: string) =>
    `${val >= 0 ? '+' : ''}${val.toLocaleString()} ${unit}`;

  const fmtPct = (pct: number) => `${pct >= 0 ? '+' : ''}${pct}%`;

  const comparisonRows = [
    {
      metric: 'Peak Net Load (MW)',
      before: `${data.baseline.peak_load_mw.toLocaleString()} MW`,
      after: `${data.scenario.peak_load_mw.toLocaleString()} MW`,
      delta: `${fmtDelta(data.delta.peak_load_mw, 'MW')} (${fmtPct(data.delta.peak_load_pct)})`,
    },
    {
      metric: 'Total Demand (MWh)',
      before: `${data.baseline.total_demand_mwh.toLocaleString()} MWh`,
      after: `${data.scenario.total_demand_mwh.toLocaleString()} MWh`,
      delta: fmtDelta(
        Number((data.scenario.total_demand_mwh - data.baseline.total_demand_mwh).toFixed(2)),
        'MWh'
      ),
    },
    {
      metric: 'Total Renewables (MWh)',
      before: `${data.baseline.total_renewable_mwh.toLocaleString()} MWh`,
      after: `${data.scenario.total_renewable_mwh.toLocaleString()} MWh`,
      delta: fmtDelta(
        Number((data.scenario.total_renewable_mwh - data.baseline.total_renewable_mwh).toFixed(2)),
        'MWh'
      ),
    },
    {
      metric: 'Deficit Hours',
      before: `${data.baseline.deficit_hours} h`,
      after: `${data.scenario.deficit_hours} h`,
      delta: fmtDelta(data.delta.deficit_hours, 'h'),
    },
    {
      metric: 'Overload Hours',
      before: `${data.baseline.overload_hours} h`,
      after: `${data.scenario.overload_hours} h`,
      delta: fmtDelta(data.delta.overload_hours, 'h'),
    },
    {
      metric: 'Avg / Max Grid Stress',
      before: `${data.baseline.avg_stress_score} / ${data.baseline.max_stress_score}`,
      after: `${data.scenario.avg_stress_score} / ${data.scenario.max_stress_score}`,
      delta: `${fmtDelta(data.delta.avg_stress_score, 'avg')}`,
    },
    {
      metric: 'Estimated Grid Cost',
      before: `₹${data.baseline.estimated_cost_usd.toLocaleString('en-IN')}`,
      after: `₹${data.scenario.estimated_cost_usd.toLocaleString('en-IN')}`,
      delta: `${data.delta.estimated_cost_usd >= 0 ? '+₹' : '-₹'}${Math.abs(
        data.delta.estimated_cost_usd
      ).toLocaleString('en-IN')} (${fmtPct(data.delta.cost_pct)})`,
    },
    {
      metric: 'CO₂ Emissions (tons)',
      before: `${data.baseline.co2_emissions_tons.toLocaleString()} t`,
      after: `${data.scenario.co2_emissions_tons.toLocaleString()} t`,
      delta: `${fmtDelta(data.delta.co2_emissions_tons, 't')} (${fmtPct(data.delta.co2_pct)})`,
    },
  ];

  return (
    <div className="chart-stack">
      <section className="panel">
        <div className="panel-header">
          <h3>Digital Twin Scenario Controls</h3>
          <span className="badge">
            {running ? 'Re-running models...' : data.active_scenarios.join(' • ')}
          </span>
        </div>

        <div className="controls-bar" style={{ marginBottom: 12 }}>
          <div className="toggle-group" style={{ flexWrap: 'wrap' }}>
            <button
              className={params.heatwave ? 'active' : ''}
              onClick={() =>
                applyImmediate({
                  ...params,
                  heatwave: !params.heatwave,
                  cold_wave: !params.heatwave ? false : params.cold_wave,
                })
              }
            >
              Heatwave (+8&deg;C)
            </button>
            <button
              className={params.cold_wave ? 'active' : ''}
              onClick={() =>
                applyImmediate({
                  ...params,
                  cold_wave: !params.cold_wave,
                  heatwave: !params.cold_wave ? false : params.heatwave,
                })
              }
            >
              Cold Wave (-8&deg;C)
            </button>
            <button
              className={params.cloudy_week ? 'active' : ''}
              onClick={() =>
                applyImmediate({
                  ...params,
                  cloudy_week: !params.cloudy_week,
                })
              }
            >
              Cloudy Week (-70% Solar)
            </button>
            <button
              className={params.demand_growth_pct === 30 ? 'active' : ''}
              onClick={() =>
                applyImmediate({
                  ...params,
                  demand_growth_pct: params.demand_growth_pct === 30 ? 0 : 30,
                })
              }
            >
              +30% Demand Growth
            </button>
            <button
              className={params.new_solar_farm_mw > 0 ? 'active' : ''}
              onClick={() =>
                applyImmediate({
                  ...params,
                  new_solar_farm_mw: params.new_solar_farm_mw > 0 ? 0 : 50,
                })
              }
            >
              New Solar Farm (+50 MW)
            </button>
            <button
              className={params.added_battery_mwh > 0 ? 'active' : ''}
              onClick={() =>
                applyImmediate({
                  ...params,
                  added_battery_mwh: params.added_battery_mwh > 0 ? 0 : 50,
                })
              }
            >
              Added Battery (+50 MWh)
            </button>
            <button
              className={params.ev_adoption_pct > 0 ? 'active' : ''}
              onClick={() =>
                applyImmediate({
                  ...params,
                  ev_adoption_pct: params.ev_adoption_pct > 0 ? 0 : 25,
                })
              }
            >
              EV Adoption (+25%)
            </button>
          </div>
        </div>

        <div className="controls-bar" style={{ marginBottom: 0 }}>
          <label>
            Demand Growth (%):{' '}
            <input
              type="number"
              min={-50}
              max={150}
              step={5}
              value={params.demand_growth_pct}
              onChange={(e) =>
                applyDebounced({
                  ...params,
                  demand_growth_pct: Number(e.target.value),
                })
              }
              style={{ width: 70 }}
            />
          </label>
          <label>
            New Solar Farm (MW):{' '}
            <input
              type="number"
              min={0}
              max={500}
              step={5}
              value={params.new_solar_farm_mw}
              onChange={(e) =>
                applyDebounced({
                  ...params,
                  new_solar_farm_mw: Math.max(0, Number(e.target.value)),
                })
              }
              style={{ width: 75 }}
            />
          </label>
          <label>
            Added Battery (MWh):{' '}
            <input
              type="number"
              min={0}
              max={1000}
              step={10}
              value={params.added_battery_mwh}
              onChange={(e) =>
                applyDebounced({
                  ...params,
                  added_battery_mwh: Math.max(0, Number(e.target.value)),
                })
              }
              style={{ width: 80 }}
            />
          </label>
          <label>
            EV Adoption (%):{' '}
            <input
              type="number"
              min={0}
              max={100}
              step={5}
              value={params.ev_adoption_pct}
              onChange={(e) =>
                applyDebounced({
                  ...params,
                  ev_adoption_pct: Math.max(0, Math.min(100, Number(e.target.value))),
                })
              }
              style={{ width: 70 }}
            />
          </label>
          <div className="toggle-group">
            <button disabled={running} onClick={() => applyImmediate(DEFAULT_SCENARIO_PARAMS)}>
              Reset Baseline
            </button>
            <button className="active" disabled={running} onClick={() => applyImmediate(params)}>
              {running ? 'Simulating...' : 'Run Digital Twin'}
            </button>
          </div>
        </div>
      </section>

      <div className="kpi-row" style={{ flexWrap: 'wrap' }}>
        <div className="kpi-card" style={{ flex: 1 }}>
          <span className="kpi-label">Peak Load (Before &rarr; After)</span>
          <span className="kpi-value">
            {data.baseline.peak_load_mw} &rarr; {data.scenario.peak_load_mw} MW (
            {fmtDelta(data.delta.peak_load_mw, 'MW')})
          </span>
        </div>
        <div className="kpi-card" style={{ flex: 1 }}>
          <span className="kpi-label">Deficit / Overload Hours</span>
          <span className="kpi-value">
            {data.baseline.deficit_hours}h &rarr; {data.scenario.deficit_hours}h (Overload:{' '}
            {data.baseline.overload_hours}h &rarr; {data.scenario.overload_hours}h)
          </span>
        </div>
        <div className="kpi-card" style={{ flex: 1 }}>
          <span className="kpi-label">Grid Cost (Before &rarr; After)</span>
          <span className="kpi-value">
            ₹{data.baseline.estimated_cost_usd.toLocaleString('en-IN')} &rarr; ₹
            {data.scenario.estimated_cost_usd.toLocaleString('en-IN')} ({fmtPct(data.delta.cost_pct)})
          </span>
        </div>
        <div className="kpi-card" style={{ flex: 1 }}>
          <span className="kpi-label">CO₂ Emissions (Before &rarr; After)</span>
          <span className="kpi-value">
            {data.baseline.co2_emissions_tons.toLocaleString()} &rarr;{' '}
            {data.scenario.co2_emissions_tons.toLocaleString()} t ({fmtPct(data.delta.co2_pct)})
          </span>
        </div>
      </div>

      <section className="panel">
        <h3>Before vs. After Net Load (MW) &amp; Grid Stress</h3>
        <div style={{ width: '100%', height: 340, marginTop: 12 }}>
          <ResponsiveContainer>
            <ComposedChart data={chartData} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="label" stroke="#94a3b8" tick={{ fontSize: 11 }} minTickGap={24} />
              <YAxis yAxisId="mw" stroke="#94a3b8" tick={{ fontSize: 11 }} unit=" MW" />
              <YAxis
                yAxisId="stress"
                orientation="right"
                domain={[0, 100]}
                stroke="#f59e0b"
                tick={{ fontSize: 11 }}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#0f172a',
                  border: '1px solid #334155',
                  borderRadius: 8,
                }}
              />
              <Legend />
              <Line
                yAxisId="mw"
                type="monotone"
                dataKey="baselineNet"
                name="Baseline Net Load (MW)"
                stroke="#38bdf8"
                strokeWidth={2}
                strokeDasharray="4 4"
                dot={false}
              />
              <Line
                yAxisId="mw"
                type="monotone"
                dataKey="scenarioNet"
                name="Scenario Net Load (MW)"
                stroke="#f87171"
                strokeWidth={2.4}
                dot={false}
              />
              <Line
                yAxisId="stress"
                type="monotone"
                dataKey="baselineStress"
                name="Baseline Stress (0-100)"
                stroke="#94a3b8"
                strokeWidth={1.4}
                strokeDasharray="3 3"
                dot={false}
              />
              <Line
                yAxisId="stress"
                type="monotone"
                dataKey="scenarioStress"
                name="Scenario Stress (0-100)"
                stroke="#f59e0b"
                strokeWidth={1.8}
                dot={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </section>

      <section className="panel">
        <h3>Before / After Comparison Summary</h3>
        <table className="metrics-table">
          <thead>
            <tr>
              <th>Metric</th>
              <th>Baseline (Before)</th>
              <th>Scenario (After)</th>
              <th>Delta</th>
            </tr>
          </thead>
          <tbody>
            {comparisonRows.map((row) => (
              <tr key={row.metric}>
                <td>{row.metric}</td>
                <td>{row.before}</td>
                <td>{row.after}</td>
                <td>{row.delta}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
};
