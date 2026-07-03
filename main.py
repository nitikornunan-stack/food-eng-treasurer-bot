import os
import re
import json
from datetime import datetime
import pytz
from typing import Optional
from fastapi import FastAPI, Request, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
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

# CORS configuration for frontend (allow all origins for dev)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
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

# ==========================
# 2. Pydantic Models
# ==========================
class SlipResult(BaseModel):
    sender_name: str
    amount: float
    date_time: str
    month: str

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
    response = ai_client.models.generate_content(
        model='gemini-2.5-flash',
        contents=[
            types.Part.from_bytes(data=image_bytes, mime_type='image/png'),
            prompt
        ],
        config=types.GenerateContentConfig(response_mime_type="application/json")
    )
    data = json.loads(response.text.strip())
    return SlipResult(**data)

def update_individual_income(tab_name: str, sender_name: str, month: str, amount: float) -> str:
    try:
        worksheet = sheet.worksheet(tab_name)
        records = worksheet.get_all_values()
        if not records:
            return "❌ ไม่สามารถอ่านข้อมูลได้"

        # 🌟 Get expected amounts configuration for this tab
        expected_config = EXPECTED_AMOUNTS.get(tab_name, {})

        # For Year 3 and Year 4, analyze from actual sheet headers if config is empty
        if not expected_config and tab_name in ["ปี3", "ปี4"]:
            header_row = records[0] if records else []
            for col_idx in range(3, len(header_row)):  # Start from column D (index 3)
                # Default to 100 for all columns in Year 3/4
                expected_config[col_idx + 1] = 100  # +1 because header_row is 0-indexed but we use 1-indexed columns

        print(f"🔍 Expected config for {tab_name}: {expected_config}")

        # Find the student (with improved name matching)
        # 🌟 Improved: Remove prefixes but keep spaces between name parts
        clean_target_name = re.sub(r'(นาย|นางสาว|น\.ส\.|ด\.ช\.|ด\.ญ\.)\s*', '', sender_name)
        # Also remove extra spaces but keep single space between name parts
        clean_target_name = re.sub(r'\s+', ' ', clean_target_name).strip()

        print(f"🔍 Searching for: '{clean_target_name}' (original: '{sender_name}')")

        row_to_update = -1
        student_record = None

        for idx, row in enumerate(records):
            if idx < 1 or len(row) < 2:
                continue

            # Skip summary rows (ยอดรวม...)
            if "ยอดรวม" in row[1] or "รวม" in row[1]:
                print(f"  Skipping summary row {idx+1}: {row[1]}")
                continue

            # Skip rows with empty name!
            if not row[1] or len(row[1].strip()) == 0:
                print(f"  Skipping empty row {idx+1}")
                continue

            # Clean database name similarly
            db_name = re.sub(r'(นาย|นางสาว|น\.ส\.|ด\.ช\.|ด\.ญ\.)\s*', '', row[1])
            db_name = re.sub(r'\s+', ' ', db_name).strip()

            print(f"  Checking row {idx+1}: '{row[1]}' (clean: '{db_name}')")

            # 🌟 Enhanced matching logic with multiple strategies
            match_found = False

            # Strategy 1: Exact match
            if clean_target_name == db_name:
                print(f"  ✅ Exact match!")
                match_found = True

            # Strategy 2: Contains (target in db or db in target)
            elif clean_target_name in db_name or db_name in clean_target_name:
                print(f"  ✅ Contains match!")
                match_found = True

            # Strategy 3: First 6 characters match (for partial names)
            elif len(clean_target_name) >= 6 and len(db_name) >= 6:
                if clean_target_name[:6] == db_name[:6]:
                    print(f"  ✅ First 6 chars match!")
                    match_found = True

            # Strategy 4: Split into parts and check if all parts exist
            else:
                target_parts = set(clean_target_name.split())
                db_parts = set(db_name.split())
                # Check if at least 2 parts match (for names with 2+ parts)
                if len(target_parts) >= 2 and len(db_parts) >= 2:
                    common_parts = target_parts.intersection(db_parts)
                    if len(common_parts) >= 2:
                        print(f"  ✅ Multiple parts match: {common_parts}")
                        match_found = True

            if match_found:
                print(f"✅ Found match at row {idx+1}!")
                row_to_update = idx + 1
                student_record = row
                break

        if row_to_update == -1:
            return f"❓ ไม่พบชื่อ {sender_name} ใน {tab_name}"

        # 🌟 Smart FIFO Debt Clearance Logic
        remaining_money = amount
        filled_details = []
        total_remaining_debt = 0

        # Sort columns by index (left to right = oldest to newest)
        sorted_columns = sorted(expected_config.keys())

        print(f"🔍 Processing columns in FIFO order: {sorted_columns}")
        print(f"🔍 Remaining money to distribute: {remaining_money} ฿")

        for col_idx in sorted_columns:
            if remaining_money <= 0:
                break

            # Skip column 3 (status column) - NEVER touch it!
            if col_idx == 3:
                continue

            # Get expected amount for this column
            max_expected = expected_config.get(col_idx, 100)

            # 🛡️ Safe value parsing with error handling
            current_value_str = student_record[col_idx-1].strip() if col_idx <= len(student_record) else ""
            current_value = 0.0
            try:
                if current_value_str:
                    # Remove commas, currency symbols, etc.
                    cleaned_str = current_value_str.replace(',', '').replace('$', '').replace('฿', '').strip()
                    if cleaned_str.replace('.', '', 1).isdigit():
                        current_value = float(cleaned_str)
            except (ValueError, AttributeError):
                current_value = 0.0
                print(f"  ⚠️ Non-numeric value in column {col_idx}: '{current_value_str}' - treating as 0")

            # Calculate remaining debt for this column
            if current_value < max_expected:
                needed = max_expected - current_value
                total_remaining_debt += needed

                # Fill this column
                pay = min(remaining_money, needed)
                new_val = current_value + pay

                # Update Google Sheets
                worksheet.update_cell(row_to_update, col_idx, new_val)
                remaining_money -= pay

                # Get month name for user-friendly message
                month_name = MONTH_NAMES.get(col_idx, f"คอลัมน์ {col_idx}")

                # Format detail message
                status = "ครบแล้ว" if new_val >= max_expected else f"คงเหลืออีก {max_expected - new_val:.0f}"
                filled_details.append(f"• {month_name} (คอลัมน์ {col_idx}): เติม {pay:.0f}฿ ({new_val:.0f}/{max_expected}฿ - {status})")

                print(f"💸 Updated column {col_idx}: {current_value:.0f} → {new_val:.0f} (paid {pay:.0f}฿)")
            else:
                # Column already full
                print(f"  ✓ Column {col_idx} already full ({current_value:.0f}/{max_expected}฿)")

        # Calculate total remaining debt after payment
        remaining_debt_after = 0
        for col_idx in sorted_columns:
            if col_idx == 3:
                continue
            max_expected = expected_config.get(col_idx, 100)
            current_value_str = student_record[col_idx-1].strip() if col_idx <= len(student_record) else ""
            current_value = 0.0
            try:
                if current_value_str:
                    cleaned_str = current_value_str.replace(',', '').replace('$', '').replace('฿', '').strip()
                    if cleaned_str.replace('.', '', 1).isdigit():
                        current_value = float(cleaned_str)
            except (ValueError, AttributeError):
                current_value = 0.0
            if current_value < max_expected:
                remaining_debt_after += (max_expected - current_value)

        # 🎨 User-friendly response message
        if not filled_details:
            return f"✅ {sender_name} จ่ายครบทุกช่องแล้ว! ยอดค้างทั้งหมด: 0 ฿ 🎉"

        response_lines = [
            f"✅ บันทึกยอดของ {sender_name} สำเร็จ!",
            ""
        ]
        response_lines.extend(filled_details)
        response_lines.append("")

        if remaining_money > 0:
            response_lines.append(f"💰 เงินเกิน: {remaining_money:.0f} ฿ (ถูกเก็บเป็นเงินทอน)")

        if remaining_debt_after == 0:
            response_lines.append("🎉 ยอดค้างทั้งหมดของปีนี้: เคลียร์ครบแล้ว!")
        else:
            response_lines.append(f"📊 ยอดค้างทั้งหมดของปีนี้: {remaining_debt_after:.0f} ฿")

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

@app.post("/webhook")
async def line_webhook(request: Request, x_line_signature: str = Header(None)):
    body = await request.body()
    try:
        handler.handle(body.decode('utf-8'), x_line_signature)
    except InvalidSignatureError:
        raise HTTPException(status_code=400, detail="Invalid signature")
    return {"status": "success"}

@handler.add(MessageEvent, message=ImageMessageContent)
def handle_image(event):
    message_id = event.message.id
    reply_token = event.reply_token
    try:
        with ApiClient(line_config) as api_client:
            blob_api = MessagingApiBlob(api_client)
            image_bytes = blob_api.get_message_content(message_id)
            
            result = analyze_slip_with_gemini(image_bytes)
            print(f"🧠 Result: {result}")
            
            status_msg = update_individual_income(TAB_MAPPING["year3"], result.sender_name, result.month, result.amount)
            print(f"📊 Status: {status_msg}")
            
            messaging_api = MessagingApi(api_client)
            messaging_api.reply_message(
                ReplyMessageRequest(
                    reply_token=reply_token,
                    messages=[TextMessage(text=status_msg)]
                )
            )
    except Exception as e:
        print(f"❌ {str(e)}")

@app.get("/api/dashboard/summary")
async def get_dashboard_summary():
    try:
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
                
                if "ค่าใช้จ่าย" in h:
                    amount_val = clean_numeric(val)
                elif "รายละเอียด" in h or "รายการ" in h:
                    desc = val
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
                summary_row_idx = 60  # Row 61 in Google Sheets is 0-indexed 60
                summary_row = rows[summary_row_idx] if len(rows) > summary_row_idx else []
                
                # หาคอลัมน์ ยอดรวมรายบุคคล (คอลัมน์สุดท้ายของตาราง)
                total_col_idx = len(headers) - 1
                
                # Get expected amounts config for this year
                expected_config = EXPECTED_AMOUNTS.get(year_sheet_name, {})
                # For Year 3 and 4, if no config, use default 100 for all columns from 3 to total_col_idx-1
                if not expected_config and year_sheet_name in ["ปี3", "ปี4"]:
                    for col in range(4, total_col_idx + 1):  # 1-indexed
                        expected_config[col] = 100
                
                # ดึงเงินสุทธิที่เก็บได้ของชั้นปีนี้จากบรรทัดสุดท้ายโดยตรง
                year_total_collected = clean_numeric(summary_row[total_col_idx]) if total_col_idx < len(summary_row) else 0.0
                
                per_year_data[year_sheet_name] = {
                    "total_collected": year_total_collected,
                    "students_count": 0,
                    "paid_count": 0,
                    "pending_count": 0,
                    "monthly_data": {}
                }
                
                # อ่านยอดรวมรายเดือนจากบรรทัดสรุปผลท้ายตารางส่งไปให้แดชบอร์ดแสดงผล
                for col_idx in range(3, total_col_idx):
                    if col_idx < len(headers) and col_idx < len(summary_row):
                        m_name = headers[col_idx]
                        per_year_data[year_sheet_name]["monthly_data"][m_name] = clean_numeric(summary_row[col_idx])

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
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/expenses/add")
async def add_expense(expense: ExpenseEntry):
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
                row_data[col_idx] = datetime.now().strftime("%d/%m/%Y")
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
async def nudge_student(request: NudgeStudentRequest):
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
async def set_starting_cash(request: StartingCashRequest):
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
                row_data[col_idx] = datetime.now().strftime("%d/%m/%Y")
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
async def ai_chat(request: AIChatRequest):
    try:
        # First, get current financial data to provide context to the AI
        expense_sheet = sheet.worksheet(TAB_MAPPING["expenses"])
        all_expenses = expense_sheet.get_all_records()
        
        total_expense = 0
        category_map = {}
        for item in all_expenses:
            cost = clean_numeric(item.get('ค่าใช้จ่าย (ทั้งหมด)', 0))
            category = str(item.get('หมวดหมู่', 'อื่นๆ')).strip()
            if cost > 0:
                total_expense += cost
                category_map[category] = category_map.get(category, 0.0) + cost
        
        # Get student data from all years to calculate total_collected
        total_collected = 0
        years = ["ปี1", "ปี2", "ปี3", "ปี4"]
        paid_count = 0
        pending_count = 0
        
        for year_sheet_name in years:
            try:
                year_sheet = sheet.worksheet(year_sheet_name)
                rows = year_sheet.get_all_values()
                if not rows:
                    continue
                
                headers = rows[0]
                total_col_idx = len(headers) - 1
                summary_row = rows[-1]
                
                if total_col_idx < len(summary_row):
                    total_collected += clean_numeric(summary_row[total_col_idx])
                
                # Count paid/pending students
                for row in rows[1:-1]:
                    if len(row) < 3:
                        continue
                    student_name = row[1].strip()
                    status_col = row[2].strip() if len(row) > 2 else ""
                    
                    if not student_name or "ยอดรวม" in student_name or "รวม" in student_name:
                        continue
                    if any(kw in status_col for kw in ["พ้นสภาพ", "ลาออก", "ถอนสภาพ"]):
                        continue
                        
                    actual_paid = 0
                    if total_col_idx < len(row):
                        actual_paid = clean_numeric(row[total_col_idx])
                        
                    required_amount = 0
                    if year_sheet_name == "ปี1":
                        required_amount = 600
                    elif year_sheet_name == "ปี2":
                        required_amount = 550
                    elif year_sheet_name == "ปี3":
                        now = datetime.now(thailand_tz)
                        required_amount = 100 if now.month >=7 else 50
                        
                    if actual_paid >= required_amount:
                        paid_count += 1
                    else:
                        pending_count +=1
                        
            except:
                continue
                
        # Prepare context
        context = f"""
Current financial data for Food Engineering department:
- Total collected: {total_collected:.2f} THB
- Total expenses: {total_expense:.2f} THB
- Students who have paid: {paid_count}
- Students who haven't paid yet: {pending_count}
- Expense breakdown by category: {', '.join([f'{cat}: {val:.2f} THB' for cat, val in category_map.items()])}
        """
        
        # Use Gemini as fallback (or replace with your Llama API)
        # For Llama 3.3 70B Versatile, you need to use the appropriate API
        try:
            prompt = f"{context}\n\nUser question: {request.message}"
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
