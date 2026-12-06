import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.config import APP_DATA_ROOT, settings
from app.database import engine
from app import main as api
from app.main import app
from app.models import AuditLog, LearningPath, MatchReport, RoleDefinitionDraft
from sqlalchemy.orm import Session


client = TestClient(app)


def payload(response):
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["code"] == 0
    assert body["requestId"].startswith("req_")
    return body["data"]


def login_headers(role: str = "admin") -> dict[str, str]:
    username = settings.admin_username if role == "admin" else settings.personal_username
    password = settings.admin_password if role == "admin" else settings.personal_password
    result = payload(client.post("/api/v1/auth/login", json={"username": username, "password": password, "portal": role}))
    return {"Authorization": f"Bearer {result['accessToken']}"}


def test_authentication_separates_personal_and_admin_portals():
    personal_headers = login_headers("personal")
    me = payload(client.get("/api/v1/auth/me", headers=personal_headers))
    assert me["role"] == "personal"
    denied = client.get("/api/v1/datasets", headers=personal_headers)
    assert denied.status_code == 403
    mismatch = client.post(
        "/api/v1/auth/login",
        json={"username": settings.personal_username, "password": settings.personal_password, "portal": "admin"},
    )
    assert mismatch.status_code == 403


def test_personal_account_registration_and_duplicate_rejection():
    username = f"user_{uuid4().hex[:10]}"
    user_id = ""
    try:
        response = client.post(
            "/api/v1/auth/register",
            json={"username": username, "password": "2026", "displayName": "新用户"},
        )
        assert response.status_code == 201, response.text
        result = response.json()["data"]
        user_id = result["user"]["id"]
        assert result["user"]["role"] == "personal"
        assert result["accessToken"]
        assert payload(client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {result['accessToken']}"}))["username"] == username

        duplicate = client.post(
            "/api/v1/auth/register",
            json={"username": username, "password": "abcd", "displayName": "重复用户"},
        )
        assert duplicate.status_code == 409
    finally:
        with Session(engine) as db:
            if user_id:
                db.execute(delete(AuditLog).where(AuditLog.target_id == user_id))
                db.execute(delete(api.AppUser).where(api.AppUser.id == user_id))
                db.commit()


def test_registration_password_accepts_simple_4_to_12_character_values():
    for password in ("1234", "abcd", "a1b2", "123456789012"):
        assert api.RegisterRequest(username="test_user", password=password, displayName="测试用户").password == password


def test_registration_password_rejects_values_outside_4_to_12_characters():
    from pydantic import ValidationError

    for password in ("123", "1234567890123", "abcd!", "测试密码"):
        try:
            api.RegisterRequest(username="test_user", password=password, displayName="测试用户")
        except ValidationError:
            continue
        raise AssertionError(f"password should be rejected: {password}")


def test_login_request_accepts_four_character_registered_password():
    request = api.LoginRequest(username="test_user", password="1234", portal="personal")
    assert request.password == "1234"


def test_job_filter_route_precedes_dynamic_job_detail(monkeypatch):
    expected = {
        "fields": [], "skills": [], "trends": [], "postingBuckets": [],
        "sourceCounts": [], "lastSeenBuckets": [], "sorts": [],
    }
    monkeypatch.setattr(api, "job_filter_options", lambda: expected)
    assert payload(client.get("/api/v1/jobs/filters")) == expected


def test_read_only_product_flow():
    admin_headers = login_headers("admin")
    health = payload(client.get("/api/v1/health"))
    assert health["neo4j"] and health["mysql"]

    overview = payload(client.get("/api/v1/overview"))
    assert overview["postingCount"] >= 20_000
    jobs = payload(client.get("/api/v1/jobs", params={"pageSize": 5}))
    assert jobs["items"] and jobs["total"] >= 100
    role_id = jobs["items"][0]["id"]

    detail = payload(client.get(f"/api/v1/jobs/{role_id}"))
    assert detail["skills"]
    assert payload(client.get(f"/api/v1/jobs/{role_id}/skills"))["total"] > 0
    payload(client.get(f"/api/v1/jobs/{role_id}/aliases"))
    payload(client.get(f"/api/v1/jobs/{role_id}/postings"))
    payload(client.get(f"/api/v1/jobs/{role_id}/changes"))

    graph = payload(client.get("/api/v1/graph", params={"roleId": role_id, "limit": 40}))
    assert graph["nodes"] and graph["edges"]
    graph_filters = payload(client.get("/api/v1/graph/filters"))
    stack = next(item for item in graph_filters["techStacks"] if item["count"] > 0)
    stack_graph = payload(
        client.get(
            "/api/v1/graph",
            params={"viewMode": "stack", "techStack": stack["value"], "limit": 40},
        )
    )
    assert stack_graph["viewMode"] == "stack"
    assert stack_graph["nodes"] and stack_graph["statistics"]["roleCount"] > 0
    node_id = graph["nodes"][0]["id"]
    payload(client.get(f"/api/v1/graph/nodes/{node_id}"))
    payload(client.get(f"/api/v1/graph/nodes/{node_id}/neighbors", params={"limit": 20}))

    trends = payload(client.get("/api/v1/evolution/trends", params={"roleId": role_id, "granularity": "year"}))
    assert "series" in trends and "warning" in trends
    assert len(trends["series"]) <= 12
    evolution_pdf = client.get("/api/v1/evolution/report", params={"roleId": role_id, "format": "pdf"})
    assert evolution_pdf.status_code == 200
    assert evolution_pdf.content.startswith(b"%PDF")
    assert "filename*=UTF-8''" in evolution_pdf.headers["content-disposition"]
    payload(client.get("/api/v1/evolution/candidates"))
    payload(client.get("/api/v1/datasets", params={"pageSize": 5}, headers=admin_headers))
    payload(client.get("/api/v1/reviews", headers=admin_headers))
    quality = payload(client.get("/api/v1/quality/summary", headers=admin_headers))
    assert quality["evaluation"]["passed"] is True
    payload(client.get("/api/v1/admin/versions", headers=admin_headers))
    capabilities = payload(client.get("/api/v1/agent/capabilities"))
    assert capabilities["fallback"] == "rules"


def test_admin_version_lifecycle_and_quality_report_exports():
    headers = login_headers("admin")
    suffix = uuid4().hex[:12]
    role_id = f"role_test_{suffix}"
    version_id = f"version_test_{suffix}"
    definition = {
        "core_responsibilities": ["验证岗位版本生命周期"],
        "required_skills": [{"skill_id": "skill_test", "skill_name": "测试技能"}],
        "bonus_skills": [{"skill_id": "skill_test_bonus", "skill_name": "审计能力"}],
        "application_scenarios": [{"scenario": "管理台验收"}],
    }
    draft_id = ""
    try:
        api.neo4j.query(
            "CREATE (r:JobRole {role_id:$role_id,role_name:$role_name}) "
            "CREATE (v:RoleDefinitionVersion {version_id:$version_id,status:'published',definition_json:$definition,published_at:datetime()}) "
            "CREATE (r)-[:HAS_VERSION]->(v)",
            {
                "role_id": role_id,
                "role_name": "自动化测试岗位",
                "version_id": version_id,
                "definition": json.dumps(definition, ensure_ascii=False),
            },
        )

        first = payload(client.post(f"/api/v1/admin/versions/{version_id}/draft", headers=headers))
        second = payload(client.post(f"/api/v1/admin/versions/{version_id}/draft", headers=headers))
        draft_id = first["draftId"]
        assert first["created"] is True
        assert second["created"] is False and second["draftId"] == draft_id

        unpublished = payload(client.post(f"/api/v1/admin/versions/{version_id}/unpublish", headers=headers))
        assert unpublished["status"] == "withdrawn"
        republished = payload(client.post(f"/api/v1/admin/versions/{version_id}/publish", headers=headers))
        assert republished["status"] == "published"

        json_response = client.get("/api/v1/quality/report", params={"format": "json"}, headers=headers)
        assert json_response.status_code == 200
        assert json_response.json()["score"] >= 0
        csv_response = client.get("/api/v1/quality/report", params={"format": "csv"}, headers=headers)
        assert csv_response.status_code == 200
        assert "JD 技能 F1" in csv_response.content.decode("utf-8-sig")
        pdf_response = client.get("/api/v1/quality/report", params={"format": "pdf"}, headers=headers)
        assert pdf_response.status_code == 200 and pdf_response.content.startswith(b"%PDF")
    finally:
        api.neo4j.query(
            "MATCH (r:JobRole {role_id:$role_id}) OPTIONAL MATCH (r)-[:HAS_VERSION]->(v:RoleDefinitionVersion) DETACH DELETE r,v",
            {"role_id": role_id},
        )
        with Session(engine) as db:
            if draft_id:
                db.execute(delete(RoleDefinitionDraft).where(RoleDefinitionDraft.id == draft_id))
            db.execute(delete(AuditLog).where(AuditLog.target_id.in_([version_id, draft_id])))
            db.commit()


def test_agent_session_history_create_switch_and_delete():
    jobs = payload(client.get("/api/v1/jobs", params={"pageSize": 1}))
    role_id = jobs["items"][0]["id"]
    response = client.post(
        "/api/v1/agent/chat",
        json={"message": "请解释这个岗位的趋势", "roleId": role_id},
    )
    assert response.status_code == 200
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    session_id = next(item["sessionId"] for item in events if item.get("type") == "done")
    sessions = payload(client.get("/api/v1/agent/sessions"))
    assert any(item["id"] == session_id and item["messageCount"] >= 2 for item in sessions["items"])
    detail = payload(client.get(f"/api/v1/agent/sessions/{session_id}"))
    assert len(detail["messages"]) >= 2
    deleted = payload(client.delete(f"/api/v1/agent/sessions/{session_id}"))
    assert deleted["id"] == session_id
    assert client.get(f"/api/v1/agent/sessions/{session_id}").status_code == 404


def test_jd_recommendation_match_learning_and_exports():
    parsed = payload(
        client.post(
            "/api/v1/jd/parse",
            json={"text": "职位名称：数据工程师。岗位职责：负责数据处理。任职要求：本科，3 年经验，熟悉 Python、Spark、Hive。"},
        )
    )
    assert parsed["title"] == "数据工程师"
    assert {item["skill_name"] for item in parsed["skills"]} >= {"Python", "Spark", "Hive"}

    recommendations = payload(
        client.post("/api/v1/matching/recommendations", json={"skills": ["Python", "Spark", "Hive"], "limit": 5})
    )
    assert len(recommendations["items"]) == 5
    target = recommendations["items"][0]
    report_id = ""
    try:
        matched = payload(
            client.post(
                "/api/v1/matching/manual",
                json={
                    "targetRoleId": target["roleId"],
                    "skills": ["Python", "Spark", "Hive"],
                    "education": "本科",
                    "experienceYears": 3,
                    "certificates": [],
                },
            )
        )
        report_id = matched["reportId"]
        assert 0 <= matched["score"] <= 100
        learning = payload(client.post("/api/v1/learning-paths", params={"reportId": report_id}))
        assert learning["stages"]
        report_payload = payload(client.get(f"/api/v1/reports/{report_id}"))
        assert report_payload["id"] == report_id
        assert "graphSummary" in report_payload and "evolutionSummary" in report_payload
        csv_response = client.get(f"/api/v1/reports/{report_id}", params={"format": "csv"})
        assert csv_response.status_code == 200 and "skill,status" in csv_response.text
        pdf_response = client.get(f"/api/v1/reports/{report_id}", params={"format": "pdf"})
        assert pdf_response.status_code == 200 and pdf_response.content.startswith(b"%PDF")
    finally:
        if report_id:
            with Session(engine) as db:
                db.execute(delete(LearningPath).where(LearningPath.match_report_id == report_id))
                db.execute(delete(MatchReport).where(MatchReport.id == report_id))
                db.commit()
            (Path(APP_DATA_ROOT) / "reports" / f"{report_id}.pdf").unlink(missing_ok=True)


def test_direct_route_flow_for_framework_independent_coverage():
    report_id = ""
    with Session(engine) as db:
        try:
            assert api.health()["data"]["status"] == "healthy"
            assert api.agent_capabilities()["data"]["chatEndpoint"] == "/api/v1/agent/chat"
            assert api.get_overview(db)["data"]["postingCount"] >= 20_000
            jobs = api.get_jobs(keyword="", field="", page=1, pageSize=3)["data"]
            role_id = jobs["items"][0]["id"]
            detail = api.get_job(role_id)["data"]
            api.get_job_aliases(role_id)
            api.get_job_skills(role_id)
            api.get_job_postings(role_id)
            api.get_job_changes(role_id)
            graph = api.get_graph(
                keyword="", roleId=role_id, limit=30, viewMode="role", techStack="", skillTier="", seniority=""
            )["data"]
            assert api.get_graph_filters()["data"]["techStacks"]
            node_id = graph["nodes"][0]["id"]
            api.get_graph_node(node_id)
            api.get_graph_neighbors(node_id, limit=20)
            api.get_trends(role_id, "year")
            report = api.get_evolution_report(role_id, "pdf")
            assert report.media_type == "application/pdf" and report.body.startswith(b"%PDF")
            api.get_evolution_compare(role_id, "2025", "2026", "year")
            api.get_evolution_candidates("pending", db)
            api.parse_job_description(
                api.JDParseRequest(text="职位名称：数据工程师。岗位职责：负责数据处理。任职要求：本科，3 年经验，熟悉 Python、Spark、Hive。")
            )
            recommendation = api.matching_recommendations(
                api.RecommendationRequest(skills=["Python", "Spark", "Hive"], limit=3)
            )["data"]["items"][0]
            matched = api.manual_match(
                api.MatchRequest(
                    targetRoleId=recommendation["roleId"],
                    skills=[item["name"] for item in detail["skills"][:3]],
                    education="本科",
                    experienceYears=3,
                ),
                db,
            )["data"]
            report_id = matched["reportId"]
            api.learning_path(report_id, db)
            assert api.get_report(report_id, "json", db)["data"]["id"] == report_id
            assert "skill,status" in api.get_report(report_id, "csv", db).body.decode("utf-8-sig")
            assert api.get_report(report_id, "pdf", db).body.startswith(b"%PDF")
            api.datasets(page=1, pageSize=5, db=db)
            api.reviews(status="pending", db=db)
            api.graph_versions()
            assert api.quality_summary(db)["data"]["evaluation"]["passed"] is True
        finally:
            if report_id:
                db.execute(delete(LearningPath).where(LearningPath.match_report_id == report_id))
                db.execute(delete(MatchReport).where(MatchReport.id == report_id))
                db.commit()
                (Path(APP_DATA_ROOT) / "reports" / f"{report_id}.pdf").unlink(missing_ok=True)
