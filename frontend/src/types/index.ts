export interface User {
  id: string;
  email: string;
  username: string;
  full_name: string;
  github_connected: boolean;
  github_username?: string | null;
  preferred_llm_provider?: string | null;
  preferred_llm_model?: string | null;
  has_custom_llm_key: boolean;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface ProcessingJob {
  id: string;
  repository_id: string;
  status: string;
  progress_percent: number;
  current_step: string;
  processed_commits: number;
  total_commits: number;
  error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface Repository {
  id: string;
  owner_id: string;
  name: string;
  source_type: "github_public" | "github_private" | "git_https" | "local";
  source_url: string;
  default_branch: string;
  is_private: boolean;
  github_owner?: string | null;
  github_repo?: string | null;
  description: string;
  primary_language?: string | null;
  branches: string[];
  tags: string[];
  status: "pending" | "processing" | "completed" | "failed";
  total_commits: number;
  total_contributors: number;
  total_files_touched: number;
  architecture_narrative: string;
  health_summary: string;
  health_observations: string[];
  analysis_mode: string;
  last_analyzed_commit?: string | null;
  last_analyzed_at?: string | null;
  created_at: string;
  updated_at: string;
  latest_job?: ProcessingJob | null;
}

export interface ChangedFile {
  id: string;
  file_path: string;
  old_path?: string | null;
  change_type: "added" | "modified" | "deleted" | "renamed";
  module_name: string;
  is_binary: boolean;
  is_dependency_file: boolean;
  is_config_file: boolean;
  insertions: number;
  deletions: number;
  diff_excerpt?: string | null;
}

export interface CommitAnalysis {
  summary: string;
  purpose: string;
  modules_affected: string[];
  technical_changes: string[];
  architectural_implications: string[];
  dependencies_changed: Array<{ name: string; action: string; source: string }>;
  motivation_type: "documented" | "inferred" | "unknown";
  possible_motivation: string;
  evidence: string[];
  confidence: "high" | "medium" | "low";
  related_previous_commits: string[];
  related_subsequent_commits: string[];
  analysis_source: string;
}

export interface CommitItem {
  id: string;
  commit_hash: string;
  short_hash: string;
  parent_hashes: string[];
  is_merge: boolean;
  author_name: string;
  author_email: string;
  committed_at: string;
  sequence_index: number;
  subject: string;
  message: string;
  branches: string[];
  tags: string[];
  pr_metadata?: Record<string, unknown> | null;
  files_changed_count: number;
  insertions: number;
  deletions: number;
  category: string;
  is_architecturally_significant: boolean;
  dependency_changes: Array<{ name: string; action: string; source: string }>;
  structural_signals: string[];
  summary?: string | null;
  confidence?: string | null;
}

export interface CommitDetail extends CommitItem {
  diff_summary: string;
  changed_files: ChangedFile[];
  analysis?: CommitAnalysis | null;
}

export interface PaginatedCommits {
  items: CommitItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ArchitectureMilestone {
  id: string;
  commit_hash: string;
  milestone_date: string;
  sequence_order: number;
  title: string;
  milestone_type: string;
  description: string;
  previous_architecture: string;
  new_architecture: string;
  evidence: string[];
  benefits: string[];
  tradeoffs: string[];
  confidence: "high" | "medium" | "low";
  analysis_source: string;
}

export interface ArchitectureComponent {
  id: string;
  component_key: string;
  name: string;
  component_type: string;
  description: string;
  technologies: string[];
  evidence_files: string[];
  change_status: "added" | "modified" | "existing" | "removed";
  position_x: number;
  position_y: number;
}

export interface ArchitectureRelationship {
  id: string;
  source_key: string;
  target_key: string;
  protocol_or_label: string;
  description: string;
  evidence: string[];
}

export interface ArchitectureSnapshot {
  id: string;
  version_label: string;
  version_order: number;
  commit_hash: string;
  snapshot_date: string;
  summary: string;
  components: ArchitectureComponent[];
  relationships: ArchitectureRelationship[];
}

export interface ArchitectureOverview {
  repository_id: string;
  narrative: string;
  milestones_count: number;
  snapshots_count: number;
  latest_snapshot?: ArchitectureSnapshot | null;
}

export interface TimelineData {
  repository_id: string;
  commits: CommitItem[];
  milestones: ArchitectureMilestone[];
  snapshots: ArchitectureSnapshot[];
  authors: string[];
  branches: string[];
  categories: string[];
}

export interface ADR {
  id: string;
  repository_id: string;
  milestone_id?: string | null;
  adr_number: number;
  adr_code: string;
  title: string;
  decision_date: string;
  status: "accepted" | "proposed" | "superseded" | "deprecated";
  context: string;
  decision: string;
  alternatives: string[];
  consequences: string[];
  supporting_commits: string[];
  evidence_quality: string;
  confidence: string;
  is_user_edited: boolean;
  updated_at: string;
}

export interface ChatCitation {
  commit_hash: string;
  file_path?: string | null;
  date?: string | null;
  relevance: string;
}

export interface ChatMessage {
  id: string;
  session_id: string;
  role: "user" | "assistant";
  content: string;
  confidence?: string | null;
  evidence_quality?: string | null;
  citations: ChatCitation[];
  missing_evidence: string[];
  created_at: string;
}

export interface ChatSession {
  id: string;
  repository_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ChatSessionDetail extends ChatSession {
  messages: ChatMessage[];
}

export interface AnalyticsData {
  repository_id: string;
  total_commits: number;
  total_contributors: number;
  branches_count: number;
  tags_count: number;
  files_modified_total: number;
  milestones_count: number;
  dependency_changes_count: number;
  refactoring_count: number;
  total_insertions: number;
  total_deletions: number;
  most_changed_modules: Array<{
    module: string;
    commits_count: number;
    insertions: number;
    deletions: number;
    churn: number;
  }>;
  most_active_contributors: Array<{
    author_name: string;
    author_email: string;
    commits_count: number;
    insertions: number;
    deletions: number;
  }>;
  commit_activity_over_time: Array<{
    period: string;
    commits: number;
    insertions: number;
    deletions: number;
  }>;
  category_breakdown: Array<{ category: string; count: number }>;
  releases: Array<{ tag: string; commit_hash: string; date: string; subject: string }>;
  health_summary: string;
  health_observations: string[];
}

export interface CommitComparison {
  repository_id: string;
  base_commit: CommitItem;
  target_commit: CommitItem;
  commits_between_count: number;
  changed_files: Array<{
    file_path: string;
    module: string;
    change_types: string[];
    insertions: number;
    deletions: number;
  }>;
  added_modules: string[];
  removed_modules: string[];
  dependency_changes: Array<{ name: string; action: string; source: string; commit?: string }>;
  architectural_differences: string[];
  api_and_schema_changes: string[];
  risk_or_impact_notes: string[];
  ai_explanation: string;
  confidence: string;
  analysis_source: string;
}
