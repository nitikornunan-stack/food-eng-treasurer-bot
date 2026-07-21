import React, { useState, useEffect, useRef } from 'react'
import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip, Legend, BarChart, Bar, XAxis, YAxis, CartesianGrid } from 'recharts'
import {
  RefreshCw, Plus, Users, TrendingDown, TrendingUp, Wallet,
  ChevronDown, PieChart as PieChartIcon, Receipt, Bot,
  Activity, CheckCircle2, Clock3, MessageCircle, CalendarRange
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { cn } from '@/lib/utils'
import { apiFetch, AuthError } from '@/lib/api'

// Shared focus-visible ring for the hand-rolled <button> elements below — the
// shadcn Button component gets this via its own cva variants, but these plain
// buttons (tab nav, filter chips, accordion toggles) had no visible focus
// indicator at all, a real gap for keyboard navigation.
const FOCUS_RING = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-background"

// Categorical palette validated for the app's dark surface with
// scripts/validate_palette.js (CVD-safe adjacent-pair contrast) — swapped in for
// the previous ad-hoc hex list, which failed the lightness/chroma checks.
const COLORS = ['#3987e5', '#199e70', '#c98500', '#008300', '#9085e9', '#e66767', '#d55181', '#d95926']

// Thai month names (as they appear in the sheet headers) -> short axis labels
const THAI_MONTH_ABBR = {
  'มกราคม': 'ม.ค.', 'กุมภาพันธ์': 'ก.พ.', 'มีนาคม': 'มี.ค.', 'เมษายน': 'เม.ย.',
  'พฤษภาคม': 'พ.ค.', 'มิถุนายน': 'มิ.ย.', 'กรกฎาคม': 'ก.ค.', 'สิงหาคม': 'ส.ค.',
  'กันยายน': 'ก.ย.', 'ตุลาคม': 'ต.ค.', 'พฤศจิกายน': 'พ.ย.', 'ธันวาคม': 'ธ.ค.'
}
const abbreviateThaiMonth = (name) => {
  // Combined columns like "กุมภาพันธ์-มีนาคม" abbreviate each part: "ก.พ.-มี.ค."
  const parts = name.split('-').map(p => THAI_MONTH_ABBR[p.trim()] || p.trim())
  const joined = parts.join('-')
  return joined.length > 12 ? joined.slice(0, 11) + '…' : joined
}

const Dashboard = ({ onAuthError }) => {
  const [activeTab, setActiveTab] = useState('overview')
  const [data, setData] = useState({
    total_collected_items: '0 / 0',
    total_expense_summary: 0,
    net_cash_in_treasury: 0,
    students: [],
    expense_chart_data: [],
    expenses: [],
    starting_cash: 0,
    per_year_data: {},
    expense_items_count: 0
  })
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [searchTerm, setSearchTerm] = useState('')
  const [studentTab, setStudentTab] = useState('all')
  const [selectedYear, setSelectedYear] = useState('all') // For year filter
  const [expandedYears, setExpandedYears] = useState({}) // Per-year breakdown accordion state
  const [showExpenseModal, setShowExpenseModal] = useState(false)
  const [expenseForm, setExpenseForm] = useState({ description: '', category: '', amount: '' })
  const [addExpenseError, setAddExpenseError] = useState(null)
  const [lastUpdated, setLastUpdated] = useState(null) // New: last updated timestamp
  const [autoRefresh, setAutoRefresh] = useState(true) // New: auto-refresh toggle

  // AI Chat state
  const [aiMessages, setAiMessages] = useState([])
  const [aiInput, setAiInput] = useState('')
  const [aiLoading, setAiLoading] = useState(false)

  // Vault Management State
  const [isEditingVault, setIsEditingVault] = useState(false)
  const [vaultInput, setVaultInput] = useState('')
  const [vaultLoading, setVaultLoading] = useState(false)

  // Nudge loading state (disables the button for the in-flight student only)
  const [nudgingName, setNudgingName] = useState(null)

  // Add-expense submit state (disables the modal's submit button while in flight)
  const [addExpenseLoading, setAddExpenseLoading] = useState(false)

  // Calculate paid and pending counts from students array
  const paidCount = data.students.filter(s => s.status === 'paid').length
  const pendingCount = data.students.filter(s => s.status === 'pending').length

  // Guards fetchData against overlapping requests: a manual refresh, the mount
  // effect, and the 30s auto-refresh interval could otherwise all fire fetches
  // whose responses land out of order and clobber state with stale data. Each
  // call cancels whatever request came before it and only its own controller
  // (checked by identity) is allowed to update state — a plain boolean "in
  // flight" flag isn't enough here because abort() rejects asynchronously, so
  // a fast mount->unmount->remount (e.g. React 18 StrictMode in dev) can see
  // a stale flag and skip starting a new request entirely.
  const fetchAbortRef = useRef(null)

  const fetchData = async () => {
    fetchAbortRef.current?.abort()
    const controller = new AbortController()
    fetchAbortRef.current = controller

    setRefreshing(true)
    setAddExpenseError(null)
    try {
      const response = await apiFetch('/api/dashboard/summary', { signal: controller.signal })
      const resData = await response.json()
      if (fetchAbortRef.current !== controller) return // superseded by a newer request
      console.log('🔍 Dashboard data received:', resData)
      setData({
        total_collected_items: resData.total_collected_items || '0 / 0',
        total_expense_summary: resData.total_expense_summary || 0,
        net_cash_in_treasury: resData.net_cash_in_treasury || 0,
        students: resData.students || [],
        expense_chart_data: resData.expense_chart_data || [],
        expenses: resData.expenses || [],
        starting_cash: resData.starting_cash || 0,
        per_year_data: resData.per_year_data || {},
        expense_items_count: resData.expense_items_count || 0
      })
      // Update vault input with current starting cash
      setVaultInput((resData.starting_cash || 0).toString())
      setLastUpdated(new Date()) // New: update last updated time
    } catch (err) {
      if (err.name === 'AbortError') return
      if (err instanceof AuthError) {
        onAuthError?.()
        return
      }
      console.error('❌ Error fetching dashboard data:', err)
      setAddExpenseError('ไม่สามารถเชื่อมต่อกับเซิร์ฟเวอร์ได้')
    } finally {
      if (fetchAbortRef.current === controller) {
        setLoading(false)
        setRefreshing(false)
      }
    }
  }

  // Auto-refresh every 30 seconds if enabled
  useEffect(() => {
    let interval;
    if (autoRefresh) {
      interval = setInterval(() => {
        fetchData()
      }, 30000); // 30 seconds
    }
    return () => clearInterval(interval);
  }, [autoRefresh]);

  // Cancel any in-flight request on unmount so it can't try to update state afterwards.
  useEffect(() => {
    return () => fetchAbortRef.current?.abort()
  }, [])

  // Handle vault update with backend sync
  const handleUpdateVault = async (e) => {
    e.preventDefault()
    const parsedAmount = parseFloat(vaultInput)
    if (Number.isNaN(parsedAmount) || parsedAmount < 0) {
      alert('กรุณากรอกจำนวนเงินที่ถูกต้อง (ตัวเลขไม่ติดลบ)')
      return
    }
    if (!window.confirm(`ยืนยันตั้งเงินเริ่มต้นในคลังเป็น ${parsedAmount.toLocaleString()} ฿ ใช่หรือไม่?`)) {
      return
    }
    setVaultLoading(true)
    try {
      const response = await apiFetch('/api/starting-cash/set', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ amount: parsedAmount })
      })
      if (response.ok) {
        setIsEditingVault(false)
        fetchData() // Refresh to get updated data
      } else {
        const errData = await response.json()
        alert(errData.detail || 'ไม่สามารถอัปเดตเงินเริ่มต้นได้')
      }
    } catch (err) {
      if (err instanceof AuthError) {
        onAuthError?.()
        return
      }
      console.error('❌ Error updating vault:', err)
      alert('ไม่สามารถเชื่อมต่อกับเซิร์ฟเวอร์ได้')
    } finally {
      setVaultLoading(false)
    }
  }

  const handleAddExpense = async (e) => {
    e.preventDefault()
    setAddExpenseError(null)

    const parsedAmount = parseFloat(expenseForm.amount)
    if (Number.isNaN(parsedAmount) || parsedAmount < 0) {
      setAddExpenseError('กรุณากรอกจำนวนเงินที่ถูกต้อง (ตัวเลขไม่ติดลบ)')
      return
    }

    setAddExpenseLoading(true)
    try {
      const response = await apiFetch('/api/expenses/add', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          description: expenseForm.description,
          category: expenseForm.category,
          amount: parsedAmount
        })
      })
      if (response.ok) {
        setExpenseForm({ description: '', category: '', amount: '' })
        setShowExpenseModal(false)
        fetchData()
      } else {
        const errData = await response.json()
        setAddExpenseError(errData.detail || 'ไม่สามารถเพิ่มรายการจ่ายได้')
      }
    } catch (err) {
      if (err instanceof AuthError) {
        onAuthError?.()
        return
      }
      console.error('❌ Error adding expense:', err)
      setAddExpenseError('ไม่สามารถเชื่อมต่อเซิร์ฟเวอร์ได้')
    } finally {
      setAddExpenseLoading(false)
    }
  }

  const handleNudge = async (studentName) => {
    setNudgingName(studentName)
    try {
      const response = await apiFetch('/api/line/nudge', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ student_name: studentName })
      })
      const result = await response.json()
      alert(result.message)
    } catch (err) {
      if (err instanceof AuthError) {
        onAuthError?.()
        return
      }
      console.error('❌ Error nudging:', err)
      alert('ไม่สามารถส่งข้อความแจ้งเตือนได้')
    } finally {
      setNudgingName(null)
    }
  }

  const handleAiSend = async () => {
    if (!aiInput.trim()) return
    const newMessage = { role: 'user', content: aiInput }
    setAiMessages(prev => [...prev, newMessage])
    setAiLoading(true)
    setAiInput('')

    try {
      const response = await apiFetch('/api/ai/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: aiInput })
      })
      const result = await response.json()
      setAiMessages(prev => [...prev, { role: 'assistant', content: result.response }])
    } catch (err) {
      if (err instanceof AuthError) {
        onAuthError?.()
        return
      }
      console.error('❌ AI Chat error:', err)
      setAiMessages(prev => [...prev, { role: 'assistant', content: 'ขออภัย มีปัญหาในการเชื่อมต่อ AI' }])
    } finally {
      setAiLoading(false)
    }
  }

  const filteredStudents = data.students.filter(student => {
    const matchesSearch = (student.name || '').toLowerCase().includes(searchTerm.toLowerCase())
    const matchesYear = selectedYear === 'all' || student.year === selectedYear
    const matchesStatus = studentTab === 'all' || student.status === studentTab
    return matchesSearch && matchesYear && matchesStatus
  })

  useEffect(() => {
    fetchData()
  }, [])

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center min-h-[80vh] gap-4">
        <div className="animate-float text-4xl">🤖</div>
        <p className="text-muted-foreground">กำลังโหลดข้อมูล...</p>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-background touch-manipulation">
      <div className="max-w-md mx-auto px-4 pb-32">
        {/* Top Tab Navigation */}
        <div className="sticky top-0 bg-background pt-4 pb-2 z-40">
          <div className="flex gap-2 bg-muted p-2 rounded-2xl border border-border">
            <button
              onClick={() => setActiveTab('overview')}
              className={cn(
                FOCUS_RING,
                "flex-1 flex items-center justify-center gap-2 py-3 px-4 rounded-xl text-sm font-semibold transition-all",
                activeTab === 'overview'
                  ? "bg-primary text-primary-foreground shadow-lg"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <PieChartIcon className="w-4 h-4" />
              ภาพรวม
            </button>
            <button
              onClick={() => setActiveTab('ai')}
              className={cn(
                FOCUS_RING,
                "flex-1 flex items-center justify-center gap-2 py-3 px-4 rounded-xl text-sm font-semibold transition-all",
                activeTab === 'ai'
                  ? "bg-primary text-primary-foreground shadow-lg"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Bot className="w-4 h-4" />
              ผู้ช่วย AI
            </button>
          </div>
        </div>

        {/* Overview Tab */}
        {activeTab === 'overview' && (
          <div className="space-y-6 animate-slide-up">
            {/* Header */}
            <div className="text-center pt-4 pb-2">
              <div className="inline-flex items-center justify-center w-16 h-16 rounded-full bg-primary/10 border-2 border-primary/30 mb-3 animate-float">
                <span className="text-3xl">⚙️🍲</span>
              </div>
              <h1 className="text-2xl font-extrabold text-primary tracking-wide">
                FOOD ENG TREASURER
              </h1>
              <p className="text-muted-foreground text-sm mt-1">ระบบแคชบอร์ดเหรัญญิกสาขา</p>
              <div className="flex items-center justify-center gap-2 mt-4">
                <Button
                  onClick={fetchData}
                  disabled={refreshing}
                  variant="default"
                  className="gap-2"
                >
                  <RefreshCw className={cn("w-4 h-4", refreshing && "animate-spin")} />
                  {refreshing ? 'กำลังอัปเดต...' : 'อัปเดตข้อมูล'}
                </Button>
                <Button
                  onClick={() => setAutoRefresh(!autoRefresh)}
                  variant="secondary"
                  className="gap-2"
                >
                  <div className={cn("w-3 h-3 rounded-full", autoRefresh ? "bg-success" : "bg-destructive")} />
                  {autoRefresh ? "Auto-refresh ON" : "Auto-refresh OFF"}
                </Button>
              </div>
              {lastUpdated && (
                <p className="text-xs text-muted-foreground mt-2">
                  อัปเดตล่าสุด: {lastUpdated.toLocaleTimeString('th-TH')} {lastUpdated.toLocaleDateString('th-TH')}
                </p>
              )}
            </div>

            {/* Mini Status Summary */}
            <Card className="border-border">
              <CardContent className="p-6">
                <div className="flex items-center justify-between mb-4">
                  <span className="text-sm font-semibold text-muted-foreground flex items-center gap-2">
                    <Activity className="w-4 h-4" />
                    ความคืบหน้าการเก็บเงิน
                  </span>
                  <span className="text-sm font-bold">{data.total_collected_items} รายการ</span>
                </div>
                <div className="w-full h-2.5 bg-secondary/15 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-primary to-secondary rounded-full transition-all duration-500"
                    style={{
                      width: `${(() => {
                        const [paid, total] = data.total_collected_items.split(' / ').map(Number);
                        return total > 0 ? (paid / total) * 100 : 0;
                      })()}%`
                    }}
                  />
                </div>
              </CardContent>
            </Card>

            {/* KPI Cards */}
            <div className="grid gap-4">
              <Card className="border-primary/30">
                <CardContent className="p-6">
                  <div className="flex items-start justify-between">
                    <div className="p-3 rounded-xl bg-primary/10">
                      <Wallet className="w-6 h-6 text-primary" />
                    </div>
                  </div>
                  <div className="mt-4">
                    <p className="text-sm text-muted-foreground font-medium">เงินในคลังเริ่มต้น</p>
                    {isEditingVault ? (
                      <form onSubmit={handleUpdateVault} className="flex gap-2 mt-2">
                        <Input
                          type="number"
                          value={vaultInput}
                          onChange={(e) => setVaultInput(e.target.value)}
                          className="bg-background border-border"
                        />
                        <Button type="submit" size="sm" disabled={vaultLoading}>
                          {vaultLoading ? 'กำลังบันทึก...' : 'บันทึก'}
                        </Button>
                      </form>
                    ) : (
                      <div className="flex items-end gap-2 mt-1">
                        <p className="text-3xl font-extrabold text-primary">
                          {(data.starting_cash || 0).toLocaleString()} ฿
                        </p>
                        <button
                          onClick={() => setIsEditingVault(true)}
                          className={cn(FOCUS_RING, "text-xs text-muted-foreground hover:text-primary transition-colors rounded")}
                        >
                          แก้ไข
                        </button>
                      </div>
                    )}
                  </div>
                </CardContent>
              </Card>

              <div className="grid grid-cols-2 gap-4">
                <Card className="animate-slide-up">
                  <CardContent className="p-6">
                    <div className="p-2 rounded-lg bg-secondary/10 w-fit mb-3">
                      <TrendingDown className="w-5 h-5 text-secondary" />
                    </div>
                    <p className="text-xs text-muted-foreground font-medium mb-1">รายจ่ายทั้งหมด</p>
                    <p className="text-2xl font-bold">{(data.total_expense_summary || 0).toLocaleString()} ฿</p>
                    <p className="text-xs text-muted-foreground mt-1">จาก {data.expense_items_count || 0} รายการ</p>
                  </CardContent>
                </Card>

                <Card className="animate-slide-up">
                  <CardContent className="p-6">
                    <div className={cn(
                      "p-2 rounded-lg w-fit mb-3",
                      data.net_cash_in_treasury >= 0 ? "bg-success/10" : "bg-destructive/10"
                    )}>
                      <TrendingUp className={cn(
                        "w-5 h-5",
                        data.net_cash_in_treasury >= 0 ? "text-success" : "text-destructive"
                      )} />
                    </div>
                    <p className="text-xs text-muted-foreground font-medium mb-1">เงินคงเหลือ</p>
                    <p className={cn(
                      "text-2xl font-bold",
                      data.net_cash_in_treasury >= 0 ? "text-success" : "text-destructive"
                    )}>
                      {(data.net_cash_in_treasury || 0).toLocaleString()} ฿
                    </p>
                  </CardContent>
                </Card>
              </div>
            </div>

            {/* Status Cards */}
            <div className="grid grid-cols-3 gap-3">
              <Card className="border-border">
                <CardContent className="p-4 text-center">
                  <Users className="w-5 h-5 mx-auto mb-2 text-muted-foreground" />
                  <p className="text-xs text-muted-foreground font-medium mb-1">ทั้งหมด</p>
                  <p className="text-2xl font-extrabold">{paidCount + pendingCount}</p>
                </CardContent>
              </Card>
              <Card className="border-success/30 bg-success/5">
                <CardContent className="p-4 text-center">
                  <CheckCircle2 className="w-5 h-5 mx-auto mb-2 text-success" />
                  <p className="text-xs text-muted-foreground font-medium mb-1">จ่ายแล้ว</p>
                  <p className="text-2xl font-extrabold text-success">{paidCount}</p>
                </CardContent>
              </Card>
              <Card className="border-destructive/30 bg-destructive/5">
                <CardContent className="p-4 text-center">
                  <Clock3 className="w-5 h-5 mx-auto mb-2 text-destructive" />
                  <p className="text-xs text-muted-foreground font-medium mb-1">ค้างจ่าย</p>
                  <p className="text-2xl font-extrabold text-destructive">{pendingCount}</p>
                </CardContent>
              </Card>
            </div>

            {/* Expense Chart + Add Expense */}
            <Card className="animate-slide-up">
              <CardHeader className="flex flex-row items-center justify-between pb-2">
                <CardTitle className="text-lg font-bold text-primary flex items-center gap-2">
                  <PieChartIcon className="w-5 h-5" />
                  สัดส่วนค่าใช้จ่าย
                </CardTitle>
                <Button
                  onClick={() => setShowExpenseModal(true)}
                  size="sm"
                  className="gap-1"
                >
                  <Plus className="w-4 h-4" />
                  เพิ่ม
                </Button>
              </CardHeader>
              <CardContent>
                {addExpenseError && (
                  <p className="text-sm text-destructive text-center mb-4">{addExpenseError}</p>
                )}
                <div className="h-64">
                  {data.expense_chart_data.length > 0 ? (
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={data.expense_chart_data}
                          cx="50%"
                          cy="50%"
                          innerRadius={50}
                          outerRadius={80}
                          paddingAngle={5}
                          dataKey="value"
                          label={({ name, value }) => `${name}: ${(value || 0).toLocaleString()}฿`}
                          labelLine={false}
                        >
                          {data.expense_chart_data.map((entry, index) => (
                            <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                          ))}
                        </Pie>
                        <Tooltip
                          contentStyle={{
                            backgroundColor: '#062218',
                            border: '1px solid rgba(45,212,191,0.2)',
                            borderRadius: '10px'
                          }}
                          itemStyle={{ color: '#fff' }}
                          formatter={(value) => [`${(value || 0).toLocaleString()} ฿`, 'จำนวนเงิน']}
                        />
                        <Legend verticalAlign="bottom" height={36} iconType="circle" wrapperStyle={{ fontSize: '12px' }} />
                      </PieChart>
                    </ResponsiveContainer>
                  ) : (
                    <div className="flex flex-col items-center justify-center h-full text-muted-foreground">
                      <p className="text-sm">ยังไม่มีข้อมูลรายจ่าย</p>
                      <p className="text-xs mt-1">กดปุ่ม "เพิ่ม" เพื่อเพิ่มรายการ</p>
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>

            {/* Students Section */}
            <Card className="animate-slide-up">
              <CardHeader className="pb-3">
                <div className="flex flex-col gap-3">
                  <CardTitle className="text-lg font-bold text-primary flex items-center gap-2">
                    <Users className="w-5 h-5" />
                    รายชื่อเพื่อนร่วมรุ่น
                  </CardTitle>
                  <Input
                    type="text"
                    placeholder="🔍 ค้นหาชื่อ..."
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                    className="bg-background border-border"
                  />
                </div>
                <div className="flex gap-2 mt-2 flex-wrap">
                  {[
                    { key: 'all', label: 'ทุกชั้นปี' },
                    { key: 'ปี1', label: 'ปี 1' },
                    { key: 'ปี2', label: 'ปี 2' },
                    { key: 'ปี3', label: 'ปี 3' },
                    { key: 'ปี4', label: 'ปี 4' },
                  ].map(({ key, label }) => {
                    const count = key === 'all' ? data.students.length : data.students.filter(s => s.year === key).length
                    return (
                      <button
                        key={key}
                        onClick={() => setSelectedYear(key)}
                        className={cn(
                          FOCUS_RING,
                          "px-3 py-1.5 rounded-lg text-xs font-semibold transition-all border",
                          selectedYear === key
                            ? "bg-primary text-primary-foreground border-primary"
                            : "border-border text-muted-foreground hover:text-foreground"
                        )}
                      >
                        {label} ({count})
                      </button>
                    )
                  })}
                </div>
                <div className="flex gap-2 mt-2">
                  <button
                    onClick={() => setStudentTab('all')}
                    className={cn(
                      FOCUS_RING,
                      "flex-1 py-2 px-3 rounded-lg text-sm font-semibold transition-all border",
                      studentTab === 'all'
                        ? "bg-primary text-primary-foreground border-primary"
                        : "border-border text-muted-foreground hover:text-foreground"
                    )}
                  >
                    ทั้งหมด
                  </button>
                  <button
                    onClick={() => setStudentTab('paid')}
                    className={cn(
                      FOCUS_RING,
                      "flex-1 py-2 px-3 rounded-lg text-sm font-semibold transition-all border",
                      studentTab === 'paid'
                        ? "bg-success/20 text-success border-success/30"
                        : "border-border text-muted-foreground hover:text-foreground"
                    )}
                  >
                    จ่ายแล้ว
                  </button>
                  <button
                    onClick={() => setStudentTab('pending')}
                    className={cn(
                      FOCUS_RING,
                      "flex-1 py-2 px-3 rounded-lg text-sm font-semibold transition-all border",
                      studentTab === 'pending'
                        ? "bg-destructive/20 text-destructive border-destructive/30"
                        : "border-border text-muted-foreground hover:text-foreground"
                    )}
                  >
                    ค้างจ่าย
                  </button>
                </div>
              </CardHeader>
              <CardContent>
                <div className="space-y-3 max-h-80 overflow-y-auto pr-1">
                  {filteredStudents.map((student, idx) => (
                    <div
                      key={idx}
                      className="flex items-center justify-between p-4 rounded-xl bg-secondary/5 border border-border hover:border-secondary/30 transition-all hover:translate-x-1"
                    >
                      <div className="flex-1">
                        <p className="font-semibold">{student.name}</p>
                        <p className="text-xs text-muted-foreground">{student.year}</p>
                        <p className="text-sm font-medium mt-1">
                          ยอดจ่าย: {(student.amount_paid || 0).toLocaleString()} ฿
                        </p>
                      </div>
                      <div className="flex flex-col items-end gap-2">
                        <Badge
                          variant={student.status === 'paid' ? 'secondary' : 'destructive'}
                          className="text-xs"
                        >
                          {student.status_text || (student.status === 'paid' ? '✅ จ่ายแล้ว' : '⏳ ค้างจ่าย')}
                        </Badge>
                        {student.status === 'pending' && (
                          <Button
                            onClick={() => handleNudge(student.name)}
                            disabled={nudgingName === student.name}
                            size="sm"
                            variant="default"
                            className="text-xs gap-1"
                          >
                            {nudgingName === student.name ? (
                              <RefreshCw className="w-3 h-3 animate-spin" />
                            ) : (
                              <MessageCircle className="w-3 h-3" />
                            )}
                            {nudgingName === student.name ? 'กำลังส่ง...' : 'แจ้งเตือน'}
                          </Button>
                        )}
                      </div>
                    </div>
                  ))}
                  {filteredStudents.length === 0 && (
                    <div className="text-center py-8 text-muted-foreground">
                      <p className="text-sm">ไม่พบข้อมูล</p>
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>

            {/* Per-Year Breakdown (collapsible — keeps the page scannable with 4 years) */}
            {data.per_year_data && Object.keys(data.per_year_data).length > 0 && (
              <Card className="animate-slide-up">
                <CardHeader className="pb-3">
                  <CardTitle className="text-lg font-bold text-primary flex items-center gap-2">
                    <CalendarRange className="w-5 h-5" />
                    สรุปรายปีการศึกษา
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  {Object.keys(data.per_year_data).map(year => {
                    const isExpanded = !!expandedYears[year]
                    const yearData = data.per_year_data[year]
                    return (
                      <div key={year} className="rounded-xl border border-border overflow-hidden">
                        <button
                          onClick={() => setExpandedYears(prev => ({ ...prev, [year]: !prev[year] }))}
                          className={cn(FOCUS_RING, "w-full flex items-center justify-between p-4 bg-secondary/5 hover:bg-secondary/10 transition-colors")}
                        >
                          <div className="flex items-center gap-3">
                            <span className="font-bold text-primary">{year}</span>
                            <span className="text-xs text-muted-foreground">
                              เก็บได้ {(yearData.total_collected || 0).toLocaleString()} ฿
                            </span>
                          </div>
                          <ChevronDown className={cn("w-4 h-4 text-muted-foreground transition-transform", isExpanded && "rotate-180")} />
                        </button>
                        {isExpanded && (
                          <div className="p-4 space-y-4 border-t border-border">
                            <div className="grid grid-cols-2 gap-2">
                              <div className="p-3 rounded-lg bg-success/10 border border-success/30">
                                <p className="text-xs text-muted-foreground">จ่ายแล้ว</p>
                                <p className="text-xl font-bold text-success">{yearData.paid_count} คน</p>
                              </div>
                              <div className="p-3 rounded-lg bg-destructive/10 border border-destructive/30">
                                <p className="text-xs text-muted-foreground">ค้างจ่าย</p>
                                <p className="text-xl font-bold text-destructive">{yearData.pending_count} คน</p>
                              </div>
                            </div>
                            {yearData.monthly_data && Object.keys(yearData.monthly_data).length > 0 && (
                              <div className="space-y-2">
                                <p className="text-sm font-semibold text-muted-foreground">ยอดเก็บรายเดือน</p>
                                <div className="h-44">
                                  <ResponsiveContainer width="100%" height="100%">
                                    <BarChart
                                      data={Object.entries(yearData.monthly_data).map(([month, amount]) => ({
                                        month: abbreviateThaiMonth(month),
                                        fullMonth: month,
                                        amount: amount || 0,
                                      }))}
                                      margin={{ top: 4, right: 4, bottom: 0, left: 4 }}
                                    >
                                      <CartesianGrid vertical={false} stroke="rgba(45,212,191,0.08)" />
                                      <XAxis
                                        dataKey="month"
                                        tick={{ fill: '#94a3b8', fontSize: 10 }}
                                        axisLine={{ stroke: 'rgba(45,212,191,0.2)' }}
                                        tickLine={false}
                                        interval={0}
                                        angle={-38}
                                        textAnchor="end"
                                        height={42}
                                      />
                                      <YAxis
                                        tick={{ fill: '#94a3b8', fontSize: 10 }}
                                        axisLine={false}
                                        tickLine={false}
                                        width={42}
                                        tickFormatter={(v) => v.toLocaleString()}
                                      />
                                      <Tooltip
                                        cursor={{ fill: 'rgba(45,212,191,0.08)' }}
                                        contentStyle={{
                                          backgroundColor: '#062218',
                                          border: '1px solid rgba(45,212,191,0.2)',
                                          borderRadius: '10px',
                                          fontSize: '12px'
                                        }}
                                        itemStyle={{ color: '#2dd4bf' }}
                                        labelStyle={{ color: '#e8f4ef' }}
                                        labelFormatter={(_, payload) => payload?.[0]?.payload?.fullMonth || ''}
                                        formatter={(value) => [`${(value || 0).toLocaleString()} ฿`, 'เก็บได้']}
                                      />
                                      <Bar dataKey="amount" fill="#2dd4bf" radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
                                    </BarChart>
                                  </ResponsiveContainer>
                                </div>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )
                  })}
                </CardContent>
              </Card>
            )}

            {/* Expense History */}
            <Card className="animate-slide-up">
              <CardHeader className="pb-3">
                <CardTitle className="text-lg font-bold text-primary flex items-center gap-2">
                  <Receipt className="w-5 h-5" />
                  ประวัติรายจ่ายทั้งหมด
                </CardTitle>
              </CardHeader>
              <CardContent>
                {data.expenses.length > 0 ? (
                  <div className="space-y-3 max-h-80 overflow-y-auto pr-1">
                    {data.expenses.map((item, idx) => (
                      <div
                        key={idx}
                        className="flex items-center justify-between p-3 rounded-lg bg-secondary/5 border border-border"
                      >
                        <div className="flex-1">
                          <p className="font-medium">{item.description}</p>
                          <p className="text-xs text-muted-foreground">{item.category} {item.date ? `• ${item.date}` : ''}</p>
                        </div>
                        <span className="font-bold text-secondary">{(item.amount || 0).toLocaleString()} ฿</span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-center text-muted-foreground py-8">ไม่มีข้อมูลค่าใช้จ่าย</p>
                )}
              </CardContent>
            </Card>
          </div>
        )}

        {/* AI Chat Tab */}
        {activeTab === 'ai' && (
          <div className="pt-4 flex flex-col h-[calc(100vh-8rem)] animate-slide-up">
            <div className="text-center mb-4">
              <h2 className="text-xl font-extrabold text-primary flex items-center justify-center gap-2">
                <Bot className="w-5 h-5" />
                AI Financial Advisor
              </h2>
              <p className="text-muted-foreground text-sm">สอบถามเกี่ยวกับการเงินของสาขา</p>
            </div>

            <div className="flex-1 overflow-y-auto bg-muted rounded-2xl border border-border p-4 mb-4 space-y-4">
              {aiMessages.length === 0 && (
                <div className="text-center text-muted-foreground py-8">
                  <p className="text-sm">สวัสดี! สามารถสอบถามเกี่ยวกับการเงินของสาขาได้เลยครับ</p>
                </div>
              )}
              {aiMessages.map((msg, idx) => (
                <div
                  key={idx}
                  className={cn(
                    "max-w-[85%] p-3 rounded-2xl animate-slide-up",
                    msg.role === 'user'
                      ? "ml-auto bg-primary text-primary-foreground rounded-br-sm"
                      : "bg-card border border-border rounded-bl-sm"
                  )}
                  style={{ animationDelay: `${idx * 0.1}s` }}
                >
                  <p className="text-sm leading-relaxed">{msg.content}</p>
                </div>
              ))}
              {aiLoading && (
                <div className="bg-card border border-border rounded-2xl rounded-bl-sm max-w-[85%] p-3">
                  <p className="text-sm">กำลังคิด...</p>
                </div>
              )}
            </div>

            <div className="flex gap-2">
              <Input
                type="text"
                value={aiInput}
                onChange={(e) => setAiInput(e.target.value)}
                onKeyPress={(e) => e.key === 'Enter' && handleAiSend()}
                placeholder="พิมพ์คำถามของคุณ..."
                className="bg-muted border-border"
                disabled={aiLoading}
              />
              <Button
                onClick={handleAiSend}
                disabled={aiLoading}
                className="gap-1"
              >
                ส่ง
              </Button>
            </div>
          </div>
        )}
      </div>

      {/* Expense Modal */}
      <Dialog open={showExpenseModal} onOpenChange={setShowExpenseModal}>
        <DialogContent className="bg-card border-border">
          <DialogHeader>
            <DialogTitle className="text-primary text-xl font-bold flex items-center gap-2">
              <Plus className="w-5 h-5" />
              เพิ่มรายการจ่าย
            </DialogTitle>
          </DialogHeader>
          {addExpenseError && (
            <p className="text-sm text-destructive">{addExpenseError}</p>
          )}
          <form onSubmit={handleAddExpense} className="space-y-4">
            <div className="space-y-2">
              <label className="text-sm text-muted-foreground font-medium">รายละเอียด</label>
              <Input
                type="text"
                required
                value={expenseForm.description}
                onChange={(e) => setExpenseForm({ ...expenseForm, description: e.target.value })}
                className="bg-background border-border"
              />
            </div>
            <div className="space-y-2">
              <label className="text-sm text-muted-foreground font-medium">หมวดหมู่</label>
              <Input
                type="text"
                required
                value={expenseForm.category}
                onChange={(e) => setExpenseForm({ ...expenseForm, category: e.target.value })}
                className="bg-background border-border"
              />
            </div>
            <div className="space-y-2">
              <label className="text-sm text-muted-foreground font-medium">จำนวนเงิน</label>
              <Input
                type="number"
                step="0.01"
                min="0"
                required
                value={expenseForm.amount}
                onChange={(e) => setExpenseForm({ ...expenseForm, amount: e.target.value })}
                className="bg-background border-border"
              />
            </div>
            <div className="flex gap-3 pt-2">
              <Button
                type="button"
                variant="outline"
                className="flex-1"
                onClick={() => setShowExpenseModal(false)}
              >
                ยกเลิก
              </Button>
              <Button type="submit" className="flex-1 bg-secondary hover:bg-secondary/90" disabled={addExpenseLoading}>
                {addExpenseLoading ? 'กำลังบันทึก...' : 'บันทึก'}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}

export default Dashboard
