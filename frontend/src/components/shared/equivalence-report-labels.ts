import type { ReportSummary, ReviewStatus } from '../../services/api/equivalence'

export const reviewLabels: Record<ReviewStatus, string> = {
  pending_review: 'À examiner',
  approved: 'Validé',
  rejected: 'Refusé',
}

export const staleLabels: Record<NonNullable<ReportSummary['stale_reason']>, string> = {
  dossier_changed: 'Le dossier a changé.',
  curriculum_changed: 'Le plan d’études a changé.',
  comparison_changed: 'La méthode ou les seuils de comparaison ont changé.',
  newer_report: 'Un rapport plus récent est disponible.',
}
