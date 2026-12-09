# Food Engineering Treasurer Bot 🤖💰

ระบบจัดการค่าใช้จ่ายสำหรับชุมชนสาขาวิศวกรรมอาหาร ที่มีฟีเจอร์ดังนี้:
- LINE Bot สำหรับส่งสลิปและบันทึกยอดเงินอัตโนมัติ
- Dashboard แสดงภาพรวมยอดเงิน และสถานะการจ่าย
- เชื่อมต่อกับ Google Sheets สำหรับจัดเก็บข้อมูล
- ใช้ AI (Gemini) แกะสลิปอัตโนมัติ

## 🛠️ Setup Instructions

### 1. Prerequisites
- Python 3.8+
- Node.js 16+
- Vite (for frontend)

### 2. Backend Setup
1. เปิด Terminal แล้ว cd ไปที่โฟลเดอร์โปรเจกต์
2. สร้าง virtual environment:
   ```bash
   python -m venv venv
   # Windows
   venv\Scripts\activate
   # macOS/Linux
   source venv/bin/activate
   ```
3. ติดตั้ง dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. ตั้งค่า Environment Variables:
   - สร้างไฟล์ `.env` ใน root folder (ดูตัวอย่างได้จาก `.env.example`)
   - ใส่ค่าต่างๆ ที่จำเป็น:
     - `LINE_CHANNEL_ACCESS_TOKEN`: Token จาก LINE Developers
     - `LINE_CHANNEL_SECRET`: Secret จาก LINE Developers
     - `SPREADSHEET_ID`: ID ของ Google Sheets
     - `GEMINI_API_KEY`: API Key จาก Google AI Studio

### 3. Google Sheets Setup
1. สร้าง Google Sheets ใหม่
2. แชร์ไฟล์กับ service account email (จากไฟล์ `service-account.json`)
3. ตั้งชื่อแท็บตามรูปแบบ:
   - "ปี1", "ปี2", "ปี3", "ปี4" สำหรับรายได้
   - "รายจ่าย" สำหรับรายจ่าย

### 4. Frontend Setup
1. cd ไปที่ `frontend` folder:
   ```bash
   cd frontend
   ```
2. ติดตั้ง dependencies:
   ```bash
   npm install
   ```

## 🚀 Run the App

### Backend
```bash
# ที่ root folder
python main.py
```
Backend จะรันที่ `http://localhost:8000`

### Frontend
```bash
cd frontend
npm run dev
```
Frontend จะรันที่ `http://localhost:5173` (หรือ port ที่กำหนดใน Vite)

## 📱 Usage
1. เพิ่ม LINE Bot เป็นเพื่อน
2. ส่งรูปสลิปโอนเงินไปที่แชท
3. Bot จะแกะสลิปด้วย Gemini และบันทึกข้อมูลลง Google Sheets อัตโนมัติ
4. เปิด Dashboard เพื่อดูภาพรวมยอดเงิน

## 📁 Project Structure
```
expense-tracker-bot/
├── main.py                # Backend (FastAPI + LINE Bot)
├── sheets_manager.py      # Google Sheets manager (optional)
├── requirements.txt       # Python dependencies
├── frontend/              # React + Vite frontend
│   ├── src/
│   │   ├── App.jsx
│   │   ├── Dashboard.jsx
│   │   └── Dashboard.css
│   ├── package.json
│   └── vite.config.js
├── .env                   # Environment variables (don't commit!)
├── .gitignore
└── README.md
```

## 📝 Notes
- อย่า commit ไฟล์ `service-account.json` และ `.env` ขึ้น GitHub ด้วยนะครับ
- สามารถใช้ ngrok เพื่อ expose localhost ให้ LINE Webhook เชื่อมต่อได้
- หากต้องการ deploy สามารถใช้ Render, Vercel, Railway, หรือ Cloud Provider อื่นๆ ได้

## 🎉 Features
- ✅ อ่านสลิปด้วย AI (Gemini 2.5 Flash)
- ✅ บันทึกข้อมูลลง Google Sheets อัตโนมัติ
- ✅ Dashboard แสดงภาพรวม (Dark Theme with Neon Glow)
- ✅ Responsive สำหรับมือถือ
- ✅ Auto-fill ค่าใช้จ่ายเมื่อส่งเงินเกิน
- ✅ Animations & Smooth Interactions

## 📞 Support
หากมีปัญหา สามารถติดต่อผู้พัฒนาได้ครับ!

## หน้านักศึกษาและสลิปที่เลือกงวดเอง

เปิด `student.html` ของหน้าเว็บที่ build แล้ว เหรัญญิกออกรหัสรายคนจาก “ตรวจสลิปที่รอยืนยัน” และส่งให้เจ้าตัวผ่านช่องทางส่วนตัว รหัสผูกกับชื่อและรหัสนักศึกษา อายุ 30 วัน นักศึกษาตรวจยอดที่บันทึกแล้ว เลือกงวดและยอดต่อเดือน แนบ JPG/PNG ขนาดไม่เกิน 2 MB แล้วเก็บเลขรับรายการ เหรัญญิกเปิดภาพ ตรวจรายการธนาคารและยืนยันก่อนลงชีต

นักศึกษาใส่เลขอ้างอิงจากสลิปได้ ถ้าใส่มา หน้าเหรัญญิกจะเติมเลขไว้ให้ตรวจและคำนวณยอดที่จะลงทันทีที่เปิดรายการ รูปสลิปและงวดที่ขออยู่ในหน้าเดียวกัน เหรัญญิกตรวจเงินเข้าและกดยืนยันเอง

ถ้าเลือกงวดผิด เหรัญญิกส่งกลับพร้อมข้อความได้ก่อนยืนยัน นักศึกษากด “อัปเดตยอดและรายการ” หรือเข้าดูบัญชีอีกครั้งเพื่อแก้งวดและยอดที่แบ่ง สลิปและยอดโอนเดิมยังใช้กับเลขรับเดิม รายการกลับเข้าคิวตรวจเมื่อส่งงวดที่แก้แล้ว

### ที่เก็บภาพสลิป

สำหรับ Render Free สร้าง bucket แบบ **Private** ในโปรเจกต์ Supabase ของงานนี้ กำหนดให้รับ JPG/PNG ขนาดไม่เกิน 2 MB และเก็บ `RECEIPT_SUPABASE_URL`, `RECEIPT_SUPABASE_BUCKET`, `RECEIPT_SUPABASE_KEY` ใน environment ของ FastAPI ใช้ secret key ฝั่งเซิร์ฟเวอร์ในโปรเจกต์ที่แยกจากงานอื่น เบราว์เซอร์เรียก API เหรัญญิกเพื่อเปิดรูป จึงไม่ต้องแจก public URL หรือคีย์

สำหรับทดสอบในเครื่องหรือเครื่องที่มี persistent disk ใช้ `STUDENT_RECEIPT_DIR` เป็น absolute path ของโฟลเดอร์ส่วนตัวที่สร้างไว้และเขียนได้ เมื่อกำหนดตัวแปร Supabase ให้กำหนดครบทั้งสามตัว หากเชื่อมไม่ได้ ระบบแจ้งข้อผิดพลาดและรอให้ส่งซ้ำ

ระบบเก็บคิวและงวดที่แจ้งในชีต `ตรวจสลิป` และเก็บไฟล์แยกด้วยรหัส SHA-256 ของภาพ ก่อนส่งต่อให้ผู้ใช้จริง ให้ตรวจสิทธิ์แชร์ชีตต้นทางและสำรองชีตกับไฟล์ภาพตามรหัสเดียวกัน

### ทดสอบก่อนเผยแพร่

ตั้ง staging ให้ชี้ไปยังชีตข้อมูลจำลองด้วย `SPREADSHEET_ID` และใช้บัญชีบริการที่เข้าถึงเฉพาะชีตทดสอบ ตั้ง bucket, รหัสเหรัญญิก และ session secret แยกจากระบบจริง ทดสอบส่งใบเดียวข้ามปี เปิดภาพ เทียบยอดธนาคารจำลอง ยืนยัน และอ่านยอดใหม่ ส่งภาพเดิมซ้ำแล้วตรวจว่าเลขรับรายการกับคิวเดิมไม่เพิ่ม รีสตาร์ต staging แล้วเปิดรูปเดิมอีกครั้ง รวมทั้งตรวจว่าคนที่ไม่มีสิทธิ์เปิดคิวและรูปไม่ได้
