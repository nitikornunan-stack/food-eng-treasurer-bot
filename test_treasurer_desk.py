import io
import unittest

from openpyxl import Workbook

import treasurer_desk as desk
import student_portal as portal


class WS:
    def __init__(self, ident):
        self.id = ident


HEAD = ["รหัสนักศึกษา", "ชื่อ-นามสกุล", "สถานะ", "สิงหาคม", "กันยายน ", "รวม"]
LIVE = [HEAD,
        ["6501", "นางสาวสมหญิง  ใจดี", "", "100", "", "100"],
        ["6502", "นายสมชาย รักเรียน", "", "", "", "0"],
        ["", "ยอดรวม", "", "100", "", "100"]]


def workbook(rows, title="ปี1"):
    book = Workbook()
    ws = book.active
    ws.title = title
    for row in rows:
        ws.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


class FindTests(unittest.TestCase):
    def setUp(self):
        self.tabs = {"ปี1": (WS(1), LIVE)}

    def test_id_lookup_ignores_spacing_and_prefix(self):
        m = desk.find_by_id(self.tabs, "6501", "สมหญิง ใจดี")
        self.assertEqual(m[0][2], 2)

    def test_wrong_name(self):
        with self.assertRaises(PermissionError):
            desk.find_by_id(self.tabs, "6501", "สมชาย รักเรียน")

    def test_unknown_id(self):
        with self.assertRaises(LookupError):
            desk.find_by_id(self.tabs, "9999")

    def test_roster(self):
        people = desk.roster(self.tabs, portal.account, {"ปี1": {4: 100, 5: 100}})
        self.assertEqual([p["student_id"] for p in people], ["6501", "6502"])
        self.assertEqual(people[0]["name"], "สมหญิง ใจดี")
        self.assertEqual(people[0]["due"], 100)
        self.assertEqual(people[1]["due"], 200)


class ImportTests(unittest.TestCase):
    def live(self, formulas=None):
        return {"ปี1": (WS(7), LIVE, formulas or LIVE)}

    def test_plan_and_requests(self):
        upload = desk.read_workbook(workbook([
            ["รหัสนักศึกษา", "ชื่อ", "สถานะ", "สิงหาคม", "กันยายน", "รวม"],
            [6501, "สมหญิง ใจดี", None, 100, 50, 999],
            [6502, "สมชาย", None, 0, None, None],
            [6599, "คนใหม่", None, 100, None, None],
        ]))
        plan = desk.import_plan(self.live(), upload)
        self.assertEqual([(c["student_id"], c["month"], c["new"]) for c in plan["changes"]], [("6501", "กันยายน", 50.0)])
        self.assertTrue(any("6599" in p for p in plan["problems"]))
        reqs = desk.import_requests(self.live(), plan["changes"])
        cells = [(r["updateCells"]["start"]["rowIndex"], r["updateCells"]["start"]["columnIndex"],
                  r["updateCells"]["rows"][0]["values"][0]["userEnteredValue"]["numberValue"]) for r in reqs]
        self.assertEqual(cells, [(1, 4, 50.0), (1, 5, 150.0)])

    def test_decrease_flagged(self):
        upload = desk.read_workbook(workbook([HEAD, ["6501", "x", "", "", "", ""]]))
        plan = desk.import_plan(self.live(), upload)
        self.assertEqual(len(plan["changes"]), 1)
        self.assertTrue(plan["changes"][0]["decrease"])

    def test_formula_cells_untouched(self):
        formulas = [row[:] for row in LIVE]
        formulas[1][4] = "=1+1"
        upload = desk.read_workbook(workbook([HEAD, ["6501", "x", "", 100, 50, ""]]))
        plan = desk.import_plan(self.live(formulas), upload)
        self.assertEqual(plan["changes"], [])
        self.assertTrue(plan["problems"])

    def test_bad_file(self):
        with self.assertRaises(ValueError):
            desk.read_workbook(b"PKnot really")
        with self.assertRaises(ValueError):
            desk.read_workbook(workbook([HEAD], title="Sheet1"))


class UndoTests(unittest.TestCase):
    def live(self):
        return {"ปี1": (WS(7), LIVE, LIVE)}

    def test_undo_restores_before(self):
        changes = desk.undo_plan(self.live(), [{"year": "ปี1", "row": 2, "column": 4, "before": 0, "after": 100}])
        self.assertEqual(changes, [{"year": "ปี1", "row": 2, "column": 4, "new": 0.0}])
        reqs = desk.import_requests(self.live(), changes)
        total = reqs[-1]["updateCells"]["rows"][0]["values"][0]["userEnteredValue"]["numberValue"]
        self.assertEqual(total, 0.0)

    def test_undo_restores_blank(self):
        changes = desk.undo_plan(self.live(), [{"year": "ปี1", "row": 3, "column": 4, "before": "", "after": 0}])
        reqs = desk.import_requests(self.live(), changes)
        self.assertEqual(reqs[0]["updateCells"]["rows"][0]["values"], [{}])

    def test_undo_refuses_after_later_edit(self):
        with self.assertRaises(ValueError):
            desk.undo_plan(self.live(), [{"year": "ปี1", "row": 2, "column": 4, "before": 0, "after": 50}])


class CompareTests(unittest.TestCase):
    LED = [["รายละเอียดค่าใช้จ่าย", "หมวดหมู่", "งบประมาณ", "ค่าใช้จ่าย (ทั้งหมด)"],
           ["พาน", "กิจกรรม", 1000, 300], ["โล่", "กิจกรรม", 0, 200], ["", "", "", ""],
           ["", "", 1000, 500]]

    def test_ledger_summary(self):
        s = desk.ledger_summary(self.LED)
        self.assertEqual((s["budget"], s["expense"], s["item_total"], len(s["items"])), (1000, 500, 500, 2))

    def test_uncalculated_footer_falls_back(self):
        rows = [r[:] for r in self.LED]
        rows[-1] = ["", "", None, None]
        s = desk.ledger_summary(rows)
        self.assertEqual((s["budget"], s["expense"]), (1000, 500))

    def test_compare_flags_differences(self):
        file_rows = [r[:] for r in self.LED]
        file_rows[2][3] = 250
        file_rows[-1][3] = 550
        out = desk.budget_compare(desk.ledger_summary(self.LED), {}, {"รายจ่าย": file_rows})
        bad = [l["label"] for l in out["lines"] if not l["match"]]
        self.assertEqual(bad, ["รายจ่ายรวม", "คงเหลือ"])
        self.assertEqual([(d["description"], d["kind"]) for d in out["expense_diff"]], [("โล่", "ยอดไม่ตรง")])


if __name__ == "__main__":
    unittest.main()
