import { useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { useAuthStore } from "../store/authStore";
import api from "../api/axios";
import toast from "react-hot-toast";

export default function GithubCallback() {
  const navigate = useNavigate();
  const login = useAuthStore((state) => state.login);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const token = params.get("token");

    if (!token) {
      toast.error("Authentication failed");
      navigate("/login");
      return;
    }

    const completeLogin = async () => {
      try {
        // Store token temporarily so interceptor can use it
        login(null, token);

        // Fetch real user from backend
        const res = await api.get("/api/auth/me");

        login(
          {
            username: res.data.username,
            avatar: res.data.avatar_url,
            name: res.data.name,
          },
          token
        );

        toast.success("Login successful");
        navigate("/dashboard");
      } catch (err) {
        toast.error("Failed to fetch user info");
        navigate("/login");
      }
    };

    completeLogin();
  }, [navigate, login]);

  return (
    <div className="min-h-screen flex items-center justify-center">
      <p className="text-gray-400">Signing you in…</p>
    </div>
  );
}
