import { useState } from 'react'
import { BookOpen, Brain, ChevronDown, FileText, HelpCircle, Search, ShieldCheck, Wand2 } from 'lucide-react'
import type { ChatResponse, Citation, Confidence } from '../lib/types'
import { Badge } from './ui'

const LEVEL_TONE = { high: 'green', medium: 'amber', low: 'red' } as const

export function ConfidenceBadge({ confidence }: { confidence: Confidence }) {
  const label = confidence.evidence_sufficiency === 'not_applicable' ? 'Not document-based' : `${confidence.confidence_level} confidence`
  return (
    <Badge tone={confidence.evidence_sufficiency === 'not_applicable' ? 'gray' : LEVEL_TONE[confidence.confidence_level]} title={confidence.explanation}>
      <ShieldCheck className="h-3 w-3" aria-hidden />
      {label}
      {confidence.evidence_sufficiency !== 'not_applicable' && <span className="opacity-70">· {confidence.confidence_score}/100</span>}
    </Badge>
  )
}

function CitationCard({ c }: { c: Citation }) {
  const [open, setOpen] = useState(false)
  return (
    <li className="rounded-lg border border-gray-200 bg-white">
      <button
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs hover:bg-gray-50"
      >
        <FileText className="h-3.5 w-3.5 shrink-0 text-indigo-500" aria-hidden />
        <span className="min-w-0 flex-1 truncate font-medium text-gray-800">{c.document_name}</span>
        <span className="shrink-0 text-gray-500">{c.page_number ? `page ${c.page_number}` : `chunk ${c.chunk_index}`}</span>
        <ChevronDown className={`h-3.5 w-3.5 shrink-0 text-gray-400 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden />
      </button>
      {open && (
        <div className="border-t border-gray-100 px-3 py-2 text-xs leading-relaxed text-gray-600">
          <p className="whitespace-pre-wrap">{c.snippet}{c.snippet.length >= 300 ? '…' : ''}</p>
          <p className="mt-1.5 text-gray-400">Similarity {c.similarity.toFixed(2)} (relevance signal, not a probability)</p>
        </div>
      )}
    </li>
  )
}

function Section({ icon, title, children }: { icon: React.ReactNode; title: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-gray-500">
        {icon}
        {title}
      </p>
      {children}
    </div>
  )
}

export function AnswerDetails({ d }: { d: Partial<ChatResponse> }) {
  const [open, setOpen] = useState(false)
  if (!d.confidence) return null
  const plan = d.rewrite_plan
  return (
    <div className="mt-3 space-y-3">
      <div className="flex flex-wrap items-center gap-1.5">
        <ConfidenceBadge confidence={d.confidence} />
        {d.rewrite_applied && (
          <Badge tone="violet" title={`Searched for: ${d.rewritten_query}`}>
            <Wand2 className="h-3 w-3" aria-hidden /> Query rewritten
          </Badge>
        )}
        {d.memory_used && (
          <Badge tone="blue" title={(d.memories_used ?? []).map((m) => m.content).join('\n')}>
            <Brain className="h-3 w-3" aria-hidden /> Memory used ({d.memories_used?.length})
          </Badge>
        )}
        {!!d.retry_count && (
          <Badge tone="amber">
            <Search className="h-3 w-3" aria-hidden /> {d.retry_count} retr{d.retry_count === 1 ? 'y' : 'ies'}
          </Badge>
        )}
        {d.clarification_needed && (
          <Badge tone="amber">
            <HelpCircle className="h-3 w-3" aria-hidden /> Needs clarification
          </Badge>
        )}
      </div>

      {!!d.citations?.length && (
        <Section icon={<BookOpen className="h-3.5 w-3.5" aria-hidden />} title={`Sources (${d.citations.length})`}>
          <ul className="grid gap-1.5 sm:grid-cols-2">
            {d.citations.map((c) => <CitationCard key={c.source_id} c={c} />)}
          </ul>
        </Section>
      )}

      <div className="rounded-lg border border-gray-200 bg-gray-50/70">
        <button
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
          className="flex w-full items-center justify-between px-3 py-2 text-xs font-medium text-gray-700 hover:text-gray-900"
        >
          How I found this answer
          <ChevronDown className={`h-4 w-4 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden />
        </button>
        {open && (
          <div className="space-y-4 border-t border-gray-200 px-3 py-3 text-xs text-gray-700">
            {!!d.reasoning_summary?.length && (
              <Section icon={null} title="Steps">
                <ol className="list-decimal space-y-1 pl-4">
                  {d.reasoning_summary.map((s, i) => <li key={i}>{s}</li>)}
                </ol>
              </Section>
            )}
            <Section icon={null} title="Confidence">
              <p>{d.confidence.explanation}</p>
              {!!d.confidence.missing_information.length && (
                <p className="mt-1 text-gray-600">Missing: {d.confidence.missing_information.join('; ')}</p>
              )}
              <p className="mt-1 text-gray-400">The score is a heuristic combining retrieval quality, citation coverage and evidence checks. It is not a calibrated probability.</p>
            </Section>
            {plan && (
              <Section icon={null} title="Query rewriting">
                <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                  <dt className="text-gray-500">Original</dt><dd>{d.original_query}</dd>
                  <dt className="text-gray-500">Searched</dt><dd>{d.rewritten_query}</dd>
                  <dt className="text-gray-500">Intent</dt><dd>{plan.intent.replace(/_/g, ' ')}</dd>
                  {!!plan.resolved_references?.length && (<>
                    <dt className="text-gray-500">Resolved</dt>
                    <dd>{plan.resolved_references.map((r) => `"${r.phrase}" → ${r.resolved_to}`).join('; ')}</dd>
                  </>)}
                  {!!plan.search_keywords?.length && (<>
                    <dt className="text-gray-500">Keywords</dt><dd>{plan.search_keywords.join(', ')}</dd>
                  </>)}
                  {(plan.time_constraints?.start_date || plan.time_constraints?.end_date) && (<>
                    <dt className="text-gray-500">Time</dt>
                    <dd>{plan.time_constraints.start_date ?? '…'} to {plan.time_constraints.end_date ?? '…'} ({plan.time_constraints.applies_to})</dd>
                  </>)}
                </dl>
              </Section>
            )}
            {!!d.memories_used?.length && (
              <Section icon={null} title="Memories used">
                <ul className="list-disc space-y-0.5 pl-4">{d.memories_used.map((m) => <li key={m.id}>{m.content}</li>)}</ul>
              </Section>
            )}
            {!!d.retrieval_attempts?.length && (
              <Section icon={null} title="Retrieval attempts">
                <ul className="space-y-1">
                  {d.retrieval_attempts.map((a) => (
                    <li key={a.attempt} className="rounded border border-gray-200 bg-white px-2 py-1.5">
                      <span className="font-medium">#{a.attempt}</span> “{a.query}” · {a.num_results} results · quality{' '}
                      <span className={a.quality === 'good' ? 'text-emerald-700' : 'text-amber-700'}>{a.quality}</span>
                      {a.top_similarity !== null && ` · best ${a.top_similarity.toFixed(2)}`}
                      {Object.keys(a.filters).length > 0 && <span className="text-gray-500"> · filters {JSON.stringify(a.filters)}</span>}
                    </li>
                  ))}
                </ul>
              </Section>
            )}
            {!!d.retrieval_sources?.length && (
              <Section icon={null} title="Retrieved chunks">
                <ul className="space-y-1.5">
                  {d.retrieval_sources.map((s) => (
                    <li key={s.source_id} className="rounded border border-gray-200 bg-white px-2 py-1.5">
                      <p className="font-medium">
                        {s.source_id} · {s.document_name} · {s.page_number ? `page ${s.page_number}` : `chunk ${s.chunk_index}`} · similarity {s.similarity.toFixed(2)}
                        {s.cited && <span className="ml-1 text-emerald-700">(cited)</span>}
                      </p>
                      <p className="mt-0.5 line-clamp-3 text-gray-500">{s.text}</p>
                    </li>
                  ))}
                </ul>
              </Section>
            )}
            {!!d.warnings?.length && (
              <Section icon={null} title="Warnings">
                <ul className="list-disc pl-4 text-amber-800">{d.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
              </Section>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
