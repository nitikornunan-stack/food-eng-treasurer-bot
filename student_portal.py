"""Student payment declarations. Only the treasurer issues identity-bound access codes."""
import base64
import hashlib
import hmac
import json
import time

from fastapi import HTTPException
from pydantic import BaseModel, Field
from slip_review import money, write
import schedule

from receipt_storage import MAX_IMAGE, media_type


class Identity(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    student_id: str = Field(pattern=r"^[0-9]{6,16}$")


class Access(Identity):
    # Students now look up by student ID + name; the old treasurer-issued code is ignored.
    code: str = Field(default="", max_length=150)


class Portion(BaseModel):
    year: str
    column: int
    month: str
    amount: float = Field(gt=0, le=1000000, allow_inf_nan=False)


class Submission(Access):
    parts: list[Portion] = Field(min_length=1, max_length=100)
    amount: float = Field(gt=0, le=1000000, allow_inf_nan=False)
    image: str = Field(max_length=2800000)
    reference: str = Field(default="", max_length=120)


class Correction(Access):
    parts: list[Portion] = Field(min_length=1, max_length=100)


def sign(secret, name, student_id, expires):
    identity = " ".join(name.split())
    data = json.dumps(["student-v1", identity, student_id, expires], ensure_ascii=False).encode()
    return hmac.new(secret.encode(), data, hashlib.sha256).hexdigest()


def issue(secret, identity):
    expiry = int(time.time()) + 30 * 86400
    return f"{expiry}.{sign(secret, identity.name, identity.student_id, expiry)}"


def verify(secret, identity):
    expiry, _, sig = identity.code.partition(".")
    if not secret or not expiry.isascii() or not expiry.isdigit() or int(expiry) <= time.time() or not sig.isascii() or not hmac.compare_digest(sign(secret, identity.name, identity.student_id, int(expiry)), sig):
        raise HTTPException(403, "ชื่อ รหัสนักศึกษา หรือรหัสเข้าดูไม่ตรงกัน หรือรหัสหมดอายุ")


def verified_rows(matches, student_id):
    if not matches or any(str(record[0]).strip() != student_id for _, _, _, record, _ in matches):
        raise HTTPException(403, "ชื่อและรหัสนักศึกษาไม่ตรงกับทะเบียน")
    return matches


def account(matches, config, now=None):
    """Installments for one student. Months that have not started yet are not owed:
    they are left out, or shown with nothing due if already paid in advance."""
    periods = []
    for year, ws, row, record, headers in matches:
        dues = config[year] or {i:100 for i in range(4,len(headers))}
        special = any(word in str(record[2]) for word in ("พ้นสภาพ","ลาออก","ถอนสภาพ","ขาดการติดต่อ"))
        for col in range(4,len(headers)):
            expected = dues.get(col, 0)
            raw = record[col-1] if col <= len(record) else ""
            if special and not str(raw).strip():
                continue
            paid = money(raw)
            future = schedule.is_future(year, headers[col-1], now)
            if future and not paid:
                continue
            periods.append({"year":year,"column":col,"month":headers[col-1],"paid":float(paid),
                            "due":0.0 if future else float(max(0,money(expected)-paid)),
                            **({"future":True} if future else {})})
    return {"periods":periods, "paid":round(sum(p["paid"] for p in periods),2),
            "due":round(sum(p["due"] for p in periods),2)}


def validate(parts, periods, total):
    available = {(p["year"],p["column"]):p for p in periods}
    seen = set()
    for part in parts:
        key = part["year"],part["column"]
        current = available.get(key)
        if key in seen or not current or current["month"] != part["month"] or not 0 < money(part["amount"]) <= money(current["due"]):
            raise ValueError("งวดหรือยอดค้างเปลี่ยน กรุณาตรวจยอดรายเดือนอีกครั้ง")
        seen.add(key)
    if not seen or sum(money(p["amount"]) for p in parts) != money(total):
        raise ValueError("ยอดที่แบ่งให้แต่ละงวดต้องรวมเท่ากับยอดโอน")


def exact_updates(matches, config, parts, total):
    validate(parts, account(matches, config)["periods"], total)
    updates, summary = [], []
    for year, ws, row, record, headers in matches:
        chosen = [p for p in parts if p["year"] == year]
        if not chosen:
            continue
        formulas = ws.row_values(row,value_render_option="FORMULA")
        dues = config[year] or {i:100 for i in range(4,len(headers))}
        running = sum(money(record[c-1] if c<=len(record) else 0) for c in range(4,len(headers)))
        for p in chosen:
            i=p["column"]-1
            if i<len(formulas) and str(formulas[i]).startswith("="):
                raise ValueError("ช่องงวดมีสูตร กรุณาตรวจชีต")
            before=money(record[i] if i<len(record) else 0)
            amount=money(p["amount"])
            updates.append(write(ws.id,row-1,i,[float(before+amount)]))
            summary.append({**p,"before":float(before)})
            running+=amount
        if len(formulas)<len(headers) or not str(formulas[len(headers)-1]).startswith("="):
            updates.append(write(ws.id,row-1,len(headers)-1,[float(running)]))
    return summary,0,updates


def decode_image(encoded):
    raw = base64.b64decode(encoded,validate=True)
    if not raw or len(raw) > MAX_IMAGE:
        raise ValueError("กรุณาเลือกภาพ JPG หรือ PNG ไม่เกิน 2 MB")
    media_type(raw)
    return raw
