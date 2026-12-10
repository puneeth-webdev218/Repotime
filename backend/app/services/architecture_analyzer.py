"""Architectural evolution detection, snapshot topology reconstruction, and ADR generation."""

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.architecture import (
    ArchitectureComponent,
    ArchitectureDecisionRecord,
    ArchitectureMilestone,
    ArchitectureRelationship,
    ArchitectureSnapshot,
)
from app.models.commit import Commit
from app.models.repository import Repository
from app.services.llm_service import LLMCallError, LLMNotConfiguredError, LLMService
from app.utils.prompts import ARCHITECTURE_EVOLUTION_PROMPT

logger = logging.getLogger(__name__)


@dataclass
class ComponentSpec:
    key: str
    name: str
    component_type: str
    description: str
    technologies: Set[str] = field(default_factory=set)
    evidence_files: Set[str] = field(default_factory=set)


@dataclass
class RelationshipSpec:
    source_key: str
    target_key: str
    protocol_or_label: str
    description: str
    evidence: Set[str] = field(default_factory=set)


def _build_cumulative_topology(
    commits_up_to: List[Commit],
) -> Tuple[Dict[str, ComponentSpec], List[RelationshipSpec]]:
    """
    Reconstruct actual system components and relationships strictly from
    cumulative files, dependencies, and structural signals seen up to a point in history.
    """
    all_files: Set[str] = set()
    deleted_files: Set[str] = set()
    all_signals: Set[str] = set()
    added_deps: Set[str] = set()
    service_dirs: Set[str] = set()

    for c in commits_up_to:
        for s in (c.structural_signals_json or []):
            all_signals.add(s)
        for d in (c.dependency_changes_json or []):
            if d.get("action") == "added":
                added_deps.add(str(d.get("name", "")).lower())
        for cf in c.changed_files:
            p = cf.file_path
            if cf.change_type == "deleted":
                deleted_files.add(p)
                all_files.discard(p)
            else:
                all_files.add(p)
                deleted_files.discard(p)
                parts = p.split("/")
                if len(parts) >= 3 and parts[0] in {"services", "microservices", "apps"}:
                    service_dirs.add(parts[1])

    paths_lower = [p.lower() for p in all_files]
    components: Dict[str, ComponentSpec] = {}
    relationships: List[RelationshipSpec] = []

    def matching_files(*keywords: str, limit: int = 5) -> Set[str]:
        matched = set()
        for p in sorted(all_files):
            pl = p.lower()
            if any(k in pl for k in keywords):
                matched.add(p)
                if len(matched) >= limit:
                    break
        return matched

    # 1. Frontend
    fe_files = matching_files("frontend/", ".tsx", ".jsx", ".vue", "package.json", "index.html")
    if fe_files and (
        any(p.endswith((".tsx", ".jsx", ".vue", ".svelte", ".html")) for p in paths_lower)
        or any(d in added_deps for d in ("react", "vue", "next", "vite", "svelte"))
    ):
        techs = {t for t in ("React", "TypeScript", "Vite", "Vue", "Next.js") if t.lower() in added_deps or any(t.lower() in p for p in paths_lower)}
        components["frontend"] = ComponentSpec(
            key="frontend",
            name="Frontend Client",
            component_type="frontend",
            description="Client web application UI detected from frontend templates/components.",
            technologies=techs or {"Web UI"},
            evidence_files=fe_files,
        )

    # 2. API Gateway
    gw_files = matching_files("gateway", "nginx.conf", "traefik", "envoy")
    if gw_files or "api_gateway" in all_signals:
        components["api_gateway"] = ComponentSpec(
            key="api_gateway",
            name="API Gateway",
            component_type="gateway",
            description="Edge routing / reverse proxy / gateway layer.",
            technologies={"Reverse Proxy / Gateway"},
            evidence_files=gw_files or matching_files("proxy", "router"),
        )

    # 3. Core Backend / Monolith or API Server
    be_files = matching_files("backend/", "app/", "server", "main.py", "app.py", "index.js", "main.go", "api/", "routes")
    if be_files or not components:
        techs = set()
        for dep, label in [("fastapi", "FastAPI"), ("flask", "Flask"), ("django", "Django"), ("express", "Express"), ("sqlalchemy", "SQLAlchemy")]:
            if dep in added_deps:
                techs.add(label)
        components["backend"] = ComponentSpec(
            key="backend",
            name="Core Backend Service" if len(service_dirs) <= 1 else "Core API / Orchestrator",
            component_type="backend",
            description="Primary application backend and API layer.",
            technologies=techs or {"Application Server"},
            evidence_files=be_files or set(sorted(all_files)[:5]),
        )

    # 4. Extracted Microservices
    for svc in sorted(service_dirs)[:6]:
        svc_files = matching_files(f"services/{svc}/", f"microservices/{svc}/", f"apps/{svc}/")
        if svc_files:
            key = f"service_{svc.lower().replace('-', '_')}"
            techs = {"gRPC"} if ("grpc_communication" in all_signals or any("grpc" in f.lower() or "proto" in f.lower() for f in svc_files)) else {"Service"}
            components[key] = ComponentSpec(
                key=key,
                name=f"{svc.replace('_', ' ').replace('-', ' ').title()} Service",
                component_type="service",
                description=f"Dedicated service module under `{svc}`.",
                technologies=techs,
                evidence_files=svc_files,
            )

    # 5. Authentication
    auth_files = matching_files("auth", "jwt", "oauth", "security")
    if auth_files and ("authentication_system" in all_signals or len(auth_files) >= 1):
        techs = set()
        if any(d in added_deps for d in ("pyjwt", "python-jose", "jsonwebtoken")) or any("jwt" in f.lower() for f in auth_files):
            techs.add("JWT")
        if any("oauth" in f.lower() for f in auth_files):
            techs.add("OAuth")
        components["auth_service"] = ComponentSpec(
            key="auth_service",
            name="Authentication Module",
            component_type="auth",
            description="Authentication, token issuance, and access control.",
            technologies=techs or {"Auth"},
            evidence_files=auth_files,
        )

    # 6. Database
    db_files = matching_files("database", "models", "alembic", "migrations", "schema", "postgres", "mongo")
    if db_files or "database_layer" in all_signals:
        techs = set()
        for dep, label in [("psycopg", "PostgreSQL"), ("psycopg2", "PostgreSQL"), ("pgvector", "pgvector"), ("pymongo", "MongoDB"), ("mongoose", "MongoDB"), ("sqlalchemy", "SQLAlchemy"), ("prisma", "Prisma")]:
            if dep in added_deps:
                techs.add(label)
        components["database"] = ComponentSpec(
            key="database",
            name="Primary Database",
            component_type="database",
            description="Persistent data store and schema migrations.",
            technologies=techs or {"Database"},
            evidence_files=db_files,
        )

    # 7. Cache
    cache_files = matching_files("redis", "cache")
    if cache_files or "caching_layer" in all_signals:
        components["cache"] = ComponentSpec(
            key="cache",
            name="Redis / Cache Layer",
            component_type="cache",
            description="In-memory caching layer detected via cache files or dependencies.",
            technologies={"Redis"} if ("redis" in added_deps or any("redis" in p for p in paths_lower)) else {"Cache"},
            evidence_files=cache_files,
        )

    # 8. Message Broker / Workers
    mq_files = matching_files("queue", "worker", "celery", "kafka", "rabbitmq", "broker")
    if mq_files or "message_queue" in all_signals:
        components["broker"] = ComponentSpec(
            key="broker",
            name="Message Broker / Workers",
            component_type="broker",
            description="Asynchronous task queue or event streaming broker.",
            technologies={"Queue / Worker"},
            evidence_files=mq_files,
        )

    # 9. Container / Infra
    infra_files = matching_files("dockerfile", "docker-compose", "k8s/", "kubernetes/", ".github/workflows/")
    if infra_files:
        techs = set()
        if any("docker" in f.lower() for f in infra_files):
            techs.add("Docker")
        if any("k8s" in f.lower() or "kubernetes" in f.lower() for f in infra_files):
            techs.add("Kubernetes")
        if any(".github/workflows" in f.lower() for f in infra_files):
            techs.add("GitHub Actions")
        components["infra"] = ComponentSpec(
            key="infra",
            name="Container & CI/CD Infra",
            component_type="infra",
            description="Deployment packaging, orchestration, and automation pipelines.",
            technologies=techs or {"Infrastructure"},
            evidence_files=infra_files,
        )

    # Build directed relationships based on actual detected components
    entry_target = "api_gateway" if "api_gateway" in components else "backend"
    if "frontend" in components and entry_target in components:
        relationships.append(
            RelationshipSpec(
                source_key="frontend",
                target_key=entry_target,
                protocol_or_label="HTTPS / REST",
                description="Frontend client communicates with backend/gateway API.",
                evidence=components["frontend"].evidence_files,
            )
        )

    if "api_gateway" in components and "backend" in components:
        relationships.append(
            RelationshipSpec(
                source_key="api_gateway",
                target_key="backend",
                protocol_or_label="HTTP Proxy",
                description="API gateway routes requests to backend services.",
                evidence=components["api_gateway"].evidence_files,
            )
        )

    if "auth_service" in components and "backend" in components:
        relationships.append(
            RelationshipSpec(
                source_key="backend",
                target_key="auth_service",
                protocol_or_label="Token / Auth Check",
                description="Backend delegates identity verification and token checks.",
                evidence=components["auth_service"].evidence_files,
            )
        )

    service_keys = [k for k in components if k.startswith("service_")]
    proto_files = matching_files(".proto", "grpc")
    inter_svc_proto = "gRPC / Protobuf" if ("grpc_communication" in all_signals or proto_files) else "HTTP / Internal API"
    for sk in service_keys:
        if "backend" in components:
            relationships.append(
                RelationshipSpec(
                    source_key="backend",
                    target_key=sk,
                    protocol_or_label=inter_svc_proto,
                    description=f"Service boundary communication to {components[sk].name}.",
                    evidence=proto_files or components[sk].evidence_files,
                )
            )
        if "database" in components:
            relationships.append(
                RelationshipSpec(
                    source_key=sk,
                    target_key="database",
                    protocol_or_label="Data Access",
                    description=f"{components[sk].name} persistence access.",
                    evidence=components["database"].evidence_files,
                )
            )

    if "backend" in components and "database" in components:
        relationships.append(
            RelationshipSpec(
                source_key="backend",
                target_key="database",
                protocol_or_label="SQL / ORM",
                description="Backend reads and persists state in database.",
                evidence=components["database"].evidence_files,
            )
        )

    if "backend" in components and "cache" in components:
        relationships.append(
            RelationshipSpec(
                source_key="backend",
                target_key="cache",
                protocol_or_label="Cache Read/Write",
                description="Backend uses cache layer to store/fetch hot entries.",
                evidence=components["cache"].evidence_files,
            )
        )

    if "backend" in components and "broker" in components:
        relationships.append(
            RelationshipSpec(
                source_key="backend",
                target_key="broker",
                protocol_or_label="Async Events / Jobs",
                description="Backend dispatches background jobs or events to broker.",
                evidence=components["broker"].evidence_files,
            )
        )

    return components, relationships


def _assign_layout_positions(components: Dict[str, ComponentSpec]) -> Dict[str, Tuple[int, int]]:
    """Assign deterministic, visually clean layered coordinates for React Flow."""
    layer_x = {
        "frontend": 80,
        "gateway": 320,
        "backend": 580,
        "auth": 580,
        "service": 860,
        "cache": 860,
        "broker": 860,
        "database": 1140,
        "infra": 320,
        "external": 1140,
    }
    counters: Dict[int, int] = {}
    coords: Dict[str, Tuple[int, int]] = {}
    for key, comp in components.items():
        x = layer_x.get(comp.component_type, 580)
        row = counters.get(x, 0)
        counters[x] = row + 1
        y = 80 + row * 150
        coords[key] = (x, y)
    return coords


def _detect_candidate_milestones(commits: List[Commit]) -> List[Dict[str, Any]]:
    """
    Identify architectural milestones from commits using multi-signal structural rules.
    Avoids false positives from isolated stray edits.
    """
    if not commits:
        return []

    milestones: List[Dict[str, Any]] = []
    seen_types: Set[str] = set()

    # Initial commit is always Version 1 baseline
    first = commits[0]
    seen_types.add("initial_baseline")
    milestones.append(
        {
            "commit": first,
            "milestone_type": "initial_baseline",
            "title": "Initial Repository Baseline",
            "description": f"Initial project structure established in `{first.short_hash}` ({first.subject}).",
            "previous_architecture": "None (initial commit)",
            "new_architecture": "Initial application structure",
            "evidence": [f"Commit {first.short_hash}: {first.subject}"] + [f"File: {f.file_path}" for f in first.changed_files[:6]],
            "benefits": ["Establishes initial codebase foundation (observed)."],
            "tradeoffs": ["Single initial structure before modular scaling (inferred)."],
            "confidence": "high",
        }
    )

    signal_rules = [
        ("rest_api_layer", "api_layer", "REST API Layer Introduced"),
        ("database_layer", "database_migration", "Database & Persistence Layer"),
        ("authentication_system", "auth_introduction", "Authentication & Security Layer"),
        ("caching_layer", "caching", "Caching Layer Introduced"),
        ("service_decomposition", "microservice_split", "Service Decomposition / Microservice Boundary"),
        ("grpc_communication", "grpc_migration", "gRPC & Service Contract Communication"),
        ("message_queue", "message_queue", "Asynchronous Message Queue / Workers"),
        ("api_gateway", "api_gateway", "API Gateway / Edge Proxy"),
        ("docker_containerization", "containerization", "Docker Containerization"),
        ("kubernetes_orchestration", "kubernetes", "Kubernetes Orchestration"),
        ("cicd_pipeline", "cicd", "CI/CD Automation Pipeline"),
        ("frontend_ui", "frontend_architecture", "Frontend Client Architecture"),
        ("major_refactoring", "module_refactor", "Major Module Refactoring"),
    ]

    for c in commits[1:]:
        signals = set(c.structural_signals_json or [])
        file_count = len(c.changed_files)
        dep_count = len(c.dependency_changes_json or [])

        for signal_key, m_type, default_title in signal_rules:
            if signal_key not in signals:
                continue
            if m_type in seen_types and m_type not in {"module_refactor", "database_migration"}:
                continue

            # Corroboration check: require multiple supporting signals, files, or explicit commit text
            msg_l = c.message.lower()
            has_multi_evidence = file_count >= 2 or dep_count >= 1 or any(
                kw in msg_l for kw in ("add", "introduc", "migrat", "switch", "split", "docker", "grpc", "redis", "jwt", "auth", "api")
            )
            if not has_multi_evidence:
                continue

            seen_types.add(m_type)
            evidence = [f"Commit {c.short_hash} ({c.committed_at.date()}): {c.subject}"]
            evidence.extend(f"File ({cf.change_type}): {cf.file_path}" for cf in c.changed_files[:6])
            for d in (c.dependency_changes_json or [])[:4]:
                evidence.append(f"Dependency {d.get('action')}: {d.get('name')} in {d.get('source')}")

            milestones.append(
                {
                    "commit": c,
                    "milestone_type": m_type,
                    "title": default_title,
                    "description": f"{c.subject} (detected via {', '.join(sorted(signals))}).",
                    "previous_architecture": "Architecture prior to this milestone",
                    "new_architecture": f"Updated architecture incorporating {default_title.lower()}",
                    "evidence": evidence,
                    "benefits": [f"Potential benefit (inferred): introduces {default_title.lower()} capabilities."],
                    "tradeoffs": [f"Potential trade-off (inferred): adds operational or structural complexity around {m_type}."],
                    "confidence": "high" if (file_count >= 2 and dep_count >= 1) else "medium",
                }
            )
            break  # One primary milestone per commit to keep snapshots clean

    return milestones


class ArchitectureAnalyzer:
    """Builds architectural milestones, versioned snapshots, and ADRs from repository history."""

    def __init__(self, llm_service: LLMService) -> None:
        self.llm = llm_service

    async def analyze_architecture(
        self,
        db: Session,
        repository: Repository,
        commits: List[Commit],
    ) -> None:
        # Clear prior generated milestones, snapshots, and non-user-edited ADRs before regenerating
        db.execute(delete(ArchitectureSnapshot).where(ArchitectureSnapshot.repository_id == repository.id))
        db.execute(delete(ArchitectureMilestone).where(ArchitectureMilestone.repository_id == repository.id))
        db.execute(
            delete(ArchitectureDecisionRecord).where(
                ArchitectureDecisionRecord.repository_id == repository.id,
                ArchitectureDecisionRecord.is_user_edited.is_(False),
            )
        )
        db.commit()

        candidates = _detect_candidate_milestones(commits)
        if not candidates:
            repository.architecture_narrative = "No commits found in repository history."
            db.add(repository)
            db.commit()
            return

        llm_milestones_by_hash: Dict[str, Dict[str, Any]] = {}
        narrative = ""
        analysis_source = "evidence_only"

        if self.llm.is_configured:
            try:
                evo_lines = []
                for idx, item in enumerate(candidates[:20], start=1):
                    c: Commit = item["commit"]
                    files_str = ", ".join(cf.file_path for cf in c.changed_files[:10])
                    evo_lines.append(
                        f"{idx}. Commit {c.commit_hash} ({c.committed_at.date()}) | Author: {c.author_name}\n"
                        f"   Message: {c.subject}\n"
                        f"   Signals: {c.structural_signals_json}\n"
                        f"   Deps: {c.dependency_changes_json}\n"
                        f"   Files: {files_str}"
                    )
                prompt = ARCHITECTURE_EVOLUTION_PROMPT.format(evolution_context="\n".join(evo_lines))
                llm_out = await self.llm.generate_json(prompt)
                narrative = str(llm_out.get("narrative_summary") or "")
                for lm in llm_out.get("milestones") or []:
                    ch = str(lm.get("commit_hash") or "").strip()
                    if ch:
                        llm_milestones_by_hash[ch] = lm
                        llm_milestones_by_hash[ch[:7]] = lm
                if llm_milestones_by_hash or narrative:
                    analysis_source = "llm"
            except (LLMNotConfiguredError, LLMCallError) as exc:
                logger.warning("Architecture LLM enrichment failed; using verified structural detection: %s", exc)

        # Build milestones, snapshots, and ADRs in chronological order
        commit_by_id = {c.id: c for c in commits}
        prev_component_keys: Set[str] = set()
        existing_adr_nums = {
            r[0]
            for r in db.execute(
                select(ArchitectureDecisionRecord.adr_number).where(
                    ArchitectureDecisionRecord.repository_id == repository.id
                )
            ).all()
        }
        next_adr_num = max(existing_adr_nums, default=0) + 1

        milestone_titles_for_narrative: List[str] = []

        for order_idx, item in enumerate(candidates, start=1):
            c = item["commit"]
            lm = llm_milestones_by_hash.get(c.commit_hash) or llm_milestones_by_hash.get(c.short_hash)

            title = str(lm.get("title")) if lm and lm.get("title") else item["title"]
            m_type = str(lm.get("milestone_type")) if lm and lm.get("milestone_type") else item["milestone_type"]
            desc = str(lm.get("description")) if lm and lm.get("description") else item["description"]
            prev_arch = str(lm.get("previous_architecture")) if lm and lm.get("previous_architecture") else item["previous_architecture"]
            new_arch = str(lm.get("new_architecture")) if lm and lm.get("new_architecture") else item["new_architecture"]
            evidence = list(lm.get("evidence")) if lm and lm.get("evidence") else item["evidence"]
            benefits = list(lm.get("benefits")) if lm and lm.get("benefits") else item["benefits"]
            tradeoffs = list(lm.get("tradeoffs")) if lm and lm.get("tradeoffs") else item["tradeoffs"]
            conf = str(lm.get("confidence")).lower() if lm and lm.get("confidence") else item["confidence"]
            if conf not in {"high", "medium", "low"}:
                conf = "medium"

            milestone = ArchitectureMilestone(
                repository_id=repository.id,
                commit_id=c.id,
                commit_hash=c.commit_hash,
                milestone_date=c.committed_at,
                sequence_order=order_idx,
                title=title[:290],
                milestone_type=m_type[:75],
                description=desc,
                previous_architecture=prev_arch,
                new_architecture=new_arch,
                evidence_json=evidence,
                benefits_json=benefits,
                tradeoffs_json=tradeoffs,
                confidence=conf,
                analysis_source="llm" if lm else "evidence_only",
            )
            db.add(milestone)
            db.flush()
            milestone_titles_for_narrative.append(f"v{order_idx} ({c.committed_at.date()}): {title}")

            # Snapshot up to this commit
            commits_up_to = [cm for cm in commits if cm.sequence_index <= c.sequence_index]
            comp_map, rel_list = _build_cumulative_topology(commits_up_to)
            coords = _assign_layout_positions(comp_map)

            snapshot = ArchitectureSnapshot(
                repository_id=repository.id,
                commit_id=c.id,
                version_label=f"v{order_idx} - {title[:50]}",
                version_order=order_idx,
                commit_hash=c.commit_hash,
                snapshot_date=c.committed_at,
                summary=desc,
            )
            db.add(snapshot)
            db.flush()

            current_keys = set(comp_map.keys())
            removed_keys = prev_component_keys - current_keys

            for key, comp in comp_map.items():
                status_flag = "added" if (prev_component_keys and key not in prev_component_keys) or not prev_component_keys else "existing"
                if status_flag == "existing" and any(f in {cf.file_path for cf in c.changed_files} for f in comp.evidence_files):
                    status_flag = "modified"
                px, py = coords.get(key, (400, 100))
                db.add(
                    ArchitectureComponent(
                        snapshot_id=snapshot.id,
                        component_key=comp.key,
                        name=comp.name,
                        component_type=comp.component_type,
                        description=comp.description,
                        technologies_json=sorted(comp.technologies),
                        evidence_files_json=sorted(comp.evidence_files),
                        change_status=status_flag,
                        position_x=px,
                        position_y=py,
                    )
                )

            # Record removed components explicitly so UI can highlight removals between snapshots
            for rkey in sorted(removed_keys):
                db.add(
                    ArchitectureComponent(
                        snapshot_id=snapshot.id,
                        component_key=rkey,
                        name=f"{rkey.replace('_', ' ').title()} (Removed)",
                        component_type="external",
                        description="Component present in previous snapshot but no longer detected.",
                        technologies_json=[],
                        evidence_files_json=[],
                        change_status="removed",
                        position_x=1140,
                        position_y=450,
                    )
                )

            for rel in rel_list:
                if rel.source_key in comp_map and rel.target_key in comp_map:
                    db.add(
                        ArchitectureRelationship(
                            snapshot_id=snapshot.id,
                            source_key=rel.source_key,
                            target_key=rel.target_key,
                            protocol_or_label=rel.protocol_or_label,
                            description=rel.description,
                            evidence_json=sorted(rel.evidence),
                        )
                    )

            prev_component_keys = current_keys

            # Create ADR for milestones beyond baseline (or baseline if it has rich stack)
            if order_idx > 1 or len(comp_map) >= 2:
                adr_data = (lm or {}).get("adr") or {}
                adr_title = str(adr_data.get("title") or title)[:290]
                adr_status = str(adr_data.get("status") or "accepted").lower()
                if adr_status not in {"accepted", "proposed", "superseded", "deprecated"}:
                    adr_status = "accepted"
                adr_context = str(
                    adr_data.get("context")
                    or f"Observed in commit {c.short_hash} ({c.committed_at.date()}): {c.subject}. Previous state: {prev_arch}."
                )
                adr_decision = str(adr_data.get("decision") or desc)
                adr_alts = list(
                    adr_data.get("alternatives")
                    or ["Inferred alternative: retain previous architecture without this structural change (not explicitly documented in commit history)."]
                )
                adr_cons = list(
                    adr_data.get("consequences")
                    or (benefits + tradeoffs)
                )
                ev_quality = str(adr_data.get("evidence_quality") or "mixed").lower()
                if ev_quality not in {"documented", "mixed", "inferred"}:
                    ev_quality = "mixed"

                db.add(
                    ArchitectureDecisionRecord(
                        repository_id=repository.id,
                        milestone_id=milestone.id,
                        adr_number=next_adr_num,
                        adr_code=f"ADR-{next_adr_num:03d}",
                        title=adr_title,
                        decision_date=c.committed_at,
                        status=adr_status,
                        context=adr_context,
                        decision=adr_decision,
                        alternatives_json=adr_alts,
                        consequences_json=adr_cons,
                        supporting_commits_json=[c.commit_hash],
                        evidence_quality=ev_quality if analysis_source == "llm" else "documented",
                        confidence=conf,
                        is_user_edited=False,
                    )
                )
                next_adr_num += 1

        if not narrative:
            narrative = (
                f"Detected {len(candidates)} architectural milestone(s) across {len(commits)} commits: "
                + " -> ".join(milestone_titles_for_narrative)
                + "."
            )
        repository.architecture_narrative = narrative
        db.add(repository)
        db.commit()
