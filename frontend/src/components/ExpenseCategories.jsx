import React, { useState } from 'react'
import { AuthError } from '../lib/api'

const CUSTOM = '__custom__'

// Preset categories plus "type your own" for anything that doesn't fit.
export function CategoryPicker({ categories, value, onChange, id, disabled, required }) {
  const known = categories.includes(value)
  const [custom, setCustom] = useState(!!value && !known)
  return <div className="category-picker">
    <select id={id} disabled={disabled} required={required && !custom} value={custom ? CUSTOM : (known ? value : '')}
      onChange={e => {
        if (e.target.value === CUSTOM) { setCustom(true); onChange('') }
        else { setCustom(false); onChange(e.target.value) }
      }}>
      <option value="" disabled>เลือกหมวด</option>
      {categories.map(c => <option key={c} value={c}>{c}</option>)}
      <option value={CUSTOM}>ไม่มีในรายการ (ระบุเอง)</option>
    </select>
    {custom && <input aria-label="ชื่อหมวดที่ระบุเอง" required={required} maxLength={60} disabled={disabled}
      placeholder="พิมพ์ชื่อหมวด" value={value} onChange={e => onChange(e.target.value)} autoFocus/>}
  </div>
}

function ExpenseRow({ item, categories, request, onAuthError, onSaved }) {
  const [category, setCategory] = useState(item.category)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const changed = category.trim() && category.trim() !== item.category
  async function save() {
    setBusy(true); setError('')
    try {
      const response = await request('/api/expenses/category', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ row: item.row, description: item.description, category: category.trim() }),
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'บันทึกหมวดไม่สำเร็จ')
      onSaved?.()
    } catch (e) {
      if (e instanceof AuthError) onAuthError?.()
      else setError(e.message)
    } finally { setBusy(false) }
  }
  return <li>
    <div className="expense-item"><span>{item.description || '(ไม่มีรายละเอียด)'}</span><small>{item.date ? item.date + ' · ' : ''}{item.amount.toLocaleString()} ฿</small></div>
    {item.row && <div className="expense-recat">
      <CategoryPicker categories={categories} value={category} onChange={setCategory} disabled={busy}/>
      {changed && <button type="button" className="btn" disabled={busy} onClick={save}>{busy ? 'กำลังบันทึก…' : 'ย้ายหมวด'}</button>}
    </div>}
    {error && <p className="desk-error">{error}</p>}
  </li>
}

export default function ExpenseCategories({ data, request, onAuthError, onSaved }) {
  const categories = data.expense_categories?.length ? data.expense_categories : [...new Set(data.expenses.map(e => e.category))]
  const total = data.total_expense_summary
  if (!data.expense_chart_data.length) return <p>ยังไม่มีข้อมูลรายจ่าย</p>
  return <>
    <ul className="expense-shares">{data.expense_chart_data.map(({ name, value }) => {
      const share = total > 0 ? value / total * 100 : null
      const items = data.expenses.filter(e => e.amount > 0 && e.category === name)
      return <li key={name}><details>
        <summary><strong>{name}</strong> · {share === null ? '—' : share.toLocaleString('th-TH', { maximumFractionDigits: 1 }) + '%'}
          <span className="share-sub">{items.length} รายการ · {value.toLocaleString()} บาท</span></summary>
        <ul className="expense-items">{items.map(item => <ExpenseRow key={(item.row || '') + item.description} item={item}
          categories={categories} request={request} onAuthError={onAuthError} onSaved={onSaved}/>)}</ul>
      </details>
      {share !== null && <progress aria-label={name} max="100" value={share}/>}</li>
    })}</ul>
    <p className="text-xs text-muted-foreground mt-3">กดที่หมวดเพื่อดูรายการ และย้ายรายการไปหมวดอื่นได้ หมวดที่ไม่มีในรายการให้เลือก "ระบุเอง"</p>
  </>
}
