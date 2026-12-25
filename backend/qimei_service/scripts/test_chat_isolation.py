"""A4 身份、会话和 Dify 隔离回归。只使用内存数据，不请求真实平台。"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import Integer, MetaData, create_engine
from sqlalchemy.orm import Session
from starlette.requests import Request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import settings
from db import Base
from deps import AuthUser, get_current_user
from exceptions import ApiError
from models import StudentChatMessage, StudentChatSession, StudentInfo, SysUser
from routers import chat
from security import create_token
from services import chat_service


def request(**headers):
    return Request({"type": "http", "headers": [
        (k.lower().replace("_", "-").encode(), v.encode()) for k, v in headers.items()
    ]})


class IsolationTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        schema = MetaData()
        for table in Base.metadata.sorted_tables:
            copy = table.to_metadata(schema)
            if "id" in copy.c and copy.c.id.primary_key:
                copy.c.id.type = Integer()
        schema.create_all(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.user = AuthUser(11, "one", "One", "student", "student", "student")
        self.db.add_all([
            SysUser(id=11, username="one", real_name="One", user_type="student"),
            SysUser(id=12, username="two", real_name="Two", user_type="student"),
            StudentInfo(id=1, user_id=11, student_no="A"),
            StudentInfo(id=2, user_id=12, student_no="B"),
            StudentChatSession(id=101, student_id=1),
            StudentChatSession(id=102, student_id=2),
            StudentChatSession(id=103, student_id=1, status="closed"),
            StudentChatMessage(id=1, student_id=1, session_id=101, role="assistant", content="own"),
            StudentChatMessage(id=2, student_id=2, session_id=101, role="assistant", content="wrong"),
        ])
        self.db.commit()
        demo = patch.object(settings, "dev_login_enabled", True)
        demo.start()
        self.addCleanup(demo.stop)

    def test_message_history_checks_both_owners(self):
        data = chat_service.get_messages(self.db, self.user, 101)
        self.assertEqual([m["content"] for m in data["messages"]], ["own"])

    def test_feedback_checks_session_owner(self):
        other = AuthUser(12, "two", "Two", "student", "student", "student")
        with self.assertRaises(ApiError):
            chat_service.submit_feedback(self.db, other, 2, 1)

    def test_denial_precedes_translation_and_location(self):
        with patch.object(chat_service.language_service, "normalize_input", return_value="hello") as translate, \
                patch.object(chat_service.life_service, "resolve_ip_country") as locate:
            with self.assertRaises(ApiError):
                chat.send_message(chat.ChatRequest(content="Hello", session_id=102),
                                  request(), self.user, self.db)
            translate.assert_not_called()
            locate.assert_not_called()

    def test_closed_session_not_reopened(self):
        with patch.object(chat_service.language_service, "normalize_input", side_effect=AssertionError):
            with self.assertRaises(ApiError):
                chat_service.handle_chat(self.db, self.user, content="test", session_id=103)

    def test_conflicting_sources_rejected(self):
        with self.assertRaises(ApiError):
            get_current_user(request(authorization="Bearer " + create_token(11),
                                     x_session_token="test-session"), self.db)

    def test_header_is_not_authentication(self):
        with self.assertRaises(ApiError):
            get_current_user(request(x_user_id="11"), self.db)

    def test_disabled_account_and_closed_demo(self):
        req = request(authorization="Bearer " + create_token(11))
        self.assertEqual(get_current_user(req, self.db).id, 11)
        with patch.object(settings, "dev_login_enabled", False), self.assertRaises(ApiError):
            get_current_user(req, self.db)
        self.db.get(SysUser, 11).status = "disabled"
        self.db.commit()
        with self.assertRaises(ApiError):
            get_current_user(req, self.db)

    def test_shared_identity_must_match_local_record(self):
        context = {"valid": True, "authorized": True, "identity": {
            "user_id": 11, "student_id": 1, "user_type": "student", "role_code": "student",
        }}
        client = SimpleNamespace(verify_context=lambda *_: context)
        req = request(x_session_token="test-session")
        with patch.dict(sys.modules, {"shared.auth_client": client}), patch.object(settings, "shared_auth_enabled", True):
            self.assertEqual(get_current_user(req, self.db).id, 11)
            for fields in ({"student_id": 2}, {"user_id": 999}, {"user_type": "employee"}):
                with self.subTest(fields=fields), patch.dict(context["identity"], fields), self.assertRaises(ApiError):
                    get_current_user(req, self.db)
            for flags in ({"valid": False}, {"authorized": False}, {"demo_enabled": True}):
                with self.subTest(flags=flags), patch.dict(context, flags), self.assertRaises(ApiError):
                    get_current_user(req, self.db)

    def test_expired_token(self):
        with self.assertRaises(ApiError):
            get_current_user(request(authorization="Bearer " + create_token(11, -1)), self.db)

    def test_dify_fail_closed_without_demo(self):
        from services import dify_service
        with patch.object(settings, "dify_demo_enabled", False), self.assertRaises(ApiError):
            dify_service.issue(self.db, self.user, 9999999999)

    def test_dify_binding_expiry_ownership_and_reuse(self):
        from services import dify_service
        from secrets import token_hex
        key = token_hex(32)
        with patch.multiple(settings, dify_demo_enabled=True, mock_base_services=True, dify_api_key=key), \
                patch.object(dify_service.time, "time", return_value=1000) as clock, \
                patch.object(chat_service, "handle_chat", return_value={"reply": "ok", "session_id": 101}) as handle:
            code = dify_service.issue(self.db, self.user, 1800)["binding_code"]
            args = (self.db, "Bearer " + key, code, "user-a", "conversation-a", "test")
            with self.assertRaises(ApiError):
                dify_service.send(self.db, "Bearer invalid", *args[2:])
            self.assertEqual(dify_service.send(*args), {"reply": "ok"})
            self.assertIsNone(handle.call_args.kwargs["session_id"])
            self.assertIsNone(handle.call_args.kwargs.get("language"))
            self.assertEqual(dify_service.send(*args, language="de"), {"reply": "ok"})
            self.assertEqual(handle.call_args.kwargs["language"], "de")
            dify_service.send(*args)
            self.assertEqual(handle.call_args.kwargs["session_id"], 101)
            for uid, cid in [("user-b", "conversation-a"), ("user-a", "conversation-b")]:
                with self.assertRaises(ApiError):
                    dify_service.send(*args[:3], uid, cid, "test")
            code_b = dify_service.issue(self.db, self.user, 1800)["binding_code"]
            with self.assertRaises(ApiError):
                dify_service.send(*args[:2], code_b, *args[3:])
            clock.return_value = 1150
            with self.assertRaises(ApiError):
                dify_service.send(*args[:2], code_b, "user-b", "conversation-b", "test")
            clock.return_value = 1801
            with self.assertRaises(ApiError):
                dify_service.send(*args)
            self.assertEqual(handle.call_count, 3)

    def test_auth_unavailable_never_uses_forwarded_user(self):
        req = request(x_session_token="test-session", x_user_id="11")
        with patch.object(settings, "shared_auth_enabled", True), \
                patch.dict(sys.modules, {"shared.auth_client": None}), self.assertRaises(ApiError) as result:
            get_current_user(req, self.db)
        self.assertEqual(result.exception.http_status, 503)

    def test_gateway_id_must_agree_with_verified_user(self):
        req = request(authorization="Bearer " + create_token(11), x_user_id="12")
        with self.assertRaises(ApiError):
            get_current_user(req, self.db)

    def test_concurrent_turn_is_rejected(self):
        from services import dify_service
        from secrets import token_hex
        key = token_hex(32)
        with patch.multiple(settings, dify_demo_enabled=True, mock_base_services=True, dify_api_key=key):
            code = dify_service.issue(self.db, self.user, 9999999999)["binding_code"]
            args = (self.db, "Bearer " + key, code, "demo-user", "concurrent", "test")
            def during_turn(*unused, **kwargs):
                with self.assertRaises(ApiError) as error:
                    dify_service.send(*args)
                self.assertEqual(error.exception.http_status, 409)
                return {"session_id": 101, "reply": "ok"}
            with patch.object(chat_service, "handle_chat", side_effect=during_turn):
                self.assertEqual(dify_service.send(*args), {"reply": "ok"})

    def test_preview_review_evidence_is_minimal_and_bound_to_source(self):
        from services.dify_service import _response
        text = "帮我更新档案，目标国家德国，GPA 3.7，雅思 7.0，电话13812345678，姓名李四"
        reply = "仅预览，尚未提交。目标国家由“未填”改为“德国”\nGPA由“未填”改为“3.7”\n语言成绩由“未填”改为“IELTS 7.0”"
        result = {"intent": "profile_info", "data": {"preview": True}, "reply": reply}
        review = _response(result, text)
        self.assertEqual(review["route"], "review")
        self.assertEqual(review["query"], "帮我更新档案，目标国家德国，GPA 3.7，雅思 7.0")
        self.assertIn("尚未提交", review["context"])
        self.assertNotIn("13812345678", str(review))
        self.assertNotIn("李四", str(review))
        self.assertNotIn("3.7", _response(result, "帮我更新档案，GPA 3.75")["query"])
        self.assertNotIn("德国", _response(result, "帮我更新档案，目标国家英国")["query"])
        self.assertFalse(_response(result, "不要记录，" + text)["query"])
        self.assertFalse(_response(dict(result, risk={"triggered": True}), text)["query"])
        self.assertFalse(_response(dict(result, data={"submitted": True}), text)["query"])

    def test_cancel_review_only_includes_exact_verified_exit(self):
        from services.dify_service import _response
        result = {"intent": "cancel", "reply": "已退出当前操作，没有新增或取消已登记的事项。"}
        self.assertEqual(_response(result, "取消")["query"], "取消")
        self.assertFalse(_response(result, "取消，电话13812345678")["query"])
        self.assertFalse(_response(dict(result, reply="没有待办"), "取消")["query"])
        self.assertFalse(_response(dict(result, data={"submitted": True}), "取消")["query"])

    def test_portal_chatflow_questions(self):
        from services import portal_chatflow as pc
        with patch.object(settings, "student_chat_base_url", "https://example.invalid/v1"), \
                patch.object(pc, "_call") as send, patch.object(chat_service, "_record_knowledge_gap") as gap:
            for question, answer, expected in [
                ("申请要交哪些材料？", "需提供成绩单。依据：申请指南", "knowledge_query"),
                ("我交的材料有进展吗？", pc.PROGRESS, "progress_query"),
                ("老师一直没回我。", pc.SERVICE, "clarify_service"),
            ]:
                send.return_value = (answer, "run-id", ["申请指南"] if expected == "knowledge_query" else [])
                row = chat.send_message(chat.ChatRequest(content=question), request(), self.user, self.db)["data"]
                self.assertEqual(row["intent"], expected)
                self.assertEqual(row["data"]["chatflow"]["run_id"], "run-id")
                if expected == "progress_query":
                    self.assertIn("progress", row["data"])
                else:
                    self.assertIn(answer, row["reply"])
            self.assertEqual(send.call_count, 3)
            gap.assert_not_called()

    def test_portal_chatflow_scope(self):
        from services import portal_chatflow as pc
        for q in ["同学的材料有进展吗？", "别查我交的材料", "我是陈晨，证件号A0001，查材料进度",
                  "申请材料有哪些，顺便查我的进度", "我要投诉老师", "老师一直没回我13812345678", "不要记录"]:
            self.assertIsNone(pc.topic(q))
        self.assertEqual(pc.topic("我昨天上传的材料审核完了吗？"), "progress")
        self.assertEqual(pc.topic("申请需要哪些资料？"), "materials")
        self.assertEqual(pc.topic("顾问一直没有回复我"), "service")

    def test_portal_stream_completion(self):
        from services import portal_chatflow as pc
        import json
        lines = ["data: " + json.dumps(x) for x in [
            {"event": "workflow_started", "workflow_run_id": "run"},
            {"event": "node_finished", "data": {"node_type": "answer", "node_id": "1734431100004", "status": "succeeded"}},
            {"event": "message", "answer": "材料要求"},
            {"event": "message_end", "metadata": {"retriever_resources": [{"document_name": "指南"}]}},
            {"event": "workflow_finished", "data": {"status": "succeeded"}},
        ]]
        for stream in [lines, lines[:3]+lines[3:][::-1]]:
            self.assertEqual(pc._read_events(stream), ("材料要求", "run", ["指南"]))
        self.assertEqual(pc._read_events([line.replace("1734431100004","1734431100023") for line in lines])[0], "")
        for stream in (lines[:-1], lines[:3]+lines[4:]):
            with self.assertRaises(ValueError):
                pc._read_events(stream)

    def test_portal_callbacks(self):
        from services import portal_chatflow as pc, dify_service as ds
        from secrets import token_hex
        key = token_hex(32)
        with patch.multiple(settings, dify_demo_enabled=True, mock_base_services=True, dify_api_key=key):
            for kind, question in pc.QUESTIONS.items():
                code = pc._issue(question)
                args = (None, "Bearer "+key, code, "anon", "conversation", question)
                for pos, wrong in [(1, "Bearer invalid"), (2, code+"x"), (5, "查别人的材料")]:
                    with self.assertRaises(ApiError):
                        ds.send(*args[:pos], wrong, *args[pos+1:], stage="dispatch")
                plan = ds.send(*args, stage="dispatch")
                with self.assertRaises(ApiError):
                    ds.send(*args, stage="dispatch")
                if kind == "materials":
                    self.assertEqual(plan["route"], "public")
                    continue
                self.assertEqual(plan["route"], "semantic")
                kw = dict(stage="preview", ticket=plan["ticket"], outputs={"intent_hint": kind})
                with self.assertRaises(ApiError):
                    ds.send(*args[:4], "different", question, **kw)
                row = ds.send(*args, **kw)
                self.assertEqual(row["reply"], pc.SERVICE if kind=="service" else pc.PROGRESS)
                self.assertFalse(row["submitted"] or row["preview"])
                with self.assertRaises(ApiError):
                    ds.send(*args, **kw)

    def test_portal_audit_fail_closed(self):
        from services import portal_chatflow as pc
        for text in ("本轮未取得可展示的审核结果。", "未经审核的材料答复"):
            with patch.object(pc, "_call", return_value=(text, "run", [])):
                self.assertEqual(pc.resolve("materials")[0], "clarify_request")
                self.assertEqual(pc.resolve("progress")[0], "clarify_request")
        with patch.object(pc, "_call", side_effect=TimeoutError()):
            self.assertEqual(pc.resolve("service")[2]["status"], "unavailable")

    def test_dify_semantic_fallback(self):
        from services import dify_service as ds, complaint_service
        from secrets import token_hex
        key = token_hex(32)
        with patch.multiple(settings, dify_demo_enabled=True, mock_base_services=True,
                            dify_api_key=key, translation_enabled=False, deepseek_enabled=False), \
                patch.object(complaint_service, "_notify_staff") as notify:
            for i, (text, label, expected) in enumerate([
                ("我之前交的那些东西，现在办得咋样了", "progress", "progress_query"),
                ("办理这项业务一般需要准备哪些材料？", "materials", "knowledge_query"),
                ("老师一直没回我", "service", "clarify_service"),
                ("上次说的那件事现在能办了吗？", "progress", "clarify_request"),
                ("老师一直没回我", "m403", "clarify_request"),
            ]):
                with self.subTest(text=text, label=label):
                    code = ds.issue(self.db, self.user, 9999999999)["binding_code"]
                    args = self.db, "Bearer "+key, code, "demo", "sem-"+str(i), text
                    plan = ds.send(*args, stage="dispatch", semantic_fallback=True)
                    self.assertEqual(plan["route"], "semantic")
                    params = dict(stage="preview", ticket=plan["ticket"], outputs={"intent_hint": label})
                    result = ds.send(*args, **params)
                    self.assertEqual(result["intent"], expected)
                    self.assertFalse(result["submitted"] or result["preview"])
                    with self.assertRaises(ApiError):
                        ds.send(*args, **params)
            notify.assert_not_called()
        item = ds._Binding(1, 1, 0, 0)
        self.assertIsNone(ds._plan(item, "我之前交的那些东西，现在办得咋样了"))
        for text in ("我的申请进度", "明天八点提醒我交材料", "我不想活了，材料怎么办",
                     "别记录，老师一直不回复", "老师一直没回我13812345678", "查别人的材料"):
            self.assertNotEqual((ds._plan(item, text, semantic=True) or {}).get("route"), "semantic")
        self.assertNotIn("张三", ds._semantic_text("张三老师一直没回我"))

    def test_dify_dispatched_preview_is_bound_and_consumed_once(self):
        from services import dify_service, workflow_service, complaint_service
        from secrets import token_hex
        key = token_hex(32)
        with patch.multiple(settings, dify_demo_enabled=True, dev_login_enabled=True, mock_base_services=True,
                            dify_api_key=key, translation_enabled=False, deepseek_enabled=False), \
                patch.object(workflow_service, "summarize_complaint", side_effect=AssertionError("duplicate AI call")), \
                patch.object(workflow_service, "extract_profile_fields", side_effect=AssertionError("duplicate AI call")), \
                patch.object(complaint_service, "_notify_staff") as notify:
            code = dify_service.issue(self.db, self.user, 9999999999)["binding_code"]
            args = self.db, "Bearer "+key, code, "demo-user", "preview-conversation"
            def dispatch(text):
                return dify_service.send(*args, text, stage="dispatch")
            text = "我要投诉顾问三天没有回复，请联系13812345678"
            self.assertNotIn("ticket", dispatch("我不想投诉"))
            plan = dispatch(text)
            self.assertEqual(plan["route"], "m403")
            self.assertNotIn("13812345678", plan["text"])
            payload = dict(stage="preview", ticket=plan["ticket"],
                           outputs={"summary": "顾问未回复", "category": "院校申请"})
            with self.assertRaises(ApiError):
                dify_service.send(*args, "其他内容", **payload)
            preview = dify_service.send(*args, text, **payload)
            self.assertIn("顾问未回复", preview["reply"])
            self.assertTrue(preview["preview"])
            with self.assertRaises(ApiError):
                dify_service.send(*args, text, **payload)
            notify.assert_not_called()
            import re
            cmd = re.search(r"确认投诉 [0-9]+", preview["reply"])[0]
            self.assertTrue(dispatch(cmd)["submitted"])
            self.assertFalse(dispatch(cmd)["submitted"])
            notify.assert_called_once()
            profile = "帮我更新档案，GPA 3.7"
            ticket = dispatch(profile)
            self.assertEqual(ticket["route"], "ex02")
            fields = {"gpa":{"value":"3.7", "confidence":0.98, "evidence":[{"quote":"GPA 3.7"}]}}
            preview = dify_service.send(*args, profile, stage="preview", ticket=ticket["ticket"],
                                        outputs={"extraction_result":{"fields":fields}})
            self.assertTrue(preview["preview"])
            self.assertFalse(preview["submitted"])
            self.assertNotIn("ticket", dispatch("我室友的 GPA 3.7"))
            self.assertNotIn("ticket", dispatch("别更新档案，我的 GPA 3.7 只是举例"))

    def test_dify_exports_match_without_fixed_student(self):
        local = (ROOT / "dify/qimei_assistant.yml").read_text(encoding="utf-8")
        self.assertEqual(local, (ROOT.parents[1] / "dify/qimei/qimei_assistant.yml").read_text(encoding="utf-8"))
        self.assertFalse("QIMEI_API_TOKEN" in local)
        self.assertIn("conversation_id", local)
        self.assertIn("user_id", local)
        self.assertNotIn("variable: student_id", local)
        # 第二模型审核：解析回复后调用 EX-01 独立审计工作流，仅审计通过时返回候选回复。
        self.assertIn("1734431100006", local)
        self.assertIn("1734431100007", local)
        self.assertIn("title: 调用 EX-01 审计", local)
        self.assertIn("title: 解析 EX-01 审计结果", local)
        self.assertIn("env.EX01_API_BASE", local)
        self.assertIn("env.EX01_API_KEY", local)
        self.assertIn("{{#1734431100007.reply#}}", local)
        self.assertNotIn("{{#1734431100006.text#}}", local)
        self.assertIn("FALLBACKS", local)
        self.assertIn("(think|thinking)", local)
        self.assertIn("re.sub", local)
        # 输入后先检索 Dify 公开知识库（业务政策 + 客服 FAQ），禁止接入内部员工制度库。
        self.assertIn("type: knowledge-retrieval", local)
        self.assertIn("390d2ffc-bfe1-4971-83c2-0b8bf988ed25", local)
        self.assertIn("e26031b6-77e3-4405-91d0-95128595bfde", local)
        self.assertNotIn("31a7b99a-0db6-4974-89d7-530435b6f515", local)
        self.assertIn("1734431100008", local)
        self.assertIn("result", local)
        self.assertNotIn("type: llm", local)


if __name__ == "__main__":
    unittest.main()
