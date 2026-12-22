import { DATA_SOURCES, TOWN } from '../data/adoniData.js';
import { formatNumber } from '../utils/analytics.js';
import { Icon } from './Icons.jsx';

const INDEX_STEPS = [
  {
    title: 'Assign features to places',
    text: 'Every mapped road, health site, school and water point is assigned to the nearest of six OpenStreetMap neighbourhood centres.',
  },
  {
    title: 'Measure four raw indicators',
    text: 'Main-road share (% of mapped road length), water points, schools and colleges, and health facilities.',
  },
  {
    title: 'Scale each sector to the best',
    text: 'Each indicator is divided by the highest value observed in that sector across the six neighbourhoods, so the best-served place scores 100.',
  },
  {
    title: 'Average with equal weights',
    text: 'The overall relative access index is the simple mean of the four scaled scores. A score of 100 would mean leading in every sector.',
  },
];

export default function MethodSection() {
  const downloadHref = `${import.meta.env.BASE_URL}data/adoni.json`;

  return (
    <section className="section container" id="method">
      <div className="section-head">
        <div>
          <span className="section-kicker">
            <Icon name="database" size={14} />
            Method &amp; data
          </span>
          <h2>What the numbers are — and what they are not</h2>
          <p>
            This dashboard is built from an OpenStreetMap snapshot of {TOWN.name}. Everything is
            traceable to the supplied archive plus one clearly-labelled supplementary water query.
          </p>
        </div>
      </div>

      <div className="method-grid">
        <article className="card method-card method-card--wide">
          <div className="method-card-head">
            <div>
              <span className="chart-kicker">Data sources</span>
              <h3>Four layers, one study area</h3>
            </div>
            <span className="method-pill">
              <Icon name="shield" size={14} />
              ODbL 1.0 · OSM snapshot {TOWN.surveyLabel.replace('OSM snapshot · ', '')}
            </span>
          </div>

          <div className="table-scroll">
            <table className="source-table">
              <thead>
                <tr>
                  <th scope="col">Layer</th>
                  <th scope="col">Origin</th>
                  <th scope="col">Raw records</th>
                  <th scope="col">In dashboard</th>
                  <th scope="col">What is counted</th>
                </tr>
              </thead>
              <tbody>
                {DATA_SOURCES.map((source) => (
                  <tr key={source.id}>
                    <th scope="row">
                      <span className={`source-dot source-dot--${source.id}`} aria-hidden="true" />
                      {source.name}
                    </th>
                    <td>
                      <span className="source-origin">{source.origin}</span>
                      <code>{source.file}</code>
                    </td>
                    <td>{formatNumber(source.rawCount)}</td>
                    <td>
                      <strong>{formatNumber(source.usedCount)}</strong>
                    </td>
                    <td>{source.unit}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <p className="method-table-note">
            <Icon name="info" size={14} />
            Roads are kept whole when at least one of their mapped points falls inside the{' '}
            {TOWN.coreRadiusKm} km study ring around Adoni&apos;s centre; they are not clipped at the
            ring. Every mapped health site, school and retained water point falls inside it. Road
            length is calculated with the haversine formula.
          </p>
        </article>

        <article className="card method-card">
          <div className="method-card-head">
            <div>
              <span className="chart-kicker">Index formula</span>
              <h3>How the relative index works</h3>
            </div>
          </div>
          <ol className="method-steps">
            {INDEX_STEPS.map((step, index) => (
              <li key={step.title}>
                <span className="step-number">{String(index + 1).padStart(2, '0')}</span>
                <div>
                  <strong>{step.title}</strong>
                  <p>{step.text}</p>
                </div>
              </li>
            ))}
          </ol>
        </article>

        <article className="card method-card">
          <div className="method-card-head">
            <div>
              <span className="chart-kicker">Limitations</span>
              <h3>Read with care</h3>
            </div>
          </div>
          <ul className="method-caveats">
            <li>
              <Icon name="info" size={15} />
              <span>
                <strong>Mapped ≠ complete.</strong> OpenStreetMap is crowd-sourced. A missing
                facility means it is not mapped, not that it does not exist.
              </span>
            </li>
            <li>
              <Icon name="info" size={15} />
              <span>
                <strong>Supply, not quality.</strong> Counts do not measure road condition,
                staffing, bed capacity, water quality or service hours.
              </span>
            </li>
            <li>
              <Icon name="info" size={15} />
              <span>
                <strong>Water is supplementary.</strong> The supplied archive has no water layer, so
                nine water features come from a separate OSM Overpass snapshot.
              </span>
            </li>
            <li>
              <Icon name="info" size={15} />
              <span>
                <strong>Informal geographies.</strong> Neighbourhoods are nearest-centre catchments
                around OSM place nodes, not official wards. There is no population weighting.
              </span>
            </li>
          </ul>
        </article>
      </div>

      <div className="method-download">
        <div>
          <span className="chart-kicker">Open data</span>
          <strong>Take the processed dataset with you</strong>
          <p>
            One JSON file with all zones, road geometries and point assets. {TOWN.license}.
          </p>
        </div>
        <a className="btn btn-primary" href={downloadHref} download="adoni-dashboard-data.json">
          <Icon name="download" size={16} />
          Download processed JSON
        </a>
      </div>
    </section>
  );
}
