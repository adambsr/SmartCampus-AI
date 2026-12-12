import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { CandidateShell } from '../components/shared/CandidateShell'
import { CandidateEquivalenceReports } from '../components/shared/CandidateEquivalenceReports'
import { EquivalenceSubjectForm } from '../components/shared/EquivalenceSubjectForm'
import { EquivalenceTargetFields } from '../components/shared/EquivalenceTargetFields'
import { optionalNumber, optionalText } from '../components/shared/equivalence-form-values'
import { LoadState } from '../components/shared/LoadState'
import { ApiError } from '../services/api/api-error'
import { catalogApi, type ProgramSummary } from '../services/api/catalog'
import { equivalenceApi, type AcademicDocument, type Background, type EquivalenceDossier, type Subject, type TargetSelection } from '../services/api/equivalence'

const kinds = { transcript: 'Relevé de notes', syllabus: 'Descriptif de matière' }
const parseStatus = {
  complete: 'Texte lu', partial: 'Texte lu partiellement', needs_ocr: 'Copie numérisée', unreadable: 'Document illisible',
}
const academicStatus = {
  pending: 'Extraction en attente', extracted: 'Matières à relire', partial: 'Matières extraites partiellement',
  no_data: 'Aucune matière détectée', failed: 'Extraction indisponible', skipped: 'Extraction impossible',
}
const diagnostics: Record<string, string> = {
  needs_ocr: 'Le document contient une image. Déposez une copie avec du texte sélectionnable ou saisissez les matières.',
  empty_page: 'Page vide.',
  no_text: 'Aucun texte lisible dans le document.',
  page_read_failed: 'Cette page n’a pas pu être lue.',
  password_required: 'Le PDF est protégé par un mot de passe. Déposez une copie déverrouillée.',
  invalid_pdf: 'Le PDF n’a pas pu être lu.',
  invalid_docx: 'Le document Word n’a pas pu être lu.',
  file_not_found: 'Le fichier est indisponible.',
  file_read_failed: 'Le fichier n’a pas pu être ouvert.',
  parse_timeout: 'Le délai de lecture est dépassé.',
  parse_resource_limit: 'Le document dépasse les limites de lecture.',
  parse_evidence_limit: 'Seule une partie du texte a pu être exploitée.',
  parser_unavailable: 'La lecture est temporairement indisponible.',
  unresolved_academic_values: 'Certaines valeurs doivent être complétées à partir des pièces.',
  model_unavailable: 'L’extraction complémentaire est temporairement indisponible.',
  model_timeout: 'Le délai d’extraction complémentaire est dépassé.',
  model_invalid_output: 'L’extraction complémentaire n’a pas produit de données valides.',
  model_ungrounded_output: 'Certaines suggestions n’ont pas pu être vérifiées dans le document.',
  model_input_limit: 'Seule une partie du texte a pu être analysée.',
  subject_limit: 'Le dossier atteint la limite de 300 matières.',
}
const evidenceLabels: Record<string, string> = {
  name: 'Matière', grade: 'Note', grade_scale: 'Barème', credits: 'Crédits', credit_system: 'Système de crédits',
  coefficient: 'Coefficient', passed: 'Résultat', description: 'Descriptif', keywords: 'Mots-clés',
  total: 'Heures', lecture: 'Cours magistraux', tutorial: 'Travaux dirigés', practical: 'Travaux pratiques',
  excerpt: 'Extrait du document',
}
const creditLabels = { ects: 'ECTS', tn_lmd: 'LMD tunisien', us_credit_hours: 'Crédits américains', other: 'Autre système identifié' }

function message(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 413) return 'Le fichier ne doit pas dépasser 10 Mio.'
    if (error.code === 'INVALID_DOCUMENT_FILE') return 'Ce fichier est invalide. Choisissez un PDF ou un DOCX lisible de 10 Mio maximum.'
    if (error.code === 'VALIDATION_ERROR') return 'Vérifiez le format des informations saisies.'
  }
  return error instanceof Error ? error.message : 'L’opération a échoué.'
}

function readTarget(fields: FormData): TargetSelection {
  return {
    target_program_code: String(fields.get('program') || ''),
    target_year: Number(fields.get('target_year')),
    target_track: optionalText(fields, 'target_track'),
  }
}

function NewDossier({ programs }: { programs: ProgramSummary[] }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const navigate = useNavigate()

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const target = readTarget(new FormData(event.currentTarget))
    if (!target.target_program_code) return
    setBusy(true)
    setError('')
    try {
      const { data } = await equivalenceApi.create(target)
      navigate('/candidate/equivalences/' + data.id, { replace: true })
    } catch (error) {
      setError(message(error))
    } finally {
      setBusy(false)
    }
  }

  return <section className="sc-panel">
    <form className="sc-form" onSubmit={create}>
      <EquivalenceTargetFields programs={programs} />
      {error && <p className="sc-error" role="alert">{error}</p>}
      <div className="sc-actions"><button className="sc-button" disabled={busy || !programs.length}>Créer le dossier</button></div>
    </form>
  </section>
}

function DossierForm({ dossier, programs, busy, save }: {
  dossier: EquivalenceDossier; programs: ProgramSummary[]; busy: boolean;
  save: (target: TargetSelection, background: Background) => Promise<void>;
}) {
  const background = dossier.candidate_background
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    const target = readTarget(fields)
    if (target.target_program_code) await save(target, {
      diploma: optionalText(fields, 'diploma'),
      specialty: optionalText(fields, 'specialty'),
      institution_name: optionalText(fields, 'institution_name'),
      country: optionalText(fields, 'country')?.toUpperCase() ?? null,
      graduation_year: optionalNumber(fields, 'graduation_year'),
    })
  }
  return <section className="sc-panel">
    <h2>Formation et parcours</h2>
    <form className="sc-form" onSubmit={submit}>
      <EquivalenceTargetFields programs={programs} dossier={dossier} />
      <div className="sc-equivalence-fields">
        <label>Diplôme<input name="diploma" maxLength={120} defaultValue={background.diploma ?? ''} /></label>
        <label>Spécialité<input name="specialty" maxLength={200} defaultValue={background.specialty ?? ''} /></label>
        <label>Établissement<input name="institution_name" maxLength={200} defaultValue={background.institution_name ?? ''} /></label>
        <label>Pays (code ISO à deux lettres)<input name="country" pattern="[a-zA-Z]{2}" maxLength={2} placeholder="TN" defaultValue={background.country ?? ''} /></label>
        <label>Année d’obtention<input name="graduation_year" type="number" min="1950" max="2100" defaultValue={background.graduation_year ?? ''} /></label>
      </div>
      <div className="sc-actions"><button className="sc-button secondary" disabled={busy}>Enregistrer le parcours</button></div>
    </form>
  </section>
}

function FileUpload({ busy, upload, replacement }: {
  busy: boolean; upload: (form: FormData) => Promise<boolean>; replacement?: boolean;
}) {
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    if (await upload(new FormData(form))) form.reset()
  }
  return <form className="sc-form" onSubmit={submit}>
    {!replacement && <label>Type de pièce<select name="document_type">
      {Object.entries(kinds).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
    </select></label>}
    <label>{replacement ? 'Fichier de remplacement' : 'Fichier PDF ou DOCX'}
      <input name="file" type="file" required accept=".pdf,.docx" />
    </label>
    <button className="sc-button secondary" disabled={busy}>{replacement ? 'Déposer le remplacement' : 'Déposer la pièce'}</button>
  </form>
}

function DocumentCard({ file, busy, download, extract, replace }: {
  file: AcademicDocument; busy: boolean;
  download: () => Promise<void>; extract: () => Promise<boolean>; replace: (form: FormData) => Promise<boolean>;
}) {
  const canExtract = !file.superseded_at && ['pending', 'failed', 'no_data'].includes(file.academic_status)
  return <li className="sc-equivalence-item">
    <h3>{file.original_name}</h3>
    <p className="sc-hint">{kinds[file.document_type]}{file.superseded_at ? ' · Pièce remplacée' : ''}</p>
    <p>Lecture du document · {file.parse_status ? parseStatus[file.parse_status] : 'En attente'}</p>
    <p>Données académiques · {academicStatus[file.academic_status]}</p>
    {file.diagnostics.length > 0 && <ul className="sc-equivalence-diagnostics">
      {file.diagnostics.map((diagnostic, index) => <li key={diagnostic.code + '/' + index}>
        {diagnostic.page_number ? 'Page ' + diagnostic.page_number + ' · ' : ''}
        {diagnostics[diagnostic.code] ?? 'Une partie du document nécessite une vérification.'}
      </li>)}
    </ul>}
    <div className="sc-actions">
      <button type="button" className="sc-button secondary" disabled={busy} onClick={download}>Télécharger</button>
      {canExtract && <button type="button" className="sc-button" disabled={busy} onClick={extract}>
        {file.academic_status === 'pending' ? 'Extraire les matières' : 'Relancer l’extraction'}
      </button>}
    </div>
    {!file.superseded_at && <details>
      <summary>Remplacer la pièce</summary>
      <FileUpload busy={busy} upload={replace} replacement />
    </details>}
  </li>
}

function SubjectFacts({ subject }: { subject: Subject }) {
  const facts = [
    ['Niveau', subject.level], ['Langue', subject.language], ['Semestre', subject.semester],
    ['Année universitaire', subject.academic_year], ['Coefficient', subject.coefficient],
    ['Cours magistraux (h)', subject.hours?.lecture], ['Travaux dirigés (h)', subject.hours?.tutorial],
    ['Travaux pratiques (h)', subject.hours?.practical],
    ['Résultat', subject.passed == null ? null : subject.passed ? 'Validée' : 'Non validée'],
    ['Mots-clés', subject.keywords.join(', ')],
  ].filter(([, value]) => value != null && value !== '')
  if (!facts.length) return null
  return <details>
    <summary>Voir les informations académiques</summary>
    <dl className="sc-facts">{facts.map(([label, value]) =>
      <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
    )}</dl>
  </details>
}

function DossierEditor({ initial, programs }: { initial: EquivalenceDossier; programs: ProgramSummary[] }) {
  const [dossier, setDossier] = useState(initial)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [editing, setEditing] = useState<'new' | number | null>(null)
  const [reviewedVersion, setReviewedVersion] = useState<number | null>(null)
  const { id, request_version: version } = dossier
  const staleSources = dossier.subjects.some((subject) => subject.sources.some((source) =>
    dossier.documents.some((document) => document.id === source.document_id && document.superseded_at)))

  async function change(label: string, operation: () => Promise<{ data: EquivalenceDossier }>, success: string) {
    setBusy(label)
    setError('')
    setNotice('')
    try {
      const { data } = await operation()
      setDossier(data)
      setNotice(success)
      return true
    } catch (error) {
      setError(message(error))
      return false
    } finally {
      setBusy('')
    }
  }

  async function download(file: AcademicDocument) {
    setBusy('Téléchargement…')
    setError('')
    try {
      const { data } = await equivalenceApi.download(id, file.id)
      const url = URL.createObjectURL(data)
      const link = document.createElement('a')
      link.href = url
      link.download = file.original_name
      document.body.append(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1_000)
    } catch (error) {
      setError(message(error))
    } finally {
      setBusy('')
    }
  }

  async function saveUpload(form: FormData, replacement?: number) {
    const file = form.get('file')
    if (file instanceof File && file.size > 10 * 1024 * 1024) {
      setError('Le fichier ne doit pas dépasser 10 Mio.')
      return false
    }
    return change('Dépôt de la pièce…', () => equivalenceApi.upload(id, version, form, replacement), 'Pièce enregistrée.')
  }

  const blocked = Boolean(busy)
  const activeSubject = dossier.subjects.find((subject) => subject.subject_id === editing)
  return <>
    <div className="sc-equivalence-feedback">
      <p className="sc-hint">{dossier.confirmed_at ? 'Données confirmées' : 'Données à relire'} · Version {version}</p>
      {busy && <p role="status">{busy}</p>}
      {notice && <p className="sc-success" role="status">{notice}</p>}
      {error && <p className="sc-error" role="alert">{error}</p>}
      {error && <button className="sc-button secondary" type="button" disabled={blocked}
        onClick={() => { void change('Actualisation…', () => equivalenceApi.detail(id), 'Dossier actualisé.') }}>Actualiser le dossier</button>}
    </div>
    <DossierForm key={JSON.stringify([dossier.target_program_code, dossier.target_year, dossier.target_track, dossier.candidate_background, dossier.has_reports])}
      dossier={dossier} programs={programs} busy={blocked || editing !== null}
      save={async (target, background) => { await change('Enregistrement…', () => equivalenceApi.update(id, version, target, background), 'Parcours enregistré.') }} />
    <section className="sc-panel">
      <h2>Dépôt des relevés et descriptifs</h2>
      <p className="sc-hint">PDF ou DOCX, 10 Mio par pièce. Vous pouvez également saisir les matières à la main.</p>
      <FileUpload busy={blocked || editing !== null} upload={saveUpload} />
      <ul className="sc-equivalence-list">{dossier.documents.map((file) => <DocumentCard key={file.id} file={file}
        busy={blocked || editing !== null} download={() => download(file)}
        extract={() => change('Extraction en cours…', () => equivalenceApi.extract(id, version, file.id), 'Extraction terminée. Vérifiez les résultats.')}
        replace={(form) => saveUpload(form, file.id)} />)}</ul>
    </section>
    <section className="sc-panel">
      <div className="sc-title-row">
        <h2>Matières étudiées</h2>
        <button className="sc-button" type="button" disabled={blocked || editing !== null} onClick={() => setEditing('new')}>Ajouter une matière</button>
      </div>
      {dossier.subjects.length === 0 && editing === null && <p className="sc-hint">Aucune matière enregistrée.</p>}
      {editing !== null && <EquivalenceSubjectForm key={editing} subject={activeSubject} documents={dossier.documents}
        busy={blocked} onCancel={() => setEditing(null)} onSave={async (fields) => {
          if (await change('Enregistrement…', () => equivalenceApi.saveSubject(id, version, fields, activeSubject?.subject_id), 'Matière enregistrée.')) {
            setEditing(null)
          }
        }} />}
      <ul className="sc-equivalence-list">{dossier.subjects.map((subject) => (
        <li className="sc-equivalence-item" key={subject.subject_id}>
          <h3>{subject.name}</h3>
          <p className="sc-hint">{({ extracted: 'Extraite', corrected: 'Corrigée', manual: 'Saisie manuellement' })[subject.origin]}
            {subject.grade !== null ? ' · Note ' + subject.grade + ' / ' + subject.grade_scale : ''}
            {subject.credits !== null ? ' · ' + subject.credits + ' crédits' +
              (subject.credit_system ? ' (' + creditLabels[subject.credit_system] + ')' : '') : ''}
            {subject.hours?.total != null ? ' · ' + subject.hours.total + ' h' : ''}
          </p>
          {subject.description && <p className="sc-equivalence-excerpt">{subject.description}</p>}
          <SubjectFacts subject={subject} />
          {subject.sources.length > 0 && <ul className="sc-equivalence-sources">{subject.sources.map((source) => {
            const file = dossier.documents.find((document) => document.id === source.document_id)
            return <li key={source.document_id + '/' + source.page_number}>
              <span>{file?.original_name ?? 'Pièce indisponible'}{source.page_number ? ' · page ' + source.page_number : ''}
                {file?.superseded_at ? ' · Pièce remplacée' : ''}</span>
            </li>
          })}</ul>}
          {subject.evidence.length > 0 && <details>
            <summary>Voir les données d’origine</summary>
            {subject.evidence.map((item) => <dl key={item.document_id + '/' + item.page_number} className="sc-facts">
              {Object.entries(item.snippets).filter(([key]) => !key.endsWith('_label')).map(([key, value]) => (
                <div key={key}><dt>{evidenceLabels[key] ?? key}</dt><dd className="sc-equivalence-excerpt">{value}</dd></div>
              ))}
            </dl>)}
          </details>}
          <div className="sc-actions">
            <button className="sc-button secondary" type="button" disabled={blocked || editing !== null}
              onClick={() => setEditing(subject.subject_id)}>Corriger</button>
            <button className="sc-button secondary" type="button" disabled={blocked || editing !== null}
              onClick={() => { void change('Suppression…', () => equivalenceApi.removeSubject(id, version, subject.subject_id), 'Matière supprimée.') }}>Retirer</button>
          </div>
        </li>
      ))}</ul>
    </section>
    {!dossier.confirmed_at && <section className="sc-panel">
      <h2>Confirmation de la relecture</h2>
      {staleSources && <p className="sc-hint">Mettez à jour les références aux pièces remplacées avant de confirmer.</p>}
      <label className="sc-check">
        <input type="checkbox" checked={reviewedVersion === version} onChange={(event) => setReviewedVersion(event.target.checked ? version : null)} />
        J’ai relu les matières et je confirme les données de cette version.
      </label>
      <div className="sc-actions"><button className="sc-button" type="button"
        disabled={blocked || editing !== null || staleSources || !dossier.subjects.length || reviewedVersion !== version}
        onClick={() => { void change('Confirmation…', () => equivalenceApi.confirm(id, version), 'Données relues et confirmées.') }}>Confirmer les données relues</button></div>
    </section>}
    <CandidateEquivalenceReports dossier={dossier} busy={blocked || editing !== null}
      onGenerated={() => setDossier((current) => ({ ...current, has_reports: true }))} />
  </>
}

export default function CandidateEquivalencePage() {
  const { id } = useParams()
  const [programs, setPrograms] = useState<ProgramSummary[] | null>(null)
  const [dossier, setDossier] = useState<EquivalenceDossier | null>(null)
  const [catalogError, setCatalogError] = useState('')
  const [dossierError, setDossierError] = useState('')
  const [retry, setRetry] = useState(0)
  const isNew = id === 'nouvelle'
  const requestId = id && /^[1-9]\d*$/.test(id) && Number.isSafeInteger(Number(id)) ? Number(id) : null
  const current = dossier?.id === requestId ? dossier : null

  useEffect(() => {
    const controller = new AbortController()
    catalogApi.list({ level: 'ingenieur', limit: 100 }, controller.signal)
      .then(({ data }) => setPrograms(data.items))
      .catch((error: unknown) => { if (!controller.signal.aborted) setCatalogError(message(error)) })
    return () => controller.abort()
  }, [retry])

  useEffect(() => {
    if (!requestId) return
    const controller = new AbortController()
    equivalenceApi.detail(requestId, controller.signal)
      .then(({ data }) => setDossier(data))
      .catch((error: unknown) => { if (!controller.signal.aborted) setDossierError(message(error)) })
    return () => controller.abort()
  }, [requestId, retry])

  return <CandidateShell>
    <Link className="sc-back" to="/candidate">← Mon espace</Link>
    <h1>{isNew ? 'Nouvelle demande d’équivalence' : 'Dossier d’équivalence'}</h1>
    <div className="sc-equivalence-page">
      {catalogError && !isNew && <p className="sc-hint" role="status">Catalogue indisponible. Vous pouvez poursuivre la relecture du dossier.</p>}
      <LoadState
        loading={isNew ? !programs && !catalogError : !!requestId && !current && !dossierError}
        error={isNew ? catalogError : dossierError || (!requestId ? 'Ce dossier est introuvable.' : '')}
        retry={() => { setCatalogError(''); setDossierError(''); setRetry((value) => value + 1) }}>
        {isNew && programs && <NewDossier programs={programs} />}
        {!isNew && current && <DossierEditor key={current.id} initial={current} programs={programs ?? []} />}
      </LoadState>
    </div>
  </CandidateShell>
}
