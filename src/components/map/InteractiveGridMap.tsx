import React, { useState } from 'react';
import L from 'leaflet';
import {
  CircleMarker,
  MapContainer,
  Polygon,
  Polyline,
  TileLayer,
  Tooltip,
  useMap,
} from 'react-leaflet';
import 'leaflet/dist/leaflet.css';
import { GridStressResponse } from '../../types/grid';

export type MapStyle = 'satellite' | 'street' | 'terrain';

interface Props {
  data: GridStressResponse;
  height?: number;
}

export function stressColor(score: number): string {
  if (score >= 84) return '#ff2e63';
  if (score >= 65) return '#ff9e00';
  if (score >= 42) return '#fde047';
  return '#00f5d4';
}

const MapNavigator: React.FC<{
  data: GridStressResponse;
  focusZoneId: number | null;
  resetTick: number;
  zoomDelta: { dir: 1 | -1; tick: number } | null;
}> = ({ data, focusZoneId, resetTick, zoomDelta }) => {
  const map = useMap();

  React.useEffect(() => {
    if (zoomDelta) {
      if (zoomDelta.dir > 0) map.zoomIn();
      else map.zoomOut();
    }
  }, [zoomDelta, map]);

  React.useEffect(() => {
    if (resetTick > 0 && data.zone_summaries.length > 0) {
      const bounds = L.latLngBounds(
        data.zone_summaries.map((z) => [z.lat, z.lng] as [number, number])
      );
      map.flyToBounds(bounds.pad(0.28), { duration: 0.6 });
    }
  }, [resetTick, data.zone_summaries, map]);

  React.useEffect(() => {
    if (focusZoneId !== null) {
      const zone = data.zone_summaries.find((z) => z.zone_id === focusZoneId);
      if (zone) {
        map.flyTo([zone.lat, zone.lng], 14, { duration: 0.6 });
      }
    }
  }, [focusZoneId, data.zone_summaries, map]);

  return null;
};

export const InteractiveGridMap: React.FC<Props> = ({ data, height = 420 }) => {
  const [mapStyle, setMapStyle] = useState<MapStyle>('satellite');
  const [showFeeders, setShowFeeders] = useState(true);
  const [showLabels, setShowLabels] = useState(true);
  const [focusZoneId, setFocusZoneId] = useState<number | null>(null);
  const [resetTick, setResetTick] = useState(0);
  const [zoomDelta, setZoomDelta] = useState<{ dir: 1 | -1; tick: number } | null>(null);

  const feederLinks = data.zone_summaries
    .slice(1)
    .map((z, idx) => [
      [data.zone_summaries[idx].lat, data.zone_summaries[idx].lng] as [number, number],
      [z.lat, z.lng] as [number, number],
    ]);

  return (
    <div>
      <div className="controls-bar" style={{ marginBottom: 10, gap: 8 }}>
        <div className="toggle-group">
          <button
            className={mapStyle === 'satellite' ? 'active' : ''}
            onClick={() => setMapStyle('satellite')}
            title="Realistic Satellite Imagery with Roads & English Labels"
          >
            Satellite
          </button>
          <button
            className={mapStyle === 'street' ? 'active' : ''}
            onClick={() => setMapStyle('street')}
            title="Bright Street Map with English Labels"
          >
            Street Map
          </button>
          <button
            className={mapStyle === 'terrain' ? 'active' : ''}
            onClick={() => setMapStyle('terrain')}
            title="Topographic Terrain Map"
          >
            Terrain
          </button>
        </div>

        <div className="toggle-group">
          <button
            className={showFeeders ? 'active' : ''}
            onClick={() => setShowFeeders((v) => !v)}
            title="Toggle Grid Feeder Topology Lines"
          >
            Feeder Links
          </button>
          <button
            className={showLabels ? 'active' : ''}
            onClick={() => setShowLabels((v) => !v)}
            title="Toggle Zone Name Labels"
          >
            Zone Labels
          </button>
          <button
            onClick={() => setZoomDelta((prev) => ({ dir: 1, tick: (prev?.tick ?? 0) + 1 }))}
            title="Zoom In"
            aria-label="Zoom In"
            style={{ minWidth: 38, fontWeight: 700 }}
          >
            +
          </button>
          <button
            onClick={() => setZoomDelta((prev) => ({ dir: -1, tick: (prev?.tick ?? 0) + 1 }))}
            title="Zoom Out"
            aria-label="Zoom Out"
            style={{ minWidth: 38, fontWeight: 700 }}
          >
            &minus;
          </button>
          <button
            onClick={() => {
              setFocusZoneId(null);
              setResetTick((t) => t + 1);
            }}
            title="Fit All Dehradun Zones"
          >
            Fit City
          </button>
        </div>
      </div>

      <div style={{ width: '100%', height, borderRadius: 10, overflow: 'hidden' }}>
        <MapContainer
          center={[30.326, 78.015]}
          zoom={12}
          zoomControl={false}
          style={{ width: '100%', height: '100%' }}
        >
          <MapNavigator
            data={data}
            focusZoneId={focusZoneId}
            resetTick={resetTick}
            zoomDelta={zoomDelta}
          />

          {mapStyle === 'satellite' && (
            <>
              <TileLayer
                attribution="Tiles &copy; Esri"
                url="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
              />
              <TileLayer
                attribution="Roads &copy; Esri"
                url="https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}"
              />
              <TileLayer
                attribution="Labels &copy; Esri"
                url="https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}"
              />
            </>
          )}
          {mapStyle === 'street' && (
            <TileLayer
              attribution="Tiles &copy; Esri"
              url="https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}"
            />
          )}
          {mapStyle === 'terrain' && (
            <TileLayer
              attribution="Tiles &copy; Esri"
              url="https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}"
            />
          )}

          {showFeeders &&
            feederLinks.map((link, idx) => (
              <Polyline
                key={`feeder-${idx}`}
                positions={link}
                pathOptions={{ color: '#22d3ee', weight: 2.2, dashArray: '6 6', opacity: 0.8 }}
              />
            ))}

          {data.zone_summaries.map((z) => {
            const color = stressColor(z.max_stress_score);
            return (
              <React.Fragment key={z.zone_id}>
                <Polygon
                  positions={z.polygon as [number, number][]}
                  eventHandlers={{ click: () => setFocusZoneId(z.zone_id) }}
                  pathOptions={{
                    color,
                    fillColor: color,
                    fillOpacity: 0.5,
                    weight: 2.8,
                  }}
                >
                  <Tooltip sticky>
                    <div>
                      <strong>{z.zone_name}</strong> ({z.zone_type})
                      <br />
                      Max Stress: <strong>{z.max_stress_score}/100</strong> ({z.risk_tier})
                      <br />
                      Peak Net: {z.peak_net_load_mw} / {z.grid_capacity_mw} MW
                      <br />
                      Overload: {z.overload_hours}h | Deficit: {z.deficit_hours}h
                    </div>
                  </Tooltip>
                </Polygon>
                <CircleMarker
                  center={[z.lat, z.lng]}
                  radius={9}
                  eventHandlers={{ click: () => setFocusZoneId(z.zone_id) }}
                  pathOptions={{ color: '#fff', fillColor: color, fillOpacity: 0.95, weight: 1.8 }}
                >
                  {showLabels && (
                    <Tooltip permanent direction="top" offset={[0, -8]}>
                      <span style={{ fontSize: '0.72rem', fontWeight: 700 }}>{z.zone_name}</span>
                    </Tooltip>
                  )}
                </CircleMarker>
              </React.Fragment>
            );
          })}
        </MapContainer>
      </div>

      <div className="map-legend">
        <span className="map-legend-item">
          <span className="map-legend-dot" style={{ background: '#00f5d4' }} /> Low (&lt;42)
        </span>
        <span className="map-legend-item">
          <span className="map-legend-dot" style={{ background: '#fde047' }} /> Moderate (42–64)
        </span>
        <span className="map-legend-item">
          <span className="map-legend-dot" style={{ background: '#ff9e00' }} /> High (65–83)
        </span>
        <span className="map-legend-item">
          <span className="map-legend-dot" style={{ background: '#ff2e63' }} /> Critical (84+)
        </span>
        {showFeeders && (
          <span className="map-legend-item">
            <span className="map-legend-dot" style={{ background: '#22d3ee' }} /> Grid Feeder Links
          </span>
        )}
      </div>
    </div>
  );
};
