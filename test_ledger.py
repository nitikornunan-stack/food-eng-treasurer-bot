import unittest
from ledger import expense_requests, LedgerLayoutError


class ExpenseSheetTests(unittest.TestCase):
    def setUp(self):
        self.rows = [["วันที่", "รายละเอียดค่าใช้จ่าย", "หมวดหมู่", "ค่าใช้จ่าย"], ["1/12", "กระดาษ", "วัสดุ", "20"], ["2/12", "กาว", "วัสดุ", "10"], ["รวม", "", "100", "30"]]
        self.entry = {"date":"3/12", "description":"=ชื่อรายการ", "category":"วัสดุ", "amount":2.5}

    def test_literal_total(self):
        insert, write, update = expense_requests(9, self.rows, self.rows, self.entry)
        self.assertEqual(insert["insertDimension"]["range"]["startIndex"], 3)
        values = write["updateCells"]["rows"][0]["values"]
        self.assertEqual(values[1]["userEnteredValue"], {"stringValue":"=ชื่อรายการ"})
        self.assertEqual(update["updateCells"]["rows"][0]["values"][0]["userEnteredValue"]["numberValue"], 32.5)

    def test_formula_range(self):
        formulas = [*self.rows[:-1], ["รวม", "", 100, "=SUM(D2:D3)"]]
        insert, _ = expense_requests(9, self.rows, formulas, self.entry)
        self.assertEqual(insert["insertDimension"]["range"]["startIndex"], 2)

    def test_unknown_layout(self):
        with self.assertRaises(LedgerLayoutError):
            expense_requests(9, self.rows[:-1], self.rows[:-1], self.entry)
        with self.assertRaises(LedgerLayoutError):
            expense_requests(9, self.rows, [*self.rows[:-1], ["","","","=OTHER()"]], self.entry)

    def test_structured_table_keeps_footer_formula(self):
        rows = [["รายละเอียดค่าใช้จ่าย", "หมวดหมู่", "", "ค่าใช้จ่าย (บาท)", "วันที่"],
                ["กระดาษ", "วัสดุ", "", 20, "1/12"],
                ["", "", "", "", ""],
                ["", "", 100, 20]]
        formulas = [*rows[:-1], ["", "", "=SUM(ตาราง1[เงินเข้า])", "=SUM(ตาราง1[ค่าใช้จ่าย (บาท)])"]]
        table = {"tableId": "mock", "name": "ตาราง1",
                 "range": {"endColumnIndex": 5, "endRowIndex": 4},
                 "columnProperties": [{"columnIndex": 3, "columnName": "ค่าใช้จ่าย (บาท)"}]}
        append, = expense_requests(9, rows, formulas, self.entry, [table])
        command = append["appendCells"]
        self.assertEqual(command["tableId"], "mock")
        self.assertEqual(command["rows"][0]["values"][3]["userEnteredValue"], {"numberValue": 2.5})
        self.assertEqual(command["rows"][0]["values"][4]["userEnteredValue"], {"stringValue": "3/12"})
        table["range"]["endRowIndex"] = 3
        with self.assertRaises(LedgerLayoutError):
            expense_requests(9, rows, formulas, self.entry, [table])

    def test_missing_formula_row_fails_before_writing(self):
        with self.assertRaises(LedgerLayoutError):
            expense_requests(9, self.rows, self.rows[:-1], self.entry)
