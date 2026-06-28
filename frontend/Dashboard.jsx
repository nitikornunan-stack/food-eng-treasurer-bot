import React, { useState, useEffect } from 'react';
import './Dashboard.css';

const Dashboard = () => {
  const [summary, setSummary] = useState({
    total_collected: 0,
    total_expense: 0,
    paid_count: 0,
    pending_count: 0,
    recent_transactions: []
  });
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  // Function to fetch data
  const fetchData = async () => {
    setRefreshing(true);
    try {
      const res = await fetch('http://localhost:8000/api/dashboard/summary'); // Update to your production URL later
      const data = await res.json();
      setSummary({
        total_collected: data.total_collected || 0,
        total_expense: data.total_expense_summary || 0,
        paid_count: data.paid_count || 0,
        pending_count: data.pending_count || 0,
        recent_transactions: data.recent_transactions || []
      });
    } catch (err) {
      console.error("Error fetching sheet data:", err);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  if (loading) {
    return (
      <div className="loading-screen">
        <div className="mascot-badge" style={{ animation: 'float 1.5s ease-in-out infinite' }}>
          🤖
        </div>
        <p>กำลังโหลดบัญชีสาขาวิศวกรรมอาหาร...</p>
      </div>
    );
  }

  return (
    <div className="liff-container">
      {/* Header */}
      <header className="dashboard-header">
        <div className="mascot-badge">⚙️🍲</div>
        <h1>FOOD ENG TREASURER</h1>
        <p className="subtitle">ระบบแจ้งเตือนออร์เดอร์ที่ดีเที่ยวเมนูสถาบัน ชั้นปีที่ 3</p>
        
        {/* Refresh Button */}
        <button 
          onClick={fetchData}
          disabled={refreshing}
          style={{
            marginTop: '16px',
            padding: '10px 24px',
            background: 'var(--primary-orange)',
            border: 'none',
            borderRadius: '12px',
            color: 'white',
            fontFamily: 'inherit',
            fontWeight: '700',
            fontSize: '14px',
            cursor: 'pointer',
            transition: 'all 0.3s ease',
            boxShadow: '0 4px 15px rgba(255,140,0,0.3)',
            opacity: refreshing ? 0.7 : 1
          }}
          onMouseEnter={(e) => {
            if (!refreshing) {
              e.target.style.transform = 'scale(1.05)';
              e.target.style.boxShadow = '0 6px 20px rgba(255,140,0,0.4)';
            }
          }}
          onMouseLeave={(e) => {
            e.target.style.transform = 'scale(1)';
            e.target.style.boxShadow = '0 4px 15px rgba(255,140,0,0.3)';
          }}
        >
          {refreshing ? '🔄 กำลังอัปเดต...' : '🔄 อัปเดตข้อมูล'}
        </button>
      </header>

      {/* KPI Cards */}
      <section className="kpi-grid">
        <div className="kpi-card orange-theme">
          <span className="card-icon">💰</span>
          <h3>เงินในคลังสาขา</h3>
          <p className="card-value">{(summary.total_collected - summary.total_expense).toLocaleString()} ฿</p>
        </div>
        <div className="kpi-card">
          <span className="card-icon">📈</span>
          <h3>ยอดเก็บรวม</h3>
          <p className="card-value">{summary.total_collected.toLocaleString()} ฿</p>
        </div>
        <div className="kpi-card">
          <span className="card-icon">📉</span>
          <h3>รายจ่ายทั้งหมด</h3>
          <p className="card-value">{summary.total_expense.toLocaleString()} ฿</p>
        </div>
      </section>

      {/* Status Section */}
      <section className="status-section">
        <div className="status-box paid">
          <span className="card-icon" style={{ fontSize: '24px', width: '48px', height: '48px', margin: '0 auto 8px' }}>
            🟢
          </span>
          <h4>จ่ายแล้ว</h4>
          <span className="status-number">{summary.paid_count} คน</span>
        </div>
        <div className="status-box pending">
          <span className="card-icon" style={{ fontSize: '24px', width: '48px', height: '48px', margin: '0 auto 8px', background: 'rgba(248,113,113,0.1)' }}>
            🔴
          </span>
          <h4>ค้างจ่าย</h4>
          <span className="status-number">{summary.pending_count} คน</span>
        </div>
      </section>

      {/* Transactions */}
      <section className="transaction-section">
        <h3>📋 ประวัติโอนเงินเข้าชีตล่าสุด</h3>
        <div className="table-responsive">
          <table className="pixel-table">
            <thead>
              <tr>
                <th>ชื่อ-นามสกุล</th>
                <th>จำนวนเงิน</th>
                <th>รอบเดือน</th>
                <th>สถานะ</th>
              </tr>
            </thead>
            <tbody>
              {summary.recent_transactions.map((tx, idx) => (
                <tr key={idx}>
                  <td>{tx.name}</td>
                  <td className="amount-text">+{tx.amount} ฿</td>
                  <td>{tx.month}</td>
                  <td><span className="badge-success">Verified ✓</span></td>
                </tr>
              ))}
              {summary.recent_transactions.length === 0 && (
                <tr>
                  <td colSpan="4" className="empty-row">ยังไม่มีประวัติการส่งสลิปวันนี้</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};

export default Dashboard;
