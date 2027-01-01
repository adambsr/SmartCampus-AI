import { useState, type FormEvent, type ReactNode } from 'react'
import { managementError } from '../../services/api/management'

import type { EditorField } from '../../lib/management-fields'
export function ManagementForm({ fields, initial = {}, save, label = 'Enregistrer', children }: { fields: EditorField[]; initial?: Record<string, unknown>; save: (body: Record<string, unknown>) => Promise<void>; label?: string; children?: ReactNode }) {
  const [busy, setBusy] = useState(false); const [error, setError] = useState('')
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); setBusy(true); setError(''); const data = new FormData(e.currentTarget)
    const body: Record<string, unknown> = {}
    for (const field of fields) {
      const value = String(data.get(field.key) ?? '').trim()
      body[field.key] = field.type === 'checkbox' ? data.has(field.key) : field.type === 'list' ? value.split('\n').map((s) => s.trim()).filter(Boolean) : value ? field.type === 'number' ? Number(value) : value : null
    }
    try { await save(body) } catch (e) { setError(managementError(e)) } finally { setBusy(false) }
  }
  return <form className="sc-form" onSubmit={submit}>{fields.map((field) => {
    const value = initial[field.key]; const text = Array.isArray(value) ? value.join('\n') : value == null ? '' : String(value)
    return <label className={field.type === 'checkbox' ? 'sc-check' : undefined} key={field.key}>{field.label}{field.options ? <select name={field.key} required={field.required} defaultValue={text || Object.keys(field.options)[0]}>{Object.entries(field.options).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select> : field.type === 'checkbox' ? <input type="checkbox" name={field.key} defaultChecked={Boolean(value)} /> : ['textarea', 'list'].includes(field.type ?? '') ? <><textarea name={field.key} required={field.required} defaultValue={text} maxLength={10000} />{field.type === 'list' && <small>Une valeur par ligne.</small>}</> : <input name={field.key} type={field.type === 'decimal' ? 'number' : field.type ?? 'text'} step={field.type === 'decimal' ? '0.001' : undefined} min={field.min} max={field.max} defaultValue={text} required={field.required} maxLength={field.type === 'url' ? 2000 : 500} />}</label>
  })}{children}{error && <p role="alert" className="sc-error">{error}</p>}<p className="sc-hint">La publication rend ces informations accessibles selon leurs dates de validité. Vérifiez la source avant de confirmer.</p><button className="sc-button" disabled={busy}>{busy ? 'Enregistrement…' : label}</button></form>
}
