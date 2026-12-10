import React, { useState } from "react";
import { Link, NavLink, useNavigate, useParams } from "react-router-dom";
import {
  Activity,
  BookOpen,
  Bot,
  Clock,
  Code2,
  FileText,
  GitBranch,
  GitCompare,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Network,
  Settings,
  X,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { useRepositories } from "@/hooks/useRepositories";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/utils/cn";

export function AppLayout({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth();
  const { id: repoId } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { data: repos } = useRepositories();
  const [mobileOpen, setMobileOpen] = useState(false);

  const activeRepo = repos?.find((r) => r.id === repoId);

  const repoNav = repoId
    ? [
        { to: `/repos/${repoId}`, label: "Overview & Analytics", icon: Activity, end: true },
        { to: `/repos/${repoId}/code`, label: "Code Explorer", icon: Code2 },
        { to: `/repos/${repoId}/story`, label: "Evolution Story", icon: BookOpen },
        { to: `/repos/${repoId}/timeline`, label: "Commit Timeline", icon: History },
        { to: `/repos/${repoId}/architecture`, label: "Architecture Graph", icon: Network },
        { to: `/repos/${repoId}/chat`, label: "RepoTime AI Chat", icon: Bot },
        { to: `/repos/${repoId}/adrs`, label: "Decision Records (ADR)", icon: FileText },
        { to: `/repos/${repoId}/compare`, label: "Commit Comparison", icon: GitCompare },
      ]
    : [];

  const handleRepoSwitch = (nextId: string) => {
    if (nextId) {
      navigate(`/repos/${nextId}`);
      setMobileOpen(false);
    }
  };

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between bg-[#0b101b] border-r border-slate-800/80 p-4">
      <div className="space-y-6">
        <Link to="/dashboard" className="flex items-center gap-2.5 px-2" onClick={() => setMobileOpen(false)}>
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-cyan-500 shadow-md shadow-indigo-950/60">
            <Clock className="h-5 w-5 text-white" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">RepoTime</div>
            <div className="text-[11px] text-slate-400">Codebase Time Machine</div>
          </div>
        </Link>

        {repos && repos.length > 0 && (
          <div className="space-y-1.5 px-1">
            <label className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
              Active Repository
            </label>
            <select
              value={repoId || ""}
              onChange={(e) => handleRepoSwitch(e.target.value)}
              className="w-full rounded-lg border border-slate-800 bg-[#121929] px-2.5 py-2 text-xs font-medium text-slate-200 focus:border-indigo-500 focus:outline-none"
            >
              <option value="" disabled>
                Select repository...
              </option>
              {repos.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
            </select>
          </div>
        )}

        <nav className="space-y-1">
          <NavLink
            to="/dashboard"
            onClick={() => setMobileOpen(false)}
            className={({ isActive }) =>
              cn(
                "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                isActive
                  ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/30"
                  : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-100"
              )
            }
          >
            <LayoutDashboard className="h-4 w-4" />
            Dashboard
          </NavLink>

          {repoNav.length > 0 && (
            <div className="pt-3">
              <div className="px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Time Machine
              </div>
              <div className="space-y-1">
                {repoNav.map((item) => {
                  const Icon = item.icon;
                  return (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      end={item.end}
                      onClick={() => setMobileOpen(false)}
                      className={({ isActive }) =>
                        cn(
                          "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                          isActive
                            ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/30"
                            : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-100"
                        )
                      }
                    >
                      <Icon className="h-4 w-4" />
                      {item.label}
                    </NavLink>
                  );
                })}
              </div>
            </div>
          )}

          <div className="pt-3">
            <NavLink
              to="/settings"
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                cn(
                  "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                  isActive
                    ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/30"
                    : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-100"
                )
              }
            >
              <Settings className="h-4 w-4" />
              Settings
            </NavLink>
          </div>
        </nav>
      </div>

      <div className="space-y-3 border-t border-slate-800/80 pt-4">
        <div className="flex items-center justify-between px-2">
          <div className="min-w-0">
            <div className="truncate text-xs font-semibold text-slate-200">{user?.username}</div>
            <div className="truncate text-[11px] text-slate-500">{user?.email}</div>
          </div>
          {user?.github_connected && <Badge variant="emerald">GitHub</Badge>}
        </div>
        <button
          onClick={() => {
            logout();
            navigate("/");
          }}
          className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium text-slate-400 hover:bg-slate-800/70 hover:text-rose-300 transition-colors"
        >
          <LogOut className="h-3.5 w-3.5" />
          Sign out
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[#090d16] text-slate-100">
      {/* Desktop sidebar */}
      <aside className="hidden w-64 shrink-0 lg:block">{sidebarContent}</aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="w-64">{sidebarContent}</div>
          <div className="flex-1 bg-black/60 backdrop-blur-sm" onClick={() => setMobileOpen(false)} />
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-slate-800/80 bg-[#090d16]/90 px-4 backdrop-blur-md lg:px-6">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileOpen(!mobileOpen)}
              className="rounded-lg border border-slate-800 p-1.5 text-slate-300 lg:hidden"
              aria-label="Toggle navigation"
            >
              {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
            {activeRepo ? (
              <div className="flex items-center gap-2.5">
                <GitBranch className="h-4 w-4 text-indigo-400" />
                <span className="text-sm font-semibold text-white">{activeRepo.name}</span>
                <Badge
                  variant={
                    activeRepo.status === "completed"
                      ? "emerald"
                      : activeRepo.status === "failed"
                      ? "rose"
                      : "amber"
                  }
                >
                  {activeRepo.status}
                </Badge>
                {activeRepo.analysis_mode === "evidence_only" && (
                  <Badge variant="slate" title="Configure an LLM key in Settings for AI narrative synthesis">
                    Evidence-Only Mode
                  </Badge>
                )}
              </div>
            ) : (
              <span className="text-sm font-medium text-slate-400">Workspace</span>
            )}
          </div>
          <div className="flex items-center gap-2 text-xs text-slate-400">
            {activeRepo && (
              <span className="hidden sm:inline font-mono text-slate-400">
                {activeRepo.total_commits} commits · {activeRepo.default_branch}
              </span>
            )}
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-6">{children}</main>
      </div>
    </div>
  );
}
