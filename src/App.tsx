import { useCallback, useEffect, useState } from 'react';
import {
  explainPlan,
  fetchDemandForecast,
  fetchGridStress,
  fetchRenewablesForecast,
  runOptimization,
  runSimulation,
  simulateBattery,
  updateZoneCapacities,
} from './api/client';
import { BatteryDispatchChart } from './components/charts/BatteryDispatchChart';
import { DemandForecastChart } from './components/charts/DemandForecastChart';
import { RenewablesVsDemandChart } from './components/charts/RenewablesVsDemandChart';
import { GridStressMap } from './components/map/GridStressMap';
import { DashboardOverview } from './components/panels/DashboardOverview';
import {
  DEFAULT_OPTIMIZATION_PARAMS,
  OptimizationEngine,
  OptimizationParams,
} from './components/panels/OptimizationEngine';
import {
  DEFAULT_SCENARIO_PARAMS,
  ScenarioParams,
  ScenarioSimulator,
} from './components/panels/ScenarioSimulator';
import {
  BatterySimulationResponse,
  DemandForecastResponse,
  ExplainResponse,
  GridStressResponse,
  OptimizationResponse,
  RankedRecommendation,
  RenewablesForecastResponse,
  SimulationResponse,
} from './types/grid';

type Tab = 'overview' | 'demand' | 'renewables' | 'stress' | 'battery' | 'simulate' | 'optimize';

export function App() {
  const [activeTab, setActiveTab] = useState<Tab>('overview');
  const [forecast, setForecast] = useState<DemandForecastResponse | null>(null);
  const [renewables, setRenewables] = useState<RenewablesForecastResponse | null>(null);
  const [stress, setStress] = useState<GridStressResponse | null>(null);
  const [battery, setBattery] = useState<BatterySimulationResponse | null>(null);
  const [simulation, setSimulation] = useState<SimulationResponse | null>(null);
  const [simParams, setSimParams] = useState<ScenarioParams>(DEFAULT_SCENARIO_PARAMS);
  const [simRunning, setSimRunning] = useState(false);
  const [optimization, setOptimization] = useState<OptimizationResponse | null>(null);
  const [optParams, setOptParams] = useState<OptimizationParams>(DEFAULT_OPTIMIZATION_PARAMS);
  const [optRunning, setOptRunning] = useState(false);
  const [explanation, setExplanation] = useState<ExplainResponse | null>(null);
  const [explaining, setExplaining] = useState(false);
  const [selectedZoneId, setSelectedZoneId] = useState<number | 'all'>('all');
  const [horizon, setHorizon] = useState<'24h' | '7d'>('24h');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(
    async (
      selectedHorizon: '24h' | '7d',
      zoneId: number | 'all',
      activeSimParams: ScenarioParams,
      activeOptParams: OptimizationParams
    ) => {
      setLoading(true);
      try {
        const zoneParam = zoneId === 'all' ? undefined : zoneId;
        const [demRes, renRes, stressRes, batRes, simRes, optRes] = await Promise.all([
          fetchDemandForecast('Dehradun', undefined, 'both'),
          fetchRenewablesForecast('Dehradun', selectedHorizon),
          fetchGridStress('Dehradun', selectedHorizon),
          simulateBattery({
            horizon: selectedHorizon,
            zone_id: zoneParam,
            capacity_mwh: 60,
            charge_rate_mw: 15,
            discharge_rate_mw: 15,
            efficiency: 0.9,
          }),
          runSimulation({
            horizon: selectedHorizon,
            zone_id: zoneParam,
            ...activeSimParams,
          }),
          runOptimization({
            horizon: selectedHorizon,
            zone_id: zoneParam,
            ...activeOptParams,
          }),
        ]);
        setForecast(demRes);
        setRenewables(renRes);
        setStress(stressRes);
        setBattery(batRes);
        setSimulation(simRes);
        setOptimization(optRes);
        setError(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    void loadData(horizon, selectedZoneId, simParams, optParams);
  }, [horizon, selectedZoneId, loadData]);

  const handleSaveCapacity = async (zoneId: number, solarMw: number, windMw: number) => {
    try {
      await updateZoneCapacities(zoneId, solarMw, windMw);
      await loadData(horizon, selectedZoneId, simParams, optParams);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleBatterySimulate = async (params: {
    capacity_mwh: number;
    charge_rate_mw: number;
    discharge_rate_mw: number;
    efficiency: number;
  }) => {
    try {
      const res = await simulateBattery({
        horizon,
        zone_id: selectedZoneId === 'all' ? undefined : selectedZoneId,
        ...params,
      });
      setBattery(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleRunSimulation = async (params: ScenarioParams) => {
    setSimRunning(true);
    try {
      const res = await runSimulation({
        horizon,
        zone_id: selectedZoneId === 'all' ? undefined : selectedZoneId,
        ...params,
      });
      setSimulation(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSimRunning(false);
    }
  };

  const handleRunOptimization = async (params: OptimizationParams) => {
    setOptRunning(true);
    try {
      const res = await runOptimization({
        horizon,
        zone_id: selectedZoneId === 'all' ? undefined : selectedZoneId,
        ...params,
      });
      setOptimization(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setOptRunning(false);
    }
  };

  const handleApplyRecommendation = async (rec: RankedRecommendation) => {
    const next: ScenarioParams = { ...simParams };
    if (rec.category === 'solar' || rec.category === 'wind') {
      const matchedZone = optimization?.zone_decisions.find((z) => z.zone_name === rec.zone_name);
      const addMw =
        rec.category === 'solar'
          ? matchedZone?.add_solar_mw ?? 20
          : matchedZone?.add_wind_mw ?? 15;
      next.new_solar_farm_mw = Number((next.new_solar_farm_mw + addMw).toFixed(1));
    } else if (rec.category === 'battery') {
      const addMwh = optimization?.battery_decision.added_capacity_mwh || 50;
      next.added_battery_mwh = Number((next.added_battery_mwh + addMwh).toFixed(1));
    } else if (rec.category === 'load_shifting') {
      next.demand_growth_pct = Math.max(-50, Number((next.demand_growth_pct - 5).toFixed(1)));
    }
    setSimParams(next);
    await handleRunSimulation(next);
  };

  const handleApplyAllRecommendations = async () => {
    if (!optimization) return;
    const totalSolar = optimization.zone_decisions.reduce(
      (sum, z) => sum + z.add_solar_mw + z.add_wind_mw,
      0
    );
    const addBat = optimization.battery_decision.added_capacity_mwh;
    const totalShifted = optimization.zone_decisions.reduce((sum, z) => sum + z.shifted_load_mwh, 0);
    const next: ScenarioParams = {
      ...simParams,
      new_solar_farm_mw: Number(Math.min(500, totalSolar).toFixed(1)),
      added_battery_mwh: Number(Math.min(1000, addBat).toFixed(1)),
      demand_growth_pct: totalShifted > 1 ? Math.max(-50, simParams.demand_growth_pct - 5) : simParams.demand_growth_pct,
    };
    setSimParams(next);
    await handleRunSimulation(next);
  };

  const handleExplain = async () => {
    if (!simulation || !optimization) return;
    setExplaining(true);
    try {
      const res = await explainPlan({
        horizon,
        simulation,
        optimization,
      });
      setExplanation(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setExplaining(false);
    }
  };

  const renewableSharePct =
    simulation && simulation.scenario.total_demand_mwh > 0
      ? ((simulation.scenario.total_renewable_mwh / simulation.scenario.total_demand_mwh) * 100).toFixed(1)
      : renewables?.overall_renewable_share_pct ?? '--';

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <h1>GRIDMIND</h1>
          <p className="subtitle">Urban Energy Intelligence &amp; Grid Digital Twin — Dehradun</p>
        </div>
        {simulation && (
          <div className="kpi-row">
            <div className="kpi-card">
              <span className="kpi-label">Peak Load</span>
              <span className="kpi-value">{simulation.scenario.peak_load_mw} MW</span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">Renewable Share</span>
              <span className="kpi-value">{renewableSharePct}%</span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">CO₂ Emissions</span>
              <span className="kpi-value">{simulation.scenario.co2_emissions_tons.toLocaleString()} t</span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">Grid Cost</span>
              <span className="kpi-value">₹{simulation.scenario.estimated_cost_usd.toLocaleString('en-IN')}</span>
            </div>
          </div>
        )}
      </header>

      <main className="content">
        <div className="controls-bar">
          <div className="toggle-group">
            <button className={activeTab === 'overview' ? 'active' : ''} onClick={() => setActiveTab('overview')}>
              Command Center
            </button>
            <button className={activeTab === 'demand' ? 'active' : ''} onClick={() => setActiveTab('demand')}>
              Demand Forecasting
            </button>
            <button className={activeTab === 'renewables' ? 'active' : ''} onClick={() => setActiveTab('renewables')}>
              Renewables
            </button>
            <button className={activeTab === 'stress' ? 'active' : ''} onClick={() => setActiveTab('stress')}>
              Grid Stress Map
            </button>
            <button className={activeTab === 'battery' ? 'active' : ''} onClick={() => setActiveTab('battery')}>
              Battery Storage
            </button>
            <button className={activeTab === 'simulate' ? 'active' : ''} onClick={() => setActiveTab('simulate')}>
              Digital Twin Simulator
            </button>
            <button className={activeTab === 'optimize' ? 'active' : ''} onClick={() => setActiveTab('optimize')}>
              Optimization Engine
            </button>
          </div>

          <label>
            Zone:{' '}
            <select
              value={selectedZoneId}
              onChange={(e) =>
                setSelectedZoneId(e.target.value === 'all' ? 'all' : Number(e.target.value))
              }
            >
              <option value="all">All Dehradun Zones (Aggregated)</option>
              {forecast?.zone_metrics.map((z) => (
                <option key={z.zone_id} value={z.zone_id}>
                  {z.zone_name} ({z.zone_type})
                </option>
              ))}
            </select>
          </label>

          <div className="toggle-group">
            <button className={horizon === '24h' ? 'active' : ''} onClick={() => setHorizon('24h')}>
              Next 24 Hours
            </button>
            <button className={horizon === '7d' ? 'active' : ''} onClick={() => setHorizon('7d')}>
              Next 7 Days
            </button>
          </div>
        </div>

        {loading && (
          <div className="panel" role="status" aria-live="polite">
            <strong>Loading GRIDMIND Digital Twin...</strong>{' '}
            <span className="muted">
              Running demand forecast, renewable physics, grid stress, and LP optimization models.
            </span>
          </div>
        )}
        {error && (
          <div className="panel error" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
            <span>Error: {error}</span>
            <div className="toggle-group">
              <button onClick={() => setError(null)}>Dismiss</button>
              <button
                className="btn-primary"
                onClick={() => void loadData(horizon, selectedZoneId, simParams, optParams)}
              >
                Retry
              </button>
            </div>
          </div>
        )}

        {!loading &&
          activeTab === 'overview' &&
          stress &&
          renewables &&
          simulation &&
          optimization && (
            <DashboardOverview
              stress={stress}
              renewables={renewables}
              simulation={simulation}
              optimization={optimization}
              simParams={simParams}
              simRunning={simRunning}
              explanation={explanation}
              explaining={explaining}
              selectedZoneId={selectedZoneId}
              onSimParamsChange={setSimParams}
              onSimulate={handleRunSimulation}
              onApplyRecommendation={handleApplyRecommendation}
              onApplyAllRecommendations={handleApplyAllRecommendations}
              onExplain={handleExplain}
            />
          )}
        {!loading && activeTab === 'demand' && forecast && (
          <DemandForecastChart data={forecast} selectedZoneId={selectedZoneId} horizon={horizon} />
        )}
        {!loading && activeTab === 'renewables' && renewables && (
          <RenewablesVsDemandChart
            data={renewables}
            selectedZoneId={selectedZoneId}
            onSaveCapacity={handleSaveCapacity}
          />
        )}
        {!loading && activeTab === 'stress' && stress && <GridStressMap data={stress} />}
        {!loading && activeTab === 'battery' && battery && (
          <BatteryDispatchChart data={battery} onSimulate={handleBatterySimulate} />
        )}
        {!loading && activeTab === 'simulate' && simulation && (
          <ScenarioSimulator
            data={simulation}
            params={simParams}
            running={simRunning}
            onParamsChange={setSimParams}
            onSimulate={handleRunSimulation}
          />
        )}
        {!loading && activeTab === 'optimize' && optimization && (
          <OptimizationEngine
            data={optimization}
            params={optParams}
            running={optRunning}
            onParamsChange={setOptParams}
            onOptimize={handleRunOptimization}
          />
        )}
      </main>
    </div>
  );
}

export default App;
