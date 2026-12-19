import React, { ReactNode, useEffect } from 'react'
import { Eraser, Trash2, X } from 'lucide-react'

export function PageHead({ title, subtitle, children }: { title: string; subtitle?: string; children?: ReactNode }) {
  return <div className="section-head page-head"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div><div className="head-actions">{children}</div></div>
}

export function CleanupActions({ clearScreen, clearHistory, disabled }: {
  clearScreen: () => void; clearHistory?: () => void; disabled?: boolean
}) {
  return <>
    <button type="button" className="secondary-action" disabled={disabled} onClick={clearScreen}><Eraser size={15} /> Limpar tela</button>
    {clearHistory && <button type="button" className="secondary-action" disabled={disabled} onClick={clearHistory}><Trash2 size={15} /> Limpar histórico</button>}
  </>
}

export function Empty({ icon, title, text, children }: { icon: ReactNode; title: string; text: string; children?: ReactNode }) {
  return <div className="empty-state"><div className="module-icon">{icon}</div><h3>{title}</h3><p>{text}</p>{children}</div>
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return <div className="modal-backdrop" onMouseDown={e => e.target === e.currentTarget && onClose()}>
    <div className="modal" role="dialog" aria-modal="true" aria-label={title}>
      <div className="modal-head"><h3>{title}</h3><button className="icon-button" onClick={onClose} aria-label="Fechar"><X size={18} /></button></div>
      {children}
    </div>
  </div>
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="form-field"><span className="field-label">{label}</span>{children}</label>
}

export function Badge({ tone = 'neutral', children }: { tone?: 'neutral' | 'success' | 'warning' | 'danger' | 'info'; children: ReactNode }) {
  return <span className={`badge badge-${tone}`}>{children}</span>
}

export function Alert({ kind = 'error', children }: { kind?: 'error' | 'success'; children: ReactNode }) {
  if (!children) return null
  return <div className={kind === 'error' ? 'error-message' : 'notice-message'} role={kind === 'error' ? 'alert' : 'status'}>{children}</div>
}

export function Loading() {
  return <p className="page-description">Carregando...</p>
}

export function useAsync<T>(loader: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = React.useState<T | undefined>()
  const [error, setError] = React.useState('')
  const [loading, setLoading] = React.useState(true)
  const reload = React.useCallback(() => {
    setLoading(true)
    return loader().then(d => { setData(d); setError('') }).catch(e => setError(e.message)).finally(() => setLoading(false))
  }, deps) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { reload() }, [reload])
  return { data, error, loading, reload, setData }
}
