import { TOWN } from '../data/adoniData.js';
import { LogoMark } from './Icons.jsx';

export default function Footer() {
  return (
    <footer className="site-footer">
      <div className="container footer-inner">
        <div className="footer-brand">
          <LogoMark size={34} />
          <div>
            <strong>CivicLens</strong>
            <span>Local development dashboard · {TOWN.name}, {TOWN.state}</span>
          </div>
        </div>

        <nav className="footer-nav" aria-label="Footer links">
          <a href="#overview">Overview</a>
          <a href="#map">Map</a>
          <a href="#charts">Charts</a>
          <a href="#compare">Compare</a>
          <a href="#method">Method</a>
          <a href="#top">Back to top ↑</a>
        </nav>

        <p className="footer-note">
          Built with React, Chart.js and Leaflet. Map data © OpenStreetMap contributors, available
          under the Open Database License. Not an official government publication.
        </p>
      </div>
    </footer>
  );
}
