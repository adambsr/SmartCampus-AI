import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { LoadState } from './LoadState'
import { equivalenceApi, type EquivalenceSummary } from '../../services/api/equivalence'

const pageSize = 20

export function CandidateEquivalences() {
  const [page, setPage] = useState(0)
  const [retry, setRetry] = useState(0)
  const [result, setResult] = useState<{ items: EquivalenceSummary[]; total: number } | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    equivalenceApi.list(pageSize, page * pageSize, controller.signal)
      .then(({ data }) => setResult(data))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setError(error instanceof Error ? error.message : 'Dossiers indisponibles.')
      })
    return () => controller.abort()
  }, [page, retry])

  function changePage(next: number) {
    setResult(null)
    setPage(next)
  }

  return <section className="sc-panel sc-candidate-equivalences">
    <div className="sc-title-row">
      <h2>Mes demandes d’équivalence</h2>
      <Link className="sc-button" to="/candidate/equivalences/nouvelle">Nouvelle demande</Link>
    </div>
    <LoadState loading={result === null && !error} error={error}
      empty={result?.items.length === 0 ? 'Aucune demande d’équivalence.' : undefined}
      retry={() => { setError(''); setRetry((value) => value + 1) }}>
      <ul className="sc-simple-list">{result?.items.map((item) => <li key={item.id}>
        <div>
          <strong>{item.target_program_name}</strong>
          <div><span>{item.target_institution} · {item.confirmed_at ? 'Données confirmées' : 'À relire'}</span></div>
        </div>
        <Link to={'/candidate/equivalences/' + item.id}>Ouvrir</Link>
      </li>)}</ul>
      {result && result.total > pageSize && <div className="sc-actions">
        <button type="button" className="sc-button secondary" disabled={page === 0} onClick={() => changePage(page - 1)}>Précédent</button>
        <button type="button" className="sc-button secondary" disabled={(page + 1) * pageSize >= result.total} onClick={() => changePage(page + 1)}>Suivant</button>
      </div>}
    </LoadState>
  </section>
}
