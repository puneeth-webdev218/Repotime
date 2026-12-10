import { useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { BookOpen, GitCommit, GitMerge, Loader2 } from "lucide-react";
import { AppLayout } from "@/layouts/AppLayout";
import { api } from "@/services/api";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

export function EvolutionStoryPage() {
  const { id } = useParams<{ id: string }>();

  const { data: stages, isLoading: stagesLoading } = useQuery({
    queryKey: ["evolution-story", id],
    queryFn: () => api.getEvolutionStory(id!),
    enabled: Boolean(id),
  });

  const { data: commitRels } = useQuery({
    queryKey: ["commit-relationships", id],
    queryFn: () => api.getCommitRelationships(id!),
    enabled: Boolean(id),
  });

  return (
    <AppLayout>
      <div className="mx-auto max-w-6xl space-y-6">
        <div>
          <h1 className="text-2xl font-bold text-white">Evolution Story & Cross-Commit Links</h1>
          <p className="text-sm text-slate-400">
            Chronological narrative reconstructing how modules, dependencies, and architecture evolved across connected commits.
          </p>
        </div>

        {stagesLoading ? (
          <div className="flex items-center justify-center py-16 text-sm text-slate-400">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading evolution story...
          </div>
        ) : !stages || stages.length === 0 ? (
          <Card className="p-8 text-center text-sm text-slate-400">
            No evolution stages generated yet. Re-analyze the repository to build the Evolution Story.
          </Card>
        ) : (
          <div className="space-y-4">
            {stages.map((st) => (
              <Card key={st.id} className="border-l-4 border-l-indigo-500">
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <CardTitle className="flex items-center gap-2">
                      <BookOpen className="h-4 w-4 text-indigo-400" />
                      {st.title}
                    </CardTitle>
                    <div className="flex gap-1.5">
                      <Badge variant={st.motivation_type === "documented" ? "emerald" : "amber"}>
                        Motivation: {st.motivation_type}
                      </Badge>
                      <Badge variant="cyan">Confidence: {st.confidence}</Badge>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="space-y-3 text-sm">
                  <p className="text-slate-200">{st.summary}</p>
                  {st.technical_implications && (
                    <div className="rounded-lg border border-slate-800 bg-[#0b101b] p-3 text-xs text-slate-300">
                      <span className="font-semibold text-cyan-300">Technical Implications: </span>
                      {st.technical_implications}
                    </div>
                  )}
                  {st.motivation && (
                    <div className="text-xs text-slate-400">
                      <span className="font-semibold text-slate-300">Motivation ({st.motivation_type}): </span>
                      {st.motivation}
                    </div>
                  )}
                  <div className="flex flex-wrap items-center gap-2 pt-1 text-xs">
                    {st.supporting_commits.map((ch) => (
                      <Badge key={ch} variant="indigo" className="font-mono">
                        <GitCommit className="h-3 w-3" /> {ch}
                      </Badge>
                    ))}
                    {st.relevant_files.map((fp) => (
                      <Badge key={fp} variant="slate" className="font-mono">
                        {fp}
                      </Badge>
                    ))}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )}

        {commitRels && commitRels.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <GitMerge className="h-4 w-4 text-cyan-400" />
                Cross-Commit Relationships ({commitRels.length})
              </CardTitle>
              <CardDescription>
                Commits linked by shared files, dependency shifts, and architectural transitions
              </CardDescription>
            </CardHeader>
            <CardContent className="max-h-96 space-y-2 overflow-y-auto text-xs">
              {commitRels.map((cr) => (
                <div
                  key={cr.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-[#0b101b] px-3 py-2"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-indigo-300">{cr.source_commit_hash}</span>
                    <Badge variant="cyan">{cr.relationship_type}</Badge>
                    <span className="font-mono text-emerald-300">{cr.target_commit_hash}</span>
                    <span className="text-slate-400">— {cr.evidence}</span>
                  </div>
                  <Badge variant="slate">{cr.confidence}</Badge>
                </div>
              ))}
            </CardContent>
          </Card>
        )}
      </div>
    </AppLayout>
  );
}
