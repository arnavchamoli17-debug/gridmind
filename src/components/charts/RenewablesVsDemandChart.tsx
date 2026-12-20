import React, { useMemo, useState } from 'react';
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
import { RenewablesForecastResponse } from '../../types/grid';

interface Props {
  data: RenewablesForecastResponse;
  selectedZoneId: number | 'all';
  onSaveCapacity: (zoneId: number, solarMw: number, windMw: number) => Promise<void>;
}

export const RenewablesVsDemandChart: React.FC<Props> = ({
  data,
  selectedZoneId,
  onSaveCapacity,
}) => {
  const [savingId, setSavingId] = useState<number | null>(null);
  const [drafts, setDrafts] = useState<Record<number, { solar: number; wind: number }>>(() => {
    const init: Record<number, { solar: number; wind: number }> = {};
    for (const z of data.zone_summaries) {
      init[z.zone_id] = { solar: z.solar_capacity_mw, wind: z.wind_capacity_mw };
    }
    return init;
  });

  const series = useMemo(() => {
    const grouped = new Map<
      string,
      { solar: number; wind: number; demand: number; netLoad: number }
    >();
    for (const pt of data.points) {
      if (selectedZoneId !== 'all' && pt.zone_id !== selectedZoneId) continue;
      const cur = grouped.get(pt.timestamp) ?? { solar: 0, wind: 0, demand: 0, netLoad: 0 };
      cur.solar += pt.solar_mw;
      cur.wind += pt.wind_mw;
      cur.demand += pt.demand_mw;
      cur.netLoad += pt.net_load_mw;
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
        solarMw: Number(v.solar.toFixed(2)),
        windMw: Number(v.wind.toFixed(2)),
        demandMw: Number(v.demand.toFixed(2)),
        netLoadMw: Number(v.netLoad.toFixed(2)),
      }));
  }, [data.points, selectedZoneId]);

  const handleSave = async (zoneId: number) => {
    const d = drafts[zoneId];
    if (!d) return;
    setSavingId(zoneId);
    try {
      await onSaveCapacity(zoneId, d.solar, d.wind);
    } finally {
      setSavingId(null);
    }
  };

  return (
    <div className="chart-stack">
      <section className="panel">
        <div className="panel-header">
          <h3>Renewable Generation vs. Demand ({data.horizon.toUpperCase()})</h3>
          <span className="badge">
            Renewable Share: {data.overall_renewable_share_pct}% &bull; Peak Gen: {data.peak_renewable_mw} MW
          </span>
        </div>
        <div style={{ width: '100%', height: 340 }}>
          <ResponsiveContainer>
            <ComposedChart data={series} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="label" stroke="#94a3b8" tick={{ fontSize: 11 }} minTickGap={24} />
              <YAxis stroke="#94a3b8" tick={{ fontSize: 11 }} unit=" MW" />
              <Tooltip
                contentStyle={{ backgroundColor: '#0f172a', border: '1px solid #334155', borderRadius: 8 }}
              />
              <Legend />
              <Area
                type="monotone"
                dataKey="solarMw"
                stackId="ren"
                name="Solar PV (MW)"
                stroke="#facc15"
                fill="#facc15"
                fillOpacity={0.45}
              />
              <Area
                type="monotone"
                dataKey="windMw"
                stackId="ren"
                name="Wind (MW)"
                stroke="#38bdf8"
                fill="#38bdf8"
                fillOpacity={0.4}
              />
              <Line
                type="monotone"
                dataKey="demandMw"
                name="Demand (MW)"
                stroke="#f87171"
                strokeWidth={2.2}
                dot={false}
              />
              <Line
                type="monotone"
                dataKey="netLoadMw"
                name="Net Load (MW)"
                stroke="#a78bfa"
                strokeWidth={2}
                strokeDasharray="5 4"
                dot={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </section>

      <section className="panel">
        <h3>Zone Solar &amp; Wind Capacity Controls (MW)</h3>
        <table className="metrics-table">
          <thead>
            <tr>
              <th>Zone</th>
              <th>Solar Cap (MW)</th>
              <th>Wind Cap (MW)</th>
              <th>Panel Area (m&sup2;)</th>
              <th>Ren. Share</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {data.zone_summaries.map((z) => {
              const draft = drafts[z.zone_id] ?? {
                solar: z.solar_capacity_mw,
                wind: z.wind_capacity_mw,
              };
              return (
                <tr key={z.zone_id}>
                  <td>{z.zone_name}</td>
                  <td>
                    <input
                      type="number"
                      min={0}
                      max={500}
                      step={0.5}
                      value={draft.solar}
                      onChange={(e) =>
                        setDrafts((prev) => ({
                          ...prev,
                          [z.zone_id]: { ...draft, solar: Number(e.target.value) },
                        }))
                      }
                      style={{ width: 80 }}
                    />
                  </td>
                  <td>
                    <input
                      type="number"
                      min={0}
                      max={500}
                      step={0.5}
                      value={draft.wind}
                      onChange={(e) =>
                        setDrafts((prev) => ({
                          ...prev,
                          [z.zone_id]: { ...draft, wind: Number(e.target.value) },
                        }))
                      }
                      style={{ width: 80 }}
                    />
                  </td>
                  <td>{z.panel_area_m2.toLocaleString()}</td>
                  <td>{z.renewable_share_pct}%</td>
                  <td>
                    <button
                      disabled={savingId === z.zone_id}
                      onClick={() => handleSave(z.zone_id)}
                    >
                      {savingId === z.zone_id ? 'Saving...' : 'Apply'}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
    </div>
  );
};
