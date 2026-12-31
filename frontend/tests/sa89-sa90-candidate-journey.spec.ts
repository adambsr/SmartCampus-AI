import { expect, test, type Page } from '@playwright/test'

const now = '2026-12-22T10:00:00Z'
const user = { id: 1, email: 'candidate@example.test', full_name: 'Candidate Test', role: 'candidate', institution_id: null, is_active: true }
const base = { id: 15, program_id: 4, program_name: 'Formation test', institution_code: 'IIT', status: 'draft', consent_at: null, submitted_at: null }
const detail = { ...base, program_code: 'IIT-TEST', campaign_academic_year: null,
  profile: { full_name: user.full_name, email: user.email, current_level: 'Bac', bac_section: null,
    last_diploma: null, last_diploma_specialty: null }, submission_issues: [], eligibility_guidance: null }

async function mockCandidate(page: Page, booking = false) {
  let submissions = 0
  let slotAvailable = true
  const application = booking ? { ...base, status: 'submitted', consent_at: now, submitted_at: now } : base
  const slot = { id: 8, institution_code: 'IIT', starts_at: '2027-01-10T10:00:00Z', ends_at: '2027-01-10T11:00:00Z' }
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    const send = (value: unknown, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(value) })
    if (path === '/api/v1/auth/refresh') return send({ access_token: 'synthetic-token', token_type: 'bearer', expires_in: 900, user })
    if (path === '/api/v1/candidates/me') return send({ ...user, current_level: 'Bac', preferred_language: 'fr' })
    if (path === '/api/v1/candidates/me/applications') return send({ items: [application] })
    if (path === '/api/v1/candidates/me/conversations' || path === '/api/v1/candidates/me/appointments' || path === '/api/v1/candidates/me/equivalence-requests') return send({ items: [] })
    if (path === '/api/v1/candidates/me/applications/15' && request.method() === 'GET') return send({ ...detail, ...application })
    if (path === '/api/v1/candidates/me/applications/15/submit') {
      submissions++
      return send({ ...detail, status: 'submitted', consent_at: now, submitted_at: now }, 200)
    }
    if (path === '/api/v1/candidates/me/applications/15/appointment-slots') return send({ items: slotAvailable ? [slot] : [] })
    if (path === '/api/v1/candidates/me/applications/15/appointment') {
      slotAvailable = false
      return send({ error: { code: 'SLOT_UNAVAILABLE', message: 'Taken', details: [], request_id: null } }, 409)
    }
    if (path === '/api/v1/programs') return send({ total: 1, items: [{ code: 'IIT-TEST', name: 'Formation test', institution: 'IIT', level: 'licence', program_type: null, field: null, duration_years: null, teaching_language: 'fr', labels: [], source_url: null }] })
    if (path === '/api/v1/campaigns') return send([])
    return send({ error: { code: 'NOT_FOUND', message: path, details: [], request_id: null } }, 404)
  })
  return { submissions: () => submissions }
}

test('saved pre-registration needs a review and explicit consent before submission', async ({ page }) => {
  const api = await mockCandidate(page)
  await page.goto('/candidate?application=15')
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: 'Voir le récapitulatif' }).click()
  await expect(dialog.getByRole('heading', { name: 'Récapitulatif avant soumission' })).toBeVisible()
  await expect(dialog.getByRole('heading', { name: 'Récapitulatif avant soumission' })).toBeFocused()
  await expect.poll(() => dialog.evaluate((element) => element.scrollTop)).toBe(0)
  await expect(dialog.getByText('Formation test · IIT')).toBeVisible()
  expect(api.submissions()).toBe(0)
  await expect(dialog.getByRole('button', { name: 'Confirmer et soumettre' })).toBeDisabled()
  await dialog.getByRole('checkbox').check()
  await dialog.getByRole('button', { name: 'Confirmer et soumettre' }).click()
  await expect(dialog.getByText('Demande transmise')).toBeVisible()
  expect(api.submissions()).toBe(1)
})

test('a slot taken after selection is removed and cannot be reconfirmed', async ({ page }) => {
  await mockCandidate(page, true)
  await page.goto('/candidate')
  await page.getByRole('button', { name: 'Prendre rendez-vous' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('radio').check()
  await dialog.getByRole('button', { name: 'Confirmer le rendez-vous' }).click()
  await expect(dialog.getByRole('alert')).toContainText('désormais indisponible')
  await expect(dialog.getByRole('radio')).toHaveCount(0)
  await expect(dialog.getByRole('button', { name: 'Confirmer le rendez-vous' })).toBeDisabled()
})
