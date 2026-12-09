import StudentPortal from './components/StudentPortal'
import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import './style-kit/fonts.css'
import './style-kit/themes.css'
import './style-kit/point-motion.css'
import './index.css'
import './ledger.css'
import './style-kit/point-motion.js'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    {import.meta.env.VITE_STAGING === '1' && <p className="demo-note">ระบบทดลอง · ใช้เฉพาะชื่อ ยอด และสลิปจำลอง</p>}
    {(location.hash === '#student' || location.pathname.endsWith('/student.html')) ? <StudentPortal/> : <App/>}
  </React.StrictMode>,
)
