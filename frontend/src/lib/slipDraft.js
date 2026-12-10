function fullName(value) {
  return String(value || '').normalize('NFC').trim().replace(/^(?:นางสาว|นาย|น\.ส\.|ด\.ช\.|ด\.ญ\.)\s*/, '').replace(/\s+/g, ' ').trim()
}

export function slipDraft(slip, students) {
  const name = fullName(slip.payer)
  const matches = students.filter(s=>fullName(s.name) === name)
  const pending = matches.filter(s=>s.status === 'pending')
  const counts = new Set(matches.map(s=>s.year))
  const student = name.includes(' ') && counts.size === matches.length && pending.length === 1 ? pending[0] : null
  return {
    id: student ? String(student.id) : '',
    column: String(student?.due_columns?.[0] || ''),
    reference: slip.reference || '',
    amount: slip.amount,
  }
}
