import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Check, Copy } from 'lucide-react'

function CodeBlock({ code, lang }: { code: string; lang?: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="not-prose group relative my-3 overflow-hidden rounded-lg bg-gray-900">
      <div className="flex items-center justify-between border-b border-gray-700 px-3 py-1.5 text-xs text-gray-400">
        <span>{lang || 'code'}</span>
        <button
          onClick={() => {
            navigator.clipboard.writeText(code)
            setCopied(true)
            setTimeout(() => setCopied(false), 1500)
          }}
          className="flex items-center gap-1 hover:text-gray-200"
          aria-label="Copy code"
        >
          {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 text-[13px] leading-relaxed text-gray-100">
        <code>{code}</code>
      </pre>
    </div>
  )
}

/** Renders model output as Markdown. Raw HTML is not rendered (react-markdown escapes it by default). */
export function Markdown({ text }: { text: string }) {
  return (
    <div className="prose prose-sm max-w-none prose-gray prose-p:my-2 prose-li:my-0.5 prose-headings:mt-4 prose-headings:mb-2 prose-blockquote:font-normal prose-blockquote:not-italic prose-blockquote:border-amber-300 prose-blockquote:bg-amber-50 prose-blockquote:py-1 prose-blockquote:rounded-r">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          code({ className, children }) {
            const match = /language-(\w+)/.exec(className || '')
            const content = String(children).replace(/\n$/, '')
            if (match || content.includes('\n')) return <CodeBlock code={content} lang={match?.[1]} />
            return <code>{children}</code>
          },
          pre({ children }) {
            return <>{children}</>
          },
          a({ href, children }) {
            return (
              <a href={href} target="_blank" rel="noopener noreferrer nofollow">
                {children}
              </a>
            )
          },
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  )
}
