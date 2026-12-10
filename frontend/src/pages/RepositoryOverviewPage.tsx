import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  BookOpen,
  Bot,
  Code2,
  FileCode2,
  FileText,
  GitBranch,
  GitCommit,
  History,
  Layers,
  Loader2,
  Network,
  Package,
  RefreshCw,
  Users,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AppLayout } from "@/layouts/AppLayout";
import { useRepository } from "@/hooks/useRepositories";
import { api } from "@/services/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";

const CHART_COLORS = ["#6366f1", "#22d3ee", "#10b981", "#f59e0b", "#ec4899", "#a855f7", "#64748b"];

export function RepositoryOverviewPage() {
  const { id } = useParams<{ id: string }>();
  const { data: repo, isLoading: repoLoading, refetch } = useRepository(id);

  const { data: analytics, isLoading: analyticsLoading } = useQuery({
    queryKey: ["analytics", id],
    queryFn: () => api.getAnalytics(id!),
    enabled: Boolean(id) && repo?.status === "completed",
  });

  if (repoLoading || !repo) {
    return (
      <AppLayout>
        <div className="flex items-center justify-center py-24 text-sm text-slate-400">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading repository overview...
        </div>
      </AppLayout>
    );
  }

  return (
    <AppLayout>
      <div className="mx-auto max-w-7xl space-y-6">
        {/* Top Hero Card */}
        <Card>
          <CardContent className="pt-6">
            <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-start">
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-2.5">
                  <h1 className="text-2xl font-bold text-white">{repo.name}</h1>
                  <Badge variant={repo.status === "completed" ? "emerald" : repo.status === "failed" ? "rose" : "amber"}>
                    {repo.status}
                  </Badge>
                  {repo.primary_language && <Badge variant="indigo">{repo.primary_language}</Badge>}
                  <Badge variant="slate">{repo.source_type}</Badge>
                </div>
                <p className="font-mono text-xs text-slate-400">{repo.source_url}</p>
                {repo.description && <p className="max-w-3xl text-sm text-slate-300">{repo.description}</p>}
                {repo.detected_frameworks.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {repo.detected_frameworks.map((fw) => (
                      <Badge key={fw} variant="cyan">
                        {fw}
                      </Badge>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap gap-2">
                <Link to={`/repos/${repo.id}/code`}>
                  <Button size="sm" variant="secondary">
                    <Code2 className="h-3.5 w-3.5" /> Code Explorer
                  </Button>
                </Link>
                <Link to={`/repos/${repo.id}/story`}>
                  <Button size="sm" variant="secondary">
                    <BookOpen className="h-3.5 w-3.5" /> Evolution Story
                  </Button>
                </Link>
                <Link to={`/repos/${repo.id}/timeline`}>
                  <Button size="sm" variant="secondary">
                    <History className="h-3.5 w-3.5" /> Timeline
                  </Button>
                </Link>
                <Link to={`/repos/${repo.id}/architecture`}>
                  <Button size="sm" variant="secondary">
                    <Network className="h-3.5 w-3.5" /> Architecture
                  </Button>
                </Link>
                <Link to={`/repos/${repo.id}/chat`}>
                  <Button size="sm">
                    <Bot className="h-3.5 w-3.5" /> Ask RepoTime AI
                  </Button>
                </Link>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={async () => {
                    await api.analyzeRepository(repo.id, true);
                    refetch();
                  }}
                  disabled={repo.status === "processing"}
                >
                  <RefreshCw className="h-3.5 w-3.5" /> Re-analyze
                </Button>
              </div>
            </div>

            {repo.status === "processing" && repo.latest_job && (
              <div className="mt-5 space-y-2 rounded-xl border border-indigo-500/30 bg-indigo-500/10 p-4">
                <div className="flex items-center justify-between text-xs font-medium text-indigo-200">
                  <span>{repo.latest_job.current_step}</span>
                  <span className="font-mono">{repo.latest_job.progress_percent}%</span>
                </div>
                <Progress value={repo.latest_job.progress_percent} />
              </div>
            )}

            {repo.status === "failed" && repo.latest_job?.error_message && (
              <div className="mt-5 rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-xs text-rose-300">
                Ingestion failed: {repo.latest_job.error_message}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Architecture Narrative & Health Summary */}
        {repo.status === "completed" && (
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Layers className="h-4 w-4 text-indigo-400" />
                  Architectural Evolution Narrative
                </CardTitle>
                <CardDescription>
                  Mode: {repo.analysis_mode === "llm" ? "AI + Structural Evidence" : "Deterministic Structural Evidence"}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <p className="text-sm leading-relaxed text-slate-300">
                  {repo.architecture_narrative || "No architectural narrative available."}
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Activity className="h-4 w-4 text-emerald-400" />
                  Repository Health & Evolution Summary
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <p className="text-sm leading-relaxed text-slate-300">
                  {repo.health_summary || "Repository summary pending."}
                </p>
                {repo.health_observations.length > 0 && (
                  <ul className="space-y-1.5 text-xs text-slate-400">
                    {repo.health_observations.map((obs, i) => (
                      <li key={i} className="flex items-start gap-2">
                        <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-cyan-400" />
                        <span>{obs}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
          </div>
        )}

        {/* Analytics Dashboard */}
        {analyticsLoading ? (
          <div className="flex items-center justify-center py-12 text-xs text-slate-400">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading repository analytics...
          </div>
        ) : analytics ? (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {[
                { label: "Total Commits", value: analytics.total_commits, icon: GitCommit, color: "text-indigo-400" },
                { label: "Contributors", value: analytics.total_contributors, icon: Users, color: "text-cyan-400" },
                { label: "Files Modified", value: analytics.files_modified_total, icon: FileCode2, color: "text-emerald-400" },
                { label: "Milestones", value: analytics.milestones_count, icon: Layers, color: "text-amber-400" },
                { label: "Branches", value: analytics.branches_count, icon: GitBranch, color: "text-purple-400" },
                { label: "Dependency Shifts", value: analytics.dependency_changes_count, icon: Package, color: "text-pink-400" },
                { label: "Refactors", value: analytics.refactoring_count, icon: RefreshCw, color: "text-sky-400" },
                {
                  label: "Code Churn (+/-)",
                  value: `+${analytics.total_insertions} / -${analytics.total_deletions}`,
                  icon: FileText,
                  color: "text-slate-200",
                },
              ].map((stat) => {
                const Icon = stat.icon;
                return (
                  <Card key={stat.label}>
                    <CardContent className="flex items-center justify-between pt-5">
                      <div>
                        <div className="text-xs text-slate-400">{stat.label}</div>
                        <div className="mt-1 text-xl font-bold text-white">{stat.value}</div>
                      </div>
                      <Icon className={`h-5 w-5 ${stat.color}`} />
                    </CardContent>
                  </Card>
                );
              })}
            </div>

            {/* Charts */}
            <div className="grid gap-4 lg:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle>Commit Activity & Churn Over Time</CardTitle>
                  <CardDescription>Monthly commit count from extracted Git history</CardDescription>
                </CardHeader>
                <CardContent className="h-72">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={analytics.commit_activity_over_time}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="period" stroke="#94a3b8" fontSize={11} />
                      <YAxis stroke="#94a3b8" fontSize={11} />
                      <Tooltip
                        contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155", fontSize: 12 }}
                      />
                      <Area type="monotone" dataKey="commits" stroke="#6366f1" fill="#6366f1" fillOpacity={0.25} />
                    </AreaChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Most Frequently Changed Modules</CardTitle>
                  <CardDescription>Top modules ranked by commit touches and churn</CardDescription>
                </CardHeader>
                <CardContent className="h-72">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={analytics.most_changed_modules.slice(0, 8)} layout="vertical">
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis type="number" stroke="#94a3b8" fontSize={11} />
                      <YAxis dataKey="module" type="category" width={120} stroke="#94a3b8" fontSize={11} />
                      <Tooltip
                        contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155", fontSize: 12 }}
                      />
                      <Bar dataKey="commits_count" fill="#22d3ee" radius={[0, 4, 4, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Commit Categories</CardTitle>
                  <CardDescription>Distribution across architecture, features, bugfixes, and refactors</CardDescription>
                </CardHeader>
                <CardContent className="h-72">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={analytics.category_breakdown}
                        dataKey="count"
                        nameKey="category"
                        cx="50%"
                        cy="50%"
                        outerRadius={90}
                        label={({ category, count }) => `${category} (${count})`}
                      >
                        {analytics.category_breakdown.map((entry, idx) => (
                          <Cell key={entry.category} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip
                        contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155", fontSize: 12 }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Most Active Contributors & Releases</CardTitle>
                  <CardDescription>Verified commit authors and tagged releases</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="space-y-2">
                    {analytics.most_active_contributors.slice(0, 6).map((c) => (
                      <div
                        key={`${c.author_name}-${c.author_email}`}
                        className="flex items-center justify-between rounded-lg border border-slate-800/80 bg-[#0b101b] px-3 py-2 text-xs"
                      >
                        <div>
                          <div className="font-medium text-slate-200">{c.author_name}</div>
                          <div className="text-[11px] text-slate-500">{c.author_email}</div>
                        </div>
                        <div className="text-right font-mono">
                          <div className="text-indigo-400">{c.commits_count} commits</div>
                          <div className="text-[11px] text-slate-500">
                            +{c.insertions} / -{c.deletions}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                  {analytics.releases.length > 0 && (
                    <div className="border-t border-slate-800 pt-3">
                      <div className="mb-2 text-xs font-semibold text-slate-300">Tagged Releases</div>
                      <div className="flex flex-wrap gap-2">
                        {analytics.releases.map((rel) => (
                          <Badge key={rel.tag} variant="cyan">
                            {rel.tag} · {rel.commit_hash} ({rel.date})
                          </Badge>
                        ))}
                      </div>
                    </div>
                  )}
                </CardContent>
              </Card>
            </div>
          </>
        ) : null}
      </div>
    </AppLayout>
  );
}
