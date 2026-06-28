import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, timedelta
from sheets_manager import get_expenses, get_client
import os

# Page configuration
st.set_page_config(
    page_title="Expense Tracker Dashboard",
    page_icon="💰",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS
st.markdown("""
    <style>
    .main {
        background-color: #f5f5f5;
    }
    .stApp {
        background-color: #f5f5f5;
    }
    h1 {
        color: #1f77b4;
    }
    </style>
""", unsafe_allow_html=True)

# Title
st.title("💰 สรุปรายจ่ายของปลื้ม")
st.markdown("---")

# Load data
@st.cache_data(ttl=60)  # Cache for 60 seconds
def load_data():
    try:
        data = get_expenses()
        if data:
            df = pd.DataFrame(data)
            # Convert Amount to numeric
            df['Amount'] = pd.to_numeric(df['Amount'], errors='coerce')
            # Convert Date to datetime
            df['Date'] = pd.to_datetime(df['Date'], errors='coerce')
            return df
        else:
            st.warning("ไม่พบข้อมูลใน Google Sheet ลองเพิ่มข้อมูลดูก่อนนะครับ")
            return pd.DataFrame()
    except Exception as e:
        st.error(f"เกิดข้อผิดพลาดในการโหลดข้อมูล: {e}")
        st.error("กรุณาตรวจสอบ:")
        st.error("1. ไฟล์ service-account.json อยู่ในโฟลเดอร์เดียวกับ dashboard.py")
        st.error("2. SHEET_NAME ใน .env ตรงกับชื่อ Google Sheet จริง")
        st.error("3. SHEET_TAB_NAME ใน .env ตรงกับชื่อ Tab ใน Sheet")
        st.error("4. แชร์ Google Sheet ให้ Service Account แล้ว")
        return pd.DataFrame()

df = load_data()

if df.empty:
    st.warning("ไม่พบข้อมูลรายจ่าย กรุณาเริ่มบันทึกรายจ่ายผ่าน LINE Bot ก่อน")
    st.info("💡 วิธีใช้: ส่งข้อความไปที่ LINE Bot เช่น 'ซื้อข้าว 50'")
else:
    # Sidebar filters
    st.sidebar.header("🔍 ตัวกรอง")
    
    # Date range filter
    min_date = df['Date'].min().date()
    max_date = df['Date'].max().date()
    
    default_start = max_date - timedelta(days=30)  # Default to last 30 days
    
    date_range = st.sidebar.date_input(
        "เลือกช่วงวันที่",
        value=(default_start, max_date),
        min_value=min_date,
        max_value=max_date
    )
    
    if len(date_range) == 2:
        start_date, end_date = date_range
        df_filtered = df[
            (df['Date'].dt.date >= start_date) & 
            (df['Date'].dt.date <= end_date)
        ]
    else:
        df_filtered = df
    
    # Item filter
    all_items = ['ทั้งหมด'] + sorted(df_filtered['Item'].unique().tolist())
    selected_item = st.sidebar.selectbox("กรองตามรายการ", all_items)
    
    if selected_item != 'ทั้งหมด':
        df_filtered = df_filtered[df_filtered['Item'] == selected_item]
    
    # Summary cards
    st.subheader("📊 สรุปยอดรวม")
    col1, col2, col3, col4 = st.columns(4)
    
    total_amount = df_filtered['Amount'].sum()
    total_count = len(df_filtered)
    avg_amount = df_filtered['Amount'].mean() if total_count > 0 else 0
    max_amount = df_filtered['Amount'].max() if total_count > 0 else 0
    
    col1.metric("ยอดรวม", f"{total_amount:,.2f} บาท")
    col2.metric("จำนวนรายการ", f"{total_count} รายการ")
    col3.metric("ค่าเฉลี่ย", f"{avg_amount:,.2f} บาท")
    col4.metric("รายการสูงสุด", f"{max_amount:,.2f} บาท")
    
    st.markdown("---")
    
    # Charts section
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("🥧 สัดส่วนรายจ่ายตามรายการ")
        if not df_filtered.empty:
            # Group by item and sum
            item_summary = df_filtered.groupby('Item')['Amount'].sum().sort_values(ascending=False)
            
            # Create pie chart
            fig_pie = px.pie(
                values=item_summary.values,
                names=item_summary.index,
                title="สัดส่วนรายจ่าย",
                hole=0.3
            )
            fig_pie.update_traces(textposition='inside', textinfo='percent+label')
            fig_pie.update_layout(
                height=400,
                showlegend=True,
                legend=dict(orientation="v", yanchor="middle", y=0.5, xanchor="left", x=1.05)
            )
            st.plotly_chart(fig_pie, use_container_width=True)
        else:
            st.info("ไม่มีข้อมูลในช่วงเวลาที่เลือก")
    
    with col2:
        st.subheader("📈 กราฟรายจ่ายรายวัน")
        if not df_filtered.empty:
            # Group by date
            daily_summary = df_filtered.groupby(df_filtered['Date'].dt.date)['Amount'].sum().reset_index()
            daily_summary.columns = ['Date', 'Amount']
            
            fig_line = px.line(
                daily_summary,
                x='Date',
                y='Amount',
                title="แนวโน้มรายจ่ายรายวัน",
                markers=True
            )
            fig_line.update_layout(
                height=400,
                xaxis_title="วันที่",
                yaxis_title="จำนวนเงิน (บาท)"
            )
            st.plotly_chart(fig_line, use_container_width=True)
        else:
            st.info("ไม่มีข้อมูลในช่วงเวลาที่เลือก")
    
    st.markdown("---")
    
    # Bar chart for top expenses
    st.subheader("📊 รายการที่ใช้เงินมากสุด")
    if not df_filtered.empty:
        top_items = df_filtered.groupby('Item')['Amount'].sum().sort_values(ascending=False).head(10)
        
        fig_bar = px.bar(
            x=top_items.values,
            y=top_items.index,
            orientation='h',
            title="10 รายการที่ใช้เงินมากสุด",
            color=top_items.values,
            color_continuous_scale='Blues'
        )
        fig_bar.update_layout(
            height=400,
            xaxis_title="จำนวนเงิน (บาท)",
            yaxis_title="รายการ",
            showlegend=False
        )
        st.plotly_chart(fig_bar, use_container_width=True)
    
    st.markdown("---")
    
    # Data table
    st.subheader("📋 ตารางรายจ่ายทั้งหมด")
    
    # Add search box
    search_text = st.text_input("🔎 ค้นหารายการ", "")
    
    if search_text:
        df_table = df_filtered[df_filtered['Item'].str.contains(search_text, case=False, na=False)]
    else:
        df_table = df_filtered
    
    if not df_table.empty:
        # Format for display
        df_display = df_table.copy()
        df_display['Date'] = df_display['Date'].dt.strftime('%Y-%m-%d')
        df_display['Amount'] = df_display['Amount'].apply(lambda x: f"{x:,.2f}")
        df_display = df_display[['Date', 'Item', 'Amount']]
        df_display.columns = ['วันที่', 'รายการ', 'จำนวนเงิน (บาท)']
        
        st.dataframe(
            df_display,
            use_container_width=True,
            hide_index=True
        )
        
        # Download button
        csv = df_table.to_csv(index=False)
        st.download_button(
            label="📥 ดาวน์โหลดข้อมูลเป็น CSV",
            data=csv,
            file_name=f"expense_data_{datetime.now().strftime('%Y%m%d')}.csv",
            mime="text/csv"
        )
    else:
        st.info("ไม่มีข้อมูลที่ตรงกับเงื่อนไข")

# Footer
st.markdown("---")
st.markdown("""
<div style='text-align: center; color: gray;'>
    <p>💡 ข้อมูลอัปเดตอัตโนมัติจาก Google Sheets | บันทึกรายจ่ายผ่าน LINE Bot</p>
</div>
""", unsafe_allow_html=True)
