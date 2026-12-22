import {
  AREAS,
  AREA_BY_ID,
  SECTORS,
  SECTOR_KEYS,
  TOWN,
  TOWN_STATS,
} from '../data/adoniData.js';

/** Indian-format numbers, e.g. 1853 → "1,853". */
export function formatNumber(value, maximumFractionDigits = 0) {
  return new Intl.NumberFormat('en-IN', { maximumFractionDigits }).format(value);
}

/** One decimal place, e.g. 17.333 → "17.3%". */
export function formatPct(value, digits = 1) {
  return `${Number(value).toFixed(digits)}%`;
}

export function formatKm(value, digits = 1) {
  return `${Number(value).toFixed(digits)} km`;
}

function pct(part, total) {
  return total > 0 ? (part / total) * 100 : 0;
}

/**
 * Raw mapped indicators for one neighbourhood.
 * These are the numbers shown in tables and tooltips.
 */
export function getZoneRaw(zone) {
  return {
    roads: zone.stats.roads.mainShare,
    water: zone.stats.water.points,
    schools: zone.stats.schools.total,
    health: zone.stats.health.total,
  };
}

/** Best value observed in each sector — the denominator for relative scores. */
export function getSectorMaxima() {
  return SECTOR_KEYS.reduce((max, key) => {
    max[key] = Math.max(...AREAS.map((zone) => getZoneRaw(zone)[key]));
    return max;
  }, {});
}

/**
 * Relative access index.
 * Each sector is scaled so the best-served neighbourhood scores 100; the
 * overall index is the equal-weight mean of the four relative scores.
 */
export function getAreaSummary(zone, maxima = getSectorMaxima()) {
  const raw = getZoneRaw(zone);
  const relative = Object.fromEntries(
    SECTOR_KEYS.map((key) => [key, maxima[key] > 0 ? (raw[key] / maxima[key]) * 100 : 0]),
  );
  const overall =
    SECTOR_KEYS.reduce((sum, key) => sum + relative[key], 0) / SECTOR_KEYS.length;

  return {
    ...zone,
    raw,
    relative,
    scores: relative,
    overall,
  };
}

export function getRankedAreas() {
  const maxima = getSectorMaxima();
  return AREAS.map((zone) => getAreaSummary(zone, maxima))
    .sort((a, b) => b.overall - a.overall || a.name.localeCompare(b.name))
    .map((area, index) => ({ ...area, rank: index + 1 }));
}

/**
 * Town-level summary built from the mapped counts plus four "coverage"
 * indicators used in the hero snapshot and radar comparison:
 *   roads   → share of mapped road length that is main-road class
 *   water   → share of neighbourhoods with at least one mapped water point
 *   schools → share of neighbourhoods with at least one school or college
 *   health  → share of neighbourhoods with at least one health facility
 */
export function getTownSummary() {
  const ranked = getRankedAreas();
  const zoneCount = AREAS.length;

  const coverage = {
    roads: TOWN_STATS.mainShare,
    water: pct(TOWN_STATS.waterZones, zoneCount),
    schools: pct(TOWN_STATS.schoolZones, zoneCount),
    health: pct(TOWN_STATS.healthZones, zoneCount),
  };

  const coverageDetail = {
    roads: `${formatPct(TOWN_STATS.mainShare)} of mapped length is main-road class`,
    water: `${TOWN_STATS.waterZones} of ${zoneCount} neighbourhoods have a mapped water point`,
    schools: `${TOWN_STATS.schoolZones} of ${zoneCount} neighbourhoods have a school or college`,
    health: `${TOWN_STATS.healthZones} of ${zoneCount} neighbourhoods have a health facility`,
  };

  const avgRelativeIndex =
    ranked.reduce((sum, area) => sum + area.overall, 0) / Math.max(ranked.length, 1);

  return {
    ...TOWN_STATS,
    coreRadiusKm: TOWN.coreRadiusKm,
    zoneCount,
    ranked,
    coverage,
    coverageDetail,
    avgRelativeIndex,
    leader: ranked[0],
    trailer: ranked[ranked.length - 1],
    spread: ranked[0].overall - ranked[ranked.length - 1].overall,
  };
}

/** KPI card models for the four sectors. */
export function getKpiCards(town) {
  const cards = [
    {
      key: 'roads',
      title: 'Road network',
      value: town.roadKm.toFixed(1),
      unit: 'km mapped',
      context: `${formatPct(town.mainShare)} main-road share · ${formatNumber(town.roadSegments)} mapped segments`,
      foot: 'Main roads are trunk, primary, secondary and tertiary links.',
      composition: [
        { label: 'Main', value: town.roadGroups.main, unit: 'km', color: '#D9822B' },
        { label: 'Residential', value: town.roadGroups.residential, unit: 'km', color: '#EDB774' },
        { label: 'Service', value: town.roadGroups.service, unit: 'km', color: '#F3D6AE' },
        {
          label: 'Tracks & other',
          value: town.roadGroups.track + town.roadGroups.other,
          unit: 'km',
          color: '#D8DED9',
        },
      ],
    },
    {
      key: 'water',
      title: 'Water points',
      value: formatNumber(town.waterPoints),
      unit: 'mapped',
      context: `${town.waterZones} of ${town.zoneCount} neighbourhoods have at least one mapped water point`,
      foot: 'OSM water towers, storage tanks, ponds and water bodies.',
      composition: [
        { label: 'Towers', value: town.waterByType.water_tower, unit: '', color: '#2B7FA3' },
        { label: 'Tanks', value: town.waterByType.storage_tank, unit: '', color: '#69AAC5' },
        {
          label: 'Ponds & bodies',
          value: town.waterByType.pond + town.waterByType.water,
          unit: '',
          color: '#B7D9E6',
        },
      ],
    },
    {
      key: 'schools',
      title: 'Schools & colleges',
      value: formatNumber(town.schools),
      unit: 'institutions',
      context: `${town.schoolZones} of ${town.zoneCount} neighbourhoods have a school or college`,
      foot: `${town.schoolsOnly} schools and ${town.colleges} colleges mapped in the study area.`,
      composition: [
        { label: 'Schools', value: town.schoolsOnly, unit: '', color: '#6C5CCB' },
        { label: 'Colleges', value: town.colleges, unit: '', color: '#A99EE3' },
      ],
    },
    {
      key: 'health',
      title: 'Health facilities',
      value: formatNumber(town.health),
      unit: 'sites',
      context: `${town.healthZones} of ${town.zoneCount} neighbourhoods have a health facility`,
      foot: `${town.open24x7} sites are tagged as open 24/7 in OpenStreetMap.`,
      composition: [
        { label: 'Hospitals', value: town.hospitals, unit: '', color: '#CF5369' },
        { label: 'Clinics', value: town.clinics, unit: '', color: '#E68A99' },
        { label: 'Doctors', value: town.doctors, unit: '', color: '#F4C3CB' },
      ],
    },
  ];

  return cards.map((card) => {
    const sector = SECTORS[card.key];
    return {
      ...card,
      label: sector.longLabel,
      shortLabel: sector.label,
      color: sector.color,
      soft: sector.soft,
      icon: sector.icon,
    };
  });
}

/** Sectors ordered from weakest to strongest mapped coverage. */
export function getTownPriorities(town) {
  return SECTOR_KEYS.map((key) => ({
    key,
    ...SECTORS[key],
    score: town.coverage[key],
    detail: town.coverageDetail[key],
  })).sort((a, b) => a.score - b.score);
}

/** The three sectors where area A leads / trails area B (for the compare note). */
export function getComparisonLeaders(areaA, areaB) {
  const rawA = areaA.raw ?? getZoneRaw(areaA);
  const rawB = areaB.raw ?? getZoneRaw(areaB);
  const aLeads = [];
  const bLeads = [];
  SECTOR_KEYS.forEach((key) => {
    if (rawA[key] > rawB[key]) aLeads.push(key);
    else if (rawB[key] > rawA[key]) bLeads.push(key);
  });
  return { aLeads, bLeads, tied: SECTOR_KEYS.filter((key) => rawA[key] === rawB[key]) };
}

export function getZoneName(zoneId) {
  return AREA_BY_ID[zoneId]?.name ?? zoneId;
}
