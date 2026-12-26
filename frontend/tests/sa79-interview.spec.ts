import { expect, test, type Route } from '@playwright/test'

const user = { id: 1, email: 'candidate@example.test', full_name: 'Candidate Test', role: 'candidate', institution_id: null, is_active: true }
const question = { question_id: '11111111-1111-4111-8111-111111111111', version: 1, prompt: 'Which structure follows LIFO?', answer_type: 'single_choice',
  options: [{ id: 'stack', text: 'A stack' }, { id: 'queue', text: 'A queue' }] }
const secondQuestion = { ...question, question_id: '44444444-4444-4444-8444-444444444444', prompt: 'Which structure follows FIFO?',
  options: [{ id: 'queue', text: 'A queue' }, { id: 'stack', text: 'A stack' }] }
const attemptId = '22222222-2222-4222-8222-222222222222'
const firstTurnId = '33333333-3333-4333-8333-333333333333'
const secondTurnId = '55555555-5555-4555-8555-555555555555'

function interviewState(turnId: string, currentQuestion: typeof question, answeredCount = 0) {
  return { attempt_id: attemptId, application_id: 15, status: 'in_progress', answered_count: answeredCount,
    total_questions: 2, current_turn_id: turnId, current_turn_number: answeredCount + 1, current_question: currentQuestion }
}

async function authenticate(route: Route) {
  const request = route.request()
  if (new URL(request.url()).pathname === '/api/v1/auth/refresh') {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ access_token: 'synthetic-token', token_type: 'bearer', expires_in: 900, user }) })
    return true
  }
  return false
}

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

test('moving to the next question clears the previous answer and allows a new submission', async ({ page }) => {
  const submitted: unknown[] = []
  await page.route('**/api/v1/**', async (route) => {
    if (await authenticate(route)) return
    const request = route.request()
    const url = new URL(request.url())
    const send = (data: unknown, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(data) })
    if (url.pathname.endsWith('/interview/answers')) {
      submitted.push(request.postDataJSON())
      return send(interviewState(secondTurnId, secondQuestion, 1))
    }
    if (url.pathname.endsWith('/interview') && request.method() === 'POST') return send(interviewState(firstTurnId, question), 201)
    return send({ error: { code: 'NOT_FOUND', message: 'missing', details: [] } }, 404)
  })
  await page.goto('/candidate/interviews/15')
  await page.getByLabel('A stack').check()
  await page.getByRole('button', { name: 'Envoyer ma réponse' }).click()
  await expect(page.getByRole('heading', { name: secondQuestion.prompt })).toBeVisible()
  await expect(page.getByLabel('A queue')).not.toBeChecked()
  await page.getByLabel('A queue').check()
  await page.getByRole('button', { name: 'Terminer l’entretien' }).click()
  expect(submitted).toEqual([
    { turn_id: firstTurnId, answer: { type: 'single_choice', option_id: 'stack' } },
    { turn_id: secondTurnId, answer: { type: 'single_choice', option_id: 'queue' } },
  ])
})

test('stale turn conflict refreshes the question, clears the old answer, and submits the new turn', async ({ page }) => {
  const submitted: unknown[] = []
  let answered = false
  await page.route('**/api/v1/**', async (route) => {
    if (await authenticate(route)) return
    const request = route.request()
    const url = new URL(request.url())
    const send = (data: unknown, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(data) })
    if (url.pathname.endsWith('/interview/answers')) {
      submitted.push(request.postDataJSON())
      if (!answered) return send({ error: { code: 'STALE_INTERVIEW_TURN', message: 'Turn changed', details: [] } }, 409)
      return send({ attempt_id: attemptId, application_id: 15, status: 'completed', answered_count: 2,
        total_questions: 2, current_turn_id: null, current_turn_number: null, current_question: null })
    }
    if (url.pathname.endsWith('/interview')) {
      if (request.method() === 'POST') return send(interviewState(firstTurnId, question), 201)
      answered = true
      return send(interviewState(secondTurnId, secondQuestion, 1))
    }
    return send({ error: { code: 'NOT_FOUND', message: 'missing', details: [] } }, 404)
  })
  await page.goto('/candidate/interviews/15')
  await page.getByLabel('A stack').check()
  await page.getByRole('button', { name: 'Envoyer ma réponse' }).click()
  await expect(page.getByRole('heading', { name: secondQuestion.prompt })).toBeVisible()
  await expect(page.getByLabel('A queue')).not.toBeChecked()
  await page.getByLabel('A queue').check()
  await page.getByRole('button', { name: 'Terminer l’entretien' }).click()
  await expect(page.getByRole('heading', { name: 'Entretien terminé' })).toBeVisible()
  expect(submitted).toEqual([
    { turn_id: firstTurnId, answer: { type: 'single_choice', option_id: 'stack' } },
    { turn_id: secondTurnId, answer: { type: 'single_choice', option_id: 'queue' } },
  ])
})

test('refreshing the same turn preserves the answer draft', async ({ page }) => {
  let answerAttempts = 0
  let refreshes = 0
  let submitted: unknown
  await page.route('**/api/v1/**', async (route) => {
    if (await authenticate(route)) return
    const request = route.request()
    const url = new URL(request.url())
    const send = (data: unknown, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(data) })
    if (url.pathname.endsWith('/interview/answers')) {
      answerAttempts += 1
      if (answerAttempts === 1) return send({ error: { code: 'TEMPORARY', message: 'Try again', details: [] } }, 503)
      submitted = request.postDataJSON()
      return send({ attempt_id: attemptId, application_id: 15, status: 'completed', answered_count: 1,
        total_questions: 1, current_turn_id: null, current_turn_number: null, current_question: null })
    }
    if (url.pathname.endsWith('/interview')) {
      if (request.method() === 'GET') refreshes += 1
      return send({ ...interviewState(firstTurnId, question), total_questions: 1 }, request.method() === 'POST' ? 201 : 200)
    }
    return send({ error: { code: 'NOT_FOUND', message: 'missing', details: [] } }, 404)
  })
  await page.goto('/candidate/interviews/15')
  await page.getByLabel('A stack').check()
  await page.getByRole('button', { name: 'Terminer l’entretien' }).click()
  await expect(page.getByRole('alert')).toContainText('Try again')
  await page.getByRole('button', { name: 'Recharger l’entretien' }).click()
  await expect(page.getByLabel('A stack')).toBeChecked()
  expect(refreshes).toBe(1)
  await page.getByRole('button', { name: 'Terminer l’entretien' }).click()
  expect(submitted).toEqual({ turn_id: firstTurnId, answer: { type: 'single_choice', option_id: 'stack' } })
})

test('candidate report renders safe points and feedback only', async ({ page }) => {
  await page.route('**/api/v1/**', async (route) => {
    if (await authenticate(route)) return
    const url = new URL(route.request().url())
    if (url.pathname.endsWith('/interview-evaluation')) return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
      evaluation_id: '77777777-7777-4777-8777-777777777777', attempt_id: attemptId, application_id: 15, generation: 1,
      completed_at: '2026-12-26T10:00:00Z', question_results: [{ sequence: 1, earned_points: 2, max_points: 3,
        status: 'assessed', feedback: 'Votre réponse explique bien le principe.' }], level_summary: 'Les bases sont acquises.',
      strengths: ['Vous décrivez clairement le principe.'], difficulties: ['Précisez davantage les limites.'], motivation_observations: [], support_suggestions: ['Revoir les cas limites.'],
    }) })
    return route.fulfill({ status: 404, contentType: 'application/json', body: JSON.stringify({ error: { code: 'NOT_FOUND', message: 'missing', details: [] } }) })
  })
  await page.goto('/candidate/interviews/15/report')
  await expect(page.getByRole('heading', { name: 'Votre rapport d’entretien' })).toBeVisible()
  await expect(page.getByText('2 / 3')).toBeVisible()
  await expect(page.getByText('Votre réponse explique bien le principe.')).toBeVisible()
  await expect(page.getByText('correct_option_id')).toHaveCount(0)
  await expect(page.getByText('reference_answer')).toHaveCount(0)
})
