import React from 'react';
import { GridStressResponse } from '../../types/grid';
import { InteractiveGridMap, stressColor } from './InteractiveGridMap';

interface Props {
  data: GridStressResponse;
}

export const GridStressMap: React.FC<Props> = ({ data }) => {
  return (
    <div className="chart-stack">
      <section className="panel">
        <div className="panel-header">
          <h3>Dehradun Grid Stress Heatmap (0–100)</h3>
          <span className="badge">
            Avg Stress: {data.city_avg_stress_score} &bull; Max Stress: {data.city_max_stress_score}{' '}
            &bull; Overload Hours: {data.total_overload_hours}
          </span>
        </div>

        <InteractiveGridMap data={data} height={450} />
      </section>

      <section className="panel">
        <h3>Zone Stress &amp; Capacity Breakdown</h3>
        <div className="table-wrap">
          <table className="metrics-table">
            <thead>
              <tr>
                <th>Zone</th>
                <th>Grid Cap (MW)</th>
                <th>Peak Net Load (MW)</th>
                <th>Avg Stress</th>
                <th>Max Stress</th>
                <th>Overload (h)</th>
                <th>Surplus (h)</th>
                <th>Deficit (h)</th>
              </tr>
            </thead>
            <tbody>
              {data.zone_summaries.map((z) => (
                <tr key={z.zone_id}>
                  <td>{z.zone_name}</td>
                  <td>{z.grid_capacity_mw}</td>
                  <td>{z.peak_net_load_mw}</td>
                  <td>{z.avg_stress_score}</td>
                  <td style={{ color: stressColor(z.max_stress_score), fontWeight: 600 }}>
                    {z.max_stress_score} ({z.risk_tier})
                  </td>
                  <td>{z.overload_hours}</td>
                  <td>{z.surplus_hours}</td>
                  <td>{z.deficit_hours}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
