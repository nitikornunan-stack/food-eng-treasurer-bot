import unittest
from datetime import datetime

import schedule
import student_portal as portal


class ScheduleTests(unittest.TestCase):
    now = datetime(2026, 12, 10)

    def test_starts(self):
        self.assertEqual(schedule.starts("ปี1", "สิงหาคม", 2024), (2024, 8))
        self.assertEqual(schedule.starts("ปี1", "กุมภาพันธ์ ", 2024), (2025, 2))
        self.assertEqual(schedule.starts("ปี2", "ตุลาคม และ พฤจิกายน", 2024), (2025, 10))
        self.assertEqual(schedule.starts("ปี3", "มีนาคม ", 2024), (2027, 3))
        self.assertIsNone(schedule.starts("ปี3", "ยอดรวม", 2024))

    def test_future(self):
        self.assertFalse(schedule.is_future("ปี3", "ธันวาคม", self.now, 2024))
        self.assertTrue(schedule.is_future("ปี3", "มกราคม", self.now, 2024))
        self.assertTrue(schedule.is_future("ปี4", "มิถุนายน", self.now, 2024))

    def test_account_skips_future(self):
        headers = ["id", "name", "status", "ธันวาคม", "มกราคม", "กุมภาพันธ์", "รวม"]
        record = ["1", "a", "", "", "", "100", "100"]
        acct = portal.account([("ปี3", None, 2, record, headers)], {"ปี3": {}}, self.now)
        self.assertEqual([(p["month"], p["due"]) for p in acct["periods"]], [("ธันวาคม", 100.0), ("กุมภาพันธ์", 0.0)])
        self.assertEqual(acct["due"], 100)


if __name__ == "__main__":
    unittest.main()
