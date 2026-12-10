import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  Bot,
  Code2,
  ExternalLink,
  GitCommit,
  Loader2,
  MessageSquarePlus,
  Send,
  Trash2,
  User as UserIcon,
  Workflow,
} from "lucide-react";
import { AppLayout } from "@/layouts/AppLayout";
import { api } from "@/services/api";
import type { ChatMessage } from "@/types";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";

const SUGGESTED_QUESTIONS = [
  "Explain the complete backend architecture and main modules.",
  "How does user registration and login work internally?",
  "Which database and ORM models are used, and how are tables related?",
  "Where is JWT generated and validated?",
  "How does the frontend communicate with the backend API?",
  "How has the architecture evolved across Git commits?",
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
        code_references: [],
        execution_flow: [],
        retrieved_files: [],
        follow_up_questions: [],
        related_symbols: [],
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
              <h1 className="text-sm font-semibold text-white">RepoTime AI — Source-Code & History Engineer</h1>
            </div>
            <p className="text-xs text-slate-400">
              Retrieves actual AST source code, execution flows, database models, call graphs, and Git commit diffs.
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
                  Ask anything about the actual implementation, execution flows, or Git history of this codebase.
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
                    className={`max-w-3xl space-y-3 rounded-2xl px-4 py-3 text-sm ${
                      msg.role === "user"
                        ? "bg-indigo-600 text-white"
                        : "border border-slate-800 bg-[#0b101b] text-slate-200"
                    }`}
                  >
                    <div className="whitespace-pre-wrap leading-relaxed">{msg.content}</div>

                    {msg.role === "assistant" && (
                      <div className="space-y-2.5 border-t border-slate-800/80 pt-2.5 text-xs">
                        <div className="flex flex-wrap gap-1.5">
                          {msg.question_type && <Badge variant="slate">Route: {msg.question_type}</Badge>}
                          {msg.confidence && <Badge variant="indigo">Confidence: {msg.confidence}</Badge>}
                          {msg.evidence_quality && (
                            <Badge variant="cyan">Evidence: {msg.evidence_quality}</Badge>
                          )}
                        </div>

                        {msg.execution_flow.length > 0 && (
                          <div className="rounded-lg border border-slate-800 bg-[#070b13] p-2.5">
                            <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-indigo-300">
                              <Workflow className="h-3.5 w-3.5" /> Traced Execution Flow
                            </div>
                            <ol className="list-decimal space-y-0.5 pl-4 font-mono text-[11px] text-slate-300">
                              {msg.execution_flow.map((step, i) => (
                                <li key={i}>{step}</li>
                              ))}
                            </ol>
                          </div>
                        )}

                        {msg.code_references.length > 0 && (
                          <div className="space-y-1.5">
                            <div className="flex items-center gap-1.5 font-semibold text-slate-300">
                              <Code2 className="h-3.5 w-3.5 text-emerald-400" /> Source Code References
                            </div>
                            {msg.code_references.map((ref, i) => (
                              <details
                                key={`${ref.file_path}-${ref.start_line}-${i}`}
                                className="rounded-lg border border-slate-800 bg-[#070b13]"
                              >
                                <summary className="flex cursor-pointer items-center justify-between px-2.5 py-1.5 hover:bg-slate-900">
                                  <span className="font-mono text-[11px] text-emerald-300">
                                    {ref.file_path}:L{ref.start_line}-L{ref.end_line}
                                    {ref.symbol_name ? ` (${ref.symbol_name})` : ""}
                                  </span>
                                  <Link
                                    to={`/repos/${id}/code?file=${encodeURIComponent(ref.file_path)}&line=${ref.start_line}`}
                                    className="inline-flex items-center gap-1 text-[10px] text-indigo-400 hover:underline"
                                    onClick={(e) => e.stopPropagation()}
                                  >
                                    Inspect <ExternalLink className="h-2.5 w-2.5" />
                                  </Link>
                                </summary>
                                {ref.snippet && (
                                  <pre className="max-h-48 overflow-x-auto border-t border-slate-800 p-2.5 font-mono text-[11px] text-slate-300">
                                    {ref.snippet}
                                  </pre>
                                )}
                              </details>
                            ))}
                          </div>
                        )}

                        {msg.citations.length > 0 && (
                          <div className="space-y-1">
                            <div className="font-semibold text-slate-400">Supporting Commits:</div>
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

                        {msg.retrieved_files.length > 0 && (
                          <details className="text-[11px] text-slate-400">
                            <summary className="cursor-pointer hover:text-slate-200">
                              Retrieved {msg.retrieved_files.length} source file(s) for context
                            </summary>
                            <div className="mt-1 flex flex-wrap gap-1">
                              {msg.retrieved_files.map((rf) => (
                                <Link
                                  key={rf}
                                  to={`/repos/${id}/code?file=${encodeURIComponent(rf)}`}
                                  className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] text-slate-300 hover:text-indigo-300"
                                >
                                  {rf}
                                </Link>
                              ))}
                            </div>
                          </details>
                        )}

                        {msg.follow_up_questions.length > 0 && (
                          <div className="flex flex-wrap gap-1.5 pt-1">
                            {msg.follow_up_questions.map((fq, i) => (
                              <button
                                key={i}
                                onClick={() => handleSend(fq)}
                                className="rounded-lg border border-indigo-500/30 bg-indigo-500/10 px-2.5 py-1 text-[11px] text-indigo-300 hover:bg-indigo-500/20"
                              >
                                {fq}
                              </button>
                            ))}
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
                <Loader2 className="h-4 w-4 animate-spin" /> Routing query, traversing code graph, and synthesizing grounded answer...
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
              placeholder="Ask how login works, which database models exist, trace an endpoint, or ask about Git evolution..."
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
