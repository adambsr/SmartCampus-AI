import { useEffect, useState } from 'react'
import type { ProgramSummary } from '../../services/api/catalog'
import { equivalenceApi, type EquivalenceDossier, type TargetOptions } from '../../services/api/equivalence'

export function EquivalenceTargetFields({ programs, dossier }: {
  programs: ProgramSummary[]
  dossier?: EquivalenceDossier
}) {
  const [program, setProgram] = useState(dossier?.target_program_code ?? '')
  const [year, setYear] = useState(dossier?.target_year ?? 1)
  const [track, setTrack] = useState(dossier?.target_track ?? '')
  const [loaded, setLoaded] = useState<{ code: string; options: TargetOptions | null } | null>(null)
  const options = loaded?.code === program ? loaded.options : null

  useEffect(() => {
    if (!program) return
    const controller = new AbortController()
    equivalenceApi.targetOptions(program, controller.signal)
      .then(({ data }) => { if (!controller.signal.aborted) setLoaded({ code: program, options: data }) })
      .catch(() => { if (!controller.signal.aborted) setLoaded({ code: program, options: null }) })
    return () => controller.abort()
  }, [program])

  const officialYears = options?.years.map((item) => item.target_year) ?? []
  const years = options?.has_verified_plan ? [...new Set([...officialYears, year])].sort() : [1, 2, 3, 4, 5, 6]
  const tracks = options?.years.find((item) => item.target_year === year)?.tracks ?? []
  const savedTrack = track && !tracks.includes(track)

  return <div className="sc-equivalence-fields">
    {dossier?.has_reports ? <div>
      <span>Formation cible</span>
      <p><strong>{dossier.target_program_name}</strong></p>
      <p className="sc-hint">Créez une nouvelle demande pour viser une autre formation.</p>
      <input type="hidden" name="program" value={program} />
    </div> : <label>Formation cible
      <select name="program" required value={program} onChange={(event) => {
        setProgram(event.target.value)
        setYear(1)
        setTrack('')
      }}>
        <option value="">Choisir une formation</option>
        {dossier && !programs.some((item) => item.code === dossier.target_program_code) &&
          <option value={dossier.target_program_code}>{dossier.target_program_name}</option>}
        {programs.map((item) => <option key={item.code} value={item.code}>{item.name} · {item.institution}</option>)}
      </select>
    </label>}
    <label>Année cible
      <select name="target_year" value={year} onChange={(event) => { setYear(Number(event.target.value)); setTrack('') }}>
        {years.map((item) => <option key={item} value={item}>
          {item}{options?.has_verified_plan && !officialYears.includes(item) ? ' · absente du plan' : ''}
        </option>)}
      </select>
    </label>
    {(tracks.length > 0 || savedTrack) && <label>Parcours cible
      <select name="target_track" value={track} onChange={(event) => setTrack(event.target.value)}>
        <option value="">{tracks.length ? 'Choisir un parcours' : 'Aucun parcours'}</option>
        {savedTrack && <option value={track}>{track}{options ? ' · absent du plan' : ''}</option>}
        {tracks.map((item) => <option key={item} value={item}>{item}</option>)}
      </select>
    </label>}
    {tracks.length > 0 && !track && <p className="sc-hint">Le plan exige un parcours pour comparer cette année.</p>}
    {options && !options.has_verified_plan && <p className="sc-hint">Aucun plan d’études vérifié pour cette formation.</p>}
    {program && loaded?.code === program && !options && <p className="sc-hint" role="status">Périmètre officiel indisponible.</p>}
  </div>
}
