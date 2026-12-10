import os
import re
import json
import time
import hmac
import hashlib
import base64
from decimal import Decimal
import threading
import slip_review as review
import student_portal as portal
import treasurer_desk as desk
import schedule
from fastapi.responses import Response
from receipt_storage import checked_image, configured_receipts
from collections import deque
from datetime import datetime
import pytz
from typing import Optional
from fastapi import FastAPI, Request, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool
from gspread.exceptions import APIError, WorksheetNotFound
from requests.exceptions import RequestException
from ledger import field_for, footer_index, expense_requests, LedgerLayoutError
from pydantic import Field, BaseModel, field_validator, ValidationError
import gspread
from google.oauth2.service_account import Credentials
from google import genai
from google.genai import types
from dotenv import load_dotenv

# Set Thailand timezone
thailand_tz = pytz.timezone('Asia/Bangkok')

# LINE Bot SDK v3
from linebot.v3 import WebhookHandler
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (
    Configuration,
    ApiClient,
    MessagingApi,
    MessagingApiBlob,
    ReplyMessageRequest,
    PushMessageRequest,
    TextMessage
)
from linebot.v3.webhooks import MessageEvent, ImageMessageContent

load_dotenv()

app = FastAPI(title="Food Engineering Treasurer Bot API")

# CORS configuration for frontend. No cookies are used (auth is a Bearer token in the
# Authorization header), so allow_credentials stays False — that also lets allow_origins
# stay a literal wildcard instead of Starlette silently reflecting every request Origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==========================
# 1. Configuration & Setup
# ==========================
GOOGLE_SERVICE_ACCOUNT_FILE = "service-account.json"
SPREADSHEET_ID = os.getenv('SPREADSHEET_ID', '1NeMC7kG-B86naENi-6jhy5vOEFFyERzJ9XoYFGKr5zI')

LINE_CHANNEL_ACCESS_TOKEN = os.getenv('LINE_CHANNEL_ACCESS_TOKEN')
LINE_CHANNEL_SECRET = os.getenv('LINE_CHANNEL_SECRET')

line_config = Configuration(access_token=LINE_CHANNEL_ACCESS_TOKEN)
handler = WebhookHandler(LINE_CHANNEL_SECRET)

# ==========================
# 1b. Dashboard Auth (shared password)
# ==========================
# The dashboard/API previously had zero auth — anyone with the URL could view every
# student's payment data or write fake expenses/starting-cash straight to the sheet.
# This adds a single shared password (set by the treasurer) gating every dashboard
# endpoint. Sessions are stateless HMAC-signed tokens (not stored server-side), so
# logins survive Render restarts/redeploys instead of being invalidated every time.
DASHBOARD_PASSWORD = os.getenv('DASHBOARD_PASSWORD')
SESSION_SECRET = os.getenv('SESSION_SECRET') or LINE_CHANNEL_SECRET or None
SESSION_TTL_SECONDS = 7 * 24 * 60 * 60  # 7 days

def create_session_token() -> str:
    expires_at = int(time.time()) + SESSION_TTL_SECONDS
    payload = str(expires_at).encode()
    signature = hmac.new(SESSION_SECRET.encode(), payload, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(payload).decode() + "." + base64.urlsafe_b64encode(signature).decode()

def verify_session_token(token: str) -> bool:
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        payload = base64.urlsafe_b64decode(payload_b64.encode())
        signature = base64.urlsafe_b64decode(sig_b64.encode())
    except (ValueError, Exception):
        return False
    expected_signature = hmac.new(SESSION_SECRET.encode(), payload, hashlib.sha256).digest()
    if not hmac.compare_digest(signature, expected_signature):
        return False
    try:
        expires_at = int(payload.decode())
    except ValueError:
        return False
    return time.time() < expires_at

async def require_dashboard_auth(authorization: str = Header(None)):
    if not DASHBOARD_PASSWORD or not SESSION_SECRET:
        # No password configured — fail closed rather than silently leaving the API open.
        raise HTTPException(status_code=503, detail="Dashboard auth is not configured (DASHBOARD_PASSWORD missing)")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="กรุณาเข้าสู่ระบบก่อนใช้งาน")
    token = authorization[len("Bearer "):]
    if not verify_session_token(token):
        raise HTTPException(status_code=401, detail="เซสชันหมดอายุหรือไม่ถูกต้อง กรุณาเข้าสู่ระบบใหม่")

TAB_MAPPING = {
    "year1": "ปี1",
    "year2": "ปี2",
    "year3": "ปี3",
    "year4": "ปี4",
    "expenses": "รายจ่าย"
}

# 🌟 Smart FIFO Debt Clearance System - Expected Amounts Configuration
# ระบุจำนวนเงินที่ต้องเก็บจริงในแต่ละคอลัมน์ของแต่ละชั้นปี
EXPECTED_AMOUNTS = {
    "ปี1": {
        4: 100,  # สิงหาคม
        5: 100,  # กันยายน
        6: 100,  # ตุลาคม
        7: 100,  # ธันวาคม
        8: 100,  # มกราคม
        9: 100,  # กุมภาพันธ์
        10: 100  # มีนาคม
    },
    "ปี2": {
        4: 50,   # มิถุนายน
        5: 50,   # กรกฎาคม
        6: 50,   # สิงหาคม
        7: 50,   # กันยายน
        8: 50,   # ตุลาคม
        9: 50,   # พฤศจิกายน
        10: 50,  # ธันวาคม
        11: 100  # กุมภาพันธ์-มีนาคม (คอลัมน์ควบ)
    },
    "ปี3": {
        # จะวิเคราะห์จากหัวตารางจริงใน Google Sheets
        # Default: คอลัมน์ 4-6 = 100 ฿ (เทอม1), คอลัมน์ 7-9 = 100 ฿ (กลางเทอม), คอลัมน์ 10+ = 100 ฿ (ปลายเทอม)
    },
    "ปี4": {
        # เหมือนปี3 - จะวิเคราะห์จากหัวตารางจริง
    }
}

# 🌟 Month name mapping for user-friendly messages
MONTH_NAMES = {
    4: "มิ.ย.", 5: "ก.ค.", 6: "ส.ค.", 7: "ก.ย.", 8: "ต.ค.",
    9: "พ.ย.", 10: "ธ.ค.", 11: "ม.ค.-ก.พ.-มี.ค."
}

# Full Thai month name (as Gemini reads it off the slip) -> short abbreviation used in sheet headers
THAI_MONTH_FULL_TO_ABBR = {
    "มกราคม": "ม.ค.", "กุมภาพันธ์": "ก.พ.", "มีนาคม": "มี.ค.", "เมษายน": "เม.ย.",
    "พฤษภาคม": "พ.ค.", "มิถุนายน": "มิ.ย.", "กรกฎาคม": "ก.ค.", "สิงหาคม": "ส.ค.",
    "กันยายน": "ก.ย.", "ตุลาคม": "ต.ค.", "พฤศจิกายน": "พ.ย.", "ธันวาคม": "ธ.ค."
}

# Student roster tabs to search when matching a slip's sender name (a slip carries no
# "which year" field, so every tab must be checked instead of assuming one fixed tab)
STUDENT_TABS = ["ปี1", "ปี2", "ปี3", "ปี4"]

# Serializes read-modify-write access to the Google Sheet so two slips arriving close
# together can't both read the same stale cell value and clobber each other's update.
_sheet_write_lock = threading.Lock()

# Google Sheets Auth
scopes = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
creds = Credentials.from_service_account_file(GOOGLE_SERVICE_ACCOUNT_FILE, scopes=scopes)
gc = gspread.authorize(creds)
gc.http_client.set_timeout((5, 20))
sheet = gc.open_by_key(SPREADSHEET_ID)

# Gemini Client
ai_client = genai.Client(api_key=os.getenv('GEMINI_API_KEY'))

def clean_numeric(value):
    if not value:
        return 0.0
    try:
        # Remove everything except digits, decimal point, and negative sign
        cleaned = re.sub(r'[^\d\.\-]', '', str(value))
        return float(cleaned) if cleaned else 0.0
    except ValueError:
        return 0.0

def detect_image_mime_type(image_bytes: bytes) -> str:
    """Sniff the real image format from its magic bytes instead of assuming PNG.
    LINE image messages are most commonly JPEG; sending the wrong mime_type to
    Gemini's vision model degrades how reliably it reads digits off the slip."""
    if image_bytes[:3] == b'\xff\xd8\xff':
        return 'image/jpeg'
    if image_bytes[:8] == b'\x89PNG\r\n\x1a\n':
        return 'image/png'
    if image_bytes[:6] in (b'GIF87a', b'GIF89a'):
        return 'image/gif'
    if len(image_bytes) >= 12 and image_bytes[:4] == b'RIFF' and image_bytes[8:12] == b'WEBP':
        return 'image/webp'
    return 'image/jpeg'

def clean_person_name(name: str) -> str:
    cleaned = re.sub(r'^(นาย|นางสาว|น\.ส\.|ด\.ช\.|ด\.ญ\.)\s*', '', name or '')
    return re.sub(r'\s+', ' ', cleaned).strip()

def find_column_for_month(header_row, expected_config, month_str: str):
    """Best-effort match of the slip's Thai month text to a sheet column, so a
    payment is applied to the month it's actually for before falling back to FIFO."""
    if not month_str:
        return None
    month_str = month_str.strip()
    abbr = THAI_MONTH_FULL_TO_ABBR.get(month_str, "")
    for col_idx in expected_config.keys():
        header_text = header_row[col_idx - 1].strip() if col_idx - 1 < len(header_row) else ""
        known_abbr = MONTH_NAMES.get(col_idx, "")
        for text in (header_text, known_abbr):
            if not text:
                continue
            if month_str in text or text in month_str:
                return col_idx
            if abbr and (abbr in text or text in abbr):
                return col_idx
    return None

# ==========================
# 2. Pydantic Models
# ==========================
class SlipResult(BaseModel):
    sender_name: str
    amount: float
    date_time: str
    month: str
    reference: Optional[str] = Field(default=None, max_length=120)

    @field_validator('amount', mode='before')
    @classmethod
    def parse_amount(cls, v):
        # Gemini is asked for a decimal number but sometimes still returns a
        # comma/currency-formatted string (e.g. "1,234.00" or "1,234 บาท") —
        # normalize that before it hits float() coercion.
        if isinstance(v, str):
            cleaned = re.sub(r'[^\d.\-]', '', v)
            if not cleaned:
                raise ValueError('อ่านจำนวนเงินจากสลิปไม่ได้')
            v = float(cleaned)
        if v is None or v <= 0:
            raise ValueError('จำนวนเงินต้องมากกว่า 0')
        if v > 1_000_000:
            raise ValueError('จำนวนเงินสูงผิดปกติ (เกิน 1,000,000 บาท) กรุณาตรวจสอบสลิปอีกครั้ง')
        return round(v, 2)

class ExpenseEntry(BaseModel):
    description: str
    category: str
    amount: float = Field(gt=0, allow_inf_nan=False)

    @field_validator("description", "category")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("กรุณากรอกข้อความ")
        return value.strip()

class NudgeStudentRequest(BaseModel):
    student_name: str

class AIChatRequest(BaseModel):
    message: str

class StartingCashRequest(BaseModel):
    amount: float = Field(ge=0, allow_inf_nan=False)

class LoginRequest(BaseModel):
    password: str

# ==========================
# 3. Core Functions
# ==========================
def analyze_slip_with_gemini(image_bytes: bytes) -> SlipResult:
    prompt = """
    คุณคือ AI ผู้ช่วยเหรัญญิกสาขาวิศวกรรมอาหาร
    อ่านสลิปโอนเงินนี้ แล้วส่งผลลัพธ์กลับมาในรูปแบบ JSON เท่านั้น (ห้ามมีคำอื่น)
    - sender_name: ชื่อ-นามสกุลของผู้โอน (ภาษาไทย)
    - amount: จำนวนเงินที่โอน (ตัวเลขทศนิยม)
    - reference: เลขอ้างอิงธุรกรรมตามภาพ เก็บเลขศูนย์นำหน้า ถ้าไม่มีหรืออ่านไม่ชัดให้เป็น null ห้ามเดา ห้ามใช้เลขบัญชีหรือเบอร์โทร
    - date_time: วันเวลาที่โอน
    - month: เดือนไทยที่ผู้โอนจ่าย (เช่น มิถุนายน, กรกฎาคม)
    """
    mime_type = detect_image_mime_type(image_bytes)
    response = ai_client.models.generate_content(
        model='gemini-2.5-flash',
        contents=[
            types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
            prompt
        ],
        config=types.GenerateContentConfig(response_mime_type="application/json")
    )
    data = json.loads(response.text.strip())
    return SlipResult(**data)

def _scan_all_tabs_for_name(clean_target_name: str, match_fn):
    """Shared scan over every ปี tab, collecting (tab_name, worksheet, row_idx, row,
    header_row, db_name) for rows where match_fn(db_name) is True."""
    results = []
    for tab_name in STUDENT_TABS:
        try:
            worksheet = sheet.worksheet(tab_name)
        except WorksheetNotFound:
            continue

        records = worksheet.get_all_values()
        if not records:
            continue
        header_row = records[0]

        for idx, row in enumerate(records):
            if idx < 1 or len(row) < 2:
                continue
            if "ยอดรวม" in row[1] or "รวม" in row[1]:
                continue
            if not row[1] or len(row[1].strip()) == 0:
                continue

            db_name = clean_person_name(row[1].split("\n")[0])
            if match_fn(db_name):
                results.append((tab_name, worksheet, idx + 1, row, header_row, db_name))
    return results

def find_student_in_all_tabs(sender_name: str):
    """Locate this student's row in every ปี tab where they appear. ปี1-ปี4 track the
    SAME cohort's dues across different academic years (not four different groups of
    students), so a student is expected to show up in more than one tab — that is not
    ambiguity. Ambiguity is only real when *one* tab contains more than one row
    matching the name (two different classmates with similar names).

    Returns a list of
    (tab_name, worksheet, row_to_update, student_record, header_row) in STUDENT_TABS
    order. Incomplete or ambiguous names require manual review."""
    clean_target_name = clean_person_name(sender_name)

    if not clean_target_name or len(clean_target_name.split()) < 2:
        raise LookupError("ชื่อในสลิปไม่ครบ กรุณาให้เหรัญญิกตรวจสอบก่อนลงบัญชี")
    all_matches = _scan_all_tabs_for_name(clean_target_name, lambda db_name: db_name == clean_target_name)

    # Group by tab to catch genuine within-tab ambiguity (two different classmates
    # both matching in the same tab), then flatten back out.
    by_tab = {}
    for tab_name, worksheet, row_idx, row, header_row, db_name in all_matches:
        by_tab.setdefault(tab_name, []).append((worksheet, row_idx, row, header_row, db_name))

    for tab_name, rows in by_tab.items():
        if len(rows) > 1:
            raise LookupError(
                f"⚠️ พบชื่อ '{sender_name}' ตรงกันมากกว่า 1 แถวในชีต {tab_name} "
                f"กรุณาให้เหรัญญิกตรวจสอบและบันทึกยอดด้วยตนเองเพื่อป้องกันการลงผิดคน"
            )

    if all_matches:
        found = [(tab_name, worksheet, row_idx, row, header_row) for tab_name, worksheet, row_idx, row, header_row, _ in all_matches]
        return found

    raise LookupError(
        f"❓ ไม่พบชื่อ '{sender_name}' ในชีตปี1-ปี4 กรุณาตรวจสอบชื่อในสลิป หรือแจ้งเหรัญญิกให้เพิ่มชื่อในระบบ"
    )

def load_tabs(with_formulas=False):
    """Read every ปี tab in one batch: {year: (ws, values)} or {year: (ws, values, formulas)}."""
    sheets = [ws for ws in sheet.worksheets() if ws.title.strip() in STUDENT_TABS]
    ranges = [f"'{ws.title}'" for ws in sheets]

    def batch(render):
        if not ranges:
            return []
        got = sheet.values_batch_get(ranges, params={"valueRenderOption": render})
        out = []
        for item in got.get("valueRanges", []):
            rows = item.get("values", [])
            width = max((len(r) for r in rows), default=0)
            out.append([[("" if v is None else str(v) if render != "FORMULA" else v) for v in r] + [""] * (width - len(r)) for r in rows])
        return out

    values = batch("FORMATTED_VALUE")
    formulas = batch("FORMULA") if with_formulas else []
    tabs = {}
    for i, ws in enumerate(sheets):
        rows = values[i] if i < len(values) else []
        tabs[ws.title.strip()] = (ws, rows, formulas[i]) if with_formulas else (ws, rows)
    return tabs


def student_matches(student_id, name=None):
    """Find a student's rows by ID (and optionally confirm the name, ignoring spacing)."""
    try:
        return desk.find_by_id(load_tabs(), student_id, name)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc


def registry_name(matches):
    return desk.display_name(matches[0][3][1])

# 4. API Endpoints
# ==========================
@app.get("/")
async def root():
    return {"message": "Food Engineering Treasurer Bot API", "status": "online"}

@app.post("/api/auth/login")
async def login(request: LoginRequest):
    if not DASHBOARD_PASSWORD or not SESSION_SECRET:
        raise HTTPException(status_code=503, detail="Dashboard auth is not configured (DASHBOARD_PASSWORD missing)")
    if not hmac.compare_digest(request.password, DASHBOARD_PASSWORD):
        raise HTTPException(status_code=401, detail="รหัสผ่านไม่ถูกต้อง")
    return {"token": create_session_token()}

@app.post("/webhook")
async def line_webhook(request: Request, x_line_signature: str = Header(None)):
    # A missing header previously fell through to handler.handle(None) which
    # blew up as an unhandled exception -> HTTP 500. Real LINE traffic always
    # signs, so anything unsigned (scanners, manual curl) gets a clean 400.
    if not x_line_signature:
        raise HTTPException(status_code=400, detail="Missing signature")
    body = await request.body()
    try:
        await run_in_threadpool(handler.handle, body.decode('utf-8'), x_line_signature)
    except InvalidSignatureError:
        raise HTTPException(status_code=400, detail="Invalid signature")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="Invalid body encoding")
    return {"status": "success"}

@handler.add(MessageEvent, message=ImageMessageContent)
def handle_image(event):
    message_id = event.message.id
    reply_token = event.reply_token

    status_msg = None
    try:
        with ApiClient(line_config) as api_client:
            blob_api = MessagingApiBlob(api_client)
            image_bytes = blob_api.get_message_content(message_id)

            try:
                result = analyze_slip_with_gemini(image_bytes)
            except (json.JSONDecodeError, ValidationError) as parse_err:
                print(f"❌ Slip parsing failed: {parse_err}")
                status_msg = "❌ อ่านข้อมูลจากสลิปไม่ได้ กรุณาถ่ายรูปให้ชัดเจนแล้วส่งใหม่อีกครั้งครับ"
            else:
                with _sheet_write_lock:
                    review.enqueue(sheet, image_bytes, result)
                status_msg = "รับสลิปแล้ว เหรัญญิกจะตรวจยอดเงินเข้าก่อนลงบัญชี"

            messaging_api = MessagingApi(api_client)
            messaging_api.reply_message(
                ReplyMessageRequest(
                    reply_token=reply_token,
                    messages=[TextMessage(text=status_msg)]
                )
            )
    except Exception as e:
        print(f"❌ Unexpected error handling image message: {str(e)}")
        import traceback
        traceback.print_exc()
        # Always let the user know something happened instead of silently dropping
        # their slip — otherwise they have no signal and are likely to resend it.
        try:
            with ApiClient(line_config) as api_client:
                messaging_api = MessagingApi(api_client)
                messaging_api.reply_message(
                    ReplyMessageRequest(
                        reply_token=reply_token,
                        messages=[TextMessage(text="❌ เกิดข้อผิดพลาดในระบบ กรุณาลองใหม่อีกครั้ง หรือแจ้งเหรัญญิกครับ")]
                    )
                )
        except Exception as reply_err:
            print(f"❌ Failed to send error reply: {str(reply_err)}")

def people_summary(tabs):
    """One entry per student across all ปี tabs: what they paid and which started months are still owed."""
    people = []
    for person in desk.roster(tabs, portal.account, EXPECTED_AMOUNTS):
        years = {}
        for p in person["periods"]:
            y = years.setdefault(p["year"], {"paid": 0.0, "due": 0.0})
            y["paid"] += p["paid"]
            y["due"] += p["due"]
        people.append({
            "student_id": person["student_id"], "name": person["name"], "note": person.get("note", ""),
            "paid": person["paid"], "due": person["due"], "error": person.get("error", ""),
            "owed": [f'{p["year"]} {p["month"].strip()}' for p in person["periods"] if p["due"] > 0],
            "years": {k: {"paid": round(v["paid"], 2), "due": round(v["due"], 2)} for k, v in years.items()},
        })
    return people


def get_realtime_data():
    expense_sheet = sheet.worksheet("รายจ่าย")
    
    # 1. ดึงข้อมูลรายจ่ายแบบสดๆ Real-time
    expense_rows = expense_sheet.get_all_values(value_render_option="UNFORMATTED_VALUE", date_time_render_option="FORMATTED_STRING")
    headers_expense = [h.strip() for h in expense_rows[0]] if expense_rows else []
    
    expenses_list = []
    category_map = {}
    
    # หาดัชนีคอลัมน์ของชีตรายจ่าย
    col_c_idx = 2  # คอลัมน์ C (0-indexed)
    col_d_idx = 3  # คอลัมน์ D (0-indexed)
    
    # ดึงค่าผลรวมจากบรรทัดสุดท้ายของชีตรายจ่าย
    footer = footer_index(expense_rows)
    last_row = expense_rows[footer]
    total_starting_funds = clean_numeric(last_row[col_c_idx])
    total_expense = clean_numeric(last_row[col_d_idx])
    starting_cash_formula = expense_sheet.acell(f"C{footer + 1}", value_render_option="FORMULA").value
    starting_cash_editable = not str(starting_cash_formula).startswith("=")

    # วนลูปเก็บรายละเอียดค่าใช้จ่ายจริง (ข้ามหัวตารางและบรรทัดสรุปผลท้ายสุด)
    for sheet_row, row in enumerate(expense_rows[1:footer], start=2):
        if not row or len(row) < 3:
            continue
        
        # ตรวจสอบหาคอลัมน์เพื่อดึงข้อมูลให้ถูกต้องตามโครงสร้างตาราง
        amount_val = 0.0
        desc = ""
        cat = "อื่นๆ"
        date_str = ""
        
        for col_idx, h in enumerate(headers_expense):
            if col_idx >= len(row):
                continue
            val = str(row[col_idx]).strip()
            
            # "รายละเอียด" must be checked BEFORE "ค่าใช้จ่าย": the description
            # column is literally named "รายละเอียดค่าใช้จ่าย", so the substring
            # test for the amount column matches it too. With the old order the
            # description was never captured (always rendered blank on the
            # dashboard) and the amount was only right because the real amount
            # column comes later and overwrote it.
            if field_for(h) == "description":
                desc = val
            elif field_for(h) == "amount":
                amount_val = clean_numeric(val)
            elif field_for(h) == "category":
                cat = val if val else "อื่นๆ"
            elif field_for(h) == "date":
                date_str = val

        if amount_val > 0 or desc:
            if amount_val > 0:
                category_map[cat] = category_map.get(cat, 0.0) + amount_val
            
            expenses_list.append({
                "row": sheet_row,
                "description": desc,
                "category": cat,
                "amount": amount_val,
                "date": date_str
            })

    # 2. ประมวลผลข้อมูลแต่ละชั้นปีแบบ Real-time (ไม่ใช้เลขค่าคงที่ล็อกตายตัว)
    years = ["ปี1", "ปี2", "ปี3", "ปี4"]
    tabs_seen = {}
    all_students = []
    per_year_data = {}
    
    # ตัวนับหน่วยเป็น "รายการ" (ความคืบหน้าการเก็บเงิน)
    total_paid_items = 0
    total_expected_items = 0
    
    for year_sheet_name in years:
        try:
            year_sheet = sheet.worksheet(year_sheet_name)
            rows = year_sheet.get_all_values()
            if not rows or len(rows) < 2:
                continue
            
            headers = [h.strip() for h in rows[0]]
            summary_row_idx = 60  # Row 61 in Google Sheets is 0-indexed 60 — excluded from the student loop below

            # หาคอลัมน์ ยอดรวมรายบุคคล (คอลัมน์สุดท้ายของตาราง)
            total_col_idx = len(headers) - 1
            
            # Get expected amounts config for this year
            expected_config = EXPECTED_AMOUNTS.get(year_sheet_name, {})
            # For Year 3 and 4, if no config, use default 100 for all columns from 3 to total_col_idx-1
            if not expected_config and year_sheet_name in ["ปี3", "ปี4"]:
                for col in range(4, total_col_idx + 1):  # 1-indexed
                    expected_config[col] = 100
            
            # เงินเก็บได้รวม/รายเดือนคำนวณจากการรวมแถวนักศึกษาจริงด้านล่าง (ไม่ใช่จากแถว 61)
            # แถว 61 พิสูจน์แล้วว่าเป็นตัวเลขคงที่ที่พิมพ์ไว้ ไม่ใช่สูตรที่คำนวณสดตามข้อมูลจริง
            # จึงเสี่ยงค้างข้อมูลเก่าทันทีที่มีการจ่ายเงินใหม่เข้าแถวใดแถวหนึ่ง
            per_year_data[year_sheet_name] = {
                "total_collected": 0.0,
                "students_count": 0,
                "paid_count": 0,
                "pending_count": 0,
                "installments": [{"column": c, "month": headers[c-1], "future": schedule.is_future(year_sheet_name, headers[c-1])}
                                 for c in sorted(expected_config) if 4 <= c <= total_col_idx],
                "monthly_data": {headers[col_idx]: 0.0 for col_idx in range(3, total_col_idx) if col_idx < len(headers)}
            }

            tabs_seen[year_sheet_name] = (year_sheet, rows)
            year_active_students = 0
            year_paid_count = 0
            year_pending_count = 0

            # วนลูปอ่านข้อมูลรายบุคคล (ข้ามหัวตาราง และข้ามบรรทัดสรุปยอดที่ 61)
            for row_idx, row in enumerate(rows[1:summary_row_idx], 2):
                if len(row) < 3:
                    continue
                    
                student_name = str(row[1]).strip()
                status = str(row[2]).strip()
                
                if not student_name or "รวม" in student_name or "ยอดรวม" in student_name:
                    continue
                
                # ตรวจสอบสถานะพิเศษ (พ้นสภาพ / ลาออก / ขาดการติดต่อ)
                is_special_status = any(kw in status for kw in ["พ้นสภาพ", "ลาออก", "ถอนสภาพ", "ขาดการติดต่อ"])
                
                if "\n" in student_name:
                    student_name = student_name.split("\n")[0]
                    
                year_active_students += 1
                
                # ตรวจสอบการจ่ายเงินรายเดือนของนักศึกษาคนนี้, คอลัมนัน index 3 ถึงก่อนคอลัมน์ยอดรวม)
                individual_paid_items = 0
                individual_expected_items = 0
                due_columns = []
                has_pending_month = False
                total_shortage = 0.0
                
                for col_idx in range(3, total_col_idx):
                    col_1indexed = col_idx + 1
                    month_expected = expected_config.get(col_1indexed, 0)
                    
                    cell_val_str = str(row[col_idx]).strip() if col_idx < len(row) else ""
                    cell_val = clean_numeric(cell_val_str)

                    # รวมยอดรายเดือนจากค่าจริงในแถวนักศึกษาแต่ละคน (แทนแถวสรุปคงที่)
                    if col_idx < len(headers):
                        per_year_data[year_sheet_name]["monthly_data"][headers[col_idx]] += cell_val

                    # ถ้าไม่มีค่าที่คาดหวัง (คอลัมน์ไม่อยู่ใน config) หรือยังไม่ถึงเดือนของงวดนี้ ให้ข้าม
                    if month_expected == 0 or (col_idx < len(headers) and schedule.is_future(year_sheet_name, headers[col_idx])):
                        continue
                    
                    # เงื่อนไขสถานะพิเศษ: ถ้าช่องว่าง ไม่นับว่าค้างจ่าย
                    if is_special_status and not cell_val_str:
                        continue
                        
                    individual_expected_items += 1
                    total_expected_items += 1
                    
                    if cell_val >= month_expected and cell_val > 0:
                        individual_paid_items += 1
                        total_paid_items += 1
                    else:
                        due_columns.append(col_1indexed)
                        has_pending_month = True
                        total_shortage += (month_expected - cell_val)
                
                actual_total_paid = clean_numeric(row[total_col_idx]) if total_col_idx < len(row) else 0.0
                per_year_data[year_sheet_name]["total_collected"] += actual_total_paid

                # ตัดสินสถานะภาพการค้างชำระกองกลาง
                if individual_expected_items == 0:
                    student_status = "not_due"
                    student_status_text = "ไม่มีงวดที่ต้องชำระ"
                elif not has_pending_month:
                    student_status = "paid"
                    student_status_text = "จ่ายครบแล้ว"
                    year_paid_count += 1
                else:
                    student_status = "pending"
                    student_status_text = f"ค้างจ่าย (ขาดอีก {total_shortage:,.0f} ฿)"
                    year_pending_count += 1
                    
                all_students.append({
                    "id": f"{year_sheet_name}-{row_idx}",
                    "name": student_name,
                    "year": year_sheet_name,
                    "amount_paid": actual_total_paid,
                    "status": student_status,
                    "status_text": student_status_text,
                    "due_columns": due_columns,
                    "is_special": is_special_status
                })
                
            per_year_data[year_sheet_name]["students_count"] = year_active_students
            per_year_data[year_sheet_name]["paid_count"] = year_paid_count
            per_year_data[year_sheet_name]["not_due_count"] = year_active_students - year_paid_count - year_pending_count
            per_year_data[year_sheet_name]["pending_count"] = year_pending_count
            per_year_data[year_sheet_name]["total_collected"] = round(per_year_data[year_sheet_name]["total_collected"], 2)
            per_year_data[year_sheet_name]["monthly_data"] = {
                m: round(v, 2) for m, v in per_year_data[year_sheet_name]["monthly_data"].items()
            }

        except WorksheetNotFound:
            continue
        except Exception as sheet_err:
            raise RuntimeError(f"อ่านชีต {year_sheet_name} ไม่สำเร็จ") from sheet_err
            
    #คำนวณเงินคงเหลือหลักสุทธิให้ตรงกันเป๊ะ
    net_cash = round(total_starting_funds - total_expense, 2)
    
    return {
        "total_collected_items": f"{total_paid_items} / {total_expected_items}", # ส่งไปแมปที่กล่องความคืบหน้าแทนหน่วยคน
        "total_expense_summary": total_expense,
        "net_cash_in_treasury": net_cash,
        "students": all_students,
        "people": people_summary(tabs_seen),
        "expenses": expenses_list, # รายละเอียดประวัติค่าใช้จ่ายทั้งหมดส่งไปดึงขึ้นตารางเรียลไทม์
        "expense_chart_data": sorted(({"name": k, "value": round(v, 2)} for k, v in category_map.items()), key=lambda x: -x["value"]),
        "expense_categories": EXPENSE_CATEGORIES + sorted({e["category"] for e in expenses_list} - set(EXPENSE_CATEGORIES)), # ส่งไปวาดรูปวงกลมสัดส่วนค่าใช้จ่ายเรียลไทม์
        "starting_cash": total_starting_funds,
        "starting_cash_editable": starting_cash_editable,
        "per_year_data": per_year_data,
        "expense_items_count": len(expenses_list) # อิงจำนวนรายการจากความยาวของอาร์เรย์จริงในกูเกิลชีต
    }

@app.get("/api/dashboard/summary")
def get_dashboard_summary(_auth=Depends(require_dashboard_auth)):
    try:
        return get_realtime_data()
    except LedgerLayoutError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (APIError, RequestException, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="อ่านข้อมูลจาก Google Sheets ไม่สำเร็จ") from exc


EXPENSE_CATEGORIES = ["กิจกรรม", "ของที่ระลึก / ของขวัญ", "อาหารและเครื่องดื่ม", "วัสดุอุปกรณ์",
                      "ค่าเดินทาง", "สนับสนุนรุ่น / สมทบ", "อื่นๆ"]


class ExpenseCategory(BaseModel):
    row: int = Field(ge=2, le=5000)
    description: str = Field(max_length=500)
    category: str = Field(min_length=1, max_length=60)


@app.post("/api/expenses/category")
def set_expense_category(body: ExpenseCategory, _auth=Depends(require_dashboard_auth)):
    """Change one expense's category. The description must still match that row,
    so an inserted/deleted row in the sheet can never make us edit the wrong line."""
    category = body.category.strip()
    if not category or category.startswith(("=", "+", "-", "@")):
        raise HTTPException(422, "ชื่อหมวดไม่ถูกต้อง")
    with _sheet_write_lock:
        try:
            ws = sheet.worksheet(TAB_MAPPING["expenses"])
            rows = ws.get_all_values(value_render_option="UNFORMATTED_VALUE")
            fields = [field_for(str(h)) for h in rows[0]]
            if fields.count("category") != 1 or fields.count("description") != 1:
                raise HTTPException(409, "หาคอลัมน์หมวดหมู่ในชีตรายจ่ายไม่เจอ")
            if body.row > footer_index(rows) or body.row - 1 >= len(rows):
                raise HTTPException(409, "รายการนี้ไม่อยู่ในชีตแล้ว กดอัปเดตข้อมูลก่อน")
            row = rows[body.row - 1]
            if str(row[fields.index("description")]).strip() != body.description.strip():
                raise HTTPException(409, "รายการในชีตเปลี่ยนไปแล้ว กดอัปเดตข้อมูลก่อนแล้วลองใหม่")
            sheet.batch_update({"requests": [review.write(ws.id, body.row - 1, fields.index("category"), [category])]})
            return {"success": True}
        except LedgerLayoutError as exc:
            raise HTTPException(409, str(exc)) from exc
        except (APIError, RequestException) as exc:
            raise HTTPException(503, "บันทึกหมวดไม่สำเร็จ ลองใหม่อีกครั้ง") from exc


@app.post("/api/expenses/add")
def add_expense(expense: ExpenseEntry, _auth=Depends(require_dashboard_auth)):
    with _sheet_write_lock:
        try:
            ws = sheet.worksheet(TAB_MAPPING["expenses"])
            rows = ws.get_all_values(value_render_option="UNFORMATTED_VALUE")
            formulas = ws.get_all_values(value_render_option="FORMULA")
            metadata = sheet.fetch_sheet_metadata(params={
                "fields": "sheets(properties(sheetId),tables(tableId,name,range,columnProperties(columnIndex,columnName)))"
            })
            tables = next(
                (item.get("tables", []) for item in metadata["sheets"] if item["properties"]["sheetId"] == ws.id),
                [],
            )
            entry = {**expense.model_dump(), "date": datetime.now(thailand_tz).strftime("%d/%m/%Y")}
            requests = expense_requests(ws.id, rows, formulas, entry, tables)
        except LedgerLayoutError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (APIError, RequestException) as exc:
            raise HTTPException(status_code=503, detail="อ่านชีตสำหรับบันทึกรายจ่ายไม่สำเร็จ") from exc
        try:
            sheet.batch_update({"requests": requests})
        except (APIError, RequestException) as exc:
            raise HTTPException(
                status_code=503, detail="ยังยืนยันการบันทึกไม่ได้ กรุณาตรวจรายการล่าสุดก่อนลองใหม่"
            ) from exc
    return {"success": True}


@app.post("/api/line/nudge")
async def nudge_student(request: NudgeStudentRequest, _auth=Depends(require_dashboard_auth)):
    raise HTTPException(status_code=501, detail="ยังไม่ได้เชื่อม LINE รายบุคคล")


@app.post("/api/starting-cash/set")
def set_starting_cash(request: StartingCashRequest, _auth=Depends(require_dashboard_auth)):
    with _sheet_write_lock:
        try:
            ws = sheet.worksheet(TAB_MAPPING["expenses"])
            index = footer_index(ws.get_all_values())
            address = f"C{index + 1}"
            value = ws.acell(address, value_render_option="FORMULA").value
            if str(value).startswith("="):
                raise HTTPException(status_code=409, detail="เงินตั้งต้นมาจากสูตร กรุณาแก้ข้อมูลต้นทางในชีต")
            ws.update_acell(address, request.amount)
        except LedgerLayoutError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (APIError, RequestException) as exc:
            raise HTTPException(
                status_code=503, detail="ยังยืนยันการบันทึกเงินตั้งต้นไม่ได้ กรุณาอัปเดตข้อมูลก่อนลองใหม่"
            ) from exc
    return {"success": True}


@app.post("/api/student/issue")
def issue_student_code(identity: portal.Identity, _auth=Depends(require_dashboard_auth)):
    try:
        portal.verified_rows(find_student_in_all_tabs(identity.name),identity.student_id)
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"code": portal.issue(SESSION_SECRET, identity)}


# Students look up with name + ID only, so cap how fast anyone can guess.
# Per client IP and per student ID, over a 15-minute window; in-memory per worker.
STUDENT_WINDOW = 15 * 60
STUDENT_LIMITS = {"ip": (120, 20), "id": (30, 5), "all": (600, 200)}  # (all tries, failed tries)
_student_hits = {}
_student_hits_lock = threading.Lock()
TOO_MANY = "ลองค้นหาบ่อยเกินไป กรุณารอ 15 นาทีแล้วลองใหม่ หรือติดต่อเหรัญญิก"


def client_ip(request: Request):
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown")


def student_attempt(request: Request, student_id: str):
    """Reject when over the limit; otherwise record this try and return a marker to flag failures."""
    now = time.time()
    keys = [("ip", client_ip(request)), ("id", student_id), ("all", "")]
    attempt = {"time": now, "failed": False}
    with _student_hits_lock:
        if len(_student_hits) > 5000:
            for k in [k for k, q in _student_hits.items() if not q or q[-1]["time"] < now - STUDENT_WINDOW]:
                del _student_hits[k]
        queues = []
        for kind, value in keys:
            q = _student_hits.setdefault((kind, value), deque())
            while q and q[0]["time"] < now - STUDENT_WINDOW:
                q.popleft()
            limit, fail_limit = STUDENT_LIMITS[kind]
            if len(q) >= limit or sum(1 for a in q if a["failed"]) >= fail_limit:
                raise HTTPException(429, TOO_MANY)
            queues.append(q)
        for q in queues:
            q.append(attempt)
    return attempt


@app.post("/api/student/balance")
def student_balance(identity: portal.Access, request: Request):
    attempt = student_attempt(request, identity.student_id)
    try:
        return _student_balance(identity)
    except HTTPException as exc:
        if exc.status_code in (403, 409):
            attempt["failed"] = True
        raise


def _student_balance(identity: portal.Access):
    try:
        matches = student_matches(identity.student_id, identity.name)
        account = portal.account(matches, EXPECTED_AMOUNTS)
        account["name"] = registry_name(matches)
        ws = review.queue(sheet)
        account["corrections"] = []
        for row in ws.get_all_values()[1:] if ws else []:
            if len(row) < 6 or row[1] != "needs_correction":
                continue
            previous = review.student_declaration(row)
            if previous and previous["student_id"] == identity.student_id:
                account["corrections"].append({
                    "id": row[0], "amount": row[3], "parts": previous["parts"],
                    "note": previous["correction_note"],
                })
        return account
    except (LookupError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/student/submit")
def student_submit(body: portal.Submission, request: Request):
    student_attempt(request, body.student_id)
    with _sheet_write_lock:
        try:
            matches = student_matches(body.student_id, body.name)
            body.name = registry_name(matches)
            parts = [p.model_dump() for p in body.parts]
            raw = portal.decode_image(body.image)
            key = hashlib.sha256(raw).hexdigest()
            storage = configured_receipts()
            ws = review.queue(sheet, True)
            declaration = json.dumps({"student":body.name,"student_id":body.student_id,"parts":parts}, ensure_ascii=False)
            rows = ws.get_all_values()
            existing = next((r for r in rows if r and r[0]==key),None)
            if existing:
                previous = review.student_declaration(existing)
                if previous and previous["student_id"] == body.student_id and previous["parts"] == parts:
                    return {"receipt":key[:12],"status":existing[1]}
                raise ValueError("มีภาพสลิปนี้อยู่แล้ว กรุณาติดต่อเหรัญญิก")
            portal.validate(parts, portal.account(matches, EXPECTED_AMOUNTS)["periods"], body.amount)
            storage.put(key, raw)
            values = [key,"pending",body.name,body.amount,datetime.now(thailand_tz).isoformat(),"ผู้ชำระเลือกงวด",
                      "","","","","","",body.reference.strip(),declaration]
            sheet.batch_update({"requests":[review.marker("receipt_",key,ws.id),
                review.write(ws.id,0,12,review.HEADER[12:]),
                {"appendCells":{"sheetId":ws.id,"rows":review.write(ws.id,0,0,values)["updateCells"]["rows"],
                                "fields":"userEnteredValue"}}]})
            return {"receipt":key[:12],"status":"pending"}
        except (LookupError, ValueError) as exc:
            raise HTTPException(409,str(exc)) from exc


@app.get("/api/student/receipt/{key}")
def student_receipt(key: str, _auth=Depends(require_dashboard_auth)):
    if not re.fullmatch("[0-9a-f]{64}",key):
        raise HTTPException(404)
    image, mime = checked_image(configured_receipts(), key)
    return Response(content=image, media_type=mime,
                    headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})


@app.post("/api/student/corrections/{key}")
def correct_student_slip(key: str, body: portal.Correction, request: Request):
    student_attempt(request, body.student_id)
    with _sheet_write_lock:
        try:
            ws = review.queue(sheet)
            rows = ws.get_all_values() if ws else []
            idx = next((i for i, r in enumerate(rows[1:], 1) if r and r[0] == key), None)
            row = rows[idx] if idx is not None else []
            previous = review.student_declaration(row)
            if not previous or previous["student_id"] != body.student_id:
                raise HTTPException(404, "ไม่พบสลิปที่ต้องแก้")
            parts = [p.model_dump() for p in body.parts]
            if row[1] == "pending" and previous.get("version", 0) and previous["parts"] == parts:
                return {"receipt": key[:12], "status": "pending"}
            if row[1] != "needs_correction":
                raise ValueError("รายการนี้ไม่ได้รอการแก้ไขแล้ว")
            matches = student_matches(body.student_id, body.name)
            portal.validate(parts, portal.account(matches, EXPECTED_AMOUNTS)["periods"], row[3])
            amended = {**previous, "parts": parts, "version": previous.get("version", 0) + 1}
            amended.pop("correction_note", None)
            sheet.batch_update({"requests": [
                review.student_step(ws, row, previous),
                review.write(ws.id, idx, 1, ["pending"]),
                review.write(ws.id, idx, 13, [json.dumps(amended, ensure_ascii=False)]),
            ]})
            return {"receipt": key[:12], "status": "pending"}
        except (LookupError, ValueError) as exc:
            raise HTTPException(409, str(exc)) from exc
        except (APIError, RequestException) as exc:
            raise HTTPException(503, "ตรวจสถานะใบเดิมก่อนลองส่งอีกครั้ง") from exc


class ReturnSlip(BaseModel):
    note: str = Field(min_length=1, max_length=250)


@app.post("/api/slips/{key}/return")
def return_student_slip(key: str, body: ReturnSlip, _auth=Depends(require_dashboard_auth)):
    note = body.note.strip()
    if not note:
        raise HTTPException(422, "ระบุจุดที่ให้นักศึกษาแก้")
    with _sheet_write_lock:
        try:
            ws = review.queue(sheet)
            rows = ws.get_all_values() if ws else []
            idx = next((i for i, r in enumerate(rows[1:], 1) if r and r[0] == key), None)
            row = rows[idx] if idx is not None else []
            declaration = review.student_declaration(row)
            if not declaration or row[1] != "pending":
                raise HTTPException(409, "รายการนี้ไม่ได้รอเหรัญญิกตรวจแล้ว")
            returned = {**declaration, "correction_note": note}
            sheet.batch_update({"requests": [
                review.student_step(ws, row, declaration),
                review.write(ws.id, idx, 1, ["needs_correction"]),
                review.write(ws.id, idx, 13, [json.dumps(returned, ensure_ascii=False)]),
            ]})
            return {"success": True}
        except (APIError, RequestException) as exc:
            raise HTTPException(503, "โหลดคิวอีกครั้งเพื่อตรวจสถานะสลิป") from exc


class ReviewChoice(BaseModel):
    student: str
    year: str
    column: int
    amount: float = Field(gt=0, le=1000000, allow_inf_nan=False)
    reference: str = Field(min_length=1, max_length=120)
    approval: str = ""


@app.get("/api/slips")
def pending_slips(_auth=Depends(require_dashboard_auth)):
    ws = review.queue(sheet)
    return [{"id": r[0], "payer": r[2], "amount": r[3], "date": r[4], "month": r[5],
             "reference": r[12] if len(r) > 12 else "", "declaration": review.student_declaration(r)}
            for r in (ws.get_all_values()[1:] if ws else []) if len(r) >= 6 and r[1] == "pending"]


@app.post("/api/slips/{key}/review")
def review_slip(key: str, choice: ReviewChoice, _auth=Depends(require_dashboard_auth)):
    with _sheet_write_lock:
        try:
            ws = review.queue(sheet)
            rows = ws.get_all_values() if ws else []
            idx = next((i for i, r in enumerate(rows) if r and r[0] == key), None)
            if idx is None or rows[idx][1] != "pending":
                raise ValueError("รายการนี้ไม่อยู่ในคิวรอตรวจแล้ว")
            reference = "".join(choice.reference.upper().split())
            if not reference or any(len(r)>7 and r[7] == reference for r in rows[1:]):
                raise ValueError("เลขธุรกรรมว่างหรือเคยบันทึกแล้ว")
            declaration = review.student_declaration(rows[idx])
            if declaration:
                name = declaration["student"]
                matches = student_matches(declaration["student_id"])
                parts, extra, updates = portal.exact_updates(matches, EXPECTED_AMOUNTS, declaration["parts"], choice.amount)
            else:
                matches = find_student_in_all_tabs(choice.student)
                match = next((m for m in matches if m[0] == choice.year), None)
                if not match:
                    raise ValueError("ไม่พบรายชื่อในปีที่เลือก")
                _, target, row_number, record, _ = match
                name = record[1].split("\n")[0].strip()
                parts, extra, updates = review.plan_payment(target, row_number, choice.column,
                    choice.amount, EXPECTED_AMOUNTS[choice.year], name)
            snapshot = [key, reference, name, choice.amount, parts, extra, updates, declaration]
            digest = hashlib.sha256(json.dumps(snapshot, ensure_ascii=False).encode()).hexdigest()
            if not choice.approval:
                return {"approval": digest, "parts": parts, "extra": extra}
            if not hmac.compare_digest(digest, choice.approval):
                raise ValueError("ยอดหรือรายชื่อเปลี่ยน กรุณาตรวจการจัดสรรอีกครั้ง")
            if declaration:
                updates.append(review.student_step(ws, rows[idx], declaration))
            # A Sheets named range must be unique. Serialize competing confirmations
            # across workers using the previously committed queue revision.
            revision = "|".join(r[0] for r in rows[1:] if len(r)>1 and r[1]=="posted")
            updates += [review.marker("revision_", revision, ws.id), review.marker("txn_", reference, ws.id), review.marker("posted_", key, ws.id),
                        review.write(ws.id, idx, 1, ["posted"]),
                        review.write(ws.id, idx, 6, [name, reference, choice.amount,
                            json.dumps({"parts": parts} if declaration else {"year": choice.year, "parts": parts}, ensure_ascii=False),
                            extra, datetime.now(thailand_tz).isoformat()])]
            sheet.batch_update({"requests": updates})
            return {"success": True}
        except (LookupError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (APIError, RequestException) as exc:
            raise HTTPException(status_code=503, detail="กรุณาโหลดคิวและตรวจรายการในชีตก่อนลองใหม่") from exc


# ==========================
# Treasurer desk: record payments, import Excel, open the shared sheet
# ==========================
HISTORY_TAB = "ประวัติบันทึก"
HISTORY_HEADER = ["เวลา", "ช่องทาง", "ผู้บันทึก", "รหัสนักศึกษา", "ชื่อ", "รายละเอียด", "ยอดรวม",
                  "รหัสรายการ", "สถานะ", "ข้อมูลสำหรับยกเลิก"]
UNDONE = "ยกเลิกแล้ว"


def new_entry_id():
    return datetime.now(thailand_tz).strftime("%y%m%d%H%M%S") + "-" + base64.b32encode(os.urandom(3)).decode()[:4]


def history_request(rows):
    """Append audit rows to the history tab (created on first use)."""
    try:
        ws = sheet.worksheet(HISTORY_TAB)
        prefix = []
    except WorksheetNotFound:
        ident = int(hashlib.sha256(HISTORY_TAB.encode()).hexdigest()[:7], 16)
        prefix = [{"addSheet": {"properties": {"sheetId": ident, "title": HISTORY_TAB}}},
                  review.write(ident, 0, 0, HISTORY_HEADER)]
        ws = type("NewSheet", (), {"id": ident})()
    now = datetime.now(thailand_tz).strftime("%Y-%m-%d %H:%M:%S")
    appends = [{"appendCells": {"sheetId": ws.id, "fields": "userEnteredValue",
                "rows": review.write(ws.id, 0, 0, [now, *row])["updateCells"]["rows"]}} for row in rows]
    return prefix + appends


class DeskPayment(BaseModel):
    student_id: str = Field(pattern=r"^[0-9]{6,16}$")
    parts: list[portal.Portion] = Field(min_length=1, max_length=100)
    recorder: str = Field(default="", max_length=60)
    note: str = Field(default="", max_length=200)


class DeskImport(BaseModel):
    file: str = Field(max_length=14_000_000)  # base64 .xlsx, about 10 MB
    include_decreases: bool = False
    recorder: str = Field(default="", max_length=60)


def _decode_xlsx(encoded):
    try:
        raw = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise HTTPException(422, "อ่านไฟล์ไม่ได้") from exc
    if not raw.startswith(b"PK"):
        raise HTTPException(422, "กรุณาเลือกไฟล์ Excel แบบ .xlsx")
    return raw


@app.get("/api/desk/sheet-link")
def desk_sheet_link(_auth=Depends(require_dashboard_auth)):
    return {"url": f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}/edit"}


@app.get("/api/desk/roster")
def desk_roster(_auth=Depends(require_dashboard_auth)):
    try:
        return {"students": desk.roster(load_tabs(), portal.account, EXPECTED_AMOUNTS)}
    except (APIError, RequestException) as exc:
        raise HTTPException(503, "อ่านข้อมูลจาก Google Sheets ไม่สำเร็จ") from exc


@app.post("/api/desk/payment")
def desk_payment(body: DeskPayment, _auth=Depends(require_dashboard_auth)):
    with _sheet_write_lock:
        try:
            matches = student_matches(body.student_id)
            parts = [p.model_dump() for p in body.parts]
            total = sum(Decimal(str(p["amount"])) for p in parts)
            summary, _, updates = portal.exact_updates(matches, EXPECTED_AMOUNTS, parts, float(total))
            name = registry_name(matches)
            detail = ", ".join(f'{p["year"]} {p["month"].strip()} {p["amount"]:g}' for p in parts)
            if body.note.strip():
                detail += f" · {body.note.strip()}"
            by_year = {m[0]: m for m in matches}

            def raw_before(p):
                record = by_year[p["year"]][3]
                raw = str(record[p["column"] - 1] if p["column"] - 1 < len(record) else "").strip()
                return p["before"] if raw else ""
            cells = [{"year": p["year"], "row": by_year[p["year"]][2], "column": p["column"],
                      "before": raw_before(p), "after": p["before"] + p["amount"]} for p in summary]
            updates += history_request([["หน้าเว็บ", body.recorder.strip(), body.student_id, name, detail, float(total),
                                          new_entry_id(), "", json.dumps(cells, ensure_ascii=False)]])
            sheet.batch_update({"requests": updates})
            return {"success": True, "name": name, "parts": summary,
                    "account": portal.account(student_matches(body.student_id), EXPECTED_AMOUNTS)}
        except (LookupError, ValueError) as exc:
            raise HTTPException(409, str(exc)) from exc
        except (APIError, RequestException) as exc:
            raise HTTPException(503, "บันทึกไม่สำเร็จ กรุณาเปิดชีตตรวจก่อนลองใหม่") from exc


@app.post("/api/desk/import/preview")
def desk_import_preview(body: DeskImport, _auth=Depends(require_dashboard_auth)):
    try:
        upload = desk.read_workbook(_decode_xlsx(body.file))
        live = load_tabs(with_formulas=True)
        plan = desk.import_plan(live, upload)
        sheet_ledger = desk.ledger_summary(sheet.worksheet(TAB_MAPPING["expenses"]).get_all_values(
            value_render_option="UNFORMATTED_VALUE", date_time_render_option="FORMATTED_STRING"))
        sheet_years = {y: desk.collected(v[1]) for y, v in live.items()}
        plan["compare"] = desk.budget_compare(sheet_ledger, sheet_years, upload)
        return plan
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (APIError, RequestException) as exc:
        raise HTTPException(503, "อ่านข้อมูลจาก Google Sheets ไม่สำเร็จ") from exc


@app.post("/api/desk/import/apply")
def desk_import_apply(body: DeskImport, _auth=Depends(require_dashboard_auth)):
    with _sheet_write_lock:
        try:
            upload = desk.read_workbook(_decode_xlsx(body.file))
            live = load_tabs(with_formulas=True)
            plan = desk.import_plan(live, upload)
            chosen = [c for c in plan["changes"] if body.include_decreases or not c["decrease"]]
            if not chosen:
                return {"applied": 0, **plan}
            updates = desk.import_requests(live, chosen)
            who = body.recorder.strip()
            entry = new_entry_id()
            updates += history_request([["นำเข้า Excel", who, c["student_id"], c["name"],
                                         f'{c["year"]} {c["month"]}: {c["old"]:g} → {c["new"]:g}', c["new"] - c["old"],
                                         entry, "", json.dumps([{"year": c["year"], "row": c["row"], "column": c["column"],
                                                                 "before": "" if c["blank_before"] else c["old"],
                                                                 "after": c["new"]}], ensure_ascii=False)]
                                        for c in chosen])
            sheet.batch_update({"requests": updates})
            return {"applied": len(chosen), **plan}
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        except (APIError, RequestException) as exc:
            raise HTTPException(503, "บันทึกไม่สำเร็จ กรุณาเปิดชีตตรวจก่อนลองใหม่") from exc


class DeskUndo(BaseModel):
    id: str = Field(min_length=4, max_length=40)
    recorder: str = Field(default="", max_length=60)


def history_rows():
    try:
        ws = sheet.worksheet(HISTORY_TAB)
    except WorksheetNotFound:
        return None, []
    return ws, ws.get_all_values()


@app.get("/api/desk/history")
def desk_history(_auth=Depends(require_dashboard_auth)):
    try:
        _, rows = history_rows()
    except (APIError, RequestException) as exc:
        raise HTTPException(503, "อ่านประวัติจาก Google Sheets ไม่สำเร็จ") from exc
    entries, order = {}, []
    for row in rows[1:]:
        row = row + [""] * (len(HISTORY_HEADER) - len(row))
        key = row[7] or ("row-" + str(len(order)))
        if key not in entries:
            entries[key] = {"id": row[7], "time": row[0], "channel": row[1], "recorder": row[2],
                            "status": row[8], "undoable": bool(row[7] and row[9]), "items": [], "total": 0.0}
            order.append(key)
        e = entries[key]
        e["items"].append({"student_id": row[3], "name": row[4], "detail": row[5]})
        e["total"] += clean_numeric(row[6])
        if row[8] == UNDONE:
            e["status"] = UNDONE
        e["undoable"] = e["undoable"] and e["status"] != UNDONE and bool(row[9])
    latest = [entries[k] for k in reversed(order)][:40]
    for e in latest:
        e["total"] = round(e["total"], 2)
    return {"entries": latest}


@app.post("/api/desk/undo")
def desk_undo(body: DeskUndo, _auth=Depends(require_dashboard_auth)):
    with _sheet_write_lock:
        try:
            ws, rows = history_rows()
            picked = [(i, r + [""] * (len(HISTORY_HEADER) - len(r))) for i, r in enumerate(rows) if i and r and len(r) > 7 and r[7] == body.id]
            if not picked:
                raise HTTPException(404, "ไม่พบรายการนี้ในประวัติ")
            if any(r[8] == UNDONE for _, r in picked):
                raise ValueError("รายการนี้ถูกยกเลิกไปแล้ว")
            if any(not r[9] for _, r in picked):
                raise ValueError("รายการนี้ไม่มีข้อมูลสำหรับยกเลิก กรุณาแก้ในชีตเอง")
            cells = [c for _, r in picked for c in json.loads(r[9])]
            live = load_tabs(with_formulas=True)
            updates = desk.import_requests(live, desk.undo_plan(live, cells))
            updates += [review.write(ws.id, i, 8, [UNDONE]) for i, _ in picked]
            first = picked[0][1]
            names = sorted({r[4] for _, r in picked})
            amount = sum(clean_numeric(r[6]) for _, r in picked)
            updates += history_request([["ยกเลิกรายการ", body.recorder.strip(), first[3] if len(names) == 1 else "",
                                         names[0] if len(names) == 1 else f"{len(names)} คน",
                                         f"ยกเลิก {first[1]} {body.id} ({first[0]})", -round(amount, 2), new_entry_id(), "", ""]])
            sheet.batch_update({"requests": updates})
            return {"success": True, "cells": len(cells)}
        except (ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(409, str(exc)) from exc
        except (APIError, RequestException) as exc:
            raise HTTPException(503, "ยกเลิกไม่สำเร็จ กรุณาเปิดชีตตรวจก่อนลองใหม่") from exc


@app.get("/api/desk/export")
def desk_export(_auth=Depends(require_dashboard_auth)):
    from gspread.utils import ExportFormat
    try:
        data = gc.export(SPREADSHEET_ID, ExportFormat.EXCEL)
    except (APIError, RequestException) as exc:
        raise HTTPException(503, "ดาวน์โหลดจาก Google Sheets ไม่สำเร็จ") from exc
    stamp = datetime.now(thailand_tz).strftime("%Y-%m-%d")
    return Response(content=data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="treasury-{stamp}.xlsx"', "Cache-Control": "no-store"})


def ai_problem(err):
    """Explain a Gemini failure in plain Thai so the treasurer knows what to fix."""
    text = str(err)
    print(f"❌ Gemini error: {text[:300]}")
    if not os.getenv("GEMINI_API_KEY"):
        return "ยังไม่ได้ตั้งคีย์ AI (GEMINI_API_KEY) ในเซิร์ฟเวอร์"
    if "API key not valid" in text or "UNAUTHENTICATED" in text or "PERMISSION_DENIED" in text:
        return ("คีย์ AI (GEMINI_API_KEY) ใช้ไม่ได้ ต้องสร้างคีย์ใหม่ที่ aistudio.google.com/apikey "
                "(ขึ้นต้นด้วย AIza) แล้วใส่ใน Render > Environment")
    if "RESOURCE_EXHAUSTED" in text or "429" in text:
        return "AI ถูกใช้ครบโควตาชั่วคราว รอสักครู่แล้วลองใหม่"
    return "AI ตอบไม่ได้ตอนนี้ ลองใหม่อีกครั้ง"


@app.get("/api/ai/status")
def ai_status(_auth=Depends(require_dashboard_auth)):
    try:
        ai_client.models.generate_content(model='gemini-2.5-flash', contents=["ตอบว่า ok"])
        return {"ok": True}
    except Exception as err:
        return {"ok": False, "detail": ai_problem(err)}


@app.post("/api/ai/chat")
def ai_chat(request: AIChatRequest, _auth=Depends(require_dashboard_auth)):
    try:
        # First, get real-time data from our helper function!
        data = get_realtime_data()
        
        # Prepare context with real-time data for AI!
        context = f"""
You are an AI financial assistant for the Food Engineering Department Treasurer. Use the following REAL-TIME data to answer the user's question in Thai only!

**Current Financial Data (Real-Time from Google Sheets):**
1. Budget (งบประมาณ): {data['starting_cash']:,.0f} THB
2. Total Expenses (รายจ่ายทั้งหมด): {data['total_expense_summary']:,.0f} THB
3. Remaining Budget (งบประมาณคงเหลือ): {data['net_cash_in_treasury']:,.0f} THB
4. Collection Progress (ความคืบหน้า): {data['total_collected_items']} items
5. Number of Expense Items: {data['expense_items_count']}

**Per Year Summary:**
"""
        for year, year_data in data['per_year_data'].items():
            context += f"- {year}: \n"
            context += f"  - Collected (เก็บได้): {year_data['total_collected']:,.0f} THB\n"
            context += f"  - Paid (จ่ายครบ): {year_data['paid_count']} people\n"
            context += f"  - Pending (ค้างจ่าย): {year_data['pending_count']} people\n"
            if year_data['monthly_data']:
                context += f"  - Monthly Data:\n"
                for month, amount in year_data['monthly_data'].items():
                    context += f"    - {month}: {amount:,.0f} THB\n"
        
        context += f"\n**Expense Breakdown (Category):**\n"
        for item in data['expense_chart_data']:
            context += f"- {item['name']}: {item['value']:,.0f} THB\n"
        
        context += f"\n**Pending Students (ค้างจ่าย):**\n"
        pending_students = [s for s in data['students'] if s['status'] == 'pending']
        if pending_students:
            for student in pending_students[:10]:  # Show first 10 to keep context short
                context += f"- {student['name']} ({student['year']}): {student['status_text']}\n"
            if len(pending_students) > 10:
                context += f"- ... and {len(pending_students) - 10} more\n"
        
        context += f"\n**Answer the user's question in THAI only! Use the real-time data above!**"
        
        # Use AI (you can replace this with Llama API!)
        try:
            prompt = f"{context}\n\nUser's question (in Thai): {request.message}"
            response = ai_client.models.generate_content(
                model='gemini-2.5-flash',
                contents=[prompt],
                config=types.GenerateContentConfig()
            )
            return {"response": response.text}
        except Exception as ai_err:
            raise HTTPException(503, ai_problem(ai_err)) from ai_err

    except HTTPException:
        raise
    except Exception as e:
        print(f"❌ AI Chat error: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
