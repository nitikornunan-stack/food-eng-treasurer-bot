"""The legacy expense sheet keeps its opening balance and total in footer C/D."""
import re
from math import isfinite


class LedgerLayoutError(ValueError):
    pass


def field_for(header):
    name = header.strip().lower()
    if "รายละเอียด" in name or "รายการ" in name or name == "description":
        return "description"
    if "ค่าใช้จ่าย" in name or name in ("cost", "amount", "รายจ่าย"):
        return "amount"
    if "หมวดหมู่" in name or name == "category":
        return "category"
    if "วันที่" in name or name == "date":
        return "date"


def footer_index(rows):
    if len(rows) >= 2 and len(rows[-1]) >= 4:
        footer = rows[-1]
        marked = any(str(cell).strip() in ("รวม", "ยอดรวม", "รวมทั้งหมด", "รวมทั้งสิ้น", "รวมค่าใช้จ่าย") for cell in footer[:2])
        # Older sheets can have a numeric-only summary underneath the detail rows.
        numeric_only = not any(str(cell).strip() for cell in footer[:2])
        if marked or numeric_only:
            try:
                if all(isfinite(float(str(v).replace(",", ""))) for v in footer[2:4]):
                    return len(rows) - 1
            except ValueError:
                pass
    raise LedgerLayoutError("ตรวจแถวสรุปท้ายชีตรายจ่ายไม่ได้ กรุณาตรวจหัวตารางและยอดในคอลัมน์ C/D")


def expense_requests(sheet_id, rows, formulas, entry, tables=()):
    footer = footer_index(rows)
    fields = [field_for(h) for h in rows[0]]
    if any(fields.count(key) != 1 for key in entry) or fields.index("amount") != 3:
        raise LedgerLayoutError("หัวตารางรายจ่ายไม่ตรงกับช่องวันที่ รายละเอียด หมวดหมู่ และยอดจ่ายในคอลัมน์ D")
    values = [cell(entry[key]) if key in entry else {} for key in fields]
    if footer >= len(formulas) or len(formulas[footer]) < 4:
        raise LedgerLayoutError("อ่านสูตรยอดรวมรายจ่ายไม่ได้ กรุณาโหลดชีตอีกครั้ง")
    total = str(formulas[footer][3]).strip()
    table = matching_expense_table(tables, footer, total)
    if table:
        width = table["range"]["endColumnIndex"]
        if any(fields.index(key) >= width for key in entry):
            raise LedgerLayoutError("ช่องรายจ่ายบางช่องอยู่นอกตารางในชีต")
        # Google Sheets chooses a free table row, expanding before the footer if needed.
        return [{"appendCells": {
            "tableId": table["tableId"],
            "rows": [{"values": values[:width]}],
            "fields": "userEnteredValue",
        }}]
    if tables:
        raise LedgerLayoutError("สูตรยอดจ่ายไม่ได้อ้างคอลัมน์ค่าใช้จ่ายในตารางที่รองรับ")
    # Insert inside the summed range so Sheets expands its formula automatically.
    formula = re.fullmatch(r"=SUM\(\$?D\$?2:\$?D\$?(\d+)\)", total, re.I)
    if total.startswith("=") and (not formula or int(formula[1]) != footer or footer < 3):
        raise LedgerLayoutError("กรุณาตรวจช่วงสูตรยอดรวมรายจ่ายก่อนบันทึก")
    index = footer - 1 if formula else footer
    insert = {"insertDimension":{"range":{"sheetId":sheet_id,"dimension":"ROWS","startIndex":index,"endIndex":index+1},"inheritFromBefore":False}}
    write = {"updateCells":{"start":{"sheetId":sheet_id,"rowIndex":index,"columnIndex":0},"rows":[{"values":values}],"fields":"userEnteredValue"}}
    requests = [insert, write]
    if not formula:
        updated = round(float(str(rows[footer][3]).replace(",", "")) + entry["amount"], 2)
        requests.append({"updateCells":{"start":{"sheetId":sheet_id,"rowIndex":footer+1,"columnIndex":3},"rows":[{"values":[cell(updated)]}],"fields":"userEnteredValue"}})
    return requests


def matching_expense_table(tables, footer, total):
    for table in tables:
        bounds = table["range"]
        if (
            bounds.get("startRowIndex", 0) != 0
            or bounds.get("startColumnIndex", 0) != 0
            or bounds["endRowIndex"] != footer + 1
        ):
            continue
        for column in table.get("columnProperties", []):
            if column.get("columnIndex") == 3:
                reference = f'=SUM({table["name"]}[{column["columnName"]}])'
                if reference.casefold() == total.casefold():
                    return table


def cell(value):
    kind = "numberValue" if isinstance(value, (int, float)) else "stringValue"
    return {"userEnteredValue": {kind: value}}
