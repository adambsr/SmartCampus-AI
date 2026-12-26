import { expect, test } from '@playwright/test'

const user = { id: 1, email: 'candidate@example.test', full_name: 'Candidate Test', role: 'candidate', institution_id: null, is_active: true }
const question = { question_id: '11111111-1111-4111-8111-111111111111', version: 1, prompt: 'Which structure follows LIFO?', answer_type: 'single_choice',
  options: [{ id: 'stack', text: 'A stack' }, { id: 'queue', text: 'A queue' }] }

test('candidate answers one current interview question and sees completion', async ({ page }) => {
  let answered = false
  let submitted: unknown
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const send = (data: unknown, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(data) })
    if (url.pathname === '/api/v1/auth/refresh') return send({ access_token: 'synthetic-token', token_type: 'bearer', expires_in: 900, user })
    if (url.pathname.endsWith('/interview/answers')) {
      submitted = request.postDataJSON()
      answered = true
      return send({ attempt_id: '22222222-2222-4222-8222-222222222222', application_id: 15, status: 'completed', answered_count: 1,
        total_questions: 1, current_turn_id: null, current_turn_number: null, current_question: null })
    }
    if (url.pathname.endsWith('/interview') && request.method() === 'POST') {
      return send({ attempt_id: '22222222-2222-4222-8222-222222222222', application_id: 15, status: answered ? 'completed' : 'in_progress',
        answered_count: answered ? 1 : 0, total_questions: 1, current_turn_id: answered ? null : '33333333-3333-4333-8333-333333333333',
        current_turn_number: answered ? null : 1, current_question: answered ? null : question }, answered ? 200 : 201)
    }
    return send({ error: { code: 'NOT_FOUND', message: url.pathname, details: [] } }, 404)
  })

  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/candidate/interviews/15')
  await expect(page.getByRole('heading', { name: 'Which structure follows LIFO?' })).toBeVisible()
  await page.getByLabel('A stack').check()
  await page.getByRole('button', { name: 'Terminer l’entretien' }).click()
  await expect(page.getByRole('heading', { name: 'Entretien terminé' })).toBeVisible()
  expect(submitted).toMatchObject({ turn_id: '33333333-3333-4333-8333-333333333333', answer: { type: 'single_choice', option_id: 'stack' } })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})
