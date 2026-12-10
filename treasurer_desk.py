"""Treasurer desk: roster lookup by student ID and Excel import into the ปี tabs.

Layout of every ปี tab: A = student ID, B = name, C = status, D.. = one column per
installment, last column = the student's running total (a plain number, not a formula).
"""
import io
import re
from decimal import Decimal

from slip_review import money, write

TABS = ["ปี1", "ปี2", "ปี3", "ปี4"]
EXPENSE_TAB = "รายจ่าย"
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
                people[sid] = {"student_id": sid, "name": display_name(record[1]), "matches": [], "note": ""}
                order.append(sid)
            people[sid]["matches"].append((year, ws, row, record, values[0]))
            status = re.sub(r"^\d+\s*:\s*", "", str(record[2] if len(record) > 2 else "").strip())
            if status:
                people[sid]["note"] = status  # latest year wins
    result = []
    for sid in order:
        person = people.pop(sid)
        try:
            acct = account_fn(person["matches"], config)
        except ValueError:
            acct = {"periods": [], "paid": 0, "due": 0, "error": "มีช่องยอดเงินที่ไม่ใช่ตัวเลข ตรวจในชีต"}
        result.append({"student_id": sid, "name": person["name"], "note": person["note"], **acct})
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
        if title in TABS or title == EXPENSE_TAB:
            tabs[title] = [["" if v is None else v for v in row] for row in ws.iter_rows(values_only=True)]
    book.close()
    if not tabs:
        raise ValueError("ไม่พบแท็บชื่อ ปี1–ปี4 หรือ รายจ่าย ในไฟล์")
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


# ---------- Budget comparison (file vs sheet) ----------

def _num(value):
    """Lenient number for comparisons: accepts ฿, commas and blanks."""
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"[^\d.\-]", "", str(value or ""))
    try:
        return float(text) if text not in ("", "-", ".") else 0.0
    except ValueError:
        return 0.0


def _blank(row):
    return not any(str(c).strip() for c in row)


def ledger_summary(rows):
    """Budget, expense total and line items from a รายจ่าย tab (sheet or Excel)."""
    from ledger import field_for
    rows = [list(r) for r in rows]
    while rows and _blank(rows[-1]):
        rows.pop()
    if len(rows) < 2:
        return None
    fields = [field_for(str(h)) for h in rows[0]]
    desc_i = fields.index("description") if "description" in fields else 0
    amt_i = fields.index("amount") if "amount" in fields else 3
    cat_i = fields.index("category") if "category" in fields else None
    footer = rows[-1]
    has_footer = not any(str(c).strip() for c in footer[:2])
    body = rows[1:-1] if has_footer else rows[1:]
    items = []
    for r in body:
        desc = str(r[desc_i]).strip() if desc_i < len(r) else ""
        amount = _num(r[amt_i]) if amt_i < len(r) else 0.0
        if desc or amount:
            items.append({"description": desc, "amount": amount,
                          "category": str(r[cat_i]).strip() if cat_i is not None and cat_i < len(r) else ""})
    item_total = round(sum(i["amount"] for i in items), 2)
    budget_rows = round(sum(_num(r[2]) for r in body if len(r) > 2), 2)

    def footer_value(i, fallback):
        # A formula saved without a calculated value reads as empty: use the row sum instead.
        if not has_footer or len(footer) <= i or str(footer[i]).strip() in ("", "None"):
            return fallback
        return _num(footer[i])
    budget = footer_value(2, budget_rows)
    expense = footer_value(3, item_total)
    return {"budget": budget, "expense": expense, "item_total": item_total, "items": items}


def collected(rows):
    """Money recorded in installment columns of one ปี tab."""
    if not rows:
        return 0.0
    width = len(rows[0])
    return round(sum(_num(r[c]) for _, r in student_rows(rows) for c in range(3, width - 1) if c < len(r)), 2)


def budget_compare(sheet_ledger, sheet_years, file_tabs):
    """Side-by-side figures and the expense lines that differ."""
    lines = []

    def add(label, a, b):
        lines.append({"label": label, "sheet": a, "file": b,
                      "match": a is None or b is None or abs(a - b) < 0.005})

    file_ledger = ledger_summary(file_tabs[EXPENSE_TAB]) if EXPENSE_TAB in file_tabs else None
    if file_ledger and sheet_ledger:
        add("งบประมาณ", sheet_ledger["budget"], file_ledger["budget"])
        add("รายจ่ายรวม", sheet_ledger["expense"], file_ledger["expense"])
        add("คงเหลือ", round(sheet_ledger["budget"] - sheet_ledger["expense"], 2),
            round(file_ledger["budget"] - file_ledger["expense"], 2))
        add("จำนวนรายการรายจ่าย", float(len(sheet_ledger["items"])), float(len(file_ledger["items"])))
    years_in_file = [y for y in TABS if y in file_tabs]
    for y in years_in_file:
        add(f"เงินที่เก็บได้ {y}", sheet_years.get(y), collected(file_tabs[y]))
    if len(years_in_file) > 1:
        add("เงินที่เก็บได้รวม (ปีที่มีในไฟล์)", round(sum(sheet_years.get(y) or 0 for y in years_in_file), 2),
            round(sum(collected(file_tabs[y]) for y in years_in_file), 2))

    warnings = []
    for name, led in (("ชีต", sheet_ledger), ("ไฟล์", file_ledger)):
        if led and abs(led["expense"] - led["item_total"]) >= 0.005:
            warnings.append(f"ใน{name} ยอดรวมท้ายตาราง ({led['expense']:,.2f}) ไม่เท่ากับผลบวกรายการจริง ({led['item_total']:,.2f})")

    expense_diff = []
    if file_ledger and sheet_ledger:
        def key(i):
            return header_key(i["description"])
        sheet_items = {}
        for i in sheet_ledger["items"]:
            sheet_items.setdefault(key(i), []).append(i)
        file_items = {}
        for i in file_ledger["items"]:
            file_items.setdefault(key(i), []).append(i)
        for k in list(dict.fromkeys(list(sheet_items) + list(file_items))):
            a, b = sheet_items.get(k, []), file_items.get(k, [])
            desc = (a or b)[0]["description"]
            sa, sb = round(sum(i["amount"] for i in a), 2), round(sum(i["amount"] for i in b), 2)
            if not a:
                expense_diff.append({"description": desc, "kind": "มีในไฟล์ ไม่มีในชีต", "sheet": None, "file": sb})
            elif not b:
                expense_diff.append({"description": desc, "kind": "มีในชีต ไม่มีในไฟล์", "sheet": sa, "file": None})
            elif abs(sa - sb) >= 0.005:
                expense_diff.append({"description": desc, "kind": "ยอดไม่ตรง", "sheet": sa, "file": sb})
    return {"lines": lines, "warnings": warnings, "expense_diff": expense_diff,
            "has_ledger": bool(file_ledger)}
