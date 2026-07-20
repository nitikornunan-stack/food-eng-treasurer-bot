import os
import re
import json
import time
import hmac
import hashlib
import base64
import threading
from collections import deque
from datetime import datetime
import pytz
from typing import Optional
from fastapi import FastAPI, Request, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, field_validator, ValidationError
import gspread
from gspread.exceptions import WorksheetNotFound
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
SESSION_SECRET = os.getenv('SESSION_SECRET') or LINE_CHANNEL_SECRET or 'dev-only-insecure-secret'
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
    if not DASHBOARD_PASSWORD:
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

# In-memory idempotency guard: LINE retries webhook delivery if we don't ack fast enough,
# which would otherwise double-credit the same slip. Bounded so it can't grow unbounded.
_processed_message_ids = set()
_processed_message_order = deque()
_processed_lock = threading.Lock()
_MAX_PROCESSED_IDS = 2000

def mark_processed(message_id: str) -> bool:
    """Returns True the first time a message_id is seen, False on any repeat (duplicate webhook)."""
    with _processed_lock:
        if message_id in _processed_message_ids:
            return False
        _processed_message_ids.add(message_id)
        _processed_message_order.append(message_id)
        if len(_processed_message_order) > _MAX_PROCESSED_IDS:
            oldest = _processed_message_order.popleft()
            _processed_message_ids.discard(oldest)
        return True

# Serializes read-modify-write access to the Google Sheet so two slips arriving close
# together can't both read the same stale cell value and clobber each other's update.
_sheet_write_lock = threading.Lock()

# Google Sheets Auth
scopes = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
creds = Credentials.from_service_account_file(GOOGLE_SERVICE_ACCOUNT_FILE, scopes=scopes)
gc = gspread.authorize(creds)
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
    cleaned = re.sub(r'(นาย|นางสาว|น\.ส\.|ด\.ช\.|ด\.ญ\.)\s*', '', name or '')
    return re.sub(r'\s+', ' ', cleaned).strip()

def names_match(clean_target_name: str, db_name: str) -> bool:
    """Exact or substring match only. The old version also matched on the first 6
    characters or on 2+ shared name tokens, which was loose enough to credit the
    wrong classmate when names were similar — removed in favor of flagging as
    ambiguous instead of guessing."""
    if not clean_target_name or not db_name:
        return False
    if clean_target_name == db_name:
        return True
    return clean_target_name in db_name or db_name in clean_target_name

def first_name_token(name: str) -> str:
    parts = name.split()
    return parts[0] if parts else ""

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
    amount: float

class NudgeStudentRequest(BaseModel):
    student_name: str

class AIChatRequest(BaseModel):
    message: str

class StartingCashRequest(BaseModel):
    amount: float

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

            db_name = clean_person_name(row[1])
            if match_fn(db_name):
                results.append((tab_name, worksheet, idx + 1, row, header_row, db_name))
    return results

def find_student_in_all_tabs(sender_name: str):
    """Locate this student's row in every ปี tab where they appear. ปี1-ปี4 track the
    SAME cohort's dues across different academic years (not four different groups of
    students), so a student is expected to show up in more than one tab — that is not
    ambiguity. Ambiguity is only real when *one* tab contains more than one row
    matching the name (two different classmates with similar names).

    Returns (rows, matched_full_name) where rows is a list of
    (tab_name, worksheet, row_to_update, student_record, header_row) in STUDENT_TABS
    order, and matched_full_name is None for a normal exact/substring match, or the
    resolved roster name when matched via the first-name-only fallback below (so the
    caller can flag it for manual double-checking). Raises LookupError if it can't
    safely resolve a single student."""
    clean_target_name = clean_person_name(sender_name)

    all_matches = _scan_all_tabs_for_name(
        clean_target_name, lambda db_name: names_match(clean_target_name, db_name)
    )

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
        return found, None

    # Fallback: Thai banking apps commonly mask part of the payer's surname with
    # asterisks in the slip image itself, so Gemini only ever sees a fragment of it —
    # an exact/substring match on the full name can legitimately fail for a real,
    # registered student. Retry on first-name only, but only trust it when it
    # resolves to exactly one student across the whole roster; otherwise this would
    # reintroduce the same misattribution risk the loose matching removed earlier.
    target_first = first_name_token(clean_target_name)
    if target_first:
        first_name_matches = _scan_all_tabs_for_name(
            clean_target_name, lambda db_name: first_name_token(db_name) == target_first
        )
        by_identity = {}
        for tab_name, worksheet, row_idx, row, header_row, db_name in first_name_matches:
            by_identity.setdefault(db_name, []).append((tab_name, worksheet, row_idx, row, header_row))

        if len(by_identity) == 1:
            matched_name, rows = next(iter(by_identity.items()))
            print(f"⚠️ First-name-only fallback matched '{sender_name}' -> '{matched_name}'")
            found = [(tab_name, worksheet, row_idx, row, header_row) for tab_name, worksheet, row_idx, row, header_row in rows]
            return found, matched_name

        if len(by_identity) > 1:
            names_list = ", ".join(by_identity.keys())
            raise LookupError(
                f"⚠️ ไม่พบชื่อ '{sender_name}' ที่ตรงกันเป๊ะ แต่พบชื่อต้นคล้ายกันหลายคน ({names_list}) "
                f"กรุณาให้เหรัญญิกตรวจสอบและบันทึกยอดด้วยตนเอง"
            )

    raise LookupError(
        f"❓ ไม่พบชื่อ '{sender_name}' ในชีตปี1-ปี4 กรุณาตรวจสอบชื่อในสลิป หรือแจ้งเหรัญญิกให้เพิ่มชื่อในระบบ"
    )

def fill_tab_fifo(worksheet, row_to_update, student_record, header_row, tab_name, month, remaining_money):
    """Apply as much of remaining_money as needed to clear this tab's outstanding
    columns (FIFO, oldest column first, with the slip's stated month prioritized),
    then return what's left over for the next tab plus a summary of what changed."""
    expected_config = dict(EXPECTED_AMOUNTS.get(tab_name, {}))

    # For Year 3 and Year 4, analyze from actual sheet headers if config is empty.
    # Stops one column short of the end: the last column is the student's own
    # running-total column, not a payable month. Including it here (the original
    # bug) let a large-enough payment FIFO past every month and overwrite that
    # total cell with a raw number.
    if not expected_config and tab_name in ["ปี3", "ปี4"]:
        for col_idx in range(3, len(header_row) - 1):  # Start from column D (index 3)
            expected_config[col_idx + 1] = 100  # +1 because header_row is 0-indexed but we use 1-indexed columns

    # Track cells written during this call so the debt summary below reflects
    # payments just made instead of the stale pre-write snapshot.
    updated_cells = {}

    def get_cell_value(col_idx):
        if col_idx in updated_cells:
            return updated_cells[col_idx]
        current_value_str = student_record[col_idx - 1].strip() if col_idx <= len(student_record) else ""
        if current_value_str:
            cleaned_str = current_value_str.replace(',', '').replace('$', '').replace('฿', '').strip()
            if cleaned_str.replace('.', '', 1).lstrip('-').isdigit():
                return float(cleaned_str)
        return 0.0

    sorted_columns = sorted(expected_config.keys())
    target_col = find_column_for_month(header_row, expected_config, month)
    if target_col is not None and target_col in sorted_columns:
        sorted_columns.remove(target_col)
        sorted_columns.insert(0, target_col)

    print(f"🔍 [{tab_name}] Processing columns in order: {sorted_columns} (month match: {target_col})")

    filled_details = []
    for col_idx in sorted_columns:
        if remaining_money <= 0:
            break

        # Skip column 3 (status column) - NEVER touch it!
        if col_idx == 3:
            continue

        max_expected = expected_config.get(col_idx, 100)
        current_value = get_cell_value(col_idx)

        if current_value < max_expected:
            needed = round(max_expected - current_value, 2)
            pay = round(min(remaining_money, needed), 2)
            new_val = round(current_value + pay, 2)

            worksheet.update_cell(row_to_update, col_idx, new_val)
            updated_cells[col_idx] = new_val
            remaining_money = round(remaining_money - pay, 2)

            month_name = MONTH_NAMES.get(col_idx, f"คอลัมน์ {col_idx}")
            status = "ครบแล้ว" if new_val >= max_expected else f"คงเหลืออีก {max_expected - new_val:.0f}"
            filled_details.append(f"• [{tab_name}] {month_name} (คอลัมน์ {col_idx}): เติม {pay:.0f}฿ ({new_val:.0f}/{max_expected}฿ - {status})")

            print(f"💸 [{tab_name}] Updated column {col_idx}: {current_value:.0f} → {new_val:.0f} (paid {pay:.0f}฿)")
        else:
            print(f"  ✓ [{tab_name}] Column {col_idx} already full ({current_value:.0f}/{max_expected}฿)")

    remaining_debt = 0.0
    for col_idx in sorted_columns:
        if col_idx == 3:
            continue
        max_expected = expected_config.get(col_idx, 100)
        current_value = get_cell_value(col_idx)
        if current_value < max_expected:
            remaining_debt += (max_expected - current_value)

    # Keep the student's own running-total column (the sheet's last column) in
    # sync with what was actually just paid. Nothing else in this codebase ever
    # writes to that column, so if a row has no live SUM formula of its own it
    # silently drifts out of sync with the month columns the moment a payment
    # lands here — recompute and correct it every time instead of trusting it.
    total_col_idx = len(header_row)  # 1-indexed position of the sheet's last column
    true_total = round(sum(get_cell_value(c) for c in expected_config.keys()), 2)
    current_total_col_value = get_cell_value(total_col_idx)
    if abs(current_total_col_value - true_total) > 0.009:
        worksheet.update_cell(row_to_update, total_col_idx, true_total)
        print(f"🔧 [{tab_name}] Corrected running total column ({total_col_idx}): {current_total_col_value:.0f} → {true_total:.0f}")

    return remaining_money, filled_details, remaining_debt

def update_individual_income(sender_name: str, month: str, amount: float) -> str:
    try:
        tab_matches, matched_full_name = find_student_in_all_tabs(sender_name)
    except LookupError as e:
        return str(e)
    except Exception as e:
        print(f"❌ Error searching for student '{sender_name}': {str(e)}")
        return f"❌ เกิดข้อผิดพลาดขณะค้นหาชื่อ: {str(e)}"

    try:
        display_name = matched_full_name if matched_full_name else sender_name
        # Surfaced when the match came from the first-name-only fallback (surname
        # masked/misread on the slip) so the treasurer can double-check before trusting it.
        caveat = (
            f"⚠️ หมายเหตุ: จับคู่จากชื่อต้นเท่านั้น (สลิประบุว่า '{sender_name}') "
            f"กรุณาตรวจสอบว่าเป็นคนเดียวกับ '{matched_full_name}' จริง"
            if matched_full_name else None
        )

        # 🌟 Smart FIFO Debt Clearance across academic years: clear the oldest year's
        # outstanding dues first (ปี1 -> ปี2 -> ปี3 -> ปี4), carrying any leftover
        # amount forward, the same way payments FIFO across months within one year.
        remaining_money = round(amount, 2)
        all_filled_details = []
        total_remaining_debt = 0.0

        print(f"🔍 Remaining money to distribute across {[t[0] for t in tab_matches]}: {remaining_money} ฿")

        for tab_name, worksheet, row_to_update, student_record, header_row in tab_matches:
            remaining_money, filled_details, remaining_debt = fill_tab_fifo(
                worksheet, row_to_update, student_record, header_row, tab_name, month, remaining_money
            )
            all_filled_details.extend(filled_details)
            total_remaining_debt += remaining_debt

        if not all_filled_details:
            msg = f"✅ {display_name} จ่ายครบทุกปีการศึกษาแล้ว! ยอดค้างทั้งหมด: 0 ฿ 🎉"
            return f"{msg}\n{caveat}" if caveat else msg

        response_lines = [
            f"✅ บันทึกยอดของ {display_name} สำเร็จ!",
            ""
        ]
        response_lines.extend(all_filled_details)
        response_lines.append("")

        if remaining_money > 0:
            response_lines.append(f"💰 เงินเกิน: {remaining_money:.0f} ฿ (ถูกเก็บเป็นเงินทอน)")

        if total_remaining_debt == 0:
            response_lines.append("🎉 ยอดค้างทั้งหมดทุกปีการศึกษา: เคลียร์ครบแล้ว!")
        else:
            response_lines.append(f"📊 ยอดค้างทั้งหมดทุกปีการศึกษา: {total_remaining_debt:.0f} ฿")

        if caveat:
            response_lines.append("")
            response_lines.append(caveat)

        return "\n".join(response_lines)

    except Exception as e:
        print(f"❌ Error in update_individual_income: {str(e)}")
        import traceback
        traceback.print_exc()
        return f"❌ เกิดข้อผิดพลาด: {str(e)}"

# ==========================
# 4. API Endpoints
# ==========================
@app.get("/")
async def root():
    return {"message": "Food Engineering Treasurer Bot API", "status": "online"}

@app.post("/api/auth/login")
async def login(request: LoginRequest):
    if not DASHBOARD_PASSWORD:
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
        handler.handle(body.decode('utf-8'), x_line_signature)
    except InvalidSignatureError:
        raise HTTPException(status_code=400, detail="Invalid signature")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="Invalid body encoding")
    return {"status": "success"}

@handler.add(MessageEvent, message=ImageMessageContent)
def handle_image(event):
    message_id = event.message.id
    reply_token = event.reply_token

    # LINE retries webhook delivery if we don't ack fast enough (Gemini + Sheets
    # calls can exceed that window) — without this guard a retry double-credits the slip.
    if not mark_processed(message_id):
        print(f"⚠️ Skipping duplicate webhook delivery for message {message_id}")
        return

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
                print(f"🧠 Result: {result}")
                # Serializes sheet read-modify-write so two slips arriving close
                # together can't race on the same cell and silently drop an update.
                with _sheet_write_lock:
                    status_msg = update_individual_income(result.sender_name, result.month, result.amount)
                print(f"📊 Status: {status_msg}")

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

def get_realtime_data():
    sheet = gc.open_by_key(SPREADSHEET_ID)
    expense_sheet = sheet.worksheet("รายจ่าย")
    
    # 1. ดึงข้อมูลรายจ่ายแบบสดๆ Real-time
    expense_rows = expense_sheet.get_all_values()
    headers_expense = [h.strip() for h in expense_rows[0]] if expense_rows else []
    
    total_starting_funds = 0.0
    total_expense = 0.0
    expenses_list = []
    category_map = {}
    
    # หาดัชนีคอลัมน์ของชีตรายจ่าย
    col_c_idx = 2  # คอลัมน์ C (0-indexed)
    col_d_idx = 3  # คอลัมน์ D (0-indexed)
    
    # ดึงค่าผลรวมจากบรรทัดสุดท้ายของชีตรายจ่าย
    if len(expense_rows) > 1:
        last_row = expense_rows[-1]
        if len(last_row) > col_c_idx:
            total_starting_funds = clean_numeric(last_row[col_c_idx])
        if len(last_row) > col_d_idx:
            total_expense = clean_numeric(last_row[col_d_idx])

    # วนลูปเก็บรายละเอียดค่าใช้จ่ายจริง (ข้ามหัวตารางและบรรทัดสรุปผลท้ายสุด)
    for row in expense_rows[1:-1]:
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
            if "รายละเอียด" in h or "รายการ" in h:
                desc = val
            elif "ค่าใช้จ่าย" in h:
                amount_val = clean_numeric(val)
            elif "หมวดหมู่" in h:
                cat = val if val else "อื่นๆ"
            elif "วันที่" in h:
                date_str = val

        if amount_val > 0 or desc:
            if amount_val > 0:
                category_map[cat] = category_map.get(cat, 0.0) + amount_val
            
            expenses_list.append({
                "description": desc,
                "category": cat,
                "amount": amount_val,
                "date": date_str
            })

    # 2. ประมวลผลข้อมูลแต่ละชั้นปีแบบ Real-time (ไม่ใช้เลขค่าคงที่ล็อกตายตัว)
    years = ["ปี1", "ปี2", "ปี3", "ปี4"]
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
                "monthly_data": {headers[col_idx]: 0.0 for col_idx in range(3, total_col_idx) if col_idx < len(headers)}
            }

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
                has_pending_month = False
                total_shortage = 0.0
                
                for col_idx in range(3, total_col_idx):
                    col_1indexed = col_idx + 1
                    month_expected = expected_config.get(col_1indexed, 0)
                    
                    if col_idx >= len(row):
                        continue
                    
                    cell_val_str = str(row[col_idx]).strip()
                    cell_val = clean_numeric(cell_val_str)

                    # รวมยอดรายเดือนจากค่าจริงในแถวนักศึกษาแต่ละคน (แทนแถวสรุปคงที่)
                    if col_idx < len(headers):
                        per_year_data[year_sheet_name]["monthly_data"][headers[col_idx]] += cell_val

                    # ถ้าไม่มีค่าที่คาดหวัง (คอลัมน์ไม่อยู่ใน config) ให้ข้าม
                    if month_expected == 0:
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
                        has_pending_month = True
                        total_shortage += (month_expected - cell_val)
                
                actual_total_paid = clean_numeric(row[total_col_idx]) if total_col_idx < len(row) else 0.0
                per_year_data[year_sheet_name]["total_collected"] += actual_total_paid

                # ตัดสินสถานะภาพการค้างชำระกองกลาง
                if not has_pending_month:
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
                    "is_special": is_special_status
                })
                
            per_year_data[year_sheet_name]["students_count"] = year_active_students
            per_year_data[year_sheet_name]["paid_count"] = year_paid_count
            per_year_data[year_sheet_name]["pending_count"] = year_pending_count
            per_year_data[year_sheet_name]["total_collected"] = round(per_year_data[year_sheet_name]["total_collected"], 2)
            per_year_data[year_sheet_name]["monthly_data"] = {
                m: round(v, 2) for m, v in per_year_data[year_sheet_name]["monthly_data"].items()
            }

        except Exception as sheet_err:
            print(f"เกิดข้อผิดพลาดในการคำนวณชีต {year_sheet_name}: {sheet_err}")
            
    #คำนวณเงินคงเหลือหลักสุทธิให้ตรงกันเป๊ะ
    net_cash = total_starting_funds - total_expense
    
    return {
        "total_collected_items": f"{total_paid_items} / {total_expected_items}", # ส่งไปแมปที่กล่องความคืบหน้าแทนหน่วยคน
        "total_expense_summary": total_expense,
        "net_cash_in_treasury": net_cash,
        "students": all_students,
        "expenses": expenses_list, # รายละเอียดประวัติค่าใช้จ่ายทั้งหมดส่งไปดึงขึ้นตารางเรียลไทม์
        "expense_chart_data": [{"name": k, "value": round(v, 2)} for k, v in category_map.items()], # ส่งไปวาดรูปวงกลมสัดส่วนค่าใช้จ่ายเรียลไทม์
        "starting_cash": total_starting_funds,
        "per_year_data": per_year_data,
        "expense_items_count": len(expenses_list) # อิงจำนวนรายการจากความยาวของอาร์เรย์จริงในกูเกิลชีต
    }

@app.get("/api/dashboard/summary")
async def get_dashboard_summary(_auth=Depends(require_dashboard_auth)):
    try:
        return get_realtime_data()
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/expenses/add")
async def add_expense(expense: ExpenseEntry, _auth=Depends(require_dashboard_auth)):
    try:
        expense_sheet = sheet.worksheet(TAB_MAPPING["expenses"])
        all_values = expense_sheet.get_all_values()
        header_row = all_values[0] if all_values else []
        print(f"🔍 Expense sheet header: {header_row}")
        print(f"🔍 Number of columns in sheet: {len(header_row) if header_row else 0}")
        print(f"🔍 Adding expense: description={expense.description}, category={expense.category}, amount={expense.amount}")
        
        # Prepare row with correct number of empty columns to match sheet structure
        row_data = ["" for _ in range(len(header_row))]
        
        # Map fields based on header names (cleaned)
        for col_idx, header in enumerate(header_row):
            clean_header = header.strip()
            if clean_header == "วันที่" or clean_header == "Date":
                row_data[col_idx] = datetime.now(thailand_tz).strftime("%d/%m/%Y")
            elif clean_header == "รายละเอียด" or clean_header == "Description":
                row_data[col_idx] = expense.description
            elif clean_header == "หมวดหมู่" or clean_header == "Category":
                row_data[col_idx] = expense.category
            elif "ค่าใช้จ่าย" in clean_header or "cost" in clean_header.lower():
                row_data[col_idx] = expense.amount
        
        print(f"🔍 Appending row data: {row_data}")
        expense_sheet.append_row(row_data)
        
        return {"success": True, "message": "เพิ่มรายการจ่ายสำเร็จ"}
    except Exception as e:
        print(f"❌ Error adding expense: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")

@app.post("/api/line/nudge")
async def nudge_student(request: NudgeStudentRequest, _auth=Depends(require_dashboard_auth)):
    try:
        # Get LINE Messaging API client
        with ApiClient(line_config) as api_client:
            messaging_api = MessagingApi(api_client)
            
            # Note: For this to work, you need the student's LINE user ID
            # This is a placeholder - you would need a way to map student names to LINE user IDs
            # For now, just log it
            message = f"สวัสดี {request.student_name}!\nกรุณาโอนเงินกองกลางสาขาวิศวกรรมอาหารให้เรียบร้อยด้วยครับ 😊"
            print(f"🔔 Would send LINE message to {request.student_name}: {message}")
            
            return {
                "success": True, 
                "message": "System ready for LINE nudging (requires user ID mapping)"
            }
    except Exception as e:
        print(f"❌ Error nudging student: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")

@app.post("/api/starting-cash/set")
async def set_starting_cash(request: StartingCashRequest, _auth=Depends(require_dashboard_auth)):
    try:
        expense_sheet = sheet.worksheet(TAB_MAPPING["expenses"])
        all_values = expense_sheet.get_all_values()
        header_row = all_values[0] if all_values else []
        
        # Find if there's already a starting cash row
        found_row = -1
        for idx, row in enumerate(all_values):
            if idx == 0:
                continue  # Skip header
            desc = str(row[0] if len(row) > 0 else "").strip()
            if "เงินเริ่มต้น" in desc or "เริ่มต้น" in desc:
                found_row = idx + 1  # Convert to 1-indexed
                break
        
        # Prepare row data
        row_data = ["" for _ in range(len(header_row))]
        for col_idx, header in enumerate(header_row):
            clean_header = header.strip()
            if clean_header == "วันที่" or clean_header == "Date":
                row_data[col_idx] = datetime.now(thailand_tz).strftime("%d/%m/%Y")
            elif clean_header == "รายละเอียด" or clean_header == "Description":
                row_data[col_idx] = "เงินเริ่มต้นในคลัง"
            elif clean_header == "หมวดหมู่" or clean_header == "Category":
                row_data[col_idx] = "เงินทุน"
            elif "ค่าใช้จ่าย" in clean_header or "cost" in clean_header.lower():
                row_data[col_idx] = request.amount
        
        if found_row != -1:
            # Update existing row
            expense_sheet.update(f"A{found_row}:{chr(64 + len(header_row))}{found_row}", [row_data])
        else:
            # Append new row
            expense_sheet.append_row(row_data)
        
        return {"success": True, "message": "บันทึกเงินเริ่มต้นสำเร็จ"}
    except Exception as e:
        print(f"❌ Error setting starting cash: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")

@app.post("/api/ai/chat")
async def ai_chat(request: AIChatRequest, _auth=Depends(require_dashboard_auth)):
    try:
        # First, get real-time data from our helper function!
        data = get_realtime_data()
        
        # Prepare context with real-time data for AI!
        context = f"""
You are an AI financial assistant for the Food Engineering Department Treasurer. Use the following REAL-TIME data to answer the user's question in Thai only!

**Current Financial Data (Real-Time from Google Sheets):**
1. Starting Cash (เงินเริ่มต้น): {data['starting_cash']:,.0f} THB
2. Total Expenses (รายจ่ายทั้งหมด): {data['total_expense_summary']:,.0f} THB
3. Net Cash Left (เงินคงเหลือ): {data['net_cash_in_treasury']:,.0f} THB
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
            return {"response": "AI service temporarily unavailable. Please try again later."}
        
    except Exception as e:
        print(f"❌ AI Chat error: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
