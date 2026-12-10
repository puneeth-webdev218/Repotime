import React, { useState } from "react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Bot, GitCommit, Loader2, MessageSquarePlus, Send, Trash2, User as UserIcon } from "lucide-react";
import { AppLayout } from "@/layouts/AppLayout";
import { api } from "@/services/api";
import type { ChatMessage } from "@/types";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";

const SUGGESTED_QUESTIONS = [
  "What were the biggest architectural changes in this repository?",
  "When was authentication introduced and which files implemented it?",
  "Why was caching or Redis introduced?",
  "Which modules underwent the most refactoring?",
  "What would be impacted if we reverted the latest architectural milestone?",
];

export function AiChatPage() {
  const { id } = useParams<{ id: string }>();
  const queryClient = useQueryClient();

  const [activeSessionId, setActiveSessionId] = useState<string | undefined>(undefined);
  const [question, setQuestion] = useState("");
  const [optimisticMessages, setOptimisticMessages] = useState<ChatMessage[]>([]);

  const { data: sessions } = useQuery({
    queryKey: ["chat-sessions", id],
    queryFn: () => api.listChatSessions(id!),
    enabled: Boolean(id),
  });

  const { data: sessionDetail, isLoading: sessionLoading } = useQuery({
    queryKey: ["chat-session", activeSessionId],
    queryFn: () => api.getChatSession(activeSessionId!),
    enabled: Boolean(activeSessionId),
  });

  const askMutation = useMutation({
    mutationFn: (q: string) => api.askChat(id!, q, activeSessionId),
    onSuccess: (res) => {
      setActiveSessionId(res.session_id);
      setOptimisticMessages([]);
      queryClient.invalidateQueries({ queryKey: ["chat-sessions", id] });
      queryClient.invalidateQueries({ queryKey: ["chat-session", res.session_id] });
    },
    onError: () => {
      setOptimisticMessages([]);
    },
  });

  const deleteSessionMutation = useMutation({
    mutationFn: (sid: string) => api.deleteChatSession(sid),
    onSuccess: (_data, sid) => {
      if (activeSessionId === sid) setActiveSessionId(undefined);
      queryClient.invalidateQueries({ queryKey: ["chat-sessions", id] });
    },
  });

  const handleSend = (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || askMutation.isPending) return;
    setQuestion("");
    setOptimisticMessages([
      {
        id: "temp-user",
        session_id: activeSessionId || "new",
        role: "user",
        content: trimmed,
        citations: [],
        missing_evidence: [],
        created_at: new Date().toISOString(),
      },
    ]);
    askMutation.mutate(trimmed);
  };

  const messages = [...(sessionDetail?.messages || []), ...optimisticMessages];

  return (
    <AppLayout>
      <div className="mx-auto grid max-w-7xl gap-4 lg:grid-cols-12">
        {/* Sessions Sidebar */}
        <Card className="flex flex-col p-4 lg:col-span-3 lg:h-[78vh]">
          <Button
            size="sm"
            className="mb-4 w-full"
            onClick={() => {
              setActiveSessionId(undefined);
              setOptimisticMessages([]);
            }}
          >
            <MessageSquarePlus className="h-4 w-4" /> New Investigation
          </Button>
          <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Conversation History
          </div>
          <div className="flex-1 space-y-1.5 overflow-y-auto">
            {sessions?.map((s) => (
              <div
                key={s.id}
                className={`group flex items-center justify-between rounded-lg border px-2.5 py-2 text-xs transition-colors ${
                  activeSessionId === s.id
                    ? "border-indigo-500/40 bg-indigo-500/15 text-white"
                    : "border-slate-800/80 bg-[#0b101b] text-slate-400 hover:text-slate-200"
                }`}
              >
                <button
                  onClick={() => setActiveSessionId(s.id)}
                  className="min-w-0 flex-1 truncate text-left"
                >
                  {s.title}
                </button>
                <button
                  onClick={() => deleteSessionMutation.mutate(s.id)}
                  className="ml-2 hidden text-slate-500 hover:text-rose-400 group-hover:inline"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
            {(!sessions || sessions.length === 0) && (
              <p className="text-xs text-slate-500">No saved conversations yet.</p>
            )}
          </div>
        </Card>

        {/* Chat Area */}
        <Card className="flex flex-col overflow-hidden lg:col-span-9 lg:h-[78vh]">
          <div className="border-b border-slate-800 px-5 py-3.5">
            <div className="flex items-center gap-2">
              <Bot className="h-4 w-4 text-indigo-400" />
              <h1 className="text-sm font-semibold text-white">RepoTime AI — Grounded Codebase Historian</h1>
            </div>
            <p className="text-xs text-slate-400">
              Answers are retrieved via pgvector semantic search + Git history queries and verified against actual commits.
            </p>
          </div>

          <div className="flex-1 space-y-4 overflow-y-auto p-5">
            {sessionLoading ? (
              <div className="flex items-center justify-center py-12 text-xs text-slate-400">
                <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading conversation...
              </div>
            ) : messages.length === 0 ? (
              <div className="space-y-4 py-8">
                <div className="text-center text-sm text-slate-300">
                  Ask anything about how or why this codebase evolved.
                </div>
                <div className="mx-auto grid max-w-2xl gap-2 sm:grid-cols-2">
                  {SUGGESTED_QUESTIONS.map((q) => (
                    <button
                      key={q}
                      onClick={() => handleSend(q)}
                      className="rounded-xl border border-slate-800 bg-[#0b101b] p-3 text-left text-xs text-slate-300 transition-colors hover:border-indigo-500/50 hover:text-white"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex gap-3 ${msg.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  {msg.role === "assistant" && (
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-500/20 text-indigo-300">
                      <Bot className="h-4 w-4" />
                    </div>
                  )}
                  <div
                    className={`max-w-3xl space-y-2.5 rounded-2xl px-4 py-3 text-sm ${
                      msg.role === "user"
                        ? "bg-indigo-600 text-white"
                        : "border border-slate-800 bg-[#0b101b] text-slate-200"
                    }`}
                  >
                    <div className="whitespace-pre-wrap leading-relaxed">{msg.content}</div>

                    {msg.role === "assistant" && (
                      <div className="space-y-2 border-t border-slate-800/80 pt-2.5 text-xs">
                        <div className="flex flex-wrap gap-1.5">
                          {msg.confidence && <Badge variant="indigo">Confidence: {msg.confidence}</Badge>}
                          {msg.evidence_quality && (
                            <Badge variant="cyan">Evidence: {msg.evidence_quality}</Badge>
                          )}
                        </div>

                        {msg.citations.length > 0 && (
                          <div className="space-y-1">
                            <div className="font-semibold text-slate-400">Supporting Commits & Files:</div>
                            <div className="flex flex-wrap gap-1.5">
                              {msg.citations.map((cit, i) => (
                                <span
                                  key={`${cit.commit_hash}-${i}`}
                                  className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 px-2 py-0.5 font-mono text-[11px] text-cyan-300"
                                  title={cit.relevance}
                                >
                                  <GitCommit className="h-3 w-3" />
                                  {cit.commit_hash}
                                  {cit.file_path ? ` · ${cit.file_path}` : ""}
                                  {cit.date ? ` (${cit.date})` : ""}
                                </span>
                              ))}
                            </div>
                          </div>
                        )}

                        {msg.missing_evidence.length > 0 && (
                          <div className="flex items-start gap-1.5 rounded-lg border border-amber-500/20 bg-amber-500/5 p-2 text-[11px] text-amber-300/90">
                            <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                            <span>{msg.missing_evidence.join(" ")}</span>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                  {msg.role === "user" && (
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-800 text-slate-300">
                      <UserIcon className="h-4 w-4" />
                    </div>
                  )}
                </div>
              ))
            )}
            {askMutation.isPending && (
              <div className="flex items-center gap-2 text-xs text-indigo-300">
                <Loader2 className="h-4 w-4 animate-spin" /> Retrieving commit evidence & synthesizing grounded response...
              </div>
            )}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleSend(question);
            }}
            className="flex gap-2 border-t border-slate-800 bg-[#0b101b] p-3"
          >
            <Input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask why an architectural decision happened, when a dependency was added, or what a commit changed..."
            />
            <Button type="submit" disabled={askMutation.isPending || !question.trim()}>
              <Send className="h-4 w-4" /> Ask
            </Button>
          </form>
        </Card>
      </div>
    </AppLayout>
  );
}
