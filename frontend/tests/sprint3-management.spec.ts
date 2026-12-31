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

test('document administration confirms withdrawal and preserves version downloads', async ({ page }) => {
  await actor(page, 'admin')
  let withdrawals = 0
  const doc = { id: 7, title: 'Règlement pilote', institution: 'IIT', document_type: 'regulation', version: 2, publication_status: 'published', processing_status: 'active', program_code: null, language: 'fr', academic_year: null, source_url: null, has_file: true, updated_at: '2026-12-31T10:00:00Z', files: [{ version: 1, original_name: 'reglement.pdf', uploaded_at: '2026-12-30T10:00:00Z', size_bytes: 100 }] }
  await page.route('**/api/v1/admin/documents/**', (r) => {
    if (r.request().url().endsWith('/index-jobs')) return r.fulfill({ json: { indexed_passages: 0, items: [] } })
    if (r.request().url().endsWith('/changes')) return r.fulfill({ json: { items: [] } })
    if (r.request().url().endsWith('/withdraw')) { withdrawals++; doc.publication_status = 'withdrawn' }
    return r.fulfill({ json: doc })
  })
  await page.goto('/staff/documents/7')
  await expect(page.getByRole('button', { name: 'Télécharger la version 1' })).toBeVisible()
  await page.getByRole('button', { name: 'Retirer la publication' }).click()
  expect(withdrawals).toBe(0)
  await page.getByRole('dialog').getByRole('button', { name: 'Confirmer', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Publier', exact: true })).toBeVisible()
  expect(withdrawals).toBe(1)
})

test('indexing displays a real failed job and retry queues it', async ({ page }) => {
  await actor(page, 'admin')
  let retried = false
  await page.route('**/api/v1/admin/documents/**', (r) => {
    const path = new URL(r.request().url()).pathname
    if (path.endsWith('/retry')) { retried = true; return r.fulfill({ json: { retried_job_ids: [8] } }) }
    if (path.endsWith('/index-jobs')) return r.fulfill({ json: { indexed_passages: 0, items: [{ id: 8, action: 'index', status: retried ? 'pending' : 'failed', attempts: 1, result: null, error_code: retried ? null : 'EMBEDDING_UNAVAILABLE', created_at: '2026-12-31T10:00:00Z' }] } })
    if (path.endsWith('/changes')) return r.fulfill({ json: { items: [] } })
    return r.fulfill({ json: { id: 7, title: 'Document pilote', institution: 'IIT', document_type: 'regulation', version: 1, publication_status: 'published', processing_status: 'active', files: [], updated_at: '2026-12-31T10:00:00Z' } })
  })
  await page.goto('/staff/documents/7')
  await expect(page.getByText('Traitement n° 8 · Échec')).toBeVisible()
  await page.getByRole('button', { name: 'Relancer les traitements échoués' }).click()
  await expect(page.getByText('Traitement n° 8 · En attente')).toBeVisible()
  expect(retried).toBe(true)
})

test('catalogue creates a source-backed draft through the admin API', async ({ page }) => {
  await actor(page, 'admin')
  let body: Record<string, unknown> | null = null
  await page.route('**/api/v1/admin/catalogue/**', (r) => {
    if (r.request().method() === 'POST') { body = r.request().postDataJSON(); return r.fulfill({ json: { ...body, id: 9, code: 'IIT-PILOTE', revision: 1, admission: null, tariffs: [], specializations: [], pathways: [], study_plans: [] } }) }
    return r.fulfill({ json: { ...body, id: 9, code: 'IIT-PILOTE', revision: 1, admission: null, tariffs: [], specializations: [], pathways: [], study_plans: [] } })
  })
  await page.goto('/staff/catalogue/new')
  await page.getByLabel('Code stable de la formation').fill('IIT-PILOTE')
  await page.getByLabel('Nom de la formation').fill('Formation pilote')
  await page.getByLabel('Source officielle', { exact: true }).fill('https://iit.tn/pilote/')
  await page.getByRole('button', { name: 'Créer le brouillon' }).click()
  await expect(page.getByRole('heading', { name: 'Informations publiées' })).toBeVisible()
  expect(body).toMatchObject({ code: 'IIT-PILOTE', publication_status: 'draft', source_url: 'https://iit.tn/pilote/' })
})
