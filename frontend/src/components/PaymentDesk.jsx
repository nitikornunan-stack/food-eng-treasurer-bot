import React, { useEffect, useMemo, useState } from 'react'
import { Download, ExternalLink, FileSpreadsheet, History, Undo2 } from 'lucide-react'
import { AuthError } from '../lib/api'

const RECORDER_KEY = 'treasurer_recorder_name'
const satang = v => Math.round(Number(v || 0) * 100)
const baht = s => (s / 100).toLocaleString('th-TH', { maximumFractionDigits: 2 })
const keyOf = p => p.year + ':' + p.column
const squash = s => String(s || '').replace(/\s+/g, '').toLowerCase()

function readBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',')[1] || '')
    reader.onerror = () => reject(new Error('อ่านไฟล์ไม่ได้'))
    reader.readAsDataURL(file)
  })
}

// Oldest unpaid installment first, like the LINE bot.
function allocate(periods, total) {
  let left = satang(total)
  const out = {}
  for (const p of periods) {
    if (left <= 0) break
    const take = Math.min(left, satang(p.due))
    if (take > 0) { out[keyOf(p)] = String(take / 100); left -= take }
  }
  return { parts: out, leftover: left }
}

export default function PaymentDesk({ request, onAuthError, onSaved }) {
  const [roster, setRoster] = useState(null)
  const [sheetUrl, setSheetUrl] = useState('')
  const [query, setQuery] = useState('')
  const [person, setPerson] = useState(null)
  const [received, setReceived] = useState('')
  const [selected, setSelected] = useState({})
  const [note, setNote] = useState('')
  const [recorder, setRecorder] = useState(() => localStorage.getItem(RECORDER_KEY) || '')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState({ text: '', ok: true })
  const [file, setFile] = useState(null)
  const [plan, setPlan] = useState(null)
  const [withDecreases, setWithDecreases] = useState(false)
  const [history, setHistory] = useState(null)

  async function call(path, body) {
    const response = await request(path, body ? {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    } : {})
    const data = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'ทำรายการไม่สำเร็จ ลองใหม่อีกครั้ง')
    return data
  }

  async function run(fn) {
    setBusy(true); setMessage({ text: '', ok: true })
    try { await fn() } catch (e) {
      if (e instanceof AuthError) onAuthError?.()
      else setMessage({ text: e.message, ok: false })
    } finally { setBusy(false) }
  }

  async function loadRoster() {
    const data = await call('/api/desk/roster')
    setRoster(data.students)
    return data.students
  }

  async function loadHistory() {
    const data = await call('/api/desk/history')
    setHistory(data.entries)
  }

  useEffect(() => {
    run(async () => {
      await loadRoster()
      await loadHistory().catch(() => setHistory([]))
      const link = await call('/api/desk/sheet-link').catch(() => null)
      if (link?.url) setSheetUrl(link.url)
    })
  }, [request])

  useEffect(() => { localStorage.setItem(RECORDER_KEY, recorder) }, [recorder])

  const matches = useMemo(() => {
    const q = squash(query)
    if (!roster || !q || person) return []
    return roster.filter(s => squash(s.name).includes(q) || s.student_id.includes(q)).slice(0, 8)
  }, [roster, query, person])

  const open = person ? person.periods.filter(p => p.due > 0) : []
  const total = Object.values(selected).reduce((s, v) => s + satang(v), 0)

  function choose(s) {
    setPerson(s); setQuery(s.name); setSelected({}); setReceived(''); setNote('')
    setMessage({ text: '', ok: true })
  }

  function clearPerson() {
    setPerson(null); setQuery(''); setSelected({}); setReceived(''); setNote('')
  }

  function onReceived(value) {
    setReceived(value)
    const { parts } = allocate(open, value)
    setSelected(parts)
  }

  function toggle(p) {
    const k = keyOf(p)
    const next = { ...selected }
    if (k in next) delete next[k]
    else next[k] = String(p.due)
    setSelected(next)
  }

  function save(e) {
    e.preventDefault()
    run(async () => {
      if (!total) throw new Error('เลือกอย่างน้อย 1 งวด')
      if (received && satang(received) !== total) throw new Error(`ยอดที่แบ่งลงงวด (${baht(total)} บาท) ไม่เท่ากับยอดที่ได้รับ (${baht(satang(received))} บาท)`)
      const parts = open.filter(p => keyOf(p) in selected)
        .map(p => ({ year: p.year, column: p.column, month: p.month, amount: Number(selected[keyOf(p)]) }))
      const result = await call('/api/desk/payment', { student_id: person.student_id, parts, recorder, note })
      const fresh = await loadRoster()
      setPerson(fresh.find(s => s.student_id === person.student_id) || null)
      setSelected({}); setReceived(''); setNote('')
      await loadHistory()
      setMessage({ text: `บันทึกลงชีตแล้ว: ${result.name} ${baht(total)} บาท (${parts.map(p => p.month.trim()).join(', ')})`, ok: true })
      onSaved?.()
    })
  }

  function preview(f) {
    setFile(f); setPlan(null); setWithDecreases(false)
    if (!f) return
    run(async () => setPlan(await call('/api/desk/import/preview', { file: await readBase64(f) })))
  }

  function applyImport() {
    run(async () => {
      const result = await call('/api/desk/import/apply', { file: await readBase64(file), include_decreases: withDecreases, recorder })
      setPlan(null); setFile(null)
      await loadRoster()
      await loadHistory()
      setMessage({ text: `นำเข้าแล้ว ${result.applied} ช่อง`, ok: true })
      onSaved?.()
    })
  }

  function undo(entry) {
    const who = entry.items.length === 1 ? entry.items[0].name : `${entry.items.length} รายการ`
    if (!window.confirm(`ยกเลิกรายการ "${entry.channel}" ของ ${who} เมื่อ ${entry.time}?\nยอดในชีตจะกลับเป็นค่าก่อนบันทึก`)) return
    run(async () => {
      const result = await call('/api/desk/undo', { id: entry.id, recorder })
      const fresh = await loadRoster()
      await loadHistory()
      if (person) setPerson(fresh.find(s => s.student_id === person.student_id) || null)
      setMessage({ text: `ยกเลิกแล้ว ยอดกลับเป็นค่าเดิม ${result.cells} ช่อง`, ok: true })
      onSaved?.()
    })
  }

  function download() {
    run(async () => {
      const response = await request('/api/desk/export')
      if (!response.ok) {
        const data = await response.json().catch(() => ({}))
        throw new Error(data.detail || 'ดาวน์โหลดไม่สำเร็จ')
      }
      const url = URL.createObjectURL(await response.blob())
      const a = document.createElement('a')
      a.href = url
      a.download = `บัญชีกองกลาง-${new Date().toLocaleDateString('sv-SE')}.xlsx`
      document.body.appendChild(a); a.click(); a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    })
  }

  const decreases = plan?.changes.filter(c => c.decrease).length || 0
  const toApply = plan ? plan.changes.filter(c => withDecreases || !c.decrease).length : 0

  return <section className="review-box payment-desk">
    <div className="desk-head">
      <h2>บันทึกการจ่ายเงิน</h2>
      <div className="desk-actions">
        {sheetUrl && <a className="btn" href={sheetUrl} target="_blank" rel="noreferrer"><ExternalLink size={16}/> เปิด Google Sheets</a>}
        <button type="button" className="btn" disabled={busy} onClick={download}><Download size={16}/> ดาวน์โหลด Excel</button>
      </div>
    </div>
    <p className="desk-hint">บันทึกตรงนี้แล้วยอดจะลงชีตทันที ถ้าต้องตรวจหรือแก้ข้อมูล ให้กดเปิด Google Sheets แล้วแก้ในชีตได้เลย ทั้งสองคนแก้พร้อมกันได้</p>
    <label className="desk-recorder">ชื่อผู้บันทึก (ไม่บังคับ)<input value={recorder} maxLength={60} onChange={e => setRecorder(e.target.value)} placeholder="เช่น ปลื้ม"/></label>

    <form onSubmit={save} className="desk-form">
      <fieldset disabled={busy || !roster}>
        <label>ค้นหาชื่อหรือรหัสนักศึกษา
          <input value={query} placeholder={roster ? 'พิมพ์ชื่อ นามสกุล หรือรหัส' : 'กำลังโหลดรายชื่อ...'} autoComplete="off"
            onChange={e => { setQuery(e.target.value); if (person) { setPerson(null); setSelected({}) } }}/>
        </label>
        {matches.length > 0 && <ul className="desk-suggest" role="listbox">
          {matches.map(s => <li key={s.student_id}><button type="button" className="btn btn--quiet" onClick={() => choose(s)}>
            <span>{s.name}</span><small>{s.student_id} · ค้าง {s.due.toLocaleString()} ฿</small></button></li>)}
        </ul>}
        {query && !person && roster && matches.length === 0 && <p className="desk-hint">ไม่พบชื่อนี้ในชีตปี1–ปี4</p>}

        {person && <>
          <div className="desk-person">
            <div><strong>{person.name}</strong><small>รหัส {person.student_id} · จ่ายแล้ว {person.paid.toLocaleString()} ฿ · ค้าง {person.due.toLocaleString()} ฿</small></div>
            <button type="button" className="btn btn--quiet" onClick={clearPerson}>เปลี่ยนคน</button>
          </div>
          {open.length === 0 ? <p>คนนี้จ่ายครบทุกงวดแล้ว</p> : <>
            <label>ยอดเงินที่ได้รับ (บาท) — ระบบจะลงงวดที่ค้างเก่าสุดก่อน
              <input type="number" min="0" step="0.01" value={received} onChange={e => onReceived(e.target.value)}/></label>
            <div className="desk-periods">
              {open.map(p => {
                const k = keyOf(p)
                return <div key={k} className="period">
                  <label><input type="checkbox" checked={k in selected} onChange={() => toggle(p)}/> {p.year} · {p.month.trim()} <small>ค้าง {p.due.toLocaleString()} ฿</small></label>
                  {k in selected && <input type="number" aria-label={`ยอดงวด ${p.month}`} required min="0.01" max={p.due} step="0.01"
                    value={selected[k]} onChange={e => setSelected({ ...selected, [k]: e.target.value })}/>}
                </div>
              })}
            </div>
            <label>หมายเหตุ (ไม่บังคับ)<input value={note} maxLength={200} onChange={e => setNote(e.target.value)} placeholder="เช่น จ่ายเงินสด, โอนวันที่ 9"/></label>
            <button className="btn btn--primary" disabled={busy || !total}>บันทึก {total ? baht(total) + ' บาท' : ''} ลงชีต</button>
          </>}
        </>}
      </fieldset>
    </form>

    <details className="desk-import">
      <summary><FileSpreadsheet size={16}/> เทียบและนำเข้าไฟล์ Excel</summary>
      <p className="desk-hint">เลือกไฟล์ .xlsx ที่มีแท็บ ปี1–ปี4 และ/หรือ รายจ่าย หน้าตาเหมือนชีต ระบบจะเทียบงบประมาณ รายจ่าย และเงินที่เก็บได้กับชีตให้ดูว่าตรงไหนไม่ตรง ส่วนยอดรายเดือนของนักศึกษาจะแสดงรายการที่จะเปลี่ยนให้ตรวจ ยังไม่บันทึกจนกว่าจะกดยืนยัน</p>
      <input type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" disabled={busy}
        onChange={e => preview(e.target.files?.[0] || null)}/>
      {plan && <div className="desk-plan">
        {plan.compare && plan.compare.lines.length > 0 && <div className="compare">
          <h3>เทียบยอดชีตกับไฟล์ {plan.compare.lines.every(l => l.match) ? '· ตรงกันทุกบรรทัด' : `· ไม่ตรง ${plan.compare.lines.filter(l => !l.match).length} บรรทัด`}</h3>
          <div className="desk-table"><table>
            <thead><tr><th>รายการ</th><th>ในชีต</th><th>ในไฟล์</th><th>ส่วนต่าง</th></tr></thead>
            <tbody>{plan.compare.lines.map(l => <tr key={l.label} className={l.match ? '' : 'decrease'}>
              <td>{l.match ? '✓ ' : '✗ '}{l.label}</td><td>{l.sheet?.toLocaleString() ?? '—'}</td><td>{l.file?.toLocaleString() ?? '—'}</td>
              <td>{l.match || l.sheet == null || l.file == null ? '' : (l.file - l.sheet > 0 ? '+' : '') + (l.file - l.sheet).toLocaleString()}</td></tr>)}</tbody>
          </table></div>
          {plan.compare.warnings.map(w => <p key={w} className="desk-error">{w}</p>)}
          {plan.compare.expense_diff.length > 0 && <>
            <p>รายการรายจ่ายที่ไม่ตรง {plan.compare.expense_diff.length} รายการ (แก้ในชีตหรือในไฟล์ให้ตรงกัน)</p>
            <div className="desk-table"><table>
              <thead><tr><th>รายการ</th><th>ปัญหา</th><th>ในชีต</th><th>ในไฟล์</th></tr></thead>
              <tbody>{plan.compare.expense_diff.map((d, i) => <tr key={i}><td>{d.description}</td><td>{d.kind}</td>
                <td>{d.sheet?.toLocaleString() ?? '—'}</td><td>{d.file?.toLocaleString() ?? '—'}</td></tr>)}</tbody>
            </table></div></>}
        </div>}
        {plan.notes.map(n => <p key={n} className="desk-hint">{n}</p>)}
        {plan.changes.length === 0 ? <p>ยอดรายเดือนของนักศึกษาในไฟล์ตรงกับชีตแล้ว ไม่มีอะไรต้องนำเข้า</p> : <>
          <p>จะเปลี่ยน {plan.changes.length} ช่อง</p>
          <div className="desk-table"><table>
            <thead><tr><th>ชื่อ</th><th>ปี</th><th>เดือน</th><th>ในชีต</th><th>ในไฟล์</th></tr></thead>
            <tbody>{plan.changes.map(c => <tr key={c.year + c.row + ':' + c.column} className={c.decrease ? 'decrease' : ''}>
              <td>{c.name}</td><td>{c.year}</td><td>{c.month}</td><td>{c.old.toLocaleString()}</td><td>{c.new.toLocaleString()}</td></tr>)}</tbody>
          </table></div>
          {decreases > 0 && <label className="desk-check"><input type="checkbox" checked={withDecreases} onChange={e => setWithDecreases(e.target.checked)}/>
            รวม {decreases} ช่องที่ยอดในไฟล์น้อยกว่าในชีตด้วย (ปกติไม่ต้องติ๊ก เพราะอาจเป็นไฟล์เก่ากว่ายอดที่บันทึกในเว็บ)</label>}
          <button className="btn btn--primary" disabled={busy || !toApply} onClick={applyImport}>ยืนยันบันทึก {toApply} ช่องลงชีต</button>
        </>}
        {plan.problems.length > 0 && <details><summary>ข้ามไป {plan.problems.length} รายการ</summary>
          <ul>{plan.problems.map(p => <li key={p}>{p}</li>)}</ul></details>}
      </div>}
    </details>
    <p role="status" className={message.ok ? 'desk-ok' : 'desk-error'}>{message.text}</p>

    <details className="desk-import desk-history" open>
      <summary><History size={16}/> ประวัติการบันทึกล่าสุด</summary>
      <p className="desk-hint">รายการที่บันทึกจากหน้าเว็บและนำเข้า Excel ยกเลิกได้ถ้ายังไม่มีใครแก้ช่องนั้นต่อ ส่วนที่แก้ในชีตโดยตรงจะไม่อยู่ในนี้</p>
      {history === null ? <p className="desk-hint">กำลังโหลด...</p> : history.length === 0 ? <p className="desk-hint">ยังไม่มีรายการ</p> :
        <ul className="history-list">{history.map((e, i) => <li key={e.id || i} className={e.status === 'ยกเลิกแล้ว' ? 'undone' : ''}>
          <div className="history-meta"><strong>{e.channel}</strong><small>{e.time}{e.recorder ? ' · ' + e.recorder : ''}{e.status ? ' · ' + e.status : ''}</small></div>
          <ul>{e.items.slice(0, 4).map((it, j) => <li key={j}>{it.name} — {it.detail}</li>)}
            {e.items.length > 4 && <li>และอีก {e.items.length - 4} รายการ</li>}</ul>
          <div className="history-foot"><span>{e.total > 0 ? '+' : ''}{e.total.toLocaleString()} ฿</span>
            {e.undoable && <button type="button" className="btn btn--quiet" disabled={busy} onClick={() => undo(e)}><Undo2 size={16}/> ยกเลิกรายการนี้</button>}</div>
        </li>)}</ul>}
    </details>
  </section>
}
