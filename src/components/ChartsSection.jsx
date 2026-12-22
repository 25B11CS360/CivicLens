import { useMemo } from 'react';
import { AREA_BY_ID, SECTORS } from '../data/adoniData.js';
import { formatKm, formatNumber, formatPct } from '../utils/analytics.js';
import ChartCanvas from './ChartCanvas.jsx';
import { Icon } from './Icons.jsx';

const GRID = '#ECE8DF';
const INK = '#3E4C46';
const HEALTH_COLORS = ['#CF5369', '#E68A99', '#F4C3CB'];
const SCHOOL_COLORS = ['#6C5CCB', '#A99EE3'];
const ROAD_GROUP_COLORS = {
  main: '#D9822B',
  residential: '#EDB774',
  service: '#8FA39B',
  track: '#C9D2CD',
};

function withAlpha(hex, alpha) {
  return `${hex}${alpha}`;
}

export default function ChartsSection({ town, areas, focusAreaId, onSelectArea }) {
  const focusArea = focusAreaId ? AREA_BY_ID[focusAreaId] : null;

  // 1) Stacked bar — where health, education and water points cluster.
  const clusterData = useMemo(
    () => ({
      labels: areas.map((area) => area.shortName),
      datasets: [
        {
          label: 'Health sites',
          data: areas.map((area) => area.stats.health.total),
          backgroundColor: (ctx) =>
            focusAreaId && areas[ctx.dataIndex]?.id !== focusAreaId
              ? withAlpha(SECTORS.health.color, '45')
              : SECTORS.health.color,
          borderRadius: 4,
          borderSkipped: false,
          barPercentage: 0.72,
          categoryPercentage: 0.74,
        },
        {
          label: 'Schools & colleges',
          data: areas.map((area) => area.stats.schools.total),
          backgroundColor: (ctx) =>
            focusAreaId && areas[ctx.dataIndex]?.id !== focusAreaId
              ? withAlpha(SECTORS.schools.color, '45')
              : SECTORS.schools.color,
          borderRadius: 4,
          borderSkipped: false,
          barPercentage: 0.72,
          categoryPercentage: 0.74,
        },
        {
          label: 'Water points',
          data: areas.map((area) => area.stats.water.points),
          backgroundColor: (ctx) =>
            focusAreaId && areas[ctx.dataIndex]?.id !== focusAreaId
              ? withAlpha(SECTORS.water.color, '45')
              : SECTORS.water.color,
          borderRadius: 4,
          borderSkipped: false,
          barPercentage: 0.72,
          categoryPercentage: 0.74,
        },
      ],
    }),
    [areas, focusAreaId],
  );

  const clusterOptions = useMemo(
    () => ({
      indexAxis: 'y',
      interaction: { mode: 'index', intersect: false },
      scales: {
        x: {
          stacked: true,
          beginAtZero: true,
          ticks: { precision: 0, stepSize: 5, color: '#6B7771' },
          grid: { color: GRID, drawTicks: false },
          border: { display: false },
        },
        y: {
          stacked: true,
          grid: { display: false },
          border: { display: false },
          ticks: { color: INK, font: { size: 11.5, weight: '600' } },
        },
      },
      plugins: {
        legend: {
          position: 'bottom',
          align: 'start',
          labels: {
            usePointStyle: true,
            pointStyle: 'circle',
            boxWidth: 7,
            boxHeight: 7,
            padding: 16,
            color: '#56635D',
            font: { size: 12 },
          },
        },
        tooltip: {
          backgroundColor: '#163F34',
          padding: 12,
          cornerRadius: 10,
          titleFont: { size: 12.5, weight: '700' },
          bodyFont: { size: 12 },
          boxPadding: 4,
          callbacks: {
            title: (items) => areas[items[0]?.dataIndex]?.name ?? '',
            label: (ctx) => ` ${ctx.dataset.label}: ${ctx.parsed.x}`,
            afterBody: (items) => {
              const area = areas[items[0]?.dataIndex];
              if (!area) return '';
              const total =
                area.stats.health.total + area.stats.schools.total + area.stats.water.points;
              return `Total mapped services: ${total}`;
            },
          },
        },
      },
    }),
    [areas],
  );

  // 2) Doughnut — mapped road length by street group.
  const roadGroups = [
    { key: 'main', label: 'Main roads', value: town.roadGroups.main, color: ROAD_GROUP_COLORS.main },
    {
      key: 'residential',
      label: 'Residential streets',
      value: town.roadGroups.residential,
      color: ROAD_GROUP_COLORS.residential,
    },
    {
      key: 'service',
      label: 'Service & living streets',
      value: town.roadGroups.service,
      color: ROAD_GROUP_COLORS.service,
    },
    {
      key: 'track',
      label: 'Tracks, paths & other',
      value: town.roadGroups.track + town.roadGroups.other,
      color: ROAD_GROUP_COLORS.track,
    },
  ];

  const roadData = useMemo(
    () => ({
      labels: roadGroups.map((group) => group.label),
      datasets: [
        {
          data: roadGroups.map((group) => group.value),
          backgroundColor: roadGroups.map((group) => group.color),
          borderColor: '#FCFAF6',
          borderWidth: 3,
          hoverOffset: 6,
        },
      ],
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [town],
  );

  const roadOptions = useMemo(
    () => ({
      cutout: '68%',
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: '#163F34',
          padding: 12,
          cornerRadius: 10,
          callbacks: {
            label: (ctx) => {
              const value = ctx.parsed;
              const share = (value / town.roadKm) * 100;
              return ` ${formatKm(value)} · ${formatPct(share)} of network`;
            },
          },
        },
      },
    }),
    [town.roadKm],
  );

  // 3) Mini doughnuts — health and education facility mix.
  const healthData = useMemo(
    () => ({
      labels: ['Hospitals', 'Clinics', 'Doctors'],
      datasets: [
        {
          data: [town.hospitals, town.clinics, town.doctors],
          backgroundColor: HEALTH_COLORS,
          borderColor: '#FCFAF6',
          borderWidth: 3,
          hoverOffset: 5,
        },
      ],
    }),
    [town.hospitals, town.clinics, town.doctors],
  );

  const schoolData = useMemo(
    () => ({
      labels: ['Schools', 'Colleges'],
      datasets: [
        {
          data: [town.schoolsOnly, town.colleges],
          backgroundColor: SCHOOL_COLORS,
          borderColor: '#FCFAF6',
          borderWidth: 3,
          hoverOffset: 5,
        },
      ],
    }),
    [town.schoolsOnly, town.colleges],
  );

  const miniDonutOptions = useMemo(
    () => ({
      cutout: '67%',
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: '#163F34',
          padding: 10,
          cornerRadius: 9,
          callbacks: {
            label: (ctx) => {
              const total = ctx.dataset.data.reduce((sum, value) => sum + value, 0);
              const share = total ? Math.round((ctx.parsed / total) * 100) : 0;
              return ` ${ctx.label}: ${ctx.parsed} (${share}%)`;
            },
          },
        },
      },
    }),
    [],
  );

  // 4) Horizontal bars — road length by neighbourhood, coloured by area.
  const lengthData = useMemo(
    () => ({
      labels: areas.map((area) => area.shortName),
      datasets: [
        {
          label: 'Mapped road length',
          data: areas.map((area) => area.stats.roads.totalKm),
          backgroundColor: areas.map((area) =>
            focusAreaId && area.id !== focusAreaId ? withAlpha(area.color, '38') : area.color,
          ),
          borderRadius: 6,
          borderSkipped: false,
          barPercentage: 0.68,
        },
      ],
    }),
    [areas, focusAreaId],
  );

  const lengthOptions = useMemo(
    () => ({
      indexAxis: 'y',
      scales: {
        x: {
          beginAtZero: true,
          grid: { color: GRID, drawTicks: false },
          border: { display: false },
          ticks: { color: '#6B7771', callback: (value) => `${value} km` },
        },
        y: {
          grid: { display: false },
          border: { display: false },
          ticks: { color: INK, font: { size: 11.5, weight: '600' } },
        },
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: '#163F34',
          padding: 12,
          cornerRadius: 10,
          callbacks: {
            title: (items) => areas[items[0]?.dataIndex]?.name ?? '',
            label: (ctx) => {
              const area = areas[ctx.dataIndex];
              return ` ${formatKm(ctx.parsed.x)} mapped · ${formatPct(area.stats.roads.mainShare)} main-road share`;
            },
            afterBody: (items) => {
              const area = areas[items[0]?.dataIndex];
              return area ? `${formatNumber(area.stats.roads.segments)} mapped road segments` : '';
            },
          },
        },
      },
    }),
    [areas],
  );

  return (
    <section className="section container" id="charts">
      <div className="section-head">
        <div>
          <span className="section-kicker">
            <Icon name="chart" size={14} />
            Sector deep dive
          </span>
          <h2>Four services, one connected picture</h2>
          <p>
            Chart the mapped network and see how facilities cluster across neighbourhoods. Focus a
            neighbourhood on the map to highlight it here.
          </p>
        </div>
        {focusArea ? (
          <div className="focus-chip" style={{ '--area-color': focusArea.color }}>
            <Icon name="pin" size={14} />
            Highlighting <strong>{focusArea.name}</strong>
            <button type="button" onClick={() => onSelectArea(null)} aria-label="Clear highlighted neighbourhood">
              <Icon name="close" size={13} />
            </button>
          </div>
        ) : (
          <span className="section-note">
            <Icon name="info" size={14} />
            Click a neighbourhood in the map panel to highlight it.
          </span>
        )}
      </div>

      <div className="charts-grid">
        <article className="card chart-card chart-card--wide">
          <div className="chart-head">
            <div>
              <span className="chart-kicker">Service clustering</span>
              <h3>Where mapped services cluster</h3>
              <p>Health sites, schools and water points by neighbourhood.</p>
            </div>
            <span className="chart-total">
              {formatNumber(town.health + town.schools + town.waterPoints)}
              <small> services</small>
            </span>
          </div>
          <ChartCanvas
            type="bar"
            data={clusterData}
            options={clusterOptions}
            height={330}
            ariaLabel="Stacked bar chart of health sites, schools and water points in each Adoni neighbourhood"
          />
        </article>

        <article className="card chart-card">
          <div className="chart-head">
            <div>
              <span className="chart-kicker">Road network</span>
              <h3>What the streets are made of</h3>
              <p>{formatPct(town.mainShare)} of mapped length is main-road class.</p>
            </div>
          </div>
          <div className="donut-layout">
            <div className="donut-canvas">
              <ChartCanvas
                type="doughnut"
                data={roadData}
                options={roadOptions}
                height={210}
                ariaLabel="Doughnut chart of mapped road length by street group"
              />
              <div className="donut-center" aria-hidden="true">
                <strong>{town.roadKm.toFixed(1)}</strong>
                <span>km mapped</span>
              </div>
            </div>
            <ul className="chart-legend chart-legend--grid">
              {roadGroups.map((group) => (
                <li key={group.key}>
                  <i style={{ background: group.color }} aria-hidden="true" />
                  <span>{group.label}</span>
                  <strong>{formatKm(group.value)}</strong>
                </li>
              ))}
            </ul>
          </div>
        </article>

        <article className="card chart-card">
          <div className="chart-head">
            <div>
              <span className="chart-kicker">Facility mix</span>
              <h3>What the pins represent</h3>
              <p>Hospitals dominate health sites; colleges outnumber schools.</p>
            </div>
          </div>
          <div className="mini-donut-grid">
            <div className="mini-donut">
              <div className="donut-canvas">
                <ChartCanvas
                  type="doughnut"
                  data={healthData}
                  options={miniDonutOptions}
                  height={168}
                  ariaLabel="Doughnut chart of health sites by type"
                />
                <div className="donut-center donut-center--small" aria-hidden="true">
                  <strong>{town.health}</strong>
                  <span>sites</span>
                </div>
              </div>
              <h4>Health sites</h4>
              <ul className="chart-legend chart-legend--compact">
                {healthData.labels.map((label, index) => (
                  <li key={label}>
                    <i style={{ background: HEALTH_COLORS[index] }} aria-hidden="true" />
                    <span>{label}</span>
                    <strong>{healthData.datasets[0].data[index]}</strong>
                  </li>
                ))}
              </ul>
            </div>

            <div className="mini-donut">
              <div className="donut-canvas">
                <ChartCanvas
                  type="doughnut"
                  data={schoolData}
                  options={miniDonutOptions}
                  height={168}
                  ariaLabel="Doughnut chart of schools and colleges"
                />
                <div className="donut-center donut-center--small" aria-hidden="true">
                  <strong>{town.schools}</strong>
                  <span>institutions</span>
                </div>
              </div>
              <h4>Schools & colleges</h4>
              <ul className="chart-legend chart-legend--compact">
                {schoolData.labels.map((label, index) => (
                  <li key={label}>
                    <i style={{ background: SCHOOL_COLORS[index] }} aria-hidden="true" />
                    <span>{label}</span>
                    <strong>{schoolData.datasets[0].data[index]}</strong>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </article>

        <article className="card chart-card">
          <div className="chart-head">
            <div>
              <span className="chart-kicker">Street length</span>
              <h3>Road length by neighbourhood</h3>
              <p>Old Town, SKD Colony and Kranthi Nagar hold most mapped streets.</p>
            </div>
          </div>
          <ChartCanvas
            type="bar"
            data={lengthData}
            options={lengthOptions}
            height={300}
            ariaLabel="Horizontal bar chart of mapped road length in each Adoni neighbourhood"
          />
        </article>
      </div>
    </section>
  );
}
