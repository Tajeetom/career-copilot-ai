from __future__ import annotations

from collections import Counter
from pydantic import BaseModel

from fastapi import APIRouter

router = APIRouter()


class DashboardResponse(BaseModel):
    ats_score_history: list[dict[str, int]]
    fit_score_distribution: list[dict[str, int]]
    application_funnel: dict[str, int]
    top_keywords: list[dict[str, int]]


DEMO_ATS_HISTORY = [
    {"date": "2026-05-20", "score": 63},
    {"date": "2026-05-24", "score": 68},
    {"date": "2026-05-28", "score": 82},
]

DEMO_FIT_SCORES = [92, 88, 84, 79, 77, 73, 68]

DEMO_APPLICATION_STAGES = [
    "saved",
    "applied",
    "applied",
    "interviewing",
    "interviewing",
    "offer",
]

DEMO_KEYWORDS = [
    "fastapi",
    "python",
    "postgresql",
    "ats",
    "resume optimization",
    "react",
    "docker",
    "python",
    "fastapi",
    "python",
]


@router.get("", response_model=DashboardResponse)
def dashboard() -> DashboardResponse:
    fit_distribution = [
        {"bucket": "90-100", "count": sum(score >= 90 for score in DEMO_FIT_SCORES)},
        {"bucket": "80-89", "count": sum(80 <= score < 90 for score in DEMO_FIT_SCORES)},
        {"bucket": "70-79", "count": sum(70 <= score < 80 for score in DEMO_FIT_SCORES)},
        {"bucket": "0-69", "count": sum(score < 70 for score in DEMO_FIT_SCORES)},
    ]
    funnel = Counter(DEMO_APPLICATION_STAGES)
    keyword_counts = Counter(DEMO_KEYWORDS)

    return DashboardResponse(
        ats_score_history=DEMO_ATS_HISTORY,
        fit_score_distribution=fit_distribution,
        application_funnel={
            "saved": funnel.get("saved", 0),
            "applied": funnel.get("applied", 0),
            "interviewing": funnel.get("interviewing", 0),
            "offer": funnel.get("offer", 0),
        },
        top_keywords=[
            {"keyword": keyword, "count": count}
            for keyword, count in keyword_counts.most_common(5)
        ],
    )
