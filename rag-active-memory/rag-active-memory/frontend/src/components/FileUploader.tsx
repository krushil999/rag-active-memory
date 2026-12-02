import { useRef, useState } from 'react'
import { CheckCircle2, Loader2, UploadCloud, XCircle } from 'lucide-react'
import { api } from '../lib/api'
import { formatBytes } from '../lib/format'

const ACCEPT = ['.pdf', '.docx', '.txt', '.md', '.markdown']

type UploadRow = { key: string; name: string; size: number; progress: number; state: 'uploading' | 'done' | 'error'; error?: string }

export function FileUploader({ maxMb, onUploaded }: { maxMb: number; onUploaded: () => void }) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [rows, setRows] = useState<UploadRow[]>([])

  const update = (key: string, patch: Partial<UploadRow>) => setRows((r) => r.map((x) => (x.key === key ? { ...x, ...patch } : x)))

  const handleFiles = (files: FileList | File[]) => {
    Array.from(files).forEach((file) => {
      const key = `${file.name}-${file.size}-${Date.now()}-${Math.random()}`
      const ext = '.' + (file.name.split('.').pop() ?? '').toLowerCase()
      const row: UploadRow = { key, name: file.name, size: file.size, progress: 0, state: 'uploading' }
      if (!ACCEPT.includes(ext)) {
        setRows((r) => [{ ...row, state: 'error', error: 'Unsupported type. Use PDF, DOCX, TXT or MD.' }, ...r])
        return
      }
      if (file.size > maxMb * 1024 * 1024) {
        setRows((r) => [{ ...row, state: 'error', error: `Larger than the ${maxMb} MB limit.` }, ...r])
        return
      }
      setRows((r) => [row, ...r])
      api
        .uploadDocument(file, (p) => update(key, { progress: p }))
        .then(() => {
          update(key, { state: 'done', progress: 100 })
          onUploaded()
          setTimeout(() => setRows((r) => r.filter((x) => x.key !== key)), 4000)
        })
        .catch((e: Error) => update(key, { state: 'error', error: e.message }))
    })
  }

  return (
    <div>
      <div
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragging(false)
          handleFiles(e.dataTransfer.files)
        }}
        className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-8 text-center transition-colors ${
          dragging ? 'border-indigo-400 bg-indigo-50' : 'border-gray-300 bg-white'
        }`}
      >
        <UploadCloud className="mb-2 h-8 w-8 text-gray-400" aria-hidden />
        <p className="text-sm font-medium text-gray-800">Drag and drop files here</p>
        <p className="mt-0.5 text-xs text-gray-500">PDF, DOCX, TXT or Markdown, up to {maxMb} MB each</p>
        <button
          onClick={() => inputRef.current?.click()}
          className="mt-3 rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-sm font-medium text-gray-700 hover:bg-gray-50"
        >
          Choose files
        </button>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPT.join(',')}
          className="hidden"
          aria-label="Choose files to upload"
          onChange={(e) => {
            if (e.target.files) handleFiles(e.target.files)
            e.target.value = ''
          }}
        />
      </div>
      {rows.length > 0 && (
        <ul className="mt-3 space-y-2" aria-live="polite">
          {rows.map((r) => (
            <li key={r.key} className="rounded-lg border border-gray-200 bg-white px-3 py-2">
              <div className="flex items-center gap-2 text-sm">
                {r.state === 'uploading' && <Loader2 className="h-4 w-4 animate-spin text-indigo-500" aria-hidden />}
                {r.state === 'done' && <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-hidden />}
                {r.state === 'error' && <XCircle className="h-4 w-4 text-red-600" aria-hidden />}
                <span className="min-w-0 flex-1 truncate text-gray-800">{r.name}</span>
                <span className="text-xs text-gray-400">{formatBytes(r.size)}</span>
              </div>
              {r.state === 'uploading' && (
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-gray-100" role="progressbar" aria-valuenow={r.progress} aria-valuemin={0} aria-valuemax={100}>
                  <div className="h-full bg-indigo-500 transition-all" style={{ width: `${r.progress}%` }} />
                </div>
              )}
              {r.state === 'done' && <p className="mt-1 text-xs text-emerald-700">Uploaded. Indexing has started.</p>}
              {r.error && <p className="mt-1 text-xs text-red-700">{r.error}</p>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
