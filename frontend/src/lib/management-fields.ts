export type EditorField = { key: string; label: string; type?: 'text' | 'textarea' | 'list' | 'number' | 'decimal' | 'date' | 'url' | 'checkbox'; options?: Record<string, string>; required?: boolean; min?: number; max?: number }
export const lifecycleFields: EditorField[] = [
  { key: 'publication_status', label: 'État de publication', options: { draft: 'Brouillon', published: 'Publié', withdrawn: 'Retiré' }, required: true },
  { key: 'valid_from', label: 'Début de validité (facultatif)', type: 'date' }, { key: 'valid_until', label: 'Fin de validité (facultative)', type: 'date' },
  { key: 'source_url', label: 'Source officielle', type: 'url' },
]
