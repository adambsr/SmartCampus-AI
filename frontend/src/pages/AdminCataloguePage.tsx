import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { StaffShell } from '../components/shared/StaffShell'
import { LoadState } from '../components/shared/LoadState'
import { Modal } from '../components/shared/Modal'
import { ManagementForm } from '../components/shared/ManagementForm'
import { lifecycleFields, type EditorField } from '../lib/management-fields'
import { apiClient } from '../services/api/client'
import { managementError, publicationLabels } from '../services/api/management'
import { StudyPlanEditor } from '../components/shared/StudyPlanEditor'

type Row = Record<string, unknown>
type Program = Row & { code: string; id: number; name: string; institution: string; revision: number; publication_status: string; admission: Row | null; tariffs: Row[]; specializations: Row[]; pathways: Row[]; study_plans: Row[] }
const base = '/api/v1/admin/catalogue'
const levels = { prepa: 'Prépa', licence: 'Licence', ingenieur: 'Ingénieur', mastere: 'Mastère', mba: 'MBA', architecture: 'Architecture' }
const programFields: EditorField[] = [
  { key: 'name', label: 'Nom de la formation', required: true }, { key: 'level', label: 'Niveau', options: levels }, { key: 'program_type', label: 'Type de diplôme' }, { key: 'field', label: 'Domaine' },
  { key: 'duration_years', label: 'Durée en années', type: 'number', min: 1, max: 7 }, { key: 'credits', label: 'Crédits', type: 'number', min: 0, max: 1000 }, { key: 'teaching_language', label: 'Langue d’enseignement', required: true }, { key: 'start_month', label: 'Mois de rentrée confirmé (1 à 12)', type: 'number', min: 1, max: 12 },
  { key: 'description', label: 'Description', type: 'textarea' }, { key: 'key_modules', label: 'Exemples de modules (non exhaustifs)', type: 'list' }, { key: 'career_outcomes', label: 'Débouchés', type: 'list' }, { key: 'labels', label: 'Labels', type: 'list' }, ...lifecycleFields,
]
const admissionFields: EditorField[] = [
  { key: 'entry_level', label: 'Niveau d’entrée', options: { bac: 'Baccalauréat', 'bac+2': 'Bac + 2', licence: 'Licence', master: 'Master' } }, { key: 'min_average', label: 'Moyenne minimale publiée', type: 'decimal', min: 0, max: 20 },
  { key: 'selection_steps', label: 'Étapes de sélection', type: 'list' }, { key: 'required_documents', label: 'Documents requis', type: 'list' }, { key: 'language_requirement', label: 'Exigences linguistiques' }, { key: 'notes', label: 'Précisions', type: 'textarea' },
  ...['bac_section', 'prepa_track', 'licence_specialty', 'diploma'].map((key) => ({ key, label: ({ bac_section: 'Sections du bac acceptées', prepa_track: 'Filières de prépa acceptées', licence_specialty: 'Spécialités de licence acceptées', diploma: 'Diplômes acceptés' } as Record<string, string>)[key], type: 'list' as const })), ...lifecycleFields,
]
const tariffFields: EditorField[] = [
  { key: 'academic_year', label: 'Année universitaire', required: true }, { key: 'student_category', label: 'Catégorie étudiante', options: { national: 'Nationaux', international: 'Internationaux' } }, { key: 'amount', label: 'Montant', type: 'decimal', required: true, min: 0 }, { key: 'currency', label: 'Devise explicitement identifiée', required: true }, { key: 'period', label: 'Période', options: { month: 'Mois', year: 'Année', total: 'Total' } }, { key: 'installments', label: 'Nombre de versements', type: 'number', min: 1, max: 100 }, { key: 'is_confirmed', label: 'Montant et applicabilité vérifiés', type: 'checkbox' }, { key: 'notes', label: 'Conditions et réserves', type: 'textarea' }, ...lifecycleFields,
]
export default function AdminCataloguePage({ create = false }: { create?: boolean }) {
  const { code } = useParams(); const navigate = useNavigate()
  const [rows, setRows] = useState<Program[]>([]); const [total, setTotal] = useState(0); const [program, setProgram] = useState<Program | null>(null)
  const [query, setQuery] = useState(''); const [offset, setOffset] = useState(0); const [attempt, setAttempt] = useState(0)
  const [loading, setLoading] = useState(!create); const [error, setError] = useState(''); const [notice, setNotice] = useState('')
  const [editor, setEditor] = useState<{ kind: string; value: Row } | null>(null)
  const [institution, setInstitution] = useState('IIT'); const [institutionData, setInstitutionData] = useState<{ campaigns: Row[]; fee_rules: Row[] } | null>(null)
  useEffect(() => {
    if (create) return
    let active = true
    apiClient.getAuthenticated<Program | { total: number; items: Program[] }>(code ? `${base}/programs/${code}` : `${base}/programs?${query}&limit=20&offset=${offset}`).then(({ data }) => { if (!active) return; if ('items' in data && Array.isArray(data.items)) { setRows(data.items); setTotal(Number(data.total)) } else setProgram(data as Program) }).catch((e) => { if (active) setError(managementError(e)) }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [create, code, query, offset, attempt])
  useEffect(() => {
    if (code || create) return
    let active = true
    apiClient.getAuthenticated<{ campaigns: Row[]; fee_rules: Row[] }>(`${base}/institutions/${institution}`).then(({ data }) => { if (active) setInstitutionData(data) }).catch((e) => { if (active) setError(managementError(e)) })
    return () => { active = false }
  }, [code, create, institution, attempt])
  async function save(kind: string, body: Row) {
    setError(''); setNotice('')
    if (kind === 'program') {
      const { data } = create ? await apiClient.postAuthenticated<Program>(`${base}/programs`, body) : await apiClient.patchAuthenticated<Program>(`${base}/programs/${code}`, { ...body, expected_revision: program?.revision })
      setProgram(data); if (create) navigate(`/staff/catalogue/${data.code}`)
    } else if (kind === 'campaigns' || kind === 'fee-rules') {
      const id = editor?.value.id
      const response = kind === 'fee-rules' && id ? await apiClient.patchAuthenticated(`${base}/institutions/${institution}/fee-rules/${id}`, { ...body, expected_revision: editor?.value.revision }) : await apiClient.postAuthenticated(`${base}/institutions/${institution}/${kind}`, { ...body, ...(editor?.value.revision ? { expected_revision: editor.value.revision } : {}) })
      setInstitutionData(response.data as typeof institutionData)
    } else {
      if (kind === 'admission') {
        const backgrounds = ['bac_section', 'prepa_track', 'licence_specialty', 'diploma'].flatMap((key) => (body[key] as string[]).map((value) => ({ kind: key, value })))
        for (const key of ['bac_section', 'prepa_track', 'licence_specialty', 'diploma']) delete body[key]
        body.accepted_backgrounds = backgrounds
      }
      if (kind === 'specializations' && editor?.value.id) body.id = editor.value.id
      setProgram((await apiClient.postAuthenticated<Program>(`${base}/programs/${code}/${kind}`, { ...body, expected_revision: program?.revision })).data)
    }
    setEditor(null); setNotice('Modification enregistrée.'); setAttempt((n) => n + 1)
  }
  function admissionInitial() {
    const current = program?.admission ?? {}; const backgrounds = (current.accepted_backgrounds ?? []) as { kind: string; value: string }[]
    return { ...current, ...Object.fromEntries(['bac_section', 'prepa_track', 'licence_specialty', 'diploma'].map((key) => [key, backgrounds.filter((b) => b.kind === key).map((b) => b.value)])) }
  }
  function filter(e: FormEvent<HTMLFormElement>) { e.preventDefault(); setQuery(new URLSearchParams([...new FormData(e.currentTarget).entries()].filter(([, v]) => Boolean(v)) as [string, string][]).toString()); setOffset(0); setLoading(true); setError(''); setAttempt((n) => n + 1) }
  let fields: EditorField[] = []
  if (editor) fields = editor.kind === 'program' ? programFields : editor.kind === 'admission' ? admissionFields : editor.kind === 'tariffs' ? tariffFields : editor.kind === 'specializations' ? [{ key: 'name', label: 'Nom de la spécialisation', required: true }, { key: 'description', label: 'Description', type: 'textarea' }] : editor.kind === 'pathways' ? [{ key: 'to_program_code', label: 'Code de la formation de destination', required: true }, { key: 'condition', label: 'Conditions de la passerelle', type: 'textarea' }] : editor.kind === 'campaigns' ? [{ key: 'academic_year', label: 'Année universitaire', required: true }, { key: 'status', label: 'État de campagne', options: { planned: 'Prévue', open: 'Ouverte', closed: 'Fermée' } }, { key: 'opens_at', label: 'Ouverture', type: 'date' }, { key: 'closes_at', label: 'Clôture', type: 'date' }, { key: 'source_url', label: 'Source officielle des dates', type: 'url' }] : [{ key: 'rule', label: 'Règle tarifaire', type: 'textarea', required: true }, { key: 'percent', label: 'Pourcentage (facultatif)', type: 'decimal', min: 0, max: 100 }, ...lifecycleFields]
  return <StaffShell><p className="sc-eyebrow">Administration académique</p><h1>{create ? 'Nouvelle formation' : program && code ? program.name : 'Formations et tarifs'}</h1><p>Les informations publiées sont utilisées par le catalogue, l’orientation et les démarches. Les identifiants et références historiques sont conservés.</p>{notice && <p className="sc-success" role="status">{notice}</p>}
    {create ? <section className="sc-panel"><ManagementForm fields={[{ key: 'code', label: 'Code stable de la formation', required: true }, { key: 'institution', label: 'Établissement', options: { IIT: 'IIT', ISB: 'ISB' } }, ...programFields]} initial={{ teaching_language: 'fr' }} save={(body) => save('program', body)} label="Créer le brouillon" /></section> : <LoadState loading={loading} error={error} retry={() => { setLoading(true); setError(''); setAttempt((n) => n + 1) }}>
      {!code && <><Link className="sc-button" to="/staff/catalogue/new">Ajouter une formation</Link><form className="sc-panel sc-filter-grid" onSubmit={filter}><label>Rechercher<input name="q" minLength={2} /></label><label>Établissement<select name="institution"><option value="">Tous</option><option>IIT</option><option>ISB</option></select></label><label>Publication<select name="publication_status"><option value="">Tous</option>{Object.entries(publicationLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label><button className="sc-button">Filtrer</button></form><p>{total} formation(s)</p><ul className="sc-management-list">{rows.map((p) => <li className="sc-panel" key={p.code}><Link to={`/staff/catalogue/${p.code}`} onClick={() => setLoading(true)}><strong>{p.name}</strong></Link><p>{p.code} · {p.institution} · {publicationLabels[p.publication_status]}</p></li>)}</ul>{!rows.length && <p>Aucune formation trouvée.</p>}<div className="sc-actions"><button className="sc-button secondary" disabled={!offset} onClick={() => { setOffset(offset - 20); setLoading(true) }}>Précédent</button><button className="sc-button secondary" disabled={offset + rows.length >= total} onClick={() => { setOffset(offset + 20); setLoading(true) }}>Suivant</button></div><section className="sc-panel"><h2>Campagnes et règles de frais</h2><label>Établissement<select value={institution} onChange={(e) => { setInstitution(e.target.value); setInstitutionData(null) }}><option>IIT</option><option>ISB</option></select></label>{institutionData ? <><h3>Campagnes</h3>{institutionData.campaigns.map((row) => <p key={String(row.id)}>{String(row.academic_year)} · {({ planned: 'Prévue', open: 'Ouverte', closed: 'Fermée' } as Record<string, string>)[String(row.status)]} <button className="sc-button secondary" onClick={() => setEditor({ kind: 'campaigns', value: row })}>Modifier la campagne</button></p>)}<button className="sc-button secondary" onClick={() => setEditor({ kind: 'campaigns', value: {} })}>Ajouter une campagne</button><h3>Règles tarifaires</h3>{institutionData.fee_rules.map((row) => <p key={String(row.id)}>{String(row.rule)} <button className="sc-button secondary" onClick={() => setEditor({ kind: 'fee-rules', value: row })}>Modifier la règle</button></p>)}<button className="sc-button secondary" onClick={() => setEditor({ kind: 'fee-rules', value: {} })}>Ajouter une règle</button></> : <p>Chargement des paramètres…</p>}</section></>}
      {code && program && <><Link className="sc-back" to="/staff/catalogue" onClick={() => { setProgram(null); setLoading(true) }}>← Toutes les formations</Link><section className="sc-panel"><h2>Informations publiées</h2><p>{program.code} · {program.institution} · {publicationLabels[program.publication_status]} · Révision {program.revision}</p><p>{String(program.description ?? 'Description non renseignée.')}</p><button className="sc-button" onClick={() => setEditor({ kind: 'program', value: program })}>Modifier la formation</button></section><section className="sc-panel"><h2>Prérequis et admission</h2><p>{program.admission ? `Niveau d’entrée : ${program.admission.entry_level}` : 'Conditions non renseignées.'}</p><button className="sc-button secondary" onClick={() => setEditor({ kind: 'admission', value: admissionInitial() })}>Modifier les conditions</button></section><section className="sc-panel"><h2>Spécialisations et passerelles</h2>{program.specializations.map((row) => <p key={String(row.id)}>{String(row.name)} <button className="sc-button secondary" onClick={() => setEditor({ kind: 'specializations', value: row })}>Modifier la spécialisation</button></p>)}<button className="sc-button secondary" onClick={() => setEditor({ kind: 'specializations', value: {} })}>Ajouter une spécialisation</button>{program.pathways.map((row) => <p key={String(row.id)}>{String(row.to_program_code)} · {String(row.condition ?? '')} <button className="sc-button secondary" onClick={() => setEditor({ kind: 'pathways', value: row })}>Modifier la passerelle</button></p>)}<button className="sc-button secondary" onClick={() => setEditor({ kind: 'pathways', value: {} })}>Ajouter une passerelle</button></section><section className="sc-panel"><h2>Tarifs existants</h2><p><Link to="/staff/payments">Gérer les barèmes et échéanciers détaillés</Link></p>{program.tariffs.map((row) => <p key={String(row.id)}>{String(row.academic_year)} · {row.student_category === 'national' ? 'Nationaux' : 'Internationaux'} · {String(row.amount)} {String(row.currency)} · {publicationLabels[String(row.publication_status)]} <button className="sc-button secondary" onClick={() => setEditor({ kind: 'tariffs', value: row })}>Modifier le tarif</button></p>)}<button className="sc-button secondary" onClick={() => setEditor({ kind: 'tariffs', value: {} })}>Ajouter un tarif</button></section><StudyPlanEditor code={code} revision={program.revision} plans={program.study_plans} saved={(p) => { setProgram(p as Program); setNotice('Plan enregistré.') }} /></>}
    </LoadState>}
    {editor && <Modal title="Modifier les informations académiques" close={() => setEditor(null)}><ManagementForm key={`${editor.kind}-${program?.revision}`} fields={fields} initial={editor.value} save={(body) => save(editor.kind, body)} label="Confirmer et enregistrer" /></Modal>}
  </StaffShell>
}
