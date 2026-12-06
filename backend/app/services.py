import csv
from datetime import date
import hashlib
import io
import json
import math
import re
import statistics
import subprocess
import tempfile
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import APP_DATA_ROOT, EXAMPLE_ROOT, settings
from .models import (
    DatasetRegistry,
    LearningPath,
    MatchReport,
    ResumeProfile,
    ResumeSkill,
    RoleDefinitionDraft,
)
from .neo4j_client import Neo4jError, neo4j


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def count_csv_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as stream:
        return max(sum(1 for _ in stream) - 1, 0)


GRAPH_NODE_SPECS = (
    ({"snapshot_id", "entity_name"}, "SkillDemandSnapshot", "snapshot_id"),
    ({"role_id", "role_name"}, "JobRole", "role_id"),
    ({"record_id", "entity_name"}, "JobPosting", "record_id"),
    ({"skill_id", "entity_name"}, "Skill", "skill_id"),
    ({"certificate_id", "entity_name"}, "Certificate", "certificate_id"),
    ({"course_id", "entity_name"}, "Course", "course_id"),
    ({"major_id", "entity_name"}, "Major", "major_id"),
    ({"standard_id", "entity_name"}, "OccupationStandard", "standard_id"),
    ({"requirement_id", "entity_name"}, "Requirement", "requirement_id"),
    ({"document_id", "entity_name"}, "TrendReport", "document_id"),
    ({"signal_id", "entity_name"}, "TrendSignal", "signal_id"),
    ({"topic_id", "entity_name"}, "TrendTopic", "topic_id"),
)

GRAPH_RELATION_SPECS = {
    "MENTIONS_SKILL": ("JobPosting", "record_id", "Skill", "skill_id"),
    "IS_SUBSKILL_OF": ("Skill", "skill_id", "Skill", "skill_id"),
    "HAS_REQUIREMENT": ("OccupationStandard", "standard_id", "Requirement", "requirement_id"),
    "BELONGS_TO_MAJOR": ("Course", "course_id", "Major", "major_id"),
    "TEACHES_SKILL": ("Course", "course_id", "Skill", "skill_id"),
    "VALIDATES_SKILL": ("Certificate", "certificate_id", "Skill", "skill_id"),
    "HAS_TREND_SIGNAL": ("TrendReport", "document_id", "TrendSignal", "signal_id"),
    "INDICATES_TOPIC": ("TrendReport", "document_id", "TrendTopic", "topic_id"),
    "INDICATES_SKILL_TREND": ("TrendSignal", "signal_id", "Skill", "skill_id"),
    "INSTANCE_OF": ("JobPosting", "record_id", "JobRole", "role_id"),
    "REQUIRES_SKILL": ("JobRole", "role_id", "Skill", "skill_id"),
    "STANDARD_FOR": ("OccupationStandard", "standard_id", "JobRole", "role_id"),
    "MAPS_TO_SKILL": ("Requirement", "requirement_id", "Skill", "skill_id"),
}


def _graph_row_allowed(row: dict[str, str]) -> bool:
    review = str(row.get("review_status_final") or "approved").strip().lower()
    eligible = str(row.get("eligible_for_graph_final") or "true").strip().lower()
    return review in {"approved", "正式", "通过"} and eligible in {"true", "1", "yes", "是"}


def _clean_graph_properties(row: dict[str, str]) -> dict[str, str]:
    return {str(key): str(value) for key, value in row.items() if key and value not in (None, "") and not str(key).startswith("__")}


def _batches(rows: list[dict], size: int = 250):
    for start in range(0, len(rows), size):
        yield rows[start:start + size]


def sync_dataset_to_graph(dataset: DatasetRegistry, path: Path, include_content: bool = True) -> dict:
    """Mirror registry metadata and idempotently upsert supported formal CSV graph assets."""
    neo4j.query(
        "MERGE (d:DatasetAsset {dataset_id:$id}) SET d.name=$name,d.category=$category,d.path=$path," 
        "d.record_count=$records,d.version=$version,d.usage_boundary=$boundary,d.sha256=$sha256,d.updated_at=datetime()",
        {
            "id": dataset.id,
            "name": dataset.name,
            "category": dataset.category,
            "path": dataset.path,
            "records": int(dataset.record_count or 0),
            "version": dataset.version,
            "boundary": dataset.usage_boundary,
            "sha256": dataset.sha256,
        },
    )
    result = {
        "mode": "metadata_only",
        "schema": "",
        "rowsRead": 0,
        "rowsAccepted": 0,
        "nodesMerged": 0,
        "relationsMerged": 0,
        "message": "资产登记信息已同步到 Neo4j",
    }
    if not include_content:
        return result
    if dataset.usage_boundary != "formal":
        result["message"] = "复核数据仅同步资产元数据，不进入正式业务图谱"
        return result
    if path.suffix.lower() != ".csv":
        result["message"] = "当前文件不是 CSV，仅同步资产元数据"
        return result

    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as stream:
        reader = csv.DictReader(stream)
        headers = set(reader.fieldnames or [])
        node_spec = next((item for item in GRAPH_NODE_SPECS if item[0].issubset(headers)), None)
        rows = [row for row in reader]
    result["rowsRead"] = len(rows)
    accepted = [row for row in rows if _graph_row_allowed(row)]
    result["rowsAccepted"] = len(accepted)

    if node_spec:
        _, label, key = node_spec
        prepared = [
            {"key": row.get(key, ""), "props": _clean_graph_properties(row)}
            for row in accepted if row.get(key)
        ]
        for batch in _batches(prepared):
            merged = neo4j.scalar(
                f"UNWIND $rows AS row MERGE (n:{label} {{{key}:row.key}}) "
                "SET n += row.props,n.dataset_id=$dataset_id,n.dataset_version=$version,n.asset_updated_at=datetime() "
                "RETURN count(n)",
                {"rows": batch, "dataset_id": dataset.id, "version": dataset.version},
            )
            result["nodesMerged"] += int(merged or 0)
        result["mode"] = "graph_upsert"
        result["schema"] = label

    relation_groups: dict[str, list[dict]] = defaultdict(list)
    for row in accepted:
        relation_type = str(row.get("relationship_type") or "").strip().upper()
        if relation_type in GRAPH_RELATION_SPECS and row.get("from_id") and row.get("to_id"):
            relation_groups[relation_type].append(
                {
                    "from": row["from_id"],
                    "to": row["to_id"],
                    "edge": row.get("edge_id") or hashlib.sha1(
                        f"{relation_type}|{row['from_id']}|{row['to_id']}".encode("utf-8")
                    ).hexdigest(),
                    "props": _clean_graph_properties(row),
                }
            )
    for relation_type, relation_rows in relation_groups.items():
        from_label, from_key, to_label, to_key = GRAPH_RELATION_SPECS[relation_type]
        for batch in _batches(relation_rows):
            merged = neo4j.scalar(
                f"UNWIND $rows AS row MATCH (a:{from_label} {{{from_key}:row.from}}) "
                f"MATCH (b:{to_label} {{{to_key}:row.to}}) "
                f"MERGE (a)-[rel:{relation_type} {{edge_id:row.edge}}]->(b) "
                "SET rel += row.props,rel.dataset_id=$dataset_id,rel.dataset_version=$version,rel.asset_updated_at=datetime() "
                "RETURN count(rel)",
                {"rows": batch, "dataset_id": dataset.id, "version": dataset.version},
            )
            result["relationsMerged"] += int(merged or 0)
        result["mode"] = "graph_upsert"
        result["schema"] = result["schema"] or "+".join(sorted(relation_groups))

    if {"snapshot_id", "role_id", "skill_id"}.issubset(headers):
        snapshot_rows = [
            {"snapshot": row["snapshot_id"], "role": row["role_id"], "skill": row["skill_id"]}
            for row in accepted if row.get("snapshot_id") and row.get("role_id") and row.get("skill_id")
        ]
        for batch in _batches(snapshot_rows):
            merged = neo4j.scalar(
                "UNWIND $rows AS row MATCH (r:JobRole {role_id:row.role}) "
                "MATCH (snap:SkillDemandSnapshot {snapshot_id:row.snapshot}) MATCH (s:Skill {skill_id:row.skill}) "
                "MERGE (r)-[:HAS_DEMAND_SNAPSHOT]->(snap) MERGE (snap)-[:FOR_SKILL]->(s) RETURN count(snap)",
                {"rows": batch},
            )
            result["relationsMerged"] += int(merged or 0) * 2
        result["mode"] = "graph_upsert"
        result["schema"] = "SkillDemandSnapshot"

    if not node_spec and not relation_groups and "snapshot_id" not in headers:
        result["message"] = "CSV 结构未匹配受支持的图谱资产，仅同步资产元数据"
    else:
        result["message"] = "正式数据已按业务主键幂等合并到 Neo4j"
    return result


def seed_datasets(db: Session) -> None:
    if db.scalar(select(func.count()).select_from(DatasetRegistry)):
        return
    roots = [EXAMPLE_ROOT / "各类所需数据", EXAMPLE_ROOT / "知识图谱"]
    for root in roots:
        for path in root.rglob("*.csv"):
            relative = path.relative_to(EXAMPLE_ROOT)
            usage = "review" if "待复核" in str(relative) else "formal"
            db.add(
                DatasetRegistry(
                    id=f"dataset_{hashlib.sha1(str(relative).encode('utf-8')).hexdigest()[:16]}",
                    name=path.stem,
                    category=path.parent.name,
                    path=str(relative),
                    record_count=count_csv_rows(path),
                    version="20260801-v01" if "知识图谱" in str(relative) else "20260720-v01",
                    usage_boundary=usage,
                    sha256=file_sha256(path),
                )
            )
    db.commit()


def _clean_responsibility(text: str) -> str:
    item = re.sub(r"^(?:岗位职责|工作职责|职位描述|职位介绍)\s*[:：]?\s*", "", text).strip()
    item = re.sub(r"^\s*(?:\d+[.、)）]|[（(]?\d+[）)])\s*", "", item).strip(" ：:，,。；;")
    return item[:180]


def build_new_role_definition(candidate: dict, postings: list[dict], skill_rows: list[dict]) -> tuple[dict, list[dict]]:
    record_ids = {item.get("record_id", "") for item in postings}
    responsibilities: list[str] = []
    seen_responsibilities: set[str] = set()
    for posting in postings:
        text = posting.get("description_clean") or posting.get("description") or ""
        for sentence in re.split(r"[。；;\n]", text):
            cleaned = _clean_responsibility(sentence)
            if len(cleaned) < 8 or not any(word in cleaned for word in ("负责", "参与", "主导", "建设", "设计", "开发", "维护", "推动")):
                continue
            key = re.sub(r"\s+", "", cleaned).lower()
            if key not in seen_responsibilities:
                seen_responsibilities.add(key)
                responsibilities.append(cleaned)
            if len(responsibilities) >= 6:
                break
        if len(responsibilities) >= 6:
            break

    skills: dict[str, dict] = {}
    skill_records: dict[str, set[str]] = defaultdict(set)
    for item in skill_rows:
        record_id = item.get("record_id", "")
        if record_id not in record_ids or str(item.get("eligible_for_graph_final", "true")).lower() != "true":
            continue
        skill_id = item.get("skill_id", "")
        if not skill_id:
            continue
        skill_records[skill_id].add(record_id)
        current = skills.setdefault(
            skill_id,
            {
                "skill_id": skill_id,
                "skill_name": item.get("skill_name", ""),
                "evidence": item.get("evidence_text_final") or item.get("evidence_text") or "",
            },
        )
        if not current["evidence"]:
            current["evidence"] = item.get("evidence_text_final") or item.get("evidence_text") or ""

    total_postings = max(len(record_ids), 1)
    ranked_skills = []
    for skill_id, item in skills.items():
        evidence_count = len(skill_records[skill_id])
        ranked_skills.append(
            {
                **item,
                "evidence_count": evidence_count,
                "posting_penetration": round(evidence_count / total_postings, 4),
            }
        )
    ranked_skills.sort(key=lambda item: (-item["evidence_count"], item["skill_name"]))
    required = [item for item in ranked_skills if item["posting_penetration"] >= 0.25][:6]
    if len(required) < min(3, len(ranked_skills)):
        required = ranked_skills[: min(5, len(ranked_skills))]
    required_ids = {item["skill_id"] for item in required}
    bonus = [item for item in ranked_skills if item["skill_id"] not in required_ids][:5]
    if not bonus and len(required) > 1:
        bonus_count = min(2, max(1, len(required) // 3))
        bonus = required[-bonus_count:]
        required = required[:-bonus_count]

    scenario_counter: Counter[tuple[str, str]] = Counter()
    for posting in postings:
        industry = (posting.get("industry") or "数字化产业").strip()
        category = (posting.get("job_category_canonical") or posting.get("job_category") or candidate.get("job_category", "")).strip()
        scenario_counter[(industry, category)] += 1
    scenarios = [
        {
            "scenario": f"{industry}行业中的{category or candidate.get('job_category', '岗位能力')}应用",
            "evidence_count": count,
        }
        for (industry, category), count in scenario_counter.most_common(4)
    ]

    evidence = [
        {
            "type": "job_posting",
            "recordId": item.get("record_id", ""),
            "source": item.get("source_canonical_final") or item.get("source", ""),
            "url": item.get("source_url", ""),
            "period": item.get("posted_month_canonical") or item.get("posted_date_canonical", ""),
            "excerpt": (item.get("description_clean") or item.get("requirements_clean") or "")[:220],
            "confidence": "source_record",
        }
        for item in postings[:8]
    ]
    definition = {
        "job_category": candidate.get("job_category", ""),
        "first_seen": candidate.get("first_seen_month", ""),
        "latest_seen": candidate.get("latest_seen_month", ""),
        "posting_count": int(candidate.get("posting_count") or len(postings)),
        "source_count": int(candidate.get("source_count") or len({item.get('source') for item in postings})),
        "candidate_reason": candidate.get("candidate_reason", ""),
        "core_responsibilities": responsibilities,
        "required_skills": required,
        "bonus_skills": bonus,
        "application_scenarios": scenarios,
        "definition_status": "human_review_required",
        "evidence_record_count": len(record_ids),
    }
    return definition, evidence


def seed_candidates(db: Session) -> None:
    dynamic = EXAMPLE_ROOT / "各类所需数据" / "03_动态演示"
    new_roles = dynamic / "新兴岗位候选_动态演示.csv"
    changes = dynamic / "既有岗位技能变化候选_动态演示.csv"
    candidate_rows: list[dict] = []
    if new_roles.exists():
        with new_roles.open("r", encoding="utf-8-sig", newline="") as stream:
            candidate_rows = list(csv.DictReader(stream))

    candidate_titles = {item["job_title_canonical"] for item in candidate_rows}
    postings_by_title: dict[str, list[dict]] = defaultdict(list)
    posting_file = EXAMPLE_ROOT / "各类所需数据" / "01_标准化" / "第一类招聘数据_标准化.csv"
    if posting_file.exists():
        with posting_file.open("r", encoding="utf-8-sig", newline="") as stream:
            for posting in csv.DictReader(stream):
                title = posting.get("job_title_canonical", "")
                if title in candidate_titles and str(posting.get("eligible_for_graph", "true")).lower() == "true":
                    postings_by_title[title].append(posting)

    relevant_record_ids = {item.get("record_id", "") for rows in postings_by_title.values() for item in rows}
    skill_rows: list[dict] = []
    skill_file = EXAMPLE_ROOT / "各类所需数据" / "02_归一化" / "岗位技能关系_归一化.csv"
    if skill_file.exists():
        with skill_file.open("r", encoding="utf-8-sig", newline="") as stream:
            skill_rows = [item for item in csv.DictReader(stream) if item.get("record_id", "") in relevant_record_ids]

    existing = {
        (item.role_name, item.candidate_type): item
        for item in db.scalars(select(RoleDefinitionDraft)).all()
    }
    for row in candidate_rows:
        title = row["job_title_canonical"]
        definition, evidence = build_new_role_definition(row, postings_by_title[title], skill_rows)
        draft = existing.get((title, "new_role"))
        if draft:
            if draft.status == "pending":
                draft.definition = {**draft.definition, **definition}
                draft.evidence = evidence or draft.evidence
        else:
            db.add(
                    RoleDefinitionDraft(
                        role_name=title,
                        candidate_type="new_role",
                        definition=definition,
                        evidence=evidence or [{"type": "candidate_file", "period": row["latest_seen_month"]}],
                    )
                )
    grouped: dict[str, list[dict]] = {}
    if changes.exists():
        with changes.open("r", encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                grouped.setdefault(row["job_title_canonical"], []).append(
                    {
                        "skill_id": row["skill_id"],
                        "skill_name": row["skill_name"],
                        "change_type": row["change_type"],
                        "change_pp": float(row["penetration_change_pp"]),
                        "analysis_note": row["analysis_note"],
                    }
                )
    for role_name, items in grouped.items():
        if (role_name, "skill_change") not in existing:
            db.add(
            RoleDefinitionDraft(
                role_name=role_name,
                candidate_type="skill_change",
                definition={"changes": items},
                evidence=[{"type": "evolution", "period": "2025-2026"}],
            )
            )
    db.commit()


def overview(db: Session) -> dict:
    counts = neo4j.query(
        "MATCH (n) WITH count(n) AS nodes "
        "MATCH ()-[r]->() RETURN nodes, count(r) AS relationships"
    )[0]
    labels = neo4j.query(
        "CALL db.labels() YIELD label CALL (label) { WITH label MATCH (n) "
        "WHERE label IN labels(n) RETURN count(n) AS count } RETURN label,count"
    )
    by_label = {item["label"]: item["count"] for item in labels}
    candidates = db.scalar(
        select(func.count()).select_from(RoleDefinitionDraft).where(RoleDefinitionDraft.status == "pending")
    )
    datasets = db.scalar(select(func.count()).select_from(DatasetRegistry))
    reports = db.scalar(select(func.count()).select_from(MatchReport))
    return {
        "jobCount": by_label.get("JobRole", by_label.get("Job", 0)),
        "postingCount": by_label.get("JobPosting", by_label.get("Job", 0)),
        "skillCount": by_label.get("Skill", 0),
        "relationCount": counts["relationships"],
        "nodeCount": counts["nodes"],
        "datasetCount": datasets or 0,
        "pendingReviewCount": candidates or 0,
        "reportCount": reports or 0,
        "updatedAt": "2026-08-05T00:00:00+08:00",
        "governanceVersion": "20260801-v01",
    }


_SEARCH_SEPARATOR_RE = re.compile(r"[\s\u3000\-_·•/|—]+")


def normalize_search_keyword(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value or "").strip().casefold()
    return _SEARCH_SEPARATOR_RE.sub("", normalized)


def _trend_label(change: float | None, samples: int = 0, override: str = "") -> tuple[str, str]:
    """Return a user-facing trend badge and a stable direction key."""
    if override:
        direction = "new" if "新岗位" in override else "up" if "上升" in override else "down" if "下降" in override else "stable"
        return override, direction
    if samples < 2 or change is None:
        return "证据不足", "insufficient"
    if change >= 1.5:
        return "需求量上升", "up"
    if change <= -1.5:
        return "需求量有所下降", "down"
    return "需求稳定", "stable"


def role_trend_map(role_ids: list[str]) -> dict[str, dict[str, str | float | int]]:
    if not role_ids:
        return {}
    rows = neo4j.query(
        "MATCH (r:JobRole) WHERE r.role_id IN $role_ids "
        "OPTIONAL MATCH (r)-[:HAS_DEMAND_SNAPSHOT]->(snap:SkillDemandSnapshot) "
        "WITH r, collect(CASE WHEN toLower(toString(snap.comparison_eligible))='true' "
        "THEN toFloat(snap.penetration_change_pp) ELSE null END) AS changes, "
        "count(CASE WHEN toLower(toString(snap.comparison_eligible))='true' THEN snap END) AS samples "
        "RETURN r.role_id AS roleId,r.trend_label AS override,changes,samples",
        {"role_ids": role_ids},
    )
    result: dict[str, dict[str, str | float | int]] = {}
    for row in rows:
        changes = [float(item) for item in (row.get("changes") or []) if item is not None]
        change = round(sum(changes) / len(changes), 2) if changes else None
        label, direction = _trend_label(change, int(row.get("samples") or 0), str(row.get("override") or ""))
        result[str(row["roleId"])] = {
            "trendLabel": label,
            "trendDirection": direction,
            "trendChangePp": change if change is not None else 0,
            "trendSamples": int(row.get("samples") or 0),
        }
    return result


JOB_TREND_OPTIONS = (
    ("up", "需求量上升"),
    ("down", "需求量有所下降"),
    ("stable", "需求稳定"),
    ("new", "新岗位发现"),
    ("insufficient", "证据不足"),
)
JOB_POSTING_BUCKETS = (
    ("none", "无 JD 证据"),
    ("1_4", "1–4 条"),
    ("5_19", "5–19 条"),
    ("20_99", "20–99 条"),
    ("100_plus", "100 条以上"),
)
JOB_LAST_SEEN_BUCKETS = (
    ("2026", "2026 年"),
    ("2025", "2025 年"),
    ("2024_or_earlier", "2024 年及更早"),
    ("unknown", "时间未知"),
)
JOB_SORT_OPTIONS = (
    ("posting_desc", "招聘证据最多"),
    ("last_seen_desc", "最近活跃优先"),
    ("name_asc", "岗位名称升序"),
    ("trend_change_desc", "趋势变化最大"),
)


def _csv_values(value: str) -> list[str]:
    return list(dict.fromkeys(item.strip() for item in (value or "").split(",") if item.strip()))


def _published_role_clause(alias: str = "r") -> str:
    return (
        f"(NOT EXISTS {{ MATCH ({alias})-[:HAS_VERSION]->(:RoleDefinitionVersion) }} "
        f"OR EXISTS {{ MATCH ({alias})-[:HAS_VERSION]->(pv:RoleDefinitionVersion) WHERE pv.status='published' }})"
    )


def _posting_bucket(value: Any) -> str:
    count = int(value or 0)
    if count <= 0:
        return "none"
    if count <= 4:
        return "1_4"
    if count <= 19:
        return "5_19"
    if count <= 99:
        return "20_99"
    return "100_plus"


def _last_seen_bucket(value: Any) -> str:
    match = re.match(r"^\s*(\d{4})", str(value or ""))
    if not match:
        return "unknown"
    year = int(match.group(1))
    if year >= 2026:
        return "2026"
    if year == 2025:
        return "2025"
    return "2024_or_earlier"


def _last_seen_sort_value(value: Any) -> tuple[int, int, int]:
    parts = [int(item) for item in re.findall(r"\d+", str(value or ""))[:3]]
    if not parts or parts[0] < 1900:
        return (0, 0, 0)
    return tuple((parts + [0, 0])[:3])


def _job_sort_key(item: dict, sort: str) -> tuple:
    role_id = str(item.get("id") or "")
    if sort == "last_seen_desc":
        year, month, day = _last_seen_sort_value(item.get("lastSeen"))
        return (-year, -month, -day, role_id)
    if sort == "name_asc":
        return (unicodedata.normalize("NFKC", str(item.get("name") or "")).casefold(), role_id)
    if sort == "trend_change_desc":
        insufficient = str(item.get("trendDirection") or "insufficient") == "insufficient"
        return (insufficient, -abs(float(item.get("trendChangePp") or 0)), role_id)
    return (-int(item.get("postingCount") or 0), role_id)


def role_related_assets(role_id: str) -> dict[str, list[dict]]:
    """Fetch connected graph assets without multiplying independent paths."""
    queries = {
        "standards": (
            "MATCH (n:OccupationStandard)-[:STANDARD_FOR]->(r:JobRole {role_id:$role_id}) "
            "RETURN n.standard_id AS id,coalesce(n.name,n.standard_name,n.entity_name,n.standard_id) AS name"
        ),
        "certificates": (
            "MATCH (r:JobRole {role_id:$role_id})-[:REQUIRES_SKILL]->(s:Skill)<-[:VALIDATES_SKILL]-(n:Certificate) "
            "RETURN DISTINCT n.certificate_id AS id,coalesce(n.name,n.certificate_name,n.entity_name,n.certificate_id) AS name"
        ),
        "courses": (
            "MATCH (r:JobRole {role_id:$role_id})-[:REQUIRES_SKILL]->(s:Skill)<-[:TEACHES_SKILL]-(n:Course) "
            "RETURN DISTINCT n.course_id AS id,coalesce(n.name,n.course_name,n.entity_name,n.course_id) AS name"
        ),
        "majors": (
            "MATCH (r:JobRole {role_id:$role_id})-[:REQUIRES_SKILL]->(s:Skill)<-[:TEACHES_SKILL]-(c:Course)-[:BELONGS_TO_MAJOR]->(n:Major) "
            "RETURN DISTINCT n.major_id AS id,coalesce(n.name,n.major_name,n.entity_name,n.major_id) AS name"
        ),
    }
    return {name: neo4j.query(statement, {"role_id": role_id}) for name, statement in queries.items()}


def role_extended_graph(role_id: str, visible_skill_ids: set[str]) -> tuple[list[dict], list[dict]]:
    """Build the reviewable, bounded multi-entity neighborhood for one role."""
    node_map: dict[str, dict] = {}
    edge_map: dict[str, dict] = {}

    def add_node(node_id: str, name: str, node_type: str, level: str, value: int = 24) -> None:
        if node_id:
            node_map.setdefault(node_id, {"id": node_id, "name": name or node_id, "type": node_type, "level": level, "value": value})

    def add_edge(edge_id: str, source: str, target: str, relation: str) -> None:
        if source and target:
            edge_map.setdefault(edge_id, {"id": edge_id, "source": source, "target": target, "relation": relation, "weight": 0.5})

    certificate_rows = neo4j.query(
        "MATCH (r:JobRole {role_id:$role_id})-[:REQUIRES_SKILL]->(s:Skill)<-[:VALIDATES_SKILL]-(n:Certificate) "
        "RETURN DISTINCT n.certificate_id AS id,coalesce(n.certificate_name,n.entity_name,n.name,n.certificate_id) AS name,s.skill_id AS skillId LIMIT 10",
        {"role_id": role_id},
    )
    for row in certificate_rows:
        if row.get("skillId") not in visible_skill_ids:
            continue
        add_node(str(row.get("id") or ""), str(row.get("name") or ""), "certificate", "能力证书", 28)
        add_edge(f"cert_{row.get('id')}_{row.get('skillId')}", str(row.get("id") or ""), str(row.get("skillId") or ""), "认证技能")

    course_rows = neo4j.query(
        "MATCH (r:JobRole {role_id:$role_id})-[:REQUIRES_SKILL]->(s:Skill)<-[:TEACHES_SKILL]-(n:Course) "
        "OPTIONAL MATCH (n)-[:BELONGS_TO_MAJOR]->(m:Major) "
        "RETURN DISTINCT n.course_id AS id,coalesce(n.course_name,n.entity_name,n.name,n.course_id) AS name,"
        "s.skill_id AS skillId,m.major_id AS majorId,coalesce(m.major_name,m.entity_name,m.name,m.major_id) AS majorName LIMIT 12",
        {"role_id": role_id},
    )
    for row in course_rows:
        if row.get("skillId") not in visible_skill_ids:
            continue
        course_id = str(row.get("id") or "")
        add_node(course_id, str(row.get("name") or ""), "course", "学习课程", 25)
        add_edge(f"course_{course_id}_{row.get('skillId')}", course_id, str(row.get("skillId") or ""), "教授技能")
        major_id = str(row.get("majorId") or "")
        if major_id:
            add_node(major_id, str(row.get("majorName") or ""), "major", "相关专业", 27)
            add_edge(f"major_{course_id}_{major_id}", course_id, major_id, "归属专业")

    standard_rows = neo4j.query(
        "MATCH (n:OccupationStandard)-[:STANDARD_FOR]->(r:JobRole {role_id:$role_id}) "
        "OPTIONAL MATCH (n)-[:HAS_REQUIREMENT]->(q:Requirement)-[:MAPS_TO_SKILL]->(s:Skill) "
        "RETURN DISTINCT n.standard_id AS id,coalesce(n.occupation_name,n.standard_name,n.entity_name,n.name,n.standard_id) AS name,"
        "q.requirement_id AS requirementId,coalesce(q.requirement_name,q.entity_name,q.name,q.requirement_text,q.requirement_id) AS requirementName,"
        "s.skill_id AS skillId LIMIT 12",
        {"role_id": role_id},
    )
    for row in standard_rows:
        standard_id = str(row.get("id") or "")
        add_node(standard_id, str(row.get("name") or ""), "standard", "职业标准", 34)
        add_edge(f"standard_{standard_id}_{role_id}", standard_id, role_id, "定义岗位")
        requirement_id = str(row.get("requirementId") or "")
        if requirement_id:
            add_node(requirement_id, str(row.get("requirementName") or ""), "requirement", "职业要求", 22)
            add_edge(f"requirement_{standard_id}_{requirement_id}", standard_id, requirement_id, "包含要求")
            skill_id = str(row.get("skillId") or "")
            if skill_id in visible_skill_ids:
                add_edge(f"requirement_skill_{requirement_id}_{skill_id}", requirement_id, skill_id, "映射技能")

    trend_rows = neo4j.query(
        "MATCH (report:TrendReport)-[:HAS_TREND_SIGNAL]->(signal:TrendSignal)-[:INDICATES_SKILL_TREND]->(s:Skill) "
        "WHERE s.skill_id IN $skill_ids OPTIONAL MATCH (report)-[:INDICATES_TOPIC]->(topic:TrendTopic) "
        "RETURN DISTINCT report.document_id AS reportId,coalesce(report.entity_name,report.title_canonical,report.document_id) AS reportName,"
        "signal.signal_id AS signalId,coalesce(signal.entity_name,signal.title_canonical,signal.signal_id) AS signalName,"
        "s.skill_id AS skillId,topic.topic_id AS topicId,coalesce(topic.entity_name,topic.topic_name,topic.topic_id) AS topicName LIMIT 12",
        {"skill_ids": list(visible_skill_ids)},
    )
    for row in trend_rows:
        report_id = str(row.get("reportId") or "")
        signal_id = str(row.get("signalId") or "")
        skill_id = str(row.get("skillId") or "")
        topic_id = str(row.get("topicId") or "")
        add_node(report_id, str(row.get("reportName") or ""), "report", "趋势报告", 27)
        add_node(signal_id, str(row.get("signalName") or ""), "signal", "趋势信号", 24)
        add_edge(f"report_signal_{report_id}_{signal_id}", report_id, signal_id, "包含趋势信号")
        add_edge(f"signal_skill_{signal_id}_{skill_id}", signal_id, skill_id, "指示技能趋势")
        if topic_id:
            add_node(topic_id, str(row.get("topicName") or ""), "topic", "趋势主题", 22)
            add_edge(f"report_topic_{report_id}_{topic_id}", report_id, topic_id, "指示趋势主题")

    return list(node_map.values()), list(edge_map.values())


ENTITY_DEFINITIONS = (
    {"value": "job", "label": "岗位角色", "neo4j": "JobRole"},
    {"value": "posting", "label": "招聘记录", "neo4j": "JobPosting"},
    {"value": "skill", "label": "技能", "neo4j": "Skill"},
    {"value": "certificate", "label": "证书", "neo4j": "Certificate"},
    {"value": "course", "label": "课程", "neo4j": "Course"},
    {"value": "major", "label": "专业", "neo4j": "Major"},
    {"value": "standard", "label": "职业标准", "neo4j": "OccupationStandard"},
    {"value": "requirement", "label": "职业要求", "neo4j": "Requirement"},
    {"value": "report", "label": "趋势报告", "neo4j": "TrendReport"},
    {"value": "signal", "label": "趋势信号", "neo4j": "TrendSignal"},
    {"value": "topic", "label": "趋势主题", "neo4j": "TrendTopic"},
    {"value": "snapshot", "label": "需求快照", "neo4j": "SkillDemandSnapshot"},
)
ENTITY_TYPE_BY_LABEL = {item["neo4j"]: item["value"] for item in ENTITY_DEFINITIONS}
ENTITY_LABEL_BY_TYPE = {item["value"]: item["label"] for item in ENTITY_DEFINITIONS}
DOMAIN_GRAPH_LABELS = [item["neo4j"] for item in ENTITY_DEFINITIONS]


def _entity_id(item: dict) -> str:
    return str(item.get("id") or item.get("elementId") or "")


def _entity_node(row: dict, prefix: str = "") -> dict:
    key = lambda name: f"{prefix}{name[0].upper()}{name[1:]}" if prefix else name
    labels = row.get(key("labels")) or []
    node_type = next((ENTITY_TYPE_BY_LABEL[label] for label in labels if label in ENTITY_TYPE_BY_LABEL), "skill")
    node_id = str(row.get(key("id")) or row.get(key("elementId")) or "")
    return {
        "id": node_id,
        "name": str(row.get(key("name")) or node_id),
        "type": node_type,
        "level": ENTITY_LABEL_BY_TYPE.get(node_type, "图谱实体"),
        "value": 52 if node_type == "job" else 30,
        "properties": {
            "entityType": ENTITY_LABEL_BY_TYPE.get(node_type, "图谱实体"),
            "sourceUrl": row.get(key("sourceUrl")) or "",
            "publishedDate": row.get(key("publishedDate")) or "",
        },
    }


def _entity_graph_data(keyword: str, entity_type: str, limit: int) -> dict:
    selected = next((item for item in ENTITY_DEFINITIONS if item["value"] == entity_type), None)
    neo4j_label = selected["neo4j"] if selected else ""
    # Entity view is intentionally bounded: it should feel comprehensive while
    # keeping a local browser responsive instead of loading the entire graph.
    seed_limit = max(12, min(limit // 2, 80))
    id_expression = (
        "coalesce(n.role_id,n.record_id,n.skill_id,n.certificate_id,n.course_id,n.major_id,n.standard_id,"
        "n.requirement_id,n.document_id,n.signal_id,n.topic_id,n.snapshot_id,elementId(n))"
    )
    name_expression = (
        "coalesce(n.role_name,n.job_title_canonical,n.entity_name,n.certificate_name,n.course_name,n.major_name,"
        "n.occupation_name,n.standard_name,n.requirement_text,n.title_canonical,n.topic_name,n.skill_name,n.snapshot_id,'未命名实体')"
    )
    seeds = neo4j.query(
        f"MATCH (n) WHERE any(label IN labels(n) WHERE label IN $labels) "
        "AND ($entity_label='' OR $entity_label IN labels(n)) "
        f"AND ($keyword='' OR toLower(toString({name_expression})) CONTAINS toLower($keyword)) "
        "AND (NOT 'JobRole' IN labels(n) OR NOT EXISTS { MATCH (n)-[:HAS_VERSION]->(:RoleDefinitionVersion) } "
        "OR EXISTS { MATCH (n)-[:HAS_VERSION]->(pv:RoleDefinitionVersion) WHERE pv.status='published' }) "
        f"RETURN elementId(n) AS elementId,labels(n) AS labels,toString({id_expression}) AS id,"
        f"toString({name_expression}) AS name,n.source_url AS sourceUrl,"
        "coalesce(n.published_date_clean,n.published_date,n.period) AS publishedDate "
        "ORDER BY coalesce(toInteger(n.posting_count),0) DESC,name LIMIT $limit",
        {"labels": DOMAIN_GRAPH_LABELS, "entity_label": neo4j_label, "keyword": keyword.strip(), "limit": seed_limit},
    )
    if not seeds:
        return _empty_graph("entity", {"keyword": keyword, "entityType": entity_type})
    element_ids = [row["elementId"] for row in seeds]
    neighbor_id = id_expression.replace("n.", "m.").replace("elementId(n)", "elementId(m)")
    neighbor_name = name_expression.replace("n.", "m.")
    links = neo4j.query(
        "UNWIND $element_ids AS seed_id MATCH (n) WHERE elementId(n)=seed_id "
        "CALL (n) { MATCH (n)-[r]-(m) WHERE type(r)<>'HAS_VERSION' "
        "AND any(label IN labels(m) WHERE label IN $labels) "
        "AND (NOT 'JobRole' IN labels(m) OR NOT EXISTS { MATCH (m)-[:HAS_VERSION]->(:RoleDefinitionVersion) } "
        "OR EXISTS { MATCH (m)-[:HAS_VERSION]->(pv:RoleDefinitionVersion) WHERE pv.status='published' }) "
        "RETURN r,m LIMIT $per_seed } "
        f"RETURN elementId(n) AS fromElementId,labels(n) AS fromLabels,toString({id_expression}) AS fromId,"
        f"toString({name_expression}) AS fromName,n.source_url AS fromSourceUrl,coalesce(n.published_date_clean,n.published_date,n.period) AS fromPublishedDate,"
        f"elementId(m) AS toElementId,labels(m) AS toLabels,toString({neighbor_id}) AS toId,"
        f"toString({neighbor_name}) AS toName,m.source_url AS toSourceUrl,coalesce(m.published_date_clean,m.published_date,m.period) AS toPublishedDate,"
        "elementId(r) AS edgeId,type(r) AS relation LIMIT $limit",
        {"element_ids": element_ids, "labels": DOMAIN_GRAPH_LABELS, "per_seed": 8, "limit": min(limit, 220)},
    )
    node_map = {_entity_id(row): _entity_node(row) for row in seeds}
    edges = []
    relation_labels = {
        "REQUIRES_SKILL": "岗位要求技能", "VALIDATES_SKILL": "证书认证技能", "TEACHES_SKILL": "课程教授技能",
        "BELONGS_TO_MAJOR": "课程归属专业", "STANDARD_FOR": "职业标准定义岗位", "HAS_REQUIREMENT": "标准包含要求",
        "MAPS_TO_SKILL": "要求映射技能", "INSTANCE_OF": "招聘记录归属岗位", "MENTIONS_SKILL": "招聘记录提及技能",
        "IS_SUBSKILL_OF": "技能层级", "HAS_TREND_SIGNAL": "报告包含信号", "INDICATES_TOPIC": "报告指示主题",
        "INDICATES_SKILL_TREND": "信号指示技能", "HAS_DEMAND_SNAPSHOT": "岗位需求快照", "FOR_SKILL": "快照对应技能",
    }
    for row in links:
        from_node = _entity_node(row, "from")
        to_node = _entity_node(row, "to")
        node_map[from_node["id"]] = from_node
        node_map[to_node["id"]] = to_node
        edges.append({
            "id": str(row.get("edgeId") or f"{from_node['id']}_{to_node['id']}"),
            "source": from_node["id"],
            "target": to_node["id"],
            "relation": relation_labels.get(str(row.get("relation") or ""), str(row.get("relation") or "关联")),
            "weight": 0.5,
        })
    type_counts = Counter(node["type"] for node in node_map.values())
    return {
        "viewMode": "entity",
        "nodes": list(node_map.values()),
        "edges": edges,
        "totalNodes": len(node_map),
        "totalEdges": len(edges),
        "truncated": len(links) >= min(limit, 220),
        "appliedFilters": {"keyword": keyword, "entityType": entity_type},
        "statistics": {
            "roleCount": type_counts.get("job", 0),
            "skillCount": type_counts.get("skill", 0),
            "relationCount": len(edges),
            "typeCounts": dict(type_counts),
        },
    }


def _cypher_normalized_text(expression: str) -> str:
    for separator in (" ", "　", "-", "_", "/", "|", "·", "•", "—"):
        expression = f"replace({expression}, '{separator}', '')"
    return expression


TECH_STACK_DEFINITIONS = (
    {"value": "ai", "label": "人工智能", "tokens": ("人工智能", "机器学习", "深度学习", "大模型", "算法", "自然语言", "计算机视觉", "ai", "nlp")},
    {"value": "big_data", "label": "大数据", "tokens": ("大数据", "数据工程", "数仓", "数据仓库", "数据治理", "数据平台", "etl", "spark", "hadoop", "hive", "flink")},
    {"value": "cloud", "label": "云计算/云原生", "tokens": ("云计算", "云原生", "云平台", "容器", "微服务", "devops", "sre", "kubernetes", "docker")},
    {"value": "software", "label": "软件工程", "tokens": ("软件工程", "软件开发", "前端", "后端", "全栈", "java", "python开发", "架构师")},
    {"value": "security", "label": "网络与数据安全", "tokens": ("网络安全", "数据安全", "信息安全", "安全运维", "渗透测试", "等保", "合规", "风控")},
    {"value": "iot", "label": "物联网/嵌入式", "tokens": ("物联网", "嵌入式", "边缘计算", "传感器", "iot", "stm32", "rtos", "arm")},
    {"value": "chip", "label": "集成电路", "tokens": ("集成电路", "芯片", "半导体", "fpga", "eda", "ic设计")},
    {"value": "xr", "label": "XR/元宇宙", "tokens": ("元宇宙", "虚拟现实", "增强现实", "三维", "xr", "vr", "ar开发", "unity", "unreal")},
    {"value": "blockchain", "label": "区块链", "tokens": ("区块链", "智能合约", "web3", "solidity")},
    {"value": "delivery_test", "label": "产品实施与测试", "tokens": ("产品实施", "软件测试", "测试工程", "项目交付", "解决方案", "产品经理")},
)

SKILL_TIER_DEFINITIONS = (
    {"value": "core", "label": "核心能力"},
    {"value": "advanced", "label": "进阶能力"},
    {"value": "bonus", "label": "加分能力"},
)

SENIORITY_DEFINITIONS = (
    {"value": "entry", "label": "初级岗位"},
    {"value": "intermediate", "label": "中级岗位"},
    {"value": "senior", "label": "高级岗位"},
    {"value": "unclassified", "label": "级别待确认"},
)


def _contains_graph_token(text: str, token: str) -> bool:
    return normalize_search_keyword(token) in normalize_search_keyword(text)


def _graph_skill_tier(item: dict) -> tuple[str, float]:
    penetration = float(item.get("weight") or 0)
    source_factor = min(int(item.get("sourceCount") or 0) / 3, 1)
    evidence_factor = min(int(item.get("evidenceCount") or 0) / 5, 1)
    confidence = {"high": 1.0, "medium": 0.75, "low": 0.5}.get(str(item.get("confidence") or "medium").lower(), 0.7)
    importance = round(0.45 * penetration + 0.2 * source_factor + 0.2 * evidence_factor + 0.15 * confidence, 4)
    tier = "core" if importance >= 0.62 else "advanced" if importance >= 0.4 else "bonus"
    return tier, importance


def _role_tech_stacks(role: dict) -> set[str]:
    skills = role.get("skills") or []
    direct_corpus = " ".join(
        [str(role.get("name") or ""), str(role.get("categories") or "")]
        + [f"{item.get('skillName', '')} {item.get('skillType', '')}" for item in skills]
    )
    matches = {
        definition["value"]
        for definition in TECH_STACK_DEFINITIONS
        if any(_contains_graph_token(direct_corpus, token) for token in definition["tokens"])
    }
    if matches:
        return matches
    family = str(role.get("family") or "")
    return {
        definition["value"]
        for definition in TECH_STACK_DEFINITIONS
        if any(_contains_graph_token(family, token) for token in definition["tokens"])
    }


def _role_seniority(role: dict) -> set[str]:
    name = str(role.get("name") or "")
    levels: set[str] = set()
    if re.search(r"实习|应届|初级|助理", name, re.IGNORECASE):
        levels.add("entry")
    if re.search(r"中级", name, re.IGNORECASE):
        levels.add("intermediate")
    if re.search(r"高级|资深|专家|架构师|负责人|总监", name, re.IGNORECASE):
        levels.add("senior")
    for raw in role.get("experiences") or []:
        text = unicodedata.normalize("NFKC", str(raw or "")).strip()
        if not text or text in {"未知", "不限", "无要求"}:
            continue
        match = re.search(r"(\d+(?:\.\d+)?)\s*(?:[-~至]\s*(\d+(?:\.\d+)?))?\s*年", text)
        if not match:
            continue
        minimum = float(match.group(1))
        if minimum >= 5:
            levels.add("senior")
        elif minimum >= 2:
            levels.add("intermediate")
        else:
            levels.add("entry")
    return levels or {"unclassified"}


def _graph_relationship_rows(role_id: str = "") -> list[dict]:
    rows = neo4j.query(
        "MATCH (r:JobRole)-[rel:REQUIRES_SKILL]->(s:Skill) "
        "WHERE ($role_id='' OR r.role_id=$role_id) AND coalesce(rel.active,true)=true "
        "AND (NOT EXISTS { MATCH (r)-[:HAS_VERSION]->(:RoleDefinitionVersion) } "
        "OR EXISTS { MATCH (r)-[:HAS_VERSION]->(pv:RoleDefinitionVersion) WHERE pv.status='published' }) "
        "OPTIONAL MATCH (j:JobPosting)-[:INSTANCE_OF]->(r) "
        "WITH r,rel,s,collect(DISTINCT coalesce(j.experience_canonical,'')) AS experiences "
        "RETURN r.role_id AS roleId,r.role_name AS roleName,r.role_family AS roleFamily,"
        "r.job_categories AS jobCategories,toInteger(r.posting_count) AS rolePostingCount,experiences,"
        "s.skill_id AS skillId,s.entity_name AS skillName,s.skill_type AS skillType,"
        "toFloat(rel.penetration_rate) AS weight,toInteger(rel.source_count) AS sourceCount,"
        "toInteger(rel.evidence_count) AS evidenceCount,rel.confidence AS confidence "
        "ORDER BY rolePostingCount DESC,weight DESC",
        {"role_id": role_id},
    )
    for row in rows:
        row["tier"], row["importance"] = _graph_skill_tier(row)
    return rows


def _group_graph_roles(rows: list[dict]) -> dict[str, dict]:
    roles: dict[str, dict] = {}
    for row in rows:
        role = roles.setdefault(
            row["roleId"],
            {
                "id": row["roleId"],
                "name": row.get("roleName") or row["roleId"],
                "family": row.get("roleFamily") or "",
                "categories": row.get("jobCategories") or "",
                "postingCount": int(row.get("rolePostingCount") or 0),
                "experiences": set(),
                "skills": [],
            },
        )
        role["experiences"].update(item for item in (row.get("experiences") or []) if item)
        role["skills"].append(row)
    for role in roles.values():
        role["techStacks"] = _role_tech_stacks(role)
        role["seniority"] = _role_seniority(role)
    return roles


def graph_filter_options() -> dict:
    rows = _graph_relationship_rows()
    roles = _group_graph_roles(rows)
    stack_counts = Counter(stack for role in roles.values() for stack in role["techStacks"])
    seniority_counts = Counter(level for role in roles.values() for level in role["seniority"])
    tier_counts = Counter(row["tier"] for row in rows)
    entity_counts = {
        item["neo4j"]: int(neo4j.scalar(f"MATCH (n:{item['neo4j']}) RETURN count(n)") or 0)
        for item in ENTITY_DEFINITIONS
    }
    return {
        "viewModes": [
            {"value": "role", "label": "岗位视图"},
            {"value": "stack", "label": "技术栈视图"},
            {"value": "entity", "label": "全实体视图"},
        ],
        "techStacks": [{**item, "count": stack_counts[item["value"]]} for item in TECH_STACK_DEFINITIONS],
        "skillTiers": [{**item, "count": tier_counts[item["value"]]} for item in SKILL_TIER_DEFINITIONS],
        "seniorityLevels": [{**item, "count": seniority_counts[item["value"]]} for item in SENIORITY_DEFINITIONS],
        "entityTypes": [
            {"value": item["value"], "label": item["label"], "count": entity_counts[item["neo4j"]]}
            for item in ENTITY_DEFINITIONS
        ],
        "method": {
            "techStack": "岗位名称、岗位类别与已审核技能证据的受控词表归类",
            "skillTier": "渗透率、来源数、证据数与置信度加权",
            "seniority": "JD 经验要求与明确职级词归类；未知值不强行推断",
        },
    }


def list_jobs(
    keyword: str = "",
    field: str = "",
    page: int = 1,
    page_size: int = 20,
    fields: str = "",
    skills: str = "",
    trends: str = "",
    posting_bucket: str = "",
    source_counts: str = "",
    last_seen_bucket: str = "",
    sort: str = "posting_desc",
    location: str = "",
) -> dict:
    role_name_normalized = _cypher_normalized_text("toLower(coalesce(r.role_name,''))")
    alias_normalized = _cypher_normalized_text("toLower(coalesce(a,''))")
    filters = [
        "$keyword = '' "
        "OR toLower(coalesce(r.role_name,'')) CONTAINS toLower($keyword) "
        "OR any(a IN coalesce(r.aliases, []) WHERE toLower(a) CONTAINS toLower($keyword)) "
        f"OR ($normalized_keyword <> '' AND ({role_name_normalized} CONTAINS $normalized_keyword "
        f"OR any(a IN coalesce(r.aliases, []) WHERE {alias_normalized} CONTAINS $normalized_keyword)))"
    ]
    field_values = _csv_values(fields)
    legacy_field = (field or "").strip()
    skill_values = _csv_values(skills)
    trend_values = set(_csv_values(trends))
    source_values = [int(item) for item in _csv_values(source_counts) if item.isdigit()]
    location = (location or "").strip()
    if field_values:
        filters.append("coalesce(r.role_family,'') IN $fields")
    elif legacy_field:
        filters.append("toLower(coalesce(r.role_family,'')) CONTAINS toLower($field)")
    if skill_values:
        filters.append(
            "all(skill_id IN $skills WHERE EXISTS { MATCH (r)-[required:REQUIRES_SKILL]->(:Skill {skill_id:skill_id}) "
            "WHERE coalesce(required.active,true)=true })"
        )
    posting_conditions = {
        "none": "coalesce(toInteger(r.posting_count),0)=0",
        "1_4": "coalesce(toInteger(r.posting_count),0) >= 1 AND coalesce(toInteger(r.posting_count),0) <= 4",
        "5_19": "coalesce(toInteger(r.posting_count),0) >= 5 AND coalesce(toInteger(r.posting_count),0) <= 19",
        "20_99": "coalesce(toInteger(r.posting_count),0) >= 20 AND coalesce(toInteger(r.posting_count),0) <= 99",
        "100_plus": "coalesce(toInteger(r.posting_count),0) >= 100",
    }
    if posting_bucket in posting_conditions:
        filters.append(posting_conditions[posting_bucket])
    if source_values:
        filters.append("coalesce(toInteger(r.source_count),0) IN $source_counts")
    if location:
        filters.append(
            "EXISTS { MATCH (j:JobPosting)-[:INSTANCE_OF]->(r) "
            "WHERE trim(coalesce(j.city_canonical,j.city,''))=$location }"
        )
    if last_seen_bucket == "unknown":
        filters.append("NOT toString(coalesce(r.last_seen,'')) =~ '^\\s*[0-9]{4}.*'")
    elif last_seen_bucket in {"2026", "2025"}:
        filters.append("toString(coalesce(r.last_seen,'')) STARTS WITH $last_seen_year")
    elif last_seen_bucket == "2024_or_earlier":
        filters.append(
            "toString(coalesce(r.last_seen,'')) =~ '^\\s*[0-9]{4}.*' "
            "AND toInteger(substring(trim(toString(r.last_seen)),0,4)) <= 2024"
        )
    # Draft/approved custom definitions stay out of the personal portal until published.
    filters.append(_published_role_clause())
    where = " AND ".join(f"({item})" for item in filters)
    keyword = (keyword or "").strip()
    params = {
        "keyword": keyword,
        "normalized_keyword": normalize_search_keyword(keyword),
        "fields": field_values,
        "field": legacy_field,
        "skills": skill_values,
        "source_counts": source_values,
        "location": location,
        "last_seen_year": last_seen_bucket if last_seen_bucket in {"2026", "2025"} else "",
    }
    rows = neo4j.query(
        f"MATCH (r:JobRole) WHERE {where} "
        "OPTIONAL MATCH (r)-[rel:REQUIRES_SKILL]->(s:Skill) WHERE coalesce(rel.active,true)=true "
        "WITH r,rel,s ORDER BY coalesce(toFloat(rel.penetration_rate),0) DESC,s.skill_id "
        "WITH r, [skill IN collect({id:s.skill_id,name:s.entity_name,weight:toFloat(rel.penetration_rate),confidence:rel.confidence}) "
        "WHERE skill.id IS NOT NULL][0..5] AS skills "
        "RETURN r.role_id AS id,r.role_name AS name,r.role_family AS field,r.posting_count AS postingCount,"
        "r.source_count AS sourceCount,r.first_seen AS firstSeen,r.last_seen AS lastSeen,"
        "r.trend_label AS trendLabel,r.trend_direction AS trendDirection,r.is_published AS isPublished,"
        "r.discovery_type AS discoveryType,r.discovery_title AS discoveryTitle,r.published_at AS publishedAt,skills",
        params,
    )
    trends = role_trend_map([str(item["id"]) for item in rows if item.get("id")])
    for item in rows:
        item.update(trends.get(str(item.get("id")), {"trendLabel": "证据不足", "trendDirection": "insufficient", "trendChangePp": 0, "trendSamples": 0}))
    if location:
        markets = job_market_map([str(item["id"]) for item in rows if item.get("id")], location)
        for item in rows:
            item.update(markets.get(str(item.get("id")), {"marketScope": location, "topCities": [], "locationCount": 0, "salaryBuckets": []}))
    if trend_values:
        rows = [item for item in rows if item.get("trendDirection") in trend_values]
    selected_sort = sort if sort in {value for value, _ in JOB_SORT_OPTIONS} else "posting_desc"
    rows.sort(key=lambda item: _job_sort_key(item, selected_sort))
    total = len(rows)
    start = (page - 1) * page_size
    items = rows[start:start + page_size]
    if not location:
        markets = job_market_map([str(item["id"]) for item in items if item.get("id")])
        for item in items:
            item.update(markets.get(str(item.get("id")), {"marketScope": "全国", "topCities": [], "locationCount": 0, "salaryBuckets": []}))
    return {"items": items, "page": page, "pageSize": page_size, "total": total}


def _monthly_salary(value: Any) -> float | None:
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(amount) or amount <= 0:
        return None
    return amount * 1000 if amount < 1000 else amount


def _salary_midpoint(item: dict) -> float | None:
    minimum = _monthly_salary(item.get("minimum"))
    maximum = _monthly_salary(item.get("maximum"))
    if minimum is not None and maximum is not None:
        return (minimum + maximum) / 2
    return minimum if minimum is not None else maximum


def _percentile(values: list[float], ratio: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * ratio
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _salary_buckets(values: list[float]) -> list[dict]:
    definitions = (
        ("10K 以下", lambda value: value < 10_000),
        ("10K–15K", lambda value: 10_000 <= value < 15_000),
        ("15K–20K", lambda value: 15_000 <= value < 20_000),
        ("20K–30K", lambda value: 20_000 <= value < 30_000),
        ("30K 以上", lambda value: value >= 30_000),
    )
    total = len(values)
    return [
        {"label": label, "count": count, "share": count / total if total else 0}
        for label, predicate in definitions
        for count in [sum(1 for value in values if predicate(value))]
    ]


def job_market_map(role_ids: list[str], location: str = "") -> dict[str, dict]:
    if not role_ids:
        return {}
    rows = neo4j.query(
        "MATCH (j:JobPosting)-[:INSTANCE_OF]->(r:JobRole) WHERE r.role_id IN $role_ids "
        "WITH r,trim(coalesce(j.city_canonical,j.city,'')) AS city,j,"
        "coalesce(toFloat(j.salaryMonthlyMin),toFloat(j.salary_monthly_min),toFloat(j.salary_min_monthly),toFloat(j.salary_min)) AS minimum,"
        "coalesce(toFloat(j.salaryMonthlyMax),toFloat(j.salary_monthly_max),toFloat(j.salary_max_monthly),toFloat(j.salary_max)) AS maximum "
        "RETURN r.role_id AS roleId,city,count(j) AS postingCount,collect({minimum:minimum,maximum:maximum}) AS salaries",
        {"role_ids": role_ids},
    )
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        role_id = str(row.get("roleId") or "")
        if role_id:
            grouped[role_id].append(row)
    result: dict[str, dict] = {}
    selected_location = (location or "").strip()
    for role_id in role_ids:
        role_rows = grouped.get(role_id, [])
        all_postings = sum(int(row.get("postingCount") or 0) for row in role_rows)
        city_rows = [row for row in role_rows if str(row.get("city") or "").strip()]
        city_metrics = []
        for row in city_rows:
            city_salaries = [value for item in row.get("salaries") or [] if (value := _salary_midpoint(item)) is not None]
            count = int(row.get("postingCount") or 0)
            city_metrics.append({
                "city": str(row.get("city") or ""),
                "postingCount": count,
                "share": count / all_postings if all_postings else 0,
                "salaryMedian": statistics.median(city_salaries) if city_salaries else None,
                "salaryRangeMin": _percentile(city_salaries, .25),
                "salaryRangeMax": _percentile(city_salaries, .75),
                "salarySampleCount": len(city_salaries),
            })
        city_metrics.sort(key=lambda item: (-item["postingCount"], item["city"]))
        scoped_rows = [row for row in role_rows if not selected_location or row.get("city") == selected_location]
        scoped_salaries = [
            value for row in scoped_rows for item in row.get("salaries") or []
            if (value := _salary_midpoint(item)) is not None
        ]
        scoped_postings = sum(int(row.get("postingCount") or 0) for row in scoped_rows)
        selected_city = next((item for item in city_metrics if item["city"] == selected_location), None)
        result[role_id] = {
            "marketScope": selected_location or "全国",
            "postingCount": scoped_postings if selected_location else all_postings,
            "topCities": [selected_city] if selected_city else city_metrics[:3],
            "cityMetrics": city_metrics,
            "locationCount": 1 if selected_location and selected_city else len(city_metrics),
            "salaryMedian": statistics.median(scoped_salaries) if scoped_salaries else None,
            "salaryRangeMin": _percentile(scoped_salaries, .25),
            "salaryRangeMax": _percentile(scoped_salaries, .75),
            "salarySampleCount": len(scoped_salaries),
            "salaryBuckets": _salary_buckets(scoped_salaries),
        }
    return result


def job_location_options() -> list[dict]:
    rows = neo4j.query(
        f"MATCH (j:JobPosting)-[:INSTANCE_OF]->(r:JobRole) WHERE {_published_role_clause()} "
        "WITH trim(coalesce(j.city_canonical,j.city,'')) AS city,j,r WHERE city <> '' "
        "RETURN city AS value,city AS label,count(j) AS postingCount,count(DISTINCT r) AS roleCount "
        "ORDER BY postingCount DESC,label"
    )
    return rows


def job_filter_options() -> dict:
    published = _published_role_clause()
    fields = neo4j.query(
        f"MATCH (r:JobRole) WHERE {published} AND trim(coalesce(r.role_family,'')) <> '' "
        "RETURN r.role_family AS value,r.role_family AS label,count(r) AS count ORDER BY count DESC,label",
    )
    skills = neo4j.query(
        f"MATCH (r:JobRole)-[rel:REQUIRES_SKILL]->(s:Skill) WHERE {published} "
        "AND coalesce(rel.active,true)=true AND s.skill_id IS NOT NULL "
        "RETURN s.skill_id AS value,s.entity_name AS label,count(DISTINCT r) AS count ORDER BY count DESC,label",
    )
    roles = neo4j.query(
        f"MATCH (r:JobRole) WHERE {published} "
        "RETURN r.role_id AS id,r.posting_count AS postingCount,r.source_count AS sourceCount,r.last_seen AS lastSeen"
    )
    trends = role_trend_map([str(item["id"]) for item in roles if item.get("id")])
    trend_counts = Counter(
        str(trends.get(str(item.get("id")), {}).get("trendDirection") or "insufficient") for item in roles
    )
    posting_counts = Counter(_posting_bucket(item.get("postingCount")) for item in roles)
    source_count_values = Counter(int(item.get("sourceCount") or 0) for item in roles)
    last_seen_counts = Counter(_last_seen_bucket(item.get("lastSeen")) for item in roles)
    total = len(roles)
    option = lambda value, label, count: {"value": value, "label": label, "count": int(count)}
    return {
        "fields": [option(item["value"], item["label"], item.get("count") or 0) for item in fields],
        "skills": [option(item["value"], item["label"], item.get("count") or 0) for item in skills],
        "trends": [option(value, label, trend_counts[value]) for value, label in JOB_TREND_OPTIONS],
        "postingBuckets": [option(value, label, posting_counts[value]) for value, label in JOB_POSTING_BUCKETS],
        "sourceCounts": [option(str(value), "无来源" if value == 0 else f"{value} 个来源", count) for value, count in sorted(source_count_values.items())],
        "lastSeenBuckets": [option(value, label, last_seen_counts[value]) for value, label in JOB_LAST_SEEN_BUCKETS],
        "sorts": [option(value, label, total) for value, label in JOB_SORT_OPTIONS],
    }


def job_detail(role_id: str, location: str = "") -> dict | None:
    rows = neo4j.query(
        "MATCH (r:JobRole {role_id:$role_id}) "
        "WHERE NOT EXISTS { MATCH (r)-[:HAS_VERSION]->(:RoleDefinitionVersion) } "
        "OR EXISTS { MATCH (r)-[:HAS_VERSION]->(pv:RoleDefinitionVersion) WHERE pv.status='published' } "
        "OPTIONAL MATCH (r)-[rel:REQUIRES_SKILL]->(s:Skill) "
        "WITH r, [skill IN collect({id:s.skill_id,name:s.entity_name,weight:toFloat(rel.penetration_rate),"
        "sourceCount:toInteger(rel.source_count),evidenceCount:toInteger(rel.evidence_count),"
        "confidence:rel.confidence,evidence:rel.evidence_text_final,urls:rel.evidence_urls}) "
        "WHERE skill.id IS NOT NULL] AS skills "
        "OPTIONAL MATCH (j:JobPosting)-[:INSTANCE_OF]->(r) "
        "WHERE $location='' OR trim(coalesce(j.city_canonical,j.city,''))=$location "
        "WITH r,skills,[posting IN collect({id:j.record_id,title:j.job_title_canonical,company:j.company_name,"
        "source:j.source_canonical,url:j.source_url,city:j.city_canonical}) WHERE posting.id IS NOT NULL][0..8] AS postings "
        "RETURN r.role_id AS id,r.role_name AS name,r.role_family AS field,r.job_categories AS categories,"
        "r.industries AS industries,r.first_seen AS firstSeen,r.last_seen AS lastSeen,"
        "r.posting_count AS postingCount,r.source_count AS sourceCount,r.aliases AS aliases,"
        "r.trend_label AS trendLabel,r.trend_direction AS trendDirection,r.is_published AS isPublished,"
        "r.discovery_type AS discoveryType,r.discovery_title AS discoveryTitle,r.published_at AS publishedAt,skills,postings",
        {"role_id": role_id, "location": (location or "").strip()},
    )
    if not rows:
        return None
    item = rows[0]
    item["skills"] = sorted(item["skills"], key=lambda skill: skill.get("weight") or 0, reverse=True)
    item.update(role_trend_map([role_id]).get(role_id, {"trendLabel": "证据不足", "trendDirection": "insufficient", "trendChangePp": 0, "trendSamples": 0}))
    item["assets"] = role_related_assets(role_id)
    item.update(job_market_map([role_id], location).get(role_id, {"marketScope": location or "全国", "topCities": [], "cityMetrics": [], "locationCount": 0, "salaryBuckets": []}))
    return item


def job_changes(role_id: str) -> dict:
    rows = neo4j.query(
        "MATCH (r:JobRole {role_id:$role_id})-[:HAS_DEMAND_SNAPSHOT]->(snap:SkillDemandSnapshot)-[:FOR_SKILL]->(s:Skill) "
        "WHERE toLower(toString(snap.comparison_eligible))='true' "
        "RETURN s.skill_id AS skillId,s.entity_name AS skill,snap.period AS period,"
        "toFloat(snap.penetration_rate) AS penetrationRate,toFloat(snap.penetration_change_pp) AS changePp,"
        "snap.change_type AS changeType,toInteger(snap.posting_count) AS sampleSize,"
        "snap.partial_period_warning AS partialWarning ORDER BY period DESC,abs(changePp) DESC LIMIT 100",
        {"role_id": role_id},
    )
    return {
        "items": rows,
        "method": "penetration_rate",
        "warning": "变化按技能渗透率计算；样本不足或周期不完整时不输出确定性结论。",
    }


def graph_node_detail(node_id: str) -> dict | None:
    role = job_detail(node_id)
    if role:
        return {"id": node_id, "type": "job", "properties": role}
    rows = neo4j.query(
        "MATCH (n) WHERE any(label IN labels(n) WHERE label IN $labels) AND "
        "toString(coalesce(n.role_id,n.record_id,n.skill_id,n.certificate_id,n.course_id,n.major_id,n.standard_id,"
        "n.requirement_id,n.document_id,n.signal_id,n.topic_id,n.snapshot_id,elementId(n)))=$id "
        "OPTIONAL MATCH (n)-[rel]-(neighbor) WHERE type(rel)<>'HAS_VERSION' "
        "WITH n,[item IN collect({id:coalesce(neighbor.role_id,neighbor.record_id,neighbor.skill_id,neighbor.certificate_id,"
        "neighbor.course_id,neighbor.major_id,neighbor.standard_id,neighbor.requirement_id,neighbor.document_id,neighbor.signal_id,"
        "neighbor.topic_id,neighbor.snapshot_id),name:coalesce(neighbor.role_name,neighbor.job_title_canonical,neighbor.entity_name,"
        "neighbor.title_canonical,neighbor.topic_name),relation:type(rel)}) WHERE item.id IS NOT NULL][0..20] AS neighbors "
        "RETURN labels(n) AS labels,properties(n) AS properties,neighbors",
        {"id": node_id, "labels": DOMAIN_GRAPH_LABELS},
    )
    if not rows:
        return None
    label = next((item for item in rows[0]["labels"] if item in ENTITY_TYPE_BY_LABEL), "Skill")
    properties = {**(rows[0].get("properties") or {}), "neighbors": rows[0].get("neighbors") or []}
    return {"id": node_id, "type": ENTITY_TYPE_BY_LABEL.get(label, "skill"), "properties": properties}


def graph_neighbors(node_id: str, limit: int = 80) -> dict:
    role = job_detail(node_id)
    if role:
        return graph_data(role_id=node_id, limit=limit)
    rows = neo4j.query(
        "MATCH (s:Skill {skill_id:$id})<-[rel:REQUIRES_SKILL]-(r:JobRole) "
        "RETURN s.skill_id AS skillId,s.entity_name AS skillName,r.role_id AS roleId,r.role_name AS roleName,"
        "toFloat(rel.penetration_rate) AS weight ORDER BY weight DESC LIMIT $limit",
        {"id": node_id, "limit": limit},
    )
    nodes = [{"id": node_id, "name": rows[0]["skillName"], "type": "skill", "level": "技能", "value": 100}] if rows else []
    edges = []
    for index, row in enumerate(rows):
        nodes.append({"id": row["roleId"], "name": row["roleName"], "type": "job", "level": "岗位", "value": max((row.get("weight") or 0) * 100, 12)})
        edges.append({"id": f"neighbor_{index}", "source": row["roleId"], "target": node_id, "relation": "能力要求", "weight": row.get("weight") or 0})
    return {"nodes": nodes, "edges": edges, "totalNodes": len(nodes), "totalEdges": len(edges), "truncated": len(rows) == limit}


def _empty_graph(view_mode: str, applied_filters: dict, statistics: dict | None = None) -> dict:
    return {
        "viewMode": view_mode,
        "nodes": [],
        "edges": [],
        "totalNodes": 0,
        "totalEdges": 0,
        "truncated": False,
        "appliedFilters": applied_filters,
        "statistics": statistics or {"roleCount": 0, "skillCount": 0, "relationCount": 0},
    }


def _role_graph_data(keyword: str, role_id: str, skill_tier: str, limit: int) -> dict:
    center = role_id
    if not center:
        row = neo4j.query(
            "MATCH (r:JobRole) WHERE $keyword='' OR toLower(r.role_name) CONTAINS toLower($keyword) "
            "RETURN r.role_id AS id ORDER BY coalesce(toInteger(r.posting_count), 0) DESC LIMIT 1",
            {"keyword": keyword},
        )
        center = row[0]["id"] if row else ""
    applied = {"roleId": center, "keyword": keyword, "skillTier": skill_tier}
    if not center:
        return _empty_graph("role", applied)
    rows = _graph_relationship_rows(center)
    if not rows:
        return _empty_graph("role", applied)
    role = _group_graph_roles(rows)[center]
    normalized_keyword = normalize_search_keyword(keyword)
    role_matches_keyword = normalized_keyword and normalized_keyword in normalize_search_keyword(role["name"])
    filtered = [
        row
        for row in rows
        if (not skill_tier or row["tier"] == skill_tier)
        and (
            not normalized_keyword
            or role_matches_keyword
            or normalized_keyword in normalize_search_keyword(f"{row.get('skillName', '')} {row.get('skillType', '')}")
        )
    ]
    filtered.sort(key=lambda item: (-item["importance"], -(item.get("weight") or 0), item.get("skillName") or ""))
    selected_rows = filtered[:limit]
    tier_labels = {item["value"]: item["label"] for item in SKILL_TIER_DEFINITIONS}
    stack_labels = {item["value"]: item["label"] for item in TECH_STACK_DEFINITIONS}
    seniority_labels = {item["value"]: item["label"] for item in SENIORITY_DEFINITIONS}
    nodes = [
        {
            "id": center,
            "name": role["name"],
            "type": "job",
            "level": "岗位",
            "value": 100,
            "properties": {
                "roleFamily": role["family"],
                "techStacks": [stack_labels[item] for item in sorted(role["techStacks"])],
                "seniority": [seniority_labels[item] for item in sorted(role["seniority"])],
                "postingCount": role["postingCount"],
            },
        }
    ]
    edges = []
    for index, row in enumerate(selected_rows):
        weight = float(row.get("weight") or 0)
        nodes.append(
            {
                "id": row["skillId"],
                "name": row["skillName"],
                "type": "skill",
                "level": tier_labels[row["tier"]],
                "value": max(row["importance"] * 100, 12),
                "properties": {
                    "skillType": row.get("skillType") or "",
                    "confidence": row.get("confidence") or "",
                    "tier": row["tier"],
                    "importance": row["importance"],
                    "sourceCount": int(row.get("sourceCount") or 0),
                    "evidenceCount": int(row.get("evidenceCount") or 0),
                },
            }
        )
        edges.append(
            {
                "id": f"edge_{center}_{row['skillId']}",
                "source": center,
                "target": row["skillId"],
                "relation": tier_labels[row["tier"]],
                "weight": weight,
                "tier": row["tier"],
            }
        )
    visible_skill_ids = {str(row["skillId"]) for row in selected_rows}
    extended_nodes, extended_edges = role_extended_graph(center, visible_skill_ids)
    existing_node_ids = {node["id"] for node in nodes}
    nodes.extend(node for node in extended_nodes if node["id"] not in existing_node_ids)
    existing_edge_ids = {edge["id"] for edge in edges}
    edges.extend(edge for edge in extended_edges if edge["id"] not in existing_edge_ids)
    type_counts = Counter(node["type"] for node in nodes)
    return {
        "viewMode": "role",
        "nodes": nodes,
        "edges": edges,
        "totalNodes": len(nodes),
        "totalEdges": len(edges),
        "truncated": len(filtered) > limit,
        "appliedFilters": applied,
        "statistics": {
            "roleCount": 1,
            "skillCount": len({row["skillId"] for row in filtered}),
            "relationCount": len(edges),
            "typeCounts": dict(type_counts),
        },
    }


def _stack_graph_data(keyword: str, tech_stack: str, skill_tier: str, seniority: str, limit: int) -> dict:
    applied = {
        "techStack": tech_stack,
        "skillTier": skill_tier,
        "seniority": seniority,
        "keyword": keyword,
    }
    if tech_stack not in {item["value"] for item in TECH_STACK_DEFINITIONS}:
        return _empty_graph("stack", applied)
    rows = _graph_relationship_rows()
    roles = _group_graph_roles(rows)
    normalized_keyword = normalize_search_keyword(keyword)
    eligible_roles = []
    for role in roles.values():
        if tech_stack not in role["techStacks"]:
            continue
        if seniority and seniority not in role["seniority"]:
            continue
        filtered_skills = [item for item in role["skills"] if not skill_tier or item["tier"] == skill_tier]
        if normalized_keyword:
            role_match = normalized_keyword in normalize_search_keyword(f"{role['name']} {role['family']} {role['categories']}")
            if not role_match:
                filtered_skills = [
                    item
                    for item in filtered_skills
                    if normalized_keyword in normalize_search_keyword(f"{item.get('skillName', '')} {item.get('skillType', '')}")
                ]
        if not filtered_skills:
            continue
        filtered_skills.sort(key=lambda item: (-item["importance"], -(item.get("weight") or 0), item.get("skillName") or ""))
        eligible_roles.append({**role, "filteredSkills": filtered_skills})
    eligible_roles.sort(key=lambda item: (-item["postingCount"], item["name"]))
    all_filtered_rows = [item for role in eligible_roles for item in role["filteredSkills"]]
    if not all_filtered_rows:
        return _empty_graph("stack", applied)

    selected_rows: list[dict] = []
    role_index = 0
    while len(selected_rows) < limit:
        added = False
        for role in eligible_roles:
            if role_index < len(role["filteredSkills"]):
                selected_rows.append(role["filteredSkills"][role_index])
                added = True
                if len(selected_rows) == limit:
                    break
        if not added:
            break
        role_index += 1

    tier_labels = {item["value"]: item["label"] for item in SKILL_TIER_DEFINITIONS}
    stack_labels = {item["value"]: item["label"] for item in TECH_STACK_DEFINITIONS}
    seniority_labels = {item["value"]: item["label"] for item in SENIORITY_DEFINITIONS}
    role_lookup = {role["id"]: role for role in eligible_roles}
    node_map: dict[str, dict] = {}
    edges = []
    tier_priority = {"bonus": 1, "advanced": 2, "core": 3}
    for row in selected_rows:
        role = role_lookup[row["roleId"]]
        node_map.setdefault(
            role["id"],
            {
                "id": role["id"],
                "name": role["name"],
                "type": "job",
                "level": "/".join(seniority_labels[item].replace("岗位", "") for item in sorted(role["seniority"])),
                "value": max(min(math.log10(role["postingCount"] + 1) * 24, 80), 34),
                "properties": {
                    "roleFamily": role["family"],
                    "techStacks": [stack_labels[item] for item in sorted(role["techStacks"])],
                    "seniority": [seniority_labels[item] for item in sorted(role["seniority"])],
                    "postingCount": role["postingCount"],
                },
            },
        )
        skill_node = node_map.get(row["skillId"])
        if not skill_node or tier_priority[row["tier"]] > tier_priority.get(str(skill_node.get("properties", {}).get("tier")), 0):
            node_map[row["skillId"]] = {
                "id": row["skillId"],
                "name": row["skillName"],
                "type": "skill",
                "level": tier_labels[row["tier"]],
                "value": max(row["importance"] * 100, 12),
                "properties": {
                    "skillType": row.get("skillType") or "",
                    "tier": row["tier"],
                    "importance": row["importance"],
                    "sourceCount": int(row.get("sourceCount") or 0),
                    "evidenceCount": int(row.get("evidenceCount") or 0),
                },
            }
        edges.append(
            {
                "id": f"edge_{row['roleId']}_{row['skillId']}",
                "source": row["roleId"],
                "target": row["skillId"],
                "relation": tier_labels[row["tier"]],
                "weight": float(row.get("weight") or 0),
                "tier": row["tier"],
            }
        )
    all_skill_ids = {item["skillId"] for item in all_filtered_rows}
    return {
        "viewMode": "stack",
        "nodes": list(node_map.values()),
        "edges": edges,
        "totalNodes": len(node_map),
        "totalEdges": len(edges),
        "truncated": len(all_filtered_rows) > limit,
        "appliedFilters": applied,
        "statistics": {
            "roleCount": len(eligible_roles),
            "skillCount": len(all_skill_ids),
            "relationCount": len(all_filtered_rows),
        },
    }


def graph_data(
    keyword: str = "",
    role_id: str = "",
    limit: int = 80,
    view_mode: str = "role",
    tech_stack: str = "",
    skill_tier: str = "",
    seniority: str = "",
    entity_type: str = "",
) -> dict:
    if view_mode == "entity":
        return _entity_graph_data(keyword, entity_type, limit)
    if view_mode == "stack":
        return _stack_graph_data(keyword, tech_stack, skill_tier, seniority, limit)
    return _role_graph_data(keyword, role_id, skill_tier, limit)


def _trend_periods(periods: set[str], granularity: str) -> list[str]:
    """Return a complete display axis without inventing periods outside the observed range."""
    normalized = sorted({str(period).strip() for period in periods if period is not None and str(period).strip()})
    if not normalized:
        return []
    if granularity == "year" and all(re.fullmatch(r"\d{4}", period) for period in normalized):
        first, last = int(normalized[0]), int(normalized[-1])
        return [str(year) for year in range(first, last + 1)]
    if granularity == "month" and all(re.fullmatch(r"\d{4}-\d{2}", period) for period in normalized):
        first_year, first_month = map(int, normalized[0].split("-"))
        last_year, last_month = map(int, normalized[-1].split("-"))
        cursor = date(first_year, first_month, 1)
        end = date(last_year, last_month, 1)
        result = []
        while cursor <= end:
            result.append(cursor.strftime("%Y-%m"))
            cursor = date(cursor.year + 1, 1, 1) if cursor.month == 12 else date(cursor.year, cursor.month + 1, 1)
        return result
    return normalized


def _complete_trend_points(points: list[dict], periods: list[str]) -> tuple[list[dict], int]:
    observed = {
        str(point["period"]): {
            "value": float(point.get("value") or 0),
            "sampleSize": int(point.get("sampleSize") or 0),
        }
        for point in points
        if point.get("period") is not None
    }
    if not observed:
        return [], 0
    positions = {period: index for index, period in enumerate(periods)}
    observed_indexes = sorted(positions[period] for period in observed if period in positions)
    completed = []
    estimated_count = 0
    for index, period in enumerate(periods):
        if period in observed:
            completed.append({"period": period, **observed[period], "estimated": False})
            continue
        before = next((item for item in reversed(observed_indexes) if item < index), None)
        after = next((item for item in observed_indexes if item > index), None)
        if before is not None and after is not None:
            before_period = periods[before]
            after_period = periods[after]
            ratio = (index - before) / (after - before)
            value = observed[before_period]["value"] + (observed[after_period]["value"] - observed[before_period]["value"]) * ratio
        else:
            edge = before if before is not None else after
            if edge is None:
                continue
            value = observed[periods[edge]]["value"]
        completed.append({"period": period, "value": round(value, 2), "sampleSize": 0, "estimated": True})
        estimated_count += 1
    return completed, estimated_count


def evolution_trends(role_id: str, granularity: str = "year") -> dict:
    rows = neo4j.query(
        "MATCH (r:JobRole {role_id:$role_id})-[:HAS_DEMAND_SNAPSHOT]->(snap:SkillDemandSnapshot)-[:FOR_SKILL]->(s:Skill) "
        "WHERE snap.granularity=$granularity "
        "RETURN s.skill_id AS skillId,s.entity_name AS skill,snap.period AS period,"
        "toFloat(snap.penetration_rate) AS value,toInteger(snap.posting_count) AS sampleSize,"
        "toFloat(snap.penetration_change_pp) AS change, snap.change_type AS changeType,"
        "snap.comparison_eligible AS comparisonEligible,snap.partial_period_warning AS partialWarning "
        "ORDER BY period",
        {"role_id": role_id, "granularity": granularity},
    )
    totals: dict[str, float] = {}
    all_periods = {str(row.get("period")) for row in rows if row.get("period") is not None}
    for row in rows:
        skill = str(row.get("skill") or "").strip()
        if skill:
            totals[skill] = totals.get(skill, 0) + (row.get("value") or 0)
    ranked_skills = [
        name
        for name, _ in sorted(totals.items(), key=lambda item: (-item[1], item[0]))[:12]
    ]
    selected_skills = set(ranked_skills)
    series: dict[str, list] = {skill: [] for skill in ranked_skills}
    events = []
    for row in rows:
        if row["skill"] in selected_skills:
            series[row["skill"]].append({
                "period": row["period"],
                "value": round((row.get("value") or 0) * 100, 2),
                "sampleSize": row.get("sampleSize") or 0,
            })
        if str(row.get("comparisonEligible", "")).lower() == "true" and abs(row.get("change") or 0) >= 5:
            events.append(row)
    display_periods = _trend_periods(all_periods, granularity)
    completed_series = []
    estimated_points = 0
    for skill in ranked_skills:
        points, estimated_count = _complete_trend_points(series[skill], display_periods)
        completed_series.append({"skill": skill, "points": points})
        estimated_points += estimated_count
    return {
        "series": completed_series,
        "events": sorted(events, key=lambda item: abs(item.get("change") or 0), reverse=True)[:20],
        "seriesLimit": 12,
        "availableSeries": len(totals),
        "availablePeriods": len(display_periods),
        "estimatedPointCount": estimated_points,
        "continuityNote": "缺失周期按相邻快照连续补全，边界按最近快照延续。" if estimated_points else "所有展示周期均有真实快照。",
        "warning": "2026 年为不完整年度，跨年比较采用渗透率并显示样本量。",
    }


def compare_evolution(role_id: str, from_period: str, to_period: str, granularity: str = "year") -> dict:
    trend = evolution_trends(role_id, granularity)
    items = []
    for series in trend["series"]:
        points = {point["period"]: point for point in series["points"]}
        before = points.get(from_period)
        after = points.get(to_period)
        if not before or not after:
            continue
        evidence_enough = min(before["sampleSize"], after["sampleSize"]) >= 5
        items.append(
            {
                "skill": series["skill"],
                "from": before,
                "to": after,
                "changePp": round(after["value"] - before["value"], 2),
                "conclusion": "increased" if evidence_enough and after["value"] > before["value"] else "decreased" if evidence_enough and after["value"] < before["value"] else "insufficient_evidence",
            }
        )
    return {"from": from_period, "to": to_period, "granularity": granularity, "items": sorted(items, key=lambda item: abs(item["changePp"]), reverse=True), "warning": trend["warning"]}


@lru_cache(maxsize=1)
def skill_lexicon() -> list[dict]:
    rows = neo4j.query(
        "MATCH (s:Skill) RETURN s.skill_id AS id,s.entity_name AS name,s.aliases_canonical AS aliases"
    )
    items = []
    for row in rows:
        names = [row["name"]]
        if row.get("aliases"):
            names.extend(part.strip() for part in str(row["aliases"]).split(";") if part.strip())
        items.append({"id": row["id"], "name": row["name"], "aliases": sorted(set(names), key=len, reverse=True)})
    return sorted(items, key=lambda item: max(map(len, item["aliases"])), reverse=True)


@lru_cache(maxsize=16384)
def _is_ascii_alias(alias: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_+#.\-/ ]+", alias))


def _ascii_fold(value: str) -> str:
    return value.casefold().replace("0", "o")


def _alias_span(text: str, alias: str) -> tuple[int, int] | None:
    if not _is_ascii_alias(alias):
        start = text.casefold().find(alias.casefold())
        return (start, start + len(alias)) if start >= 0 else None
    folded_text = _ascii_fold(text)
    folded_alias = _ascii_fold(alias)
    start = folded_text.find(folded_alias)
    while start >= 0:
        end = start + len(folded_alias)
        before_ok = start == 0 or not folded_text[start - 1].isalnum()
        after_ok = end == len(folded_text) or not folded_text[end].isalnum()
        if before_ok and after_ok:
            return start, end
        start = folded_text.find(folded_alias, start + 1)
    return None


def _find_alias(text: str, aliases: list[str]) -> str | None:
    for alias in aliases:
        if len(alias.strip()) < 2:
            continue
        if _alias_span(text, alias):
            return alias
    return None


def extract_skills(text: str) -> list[dict]:
    found: list[dict] = []
    occupied: set[str] = set()
    sentences = [part.strip() for part in re.split(r"[\n。；;]", text) if part.strip()]
    for item in skill_lexicon():
        matched = _find_alias(text, item["aliases"])
        if not matched or item["id"] in occupied:
            continue
        evidence = next((sentence for sentence in sentences if _alias_span(sentence, matched)), "")
        canonical_match = matched.casefold() == str(item["name"]).casefold()
        found.append({"skill_id": item["id"], "skill_name": item["name"], "evidence": evidence[:300], "confidence": 0.96 if canonical_match else 0.9})
        occupied.add(item["id"])
        if len(found) >= 80:
            break
    return found


@lru_cache(maxsize=1024)
def role_skill_ids_for_title(title: str) -> set[str]:
    if not title:
        return set()
    rows = neo4j.query(
        "MATCH (j:JobPosting {job_title_canonical:$title})-[:INSTANCE_OF]->(r:JobRole)-[:REQUIRES_SKILL]->(s:Skill) "
        "RETURN collect(DISTINCT s.skill_id) AS ids",
        {"title": title},
    )
    return set(rows[0].get("ids") or []) if rows else set()


def parse_jd(text: str) -> dict:
    cleaned = re.sub(r"\s+", " ", text).strip()
    section_marker = r"职位要求|岗位要求|职位描述|岗位描述|岗位职责|岗位说明|工作职责|任职要求|任职资格|资格要求|职位介绍|公司简介"
    explicit_title = re.search(
        rf"(?:职位|岗位)(?:名称|名)?\s*[:：]\s*(.+?)(?=\s*(?:{section_marker})|$)",
        cleaned,
        re.IGNORECASE,
    )
    title = explicit_title.group(1) if explicit_title else re.split(section_marker, cleaned, maxsplit=1)[0]
    title = re.split(r"\s+(?=(?:\d+[.、)）]|[一二三四五六七八九十]+、|【(?:本科|硕士|博士|岗位)))", title, maxsplit=1)[0]
    title = re.split(r"\s+专业\s*[:：]", title, maxsplit=1)[0]
    title = re.sub(r"^(职位名称|岗位名称)[:：]\s*", "", title).strip(" ：:，,。；;")[:80]
    title = unicodedata.normalize("NFKC", title)
    title = re.sub(r"\((?:校招|社招|急聘|应届生|实习生?|[^)]*方向|M?J\d{4,})\)$", "", title, flags=re.IGNORECASE).strip()
    education_match = re.search(r"(博士|硕士|研究生|本科|大专|专科|高中)(?:及以上|以上)?", cleaned)
    experience_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|至|~)?\s*(\d+(?:\.\d+)?)?\s*年(?:及?以上)?(?:[\u4e00-\u9fff]{0,8})?经验", cleaned)
    salary_match = re.search(r"(\d+(?:\.\d+)?)\s*[-~至]\s*(\d+(?:\.\d+)?)\s*[kK千]", cleaned)
    cities = [
        "北京", "上海", "广州", "深圳", "杭州", "南京", "苏州", "成都", "重庆", "武汉",
        "西安", "长沙", "天津", "郑州", "合肥", "青岛", "厦门", "宁波", "无锡", "东莞",
    ]
    city = next((item for item in cities if item in cleaned[:300]), "")
    sentences = [part.strip() for part in re.split(r"[。；;\n]", text) if part.strip()]
    responsibilities = [item[:300] for item in sentences if any(word in item for word in ("负责", "参与", "完成", "协助"))][:12]
    skills = extract_skills(text)
    return {
        "title": title,
        "city": city,
        "education": education_match.group(1) if education_match else "",
        "experienceMinYears": float(experience_match.group(1)) if experience_match else None,
        "experienceMaxYears": float(experience_match.group(2)) if experience_match and experience_match.group(2) else None,
        "salaryMonthlyMin": float(salary_match.group(1)) * 1000 if salary_match else None,
        "salaryMonthlyMax": float(salary_match.group(2)) * 1000 if salary_match else None,
        "responsibilities": responsibilities,
        "skills": skills,
        "evidenceCount": len(responsibilities) + len(skills),
        "notice": "解析字段和技能均来自输入文本；技能 ID 仅允许使用本地图谱规范词表。",
    }


def normalize_ocr_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    cjk = r"\u3400-\u4dbf\u4e00-\u9fff"
    punctuation = "：，。；、！？（）【】"
    text = re.sub(rf"(?<=[{cjk}]) +(?=[{cjk}{punctuation}])", "", text)
    text = re.sub(rf"(?<=[{punctuation}]) +(?=[{cjk}])", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def windows_ocr_pdf(path: Path, max_pages: int = 8) -> dict:
    import base64
    import fitz

    script = Path(__file__).with_name("windows_ocr.ps1")
    if not script.exists():
        raise RuntimeError("Windows OCR adapter is missing")
    with tempfile.TemporaryDirectory(prefix="career-insight-ocr-") as temp_directory:
        image_paths: list[Path] = []
        with fitz.open(str(path)) as document:
            for index, page in enumerate(list(document)[:max_pages]):
                pixmap = page.get_pixmap(matrix=fitz.Matrix(2.2, 2.2), alpha=False)
                image_path = Path(temp_directory) / f"page-{index + 1:03d}.png"
                pixmap.save(str(image_path))
                image_paths.append(image_path)
        if not image_paths:
            raise ValueError("PDF has no renderable pages")
        command = [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            *[str(item) for item in image_paths],
        ]
        completed = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        encoded_payload = completed.stdout.strip().lstrip("\ufeff")
        payload = json.loads(base64.b64decode(encoded_payload).decode("utf-8"))
    pages = payload.get("pages") or []
    text = normalize_ocr_text("\n".join(str(item.get("text") or "") for item in pages))
    return {
        "text": text,
        "engine": payload.get("engine") or "windows-media-ocr",
        "language": payload.get("language") or "",
        "pages": len(pages),
    }


def rapidocr_pdf(path: Path, max_pages: int = 8) -> dict:
    import fitz
    from rapidocr_onnxruntime import RapidOCR

    ocr = RapidOCR()
    pages = []
    with fitz.open(str(path)) as document:
        for page in list(document)[:max_pages]:
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            result, _ = ocr(pixmap.tobytes("png"))
            if result:
                pages.append("\n".join(str(item[1]) for item in result if len(item) > 1))
    return {
        "text": normalize_ocr_text("\n".join(pages)),
        "engine": "rapidocr-onnxruntime",
        "language": "zh-Hans-CN+en",
        "pages": len(pages),
    }


def parse_resume(path: Path) -> dict:
    suffix = path.suffix.lower()
    text = ""
    warnings: list[str] = []
    ocr_metadata = {"engine": "digital-text", "language": "", "pages": 0}
    if suffix == ".pdf":
        from pypdf import PdfReader

        text = "\n".join((page.extract_text() or "") for page in PdfReader(str(path)).pages)
        if len(text.strip()) < 80:
            failures = []
            for extractor in (windows_ocr_pdf, rapidocr_pdf):
                try:
                    ocr_result = extractor(path)
                    if ocr_result["text"]:
                        text = ocr_result["text"]
                        ocr_metadata = {
                            "engine": ocr_result["engine"],
                            "language": ocr_result["language"],
                            "pages": ocr_result["pages"],
                        }
                        warnings.append(
                            f"扫描版 PDF 已使用 {ocr_metadata['engine']} 识别；请核对技能证据和数字信息。"
                        )
                        break
                except Exception as exc:
                    failures.append(f"{extractor.__name__}:{type(exc).__name__}")
            if len(text.strip()) < 20:
                warnings.append(
                    "扫描版 PDF 未识别到足够文本，请改用清晰扫描件或手工填写。"
                    + (f" OCR 状态：{', '.join(failures)}。" if failures else "")
                )
    elif suffix == ".docx":
        from docx import Document

        document = Document(str(path))
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    elif suffix in {".txt", ".md"}:
        text = path.read_text(encoding="utf-8", errors="replace")
    else:
        raise ValueError("仅支持 PDF、DOCX 和 TXT 文件")
    education_match = re.search(r"(博士|硕士|研究生|本科|大专|专科|高中)", text)
    experience_match = re.search(r"(\d+(?:\.\d+)?)\s*年(?:[\u4e00-\u9fff]{0,8})?经验", text)
    certificates = sorted(set(re.findall(r"([\w\u4e00-\u9fff-]{2,30}(?:证书|认证))", text)))[:20]
    return {
        "text": text,
        "education": education_match.group(1) if education_match else "",
        "experienceYears": float(experience_match.group(1)) if experience_match else None,
        "certificates": certificates,
        "skills": extract_skills(text),
        "warnings": warnings,
        "ocr": ocr_metadata,
    }


def _importance(skill: dict) -> float:
    penetration = float(skill.get("weight") or 0)
    source_factor = min(int(skill.get("sourceCount") or 0) / 3, 1)
    evidence_factor = min(int(skill.get("evidenceCount") or 0) / 5, 1)
    confidence = {"high": 1.0, "medium": 0.75, "low": 0.5}.get(str(skill.get("confidence", "medium")).lower(), 0.7)
    return round(0.45 * penetration + 0.2 * source_factor + 0.2 * evidence_factor + 0.15 * confidence, 4)


def calculate_match(
    role: dict,
    user_skills: list[str],
    education: str = "",
    experience_years: float | None = None,
    certificates: list[str] | None = None,
) -> dict:
    normalized = {item.casefold().strip() for item in user_skills if item.strip()}
    gaps = []
    skill_weight_sum = 0.0
    skill_score_sum = 0.0
    matched_profile_skills: set[str] = set()
    for skill in role.get("skills", []):
        if not skill.get("id") or not skill.get("name"):
            continue
        importance = _importance(skill)
        level = "core" if importance >= 0.62 else "advanced" if importance >= 0.4 else "bonus"
        matched = skill["name"].casefold() in normalized
        aliases = [part.casefold() for part in str(skill.get("aliases") or "").split(";")]
        partial = not matched and any(alias and alias in normalized for alias in aliases)
        ratio = 1.0 if matched else 0.6 if partial else 0.0
        if ratio:
            matched_profile_skills.add(skill["name"].casefold())
        skill_weight_sum += importance
        skill_score_sum += importance * ratio
        gaps.append(
            {
                "skillId": skill["id"],
                "skill": skill["name"],
                "status": "matched" if matched else "partial" if partial else "missing",
                "level": level,
                "importance": round(importance * 100, 1),
                "jobEvidence": skill.get("evidence") or "",
                "sourceUrls": str(skill.get("urls") or "").split(";")[:3],
            }
        )
    coverage_score = (skill_score_sum / skill_weight_sum * 100) if skill_weight_sum else 0
    profile_precision = len(matched_profile_skills) / len(normalized) * 100 if normalized else 0
    skill_score = 0.88 * coverage_score + 0.12 * profile_precision
    dimensions = [("skills", 70.0, skill_score)]
    if education:
        dimensions.append(("education", 10.0, 100.0))
    if experience_years is not None:
        dimensions.append(("experience", 15.0, min(experience_years / 3, 1) * 100))
    if certificates:
        dimensions.append(("certificates", 5.0, min(len(certificates), 2) / 2 * 100))
    available_weight = sum(item[1] for item in dimensions)
    total = sum(weight * value for _, weight, value in dimensions) / available_weight
    return {
        "roleId": role["id"],
        "roleName": role["name"],
        "score": round(total, 1),
        "skillScore": round(skill_score, 1),
        "dimensions": [{"name": name, "weight": round(weight / available_weight * 100, 1), "score": round(value, 1)} for name, weight, value in dimensions],
        "gaps": sorted(gaps, key=lambda item: item["importance"], reverse=True),
        "algorithmVersion": "match-v1",
        "notice": "未提供的个人维度未按零分处理；结果仅用于能力发展参考。",
    }


def rank_role_candidates(roles: list[dict], user_skills: list[str], profile_limit: int = 20) -> dict[str, float]:
    normalized = {item.casefold().strip() for item in user_skills if item.strip()}
    if not roles or not normalized:
        return {role["id"]: 0.0 for role in roles}
    profiles: dict[str, list[dict]] = {}
    document_frequency: dict[str, int] = {}
    for role in roles:
        profile = sorted(
            [skill for skill in role.get("skills", []) if skill.get("id") and skill.get("name")],
            key=_importance,
            reverse=True,
        )[:profile_limit]
        profiles[role["id"]] = profile
        for name in {skill["name"].casefold().strip() for skill in profile}:
            document_frequency[name] = document_frequency.get(name, 0) + 1

    role_count = len(roles)

    def inverse_frequency(name: str) -> float:
        return math.log((role_count + 1) / (document_frequency.get(name, 0) + 1)) + 1

    user_norm = math.sqrt(sum(inverse_frequency(name) ** 2 for name in normalized)) or 1.0
    scores: dict[str, float] = {}
    for role in roles:
        weights = {
            skill["name"].casefold().strip(): _importance(skill) * inverse_frequency(skill["name"].casefold().strip())
            for skill in profiles[role["id"]]
        }
        dot_product = sum(weights[name] * inverse_frequency(name) for name in normalized if name in weights)
        role_norm = math.sqrt(sum(value**2 for value in weights.values())) or 1.0
        scores[role["id"]] = round(dot_product / (role_norm * user_norm) * 100, 1)
    return scores


def save_match(db: Session, result: dict, resume_id: str = "") -> MatchReport:
    report = MatchReport(
        resume_id=resume_id,
        role_id=result["roleId"],
        role_name=result["roleName"],
        score=result["score"],
        result=result,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def create_learning_path(db: Session, report: MatchReport) -> LearningPath:
    missing = [item for item in report.result.get("gaps", []) if item["status"] != "matched"]
    skill_ids = [item["skillId"] for item in missing[:12]]
    resources = neo4j.query(
        "MATCH (s:Skill) WHERE s.skill_id IN $ids "
        "OPTIONAL MATCH (s)-[:IS_SUBSKILL_OF]->(pre:Skill) "
        "OPTIONAL MATCH (course:Course)-[:TEACHES_SKILL]->(s) "
        "OPTIONAL MATCH (certificate:Certificate)-[:VALIDATES_SKILL]->(s) "
        "RETURN s.skill_id AS skillId,collect(DISTINCT pre.entity_name)[0..3] AS prerequisites,"
        "collect(DISTINCT coalesce(course.course_name,course.entity_name))[0..3] AS courses,"
        "collect(DISTINCT coalesce(certificate.certificate_name,certificate.entity_name))[0..3] AS certificates",
        {"ids": skill_ids},
    ) if skill_ids else []
    resource_map = {item["skillId"]: item for item in resources}
    groups = [missing[:3], missing[3:7], missing[7:12]]
    labels = [("基础补齐", "1-2 周"), ("项目强化", "3-6 周"), ("能力证明", "7-10 周")]
    stages = []
    for index, group in enumerate(groups):
        if group:
            stage_resources = [resource_map.get(item["skillId"], {}) for item in group]
            stages.append({
                "stage": index + 1,
                "name": labels[index][0],
                "duration": labels[index][1],
                "skills": [item["skill"] for item in group],
                "prerequisites": sorted({name for resource in stage_resources for name in resource.get("prerequisites", []) if name}),
                "courses": sorted({name for resource in stage_resources for name in resource.get("courses", []) if name}),
                "certificates": sorted({name for resource in stage_resources for name in resource.get("certificates", []) if name}),
                "outcome": f"覆盖 {len(group)} 项优先能力",
            })
    path = LearningPath(match_report_id=report.id, stages=stages)
    db.add(path)
    db.commit()
    db.refresh(path)
    return path


def recommend_roles(user_skills: list[str], limit: int = 10) -> list[dict]:
    rows = neo4j.query(
        "MATCH (r:JobRole) OPTIONAL MATCH (r)-[rel:REQUIRES_SKILL]->(s:Skill) "
        "WITH r,collect({id:s.skill_id,name:s.entity_name,weight:toFloat(rel.penetration_rate),"
        "sourceCount:toInteger(rel.source_count),evidenceCount:toInteger(rel.evidence_count),confidence:rel.confidence}) AS skills "
        "RETURN r.role_id AS id,r.role_name AS name,r.posting_count AS postingCount,skills "
        "ORDER BY coalesce(toInteger(r.posting_count), 0) DESC LIMIT 300"
    )
    ranking_scores = rank_role_candidates(rows, user_skills)
    recommendations = []
    for role in rows:
        result = calculate_match(role, user_skills)
        recommendations.append({
            "roleId": role["id"],
            "roleName": role["name"],
            "score": ranking_scores.get(role["id"], 0.0),
            "skillScore": result["skillScore"],
            "topGaps": [item["skill"] for item in result["gaps"] if item["status"] != "matched"][:3],
            "algorithmVersion": "recommend-v2-tfidf-evidence",
        })
    return sorted(recommendations, key=lambda item: item["score"], reverse=True)[:limit]


def rule_agent_answer(context: dict) -> str:
    if not context:
        return "当前问题没有可引用的岗位、趋势或匹配证据。请先选择岗位或完成能力诊断，我不会在无证据时推断。"
    missing = [item["skill"] for item in context.get("gaps", []) if item.get("status") != "matched"][:5]
    answer = f"当前岗位为{context.get('roleName','目标岗位')}，综合匹配度为{context.get('score','--')}%。"
    if missing:
        answer += f"建议优先补齐：{'、'.join(missing)}。"
    return answer + "以上结论来自本地图谱和匹配规则；外部智能体尚未接入，当前使用规则解释。"


def agent_provider_answer(prompt: str, context: dict) -> tuple[str, bool, str]:
    provider = settings.agent_provider.strip().lower()
    if provider != "external" or not settings.agent_base_url.strip():
        return rule_agent_answer(context), False, "rules"

    payload = {
        "message": prompt,
        "context": context,
        "constraints": {
            "groundedOnly": True,
            "noDirectDatabaseAccess": True,
            "language": "zh-CN",
        },
    }
    headers = {"Content-Type": "application/json"}
    if settings.agent_api_key:
        headers["Authorization"] = f"Bearer {settings.agent_api_key}"
    request = Request(
        f"{settings.agent_base_url.rstrip('/')}/{settings.agent_chat_path.lstrip('/')}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urlopen(request, timeout=settings.agent_timeout_seconds) as response:
            data = json.loads(response.read().decode("utf-8"))
        answer = data.get("answer") or data.get("data", {}).get("answer")
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("外部智能体响应缺少 answer")
        return answer.strip(), True, "external"
    except (URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        return rule_agent_answer(context), False, "rules"
