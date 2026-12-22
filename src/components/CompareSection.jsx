import { useMemo, useState } from 'react';
import { SECTORS, SECTOR_KEYS } from '../data/adoniData.js';
import {
  formatNumber,
  formatPct,
  getComparisonLeaders,
} from '../utils/analytics.js';
import ChartCanvas from './ChartCanvas.jsx';
import { Icon } from './Icons.jsx';

const RAW_LABELS = {
  roads: 'Main-road share',
  water: 'Water points',
  schools: 'Schools & colleges',
  health: 'Health facilities',
};

const RAW_HINTS = {
  roads: 'Share of mapped road length in trunk, primary, secondary or tertiary class.',
  water: 'Mapped water towers, storage tanks, ponds and water bodies.',
  schools: 'Mapped schools and colleges.',
  health: 'Mapped hospitals, clinics and doctors.',
};

const RAW_UNITS = {
  roads: '% of mapped length',
  water: 'mapped points',
  schools: 'institutions',
  health: 'sites',
};

const SECTOR_WORDS = {
  roads: 'main-road share',
  water: 'water points',
  schools: 'schools & colleges',
  health: 'health facilities',
};

function formatRaw(key, value) {
  if (key === 'roads') return formatPct(value);
  return formatNumber(value);
}

function rawTooltip(key, value) {
  if (key === 'roads') return `${formatPct(value)} main-road share`;
  if (key === 'water') return `${formatNumber(value)} mapped water point${value === 1 ? '' : 's'}`;
  if (key === 'schools') return `${formatNumber(value)} schools or colleges`;
  return `${formatNumber(value)} health facilit${value === 1 ? 'y' : 'ies'}`;
}

const ZERO_TIE_WORDS = {
  roads: 'a mapped main-road share',
  water: 'mapped water points',
  schools: 'schools or colleges',
  health: 'health facilities',
};

function tieNote(key, value) {
  if (value > 0) return `Both share ${rawTooltip(key, value)}.`;
  return `Neither neighbourhood has ${ZERO_TIE_WORDS[key]}.`;
}

function joinWords(words) {
  if (words.length === 0) return '';
  if (words.length === 1) return words[0];
  return `${words.slice(0, -1).join(', ')} and ${words[words.length - 1]}`;
}

function pickDefault(areas) {
  const leader = areas[0];
  const contrast =
    areas.find((area) => area.id === 'oldtown') ??
    areas.find((area) => area.id !== leader.id) ??
    leader;
  return [leader.id, contrast.id];
}

export default function CompareSection({ areas }) {
  const defaults = useMemo(() => pickDefault(areas), [areas]);
  const [areaAId, setAreaAId] = useState(defaults[0]);
  const [areaBId, setAreaBId] = useState(defaults[1]);

  const areaA = areas.find((area) => area.id === areaAId) ?? areas[0];
  const areaB =
    areas.find((area) => area.id === areaBId) ??
    areas.find((area) => area.id !== areaA.id) ??
    areas[0];

  const handleChangeA = (id) => {
    if (id === areaBId) {
      setAreaBId(areaAId);
    }
    setAreaAId(id);
  };

  const handleChangeB = (id) => {
    if (id === areaAId) {
      setAreaAId(areaBId);
    }
    setAreaBId(id);
  };

  const swap = () => {
    setAreaAId(areaBId);
    setAreaBId(areaAId);
  };

  const radarData = useMemo(
    () => ({
      labels: ['Roads', 'Water', 'Schools', 'Health'],
      datasets: [
        {
          label: areaA.name,
          data: SECTOR_KEYS.map((key) => Number(areaA.relative[key].toFixed(1))),
          raw: SECTOR_KEYS.map((key) => rawTooltip(key, areaA.raw[key])),
          backgroundColor: `${areaA.color}30`,
          borderColor: areaA.color,
          pointBackgroundColor: areaA.color,
          pointBorderColor: '#FCFAF6',
          pointBorderWidth: 2,
          pointRadius: 4.5,
          pointHoverRadius: 6,
          borderWidth: 2.5,
          fill: true,
        },
        {
          label: areaB.name,
          data: SECTOR_KEYS.map((key) => Number(areaB.relative[key].toFixed(1))),
          raw: SECTOR_KEYS.map((key) => rawTooltip(key, areaB.raw[key])),
          backgroundColor: `${areaB.color}30`,
          borderColor: areaB.color,
          pointBackgroundColor: areaB.color,
          pointBorderColor: '#FCFAF6',
          pointBorderWidth: 2,
          pointRadius: 4.5,
          pointHoverRadius: 6,
          borderWidth: 2.5,
          fill: true,
        },
      ],
    }),
    [areaA, areaB],
  );

  const radarOptions = useMemo(
    () => ({
      scales: {
        r: {
          min: 0,
          max: 100,
          beginAtZero: true,
          angleLines: { color: '#E8E3D9' },
          grid: { color: '#E8E3D9', circular: true },
          pointLabels: {
            color: '#3E4C46',
            font: { size: 12, weight: '700' },
          },
          ticks: {
            stepSize: 25,
            color: '#9AA39F',
            backdropColor: 'transparent',
            font: { size: 10 },
          },
        },
      },
      plugins: {
        legend: {
          position: 'bottom',
          align: 'center',
          labels: {
            usePointStyle: true,
            pointStyle: 'circle',
            boxWidth: 8,
            boxHeight: 8,
            padding: 18,
            color: '#4D5A54',
            font: { size: 12, weight: '600' },
          },
        },
        tooltip: {
          backgroundColor: '#163F34',
          padding: 12,
          cornerRadius: 10,
          callbacks: {
            label: (ctx) => ` ${ctx.dataset.label}: ${Math.round(ctx.parsed.r)} / 100 relative`,
            afterLabel: (ctx) => ` ${ctx.dataset.raw[ctx.dataIndex]}`,
          },
        },
      },
    }),
    [],
  );

  const { aLeads, bLeads, tied } = getComparisonLeaders(areaA, areaB);
  const leader = areaA.overall >= areaB.overall ? areaA : areaB;
  const trailer = leader.id === areaA.id ? areaB : areaA;
  const pointGap = Math.abs(leader.overall - trailer.overall).toFixed(1);
  const verdictNotes = [
    aLeads.length > 0
      ? `${areaA.name} is stronger on ${joinWords(aLeads.map((key) => SECTOR_WORDS[key]))}.`
      : null,
    bLeads.length > 0
      ? `${areaB.name} is stronger on ${joinWords(bLeads.map((key) => SECTOR_WORDS[key]))}.`
      : null,
    tied.length > 0 ? tied.map((key) => tieNote(key, areaA.raw[key])).join(' ') : null,
  ].filter(Boolean);

  return (
    <section className="section container" id="compare">
      <div className="section-head">
        <div>
          <span className="section-kicker">
            <Icon name="swap" size={14} />
            Compare neighbourhoods
          </span>
          <h2>Put two places side by side</h2>
          <p>
            Pick any two neighbourhoods to compare relative access across roads, water, schools and
            health. The radar scales each sector so the best-served neighbourhood scores 100; the
            rows below show the raw mapped numbers.
          </p>
        </div>
      </div>

      <div className="compare-pickers">
        <label className="compare-pick" style={{ '--area-color': areaA.color }}>
          <span className="pick-badge">Area A</span>
          <span className="pick-select-wrap">
            <select
              value={areaAId}
              onChange={(event) => handleChangeA(event.target.value)}
              aria-label="Choose first neighbourhood to compare"
            >
              {areas.map((area) => (
                <option key={area.id} value={area.id}>
                  {area.name} — {area.overall.toFixed(1)} / 100
                </option>
              ))}
            </select>
            <Icon name="chevronDown" size={16} />
          </span>
          <span className="pick-meta">
            Rank {areaA.rank} of {areas.length} · {areaA.aliases.join(' · ')}
          </span>
        </label>

        <button type="button" className="swap-btn" onClick={swap} aria-label="Swap areas A and B">
          <Icon name="swap" size={18} />
        </button>

        <label className="compare-pick" style={{ '--area-color': areaB.color }}>
          <span className="pick-badge">Area B</span>
          <span className="pick-select-wrap">
            <select
              value={areaBId}
              onChange={(event) => handleChangeB(event.target.value)}
              aria-label="Choose second neighbourhood to compare"
            >
              {areas.map((area) => (
                <option key={area.id} value={area.id}>
                  {area.name} — {area.overall.toFixed(1)} / 100
                </option>
              ))}
            </select>
            <Icon name="chevronDown" size={16} />
          </span>
          <span className="pick-meta">
            Rank {areaB.rank} of {areas.length} · {areaB.aliases.join(' · ')}
          </span>
        </label>
      </div>

      <div className="compare-grid">
        <article className="card compare-radar-card">
          <div className="compare-card-head">
            <div>
              <span className="chart-kicker">Relative access profile</span>
              <h3>Four-sector radar</h3>
            </div>
            <div className="radar-scores">
              <span style={{ '--dot': areaA.color }}>
                <i />
                {areaA.shortName} <strong>{areaA.overall.toFixed(1)}</strong>
              </span>
              <span style={{ '--dot': areaB.color }}>
                <i />
                {areaB.shortName} <strong>{areaB.overall.toFixed(1)}</strong>
              </span>
            </div>
          </div>

          <ChartCanvas
            type="radar"
            data={radarData}
            options={radarOptions}
            height={350}
            ariaLabel={`Radar chart comparing ${areaA.name} and ${areaB.name} on roads, water, schools and health`}
          />

          <p className="compare-foot">
            <Icon name="info" size={14} />
            Each axis is scaled to the best-served neighbourhood in that sector (best = 100).
            Overall is the equal-weight average of the four relative scores.
          </p>
        </article>

        <article className="card compare-table-card">
          <div className="compare-card-head">
            <div>
              <span className="chart-kicker">Head-to-head</span>
              <h3>Raw mapped numbers</h3>
            </div>
            <span className="compare-legend">
              <i style={{ background: areaA.color }} /> A
              <i style={{ background: areaB.color }} /> B
            </span>
          </div>

          <div className="compare-rows">
            {SECTOR_KEYS.map((key) => {
              const sector = SECTORS[key];
              const valueA = areaA.raw[key];
              const valueB = areaB.raw[key];
              const max = Math.max(valueA, valueB, 1);
              return (
                <div className="compare-row" key={key}>
                  <div className="compare-row-head">
                    <span
                      className="compare-sector-icon"
                      style={{ '--soft': sector.soft, '--accent': sector.color }}
                    >
                      <Icon name={sector.icon} size={16} />
                    </span>
                    <div>
                      <strong>{RAW_LABELS[key]}</strong>
                      <span>
                        {RAW_HINTS[key]} <em>· {RAW_UNITS[key]}</em>
                      </span>
                    </div>
                  </div>

                  <div className="compare-bars">
                    {[
                      { area: areaA, value: valueA },
                      { area: areaB, value: valueB },
                    ].map(({ area, value }) => {
                      const isWinner = value > (area.id === areaA.id ? valueB : valueA);
                      const width = value > 0 ? Math.max((value / max) * 100, 2) : 0;
                      return (
                        <div className="compare-bar-line" key={area.id}>
                          <span className="compare-bar-tag" style={{ color: area.color }}>
                            {area.id === areaA.id ? 'A' : 'B'}
                          </span>
                          <div className="compare-bar-track">
                            <i
                              style={{
                                width: `${width}%`,
                                background: area.color,
                              }}
                            />
                          </div>
                          <strong className={isWinner ? 'is-winner' : ''}>
                            {formatRaw(key, value)}
                          </strong>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </article>
      </div>

      <div className="compare-verdict" style={{ '--a-color': areaA.color, '--b-color': areaB.color }}>
        <span className="verdict-icon">
          <Icon name="sparkle" size={18} />
        </span>
        <div>
          <strong>
            {leader.name} leads overall at {leader.overall.toFixed(1)} / 100, {pointGap} points ahead
            of {trailer.name}.
          </strong>
          <p>{verdictNotes.join(' ')}</p>
        </div>
      </div>
    </section>
  );
}
