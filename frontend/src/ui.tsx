// Peças visuais reaproveitadas em todas as telas.
import { formatarNumero } from './api'
import type { ReactNode, InputHTMLAttributes, SelectHTMLAttributes, ButtonHTMLAttributes } from 'react'

export function Titulo({ children, sub }: { children: ReactNode; sub?: ReactNode }) {
  return (
    <div className="mb-6">
      <h1 className="text-2xl font-semibold text-slate-900">{children}</h1>
      {sub && <p className="mt-1 text-slate-500">{sub}</p>}
    </div>
  )
}

export function Cartao({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-xl border border-slate-200 bg-white p-5 shadow-sm ${className}`}>{children}</div>
}

type BotaoProps = ButtonHTMLAttributes<HTMLButtonElement> & { tipo?: 'primario' | 'secundario' | 'perigo'; carregando?: boolean }
export function Botao({ tipo = 'primario', carregando, children, className = '', disabled, ...r }: BotaoProps) {
  const cores = {
    primario: 'bg-emerald-600 text-white hover:bg-emerald-700',
    secundario: 'bg-white text-slate-700 border border-slate-300 hover:bg-slate-50',
    perigo: 'bg-red-600 text-white hover:bg-red-700',
  }[tipo]
  return (
    <button {...r} disabled={disabled || carregando}
      className={`inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition disabled:opacity-50 ${cores} ${className}`}>
      {carregando && <span className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent" />}
      {children}
    </button>
  )
}

export function Rotulo({ texto, obrigatorio }: { texto: string; obrigatorio?: boolean }) {
  return (
    <span className="mb-1 block text-sm font-medium text-slate-700">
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
        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100" />
      {ajuda && <span className="mt-1 block text-xs text-slate-500">{ajuda}</span>}
    </label>
  )
}

export function Escolha({ rotulo, ajuda, opcoes, obrigatorio, className = '', ...r }:
  SelectHTMLAttributes<HTMLSelectElement> & { rotulo: string; ajuda?: string; obrigatorio?: boolean; opcoes: [string | number, string][] }) {
  return (
    <label className={`block ${className}`}>
      <Rotulo texto={rotulo} obrigatorio={obrigatorio ?? r.required} />
      <select {...r} className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-emerald-500">
        {opcoes.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
      </select>
      {ajuda && <span className="mt-1 block text-xs text-slate-500">{ajuda}</span>}
    </label>
  )
}

export function Aviso({ tipo = 'info', children }: { tipo?: 'info' | 'erro' | 'ok' | 'atencao'; children: ReactNode }) {
  const cores = {
    info: 'bg-sky-50 text-sky-800 border-sky-200',
    erro: 'bg-red-50 text-red-800 border-red-200',
    ok: 'bg-emerald-50 text-emerald-800 border-emerald-200',
    atencao: 'bg-amber-50 text-amber-900 border-amber-200',
  }[tipo]
  return <div className={`rounded-lg border px-4 py-3 text-sm ${cores}`}>{children}</div>
}

export function Erros({ lista }: { lista: string[] }) {
  if (!lista.length) return null
  return (
    <Aviso tipo="erro">
      {lista.length === 1 ? lista[0] : <ul className="list-disc pl-4">{lista.map((m) => <li key={m}>{m}</li>)}</ul>}
    </Aviso>
  )
}

const SITUACOES: Record<string, [string, string]> = {
  autorizada: ['Autorizada', 'bg-emerald-100 text-emerald-800'],
  rejeitada: ['Recusada', 'bg-red-100 text-red-800'],
  pendente: ['Aguardando portal', 'bg-amber-100 text-amber-800'],
  enviando: ['Enviando', 'bg-amber-100 text-amber-800'],
  cancelada: ['Cancelada', 'bg-slate-200 text-slate-700'],
  substituida: ['Substituída', 'bg-violet-100 text-violet-800'],
}
export function Situacao({ s }: { s: string }) {
  const [t, c] = SITUACOES[s] ?? [s, 'bg-slate-100']
  return <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${c}`}>{t}</span>
}

export function Janela({ titulo, aberta, fechar, children }: { titulo: string; aberta: boolean; fechar: () => void; children: ReactNode }) {
  if (!aberta) return null
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4 pt-16">
      <div className="w-full max-w-2xl rounded-xl bg-white p-6 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold">{titulo}</h2>
          <button onClick={fechar} className="text-2xl leading-none text-slate-400 hover:text-slate-700" aria-label="Fechar">×</button>
        </div>
        {children}
      </div>
    </div>
  )
}

export function Vazio({ children }: { children: ReactNode }) {
  return <div className="rounded-xl border-2 border-dashed border-slate-200 p-10 text-center text-slate-500">{children}</div>
}

// Campo de R$ ou %: completa ",00" ao sair do campo (ex.: 1500 vira 1.500,00).
export function CampoNumero({ rotulo, ajuda, valor, mudar, unidade, obrigatorio, className = '', ...r }:
  Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange'> & {
    rotulo: string; ajuda?: string; valor: string; mudar: (v: string) => void; unidade: 'R$' | '%'; obrigatorio?: boolean
  }) {
  return (
    <label className={`block ${className}`}>
      <Rotulo texto={rotulo} obrigatorio={obrigatorio ?? r.required} />
      <div className="flex items-center rounded-lg border border-slate-300 focus-within:border-emerald-500 focus-within:ring-2 focus-within:ring-emerald-100">
        {unidade === 'R$' && <span className="pl-3 text-sm text-slate-500">R$</span>}
        <input {...r} inputMode="decimal" placeholder="0,00" value={valor}
          onChange={(e) => mudar(e.target.value.replace(/[^0-9.,]/g, ''))}
          onBlur={() => mudar(formatarNumero(valor))}
          className="w-full rounded-lg px-3 py-2 text-sm outline-none" />
        {unidade === '%' && <span className="pr-3 text-sm text-slate-500">%</span>}
      </div>
      {ajuda && <span className="mt-1 block text-xs text-slate-500">{ajuda}</span>}
    </label>
  )
}
