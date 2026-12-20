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
import { DemandForecastResponse } from '../../types/grid';

interface Props {
  data: DemandForecastResponse;
  selectedZoneId: number | 'all';
  horizon: '24h' | '7d';
}

interface ChartRow {
  label: string;
  actualMw?: number;
  predictedMw: number;
  lowerMw?: number;
  upperMw?: number;
}

function formatTs(iso: string, short = false): string {
  const d = new Date(iso);
  if (short) {
    return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit' });
  }
  return d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
}

export const DemandForecastChart: React.FC<Props> = ({ data, selectedZoneId, horizon }) => {
  // 1. Validation comparison: Actual vs Predicted (last 48h)
  const validationSeries = useMemo<ChartRow[]>(() => {
    const grouped = new Map<string, { actual: number; predicted: number }>();
    for (const pt of data.validation_comparison) {
      if (selectedZoneId !== 'all' && pt.zone_id !== selectedZoneId) continue;
      const cur = grouped.get(pt.timestamp) ?? { actual: 0, predicted: 0 };
      cur.actual += pt.actual_mw;
      cur.predicted += pt.predicted_mw;
      grouped.set(pt.timestamp, cur);
    }
    return Array.from(grouped.entries())
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([ts, vals]) => ({
        label: formatTs(ts, true),
        actualMw: Number(vals.actual.toFixed(2)),
        predictedMw: Number(vals.predicted.toFixed(2)),
      }));
  }, [data.validation_comparison, selectedZoneId]);

  // 2. Future forecast (24h or 7d)
  const futureSeries = useMemo<ChartRow[]>(() => {
    const source = horizon === '24h' ? data.forecast_24h : data.forecast_7d;
    const grouped = new Map<string, { pred: number; low: number; high: number }>();
    for (const pt of source) {
      if (selectedZoneId !== 'all' && pt.zone_id !== selectedZoneId) continue;
      const cur = grouped.get(pt.timestamp) ?? { pred: 0, low: 0, high: 0 };
      cur.pred += pt.predicted_mw;
      cur.low += pt.lower_mw;
      cur.high += pt.upper_mw;
      grouped.set(pt.timestamp, cur);
    }
    return Array.from(grouped.entries())
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([ts, vals]) => ({
        label: formatTs(ts, horizon === '7d'),
        predictedMw: Number(vals.pred.toFixed(2)),
        lowerMw: Number(vals.low.toFixed(2)),
        upperMw: Number(vals.high.toFixed(2)),
      }));
  }, [data.forecast_24h, data.forecast_7d, selectedZoneId, horizon]);

  return (
    <div className="chart-stack">
      <section className="panel">
        <div className="panel-header">
          <h3>Actual vs. Predicted Demand (48h Holdout Validation)</h3>
          <span className="badge">
            MAE: {data.overall_mae_mw} MW &bull; MAPE: {data.overall_mape_pct}%
          </span>
        </div>
        <div style={{ width: '100%', height: 320 }}>
          <ResponsiveContainer>
            <ComposedChart data={validationSeries} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="label" stroke="#94a3b8" tick={{ fontSize: 11 }} minTickGap={24} />
              <YAxis stroke="#94a3b8" tick={{ fontSize: 11 }} unit=" MW" />
              <Tooltip
                contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155', borderRadius: 8 }}
              />
              <Legend />
              <Line
                type="monotone"
                dataKey="actualMw"
                name="Actual Demand (MW)"
                stroke="#38bdf8"
                strokeWidth={2.2}
                dot={false}
              />
              <Line
                type="monotone"
                dataKey="predictedMw"
                name="Predicted Demand (MW)"
                stroke="#f59e0b"
                strokeWidth={2.2}
                strokeDasharray="5 4"
                dot={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </section>

      <section className="panel">
        <div className="panel-header">
          <h3>
            {horizon === '24h' ? 'Next 24-Hour' : 'Next 7-Day'} Demand Forecast
          </h3>
          <span className="muted">90% Confidence Band</span>
        </div>
        <div style={{ width: '100%', height: 300 }}>
          <ResponsiveContainer>
            <ComposedChart data={futureSeries} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="label" stroke="#94a3b8" tick={{ fontSize: 11 }} minTickGap={28} />
              <YAxis stroke="#94a3b8" tick={{ fontSize: 11 }} unit=" MW" />
              <Tooltip
                contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155', borderRadius: 8 }}
              />
              <Legend />
              <Area
                type="monotone"
                dataKey="upperMw"
                name="Upper Bound (MW)"
                stroke="none"
                fill="#10b981"
                fillOpacity={0.14}
              />
              <Line
                type="monotone"
                dataKey="predictedMw"
                name="Forecasted Demand (MW)"
                stroke="#10b981"
                strokeWidth={2.4}
                dot={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </section>
    </div>
  );
};
