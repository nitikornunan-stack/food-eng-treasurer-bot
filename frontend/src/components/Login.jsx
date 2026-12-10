import React, { useState } from 'react'
import { WalletCards } from 'lucide-react'
import { login } from '@/lib/api'

export default function Login({ onSuccess, onDemo }) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      await login(password)
      onSuccess()
    } catch (err) {
      setError(err instanceof TypeError ? 'ติดต่อเซิร์ฟเวอร์ไม่ได้ กรุณาลองอีกครั้ง' : err.message)
    } finally { setBusy(false) }
  }
  return <main className="entry rise">
    <section className="intro">
      <WalletCards size={42} strokeWidth={1.4} aria-hidden="true"/>
      <h1>กองกลางสาขา<br/>วิศวกรรมอาหาร</h1>
      <p>ติดตามเงินคงเหลือ บันทึกรายจ่าย และตรวจยอดชำระของนักศึกษาแต่ละชั้นปี</p>
      <button className="btn" onClick={onDemo}>ทดลองใช้ด้วยข้อมูลตัวอย่าง <span aria-hidden="true">→</span></button>
    </section>
    <form className="sign-in" onSubmit={submit}>
      <h2>เข้าสู่ระบบเหรัญญิก</h2>
      <label htmlFor="password">รหัสผ่าน</label>
      <input id="password" autoComplete="current-password" type="password" required value={password} onChange={e=>setPassword(e.target.value)}/>
      {error && <p role="alert">{error}</p>}
      <button className="btn btn--primary" disabled={busy}>{busy ? 'กำลังเข้าสู่ระบบ…' : 'เข้าสู่ระบบ'}</button>
    </form>
  </main>
}
