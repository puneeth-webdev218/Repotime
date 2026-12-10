import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { api } from "@/services/api";
import { useAuth } from "@/context/AuthContext";

export function GitHubCallbackPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { refreshUser } = useAuth();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const code = searchParams.get("code");
    if (!code) {
      setError("Missing GitHub authorization code.");
      return;
    }
    api
      .githubCallback(code)
      .then(async () => {
        await refreshUser();
        navigate("/settings");
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "GitHub OAuth connection failed.");
      });
  }, [searchParams, navigate, refreshUser]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#090d16] text-slate-200">
      <div className="rounded-xl border border-slate-800 bg-[#0f1624] p-6 text-center">
        {error ? (
          <div className="space-y-2">
            <p className="text-sm text-rose-400">{error}</p>
            <button onClick={() => navigate("/settings")} className="text-xs text-indigo-400 underline">
              Return to Settings
            </button>
          </div>
        ) : (
          <div className="flex items-center gap-2.5 text-sm">
            <Loader2 className="h-4 w-4 animate-spin text-indigo-400" />
            Completing GitHub OAuth connection...
          </div>
        )}
      </div>
    </div>
  );
}
