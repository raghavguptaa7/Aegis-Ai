import { useEffect } from 'react';
import { useNavigate } from 'react-router-dom';

export default function OnboardingPage() {
  const navigate = useNavigate();

  useEffect(() => {
    // Redirect to settings for configuration
    navigate('/settings');
  }, [navigate]);

  return (
    <div className="min-h-screen flex items-center justify-center relative z-10">
      <div className="text-center">
        <div className="animate-spin rounded-full h-16 w-16 border-b-4 border-primary mx-auto mb-6"></div>
        <p className="text-xl text-gray-400">Redirecting to settings...</p>
      </div>
    </div>
  );
}