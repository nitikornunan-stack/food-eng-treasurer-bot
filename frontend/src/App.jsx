import React, { useState } from 'react'
import Dashboard from './Dashboard'
import Login from './components/Login'
import ErrorBoundary from './components/ErrorBoundary'
import { getToken, clearToken } from './lib/api'

function App() {
  const [authed, setAuthed] = useState(() => !!getToken())

  const handleAuthError = () => {
    clearToken()
    setAuthed(false)
  }

  if (!authed) {
    return <Login onSuccess={() => setAuthed(true)} />
  }

  return (
    <div className="App">
      <ErrorBoundary>
        <Dashboard onAuthError={handleAuthError} />
      </ErrorBoundary>
    </div>
  )
}

export default App
