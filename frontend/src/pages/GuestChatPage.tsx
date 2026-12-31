import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { MessageSquareText, ShieldCheck, Save, Send } from 'lucide-react'
import { ChatMessageContent } from '../components/shared/ChatMessageContent'
import { PublicShell } from '../components/shared/PublicShell'
import { ApiError } from '../services/api/api-error'
import { clearGuest, conversationSendError, currentGuestConversation, pendingGuest, sendGuestMessage, startGuestConversation, type ChatConversation } from '../services/api/visitor'

type Language = 'fr' | 'tn' | 'arabizi'
export default function GuestChatPage() {
  const [conversation, setConversation] = useState<ChatConversation | null>(null)
  const [content, setContent] = useState('')
  const [language, setLanguage] = useState<Language>('fr')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(Boolean(pendingGuest()?.conversation_id))
  const [error, setError] = useState('')
  useEffect(() => {
    let alive = true
    if (pendingGuest()?.conversation_id) currentGuestConversation().then((value) => { if (alive) setConversation(value) })
      .catch(() => { if (alive) { clearGuest(); setError('Votre session visiteur a expiré. Démarrez une nouvelle conversation.') } })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [])
  async function start() { setBusy(true); setError(''); try { setConversation(await startGuestConversation(language)) } catch (e) { setError(e instanceof ApiError && e.code === 'VISITOR_SESSION_RATE_LIMITED' ? 'Trop de sessions ont été créées. Réessayez plus tard.' : 'Impossible de démarrer la conversation. Réessayez dans un instant.') } finally { setBusy(false) } }
  async function send(event: FormEvent) {
    event.preventDefault()
    const submittedContent = content
    if (conversation?.status !== 'active' || busy || !submittedContent.trim()) return
    setBusy(true)
    setError('')
    try {
      const exchange = await sendGuestMessage(conversation.id, submittedContent.trim())
      setConversation((current) => current?.id === conversation.id
        ? { ...current, messages: [...current.messages, exchange.user_message, exchange.assistant_message] }
        : current)
      setContent((draft) => draft === submittedContent ? '' : draft)
    } catch (e) {
      setError(conversationSendError(e))
      if (e instanceof ApiError && e.code === 'CONVERSATION_CHANGED') {
        try {
          const latest = await currentGuestConversation()
          if (latest) setConversation(latest)
        } catch {
          setError('Impossible d’actualiser l’historique. Rechargez la conversation avant de réessayer.')
        }
      }
    } finally {
      setBusy(false)
    }
  }
  return <PublicShell><main className="sc-container sc-page sc-chat-page"><section className="sc-chat-workspace">
    <header className="sc-chat-heading"><div><p className="sc-eyebrow"><MessageSquareText size={19} /> Conversation visiteur</p><h1>Posez vos questions</h1></div><div className="sc-chat-session"><span>{conversation ? 'Session visiteur active' : 'Nouvelle session visiteur'}</span>{!conversation && <label>Langue des messages<select value={language} onChange={(e) => setLanguage(e.target.value as Language)}><option value="fr">Français</option><option value="tn">Tunisien</option><option value="arabizi">Arabizi</option></select></label>}</div></header>
    <div className="sc-chat-retain"><Save size={24} /><div><strong>Conserver vos échanges ?</strong><p>Créez un compte candidat ou connectez-vous pour associer cette session à votre espace, avec votre accord.</p></div><Link className="sc-button" to="/register">Créer un compte candidat</Link><Link className="sc-button secondary" to="/login">Se connecter</Link></div>
    <div className="sc-chat-info"><ShieldCheck size={18} /><span>Les échanges sont conservés dans cette session.</span></div>
    <div className="sc-chat-body">{loading ? <div className="state-card" role="status">Restauration de la conversation…</div> : !conversation ? <div className="sc-chat-empty"><MessageSquareText size={34} /><h2>Votre conversation commence ici</h2><p>Choisissez la langue de vos messages, puis démarrez une session pour poser votre première question.</p><button className="sc-button" onClick={start} disabled={busy}>{busy ? 'Création…' : 'Démarrer une conversation'}</button></div> : <div className="sc-transcript" aria-live="polite">{conversation.messages.length ? conversation.messages.map((item) => <div key={item.id} className={`sc-message ${item.role === 'user' ? 'mine' : ''}`} dir="auto"><strong>{item.role === 'user' ? 'Vous' : item.role === 'assistant' ? 'Assistant' : 'Message'}</strong><ChatMessageContent message={item} /><small>{new Date(item.created_at).toLocaleString('fr-FR')}</small></div>) : <div className="sc-chat-empty"><MessageSquareText size={34} /><h2>Session prête</h2><p>Écrivez votre premier message ci-dessous.</p></div>}</div>}</div>
    {conversation && <p className="sc-chat-procedure">Pour préparer une préinscription ou réserver un rendez-vous, <Link to="/login?next=/candidate">connectez-vous comme candidat</Link>. Le transfert de cette conversation demande ensuite votre accord.</p>}
    {conversation?.status === 'closed' && <p className="sc-hint">Cette conversation est fermée.</p>}
    {conversation?.status === 'active' && <form className="sc-chat-composer" onSubmit={send}><label htmlFor="guest-message">Votre message</label><textarea id="guest-message" value={content} onChange={(e) => setContent(e.target.value)} placeholder="Rédigez votre question ou votre message…" required /><div><span>{content.length} caractères</span><button className="sc-button" disabled={busy}><Send size={17} /> {busy ? 'Envoi…' : 'Envoyer le message'}</button></div></form>}
    {error && <p className="sc-error" role="alert">{error}</p>}
  </section></main></PublicShell>
}
