import { useState } from 'react'
import type { FormEvent } from 'react'
import type { AcademicDocument, CreditSystem, Source, Subject, SubjectFields } from '../../services/api/equivalence'
import { optionalNumber, optionalText } from './equivalence-form-values'

const hourFields = [
  { key: 'total', label: 'Volume horaire total' },
  { key: 'lecture', label: 'Cours magistraux (h)' },
  { key: 'tutorial', label: 'Travaux dirigés (h)' },
  { key: 'practical', label: 'Travaux pratiques (h)' },
] as const

export function EquivalenceSubjectForm({ subject, documents, busy, onSave, onCancel }: Readonly<{
  subject?: Subject
  documents: AcademicDocument[]
  busy: boolean
  onSave: (data: SubjectFields) => Promise<void>
  onCancel: () => void
}>) {
  const [sources, setSources] = useState<Source[]>(subject?.sources ?? [])
  const [newDocument, setNewDocument] = useState('')
  const [page, setPage] = useState('')
  const [error, setError] = useState('')
  const selected = documents.find((document) => document.id === Number(newDocument))
  const hasStaleSources = sources.some((source) =>
    !documents.some((document) => document.id === source.document_id && !document.superseded_at))

  function addSource() {
    if (!selected) return
    const pageNumber = page ? Number(page) : null
    if (pageNumber !== null && (!Number.isInteger(pageNumber) || pageNumber < 1 || pageNumber > (selected.page_count ?? 0))) {
      setError('Saisissez un numéro de page valide.')
      return
    }
    if (sources.some((source) => source.document_id === selected.id && source.page_number === pageNumber)) {
      setError('Cette référence est déjà présente.')
      return
    }
    setSources([...sources, { document_id: selected.id, document_type: selected.document_type, page_number: pageNumber }])
    setNewDocument('')
    setPage('')
    setError('')
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const grade = optionalNumber(form, 'grade')
    const gradeScale = optionalNumber(form, 'grade_scale')
    const credits = optionalNumber(form, 'credits')
    const system = optionalText(form, 'credit_system') as CreditSystem | null
    if ((grade === null) !== (gradeScale === null) || (grade !== null && gradeScale !== null && grade > gradeScale)) {
      setError('Saisissez la note et son barème ensemble. La note doit être comprise dans le barème.')
      return
    }
    if (credits !== null && !system) {
      setError('Indiquez le système correspondant aux crédits.')
      return
    }
    setError('')
    const hours = {
      total: optionalNumber(form, 'total'),
      lecture: optionalNumber(form, 'lecture'),
      tutorial: optionalNumber(form, 'tutorial'),
      practical: optionalNumber(form, 'practical'),
    }
    const passed = optionalText(form, 'passed')
    await onSave({
      name: optionalText(form, 'name') ?? '',
      language: optionalText(form, 'language'),
      level: optionalText(form, 'level'),
      semester: optionalNumber(form, 'semester'),
      academic_year: optionalText(form, 'academic_year'),
      hours: Object.values(hours).some((value) => value !== null) ? hours : null,
      credits, credit_system: system, grade, grade_scale: gradeScale,
      coefficient: optionalNumber(form, 'coefficient'),
      passed: passed === null ? null : passed === 'true',
      description: optionalText(form, 'description'),
      keywords: (optionalText(form, 'keywords') ?? '').split(',').map((word) => word.trim()).filter(Boolean),
      sources,
    })
  }

  return <form className="sc-form sc-equivalence-editor" onSubmit={submit}>
    <h3>{subject ? 'Corriger la matière' : 'Ajouter une matière'}</h3>
    <label>Nom original de la matière<input name="name" required maxLength={300} defaultValue={subject?.name} /></label>
    <div className="sc-equivalence-fields">
      <label>Niveau<input name="level" maxLength={20} defaultValue={subject?.level ?? ''} /></label>
      <label>Langue<input name="language" maxLength={10} defaultValue={subject?.language ?? ''} /></label>
      <label>Semestre<input name="semester" type="number" min="1" max="12" defaultValue={subject?.semester ?? ''} /></label>
      <label>Année universitaire<input name="academic_year" placeholder="2025-2026" pattern="[0-9]{4}-[0-9]{4}" defaultValue={subject?.academic_year ?? ''} /></label>
      {hourFields.map(({ key, label }) => <label key={key}>{label}
        <input name={key} type="number" min="0" step="any" defaultValue={subject?.hours?.[key] ?? ''} />
      </label>)}
      <label>Crédits<input name="credits" type="number" min="0" step="any" defaultValue={subject?.credits ?? ''} /></label>
      <label>Système de crédits<select name="credit_system" defaultValue={subject?.credit_system ?? ''}>
        <option value="">Non renseigné</option><option value="ects">ECTS</option><option value="tn_lmd">LMD tunisien</option>
        <option value="us_credit_hours">Crédits américains</option><option value="other">Autre système identifié</option>
      </select></label>
      <label>Note<input name="grade" type="number" min="0" step="any" defaultValue={subject?.grade ?? ''} /></label>
      <label>Barème<input name="grade_scale" type="number" min="0.0001" step="any" defaultValue={subject?.grade_scale ?? ''} /></label>
      <label>Coefficient<input name="coefficient" type="number" min="0" step="any" defaultValue={subject?.coefficient ?? ''} /></label>
      <label>Résultat<select name="passed" defaultValue={subject?.passed == null ? '' : String(subject.passed)}>
        <option value="">Non renseigné</option><option value="true">Validée</option><option value="false">Non validée</option>
      </select></label>
    </div>
    <label>Descriptif<textarea name="description" maxLength={20_000} defaultValue={subject?.description ?? ''} /></label>
    <label>Mots-clés séparés par des virgules<input name="keywords" defaultValue={subject?.keywords.join(', ') ?? ''} /></label>
    <fieldset className="sc-equivalence-fieldset">
      <legend>Pièces de référence</legend>
      {sources.length > 0 && <ul className="sc-equivalence-sources">{sources.map((source) => {
        const document = documents.find((item) => item.id === source.document_id)
        return <li key={source.document_id + '/' + source.page_number}>
          <span>{document?.original_name ?? 'Pièce indisponible'}{source.page_number ? ' · page ' + source.page_number : ''}
            {document?.superseded_at ? ' · Pièce remplacée' : ''}</span>
          <button className="sc-button secondary" type="button" disabled={busy}
            onClick={() => setSources(sources.filter((item) => item !== source))}>Retirer la référence</button>
        </li>
      })}</ul>}
      {documents.some((document) => !document.superseded_at) && <div className="sc-equivalence-fields">
        <label>Pièce à associer<select value={newDocument} onChange={(event) => { setNewDocument(event.target.value); setPage('') }}>
          <option value="">Choisir une pièce</option>
          {documents.filter((document) => !document.superseded_at).map((document) =>
            <option key={document.id} value={document.id}>{document.original_name}</option>)}
        </select></label>
        {!!selected?.page_count && <label>Page facultative<input type="number" min="1" max={selected.page_count}
          value={page} onChange={(event) => setPage(event.target.value)} /></label>}
        <button className="sc-button secondary" type="button" disabled={!selected || busy || sources.length >= 20}
          onClick={addSource}>Associer la pièce</button>
      </div>}
    </fieldset>
    {hasStaleSources && <p className="sc-hint">Retirez ou remplacez les références aux anciennes pièces pour enregistrer.</p>}
    {error && <p className="sc-error" role="alert">{error}</p>}
    <div className="sc-actions">
      <button className="sc-button" type="submit" disabled={busy || hasStaleSources}>Enregistrer la matière</button>
      <button className="sc-button secondary" type="button" disabled={busy} onClick={onCancel}>Annuler</button>
    </div>
  </form>
}
