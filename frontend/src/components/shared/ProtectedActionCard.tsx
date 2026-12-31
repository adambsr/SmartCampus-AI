import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import type { ProtectedAction } from '../../services/api/visitor'
import { applicationStatusLabel } from '../../services/api/candidate'

const labels: Record<ProtectedAction['status'], string> = {
  pending: 'En attente de confirmation',
  executed: 'Opération enregistrée',
  cancelled: 'Opération annulée',
  expired: 'Confirmation expirée',
  failed: 'Opération non enregistrée',
}

export function ProtectedActionCard({ action, busy, onDecision }: Readonly<{
  action: ProtectedAction
  busy: boolean
  onDecision: (actionId: string, decision: 'confirm' | 'cancel') => Promise<void>
}>) {
  const [now, setNow] = useState<number | null>(null)
  useEffect(() => {
    if (action.status !== 'pending') return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [action.status])
  const remaining = now === null ? null : Math.max(0, Math.ceil((new Date(action.expires_at).getTime() - now) / 1000))
  const canDecide = action.status === 'pending' && action.can_decide && (remaining === null || remaining > 0)
  const receipt = action.status === 'executed' ? action.outcome : null
  return <section className="sc-action-card" aria-label="Opération protégée">
    <strong>{labels[action.status]}</strong>
    <p>{action.recap}</p>
    {action.status === 'pending' && <p className="sc-hint">
      {canDecide ? remaining === null ? `Valable jusqu’au ${new Date(action.expires_at).toLocaleString('fr-FR')}.`
        : `Confirmation valable encore ${Math.floor(remaining / 60)} min ${remaining % 60} s.`
        : 'Actualisez la conversation pour connaître l’état de cette confirmation.'}
    </p>}
    {canDecide && <div className="sc-actions">
      <button type="button" className="sc-button" disabled={busy}
        onClick={() => void onDecision(action.id, 'confirm')}>
        {busy ? 'Traitement…' : 'Confirmer'}
      </button>
      <button type="button" className="sc-button secondary" disabled={busy}
        onClick={() => void onDecision(action.id, 'cancel')}>Annuler</button>
    </div>}
    {receipt && <div role="status" className="sc-action-receipt">
      <p>Référence enregistrée : {receipt.resource_id}.
        {receipt.application_status ? ` État de la candidature : ${applicationStatusLabel(receipt.application_status)}.` : ''}
        {receipt.appointment_confirmed_at ? ` Confirmé le ${new Date(receipt.appointment_confirmed_at).toLocaleString('fr-FR', { timeZone: 'Africa/Tunis' })} (heure de Tunis).` : ''}
        {receipt.effect === 'existing' ? ' Dossier ou réservation déjà existant.' : ''}
      </p>
      {receipt.resource_kind === 'application' &&
        <Link to={`/candidate?application=${receipt.resource_id}`}>Voir la candidature</Link>}
      {receipt.resource_kind === 'appointment' &&
        <Link to="/candidate#my-appointments">Voir mes rendez-vous</Link>}
    </div>}
  </section>
}
