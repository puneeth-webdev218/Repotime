import React, { useState } from "react";
import { CheckCircle2, Cpu, Github, KeyRound, Loader2, Trash2, User as UserIcon } from "lucide-react";
import { AppLayout } from "@/layouts/AppLayout";
import { useAuth } from "@/context/AuthContext";
import { useRepositories } from "@/hooks/useRepositories";
import { api } from "@/services/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input, Select } from "@/components/ui/input";
import { useMutation, useQueryClient } from "@tanstack/react-query";

export function SettingsPage() {
  const { user, refreshUser } = useAuth();
  const { data: repos } = useRepositories();
  const queryClient = useQueryClient();

  const [fullName, setFullName] = useState(user?.full_name || "");
  const [llmProvider, setLlmProvider] = useState(user?.preferred_llm_provider || "groq");
  const [llmModel, setLlmModel] = useState(user?.preferred_llm_model || "openai/gpt-oss-120b");
  const [llmApiKey, setLlmApiKey] = useState("");
  const [githubPat, setGithubPat] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const deleteRepoMutation = useMutation({
    mutationFn: (id: string) => api.deleteRepository(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["repositories"] }),
  });

  const handleSaveProfileAndLlm = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setStatusMsg(null);
    setErrorMsg(null);
    try {
      await api.updateSettings({
        full_name: fullName,
        preferred_llm_provider: llmProvider,
        preferred_llm_model: llmModel,
        ...(llmApiKey.trim() ? { llm_api_key: llmApiKey.trim() } : {}),
      });
      setLlmApiKey("");
      await refreshUser();
      setStatusMsg("Profile and LLM preferences updated.");
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to update settings.");
    } finally {
      setSaving(false);
    }
  };

  const handleConnectPat = async (e: React.FormEvent) => {
    e.preventDefault();
    setStatusMsg(null);
    setErrorMsg(null);
    try {
      await api.connectGitHubToken(githubPat.trim());
      setGithubPat("");
      await refreshUser();
      setStatusMsg("GitHub account connected securely.");
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to verify GitHub token.");
    }
  };

  const handleGitHubOAuth = async () => {
    setErrorMsg(null);
    try {
      const { authorize_url } = await api.getGitHubOAuthUrl();
      window.location.href = authorize_url;
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "GitHub OAuth is not configured on the server.");
    }
  };

  return (
    <AppLayout>
      <div className="mx-auto max-w-4xl space-y-6">
        <div>
          <h1 className="text-2xl font-bold text-white">Settings</h1>
          <p className="text-sm text-slate-400">
            Manage your profile, GitHub integration for private repositories, and encrypted LLM API configuration.
          </p>
        </div>

        {statusMsg && (
          <div className="flex items-center gap-2 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-300">
            <CheckCircle2 className="h-4 w-4" /> {statusMsg}
          </div>
        )}
        {errorMsg && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
            {errorMsg}
          </div>
        )}

        {/* Profile & LLM Config */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-indigo-400" />
              Profile & LLM Configuration
            </CardTitle>
            <CardDescription>
              API keys are encrypted at rest and never exposed in API responses or logs.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSaveProfileAndLlm} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Username</label>
                  <Input value={user?.username || ""} disabled />
                </div>
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Full Name</label>
                  <Input value={fullName} onChange={(e) => setFullName(e.target.value)} />
                </div>
                <div>
                  <label className="mb-1 block text-xs text-slate-400">LLM Provider</label>
                  <Select
                    value={llmProvider}
                    onChange={(e) => {
                      const next = e.target.value;
                      setLlmProvider(next);
                      if (next === "groq") setLlmModel("openai/gpt-oss-120b");
                      else if (next === "gemini") setLlmModel("gemini-2.5-flash");
                      else if (next === "openai") setLlmModel("gpt-4o-mini");
                    }}
                  >
                    <option value="groq">Groq (OpenAI OSS / Qwen)</option>
                    <option value="gemini">Google Gemini</option>
                    <option value="openai">OpenAI / Compatible</option>
                  </Select>
                </div>
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Model</label>
                  <Input
                    value={llmModel}
                    onChange={(e) => setLlmModel(e.target.value)}
                    placeholder="openai/gpt-oss-120b"
                  />
                </div>
              </div>
              <div>
                <div className="mb-1 flex items-center justify-between">
                  <label className="text-xs text-slate-400">Custom API Key (Optional override)</label>
                  {user?.has_custom_llm_key && <Badge variant="emerald">Custom Key Saved</Badge>}
                </div>
                <Input
                  type="password"
                  value={llmApiKey}
                  onChange={(e) => setLlmApiKey(e.target.value)}
                  placeholder="Enter API key to save/update (leave blank to keep existing)"
                />
              </div>
              <Button type="submit" disabled={saving}>
                {saving && <Loader2 className="h-4 w-4 animate-spin" />}
                Save Profile & LLM Settings
              </Button>
            </form>
          </CardContent>
        </Card>

        {/* GitHub Connection */}
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle className="flex items-center gap-2">
                <Github className="h-4 w-4 text-slate-200" />
                GitHub Private Repository Access
              </CardTitle>
              {user?.github_connected ? (
                <Badge variant="emerald">Connected as @{user.github_username}</Badge>
              ) : (
                <Badge variant="slate">Not connected</Badge>
              )}
            </div>
            <CardDescription>
              Connect via GitHub OAuth or a Personal Access Token (PAT) with `repo` scope.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap gap-2">
              <Button type="button" variant="secondary" onClick={handleGitHubOAuth}>
                <Github className="h-4 w-4" /> Connect via GitHub OAuth
              </Button>
              {user?.github_connected && (
                <Button
                  type="button"
                  variant="outline"
                  onClick={async () => {
                    await api.updateSettings({ disconnect_github: true });
                    await refreshUser();
                    setStatusMsg("Disconnected GitHub account.");
                  }}
                >
                  Disconnect GitHub
                </Button>
              )}
            </div>

            <form onSubmit={handleConnectPat} className="flex flex-col gap-2 border-t border-slate-800 pt-4 sm:flex-row">
              <Input
                type="password"
                value={githubPat}
                onChange={(e) => setGithubPat(e.target.value)}
                placeholder="ghp_... (GitHub Personal Access Token)"
              />
              <Button type="submit" variant="outline" disabled={!githubPat.trim()} className="shrink-0">
                <KeyRound className="h-4 w-4" /> Save PAT
              </Button>
            </form>
          </CardContent>
        </Card>

        {/* Repository Management */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <UserIcon className="h-4 w-4 text-cyan-400" />
              Repository Management
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {repos && repos.length > 0 ? (
              repos.map((r) => (
                <div
                  key={r.id}
                  className="flex items-center justify-between rounded-lg border border-slate-800 bg-[#0b101b] px-3 py-2 text-xs"
                >
                  <div>
                    <div className="font-semibold text-white">{r.name}</div>
                    <div className="font-mono text-[11px] text-slate-500">{r.source_url}</div>
                  </div>
                  <Button
                    size="sm"
                    variant="ghost"
                    className="hover:text-rose-400"
                    onClick={() => deleteRepoMutation.mutate(r.id)}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              ))
            ) : (
              <p className="text-xs text-slate-500">No repositories added.</p>
            )}
          </CardContent>
        </Card>
      </div>
    </AppLayout>
  );
}
