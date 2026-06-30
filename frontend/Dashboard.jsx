import React, { useState, useEffect } from 'react';
import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip, Legend } from 'recharts';
import './Dashboard.css';

const COLORS = ['#ff8c00', '#2dd4bf', '#00bcd4', '#ff6384', '#ffce56', '#8dd3c7', '#ffffb3', '#bebada'];

const Dashboard = () => {
  const [activeTab, setActiveTab] = useState('dashboard');
  
  // สร้าง Local States เพื่อให้ระบบทำงานได้ทันที แม้ Sheets หลังบ้านจะช้า
  const [initialVaultAsset, setInitialVaultAsset] = useState(50000); // เงินในคลังเริ่มต้น (ปลื้มตั้งค่าเองได้)
  const [isEditingVault, setIsEditingVault] = useState(false);
  const [vaultInput, setVaultInput] = useState('50000');

  const [expenses, setExpenses] = useState([
    { id: 1, description: 'เบิกงบทำพานไหว้ครู', category: 'กิจกรรม', amount: 1500 },
    { id: 2, description: 'ค่าเกียร์รุ่นสาขา', category: 'อุปกรณ์', amount: 12300 }
  ]);

  const [showExpenseModal, setShowExpenseModal] = useState(false);
  const [expenseForm, setExpenseForm] = useState({ description: '', category: '', amount: '' });

  // สรุปยอดเงินอัตโนมัติ
  const totalExpense = expenses.reduce((sum, item) => sum + parseFloat(item.amount || 0), 0);
  const remainingVault = initialVaultAsset - totalExpense;

  // จัดกลุ่มข้อมูลหมวดหมู่รายจ่ายส่งให้กราฟวงกลม (Pie Chart) 
  const getChartData = () => {
    const categoryMap = {};
    expenses.forEach(item => {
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

  const handleUpdateVault = (e) => {
    e.preventDefault();
    setInitialVaultAsset(parseFloat(vaultInput) || 0);
    setIsEditingVault(false);
  };

  const handleAddExpense = (e) => {
    e.preventDefault();
    if (!expenseForm.description || !expenseForm.category || !expenseForm.amount) return;

    const newExpense = {
      id: Date.now(),
      description: expenseForm.description,
      category: expenseForm.category,
      amount: parseFloat(expenseForm.amount)
    };

    setExpenses([newExpense, ...expenses]);
    setExpenseForm({ description: '', category: '', amount: '' });
    setShowExpenseModal(false);
  };

  return (
    <div className="dashboard-container">
      {/* Sidebar เมนู */}
      <div className="sidebar">
        <div className="sidebar-brand">FE Treasurer 💰</div>
        <div className={`sidebar-item ${activeTab === 'dashboard' ? 'active' : ''}`} onClick={() => setActiveTab('dashboard')}>
          📊 แดชบอร์ดรวม
        </div>
        <div className={`sidebar-item ${activeTab === 'expenses' ? 'active' : ''}`} onClick={() => setActiveTab('expenses')}>
          💸 บันทึกค่าใช้จ่าย
        </div>
      </div>

      {/* เนื้อหาหลัก */}
      <div className="main-content">
        <header className="main-header">
          <h1>ระบบจัดการคลังและสัดส่วนรายจ่าย วิศวกรรมอาหาร</h1>
        </header>

        {activeTab === 'dashboard' ? (
          <div className="dashboard-view">
            {/* การ์ดสรุปยอดเงิน */}
            <div className="stats-grid">
              <div className="stat-card">
                <h3>💰 เงินในคลังเริ่มต้น (กรอกเอง)</h3>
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
                    <p className="stat-number">{initialVaultAsset.toLocaleString()} ฿</p>
                    <button onClick={() => setIsEditingVault(true)} className="btn-edit-vault">แก้ไขยอด</button>
                  </div>
                )}
              </div>

              <div className="stat-card expense">
                <h3>📉 รวมค่าใช้จ่ายทั้งหมด</h3>
                <p className="stat-number">{totalExpense.toLocaleString()} ฿</p>
                <p className="stat-sub">จากทั้งหมด {expenses.length} รายการ</p>
              </div>

              <div className="stat-card remaining">
                <h3>✅ เงินคงเหลือในคลังจริง</h3>
                <p className="stat-number" style={{ color: remainingVault >= 0 ? '#10b981' : '#ef4444' }}>
                  {remainingVault.toLocaleString()} ฿
                </p>
                <p className="stat-sub">อัปเดตเรียลไทม์ภายในเว็บ</p>
              </div>
            </div>

            {/* ส่วนแสดงสัดส่วนกราฟวงกลม */}
            <div className="visuals-section">
              <div className="chart-card">
                <h3>📊 กราฟสัดส่วนค่าใช้จ่ายตามหมวดหมู่</h3>
                <div className="chart-wrapper">
                  {getChartData().length > 0 ? (
                    <ResponsiveContainer width="100%" height={300}>
                      <PieChart>
                        <Pie
                          data={getChartData()}
                          cx="50%"
                          cy="50%"
                          innerRadius={60}
                          outerRadius={100}
                          paddingAngle={5}
                          dataKey="value"
                        >
                          {getChartData().map((entry, index) => (
                            <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                          ))}
                        </Pie>
                        <Tooltip formatter={(value) => `${value.toLocaleString()} ฿`} />
                        <Legend />
                      </PieChart>
                    </ResponsiveContainer>
                  ) : (
                    <p className="no-data">ยังไม่มีข้อมูลรายจ่าย กรุณาเพิ่มรายการข้อมูล</p>
                  )}
                </div>
              </div>
            </div>
          </div>
        ) : (
          /* หน้าจัดการค่าใช้จ่าย */
          <div className="expenses-view">
            <div className="section-header">
              <h2>รายการค่าใช้จ่ายทั้งหมด</h2>
              <button className="btn-add-expense" onClick={() => setShowExpenseModal(true)}>
                ➕ เพิ่มรายการค่าใช้จ่ายใหม่
              </button>
            </div>

            <table className="expense-table">
              <thead>
                <tr>
                  <th>รายละเอียด</th>
                  <th>หมวดหมู่</th>
                  <th>จำนวนเงิน</th>
                </tr>
              </thead>
              <tbody>
                {expenses.map((exp) => (
                  <tr key={exp.id}>
                    <td>{exp.description}</td>
                    <td><span className="badge-cat">{exp.category}</span></td>
                    <td className="amount-cell">{exp.amount.toLocaleString()} ฿</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* หน้าต่าง Modal กรอกค่าใช้จ่าย */}
      {showExpenseModal && (
        <div className="modal-overlay">
          <div className="modal-content">
            <h3>📝 กรอกข้อมูลค่าใช้จ่าย</h3>
            <form onSubmit={handleAddExpense}>
              <div className="form-group">
                <label>รายละเอียดธุรกรรม</label>
                <input
                  type="text"
                  required
                  placeholder="เช่น ค่าโล่เกียร์, งานบัณฑิต"
                  value={expenseForm.description}
                  onChange={(e) => setExpenseForm({...expenseForm, description: e.target.value})}
                />
              </div>
              <div className="form-group">
                <label>หมวดหมู่ (พิมพ์แยกเพื่อจัดกลุ่มกราฟ)</label>
                <input
                  type="text"
                  required
                  placeholder="เช่น กิจกรรม, อุปกรณ์, สวัสดิการ"
                  value={expenseForm.category}
                  onChange={(e) => setExpenseForm({...expenseForm, category: e.target.value})}
                />
              </div>
              <div className="form-group">
                <label>จำนวนเงิน (บาท)</label>
                <input
                  type="number"
                  required
                  placeholder="0.00"
                  value={expenseForm.amount}
                  onChange={(e) => setExpenseForm({...expenseForm, amount: e.target.value})}
                />
              </div>
              <div className="modal-buttons">
                <button type="button" className="btn-cancel" onClick={() => setShowExpenseModal(false)}>ยกเลิก</button>
                <button type="submit" className="btn-submit">เพิ่มเข้ากราฟ</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default Dashboard;
