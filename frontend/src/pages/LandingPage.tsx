import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowRight,
  Bot,
  Clock,
  FileText,
  GitBranch,
  GitCompare,
  History,
  Layers,
  Network,
  ShieldCheck,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";

export function LandingPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [repoInput, setRepoInput] = useState("");

  const handleGetStarted = (e: React.FormEvent) => {
    e.preventDefault();
    const target = repoInput.trim()
      ? `/dashboard?repo=${encodeURIComponent(repoInput.trim())}`
      : "/dashboard";
    if (user) {
      navigate(target);
    } else {
      navigate(`/auth?redirect=${encodeURIComponent(target)}`);
    }
  };

  return (
    <div className="min-h-screen bg-[#090d16] text-slate-100">
      {/* Navbar */}
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-[#090d16]/85 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6">
          <Link to="/" className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-cyan-500">
              <Clock className="h-5 w-5 text-white" />
            </div>
            <span className="text-lg font-bold tracking-tight text-white">RepoTime</span>
          </Link>
          <div className="flex items-center gap-3">
            {user ? (
              <Link to="/dashboard">
                <Button>
                  Open Workspace <ArrowRight className="h-4 w-4" />
                </Button>
              </Link>
            ) : (
              <>
                <Link to="/auth">
                  <Button variant="ghost">Sign in</Button>
                </Link>
                <Link to="/auth?mode=register">
                  <Button>Get Started</Button>
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="relative overflow-hidden border-b border-slate-800/70">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top,_var(--tw-gradient-stops))] from-indigo-900/30 via-[#090d16] to-[#090d16]" />
        <div className="relative mx-auto max-w-7xl px-4 py-20 sm:px-6 lg:py-28">
          <div className="mx-auto max-w-3xl text-center">
            <Badge variant="indigo" className="mb-4 px-3 py-1 text-xs">
              AI-Powered Codebase Time Machine
            </Badge>
            <h1 className="text-4xl font-bold tracking-tight text-white sm:text-6xl">
              Understand <span className="bg-gradient-to-r from-indigo-400 to-cyan-400 bg-clip-text text-transparent">why</span> your architecture evolved—not just what exists today.
            </h1>
            <p className="mt-6 text-base leading-relaxed text-slate-400 sm:text-lg">
              RepoTime ingests your Git history, reconstructs architectural snapshots across time, generates evidence-backed ADRs, and lets you interrogate past engineering decisions with grounded RAG search.
            </p>

            <form
              onSubmit={handleGetStarted}
              className="mx-auto mt-10 flex max-w-xl flex-col gap-3 rounded-2xl border border-slate-800 bg-[#0f1624]/90 p-2.5 shadow-2xl sm:flex-row"
            >
              <Input
                value={repoInput}
                onChange={(e) => setRepoInput(e.target.value)}
                placeholder="https://github.com/owner/repository"
                className="h-11 border-0 bg-transparent text-sm focus:ring-0"
              />
              <Button type="submit" size="lg" className="shrink-0">
                Analyze History <ArrowRight className="h-4 w-4" />
              </Button>
            </form>
            <p className="mt-3 text-xs text-slate-500">
              Supports public GitHub URLs, private repositories via GitHub OAuth/PAT, and local Git repositories.
            </p>
          </div>

          {/* Example Architecture Evolution Preview */}
          <div className="mx-auto mt-16 max-w-5xl rounded-2xl border border-slate-800 bg-[#0d1320]/90 p-6 shadow-2xl">
            <div className="mb-4 flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                <Layers className="h-4 w-4 text-indigo-400" />
                Example Architectural Evolution Reconstructed from Git
              </div>
              <Badge variant="cyan">Evidence-Grounded</Badge>
            </div>
            <div className="grid gap-4 md:grid-cols-4">
              {[
                { ver: "Version 1", title: "Monolith Baseline", detail: "Single app + PostgreSQL schema", badge: "Initial Commit" },
                { ver: "Version 2", title: "Auth & REST API", detail: "JWT auth middleware + API routes", badge: "Security + API" },
                { ver: "Version 3", title: "Caching & Queue", detail: "Redis cache + async worker broker", badge: "Performance" },
                { ver: "Version 4", title: "gRPC Microservices", detail: "Service split + Protobuf + Docker", badge: "Scale" },
              ].map((step) => (
                <div key={step.ver} className="rounded-xl border border-slate-800/80 bg-[#121a2b] p-4">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs text-indigo-400">{step.ver}</span>
                    <Badge variant="slate">{step.badge}</Badge>
                  </div>
                  <div className="mt-2 text-sm font-semibold text-white">{step.title}</div>
                  <p className="mt-1 text-xs text-slate-400">{step.detail}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* Core Capabilities */}
      <section className="mx-auto max-w-7xl px-4 py-20 sm:px-6">
        <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
          {[
            {
              icon: History,
              title: "Interactive Codebase Timeline",
              desc: "Scrub through repository history with a chronological playback slider, category filters, and commit-level diff explanations.",
            },
            {
              icon: Network,
              title: "React Flow Architecture Snapshots",
              desc: "Inspect how components and protocols evolved across milestones with added, modified, and removed node highlighting.",
            },
            {
              icon: Bot,
              title: "Grounded RepoTime AI Chat",
              desc: "Ask why Redis or gRPC was introduced. Answers cite verified commit hashes, dates, and files using pgvector RAG.",
            },
            {
              icon: FileText,
              title: "AI-Assisted ADRs",
              desc: "Automatically draft Architecture Decision Records for major shifts, edit them inline, and export clean Markdown.",
            },
            {
              icon: GitCompare,
              title: "Commit & Release Comparison",
              desc: "Compare any two commits or release tags to inspect added modules, dependency shifts, and API/schema changes.",
            },
            {
              icon: ShieldCheck,
              title: "Zero-Fabrication Guardrails",
              desc: "Clearly separates documented commit reasons from AI-inferred hypotheses and flags missing historical evidence.",
            },
          ].map((feat) => {
            const Icon = feat.icon;
            return (
              <div key={feat.title} className="rounded-xl border border-slate-800/80 bg-[#0f1624] p-6">
                <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-400">
                  <Icon className="h-5 w-5" />
                </div>
                <h3 className="text-base font-semibold text-white">{feat.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-400">{feat.desc}</p>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
