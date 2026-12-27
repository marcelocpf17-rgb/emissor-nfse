// Listas oficiais dos códigos do serviço e o cruzamento entre eles (backend/app/codigos_fiscais.py).
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, data } from './api'
import { Rotulo } from './ui'

export type IndOp = { codigo: string; tipo: string; caracteristica: string; local: string; base_legal: string; observacao: string; incidencia: string }
type Lista = [codigo: string, descricao: string][]
type Fonte = { versao: string; publicado: string | null; url: string }
export type Codigos = {
  servicos: Lista; nbs: Lista; classes: Lista
  fontes: Record<'anexo_viii' | 'anexo_b' | 'receita', Fonte>; conferido_em: string | null; falhou: boolean
}
export type Relacao = { nbs: string; classes: string[]; indops: string[]; divergentes: string[] }

export function useCodigos() {
  const [c, setC] = useState<Codigos | null>(null)
  useEffect(() => { api.get('/codigos').then(setC).catch(() => {}) }, [])
  return c
}

// null enquanto o código está incompleto ou a consulta não terminou
export function useRelacao(codTribNac?: string | null) {
  const [r, setR] = useState<{ cod: string; itens: Relacao[] } | null>(null)
  const cod = /^\d{6}$/.test(codTribNac ?? '') ? codTribNac! : ''
  useEffect(() => {
    if (!cod) return
    let vale = true
    api.get(`/codigos/relacao?cod_trib_nac=${cod}`).then((itens) => { if (vale) setR({ cod, itens }) }).catch(() => {})
    return () => { vale = false }
  }, [cod])
  return r && r.cod === cod ? r.itens : null
}

const sem = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim()

// Campo de código com busca por número ou nome. Os indicados pela tabela oficial vêm primeiro; os outros continuam valendo.
export function BuscaCodigo({ rotulo, valor, mudar, lista = [], indicados, divergentes, tamanho, obrigatorio, dica, ajuda, className = '' }: {
  rotulo: string; valor: string; mudar: (v: string) => void; lista?: Lista; indicados?: string[]; divergentes?: string[]
  tamanho: number; obrigatorio?: boolean; dica?: string; ajuda?: string; className?: string
}) {
  const [texto, setTexto] = useState(valor)
  const [aberto, setAberto] = useState(false)
  const [filtrar, setFiltrar] = useState(false)      // ao abrir, mostra tudo; ao digitar, filtra
  const caixa = useRef<HTMLDivElement>(null)
  const campo = useRef<HTMLInputElement>(null)
  useEffect(() => { setTexto(valor) }, [valor])
  const descricao = useMemo(() => lista.find(([c]) => c === valor)?.[1], [lista, valor])
  const completo = valor.length === tamanho
  useEffect(() => {
    campo.current?.setCustomValidity(texto && !completo ? `Escolha na lista ou digite os ${tamanho} dígitos do código.` : '')
  }, [texto, completo, tamanho])
  const [grupoA, grupoB] = useMemo(() => {
    const t = filtrar ? sem(texto) : ''
    const digitos = t.replace(/[.\s-]/g, '')
    const palavras = t.split(/\s+/).filter(Boolean)
    const achados = lista.filter(([c, d]) => !t || (/^\d+$/.test(digitos) ? c.startsWith(digitos) : palavras.every((p) => sem(d).includes(p))))
    return [achados.filter(([c]) => indicados?.includes(c)), achados.filter(([c]) => !indicados?.includes(c))]
  }, [lista, indicados, texto, filtrar])
  const escolher = (c: string) => { mudar(c); setTexto(c); setAberto(false); setFiltrar(false) }
  const fechar = () => { setAberto(false); setFiltrar(false) }

  function digitar(v: string) {
    setTexto(v); setAberto(true); setFiltrar(true)
    const n = v.replace(/[.\s-]/g, '')
    if (/^\d*$/.test(n) && n.length <= tamanho) { if (n.length === tamanho || !n) setTexto(n); mudar(n) }
    else if (valor) mudar('')
  }
  const linha = ([c, d]: [string, string]) => (
    <li key={c}>
      <button type="button" tabIndex={-1} onMouseDown={(e) => { e.preventDefault(); escolher(c) }}
        className={`flex w-full gap-3 px-3.5 py-2 text-left hover:bg-emerald-50 ${c === valor ? 'bg-emerald-50 font-medium' : ''}`}>
        <span className="numeros shrink-0 font-medium text-slate-900">{c}</span>
        <span className="text-slate-600">{d}{divergentes?.includes(c) && <span className="text-amber-700"> (só uma das fontes oficiais indica)</span>}</span>
      </button>
    </li>
  )
  const titulo = (t: string) => <li className="px-3.5 pb-1 pt-2.5 text-[0.7rem] font-semibold uppercase tracking-wide text-slate-500">{t}</li>

  return (
    <div className={`block ${className}`} ref={caixa} onBlur={(e) => { if (!caixa.current?.contains(e.relatedTarget as Node)) fechar() }}>
      <label>
        <Rotulo texto={rotulo} obrigatorio={obrigatorio} />
        <input ref={campo} value={texto} required={obrigatorio} placeholder={dica} autoComplete="off"
          onFocus={() => setAberto(true)} onClick={() => setAberto(true)} onChange={(e) => digitar(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Escape') fechar()
            const primeiro = grupoA[0] ?? grupoB[0]
            if (e.key === 'Enter' && aberto && filtrar && !completo && primeiro) { e.preventDefault(); escolher(primeiro[0]) }
          }}
          className="h-11 w-full rounded-xl border border-slate-200 bg-white px-3.5 text-sm text-slate-900 shadow-sm outline-none transition placeholder:text-slate-400 hover:border-slate-300 focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100" />
      </label>
      {aberto && lista.length > 0 && (
        <div className="relative">
          <ul tabIndex={-1} className="absolute z-20 mt-1 max-h-72 w-full overflow-auto rounded-xl border border-slate-200 bg-white pb-1 text-sm shadow-lg">
            {grupoA.length > 0 && <>{titulo('Indicados pela tabela oficial para este serviço')}{grupoA.map(linha)}</>}
            {grupoB.length > 0 && <>{indicados && indicados.length > 0 && titulo('Outros códigos')}{grupoB.slice(0, 60).map(linha)}</>}
            {grupoB.length > 60 && <li className="px-3.5 py-2 text-xs text-slate-500">Digite parte do nome para ver os outros {grupoB.length - 60}.</li>}
            {!grupoA.length && !grupoB.length && <li className="px-3.5 py-2 text-slate-500">Nenhum código encontrado na lista oficial.</li>}
          </ul>
        </div>
      )}
      {completo && lista.length > 0 && <span className={`mt-1 block text-xs ${descricao ? 'font-medium text-slate-700' : 'text-amber-800'}`}>{descricao ?? 'Este código não está na lista oficial.'}</span>}
      {ajuda && <span className="mt-1 block text-xs text-slate-500">{ajuda}</span>}
    </div>
  )
}

// De onde vêm as listas e quando o Drux as conferiu pela última vez.
export function FontesCodigos({ codigos }: { codigos: Codigos | null }) {
  if (!codigos) return null
  const { fontes: f, conferido_em: em } = codigos
  const nome = (k: keyof typeof f, t: string) => (
    <a className="underline" href={f[k].url} target="_blank" rel="noreferrer">{t} {f[k].versao}{f[k].publicado ? ` (${data(f[k].publicado)})` : ''}</a>
  )
  return (
    <p className="mt-4 text-xs leading-relaxed text-slate-500">
      Códigos fiscais: {nome('anexo_viii', 'Anexo VIII')} e {nome('anexo_b', 'Anexo B')} do Portal Nacional, e {nome('receita', 'calculadora da Receita Federal')}.{' '}
      {em ? `Conferidos pelo Drux em ${new Date(em).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })}.` : 'A primeira conferência diária ainda não foi feita.'}
      {codigos.falhou && ' A última tentativa falhou; o Drux tenta de novo sozinho.'} A tabela orienta, mas quem confirma os códigos é o seu contador.
    </p>
  )
}
