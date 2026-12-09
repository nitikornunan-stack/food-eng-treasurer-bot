"""Synthetic worksheet adapter for the isolated hosted pilot."""
import copy
import os
from threading import Lock
from types import SimpleNamespace

import requests
from fastapi import HTTPException
from gspread.exceptions import WorksheetNotFound

from receipt_storage import SupabaseReceipts

STATE_FILE = "staging-workbook-v1.json"
NAME = "นักศึกษาทดสอบ ระบบ"
NUMBER = "000001"
UNAVAILABLE = "พื้นที่เก็บบัญชีจำลองไม่พร้อม กรุณาลองอีกครั้ง"


def add_pilot_students(data):
    students = (
        ("000002", "นักศึกษาทดลอง ภาคสนาม"),
        ("000003", "นักศึกษาทดสอบ อัตโนมัติ"),
    )
    for year, amounts in (("ปี1", ["50", "0", "50"]), ("ปี2", ["0", "0"])):
        rows = data["worksheets"][year]["rows"]
        enrolled = {row[0] for row in rows if row}
        rows.extend([number, name, "ปกติ", *amounts] for number, name in students if number not in enrolled)
    return data


def seed():
    return add_pilot_students({
        "worksheets": {
            "ปี1": {"id": 1, "rows": [
                ["รหัส", "ชื่อ", "สถานะ", "กันยายน", "ตุลาคม", "รวม"],
                [NUMBER, NAME, "ปกติ", "50", "0", "50"],
            ]},
            "ปี2": {"id": 2, "rows": [
                ["รหัส", "ชื่อ", "สถานะ", "มิถุนายน", "รวม"],
                [NUMBER, NAME, "ปกติ", "0", "0"],
            ]},
            "รายจ่าย": {"id": 3, "rows": [
                ["รายละเอียด", "หมวดหมู่", "งบประมาณ", "ค่าใช้จ่าย", "วันที่"],
                ["", "", "4200", "0"],
            ]},
        },
        "markers": [],
    })


class Worksheet:
    def __init__(self, table):
        self.id = table["id"]
        self.rows = table["rows"]

    def get_all_values(self, **_options):
        return copy.deepcopy(self.rows)

    def row_values(self, row, **_options):
        return self.rows[row - 1].copy()

    def col_values(self, col):
        return [row[col - 1] if len(row) >= col else "" for row in self.rows]

    def acell(self, _cell, **_options):
        return SimpleNamespace(value="=SUM(C2:C2)")


class StagingWorkbook:
    def __init__(self, receipts):
        bucket = os.getenv("STAGING_BOOK_BUCKET")
        if not isinstance(receipts, SupabaseReceipts) or bucket != "treasurer-pilot-state":
            raise RuntimeError("Staging requires its dedicated private receipt and state buckets")
        if receipts.bucket != "student-receipts-pilot":
            raise RuntimeError("Staging must use the pilot receipt bucket")
        self.url = f"{receipts.base}/{bucket}/{STATE_FILE}"
        self.read_url = f"{receipts.base}/authenticated/{bucket}/{STATE_FILE}"
        self.headers = receipts.headers
        self.data = None
        self.load_lock = Lock()

    def _read(self):
        try:
            with requests.get(self.read_url, headers=self.headers, timeout=(5, 20), allow_redirects=False) as response:
                if response.status_code in (400, 404):
                    error = response.json()
                    if error.get("message") == "Object not found":
                        return seed()
                if response.status_code != 200:
                    raise HTTPException(503, UNAVAILABLE)
                return add_pilot_students(response.json())
        except (requests.RequestException, ValueError) as exc:
            raise HTTPException(503, UNAVAILABLE) from exc

    def _current(self):
        if self.data is None:
            with self.load_lock:
                if self.data is None:
                    self.data = self._read()
        return self.data

    def worksheet(self, title):
        table = self._current()["worksheets"].get(title)
        if table is None:
            raise WorksheetNotFound(title)
        return Worksheet(table)

    def fetch_sheet_metadata(self, **_options):
        raise HTTPException(501, "การเพิ่มรายจ่ายไม่อยู่ในชุดทดสอบนี้")

    def batch_update(self, batch):
        changed = copy.deepcopy(self._current())
        tables = changed["worksheets"]
        marks = set(changed["markers"])
        for operation in batch["requests"]:
            kind, payload = next(iter(operation.items()))
            if kind == "addSheet":
                props = payload["properties"]
                tables[props["title"]] = {"id": props["sheetId"], "rows": []}
            elif kind == "addNamedRange":
                marker = payload["namedRange"]["name"]
                if marker in marks:
                    raise HTTPException(409, "รายการนี้ดำเนินการไปแล้ว กรุณาเปิดคิวใหม่")
                marks.add(marker)
            elif kind in ("updateCells", "appendCells"):
                start = payload.get("start", payload)
                target = next(t["rows"] for t in tables.values() if t["id"] == start["sheetId"])
                first = start.get("rowIndex", len(target))
                col = start.get("columnIndex", 0)
                for i, row in enumerate(payload["rows"], first):
                    while len(target) <= i:
                        target.append([])
                    values = [str(next(iter(cell["userEnteredValue"].values()))) for cell in row["values"]]
                    target[i].extend([""] * max(0, col + len(values) - len(target[i])))
                    target[i][col:col + len(values)] = values
            else:
                raise HTTPException(501, "คำสั่งนี้ไม่อยู่ในชุดทดสอบ")
        changed["markers"] = sorted(marks)
        headers = {**self.headers, "x-upsert": "true"}
        try:
            with requests.post(self.url, headers=headers, json=changed, timeout=(5, 20), allow_redirects=False) as response:
                if not 200 <= response.status_code < 300:
                    raise HTTPException(503, UNAVAILABLE)
        except requests.RequestException as exc:
            with self.load_lock:
                self.data = None
            raise HTTPException(503, UNAVAILABLE) from exc
        self.data = changed
