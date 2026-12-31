import type { ChatMessage, GroundedSource } from '../../services/api/visitor'

const citation = /(\[[0-9]+\])/g

function sourceLink(value: string | null): string | null {
  if (!value || !/^https?:\/\/[^/]/i.test(value)) return null
  try {
    const url = new URL(value)
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.href : null
  } catch {
    return null
  }
}

function pages(source: GroundedSource): string | null {
  const { page_start: start, page_end: end } = source
  if (start !== null && end !== null && start !== end) return `p. ${start}–${end}`
  const page = start ?? end
  return page === null ? null : `p. ${page}`
}

export function ChatMessageContent({ message }: { message: ChatMessage }) {
  const sources = message.grounding?.sources ?? []
  const status = message.grounding?.status
  const statusLabel = status === 'clarification_needed' ? 'Précision demandée'
    : status === 'insufficient_evidence' ? 'Sources insuffisantes' : null
  if (!sources.length) return <>{statusLabel && <strong className="sc-grounding-state">{statusLabel}</strong>}<p>{message.content}</p></>

  const references = new Set(sources.map((source) => `[${source.reference}]`))
  const labelId = `chat-sources-${message.id}`
  const sourceId = (reference: string) => `${labelId}-${reference}`
  return <>
    {statusLabel && <strong className="sc-grounding-state">{statusLabel}</strong>}
    <p>{message.content.split(citation).map((part, index) =>
      index % 2 === 1 && references.has(part)
        ? <a key={index} href={`#${sourceId(part.slice(1, -1))}`} aria-label={`Source ${part}`}>{part}</a>
        : part,
    )}</p>
    <div className="sc-chat-sources" role="group" aria-labelledby={labelId}>
      <strong id={labelId}>Sources</strong>
      <ul>
        {sources.map((source) => {
          const url = sourceLink(source.source_url)
          const details = [source.heading_path, pages(source)].filter(Boolean).join(' · ')
          const label = `[${source.reference}] ${source.title}`
          return <li id={sourceId(String(source.reference))} key={source.reference}>
            {url ? <a href={url} target="_blank" rel="noopener noreferrer">{label}</a> : <span>{label}</span>}
            {details && <span> · {details}</span>}
          </li>
        })}
      </ul>
    </div>
  </>
}
