import * as React from "react"
import { cn } from "@/lib/utils"

const DialogContext = React.createContext(() => {})

const Dialog = ({ open, onOpenChange, children }) => {
  // Close on Escape — a modal that only closes via its own buttons is a common
  // accessibility/UX gap (keyboard users expect Esc to work everywhere).
  React.useEffect(() => {
    if (!open) return
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') onOpenChange?.(false)
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [open, onOpenChange])

  if (!open) return null
  return (
    <DialogContext.Provider value={onOpenChange}>
      {children}
    </DialogContext.Provider>
  )
}

const DialogContent = ({ className, children, ...props }) => {
  const onOpenChange = React.useContext(DialogContext)
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
      onClick={() => onOpenChange?.(false)}
    >
      <div
        className={cn(
          "relative w-full max-w-md rounded-xl border bg-card p-6 shadow-lg",
          className
        )}
        onClick={(e) => e.stopPropagation()}
        {...props}
      >
        {children}
      </div>
    </div>
  )
}

const DialogHeader = ({ className, ...props }) => (
  <div className={cn("flex flex-col space-y-1.5 text-center sm:text-left", className)} {...props} />
)

const DialogTitle = ({ className, ...props }) => (
  <h3 className={cn("text-lg font-semibold leading-none tracking-tight", className)} {...props} />
)

const DialogDescription = ({ className, ...props }) => (
  <p className={cn("text-sm text-muted-foreground", className)} {...props} />
)

export { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription }
