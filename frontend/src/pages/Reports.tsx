import React from 'react'
import { Download } from 'lucide-react'
import { api, download } from '../api'
import { Loading, PageHead, useAsync } from '../ui'
import { STATUS } from './Processes'

const LIMIT_LABEL: Record<string, string> = { users: 'Usuários', automations: 'Automações', integrations: 'Integrações', documents: 'Documentos', storage_mb: 'Armazenamento (MB)', ai_messages_month: 'Mensagens de IA no mês' }

export function UsageBars({ usage, limits }: { usage: Record<string, number>; limits?: Record<string, number | null> }) {
  return <div className="usage-list">{Object.entries(LIMIT_LABEL).map(([k, label]) => {
    const limit = limits?.[k]; const pct = limit ? Math.min(100, (usage[k] / limit) * 100) : 0
    return <div key={k} className="usage-row"><div><span>{label}</span><strong>{usage[k]}{limits ? ` / ${limit ?? '∞'}` : ''}</strong></div>
      {limits && <div className="bar"><div style={{ width: `${pct}%` }} className={pct >= 90 ? 'hot' : ''} /></div>}</div>
  })}</div>
}

export default function Reports() {
  const { data: s, error } = useAsync(() => api('/api/v1/reports/summary'))
  const sub = useAsync(() => api('/api/v1/company/subscription'))
  if (error) return <p className="error-message">{error}</p>
  if (!s) return <Loading />
  const max = Math.max(1, ...s.daily_runs.map((d: any) => d.success + d.failed))
  const success = s.automations.runs_30d ? Math.round((s.automations.success_30d / s.automations.runs_30d) * 100) : 0
  return <section className="work-page wide">
    <PageHead title="Relatórios" subtitle="Indicadores dos últimos 30 dias.">
      <button className="secondary-action" onClick={() => download('/api/v1/reports/processes.csv', 'processos.csv')}><Download size={14} /> Exportar processos (CSV)</button>
    </PageHead>
    <section className="metrics">
      <div className="metric"><span>Execuções de automações</span><strong>{s.automations.runs_30d}</strong><small>{success}% com sucesso</small></div>
      <div className="metric"><span>Horas economizadas</span><strong>{s.hours_saved_30d}</strong><small>Estimativa pelas automações</small></div>
      <div className="metric"><span>Processos em aberto</span><strong>{s.processes.open}</strong><small>{s.processes.overdue} atrasados</small></div>
      <div className="metric"><span>Documentos</span><strong>{s.usage.documents}</strong><small>{s.usage.storage_mb} MB armazenados</small></div>
    </section>
    <div className="report-grid">
      <div className="settings-card"><h3>Execuções por dia (14 dias)</h3><div className="chart">{s.daily_runs.map((d: any) =>
        <div key={d.day} className="chart-col" title={`${d.day.split('-').reverse().join('/')}: ${d.success} sucesso, ${d.failed} falha`}>
          <div className="chart-stack"><div className="fail" style={{ height: `${(d.failed / max) * 100}%` }} /><div className="ok" style={{ height: `${(d.success / max) * 100}%` }} /></div>
          <span>{d.day.slice(8)}</span></div>)}</div><p className="login-note">Verde: sucesso · Vermelho: falha</p></div>
      <div className="settings-card"><h3>Processos por status</h3><div className="usage-list">{Object.entries(STATUS).map(([k, [label]]) => {
        const n = s.processes.by_status[k] ?? 0
        return <div key={k} className="usage-row"><div><span>{label}</span><strong>{n}</strong></div><div className="bar"><div style={{ width: `${s.processes.total ? (n / s.processes.total) * 100 : 0}%` }} /></div></div>
      })}</div></div>
      <div className="settings-card"><h3>Uso do plano {sub.data?.plan_name ?? ''}</h3><UsageBars usage={s.usage} limits={sub.data?.limits} /></div>
    </div>
  </section>
}
