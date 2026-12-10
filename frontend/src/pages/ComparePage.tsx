import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, GitCompare, Loader2, Package, Sparkles } from "lucide-react";
import { AppLayout } from "@/layouts/AppLayout";
import { api } from "@/services/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/input";

export function ComparePage() {
  const { id } = useParams<{ id: string }>();

  const { data: timeline } = useQuery({
    queryKey: ["timeline", id],
    queryFn: () => api.getTimeline(id!),
    enabled: Boolean(id),
  });

  const [baseRef, setBaseRef] = useState("");
  const [targetRef, setTargetRef] = useState("");
  const [runKey, setRunKey] = useState<{ base: string; target: string } | null>(null);

  useEffect(() => {
    if (timeline && timeline.commits.length >= 2 && !baseRef && !targetRef) {
      const first = timeline.commits[0].short_hash;
      const last = timeline.commits[timeline.commits.length - 1].short_hash;
      setBaseRef(first);
      setTargetRef(last);
      setRunKey({ base: first, target: last });
    }
  }, [timeline, baseRef, targetRef]);

  const { data: comparison, isLoading, error } = useQuery({
    queryKey: ["compare", id, runKey?.base, runKey?.target],
    queryFn: () => api.compareCommits(id!, runKey!.base, runKey!.target),
    enabled: Boolean(id && runKey?.base && runKey?.target),
  });

  return (
    <AppLayout>
      <div className="mx-auto max-w-7xl space-y-6">
        <div>
          <h1 className="text-2xl font-bold text-white">Commit & Release Comparison</h1>
          <p className="text-sm text-slate-400">
            Compare any two commits or release tags side-by-side to inspect module shifts, dependencies, and API changes.
          </p>
        </div>

        <Card>
          <CardContent className="flex flex-col gap-3 pt-5 md:flex-row md:items-end">
            <div className="flex-1">
              <label className="mb-1 block text-xs font-medium text-slate-400">Base Commit / Release</label>
              <Select value={baseRef} onChange={(e) => setBaseRef(e.target.value)}>
                {timeline?.commits.map((c) => (
                  <option key={c.id} value={c.short_hash}>
                    {c.short_hash} · {c.committed_at.slice(0, 10)} · {c.subject.slice(0, 60)}
                    {c.tags.length > 0 ? ` [${c.tags.join(", ")}]` : ""}
                  </option>
                ))}
              </Select>
            </div>
            <ArrowRight className="hidden h-5 w-5 text-slate-500 md:mb-2 md:block" />
            <div className="flex-1">
              <label className="mb-1 block text-xs font-medium text-slate-400">Target Commit / Release</label>
              <Select value={targetRef} onChange={(e) => setTargetRef(e.target.value)}>
                {timeline?.commits.map((c) => (
                  <option key={c.id} value={c.short_hash}>
                    {c.short_hash} · {c.committed_at.slice(0, 10)} · {c.subject.slice(0, 60)}
                    {c.tags.length > 0 ? ` [${c.tags.join(", ")}]` : ""}
                  </option>
                ))}
              </Select>
            </div>
            <Button onClick={() => setRunKey({ base: baseRef, target: targetRef })} disabled={!baseRef || !targetRef}>
              <GitCompare className="h-4 w-4" /> Compare
            </Button>
          </CardContent>
        </Card>

        {isLoading && (
          <div className="flex items-center justify-center py-16 text-sm text-slate-400">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Comparing repository states...
          </div>
        )}

        {error && (
          <Card className="border-rose-500/30 p-4 text-xs text-rose-300">
            {(error as Error).message}
          </Card>
        )}

        {comparison && (
          <div className="space-y-4">
            {/* Summary */}
            <Card className="border-indigo-500/30">
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <CardTitle className="flex items-center gap-2">
                    <Sparkles className="h-4 w-4 text-indigo-400" />
                    Evolution Diff Summary ({comparison.commits_between_count} commits between)
                  </CardTitle>
                  <Badge variant="indigo">Confidence: {comparison.confidence}</Badge>
                </div>
                <CardDescription>
                  {comparison.base_commit.short_hash} ({comparison.base_commit.committed_at.slice(0, 10)}) →{" "}
                  {comparison.target_commit.short_hash} ({comparison.target_commit.committed_at.slice(0, 10)})
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-sm text-slate-200">
                <p>{comparison.ai_explanation}</p>
                {comparison.risk_or_impact_notes.length > 0 && (
                  <ul className="list-disc space-y-1 pl-5 text-xs text-slate-400">
                    {comparison.risk_or_impact_notes.map((n, i) => (
                      <li key={i}>{n}</li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>

            {/* Side-by-Side Base vs Target */}
            <div className="grid gap-4 md:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle className="text-sm">Base State · {comparison.base_commit.short_hash}</CardTitle>
                  <CardDescription>{comparison.base_commit.subject}</CardDescription>
                </CardHeader>
                <CardContent className="text-xs text-slate-400">
                  <div>Author: {comparison.base_commit.author_name}</div>
                  <div>Date: {comparison.base_commit.committed_at.slice(0, 10)}</div>
                  {comparison.removed_modules.length > 0 && (
                    <div className="mt-3">
                      <div className="mb-1 font-semibold text-rose-300">Modules Removed by Target</div>
                      <div className="flex flex-wrap gap-1.5">
                        {comparison.removed_modules.map((m) => (
                          <Badge key={m} variant="rose">
                            - {m}
                          </Badge>
                        ))}
                      </div>
                    </div>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="text-sm">Target State · {comparison.target_commit.short_hash}</CardTitle>
                  <CardDescription>{comparison.target_commit.subject}</CardDescription>
                </CardHeader>
                <CardContent className="text-xs text-slate-400">
                  <div>Author: {comparison.target_commit.author_name}</div>
                  <div>Date: {comparison.target_commit.committed_at.slice(0, 10)}</div>
                  {comparison.added_modules.length > 0 && (
                    <div className="mt-3">
                      <div className="mb-1 font-semibold text-emerald-300">Modules Added</div>
                      <div className="flex flex-wrap gap-1.5">
                        {comparison.added_modules.map((m) => (
                          <Badge key={m} variant="emerald">
                            + {m}
                          </Badge>
                        ))}
                      </div>
                    </div>
                  )}
                </CardContent>
              </Card>
            </div>

            {/* Dependencies, Architectural Diffs, API/Schema */}
            <div className="grid gap-4 lg:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2 text-sm">
                    <Package className="h-4 w-4 text-cyan-400" />
                    Dependency Changes ({comparison.dependency_changes.length})
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-1.5 text-xs">
                  {comparison.dependency_changes.length === 0 ? (
                    <p className="text-slate-500">No dependency file changes in this range.</p>
                  ) : (
                    comparison.dependency_changes.map((d, i) => (
                      <div
                        key={i}
                        className="flex items-center justify-between rounded-lg border border-slate-800 bg-[#0b101b] px-3 py-1.5"
                      >
                        <span className="font-mono text-slate-200">{d.name}</span>
                        <div className="flex items-center gap-2">
                          <Badge variant={d.action === "added" ? "emerald" : "rose"}>{d.action}</Badge>
                          {d.commit && <span className="font-mono text-slate-500">{d.commit}</span>}
                        </div>
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="text-sm">Architectural, API & Schema Shifts</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3 text-xs">
                  <div>
                    <div className="mb-1 font-semibold text-slate-300">Architectural Differences</div>
                    <div className="flex flex-wrap gap-1.5">
                      {comparison.architectural_differences.length > 0 ? (
                        comparison.architectural_differences.map((ad, i) => (
                          <Badge key={i} variant="cyan">
                            {ad}
                          </Badge>
                        ))
                      ) : (
                        <span className="text-slate-500">None detected</span>
                      )}
                    </div>
                  </div>
                  <div>
                    <div className="mb-1 font-semibold text-slate-300">Detected API / Schema File Changes</div>
                    <ul className="space-y-1 font-mono text-[11px] text-slate-400">
                      {comparison.api_and_schema_changes.length > 0 ? (
                        comparison.api_and_schema_changes.map((c, i) => <li key={i}>• {c}</li>)
                      ) : (
                        <li className="text-slate-500">No API/schema files modified.</li>
                      )}
                    </ul>
                  </div>
                </CardContent>
              </Card>
            </div>

            {/* Changed Files Table */}
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">Changed Files ({comparison.changed_files.length})</CardTitle>
              </CardHeader>
              <CardContent className="max-h-80 overflow-y-auto">
                <div className="space-y-1.5 text-xs">
                  {comparison.changed_files.map((cf) => (
                    <div
                      key={cf.file_path}
                      className="flex items-center justify-between rounded-lg border border-slate-800/80 bg-[#0b101b] px-3 py-2"
                    >
                      <span className="truncate font-mono text-slate-200">{cf.file_path}</span>
                      <div className="ml-3 flex shrink-0 items-center gap-2 font-mono">
                        <Badge variant="slate">{cf.change_types.join(", ")}</Badge>
                        <span className="text-emerald-400">+{cf.insertions}</span>
                        <span className="text-rose-400">-{cf.deletions}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          </div>
        )}
      </div>
    </AppLayout>
  );
}
