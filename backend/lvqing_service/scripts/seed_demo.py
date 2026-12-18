"""本地演示数据（仅当 course_project / event_lecture 为空时写入，便于 SQLite 降级自测）。

用法：
    cd backend/lvqing_service
    python scripts/seed_demo.py
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.lvqing_service.config import Settings  # noqa: E402
from backend.lvqing_service.db import Database  # noqa: E402
from backend.lvqing_service.models import CourseProject, EventLecture  # noqa: E402


PROJECTS = [
    {
        "project_name": "新加坡国际本科直通车计划",
        "category": "国际本科",
        "description": "面向高中毕业生，衔接新加坡合作院校本科课程。",
        "target_audience": "高中/中专应往届毕业生",
        "price": 88000,
        "duration": "3-4年",
        "tags": ["新加坡", "本科", "高中", "国际本科"],
    },
    {
        "project_name": "中德精英人才共建计划（硕士）",
        "category": "硕士申请",
        "description": "面向本科在读/毕业生，提供德国硕士申请规划与背景提升。",
        "target_audience": "本科/硕士",
        "price": 32000,
        "duration": "6-12个月",
        "tags": ["德国", "硕士", "本科", "背景提升"],
    },
    {
        "project_name": "雅思语言培训班",
        "category": "语言培训",
        "description": "雅思听说读写系统课程，适合出国留学语言备考。",
        "target_audience": "高中/本科/硕士",
        "price": 6800,
        "duration": "8周",
        "tags": ["语言培训", "英国", "澳大利亚", "新加坡", "雅思"],
    },
]


def main():
    settings = Settings.from_env()
    database = Database(settings)
    database.init()
    db = database.session()
    try:
        added_projects = 0
        if db.query(CourseProject).count() == 0:
            for item in PROJECTS:
                db.add(CourseProject(**item, status=1))
                added_projects += 1
        added_events = 0
        if db.query(EventLecture).count() == 0:
            now = datetime.now()
            events = [
                {
                    "event_name": "新加坡留学政策线上说明会",
                    "event_type": "online",
                    "description": "解读新加坡本科/硕士申请要求、签证与费用。",
                    "start_time": now + timedelta(days=7, hours=2),
                    "end_time": now + timedelta(days=7, hours=3),
                    "location": "线上直播（报名后发送链接）",
                    "max_participants": 100,
                    "current_participants": 0,
                    "status": "upcoming",
                },
                {
                    "event_name": "德国硕士申请线下讲座",
                    "event_type": "offline",
                    "description": "APS 审核、院校选择与申请时间线。",
                    "start_time": now + timedelta(days=14, hours=2),
                    "end_time": now + timedelta(days=14, hours=4),
                    "location": "广州校区 3 楼报告厅",
                    "max_participants": 40,
                    "current_participants": 0,
                    "status": "upcoming",
                },
            ]
            for item in events:
                db.add(EventLecture(**item))
                added_events += 1
        db.commit()
        print(
            f"seed demo done: projects +{added_projects}, events +{added_events} "
            f"(db={database.url_used})"
        )
    finally:
        db.close()
        database.close()


if __name__ == "__main__":
    main()
