from app.services import calculate_match, rank_role_candidates


def test_missing_dimensions_are_renormalized():
    role = {
        "id": "role-1",
        "name": "Java 开发工程师",
        "skills": [
            {"id": "s1", "name": "Java", "weight": 0.8, "sourceCount": 3, "evidenceCount": 5, "confidence": "high"},
            {"id": "s2", "name": "MySQL", "weight": 0.4, "sourceCount": 2, "evidenceCount": 3, "confidence": "medium"},
        ],
    }
    result = calculate_match(role, ["Java"])
    assert result["score"] == result["skillScore"]
    assert result["dimensions"][0]["weight"] == 100
    assert result["gaps"][0]["status"] == "matched"


def test_sensitive_attributes_are_not_inputs():
    role = {"id": "role-1", "name": "测试", "skills": []}
    result = calculate_match(role, [], education="本科", experience_years=3)
    assert {item["name"] for item in result["dimensions"]} == {"skills", "education", "experience"}


def test_candidate_ranking_uses_discriminative_core_skills():
    roles = [
        {
            "id": "data",
            "name": "数据工程师",
            "skills": [
                {"id": "python", "name": "Python", "weight": 0.8, "sourceCount": 3, "evidenceCount": 5, "confidence": "high"},
                {"id": "spark", "name": "Spark", "weight": 0.7, "sourceCount": 3, "evidenceCount": 5, "confidence": "high"},
                {"id": "hive", "name": "Hive", "weight": 0.6, "sourceCount": 3, "evidenceCount": 5, "confidence": "high"},
            ],
        },
        {
            "id": "backend",
            "name": "后端工程师",
            "skills": [
                {"id": "python", "name": "Python", "weight": 0.8, "sourceCount": 3, "evidenceCount": 5, "confidence": "high"},
                {"id": "redis", "name": "Redis", "weight": 0.7, "sourceCount": 3, "evidenceCount": 5, "confidence": "high"},
                {"id": "mysql", "name": "MySQL", "weight": 0.6, "sourceCount": 3, "evidenceCount": 5, "confidence": "high"},
            ],
        },
    ]
    scores = rank_role_candidates(roles, ["Python", "Spark", "Hive"])
    assert scores["data"] > scores["backend"]
    assert 0 <= scores["backend"] <= 100
