import { useState } from 'react';
import { Activity, AlertCircle, CheckCircle, Clock } from 'lucide-react';
import { useDashboard } from '../hooks/useDashboard';
import DashboardLayout from '../components/Layout/DashboardLayout';
import StatsCard from '../components/Dashboard/StatsCard';
import IncidentsList from '../components/Dashboard/IncidentsList';
import LogsViewer from '../components/Dashboard/LogsViewer';
import MetricsChart from '../components/Dashboard/MetricsChart';

export default function DashboardPage() {
  const { stats, incidents, logs, loading } = useDashboard();
  const [activeTab, setActiveTab] = useState('incidents');

  const systemStats = stats?.system || {};
  const agentStats = stats?.agents?.planner?.stats || {};


  const successfulHeals = agentStats.successful_heals || 0;
  const failedHeals = agentStats.failed_heals || 0;
  const rollbacks = agentStats.rollbacks || 0;
  const confidenceRejections = agentStats.confidence_rejections || 0;

  const totalAttempts =
    successfulHeals +
    failedHeals +
    rollbacks +
    confidenceRejections;

  const successRate =
    totalAttempts > 0
      ? Math.round((successfulHeals / totalAttempts) * 100)
      : 100;

  const avgHealTime =
  typeof agentStats.average_healing_time === 'number' &&
  agentStats.average_healing_time > 0
    ? `${Math.round(agentStats.average_healing_time)}s`
    : '--';



  // Keep only latest incident per repository + type
  const filteredIncidentsMap = (incidents || []).reduce((acc, incident) => {
    const repo = incident.repository || incident.metadata?.repository || 'unknown';
    const key = `${repo}-${incident.type}`;

    if (!acc[key]) {
      acc[key] = incident;
    } else {
      const existing = acc[key];
      if (new Date(incident.created_at) > new Date(existing.created_at)) {
        acc[key] = incident;
      }
    }

    return acc;
  }, {});

  const displayIncidents = Object.values(filteredIncidentsMap);

  return (
    <DashboardLayout>
      {/* Stats Grid */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mb-8">
        <StatsCard
          label="Active Incidents"
          value={systemStats.active_incidents || 0}
          icon={<AlertCircle className="w-6 h-6" />}
          color="warning"
        />
        <StatsCard
          label="Resolved Today"
          value={systemStats.resolved_today || 0}
          icon={<CheckCircle className="w-6 h-6" />}
          color="success"
          change="+100%"
        />
        <StatsCard
          label="Avg Heal Time"
          value={avgHealTime}
          icon={<Clock className="w-6 h-6" />}
          color="primary"
        />
        <StatsCard
          label="Success Rate"
          value={`${successRate}%`}
          icon={<Activity className="w-6 h-6" />}
          color="success"
        />
      </div>

      {/* Tabs Section */}
      <div className="card">
        <div className="flex items-center justify-between mb-6">
          <h2 className="text-2xl font-bold">System Activity</h2>
          <div className="flex gap-2">
            <TabButton
              active={activeTab === 'incidents'}
              onClick={() => setActiveTab('incidents')}
            >
              Incidents
            </TabButton>
            <TabButton
              active={activeTab === 'metrics'}
              onClick={() => setActiveTab('metrics')}
            >
              Metrics
            </TabButton>
            <TabButton
              active={activeTab === 'logs'}
              onClick={() => setActiveTab('logs')}
            >
              Logs
            </TabButton>
          </div>
        </div>

        {loading ? (
          <div className="text-center py-12">
            <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary mx-auto"></div>
            <p className="text-gray-400 mt-4">Loading data...</p>
          </div>
        ) : (
          <>
            {activeTab === 'incidents' && <IncidentsList incidents={displayIncidents} />}
            {activeTab === 'metrics' && <MetricsChart incidents={incidents} />}
            {activeTab === 'logs' && <LogsViewer logs={logs} />}
          </>
        )}
      </div>
    </DashboardLayout>
  );
}

function TabButton({ active, onClick, children }) {
  return (
    <button
      onClick={onClick}
      className={`px-4 py-2 rounded-lg font-medium transition-all ${
        active
          ? 'bg-primary text-dark'
          : 'bg-dark-darker text-gray-400 hover:text-gray-200'
      }`}
    >
      {children}
    </button>
  );
}