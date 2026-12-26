import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { CandidateShell } from '../components/shared/CandidateShell'
import { candidateApi, type InterviewAnswer, type InterviewState } from '../services/api/candidate'
import { ApiError } from '../services/api/api-error'

type AnswerDraft = { turnId: string | null; optionId: string; text: string }

export default function CandidateInterviewPage() {
  const { applicationId } = useParams()
  const navigate = useNavigate()
  const id = Number(applicationId)
  const validApplicationId = Number.isSafeInteger(id) && id > 0
  const [state, setState] = useState<InterviewState | null>(null)
  const [loading, setLoading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [draft, setDraft] = useState<AnswerDraft>({ turnId: null, optionId: '', text: '' })

  useEffect(() => {
    let active = true
    if (!validApplicationId) return () => { active = false }
    candidateApi.startOrResumeInterview(id)
      .then(({ data }) => { if (active) setState(data) })
      .catch((caught: unknown) => {
        if (active) setError(caught instanceof Error ? caught.message : 'L’entretien est indisponible.')
      })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [id, validApplicationId])

  const question = state?.current_question
  const turnId = state?.current_turn_id ?? null
  const currentDraft = draft.turnId === turnId ? draft : { turnId, optionId: '', text: '' }

  function replaceInterviewState(next: InterviewState) {
    setState(next)
    setDraft((previous) => previous.turnId === next.current_turn_id
      ? previous
      : { turnId: next.current_turn_id, optionId: '', text: '' })
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!state?.current_turn_id || !question || submitting) return
    const answer: InterviewAnswer = question.answer_type === 'single_choice'
      ? { type: 'single_choice', option_id: currentDraft.optionId }
      : { type: 'free_text', text: currentDraft.text }
    setSubmitting(true)
    setError('')
    try {
      const { data } = await candidateApi.answerInterview(id, state.current_turn_id, answer)
      replaceInterviewState(data)
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : 'Votre réponse n’a pas été enregistrée.'
      if (caught instanceof ApiError && caught.status === 409) await refreshInterview(message)
      else setError(message)
    } finally {
      setSubmitting(false)
    }
  }

  async function refreshInterview(conflictMessage = '') {
    if (!Number.isSafeInteger(id) || id < 1) return
    setError('')
    try {
      const { data } = await candidateApi.interview(id)
      replaceInterviewState(data)
      setError(conflictMessage)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'L’entretien est indisponible.')
    }
  }

  return <CandidateShell>
    <Link className="sc-interview-back" to="/candidate">← Retour à mon espace</Link>
    <section className="sc-panel sc-interview-panel" aria-labelledby="interview-title">
      <p className="sc-eyebrow">Entretien de candidature</p>
      <h1 id="interview-title">Votre entretien</h1>
      {!validApplicationId && <div className="sc-error" role="alert">Cette candidature est introuvable.</div>}
      {validApplicationId && loading && <p role="status">Préparation de votre entretien…</p>}
      {validApplicationId && !loading && error && !state && <div className="sc-error" role="alert">{error}<button className="sc-button secondary" onClick={() => navigate(0)}>Réessayer</button></div>}
      {validApplicationId && state && <>
        <div className="sc-interview-progress" aria-label={`Progression : ${state.answered_count} sur ${state.total_questions}`}>
          <div className="sc-interview-progress-copy"><span>Progression</span><strong>{state.answered_count} / {state.total_questions}</strong></div>
          <progress max={state.total_questions} value={state.answered_count} />
        </div>
        {state.status === 'completed' ? <div className="sc-interview-complete" role="status">
          <h2>Entretien terminé</h2><p>Vos réponses ont été enregistrées.</p>
          <Link className="sc-button secondary" to={`/candidate/interviews/${id}/report`}>Consulter mon rapport de compétences</Link>
        </div> : question && <form onSubmit={submit} className="sc-interview-question">
          <p className="sc-eyebrow">Question {state.current_turn_number} sur {state.total_questions}</p>
          <h2>{question.prompt}</h2>
          {question.answer_type === 'single_choice' ? <fieldset className="sc-interview-options">
            <legend>Choisissez une réponse</legend>
            {question.options?.map((option) => <label key={option.id} className="sc-interview-option">
              <input type="radio" name="interview-answer" value={option.id} checked={currentDraft.optionId === option.id}
                onChange={() => setDraft({ turnId, optionId: option.id, text: '' })} required />
              <span>{option.text}</span>
            </label>)}
          </fieldset> : <label className="sc-interview-text-label">Votre réponse
            <textarea value={currentDraft.text} onChange={(event) => setDraft({ turnId, optionId: '', text: event.target.value })} rows={6} maxLength={10000} required />
          </label>}
          {error && <div className="sc-error" role="alert"><p>{error}</p><button className="sc-button secondary" type="button" onClick={() => refreshInterview()}>Recharger l’entretien</button></div>}
          <button className="sc-button" type="submit" disabled={submitting || (question.answer_type === 'single_choice' ? !currentDraft.optionId : !currentDraft.text.trim())}>
            {submitting ? 'Enregistrement…' : state.answered_count + 1 === state.total_questions ? 'Terminer l’entretien' : 'Envoyer ma réponse'}
          </button>
        </form>}
      </>}
    </section>
  </CandidateShell>
}
