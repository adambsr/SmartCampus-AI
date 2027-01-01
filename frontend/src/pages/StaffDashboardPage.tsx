import { useState, type FormEvent } from 'react'
import { ArrowRight, BookOpen, Search, Users } from 'lucide-react'
import { Link, useNavigate } from 'react-router'
import { StaffShell } from '../components/shared/StaffShell'
import { InterviewerAppointments } from '../components/shared/InterviewerAppointments'
import { staffRoleName } from '../components/shared/staff-role'
import { useAuth } from '../components/shared/AuthContext'

export default function StaffDashboardPage() {
  const { account } = useAuth()
  const navigate = useNavigate()
  const [dossierId, setDossierId] = useState('')
  const canDossier = account?.role === 'admin' || account?.role === 'interviewer'
  function lookup(event: FormEvent) { event.preventDefault(); if (/^[1-9]\d*$/.test(dossierId) && Number.isSafeInteger(Number(dossierId))) navigate(`/staff/dossiers/${dossierId}`) }
  return <StaffShell><div className="sc-staff-hero"><p className="sc-eyebrow">IIT &amp; ISB Sfax · {staffRoleName(account?.role)}</p><h1>Bonjour, {account?.full_name}</h1><p>Accédez aux fonctions disponibles pour votre rôle. Les dossiers restent soumis aux autorisations du backend.</p></div><div className="sc-staff-tiles">{account?.role === 'admin' && <Link to="/staff/catalogue" className="sc-panel sc-tile"><h2>Gestion des formations</h2><p>Modifier les formations, conditions, campagnes et tarifs.</p><span>Administrer le catalogue</span></Link>}{account?.role === 'admin' && <Link to="/staff/documents" className="sc-panel sc-tile"><h2>Documents officiels</h2><p>Importer, publier et suivre les versions des sources.</p><span>Gérer les documents</span></Link>}{canDossier && <section className="sc-panel sc-tile"><Search size={27} /><h2>Suivre les candidats</h2><p><Link to="/staff/dossiers">Rechercher et filtrer les dossiers accessibles</Link></p><p>{account?.role === 'admin' ? 'Recherchez un profil candidat IIT ou ISB par identifiant numérique.' : 'Consultez un dossier lié à vos rendez-vous ou un dossier historique déjà planifié.'}</p><form className="sc-search-row" onSubmit={lookup}><label>Identifiant du dossier<input inputMode="numeric" pattern="[1-9][0-9]*" value={dossierId} onChange={(event) => setDossierId(event.target.value)} required /></label><button className="sc-button">Consulter</button></form></section>}{account?.role === 'interviewer' && <InterviewerAppointments />}{account?.role === 'admin' && <Link to="/staff/interview-evaluations" className="sc-panel sc-tile"><h2>Évaluations d’entretien</h2><p>Consultez les rapports générés et les éléments de revue.</p><span>Ouvrir la file</span></Link>}<Link to="/catalog" className="sc-panel sc-tile"><BookOpen size={27} /><h2>Formations</h2><p>Consultez le catalogue public et ses informations publiées.</p><span>Voir le catalogue <ArrowRight size={17} /></span></Link>{account?.role === 'admin' && <Link to="/staff/users" className="sc-panel sc-tile"><Users size={27} /><h2>Gestion des comptes</h2><p>Créez des comptes staff en attente, gérez leurs accès et émettez des invitations.</p><span>Gérer les comptes <ArrowRight size={17} /></span></Link>}</div></StaffShell>
}
