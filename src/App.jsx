import { useMemo, useState } from 'react';
import Header from './components/Header.jsx';
import Hero from './components/Hero.jsx';
import KpiCard from './components/KpiCard.jsx';
import MapExplorer from './components/MapExplorer.jsx';
import ChartsSection from './components/ChartsSection.jsx';
import CompareSection from './components/CompareSection.jsx';
import MethodSection from './components/MethodSection.jsx';
import Footer from './components/Footer.jsx';
import { TOWN } from './data/adoniData.js';
import {
  getKpiCards,
  getTownPriorities,
  getTownSummary,
} from './utils/analytics.js';
import { Icon } from './components/Icons.jsx';

export default function App() {
  const [focusAreaId, setFocusAreaId] = useState(null);

  const town = useMemo(() => getTownSummary(), []);
  const areas = town.ranked;
  const kpiCards = useMemo(() => getKpiCards(town), [town]);
  const priorities = useMemo(() => getTownPriorities(town), [town]);

  return (
    <div className="app-shell">
      <Header />

      <main>
        <Hero town={town} priorities={priorities} />

        <section className="section container" id="overview">
          <div className="section-head">
            <div>
              <span className="section-kicker">
                <Icon name="chart" size={14} />
                Overview
              </span>
              <h2>{TOWN.name} in four numbers</h2>
              <p>
                Each card shows mapped supply from the OpenStreetMap snapshot, not service quality.
                The bars break each total down by what is actually mapped.
              </p>
            </div>
            <span className="section-note">
              <Icon name="database" size={14} />
              {TOWN.surveyLabel} · {town.zoneCount} neighbourhoods
            </span>
          </div>

          <div className="kpi-grid">
            {kpiCards.map((card, index) => (
              <KpiCard key={card.key} card={card} index={index} />
            ))}
          </div>
        </section>

        <MapExplorer
          areas={areas}
          focusAreaId={focusAreaId}
          onSelectArea={setFocusAreaId}
          town={town}
        />

        <ChartsSection
          town={town}
          areas={areas}
          focusAreaId={focusAreaId}
          onSelectArea={setFocusAreaId}
        />

        <CompareSection areas={areas} />

        <MethodSection />
      </main>

      <Footer />
    </div>
  );
}
