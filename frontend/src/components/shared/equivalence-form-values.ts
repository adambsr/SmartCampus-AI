export const optionalText = (form: FormData, key: string) => String(form.get(key) ?? '').trim() || null

export function optionalNumber(form: FormData, key: string) {
  const text = optionalText(form, key)
  return text === null ? null : Number(text)
}
