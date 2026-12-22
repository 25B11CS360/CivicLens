import { formatNumber } from '../utils/analytics.js';
import { Icon } from './Icons.jsx';

function formatCompositionValue(item) {
  const digits = Number.isInteger(item.value) ? 0 : 1;
  return `${formatNumber(item.value, digits)}${item.unit ? ` ${item.unit}` : ''}`;
}

export default function KpiCard({ card, index = 0 }) {
  const total = card.composition.reduce((sum, item) => sum + item.value, 0) || 1;

  return (
    <article
      className="kpi-card reveal"
      style={{ '--accent': card.color, '--soft': card.soft, '--delay': `${index * 70}ms` }}
    >
      <div className="kpi-head">
        <span className="kpi-icon">
          <Icon name={card.icon} size={22} />
        </span>
        <span className="kpi-sector">{card.shortLabel}</span>
      </div>

      <h3>{card.title}</h3>

      <div className="kpi-value-row">
        <div className="kpi-value">{card.value}</div>
        <span className="kpi-unit">{card.unit}</span>
      </div>

      <p className="kpi-context">{card.context}</p>

      <div
        className="kpi-comp-bar"
        role="img"
        aria-label={`${card.title} composition: ${card.composition
          .map((item) => `${item.label} ${formatCompositionValue(item)}`)
          .join(', ')}`}
      >
        {card.composition.map((item) => (
          <span
            key={item.label}
            style={{
              width: `${(item.value / total) * 100}%`,
              background: item.color,
            }}
          />
        ))}
      </div>

      <ul className="kpi-legend">
        {card.composition.map((item) => (
          <li key={item.label}>
            <i style={{ background: item.color }} aria-hidden="true" />
            <span>{item.label}</span>
            <strong>{formatCompositionValue(item)}</strong>
          </li>
        ))}
      </ul>

      <p className="kpi-foot">{card.foot}</p>
    </article>
  );
}
