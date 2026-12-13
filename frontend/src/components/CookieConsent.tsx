import React, { useState } from 'react'
import { Cookie } from 'lucide-react'
import { Modal } from '../ui'

export type CookiePrefs = {
  essential: true
  preferences: boolean
  analytics: boolean
  updated_at: string
}

const STORAGE_KEY = 'sf_cookie_consent_v1'

export function readCookiePrefs(): CookiePrefs | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (typeof parsed?.preferences === 'boolean' && typeof parsed?.analytics === 'boolean') {
      return { essential: true, preferences: parsed.preferences, analytics: parsed.analytics, updated_at: String(parsed.updated_at || '') }
    }
  } catch {
    return null
  }
  return null
}

function saveCookiePrefs(preferences: boolean, analytics: boolean): CookiePrefs {
  const prefs: CookiePrefs = { essential: true, preferences, analytics, updated_at: new Date().toISOString() }
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs))
  } catch {
    // ignore storage quota errors
  }
  return prefs
}

import type { LegalDocKind } from './LegalDocs'

export default function CookieConsent({
  openModal,
  onCloseModal,
  onOpenLegal,
}: {
  openModal: boolean
  onCloseModal: () => void
  onOpenLegal?: (kind: LegalDocKind) => void
}) {
  const [saved, setSaved] = useState<CookiePrefs | null>(() => readCookiePrefs())
  const [showPrefs, setShowPrefs] = useState(false)
  const [prefOpt, setPrefOpt] = useState(() => saved?.preferences ?? true)
  const [analyticsOpt, setAnalyticsOpt] = useState(() => saved?.analytics ?? false)

  const modalVisible = openModal || showPrefs

  function close() {
    setShowPrefs(false)
    onCloseModal()
  }

  function acceptAll() {
    const p = saveCookiePrefs(true, true)
    setSaved(p); setPrefOpt(true); setAnalyticsOpt(true); close()
  }

  function essentialOnly() {
    const p = saveCookiePrefs(false, false)
    setSaved(p); setPrefOpt(false); setAnalyticsOpt(false); close()
  }

  function saveCustom() {
    const p = saveCookiePrefs(prefOpt, analyticsOpt)
    setSaved(p); close()
  }

  return <>
    {!saved && !modalVisible && (
      <div className="cookie-banner" role="region" aria-label="Aviso de cookies">
        <div className="cookie-copy">
          <Cookie size={20} />
          <div>
            <strong>Usamos cookies (LGPD)</strong>
            <p>
              Utilizamos cookies essenciais para autenticação e segurança da sessão, e cookies opcionais para preferências e métricas de uso. Você pode alterar sua escolha a qualquer momento.
              {onOpenLegal && (
                <>
                  {' '}Consulte nossa{' '}
                  <button type="button" className="footer-logout" onClick={() => onOpenLegal('privacy')}>Política de Privacidade (LGPD)</button>
                  {' '}e os{' '}
                  <button type="button" className="footer-logout" onClick={() => onOpenLegal('terms')}>Termos de Uso</button>.
                </>
              )}
            </p>
          </div>
        </div>
        <div className="cookie-actions">
          <button type="button" className="secondary-action" onClick={() => setShowPrefs(true)}>Configurar</button>
          <button type="button" className="secondary-action" onClick={essentialOnly}>Apenas essenciais</button>
          <button type="button" className="primary-action" onClick={acceptAll}>Aceitar todos</button>
        </div>
      </div>
    )}

    {modalVisible && (
      <Modal title="Preferências de cookies (LGPD)" onClose={close}>
        <p className="page-description">
          Escolha quais categorias de cookies deseja permitir no SmartFlow AI. Cookies essenciais são necessários para o funcionamento seguro da conta.
          {onOpenLegal && (
            <>
              {' '}Saiba mais na{' '}
              <button type="button" className="footer-logout" onClick={() => { close(); onOpenLegal('privacy') }}>Política de Privacidade (LGPD)</button>
              {' '}e nos{' '}
              <button type="button" className="footer-logout" onClick={() => { close(); onOpenLegal('terms') }}>Termos de Uso</button>.
            </>
          )}
        </p>
        <div className="cookie-list">
          <label className="cookie-row">
            <div>
              <strong>Essenciais (sempre ativos)</strong>
              <span>Autenticação, proteção contra acessos indevidos e funcionamento básico das páginas.</span>
            </div>
            <input type="checkbox" checked disabled />
          </label>
          <label className="cookie-row">
            <div>
              <strong>Preferências de interface</strong>
              <span>Lembra escolhas locais de visualização, filtros e última planilha selecionada.</span>
            </div>
            <input type="checkbox" checked={prefOpt} onChange={e => setPrefOpt(e.target.checked)} />
          </label>
          <label className="cookie-row">
            <div>
              <strong>Desempenho e diagnósticos</strong>
              <span>Ajuda a identificar gargalos e melhorar a estabilidade da plataforma.</span>
            </div>
            <input type="checkbox" checked={analyticsOpt} onChange={e => setAnalyticsOpt(e.target.checked)} />
          </label>
        </div>
        <div className="cookie-modal-actions">
          <button type="button" className="secondary-action" onClick={essentialOnly}>Apenas essenciais</button>
          <button type="button" className="primary-action" onClick={saveCustom}>Salvar preferências</button>
        </div>
      </Modal>
    )}
  </>
}
