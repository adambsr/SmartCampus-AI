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
  await expect(page.getByRole('heading', { name: 'Précisions nécessaires' })).toBeFocused()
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

test('candidate catalogue renders verified exact payment schedules and unknown methods', async ({ page }) => {
  await page.route('**/api/v1/**', (r) => {
    const path = new URL(r.request().url()).pathname
    if (path.endsWith('/auth/refresh')) return r.fulfill({ status: 401, json: { error: { code: 'UNAUTHENTICATED' } } })
    if (path.endsWith('/tariffs')) return r.fulfill({ json: { published: true, tariffs: [], fee_rules: [], payment_schedules: [{ id: 1, academic_year: '2026-2027', year_of_study: 1, student_category: 'international', variant: 'Pilote', registration: '800.000', tuition: '1234.567', annual_total: '2034.567', currency: 'EUR', source_title: 'Document synthétique', source_page: 1, source_url: 'https://iit.tn/pilote/', plans: [{ name: 'semester', installments: [{ number: 1, amount: '1234.567', due_event: 'Avant les examens S2' }] }] }] } })
    if (path.endsWith('/admission')) return r.fulfill({ json: { entry_level: 'bac', accepted_backgrounds: { bac_section: [], prepa_track: [], licence_specialty: [], diploma: [] }, required_documents: [], selection_steps: [] } })
    if (path.endsWith('/campaigns')) return r.fulfill({ json: [] })
    return r.fulfill({ json: { code: 'IIT-PILOTE', name: 'Formation pilote', institution: 'IIT', institution_name: 'IIT', level: 'licence', teaching_language: 'fr', career_outcomes: [], key_modules: [], specializations: [], leads_to: [], reachable_from: [] } })
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/programs/IIT-PILOTE')
  await expect(page.getByRole('heading', { name: 'Échéanciers détaillés vérifiés' })).toBeVisible()
  await expect(page.getByText('Avant les examens S2', { exact: false })).toBeVisible()
  await expect(page.getByText('Moyens de paiement : non précisés dans la source.')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
})

test('staff tracking searches within returned scope and opens a dossier', async ({ page }) => {
  await actor(page, 'interviewer')
  let query = ''
  await page.route('**/api/v1/staff/candidates?**', (r) => {
    query = new URL(r.request().url()).searchParams.get('q') ?? ''
    return r.fulfill({ json: { total: 1, items: [{ id: 3, full_name: 'Candidate Pilote', email: 'pilote@example.test', current_level: 'Bac', application_count: 1, latest_application_id: 15, latest_application_status: 'interview_scheduled', next_appointment: null }] } })
  })
  await page.route('**/api/v1/candidates/3', (r) => r.fulfill({ json: { id: 3, full_name: 'Candidate Pilote', email: 'pilote@example.test', preferred_language: 'fr' } }))
  await page.route('**/api/v1/staff/candidates/3/activity', (r) => r.fulfill({ json: { candidate_id: 3, applications: [{ id: 15, program_code: 'IIT-PILOTE', program_name: 'Formation pilote', institution: 'IIT', status: 'interview_scheduled', submitted_at: null, appointment: { id: 8, starts_at: '2027-01-10T10:00:00Z' }, interview_status: 'completed', evaluation_status: 'completed', report_url: '/staff/interview-evaluations/applications/15' }] } }))
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/staff/dossiers')
  await page.getByLabel('Nom, e-mail ou identifiant').fill('Pilote')
  await page.getByRole('button', { name: 'Rechercher les dossiers' }).click()
  await expect(page.getByText('1 candidat(s) accessible(s)')).toBeVisible()
  expect(query).toBe('Pilote')
  await page.getByRole('link', { name: 'Ouvrir le dossier' }).click()
  await expect(page.getByRole('heading', { name: 'Candidatures, rendez-vous et entretiens' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Consulter le suivi du rapport' })).toHaveAttribute('href', '/staff/interview-evaluations/applications/15')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
})
