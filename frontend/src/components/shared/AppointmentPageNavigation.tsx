export function AppointmentPageNavigation({ hasPrevious, hasNext, previous, next }: Readonly<{
  hasPrevious: boolean
  hasNext: boolean
  previous: () => void
  next: () => void
}>) {
  if (!hasPrevious && !hasNext) return null
  return <div className="sc-actions">
    <button type="button" className="sc-button secondary" onClick={previous} disabled={!hasPrevious}>Précédent</button>
    <button type="button" className="sc-button secondary" onClick={next} disabled={!hasNext}>Suivant</button>
  </div>
}
