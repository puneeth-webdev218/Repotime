import { useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Calendar,
  ChevronLeft,
  ChevronRight,
  FileDiff,
  GitCommit,
  Layers,
  Loader2,
  Play,
  Pause,
  Sparkles,
  User as UserIcon,
  X,
} from "lucide-react";
import { AppLayout } from "@/layouts/AppLayout";
import { api } from "@/services/api";
import type { CommitItem } from "@/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input, Select } from "@/components/ui/input";

export function TimelinePage() {
  const { id } = useParams<{ id: string }>();

  const [categoryFilter, setCategoryFilter] = useState("");
  const [authorFilter, setAuthorFilter] = useState("");
  const [branchFilter, setBranchFilter] = useState("");
  const [archOnly, setArchOnly] = useState(false);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [searchQuery, setSearchQuery] = useState("");

  const [playbackIdx, setPlaybackIdx] = useState<number | null>(null);
  const [selectedCommitHash, setSelectedCommitHash] = useState<string | null>(null);

  const { data: timeline, isLoading } = useQuery({
    queryKey: ["timeline", id],
    queryFn: () => api.getTimeline(id!),
    enabled: Boolean(id),
  });

  const { data: commitDetail, isLoading: detailLoading } = useQuery({
    queryKey: ["commit-detail", id, selectedCommitHash],
    queryFn: () => api.getCommitDetail(id!, selectedCommitHash!),
    enabled: Boolean(id && selectedCommitHash),
  });

  const filteredCommits = useMemo(() => {
    if (!timeline) return [];
    return timeline.commits.filter((c) => {
      if (categoryFilter && c.category !== categoryFilter) return false;
      if (authorFilter && c.author_name !== authorFilter) return false;
      if (branchFilter && !c.branches.includes(branchFilter)) return false;
      if (archOnly && !c.is_architecturally_significant) return false;
      if (dateFrom && c.committed_at.slice(0, 10) < dateFrom) return false;
      if (dateTo && c.committed_at.slice(0, 10) > dateTo) return false;
      if (searchQuery) {
        const q = searchQuery.toLowerCase();
        if (!c.message.toLowerCase().includes(q) && !c.short_hash.toLowerCase().includes(q)) return false;
      }
      return true;
    });
  }, [timeline, categoryFilter, authorFilter, branchFilter, archOnly, dateFrom, dateTo, searchQuery]);

  const activePlaybackIdx =
    playbackIdx !== null ? Math.min(playbackIdx, Math.max(0, filteredCommits.length - 1)) : filteredCommits.length - 1;
  const playbackCommit: CommitItem | undefined = filteredCommits[activePlaybackIdx];

  const activeMilestoneAtPlayback = useMemo(() => {
    if (!timeline || !playbackCommit) return null;
    const passed = timeline.milestones.filter((m) => m.milestone_date <= playbackCommit.committed_at);
    return passed[passed.length - 1] || timeline.milestones[0] || null;
  }, [timeline, playbackCommit]);

  const milestoneByCommit = useMemo(() => {
    const map = new Map<string, string>();
    timeline?.milestones.forEach((m) => map.set(m.commit_hash, m.title));
    return map;
  }, [timeline]);

  return (
    <AppLayout>
      <div className="mx-auto max-w-7xl space-y-6">
        <div>
          <h1 className="text-2xl font-bold text-white">Interactive Codebase Timeline</h1>
          <p className="text-sm text-slate-400">
            Scrub through chronological commits, filter by category or author, and inspect AI-explained diffs.
          </p>
        </div>

        {/* Chronological Playback Slider */}
        {timeline && filteredCommits.length > 0 && playbackCommit && (
          <Card className="border-indigo-500/30 bg-gradient-to-r from-[#0f1624] to-[#131d33]">
            <CardContent className="space-y-3 pt-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-indigo-300">
                  <Sparkles className="h-4 w-4" />
                  Historical Playback ({activePlaybackIdx + 1} / {filteredCommits.length})
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setPlaybackIdx(Math.max(0, activePlaybackIdx - 1))}
                    disabled={activePlaybackIdx <= 0}
                  >
                    <ChevronLeft className="h-3.5 w-3.5" /> Prev
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setPlaybackIdx(Math.min(filteredCommits.length - 1, activePlaybackIdx + 1))}
                    disabled={activePlaybackIdx >= filteredCommits.length - 1}
                  >
                    Next <ChevronRight className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>

              <input
                type="range"
                min={0}
                max={Math.max(0, filteredCommits.length - 1)}
                value={activePlaybackIdx}
                onChange={(e) => setPlaybackIdx(Number(e.target.value))}
                className="w-full accent-indigo-500"
              />

              <div className="grid gap-3 md:grid-cols-2">
                <div className="rounded-lg border border-slate-800 bg-[#090d16]/70 p-3 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-indigo-400">{playbackCommit.short_hash}</span>
                    <span className="text-slate-400">{playbackCommit.committed_at.slice(0, 10)}</span>
                  </div>
                  <div className="mt-1 font-medium text-white">{playbackCommit.subject}</div>
                  <div className="mt-1 text-slate-400">
                    {playbackCommit.author_name} · +{playbackCommit.insertions}/-{playbackCommit.deletions}
                  </div>
                </div>

                {activeMilestoneAtPlayback && (
                  <div className="rounded-lg border border-cyan-500/20 bg-cyan-500/5 p-3 text-xs">
                    <div className="flex items-center gap-1.5 font-semibold text-cyan-300">
                      <Layers className="h-3.5 w-3.5" />
                      Active Architecture State: {activeMilestoneAtPlayback.title}
                    </div>
                    <p className="mt-1 line-clamp-2 text-slate-300">{activeMilestoneAtPlayback.new_architecture}</p>
                  </div>
                )}
              </div>
            </CardContent>
          </Card>
        )}

        {/* Filters */}
        <Card>
          <CardContent className="grid gap-3 pt-5 sm:grid-cols-2 lg:grid-cols-6">
            <Input
              placeholder="Search message or hash..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
            <Select value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)}>
              <option value="">All Categories</option>
              {timeline?.categories.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </Select>
            <Select value={authorFilter} onChange={(e) => setAuthorFilter(e.target.value)}>
              <option value="">All Authors</option>
              {timeline?.authors.map((a) => (
                <option key={a} value={a}>
                  {a}
                </option>
              ))}
            </Select>
            <Select value={branchFilter} onChange={(e) => setBranchFilter(e.target.value)}>
              <option value="">All Branches</option>
              {timeline?.branches.map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </Select>
            <Input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} title="From date" />
            <label className="flex items-center gap-2 rounded-lg border border-slate-700/90 bg-[#0b101b] px-3 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={archOnly}
                onChange={(e) => setArchOnly(e.target.checked)}
                className="accent-indigo-500"
              />
              Architecture only
            </label>
          </CardContent>
        </Card>

        {isLoading ? (
          <div className="flex items-center justify-center py-16 text-sm text-slate-400">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading timeline...
          </div>
        ) : (
          <div className="grid gap-6 lg:grid-cols-12">
            {/* Timeline Commit Feed */}
            <div className={selectedCommitHash ? "space-y-3 lg:col-span-7" : "space-y-3 lg:col-span-12"}>
              {filteredCommits.map((c) => {
                const milestoneTitle = milestoneByCommit.get(c.commit_hash);
                const isSelected = selectedCommitHash === c.commit_hash;
                return (
                  <button
                    key={c.id}
                    onClick={() => setSelectedCommitHash(c.commit_hash)}
                    className={`w-full rounded-xl border p-4 text-left transition-all ${
                      isSelected
                        ? "border-indigo-500 bg-indigo-500/10"
                        : "border-slate-800/90 bg-[#0f1624] hover:border-slate-700"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-indigo-400">{c.short_hash}</span>
                        <Badge variant={c.is_architecturally_significant ? "cyan" : "slate"}>{c.category}</Badge>
                        {milestoneTitle && <Badge variant="amber">Milestone: {milestoneTitle}</Badge>}
                        {c.tags.map((t) => (
                          <Badge key={t} variant="emerald">
                            {t}
                          </Badge>
                        ))}
                      </div>
                      <span className="flex items-center gap-1 text-xs text-slate-400">
                        <Calendar className="h-3 w-3" />
                        {c.committed_at.slice(0, 10)}
                      </span>
                    </div>

                    <div className="mt-2 text-sm font-semibold text-white">{c.subject}</div>
                    {c.summary && <p className="mt-1 text-xs text-slate-400">{c.summary}</p>}

                    <div className="mt-3 flex flex-wrap items-center gap-4 text-xs text-slate-500">
                      <span className="flex items-center gap-1 text-slate-400">
                        <UserIcon className="h-3 w-3" /> {c.author_name}
                      </span>
                      <span>{c.files_changed_count} files</span>
                      <span className="font-mono text-emerald-400">+{c.insertions}</span>
                      <span className="font-mono text-rose-400">-{c.deletions}</span>
                    </div>
                  </button>
                );
              })}
            </div>

            {/* Side Detail Panel */}
            {selectedCommitHash && (
              <div className="lg:col-span-5">
                <Card className="sticky top-20 max-h-[82vh] overflow-y-auto">
                  <CardHeader className="flex flex-row items-start justify-between border-b border-slate-800 pb-3">
                    <div>
                      <CardTitle className="flex items-center gap-2 font-mono text-sm">
                        <GitCommit className="h-4 w-4 text-indigo-400" />
                        {selectedCommitHash.slice(0, 7)}
                      </CardTitle>
                    </div>
                    <button
                      onClick={() => setSelectedCommitHash(null)}
                      className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </CardHeader>
                  <CardContent className="space-y-4 pt-4">
                    {detailLoading || !commitDetail ? (
                      <div className="flex items-center gap-2 py-8 text-xs text-slate-400">
                        <Loader2 className="h-4 w-4 animate-spin" /> Loading commit analysis & diff...
                      </div>
                    ) : (
                      <>
                        <div>
                          <div className="text-sm font-semibold text-white">{commitDetail.subject}</div>
                          <div className="mt-1 text-xs text-slate-400">
                            {commitDetail.author_name} ({commitDetail.author_email}) ·{" "}
                            {new Date(commitDetail.committed_at).toLocaleString()}
                          </div>
                        </div>

                        {commitDetail.analysis && (
                          <div className="space-y-3 rounded-xl border border-slate-800 bg-[#0b101b] p-3.5 text-xs">
                            <div className="flex items-center justify-between">
                              <span className="font-semibold text-indigo-300">Commit Analysis</span>
                              <div className="flex gap-1.5">
                                <Badge variant="indigo">Confidence: {commitDetail.analysis.confidence}</Badge>
                                <Badge variant="slate">{commitDetail.analysis.motivation_type}</Badge>
                              </div>
                            </div>
                            <p className="text-slate-300">{commitDetail.analysis.summary}</p>
                            <div>
                              <div className="font-semibold text-slate-300">Motivation</div>
                              <p className="mt-0.5 text-slate-400">{commitDetail.analysis.possible_motivation}</p>
                            </div>
                            {commitDetail.analysis.technical_changes.length > 0 && (
                              <div>
                                <div className="font-semibold text-slate-300">Technical Changes</div>
                                <ul className="mt-1 list-disc space-y-0.5 pl-4 text-slate-400">
                                  {commitDetail.analysis.technical_changes.map((tc, i) => (
                                    <li key={i}>{tc}</li>
                                  ))}
                                </ul>
                              </div>
                            )}
                            {commitDetail.analysis.evidence.length > 0 && (
                              <div>
                                <div className="font-semibold text-slate-300">Evidence</div>
                                <ul className="mt-1 space-y-0.5 font-mono text-[11px] text-cyan-300/90">
                                  {commitDetail.analysis.evidence.map((ev, i) => (
                                    <li key={i}>• {ev}</li>
                                  ))}
                                </ul>
                              </div>
                            )}
                          </div>
                        )}

                        <div className="space-y-2">
                          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-300">
                            <FileDiff className="h-3.5 w-3.5 text-cyan-400" />
                            Changed Files ({commitDetail.changed_files.length})
                          </div>
                          {commitDetail.changed_files.map((cf) => (
                            <details
                              key={cf.id}
                              className="rounded-lg border border-slate-800 bg-[#090d16] text-xs"
                            >
                              <summary className="flex cursor-pointer items-center justify-between px-3 py-2 hover:bg-slate-900">
                                <span className="truncate font-mono text-slate-200">{cf.file_path}</span>
                                <span className="ml-2 shrink-0 font-mono text-[11px]">
                                  <Badge variant="slate" className="mr-1.5">
                                    {cf.change_type}
                                  </Badge>
                                  <span className="text-emerald-400">+{cf.insertions}</span>{" "}
                                  <span className="text-rose-400">-{cf.deletions}</span>
                                </span>
                              </summary>
                              {cf.diff_excerpt && (
                                <pre className="max-h-60 overflow-x-auto border-t border-slate-800 p-3 font-mono text-[11px] leading-relaxed text-slate-300">
                                  {cf.diff_excerpt}
                                </pre>
                              )}
                            </details>
                          ))}
                        </div>
                      </>
                    )}
                  </CardContent>
                </Card>
              </div>
            )}
          </div>
        )}
      </div>
    </AppLayout>
  );
}
