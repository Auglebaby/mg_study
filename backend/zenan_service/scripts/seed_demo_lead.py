"""本地联调：插入一条演示意向客户（crm_lead），供 M3-12 写操作安全演练。

用法（仓库根目录）：
    python -m backend.zenan_service.scripts.seed_demo_lead

默认使用与 zenan_service 相同的数据库配置（DB_DSN / MYSQL_*）；
MySQL 不可用时按 ZENAN_DB_FALLBACK 降级到本地 SQLite 自测库。
若已存在同名演示客户（new、owner_employee_id=7）则复用并输出其 id。
"""
from __future__ import annotations

import sys
from pathlib import Path

_SERVICE_DIR = Path(__file__).resolve().parents[1]
_REPO_ROOT = _SERVICE_DIR.parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.zenan_service.config import Settings  # noqa: E402
from backend.zenan_service.db import Database  # noqa: E402
from backend.zenan_service.models import CrmLead  # noqa: E402


def main() -> None:
    settings = Settings.from_env()
    db = Database(settings)
    db.init()
    print(f"数据库：{db.url_used}{'（已降级 SQLite，仅自测）' if db.fallback_used else ''}")
    session = db.session()
    try:
        existing = (
            session.query(CrmLead)
            .filter_by(customer_name="演示客户", status="new", owner_employee_id=7)
            .order_by(CrmLead.id)
            .first()
        )
        if existing is not None:
            print(f"已存在演示客户 id={existing.id}（复用）")
            return
        lead = CrmLead(
            customer_name="演示客户",
            contact_info="13800000000",
            status="new",
            owner_employee_id=7,
        )
        session.add(lead)
        session.commit()
        print(f"已创建演示客户 id={lead.id}")
    finally:
        session.close()
        db.close()


if __name__ == "__main__":
    main()
