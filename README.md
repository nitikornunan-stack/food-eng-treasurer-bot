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
