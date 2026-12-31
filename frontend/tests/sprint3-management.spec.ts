import { test, expect, type Page } from '@playwright/test'

async function actor(page: Page, role: string) {
  await page.route('**/api/v1/auth/refresh', (r) => r.fulfill({ json: { access_token: 'synthetic', token_type: 'bearer', expires_in: 900, user: { id: 1, email: 'test@example.test', full_name: 'Test Pilote', role, is_active: true } } }))
}

test('orientation asks missing information then links an explained recommendation', async ({ page }) => {
  await actor(page, 'candidate')
  let calls = 0
  await page.route('**/api/v1/candidates/me/orientation', (r) => {
    calls++
    return r.fulfill({ json: calls === 1 ? { status: 'clarification_needed', message: 'Profil incomplet', questions: ['Quelle est votre section du bac ?'], sources: [], data: null } : { status: 'ok', message: 'Recommandation indicative', questions: [], sources: [], data: { recommendations: [{ program_code: 'IIT-TEST', name: 'Informatique pilote', institution: 'IIT', admission: 'listed', reasons: ['En lien avec votre intérêt pour le logiciel.'], selection_steps: [] }] } } })
  })
  await page.goto('/candidate/orientation')
  await page.getByRole('button', { name: 'Recevoir mes recommandations' }).click()
  await expect(page.getByText('Quelle est votre section du bac ?')).toBeVisible()
  await page.getByLabel('Niveau ou diplôme actuel').selectOption('bac')
  await page.getByLabel('Section du baccalauréat').fill('Math')
  await page.getByLabel('Domaines qui vous intéressent').fill('logiciel')
  await page.getByRole('button', { name: 'Recevoir mes recommandations' }).click()
  await expect(page.getByText('En lien avec votre intérêt pour le logiciel.')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Préparer une préinscription' })).toHaveAttribute('href', '/candidate?program=IIT-TEST')
})
