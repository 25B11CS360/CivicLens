import { useEffect, useRef } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import {
  AREA_BY_ID,
  HEALTH_TYPE_LABELS,
  ROAD_STYLES,
  SECTORS,
  TOWN,
  WATER_TYPE_LABELS,
} from '../data/adoniData.js';

/** Inline SVG glyphs used inside Leaflet's HTML markers and popups. */
const MARKER_GLYPHS = {
  roads: '<path d="M7 21 10 3M17 21 14 3M12 5v3M12 11.5v3M12 18v3"/>',
  water: '<path d="M12 3c3 4 6 7 6 11a6 6 0 0 1-12 0c0-4 3-7 6-11Z"/>',
  schools: '<path d="M3 21h18M5 21V9l7-4.5L19 9v12M9.5 21v-6h5v6"/>',
  health: '<path d="M12 3 4.5 6v5.5c0 4.6 3.1 7.9 7.5 9.5 4.4-1.6 7.5-4.9 7.5-9.5V6L12 3ZM12 8.2v7.6M8.2 12h7.6"/>',
};

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

function pointTypeLabel(asset) {
  if (asset.category === 'water') return WATER_TYPE_LABELS[asset.type] ?? 'Water point';
  if (asset.category === 'schools') return asset.type === 'college' ? 'College' : 'School';
  return HEALTH_TYPE_LABELS[asset.type] ?? 'Health facility';
}

function createMarkerIcon(asset) {
  const sector = SECTORS[asset.category];
  const isOpen = asset.category === 'health' && asset.openingHours === '24/7';
  return L.divIcon({
    className: 'asset-marker-wrap',
    html: `
      <span class="map-pin" style="--pin:${sector.color}" data-open="${isOpen ? 'true' : 'false'}">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor"
             stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          ${MARKER_GLYPHS[asset.category]}
        </svg>
      </span>`,
    iconSize: [34, 34],
    iconAnchor: [17, 17],
    popupAnchor: [0, -16],
  });
}

function createPointPopupHtml(asset) {
  const sector = SECTORS[asset.category];
  const zone = AREA_BY_ID[asset.zoneId];
  const typeLabel = pointTypeLabel(asset);
  const tags = [];
  if (asset.category === 'health' && asset.openingHours === '24/7') tags.push('Open 24/7');
  if (asset.category === 'health' && asset.phone) tags.push(`Phone: ${asset.phone}`);
  if (asset.category === 'health' && asset.beds) tags.push(`${asset.beds} beds`);
  if (asset.category === 'water') tags.push('OSM water infrastructure');
  if (asset.unnamed) tags.push('Unnamed in OSM');

  return `
    <div class="popup-card">
      <div class="popup-top">
        <span class="popup-cat" style="color:${sector.color}">
          <i style="background:${sector.color}"></i>${escapeHtml(sector.label)}
        </span>
        <span class="popup-status popup-status--${asset.category}">${escapeHtml(typeLabel)}</span>
      </div>
      <h3>${escapeHtml(asset.name)}</h3>
      <p class="popup-area">${escapeHtml(zone?.name ?? 'Adoni')}${zone ? ` · ${escapeHtml(zone.aliases[0])}` : ''}</p>
      ${tags.length ? `<p class="popup-tags">${tags.map((tag) => `<span>${escapeHtml(tag)}</span>`).join('')}</p>` : ''}
      <p class="popup-source">Mapped in OpenStreetMap</p>
    </div>`;
}

function createRoadPopupHtml(feature) {
  const props = feature.properties;
  const style = ROAD_STYLES[props.class] ?? ROAD_STYLES.unclassified;
  const zone = AREA_BY_ID[props.zoneId];
  const title = props.name || style.label;
  const ref = props.ref ? ` · ${props.ref}` : '';
  return `
    <div class="popup-card">
      <div class="popup-top">
        <span class="popup-cat" style="color:#D9822B">
          <i style="background:#D9822B"></i>Road
        </span>
        <span class="popup-status popup-status--roads">${escapeHtml(style.label)}</span>
      </div>
      <h3>${escapeHtml(title)}</h3>
      <p class="popup-area">${escapeHtml(zone?.name ?? 'Adoni')} · ${props.lengthKm.toFixed(2)} km${escapeHtml(ref)}</p>
      <p class="popup-source">OSM way ${escapeHtml(props.osmId)}</p>
    </div>`;
}

function roadStyle(feature, activeLayer, focusAreaId) {
  const props = feature.properties;
  const base = ROAD_STYLES[props.class] ?? ROAD_STYLES.unclassified;
  const inFocus = !focusAreaId || props.zoneId === focusAreaId;
  const roadMode = activeLayer === 'all' || activeLayer === 'roads';
  let opacity = 0.86;
  let weight = base.weight;

  if (!roadMode) {
    opacity = 0.2;
    weight = Math.min(base.weight, 1.5);
  } else if (focusAreaId && !inFocus) {
    opacity = 0.16;
    weight = Math.min(base.weight, 1.5);
  } else if (activeLayer === 'roads' && props.group === 'main') {
    weight = base.weight + 0.7;
    opacity = 0.96;
  }

  return {
    color: base.color,
    weight,
    opacity,
    dashArray: base.dashArray,
    lineCap: 'round',
    lineJoin: 'round',
  };
}

export default function DevelopmentMap({
  roadGeojson,
  pointAssets,
  activeLayer,
  focusAreaId,
  focusArea,
  selectedId,
  resetToken = 0,
  onSelectAsset,
}) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const roadsLayerRef = useRef(null);
  const markerGroupRef = useRef(null);
  const studyCircleRef = useRef(null);
  const onSelectAssetRef = useRef(onSelectAsset);
  onSelectAssetRef.current = onSelectAsset;

  // 1) Create the Leaflet map once.
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return undefined;

    const map = L.map(containerRef.current, {
      center: TOWN.center,
      zoom: TOWN.defaultZoom,
      minZoom: 12,
      maxZoom: 18,
      zoomControl: false,
      scrollWheelZoom: false,
      attributionControl: true,
      preferCanvas: true,
    });
    mapRef.current = map;

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      subdomains: 'abc',
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors',
    }).addTo(map);

    L.control.zoom({ position: 'bottomleft' }).addTo(map);

    // Dashed 3.5 km study-area ring — a visual frame, not an official boundary.
    studyCircleRef.current = L.circle(TOWN.coreCenter, {
      radius: TOWN.coreRadiusKm * 1000,
      color: '#1F6F54',
      weight: 1.6,
      opacity: 0.7,
      dashArray: '5 8',
      fillColor: '#1F6F54',
      fillOpacity: 0.025,
      interactive: false,
    }).addTo(map);

    // Road network (canvas-rendered lines).
    roadsLayerRef.current = L.geoJSON(roadGeojson, {
      style: (feature) => roadStyle(feature, 'all', null),
      onEachFeature: (feature, layer) => {
        layer.bindPopup(() => createRoadPopupHtml(feature), {
          className: 'asset-popup',
          maxWidth: 290,
          minWidth: 240,
          offset: [0, -2],
          autoPanPadding: [28, 28],
        });
        layer.on('click', () => {
          onSelectAssetRef.current?.(feature.properties.id);
        });
      },
    }).addTo(map);

    markerGroupRef.current = L.featureGroup().addTo(map);

    // Keep the map crisp when the responsive layout changes.
    const observer = new ResizeObserver(() => {
      map.invalidateSize({ animate: false });
    });
    observer.observe(containerRef.current);

    const raf = requestAnimationFrame(() => {
      map.invalidateSize({ animate: false });
      map.fitBounds(studyCircleRef.current.getBounds(), { padding: [18, 18], animate: false });
    });

    return () => {
      cancelAnimationFrame(raf);
      observer.disconnect();
      map.remove();
      mapRef.current = null;
      roadsLayerRef.current = null;
      markerGroupRef.current = null;
      studyCircleRef.current = null;
    };
  }, [roadGeojson]);

  // Close any open Leaflet popup when the detail card is dismissed.
  useEffect(() => {
    if (!selectedId && mapRef.current) {
      mapRef.current.closePopup();
    }
  }, [selectedId]);

  // 2) Restyle roads and rebuild pins whenever the layer or focused locality changes.
  useEffect(() => {
    const map = mapRef.current;
    const group = markerGroupRef.current;
    const roads = roadsLayerRef.current;
    if (!map || !group || !roads) return undefined;

    roads.eachLayer((layer) => {
      layer.setStyle(roadStyle(layer.feature, activeLayer, focusAreaId));
    });

    group.clearLayers();

    const categories =
      activeLayer === 'all'
        ? ['health', 'schools', 'water']
        : activeLayer === 'roads'
          ? []
          : [activeLayer];

    const visible = categories.flatMap((category) =>
      (pointAssets[category] ?? []).filter(
        (asset) => !focusAreaId || asset.zoneId === focusAreaId,
      ),
    );

    visible.forEach((asset) => {
      const sector = SECTORS[asset.category];
      const marker = L.marker([asset.lat, asset.lng], {
        icon: createMarkerIcon(asset),
        title: asset.name,
        alt: `${sector.label}: ${asset.name}`,
        keyboard: true,
        riseOnHover: true,
        riseOffset: 400,
        zIndexOffset: asset.category === 'health' && asset.openingHours === '24/7' ? 300 : 0,
      });

      marker.bindPopup(createPointPopupHtml(asset), {
        className: 'asset-popup',
        maxWidth: 290,
        minWidth: 240,
        offset: [0, -6],
        autoPanPadding: [28, 28],
      });

      marker.on('click', () => {
        onSelectAssetRef.current?.(asset.id);
      });

      marker.addTo(group);
    });

    const fitToView = () => {
      const currentMap = mapRef.current;
      const circle = studyCircleRef.current;
      if (!currentMap || !circle) return;

      if (focusArea && focusAreaId) {
        if (visible.length > 0) {
          currentMap.fitBounds(group.getBounds().pad(0.28), {
            padding: [24, 24],
            animate: true,
            duration: 0.55,
            maxZoom: 15.5,
          });
        } else {
          const zoneBounds = L.latLng(focusArea.center).toBounds(4600);
          currentMap.fitBounds(zoneBounds, {
            padding: [24, 24],
            animate: true,
            duration: 0.55,
            maxZoom: 15,
          });
        }
        return;
      }

      if (visible.length > 0) {
        currentMap.fitBounds(group.getBounds().pad(0.32), {
          padding: [24, 24],
          animate: true,
          duration: 0.55,
          maxZoom: 15,
        });
        return;
      }

      currentMap.fitBounds(circle.getBounds(), {
        padding: [18, 18],
        animate: true,
        duration: 0.55,
      });
    };

    fitToView();
    return undefined;
  }, [pointAssets, activeLayer, focusAreaId, focusArea, resetToken]);

  return (
    <div
      ref={containerRef}
      className="map-canvas"
      role="application"
      aria-label={`Interactive map of ${TOWN.name} showing roads, water points, schools and health facilities`}
    />
  );
}
