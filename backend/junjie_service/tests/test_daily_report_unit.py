"""员工本人日报：无数据库的纯单元与路由测试。"""

from __future__ import annotations

import json
import unittest
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from schemas.report import DailyReportSaveRequest, DailyReportWithdrawRequest
from services import daily_report_service as svc
from services.report_permissions import Actor
from services.report_service import ReportServiceError


def make_settings():
    return SimpleNamespace(report_timezone="Asia/Shanghai")


def make_actor(role="employee", uid=4, name="陈顾问", dept="双元制与新加坡项目组"):
    user_type = "admin" if role == "admin" else "employee"
    return Actor(uid, name, user_type, role, 1, dept, "normal")


def payload(content="完成材料核对\n整理院校申请进度", risks="暂无", next_plan="继续跟进意向学生", expected_update_time=None):
    return DailyReportSaveRequest(
        content=content, risks=risks, next_plan=next_plan, expected_update_time=expected_update_time
    )


class FakeCursor:
    def __init__(self):
        self.rows = {}
        self.revisions = []
        self.next_id = 200
        self.next_event_id = 9000
        self.now = datetime(2026, 12, 21, 10, 0, 0)
        self._one = None
        self._all = []
        self.rowcount = 0
        self.lastrowid = None

    def execute(self, sql, params=None):
        params = tuple(params or ())
        q = " ".join(sql.split())
        self.rowcount = 0
        if q.startswith("SELECT COUNT(*) AS total"):
            self._one = {"total": sum(1 for r in self.rows.values() if r["employee_id"] == params[0])}
        elif "FOR UPDATE" in q:
            self._one = next(
                (dict(r) for r in self.rows.values()
                 if r["employee_id"] == params[0] and r["report_date"] == params[1]),
                None,
            )
        elif "ORDER BY report_date DESC, id DESC" in q:
            employee_id, limit, offset = params
            rows = sorted(
                (dict(r) for r in self.rows.values() if r["employee_id"] == employee_id),
                key=lambda r: (r["report_date"], r["id"]),
                reverse=True,
            )
            self._all = rows[offset: offset + limit]
        elif q.startswith("INSERT INTO employee_daily_report_revision"):
            (report_id, employee_id, day, event_type, raw, structured, content,
             progress, risks, plan) = params
            report = self.rows[report_id]
            assert report["employee_id"] == employee_id and report["report_date"] == day
            assert event_type in {"submitted", "withdrawn"}
            self.now += timedelta(seconds=1)
            self.revisions.append({
                "id": self.next_event_id, "report_id": report_id, "employee_id": employee_id,
                "report_date": day, "event_type": event_type, "raw_content": raw,
                "structured_sections": structured, "content": content,
                "key_progress": progress, "risks": risks, "next_plan": plan,
                "event_time": self.now,
            })
            self.lastrowid = self.next_event_id
            self.next_event_id += 1
            self.rowcount = 1
        elif q.startswith("INSERT INTO employee_daily_report"):
            employee_id, day, raw, structured, content, progress, risks, plan, status = params
            row_id = self.next_id
            self.next_id += 1
            self.now += timedelta(seconds=1)
            self.rows[row_id] = {
                "id": row_id, "employee_id": employee_id, "report_date": day,
                "raw_content": raw, "structured_sections": structured, "content": content, "key_progress": progress,
                "risks": risks, "next_plan": plan, "status": status,
                "create_time": self.now, "update_time": self.now,
            }
            self.lastrowid = row_id
            self.rowcount = 1
        elif q.startswith("UPDATE employee_daily_report SET status = 'draft'"):
            row_id = params[-2]
            row = self.rows.get(row_id)
            assert row is not None
            self.now += timedelta(seconds=1)
            row.update(status="draft", update_time=self.now)
            self.rowcount = 1
        elif q.startswith("UPDATE employee_daily_report SET"):
            row_id = params[-2]
            row = self.rows.get(row_id)
            assert row is not None
            self.now += timedelta(seconds=1)
            row.update(raw_content=params[0], structured_sections=params[1], content=params[2], key_progress=params[3],
                       risks=params[4], next_plan=params[5], update_time=self.now)
            if "status = 'submitted'" in q:
                row.update(status="submitted", create_time=self.now)
            self.rowcount = 1
        elif "WHERE id = %s AND employee_id = %s" in q:
            row = self.rows.get(params[0])
            self._one = dict(row) if row and row["employee_id"] == params[1] else None
        elif "WHERE employee_id = %s AND report_date = %s LIMIT 1" in q:
            self._one = next(
                (dict(r) for r in self.rows.values()
                 if r["employee_id"] == params[0] and r["report_date"] == params[1]),
                None,
            )
        else:
            raise AssertionError("unexpected SQL: " + q)

    def fetchone(self):
        return self._one

    def fetchall(self):
        return list(self._all)


class DailyReportUnitTests(unittest.TestCase):
    def setUp(self):
        self.cur = FakeCursor()

        @contextmanager
        def fake_db(_settings):
            yield self.cur

        self.db_patch = patch.object(svc, "db_cursor", fake_db)
        self.db_patch.start()
        self.settings = make_settings()
        self.actor = make_actor()

    def tearDown(self):
        self.db_patch.stop()

    def test_normalize_lines_and_reject_bad_inputs(self):
        fields = svc.normalize_daily_payload(payload(" 材料核对 \r\n\r\n 整理进度 ", " 风险A\n\n风险B ", "明日继续"))
        self.assertEqual(fields["content"], "材料核对\n整理进度")
        self.assertEqual(json.loads(fields["key_progress"]), ["材料核对", "整理进度"])
        self.assertEqual(json.loads(fields["risks_json"]), ["风险A", "风险B"])
        self.assertEqual(fields["next_plan"], "明日继续")
        self.assertIn("今日完成的工作：", fields["raw_content"])
        for bad in ("   ", "x\x00y"):
            with self.subTest(bad=bad):
                with self.assertRaises(ReportServiceError) as caught:
                    svc.normalize_daily_payload(payload(bad))
                self.assertEqual(caught.exception.code, 4001)
        with self.assertRaises(ReportServiceError):
            svc.normalize_daily_payload(payload("\n".join(str(i) for i in range(51))))

    def test_draft_then_submit_and_revision_conflict(self):
        saved = svc.save_my_draft(self.settings, self.actor, "2026-12-20", payload())
        report = saved["report"]
        self.assertEqual(report["status"], "draft")
        self.assertIsNone(report["submitted_at"])
        self.assertEqual(report["risks"], ["暂无"])
        old_revision = report["update_time"]
        updated = svc.save_my_draft(self.settings, self.actor, "2026-12-20", payload(expected_update_time=old_revision))
        self.assertNotEqual(updated["report"]["update_time"], old_revision)
        with self.assertRaises(ReportServiceError) as stale:
            svc.save_my_draft(self.settings, self.actor, "2026-12-20", payload(expected_update_time=old_revision))
        self.assertEqual(stale.exception.code, 4090)
        submitted = svc.submit_my_report(
            self.settings, self.actor, "2026-12-20", payload("最终确认内容", expected_update_time=updated["report"]["update_time"])
        )
        self.assertEqual(submitted["report"]["status"], "submitted")
        self.assertEqual(submitted["report"]["completed_today"], "最终确认内容")
        self.assertIsNotNone(submitted["report"]["submitted_at"])
        for func in (svc.save_my_draft, svc.submit_my_report):
            with self.assertRaises(ReportServiceError) as again:
                func(self.settings, self.actor, "2026-12-20", payload(expected_update_time=submitted["report"]["update_time"]))
            self.assertEqual(again.exception.code, 4090)

    def test_direct_submit_new_and_same_day_is_unique_per_actor(self):
        submitted = svc.submit_my_report(self.settings, self.actor, "2026-12-20", payload("直接确认提交"))
        self.assertEqual(submitted["report"]["status"], "submitted")
        admin = make_actor(role="admin", uid=1, name="管理员", dept="总经办")
        other = svc.save_my_draft(self.settings, admin, "2026-12-20", payload("管理员本人的草稿"))
        self.assertEqual(other["report"]["status"], "draft")
        self.assertNotEqual(other["report"]["id"], submitted["report"]["id"])
        self.assertIsNone(svc.get_my_report(self.settings, make_actor(uid=9), "2026-12-20"))
        listed = svc.list_my_reports(self.settings, self.actor)
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["items"][0]["id"], submitted["report"]["id"])

    def test_missing_expected_revision_and_future_date_and_roles_rejected(self):
        with self.assertRaises(ReportServiceError) as missing:
            svc.save_my_draft(self.settings, self.actor, "2026-12-20", payload(expected_update_time="some-old-revision"))
        self.assertEqual(missing.exception.code, 4090)
        future = (svc._business_today(self.settings) + timedelta(days=1)).isoformat()
        with self.assertRaises(ReportServiceError) as future_error:
            svc.save_my_draft(self.settings, self.actor, future, payload())
        self.assertEqual(future_error.exception.code, 4001)
        for role in ("student", "guest", None):
            bad = Actor(8, "无效", "student", role, 1, "学生", "normal")
            with self.subTest(role=role):
                with self.assertRaises(ReportServiceError) as denied:
                    svc.list_my_reports(self.settings, bad)
                self.assertEqual(denied.exception.code, 4003)
        disabled = Actor(4, "陈顾问", "employee", "employee", 1, "项目组", "disabled")
        with self.assertRaises(ReportServiceError):
            svc.get_my_report(self.settings, disabled, "2026-12-20")

    def test_single_box_keeps_free_text_verbatim_without_invented_sections(self):
        raw_text = "今天把回访做完，家长担心材料截止时间。\n细节还在等教务同事确认，明天继续。"
        saved = svc.save_my_draft(
            self.settings, self.actor, "2026-12-20", DailyReportSaveRequest(raw_text=raw_text)
        )["report"]
        self.assertEqual(saved["raw_text"], raw_text)
        self.assertEqual(saved["completed_today"], raw_text)
        self.assertIsNone(saved["structured_sections"])
        self.assertEqual(saved["risks"], [])
        self.assertEqual(saved["tomorrow_plan"], "")
        loaded = svc.get_my_report(self.settings, self.actor, "2026-12-20")
        self.assertEqual(loaded["raw_text"], raw_text)

        sections = {
            "completed_today": ["完成回访"],
            "key_progress": ["已向家长说明情况"],
            "issues_and_risks": ["截止时间尚未确认"],
            "coordination_needed": ["等待教务同事确认"],
            "tomorrow_plan": ["继续跟进"],
        }
        updated = svc.save_my_draft(
            self.settings, self.actor, "2026-12-20",
            DailyReportSaveRequest(
                raw_text=raw_text, structured_sections=sections,
                expected_update_time=saved["update_time"],
            ),
        )["report"]
        self.assertEqual(updated["raw_text"], raw_text)
        self.assertEqual(updated["structured_sections"], sections)
        self.assertEqual(updated["completed_today"], "完成回访")
        self.assertEqual(updated["risks"], ["截止时间尚未确认"])
        self.assertEqual(updated["tomorrow_plan"], "继续跟进")

    def test_single_box_rejects_mixed_shapes_blank_and_bad_structured_sections(self):
        with self.assertRaises(ReportServiceError) as mixed:
            svc.normalize_daily_payload(DailyReportSaveRequest(raw_text="原文", content="旧三栏"))
        self.assertEqual(mixed.exception.code, 4001)
        with self.assertRaises(Exception):
            DailyReportSaveRequest(raw_text="字" * 4001)
        for raw_text in (" \n ", "无效\x00字符"):
            with self.subTest(raw_text=raw_text[:20]):
                with self.assertRaises(ReportServiceError) as invalid:
                    svc.normalize_daily_payload(DailyReportSaveRequest(raw_text=raw_text))
                self.assertEqual(invalid.exception.code, 4001)
        with self.assertRaises(ReportServiceError) as malformed:
            svc.normalize_daily_payload(
                DailyReportSaveRequest(raw_text="原文", structured_sections={"completed_today": ["只有一项"]})
            )
        self.assertEqual(malformed.exception.code, 4001)

    def test_today_submit_withdraw_edit_and_resubmit_append_immutable_revisions(self):
        today = svc._business_today(self.settings).isoformat()
        original = "今天核对学员材料，发现家长的反馈待跟进。"
        first = svc.submit_my_report(
            self.settings, self.actor, today, DailyReportSaveRequest(raw_text=original)
        )
        first_report = first["report"]
        self.assertEqual(first_report["status"], "submitted")
        self.assertEqual(len(self.cur.revisions), 1)
        self.assertEqual(first["revision_event_id"], self.cur.revisions[0]["id"])
        self.assertEqual(self.cur.revisions[0]["event_type"], "submitted")

        withdrawn = svc.withdraw_my_report(
            self.settings, self.actor, today, DailyReportWithdrawRequest(expected_update_time=first_report["update_time"])
        )
        draft = withdrawn["report"]
        self.assertTrue(withdrawn["withdrawn"])
        self.assertEqual(draft["status"], "draft")
        self.assertIsNone(draft["submitted_at"])
        self.assertEqual(draft["raw_text"], original)
        self.assertEqual(draft["completed_today"], original)
        self.assertNotEqual(draft["update_time"], first_report["update_time"])
        self.assertEqual([r["event_type"] for r in self.cur.revisions], ["submitted", "withdrawn"])
        self.assertEqual(withdrawn["revision_event_id"], self.cur.revisions[1]["id"])
        self.assertEqual(self.cur.revisions[0]["raw_content"], original)
        self.assertEqual(self.cur.revisions[1]["raw_content"], original)
        self.assertEqual(self.cur.revisions[1]["employee_id"], self.actor.id)
        self.assertEqual(self.cur.revisions[1]["report_date"].isoformat(), today)

        revised = original + "\n已补记家长回复，明天继续跟进。"
        saved = svc.save_my_draft(
            self.settings, self.actor, today,
            DailyReportSaveRequest(raw_text=revised, expected_update_time=draft["update_time"]),
        )
        self.assertEqual(saved["report"]["status"], "draft")
        self.assertEqual(len(self.cur.revisions), 2, "保存草稿不追加提交或撤回快照")
        resubmitted = svc.submit_my_report(
            self.settings, self.actor, today,
            DailyReportSaveRequest(raw_text=revised, expected_update_time=saved["report"]["update_time"]),
        )
        self.assertEqual(resubmitted["report"]["status"], "submitted")
        self.assertEqual(resubmitted["report"]["raw_text"], revised)
        self.assertEqual([r["event_type"] for r in self.cur.revisions], ["submitted", "withdrawn", "submitted"])
        self.assertEqual([r["raw_content"] for r in self.cur.revisions], [original, original, revised])
        self.assertEqual(len({r["id"] for r in self.cur.revisions}), 3)

    def test_withdraw_restricted_to_owner_today_submitted_and_current_revision(self):
        future = (svc._business_today(self.settings) + timedelta(days=1)).isoformat()
        today = svc._business_today(self.settings).isoformat()
        past = (svc._business_today(self.settings) - timedelta(days=1)).isoformat()

        historical = svc.submit_my_report(
            self.settings, self.actor, past, DailyReportSaveRequest(raw_text="过去日期已提交")
        )["report"]
        with self.assertRaises(ReportServiceError) as archived:
            svc.withdraw_my_report(
                self.settings, self.actor, past, DailyReportWithdrawRequest(expected_update_time=historical["update_time"])
            )
        self.assertEqual(archived.exception.code, 4090)
        self.assertEqual(svc.get_my_report(self.settings, self.actor, past)["status"], "submitted")
        self.assertEqual(len(self.cur.revisions), 1)

        draft = svc.save_my_draft(
            self.settings, self.actor, today, DailyReportSaveRequest(raw_text="尚未提交的草稿")
        )["report"]
        with self.assertRaises(ReportServiceError) as not_submitted:
            svc.withdraw_my_report(
                self.settings, self.actor, today, DailyReportWithdrawRequest(expected_update_time=draft["update_time"])
            )
        self.assertEqual(not_submitted.exception.code, 4090)
        self.assertEqual(svc.get_my_report(self.settings, self.actor, today)["status"], "draft")

        submitted = svc.submit_my_report(
            self.settings, self.actor, today,
            DailyReportSaveRequest(raw_text="今天的已提交原文", expected_update_time=draft["update_time"]),
        )["report"]
        other = make_actor(uid=9, name="其他员工")
        with self.assertRaises(ReportServiceError) as owner_only:
            svc.withdraw_my_report(
                self.settings, other, today, DailyReportWithdrawRequest(expected_update_time=submitted["update_time"])
            )
        self.assertEqual(owner_only.exception.code, 4090)
        with self.assertRaises(ReportServiceError) as stale:
            svc.withdraw_my_report(
                self.settings, self.actor, today, DailyReportWithdrawRequest(expected_update_time="stale-revision")
            )
        self.assertEqual(stale.exception.code, 4090)
        self.assertEqual(svc.get_my_report(self.settings, self.actor, today)["status"], "submitted")
        with self.assertRaises(ReportServiceError) as missing_revision:
            svc.withdraw_my_report(
                self.settings, self.actor, today, DailyReportWithdrawRequest(expected_update_time="   ")
            )
        self.assertEqual(missing_revision.exception.code, 4001)
        disabled = Actor(8, "停用账号", "employee", "employee", 1, "项目组", "disabled")
        with self.assertRaises(ReportServiceError) as disabled_actor:
            svc.withdraw_my_report(
                self.settings, disabled, today, DailyReportWithdrawRequest(expected_update_time=submitted["update_time"])
            )
        self.assertEqual(disabled_actor.exception.code, 4003)
        self.assertEqual(svc.get_my_report(self.settings, self.actor, today)["status"], "submitted")
        self.assertEqual(len(self.cur.revisions), 2, "仅past和today的两次成功提交留痕，拒绝操作不追加")


if __name__ == "__main__":
    unittest.main()
