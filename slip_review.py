"""Treasurer-confirmed payments. Queue, allocations and transaction references live in Sheets."""
import hashlib
import json
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from fastapi import HTTPException
from gspread.exceptions import WorksheetNotFound

TITLE = "ตรวจสลิป"
HEADER = ["รหัส", "สถานะ", "ผู้โอนตามภาพ", "ยอดตามภาพ", "วันเวลาตามภาพ", "เดือนตามภาพ",
          "ผู้ชำระ", "เลขธุรกรรม", "ยอดยืนยัน", "การจัดสรร", "ยอดรอจัดสรร", "เวลายืนยัน", "เลขอ้างอิงตามภาพ", "งวดจากนักศึกษา"]


def queue(book, create=False):
    try:
        ws = book.worksheet(TITLE)
    except WorksheetNotFound:
        if not create:
            return None
        ident = int(uuid4().hex[:7], 16)
        book.batch_update({"requests": [
            {"addSheet": {"properties": {"sheetId": ident, "title": TITLE}}},
            write(ident, 0, 0, HEADER),
        ]})
        ws = book.worksheet(TITLE)
    if ws.row_values(1) not in (HEADER, HEADER[:-1], HEADER[:-2]):
        raise ValueError("หัวตารางตรวจสลิปไม่ตรงกับระบบ")
    return ws


def write(sheet_id, row, col, values):
    cells = [{"userEnteredValue": {"numberValue" if isinstance(v, (int, float)) else "stringValue": v}} for v in values]
    return {"updateCells": {"start": {"sheetId": sheet_id, "rowIndex": row, "columnIndex": col},
                            "rows": [{"values": cells}], "fields": "userEnteredValue"}}


def marker(prefix, value, sheet_id):
    name = prefix + hashlib.sha256(value.encode()).hexdigest()
    return {"addNamedRange": {"namedRange": {"name": name, "range": {
        "sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1, "startColumnIndex": 0, "endColumnIndex": 1}}}}


def student_declaration(row):
    return json.loads(row[13]) if len(row) > 13 and row[13] else None


def student_step(ws, row, declaration):
    version = declaration.get("version", 0)
    return marker("student_step_", f"{row[0]}:{row[1]}:{version}", ws.id)


def enqueue(book, image, slip):
    key = hashlib.sha256(image).hexdigest()
    ws = queue(book, True)
    if key in ws.col_values(1):
        return
    values = [key, "pending", slip.sender_name, slip.amount, slip.date_time, slip.month, "", "", "", "", "", "", slip.reference or ""]
    append = {"appendCells": {"sheetId": ws.id, "rows": write(ws.id, 0, 0, values)["updateCells"]["rows"],
                              "fields": "userEnteredValue"}}
    book.batch_update({"requests": [marker("receipt_", key, ws.id),
                                    write(ws.id, 0, 12, [HEADER[12]]), append]})


def money(value):
    try:
        num = Decimal(str(value or 0).replace(",", ""))
        if not num.is_finite() or num < 0 or num != num.quantize(Decimal(".01")):
            raise ValueError
        return num
    except (InvalidOperation, ValueError):
        raise ValueError("จำนวนเงินในชีตต้องเป็นจำนวนบาทและสตางค์")


def plan_payment(ws, row, col, amount, config, expected_name):
    vals = ws.row_values(row, value_render_option="UNFORMATTED_VALUE")
    formulas = ws.row_values(row, value_render_option="FORMULA")
    headers = ws.row_values(1)
    if len(vals) < 3 or vals[1].split("\n")[0].strip() != expected_name:
        raise ValueError("รายชื่อเปลี่ยน กรุณาโหลดรายการใหม่")
    special = any(x in str(vals[2]) for x in ("พ้นสภาพ", "ลาออก", "ถอนสภาพ", "ขาดการติดต่อ"))
    dues = config or {i: 100 for i in range(4, len(headers))}
    if col not in dues or col >= len(headers):
        raise ValueError("กรุณาเลือกงวดที่ต้องชำระ")
    left = money(amount)
    parts, requests = [], []
    paid = Decimal(0)
    for i in range(4,len(headers)):
        raw = vals[i-1] if i <= len(vals) else ""
        before = money(raw)
        paid += before
        if i not in dues or i < col or (special and raw == ""):
            continue
        delta = min(left, max(Decimal(0), money(dues[i])-before))
        if delta:
            if i <= len(formulas) and str(formulas[i-1]).startswith("="):
                raise ValueError("ช่องงวดมีสูตร กรุณาตรวจชีต")
            parts.append({"month": headers[i-1], "before": float(before), "amount": float(delta)})
            requests.append(write(ws.id, row-1, i-1, [float(before+delta)]))
            left -= delta
            paid += delta
    if not parts:
        raise ValueError("ไม่มีงวดค้างในช่วงที่เลือก กรุณาตรวจปีและงวด")
    if len(formulas) < len(headers) or not str(formulas[len(headers)-1]).startswith("="):
        requests.append(write(ws.id, row-1, len(headers)-1, [float(paid)]))
    return parts, float(left), requests
