"""M3-07 入职指引：契约校验、权限与未配置 fail-closed 单元测试。"""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from services import onboarding_assistant as svc
from services.report_permissions import Actor
from services.report_service import ReportServiceError


def actor(role="employee", uid=4):
    return Actor(uid, "测试员工", "admin" if role == "admin" else "employee", role, 1, "项目组", "normal")


def settings(**overrides):
    data = dict(
        dify_m3_07_base_url="https://example.invalid/v1",
        dify_m3_07_api_key="unit-test-not-a-real-key",
        dify_m3_07_timeout_seconds=30.0,
        dify_m3_07_insecure_tls=False,
    )
    data.update(overrides)
    return SimpleNamespace(**data)


def valid():
    return {
        "answer": "请按 HR 通知准备材料。",
        "citations": ["公司新人指南.docx"],
        "need_human_handoff": False,
        "handoff_summary": "",
    }


_UNSET = object()


def payload(obj=None, *, answer_type=_UNSET):
    raw = valid() if obj is None else obj
    value = json.dumps(raw, ensure_ascii=False) if answer_type is _UNSET else answer_type
    return {"workflow_run_id": "run-1", "data": {"id": "inner", "status": "succeeded", "outputs": {"answer": value}, "elapsed_time": 1.25, "total_tokens": 123}}


class OnboardingTests(unittest.TestCase):
    def test_good_answer_whitelisted_and_handoff_preserved(self):
        obj = valid()
        obj["citations"] = [" 公司新人指南.docx ", "公司新人指南.docx", "员工手册"]
        obj["need_human_handoff"] = True
        obj["handoff_summary"] = "请 HR 确认报销材料。"
        seen = {}

        def caller(cfg, query, who):
            seen.update(query=query, who=who)
            return payload(obj)

        result = svc.answer_onboarding_question(settings(), actor(), "  报销   需要什么材料？ ", workflow_caller=caller)
        self.assertEqual(seen["query"], "报销 需要什么材料？")
        self.assertEqual(result["citations"], ["公司新人指南.docx", "员工手册"])
        self.assertTrue(result["need_human_handoff"])
        self.assertEqual(result["workflow_run_id"], "run-1")
        self.assertEqual(result["elapsed_time"], 1.25)
        self.assertEqual(result["total_tokens"], 123)
        self.assertEqual(result["source"], "onboarding_guide")
        self.assertNotIn("raw", result)

    def test_invalid_contracts_are_rejected(self):
        cases = []
        for mutate in (
            lambda x: x.update(extra="no"),
            lambda x: x.pop("handoff_summary"),
            lambda x: x.update(answer="   "),
            lambda x: x.update(citations="not-a-list"),
            lambda x: x.update(citations=[""]),
            lambda x: x.update(citations=["a"] * 21),
            lambda x: x.update(need_human_handoff=1),
            lambda x: x.update(need_human_handoff="false"),
            lambda x: x.update(answer="x\x00"),
        ):
            obj = valid()
            mutate(obj)
            cases.append(obj)
        for obj in cases:
            with self.subTest(obj=obj):
                with self.assertRaises(ReportServiceError) as caught:
                    svc.answer_onboarding_question(settings(), actor(), "问题", workflow_caller=lambda *_: payload(obj))
                self.assertEqual(caught.exception.code, 4220)
        for raw in ("```json\n{}\n```", "not json", '{"answer":"a","answer":"b"}', None, 123, "[]"):
            with self.subTest(raw=raw):
                with self.assertRaises(ReportServiceError) as caught:
                    svc.answer_onboarding_question(settings(), actor(), "问题", workflow_caller=lambda *_: payload(answer_type=raw))
                self.assertEqual(caught.exception.code, 4220)

    def test_permission_checked_before_config_or_upstream_and_unconfigured_fails_closed(self):
        called = []
        def caller(*args):
            called.append(args)
            return payload()
        for role in ("student", "guest", None):
            with self.subTest(role=role):
                with self.assertRaises(ReportServiceError) as denied:
                    svc.answer_onboarding_question(settings(dify_m3_07_api_key=""), actor(role), "问题", workflow_caller=caller)
                self.assertEqual(denied.exception.code, 4003)
        self.assertEqual(called, [])
        for cfg in (settings(dify_m3_07_api_key=""), settings(dify_m3_07_base_url="http://plain.invalid/v1")):
            with self.subTest(cfg=cfg):
                with self.assertRaises(ReportServiceError) as unavailable:
                    svc.answer_onboarding_question(cfg, actor(), "问题", workflow_caller=caller)
                self.assertEqual(unavailable.exception.code, 4004)
        self.assertEqual(called, [])
        for cfg in (settings(dify_m3_07_timeout_seconds=0), settings(dify_m3_07_base_url="")):
            with self.assertRaises(ReportServiceError) as unavailable:
                svc.answer_onboarding_question(cfg, actor(), "问题", workflow_caller=caller)
            self.assertEqual(unavailable.exception.code, 4004)
        self.assertEqual(called, [])

    def test_bad_query_and_failed_upstream(self):
        for query in (" ", "\x00", "x" * 1001):
            with self.subTest(query=query):
                with self.assertRaises(ReportServiceError) as bad:
                    svc.answer_onboarding_question(settings(), actor(), query, workflow_caller=lambda *_: payload())
                self.assertEqual(bad.exception.code, 4220)
        failed = payload()
        failed["data"]["status"] = "failed"
        with self.assertRaises(ReportServiceError) as err:
            svc.answer_onboarding_question(settings(), actor(), "问题", workflow_caller=lambda *_: failed)
        self.assertEqual(err.exception.code, 5020)
        self.assertEqual(err.exception.data, {"available": True, "workflow_failed": True})
        for outputs in ({}, {"answer": "x", "extra": "y"}, {"other": "{}"}):
            p = payload()
            p["data"]["outputs"] = outputs
            with self.assertRaises(ReportServiceError) as err:
                svc.answer_onboarding_question(settings(), actor(), "问题", workflow_caller=lambda *_: p)
            self.assertEqual(err.exception.code, 4220)

    def test_kwargs_never_carry_client_identity_and_real_caller_not_called_when_unconfigured(self):
        cfg = settings(dify_m3_07_api_key="")
        with patch.object(svc, "_call_dify") as caller:
            with self.assertRaises(ReportServiceError):
                svc.answer_onboarding_question(cfg, actor(), "问题")
        caller.assert_not_called()


if __name__ == "__main__":
    unittest.main()
