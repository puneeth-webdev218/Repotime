import { useEffect, useMemo, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Braces,
  Code2,
  Database,
  FileCode2,
  GitFork,
  Loader2,
  Lock,
  Route as RouteIcon,
  Search,
  Workflow,
} from "lucide-react";
import { AppLayout } from "@/layouts/AppLayout";
import { api } from "@/services/api";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";

type TabType = "files" | "endpoints" | "models" | "flows";

export function CodeExplorerPage() {
  const { id } = useParams<{ id: string }>();
  const [searchParams, setSearchParams] = useSearchParams();

  const initialFile = searchParams.get("file") || "";
  const initialLine = Number(searchParams.get("line") || "0") || 0;

  const [tab, setTab] = useState<TabType>("files");
  const [fileSearch, setFileSearch] = useState("");
  const [selectedFile, setSelectedFile] = useState<string>(initialFile);
  const [highlightLine, setHighlightLine] = useState<number>(initialLine);

  const { data: overview, isLoading: overviewLoading } = useQuery({
    queryKey: ["code-overview", id],
    queryFn: () => api.getCodeOverview(id!),
    enabled: Boolean(id),
  });

  const { data: files } = useQuery({
    queryKey: ["code-files", id],
    queryFn: () => api.listCodeFiles(id!),
    enabled: Boolean(id),
  });

  const { data: endpoints } = useQuery({
    queryKey: ["code-endpoints", id],
    queryFn: () => api.listCodeEndpoints(id!),
    enabled: Boolean(id) && tab === "endpoints",
  });

  const { data: models } = useQuery({
    queryKey: ["code-models", id],
    queryFn: () => api.listCodeModels(id!),
    enabled: Boolean(id) && tab === "models",
  });

  const { data: relationships } = useQuery({
    queryKey: ["code-relationships", id],
    queryFn: () => api.listCodeRelationships(id!),
    enabled: Boolean(id) && tab === "flows",
  });

  useEffect(() => {
    if (!selectedFile && files && files.length > 0) {
      setSelectedFile(files[0].file_path);
    }
  }, [files, selectedFile]);

  const { data: fileDetail, isLoading: fileLoading } = useQuery({
    queryKey: ["code-file-detail", id, selectedFile],
    queryFn: () => api.getCodeFileDetail(id!, selectedFile),
    enabled: Boolean(id && selectedFile && tab === "files"),
  });

  const filteredFiles = useMemo(() => {
    if (!files) return [];
    const q = fileSearch.trim().toLowerCase();
    if (!q) return files;
    return files.filter((f) => f.file_path.toLowerCase().includes(q) || f.role.toLowerCase().includes(q));
  }, [files, fileSearch]);

  const openFileAtLine = (path: string, line = 1) => {
    setSelectedFile(path);
    setHighlightLine(line);
    setTab("files");
    setSearchParams({ file: path, line: String(line) });
  };

  return (
    <AppLayout>
      <div className="mx-auto max-w-7xl space-y-6">
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
          <div>
            <h1 className="text-2xl font-bold text-white">Codebase Explorer & Static Intelligence</h1>
            <p className="text-sm text-slate-400">
              Inspect parsed source files, AST symbols, API endpoints, database models, and statically traced execution flows.
            </p>
          </div>
          {overview && (
            <div className="flex flex-wrap gap-1.5">
              {overview.detected_frameworks.map((fw) => (
                <Badge key={fw} variant="indigo">
                  {fw}
                </Badge>
              ))}
            </div>
          )}
        </div>

        {/* Summary KPI Strip */}
        {overviewLoading ? (
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <Loader2 className="h-4 w-4 animate-spin" /> Loading codebase intelligence...
          </div>
        ) : overview ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            {[
              { label: "Indexed Files", value: overview.total_source_files, icon: FileCode2 },
              { label: "AST Code Chunks", value: overview.total_code_chunks, icon: Braces },
              { label: "API Endpoints", value: overview.total_endpoints, icon: RouteIcon },
              { label: "Database Models", value: overview.total_db_models, icon: Database },
              { label: "Code Relationships", value: overview.total_relationships, icon: GitFork },
            ].map((s) => {
              const Icon = s.icon;
              return (
                <Card key={s.label}>
                  <CardContent className="flex items-center justify-between pt-4">
                    <div>
                      <div className="text-[11px] text-slate-400">{s.label}</div>
                      <div className="text-xl font-bold text-white">{s.value}</div>
                    </div>
                    <Icon className="h-5 w-5 text-indigo-400" />
                  </CardContent>
                </Card>
              );
            })}
          </div>
        ) : null}

        {/* Navigation Tabs */}
        <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-3">
          {[
            { key: "files" as TabType, label: "Files & AST Symbols", icon: Code2 },
            { key: "endpoints" as TabType, label: "API Endpoints", icon: RouteIcon },
            { key: "models" as TabType, label: "Database Models", icon: Database },
            { key: "flows" as TabType, label: "Execution Flows & Call Graph", icon: Workflow },
          ].map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.key}
                onClick={() => setTab(item.key)}
                className={`flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors ${
                  tab === item.key
                    ? "bg-indigo-600 text-white"
                    : "border border-slate-800 bg-[#0f1624] text-slate-400 hover:text-white"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {item.label}
              </button>
            );
          })}
        </div>

        {/* TAB 1: Files & Symbols */}
        {tab === "files" && (
          <div className="grid gap-4 lg:grid-cols-12">
            <Card className="flex flex-col p-3 lg:col-span-4 lg:h-[70vh]">
              <div className="relative mb-3">
                <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-500" />
                <Input
                  value={fileSearch}
                  onChange={(e) => setFileSearch(e.target.value)}
                  placeholder="Filter files or roles..."
                  className="pl-8 text-xs"
                />
              </div>
              <div className="flex-1 space-y-1 overflow-y-auto">
                {filteredFiles.map((f) => (
                  <button
                    key={f.id}
                    onClick={() => openFileAtLine(f.file_path, 1)}
                    className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs transition-colors ${
                      selectedFile === f.file_path
                        ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/30"
                        : "text-slate-300 hover:bg-slate-800/60"
                    }`}
                  >
                    <span className="truncate font-mono">{f.file_path}</span>
                    <Badge variant="slate" className="ml-2 shrink-0 text-[10px]">
                      {f.role}
                    </Badge>
                  </button>
                ))}
                {filteredFiles.length === 0 && (
                  <p className="py-6 text-center text-xs text-slate-500">
                    No indexed source files yet. Re-analyze the repository to index source code.
                  </p>
                )}
              </div>
            </Card>

            <Card className="flex flex-col overflow-hidden lg:col-span-8 lg:h-[70vh]">
              {fileLoading || !fileDetail ? (
                <div className="flex flex-1 items-center justify-center text-xs text-slate-400">
                  {selectedFile ? (
                    <>
                      <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading {selectedFile}...
                    </>
                  ) : (
                    "Select a file to inspect source code and parsed symbols."
                  )}
                </div>
              ) : (
                <>
                  <CardHeader className="border-b border-slate-800 pb-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <CardTitle className="font-mono text-sm">{fileDetail.file_path}</CardTitle>
                      <div className="flex flex-wrap gap-1.5">
                        <Badge variant="indigo">{fileDetail.language}</Badge>
                        <Badge variant="cyan">{fileDetail.role}</Badge>
                        <Badge variant="slate">{fileDetail.line_count} lines</Badge>
                      </div>
                    </div>
                    {fileDetail.chunks.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {fileDetail.chunks.map((ch) => (
                          <button
                            key={ch.id}
                            onClick={() => setHighlightLine(ch.start_line)}
                            className="rounded border border-slate-700 bg-[#090d16] px-2 py-0.5 font-mono text-[11px] text-cyan-300 hover:border-indigo-500"
                            title={ch.signature}
                          >
                            {ch.symbol_name} (L{ch.start_line})
                          </button>
                        ))}
                      </div>
                    )}
                  </CardHeader>
                  <div className="flex-1 overflow-auto bg-[#070b13] p-4 font-mono text-xs leading-5">
                    {fileDetail.content_text.split("\n").map((lineText, idx) => {
                      const ln = idx + 1;
                      const isHighlighted = highlightLine > 0 && ln === highlightLine;
                      return (
                        <div
                          key={ln}
                          className={`flex gap-4 px-2 ${
                            isHighlighted ? "bg-indigo-500/25 text-white" : "hover:bg-slate-900/60"
                          }`}
                        >
                          <span className="w-10 shrink-0 select-none text-right text-slate-600">{ln}</span>
                          <pre className="whitespace-pre-wrap break-all text-slate-200">{lineText || " "}</pre>
                        </div>
                      );
                    })}
                  </div>
                </>
              )}
            </Card>
          </div>
        )}

        {/* TAB 2: API Endpoints */}
        {tab === "endpoints" && (
          <Card>
            <CardHeader>
              <CardTitle>Detected API Endpoints</CardTitle>
              <CardDescription>Routes extracted via AST & static analysis, linked to services and DB models</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2.5">
              {endpoints && endpoints.length > 0 ? (
                endpoints.map((ep) => (
                  <div
                    key={ep.id}
                    className="flex flex-col justify-between gap-2 rounded-xl border border-slate-800 bg-[#0b101b] p-3.5 text-xs md:flex-row md:items-center"
                  >
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant="indigo" className="font-mono">
                          {ep.method}
                        </Badge>
                        <span className="font-mono text-sm font-semibold text-white">{ep.path}</span>
                        {ep.auth_required && (
                          <Badge variant="amber">
                            <Lock className="h-3 w-3" /> Auth Required
                          </Badge>
                        )}
                      </div>
                      <div className="text-slate-400">
                        Handler: <span className="font-mono text-cyan-300">{ep.handler_name}</span>
                        {ep.model_accesses.length > 0 && (
                          <>
                            {" "}· Models: <span className="text-emerald-300">{ep.model_accesses.join(", ")}</span>
                          </>
                        )}
                      </div>
                    </div>
                    <button
                      onClick={() => openFileAtLine(ep.file_path, ep.start_line)}
                      className="shrink-0 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-[11px] text-indigo-300 hover:border-indigo-500"
                    >
                      {ep.file_path}:L{ep.start_line}
                    </button>
                  </div>
                ))
              ) : (
                <p className="py-8 text-center text-xs text-slate-500">No API endpoints detected.</p>
              )}
            </CardContent>
          </Card>
        )}

        {/* TAB 3: Database Models */}
        {tab === "models" && (
          <div className="grid gap-4 md:grid-cols-2">
            {models && models.length > 0 ? (
              models.map((dm) => (
                <Card key={dm.id}>
                  <CardHeader>
                    <div className="flex items-center justify-between">
                      <CardTitle className="flex items-center gap-2">
                        <Database className="h-4 w-4 text-emerald-400" />
                        {dm.model_name}
                      </CardTitle>
                      <Badge variant="slate">{dm.orm_framework}</Badge>
                    </div>
                    <CardDescription className="flex items-center justify-between">
                      <span>Table: `{dm.table_name}`</span>
                      <button
                        onClick={() => openFileAtLine(dm.file_path, dm.start_line)}
                        className="font-mono text-[11px] text-indigo-400 hover:underline"
                      >
                        {dm.file_path}:L{dm.start_line}
                      </button>
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3 text-xs">
                    <div>
                      <div className="mb-1 font-semibold text-slate-400">Columns / Fields</div>
                      <div className="flex flex-wrap gap-1.5">
                        {dm.fields.map((f, i) => (
                          <Badge key={i} variant={f.foreign_key ? "amber" : "slate"} className="font-mono">
                            {f.name}
                            {f.foreign_key ? ` -> ${f.foreign_key}` : ""}
                          </Badge>
                        ))}
                      </div>
                    </div>
                    {dm.relationships.length > 0 && (
                      <div>
                        <div className="mb-1 font-semibold text-slate-400">ORM Relationships</div>
                        <div className="flex flex-wrap gap-1.5">
                          {dm.relationships.map((r, i) => (
                            <Badge key={i} variant="cyan" className="font-mono">
                              {r.field} → {r.target}
                            </Badge>
                          ))}
                        </div>
                      </div>
                    )}
                  </CardContent>
                </Card>
              ))
            ) : (
              <Card className="col-span-2 p-8 text-center text-xs text-slate-500">
                No ORM database models detected.
              </Card>
            )}
          </div>
        )}

        {/* TAB 4: Execution Flows & Call Graph */}
        {tab === "flows" && (
          <div className="space-y-4">
            <Card>
              <CardHeader>
                <CardTitle>Statically Traced Execution Flows</CardTitle>
                <CardDescription>End-to-end call chains from frontend/API route through services to database models</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {overview && overview.execution_flows.length > 0 ? (
                  overview.execution_flows.map((fl, idx) => (
                    <div key={idx} className="rounded-xl border border-slate-800 bg-[#0b101b] p-4 text-xs">
                      <div className="mb-2.5 flex items-center justify-between">
                        <span className="font-mono text-sm font-semibold text-white">{fl.name}</span>
                        {fl.auth_required && <Badge variant="amber">Authenticated</Badge>}
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        {fl.steps.map((st, sIdx) => (
                          <button
                            key={sIdx}
                            onClick={() => openFileAtLine(st.file_path, st.line || 1)}
                            className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-left hover:border-indigo-500"
                          >
                            <Badge variant="indigo" className="text-[10px]">
                              {st.stage}
                            </Badge>
                            <span className="font-mono text-slate-200">{st.symbol}</span>
                            <span className="font-mono text-[10px] text-slate-500">
                              ({st.file_path}:L{st.line || 1})
                            </span>
                          </button>
                        ))}
                      </div>
                    </div>
                  ))
                ) : (
                  <p className="py-6 text-center text-xs text-slate-500">No execution flows traced.</p>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Code Dependency & Call Relationships</CardTitle>
              </CardHeader>
              <CardContent className="max-h-96 space-y-1.5 overflow-y-auto text-xs">
                {relationships?.map((r) => (
                  <div
                    key={r.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800/80 bg-[#0b101b] px-3 py-2"
                  >
                    <div className="flex flex-wrap items-center gap-2 font-mono">
                      <span className="text-slate-200">{r.source_name}</span>
                      <Badge variant="cyan">{r.relationship_type}</Badge>
                      <span className="text-indigo-300">{r.target_name}</span>
                    </div>
                    <Badge variant={r.verification_status === "statically_verified" ? "emerald" : "amber"}>
                      {r.verification_status}
                    </Badge>
                  </div>
                ))}
              </CardContent>
            </Card>
          </div>
        )}
      </div>
    </AppLayout>
  );
}
