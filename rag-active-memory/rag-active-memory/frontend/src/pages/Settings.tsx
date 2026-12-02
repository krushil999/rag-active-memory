import { useEffect, useState } from 'react'
import { Info, Save } from 'lucide-react'
import { api } from '../lib/api'
import type { DashboardStats, RuntimeSettings, SettingsView } from '../lib/types'
import { ProviderStatusList } from '../components/ProviderStatusList'
import { useToast } from '../components/Toast'
import { Button, Card, CardHeader, ErrorBanner, PageHeader, Spinner } from '../components/ui'

const field = 'w-full rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm outline-none focus:border-indigo-300 focus:ring-2 focus:ring-indigo-100'

type NumKey = 'retrieval_top_k' | 'similarity_threshold' | 'confidence_threshold' | 'max_retrieval_retries' | 'chunk_size' | 'chunk_overlap'
const NUMBER_FIELDS: { key: NumKey; label: string; min: number; max: number; step: number; help: string }[] = [
  { key: 'retrieval_top_k', label: 'Retrieval top-k', min: 1, max: 20, step: 1, help: 'How many chunks are retrieved per search.' },
  { key: 'similarity_threshold', label: 'Similarity threshold', min: 0, max: 1, step: 0.01, help: 'Minimum cosine similarity for a chunk to count as relevant.' },
  { key: 'confidence_threshold', label: 'Confidence threshold', min: 0, max: 100, step: 1, help: 'Heuristic score that separates medium from low confidence.' },
  { key: 'max_retrieval_retries', label: 'Maximum retrieval retries', min: 0, max: 3, step: 1, help: 'Extra searches with a rephrased query when results are weak.' },
  { key: 'chunk_size', label: 'Chunk size (characters)', min: 200, max: 4000, step: 50, help: 'Applies to documents indexed after saving.' },
  { key: 'chunk_overlap', label: 'Chunk overlap (characters)', min: 0, max: 1000, step: 10, help: 'Must be at most half of the chunk size.' },
]
const TOGGLES: { key: 'enable_query_rewriting' | 'enable_memory' | 'enable_metadata_filters'; label: string; help: string }[] = [
  { key: 'enable_query_rewriting', label: 'Query rewriting', help: 'Rewrite vague questions into explicit search queries using context.' },
  { key: 'enable_memory', label: 'Long-term memory', help: 'Use saved memories in answers and learn new preferences from chat.' },
  { key: 'enable_metadata_filters', label: 'Metadata filters', help: 'Let the rewriter narrow searches by document type, page or upload date.' },
]

function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} onClick={() => onChange(!checked)}
            className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors ${checked ? 'bg-indigo-600' : 'bg-gray-300'}`}>
      <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transition-transform ${checked ? 'translate-x-5' : 'translate-x-0.5'}`} />
    </button>
  )
}

export default function SettingsPage() {
  const toast = useToast()
  const [view, setView] = useState<SettingsView | null>(null)
  const [form, setForm] = useState<RuntimeSettings | null>(null)
  const [stats, setStats] = useState<DashboardStats | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const load = () => {
    setError(null)
    api.getSettings().then((v) => { setView(v); setForm(v.runtime) }).catch((e) => setError(e.message))
    api.stats().then(setStats).catch(() => {})
  }
  useEffect(load, [])

  const errors: Partial<Record<NumKey, string>> = {}
  if (form) {
    for (const f of NUMBER_FIELDS) {
      const v = form[f.key]
      if (Number.isNaN(v) || v < f.min || v > f.max) errors[f.key] = `Must be between ${f.min} and ${f.max}.`
    }
    if (!errors.chunk_overlap && form.chunk_overlap > form.chunk_size / 2) errors.chunk_overlap = 'Must be at most half of the chunk size.'
  }
  const dirty = !!(view && form && JSON.stringify(view.runtime) !== JSON.stringify(form))

  const save = async () => {
    if (!form || Object.keys(errors).length) return
    setSaving(true)
    try {
      const v = await api.updateSettings(form)
      setView(v)
      setForm(v.runtime)
      toast.success('Settings saved')
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <PageHeader
        title="Settings"
        description="Tune retrieval and memory. Secrets are configured on the server in backend/.env and are never shown here."
        action={<Button variant="primary" icon={<Save className="h-4 w-4" />} loading={saving} disabled={!dirty || Object.keys(errors).length > 0} onClick={save}>Save changes</Button>}
      />
      {error && <ErrorBanner message={error} onRetry={load} />}
      {!form || !view ? !error && <Spinner /> : (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
            <Card>
              <CardHeader title="Model" subtitle="Only models on the server's allow-list can be selected." />
              <div className="p-5">
                <label htmlFor="model" className="mb-1 block text-sm font-medium text-gray-700">Gemini model</label>
                <select id="model" value={form.gemini_model} onChange={(e) => setForm({ ...form, gemini_model: e.target.value })} className={field}>
                  {view.allowed_models.map((m) => <option key={m} value={m}>{m}</option>)}
                </select>
              </div>
            </Card>

            <Card>
              <CardHeader title="Retrieval and confidence" />
              <div className="grid gap-5 p-5 sm:grid-cols-2">
                {NUMBER_FIELDS.map((f) => (
                  <div key={f.key}>
                    <label htmlFor={f.key} className="mb-1 block text-sm font-medium text-gray-700">{f.label}</label>
                    <input id={f.key} type="number" min={f.min} max={f.max} step={f.step} value={Number.isNaN(form[f.key]) ? '' : form[f.key]}
                           onChange={(e) => setForm({ ...form, [f.key]: e.target.valueAsNumber })}
                           aria-invalid={!!errors[f.key]} aria-describedby={`${f.key}-help`}
                           className={`${field} ${errors[f.key] ? 'border-red-300 focus:border-red-400 focus:ring-red-100' : ''}`} />
                    <p id={`${f.key}-help`} className={`mt-1 text-xs ${errors[f.key] ? 'text-red-600' : 'text-gray-500'}`}>{errors[f.key] ?? f.help}</p>
                  </div>
                ))}
              </div>
            </Card>

            <Card>
              <CardHeader title="Features" />
              <ul className="divide-y divide-gray-100">
                {TOGGLES.map((t) => (
                  <li key={t.key} className="flex items-center justify-between gap-4 px-5 py-4">
                    <div>
                      <p className="text-sm font-medium text-gray-900">{t.label}</p>
                      <p className="text-xs text-gray-500">{t.help}</p>
                    </div>
                    <Toggle label={t.label} checked={form[t.key]} onChange={(v) => setForm({ ...form, [t.key]: v })} />
                  </li>
                ))}
              </ul>
            </Card>
          </div>

          <div className="space-y-6">
            <Card>
              <CardHeader title="Provider status" subtitle="Configured on the server" />
              <div className="px-5">{stats ? <ProviderStatusList providers={stats.providers} /> : <Spinner />}</div>
              <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 border-t border-gray-100 px-5 py-4 text-xs">
                <dt className="text-gray-500">Embedding provider</dt><dd className="truncate">{String(view.read_only.embedding_provider)}</dd>
                <dt className="text-gray-500">Embedding model</dt><dd className="truncate" title={String(view.read_only.embedding_model)}>{String(view.read_only.embedding_model)}</dd>
                <dt className="text-gray-500">Vector database</dt><dd>{String(view.read_only.vector_store)}</dd>
                <dt className="text-gray-500">Memory mode</dt><dd>{String(view.read_only.memory_provider_active)}</dd>
                <dt className="text-gray-500">Upload limit</dt><dd>{String(view.read_only.max_upload_size_mb)} MB</dd>
              </dl>
            </Card>
            <Card className="p-5">
              <h2 className="mb-2 flex items-center gap-2 text-sm font-semibold text-gray-900"><Info className="h-4 w-4 text-indigo-500" aria-hidden />Notes</h2>
              <ul className="list-disc space-y-1.5 pl-4 text-xs text-gray-600">
                {view.notes.map((n) => <li key={n}>{n}</li>)}
              </ul>
            </Card>
          </div>
        </div>
      )}
    </>
  )
}
