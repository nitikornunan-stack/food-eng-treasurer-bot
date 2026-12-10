import React, {useRef, useState} from 'react'
import { BookOpen, ReceiptText, Upload } from 'lucide-react'
import { API_BASE } from '../lib/api'

const example = {paid:150, due:250, corrections:[{
  id:'DEMO-RETURN-001', amount:125, note:'ตัวอย่าง: เปลี่ยนยอด 25 บาทจากกันยายนเป็นตุลาคม ปี 1',
  parts:[{year:'ปี1',column:5,month:'กันยายน',amount:25},{year:'ปี2',column:4,month:'มิถุนายน',amount:100}],
}], periods:[
  {year:'ปี1',column:4,month:'สิงหาคม',paid:100,due:0},
  {year:'ปี1',column:5,month:'กันยายน',paid:50,due:50},
  {year:'ปี1',column:6,month:'ตุลาคม',paid:0,due:100},
  {year:'ปี2',column:4,month:'มิถุนายน',paid:0,due:100},
]}
const baht = value=>Number(value).toLocaleString('th-TH',{maximumFractionDigits:2})
const periodKey = p=>p.year+'-'+p.column
const isFilePreview = window.location.protocol === 'file:'
const cents = v=>Math.round(Number(v||0)*100)
// Oldest unpaid installment first.
function allocate(owed,total){
  let left=cents(total); const out={}
  for(const p of owed){ if(left<=0)break; const take=Math.min(left,cents(p.due)); if(take>0){out[periodKey(p)]=String(take/100);left-=take} }
  return out
}
async function call(path,body) {
  let response
  try {
    response = await fetch(API_BASE+'/api/student/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
  } catch {
    throw new Error('ติดต่อระบบบัญชีไม่ได้ กรุณาลองอีกครั้ง')
  }
  if(response.status===404) throw new Error('เซิร์ฟเวอร์ยังไม่เปิดบริการบัญชีนักศึกษา')
  const result = await response.json().catch(()=>null)
  if(!response.ok || !result) throw new Error(typeof result?.detail==='string'?result.detail:'ระบบบัญชีตอบกลับผิดปกติ กรุณาลองอีกครั้ง')
  return result
}
async function readImage(file) {
  if(!file || !['image/png','image/jpeg'].includes(file.type) || file.size>2097152) throw new Error('เลือกภาพ JPG หรือ PNG ขนาดไม่เกิน 2 MB')
  return new Promise((resolve,reject)=>{
    const reader = new FileReader()
    reader.onload=()=>resolve(reader.result.split(',')[1])
    reader.onerror=()=>reject(new Error('อ่านไฟล์ไม่ได้'))
    reader.readAsDataURL(file)
  })
}

export default function StudentPortal() {
  const [demo,setDemo]=useState(false)
  const [identity,setIdentity]=useState({name:'',student_id:'',code:''})
  const [account,setAccount]=useState(null)
  const [selected,setSelected]=useState({})
  const [amount,setAmount]=useState('')
  const [reference,setReference]=useState('')
  const [correction,setCorrection]=useState(null)
  const [file,setFile]=useState(null)
  const receiptInput=useRef(null)
  const [quick,setQuick]=useState('')
  const [open,setOpen]=useState({})
  const [ticket,setTicket]=useState('')
  const [ticketStatus,setTicketStatus]=useState('')
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const total=Object.values(selected).reduce((s,v)=>s+Math.round(Number(v)*100),0)/100
  async function run(fn) {
    setError('');setBusy(true)
    try {await fn()} catch(e){setError(e.message)} finally{setBusy(false)}
  }
  function update(parts) {
    setSelected(parts)
    if(!correction) setAmount(String(Object.values(parts).reduce((s,v)=>s+Math.round(Number(v)*100),0)/100))
  }
  function editReturned(row) {
    setCorrection(row)
    setTicket('')
    setError('')
    setAmount(String(row.amount))
    const due = new Map(account.periods.map(period=>[periodKey(period),period.due]))
    setSelected(Object.fromEntries(row.parts
      .filter(part=>due.get(periodKey(part))>=part.amount)
      .map(part=>[periodKey(part),part.amount])))
  }
  function submit(e) {
    e.preventDefault()
    run(async()=>{
      if(!Object.keys(selected).length || total<=0 || Math.round(total*100)!==Math.round(Number(amount)*100))
        throw new Error('ยอดแบ่งรายงวดต้องรวมเท่ากับยอดในสลิป')
      const parts=account.periods.filter(p=>periodKey(p) in selected).map(p=>({year:p.year,column:p.column,month:p.month,amount:Number(selected[periodKey(p)])}))
      let result
      if(correction) {
        result=demo ? {receipt:correction.id.slice(0,12),status:'pending'} : await call('corrections/'+correction.id,{...identity,parts})
        setAccount(current=>({...current,corrections:current.corrections.filter(row=>row.id!==correction.id)}))
        setCorrection(null)
      } else {
        const image=await readImage(file)
        result=demo ? {receipt:'DEMO-001',status:'pending'} : await call('submit',{...identity,amount:Number(amount),parts,image,reference:reference.trim()})
      }
      setTicket(result.receipt);setTicketStatus(result.status);setFile(null)
    })
  }
  function quickFill(value) {
    setQuick(value)
    update(allocate(account.periods.filter(p=>p.due>0),value))
  }
  function reset() { setQuick('');setOpen({});setAccount(null);setIdentity({name:'',student_id:'',code:''});setFile(null);setTicket('');setDemo(false);setSelected({});setAmount('');setReference('');setCorrection(null);setError('') }
  function openExample() {
    setDemo(true)
    setIdentity({name:'นักศึกษาตัวอย่าง',student_id:'000001',code:''})
    setAccount(example)
    setError('')
  }
  return <main className="student-shell">
    <header className="mast"><div><BookOpen size={20}/> กองกลางวิศวกรรมอาหาร</div>{account&&<button disabled={busy} className="btn" onClick={reset}>ออกจากหน้ารายคน</button>}</header>
    <section className="student-content"><h1>แจ้งชำระเงินรายเดือน</h1>
    {demo&&<p className="demo-note">โหมดตัวอย่าง · ใช้ภาพทดสอบ ระบบไม่ส่งไฟล์ออกจากเครื่อง</p>}
    {!account && isFilePreview ? <section className="student-card">
      <h2>ลองดูยอดนักศึกษา</h2>
      <p>พรีวิวนี้ใช้บัญชีตัวอย่าง ดูยอดและลองแนบสลิปได้โดยไม่ต้องกรอกข้อมูลจริง</p>
      <button type="button" className="btn btn--primary" onClick={openExample}>ดูยอดตัวอย่าง</button>
    </section> : !account ? <form className="student-card" onSubmit={e=>{e.preventDefault();run(async()=>setAccount(await call('balance',identity)))}}>
      <h2>ดูบัญชีของฉัน</h2>
      <label>ชื่อและนามสกุล<input required value={identity.name} onChange={e=>setIdentity({...identity,name:e.target.value})}/></label>
      <label>รหัสนักศึกษา<input required pattern="[0-9]{6,16}" title="ตัวเลข 6-16 หลัก ไม่มีขีด" inputMode="numeric" value={identity.student_id} onChange={e=>setIdentity({...identity,student_id:e.target.value})}/></label>
      <p className="hint">กรอกชื่อ-นามสกุลให้ตรงกับรายชื่อสาขา ไม่ต้องใส่คำนำหน้า</p>
      <button className="btn btn--primary" disabled={busy}>ดูยอดของฉัน</button>
      <button type="button" className="btn" disabled={busy} onClick={openExample}>ทดลองด้วยข้อมูลตัวอย่าง</button>
    </form> : <>
      <p>{identity.name} · {identity.student_id}</p>
      <div className="student-totals"><div>จ่ายแล้ว<strong>{baht(account.paid)} บาท</strong></div><div>ยอดที่ยังต้องชำระ<strong>{baht(account.due)} บาท</strong></div></div>
      {!!account.corrections?.length && !correction && <section className="student-card"><h2>สลิปที่เหรัญญิกส่งกลับ</h2>
        {account.corrections.map(row=><div key={row.id}>
          <p>{baht(row.amount)} บาท · เลขรับ {row.id.slice(0,12)}</p>
          <p>{row.note}</p>
          <button type="button" className="btn" disabled={busy} onClick={()=>editReturned(row)}>แก้งวดของสลิปใบนี้</button>
        </div>)}
      </section>}
      {ticket ? <div className="student-card" role="status"><ReceiptText/>
        <h2>{ticketStatus==='posted'?'รายการนี้ลงบัญชีแล้ว':ticketStatus==='needs_correction'?'รายการนี้มีงวดที่ต้องแก้':'ส่งรายการแล้ว · รอเหรัญญิกตรวจ'}</h2>
        <p>เลขรับรายการ {ticket}</p>
        {account.periods.filter(p=>periodKey(p) in selected).map(p=><p key={periodKey(p)}>{p.year} · {p.month} · {baht(selected[periodKey(p)])} บาท</p>)}
        <strong>รวม {baht(total)} บาท</strong>
        {ticketStatus==='pending' && <p>ยอดชำระจะปรับเมื่อเหรัญญิกยืนยันเงินเข้า</p>}
        {!demo && <button className="btn" disabled={busy} onClick={()=>run(async()=>{
          setAccount(await call('balance',identity));setTicket('');setSelected({});setAmount('');setReference('')
        })}>อัปเดตยอดและรายการ</button>}
      </div> :
      <form className="student-card" onChange={()=>setError('')} onSubmit={submit}><fieldset disabled={busy}><legend>เลือกเดือนที่ต้องการจ่าย</legend>
      {correction ? <><p>{correction.note}</p><p>แก้เฉพาะงวด ยอดโอนเดิม {baht(correction.amount)} บาท ใช้ภาพสลิปเดิม</p></> :
        <p>เลือกได้หลายเดือน ข้ามปี หรือแบ่งจ่ายบางส่วน</p>}
      {(()=>{
        const owed=account.periods.filter(p=>p.due>0)
        if(!owed.length) return <p>ไม่มีงวดที่ค้างจ่ายตอนนี้ งวดของเดือนที่ยังไม่ถึงจะขึ้นเมื่อถึงเดือนนั้น</p>
        const years=[...new Set(owed.map(p=>p.year))]
        return <>
          <label>ยอดที่จะโอน (บาท) · ระบบลงงวดที่ค้างนานสุดให้ก่อน
            <input type="number" min="0" step=".01" inputMode="decimal" value={quick} onChange={e=>quickFill(e.target.value)} placeholder={`ค้างทั้งหมด ${baht(account.due)}`}/></label>
          <div className="quick-pay">
            <button type="button" className="btn" onClick={()=>quickFill(String(owed[0].due))}>งวดเก่าสุด {baht(owed[0].due)} บาท</button>
            <button type="button" className="btn" onClick={()=>quickFill(String(account.due))}>ทั้งหมด {baht(account.due)} บาท</button>
          </div>
          <p className="hint">หรือกดเปิดดูแต่ละปีเพื่อเลือกเดือนเอง</p>
          {years.map(year=>{
            const list=owed.filter(p=>p.year===year)
            const picked=list.filter(p=>periodKey(p) in selected).length
            return <details key={year} className="owed-year" open={!!open[year]} onToggle={e=>setOpen(o=>({...o,[year]:e.currentTarget.open}))}>
              <summary><span>{year} · ค้าง {list.length} งวด</span><span>{baht(list.reduce((a,p)=>a+p.due,0))} บาท{picked?` · เลือก ${picked}`:''}</span></summary>
              {list.map(p=>{const k=periodKey(p);return <div className="period" key={k}>
                <label><input type="checkbox" checked={k in selected} onChange={e=>{const next={...selected};if(e.target.checked)next[k]=String(p.due);else delete next[k];setQuick('');update(next)}}/> {p.month.trim()} <small>{p.paid?`จ่ายแล้ว ${baht(p.paid)} · `:''}ค้าง {baht(p.due)} บาท</small></label>
                {k in selected && <input type="number" aria-label={`ยอดลงงวด ${p.month}`} required min=".01" max={p.due} step=".01" value={selected[k]} onChange={e=>update({...selected,[k]:e.target.value})}/>}
              </div>})}
            </details>})}
          {total>0 && <p className="picked">งวดที่เลือก: {owed.filter(p=>periodKey(p) in selected).map(p=>`${p.year} ${p.month.trim()}`).join(', ')}</p>}
        </>
      })()}
      <p>รวมงวดที่เลือก <strong>{baht(total)} บาท</strong></p>
      {!correction && <><label>ยอดโอนตามสลิป (บาท)<input type="number" min=".01" step=".01" required value={amount} onChange={e=>setAmount(e.target.value)}/></label>
      <label>เลขอ้างอิงธุรกรรม (ถ้าเห็นในสลิป)<input maxLength={120} value={reference} onChange={e=>setReference(e.target.value)}/></label>
      <div className="slip-upload">
        <div className="slip-upload-row">
          <input
            ref={receiptInput}
            id="student-receipt"
            className="sr-only"
            type="file"
            tabIndex={-1}
            required
            accept="image/jpeg,image/png"
            aria-label="ไฟล์สลิป"
            aria-describedby="receipt-format"
            onChange={e=>setFile(e.target.files[0] || null)}
          />
          <button
            type="button"
            className="btn slip-upload-button"
            aria-describedby="receipt-format"
            onClick={()=>receiptInput.current.click()}
          >
            <Upload size={17} aria-hidden="true"/>
            {file ? 'เปลี่ยนไฟล์สลิป' : 'แนบสลิป'}
          </button>
          <small id="receipt-format">JPG หรือ PNG · ไม่เกิน 2 MB</small>
        </div>
        <p className="slip-file-name" aria-live="polite">{file?.name}</p>
      </div>
      </>}
      <button className="btn btn--primary" disabled={!total||busy}>{busy?'กำลังส่ง…':correction?'ส่งงวดที่แก้แล้ว':'ส่งให้เหรัญญิกตรวจ'}</button></fieldset></form>}
    </>}
    {error&&<p role="alert">{error}</p>}</section></main>
}
