import { useState, useEffect } from 'react';
import api from '../api/axios';

export const useDashboard = () => {
  const [stats, setStats] = useState(null);
  const [incidents, setIncidents] = useState([]);
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const fetchData = async () => {
    try {
      const [statsRes, incidentsRes, logsRes] = await Promise.all([
        api.get('/status'),
        api.get('/api/incidents?limit=10'),
        api.get('/api/logs/stream?limit=50')
      ]);

      setStats(statsRes.data);
      setIncidents(incidentsRes.data.incidents || []);
      setLogs(logsRes.data.logs || []);
      setError(null);
    } catch (err) {
      console.error('Error fetching dashboard data:', err);
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();

    // Poll every 5 seconds
    const interval = setInterval(fetchData, 5000);

    return () => clearInterval(interval);
  }, []);

  return { stats, incidents, logs, loading, error, refetch: fetchData };
};