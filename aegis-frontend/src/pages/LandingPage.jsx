import { Shield, Zap, Bot, GitBranch, CheckCircle } from 'lucide-react';
import { motion } from 'framer-motion';

export default function LandingPage() {
  const handleGitHubLogin = () => {
    const clientId = import.meta.env.VITE_GITHUB_CLIENT_ID;

    const redirectUri =
      "http://localhost:8000/api/github/callback";

    window.location.href =
      "https://github.com/login/oauth/authorize" +
      `?client_id=${clientId}` +
      `&redirect_uri=${encodeURIComponent(redirectUri)}` +
      "&scope=repo,read:user";
  };

  return (
    <div className="min-h-screen flex flex-col items-center justify-center px-4 relative z-10">
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.6 }}
        className="text-center max-w-5xl w-full"
      >
        <div className="flex items-center justify-center gap-3 mb-6">
          <Shield className="w-16 h-16 text-primary" />
          <h1 className="text-7xl font-black text-primary font-mono tracking-tight">
            AEGIS
          </h1>
        </div>

        <motion.h2
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 0.2 }}
          className="text-5xl font-bold mb-4 bg-gradient-to-r from-primary via-success to-primary bg-clip-text text-transparent"
        >
          Autonomous Production Healing
        </motion.h2>

        <motion.p
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 0.3 }}
          className="text-xl text-gray-400 mb-12 max-w-2xl mx-auto leading-relaxed"
        >
          AI-powered agent that detects, fixes, and deploys bug fixes automatically.
          <br />
          <span className="text-primary font-semibold">Zero human intervention.</span> Complete autonomy.
        </motion.p>

        <motion.button
          initial={{ opacity: 0, scale: 0.9 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ delay: 0.4 }}
          onClick={handleGitHubLogin}
          className="btn btn-github px-10 py-5 text-lg flex items-center gap-3 mx-auto mb-4 shadow-2xl"
        >
          <svg className="w-7 h-7" fill="currentColor" viewBox="0 0 24 24">
            <path d="M12 2C6.477 2 2 6.477 2 12c0 4.42 2.865 8.17 6.839 9.49.5.092.682-.217.682-.482 0-.237-.008-.866-.013-1.7-2.782.603-3.369-1.34-3.369-1.34-.454-1.156-1.11-1.463-1.11-1.463-.908-.62.069-.608.069-.608 1.003.07 1.531 1.03 1.531 1.03.892 1.529 2.341 1.087 2.91.831.092-.646.35-1.086.636-1.336-2.22-.253-4.555-1.11-4.555-4.943 0-1.091.39-1.984 1.029-2.683-.103-.253-.446-1.27.098-2.647 0 0 .84-.269 2.75 1.025A9.578 9.578 0 0112 6.836c.85.004 1.705.114 2.504.336 1.909-1.294 2.747-1.025 2.747-1.025.546 1.377.203 2.394.1 2.647.64.699 1.028 1.592 1.028 2.683 0 3.842-2.339 4.687-4.566 4.935.359.309.678.919.678 1.852 0 1.336-.012 2.415-.012 2.743 0 .267.18.578.688.48C19.138 20.167 22 16.418 22 12c0-5.523-4.477-10-10-10z"/>
          </svg>
          Continue with GitHub
        </motion.button>

        <motion.p
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 0.5 }}
          className="text-sm text-gray-500 mb-16"
        >
          No signup form • No passwords • One-click authentication
        </motion.p>

        <div className="grid md:grid-cols-4 gap-6 mt-12">
          <FeatureCard
            icon={<Bot className="w-8 h-8" />}
            title="Autonomous"
            description="Detects & fixes bugs automatically"
            delay={0.6}
          />
          <FeatureCard
            icon={<Zap className="w-8 h-8" />}
            title="Fast"
            description="78s average heal time"
            delay={0.7}
          />
          <FeatureCard
            icon={<CheckCircle className="w-8 h-8" />}
            title="Reliable"
            description="94% success rate in production"
            delay={0.8}
          />
          <FeatureCard
            icon={<GitBranch className="w-8 h-8" />}
            title="GitHub Native"
            description="Automated PRs with CI"
            delay={0.9}
          />
        </div>
      </motion.div>
    </div>
  );
}

function FeatureCard({ icon, title, description, delay }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay }}
      whileHover={{ y: -5 }}
      className="card text-left"
    >
      <div className="text-primary mb-3">{icon}</div>
      <h3 className="text-lg font-bold mb-1">{title}</h3>
      <p className="text-sm text-gray-400">{description}</p>
    </motion.div>
  );
}