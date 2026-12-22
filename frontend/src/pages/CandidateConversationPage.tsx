import { useEffect, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { CandidateShell } from '../components/shared/CandidateShell'
import { ChatMessageContent } from '../components/shared/ChatMessageContent'
import { GuidedActionsPanel } from '../components/shared/GuidedActionsPanel'
import { ProtectedActionCard } from '../components/shared/ProtectedActionCard'
import { LoadState } from '../components/shared/LoadState'
import { ApiError } from '../services/api/api-error'
import { candidateApi, type GuidedProposal } from '../services/api/candidate'
import { conversationSendError, type ChatConversation, type GuidedStep } from '../services/api/visitor'

export default function CandidateConversationPage() {
  const { id = '' } = useParams()
  const [conversation, setConversation] = useState<ChatConversation | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [sending, setSending] = useState(false)
  const [sendError, setSendError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [step, setStep] = useState<GuidedStep | null>(null)
  const [actionBusy, setActionBusy] = useState<string | null>(null)
  useEffect(() => { let alive = true; candidateApi.conversation(id).then(({ data }) => { if (alive) setConversation(data) }).catch((e: unknown) => { if (alive) setError(e instanceof Error ? e.message : 'Conversation indisponible.') }).finally(() => { if (alive) setLoading(false) }); return () => { alive = false } }, [id, attempt])
  async function reload() {
    const { data } = await candidateApi.conversation(id)
    setConversation((current) => current?.id === id ? data : current)
  }
  async function send(event: FormEvent) {
    event.preventDefault()
    const draft = message
    if (sending || conversation?.id !== id || conversation.status !== 'active' || !draft.trim()) return
    setSending(true)
    setSendError('')
    try {
      const { data } = await candidateApi.send(id, draft.trim())
      setConversation((current) => current?.id === id
        ? { ...current, messages: [...current.messages, data.user_message, data.assistant_message] }
        : current)
      setStep(data.assistant_message.guided_step ?? null)
      setMessage((current) => current === draft ? '' : current)
      await reload()
    } catch (e) {
      setSendError(conversationSendError(e))
      if (e instanceof ApiError && e.code === 'CONVERSATION_CHANGED') {
        try {
          const { data } = await candidateApi.conversation(id)
          setConversation((current) => current?.id === id ? data : current)
        } catch {
          setSendError('Impossible d’actualiser l’historique. Rechargez la conversation avant de réessayer.')
        }
      }
    } finally {
      setSending(false)
    }
  }

  async function propose(proposal: GuidedProposal) {
    if (actionBusy || sending || conversation?.id !== id) return
    setActionBusy('prepare')
    setSendError('')
    try {
      const latest = conversation.messages.at(-1)?.id ?? null
      const { data } = await candidateApi.propose(id, proposal, latest)
      setConversation((current) => current?.id === id
        ? { ...current, messages: [...current.messages, data.user_message, data.assistant_message] } : current)
      setStep(null)
      await reload()
    } catch (caught) {
      setSendError(caught instanceof ApiError ? caught.message : 'Impossible de préparer cette opération.')
      try { await reload() } catch { setSendError('Actualisez la conversation avant de réessayer.') }
      throw caught
    } finally { setActionBusy(null) }
  }

  async function decide(actionId: string, decision: 'confirm' | 'cancel') {
    if (actionBusy || sending || conversation?.id !== id) return
    setActionBusy(actionId)
    setSendError('')
    try {
      const { data } = await candidateApi.decide(id, actionId, decision)
      setConversation((current) => current?.id === id
        ? { ...current, messages: [...current.messages, data.user_message, data.assistant_message] } : current)
    } catch (caught) {
      setSendError(caught instanceof ApiError ? caught.message : 'Impossible de confirmer cette opération.')
    } finally {
      try { await reload() } catch { setSendError('Impossible d’actualiser la confirmation. Rechargez la conversation.') }
      setActionBusy(null)
    }
  }

  return <CandidateShell>
    <Link className="sc-back" to="/candidate">← Retour à mon espace</Link>
    <h1>Historique de conversation</h1>
    <LoadState loading={loading} error={error} retry={() => { setLoading(true); setError(''); setAttempt((n) => n + 1) }}>
      {conversation?.id === id && <section className="sc-panel sc-chat">
        <p>Créée le {new Date(conversation.created_at).toLocaleString('fr-FR')}</p>
        <div className="sc-transcript" aria-live="polite">
          {conversation.messages.length ? conversation.messages.map((item) =>
            <div key={item.id} className={`sc-message ${item.role === 'user' ? 'mine' : ''}`} dir="auto">
              <strong>{item.role === 'user' ? 'Vous' : item.role === 'assistant' ? 'Assistant' : 'Message'}</strong>
              {item.role === 'assistant' && item.protected_action
                ? <ProtectedActionCard action={item.protected_action} busy={actionBusy === item.protected_action.id}
                  onDecision={decide} />
                : <ChatMessageContent message={item} />}
              <small>{new Date(item.created_at).toLocaleString('fr-FR')}</small>
            </div>,
          ) : <p>Aucun message enregistré.</p>}
        </div>
        {sendError && <p className="sc-error" role="alert">{sendError}</p>}
        {conversation.status === 'active' && conversation.guided_actions_enabled &&
          <GuidedActionsPanel key={step ? `${step.kind}:${step.program_code}:${step.application_id}` : 'manual'}
            step={step} busy={Boolean(actionBusy || sending)} onPropose={propose} />}
        {conversation.status === 'active' ? <form className="sc-form" onSubmit={send}>
          <label htmlFor="candidate-message">Continuer la conversation
            <textarea id="candidate-message" value={message} onChange={(e) => setMessage(e.target.value)} required />
          </label>
          <button className="sc-button" disabled={sending}>{sending ? 'Envoi…' : 'Envoyer le message'}</button>
        </form> : <p className="sc-hint">Cette conversation est fermée.</p>}
      </section>}
    </LoadState>
  </CandidateShell>
}
