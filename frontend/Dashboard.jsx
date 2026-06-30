import React, { useState, useEffect } from 'react';
import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip, Legend } from 'recharts';
import './Dashboard.css';

const COLORS = ['#ff8c00', '#2dd4bf', '#00bcd4', '#ff6384', '#ffce56', '#8dd3c7', '#ffffb3', '#bebada'];

const Dashboard = () => {
  const [activeTab, setActiveTab] = useState('dashboard');
  const [data, setData] = useState({
    total_collected: 0,
    total_expense_summary: 0,
    paid_count: 0,
    pending_count: 0,
    recent_transactions: [],
    students: [],
    expense_chart_data: [],
    expenses: []
  });
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [searchTerm, setSearchTerm] = useState('');
  const [studentTab, setStudentTab] = useState('all');
  const [showExpenseModal, setShowExpenseModal] = useState(false);
  const [expenseForm, setExpenseForm] = useState({ description: '', category: '', amount: '' });
  const [addExpenseError, setAddExpenseError] = useState(null);
  
  // AI Chat state
  const [aiMessages, setAiMessages] = useState([]);
  const [aiInput, setAiInput] = useState('');
  const [aiLoading, setAiLoading] = useState(false);

  // 🌟 Local Vault Management State
  const [initialVaultAsset, setInitialVaultAsset] = useState(50000);
  const [isEditingVault, setIsEditingVault] = useState(false);
  const [vaultInput, setVaultInput] = useState('50000');

  // 🌟 Local Expense Tracking State
  const [localExpenses, setLocalExpenses] = useState([]);

  // 🌟 Calculate local totals
  const localTotalExpense = localExpenses.reduce((sum, item) => sum + parseFloat(item.amount || 0), 0);
  const localRemainingVault = initialVaultAsset - localTotalExpense;

  // 🌟 Get local chart data
  const getLocalChartData = () => {
    const categoryMap = {};
    localExpenses.forEach(item => {
      if (categoryMap[item.category]) {
        categoryMap[item.category] += parseFloat(item.amount || 0);
      } else {
        categoryMap[item.category] = parseFloat(item.amount || 0);
      }
    });
    return Object.keys(categoryMap).map(key => ({
      name: key,
      value: categoryMap[key]
    }));
  };

  const fetchData = async () => {
    setRefreshing(true);
    setAddExpenseError(null);
    try {
      const response = await fetch('https://food-eng-treasurer-bot.onrender.com/api/dashboard/summary');
      const resData = await response.json();
      console.log('🔍 Dashboard data received:', resData);
      setData(resData);
    } catch (err) {
      console.error('❌ Error fetching dashboard data:', err);
      setAddExpenseError('ไม่สามารถเชื่อมต่อกับเซิร์ฟเวอร์ได้');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  const handleAddExpense = async (e) => {
    e.preventDefault();
    setAddExpenseError(null);
    
    // 🌟 Add to local expenses first (immediate update)
    const newExpense = {
      id: Date.now(),
      description: expenseForm.description,
      category: expenseForm.category,
      amount: parseFloat(expenseForm.amount)
    };
    setLocalExpenses([newExpense, ...localExpenses]);
    
    // Also try to sync with backend
    try {
      const response = await fetch('https://food-eng-treasurer-bot.onrender.com/api/expenses/add', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          description: expenseForm.description,
          category: expenseForm.category,
          amount: parseFloat(expenseForm.amount)
        })
      });
      if (response.ok) {
        setExpenseForm({ description: '', category: '', amount: '' });
        setShowExpenseModal(false);
        fetchData();
      } else {
        const errData = await response.json();
        setAddExpenseError(errData.detail || 'ไม่สามารถเพิ่มรายการจ่ายได้');
      }
    } catch (err) {
      console.error('❌ Error adding expense:', err);
      setAddExpenseError('บันทึกเฉพาะในเครื่อง (ไม่สามารถเชื่อมต่อเซิร์ฟเวอร์)');
      setExpenseForm({ description: '', category: '', amount: '' });
      setShowExpenseModal(false);
    }
  };

  // 🌟 Handle vault update
  const handleUpdateVault = (e) => {
    e.preventDefault();
    setInitialVaultAsset(parseFloat(vaultInput) || 0);
    setIsEditingVault(false);
  };

  const handleNudge = async (studentName) => {
    try {
      const response = await fetch('https://food-eng-treasurer-bot.onrender.com/api/line/nudge', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ student_name: studentName })
      });
      const result = await response.json();
      alert(result.message);
    } catch (err) {
      console.error('❌ Error nudging:', err);
      alert('ไม่สามารถส่งข้อความแจ้งเตือนได้');
    }
  };

  const handleAiSend = async () => {
    if (!aiInput.trim()) return;
    const newMessage = { role: 'user', content: aiInput };
    setAiMessages(prev => [...prev, newMessage]);
    setAiLoading(true);
    setAiInput('');

    try {
      const response = await fetch('https://food-eng-treasurer-bot.onrender.com/api/ai/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: aiInput })
      });
      const result = await response.json();
      setAiMessages(prev => [...prev, { role: 'assistant', content: result.response }]);
    } catch (err) {
      console.error('❌ AI Chat error:', err);
      setAiMessages(prev => [...prev, { role: 'assistant', content: 'ขออภัย มีปัญหาในการเชื่อมต่อ AI' }]);
    } finally {
      setAiLoading(false);
    }
  };

  const filteredStudents = data.students.filter(student => {
    const matchesSearch = student.name.toLowerCase().includes(searchTerm.toLowerCase());
    if (studentTab === 'all') return matchesSearch;
    return matchesSearch && student.status === studentTab;
  });

  useEffect(() => {
    fetchData();
  }, []);

  if (loading) {
    return (
      <div className="loading-screen">
        <div className="mascot-badge">🤖</div>
        <p>กำลังโหลดข้อมูล...</p>
      </div>
    );
  }

  return (
    <div className="app-container">
      {/* Top Tab Navigation */}
      <div className="top-tabs">
        <button
          className={`top-tab ${activeTab === 'dashboard' ? 'active' : ''}`}
          onClick={() => setActiveTab('dashboard')}
        >
          📊 แดชบอร์ด
        </button>
        <button
          className={`top-tab ${activeTab === 'summary' ? 'active' : ''}`}
          onClick={() => setActiveTab('summary')}
        >
          📋 สรุปยอด
        </button>
        <button
          className={`top-tab ${activeTab === 'ai' ? 'active' : ''}`}
          onClick={() => setActiveTab('ai')}
        >
          🤖 AI Advisor
        </button>
      </div>

      {/* Dashboard Tab */}
      {activeTab === 'dashboard' && (
        <div className="dashboard-content">
          <header className="dashboard-header">
            <div className="mascot-badge">⚙️🍲</div>
            <h1>FOOD ENG TREASURER</h1>
            <p className="subtitle">ระบบแคชบอร์ดเหรัญญิกสาขา</p>
            <button
              onClick={fetchData}
              disabled={refreshing}
              className="refresh-btn"
            >
              {refreshing ? '🔄 กำลังอัปเดต...' : '🔄 อัปเดตข้อมูล'}
            </button>
          </header>

          {/* Mini Status Summary */}
          <section className="mini-status-summary">
            <div className="status-progress-bar">
              <div className="progress-text">
                <span>📊 ความคืบหน้าการเก็บเงินคลัง (ปี 3)</span>
                <span>{data.paid_count} / {data.students.length} คน</span>
              </div>
              <div className="progress-line-bg">
                <div 
                  className="progress-line-fill" 
                  style={{ width: `${(data.paid_count / (data.students.length || 1)) * 100}%` }}
                ></div>
              </div>
            </div>
          </section>

          {/* KPI Cards */}
          <section className="kpi-grid">
            <div className="kpi-card orange-theme">
              <span className="card-icon">💰</span>
              <h3>เงินในคลังเริ่มต้น (กรอกเอง)</h3>
              {isEditingVault ? (
                <form onSubmit={handleUpdateVault} className="vault-edit-form">
                  <input 
                    type="number" 
                    value={vaultInput} 
                    onChange={(e) => setVaultInput(e.target.value)}
                    className="vault-input"
                  />
                  <button type="submit" className="btn-save">บันทึก</button>
                </form>
              ) : (
                <div className="vault-display">
                  <p className="card-value">{initialVaultAsset.toLocaleString()} ฿</p>
                  <button onClick={() => setIsEditingVault(true)} className="btn-edit-vault">แก้ไขยอด</button>
                </div>
              )}
            </div>
            <div className="kpi-card">
              <span className="card-icon">📉</span>
              <h3>รายจ่ายทั้งหมด</h3>
              <p className="card-value">{localTotalExpense.toLocaleString()} ฿</p>
              <p className="stat-sub">จากทั้งหมด {localExpenses.length} รายการ</p>
            </div>
            <div className="kpi-card">
              <span className="card-icon">💵</span>
              <h3>เงินคงเหลือในคลังจริง</h3>
              <p className="card-value" style={{ color: localRemainingVault >= 0 ? '#10b981' : '#ef4444' }}>
                {localRemainingVault.toLocaleString()} ฿
              </p>
              <p className="stat-sub">อัปเดตเรียลไทม์ภายในเว็บ</p>
            </div>
          </section>

          {/* Status Section */}
          <section className="status-section">
            <div className="status-box paid">
              <span className="card-icon">🟢</span>
              <h4>จ่ายแล้ว</h4>
              <span className="status-number">{data.paid_count} คน</span>
            </div>
            <div className="status-box pending">
              <span className="card-icon">🔴</span>
              <h4>ค้างจ่าย</h4>
              <span className="status-number">{data.pending_count} คน</span>
            </div>
          </section>

          {/* Expense Chart + Add Expense Button */}
          <div className="chart-expense-section">
            <div className="expense-chart-card">
              <div className="chart-header">
                <h3>📊 สัดส่วนค่าใช้จ่าย</h3>
                <button
                  className="add-expense-btn"
                  onClick={() => setShowExpenseModal(true)}
                >
                  + เพิ่มรายการจ่าย
                </button>
              </div>
              {addExpenseError && <p className="error-message">{addExpenseError}</p>}
              <div className="chart-container">
                {getLocalChartData().length > 0 ? (
                  <ResponsiveContainer width="100%" height={250}>
                    <PieChart>
                      <Pie
                        data={getLocalChartData()}
                        cx="50%"
                        cy="50%"
                        innerRadius={50}
                        outerRadius={80}
                        paddingAngle={5}
                        dataKey="value"
                        label={({name, value}) => `${name}: ${value.toLocaleString()}฿`}
                        labelLine={false}
                      >
                        {getLocalChartData().map((entry, index) => (
                          <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip
                        contentStyle={{ backgroundColor: '#062218', border: '1px solid #2dd4bf', borderRadius: '10px' }}
                        itemStyle={{ color: '#fff' }}
                        formatter={(value) => [`${value.toLocaleString()} ฿`, 'จำนวนเงิน']}
                      />
                      <Legend verticalAlign="bottom" height={36} iconType="circle" wrapperStyle={{ fontSize: '12px' }} />
                    </PieChart>
                  </ResponsiveContainer>
                ) : (
                  <p className="empty-text">ยังไม่มีข้อมูลรายจ่าย กรุณาเพิ่มรายการ</p>
                )}
              </div>
            </div>
          </div>

          {/* Students Section */}
          <section className="students-section">
            <div className="students-header">
              <h3>👥 รายชื่อเพื่อนร่วมรุ่น</h3>
              <input
                type="text"
                placeholder="🔍 ค้นหาชื่อ..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                className="search-input"
              />
            </div>
            <div className="tabs-container">
              <button
                className={`tab-btn ${studentTab === 'all' ? 'active' : ''}`}
                onClick={() => setStudentTab('all')}
              >
                ทั้งหมด
              </button>
              <button
                className={`tab-btn ${studentTab === 'paid' ? 'active' : ''}`}
                onClick={() => setStudentTab('paid')}
              >
                จ่ายแล้ว
              </button>
              <button
                className={`tab-btn ${studentTab === 'pending' ? 'active' : ''}`}
                onClick={() => setStudentTab('pending')}
              >
                ค้างจ่าย
              </button>
            </div>

            <div className="students-list">
              {filteredStudents.map((student, idx) => (
                <div key={idx} className="student-card">
                  <div className="student-info">
                    <h4>{student.name}</h4>
                    <p className="student-id">{student.id}</p>
                    <p className="student-amount">
                      ยอดจ่าย: {student.total_paid.toLocaleString()} / 300 ฿
                    </p>
                  </div>
                  <div className="student-actions">
                    <span className={`status-badge ${student.status}`}>
                      {student.status === 'paid' ? '✅ จ่ายครบ' : '⏳ ค้างจ่าย'}
                    </span>
                    {student.status === 'pending' && (
                      <button className="nudge-btn" onClick={() => handleNudge(student.name)}>
                        💬 แจ้งเตือน
                      </button>
                    )}
                  </div>
                </div>
              ))}
              {filteredStudents.length === 0 && (
                <p className="empty-text">ไม่พบข้อมูล</p>
              )}
            </div>
          </section>
        </div>
      )}

      {/* Summary Tab */}
      {activeTab === 'summary' && (
        <div className="summary-content">
          <h2 className="summary-title">📋 สรุปข้อมูลทั้งหมด</h2>
          
          <div className="summary-section">
            <h3 className="summary-section-title">💰 สรุปยอด</h3>
            <div className="summary-cards">
              <div className="summary-card">
                <p className="summary-card-label">เงินในคลังสาขา (ยอดรวมสุทธิ)</p>
                <p className="summary-card-value">{data.total_collected.toLocaleString()} ฿</p>
              </div>
              <div className="summary-card">
                <p className="summary-card-label">รายจ่ายทั้งหมด</p>
                <p className="summary-card-value">{data.total_expense_summary.toLocaleString()} ฿</p>
              </div>
              <div className="summary-card">
                <p className="summary-card-label">เงินคงเหลือ (หลังหักค่าใช้จ่าย)</p>
                <p className="summary-card-value">{(data.total_collected - data.total_expense_summary).toLocaleString()} ฿</p>
              </div>
            </div>
          </div>

          <div className="summary-section">
            <h3 className="summary-section-title">📊 รายละเอียดค่าใช้จ่าย</h3>
            {data.expense_chart_data.length > 0 ? (
              <div className="expense-detail-list">
                {data.expense_chart_data.map((item, idx) => (
                  <div key={idx} className="expense-detail-item">
                    <span className="expense-detail-name">{item.name}</span>
                    <span className="expense-detail-value">{item.value.toLocaleString()} ฿</span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="empty-text">ไม่มีข้อมูลค่าใช้จ่าย</p>
            )}
          </div>

          <div className="summary-section">
            <h3 className="summary-section-title">⚠️ คนที่ยังค้างจ่าย</h3>
            {filteredStudents.filter(s => s.status === 'pending').length > 0 ? (
              <div className="pending-list">
                {filteredStudents.filter(s => s.status === 'pending').map((student, idx) => (
                  <div key={idx} className="pending-item">
                    <span>{student.name}</span>
                    <button className="nudge-btn" onClick={() => handleNudge(student.name)}>
                      💬 แจ้งเตือน
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="empty-text">ทุกคนจ่ายครบแล้ว! 🎉</p>
            )}
          </div>
        </div>
      )}

      {/* AI Chat Tab */}
      {activeTab === 'ai' && (
        <div className="ai-chat-container">
          <div className="ai-header">
            <h2>🤖 AI Financial Advisor</h2>
            <p>สอบถามเกี่ยวกับการเงินของสาขา</p>
          </div>
          
          <div className="ai-messages-container">
            {aiMessages.length === 0 && (
              <p className="empty-text">สวัสดี! สามารถสอบถามเกี่ยวกับการเงินของสาขาได้เลยครับ</p>
            )}
            {aiMessages.map((msg, idx) => (
              <div key={idx} className={`ai-message ${msg.role}`}>
                <p>{msg.content}</p>
              </div>
            ))}
            {aiLoading && (
              <div className="ai-message assistant">
                <p>กำลังคิด...</p>
              </div>
            )}
          </div>

          <div className="ai-input-container">
            <input
              type="text"
              value={aiInput}
              onChange={(e) => setAiInput(e.target.value)}
              onKeyPress={(e) => e.key === 'Enter' && handleAiSend()}
              placeholder="พิมพ์คำถามของคุณ..."
              className="ai-input"
              disabled={aiLoading}
            />
            <button onClick={handleAiSend} disabled={aiLoading} className="ai-send-btn">
              ส่ง
            </button>
          </div>
        </div>
      )}

      {/* Expense Modal */}
      {showExpenseModal && (
        <div className="modal-overlay" onClick={() => setShowExpenseModal(false)}>
          <div className="modal-container" onClick={(e) => e.stopPropagation()}>
            <h3 className="modal-title">➕ เพิ่มรายการจ่าย</h3>
            {addExpenseError && <p className="error-message">{addExpenseError}</p>}
            <form className="expense-form" onSubmit={handleAddExpense}>
              <div className="form-group">
                <label>รายละเอียด</label>
                <input
                  type="text"
                  required
                  value={expenseForm.description}
                  onChange={(e) => setExpenseForm({...expenseForm, description: e.target.value})}
                />
              </div>
              <div className="form-group">
                <label>หมวดหมู่</label>
                <input
                  type="text"
                  required
                  value={expenseForm.category}
                  onChange={(e) => setExpenseForm({...expenseForm, category: e.target.value})}
                />
              </div>
              <div className="form-group">
                <label>จำนวนเงิน</label>
                <input
                  type="number"
                  step="0.01"
                  required
                  value={expenseForm.amount}
                  onChange={(e) => setExpenseForm({...expenseForm, amount: e.target.value})}
                />
              </div>
              <div className="modal-buttons">
                <button type="button" onClick={() => setShowExpenseModal(false)}>
                  ยกเลิก
                </button>
                <button type="submit">บันทึก</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default Dashboard;
