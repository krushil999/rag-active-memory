import { useEffect, useRef, useState } from 'react'
import { Check, Files, SendHorizontal } from 'lucide-react'
import type { DocumentItem } from '../lib/types'

export function Composer({
  disabled,
  onSend,
  documents,
  selectedDocs,
  onSelectedDocsChange,
}: {
  disabled: boolean
  onSend: (text: string) => void
  documents: DocumentItem[]
  selectedDocs: string[]
  onSelectedDocsChange: (ids: string[]) => void
}) {
  const [text, setText] = useState('')
  const [pickerOpen, setPickerOpen] = useState(false)
  const ref = useRef<HTMLTextAreaElement>(null)
  const pickerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = Math.min(el.scrollHeight, 200) + 'px'
  }, [text])

  useEffect(() => {
    if (!pickerOpen) return
    const close = (e: MouseEvent) => {
      if (pickerRef.current && !pickerRef.current.contains(e.target as Node)) setPickerOpen(false)
    }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [pickerOpen])

  const send = () => {
    const t = text.trim()
    if (!t || disabled) return
    onSend(t)
    setText('')
  }

  const indexed = documents.filter((d) => d.status === 'indexed')
  const scopeLabel = selectedDocs.length === 0 ? 'All documents' : `${selectedDocs.length} selected`

  return (
    <div className="rounded-2xl border border-gray-200 bg-white shadow-sm focus-within:border-indigo-300 focus-within:ring-2 focus-within:ring-indigo-100">
      <label htmlFor="composer" className="sr-only">Message</label>
      <textarea
        id="composer"
        ref={ref}
        rows={1}
        value={text}
        maxLength={4000}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault()
            send()
          }
        }}
        placeholder="Ask about your documents…  (Enter to send, Shift+Enter for a new line)"
        className="block w-full resize-none rounded-t-2xl bg-transparent px-4 pt-3 text-sm outline-none placeholder:text-gray-400 focus-visible:outline-none"
      />
      <div className="flex items-center justify-between gap-2 px-3 pb-2.5 pt-1">
        <div className="relative" ref={pickerRef}>
          <button
            type="button"
            onClick={() => setPickerOpen((o) => !o)}
            aria-expanded={pickerOpen}
            aria-haspopup="listbox"
            className="flex items-center gap-1.5 rounded-lg px-2 py-1 text-xs text-gray-600 hover:bg-gray-100"
          >
            <Files className="h-3.5 w-3.5" aria-hidden />
            Search in: <span className="font-medium">{scopeLabel}</span>
          </button>
          {pickerOpen && (
            <div className="absolute bottom-full left-0 z-20 mb-2 w-72 rounded-xl border border-gray-200 bg-white p-2 shadow-lg" role="listbox" aria-multiselectable="true">
              <button
                onClick={() => onSelectedDocsChange([])}
                className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-gray-50"
                role="option"
                aria-selected={selectedDocs.length === 0}
              >
                <span className="flex h-4 w-4 items-center justify-center">{selectedDocs.length === 0 && <Check className="h-4 w-4 text-indigo-600" />}</span>
                All documents
              </button>
              <div className="my-1 border-t border-gray-100" />
              <div className="max-h-56 overflow-y-auto">
                {indexed.length === 0 && <p className="px-2 py-2 text-xs text-gray-500">No indexed documents yet.</p>}
                {indexed.map((d) => {
                  const on = selectedDocs.includes(d.id)
                  return (
                    <button
                      key={d.id}
                      role="option"
                      aria-selected={on}
                      onClick={() => onSelectedDocsChange(on ? selectedDocs.filter((x) => x !== d.id) : [...selectedDocs, d.id])}
                      className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-gray-50"
                    >
                      <span className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border ${on ? 'border-indigo-600 bg-indigo-600 text-white' : 'border-gray-300'}`}>
                        {on && <Check className="h-3 w-3" />}
                      </span>
                      <span className="truncate">{d.filename}</span>
                    </button>
                  )
                })}
              </div>
            </div>
          )}
        </div>
        <button
          onClick={send}
          disabled={disabled || !text.trim()}
          aria-label="Send message"
          className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white hover:bg-indigo-700 disabled:bg-gray-200 disabled:text-gray-400"
        >
          <SendHorizontal className="h-4 w-4" />
        </button>
      </div>
    </div>
  )
}
