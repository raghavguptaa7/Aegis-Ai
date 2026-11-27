import { CheckCircle } from 'lucide-react';

export default function IncidentsList({ incidents }) {
  if (incidents.length === 0) {
    return (
      <div className="text-center py-12">
        <CheckCircle className="w-16 h-16 text-success mx-auto mb-4 opacity-30" />
        <p className="text-xl font-semibold text-gray-400">No incidents detected</p>
        <p className="text-sm text-gray-500 mt-2">Your system is healthy! ✨</p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {incidents.map((incident) => (
        <div
          key={incident.id}
          className="bg-dark-darker border border-border rounded-lg p-4 hover:border-primary transition-colors"
        >
          <div className="flex items-start justify-between mb-2">
            <span className="font-mono text-primary font-semibold text-sm">
              {incident.id}
            </span>
            <span className={`px-2 py-1 rounded text-xs font-bold ${
              incident.status === 'resolved'
                ? 'bg-success/10 text-success'
                : 'bg-warning/10 text-warning'
            }`}>
              {incident.status || 'active'}
            </span>
          </div>
          <div className="flex gap-4 text-sm text-gray-400 mb-2">
            <span>Type: {incident.type || 'ci_failure'}</span>
            <span>Severity: {incident.severity || 'high'}</span>
          </div>
          <p className="text-sm text-gray-300">
            {incident.error_message || incident.description || 'CI pipeline failure'}
          </p>
        </div>
      ))}
    </div>
  );
}