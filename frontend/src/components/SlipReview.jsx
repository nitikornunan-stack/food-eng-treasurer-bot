import React, { useEffect, useRef, useState } from 'react'
import { slipDraft } from '../lib/slipDraft'
import { AuthError } from '../lib/api'

const receiptDate = new Intl.DateTimeFormat('th-TH', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Bangkok',
})
const isStaging = import.meta.env.VITE_STAGING === '1'

function dateLabel(value) {
  const timestamp = /^\d{4}-\d{2}-\d{2}T/.test(value) ? Date.parse(value) : NaN
  return Number.isFinite(timestamp) ? receiptDate.format(timestamp) : value
}

export default function SlipReview({request, data, onAuthError, onSaved}) {
  const [items,setItems] = useState(null)
  const [item,setItem] = useState(null)
  const [form,setForm] = useState({})
  const [preview,setPreview] = useState(null)
  const [message,setMessage] = useState('')
  const [returnNote,setReturnNote] = useState('')
  const [busy,setBusy] = useState(false)
  const [image,setImage] = useState('')
  const [imageError,setImageError] = useState('')
  const [issueName,setIssueName] = useState('')
  const [issueId,setIssueId] = useState('')
  const [code,setCode] = useState('')
  const reviewStartedAt = useRef(null)
  useEffect(()=>()=>{if(image)URL.revokeObjectURL(image)},[image])
  const [verified,setVerified] = useState(false)
  const student = data.students.find(s=>String(s.id)===form.id)
  const months = data.per_year_data[student?.year]?.installments || []
  useEffect(()=>{
    let active = true
    request('/api/slips').then(async response=>{
      if(!response.ok) throw new Error('โหลดคิวสลิปไม่ได้')
      const rows = await response.json()
      if(active) setItems(rows)
    }).catch(error=>{
      if(!active) return
      if(error instanceof AuthError) onAuthError()
      else setMessage('โหลดคิวสลิปไม่ได้ กดโหลดรายการอีกครั้ง')
    })
    return ()=>{ active = false }
  }, [request])

  async function review(row, draft, person, approval='') {
    const response = await request('/api/slips/'+row.id+'/review',{
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({student:row.declaration?.student || person.name,year:row.declaration?.parts[0].year || person.year,column:Number(row.declaration?.parts[0].column || draft.column),
        amount:Number(draft.amount),reference:draft.reference,approval})
    })
    const result = await response.json()
    if(!response.ok) throw new Error(typeof result.detail==='string'?result.detail:'ตรวจข้อมูลและลองใหม่')
    return result
  }

  function openSlip(row) {
    if (isStaging) reviewStartedAt.current = performance.now()
    const draft = slipDraft(row, data.students)
    setForm(draft); setItem(row); setMessage(''); setPreview(null); setVerified(false)
    setImage(''); setImageError(''); setReturnNote('')
    const person = data.students.find(s=>String(s.id)===draft.id)
    const canPreview = draft.reference.trim() && (row.declaration || (person && draft.column))
    if(row.declaration || canPreview) action(async()=>{
      const [attachment, plan] = await Promise.allSettled([
        row.declaration ? loadImage(row) : null,
        canPreview ? review(row,draft,person) : null,
      ])
      for(const result of [attachment,plan]) {
        if(result.status==='rejected' && result.reason instanceof AuthError) throw result.reason
      }
      if(attachment.status==='rejected') setImageError(attachment.reason.message)
      if(plan.status==='fulfilled') setPreview(plan.value)
      else throw plan.reason
    })
  }

  async function loadImage(row) {
    const response=await request('/api/student/receipt/'+row.id)
    if(!response.ok) throw new Error('เปิดภาพสลิปไม่ได้')
    setImage(URL.createObjectURL(await response.blob()))
  }
  function change(patch) { setForm({...form,...patch}); setPreview(null); setVerified(false) }
  async function action(fn) {
    setBusy(true); setMessage('')
    try { await fn() } catch(e) {
      if(e instanceof AuthError) onAuthError()
      else setMessage(e.message)
    } finally { setBusy(false) }
  }
  async function load() {
    const response = await request('/api/slips')
    if(!response.ok) throw new Error('โหลดคิวสลิปไม่ได้')
    setItems(await response.json())
  }
  async function sendBack() {
    await action(async()=>{
      const response=await request('/api/slips/'+item.id+'/return',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({note:returnNote.trim()}),
      })
      const result=await response.json()
      if(!response.ok) throw new Error(typeof result.detail==='string'?result.detail:'ส่งกลับไม่ได้')
      setItems(current=>current.filter(row=>row.id!==item.id))
      setItem(null); setImage(''); setPreview(null)
      setMessage('ส่งกลับแล้ว นักศึกษาแก้งวดจากสลิปเดิมได้')
    })
  }
  async function submit(e) {
    e.preventDefault()
    await action(async()=>{
      const approval = preview?.approval || ''
      if(approval && (!verified || (item.declaration && !image))) return
      setPreview(null);setVerified(false)
      const result = await review(item,form,student,approval)
      if(result.success) {
        let message = 'ลงบัญชีและเก็บเลขธุรกรรมแล้ว'
        if (isStaging && reviewStartedAt.current !== null) {
          const elapsed = performance.now() - reviewStartedAt.current
          const seconds = (elapsed / 1000).toFixed(1)
          message += ` · จากเปิดสลิปถึงลงบัญชี ${seconds} วินาที`
        }
        setItems(current=>current.filter(row=>row.id!==item.id))
        setItem(null); setImage(''); setPreview(null); onSaved()
        setMessage(message)
      }
      else setPreview(result)
    })
  }
  return <section className="review-box"><h2>ตรวจสลิปที่รอยืนยัน</h2>
    <details className="student-issue"><summary>ออกรหัสเข้าดูบัญชีนักศึกษา</summary><form onSubmit={e=>{
      e.preventDefault(); action(async()=>{
        const r=await request('/api/student/issue',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:issueName,student_id:issueId})})
        const v=await r.json();if(!r.ok)throw new Error(typeof v.detail==='string'?v.detail:'ออกรหัสไม่สำเร็จ')
        setCode(v.code)
      })
    }}><label>ชื่อในทะเบียน<input required value={issueName} onChange={e=>{setIssueName(e.target.value);setCode('')}}/></label>
    <label>รหัสนักศึกษา<input required pattern="[0-9]{6,16}" value={issueId} onChange={e=>{setIssueId(e.target.value);setCode('')}}/></label>
    <button className="btn" disabled={busy}>ออกรหัสสำหรับ 30 วัน</button></form>
    {code&&<p>ส่งรหัสนี้ให้นักศึกษาคนนี้เป็นการส่วนตัว <output>{code}</output></p>}</details>
    <button className="btn" disabled={busy} onClick={()=>action(load)}>โหลดรายการรอตรวจ</button>
    {items?.length===0 && <p>ไม่มีสลิปรอตรวจ</p>}
    {items?.length>0 && <p>รอตรวจ {items.length} รายการ</p>}
    {items?.map(r=><button key={r.id} className="btn slip-queue-item" disabled={busy} onClick={()=>openSlip(r)}>
      <span>{r.payer} · {r.amount} บาท</span>
      {r.date && <small>{dateLabel(r.date)}</small>}
    </button>)}
    {item && <form onSubmit={submit}><fieldset disabled={busy}>
      {item.declaration ? <><h3>{item.declaration.student} · {item.declaration.student_id}</h3>
      {item.declaration.parts.map(p=><p key={p.year+p.column}>{p.year} · {p.month} · {p.amount} บาท</p>)}
      {image ? <img className="review-receipt" src={image} alt="ภาพสลิปจากนักศึกษา"/> : imageError ?
        <><p role="alert">{imageError}</p><button type="button" className="btn" onClick={()=>action(async()=>{
          await loadImage(item); setImageError('')
        })}>โหลดภาพอีกครั้ง</button></> : <p>กำลังเปิดภาพสลิป…</p>}
      </> : <>      <p>ตามภาพสลิป · {item.payer} · {item.amount} บาท · {item.date}</p>
      <label>ผู้ชำระและปีบัญชี<select required value={form.id} onChange={e=>{
        const selected=data.students.find(s=>String(s.id)===e.target.value)
        change({id:e.target.value,column:String(selected?.due_columns?.[0] || '')})
      }}>
        <option value="">เลือกรายชื่อ</option>{data.students.filter(s=>s.status==='pending').map(s=><option value={s.id} key={s.id}>{s.name} · {s.year}</option>)}</select></label>
      <p>{form.id ? 'ระบบเสนองวดค้างแรกของปีที่เลือก เปลี่ยนได้ก่อนยืนยัน' : 'เลือกรายชื่อและปีที่จะลงยอด หากโอนแทนให้เลือกคนที่ได้รับเครดิต'}</p>
      <label>งวดแรกที่จะลง<select required value={form.column} onChange={e=>change({column:e.target.value})}>
        <option value="">เลือกงวด</option>{months.map(m=><option key={m.column} value={m.column}>{m.month}</option>)}</select></label>
</>}
      <label>ยอดเงินเข้าที่ตรวจแล้ว (บาท)<input required type="number" min=".01" step=".01" max="1000000" value={form.amount} onChange={e=>change({amount:e.target.value})}/></label>
      <label>เลขอ้างอิงจากรายการธนาคาร<input required maxLength={120} value={form.reference} onChange={e=>change({reference:e.target.value})}/></label>
      {item.declaration && item.reference && <small>เลขจากผู้ส่งสลิป กรุณาเทียบกับรายการในธนาคารก่อนยืนยัน</small>}
      {preview && <><ul>{preview.parts.map((p,i)=><li key={i}>{p.year || student?.year} · {p.month} · ลง {p.amount} บาท</li>)}</ul>
        <p>ยอดรอจัดสรร {preview.extra} บาท</p>
        <label><input required type="checkbox" checked={verified} onChange={e=>setVerified(e.target.checked)}/> ตรวจบัญชีผู้รับ เงินเข้า และงวดตามรายการนี้แล้ว</label></>}
      <button className="btn btn--primary" disabled={!!preview && (!verified || (item.declaration && !image))}>{preview?'ยืนยันลงบัญชี':'ดูยอดแต่ละงวดก่อนบันทึก'}</button>
      {item.declaration && <details>
        <summary>ส่งกลับให้แก้งวด</summary>
        <label>ข้อความถึงนักศึกษา<textarea className="review-note" rows={2} maxLength={250}
          value={returnNote} onChange={e=>setReturnNote(e.target.value)}/></label>
        <button type="button" className="btn" disabled={!returnNote.trim()} onClick={sendBack}>ส่งกลับรายการนี้</button>
      </details>}
    </fieldset></form>}
    <p role="status">{message}</p>
  </section>
}
