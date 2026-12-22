import { useEffect, useRef } from 'react';
import Chart from 'chart.js/auto';

Chart.defaults.font.family = "'DM Sans', system-ui, -apple-system, 'Segoe UI', sans-serif";
Chart.defaults.font.size = 12;
Chart.defaults.color = '#64716B';

export default function ChartCanvas({ type, data, options, height = 300, ariaLabel, className = '' }) {
  const canvasRef = useRef(null);
  const chartRef = useRef(null);
  const reducedMotion =
    typeof window !== 'undefined' &&
    window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;

    const chart = new Chart(canvas, {
      type,
      data,
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: reducedMotion ? false : { duration: 650, easing: 'easeOutQuart' },
        ...options,
      },
    });
    chartRef.current = chart;

    return () => {
      chart.destroy();
      chartRef.current = null;
    };
    // The chart instance is created once per canvas; data/options updates are applied below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [type, reducedMotion]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    chart.data = data;
    chart.options = {
      responsive: true,
      maintainAspectRatio: false,
      animation: reducedMotion ? false : { duration: 450, easing: 'easeOutQuart' },
      ...options,
    };
    chart.update();
  }, [data, options, reducedMotion]);

  return (
    <div className={`chart-wrap ${className}`} style={{ height }}>
      <canvas ref={canvasRef} role="img" aria-label={ariaLabel} />
    </div>
  );
}
