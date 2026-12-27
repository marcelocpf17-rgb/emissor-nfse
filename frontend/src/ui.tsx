// Peças visuais reaproveitadas em todas as telas.
import { Link } from 'react-router-dom'
import { formatarNumero, type NotaDoDinheiro, type Pendencia } from './api'
import { Check, CircleAlert, CircleCheck, Inbox, Info, TriangleAlert, X } from 'lucide-react'
import type { ReactNode, InputHTMLAttributes, SelectHTMLAttributes, ButtonHTMLAttributes } from 'react'

export function Titulo({ children, sub }: { children: ReactNode; sub?: ReactNode }) {
  return (
    <div className="mb-6">
      <h1 className="text-2xl font-semibold tracking-tight text-slate-900 md:text-[1.7rem]">{children}</h1>
      {sub && <p className="mt-1 text-[0.95rem] text-slate-500">{sub}</p>}
    </div>
  )
}

export function Cartao({ children, className = '' }: { children: ReactNode; className?: string }) {
  const padding = /(^|\s)p-\d/.test(className) ? '' : 'p-5 md:p-6'
  return <div className={`rounded-2xl border border-slate-200/80 bg-white shadow-[0_1px_2px_rgba(15,23,42,0.04),0_4px_16px_-6px_rgba(15,23,42,0.06)] ${padding} ${className}`}>{children}</div>
}

type BotaoProps = ButtonHTMLAttributes<HTMLButtonElement> & { tipo?: 'primario' | 'secundario' | 'perigo'; carregando?: boolean }
export function Botao({ tipo = 'primario', carregando, children, className = '', disabled, ...r }: BotaoProps) {
  const cores = {
    primario: 'bg-emerald-600 text-white shadow-sm shadow-emerald-600/20 hover:bg-emerald-700 active:bg-emerald-800',
    secundario: 'bg-white text-slate-700 border border-slate-200 shadow-sm hover:border-slate-300 hover:bg-slate-50',
    perigo: 'bg-white text-red-600 border border-red-200 shadow-sm hover:bg-red-50 hover:border-red-300',
  }[tipo]
  return (
    <button {...r} disabled={disabled || carregando}
      className={`inline-flex h-10 items-center justify-center gap-2 whitespace-nowrap rounded-xl px-4 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-emerald-100 disabled:cursor-not-allowed disabled:opacity-50 ${cores} ${className}`}>
      {carregando && <span className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent" />}
      {children}
    </button>
  )
}

export function Rotulo({ texto, obrigatorio }: { texto: string; obrigatorio?: boolean }) {
  return (
    <span className="mb-1.5 block text-[0.8rem] font-medium text-slate-600">
      {texto}{obrigatorio && <span className="ml-0.5 text-red-600" title="Obrigatório para emitir a nota">*</span>}
    </span>
  )
}

export function LegendaObrigatorio() {
  return <p className="text-xs text-slate-500"><span className="text-red-600">*</span> Obrigatório para emitir a nota fiscal.</p>
}

export function Campo({ rotulo, ajuda, obrigatorio, className = '', type, onChange, ...r }:
  InputHTMLAttributes<HTMLInputElement> & { rotulo: string; ajuda?: string; obrigatorio?: boolean }) {
  // e-mail sempre em letras minúsculas
  const mudar = type === 'email' && onChange
    ? (e: React.ChangeEvent<HTMLInputElement>) => { e.target.value = e.target.value.toLowerCase(); onChange(e) }
    : onChange
  return (
    <label className={`block ${className}`}>
      <Rotulo texto={rotulo} obrigatorio={obrigatorio ?? r.required} />
      <input {...r} type={type} onChange={mudar} autoCapitalize={type === 'email' ? 'none' : r.autoCapitalize}
        className="h-11 w-full rounded-xl border border-slate-200 bg-white px-3.5 text-sm text-slate-900 shadow-sm outline-none transition placeholder:text-slate-400 hover:border-slate-300 focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100 disabled:bg-slate-50 disabled:text-slate-500" />
      {ajuda && <span className="mt-1 block text-xs text-slate-500">{ajuda}</span>}
    </label>
  )
}

export function Escolha({ rotulo, ajuda, opcoes, obrigatorio, className = '', ...r }:
  SelectHTMLAttributes<HTMLSelectElement> & { rotulo: string; ajuda?: string; obrigatorio?: boolean; opcoes: [string | number, string][] }) {
  return (
    <label className={`block ${className}`}>
      <Rotulo texto={rotulo} obrigatorio={obrigatorio ?? r.required} />
      <select {...r} className="h-11 w-full rounded-xl border border-slate-200 bg-white px-3 text-sm text-slate-900 shadow-sm outline-none transition hover:border-slate-300 focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100 disabled:bg-slate-50 disabled:text-slate-500">
        {opcoes.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
      </select>
      {ajuda && <span className="mt-1 block text-xs text-slate-500">{ajuda}</span>}
    </label>
  )
}

export function Aviso({ tipo = 'info', children }: { tipo?: 'info' | 'erro' | 'ok' | 'atencao'; children: ReactNode }) {
  const [cores, Icone] = ({
    info: ['bg-sky-50/80 text-sky-900 border-sky-200/80', Info],
    erro: ['bg-red-50/80 text-red-900 border-red-200/80', CircleAlert],
    ok: ['bg-emerald-50/80 text-emerald-900 border-emerald-200/80', CircleCheck],
    atencao: ['bg-amber-50/80 text-amber-900 border-amber-200/80', TriangleAlert],
  } as const)[tipo]
  return (
    <div className={`flex gap-3 rounded-xl border px-4 py-3 text-sm leading-relaxed ${cores}`}>
      <Icone className="mt-0.5 h-4 w-4 shrink-0 opacity-80" />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  )
}

export function Erros({ lista }: { lista: string[] }) {
  if (!lista.length) return null
  return (
    <Aviso tipo="erro">
      {lista.length === 1 ? lista[0] : <ul className="list-disc pl-4">{lista.map((m) => <li key={m}>{m}</li>)}</ul>}
    </Aviso>
  )
}

const SITUACOES: Record<string, [string, string, string]> = {
  autorizada: ['Autorizada', 'bg-emerald-50 text-emerald-700 ring-emerald-600/20', 'bg-emerald-500'],
  rejeitada: ['Recusada', 'bg-red-50 text-red-700 ring-red-600/20', 'bg-red-500'],
  pendente: ['Aguardando portal', 'bg-amber-50 text-amber-800 ring-amber-600/25', 'bg-amber-500'],
  em_aprovacao: ['Aguardando aprovação', 'bg-sky-50 text-sky-700 ring-sky-600/20', 'bg-sky-500'],
  enviando: ['Enviando', 'bg-amber-50 text-amber-800 ring-amber-600/25', 'bg-amber-500 animate-pulse'],
  cancelada: ['Cancelada', 'bg-slate-100 text-slate-600 ring-slate-500/20', 'bg-slate-400'],
  substituida: ['Substituída', 'bg-violet-50 text-violet-700 ring-violet-600/20', 'bg-violet-500'],
}
const COBRANCA: Record<string, [string, string]> = {
  a_receber: ['A receber', 'bg-sky-50 text-sky-700 ring-sky-600/20'],
  aberto: ['A pagar', 'bg-sky-50 text-sky-700 ring-sky-600/20'],
  vencida: ['Vencida', 'bg-red-50 text-red-700 ring-red-600/20'],
  vencido: ['Vencida', 'bg-red-50 text-red-700 ring-red-600/20'],
  recebida: ['Recebida', 'bg-emerald-50 text-emerald-700 ring-emerald-600/20'],
  pago: ['Paga', 'bg-emerald-50 text-emerald-700 ring-emerald-600/20'],
  cancelada: ['Cancelada', 'bg-slate-100 text-slate-600 ring-slate-500/20'],
  nota_devida: ['Nota ainda não emitida', 'bg-amber-50 text-amber-800 ring-amber-600/25'],
  aguarda_servico: ['Aguardando o serviço', 'bg-slate-100 text-slate-600 ring-slate-500/20'],
}
export function Etiqueta({ s, texto }: { s: string; texto?: string }) {
  const [t, c] = COBRANCA[s] ?? [s, 'bg-slate-100 text-slate-600 ring-slate-500/20']
  return <span className={`inline-flex items-center whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${c}`}>{texto ?? t}</span>
}

/** A nota ligada a um recebimento: leva para a nota, ou para a venda quando ela ainda não saiu. */
export function NotaDoRecebimento({ nota, venda }: { nota: NotaDoDinheiro; venda: number }) {
  return (
    <Link className="hover:underline" to={nota.id ? `/notas?nota=${nota.id}` : `/vendas?venda=${venda}`}>
      {nota.situacao === 'nota_externa' ? <Etiqueta s="recebida" texto={`Nota nº ${nota.numero_nfse}`} /> : !nota.id ? <Etiqueta s={nota.situacao} /> : nota.situacao === 'autorizada' ? <Etiqueta s="recebida" texto={`Nota nº ${nota.numero_nfse ?? '—'}`} /> : <Situacao s={nota.situacao} />}
    </Link>
  )
}

export function Situacao({ s }: { s: string }) {
  const [t, c, p] = SITUACOES[s] ?? [s, 'bg-slate-100 text-slate-600 ring-slate-500/20', 'bg-slate-400']
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${c}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${p}`} />{t}
    </span>
  )
}

export function Janela({ titulo, aberta, fechar, children }: { titulo: string; aberta: boolean; fechar: () => void; children: ReactNode }) {
  if (!aberta) return null
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center overflow-y-auto bg-slate-950/40 backdrop-blur-[2px] sm:items-start sm:p-4 sm:pt-16">
      <div className="max-h-[92vh] w-full max-w-2xl overflow-y-auto rounded-t-3xl bg-white p-5 shadow-2xl ring-1 ring-slate-900/5 sm:max-h-none sm:rounded-2xl sm:p-7">
        <div className="mb-5 flex items-center justify-between gap-4">
          <h2 className="text-lg font-semibold tracking-tight text-slate-900">{titulo}</h2>
          <button onClick={fechar} className="flex h-9 w-9 items-center justify-center rounded-full text-slate-400 transition hover:bg-slate-100 hover:text-slate-700" aria-label="Fechar">
            <X className="h-5 w-5" />
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}

export function Vazio({ children }: { children: ReactNode }) {
  return <div className="rounded-2xl border border-dashed border-slate-300 bg-white/60 p-12 text-center text-slate-500"><Inbox className="mx-auto mb-3 h-8 w-8 text-slate-300" strokeWidth={1.5} />{children}</div>
}

// Campo de R$ ou %: completa ",00" ao sair do campo (ex.: 1500 vira 1.500,00).
export function CampoNumero({ rotulo, ajuda, valor, mudar, unidade, obrigatorio, className = '', ...r }:
  Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange'> & {
    rotulo: string; ajuda?: string; valor: string; mudar: (v: string) => void; unidade: 'R$' | '%'; obrigatorio?: boolean
  }) {
  return (
    <label className={`block ${className}`}>
      <Rotulo texto={rotulo} obrigatorio={obrigatorio ?? r.required} />
      <div className={`flex h-11 items-center rounded-xl border border-slate-200 shadow-sm transition hover:border-slate-300 focus-within:border-emerald-500 focus-within:ring-4 focus-within:ring-emerald-100 ${r.readOnly || r.disabled ? 'bg-slate-100' : 'bg-white'}`}>
        {unidade === 'R$' && <span className="pl-3 text-sm text-slate-500">R$</span>}
        <input {...r} inputMode="decimal" placeholder="0,00" value={valor}
          onChange={(e) => mudar(e.target.value.replace(/[^0-9.,]/g, ''))}
          onBlur={() => mudar(formatarNumero(valor))}
          className="numeros h-full w-full rounded-xl bg-transparent px-3 text-sm text-slate-900 outline-none disabled:text-slate-500" />
        {unidade === '%' && <span className="pr-3 text-sm text-slate-500">%</span>}
      </div>
      {ajuda && <span className="mt-1 block text-xs text-slate-500">{ajuda}</span>}
    </label>
  )
}

// Cabeçalho de cada passo da emissão: número (ou ✓ quando concluído), título e explicação.
export function Passo({ n, titulo, sub, feito, extra }: { n: number; titulo: ReactNode; sub?: ReactNode; feito?: boolean; extra?: ReactNode }) {
  return (
    <div className="mb-4 flex items-start gap-3">
      <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-semibold transition ${feito
        ? 'bg-emerald-600 text-white shadow-sm shadow-emerald-600/30' : 'bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-200'}`}>
        {feito ? <Check className="h-4 w-4" strokeWidth={3} /> : n}
      </span>
      <div className="min-w-0 flex-1 pt-1">
        <h2 className="font-semibold leading-tight text-slate-900">{titulo}</h2>
        {sub && <p className="mt-1 text-sm text-slate-500">{sub}</p>}
      </div>
      {extra}
    </div>
  )
}

// Marca do Drux: um "D" estilizado sobre o verde da marca.
export function Logo({ claro = false, compacto = false }: { claro?: boolean; compacto?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-400 to-emerald-600 text-white shadow-lg shadow-emerald-500/25">
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
          <path d="M7 4h5a8 8 0 0 1 0 16H7z" /><path d="M11 9.5l2 2-2 2" />
        </svg>
      </span>
      <div className="leading-tight">
        <div className={`text-[1.05rem] font-bold tracking-tight ${claro ? 'text-white' : 'text-slate-900'}`}>Drux</div>
        {!compacto && <div className={`text-[0.7rem] ${claro ? 'text-slate-400' : 'text-slate-500'}`}>Emissor de NFS-e</div>}
      </div>
    </div>
  )
}

// Informações fiscais que faltam na nota, com a confirmação para emitir assim (quando ainda é permitido).
export function PendenciasFiscais({ itens, ciente, mudar }: { itens: Pendencia[]; ciente: boolean; mudar: (v: boolean) => void }) {
  if (!itens.length) return <Aviso tipo="ok">Informações fiscais completas para esta nota.</Aviso>
  const barrada = itens.some((i) => i.nivel === 'obrigatoria')
  return (
    <Aviso tipo={barrada ? 'erro' : 'atencao'}>
      <p className="font-semibold">{barrada ? 'Esta nota não pode ser emitida: falta informação obrigatória' : 'Faltam informações fiscais nesta nota'}</p>
      <ul className="mt-1.5 space-y-2">
        {itens.map((i) => (
          <li key={i.campo}><b>{i.titulo}:</b> {i.texto}{' '}
            <Link className="whitespace-nowrap underline" to={i.onde === 'empresa' ? '/empresa' : '/servicos'}>Completar agora</Link></li>
        ))}
      </ul>
      {!barrada && (
        <label className="mt-3 flex cursor-pointer items-start gap-2.5 border-t border-amber-200 pt-3 font-medium">
          <input type="checkbox" className="mt-1" checked={ciente} onChange={(e) => mudar(e.target.checked)} />
          <span>{[...new Set(itens.map((i) => i.confirmacao))].join(' ')}</span>
        </label>
      )}
    </Aviso>
  )
}
