export default function LogsViewer({ logs }) {
  if (logs.length === 0) {
    return (
      <div className="text-center py-12">
        <p className="text-gray-400">No logs available</p>
      </div>
    );
  }

  return (
    <div className="bg-dark-darker rounded-lg p-4 font-mono text-sm max-h-96 overflow-y-auto">
      {logs.map((log, idx) => (
        <div key={idx} className="flex gap-3 py-1 hover:bg-dark/50 border-b border-border/30 last:border-0">
          <span className="text-gray-500 min-w-[80px] text-xs">
            {new Date(log.timestamp).toLocaleTimeString()}
          </span>
          <span className={`min-w-[60px] font-bold text-xs ${
            log.level === 'error' ? 'text-danger' :
            log.level === 'warning' ? 'text-warning' :
            log.level === 'success' ? 'text-success' :
            'text-primary'
          }`}>
            {log.level?.toUpperCase()}
          </span>
          <span className="text-gray-300 flex-1 text-xs">{log.message}</span>
        </div>
      ))}
    </div>
  );
}