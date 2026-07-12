import React from 'react'

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false }
  }

  static getDerivedStateFromError() {
    return { hasError: true }
  }

  componentDidCatch(error, info) {
    console.error('❌ Dashboard crashed:', error, info)
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen flex flex-col items-center justify-center gap-4 p-4 text-center bg-background">
          <p className="text-4xl">⚠️</p>
          <p className="text-muted-foreground">เกิดข้อผิดพลาดในการแสดงผล กรุณารีเฟรชหน้าเว็บ</p>
          <button
            onClick={() => window.location.reload()}
            className="px-4 py-2 rounded-lg bg-primary text-primary-foreground font-semibold"
          >
            รีเฟรช
          </button>
        </div>
      )
    }
    return this.props.children
  }
}

export default ErrorBoundary
