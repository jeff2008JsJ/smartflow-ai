import React, { CSSProperties, FormEvent, ReactNode, useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { LayoutDashboard, Workflow, FileSpreadsheet, FileCheck2, Truck, Bot, Plug, ClipboardList, ChartNoAxesCombined, Search, Settings as SettingsIcon, CircleHelp, LogOut, LockKeyhole, Mail, Eye, EyeOff, Building2, ArrowRight, Sparkles, User as UserIcon, ShieldCheck, CheckCircle2, Lightbulb, Sun, Moon, Monitor } from 'lucide-react'
import { api, assetUrl, AuthResponse, Branding, roleLabel, token, User } from './api'
import Overview from './pages/Overview'
import Processes from './pages/Processes'
import Automations from './pages/Automations'
import Integrations from './pages/Integrations'
import Documents from './pages/Documents'
import NfeValidator from './pages/NfeValidator'
import CarrierPickups from './pages/CarrierPickups'
import PublicPickup from './pages/PublicPickup'
import Assistant from './pages/Assistant'
import Reports from './pages/Reports'
import Settings from './pages/Settings'
import Platform from './pages/Platform'
import Help from './pages/Help'
import Landing from './pages/Landing'
import CookieConsent from './components/CookieConsent'
import LegalModal, { LegalDocKind } from './components/LegalDocs'
import { MODULE_GUIDES } from './guide'
import { applyThemeMode, readThemeMode, ThemeMode } from './theme'
import { Badge, Modal } from './ui'
import './style.css'

function Brand({ name = 'SmartFlow AI', logo = '' }: { name?: string; logo?: string }) {
  return <div className="brand"><div className="brand-mark">{logo ? <img src={assetUrl(logo)} alt="Logo" /> : <Sparkles size={21} />}</div><div><strong>{name}</strong><span>PLATAFORMA EMPRESARIAL</span></div></div>
}

function PasswordInput({ value, onChange, autoComplete, placeholder = 'Digite sua senha', minLength }: { value: string; onChange: (v: string) => void; autoComplete: string; placeholder?: string; minLength?: number }) {
  const [show, setShow] = useState(false)
  return <div className="input-wrap"><LockKeyhole size={18} /><input type={show ? 'text' : 'password'} autoComplete={autoComplete} placeholder={placeholder} value={value} onChange={e => onChange(e.target.value)} minLength={minLength} required />
    <button className="reveal" type="button" onClick={() => setShow(!show)} aria-label={show ? 'Ocultar senha' : 'Mostrar senha'}>{show ? <EyeOff size={18} /> : <Eye size={18} />}</button></div>
}

function ThemeSwitch({ mode, onChange }: { mode: ThemeMode; onChange: (m: ThemeMode) => void }) {
  const opts: [ThemeMode, string, typeof Sun][] = [['light', 'Claro', Sun], ['dark', 'Escuro', Moon], ['auto', 'Automático', Monitor]]
  return <div className="theme-switch" role="group" aria-label="Tema da interface">
    {opts.map(([v, label, Icon]) => (
      <button key={v} type="button" className={mode === v ? 'active' : ''} aria-pressed={mode === v} title={`Tema: ${label}`} onClick={() => onChange(v)}>
        <Icon size={14} /><span>{label}</span>
      </button>
    ))}
  </div>
}

function AuthLayout({ children, onOpenCookies, onOpenLegal, themeSwitch }: { children: ReactNode; onOpenCookies?: () => void; onOpenLegal?: (kind: LegalDocKind) => void; themeSwitch?: ReactNode }) {
  return <div className="login-page"><div className="login-left"><div className="login-brand"><Brand /></div><div className="login-copy"><div className="eyebrow"><Sparkles size={14} /> INTELIGÊNCIA PARA O TRABALHO</div><h1>Menos tarefas manuais.<br /><em>Mais possibilidades.</em></h1><p>Automatize processos, conecte ferramentas e transforme informações em decisões.</p><div className="login-points"><span><Workflow size={17} /> Automações inteligentes</span><span><Plug size={17} /> Integração de sistemas</span><span><Bot size={17} /> Assistência com IA</span></div></div><div className="login-foot">Uma plataforma. Diferentes possibilidades.</div></div>
    <div className="login-right">{themeSwitch && <div className="login-theme">{themeSwitch}</div>}{children}<div className="right-footer">© {new Date().getFullYear()} <span className="brand-text">SmartFlow AI</span> · Plataforma configurável para empresas{onOpenLegal && <> · <button type="button" className="footer-logout" onClick={() => onOpenLegal('terms')}>Termos de Uso</button> · <button type="button" className="footer-logout" onClick={() => onOpenLegal('privacy')}>Política de Privacidade (LGPD)</button></>}{onOpenCookies && <> · <button type="button" className="footer-logout" onClick={onOpenCookies}>Cookies (LGPD)</button></>}</div></div></div>
}

function useSubmit(onDone: (data: AuthResponse) => void) {
  const [loading, setLoading] = useState(false); const [error, setError] = useState('')
  const run = async (e: FormEvent, fn: () => Promise<AuthResponse>) => {
    e.preventDefault(); setError(''); setLoading(true)
    try { onDone(await fn()) } catch (err: any) { setError(err.message) } finally { setLoading(false) }
  }
  return { loading, error, run }
}

function Login({ onLogin, needsSetup, onBackToLanding, onOpenCookies, onOpenLegal, themeSwitch }: { onLogin: (d: AuthResponse) => void; needsSetup: boolean; onBackToLanding?: () => void; onOpenCookies?: () => void; onOpenLegal?: (kind: LegalDocKind) => void; themeSwitch?: ReactNode }) {
  const [mode, setMode] = useState<'login' | 'setup' | 'forgot'>(needsSetup ? 'setup' : 'login')
  useEffect(() => { if (needsSetup) setMode('setup') }, [needsSetup])
  const [email, setEmail] = useState(''); const [password, setPassword] = useState(''); const [name, setName] = useState(''); const [company, setCompany] = useState('')
  const [forgotMsg, setForgotMsg] = useState(''); const [forgotErr, setForgotErr] = useState(''); const [forgotLoading, setForgotLoading] = useState(false)
  const [demoLoading, setDemoLoading] = useState(false); const [demoErr, setDemoErr] = useState('')
  const { loading, error, run } = useSubmit(onLogin)
  async function startDemo() {
    setDemoLoading(true); setDemoErr('')
    try { onLogin(await api<AuthResponse>('/api/v1/auth/demo-login', { method: 'POST' })) }
    catch (err: any) { setDemoErr(err.message) }
    finally { setDemoLoading(false) }
  }
  const submit = async (e: FormEvent) => {
    if (mode === 'forgot') {
      e.preventDefault(); setForgotErr(''); setForgotMsg(''); setForgotLoading(true)
      try {
        const r = await api<{ message: string; smtp_configured: boolean }>('/api/v1/auth/forgot-password', { method: 'POST', json: { email } })
        setForgotMsg(r.smtp_configured ? r.message : 'Envio de e-mail (SMTP) não configurado no servidor. Solicite ao administrador.')
      } catch (err: any) { setForgotErr(err.message) } finally { setForgotLoading(false) }
      return
    }
    return run(e, () => mode === 'login'
      ? api('/api/v1/auth/login', { method: 'POST', json: { email, password } })
      : api('/api/v1/auth/register-company', { method: 'POST', json: { company_name: company, name, email, password } }))
  }
  const heading = mode === 'login'
    ? ['ACESSO À PLATAFORMA', 'Bem-vindo de volta', 'Entre com suas credenciais para continuar.']
    : mode === 'setup'
      ? ['PRIMEIRO ACESSO', 'Configure a plataforma', 'Crie a empresa administradora e o primeiro usuário.']
      : ['RECUPERAÇÃO DE SENHA', 'Redefinir senha', 'Informe seu e-mail para receber o link de redefinição.']
  return <AuthLayout onOpenCookies={onOpenCookies} onOpenLegal={onOpenLegal} themeSwitch={themeSwitch}><form className="login-card" onSubmit={submit}><div className="mobile-brand"><Brand /></div>
    <div className="login-heading"><span className="eyebrow dark">{heading[0]}</span><h2>{heading[1]}</h2><p>{heading[2]}</p></div>
    {mode === 'setup' && <><label className="field-label">Empresa</label><div className="input-wrap"><Building2 size={18} /><input value={company} onChange={e => setCompany(e.target.value)} placeholder="Nome da empresa" minLength={2} required /></div>
      <label className="field-label">Seu nome</label><div className="input-wrap"><UserIcon size={18} /><input value={name} onChange={e => setName(e.target.value)} placeholder="Nome completo" minLength={2} required /></div></>}
    <label className="field-label" htmlFor="email">E-mail</label><div className="input-wrap"><Mail size={18} /><input id="email" type="email" autoComplete="username" placeholder="nome@empresa.com" value={email} onChange={e => setEmail(e.target.value)} required /></div>
    {mode !== 'forgot' && <><label className="field-label">Senha{mode === 'setup' && ' (mínimo 10 caracteres)'}</label><PasswordInput value={password} onChange={setPassword} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} minLength={mode === 'setup' ? 10 : undefined} /></>}
    {(error || forgotErr || demoErr) && <div className="error-message" role="alert">{error || forgotErr || demoErr}</div>}
    {forgotMsg && <div className="notice-message" role="status">{forgotMsg}</div>}
    <button className="login-submit" disabled={loading || forgotLoading || demoLoading}>{(loading || forgotLoading) ? 'Aguarde...' : mode === 'login' ? 'Entrar na plataforma' : mode === 'setup' ? 'Criar e entrar' : 'Enviar link de recuperação'} <ArrowRight size={17} /></button>
    {!needsSetup && mode === 'login' && (
      <button type="button" className="secondary-action" style={{ width: '100%', justifyContent: 'center', marginTop: 10 }} disabled={demoLoading} onClick={startDemo}>
        {demoLoading ? 'Abrindo demonstração...' : 'Testar demonstração em 1 clique'}
      </button>
    )}
    <div className="login-security"><LockKeyhole size={14} /> Conexão autenticada e protegida</div>
    {mode === 'login' && <p className="login-note"><button type="button" className="footer-logout" onClick={() => { setMode('forgot'); setForgotMsg(''); setForgotErr('') }}>Esqueci minha senha</button>{onBackToLanding && <> · <button type="button" className="footer-logout" onClick={onBackToLanding}>Voltar à página inicial</button></>}</p>}
    {mode === 'forgot' && <p className="login-note"><button type="button" className="footer-logout" onClick={() => setMode('login')}>Voltar para o login</button></p>}
    {needsSetup && mode !== 'forgot' && <p className="login-note"><button type="button" className="footer-logout" onClick={() => setMode(mode === 'login' ? 'setup' : 'login')}>{mode === 'login' ? 'Primeiro acesso? Configurar plataforma' : 'Já tenho conta'}</button></p>}
    <p className="login-note">
      Ao continuar, você concorda com os{' '}
      {onOpenLegal ? <button type="button" className="footer-logout" onClick={() => onOpenLegal('terms')}>Termos de Uso</button> : 'Termos de Uso'}
      {' '}e a{' '}
      {onOpenLegal ? <button type="button" className="footer-logout" onClick={() => onOpenLegal('privacy')}>Política de Privacidade (LGPD)</button> : 'Política de Privacidade (LGPD)'}.
    </p>
    <p className="login-note">Problemas para acessar? Entre em contato com o administrador da sua empresa.</p></form></AuthLayout>
}

function ResetPassword({ resetToken, done, onOpenCookies, onOpenLegal, themeSwitch }: { resetToken: string; done: () => void; onOpenCookies?: () => void; onOpenLegal?: (kind: LegalDocKind) => void; themeSwitch?: ReactNode }) {
  const [password, setPassword] = useState(''); const [loading, setLoading] = useState(false); const [error, setError] = useState(''); const [ok, setOk] = useState(false)
  async function submit(e: FormEvent) {
    e.preventDefault(); setError(''); setLoading(true)
    try { await api('/api/v1/auth/reset-password', { method: 'POST', json: { token: resetToken, new_password: password } }); setOk(true) }
    catch (err: any) { setError(err.message) } finally { setLoading(false) }
  }
  return <AuthLayout onOpenCookies={onOpenCookies} onOpenLegal={onOpenLegal} themeSwitch={themeSwitch}><form className="login-card" onSubmit={submit}>
    <div className="login-heading"><span className="eyebrow dark">REDEFINIR SENHA</span><h2>Crie uma nova senha</h2><p>{ok ? 'Senha redefinida com sucesso. Faça login com a nova senha.' : 'Escolha uma nova senha com no mínimo 10 caracteres.'}</p></div>
    {!ok && <><label className="field-label">Nova senha (mínimo 10 caracteres)</label><PasswordInput value={password} onChange={setPassword} autoComplete="new-password" minLength={10} />
      {error && <div className="error-message" role="alert">{error}</div>}
      <button className="login-submit" disabled={loading}>{loading ? 'Salvando...' : 'Redefinir senha'} <ArrowRight size={17} /></button></>}
    <p className="login-note"><button type="button" className="footer-logout" onClick={done}>Ir para o login</button></p></form></AuthLayout>
}

function AcceptInvite({ inviteToken, onLogin, cancel, onOpenCookies, onOpenLegal, themeSwitch }: { inviteToken: string; onLogin: (d: AuthResponse) => void; cancel: () => void; onOpenCookies?: () => void; onOpenLegal?: (kind: LegalDocKind) => void; themeSwitch?: ReactNode }) {
  const [info, setInfo] = useState<{ email: string; role: string; company_name: string } | null>(null); const [loadError, setLoadError] = useState('')
  const [name, setName] = useState(''); const [password, setPassword] = useState('')
  const { loading, error, run } = useSubmit(onLogin)
  useEffect(() => { api(`/api/v1/auth/invite/${encodeURIComponent(inviteToken)}`).then(setInfo).catch(e => setLoadError(e.message)) }, [inviteToken])
  return <AuthLayout onOpenCookies={onOpenCookies} onOpenLegal={onOpenLegal} themeSwitch={themeSwitch}><form className="login-card" onSubmit={e => run(e, () => api('/api/v1/auth/accept-invite', { method: 'POST', json: { token: inviteToken, name, password } }))}>
    <div className="login-heading"><span className="eyebrow dark">CONVITE</span><h2>{info ? `Entrar em ${info.company_name}` : 'Convite'}</h2><p>{info ? `${info.email} · perfil ${roleLabel[info.role]}` : loadError || 'Verificando convite...'}</p></div>
    {info && <><label className="field-label">Seu nome</label><div className="input-wrap"><UserIcon size={18} /><input value={name} onChange={e => setName(e.target.value)} minLength={2} required /></div>
      <label className="field-label">Crie uma senha (mínimo 10 caracteres)</label><PasswordInput value={password} onChange={setPassword} autoComplete="new-password" minLength={10} />
      {error && <div className="error-message" role="alert">{error}</div>}
      <button className="login-submit" disabled={loading}>{loading ? 'Criando conta...' : 'Aceitar convite'} <ArrowRight size={17} /></button></>}
    <p className="login-note"><button type="button" className="footer-logout" onClick={cancel}>Ir para o login</button></p></form></AuthLayout>
}

type Page = 'Visão geral' | 'Automações' | 'Documentos' | 'Validador NF-e' | 'Coletas e Transportadoras' | 'Assistente de IA' | 'Integrações' | 'Processos' | 'Relatórios' | 'Configurações' | 'Central de ajuda' | 'Administração SaaS'
const NAV: [Page, typeof LayoutDashboard][] = [['Visão geral', LayoutDashboard], ['Processos', ClipboardList], ['Automações', Workflow], ['Documentos', FileSpreadsheet], ['Validador NF-e', FileCheck2], ['Coletas e Transportadoras', Truck], ['Assistente de IA', Bot], ['Integrações', Plug], ['Relatórios', ChartNoAxesCombined]]

function Dashboard({ user, onLogout, onOpenCookies, onOpenLegal, themeSwitch }: { user: User; onLogout: () => void; onOpenCookies: () => void; onOpenLegal: (kind: LegalDocKind) => void; themeSwitch: ReactNode }) {
  const [billingReturn] = useState(() => new URLSearchParams(location.search).get('billing'))
  const [page, setPage] = useState<Page>(() => billingReturn ? 'Configurações' : 'Visão geral')
  const [branding, setBranding] = useState<Branding | null>(null)
  const [enabledModules, setEnabledModules] = useState<Record<string, boolean>>({})
  const [docForAssistant, setDocForAssistant] = useState<number | null>(null)
  const [pickupFromNfe, setPickupFromNfe] = useState<number>()
  const [query, setQuery] = useState('')
  const [showGuide, setShowGuide] = useState(false)
  const reloadModules = useCallback(() => {
    api<{ enabled_modules?: Record<string, boolean> }>('/api/v1/company/modules')
      .then(r => setEnabledModules(r.enabled_modules ?? {}))
      .catch(() => undefined)
  }, [])
  useEffect(() => {
    api<Branding>('/api/v1/company/branding').then(setBranding).catch(() => undefined)
    reloadModules()
  }, [reloadModules])
  const visibleNav = NAV.filter(([p]) => (p !== 'Validador NF-e' || Boolean(enabledModules.nfe_validator))
    && (p !== 'Coletas e Transportadoras' || Boolean(enabledModules.carrier_pickups)))
  const open = useCallback((p: string) => { setPage(p as Page); setPickupFromNfe(undefined); setQuery(''); setShowGuide(false); window.scrollTo(0, 0) }, [])
  const initials = user.name.split(' ').filter(Boolean).slice(0, 2).map(x => x[0]).join('').toUpperCase() || 'US'
  const style = { '--brand-primary': branding?.primary_color ?? '#173b65', '--brand-accent': branding?.accent_color ?? '#287c87' } as CSSProperties
  const matches = query ? [...visibleNav.map(([p]) => p), 'Configurações', 'Central de ajuda'].filter(p => p.toLowerCase().includes(query.toLowerCase())) : []
  const currentGuide = MODULE_GUIDES[page] ?? MODULE_GUIDES['Visão geral']

  function content() {
    switch (page) {
      case 'Visão geral': return <Overview user={user} open={open} enabledModules={enabledModules} />
      case 'Processos': return <Processes user={user} />
      case 'Automações': return <Automations user={user} />
      case 'Integrações': return <Integrations user={user} />
      case 'Documentos': return <Documents isAdmin={user.role === 'admin'} askAssistant={id => { setDocForAssistant(id); open('Assistente de IA') }} />
      case 'Validador NF-e': return enabledModules.nfe_validator
        ? <NfeValidator isAdmin={user.role === 'admin'} onPickupCreated={enabledModules.carrier_pickups ? id => { open('Coletas e Transportadoras'); setPickupFromNfe(id) } : undefined} />
        : <Overview user={user} open={open} enabledModules={enabledModules} />
      case 'Coletas e Transportadoras': return enabledModules.carrier_pickups
        ? <CarrierPickups isAdmin={user.role === 'admin'} initialPickupId={pickupFromNfe} /> : <Overview user={user} open={open} enabledModules={enabledModules} />
      case 'Assistente de IA': return <Assistant user={user} documentId={docForAssistant} setDocumentId={setDocForAssistant} />
      case 'Relatórios': return <Reports />
      case 'Configurações': return <Settings user={user} branding={branding} onBranding={setBranding} initialTab={billingReturn ? 'Plano' : undefined} onModulesChanged={reloadModules} />
      case 'Administração SaaS': return <Platform onModulesChanged={reloadModules} />
      default: return <Help back={() => open('Visão geral')} open={open} onOpenLegal={onOpenLegal} onOpenCookies={onOpenCookies} isAdmin={user.role === 'admin'} />
    }
  }
  const navButton = (label: Page, Icon: typeof LayoutDashboard) => <button type="button" key={label} className={`nav-button ${page === label ? 'active' : ''}`} onClick={() => open(label)} title={label}><Icon size={18} /><span>{label}</span></button>

  return <div className="shell" style={style}>
    <aside className="sidebar"><Brand name={branding?.brand_name ?? 'SmartFlow AI'} logo={branding?.logo_url} />
      <div className="workspace"><span className="workspace-dot" /> {user.company_name}</div>
      <div className="nav-label">MENU PRINCIPAL</div><nav>{visibleNav.map(([l, I]) => navButton(l, I))}</nav>
      <div className="sidebar-bottom">
        {user.is_platform_admin && navButton('Administração SaaS', ShieldCheck)}
        {navButton('Configurações', SettingsIcon)}{navButton('Central de ajuda', CircleHelp)}
        <button className="logout-side" onClick={onLogout} title="Sair"><LogOut size={18} /> <span>Sair da conta</span></button>
        <div className="profile"><div className="avatar">{initials}</div><div><strong>{user.name}</strong><span>{roleLabel[user.role] ?? user.role}</span></div></div>
      </div></aside>
    <main className="main"><header><div className="breadcrumb">Plataforma <span>/</span> {page}</div>
      <div className="header-actions">
        {themeSwitch}
        <button type="button" className="help-pill" onClick={() => setShowGuide(true)} title="Ver passo a passo desta tela">
          <CircleHelp size={15} /> Como funciona
        </button>
        <div className="search"><Search size={16} /><input placeholder="Buscar módulos..." value={query} onChange={e => setQuery(e.target.value)} aria-label="Buscar módulos" />
        {matches.length > 0 && <div className="search-results">{matches.map(m => <button key={m} onClick={() => open(m)}>{m}</button>)}</div>}</div>
        <div className="avatar small">{initials}</div></div></header>
      {user.is_demo && (
        <div className="demo-banner" role="status">
          <span><strong>Modo demonstração:</strong> ambiente isolado com dados 100% fictícios — nenhuma alteração afeta empresas reais.</span>
          <button type="button" className="secondary-action" onClick={onLogout}>Sair da demonstração</button>
        </div>
      )}
      {content()}
      <footer>{user.company_name} <span>•</span> Ambiente empresarial <span>•</span> <button type="button" className="footer-logout" onClick={() => open('Central de ajuda')}>Guia completo</button> <span>•</span> <button type="button" className="footer-logout" onClick={() => onOpenLegal('terms')}>Termos de Uso</button> <span>•</span> <button type="button" className="footer-logout" onClick={() => onOpenLegal('privacy')}>Privacidade (LGPD)</button> <span>•</span> <button type="button" className="footer-logout" onClick={onOpenCookies}>Preferências de cookies</button> <span>•</span> <button className="footer-logout" onClick={onLogout}>Encerrar sessão</button></footer></main>
    {showGuide && (
      <Modal title={`Como funciona — ${currentGuide.page}`} onClose={() => setShowGuide(false)}>
        <p className="page-description" style={{ marginBottom: 8 }}>{currentGuide.summary}</p>
        <div style={{ marginBottom: 12 }}><Badge tone="info">{currentGuide.who}</Badge></div>
        <ol className="guide-steps">
          {currentGuide.steps.map((s, i) => (
            <li key={i}><CheckCircle2 size={14} className="guide-step-icon" /><span>{s}</span></li>
          ))}
        </ol>
        {currentGuide.tips.length > 0 && (
          <div className="guide-tips">
            {currentGuide.tips.map((t, i) => (
              <div key={i} className="guide-tip"><Lightbulb size={14} /><span>{t}</span></div>
            ))}
          </div>
        )}
        <div className="modal-actions" style={{ marginTop: 16 }}>
          <button type="button" className="secondary-action" onClick={() => open('Central de ajuda')}>Ver guia completo</button>
          <button type="button" className="primary-action" onClick={() => setShowGuide(false)}>Entendi</button>
        </div>
      </Modal>
    )}
  </div>
}

function WorkspaceApp() {
  const [user, setUser] = useState<User | null>(null)
  const [checking, setChecking] = useState(true)
  const [needsSetup, setNeedsSetup] = useState(false)
  const [showLogin, setShowLogin] = useState(false)
  const [cookieModal, setCookieModal] = useState(false)
  const [legalDoc, setLegalDoc] = useState<LegalDocKind | null>(null)
  const [themeMode, setThemeMode] = useState<ThemeMode>(() => readThemeMode())
  const [invite, setInvite] = useState(() => new URLSearchParams(location.search).get('convite'))
  const [resetToken, setResetToken] = useState(() => new URLSearchParams(location.search).get('redefinir'))
  const clearSession = useCallback(() => { token.clear(); setUser(null) }, [])
  const logout = useCallback(() => {
    if (token.get()) api('/api/v1/auth/logout', { method: 'POST' }).catch(() => undefined)
    clearSession()
  }, [clearSession])
  useEffect(() => {
    applyThemeMode(themeMode)
    if (themeMode !== 'auto' || typeof window.matchMedia !== 'function') return
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const onChange = () => applyThemeMode('auto')
    mq.addEventListener?.('change', onChange)
    return () => mq.removeEventListener?.('change', onChange)
  }, [themeMode])
  useEffect(() => {
    window.addEventListener('sf:unauthorized', clearSession)
    const bootstrapReq = api('/api/v1/auth/bootstrap-status').then(r => setNeedsSetup(Boolean(r.needs_setup))).catch(() => undefined)
    const meReq = token.get() ? api<User>('/api/v1/auth/me').then(setUser).catch(() => token.clear()) : Promise.resolve()
    Promise.all([bootstrapReq, meReq]).finally(() => setChecking(false))
    return () => window.removeEventListener('sf:unauthorized', clearSession)
  }, [clearSession])
  function login(data: AuthResponse) {
    token.set(data.access_token); setUser(data.user); setNeedsSetup(false)
    if (invite) { setInvite(null); history.replaceState(null, '', location.pathname) }
  }
  const themeSwitch = <ThemeSwitch mode={themeMode} onChange={setThemeMode} />
  const cookies = <CookieConsent openModal={cookieModal} onCloseModal={() => setCookieModal(false)} onOpenLegal={setLegalDoc} />
  const legal = <LegalModal kind={legalDoc} onClose={() => setLegalDoc(null)} onSwitch={setLegalDoc} />
  if (checking) return <div className="loading-screen"><div className="brand-mark"><Sparkles /></div><span>Verificando sessão...</span></div>
  if (user) return <><Dashboard user={user} onLogout={logout} onOpenCookies={() => setCookieModal(true)} onOpenLegal={setLegalDoc} themeSwitch={themeSwitch} />{cookies}{legal}</>
  if (resetToken) return <><ResetPassword resetToken={resetToken} done={() => { setResetToken(null); history.replaceState(null, '', location.pathname) }} onOpenCookies={() => setCookieModal(true)} onOpenLegal={setLegalDoc} themeSwitch={themeSwitch} />{cookies}{legal}</>
  if (invite) return <><AcceptInvite inviteToken={invite} onLogin={login} cancel={() => { setInvite(null); history.replaceState(null, '', location.pathname) }} onOpenCookies={() => setCookieModal(true)} onOpenLegal={setLegalDoc} themeSwitch={themeSwitch} />{cookies}{legal}</>
  if (!needsSetup && !showLogin) return <><Landing onEnterLogin={() => setShowLogin(true)} onDemoLogin={login} onOpenCookies={() => setCookieModal(true)} onOpenLegal={setLegalDoc} themeSwitch={themeSwitch} />{cookies}{legal}</>
  return <><Login onLogin={login} needsSetup={needsSetup} onBackToLanding={needsSetup ? undefined : () => setShowLogin(false)} onOpenCookies={() => setCookieModal(true)} onOpenLegal={setLegalDoc} themeSwitch={themeSwitch} />{cookies}{legal}</>
}

export function App() {
  const [hash, setHash] = useState(() => location.hash)
  useEffect(() => {
    const onHashChange = () => setHash(location.hash)
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])
  const fragment = new URLSearchParams(hash.slice(1))
  const carrier = fragment.get('atualizar-coleta')
  if (carrier) return <PublicPickup key={carrier} token={carrier} carrier />
  const tracking = fragment.get('coleta')
  return tracking ? <PublicPickup key={tracking} token={tracking} carrier={false} /> : <WorkspaceApp />
}

const rootEl = document.getElementById('root')
if (rootEl) createRoot(rootEl).render(<React.StrictMode><App /></React.StrictMode>)
