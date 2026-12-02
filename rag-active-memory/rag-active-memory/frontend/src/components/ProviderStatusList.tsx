import { Brain, Cpu, Database, Sparkles } from 'lucide-react'
import type { ProviderStatus } from '../lib/types'

function Row({ icon, label, value, ok, detail }: { icon: React.ReactNode; label: string; value: string; ok: boolean; detail?: string }) {
  return (
    <li className="flex items-start gap-3 py-3">
      <div className="rounded-lg bg-gray-100 p-2 text-gray-600">{icon}</div>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium text-gray-900">{label}</span>
          <span className={`h-2 w-2 rounded-full ${ok ? 'bg-emerald-500' : 'bg-amber-500'}`} aria-label={ok ? 'ready' : 'needs attention'} />
        </div>
        <p className="truncate text-xs text-gray-600" title={value}>{value}</p>
        {detail && <p className="mt-0.5 text-xs text-gray-500">{detail}</p>}
      </div>
    </li>
  )
}

export function ProviderStatusList({ providers }: { providers: ProviderStatus }) {
  const { llm, embeddings, vector_store, memory } = providers
  return (
    <ul className="divide-y divide-gray-100">
      <Row icon={<Sparkles className="h-4 w-4" />} label="AI provider" value={`Gemini · ${llm.model}`} ok={llm.configured} detail={llm.configured ? undefined : llm.detail} />
      <Row icon={<Cpu className="h-4 w-4" />} label="Embeddings" value={`${embeddings.provider} · ${embeddings.model}`} ok={embeddings.ready} detail={embeddings.detail} />
      <Row
        icon={<Database className="h-4 w-4" />}
        label="Vector database"
        value={`ChromaDB · ${vector_store.total_chunks ?? '?'} chunks stored`}
        ok={vector_store.ready}
      />
      <Row
        icon={<Brain className="h-4 w-4" />}
        label="Memory"
        value={memory.requested !== memory.active ? `${memory.active} (requested ${memory.requested})` : memory.active}
        ok={memory.ready && memory.requested === memory.active}
        detail={memory.detail}
      />
    </ul>
  )
}
