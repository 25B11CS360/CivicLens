import { Icon, LogoMark } from './Icons.jsx';
import { TOWN } from '../data/adoniData.js';

export default function Header() {
  return (
    <header className="site-header">
      <div className="container header-inner">
        <a className="brand" href="#top" aria-label="CivicLens home">
          <LogoMark />
          <span className="brand-text">
            <strong>CivicLens</strong>
            <small>Local development dashboard</small>
          </span>
        </a>

        <nav className="main-nav" aria-label="Page sections">
          <a href="#overview">Overview</a>
          <a href="#map">Map</a>
          <a href="#charts">Charts</a>
          <a href="#compare">Compare</a>
          <a href="#method">Method</a>
        </nav>

        <div className="header-actions">
          <span
            className="demo-badge"
            title={`OpenStreetMap snapshot for ${TOWN.name}, ${TOWN.surveyLabel}`}
          >
            <span className="demo-dot" aria-hidden="true" />
            OSM snapshot
          </span>
          <a className="btn btn-primary btn-sm" href="#compare">
            <Icon name="chart" size={16} />
            Compare areas
          </a>
        </div>
      </div>
    </header>
  );
}
