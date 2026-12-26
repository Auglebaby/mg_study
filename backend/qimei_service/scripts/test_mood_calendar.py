"""心情日历只接收学生本人的主动输入，全部使用内存库。"""
import unittest
from datetime import datetime
from unittest.mock import patch

import test_service_receipts as fixture
from deps import AuthUser, require_student_user
from exceptions import ApiError
from models import StudentInfo, StudentMoodCheckin, StudentPsychRecord
from routers.psych import my_moods, save_my_mood
from services import care_preferences


class MoodTest(unittest.TestCase):
    def setUp(self):
        fixture.ReceiptTest.setUp(self)
        self.db.add(StudentInfo(id=2, user_id=22, student_no="S2"))
        self.db.commit()
        self.other = AuthUser(22, "two", "Two", "student", "student", "student")
        clock = patch("services.mood_calendar.now", return_value=datetime(2024, 3, 1, 1))
        self.clock = clock.start()
        self.addCleanup(clock.stop)

    def save(self, **kwargs):
        return save_my_mood({"date": "2024-03-01", "mood": "calm", **kwargs}, self.user, self.db)["data"]

    def read(self, month=None, who=None):
        return my_moods(month, who or self.user, self.db)["data"]

    def test_today_and_repeat(self):
        self.assertEqual(self.read()["items"], [])
        self.save(reason="study")
        self.save(mood="happy")
        self.save(mood="happy")
        self.assertEqual(self.read()["items"], [{"date":"2024-03-01", "mood":"happy", "reason":None}])
        self.assertEqual(self.db.query(StudentMoodCheckin).count(), 1)
        self.assertEqual(self.db.query(StudentPsychRecord).count(), 0)
        self.post.assert_not_called()

    def test_account_isolation(self):
        self.save()
        self.assertEqual(self.read(who=self.other)["items"], [])
        for role in ("employee", "guardian"):
            with self.assertRaises(ApiError):
                require_student_user(AuthUser(9, role, "X", role, role, role))
        with self.assertRaises(ApiError):
            self.read(who=AuthUser(99,"unknown","X","student","student","student"))

    def test_zone_leap_day_and_stale_form(self):
        care_preferences.save(self.db, self.student, {"timezone":"America/New_York"})
        self.assertEqual(self.read()["today"], "2024-02-29")
        with self.assertRaises(ApiError) as exc:
            self.save()
        self.assertEqual(exc.exception.http_status,409)
        self.save(date="2024-02-29", reason="sleep")
        self.clock.return_value = datetime(2024,3,1,14)
        self.assertEqual(self.read()["items"], [])
        self.assertEqual(self.read("2024-02")["items"][0]["reason"], "sleep")

    def test_skip_and_restore_with_quiet_hours(self):
        from routers.psych import update_care_preferences, care_preferences as get_prefs
        result = update_care_preferences({"timezone":"Europe/Berlin", "quiet_start":22,
                                          "quiet_end":8, "skip_today":True}, self.user, self.db)["data"]
        self.assertTrue(result["skipping_today"])
        self.assertEqual(result["timezone"],"Europe/Berlin")
        self.assertGreater(result["recall_days"],0)
        self.assertIsInstance(result["recall_enabled"],bool)
        update_care_preferences({"skip_today":False}, self.user, self.db)
        saved = get_prefs(self.user, self.db)["data"]
        self.assertFalse(saved["skipping_today"])
        self.assertEqual((saved["quiet_start"],saved["quiet_end"]), (22,8))
        self.assertIsNone(get_prefs(self.other, self.db)["data"]["quiet_start"])

    def test_no_extra_fields_or_backfill(self):
        for data in ({"mood": []}, {"mood":"risk"}, {"reason":"private text"},
                     {"reason": {}}, {"date":"2024-02-29"}, {"student_id":2}, {"score":1}):
            with self.subTest(data=data), self.assertRaises(ApiError):
                self.save(**data)
        for value in ("2024-00", "2024-13", "", "2024-1", "bad"):
            with self.assertRaises(ApiError):
                self.read(value)
        self.assertEqual(self.read()["items"], [])

if __name__ == "__main__":
    unittest.main()
