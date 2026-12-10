import React, { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Background,
  Controls,
  Edge,
  Handle,
  MarkerType,
  MiniMap,
  Node,
  NodeProps,
  Position,
  ReactFlow,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  ArrowLeftRight,
  Cpu,
  Database,
  Globe,
  HardDrive,
  Layers,
  Loader2,
  Lock,
  MessageSquare,
  Network,
  Server,
  Shield,
} from "lucide-react";
import { AppLayout } from "@/layouts/AppLayout";
import { api } from "@/services/api";
import type { ArchitectureComponent, ArchitectureRelationship, ArchitectureSnapshot } from "@/types";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/input";

type ComponentNodeData = {
  component: ArchitectureComponent;
};

const TYPE_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  frontend: Globe,
  gateway: Shield,
  backend: Server,
  auth: Lock,
  database: Database,
  cache: HardDrive,
  broker: MessageSquare,
  service: Cpu,
  infra: Layers,
  external: Network,
};

function ArchitectureNode({ data, selected }: NodeProps<Node<ComponentNodeData>>) {
  const comp = data.component;
  const Icon = TYPE_ICONS[comp.component_type] || Server;

  const statusBorder =
    comp.change_status === "added"
      ? "border-emerald-400 shadow-emerald-950/60"
      : comp.change_status === "removed"
      ? "border-rose-500/70 opacity-65 border-dashed"
      : comp.change_status === "modified"
      ? "border-amber-400 shadow-amber-950/50"
      : "border-slate-700";

  return (
    <div
      className={`min-w-[205px] max-w-[240px] rounded-xl border-2 bg-[#11192b] px-3.5 py-2.5 shadow-xl transition-all ${statusBorder} ${
        selected ? "ring-2 ring-indigo-400" : ""
      }`}
    >
      <Handle type="target" position={Position.Left} className="!h-2.5 !w-2.5 !bg-indigo-400" />
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-300">
            <Icon className="h-4 w-4" />
          </div>
          <div>
            <div className="text-xs font-semibold text-white">{comp.name}</div>
            <div className="text-[10px] uppercase tracking-wider text-slate-400">{comp.component_type}</div>
          </div>
        </div>
        {comp.change_status !== "existing" && (
          <Badge
            variant={
              comp.change_status === "added"
                ? "emerald"
                : comp.change_status === "removed"
                ? "rose"
                : "amber"
            }
            className="text-[9px]"
          >
            {comp.change_status}
          </Badge>
        )}
      </div>
      {comp.technologies.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1">
          {comp.technologies.slice(0, 3).map((t) => (
            <span
              key={t}
              className="rounded bg-slate-800/90 px-1.5 py-0.5 font-mono text-[10px] text-cyan-300"
            >
              {t}
            </span>
          ))}
        </div>
      )}
      <Handle type="source" position={Position.Right} className="!h-2.5 !w-2.5 !bg-cyan-400" />
    </div>
  );
}

const nodeTypes = { archNode: ArchitectureNode };

export function ArchitectureExplorerPage() {
  const { id } = useParams<{ id: string }>();

  const { data: snapshots, isLoading } = useQuery({
    queryKey: ["arch-snapshots", id],
    queryFn: () => api.getArchitectureSnapshots(id!),
    enabled: Boolean(id),
  });

  const { data: milestones } = useQuery({
    queryKey: ["milestones", id],
    queryFn: () => api.getMilestones(id!),
    enabled: Boolean(id),
  });

  const [selectedSnapshotIdx, setSelectedSnapshotIdx] = useState<number>(0);
  const [compareSnapshotIdx, setCompareSnapshotIdx] = useState<number | null>(null);
  const [selectedComponent, setSelectedComponent] = useState<ArchitectureComponent | null>(null);
  const [selectedRel, setSelectedRel] = useState<ArchitectureRelationship | null>(null);

  useEffect(() => {
    if (snapshots && snapshots.length > 0) {
      setSelectedSnapshotIdx(snapshots.length - 1);
      setCompareSnapshotIdx(snapshots.length > 1 ? 0 : null);
    }
  }, [snapshots]);

  const activeSnapshot: ArchitectureSnapshot | undefined = snapshots?.[selectedSnapshotIdx];
  const compareSnapshot: ArchitectureSnapshot | undefined =
    compareSnapshotIdx !== null ? snapshots?.[compareSnapshotIdx] : undefined;

  const { nodes, edges } = useMemo(() => {
    if (!activeSnapshot) return { nodes: [], edges: [] };

    const baseKeys = new Set(compareSnapshot?.components.map((c) => c.component_key) || []);
    const activeKeys = new Set(activeSnapshot.components.map((c) => c.component_key));

    const flowNodes: Node<ComponentNodeData>[] = activeSnapshot.components.map((comp) => {
      let effectiveStatus = comp.change_status;
      if (compareSnapshot && comp.change_status !== "removed") {
        effectiveStatus = baseKeys.has(comp.component_key) ? comp.change_status : "added";
      }
      return {
        id: comp.component_key,
        type: "archNode",
        position: { x: comp.position_x, y: comp.position_y },
        data: { component: { ...comp, change_status: effectiveStatus } },
      };
    });

    // If comparing against an earlier snapshot, show removed nodes present in compareSnapshot but missing in activeSnapshot
    if (compareSnapshot) {
      compareSnapshot.components.forEach((oldComp, i) => {
        if (!activeKeys.has(oldComp.component_key) && oldComp.change_status !== "removed") {
          flowNodes.push({
            id: `removed_${oldComp.component_key}`,
            type: "archNode",
            position: { x: oldComp.position_x, y: oldComp.position_y + 240 + i * 30 },
            data: {
              component: { ...oldComp, change_status: "removed" },
            },
          });
        }
      });
    }

    const flowEdges: Edge[] = activeSnapshot.relationships.map((rel) => ({
      id: rel.id,
      source: rel.source_key,
      target: rel.target_key,
      label: rel.protocol_or_label,
      animated: true,
      style: { stroke: "#6366f1", strokeWidth: 2 },
      labelStyle: { fill: "#cbd5e1", fontSize: 11, fontFamily: "JetBrains Mono, monospace" },
      labelBgStyle: { fill: "#0f172a", fillOpacity: 0.9 },
      markerEnd: { type: MarkerType.ArrowClosed, color: "#22d3ee" },
    }));

    return { nodes: flowNodes, edges: flowEdges };
  }, [activeSnapshot, compareSnapshot]);

  return (
    <AppLayout>
      <div className="mx-auto max-w-7xl space-y-6">
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
          <div>
            <h1 className="text-2xl font-bold text-white">Architecture Explorer</h1>
            <p className="text-sm text-slate-400">
              Evidence-derived system topology across historical Git milestones. Click any node or edge to inspect files.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge variant="emerald">Added</Badge>
            <Badge variant="amber">Modified</Badge>
            <Badge variant="rose">Removed</Badge>
          </div>
        </div>

        {isLoading ? (
          <div className="flex items-center justify-center py-20 text-sm text-slate-400">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading architecture snapshots...
          </div>
        ) : !snapshots || snapshots.length === 0 ? (
          <Card className="p-8 text-center text-sm text-slate-400">
            No architecture snapshots detected yet. Run repository analysis first.
          </Card>
        ) : (
          <>
            {/* Snapshot Selector & Comparison Bar */}
            <Card>
              <CardContent className="grid gap-4 pt-5 md:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-400">
                    Active Historical Snapshot
                  </label>
                  <Select
                    value={selectedSnapshotIdx}
                    onChange={(e) => {
                      setSelectedSnapshotIdx(Number(e.target.value));
                      setSelectedComponent(null);
                      setSelectedRel(null);
                    }}
                  >
                    {snapshots.map((snap, idx) => (
                      <option key={snap.id} value={idx}>
                        {snap.version_label} ({snap.snapshot_date.slice(0, 10)} · {snap.commit_hash.slice(0, 7)})
                      </option>
                    ))}
                  </Select>
                </div>

                <div>
                  <label className="mb-1 flex items-center gap-1.5 text-xs font-medium text-slate-400">
                    <ArrowLeftRight className="h-3.5 w-3.5 text-cyan-400" />
                    Compare Diff Against Snapshot
                  </label>
                  <Select
                    value={compareSnapshotIdx === null ? "" : compareSnapshotIdx}
                    onChange={(e) =>
                      setCompareSnapshotIdx(e.target.value === "" ? null : Number(e.target.value))
                    }
                  >
                    <option value="">None (show snapshot change status)</option>
                    {snapshots.map((snap, idx) => (
                      <option key={snap.id} value={idx}>
                        {snap.version_label} ({snap.commit_hash.slice(0, 7)})
                      </option>
                    ))}
                  </Select>
                </div>
              </CardContent>
            </Card>

            {/* React Flow Canvas + Inspector */}
            <div className="grid gap-4 lg:grid-cols-12">
              <div className="h-[540px] overflow-hidden rounded-xl border border-slate-800 bg-[#070b13] lg:col-span-8">
                <ReactFlow
                  nodes={nodes}
                  edges={edges}
                  nodeTypes={nodeTypes}
                  fitView
                  onNodeClick={(_evt, node) => {
                    const comp = (node.data as ComponentNodeData).component;
                    setSelectedComponent(comp);
                    setSelectedRel(null);
                  }}
                  onEdgeClick={(_evt, edge) => {
                    const rel = activeSnapshot?.relationships.find((r) => r.id === edge.id) || null;
                    setSelectedRel(rel);
                    setSelectedComponent(null);
                  }}
                >
                  <Background color="#1e293b" gap={20} />
                  <Controls />
                  <MiniMap
                    nodeColor="#6366f1"
                    maskColor="rgba(9, 13, 22, 0.75)"
                    style={{ backgroundColor: "#0f1624" }}
                  />
                </ReactFlow>
              </div>

              <div className="lg:col-span-4">
                <Card className="h-full">
                  <CardHeader>
                    <CardTitle>Topology Inspector</CardTitle>
                    <CardDescription>
                      {activeSnapshot?.version_label} · Commit {activeSnapshot?.commit_hash.slice(0, 7)}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-4 text-xs">
                    {selectedComponent ? (
                      <div className="space-y-3">
                        <div className="flex items-center justify-between">
                          <span className="text-sm font-semibold text-white">{selectedComponent.name}</span>
                          <Badge variant="indigo">{selectedComponent.change_status}</Badge>
                        </div>
                        <p className="text-slate-300">{selectedComponent.description}</p>
                        {selectedComponent.technologies.length > 0 && (
                          <div>
                            <div className="mb-1 font-semibold text-slate-400">Detected Technologies</div>
                            <div className="flex flex-wrap gap-1.5">
                              {selectedComponent.technologies.map((t) => (
                                <Badge key={t} variant="cyan">
                                  {t}
                                </Badge>
                              ))}
                            </div>
                          </div>
                        )}
                        <div>
                          <div className="mb-1 font-semibold text-slate-400">Supporting Files</div>
                          <ul className="space-y-1 font-mono text-[11px] text-slate-300">
                            {selectedComponent.evidence_files.map((f) => (
                              <li key={f}>• {f}</li>
                            ))}
                          </ul>
                        </div>
                      </div>
                    ) : selectedRel ? (
                      <div className="space-y-3">
                        <div className="text-sm font-semibold text-white">
                          {selectedRel.source_key} → {selectedRel.target_key}
                        </div>
                        <Badge variant="cyan">{selectedRel.protocol_or_label}</Badge>
                        <p className="text-slate-300">{selectedRel.description}</p>
                        {selectedRel.evidence.length > 0 && (
                          <div>
                            <div className="mb-1 font-semibold text-slate-400">Evidence Files</div>
                            <ul className="space-y-1 font-mono text-[11px] text-slate-300">
                              {selectedRel.evidence.map((e) => (
                                <li key={e}>• {e}</li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </div>
                    ) : (
                      <div className="space-y-3">
                        <p className="text-slate-300">{activeSnapshot?.summary}</p>
                        <p className="text-slate-500">
                          Click any component node or edge arrow in the graph to inspect supporting repository files and protocols.
                        </p>
                      </div>
                    )}
                  </CardContent>
                </Card>
              </div>
            </div>

            {/* Milestones Timeline Cards */}
            {milestones && milestones.length > 0 && (
              <Card>
                <CardHeader>
                  <CardTitle>Detected Architectural Milestones</CardTitle>
                  <CardDescription>Multi-signal architectural shifts across commit history</CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  {milestones.map((m) => (
                    <div
                      key={m.id}
                      className="rounded-xl border border-slate-800 bg-[#0b101b] p-4 text-xs space-y-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <Badge variant="indigo">v{m.sequence_order}</Badge>
                          <span className="text-sm font-semibold text-white">{m.title}</span>
                          <Badge variant="slate">{m.milestone_type}</Badge>
                        </div>
                        <div className="flex items-center gap-2 font-mono text-slate-400">
                          <span>{m.commit_hash.slice(0, 7)}</span>
                          <span>·</span>
                          <span>{m.milestone_date.slice(0, 10)}</span>
                          <Badge variant="cyan">Confidence: {m.confidence}</Badge>
                        </div>
                      </div>
                      <p className="text-slate-300">{m.description}</p>
                      <div className="grid gap-3 pt-1 md:grid-cols-2">
                        <div className="rounded-lg border border-slate-800/80 bg-[#090d16] p-2.5">
                          <span className="font-semibold text-slate-400">Previous:</span>{" "}
                          <span className="text-slate-300">{m.previous_architecture}</span>
                        </div>
                        <div className="rounded-lg border border-slate-800/80 bg-[#090d16] p-2.5">
                          <span className="font-semibold text-cyan-400">New:</span>{" "}
                          <span className="text-slate-200">{m.new_architecture}</span>
                        </div>
                      </div>
                    </div>
                  ))}
                </CardContent>
              </Card>
            )}
          </>
        )}
      </div>
    </AppLayout>
  );
}
