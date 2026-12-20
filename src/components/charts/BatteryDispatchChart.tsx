import React, { useState } from 'react';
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
import { BatterySimulationResponse } from '../../types/grid';

interface Props {
  data: BatterySimulationResponse;
  onSimulate: (params: {
    capacity_mwh: number;
    charge_rate_mw: number;
    discharge_rate_mw: number;
    efficiency: number;
  }) => Promise<void>;
}

export const BatteryDispatchChart: React.FC<Props> = ({ data, onSimulate }) => {
  const [capacityMwh, setCapacityMwh] = useState(data.capacity_mwh);
  const [chargeMw, setChargeMw] = useState(data.charge_rate_mw);
  const [dischargeMw, setDischargeMw] = useState(data.discharge_rate_mw);
  const [efficiency, setEfficiency] = useState(data.efficiency);
  const [running, setRunning] = useState(false);

  const chartData = data.points.map((pt) => ({
    label: new Date(pt.timestamp).toLocaleString(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
    }),
    netBefore: pt.net_load_before_mw,
    netAfter: pt.net_load_after_mw,
    batteryPower: pt.battery_power_mw,
    socPct: pt.soc_pct,
  }));

  const handleRun = async () => {
    setRunning(true);
    try {
      await onSimulate({
        capacity_mwh: capacityMwh,
        charge_rate_mw: chargeMw,
        discharge_rate_mw: dischargeMw,
        efficiency,
      });
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="chart-stack">
      <section className="panel">
        <div className="panel-header">
          <h3>Battery Storage Parameters</h3>
          <span className="badge">
            Peak Shaving: {data.peak_shaving_mw} MW &bull; Avg Stress: {data.avg_stress_before} &rarr; {data.avg_stress_after}
          </span>
        </div>
        <div className="controls-bar" style={{ marginBottom: 0 }}>
          <label>
            Capacity (MWh):{' '}
            <input
              type="number"
              min={5}
              max={1000}
              step={5}
              value={capacityMwh}
              onChange={(e) => setCapacityMwh(Number(e.target.value))}
              style={{ width: 85 }}
            />
          </label>
          <label>
            Charge Rate (MW):{' '}
            <input
              type="number"
              min={1}
              max={200}
              step={1}
              value={chargeMw}
              onChange={(e) => setChargeMw(Number(e.target.value))}
              style={{ width: 75 }}
            />
          </label>
          <label>
            Discharge Rate (MW):{' '}
            <input
              type="number"
              min={1}
              max={200}
              step={1}
              value={dischargeMw}
              onChange={(e) => setDischargeMw(Number(e.target.value))}
              style={{ width: 75 }}
            />
          </label>
          <label>
            Efficiency:{' '}
            <input
              type="number"
              min={0.5}
              max={1}
              step={0.02}
              value={efficiency}
              onChange={(e) => setEfficiency(Number(e.target.value))}
              style={{ width: 70 }}
            />
          </label>
          <button className="active" disabled={running} onClick={handleRun}>
            {running ? 'Simulating...' : 'Run Battery Dispatch'}
          </button>
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <h3>Net Load (Before vs. After Battery) &amp; SoC (%)</h3>
          <span className="muted">
            Charged: {data.total_charged_mwh} MWh | Discharged: {data.total_discharged_mwh} MWh
          </span>
        </div>
        <div style={{ width: '100%', height: 340 }}>
          <ResponsiveContainer>
            <ComposedChart data={chartData} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="label" stroke="#94a3b8" tick={{ fontSize: 11 }} minTickGap={24} />
              <YAxis yAxisId="mw" stroke="#94a3b8" tick={{ fontSize: 11 }} unit=" MW" />
              <YAxis yAxisId="soc" orientation="right" domain={[0, 100]} stroke="#10b981" tick={{ fontSize: 11 }} unit="%" />
              <Tooltip
                contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155', borderRadius: 8 }}
              />
              <Legend />
              <Bar
                yAxisId="mw"
                dataKey="batteryPower"
                name="Battery (+Charge / -Discharge MW)"
                fill="#38bdf8"
                fillOpacity={0.55}
              />
              <Line
                yAxisId="mw"
                type="monotone"
                dataKey="netBefore"
                name="Net Load Before (MW)"
                stroke="#f87171"
                strokeWidth={2}
                strokeDasharray="4 4"
                dot={false}
              />
              <Line
                yAxisId="mw"
                type="monotone"
                dataKey="netAfter"
                name="Net Load After BESS (MW)"
                stroke="#facc15"
                strokeWidth={2.4}
                dot={false}
              />
              <Line
                yAxisId="soc"
                type="monotone"
                dataKey="socPct"
                name="Battery SoC (%)"
                stroke="#10b981"
                strokeWidth={2}
                dot={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </section>
    </div>
  );
};
