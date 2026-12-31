import { DocumentIndexing } from '../components/shared/DocumentIndexing'
import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { StaffShell } from '../components/shared/StaffShell'
import { Modal } from '../components/shared/Modal'
import { LoadState } from '../components/shared/LoadState'
import { documentsApi, indexLabel, documentTypes, downloadDocument, managementError, publicationLabels, type OfficialDocument } from '../services/api/management'

function Metadata({ doc, upload = false }: { doc?: OfficialDocument; upload?: boolean }) {
  return <><label>Titre<input name="title" defaultValue={doc?.title} minLength={3} maxLength={300} required /></label>
    <label>Catégorie<select name="document_type" defaultValue={doc?.document_type}>{Object.entries(documentTypes).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
    {upload && <label>Établissement<select name="institution"><option>IIT</option><option>ISB</option></select></label>}
    <label>Code de formation (facultatif)<input name="program_code" maxLength={40} defaultValue={doc?.program_code ?? ''} /></label>
    <label>Langue<input name="language" maxLength={10} defaultValue={doc?.language ?? 'fr'} /></label>
    <label>Année universitaire (facultative)<input name="academic_year" placeholder="2026-2027" pattern="[0-9]{4}-[0-9]{4}" defaultValue={doc?.academic_year ?? ''} /></label>
    {upload && <label>Fichier PDF ou DOCX<input type="file" name="file" accept=".pdf,.docx" required /><small>10 Mo maximum par défaut. Le serveur valide le contenu et sa limite configurée.</small></label>}</>
}

export default function AdminDocumentsPage() {
  const { id } = useParams(); const navigate = useNavigate()
  const [items, setItems] = useState<OfficialDocument[]>([]); const [total, setTotal] = useState(0)
  const [doc, setDoc] = useState<OfficialDocument | null>(null)
  const [filters, setFilters] = useState({ q: '', institution: '', document_type: '', publication_status: '' })
  const [query, setQuery] = useState(''); const [offset, setOffset] = useState(0); const [attempt, setAttempt] = useState(0)
  const [loading, setLoading] = useState(true); const [error, setError] = useState(''); const [busy, setBusy] = useState(false)
  const [modal, setModal] = useState<'upload' | 'edit' | 'versions' | 'publish' | 'withdraw' | null>(null)
  useEffect(() => {
    let active = true
    const call = id ? documentsApi.detail(id) : documentsApi.list(new URLSearchParams(`${query}${query ? '&' : ''}limit=20&offset=${offset}`))
    call.then(({ data }) => { if (!active) return; if ('items' in data) { setItems(data.items); setTotal(data.total) } else setDoc(data) }).catch((e) => { if (active) setError(managementError(e)) }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [id, query, offset, attempt])
  useEffect(() => {
    if (id || !items.some((item) => ['pending', 'running'].includes(item.indexing?.latest_job?.status ?? ''))) return
    const timer = setInterval(() => setAttempt((n) => n + 1), 5000)
    return () => clearInterval(timer)
  }, [id, items])
  function refresh() { setLoading(true); setError(''); setAttempt((n) => n + 1) }
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); if (busy) return; setBusy(true); setError('')
    const form = new FormData(e.currentTarget)
    try {
      if (modal === 'upload') {
        for (const key of ['program_code', 'academic_year', 'language']) if (!form.get(key)) form.delete(key)
        const { data } = await documentsApi.upload(form); setDoc(data); navigate(`/staff/documents/${data.id}`)
      } else if (id && modal === 'edit') {
        const body = Object.fromEntries([...form.entries()].map(([key, value]) => [key, value || null])); setDoc((await documentsApi.update(id, body)).data)
      } else if (id && modal) setDoc((await documentsApi.action(id, modal, modal === 'versions' ? form : undefined)).data)
      setModal(null); refresh()
    } catch (e) { setError(managementError(e)) } finally { setBusy(false) }
  }
  return <StaffShell><p className="sc-eyebrow">Administration documentaire</p><h1>{id ? 'Document officiel' : 'Documents et sources'}</h1>
    <p>Les fichiers et leurs versions sont conservés. La publication et le traitement vectoriel sont deux états distincts.</p>
    {id ? <Link className="sc-back" to="/staff/documents" onClick={() => { setDoc(null); setLoading(true) }}>← Tous les documents</Link> : <><button className="sc-button" onClick={() => setModal('upload')}>Importer un document</button><form className="sc-panel sc-filter-grid" onSubmit={(e) => { e.preventDefault(); setQuery(new URLSearchParams(Object.entries(filters).filter(([, v]) => v)).toString()); setOffset(0); setLoading(true); setError(''); setAttempt((n) => n + 1) }}><label>Rechercher<input minLength={2} value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} /></label><label>Établissement<select value={filters.institution} onChange={(e) => setFilters({ ...filters, institution: e.target.value })}><option value="">Tous</option><option>IIT</option><option>ISB</option></select></label><label>Catégorie<select value={filters.document_type} onChange={(e) => setFilters({ ...filters, document_type: e.target.value })}><option value="">Toutes</option>{Object.entries(documentTypes).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label><label>Publication<select value={filters.publication_status} onChange={(e) => setFilters({ ...filters, publication_status: e.target.value })}><option value="">Tous les états</option>{Object.entries(publicationLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label><button className="sc-button">Filtrer</button></form></>}
    {error && <p className="sc-error" role="alert">{error}</p>}
    <LoadState loading={loading} error={!modal ? error : ''} retry={refresh} empty={!id && !items.length ? 'Aucun document trouvé.' : undefined}>
      {id && doc && <><section className="sc-panel"><h2>{doc.title}</h2><p>{doc.institution} · {documentTypes[doc.document_type]} · Version {doc.version} · {publicationLabels[doc.publication_status]}</p><p>Extraction : {({ active: 'Disponible', needs_ocr: 'Reconnaissance optique nécessaire', archived: 'Archivé' } as Record<string, string>)[doc.processing_status] ?? 'État inconnu'}</p><p>Formation : {doc.program_code ?? 'Non associée'} · Année : {doc.academic_year ?? 'Non précisée'}</p>{doc.source_url && /^https?:\/\//i.test(doc.source_url) && <p><a href={doc.source_url} target="_blank" rel="noreferrer">Source d’origine</a></p>}<div className="sc-actions"><button className="sc-button secondary" onClick={() => setModal('edit')}>Modifier les informations</button><button className="sc-button secondary" disabled={doc.publication_status === 'withdrawn'} onClick={() => setModal('versions')}>Nouvelle version</button><button className="sc-button" onClick={() => setModal(doc.publication_status === 'published' ? 'withdraw' : 'publish')}>{doc.publication_status === 'published' ? 'Retirer la publication' : 'Publier'}</button></div></section><section className="sc-panel"><h2>Versions conservées</h2>{doc.files?.length ? <ul className="sc-simple-list">{doc.files.map((file) => <li key={file.version}><span>Version {file.version} · {file.original_name} · {new Date(file.uploaded_at).toLocaleString('fr-FR')}</span><button className="sc-button secondary" onClick={() => downloadDocument(id, file.version).catch((e) => setError(managementError(e)))}>Télécharger la version {file.version}</button></li>)}</ul> : <p>Aucun fichier déposé ; ce document provient du contenu collecté.</p>}</section><DocumentIndexing id={id} refresh={doc.updated_at} /></>}
      {!id && <><p>{total} document(s)</p><ul className="sc-management-list">{items.map((item) => <li className="sc-panel" key={item.id}><h2><Link to={`/staff/documents/${item.id}`} onClick={() => setLoading(true)}>{item.title}</Link></h2><p>{item.institution} · {documentTypes[item.document_type]} · Version {item.version} · {publicationLabels[item.publication_status]}</p><p>{item.indexing ? `${indexLabel(item.indexing.latest_job)} ? ${item.indexing.indexed_passages} passage(s) stock?(s)` : 'Suivi indisponible'}</p></li>)}</ul><div className="sc-actions"><button className="sc-button secondary" disabled={!offset} onClick={() => { setOffset(Math.max(0, offset - 20)); setLoading(true) }}>Précédent</button><button className="sc-button secondary" disabled={offset + items.length >= total} onClick={() => { setOffset(offset + 20); setLoading(true) }}>Suivant</button></div></>}
    </LoadState>
    {modal && <Modal title={{ upload: 'Importer un document', edit: 'Modifier le document', versions: 'Déposer une nouvelle version', publish: 'Confirmer la publication', withdraw: 'Confirmer le retrait' }[modal]} close={() => { if (!busy) { setModal(null); setError('') } }}><form className="sc-form" onSubmit={save}>{modal === 'upload' || modal === 'edit' ? <Metadata doc={modal === 'edit' ? doc ?? undefined : undefined} upload={modal === 'upload'} /> : modal === 'versions' ? <><p>Une version d’un document publié remplacera immédiatement sa version courante pour le traitement.</p><label>Fichier PDF ou DOCX<input type="file" name="file" accept=".pdf,.docx" required /></label></> : <p>{modal === 'publish' ? 'Ce document pourra alimenter les réponses après traitement, sous réserve de la politique des sources.' : 'Ce document sera exclu des nouvelles recherches. Ses versions et son historique seront conservés.'}</p>}{error && <p role="alert" className="sc-error">{error}</p>}<button className="sc-button" disabled={busy}>{busy ? 'Enregistrement…' : 'Confirmer'}</button></form></Modal>}
  </StaffShell>
}
