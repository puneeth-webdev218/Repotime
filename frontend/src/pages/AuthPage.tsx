import React, { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Clock, Github, Loader2 } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

export function AuthPage() {
  const [searchParams] = useSearchParams();
  const initialMode = searchParams.get("mode") === "register" ? "register" : "login";
  const redirectTarget = searchParams.get("redirect") || "/dashboard";

  const [mode, setMode] = useState<"login" | "register">(initialMode);
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const { login, register } = useAuth();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === "login") {
        await login(email, password);
      } else {
        await register(email, username, fullName, password);
      }
      navigate(redirectTarget);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[#090d16] px-4 py-12">
      <Link to="/" className="mb-8 flex items-center gap-2.5">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-cyan-500">
          <Clock className="h-5 w-5 text-white" />
        </div>
        <span className="text-xl font-bold text-white">RepoTime</span>
      </Link>

      <Card className="w-full max-w-md">
        <CardHeader>
          <div className="mb-3 grid grid-cols-2 rounded-lg bg-[#090d16] p-1 border border-slate-800">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError(null);
              }}
              className={`rounded-md py-1.5 text-xs font-semibold transition-colors ${
                mode === "login" ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-white"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("register");
                setError(null);
              }}
              className={`rounded-md py-1.5 text-xs font-semibold transition-colors ${
                mode === "register" ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-white"
              }`}
            >
              Create Account
            </button>
          </div>
          <CardTitle>{mode === "login" ? "Welcome back" : "Create your RepoTime account"}</CardTitle>
          <CardDescription>
            {mode === "login"
              ? "Sign in to explore your repository timelines and architecture snapshots."
              : "Start analyzing Git repositories and architectural decisions."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            {error && (
              <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                {error}
              </div>
            )}

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300">
                {mode === "login" ? "Email or Username" : "Email Address"}
              </label>
              <Input
                type={mode === "login" ? "text" : "email"}
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder={mode === "login" ? "you@company.com or username" : "you@company.com"}
              />
            </div>

            {mode === "register" && (
              <>
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-300">Username</label>
                  <Input
                    required
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="architect_dev"
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-300">Full Name</label>
                  <Input
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Ada Lovelace"
                  />
                </div>
              </>
            )}

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300">Password</label>
              <Input
                type="password"
                required
                minLength={mode === "register" ? 8 : 1}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
              />
            </div>

            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
              {mode === "login" ? "Sign In" : "Register & Continue"}
            </Button>
          </form>

          <div className="mt-5 border-t border-slate-800 pt-4 text-center text-xs text-slate-400">
            <div className="flex items-center justify-center gap-1.5">
              <Github className="h-3.5 w-3.5" />
              <span>Connect GitHub OAuth or a PAT in Settings after sign-in for private repos.</span>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
