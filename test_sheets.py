
import os
import gspread
from google.oauth2.service_account import Credentials
from dotenv import load_dotenv

load_dotenv()

SPREADSHEET_ID = os.getenv('SPREADSHEET_ID', '1NeMC7kG-B86naENi-6jhy5vOEFFyERzJ9XoYFGKr5zI')
GOOGLE_SERVICE_ACCOUNT_FILE = "service-account.json"

# Google Sheets Auth
scopes = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
creds = Credentials.from_service_account_file(GOOGLE_SERVICE_ACCOUNT_FILE, scopes=scopes)
gc = gspread.authorize(creds)
sheet = gc.open_by_key(SPREADSHEET_ID)

print("=== Worksheets ===")
for ws in sheet.worksheets():
    print(f"- {ws.title}")

print("\n=== 'รายจ่าย' Sheet ===")
try:
    ws = sheet.worksheet("รายจ่าย")
    rows = ws.get_all_values()
    print(f"Number of rows: {len(rows)}")
    print("Headers:", rows[0] if rows else [])
    print("\nFirst 5 rows:")
    for i, row in enumerate(rows[:5]):
        print(f"Row {i}: {row}")
    print("\nLast 5 rows:")
    for i, row in enumerate(rows[-5:]):
        print(f"Row {len(rows)-5+i}: {row}")
except Exception as e:
    print(f"Error: {e}")

print("\n=== 'ปี1' Sheet ===")
try:
    ws = sheet.worksheet("ปี1")
    rows = ws.get_all_values()
    print(f"Number of rows: {len(rows)}")
    print("Headers:", rows[0] if rows else [])
    print("\nFirst 5 rows:")
    for i, row in enumerate(rows[:5]):
        print(f"Row {i}: {row}")
    print("\nLast 5 rows:")
    for i, row in enumerate(rows[-5:]):
        print(f"Row {len(rows)-5+i}: {row}")
except Exception as e:
    print(f"Error: {e}")

print("\n=== 'ปี2' Sheet ===")
try:
    ws = sheet.worksheet("ปี2")
    rows = ws.get_all_values()
    print(f"Number of rows: {len(rows)}")
    print("Headers:", rows[0] if rows else [])
    print("\nFirst 5 rows:")
    for i, row in enumerate(rows[:5]):
        print(f"Row {i}: {row}")
    print("\nLast 5 rows:")
    for i, row in enumerate(rows[-5:]):
        print(f"Row {len(rows)-5+i}: {row}")
except Exception as e:
    print(f"Error: {e}")

