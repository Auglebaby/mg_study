"""真实工作台模块的 HTTP 路径回归：防止 /me 被误声明为日期路径参数。"""

from __future__ import annotations

import unittest

from main import app


class RealModuleRoutesTests(unittest.TestCase):
    def test_daily_report_me_routes_are_registered(self):
        paths = app.openapi()["paths"]
        self.assertIn("get", paths["/api/junjie/daily-reports/me"])
        self.assertIn("get", paths["/api/junjie/daily-reports/me/{report_date}"])
        self.assertIn("put", paths["/api/junjie/daily-reports/me/{report_date}"])
        self.assertIn("post", paths["/api/junjie/daily-reports/me/{report_date}/submit"])
        self.assertIn("post", paths["/api/junjie/daily-reports/me/{report_date}/withdraw"])
        self.assertNotIn("/api/junjie/daily-reports/{report_date}", paths)

    def test_onboarding_assistant_route_is_registered(self):
        paths = app.openapi()["paths"]
        self.assertIn("post", paths["/api/junjie/assistant/onboarding/chat"])
        self.assertNotIn("/api/junjie/assistant/chat", paths)


if __name__ == "__main__":
    unittest.main()
