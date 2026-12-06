from pathlib import Path
from app import services
from app.models import DatasetRegistry


def test_list_jobs_normalizes_spaces_and_common_separators(monkeypatch):
    calls = []

    def fake_query(query, params):
        calls.append((query, params))
        return []

    monkeypatch.setattr(services.neo4j, "query", fake_query)

    result = services.list_jobs("  Java　开发-工程师  ")

    assert result["total"] == 0
    assert len(calls) == 1
    assert calls[0][1]["keyword"] == "Java　开发-工程师"
    assert calls[0][1]["normalized_keyword"] == "java开发工程师"
    assert "$normalized_keyword" in calls[0][0]


def test_list_jobs_applies_real_filters_and_trends_before_pagination(monkeypatch):
    captured = {}
    rows = [
        {"id": "r1", "name": "岗位甲", "field": "人工智能", "postingCount": 12, "sourceCount": 2, "lastSeen": "2026-06", "skills": []},
        {"id": "r2", "name": "岗位乙", "field": "人工智能", "postingCount": 8, "sourceCount": 2, "lastSeen": "2025-06", "skills": []},
        {"id": "r3", "name": "岗位丙", "field": "人工智能", "postingCount": 6, "sourceCount": 2, "lastSeen": "2026-05", "skills": []},
    ]

    def fake_query(query, params):
        captured["query"] = query
        captured["params"] = params
        return [dict(item) for item in rows]

    monkeypatch.setattr(services.neo4j, "query", fake_query)
    monkeypatch.setattr(
        services,
        "role_trend_map",
        lambda ids: {
            "r1": {"trendLabel": "需求量上升", "trendDirection": "up", "trendChangePp": 2.0, "trendSamples": 3},
            "r2": {"trendLabel": "需求稳定", "trendDirection": "stable", "trendChangePp": 0.4, "trendSamples": 3},
            "r3": {"trendLabel": "需求量上升", "trendDirection": "up", "trendChangePp": 4.0, "trendSamples": 3},
        },
    )
    monkeypatch.setattr(services, "job_market_map", lambda ids, location="": {})

    result = services.list_jobs(
        fields="人工智能", skills="s1,s2", trends="up", posting_bucket="5_19",
        source_counts="2", last_seen_bucket="2026", sort="trend_change_desc", page_size=1,
    )

    assert result["total"] == 2
    assert result["items"][0]["id"] == "r3"
    assert captured["params"]["fields"] == ["人工智能"]
    assert captured["params"]["skills"] == ["s1", "s2"]
    assert captured["params"]["source_counts"] == [2]
    assert "all(skill_id IN $skills" in captured["query"]
    assert "coalesce(required.active,true)=true" in captured["query"]
    assert "SKIP" not in captured["query"] and "LIMIT" not in captured["query"]


def test_list_jobs_keeps_legacy_field_contains_semantics(monkeypatch):
    captured = {}

    def fake_query(query, params):
        captured["query"] = query
        captured["params"] = params
        return []

    monkeypatch.setattr(services.neo4j, "query", fake_query)
    services.list_jobs(field="人工智能")

    assert "CONTAINS toLower($field)" in captured["query"]
    assert captured["params"]["field"] == "人工智能"
    assert captured["params"]["fields"] == []


def test_list_jobs_applies_location_filter_and_market_scope(monkeypatch):
    queries = []

    def fake_query(query, params):
        queries.append((query, params))
        if "RETURN r.role_id AS id" in query:
            return [{"id": "r1", "name": "岗位甲", "field": "软件开发", "postingCount": 20, "sourceCount": 2, "skills": []}]
        return [{"roleId": "r1", "city": "杭州", "postingCount": 6, "salaries": [{"minimum": 15, "maximum": 25}]}]

    monkeypatch.setattr(services.neo4j, "query", fake_query)
    monkeypatch.setattr(services, "role_trend_map", lambda ids: {})

    result = services.list_jobs(location="杭州")

    assert result["items"][0]["marketScope"] == "杭州"
    assert result["items"][0]["postingCount"] == 6
    assert result["items"][0]["salaryMedian"] == 20_000
    assert "city_canonical" in queries[0][0]
    assert queries[0][1]["location"] == "杭州"


def test_job_market_map_calculates_city_and_salary_statistics(monkeypatch):
    monkeypatch.setattr(
        services.neo4j,
        "query",
        lambda query, params: [
            {"roleId": "r1", "city": "北京", "postingCount": 2, "salaries": [{"minimum": 20, "maximum": 30}, {"minimum": 24_000, "maximum": 32_000}]},
            {"roleId": "r1", "city": "杭州", "postingCount": 1, "salaries": [{"minimum": 15, "maximum": 21}]},
        ],
    )

    market = services.job_market_map(["r1"])["r1"]

    assert market["postingCount"] == 3
    assert market["locationCount"] == 2
    assert market["topCities"][0]["city"] == "北京"
    assert market["salarySampleCount"] == 3
    assert market["salaryMedian"] == 25_000
    assert sum(bucket["count"] for bucket in market["salaryBuckets"]) == 3


def test_job_filter_options_use_published_roles_and_real_counts(monkeypatch):
    def fake_query(query, params=None):
        if "r.role_family AS value" in query:
            return [{"value": "人工智能", "label": "人工智能", "count": 2}]
        if "s.skill_id AS value" in query:
            return [{"value": "s1", "label": "Python", "count": 2}]
        return [
            {"id": "r1", "postingCount": 3, "sourceCount": 1, "lastSeen": "2026-06"},
            {"id": "r2", "postingCount": 0, "sourceCount": 0, "lastSeen": ""},
        ]

    monkeypatch.setattr(services.neo4j, "query", fake_query)
    monkeypatch.setattr(
        services,
        "role_trend_map",
        lambda ids: {
            "r1": {"trendDirection": "up"},
            "r2": {"trendDirection": "insufficient"},
        },
    )

    result = services.job_filter_options()

    assert result["fields"][0] == {"value": "人工智能", "label": "人工智能", "count": 2}
    assert result["skills"][0]["label"] == "Python"
    assert next(item for item in result["postingBuckets"] if item["value"] == "none")["count"] == 1
    assert next(item for item in result["sourceCounts"] if item["value"] == "0")["label"] == "无来源"
    assert next(item for item in result["lastSeenBuckets"] if item["value"] == "unknown")["count"] == 1


def test_normalize_search_keyword_preserves_terms_and_removes_separators():
    assert services.normalize_search_keyword(" Java / Spring Boot ") == "java spring boot".replace(" ", "")
    assert services.normalize_search_keyword("数据—开发_工程师") == "数据开发工程师"


def test_graph_filters_classify_stack_tier_and_seniority_from_evidence():
    role = {
        "name": "大数据平台开发工程师",
        "family": "人工智能/大数据/云计算",
        "categories": "数据工程",
        "experiences": {"3-5 年"},
        "skills": [
            {"skillName": "Spark", "skillType": "大数据"},
            {"skillName": "Hive", "skillType": "大数据"},
        ],
    }
    assert "big_data" in services._role_tech_stacks(role)
    assert services._role_seniority(role) == {"intermediate"}
    tier, importance = services._graph_skill_tier(
        {"weight": 0.8, "sourceCount": 3, "evidenceCount": 8, "confidence": "high"}
    )
    assert tier == "core"
    assert importance >= 0.62


def test_stack_graph_applies_real_filters_before_truncation(monkeypatch):
    rows = [
        {
            "roleId": "r1", "roleName": "大数据开发工程师", "roleFamily": "人工智能/大数据/云计算",
            "jobCategories": "数据工程", "rolePostingCount": 20, "experiences": ["3 年"],
            "skillId": "s1", "skillName": "Spark", "skillType": "大数据", "weight": 0.8,
            "sourceCount": 3, "evidenceCount": 8, "confidence": "high", "tier": "core", "importance": 0.91,
        },
        {
            "roleId": "r2", "roleName": "嵌入式工程师", "roleFamily": "工业互联网/物联网/集成电路",
            "jobCategories": "嵌入式", "rolePostingCount": 12, "experiences": ["5 年以上"],
            "skillId": "s2", "skillName": "STM32", "skillType": "芯片/硬件", "weight": 0.7,
            "sourceCount": 2, "evidenceCount": 5, "confidence": "high", "tier": "core", "importance": 0.82,
        },
    ]
    monkeypatch.setattr(services, "_graph_relationship_rows", lambda role_id="": rows)
    result = services.graph_data(view_mode="stack", tech_stack="big_data", skill_tier="core", seniority="intermediate", limit=10)
    assert result["viewMode"] == "stack"
    assert result["statistics"] == {"roleCount": 1, "skillCount": 1, "relationCount": 1}
    assert {node["id"] for node in result["nodes"]} == {"r1", "s1"}
    assert result["edges"][0]["tier"] == "core"


def test_extract_skills_uses_canonical_ids_and_evidence(monkeypatch):
    monkeypatch.setattr(
        services,
        "skill_lexicon",
        lambda: [
            {"id": "skill_python", "name": "Python", "aliases": ["Python", "python"]},
            {"id": "skill_sql", "name": "SQL", "aliases": ["SQL"]},
        ],
    )
    result = services.extract_skills("熟悉 Python 开发。使用 SQL 完成数据分析。")
    assert [item["skill_id"] for item in result] == ["skill_python", "skill_sql"]
    assert result[0]["evidence"] == "熟悉 Python 开发"


def test_extract_skills_uses_ascii_boundaries_and_ocr_confusables(monkeypatch):
    monkeypatch.setattr(
        services,
        "skill_lexicon",
        lambda: [
            {"id": "skill_js", "name": "JavaScript", "aliases": ["JavaScript", "JS"]},
            {"id": "skill_boot", "name": "Spring Boot", "aliases": ["Spring Boot"]},
        ],
    )
    result = services.extract_skills("熟悉 JSGF 规范，能够使用 Spring B00t 开发。")
    assert [item["skill_id"] for item in result] == ["skill_boot"]
    assert result[0]["evidence"] == "熟悉 JSGF 规范，能够使用 Spring B00t 开发"


def test_parse_text_resume_extracts_confirmable_fields(tmp_path: Path, monkeypatch):
    resume = tmp_path / "resume.txt"
    resume.write_text("本科学历，具备 3 年开发经验。熟悉 Python，并获得云计算认证。", encoding="utf-8")
    monkeypatch.setattr(services, "extract_skills", lambda text: [{"skill_id": "s1", "skill_name": "Python", "evidence": text, "confidence": 1.0}])
    result = services.parse_resume(resume)
    assert result["education"] == "本科"
    assert result["experienceYears"] == 3
    assert result["skills"][0]["skill_id"] == "s1"


def test_parse_jd_keeps_evidence_and_canonical_skill_ids(monkeypatch):
    monkeypatch.setattr(services, "extract_skills", lambda text: [{"skill_id": "s1", "skill_name": "Python", "evidence": "熟悉 Python", "confidence": 1.0}])
    monkeypatch.setattr(services, "role_skill_ids_for_title", lambda title: set())
    result = services.parse_jd("数据开发工程师 岗位职责：负责数据处理。任职要求：本科，3-5 年工作经验，熟悉 Python。")
    assert result["title"] == "数据开发工程师"
    assert result["education"] == "本科"
    assert result["experienceMinYears"] == 3
    assert result["experienceMaxYears"] == 5
    assert result["skills"][0]["skill_id"] == "s1"
    assert result["responsibilities"]


def test_parse_jd_prefers_explicit_title_and_normalizes_recruitment_suffix(monkeypatch):
    monkeypatch.setattr(services, "extract_skills", lambda text: [])
    monkeypatch.setattr(services, "role_skill_ids_for_title", lambda title: set())
    result = services.parse_jd("职位名称：软件运维（校招） 岗位职责：负责服务部署。任职要求：本科。")
    assert result["title"] == "软件运维"


def test_parse_jd_normalizes_title_code_direction_and_body_without_heading(monkeypatch):
    monkeypatch.setattr(services, "extract_skills", lambda text: [])
    monkeypatch.setattr(services, "role_skill_ids_for_title", lambda title: set())
    assert services.parse_jd("研发工程师（数据开发方向） 任职要求：本科")["title"] == "研发工程师"
    assert services.parse_jd("光芯片设计工程师 (MJ000313) 任职要求：硕士")["title"] == "光芯片设计工程师"
    assert services.parse_jd("硬件测试工程师 1、按时完成产品测试；2、提交报告")["title"] == "硬件测试工程师"


def test_parse_scanned_pdf_uses_windows_ocr(tmp_path: Path, monkeypatch):
    scanned_pdf = tmp_path / "scan.pdf"
    scanned_pdf.write_bytes(b"%PDF fake scanned resume")
    monkeypatch.setattr("pypdf.PdfReader", lambda path: type("Reader", (), {"pages": [type("Page", (), {"extract_text": lambda self: ""})()]})())
    monkeypatch.setattr(
        services,
        "windows_ocr_pdf",
        lambda path: {
            "text": "学历：本科\n项目经历：3 年后端开发经验\n技能：Java、Spring B00t、MySQL、Redis、Docker",
            "engine": "windows-media-ocr",
            "language": "zh-Hans-CN",
            "pages": 1,
        },
    )
    monkeypatch.setattr(
        services,
        "extract_skills",
        lambda text: [{"skill_id": "s1", "skill_name": "Spring Boot", "evidence": text, "confidence": 0.9}],
    )
    result = services.parse_resume(scanned_pdf)
    assert result["education"] == "本科"
    assert result["experienceYears"] == 3
    assert result["ocr"]["engine"] == "windows-media-ocr"
    assert result["warnings"]


def test_evolution_marks_small_samples_as_insufficient(monkeypatch):
    rows = [
        {"skillId": "s1", "skill": "Python", "period": "2024", "value": 0.2, "sampleSize": 3, "change": 0, "changeType": "", "comparisonEligible": "false", "partialWarning": ""},
        {"skillId": "s1", "skill": "Python", "period": "2025", "value": 0.4, "sampleSize": 3, "change": 20, "changeType": "up", "comparisonEligible": "false", "partialWarning": ""},
    ]
    monkeypatch.setattr(services.neo4j, "query", lambda *args, **kwargs: rows)
    result = services.compare_evolution("role-1", "2024", "2025")
    assert result["items"][0]["conclusion"] == "insufficient_evidence"


def test_agent_refuses_ungrounded_answer(monkeypatch):
    monkeypatch.setattr(services.settings, "agent_provider", "rules")
    answer, provider_available, provider = services.agent_provider_answer("预测未来岗位", {})
    assert provider_available is False
    assert provider == "rules"
    assert "没有可引用" in answer
    assert "不会在无证据时推断" in answer


def test_external_agent_uses_reserved_contract(monkeypatch):
    captured = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def read(self):
            return b'{"answer":"grounded answer"}'

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["payload"] = services.json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr(services.settings, "agent_provider", "external")
    monkeypatch.setattr(services.settings, "agent_base_url", "http://127.0.0.1:9900")
    monkeypatch.setattr(services.settings, "agent_chat_path", "/agent/respond")
    monkeypatch.setattr(services.settings, "agent_api_key", "test-key")
    monkeypatch.setattr(services, "urlopen", fake_urlopen)

    answer, available, provider = services.agent_provider_answer("岗位差距", {"roleName": "测试岗位"})

    assert answer == "grounded answer"
    assert available is True
    assert provider == "external"
    assert captured["url"] == "http://127.0.0.1:9900/agent/respond"
    assert captured["headers"]["Authorization"] == "Bearer test-key"
    assert captured["payload"]["constraints"]["noDirectDatabaseAccess"] is True
    assert captured["payload"]["context"]["roleName"] == "测试岗位"


def test_new_role_definition_contains_reviewable_sections():
    candidate = {
        "job_category": "人工智能/大数据/云计算",
        "first_seen_month": "2026-04",
        "latest_seen_month": "2026-07",
        "posting_count": "2",
        "source_count": "2",
        "candidate_reason": "multi_source_emerging_term",
    }
    postings = [
        {"record_id": "r1", "source": "来源甲", "source_url": "https://example/a", "description_clean": "负责模型训练与推理服务开发。", "industry": "软件与信息服务", "job_category_canonical": "人工智能", "posted_month_canonical": "2026-06"},
        {"record_id": "r2", "source": "来源乙", "source_url": "https://example/b", "description_clean": "主导模型评测并推动业务落地。", "industry": "智能制造", "job_category_canonical": "人工智能", "posted_month_canonical": "2026-07"},
    ]
    skill_rows = [
        {"record_id": "r1", "skill_id": "s1", "skill_name": "Python", "evidence_text": "熟悉 Python", "eligible_for_graph_final": "true"},
        {"record_id": "r2", "skill_id": "s1", "skill_name": "Python", "evidence_text": "使用 Python", "eligible_for_graph_final": "true"},
        {"record_id": "r2", "skill_id": "s2", "skill_name": "PyTorch", "evidence_text": "熟悉 PyTorch", "eligible_for_graph_final": "true"},
    ]
    definition, evidence = services.build_new_role_definition(candidate, postings, skill_rows)
    assert len(definition["core_responsibilities"]) == 2
    assert definition["required_skills"][0]["skill_id"] == "s1"
    assert definition["application_scenarios"]
    assert len(evidence) == 2 and evidence[0]["recordId"] == "r1"


def test_dataset_graph_sync_keeps_review_data_out_of_business_graph(tmp_path: Path, monkeypatch):
    path = tmp_path / "skills.csv"
    path.write_text("skill_id,entity_name,review_status_final\ns1,Python,approved\n", encoding="utf-8")
    calls = []
    monkeypatch.setattr(services.neo4j, "query", lambda query, params=None: calls.append((query, params)) or [])
    dataset = DatasetRegistry(
        id="dataset_review", name="复核技能", category="测试", path=str(path), record_count=1,
        version="v1", usage_boundary="review", sha256="abc",
    )

    result = services.sync_dataset_to_graph(dataset, path)

    assert result["mode"] == "metadata_only"
    assert "复核数据" in result["message"]
    assert len(calls) == 1 and "DatasetAsset" in calls[0][0]


def test_dataset_graph_sync_upserts_supported_formal_nodes(tmp_path: Path, monkeypatch):
    path = tmp_path / "skills.csv"
    path.write_text(
        "skill_id,entity_name,review_status_final,eligible_for_graph_final\n"
        "s1,Python,approved,true\ns2,待复核技能,pending,true\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(services.neo4j, "query", lambda *args, **kwargs: [])
    monkeypatch.setattr(services.neo4j, "scalar", lambda query, params=None: len((params or {}).get("rows", [])))
    dataset = DatasetRegistry(
        id="dataset_formal", name="正式技能", category="节点", path=str(path), record_count=2,
        version="v2", usage_boundary="formal", sha256="def",
    )

    result = services.sync_dataset_to_graph(dataset, path)

    assert result["mode"] == "graph_upsert"
    assert result["schema"] == "Skill"
    assert result["rowsAccepted"] == 1
    assert result["nodesMerged"] == 1


def test_entity_graph_prefix_mapping_preserves_neighbor_identity():
    node = services._entity_node(
        {"toLabels": ["Certificate"], "toId": "cert_1", "toName": "云计算认证", "toSourceUrl": "https://example.test"},
        "to",
    )
    assert node["id"] == "cert_1"
    assert node["name"] == "云计算认证"
    assert node["type"] == "certificate"
