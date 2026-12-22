import { formatNumber } from '../utils/analytics.js';
import { Icon } from './Icons.jsx';

export default function LocalityPanel({ areas, focusAreaId, onSelectArea, town }) {
  const leader = areas[0];
  const trailer = areas[areas.length - 1];

  return (
    <aside className="card locality-panel" aria-label="Neighbourhoods ranked by relative access index">
      <div className="panel-head">
        <span className="section-kicker">
          <Icon name="layers" size={14} />
          Neighbourhoods
        </span>
        <h2>Six places, one picture</h2>
        <p>
          Ranked by relative access index. Pick a neighbourhood to focus the map and highlight it
          in the charts.
        </p>
      </div>

      <div className="locality-list">
        {areas.map((area) => {
          const active = area.id === focusAreaId;
          return (
            <button
              key={area.id}
              type="button"
              className={`locality ${active ? 'is-active' : ''}`}
              style={{ '--area-color': area.color }}
              aria-pressed={active}
              onClick={() => onSelectArea(active ? null : area.id)}
            >
              <span className="locality-rank">{String(area.rank).padStart(2, '0')}</span>
              <span className="locality-body">
                <span className="locality-row">
                  <strong>{area.name}</strong>
                  <span className="locality-score">
                    {area.overall.toFixed(1)}
                    <small> /100</small>
                  </span>
                </span>
                <span className="locality-sub">{area.aliases.join(' · ')}</span>
                <span className="locality-metrics">
                  <span title="Mapped road length">
                    <Icon name="road" size={12} />
                    {formatNumber(area.stats.roads.totalKm, 1)} km
                  </span>
                  <span title="Mapped water points">
                    <Icon name="droplet" size={12} />
                    {area.stats.water.points}
                  </span>
                  <span title="Schools and colleges">
                    <Icon name="school" size={12} />
                    {area.stats.schools.total}
                  </span>
                  <span title="Health facilities">
                    <Icon name="health" size={12} />
                    {area.stats.health.total}
                  </span>
                </span>
                <span className="locality-track" aria-hidden="true">
                  <i style={{ width: `${Math.max(area.overall, 2)}%` }} />
                </span>
              </span>
            </button>
          );
        })}
      </div>

      <div className="locality-foot">
        <Icon name="sparkle" size={16} />
        <p>
          <strong>{leader.name}</strong> leads at {leader.overall.toFixed(1)} / 100.{' '}
          {trailer.name} trails at {trailer.overall.toFixed(1)} — a {town.spread.toFixed(1)}-point
          gap in mapped access.
        </p>
      </div>
    </aside>
  );
}
