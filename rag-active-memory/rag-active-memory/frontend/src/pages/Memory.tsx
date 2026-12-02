import { useCallback, useEffect, useState } from 'react'
import { Brain, Check, Pencil, Plus, Search, Trash2, X } from 'lucide-react'
import { api } from '../lib/api'
import type { MemoryCategory, MemoryItem, ProviderStatus } from '../lib/types'
import { CATEGORY_LABELS, formatDate } from '../lib/format'
import { ConfirmDialog } from '../components/ConfirmDialog'
import { useToast } from '../components/Toast'
import { Badge, Button, Card, EmptyState, ErrorBanner, PageHeader, Spinner } from '../components/ui'

const CATEGORIES = Object.keys(CATEGORY_LABELS) as MemoryCategory[]
const field = 'rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm outline-none focus:border-indigo-300 focus:ring-2 focus:ring-indigo-100'

function MemoryCard({ m, onSave, onDelete }: { m: MemoryItem; onSave: (patch: { content: string; category: MemoryCategory }) => Promise<boolean>; onDelete: () => void }) {
  const [editing, setEditing] = useState(false)
  const [content, setContent] = useState(m.content)
  const [category, setCategory] = useState<MemoryCategory>(m.category)
  const [saving, setSaving] = useState(false)

  if (editing) {
    return (
      <Card className="p-4">
        <label className="sr-only" htmlFor={`mem-${m.id}`}>Memory text</label>
        <textarea id={`mem-${m.id}`} value={content} maxLength={1000} onChange={(e) => setContent(e.target.value)} rows={3} className={`${field} w-full`} />
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
          <select value={category} onChange={(e) => setCategory(e.target.value as MemoryCategory)} aria-label="Category" className={field}>
            {CATEGORIES.map((c) => <option key={c} value={c}>{CATEGORY_LABELS[c]}</option>)}
          </select>
          <div className="flex gap-2">
            <Button size="sm" icon={<X className="h-3.5 w-3.5" />} onClick={() => { setEditing(false); setContent(m.content); setCategory(m.category) }}>Cancel</Button>
            <Button size="sm" variant="primary" loading={saving} disabled={!content.trim()} icon={<Check className="h-3.5 w-3.5" />}
                    onClick={async () => { setSaving(true); if (await onSave({ content: content.trim(), category })) setEditing(false); setSaving(false) }}>
              Save
            </Button>
          </div>
        </div>
      </Card>
    )
  }
  return (
    <Card className="group p-4">
      <div className="flex items-start gap-3">
        <p className="flex-1 text-sm text-gray-800">{m.content}</p>
        <div className="flex gap-0.5">
          <button onClick={() => setEditing(true)} aria-label="Edit memory" className="rounded p-1.5 text-gray-400 hover:bg-gray-100 hover:text-gray-700"><Pencil className="h-4 w-4" /></button>
          <button onClick={onDelete} aria-label="Delete memory" className="rounded p-1.5 text-gray-400 hover:bg-red-50 hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-gray-500">
        <Badge tone="blue">{CATEGORY_LABELS[m.category] ?? m.category}</Badge>
        <Badge tone={m.source === 'auto' ? 'violet' : 'gray'}>{m.source === 'auto' ? 'Learned from chat' : 'Added manually'}</Badge>
        <span>Created {formatDate(m.created_at)}</span>
        {m.updated_at && m.created_at && Math.abs(Date.parse(m.updated_at) - Date.parse(m.created_at)) > 2000 && <span>· Updated {formatDate(m.updated_at)}</span>}
      </div>
    </Card>
  )
}

export default function Memory() {
  const toast = useToast()
  const [items, setItems] = useState<MemoryItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [q, setQ] = useState('')
  const [category, setCategory] = useState('')
  const [newContent, setNewContent] = useState('')
  const [newCategory, setNewCategory] = useState<MemoryCategory>('user_preference')
  const [adding, setAdding] = useState(false)
  const [status, setStatus] = useState<ProviderStatus['memory'] | null>(null)
  const [memoryEnabled, setMemoryEnabled] = useState<boolean | null>(null)
  const [toDelete, setToDelete] = useState<MemoryItem | null>(null)
  const [clearOpen, setClearOpen] = useState(false)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      const res = await api.listMemories({ q: q || undefined, category: category || undefined })
      setItems(res.items)
      setTotal(res.total)
      setError(null)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setLoading(false)
    }
  }, [q, category])

  useEffect(() => {
    const t = setTimeout(load, 250)
    return () => clearTimeout(t)
  }, [load])

  useEffect(() => {
    api.stats().then((s) => setStatus(s.providers.memory)).catch(() => {})
    api.getSettings().then((s) => setMemoryEnabled(s.runtime.enable_memory)).catch(() => {})
  }, [])

  const add = async () => {
    if (!newContent.trim()) return
    setAdding(true)
    try {
      await api.createMemory(newContent.trim(), newCategory)
      setNewContent('')
      toast.success('Memory saved')
      load()
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setAdding(false)
    }
  }

  return (
    <>
      <PageHeader
        title="Memory"
        description="Long-term facts and preferences the assistant can use across sessions. You decide what is kept."
        action={<Button variant="danger" disabled={total === 0} onClick={() => setClearOpen(true)} icon={<Trash2 className="h-4 w-4" />}>Clear all</Button>}
      />

      <div className="mb-6 grid gap-4 lg:grid-cols-3">
        <Card className="p-5 lg:col-span-2">
          <h2 className="mb-3 text-sm font-semibold text-gray-900">Add a memory</h2>
          <label htmlFor="new-memory" className="sr-only">Memory text</label>
          <textarea id="new-memory" value={newContent} maxLength={1000} onChange={(e) => setNewContent(e.target.value)} rows={2}
                    placeholder="e.g. The user prefers answers with Python examples" className={`${field} w-full`} />
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
            <select value={newCategory} onChange={(e) => setNewCategory(e.target.value as MemoryCategory)} aria-label="New memory category" className={field}>
              {CATEGORIES.map((c) => <option key={c} value={c}>{CATEGORY_LABELS[c]}</option>)}
            </select>
            <Button variant="primary" loading={adding} disabled={!newContent.trim()} onClick={add} icon={<Plus className="h-4 w-4" />}>Save memory</Button>
          </div>
          <p className="mt-2 text-xs text-gray-500">Passwords, API keys, tokens and similar secrets are refused automatically.</p>
        </Card>
        <Card className="p-5">
          <h2 className="mb-3 text-sm font-semibold text-gray-900">Memory provider</h2>
          {status ? (
            <div className="space-y-2 text-sm">
              <div className="flex items-center gap-2">
                <span className={`h-2 w-2 rounded-full ${status.requested === status.active ? 'bg-emerald-500' : 'bg-amber-500'}`} aria-hidden />
                <span className="font-medium capitalize">{status.active === 'mem0' ? 'Mem0 Platform' : 'Local (SQLite)'}</span>
              </div>
              <p className="text-xs text-gray-600">{status.detail}</p>
              {memoryEnabled === false && <p className="rounded-md bg-amber-50 px-2 py-1.5 text-xs text-amber-800">Memory is turned off in Settings, so memories are not used or learned in chat.</p>}
            </div>
          ) : <Spinner />}
        </Card>
      </div>

      <div className="mb-4 flex flex-wrap gap-2">
        <div className="relative min-w-[12rem] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-gray-400" aria-hidden />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search memories" aria-label="Search memories" className={`${field} w-full pl-8`} />
        </div>
        <select value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Filter by category" className={field}>
          <option value="">All categories</option>
          {CATEGORIES.map((c) => <option key={c} value={c}>{CATEGORY_LABELS[c]}</option>)}
        </select>
      </div>

      {error && <ErrorBanner message={error} onRetry={load} />}
      {loading ? <Spinner /> : items.length === 0 ? (
        <Card>
          <EmptyState icon={<Brain className="h-5 w-5" />} title={q || category ? 'No matching memories' : 'No memories yet'}>
            {q || category ? 'Try another search.' : 'Add one above, or tell the assistant something like “I prefer short answers” in chat.'}
          </EmptyState>
        </Card>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {items.map((m) => (
            <MemoryCard
              key={m.id}
              m={m}
              onDelete={() => setToDelete(m)}
              onSave={async (patch) => {
                try {
                  const updated = await api.updateMemory(m.id, patch)
                  setItems((xs) => xs.map((x) => (x.id === m.id ? { ...x, ...updated } : x)))
                  toast.success('Memory updated')
                  return true
                } catch (e) {
                  toast.error((e as Error).message)
                  return false
                }
              }}
            />
          ))}
        </div>
      )}

      <ConfirmDialog open={!!toDelete} title="Delete this memory?" loading={busy} onCancel={() => setToDelete(null)}
        onConfirm={async () => {
          if (!toDelete) return
          setBusy(true)
          try { await api.deleteMemory(toDelete.id); toast.success('Memory deleted'); setToDelete(null); load() }
          catch (e) { toast.error((e as Error).message) }
          finally { setBusy(false) }
        }}>
        “{toDelete?.content}”
      </ConfirmDialog>
      <ConfirmDialog open={clearOpen} title={`Delete all ${total} memories?`} confirmLabel="Delete everything" loading={busy} onCancel={() => setClearOpen(false)}
        onConfirm={async () => {
          setBusy(true)
          try { const r = await api.clearMemories(); toast.success(`Deleted ${r.deleted} memories`); setClearOpen(false); load() }
          catch (e) { toast.error((e as Error).message) }
          finally { setBusy(false) }
        }}>
        This permanently removes every saved memory for your profile. It cannot be undone.
      </ConfirmDialog>
    </>
  )
}
