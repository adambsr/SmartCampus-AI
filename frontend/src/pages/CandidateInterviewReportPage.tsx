import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { CandidateShell } from '../components/shared/CandidateShell'
import { LoadState } from '../components/shared/LoadState'
import { candidateApi, type CandidateInterviewEvaluation } from '../services/api/candidate'
import { ApiError } from '../services/api/api-error'

export default function CandidateInterviewReportPage() {
  const { applicationId } = useParams()
  const id = Number(applicationId)
  const validId = Number.isSafeInteger(id) && id > 0
  const [report, setReport] = useState<CandidateInterviewEvaluation | null>(null)
  const [error, setError] = useState('')
  const [notReady, setNotReady] = useState(false)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    if (!validId) return
    const controller = new AbortController()
    candidateApi.interviewEvaluation(id, controller.signal)
      .then(({ data }) => { if (!controller.signal.aborted) setReport(data) })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return
        if (caught instanceof ApiError && caught.status === 404) setNotReady(true)
        else setError(caught instanceof Error ? caught.message : 'Impossible de charger le rapport.')
      })
    return () => controller.abort()
  }, [id, validId, refresh])

  return <CandidateShell>
    <Link className="sc-interview-back" to={`/candidate/interviews/${id}`}>← Retour à l’entretien</Link>
    <section className="sc-panel sc-interview-panel">
      <p className="sc-eyebrow">Rapport de compétences</p>
      <h1>Votre rapport d’entretien</h1>
      {!validId ? <p role="alert" className="sc-error">Cette candidature est introuvable.</p> : notReady ? <p role="status">Votre rapport n’est pas encore disponible. Revenez après sa génération par l’équipe.</p> : <LoadState
        loading={!report && !error} error={error} retry={() => { setError(''); setNotReady(false); setRefresh((value) => value + 1) }}>
        {report && <>
          <p>{report.level_summary}</p>
          <div className="sc-interview-progress-copy"><span>Résultats par question</span><span>Les points sont présentés question par question.</span></div>
          <ol className="sc-simple-list sc-evaluation-questions">{report.question_results.map((item) => <li key={item.sequence}>
            <div><strong>Question {item.sequence}</strong><p>{item.feedback}</p></div>
            <strong>{item.earned_points === null ? 'Non évaluable' : `${item.earned_points} / ${item.max_points}`}</strong>
          </li>)}</ol>
          {!!report.strengths.length && <section><h2>Points forts observés</h2><ul>{report.strengths.map((item, index) => <li key={index}>{item}</li>)}</ul></section>}
          {!!report.difficulties.length && <section><h2>À approfondir</h2><ul>{report.difficulties.map((item, index) => <li key={index}>{item}</li>)}</ul></section>}
          {!!report.motivation_observations.length && <section><h2>Motivations exprimées</h2><ul>{report.motivation_observations.map((item, index) => <li key={index}>{item}</li>)}</ul></section>}
          {!!report.support_suggestions.length && <section><h2>Pistes de soutien</h2><ul>{report.support_suggestions.map((item, index) => <li key={index}>{item}</li>)}</ul></section>}
        </>}
      </LoadState>}
    </section>
  </CandidateShell>
}
