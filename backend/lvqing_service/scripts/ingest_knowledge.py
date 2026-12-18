"""手工触发知识库入库（M2-01/05）。

用法：
    cd backend/lvqing_service
    python scripts/ingest_knowledge.py
    python scripts/ingest_knowledge.py --keys docs/公司信息/企业信息.docx --version v2
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.lvqing_service.config import Settings  # noqa: E402
from backend.lvqing_service.db import Database  # noqa: E402
from backend.lvqing_service.services.knowledge_service import KnowledgeService  # noqa: E402
from backend.lvqing_service.services.llm_service import LlmService  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="知识库入库")
    parser.add_argument("--keys", nargs="*", default=None, help="仅入库指定文件（相对仓库根目录）")
    parser.add_argument("--version", default=None, help="文档版本号，默认 v1")
    parser.add_argument("--effective-date", default=None, help="生效日期 YYYY-MM-DD")
    parser.add_argument("--no-embedding", action="store_true", help="跳过向量化")
    args = parser.parse_args()

    settings = Settings.from_env()
    database = Database(settings)
    database.init()
    db = database.session()
    try:
        llm = LlmService(settings)
        llm.seed_default_models(db)
        knowledge = KnowledgeService(settings, llm_service=llm)
        result = knowledge.ingest(
            db,
            keys=args.keys,
            version=args.version,
            effective_date=args.effective_date,
            with_embedding=not args.no_embedding,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        db.close()
        database.close()


if __name__ == "__main__":
    main()
