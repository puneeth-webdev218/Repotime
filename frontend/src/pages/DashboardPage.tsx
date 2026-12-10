import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  FolderGit2,
  GitBranch,
  Globe,
  Loader2,
  Lock,
  Plus,
  RefreshCw,
  Trash2,
  Users,
} from "lucide-react";
import { AppLayout } from "@/layouts/AppLayout";
import { useRepositories } from "@/hooks/useRepositories";
import { api } from "@/services/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input, Select } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";

export function DashboardPage() {
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const { data: repos, isLoading } = useRepositories();

  const [sourceType, setSourceType] = useState<"github_public" | "github_private" | "git_https" | "local">(
    "github_public"
  );
  const [sourceUrl, setSourceUrl] = useState(searchParams.get("repo") || "");
  const [customName, setCustomName] = useState("");
  const [branch, setBranch] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  // Poll while any repo is processing
  const hasProcessing = repos?.some((r) => r.status === "processing" || r.status === "pending");
  useEffect(() => {
    if (!hasProcessing) return;
    const timer = setInterval(() => {
      queryClient.invalidateQueries({ queryKey: ["repositories"] });
    }, 2000);
    return () => clearInterval(timer);
  }, [hasProcessing, queryClient]);

  const createMutation = useMutation({
    mutationFn: () =>
      api.createRepository({
        source_type: sourceType,
        source_url: sourceUrl.trim(),
        name: customName.trim() || undefined,
        branch: branch.trim() || undefined,
        auto_analyze: true,
      }),
    onSuccess: () => {
      setSourceUrl("");
      setCustomName("");
      setBranch("");
      setFormError(null);
      queryClient.invalidateQueries({ queryKey: ["repositories"] });
    },
    onError: (err: unknown) => {
      setFormError(err instanceof Error ? err.message : "Failed to add repository.");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteRepository(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["repositories"] }),
  });

  const reanalyzeMutation = useMutation({
    mutationFn: (id: string) => api.analyzeRepository(id, true),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["repositories"] }),
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!sourceUrl.trim()) {
      setFormError("Please enter a repository URL or local Git directory path.");
      return;
    }
    createMutation.mutate();
  };

  const totalCommitsAll = repos?.reduce((sum, r) => sum + r.total_commits, 0) || 0;
  const completedCount = repos?.filter((r) => r.status === "completed").length || 0;

  return (
    <AppLayout>
      <div className="mx-auto max-w-7xl space-y-6">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-white">Repository Time Machines</h1>
            <p className="text-sm text-slate-400">
              Submit a GitHub or local Git repository to reconstruct its architectural evolution.
            </p>
          </div>
          <div className="flex items-center gap-3">
            <div className="rounded-lg border border-slate-800 bg-[#0f1624] px-3 py-1.5 text-xs text-slate-300">
              <span className="font-semibold text-white">{repos?.length || 0}</span> repositories
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0f1624] px-3 py-1.5 text-xs text-slate-300">
              <span className="font-semibold text-white">{completedCount}</span> analyzed ·{" "}
              <span className="font-semibold text-indigo-400">{totalCommitsAll}</span> commits indexed
            </div>
          </div>
        </div>

        {/* Add Repository Form */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Plus className="h-4 w-4 text-indigo-400" />
              Add Git Repository
            </CardTitle>
            <CardDescription>
              Clones into an isolated temporary workspace, extracts commits/diffs, detects architectural milestones, and indexes embeddings.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              {formError && (
                <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                  {formError}
                </div>
              )}
              <div className="grid gap-3 md:grid-cols-12">
                <div className="md:col-span-3">
                  <label className="mb-1 block text-xs font-medium text-slate-400">Source Type</label>
                  <Select
                    value={sourceType}
                    onChange={(e) => setSourceType(e.target.value as typeof sourceType)}
                  >
                    <option value="github_public">Public GitHub URL</option>
                    <option value="github_private">Private GitHub URL (OAuth/PAT)</option>
                    <option value="git_https">HTTPS Git URL</option>
                    <option value="local">Local Git Repo Path</option>
                  </Select>
                </div>
                <div className="md:col-span-5">
                  <label className="mb-1 block text-xs font-medium text-slate-400">
                    {sourceType === "local" ? "Local Directory Path" : "Repository HTTPS URL"}
                  </label>
                  <Input
                    value={sourceUrl}
                    onChange={(e) => setSourceUrl(e.target.value)}
                    placeholder={
                      sourceType === "local"
                        ? "C:\\path\\to\\local-git-repo"
                        : "https://github.com/fastapi/fastapi"
                    }
                  />
                </div>
                <div className="md:col-span-2">
                  <label className="mb-1 block text-xs font-medium text-slate-400">Label (Optional)</label>
                  <Input
                    value={customName}
                    onChange={(e) => setCustomName(e.target.value)}
                    placeholder="My Service"
                  />
                </div>
                <div className="md:col-span-2">
                  <label className="mb-1 block text-xs font-medium text-slate-400">Branch (Optional)</label>
                  <Input
                    value={branch}
                    onChange={(e) => setBranch(e.target.value)}
                    placeholder="main"
                  />
                </div>
              </div>
              <div className="flex justify-end">
                <Button type="submit" disabled={createMutation.isPending}>
                  {createMutation.isPending ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <FolderGit2 className="h-4 w-4" />
                  )}
                  Ingest & Analyze Repository
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>

        {/* Repository List */}
        {isLoading ? (
          <div className="flex items-center justify-center py-16 text-sm text-slate-400">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading repositories...
          </div>
        ) : !repos || repos.length === 0 ? (
          <Card className="border-dashed py-14 text-center">
            <CardContent>
              <FolderGit2 className="mx-auto mb-3 h-10 w-10 text-slate-600" />
              <div className="text-base font-semibold text-slate-200">No repositories yet</div>
              <p className="mx-auto mt-1 max-w-md text-xs text-slate-400">
                Enter any public GitHub URL or local Git directory above to generate your first interactive codebase timeline and architecture graph.
              </p>
            </CardContent>
          </Card>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {repos.map((repo) => (
              <Card key={repo.id} className="flex flex-col justify-between transition-colors hover:border-slate-700">
                <CardHeader>
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        {repo.is_private ? (
                          <Lock className="h-4 w-4 shrink-0 text-amber-400" />
                        ) : (
                          <Globe className="h-4 w-4 shrink-0 text-indigo-400" />
                        )}
                        <Link
                          to={`/repos/${repo.id}`}
                          className="truncate text-base font-semibold text-white hover:text-indigo-400"
                        >
                          {repo.name}
                        </Link>
                      </div>
                      <p className="mt-1 truncate font-mono text-[11px] text-slate-500">{repo.source_url}</p>
                    </div>
                    <Badge
                      variant={
                        repo.status === "completed"
                          ? "emerald"
                          : repo.status === "failed"
                          ? "rose"
                          : "amber"
                      }
                    >
                      {repo.status}
                    </Badge>
                  </div>
                </CardHeader>

                <CardContent className="space-y-4">
                  {repo.status === "processing" && repo.latest_job && (
                    <div className="space-y-1.5 rounded-lg border border-indigo-500/20 bg-indigo-500/5 p-3">
                      <div className="flex items-center justify-between text-xs">
                        <span className="text-indigo-300">{repo.latest_job.current_step}</span>
                        <span className="font-mono text-indigo-400">{repo.latest_job.progress_percent}%</span>
                      </div>
                      <Progress value={repo.latest_job.progress_percent} />
                    </div>
                  )}

                  {repo.status === "failed" && repo.latest_job?.error_message && (
                    <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-2.5 text-xs text-rose-300">
                      {repo.latest_job.error_message}
                    </div>
                  )}

                  {repo.architecture_narrative && (
                    <p className="line-clamp-2 text-xs leading-relaxed text-slate-300">
                      {repo.architecture_narrative}
                    </p>
                  )}

                  <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400">
                    <span className="flex items-center gap-1">
                      <GitBranch className="h-3.5 w-3.5 text-slate-500" />
                      {repo.default_branch}
                    </span>
                    <span>{repo.total_commits} commits</span>
                    <span className="flex items-center gap-1">
                      <Users className="h-3.5 w-3.5 text-slate-500" />
                      {repo.total_contributors} contributors
                    </span>
                    {repo.primary_language && <Badge variant="slate">{repo.primary_language}</Badge>}
                  </div>

                  <div className="flex items-center justify-between border-t border-slate-800/80 pt-3">
                    <div className="flex items-center gap-2">
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => reanalyzeMutation.mutate(repo.id)}
                        disabled={repo.status === "processing"}
                        title="Re-analyze repository"
                      >
                        <RefreshCw className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => deleteMutation.mutate(repo.id)}
                        title="Delete repository"
                        className="hover:text-rose-400"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                    <Link to={`/repos/${repo.id}`}>
                      <Button size="sm" variant="secondary">
                        Open Time Machine <ArrowRight className="h-3.5 w-3.5" />
                      </Button>
                    </Link>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>
    </AppLayout>
  );
}
