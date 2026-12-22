import { SECTORS, TOWN } from '../data/adoniData.js';
import { formatNumber, formatPct } from '../utils/analytics.js';
import { Icon } from './Icons.jsx';

export default function Hero({ town, priorities }) {
  const weakest = priorities[0];

  return (
    <section className="hero container" id="top">
      <div className="hero-copy">
        <div className="eyebrow">
          <Icon name="pin" size={15} />
          {TOWN.region} · {TOWN.state} · {TOWN.pincodes.join(' / ')}
        </div>

        <h1>
          A clearer view of <em>{TOWN.name}</em>, street by street.
        </h1>

        <p className="hero-lede">
          Roads, water points, schools and health facilities — mapped across {town.zoneCount}{' '}
          neighbourhoods, with the numbers that show where services cluster and where they are
          missing.
        </p>

        <div className="hero-facts" aria-label="Town facts">
          <span>
            <Icon name="layers" size={17} />
            {town.zoneCount} neighbourhoods
          </span>
          <span>
            <Icon name="road" size={17} />
            {formatNumber(town.roadSegments)} road segments
          </span>
          <span>
            <Icon name="target" size={17} />
            {town.coreRadiusKm} km study area
          </span>
          <span>
            <Icon name="building" size={17} />
            {formatNumber(town.health + town.schools + town.waterPoints)} mapped service points
          </span>
        </div>
      </div>

      <aside className="index-panel" aria-label="Adoni mapped access snapshot">
        <div className="index-panel-top">
          <span className="index-kicker">
            <Icon name="compass" size={15} />
            {TOWN.name} at a glance
          </span>
          <span className="index-year">{TOWN.surveyLabel}</span>
        </div>

        <div className="index-main">
          <div className="index-score">
            {town.roadKm.toFixed(1)}
            <span> km</span>
          </div>
          <span className="delta-pill">
            <Icon name="road" size={14} />
            mapped network
          </span>
        </div>
        <p className="index-caption">
          Mapped road length across {town.zoneCount} neighbourhoods. {formatPct(town.mainShare)} is
          main-road class; the rest is residential, service or track.
        </p>

        <div className="index-segments">
          {Object.values(SECTORS).map((sector) => (
            <div className="index-segment" key={sector.key}>
              <div className="index-segment-head">
                <span>
                  <i style={{ background: sector.color }} />
                  {sector.label}
                </span>
                <strong>{formatPct(town.coverage[sector.key])}</strong>
              </div>
              <div className="index-track">
                <div
                  className="index-fill"
                  style={{
                    width: `${Math.max(town.coverage[sector.key], 2)}%`,
                    background: sector.color,
                  }}
                />
              </div>
              <span className="index-segment-detail">{town.coverageDetail[sector.key]}</span>
            </div>
          ))}
        </div>

        <p className="index-note">
          <Icon name="sparkle" size={15} />
          <span>
            <strong>Lowest mapped coverage:</strong> {weakest.label} — {weakest.detail.toLowerCase()}.
          </span>
        </p>
      </aside>
    </section>
  );
}
