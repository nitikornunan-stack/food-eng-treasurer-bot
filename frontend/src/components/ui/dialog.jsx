import * as React from "react"
import { cn } from "@/lib/utils"

const DialogContext = React.createContext(null)

const Dialog = ({ open, onOpenChange, children }) => (
  <DialogContext.Provider value={{ open, onOpenChange }}>{children}</DialogContext.Provider>
)

const DialogContent = ({ className, children, ...props }) => {
  const { open, onOpenChange } = React.useContext(DialogContext)
  const dialog = React.useRef(null)

  React.useEffect(() => {
    if (open && !dialog.current.open) dialog.current.showModal()
    if (!open && dialog.current.open) dialog.current.close()
  }, [open])

  return (
    <dialog
      ref={dialog}
      className={cn("ledger-dialog w-full overflow-y-auto rounded-xl border bg-card p-6 text-foreground shadow-lg", className)}
      onCancel={event => { event.preventDefault(); onOpenChange(false) }}
      {...props}
    >
      {open && children}
    </dialog>
  )
}

const DialogHeader = ({ className, ...props }) => (
  <div className={cn("mb-4 flex flex-col gap-2", className)} {...props} />
)

const DialogTitle = ({ className, ...props }) => (
  <h3 className={cn("text-lg font-semibold leading-normal tracking-tight", className)} {...props} />
)

export { Dialog, DialogContent, DialogHeader, DialogTitle }
