import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Brain, CheckCircle2, FileText, MessageSquare, MessageSquarePlus } from 'lucide-react'
import { api } from '../lib/api'
import type { DashboardStats } from '../lib/types'
import { relativeTime } from '../lib/format'
import { Button, Card, CardHeader, EmptyState, ErrorBanner, PageHeader, Spinner, StatusBadge } from '../components/ui'
import { ProviderStatusList } from '../components/ProviderStatusList'

function Stat({ label, value, icon, hint }: { label: string; value: number | string; icon: React.ReactNode; hint?: string }) {
  return (
    <Card className="p-5">
      <div className="flex items-center justify-between">
        <p className="text-sm text-gray-500">{label}</p>
        <div className="rounded-lg bg-indigo-50 p-2 text-indigo-600">{icon}</div>
      </div>
      <p className="mt-3 text-3xl font-semibold tracking-tight text-gray-900">{value}</p>
      {hint && <p className="mt-1 text-xs text-gray-500">{hint}</p>}
    </Card>
  )
}

export default function Dashboard() {
  const [stats, setStats] = useState<DashboardStats | null>(null)
  const [error, setError] = useState<string | null>(null)
  const navigate = useNavigate()

  const load = useCallback(() => {
    setError(null)
    api.stats().then(setStats).catch((e) => setError(e.message))
  }, [])
  useEffect(load, [load])

  return (
    <>
      <PageHeader
        title="Dashboard"
        description="An overview of your knowledge base, conversations and memory."
        action={
          <Button variant="primary" icon={<MessageSquarePlus className="h-4 w-4" />} onClick={() => navigate('/chat')}>
            Start a chat
          </Button>
        }
      />
      {error && <ErrorBanner message={error} onRetry={load} />}
      {!stats && !error && <Spinner />}
      {stats && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Uploaded documents" value={stats.total_documents} icon={<FileText className="h-4 w-4" />}
                  hint={stats.failed_documents ? `${stats.failed_documents} failed to index` : undefined} />
            <Stat label="Indexed documents" value={stats.indexed_documents} icon={<CheckCircle2 className="h-4 w-4" />}
                  hint={`${stats.providers.vector_store.total_chunks ?? 0} chunks in ChromaDB`} />
            <Stat label="Conversations" value={stats.conversations} icon={<MessageSquare className="h-4 w-4" />}
                  hint={`${stats.messages} messages`} />
            <Stat label="Saved memories" value={stats.saved_memories ?? 'Unavailable'} icon={<Brain className="h-4 w-4" />}
                  hint={`Provider: ${stats.providers.memory.active}`} />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            <Card className="lg:col-span-1">
              <CardHeader title="Recent conversations" action={<Link to="/chat" className="text-xs font-medium text-indigo-600 hover:underline">Open chat</Link>} />
              {stats.recent_conversations.length === 0 ? (
                <EmptyState icon={<MessageSquare className="h-5 w-5" />} title="No conversations yet">Ask your first question in Chat.</EmptyState>
              ) : (
                <ul className="divide-y divide-gray-100">
                  {stats.recent_conversations.map((c) => (
                    <li key={c.id}>
                      <Link to={`/chat/${c.id}`} className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-gray-50">
                        <span className="truncate text-sm text-gray-800">{c.title}</span>
                        <span className="shrink-0 text-xs text-gray-400">{relativeTime(c.updated_at)}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card className="lg:col-span-1">
              <CardHeader title="Recent uploads" action={<Link to="/documents" className="text-xs font-medium text-indigo-600 hover:underline">Manage</Link>} />
              {stats.recent_documents.length === 0 ? (
                <EmptyState icon={<FileText className="h-5 w-5" />} title="No documents yet">Upload PDF, DOCX, TXT or Markdown files.</EmptyState>
              ) : (
                <ul className="divide-y divide-gray-100">
                  {stats.recent_documents.map((d) => (
                    <li key={d.id} className="flex items-center justify-between gap-3 px-5 py-3">
                      <div className="min-w-0">
                        <p className="truncate text-sm text-gray-800">{d.filename}</p>
                        <p className="text-xs text-gray-400">{d.content_type.toUpperCase()} · {relativeTime(d.uploaded_at)}</p>
                      </div>
                      <StatusBadge status={d.status} />
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card className="lg:col-span-1">
              <CardHeader title="System status" subtitle="Live status reported by the backend" />
              <div className="px-5">
                <ProviderStatusList providers={stats.providers} />
              </div>
            </Card>
          </div>
        </div>
      )}
    </>
  )
}
