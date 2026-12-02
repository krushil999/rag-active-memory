import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Check, MessageSquare, MessageSquarePlus, PanelLeft, Pencil, Search, Trash2, X } from 'lucide-react'
import { api } from '../lib/api'
import type { Conversation, DocumentItem } from '../lib/types'
import { relativeTime } from '../lib/format'
import { ChatMessage, type UiMessage } from '../components/ChatMessage'
import { Composer } from '../components/Composer'
import { ConfirmDialog } from '../components/ConfirmDialog'
import { useToast } from '../components/Toast'
import { ErrorBanner, Spinner } from '../components/ui'

const EXAMPLES = [
  'How many requests per hour can anonymous clients make to the forecast API?',
  'When is the next release planned?',
  'Summarize the second document',
  'I prefer answers as short bullet points. What does error NIM-409 mean?',
]

function ConversationList({
  activeId,
  conversations,
  loading,
  query,
  setQuery,
  onNew,
  onRename,
  onDelete,
  onNavigate,
}: {
  activeId?: string
  conversations: Conversation[]
  loading: boolean
  query: string
  setQuery: (q: string) => void
  onNew: () => void
  onRename: (id: string, title: string) => Promise<void>
  onDelete: (c: Conversation) => void
  onNavigate: () => void
}) {
  const [editing, setEditing] = useState<string | null>(null)
  const [title, setTitle] = useState('')

  const save = async (id: string) => {
    if (title.trim()) await onRename(id, title.trim())
    setEditing(null)
  }

  return (
    <div className="flex h-full flex-col">
      <div className="space-y-2 p-3">
        <button
          onClick={onNew}
          className="flex w-full items-center justify-center gap-2 rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white hover:bg-indigo-700"
        >
          <MessageSquarePlus className="h-4 w-4" aria-hidden /> New conversation
        </button>
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-gray-400" aria-hidden />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search conversations"
            aria-label="Search conversations"
            className="w-full rounded-lg border border-gray-200 bg-white py-2 pl-8 pr-3 text-sm outline-none focus:border-indigo-300 focus:ring-2 focus:ring-indigo-100"
          />
        </div>
      </div>
      <nav aria-label="Conversations" className="flex-1 overflow-y-auto px-2 pb-3">
        {loading && <Spinner label="Loading conversations…" />}
        {!loading && conversations.length === 0 && (
          <p className="px-3 py-6 text-center text-xs text-gray-500">{query ? 'No matching conversations.' : 'No conversations yet.'}</p>
        )}
        <ul className="space-y-0.5">
          {conversations.map((c) => (
            <li key={c.id} className="group relative">
              {editing === c.id ? (
                <form
                  className="flex items-center gap-1 px-1 py-1"
                  onSubmit={(e) => {
                    e.preventDefault()
                    save(c.id)
                  }}
                >
                  <input
                    autoFocus
                    value={title}
                    maxLength={200}
                    onChange={(e) => setTitle(e.target.value)}
                    onKeyDown={(e) => e.key === 'Escape' && setEditing(null)}
                    aria-label="Conversation title"
                    className="min-w-0 flex-1 rounded border border-indigo-300 px-2 py-1 text-sm outline-none"
                  />
                  <button type="submit" aria-label="Save title" className="rounded p-1 text-emerald-600 hover:bg-gray-100"><Check className="h-4 w-4" /></button>
                  <button type="button" onClick={() => setEditing(null)} aria-label="Cancel rename" className="rounded p-1 text-gray-500 hover:bg-gray-100"><X className="h-4 w-4" /></button>
                </form>
              ) : (
                <>
                  <Link
                    to={`/chat/${c.id}`}
                    onClick={onNavigate}
                    aria-current={c.id === activeId ? 'page' : undefined}
                    className={`block rounded-lg px-3 py-2 pr-16 ${c.id === activeId ? 'bg-indigo-50 text-indigo-800' : 'text-gray-700 hover:bg-gray-100'}`}
                  >
                    <p className="truncate text-sm font-medium">{c.title}</p>
                    <p className="truncate text-xs text-gray-400">{relativeTime(c.updated_at)} · {c.message_count} messages</p>
                  </Link>
                  <div className="absolute right-1.5 top-1/2 flex -translate-y-1/2 gap-0.5 opacity-100 transition-opacity md:opacity-0 md:group-focus-within:opacity-100 md:group-hover:opacity-100">
                    <button onClick={() => { setEditing(c.id); setTitle(c.title) }} aria-label={`Rename ${c.title}`} className="rounded p-1 text-gray-400 hover:bg-white hover:text-gray-700">
                      <Pencil className="h-3.5 w-3.5" />
                    </button>
                    <button onClick={() => onDelete(c)} aria-label={`Delete ${c.title}`} className="rounded p-1 text-gray-400 hover:bg-white hover:text-red-600">
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </>
              )}
            </li>
          ))}
        </ul>
      </nav>
    </div>
  )
}

export default function Chat() {
  const { conversationId } = useParams()
  const navigate = useNavigate()
  const toast = useToast()
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [convLoading, setConvLoading] = useState(true)
  const [query, setQuery] = useState('')
  const [messages, setMessages] = useState<UiMessage[]>([])
  const [loadingMessages, setLoadingMessages] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  const [documents, setDocuments] = useState<DocumentItem[]>([])
  const [selectedDocs, setSelectedDocs] = useState<string[]>([])
  const [toDelete, setToDelete] = useState<Conversation | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const skipLoadFor = useRef<string | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)

  const loadConversations = useCallback(async (q = query) => {
    try {
      const page = await api.listConversations(q || undefined)
      setConversations(page.items)
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setConvLoading(false)
    }
  }, [query, toast])

  useEffect(() => {
    const t = setTimeout(() => loadConversations(query), 250)
    return () => clearTimeout(t)
  }, [query]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    api.listDocuments({ status: 'indexed', page_size: 100 }).then((p) => setDocuments(p.items)).catch(() => {})
  }, [])

  const loadMessages = useCallback(async (id: string) => {
    setLoadingMessages(true)
    setLoadError(null)
    try {
      const conv = await api.getConversation(id)
      setMessages(conv.messages.map((m) => ({ id: m.id, role: m.role, content: m.content, details: m.details })))
    } catch (e) {
      setLoadError((e as Error).message)
      setMessages([])
    } finally {
      setLoadingMessages(false)
    }
  }, [])

  useEffect(() => {
    if (!conversationId) {
      setMessages([])
      setLoadError(null)
      return
    }
    if (skipLoadFor.current === conversationId) {
      skipLoadFor.current = null
      return
    }
    loadMessages(conversationId)
  }, [conversationId, loadMessages])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages])

  /** mode: 'new' sends a new question, 'regenerate' re-answers the saved last question,
   *  'resend' repeats a question whose request failed (the server saved nothing for it). */
  const ask = async (text: string, mode: 'new' | 'regenerate' | 'resend' = 'new') => {
    const regenerate = mode === 'regenerate'
    setSending(true)
    const pendingId = 'pending-' + Date.now()
    setMessages((prev) => {
      let base = prev.filter((m) => !m.error)
      if (regenerate && base.length && base[base.length - 1].role === 'assistant') base = base.slice(0, -1)
      if (mode === 'resend' && base.length && base[base.length - 1].role === 'user') base = base.slice(0, -1)
      const userMsg: UiMessage[] = regenerate ? [] : [{ id: 'local-' + Date.now(), role: 'user', content: text }]
      return [...base, ...userMsg, { id: pendingId, role: 'assistant', content: '', pending: true }]
    })
    try {
      const r = await api.chat({
        message: text,
        conversation_id: conversationId,
        document_ids: selectedDocs.length ? selectedDocs : undefined,
        regenerate,
      })
      const { answer, ...details } = r
      setMessages((prev) => prev.map((m) => (m.id === pendingId ? { id: r.message_id, role: 'assistant', content: answer, details } : m)))
      if (!conversationId) {
        skipLoadFor.current = r.conversation_id
        navigate(`/chat/${r.conversation_id}`, { replace: true })
      }
      loadConversations()
    } catch (e) {
      setMessages((prev) => prev.map((m) => (m.id === pendingId ? { ...m, pending: false, error: (e as Error).message } : m)))
    } finally {
      setSending(false)
    }
  }

  const lastUser = [...messages].reverse().find((m) => m.role === 'user')
  const retry = () => {
    if (!lastUser) return
    const last = messages[messages.length - 1]
    // A failed request is rolled back on the server, so it is resent; a saved answer is regenerated.
    return ask(lastUser.content, last?.error ? 'resend' : 'regenerate')
  }

  const confirmDelete = async () => {
    if (!toDelete) return
    setDeleting(true)
    try {
      await api.deleteConversation(toDelete.id)
      toast.success('Conversation deleted')
      if (toDelete.id === conversationId) navigate('/chat')
      setConversations((cs) => cs.filter((c) => c.id !== toDelete.id))
      setToDelete(null)
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setDeleting(false)
    }
  }

  const list = (
    <ConversationList
      activeId={conversationId}
      conversations={conversations}
      loading={convLoading}
      query={query}
      setQuery={setQuery}
      onNew={() => {
        navigate('/chat')
        setSidebarOpen(false)
      }}
      onRename={async (id, title) => {
        try {
          await api.renameConversation(id, title)
          setConversations((cs) => cs.map((c) => (c.id === id ? { ...c, title } : c)))
        } catch (e) {
          toast.error((e as Error).message)
        }
      }}
      onDelete={setToDelete}
      onNavigate={() => setSidebarOpen(false)}
    />
  )

  return (
    <div className="flex h-full">
      <aside className="hidden w-72 shrink-0 border-r border-gray-200 bg-gray-50/60 lg:block">{list}</aside>
      {sidebarOpen && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Conversations">
          <div className="absolute inset-0 bg-gray-900/30" onClick={() => setSidebarOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-80 max-w-[85%] bg-white shadow-xl">{list}</div>
        </div>
      )}

      <section className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center gap-2 border-b border-gray-200 bg-white px-4 py-2.5 lg:hidden">
          <button onClick={() => setSidebarOpen(true)} className="flex items-center gap-2 rounded-lg px-2 py-1 text-sm text-gray-600 hover:bg-gray-100">
            <PanelLeft className="h-4 w-4" aria-hidden /> Conversations
          </button>
        </div>

        <div className="flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl space-y-6 px-4 py-6">
            {loadError && <ErrorBanner message={loadError} onRetry={() => conversationId && loadMessages(conversationId)} />}
            {loadingMessages && <Spinner label="Loading messages…" />}
            {!loadingMessages && !loadError && messages.length === 0 && (
              <div className="py-10 text-center">
                <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600">
                  <MessageSquare className="h-6 w-6" aria-hidden />
                </div>
                <h1 className="text-lg font-semibold text-gray-900">Ask about your documents</h1>
                <p className="mx-auto mt-1 max-w-md text-sm text-gray-500">
                  Answers are grounded in your uploaded files with citations. Vague questions are rewritten, and I'll ask
                  you to clarify when the evidence isn't clear.
                </p>
                {documents.length === 0 && (
                  <p className="mt-3 text-sm">
                    <Link to="/documents" className="font-medium text-indigo-600 hover:underline">Upload a document</Link> to get started.
                  </p>
                )}
                <div className="mx-auto mt-6 grid max-w-xl gap-2 sm:grid-cols-2">
                  {EXAMPLES.map((ex) => (
                    <button
                      key={ex}
                      disabled={sending}
                      onClick={() => ask(ex)}
                      className="rounded-xl border border-gray-200 bg-white px-3 py-2.5 text-left text-sm text-gray-700 hover:border-indigo-200 hover:bg-indigo-50/40"
                    >
                      {ex}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m, i) => (
              <ChatMessage
                key={m.id}
                m={m}
                canRetry={i === messages.length - 1 && m.role === 'assistant' && !sending && !!lastUser}
                onRetry={retry}
              />
            ))}
            <div ref={bottomRef} />
          </div>
        </div>

        <div className="border-t border-gray-200 bg-gray-50 px-4 py-3">
          <div className="mx-auto max-w-3xl">
            <Composer disabled={sending} onSend={(t) => ask(t)} documents={documents} selectedDocs={selectedDocs} onSelectedDocsChange={setSelectedDocs} />
            <p className="mt-1.5 text-center text-[11px] text-gray-400">
              Answers can still be wrong. Check the cited sources for anything important.
            </p>
          </div>
        </div>
      </section>

      <ConfirmDialog open={!!toDelete} title="Delete this conversation?" loading={deleting} onConfirm={confirmDelete} onCancel={() => setToDelete(null)}>
        “{toDelete?.title}” and all of its messages will be permanently deleted. Saved memories are not affected.
      </ConfirmDialog>
    </div>
  )
}
