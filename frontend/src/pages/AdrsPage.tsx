import { useState } from "react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeftRight, Download, Edit3, FileText, Loader2, Save, X } from "lucide-react";
import { AppLayout } from "@/layouts/AppLayout";
import { api } from "@/services/api";
import type { ADR } from "@/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input, Select, Textarea } from "@/components/ui/input";

export function AdrsPage() {
  const { id } = useParams<{ id: string }>();
  const queryClient = useQueryClient();

  const { data: adrs, isLoading } = useQuery({
    queryKey: ["adrs", id],
    queryFn: () => api.getAdrs(id!),
    enabled: Boolean(id),
  });

  const [selectedAdrId, setSelectedAdrId] = useState<string | null>(null);
  const [compareAdrId, setCompareAdrId] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);

  const [draftTitle, setDraftTitle] = useState("");
  const [draftStatus, setDraftStatus] = useState<ADR["status"]>("accepted");
  const [draftContext, setDraftContext] = useState("");
  const [draftDecision, setDraftDecision] = useState("");
  const [draftAlternatives, setDraftAlternatives] = useState("");
  const [draftConsequences, setDraftConsequences] = useState("");

  const activeAdr = adrs?.find((a) => a.id === selectedAdrId) || adrs?.[0] || null;
  const compareAdr = compareAdrId ? adrs?.find((a) => a.id === compareAdrId) || null : null;

  const updateMutation = useMutation({
    mutationFn: () =>
      api.updateAdr(id!, activeAdr!.id, {
        title: draftTitle,
        status: draftStatus,
        context: draftContext,
        decision: draftDecision,
        alternatives: draftAlternatives
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean),
        consequences: draftConsequences
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean),
      }),
    onSuccess: () => {
      setEditing(false);
      queryClient.invalidateQueries({ queryKey: ["adrs", id] });
    },
  });

  const startEdit = (adr: ADR) => {
    setDraftTitle(adr.title);
    setDraftStatus(adr.status);
    setDraftContext(adr.context);
    setDraftDecision(adr.decision);
    setDraftAlternatives(adr.alternatives.join("\n"));
    setDraftConsequences(adr.consequences.join("\n"));
    setEditing(true);
  };

  const handleExport = async (adr: ADR) => {
    const markdown = await api.exportAdrMarkdown(id!, adr.id);
    const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${adr.adr_code.toLowerCase()}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <AppLayout>
      <div className="mx-auto max-w-7xl space-y-6">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <h1 className="text-2xl font-bold text-white">Architecture Decision Records (ADRs)</h1>
            <p className="text-sm text-slate-400">
              AI-assisted ADRs linked to real commit evidence. Edit records inline or export to Markdown.
            </p>
          </div>
          {adrs && adrs.length > 1 && (
            <div className="flex items-center gap-2">
              <ArrowLeftRight className="h-4 w-4 text-cyan-400" />
              <Select
                value={compareAdrId || ""}
                onChange={(e) => setCompareAdrId(e.target.value || null)}
                className="w-64"
              >
                <option value="">Compare with another ADR...</option>
                {adrs.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.adr_code}: {a.title}
                  </option>
                ))}
              </Select>
            </div>
          )}
        </div>

        {isLoading ? (
          <div className="flex items-center justify-center py-20 text-sm text-slate-400">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading ADRs...
          </div>
        ) : !adrs || adrs.length === 0 ? (
          <Card className="p-10 text-center text-sm text-slate-400">
            No Architecture Decision Records generated yet.
          </Card>
        ) : (
          <div className="grid gap-6 lg:grid-cols-12">
            {/* ADR List */}
            <div className="space-y-2.5 lg:col-span-4">
              {adrs.map((adr) => (
                <button
                  key={adr.id}
                  onClick={() => {
                    setSelectedAdrId(adr.id);
                    setEditing(false);
                  }}
                  className={`w-full rounded-xl border p-3.5 text-left transition-colors ${
                    activeAdr?.id === adr.id
                      ? "border-indigo-500 bg-indigo-500/10"
                      : "border-slate-800 bg-[#0f1624] hover:border-slate-700"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-semibold text-indigo-400">{adr.adr_code}</span>
                    <div className="flex gap-1.5">
                      <Badge variant={adr.status === "accepted" ? "emerald" : "amber"}>{adr.status}</Badge>
                      {adr.is_user_edited && <Badge variant="cyan">Edited</Badge>}
                    </div>
                  </div>
                  <div className="mt-1.5 text-sm font-semibold text-white">{adr.title}</div>
                  <div className="mt-1 text-[11px] text-slate-400">
                    {adr.decision_date.slice(0, 10)} · Evidence: {adr.evidence_quality}
                  </div>
                </button>
              ))}
            </div>

            {/* ADR Detail / Comparison */}
            {activeAdr && (
              <div className={`space-y-4 lg:col-span-8 ${compareAdr ? "grid gap-4 lg:grid-cols-2 lg:space-y-0" : ""}`}>
                <Card>
                  <CardHeader className="flex flex-row items-start justify-between border-b border-slate-800">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant="indigo">{activeAdr.adr_code}</Badge>
                        <Badge variant="emerald">{activeAdr.status}</Badge>
                        <Badge variant="cyan">Evidence: {activeAdr.evidence_quality}</Badge>
                        <Badge variant="slate">Confidence: {activeAdr.confidence}</Badge>
                      </div>
                      <CardTitle className="mt-2 text-lg">{activeAdr.title}</CardTitle>
                      <CardDescription>Decision Date: {activeAdr.decision_date.slice(0, 10)}</CardDescription>
                    </div>
                    <div className="flex gap-2">
                      {!editing ? (
                        <>
                          <Button size="sm" variant="outline" onClick={() => startEdit(activeAdr)}>
                            <Edit3 className="h-3.5 w-3.5" /> Edit
                          </Button>
                          <Button size="sm" variant="secondary" onClick={() => handleExport(activeAdr)}>
                            <Download className="h-3.5 w-3.5" /> Markdown
                          </Button>
                        </>
                      ) : (
                        <>
                          <Button size="sm" onClick={() => updateMutation.mutate()} disabled={updateMutation.isPending}>
                            <Save className="h-3.5 w-3.5" /> Save
                          </Button>
                          <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                            <X className="h-3.5 w-3.5" />
                          </Button>
                        </>
                      )}
                    </div>
                  </CardHeader>

                  <CardContent className="space-y-4 pt-4 text-sm">
                    {editing ? (
                      <div className="space-y-3">
                        <div>
                          <label className="mb-1 block text-xs text-slate-400">Title</label>
                          <Input value={draftTitle} onChange={(e) => setDraftTitle(e.target.value)} />
                        </div>
                        <div>
                          <label className="mb-1 block text-xs text-slate-400">Status</label>
                          <Select
                            value={draftStatus}
                            onChange={(e) => setDraftStatus(e.target.value as ADR["status"])}
                          >
                            <option value="accepted">accepted</option>
                            <option value="proposed">proposed</option>
                            <option value="superseded">superseded</option>
                            <option value="deprecated">deprecated</option>
                          </Select>
                        </div>
                        <div>
                          <label className="mb-1 block text-xs text-slate-400">Context</label>
                          <Textarea value={draftContext} onChange={(e) => setDraftContext(e.target.value)} />
                        </div>
                        <div>
                          <label className="mb-1 block text-xs text-slate-400">Decision</label>
                          <Textarea value={draftDecision} onChange={(e) => setDraftDecision(e.target.value)} />
                        </div>
                        <div>
                          <label className="mb-1 block text-xs text-slate-400">Alternatives (one per line)</label>
                          <Textarea value={draftAlternatives} onChange={(e) => setDraftAlternatives(e.target.value)} />
                        </div>
                        <div>
                          <label className="mb-1 block text-xs text-slate-400">Consequences (one per line)</label>
                          <Textarea value={draftConsequences} onChange={(e) => setDraftConsequences(e.target.value)} />
                        </div>
                      </div>
                    ) : (
                      <>
                        <div>
                          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Context</h4>
                          <p className="mt-1 leading-relaxed text-slate-300">{activeAdr.context}</p>
                        </div>
                        <div>
                          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Decision</h4>
                          <p className="mt-1 leading-relaxed text-slate-200">{activeAdr.decision}</p>
                        </div>
                        <div>
                          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                            Alternatives Considered
                          </h4>
                          <ul className="mt-1 list-disc space-y-1 pl-5 text-slate-300">
                            {activeAdr.alternatives.map((alt, i) => (
                              <li key={i}>{alt}</li>
                            ))}
                          </ul>
                        </div>
                        <div>
                          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                            Consequences
                          </h4>
                          <ul className="mt-1 list-disc space-y-1 pl-5 text-slate-300">
                            {activeAdr.consequences.map((con, i) => (
                              <li key={i}>{con}</li>
                            ))}
                          </ul>
                        </div>
                        <div>
                          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                            Supporting Commits
                          </h4>
                          <div className="mt-1.5 flex flex-wrap gap-1.5">
                            {activeAdr.supporting_commits.map((ch) => (
                              <Badge key={ch} variant="cyan" className="font-mono">
                                <FileText className="h-3 w-3" /> {ch.slice(0, 7)}
                              </Badge>
                            ))}
                          </div>
                        </div>
                      </>
                    )}
                  </CardContent>
                </Card>

                {compareAdr && (
                  <Card className="border-cyan-500/30">
                    <CardHeader className="border-b border-slate-800">
                      <div className="flex items-center gap-2">
                        <Badge variant="cyan">{compareAdr.adr_code}</Badge>
                        <Badge variant="slate">{compareAdr.status}</Badge>
                      </div>
                      <CardTitle className="mt-2 text-lg">{compareAdr.title}</CardTitle>
                      <CardDescription>Compared Decision · {compareAdr.decision_date.slice(0, 10)}</CardDescription>
                    </CardHeader>
                    <CardContent className="space-y-4 pt-4 text-sm">
                      <div>
                        <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Context</h4>
                        <p className="mt-1 text-slate-300">{compareAdr.context}</p>
                      </div>
                      <div>
                        <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Decision</h4>
                        <p className="mt-1 text-slate-200">{compareAdr.decision}</p>
                      </div>
                      <div>
                        <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Consequences</h4>
                        <ul className="mt-1 list-disc space-y-1 pl-5 text-slate-300">
                          {compareAdr.consequences.map((c, i) => (
                            <li key={i}>{c}</li>
                          ))}
                        </ul>
                      </div>
                    </CardContent>
                  </Card>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </AppLayout>
  );
}
