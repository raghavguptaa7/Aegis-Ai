import { Line } from 'react-chartjs-2';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Tooltip,
  Legend,
  Filler
} from 'chart.js';
import { useEffect, useState } from 'react';

ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Tooltip,
  Legend,
  Filler
);

function getIncidentTime(i) {
  return (
    i.created_at ||
    i.detected_at ||
    i.resolved_at ||
    i.updated_at ||
    null
  );
}

export default function MetricsChart({ incidents = [] }) {
  const [chartData, setChartData] = useState(null);

  const options = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { labels: { color: '#e8eaed' } }
    },
    scales: {
      y: {
        min: 0,
        max: 6,
        grid: { color: '#1e2433' },
        ticks: { color: '#9ca3af' }
      },
      x: {
        grid: { color: '#1e2433' },
        ticks: { color: '#9ca3af' }
      }
    }
  };

  useEffect(() => {
    if (!incidents.length) return;

    // Sort by time
    const sorted = [...incidents].sort(
      (a, b) => new Date(getIncidentTime(a)) - new Date(getIncidentTime(b))
    );

    const labels = [];

    const validIncidents = [];

    for (const i of sorted) {
      const ts =
        i.created_at ||
        i.detected_at ||
        i.resolved_at ||
        i.updated_at;

      if (!ts) continue;

      const d = new Date(ts);
      if (isNaN(d.getTime())) continue;

      labels.push(
        d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
      );

      validIncidents.push(i);
    }

    const errorRate = [];
    const incidentMarkers = [];

    let currentError = 0.2;
    let incidentActive = false;

    validIncidents.forEach((incident) => {
      // 🔴 Incident starts (spike ONCE)
      if (!incidentActive && incident.status !== 'resolved') {
        incidentActive = true;

        currentError =
          incident.severity === 'critical'
            ? 5
            : incident.severity === 'high'
            ? 3.5
            : 1.5;

        incidentMarkers.push(currentError); // 🔴 marker ONLY here
      }
      // ⏳ Incident ongoing
      else if (incidentActive && incident.status !== 'resolved') {
        incidentMarkers.push(null); // no repeated markers
      }
      // 📉 Incident resolved
      else if (incidentActive && incident.status === 'resolved') {
        incidentActive = false;
        currentError = Math.max(0.2, currentError * 0.4);
        incidentMarkers.push(null);
      }
      // 🟢 Normal baseline
      else {
        currentError = Math.max(0.2, currentError * 0.95);
        incidentMarkers.push(null);
      }

      errorRate.push(currentError);
    });

    // Latency follows error loosely (secondary signal)
    const latency = errorRate.map(e =>
      e > 3 ? 200 : e > 1 ? 160 : 110
    );

    setChartData({
      labels,
      datasets: [
        {
          label: 'Error Rate (%)',
          data: errorRate,
          borderColor: '#ff3366',
          backgroundColor: 'rgba(255, 51, 102, 0.1)',
          tension: 0.4,
          fill: true,
          pointRadius: 0
        },
        {
          label: 'Incidents',
          data: incidentMarkers,
          borderColor: '#ff3366',
          backgroundColor: '#ff3366',
          pointRadius: 5,
          pointHoverRadius: 7,
          showLine: false
        },
        {
          label: 'Latency (ms)',
          data: latency,
          borderColor: '#00d9ff',
          backgroundColor: 'rgba(0, 217, 255, 0.1)',
          tension: 0.4,
          fill: true,
          pointRadius: 0
        }
      ]
    });
  }, [incidents]);

  if (!chartData) return <div className="h-[300px]" />;

  return (
    <div className="h-[300px]">
      <Line data={chartData} options={options} />
    </div>
  );
}
