/**
 * CivicLens — Adoni dataset adapter.
 *
 * The numbers in `adoni.json` are derived from the supplied OpenStreetMap
 * snapshot by `scripts/build_dataset.py` (roads, health, schools) plus a
 * supplementary OSM Overpass query for water points. See `META.sources` and
 * the "Method" section in the UI for provenance and limitations.
 */
import dataset from './adoni.json';

export const META = dataset.meta;
export const TOWN_STATS = dataset.town;
export const ZONES = dataset.zones;
export const AREAS = dataset.zones;
export const ROAD_GEOJSON = dataset.roads;
export const POINT_ASSETS = {
  health: dataset.assets.health,
  schools: dataset.assets.schools,
  water: dataset.assets.water,
};
export const DATA_SOURCES = dataset.meta.sources;

export const TOWN = {
  id: 'adoni',
  name: dataset.meta.town,
  state: dataset.meta.state,
  district: dataset.meta.district,
  region: dataset.meta.region,
  pincodes: dataset.meta.pincodes,
  center: dataset.meta.center,
  defaultZoom: dataset.meta.zoom,
  coreCenter: dataset.meta.coreCenter,
  coreRadiusKm: dataset.meta.coreRadiusKm,
  surveyLabel: `OSM snapshot · ${dataset.meta.osmSnapshot}`,
  license: dataset.meta.license,
};

export const SECTORS = {
  roads: {
    key: 'roads',
    label: 'Roads',
    longLabel: 'Main roads',
    color: '#D9822B',
    soft: '#FBEDDD',
    icon: 'road',
  },
  water: {
    key: 'water',
    label: 'Water',
    longLabel: 'Water points mapped',
    color: '#2B7FA3',
    soft: '#E1F1F7',
    icon: 'droplet',
  },
  schools: {
    key: 'schools',
    label: 'Schools',
    longLabel: 'Schools & colleges mapped',
    color: '#6C5CCB',
    soft: '#ECE8FA',
    icon: 'school',
  },
  health: {
    key: 'health',
    label: 'Health',
    longLabel: 'Health facilities mapped',
    color: '#CF5369',
    soft: '#FBE5EA',
    icon: 'health',
  },
};

export const SECTOR_KEYS = ['roads', 'water', 'schools', 'health'];

export const ROAD_GROUP_LABELS = META.roadGroupLabels;
export const WATER_TYPE_LABELS = META.waterTypeLabels;
export const HEALTH_TYPE_LABELS = META.healthTypeLabels;

export const AREA_BY_ID = Object.fromEntries(ZONES.map((zone) => [zone.id, zone]));

export const ROAD_STYLES = {
  trunk: { label: 'Trunk road', color: '#B45309', weight: 4.2 },
  primary: { label: 'Primary road', color: '#D9822B', weight: 3.6 },
  secondary: { label: 'Secondary road', color: '#E09A45', weight: 3.0 },
  tertiary: { label: 'Tertiary road', color: '#C97B3C', weight: 2.4 },
  tertiary_link: { label: 'Tertiary link', color: '#C97B3C', weight: 2.0 },
  residential: { label: 'Residential street', color: '#7C8B85', weight: 1.25 },
  unclassified: { label: 'Unclassified road', color: '#9AA7A1', weight: 1.3 },
  service: { label: 'Service road', color: '#B3BDB8', weight: 1.0 },
  services: { label: 'Service road', color: '#B3BDB8', weight: 1.0 },
  living_street: { label: 'Living street', color: '#9AA7A1', weight: 1.2 },
  track: { label: 'Track', color: '#B9C3BD', weight: 0.9, dashArray: '3 5' },
  path: { label: 'Path', color: '#C6CEC9', weight: 0.8, dashArray: '2 4' },
  steps: { label: 'Steps', color: '#C6CEC9', weight: 0.8, dashArray: '2 4' },
};
