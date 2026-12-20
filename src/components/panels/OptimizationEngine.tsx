import React, { useEffect, useRef } from 'react';
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { OptimizationResponse } from '../../types/grid';

export interface OptimizationParams {
  budget_usd: number;
  weight_cost: number;
  weight_peak: number;
  weight_carbon: number;
  weight_unmet: number;
  flexible_load_pct: number;
  max_add_battery_mwh: number;
}

export const DEFAULT_OPTIMIZATION_PARAMS: OptimizationParams = {
  budget_usd: 2_000_000_000,
  weight_cost: 0.35,
  weight_peak: 0.25,
  weight_carbon: 0.25,
  weight_unmet: 0.15,
  flexible_load_pct: 15,
  max_add_battery_mwh: 150,
};

interface Props {
  data: OptimizationResponse;
  params: OptimizationParams;
  running: boolean;
  onParamsChange: (next: OptimizationParams) => void;
  onOptimize: (params: OptimizationParams) => Promise<void>;
}

export const OptimizationEngine: React.FC<Props> = ({
  data,
  params,
  running,
  onParamsChange,
  onOptimize,
}) => {
  const debounceRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (debounceRef.current !== null) {
        window.clearTimeout(debounceRef.current);
      }
    };
  }, []);

  const updateDebounced = (next: OptimizationParams) => {
    onParamsChange(next);
    if (debounceRef.current !== null) {
      window.clearTimeout(debounceRef.current);
    }
    debounceRef.current = window.setTimeout(() => {
      debounceRef.current = null;
      void onOptimize(next);
    }, 250);
  };

  const chartData = data.timeline.map((pt) => ({
    label: new Date(pt.timestamp).toLocaleString(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
    }),
    baselineNet: pt.baseline_net_load_mw,
    optimizedNet: pt.optimized_net_load_mw,
    batteryDispatch: pt.battery_dispatch_mw,
  }));

  const formatHours = (hours: number[]) =>
    hours.length === 0 ? '—' : hours.slice(0, 5).map((h) => `${String(h).padStart(2, '0')}:00`).join(', ');

  return (
    <div className="chart-stack">
      <section className="panel">
        <div className="panel-header">
          <h3>Multi-Objective Optimization Weights &amp; Constraints (SciPy HiGHS LP)</h3>
          <span className="badge">
            {running ? 'Optimizing...' : `Status: ${data.solver_status.toUpperCase()}`}
          </span>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
            gap: 14,
            marginBottom: 14,
          }}
        >
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <span>
              Electricity Cost Weight: <strong>{Math.round(data.weights.cost * 100)}%</strong>
            </span>
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={params.weight_cost}
              onChange={(e) =>
                updateDebounced({ ...params, weight_cost: Number(e.target.value) })
              }
            />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <span>
              Peak Load Weight: <strong>{Math.round(data.weights.peak * 100)}%</strong>
            </span>
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={params.weight_peak}
              onChange={(e) =>
                updateDebounced({ ...params, weight_peak: Number(e.target.value) })
              }
            />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <span>
              Carbon Emissions Weight: <strong>{Math.round(data.weights.carbon * 100)}%</strong>
            </span>
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={params.weight_carbon}
              onChange={(e) =>
                updateDebounced({ ...params, weight_carbon: Number(e.target.value) })
              }
            />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <span>
              Unmet Demand Weight: <strong>{Math.round(data.weights.unmet * 100)}%</strong>
            </span>
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={params.weight_unmet}
              onChange={(e) =>
                updateDebounced({ ...params, weight_unmet: Number(e.target.value) })
              }
            />
          </label>
        </div>

        <div className="controls-bar" style={{ marginBottom: 0 }}>
          <label>
            CapEx Budget (₹ Cr):{' '}
            <input
              type="number"
              min={0}
              max={5000}
              step={10}
              value={Math.round(params.budget_usd / 10_000_000)}
              onChange={(e) =>
                updateDebounced({
                  ...params,
                  budget_usd: Math.max(0, Number(e.target.value)) * 10_000_000,
                })
              }
              style={{ width: 85 }}
            />
          </label>
          <label>
            Flexible Load (%):{' '}
            <input
              type="number"
              min={0}
              max={40}
              step={1}
              value={params.flexible_load_pct}
              onChange={(e) =>
                updateDebounced({
                  ...params,
                  flexible_load_pct: Math.max(0, Math.min(40, Number(e.target.value))),
                })
              }
              style={{ width: 70 }}
            />
          </label>
          <label>
            Max Added Battery (MWh):{' '}
            <input
              type="number"
              min={0}
              max={1000}
              step={10}
              value={params.max_add_battery_mwh}
              onChange={(e) =>
                updateDebounced({
                  ...params,
                  max_add_battery_mwh: Math.max(0, Number(e.target.value)),
                })
              }
              style={{ width: 80 }}
            />
          </label>
          <button className="active" disabled={running} onClick={() => void onOptimize(params)}>
            {running ? 'Optimizing...' : 'Run Optimizer'}
          </button>
        </div>
      </section>

      <div className="kpi-row" style={{ flexWrap: 'wrap' }}>
        <div className="kpi-card" style={{ flex: 1 }}>
          <span className="kpi-label">Grid Cost Savings</span>
          <span className="kpi-value">
            ₹{data.summary.cost_savings_usd.toLocaleString('en-IN')} ({data.summary.cost_savings_pct}%
            &darr;)
          </span>
        </div>
        <div className="kpi-card" style={{ flex: 1 }}>
          <span className="kpi-label">Peak Load Reduction</span>
          <span className="kpi-value">
            {data.summary.baseline_peak_mw} &rarr; {data.summary.optimized_peak_mw} MW (-
            {data.summary.peak_reduction_mw} MW)
          </span>
        </div>
        <div className="kpi-card" style={{ flex: 1 }}>
          <span className="kpi-label">CO₂ Emissions Reduction</span>
          <span className="kpi-value">
            -{data.summary.co2_reduction_tons.toLocaleString()} t ({data.summary.co2_reduction_pct}%
            &darr;)
          </span>
        </div>
        <div className="kpi-card" style={{ flex: 1 }}>
          <span className="kpi-label">Budget Used / Unmet Demand</span>
          <span className="kpi-value">
            ₹{(data.summary.budget_used_usd / 10_000_000).toFixed(2)} Cr /{' '}
            {data.summary.optimized_unmet_mwh} MWh
          </span>
        </div>
      </div>

      <section className="panel">
        <h3>Optimized Net Load vs. Baseline &amp; BESS Dispatch Schedule</h3>
        <div style={{ width: '100%', height: 320, marginTop: 12 }}>
          <ResponsiveContainer>
            <ComposedChart data={chartData} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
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
              <Bar
                dataKey="batteryDispatch"
                name="BESS Dispatch (+Chg / -Dis MW)"
                fill="#38bdf8"
                opacity={0.45}
              />
              <Line
                type="monotone"
                dataKey="baselineNet"
                name="Baseline Net Load (MW)"
                stroke="#94a3b8"
                strokeWidth={2}
                strokeDasharray="4 4"
                dot={false}
              />
              <Line
                type="monotone"
                dataKey="optimizedNet"
                name="Optimized Net Load (MW)"
                stroke="#34d399"
                strokeWidth={2.4}
                dot={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <h3>Optimal Zone Capacity &amp; Flexible Load Decisions</h3>
          <span className="muted">
            Optimal Battery: {data.battery_decision.total_capacity_mwh} MWh (+
            {data.battery_decision.added_capacity_mwh} MWh) @{' '}
            {data.battery_decision.power_rating_mw} MW
          </span>
        </div>
        <table className="metrics-table">
          <thead>
            <tr>
              <th>Zone</th>
              <th>Type</th>
              <th>Add Solar (MW)</th>
              <th>Add Wind (MW)</th>
              <th>Shifted Load (MWh)</th>
              <th>Shifted From (Peak)</th>
              <th>Shifted To (Off-Peak)</th>
            </tr>
          </thead>
          <tbody>
            {data.zone_decisions.map((z) => (
              <tr key={z.zone_id}>
                <td>{z.zone_name}</td>
                <td>{z.zone_type}</td>
                <td>+{z.add_solar_mw} MW</td>
                <td>+{z.add_wind_mw} MW</td>
                <td>{z.shifted_load_mwh} MWh</td>
                <td>{formatHours(z.peak_hours_shifted_from)}</td>
                <td>{formatHours(z.off_peak_hours_shifted_to)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="panel">
        <h3>Ranked Recommendations &amp; Expected Savings</h3>
        <table className="metrics-table">
          <thead>
            <tr>
              <th>Rank</th>
              <th>Category</th>
              <th>Recommendation</th>
              <th>Cost Savings</th>
              <th>CO₂ Reduction</th>
              <th>Peak Reduction</th>
              <th>CapEx</th>
              <th>Payback</th>
            </tr>
          </thead>
          <tbody>
            {data.recommendations.map((rec) => (
              <tr key={`${rec.rank}-${rec.title}`}>
                <td>#{rec.rank}</td>
                <td>{rec.category.replace('_', ' ')}</td>
                <td>
                  <strong>{rec.title}</strong>
                  <div className="muted">{rec.description}</div>
                </td>
                <td>₹{rec.expected_cost_savings_usd.toLocaleString('en-IN')}</td>
                <td>{rec.expected_co2_reduction_tons.toLocaleString()} t</td>
                <td>{rec.expected_peak_reduction_mw} MW</td>
                <td>₹{rec.capex_usd.toLocaleString('en-IN')}</td>
                <td>{rec.payback_years !== null ? `${rec.payback_years} yr` : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
};
