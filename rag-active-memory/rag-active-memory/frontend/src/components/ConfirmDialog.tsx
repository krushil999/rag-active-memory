import { useEffect, useRef, type ReactNode } from 'react'
import { AlertTriangle } from 'lucide-react'
import { Button } from './ui'

export function ConfirmDialog({
  open,
  title,
  children,
  confirmLabel = 'Delete',
  danger = true,
  loading,
  onConfirm,
  onCancel,
}: {
  open: boolean
  title: string
  children?: ReactNode
  confirmLabel?: string
  danger?: boolean
  loading?: boolean
  onConfirm: () => void
  onCancel: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal()
    if (!open && d.open) d.close()
  }, [open])

  return (
    <dialog
      ref={ref}
      onCancel={(e) => {
        e.preventDefault()
        onCancel()
      }}
      className="m-auto w-[min(28rem,calc(100%-2rem))] rounded-xl border border-gray-200 p-0 shadow-xl backdrop:bg-gray-900/30"
      aria-labelledby="confirm-title"
    >
      <div className="flex gap-4 p-6">
        {danger && (
          <div className="h-fit rounded-full bg-red-50 p-2 text-red-600">
            <AlertTriangle className="h-5 w-5" aria-hidden />
          </div>
        )}
        <div className="flex-1">
          <h2 id="confirm-title" className="text-base font-semibold text-gray-900">{title}</h2>
          {children && <div className="mt-2 text-sm text-gray-600">{children}</div>}
        </div>
      </div>
      <div className="flex justify-end gap-2 border-t border-gray-100 bg-gray-50 px-6 py-3">
        <Button onClick={onCancel}>Cancel</Button>
        <Button variant={danger ? 'danger' : 'primary'} loading={loading} onClick={onConfirm} autoFocus>
          {confirmLabel}
        </Button>
      </div>
    </dialog>
  )
}
