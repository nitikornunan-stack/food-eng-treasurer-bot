import os
import re
import json
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, Request, HTTPException, Header
from pydantic import BaseModel
import gspread
from google.oauth2.service_account import Credentials
from google import genai
from google.genai import types
from dotenv import load_dotenv

# นำเข้าตัวควบคุม LINE Bot SDK v3 ตัวจริงตามโครงสร้างหลักของปลื้ม
from linebot.v3 import WebhookHandler
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (
    Configuration,
    ApiClient,
    MessagingApi,
    MessagingApiBlob,
    ReplyMessageRequest,
    TextMessage
)
from linebot.v3.webhooks import MessageEvent, ImageMessageContent

load_dotenv()

app = FastAPI(title="Food Engineering Treasurer Bot API")

# =====================================================================
# 1. SETTINGS & CONFIGURATION
# =====================================================================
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

# 🛠️ เจาะจงเลขคอลัมน์ตามไฟล์จริงของปลื้ม (คอลัมน์ 1=รหัส, 2=ชื่อ-นามสกุล, 3=สถานะ)
# ปี 3 และ ปี 4 โครงสร้างคอลัมน์เดือนตรงกันเป๊ะ
COLUMN_MAPPING_YEAR3_4 = {
    "มิถุนายน": 3, "กรกฎาคม": 3, "สิงหาคม": 3,     # คอลัมน์ที่ 3 (ผสานกลุ่มเทอม 1)
    "กันยายน": 4, "ตุลาคม": 4, "พฤศจิกายน": 4,     # คอลัมน์ที่ 4 (ผสานกลุ่มกลางเทอม)
    "ธันวาคม": 5, "มกราคม": 5, "กุมภาพันธ์": 5, "มีนาคม": 5  # คอลัมน์ที่ 5 (กลุ่มปลายเทอม)
}

# สำหรับปี 2 (คอลัมน์แยกเดือนเดี่ยวๆ ตามชีตจริง)
COLUMN_MAPPING_YEAR2 = {
    "มิถุนายน": 4, "กรกฎาคม": 5, "สิงหาคม": 6, "กันยายน": 7,
    "ตุลาคม": 8, "พฤศจิกายน": 9, "ธันวาคม": 10, "มกราคม": 11, "กุมภาพันธ์": 11, "มีนาคม": 11
}

# สำหรับปี 1
COLUMN_MAPPING_YEAR1 = {
    "สิงหาคม": 4, "กันยายน": 5, "ตุลาคม": 6, "ธันวาคม": 7, "มกราคม": 8, "กุมภาพันธ์": 9, "มีนาคม": 10
}

scopes = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
creds = Credentials.from_service_account_file(GOOGLE_SERVICE_ACCOUNT_FILE, scopes=scopes)
gc = gspread.authorize(creds)
sheet = gc.open_by_key(SPREADSHEET_ID)

ai_client = genai.Client(api_key=os.getenv('GEMINI_API_KEY'))

class SlipResult(BaseModel):
    sender_name: str
    amount: float
    date_time: str
    month: str

# =====================================================================
# 2. CORE FUNCTIONS
# =====================================================================
def analyze_slip_with_gemini(image_bytes: bytes) -> SlipResult:
    """ส่งรูปภาพสลิปให้ Gemini 2.5 Flash ช่วยแกะข้อมูลโครงสร้าง"""
    prompt = """
    คุณคือ AI ผู้ช่วยเหรัญญิกสาขาวิศวกรรมอาหาร หน้าที่ของคุณคือการอ่านสลิปโอนเงินนี้อย่างแม่นยำ
    โปรดวิเคราะห์และส่งผลลัพธ์กลับมาในรูปแบบ JSON ที่มี key ดังต่อไปนี้เท่านั้น (ห้ามมีคำเกริ่นนำใดๆ ทั้งสิ้น):
    - sender_name: ชื่อ-นามสกุลของผู้โอนเงินภาษาไทย (พยายามแปลงภาษาอังกฤษในสลิปให้เป็นชื่อไทยที่ถูกต้อง ไม่มีคำนำหน้าชื่อ)
    - amount: จำนวนเงินที่โอนจริง (ตัวเลขทศนิยม เช่น 50.00 หรือ 100.00)
    - date_time: วันและเวลาที่โอนเงินในสลิป
    - month: วิเคราะห์ว่าสลิปนี้โอนในเดือนไทยอะไร (เช่น 'มิถุนายน', 'กรกฎาคม', 'สิงหาคม') ให้ส่งคีย์เดือนออกมาตรงๆ
    """
    
    response = ai_client.models.generate_content(
        model='gemini-2.5-flash',
        contents=[
            types.Part.from_bytes(data=image_bytes, mime_type='image/png'),
            prompt
        ],
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    
    data = json.loads(response.text.strip())
    return SlipResult(**data)

def update_individual_income(tab_name: str, sender_name: str, month: str, amount: float) -> str:
    """ฟังก์ชันล็อกพิกัดคอลัมน์เดือน และถ้ามีเงินเหลือจะถมช่องว่างอัตโนมัติ!"""
    try:
        worksheet = sheet.worksheet(tab_name)
        records = worksheet.get_all_values()
        
        if not records:
            return "❌ ไม่สามารถอ่านข้อมูลในหน้าแท็บได้"

        # ค้นหาแถวชื่อของเพื่อนคนนั้นก่อน
        clean_target_name = re.sub(r'(นาย|นางสาว|\s+)', '', sender_name)
        row_to_update = -1
        student_record = None
        
        for idx, row in enumerate(records):
            if idx < 1 or len(row) < 2:  # ข้ามหัวตาราง
                continue
            db_name = re.sub(r'(นาย|นางสาว|\s+)', '', row[1])
            if clean_target_name in db_name or db_name in clean_target_name:
                row_to_update = idx + 1  # ล็อกแถวจริงบน Google Sheets
                student_record = row
                break
                
        if row_to_update == -1:
            return f"❓ ตรวจพบสลิปของ '{sender_name}' จำนวน {amount} ฿ แต่ระบบหาชื่อไม่เจอในแท็บ {tab_name}"

        # เลือกคอลัมน์ตามแท็บปีจริง
        if tab_name in ["ปี3", "ปี4"]:
            target_columns = [3, 4, 5]  # คอลัมน์ช่องกลุ่มเดือนย่อย
        elif tab_name == "ปี2":
            target_columns = [4, 5, 6, 7, 8, 9, 10, 11]
        elif tab_name == "ปี1":
            target_columns = [4, 5, 6, 7, 8, 9, 10]
        else:
            target_columns = []

        # 🧠 เริ่มลอจิกสุดเจ๋ง: ไล่ถมเงินลงช่องว่าง (สมมติเก็บงวดละ 100 บาท)
        remaining_money = amount
        filled_details = []
        
        for col_idx in target_columns:
            if remaining_money <= 0:
                break
                
            # เช็กว่าช่องคอลัมน์นี้ในแถวของเพื่อนคนนี้ว่างอยู่ไหม (หรือยังจ่ายไม่ครบ 100)
            current_value_str = student_record[col_idx - 1].strip() if col_idx <= len(student_record) else ""
            current_value = 0.0
            if current_value_str.replace('.', '', 1).isdigit():
                current_value = float(current_value_str)
            
            if current_value < 100.0:
                needed_money = 100.0 - current_value
                # ดูว่าเงินที่โอนมาพอกับที่ต้องเติมไหม
                pay_amount = min(remaining_money, needed_money)
                
                # อัปเดตเงินเข้าไปในช่องนั้น
                new_value = current_value + pay_amount
                worksheet.update_cell(row_to_update, col_idx, new_value)
                
                remaining_money -= pay_amount
                filled_details.append(f"คอลัมน์ช่องที่ {col_idx} เพิ่มไป {pay_amount} ฿")

        if not filled_details:
            return f"ℹ️ คุณ {sender_name} จ่ายครบทุกช่องแล้ว ยอดเงิน {amount} ฿ นี้จึงยังไม่ได้ถูกหักไปไหนครับปลื้ม"
            
        return f"✅ [แท็บ {tab_name}] บันทึกยอดทบสำเร็จ! หักล้างยอดค้างของ {sender_name} เรียบร้อย: {', '.join(filled_details)}"
        
    except Exception as e:
        return f"❌ เกิดปัญหาขณะบันทึกเงินลงพิกัดชีต: {str(e)}"

# =====================================================================
# 3. API ENDPOINTS
# =====================================================================
@app.get("/")
async def root():
    return {"message": "Food Engineering Treasurer Bot API is running", "status": "online"}

@app.post("/webhook/line")
async def line_bot_webhook(request: Request, x_line_signature: str = Header(None)):
    """ดักรับเหตุการณ์ส่งภาพสลิปจาก LINE และสั่งประมวลผลทันที"""
    body = await request.body()
    try:
        handler.handle(body.decode('utf-8'), x_line_signature)
    except InvalidSignatureError:
        raise HTTPException(status_code=400, detail="Invalid signature")
    return {"status": "success"}

@handler.add(MessageEvent, message=ImageMessageContent)
def handle_image_message(event):
    """ฟังก์ชันดึงรูปสลิปจากเซิร์ฟเวอร์ LINE บล็อกจริง ส่งต่อให้ระบบอัปเดตชีตปี 3 ปัจจุบันของปลื้ม"""
    message_id = event.message.id
    reply_token = event.reply_token
    print(f"📸 ตรวจพบรูปภาพสลิปโอนเงินวิ่งเข้าพอร์ต! Message ID: {message_id}")
    
    try:
        with ApiClient(line_config) as api_client:
            line_blob_api = MessagingApiBlob(api_client)
            image_bytes = line_blob_api.get_message_content(message_id)
            
            # รันกระบวนการให้ Gemini 2.5 Flash ถอดรหัสโครงสร้างสลิป
            result = analyze_slip_with_gemini(image_bytes)
            print(f"🧠 Gemini แกะสำเร็จ -> ผู้โอน: {result.sender_name}, ยอด: {result.amount}, เดือน: {result.month}")
            
            # ล็อกเป้าหมายลงที่แท็บ 'ปี3' ปัจจุบันของปลื้ม
            status_msg = update_individual_income(TAB_MAPPING["year3"], result.sender_name, result.month, result.amount)
            print(status_msg)
            
            # ยิงข้อความแจ้งเตือนกลับไปรายงานตัวในแชท LINE กลุ่มสาขาของปลื้ม
            messaging_api = MessagingApi(api_client)
            messaging_api.reply_message(
                ReplyMessageRequest(
                    reply_token=reply_token,
                    messages=[TextMessage(text=status_msg)]
                )
            )
    except Exception as e:
        print(f"❌ ระบบรับรูปสลิปพังกลางคัน: {str(e)}")

@app.get("/api/dashboard/summary")
async def get_liff_summary():
    """ดึงข้อมูลสรุปยอดเพื่อนำไปพ่นบนหน้ากาก React Dashboard ธีม Cyberpunk Orange พอร์ต 3001"""
    try:
        # 1. คำนวณรายจ่ายจากคอลัมน์จริงยึดตามหน้าเอกสาร 'ค่าใช้จ่าย (ทั้งหมด)'
        expense_sheet = sheet.worksheet(TAB_MAPPING["expenses"])
        all_expenses = expense_sheet.get_all_records()
        total_expense = 0
        for item in all_expenses:
            try:
                cost_str = str(item.get('ค่าใช้จ่าย (ทั้งหมด)', 0)).replace('$', '').replace(',', '').strip()
                if cost_str:
                    total_expense += float(cost_str)
            except (ValueError, TypeError):
                continue

        # 2. คำนวณยอดเงินรวมที่เก็บจริงจากแท็บ ปี3 ของปลื้ม
        year3_sheet = sheet.worksheet(TAB_MAPPING["year3"])
        year3_data = year3_sheet.get_all_records()
        
        total_collected = 0
        paid_count = 0
        pending_count = 0
        recent_tx = []

        for student in year3_data:
            student_name = student.get('ชื่อ-นามสกุล', 'ไม่ทราบชื่อ')
            personal_sum_str = str(student.get('ยอดรวมรายบุคคลทั้งหมด ปี3', 0)).replace(',', '').strip()
            
            try:
                personal_sum = float(personal_sum_str) if personal_sum_str else 0
                if personal_sum > 0:
                    total_collected += personal_sum
                    paid_count += 1
                    if len(recent_tx) < 5:
                        recent_tx.append({
                            "name": student_name,
                            "amount": personal_sum,
                            "month": "สะสม",
                            "status": "Verified"
                        })
                else:
                    pending_count += 1
            except ValueError:
                pending_count += 1

        return {
            "total_collected": total_collected,
            "total_expense_summary": total_expense,
            "paid_count": paid_count,
            "pending_count": pending_count,
            "recent_transactions": recent_tx
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"ดึงข้อมูลแดชบอร์ดล้มเหลว: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
