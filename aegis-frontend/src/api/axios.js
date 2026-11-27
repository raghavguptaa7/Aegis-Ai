import axios from 'axios';

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/';

const api = axios.create({
  baseURL: API_BASE,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request interceptor - Add auth token
api.interceptors.request.use((config) => {
  const authData = localStorage.getItem('aegis-auth-storage');

  if (authData) {
    try {
      const { state } = JSON.parse(authData);

      if (state?.githubToken) {
        config.headers.Authorization = `Bearer ${state.githubToken}`;
      }
    } catch (e) {
      console.error('Error parsing auth data:', e);
    }
  }

  return config;
});

// Response interceptor - Handle 401
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('aegis-auth-storage');
      window.location.href = '/login';
    }

    return Promise.reject(error);
  }
);

export default api;