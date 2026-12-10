import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { AuthProvider, useAuth } from "@/context/AuthContext";
import { LandingPage } from "@/pages/LandingPage";
import { AuthPage } from "@/pages/AuthPage";
import { GitHubCallbackPage } from "@/pages/GitHubCallbackPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { RepositoryOverviewPage } from "@/pages/RepositoryOverviewPage";
import { TimelinePage } from "@/pages/TimelinePage";
import { ArchitectureExplorerPage } from "@/pages/ArchitectureExplorerPage";
import { AiChatPage } from "@/pages/AiChatPage";
import { AdrsPage } from "@/pages/AdrsPage";
import { ComparePage } from "@/pages/ComparePage";
import { CodeExplorerPage } from "@/pages/CodeExplorerPage";
import { EvolutionStoryPage } from "@/pages/EvolutionStoryPage";
import { SettingsPage } from "@/pages/SettingsPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 15_000,
    },
  },
});

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#090d16] text-slate-400">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-indigo-400" /> Loading session...
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/auth" replace />;
  }
  return <>{children}</>;
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<LandingPage />} />
            <Route path="/auth" element={<AuthPage />} />
            <Route
              path="/auth/github/callback"
              element={
                <ProtectedRoute>
                  <GitHubCallbackPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/dashboard"
              element={
                <ProtectedRoute>
                  <DashboardPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/repos/:id"
              element={
                <ProtectedRoute>
                  <RepositoryOverviewPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/repos/:id/code"
              element={
                <ProtectedRoute>
                  <CodeExplorerPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/repos/:id/story"
              element={
                <ProtectedRoute>
                  <EvolutionStoryPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/repos/:id/timeline"
              element={
                <ProtectedRoute>
                  <TimelinePage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/repos/:id/architecture"
              element={
                <ProtectedRoute>
                  <ArchitectureExplorerPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/repos/:id/chat"
              element={
                <ProtectedRoute>
                  <AiChatPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/repos/:id/adrs"
              element={
                <ProtectedRoute>
                  <AdrsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/repos/:id/compare"
              element={
                <ProtectedRoute>
                  <ComparePage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/settings"
              element={
                <ProtectedRoute>
                  <SettingsPage />
                </ProtectedRoute>
              }
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

export default App;
