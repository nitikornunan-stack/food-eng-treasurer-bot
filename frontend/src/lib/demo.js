export function createDemo() {
  let funds = 4200
  const expenses = [{description:'กระดาษสำหรับกิจกรรมสาขา',category:'วัสดุกิจกรรม',amount:180,date:'08/12/2569'}]
  const students = ['นักศึกษาตัวอย่าง ก','นักศึกษาตัวอย่าง ข'].map((name,i) => ({
    id:i+1, due_columns:i ? [4] : [], name, year:'ปี1', amount_paid:i ? 50 : 100, status:i ? 'pending' : 'paid', status_text:i ? 'ค้างอีก 50 บาท' : 'จ่ายครบแล้ว'
  }))
  let slipPosted = false
  return async function request(path, options = {}) {
    const body = JSON.parse(options.body || '{}')
    if (path === '/api/slips') return Response.json(slipPosted ? [] : [
      {id:'example',payer:students[1].name,reference:'DEMO-001',amount:75,date:'08/12/2569',month:'ธันวาคม'}
    ])
    if (path === '/api/slips/example/review') {
      const amount = Number(body.amount)
      if (slipPosted || body.student !== students[1].name || body.column !== 4 || !body.reference.trim() || !(amount > 0)) {
        return Response.json({detail:'กรุณาตรวจรายการทดลอง'}, {status:409})
      }
      const applied = Math.min(amount,50)
      if (!body.approval) return Response.json({
        approval:'sample',parts:[{month:'ธันวาคม',before:50,amount:applied}],extra:amount-applied
      })
      slipPosted=true
      students[1].amount_paid += applied
      students[1].status = applied === 50 ? 'paid' : 'pending'
      students[1].status_text = applied === 50 ? 'จ่ายครบแล้ว' : 'ค้างอีก '+(50-applied)+' บาท'
      return Response.json({success:true})
    }
    if (path === '/api/expenses/add') expenses.unshift({...body, date:new Date().toLocaleDateString('th-TH')})
    else if (path === '/api/starting-cash/set') funds = body.amount
    else if (path !== '/api/dashboard/summary') return Response.json({detail:'บริการนี้ใช้ได้เมื่อเชื่อมต่อระบบจริง'}, {status:503})
    const total = expenses.reduce((sum,row)=>sum+row.amount,0)
    const categories = new Map()
    for (const row of expenses) categories.set(row.category,(categories.get(row.category)||0)+row.amount)
    const people = students.map((s,i)=>{const due = s.status==='pending' ? 100-s.amount_paid : 0
      return {student_id:'00000'+(i+1), name:s.name, note:'', paid:s.amount_paid, due, error:'', owed:due?['ปี1 ธันวาคม']:[], years:{ปี1:{paid:s.amount_paid,due}}}})
    return Response.json({students, people, expenses, starting_cash:funds, total_expense_summary:total,
      expense_items_count:expenses.length, net_cash_in_treasury:funds-total, total_collected_items:students[1].status==='paid'?'2 / 2':'1 / 2',
      expense_chart_data:Array.from(categories,([name,value])=>({name,value})),
      per_year_data:{ปี1:{total_collected:100+students[1].amount_paid,students_count:2,paid_count:students.filter(s=>s.status==='paid').length,pending_count:students.filter(s=>s.status==='pending').length,installments:[{column:4,month:'ธันวาคม'}],monthly_data:{ธันวาคม:100+students[1].amount_paid}}}})
  }
}
