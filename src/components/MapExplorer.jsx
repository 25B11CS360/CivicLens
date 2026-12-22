import { useEffect, useMemo, useState } from 'react';
import {
  AREA_BY_ID,
  HEALTH_TYPE_LABELS,
  POINT_ASSETS,
  ROAD_GEOJSON,
  ROAD_STYLES,
  SECTORS,
  SECTOR_KEYS,
  TOWN,
  WATER_TYPE_LABELS,
} from '../data/adoniData.js';
import { formatNumber } from '../utils/analytics.js';
import DevelopmentMap from './DevelopmentMap.jsx';
import LocalityPanel from './LocalityPanel.jsx';
import { Icon } from './Icons.jsx';

const ROAD_BY_ID = new Map(ROAD_GEOJSON.features.map((feature) => [feature.properties.id, feature]));
const ALL_POINTS = [...POINT_ASSETS.health, ...POINT_ASSETS.schools, ...POINT_ASSETS.water];
const POINT_BY_ID = new Map(ALL_POINTS.map((asset) => [asset.id, asset]));

const LAYER_ITEMS = [
  { key: 'all', label: 'All layers', icon: 'layers', color: '#1F6F54' },
  ...SECTOR_KEYS.map((key) => ({
    key,
    label: SECTORS[key].label,
    icon: SECTORS[key].icon,
    color: SECTORS[key].color,
  })),
];

function pointTypeLabel(asset) {
  if (asset.category === 'water') return WATER_TYPE_LABELS[asset.type] ?? 'Water point';
  if (asset.category === 'schools') return asset.type === 'college' ? 'College' : 'School';
  return HEALTH_TYPE_LABELS[asset.type] ?? 'Health facility';
}

function buildSelectedAsset(selectedId) {
  if (!selectedId) return null;
  if (selectedId.startsWith('road-')) {
    const feature = ROAD_BY_ID.get(selectedId);
    if (!feature) return null;
    const props = feature.properties;
    const style = ROAD_STYLES[props.class] ?? ROAD_STYLES.unclassified;
    return {
      id: selectedId,
      category: 'roads',
      roadClass: style.label,
      roadGroup: props.group,
      name: props.name || style.label,
      zoneId: props.zoneId,
      lengthKm: props.lengthKm,
      osmId: props.osmId,
      ref: props.ref,
    };
  }
  return POINT_BY_ID.get(selectedId) ?? null;
}

function describeSelected(asset) {
  const zone = AREA_BY_ID[asset.zoneId];
  if (asset.category === 'roads') {
    return `${asset.roadClass} in ${zone?.name ?? TOWN.name} · ${asset.lengthKm.toFixed(2)} km mapped${
      asset.ref ? ` · ${asset.ref}` : ''
    }.`;
  }
  const typeLabel = pointTypeLabel(asset);
  if (asset.category === 'health') {
    const extras = [];
    if (asset.openingHours) extras.push(asset.openingHours === '24/7' ? 'open 24/7' : asset.openingHours);
    if (asset.phone) extras.push(`phone ${asset.phone}`);
    if (asset.beds) extras.push(`${asset.beds} beds`);
    return `${typeLabel} in ${zone?.name ?? TOWN.name}${extras.length ? ` · ${extras.join(' · ')}` : ''}.`;
  }
  if (asset.category === 'schools') {
    return `${typeLabel} in ${zone?.name ?? TOWN.name}${asset.unnamed ? ' · unnamed in OpenStreetMap' : ''}.`;
  }
  return `${typeLabel} in ${zone?.name ?? TOWN.name} · mapped water infrastructure in OpenStreetMap.`;
}

export default function MapExplorer({ areas, focusAreaId, onSelectArea, town }) {
  const [activeLayer, setActiveLayer] = useState('all');
  const [selectedId, setSelectedId] = useState(null);
  const [resetToken, setResetToken] = useState(0);

  const focusArea = focusAreaId ? AREA_BY_ID[focusAreaId] : null;

  // A new layer or locality starts with a clean selection.
  useEffect(() => {
    setSelectedId(null);
  }, [activeLayer, focusAreaId]);

  const scopedPoints = useMemo(
    () => (focusAreaId ? ALL_POINTS.filter((asset) => asset.zoneId === focusAreaId) : ALL_POINTS),
    [focusAreaId],
  );

  const scopedRoads = useMemo(
    () =>
      focusAreaId
        ? ROAD_GEOJSON.features.filter((feature) => feature.properties.zoneId === focusAreaId)
        : ROAD_GEOJSON.features,
    [focusAreaId],
  );

  const pointCount = (category) =>
    category === 'all'
      ? scopedPoints.length
      : scopedPoints.filter((asset) => asset.category === category).length;

  const countFor = (key) => {
    if (key === 'all') return scopedPoints.length + scopedRoads.length;
    if (key === 'roads') return scopedRoads.length;
    return pointCount(key);
  };

  const visibleCount =
    activeLayer === 'all'
      ? scopedPoints.length + scopedRoads.length
      : activeLayer === 'roads'
        ? scopedRoads.length
        : pointCount(activeLayer);

  const visibleNoun =
    activeLayer === 'all'
      ? 'mapped features'
      : activeLayer === 'roads'
        ? 'road segments'
        : activeLayer === 'health'
          ? 'health sites'
          : activeLayer === 'schools'
            ? 'schools & colleges'
            : 'water points';

  const selectedAsset = buildSelectedAsset(selectedId);
  const selectedSector = selectedAsset ? SECTORS[selectedAsset.category] : null;
  const selectedZone = selectedAsset ? AREA_BY_ID[selectedAsset.zoneId] : null;

  return (
    <section className="section container" id="map">
      <div className="map-layout">
        <div className="card map-card">
          <div className="map-head">
            <div>
              <span className="section-kicker">
                <Icon name="compass" size={14} />
                Interactive map
              </span>
              <h2>Explore {TOWN.name}, pin by pin</h2>
              <p>Switch a layer to inspect one sector, or tap any pin or road for its details.</p>
            </div>
            <span className="result-chip" aria-live="polite">
              <Icon name="pin" size={15} />
              {formatNumber(visibleCount)} {visibleNoun}
            </span>
          </div>

          <div className="layer-chips" role="group" aria-label="Filter map by sector">
            {LAYER_ITEMS.map((item) => {
              const active = activeLayer === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  className={`layer-chip ${active ? 'is-active' : ''}`}
                  style={{ '--chip-color': item.color }}
                  aria-pressed={active}
                  onClick={() => setActiveLayer(item.key)}
                >
                  <Icon name={item.icon} size={15} />
                  {item.label}
                  <span>{formatNumber(countFor(item.key))}</span>
                </button>
              );
            })}
          </div>

          {focusArea && (
            <div className="focus-strip" style={{ '--area-color': focusArea.color }}>
              <span>
                <Icon name="pin" size={15} />
                Focused on <strong>{focusArea.name}</strong>
                <em>{focusArea.aliases.join(' · ')}</em>
              </span>
              <button type="button" onClick={() => onSelectArea(null)}>
                Show all neighbourhoods
                <Icon name="close" size={13} />
              </button>
            </div>
          )}

          <div className="map-shell">
            <DevelopmentMap
              roadGeojson={ROAD_GEOJSON}
              pointAssets={POINT_ASSETS}
              activeLayer={activeLayer}
              focusAreaId={focusAreaId}
              focusArea={focusArea}
              selectedId={selectedId}
              resetToken={resetToken}
              onSelectAsset={setSelectedId}
            />

            <button
              type="button"
              className="map-reset"
              onClick={() => setResetToken((value) => value + 1)}
              title="Reset the map to the default view"
            >
              <Icon name="target" size={14} />
              Reset view
            </button>

            <div className="map-legend" aria-label="Map legend">
              <strong>Legend</strong>
              <span>
                <i className="legend-line legend-line--main" />
                Main road
              </span>
              <span>
                <i className="legend-line" />
                Local street
              </span>
              <span>
                <i className="legend-dot" style={{ background: SECTORS.health.color }} />
                Health
              </span>
              <span>
                <i className="legend-dot" style={{ background: SECTORS.schools.color }} />
                Schools
              </span>
              <span>
                <i className="legend-dot" style={{ background: SECTORS.water.color }} />
                Water
              </span>
            </div>
          </div>

          {selectedAsset && (
            <div
              className="selected-asset"
              role="status"
              style={{ '--accent': selectedSector.color, '--soft': selectedSector.soft }}
            >
              <span className="selected-icon">
                <Icon name={selectedSector.icon} size={20} />
              </span>
              <div className="selected-text">
                <span className="selected-kicker">
                  {selectedSector.label} · {selectedZone?.name ?? TOWN.name}
                </span>
                <strong>{selectedAsset.name}</strong>
                <p>{describeSelected(selectedAsset)}</p>
              </div>
              <div className="selected-side">
                <span className={`status-pill status-pill--${selectedAsset.category}`}>
                  {selectedAsset.category === 'roads'
                    ? selectedAsset.roadClass
                    : pointTypeLabel(selectedAsset)}
                </span>
                <span className="selected-meta">
                  {selectedAsset.category === 'roads'
                    ? `${selectedAsset.lengthKm.toFixed(2)} km`
                    : selectedAsset.category === 'health' && selectedAsset.openingHours === '24/7'
                      ? 'Open 24/7'
                      : selectedAsset.zoneId.toUpperCase()}
                </span>
              </div>
              <button
                type="button"
                className="icon-btn"
                aria-label="Close location details"
                onClick={() => setSelectedId(null)}
              >
                <Icon name="close" size={16} />
              </button>
            </div>
          )}

          <p className="map-foot">
            <Icon name="info" size={14} />
            Base map © OpenStreetMap contributors. The dashed {TOWN.coreRadiusKm} km ring is the
            study area, not an official ward boundary. Some OSM features are unnamed; they keep their
            mapped location.
          </p>
        </div>

        <LocalityPanel
          areas={areas}
          focusAreaId={focusAreaId}
          onSelectArea={onSelectArea}
          town={town}
        />
      </div>
    </section>
  );
}
