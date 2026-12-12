import { useEffect, useState } from 'react'
import { equivalenceApi, type EquivalenceDossier, type ReportDetail, type ReportSummary } from '../../services/api/equivalence'
import { EquivalenceReportView } from './EquivalenceReportView'
import { reviewLabels } from './equivalence-report-labels'

const pageSize = 10
const errorMessage = (error: unknown) => error instanceof Error ? error.message : 'Impossible de charger les rapports.'

export function CandidateEquivalenceReports({ dossier, busy, onGenerated }: {
  dossier: EquivalenceDossier
  busy: boolean
  onGenerated: () => void
}) {
  const [reports, setReports] = useState<{ items: ReportSummary[]; total: number } | null>(null)
  const [report, setReport] = useState<ReportDetail | null>(null)
  const [selected, setSelected] = useState<number | null>(null)
  const [page, setPage] = useState(0)
  const [refresh, setRefresh] = useState(0)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')
  const { id, request_version: version, confirmed_at: confirmedAt } = dossier
  const activeId = selected ?? reports?.items[0]?.id ?? null

  useEffect(() => {
    const controller = new AbortController()
    equivalenceApi.reports(id, pageSize, page * pageSize, controller.signal)
      .then(({ data }) => { if (!controller.signal.aborted) setReports(data) })
      .catch((error: unknown) => { if (!controller.signal.aborted) setError(errorMessage(error)) })
    return () => controller.abort()
  }, [id, version, confirmedAt, refresh, page])

  useEffect(() => {
    if (activeId === null) return
    const controller = new AbortController()
    equivalenceApi.report(id, activeId, controller.signal)
      .then(({ data }) => { if (!controller.signal.aborted) setReport(data) })
      .catch((error: unknown) => { if (!controller.signal.aborted) setError(errorMessage(error)) })
    return () => controller.abort()
  }, [id, activeId, version, confirmedAt, refresh])

  async function generate() {
    setGenerating(true)
    setError('')
    try {
      const { data } = await equivalenceApi.generate(id, version)
      setSelected(data.id)
      setReport(data)
      setPage(0)
      setRefresh((value) => value + 1)
      onGenerated()
    } catch (error) {
      setError(errorMessage(error))
      setRefresh((value) => value + 1)
    } finally {
      setGenerating(false)
    }
  }

  const activeReport = report?.id === activeId ? report : null
  const currentOnPage = reports?.items.some((item) => !item.stale_reason && item.request_version === version)
  return <>
    <section className="sc-panel">
      <h2>Rapports d’équivalence</h2>
      {!confirmedAt && <p className="sc-hint">Confirmez la relecture pour générer un rapport sur cette version.</p>}
      {error && <p className="sc-error" role="alert">{error}</p>}
      <div className="sc-actions">
        {confirmedAt && <button className="sc-button" type="button" disabled={busy || generating || currentOnPage}
          onClick={() => void generate()}>{generating ? 'Génération…' : 'Générer le rapport'}</button>}
        <button className="sc-button secondary" type="button" disabled={generating}
          onClick={() => { setError(''); setRefresh((value) => value + 1) }}>Actualiser les rapports</button>
      </div>
      {reports?.total === 0 && <p className="sc-hint">Aucun rapport généré.</p>}
      {!!reports?.items.length && <ul className="sc-equivalence-list">{reports.items.map((item) =>
        <li className="sc-equivalence-item" key={item.id}>
          <button type="button" className="sc-button secondary" aria-pressed={item.id === activeId} onClick={() => setSelected(item.id)}>
            Rapport n°{item.id} · Version {item.request_version} · {reviewLabels[item.review_status]}
          </button>
          {item.stale_reason && <span className="sc-hint"> Historique</span>}
        </li>)}</ul>}
      {!!reports && reports.total > pageSize && <div className="sc-actions">
        <button className="sc-button secondary" type="button" disabled={page === 0}
          onClick={() => { setSelected(null); setPage(page - 1) }}>Page précédente</button>
        <button className="sc-button secondary" type="button" disabled={(page + 1) * pageSize >= reports.total}
          onClick={() => { setSelected(null); setPage(page + 1) }}>Page suivante</button>
      </div>}
    </section>
    {activeReport && <EquivalenceReportView report={activeReport} />}
  </>
}
