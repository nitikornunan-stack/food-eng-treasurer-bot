import gspread
from oauth2client.service_account import ServiceAccountCredentials
from datetime import datetime
import os

def get_client():
    """Initialize and return Google Sheets client"""
    scope = [
        "https://spreadsheets.google.com/feeds",
        "https://www.googleapis.com/auth/drive"
    ]
    creds = ServiceAccountCredentials.from_json_keyfile_name(
        'service-account.json', 
        scope
    )
    return gspread.authorize(creds)

def get_sheet():
    """Get the expense tracker sheet"""
    try:
        client = get_client()
        sheet_name = os.getenv('SHEET_NAME', 'Expense Tracker')
        sheet_tab_name = os.getenv('SHEET_TAB_NAME', 'Sheet1')
        
        # Open the spreadsheet
        sh = client.open(sheet_name)
        
        # Try to get worksheet by explicit name first
        try:
            sheet = sh.worksheet(sheet_tab_name)
        except gspread.WorksheetNotFound:
            # Fallback to sheet1 if explicit name not found
            print(f"Worksheet '{sheet_tab_name}' not found, trying sheet1")
            sheet = sh.sheet1
        
        return sheet
    except Exception as e:
        print(f"Error getting sheet: {e}")
        raise

def add_expense(item, amount):
    """Add a new expense to the sheet"""
    try:
        sheet = get_sheet()
        today = datetime.now().strftime('%Y-%m-%d')
        sheet.append_row([today, item, amount])
        return True
    except gspread.SpreadsheetNotFound:
        print(f"Error: Spreadsheet not found. Check SHEET_NAME in .env")
        return False
    except gspread.WorksheetNotFound:
        print(f"Error: Worksheet not found. Check SHEET_TAB_NAME in .env")
        return False
    except Exception as e:
        print(f"Error adding expense: {e}")
        print(f"Error type: {type(e).__name__}")
        return False

def get_expenses():
    """Get all expenses from the sheet"""
    try:
        sheet = get_sheet()
        data = sheet.get_all_records()
        return data
    except gspread.SpreadsheetNotFound:
        print(f"Error: Spreadsheet not found. Check SHEET_NAME in .env")
        return []
    except gspread.WorksheetNotFound:
        print(f"Error: Worksheet not found. Check SHEET_TAB_NAME in .env")
        return []
    except Exception as e:
        print(f"Error getting expenses: {e}")
        print(f"Error type: {type(e).__name__}")
        return []

def get_daily_summary(date=None):
    """Get summary for a specific date (default: today)"""
    if not date:
        date = datetime.now().strftime('%Y-%m-%d')
    
    expenses = get_expenses()
    daily_expenses = [e for e in expenses if e.get('Date') == date]
    
    total = sum(float(e.get('Amount', 0)) for e in daily_expenses)
    return {
        'date': date,
        'total': total,
        'count': len(daily_expenses),
        'expenses': daily_expenses
    }

def get_weekly_summary():
    """Get summary for the current week"""
    from datetime import timedelta
    today = datetime.now()
    start_of_week = today - timedelta(days=today.weekday())
    
    expenses = get_expenses()
    weekly_expenses = []
    
    for e in expenses:
        exp_date = datetime.strptime(e.get('Date', ''), '%Y-%m-%d')
        if start_of_week <= exp_date <= today:
            weekly_expenses.append(e)
    
    total = sum(float(e.get('Amount', 0)) for e in weekly_expenses)
    return {
        'start_date': start_of_week.strftime('%Y-%m-%d'),
        'end_date': today.strftime('%Y-%m-%d'),
        'total': total,
        'count': len(weekly_expenses),
        'expenses': weekly_expenses
    }
