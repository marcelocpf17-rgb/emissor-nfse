import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, CalendarRange, Clock, Receipt, ShieldCheck, TrendingUp, Wallet } from 'lucide-react'
import { api, data, ErroApi, hoje, reais, type Nota, type Pendencia } from '../api'
import { useModulos } from '../modulos'
import { Aviso, Cartao, Situacao, Titulo } from '../ui'

type Passos = { empresa: boolean; certificado: boolean; cliente: boolean; servico: boolean }
type DadosPainel = {
  mes: { total: string; quantidade: number }; ano: { total: string; quantidade: number }
  limite_mei: string | null; pendencias: Pendencia[]; alertas: string[]; empresa: string; ambiente: string
  certificado: { validade: string; dias_restantes: number } | null; passos: Passos
}

const SEM_EMPRESA: Passos = { empresa: false, certificado: false, cliente: false, servico: false }

// Enquanto a configuração não termina, o Início mostra o que falta, em ordem.
function PrimeirosPassos({ passos }: { passos: Passos }) {
  const { notas } = useModulos()
  const itens: [keyof Passos, string, string, string][] = [
    ['empresa', 'Cadastrar os dados da empresa', 'CNPJ, município e regime tributário.', '/empresa'],
    ['certificado', 'Enviar o certificado digital A1', 'É ele que assina as notas no Portal Nacional.', '/empresa'],
    ['cliente', 'Cadastrar o primeiro cliente', notas ? 'Para quem você emite as notas.' : 'Para quem você vende.', '/clientes'],
    ['servico', 'Cadastrar o primeiro serviço', notas ? 'O que você vende, com os códigos fiscais.' : 'O que você vende.', '/servicos'],
  ]
  if (!notas) itens.splice(1, 1)      // sem emissão de notas, não precisa de certificado
  const proximo = itens.find(([k]) => !passos[k])
  return (
    <Cartao className="mb-6">
      <h2 className="text-lg font-semibold">{notas ? 'Falta pouco para emitir sua primeira nota' : 'Falta pouco para registrar sua primeira venda'}</h2>
      <p className="mb-4 text-sm text-slate-500">Conclua a configuração abaixo. O resumo {notas ? 'do seu faturamento' : 'do mês'} aparece aqui depois disso.</p>
      <ol className="space-y-2">
        {itens.map(([k, titulo, sub, link], i) => {
          const feito = passos[k]
          const atual = proximo?.[0] === k
          const bloqueado = !passos.empresa && k !== 'empresa'
          return (
            <li key={k} className={`flex items-center gap-4 rounded-xl border px-4 py-3.5 transition ${atual ? 'border-emerald-300 bg-emerald-50/60 ring-4 ring-emerald-50' : 'border-slate-200'}`}>
              <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-sm font-semibold ${feito ? 'bg-emerald-600 text-white' : 'bg-slate-100 text-slate-600'}`}>
                {feito ? '✓' : i + 1}
              </span>
              <div className="flex-1">
                <div className={`text-sm font-medium ${feito ? 'text-slate-400 line-through' : ''}`}>{titulo}</div>
                <div className="text-xs text-slate-500">{sub}</div>
              </div>
              {!feito && !bloqueado && (
                <Link to={link} className={`rounded-xl px-3.5 py-2 text-sm font-semibold ${atual ? 'bg-emerald-600 text-white shadow-sm' : 'border border-slate-200 text-slate-700 hover:bg-slate-50'}`}>Fazer agora</Link>
              )}
            </li>
          )
        })}
      </ol>
    </Cartao>
  )
}

function Indicador({ titulo, valor, sub, Icone, cor, children, className = '' }:
  { className?: string; titulo: string; valor?: string; sub?: string; Icone: typeof Receipt; cor: string; children?: React.ReactNode }) {
  return (
    <Cartao className={`p-4 md:p-6 ${className}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="text-[0.8rem] font-medium text-slate-500 md:text-sm">{titulo}</div>
        <span className={`flex h-8 w-8 shrink-0 items-center md:h-9 md:w-9 justify-center rounded-xl ${cor}`}><Icone className="h-[18px] w-[18px]" /></span>
      </div>
      {valor && <div className="numeros mt-2 text-xl font-semibold md:text-[1.7rem] tracking-tight text-slate-900">{valor}</div>}
      {sub && <div className="mt-0.5 text-xs text-slate-500">{sub}</div>}
      {children}
    </Cartao>
  )
}

type ResumoMes = { recebido: string; resultado: string; a_receber: { total: string; vencido: string; vencidas: number } }

/** O Início de quem tem só o Financeiro. */
function MesFinanceiro() {
  const [r, setR] = useState<ResumoMes | null>(null)
  useEffect(() => { api.get(`/financeiro/resumo?mes=${hoje().slice(0, 7)}`).then(setR).catch(() => {}) }, [])
  if (!r) return null
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:gap-4 lg:grid-cols-3">
        <Indicador titulo="Entrou este mês" valor={reais(r.recebido)} Icone={TrendingUp} cor="bg-emerald-50 text-emerald-600" />
        <Indicador titulo="A receber" valor={reais(r.a_receber.total)} sub={r.a_receber.vencidas ? `${reais(r.a_receber.vencido)} vencido` : 'até o fim do mês'} Icone={Clock} cor="bg-sky-50 text-sky-600" />
        <Indicador className="col-span-2 lg:col-span-1" titulo="Resultado do mês" valor={reais(r.resultado)} Icone={Wallet} cor="bg-violet-50 text-violet-600" />
      </div>
      <div className="mt-6 flex flex-wrap gap-x-6 gap-y-2 text-sm font-medium text-emerald-700">
        <Link to="/vendas" className="inline-flex items-center gap-1 hover:underline">Ver as vendas <ArrowRight className="h-4 w-4" /></Link>
        <Link to="/financeiro" className="inline-flex items-center gap-1 hover:underline">Ver o financeiro <ArrowRight className="h-4 w-4" /></Link>
      </div>
    </>
  )
}

export default function Painel() {
  const { notas, consulta } = useModulos()
  const [d, setD] = useState<DadosPainel | null>(null)
  const [recentes, setRecentes] = useState<Nota[]>([])
  const [semEmpresa, setSemEmpresa] = useState(false)
  useEffect(() => {
    api.get('/painel').then(setD).catch((ex) => { if (ex instanceof ErroApi && ex.status === 409) setSemEmpresa(true) })
    if (notas) api.get('/notas').then((l: Nota[]) => setRecentes(l.slice(0, 5))).catch(() => {})
  }, [notas])

  if (semEmpresa) return <><Titulo>Início</Titulo><PrimeirosPassos passos={SEM_EMPRESA} /></>
  if (!d) return <p className="text-slate-500">Carregando…</p>
  const pronto = consulta || Object.values(d.passos).every(Boolean)
  const pctMei = d.limite_mei ? Math.min(100, (Number(d.ano.total) / Number(d.limite_mei)) * 100) : null

  return (
    <>
      <div>
        <Titulo sub={notas ? 'Resumo do faturamento e das últimas notas emitidas.' : 'Resumo do mês.'}>Visão geral</Titulo>
      </div>
      {!pronto && <PrimeirosPassos passos={d.passos} />}
      {(() => {
        const avisos = d.alertas.filter((a) => ((pronto && !consulta) || !a.startsWith('Envie o certificado')) && !a.startsWith('Ambiente'))
        return avisos.length > 0 && <div className="mb-6 space-y-2">{avisos.map((a) => <Aviso key={a} tipo="atencao">{a}</Aviso>)}</div>
      })()}
      {pronto && d.pendencias.length > 0 && (
        <Cartao className="mb-6">
          <h2 className="font-semibold text-slate-900">Complete as informações fiscais das suas notas</h2>
          <p className="mb-3 text-sm text-slate-500">Assim nenhuma mudança de prazo pega você de surpresa. {consulta ? 'Quem completa é a empresa.' : 'Confirme os códigos com seu contador.'}</p>
          <ul className="space-y-2">
            {d.pendencias.map((p) => (
              <li key={p.campo}><Aviso tipo={p.nivel === 'opcional' ? 'atencao' : 'erro'}>
                <b>{p.titulo}</b>{p.desde ? ` (${p.nivel === 'opcional' && p.desde > new Date().toISOString().slice(0, 10) ? 'obrigatório a partir de' : 'obrigatório desde'} ${data(p.desde)})` : ''}
                {p.onde === 'servico' && p.servicos ? `: falta em ${p.servicos.length === 1 ? p.servicos[0] : `${p.servicos.length} serviços`}. ` : ': falta em Minha empresa. '}
                <Link className="underline" to={p.onde === 'empresa' ? '/empresa' : '/servicos'}>{consulta ? 'Ver' : 'Completar'}</Link>
              </Aviso></li>
            ))}
          </ul>
        </Cartao>
      )}
      {!notas ? pronto && <MesFinanceiro /> : <>
      <div className="grid grid-cols-2 gap-3 md:gap-4 lg:grid-cols-3">
        <Indicador titulo="Faturado este mês" valor={reais(d.mes.total)} sub={`${d.mes.quantidade} nota(s) autorizada(s)`}
          Icone={TrendingUp} cor="bg-emerald-50 text-emerald-600" />
        <Indicador titulo="Faturado no ano" valor={reais(d.ano.total)} sub={`${d.ano.quantidade} nota(s) autorizada(s)`}
          Icone={CalendarRange} cor="bg-sky-50 text-sky-600" />
        <Indicador className="col-span-2 lg:col-span-1" titulo="Certificado digital" Icone={ShieldCheck}
          cor={d.certificado && d.certificado.dias_restantes <= 30 ? 'bg-amber-50 text-amber-600' : 'bg-violet-50 text-violet-600'}
          valor={d.certificado ? `${d.certificado.dias_restantes} dias` : undefined} sub={d.certificado ? 'até o vencimento' : undefined}>
          {!d.certificado && (consulta ? <p className="mt-3 text-sm text-slate-500">A empresa ainda não enviou.</p> : <Link to="/empresa" className="mt-3 inline-flex text-sm font-semibold text-emerald-700 hover:underline">Enviar certificado →</Link>)}
        </Indicador>
      </div>
      {pctMei !== null && (
        <Cartao className="mt-4">
          <div className="mb-3 flex justify-between text-sm"><span className="font-medium text-slate-700">Limite anual do MEI</span><span className="numeros text-slate-500">{pctMei.toFixed(0)}% de {reais(d.limite_mei)}</span></div>
          <div className="h-2.5 rounded-full bg-slate-100">
            <div className={`h-2.5 rounded-full ${pctMei >= 80 ? 'bg-amber-500' : 'bg-emerald-500'}`} style={{ width: `${pctMei}%` }} />
          </div>
        </Cartao>
      )}
      {pronto && (
        <Cartao className="mt-6 p-0">
          <div className="flex items-center justify-between px-5 pb-2 pt-5 md:px-6">
            <h2 className="font-semibold text-slate-900">Últimas notas</h2>
            <Link to="/notas" className="inline-flex items-center gap-1 text-sm font-medium text-emerald-700 hover:underline">Ver todas <ArrowRight className="h-4 w-4" /></Link>
          </div>
          {recentes.length === 0
            ? <p className="px-6 pb-6 text-sm text-slate-500">Nenhuma nota emitida ainda.</p>
            : <ul className="divide-y divide-slate-100">
                {recentes.map((n) => (
                  <li key={n.id}>
                    <Link to="/notas" className="flex items-center gap-4 px-5 py-3.5 transition hover:bg-slate-50 md:px-6">
                      <span className="hidden h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-500 sm:flex"><Receipt className="h-[18px] w-[18px]" /></span>
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-sm font-medium text-slate-900">{n.cliente}</div>
                        <div className="numeros text-xs text-slate-500">NFS-e {n.numero_nfse ?? '—'} · DPS {n.numero_dps ?? '—'} · {data(n.criado_em)}</div>
                      </div>
                      <div className="text-right">
                        <div className="numeros text-sm font-semibold text-slate-900">{reais(n.valor)}</div>
                        <div className="mt-1"><Situacao s={n.situacao} /></div>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>}
        </Cartao>
      )}
      </>}
    </>
  )
}
