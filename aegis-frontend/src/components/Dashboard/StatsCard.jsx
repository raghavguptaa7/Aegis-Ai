import { motion } from 'framer-motion';

export default function StatsCard({ label, value, icon, color, change }) {
  const colors = {
    primary: 'text-primary',
    success: 'text-success',
    warning: 'text-warning',
    danger: 'text-danger',
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      className="card hover:scale-105 transition-transform"
    >
      <div className="flex items-start justify-between mb-3">
        <div className={`p-2 rounded-lg bg-${color}/10`}>
          <div className={colors[color]}>{icon}</div>
        </div>
        {change && (
          <span className="text-xs text-success font-semibold">{change}</span>
        )}
      </div>
      <div className="text-sm text-gray-400 mb-1">{label}</div>
      <div className={`text-3xl font-bold ${colors[color]}`}>{value}</div>
    </motion.div>
  );
}