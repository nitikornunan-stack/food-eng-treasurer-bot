import React, { useState } from 'react'
import Dashboard from './Dashboard'
import Login from './components/Login'
import ErrorBoundary from './components/ErrorBoundary'
import { getToken, clearToken, apiFetch } from './lib/api'
import { createDemo } from './lib/demo'
import { BookOpen } from 'lucide-react'

export default function App() {
  const [authed, setAuthed] = useState(() => !!getToken())
  const [demo, setDemo] = useState(null)
  const leave = () => { setDemo(null); clearToken(); setAuthed(false) }
  return <>
    <header className="mast"><div><BookOpen size={20}/> บัญชีสาขา</div>
      <a className="btn" href="?view=student#student">หน้าสำหรับนักศึกษา</a>
      <label>โทนสี <select defaultValue="mist" onChange={e => document.documentElement.dataset.palette = e.target.value}>
        <option value="mist">ฟ้าเทาหม่น</option>
        <option value="oat">ครีมอุ่น</option>
        <option value="fern">เขียวหม่น</option>
      </select></label>
      {(authed || demo) && <button className="btn" onClick={leave}>{demo ? 'ออกจากโหมดทดลอง' : 'ออกจากระบบ'}</button>}
    </header>
    {authed || demo ? <ErrorBoundary><Dashboard request={demo || apiFetch} demo={!!demo} onAuthError={leave}/></ErrorBoundary>
      : <Login onSuccess={()=>setAuthed(true)} onDemo={()=>setDemo(()=>createDemo())}/>}
  </>
}
