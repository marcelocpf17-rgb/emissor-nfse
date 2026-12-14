// Escolha da cidade pelo estado e nome; o código IBGE (7 dígitos) é preenchido sozinho
// a partir da lista oficial de municípios do IBGE guardada no próprio Drux (/municipios.json).
import { useEffect, useMemo, useRef, useState } from 'react'
import { Rotulo } from './ui'

export type Municipio = [codigo: string, nome: string, uf: string]
export const UFS = ['AC', 'AL', 'AM', 'AP', 'BA', 'CE', 'DF', 'ES', 'GO', 'MA', 'MG', 'MS', 'MT', 'PA', 'PB', 'PE', 'PI', 'PR', 'RJ', 'RN', 'RO', 'RR', 'RS', 'SC', 'SE', 'SP', 'TO']

let cache: Promise<Municipio[]> | null = null
export function municipios(): Promise<Municipio[]> {
  cache ??= fetch('/municipios.json').then((r) => r.json()).catch(() => { cache = null; return [] })
  return cache
}

const sem = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim()

export function CampoCidade({ codigo, uf: ufInicial, mudar, rotulo = 'Cidade', obrigatorio, className = '', ajuda }: {
  codigo: string; uf?: string | null; mudar: (codigo: string, nome: string, uf: string) => void
  rotulo?: string; obrigatorio?: boolean; className?: string; ajuda?: string
}) {
  const [lista, setLista] = useState<Municipio[]>([])
  const [uf, setUf] = useState(ufInicial ?? '')
  const [texto, setTexto] = useState('')
  const [aberto, setAberto] = useState(false)
  const caixa = useRef<HTMLDivElement>(null)
  useEffect(() => { municipios().then(setLista) }, [])
  const atual = useMemo(() => lista.find((m) => m[0] === codigo), [lista, codigo])
  // mantém estado e nome em dia quando o código chega de fora (CEP, CNPJ, nota copiada)
  useEffect(() => { if (atual) { setUf(atual[2]); setTexto(atual[1]) } }, [atual])
  useEffect(() => { if (!codigo && ufInicial) setUf(ufInicial) }, [ufInicial, codigo])
  useEffect(() => {
    const fora = (e: MouseEvent) => { if (caixa.current && !caixa.current.contains(e.target as Node)) setAberto(false) }
    document.addEventListener('mousedown', fora)
    return () => document.removeEventListener('mousedown', fora)
  }, [])
  const opcoes = useMemo(() => {
    const t = sem(texto)
    const daUf = lista.filter((m) => !uf || m[2] === uf)
    if (!t) return daUf.slice(0, 50)
    // nome exato primeiro, depois os que começam com o texto (mais curtos antes), depois os que contêm
    const comeca = daUf.filter((m) => sem(m[1]).startsWith(t)).sort((a, b) => a[1].length - b[1].length)
    const contem = daUf.filter((m) => !sem(m[1]).startsWith(t) && sem(m[1]).includes(t))
    return [...comeca, ...contem].slice(0, 50)
  }, [lista, uf, texto])
  const escolher = (m: Municipio) => { setUf(m[2]); setTexto(m[1]); setAberto(false); mudar(m[0], m[1], m[2]) }

  return (
    <div className={`block ${className}`} ref={caixa}>
      <Rotulo texto={rotulo} obrigatorio={obrigatorio} />
      <div className="flex gap-2">
        <select aria-label="Estado" value={uf} onChange={(e) => { setUf(e.target.value); setTexto(''); if (codigo) mudar('', '', e.target.value) }}
          className="h-11 w-24 shrink-0 rounded-xl border border-slate-200 bg-white px-2 text-sm text-slate-900 shadow-sm outline-none transition hover:border-slate-300 focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100">
          <option value="">UF</option>
          {UFS.map((u) => <option key={u} value={u}>{u}</option>)}
        </select>
        <div className="relative flex-1">
          <input value={texto} placeholder={uf ? 'Digite o nome da cidade' : 'Escolha o estado ou digite a cidade'}
            onFocus={() => setAberto(true)}
            onChange={(e) => { setTexto(e.target.value); setAberto(true); if (codigo) mudar('', '', uf) }}
            onKeyDown={(e) => { if (e.key === 'Enter' && aberto && opcoes.length) { e.preventDefault(); escolher(opcoes[0]) } }}
            className="h-11 w-full rounded-xl border border-slate-200 bg-white px-3.5 text-sm text-slate-900 shadow-sm outline-none transition placeholder:text-slate-400 hover:border-slate-300 focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100" />
          {aberto && opcoes.length > 0 && (
            <ul className="absolute z-20 mt-1 max-h-64 w-full overflow-auto rounded-xl border border-slate-200 bg-white py-1 text-sm shadow-lg">
              {opcoes.map((m) => (
                <li key={m[0]}>
                  <button type="button" onMouseDown={(e) => { e.preventDefault(); escolher(m) }}
                    className={`flex w-full justify-between px-3.5 py-2 text-left hover:bg-emerald-50 ${m[0] === codigo ? 'bg-emerald-50 font-medium' : ''}`}>
                    <span>{m[1]}</span><span className="text-xs text-slate-400">{m[2]}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {aberto && texto && !opcoes.length && lista.length > 0 && (
            <div className="absolute z-20 mt-1 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-500 shadow-lg">Nenhuma cidade encontrada{uf ? ` em ${uf}` : ''}.</div>
          )}
        </div>
      </div>
      <span className="mt-1 block text-xs text-slate-500">
        {codigo ? <>Código IBGE {codigo} (preenchido automaticamente)</> : (ajuda ?? 'Escolha a cidade na lista.')}
      </span>
    </div>
  )
}
