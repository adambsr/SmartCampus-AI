import { expect, test, type Page } from '@playwright/test'

const conversationId = '11111111-1111-4111-8111-111111111111'
const now = '2026-12-22T10:00:00Z'
const user = { id: 1, email: 'synthetic@example.test', full_name: 'Candidate Test', role: 'candidate', institution_id: null, is_active: true }

function message(id: string, role: 'user' | 'assistant', content: string, protectedAction?: object) {
  return { id, role, content, language: null, created_at: now, grounding: null,
    protected_action: protectedAction ?? null, guided_step: null }
}

async function mockApi(page: Page, booking: boolean) {
  let nextId = 1
  const messages: ReturnType<typeof message>[] = []
  let action: Record<string, unknown> | null = null
  let proposed: Record<string, unknown> | null = null
  const slotStart = new Date(Date.now() + 3 * 86400_000).toISOString()
  const slotEnd = new Date(Date.now() + 3 * 86400_000 + 3600_000).toISOString()
  const application = { id: 15, program_id: 4, program_name: 'Formation test', institution_code: 'IIT',
    status: 'submitted', consent_at: now, submitted_at: now }
  const detail = { ...application, program_code: 'IIT-TEST', campaign_academic_year: null,
    profile: { full_name: 'Candidate Test', email: user.email, current_level: 'bac', bac_section: null,
      last_diploma: null, last_diploma_specialty: null }, submission_issues: [], eligibility_guidance: null }
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname
    const send = (data: unknown, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(data) })
    if (path === '/api/v1/auth/refresh') return send({ access_token: 'synthetic-token', token_type: 'bearer', expires_in: 900, user })
    if (path === `/api/v1/candidates/me/conversations/${conversationId}` && request.method() === 'GET') {
      return send({ id: conversationId, visitor_session_id: conversationId, channel: 'text', status: 'active',
        created_at: now, messages, guided_actions_enabled: true })
    }
    if (path === '/api/v1/candidates/me/applications') return send({ items: booking ? [application] : [] })
    if (path === '/api/v1/programs') return send({ total: 1, items: [{ code: 'IIT-TEST', name: 'Formation test', institution: 'IIT',
      level: 'licence', program_type: null, field: null, duration_years: 3, teaching_language: 'fr', labels: [], source_url: null }] })
    if (path === '/api/v1/campaigns') return send([])
    if (path === '/api/v1/candidates/me/applications/15') return send(detail)
    if (path === '/api/v1/candidates/me/applications/15/appointment-slots') {
      return send({ items: [{ id: 8, institution_code: 'IIT', starts_at: slotStart, ends_at: slotEnd }] })
    }
    if (path === `/api/v1/candidates/me/conversations/${conversationId}/actions/proposals`) {
      proposed = request.postDataJSON() as Record<string, unknown>
      const toolName = proposed.tool_name as string
      action = { id: '22222222-2222-4222-8222-222222222222', tool_name: toolName,
        status: 'pending', expires_at: new Date(Date.now() + 600_000).toISOString(),
        recap: booking ? 'Réserver le créneau 8 pour la candidature 15, IIT, heure de Tunis.'
          : 'Créer un brouillon pour Formation test (IIT-TEST).', can_decide: true,
        outcome_code: null, outcome: null }
      const exchange = { user_message: message(String(nextId++), 'user', 'Je souhaite préparer une opération.'),
        assistant_message: message(String(nextId++), 'assistant', action.recap as string, action) }
      messages.push(exchange.user_message, exchange.assistant_message)
      return send(exchange, 201)
    }
    if (path.endsWith('/decision')) {
      if (!action) return send({ error: { code: 'ACTION_NOT_FOUND', message: 'Missing', details: [] } }, 404)
      action = { ...action, status: 'executed', can_decide: false, outcome_code: booking ? 'APPOINTMENT_CONFIRMED' : 'APPLICATION_DRAFT_READY',
        outcome: { code: booking ? 'APPOINTMENT_CONFIRMED' : 'APPLICATION_DRAFT_READY',
          resource_kind: booking ? 'appointment' : 'application', resource_id: booking ? 27 : 15,
          effect: 'created', application_status: booking ? 'interview_scheduled' : 'draft',
          appointment_confirmed_at: booking ? now : null } }
      messages[1].protected_action = action
      const exchange = { user_message: message(String(nextId++), 'user', 'Je confirme.'),
        assistant_message: message(String(nextId++), 'assistant', 'Opération enregistrée.', action) }
      messages.push(exchange.user_message, exchange.assistant_message)
      return send(exchange, 201)
    }
    return send({ error: { code: 'NOT_FOUND', message: path, details: [] } }, 404)
  })
  return { getProposed: () => proposed }
}

for (const viewport of [{ width: 1280, height: 850 }, { width: 390, height: 844 }]) {
  test(`candidate creates a confirmed draft at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport)
    const api = await mockApi(page, false)
    await page.goto(`/candidate/conversations/${conversationId}`)
    await page.getByRole('button', { name: 'Ouvrir les démarches guidées' }).click()
    await page.getByLabel('Formation vérifiée').selectOption('IIT-TEST')
    await page.getByRole('button', { name: 'Présenter le récapitulatif' }).click()
    await expect(page.getByText('En attente de confirmation')).toBeVisible()
    expect(api.getProposed()?.tool_name).toBe('create_or_resume_draft')
    await page.getByRole('button', { name: 'Confirmer' }).click()
    await expect(page.getByText('Opération enregistrée').first()).toBeVisible()
    await expect(page.getByRole('link', { name: 'Voir la candidature' }).first()).toHaveAttribute('href', '/candidate?application=15')
  })
}

test('candidate selects an exact available slot before the booking proposal', async ({ page }) => {
  test.setTimeout(20_000)
  const api = await mockApi(page, true)
  await page.goto(`/candidate/conversations/${conversationId}`)
  await page.getByRole('button', { name: 'Ouvrir les démarches guidées' }).click()
  await page.getByLabel('Étape').selectOption('book')
  await expect(page.locator('.sc-guided-panel select')).toHaveCount(2)
  await expect(page.locator('.sc-guided-panel select').nth(1).locator('option[value="15"]')).toHaveCount(1, { timeout: 5000 })
  await page.locator('.sc-guided-panel select').nth(1).selectOption('15')
  await page.getByRole('radio').check()
  await page.getByRole('button', { name: 'Présenter le récapitulatif' }).click()
  expect((api.getProposed()?.arguments as Record<string, unknown>).slot_id).toBe(8)
  await page.getByRole('button', { name: 'Confirmer' }).click()
  await expect(page.getByRole('link', { name: 'Voir mes rendez-vous' }).first()).toHaveAttribute('href', '/candidate#my-appointments')
})
