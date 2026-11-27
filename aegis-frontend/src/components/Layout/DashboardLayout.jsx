import { Link } from 'react-router-dom';
import { Activity, Settings, LogOut } from 'lucide-react';
import { useAuthStore } from '../../store/authStore';

export default function DashboardLayout({ children }) {
  const { user, logout } = useAuthStore();

  return (
    <div className="min-h-screen relative z-10">
      {/* Header */}
      <header className="bg-dark-card/80 backdrop-blur-xl border-b border-border sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-6 py-4 flex justify-between items-center">
          <Link to="/dashboard" className="flex items-center gap-4">
            <div className="w-10 h-10 bg-primary/10 rounded-lg flex items-center justify-center">
              <Activity className="w-6 h-6 text-primary" />
            </div>
            <div>
              <h1 className="text-xl font-bold font-mono text-primary">AEGIS</h1>
              <p className="text-xs text-gray-500">Autonomous Healing</p>
            </div>
          </Link>

          <div className="flex items-center gap-4">
            {user && (
              <div className="flex items-center gap-3 px-4 py-2 bg-dark-darker rounded-lg border border-border">
                {user.avatar && (
                  <img
                    src={user.avatar}
                    alt={user.username}
                    className="w-8 h-8 rounded-full"
                  />
                )}
                <span className="text-sm text-gray-300">@{user.username}</span>
              </div>
            )}

            <Link to="/settings">
              <button className="btn btn-secondary p-2">
                <Settings className="w-5 h-5" />
              </button>
            </Link>

            <button
              onClick={logout}
              className="btn btn-secondary p-2"
              title="Logout"
            >
              <LogOut className="w-5 h-5" />
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-8">
        {children}
      </main>
    </div>
  );
}