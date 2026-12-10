"""Treasurer desk: roster lookup by student ID and Excel import into the ปี tabs.

Layout of every ปี tab: A = student ID, B = name, C = status, D.. = one column per
installment, last column = the student's running total (a plain number, not a formula).
"""
import io
import re
from decimal import Decimal

from slip_review import money, write

TABS = ["ปี1", "ปี2", "ปี3", "ปี4"]
PREFIX = re.compile(r"^(นาย|นางสาว|นาง|น\.ส\.|ด\.ช\.|ด\.ญ\.)\s*")


def name_key(name):
    """Compare names ignoring title prefix, line breaks and all spacing."""
    first_line = str(name or "").split("\n")[0].strip()
    return re.sub(r"\s+", "", PREFIX.sub("", first_line))


def display_name(name):
    return re.sub(r"\s+", " ", PREFIX.sub("", str(name or "").split("\n")[0].strip()))


def id_key(value):
    """Student IDs may arrive as text, int or float (Excel)."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return re.sub(r"\s+", "", str(value if value is not None else ""))


def header_key(text):
    return re.sub(r"\s+", "", str(text or ""))


def student_rows(values):
    """(row_number_1_based, record) for real student rows (skips header/summary/blank)."""
    for idx, row in enumerate(values[1:], start=2):
        if len(row) < 2 or not str(row[1]).strip() or "รวม" in str(row[1]):
            continue
        yield idx, row


def find_by_id(tabs, student_id, name=None):
    """tabs: {year: (worksheet, values)}. Returns portal-style matches
    [(year, ws, row, record, headers)] for every tab where this ID appears."""
    wanted = id_key(student_id)
    matches = []
    for year in TABS:
        if year not in tabs:
            continue
        ws, values = tabs[year]
        if not values:
            continue
        found = [(r, rec) for r, rec in student_rows(values) if id_key(rec[0]) == wanted]
        if len(found) > 1:
            raise LookupError(f"รหัส {wanted} ซ้ำกันในชีต {year} กรุณาแก้ในชีตก่อน")
        if found:
            row, record = found[0]
            if name is not None and name_key(record[1]) != name_key(name):
                raise PermissionError("ชื่อไม่ตรงกับรหัสนักศึกษาในทะเบียน")
            matches.append((year, ws, row, record, values[0]))
    if not matches:
        raise LookupError(f"ไม่พบรหัสนักศึกษา {wanted} ในชีตปี1-ปี4")
    return matches


def roster(tabs, account_fn, config):
    """One entry per student ID with every installment across all tabs."""
    people = {}
    order = []
    for year in TABS:
        if year not in tabs:
            continue
        ws, values = tabs[year]
        for row, record in student_rows(values):
            sid = id_key(record[0])
            if not sid:
                continue
            if sid not in people:
                people[sid] = {"student_id": sid, "name": display_name(record[1]), "matches": []}
                order.append(sid)
            people[sid]["matches"].append((year, ws, row, record, values[0]))
    result = []
    for sid in order:
        person = people.pop(sid)
        try:
            acct = account_fn(person["matches"], config)
        except ValueError:
            acct = {"periods": [], "paid": 0, "due": 0, "error": "มีช่องยอดเงินที่ไม่ใช่ตัวเลข ตรวจในชีต"}
        result.append({"student_id": sid, "name": person["name"], **acct})
    return result


# ---------- Excel import ----------

def read_workbook(raw):
    """Return {year: rows} from an .xlsx, using the sheet names ปี1..ปี4."""
    from openpyxl import load_workbook
    try:
        book = load_workbook(io.BytesIO(raw), data_only=True, read_only=True)
    except Exception as exc:  # openpyxl raises many types for a bad file
        raise ValueError("เปิดไฟล์ไม่ได้ กรุณาใช้ไฟล์ .xlsx") from exc
    tabs = {}
    for ws in book.worksheets:
        title = header_key(ws.title)
        if title in TABS:
            tabs[title] = [["" if v is None else v for v in row] for row in ws.iter_rows(values_only=True)]
    book.close()
    if not tabs:
        raise ValueError("ไม่พบแท็บชื่อ ปี1 ปี2 ปี3 หรือ ปี4 ในไฟล์")
    return tabs


def _number(value):
    if value in ("", None):
        return Decimal(0)
    if isinstance(value, (int, float)):
        return money(round(float(value), 2))
    return money(str(value).strip())


def import_plan(live, upload):
    """Compare the uploaded workbook against the live sheet.

    live: {year: (ws, values, formulas)}; upload: {year: rows}.
    Only installment cells of students already in the sheet (matched by ID) change.
    """
    changes, problems, notes = [], [], []
    for year in TABS:
        if year not in upload:
            continue
        if year not in live:
            notes.append(f"ไม่มีแท็บ {year} ในชีต ข้ามไป")
            continue
        ws, values, formulas = live[year]
        headers = values[0]
        up_rows = upload[year]
        if not up_rows:
            continue
        up_headers = {header_key(h): i for i, h in enumerate(up_rows[0]) if header_key(h)}
        month_cols = list(range(3, len(headers) - 1))  # 0-based, excluding running total
        mapped = {c: up_headers.get(header_key(headers[c])) for c in month_cols}
        missing = [str(headers[c]).strip() for c, u in mapped.items() if u is None]
        if missing:
            notes.append(f"{year}: ไฟล์ไม่มีคอลัมน์ {', '.join(missing)} — ไม่แตะคอลัมน์นี้")
        live_rows = {}
        for row, record in student_rows(values):
            live_rows.setdefault(id_key(record[0]), []).append((row, record))
        seen = set()
        for up in up_rows[1:]:
            if len(up) < 2 or not str(up[1]).strip() or "รวม" in str(up[1]):
                continue
            sid = id_key(up[0])
            if not sid:
                continue
            if sid in seen:
                problems.append(f"{year}: รหัส {sid} ซ้ำในไฟล์ ข้ามไป")
                continue
            seen.add(sid)
            hits = live_rows.get(sid, [])
            if len(hits) != 1:
                problems.append(f"{year}: รหัส {sid} ({display_name(up[1])}) " +
                                ("ไม่มีในชีต — เพิ่มแถวในชีตก่อน" if not hits else "ซ้ำในชีต"))
                continue
            row, record = hits[0]
            for c, u in mapped.items():
                if u is None:
                    continue
                try:
                    new = _number(up[u] if u < len(up) else "")
                except ValueError:
                    problems.append(f"{year} {display_name(record[1])} {str(headers[c]).strip()}: ค่าในไฟล์ไม่ใช่ตัวเลข")
                    continue
                try:
                    old = _number(record[c] if c < len(record) else "")
                except ValueError:
                    problems.append(f"{year} {display_name(record[1])} {str(headers[c]).strip()}: ค่าในชีตไม่ใช่ตัวเลข")
                    continue
                if new == old:
                    continue
                formula_row = formulas[row - 1] if row - 1 < len(formulas) else []
                if c < len(formula_row) and str(formula_row[c]).startswith("="):
                    problems.append(f"{year} {display_name(record[1])} {str(headers[c]).strip()}: ช่องนี้เป็นสูตร ไม่แก้ให้")
                    continue
                changes.append({"year": year, "row": row, "column": c + 1, "student_id": sid,
                                "name": display_name(record[1]), "month": str(headers[c]).strip(),
                                "old": float(old), "new": float(new), "decrease": new < old,
                                "blank_before": not str(record[c] if c < len(record) else "").strip()})
    return {"changes": changes, "problems": problems, "notes": notes}


def import_requests(live, changes):
    """Sheets batchUpdate requests for the chosen changes, plus running totals."""
    requests, touched = [], {}
    for ch in changes:
        ws, values, formulas = live[ch["year"]]
        if ch["new"] == "":  # restore a cell that was empty before
            requests.append({"updateCells": {"start": {"sheetId": ws.id, "rowIndex": ch["row"] - 1, "columnIndex": ch["column"] - 1},
                                             "rows": [{"values": [{}]}], "fields": "userEnteredValue"}})
        else:
            requests.append(write(ws.id, ch["row"] - 1, ch["column"] - 1, [ch["new"]]))
        touched.setdefault((ch["year"], ch["row"]), {})[ch["column"] - 1] = Decimal(str(ch["new"] or 0))
    for (year, row), new_cells in touched.items():
        ws, values, formulas = live[year]
        headers, record = values[0], values[row - 1]
        total_col = len(headers) - 1
        formula_row = formulas[row - 1] if row - 1 < len(formulas) else []
        if total_col < len(formula_row) and str(formula_row[total_col]).startswith("="):
            continue
        running = Decimal(0)
        for c in range(3, total_col):
            running += new_cells[c] if c in new_cells else _number(record[c] if c < len(record) else "")
        requests.append(write(ws.id, row - 1, total_col, [float(running)]))
    return requests


# ---------- Undo ----------

def undo_plan(live, cells):
    """cells: [{year,row,column,before,after}] recorded when the entry was saved.
    Refuses if any cell no longer holds the value that entry wrote (someone edited it since)."""
    changes = []
    for cell in cells:
        year = cell["year"]
        if year not in live:
            raise ValueError(f"ไม่พบแท็บ {year} ในชีต")
        ws, values, formulas = live[year]
        row, col = cell["row"], cell["column"]
        record = values[row - 1] if row - 1 < len(values) else []
        try:
            now = _number(record[col - 1] if col - 1 < len(record) else "")
        except ValueError:
            now = None
        if now is None or now != money(cell["after"]):
            month = str(values[0][col - 1]).strip() if col - 1 < len(values[0]) else str(col)
            raise ValueError(f"ช่อง {year} {month} ของ {display_name(record[1]) if len(record) > 1 else ''} "
                             f"ถูกแก้หลังบันทึกแล้ว ยกเลิกอัตโนมัติไม่ได้ กรุณาแก้ในชีตเอง")
        before = cell["before"]
        changes.append({"year": year, "row": row, "column": col,
                        "new": "" if before in ("", None) else float(money(before))})
    return changes
