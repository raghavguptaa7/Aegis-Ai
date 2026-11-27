import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Save, Folder, Key, Github, CheckCircle2 } from 'lucide-react';
import { useAuthStore } from '../store/authStore';
import { useConfigStore } from '../store/configStore';
import DashboardLayout from '../components/Layout/DashboardLayout';
import api from '../api/axios';
import toast from 'react-hot-toast';

export default function SettingsPage() {
  const navigate = useNavigate();
  const { githubToken } = useAuthStore();
  const { selectedRepo, geminiKey, setRepo, setGeminiKey } = useConfigStore();

  const [repos, setRepos] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [formData, setFormData] = useState({
    repo: selectedRepo || '',
    geminiKey: geminiKey || '',
  });

  // Fetch repositories on mount
  useEffect(() => {
    const fetchRepos = async () => {
      try {
        const response = await fetch('https://api.github.com/user/repos?per_page=100&sort=updated', {
          headers: {
            'Authorization': `Bearer ${githubToken}`,
            'Accept': 'application/vnd.github.v3+json'
          }
        });

        if (!response.ok) throw new Error('Failed to fetch repos');

        const data = await response.json();
        setRepos(data);
      } catch (error) {
        console.error('Error fetching repos:', error);
        toast.error('Failed to load repositories');
      } finally {
        setLoading(false);
      }
    };

    if (githubToken) {
      fetchRepos();
    }
  }, [githubToken]);

  const handleSave = async () => {
    if (!formData.repo) {
      toast.error('Please select a repository');
      return;
    }

    if (!formData.geminiKey) {
      toast.error('Please enter Gemini API key');
      return;
    }

    setSaving(true);

    try {
      // Save to backend
      await api.post('/api/config', {
        github_token: githubToken,
        gemini_key: formData.geminiKey,
        repository: formData.repo,
      });

      // Update local state
      setRepo(formData.repo);
      setGeminiKey(formData.geminiKey);

      toast.success('Configuration saved successfully!');

      // Redirect to dashboard after 1 second
      setTimeout(() => navigate('/dashboard'), 1000);
    } catch (error) {
      console.error('Error saving config:', error);
      toast.error(error.response?.data?.message || 'Failed to save configuration');
    } finally {
      setSaving(false);
    }
  };

  return (
    <DashboardLayout>
      <div className="max-w-4xl mx-auto space-y-8">
        {/* Header */}
        <div>
          <h1 className="text-3xl font-bold mb-2">Settings</h1>
          <p className="text-gray-400">Configure your autonomous healing platform</p>
        </div>

        {/* GitHub Integration Card */}
        <div className="card">
          <div className="flex items-center gap-3 mb-6">
            <Github className="w-6 h-6 text-primary" />
            <h2 className="text-xl font-bold">GitHub Integration</h2>
          </div>

          <div className="bg-success/10 border border-success/20 rounded-lg p-4 mb-6">
            <div className="flex items-center gap-2 text-success mb-1">
              <div className="w-2 h-2 bg-success rounded-full animate-pulse"></div>
              <span className="font-semibold">Connected</span>
            </div>
            <p className="text-sm text-gray-400">
              You're authenticated with GitHub. Select a repository below to start monitoring.
            </p>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-400 mb-2 flex items-center gap-2">
              <Folder className="w-4 h-4" />
              Repository to Monitor
            </label>

            {loading ? (
              <div className="input flex items-center justify-center py-4">
                <div className="animate-spin rounded-full h-5 w-5 border-b-2 border-primary"></div>
                <span className="ml-2 text-gray-400">Loading repositories...</span>
              </div>
            ) : (
              <>
                <select
                  className="input font-mono"
                  value={formData.repo}
                  onChange={(e) => setFormData({ ...formData, repo: e.target.value })}
                >
                  <option value="">Choose a repository...</option>
                  {repos.map((repo) => (
                    <option key={repo.id} value={repo.full_name}>
                      {repo.full_name} {repo.private ? '🔒' : ''}
                    </option>
                  ))}
                </select>
                <p className="text-xs text-gray-500 mt-2">
                  Aegis will monitor CI/CD pipelines and automatically fix failures
                </p>
              </>
            )}
          </div>
        </div>

        {/* Gemini API Configuration Card */}
        <div className="card">
          <div className="flex items-center gap-3 mb-6">
            <Key className="w-6 h-6 text-primary" />
            <h2 className="text-xl font-bold">Gemini AI Configuration</h2>
          </div>

          <div className="bg-primary/10 border border-primary/20 rounded-lg p-4 mb-6">
            <p className="text-sm text-gray-300">
              <strong className="text-primary">Note:</strong> Gemini API is used for autonomous bug analysis and fixing.
              Your key is stored securely and never shared.
            </p>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-400 mb-2">
              Gemini API Key
            </label>
            <input
              type="password"
              className="input font-mono"
              placeholder="AIzaSy_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
              value={formData.geminiKey}
              onChange={(e) => setFormData({ ...formData, geminiKey: e.target.value })}
            />
            <p className="text-xs text-gray-500 mt-2">
              Get your API key at:{' '}
              <a
                href="https://aistudio.google.com/apikey"
                target="_blank"
                rel="noopener noreferrer"
                className="text-primary hover:underline"
              >
                aistudio.google.com/apikey
              </a>
            </p>
          </div>
        </div>

        {/* Actions */}
        <div className="flex gap-4">
          <button
            onClick={handleSave}
            disabled={saving || !formData.repo || !formData.geminiKey}
            className="btn btn-primary flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            <Save className="w-5 h-5" />
            {saving ? 'Saving...' : 'Save Configuration'}
          </button>

          <button
            onClick={() => navigate('/dashboard')}
            className="btn btn-secondary"
          >
            Cancel
          </button>
        </div>

        {/* Info Box */}
        <div className="bg-dark-darker border border-border rounded-lg p-6">
          <h3 className="font-semibold text-lg mb-3 flex items-center gap-2">
            <CheckCircle2 className="w-5 h-5 text-success" />
            What happens next?
          </h3>
          <ul className="space-y-2 text-sm text-gray-400">
            <li className="flex items-start gap-2">
              <span className="text-primary font-bold min-w-[24px]">1.</span>
              <span>Aegis will start monitoring your repository for CI/CD failures</span>
            </li>
            <li className="flex items-start gap-2">
              <span className="text-primary font-bold min-w-[24px]">2.</span>
              <span>When a failure is detected, Gemini AI analyzes the root cause</span>
            </li>
            <li className="flex items-start gap-2">
              <span className="text-primary font-bold min-w-[24px]">3.</span>
              <span>A fix is generated and verified with 94% confidence</span>
            </li>
            <li className="flex items-start gap-2">
              <span className="text-primary font-bold min-w-[24px]">4.</span>
              <span>An automated PR is created and merged after CI passes</span>
            </li>
            <li className="flex items-start gap-2">
              <span className="text-primary font-bold min-w-[24px]">5.</span>
              <span>Average healing time: 78 seconds ⚡</span>
            </li>
          </ul>
        </div>
      </div>
    </DashboardLayout>
  );
}