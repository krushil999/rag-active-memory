import { useEffect, useState } from 'react'
import { AlertCircle, Bot, Check, Copy, Loader2, RotateCcw, User } from 'lucide-react'
import type { ChatResponse } from '../lib/types'
import { Markdown } from './Markdown'
import { AnswerDetails } from './AnswerDetails'

export interface UiMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  details?: Partial<ChatResponse> | null
  pending?: boolean
  error?: string
}

const STEPS = ['Reading conversation and memory…', 'Rewriting your question…', 'Searching your documents…', 'Checking the evidence…', 'Writing a grounded answer…']

function PendingSteps() {
  const [i, setI] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setI((x) => Math.min(x + 1, STEPS.length - 1)), 1800)
    return () => clearInterval(t)
  }, [])
  return (
    <div role="status" className="flex items-center gap-2 text-sm text-gray-500">
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
      {STEPS[i]}
    </div>
  )
}

export function ChatMessage({ m, canRetry, onRetry }: { m: UiMessage; canRetry: boolean; onRetry: () => void }) {
  const [copied, setCopied] = useState(false)
  const isUser = m.role === 'user'

  if (isUser) {
    return (
      <div className="flex justify-end gap-3">
        <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-tr-sm bg-indigo-600 px-4 py-2.5 text-sm text-white">
          {m.content}
        </div>
        <div className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gray-200 text-gray-600 sm:flex">
          <User className="h-4 w-4" aria-hidden />
        </div>
      </div>
    )
  }

  return (
    <div className="flex gap-3">
      <div className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-full bg-indigo-50 text-indigo-600 sm:flex">
        <Bot className="h-4 w-4" aria-hidden />
      </div>
      <div className="min-w-0 flex-1">
        <div className="rounded-2xl rounded-tl-sm border border-gray-200 bg-white px-4 py-3 shadow-sm">
          {m.pending ? (
            <PendingSteps />
          ) : m.error ? (
            <div role="alert" className="flex items-start gap-2 text-sm text-red-700">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
              <span>{m.error}</span>
            </div>
          ) : (
            <>
              <Markdown text={m.content} />
              {m.details && <AnswerDetails d={m.details} />}
            </>
          )}
        </div>
        {!m.pending && (
          <div className="mt-1 flex gap-1 pl-1">
            {!m.error && (
              <button
                onClick={() => {
                  navigator.clipboard.writeText(m.content)
                  setCopied(true)
                  setTimeout(() => setCopied(false), 1500)
                }}
                className="flex items-center gap-1 rounded px-1.5 py-1 text-xs text-gray-500 hover:bg-gray-100 hover:text-gray-700"
                aria-label="Copy answer"
              >
                {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? 'Copied' : 'Copy'}
              </button>
            )}
            {canRetry && (
              <button
                onClick={onRetry}
                className="flex items-center gap-1 rounded px-1.5 py-1 text-xs text-gray-500 hover:bg-gray-100 hover:text-gray-700"
                aria-label="Retry answer"
              >
                <RotateCcw className="h-3.5 w-3.5" /> Retry
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
