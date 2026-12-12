import type { ReportDetail } from '../../services/api/equivalence'
import { reviewLabels, staleLabels } from './equivalence-report-labels'

const confidenceLabels = { low: 'Faible', medium: 'Moyenne', high: 'Élevée' }
const matchLabels = { equivalent: 'Équivalente', partial: 'Partielle', insufficient_evidence: 'Preuves insuffisantes' }
const originLabels = { manual: 'Saisie manuelle', corrected: 'Corrigée', extracted: 'Extraite' }
const formatDate = (date: string) => new Date(date).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' })
const formatPercent = (value: number) => new Intl.NumberFormat('fr-FR', { style: 'percent', maximumFractionDigits: 1 }).format(value)

export function EquivalenceReportView({ report, reviewerId }: { report: ReportDetail; reviewerId?: number }) {
  const result = report.comparison
  const scope = result.scope
  const subjects = new Map(report.input.subjects.map((subject) => [subject.subject_id, subject]))
  const subjectName = (id: number) => subjects.get(id)?.name ?? ('Matière n°' + id)

  return <section className="sc-panel sc-equivalence-report" aria-label={'Rapport n°' + report.id}>
    <h2>Rapport n°{report.id}</h2>
    <p className="sc-hint">{report.target_program_code} · Année {report.target_year}
      {report.target_track && ' · ' + report.target_track} · Dossier v{report.request_version} · {formatDate(report.created_at)}</p>
    {report.stale_reason && <p role="status"><strong>Rapport historique.</strong> {staleLabels[report.stale_reason]}</p>}
    <h3>Décision administrative · {reviewLabels[report.review_status]}</h3>
    {report.decision && <div>
      <p className="sc-equivalence-excerpt">{report.decision.justification}</p>
      <p className="sc-hint">{formatDate(report.decision.decided_at)}
        {reviewerId !== undefined && ' · Administrateur n°' + reviewerId}</p>
    </div>}
    <h3>Comparaison indicative</h3>
    <p>{result.overall_rate === null ? 'Preuves insuffisantes' : 'Taux indicatif de correspondance · ' + formatPercent(result.overall_rate / 100)}
      {result.confidence && ' · Confiance ' + confidenceLabels[result.confidence].toLowerCase()}</p>
    {scope?.study_plan_id != null && <div>
      <p>Plan officiel · {scope.study_plan_title || scope.source_file}
        {scope.source_url?.startsWith('https://') && <> · <a href={scope.source_url} target="_blank" rel="noreferrer">Consulter la source officielle</a></>}</p>
      <p className="sc-hint">Année imprimée · {scope.source_academic_year ?? 'Non indiquée'}. Application · {scope.confirmed_academic_year ?? 'À confirmer'}.</p>
      <p className="sc-hint">{scope.required_subjects} matière(s) obligatoire(s) · {scope.excluded_optional_subjects} option(s) hors comparaison</p>
    </div>}
    <p className="sc-hint">Méthode {result.method} · Seuils {formatPercent(result.thresholds.equivalent)} (équivalence)
      et {formatPercent(result.thresholds.partial)} (partielle)</p>
    {result.coverage.required_hours !== null && <p>Heures couvertes · {result.coverage.matched_hours ?? '—'} / {result.coverage.required_hours}</p>}
    {result.coverage.required_credits !== null && <p>Crédits couverts · {result.coverage.matched_credits ?? '—'} / {result.coverage.required_credits}</p>}
    {result.warnings.length > 0 && <ul className="sc-equivalence-diagnostics">{result.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>}
    {result.matches.length > 0 && <details>
      <summary>Correspondances relevées ({result.matches.length})</summary>
      <ul className="sc-equivalence-list">{result.matches.map((match, index) => <li className="sc-equivalence-item" key={index}>
        <strong>{match.target_subject.name}</strong>
        <p>{matchLabels[match.status]}{match.score !== null && ' · ' + formatPercent(match.score)}</p>
        <p className="sc-hint">{match.candidate_subject_ids.map(subjectName).join(', ')}</p>
        {match.reasons.length > 0 && <ul className="sc-equivalence-diagnostics">{match.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>}
      </li>)}</ul>
    </details>}
    {result.missing_subjects.length > 0 && <details>
      <summary>Matières cibles sans correspondance ({result.missing_subjects.length})</summary>
      <ul className="sc-equivalence-diagnostics">{result.missing_subjects.map((subject, index) => <li key={index}>
        {subject.name}{subject.semester && ' · semestre ' + subject.semester}
      </li>)}</ul>
    </details>}
    {result.unmatched_candidate_subject_ids.length > 0 && <details>
      <summary>Matières du dossier sans correspondance ({result.unmatched_candidate_subject_ids.length})</summary>
      <ul className="sc-equivalence-diagnostics">{result.unmatched_candidate_subject_ids.map((id) => <li key={id}>{subjectName(id)}</li>)}</ul>
    </details>}
    <details>
      <summary>Matières et pièces citées dans la version confirmée</summary>
      <ul className="sc-equivalence-list">{report.input.subjects.map((subject) => <li key={subject.subject_id} className="sc-equivalence-item">
        <strong>{subject.name}</strong>
        <p className="sc-hint">{originLabels[subject.origin]}{subject.grade != null && ' · Note ' + subject.grade + ' / ' + subject.grade_scale}
          {subject.hours?.total != null && ' · ' + subject.hours.total + ' h'}
          {subject.credits != null && ' · ' + subject.credits + ' crédits' + (subject.credit_system ? ' (' + subject.credit_system + ')' : '')}</p>
        {subject.description && <p className="sc-equivalence-excerpt">{subject.description}</p>}
        {subject.sources.length > 0 && <ul className="sc-equivalence-sources">{subject.sources.map((source) =>
          <li key={source.document_id + '/' + source.page_number}>
            {source.document_type === 'transcript' ? 'Relevé' : 'Descriptif'} n°{source.document_id}
            {source.page_number !== null && ' · page ' + source.page_number}
          </li>)}</ul>}
      </li>)}</ul>
    </details>
  </section>
}
