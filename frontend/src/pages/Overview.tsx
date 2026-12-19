import React from 'react'
import { Bot, Workflow, FileSpreadsheet, FileCheck2, Plug, ClipboardList, ChartNoAxesCombined, CircleHelp, Truck } from 'lucide-react'
import { api, User } from '../api'
import { useAsync } from '../ui'

export const MODULES = [
  { page: 'Documentos', detail: 'Upload, OCR de imagens/PDFs e validação de planilhas', icon: FileSpreadsheet },
  { page: 'Validador NF-e', detail: 'Conferência fiscal/logística e confronto com planilha de controle', icon: FileCheck2 },
  { page: 'Coletas e Transportadoras', detail: 'Solicitações, prazos, protocolos e comprovantes de retirada', icon: Truck },
  { page: 'Assistente de IA', detail: 'IA com contexto da empresa, documentos e OCR', icon: Bot },
  { page: 'Processos', detail: 'Responsáveis, prazos e andamento', icon: ClipboardList },
  { page: 'Automações', detail: 'Fluxos manuais e agendados com histórico', icon: Workflow },
  { page: 'Integrações', detail: 'Webhooks assinados para outros sistemas', icon: Plug },
  { page: 'Relatórios', detail: 'Indicadores e exportação CSV', icon: ChartNoAxesCombined },
] as const

export default function Overview({ user, open, enabledModules = {} }: { user: User; open: (page: string) => void; enabledModules?: Record<string, boolean> }) {
  const { data: s } = useAsync(() => api('/api/v1/reports/summary'))
  const visibleModules = MODULES.filter(m => (m.page !== 'Validador NF-e' || Boolean(enabledModules.nfe_validator))
    && (m.page !== 'Coletas e Transportadoras' || Boolean(enabledModules.carrier_pickups)))
  const metric = (label: string, value: React.ReactNode, hint: string) =>
    <div className="metric"><span>{label}</span><strong>{s ? value : '—'}</strong><small>{hint}</small></div>
  return <>
    <section className="welcome">
      <div>
        <div className="eyebrow">CENTRAL DE INTELIGÊNCIA EMPRESARIAL</div>
        <h1>Bem-vindo, {user.name.split(' ')[0]}!</h1>
        <p>Automatize processos, organize documentos com IA e transforme informações em decisões.</p>
        <button type="button" className="welcome-guide-btn" onClick={() => open('Central de ajuda')}>
          <CircleHelp size={15} /> Como funciona (Guia passo a passo)
        </button>
      </div>
      <div className="welcome-art"><div className="orb orb-one" /><div className="orb orb-two" /><Bot size={54} /></div>
    </section>
    <section className="section-head"><div><h2>Visão geral</h2><p>Resumo do ambiente de trabalho · {user.company_name}</p></div><span className="environment">● Sessão autenticada</span></section>
    <section className="metrics">
      {metric('Automações ativas', s?.automations.active, 'Configuradas na empresa')}
      {metric('Execuções (30 dias)', s?.automations.runs_30d, `${s?.automations.failed_30d ?? 0} com falha`)}
      {metric('Processos em aberto', s?.processes.open, `${s?.processes.overdue ?? 0} atrasados`)}
      {metric('Horas economizadas', s?.hours_saved_30d, 'Últimos 30 dias (estimativa)')}
    </section>
    <section className="section-head modules-head"><div><h2>Módulos da plataforma</h2><p>Selecione um módulo para abrir sua área de trabalho</p></div></section>
    <section className="module-grid">{visibleModules.map(({ page, detail, icon: Icon }) =>
      <button type="button" className="module-card module-card-button" key={page} onClick={() => open(page)}>
        <div className="module-icon"><Icon size={21} /></div><div className="module-title"><h3>{page}</h3><span className="ok">Disponível</span></div><p>{detail}</p>
      </button>)}</section>
  </>
}
