import { useCallback, useEffect, useRef, useState } from 'react'
import { Eye, FileText, RefreshCw, Search, Trash2, X } from 'lucide-react'
import { api } from '../lib/api'
import type { DocumentItem } from '../lib/types'
import { formatBytes, formatDate } from '../lib/format'
import { FileUploader } from '../components/FileUploader'
import { ConfirmDialog } from '../components/ConfirmDialog'
import { useToast } from '../components/Toast'
import { Button, Card, EmptyState, ErrorBanner, PageHeader, Spinner, StatusBadge } from '../components/ui'

function PreviewDialog({ doc, onClose }: { doc: DocumentItem | null; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  const [detail, setDetail] = useState<DocumentItem | null>(null)
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (doc) {
      setDetail(null)
      api.getDocument(doc.id).then(setDetail).catch(() => setDetail({ ...doc, preview: 'Could not load the preview.' }))
      if (!d.open) d.showModal()
    } else if (d.open) d.close()
  }, [doc])
  return (
    <dialog ref={ref} onCancel={onClose} className="m-auto w-[min(48rem,calc(100%-2rem))] rounded-xl border border-gray-200 p-0 shadow-xl backdrop:bg-gray-900/30" aria-label="Document preview">
      <div className="flex items-center justify-between border-b border-gray-100 px-5 py-3">
        <div className="min-w-0">
          <h2 className="truncate text-sm font-semibold text-gray-900">{doc?.filename}</h2>
          {detail && <p className="text-xs text-gray-500">{detail.char_count.toLocaleString()} characters · {detail.chunk_count} chunks{detail.page_count ? ` · ${detail.page_count} pages` : ''}</p>}
        </div>
        <button onClick={onClose} aria-label="Close preview" className="rounded p-1 text-gray-500 hover:bg-gray-100"><X className="h-5 w-5" /></button>
      </div>
      <div className="max-h-[60vh] overflow-y-auto px-5 py-4">
        {!detail ? <Spinner /> : (
          <>
            <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed text-gray-700">{detail.preview || 'No preview available (the document has not been indexed).'}</pre>
            {detail.preview && detail.char_count > (detail.preview?.length ?? 0) && <p className="mt-3 text-xs text-gray-400">Showing the first {detail.preview.length.toLocaleString()} characters of extracted text.</p>}
          </>
        )}
      </div>
    </dialog>
  )
}

export default function Documents() {
  const toast = useToast()
  const [docs, setDocs] = useState<DocumentItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [type, setType] = useState('')
  const [maxMb, setMaxMb] = useState(20)
  const [toDelete, setToDelete] = useState<DocumentItem | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [preview, setPreview] = useState<DocumentItem | null>(null)
  const PAGE_SIZE = 20

  const load = useCallback(async () => {
    try {
      const res = await api.listDocuments({ q: q || undefined, status: status || undefined, content_type: type || undefined, page, page_size: PAGE_SIZE })
      setDocs(res.items)
      setTotal(res.total)
      setError(null)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setLoading(false)
    }
  }, [q, status, type, page])

  useEffect(() => {
    const t = setTimeout(load, 200)
    return () => clearTimeout(t)
  }, [load])

  useEffect(() => {
    api.getSettings().then((s) => setMaxMb(Number(s.read_only.max_upload_size_mb) || 20)).catch(() => {})
  }, [])

  // Poll while anything is still being processed so status updates appear automatically.
  const busy = docs.some((d) => d.status === 'pending' || d.status === 'processing')
  useEffect(() => {
    if (!busy) return
    const t = setInterval(load, 2000)
    return () => clearInterval(t)
  }, [busy, load])

  const reindex = async (d: DocumentItem) => {
    try {
      await api.reindexDocument(d.id)
      toast.success(`Re-indexing ${d.filename}`)
      load()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  const confirmDelete = async () => {
    if (!toDelete) return
    setDeleting(true)
    try {
      await api.deleteDocument(toDelete.id)
      toast.success(`Deleted ${toDelete.filename}`)
      setToDelete(null)
      load()
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setDeleting(false)
    }
  }

  const select = 'rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm outline-none focus:border-indigo-300 focus:ring-2 focus:ring-indigo-100'

  return (
    <>
      <PageHeader title="Documents" description="Upload files to build your knowledge base. Text is extracted, split into overlapping chunks, embedded, and stored in ChromaDB." />
      <div className="space-y-6">
        <FileUploader maxMb={maxMb} onUploaded={load} />

        <Card>
          <div className="flex flex-wrap items-center gap-2 border-b border-gray-100 p-4">
            <div className="relative min-w-[12rem] flex-1">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-gray-400" aria-hidden />
              <input value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} placeholder="Search by file name" aria-label="Search documents"
                     className="w-full rounded-lg border border-gray-200 py-2 pl-8 pr-3 text-sm outline-none focus:border-indigo-300 focus:ring-2 focus:ring-indigo-100" />
            </div>
            <select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }} aria-label="Filter by status" className={select}>
              <option value="">All statuses</option>
              <option value="indexed">Indexed</option>
              <option value="processing">Processing</option>
              <option value="pending">Pending</option>
              <option value="failed">Failed</option>
            </select>
            <select value={type} onChange={(e) => { setType(e.target.value); setPage(1) }} aria-label="Filter by type" className={select}>
              <option value="">All types</option>
              <option value="pdf">PDF</option>
              <option value="docx">DOCX</option>
              <option value="txt">TXT</option>
              <option value="md">Markdown</option>
            </select>
          </div>

          {error && <div className="p-4"><ErrorBanner message={error} onRetry={load} /></div>}
          {loading ? <Spinner /> : docs.length === 0 ? (
            <EmptyState icon={<FileText className="h-5 w-5" />} title={q || status || type ? 'No matching documents' : 'No documents yet'}>
              {q || status || type ? 'Try a different search or filter.' : 'Upload a file above to start asking questions about it.'}
            </EmptyState>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-gray-50 text-xs uppercase tracking-wide text-gray-500">
                  <tr>
                    <th scope="col" className="px-4 py-2.5 font-medium">Name</th>
                    <th scope="col" className="px-4 py-2.5 font-medium">Type</th>
                    <th scope="col" className="hidden px-4 py-2.5 font-medium md:table-cell">Uploaded</th>
                    <th scope="col" className="hidden px-4 py-2.5 font-medium sm:table-cell">Details</th>
                    <th scope="col" className="px-4 py-2.5 font-medium">Status</th>
                    <th scope="col" className="px-4 py-2.5 text-right font-medium"><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {docs.map((d) => (
                    <tr key={d.id} className="align-top hover:bg-gray-50/60">
                      <td className="max-w-[16rem] px-4 py-3">
                        <p className="truncate font-medium text-gray-900" title={d.filename}>{d.filename}</p>
                        {d.error && <p className="mt-0.5 text-xs text-red-600">{d.error}</p>}
                      </td>
                      <td className="px-4 py-3 text-gray-600">{d.content_type.toUpperCase()}</td>
                      <td className="hidden whitespace-nowrap px-4 py-3 text-gray-600 md:table-cell">{formatDate(d.uploaded_at)}</td>
                      <td className="hidden whitespace-nowrap px-4 py-3 text-xs text-gray-500 sm:table-cell">
                        {formatBytes(d.size_bytes)}{d.page_count ? ` · ${d.page_count} pages` : ''}{d.status === 'indexed' ? ` · ${d.chunk_count} chunk${d.chunk_count === 1 ? '' : 's'}` : ''}
                      </td>
                      <td className="px-4 py-3"><StatusBadge status={d.status} /></td>
                      <td className="px-4 py-3">
                        <div className="flex justify-end gap-1">
                          <button onClick={() => setPreview(d)} disabled={d.status !== 'indexed'} aria-label={`Preview ${d.filename}`} title="Preview"
                                  className="rounded p-1.5 text-gray-500 hover:bg-gray-100 hover:text-gray-800 disabled:opacity-30"><Eye className="h-4 w-4" /></button>
                          <button onClick={() => reindex(d)} disabled={d.status === 'processing' || d.status === 'pending'} aria-label={`Re-index ${d.filename}`} title={d.status === 'failed' ? 'Retry indexing' : 'Re-index'}
                                  className="rounded p-1.5 text-gray-500 hover:bg-gray-100 hover:text-gray-800 disabled:opacity-30"><RefreshCw className="h-4 w-4" /></button>
                          <button onClick={() => setToDelete(d)} disabled={d.status === 'processing'} aria-label={`Delete ${d.filename}`} title="Delete"
                                  className="rounded p-1.5 text-gray-500 hover:bg-red-50 hover:text-red-600 disabled:opacity-30"><Trash2 className="h-4 w-4" /></button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {total > PAGE_SIZE && (
            <div className="flex items-center justify-between border-t border-gray-100 px-4 py-3 text-sm text-gray-600">
              <span>Page {page} of {Math.ceil(total / PAGE_SIZE)} · {total} documents</span>
              <div className="flex gap-2">
                <Button size="sm" disabled={page === 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
                <Button size="sm" disabled={page * PAGE_SIZE >= total} onClick={() => setPage((p) => p + 1)}>Next</Button>
              </div>
            </div>
          )}
        </Card>
      </div>

      <ConfirmDialog open={!!toDelete} title="Delete this document?" loading={deleting} onConfirm={confirmDelete} onCancel={() => setToDelete(null)}>
        “{toDelete?.filename}” will be removed from the vector database, the upload folder, and the document list. Past answers that cited it keep their text.
      </ConfirmDialog>
      <PreviewDialog doc={preview} onClose={() => setPreview(null)} />
    </>
  )
}
