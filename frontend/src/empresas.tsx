// Nome da empresa no alto da tela, com a troca entre as empresas da pessoa.
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Building2, Check, ChevronsUpDown, Plus } from 'lucide-react'
import { api, documento, mensagens } from './api'

type Empresa = { id: number; cnpj: string; razao_social: string; perfil: string; ativa: boolean }
const PERFIS: Record<string, string> = { contador: 'Contador', emissor: 'Emissor', conferente: 'Conferente' }

export function TrocaEmpresa({ nome }: { nome: string }) {
  const [lista, setLista] = useState<Empresa[]>([])
  const [aberto, setAberto] = useState(false)
  const [erro, setErro] = useState('')
  const caixa = useRef<HTMLDivElement>(null)
  const botao = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!aberto) return
    const fora = (e: MouseEvent) => { if (!caixa.current?.contains(e.target as Node)) setAberto(false) }
    document.addEventListener('mousedown', fora)
    return () => document.removeEventListener('mousedown', fora)
  }, [aberto])

  function abrir() {
    if (!aberto) api.get('/empresas').then(setLista).catch((ex) => setErro(mensagens(ex).join(' ')))
    setAberto(!aberto)
  }

  async function trocar(e: Empresa) {
    if (e.ativa) return setAberto(false)
    try {
      await api.put('/empresa/ativa', { empresa_id: e.id })
      window.location.href = '/'          // recarrega tudo: nada da empresa anterior fica na tela
    } catch (ex) { setErro(mensagens(ex).join(' ')) }
  }

  if (!nome) return <div className="flex-1" />
  return (
    <div ref={caixa} className="relative min-w-0 flex-1" onKeyDown={(e) => { if (e.key === 'Escape') { setAberto(false); botao.current?.focus() } }}>
      <button ref={botao} type="button" onClick={abrir} aria-expanded={aberto} aria-label={`Empresa: ${nome}. Trocar de empresa`}
        className="flex max-w-full items-center gap-2 rounded-xl px-2.5 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-100">
        <Building2 className="hidden h-4 w-4 shrink-0 text-slate-400 sm:block" />
        <span className="truncate">{nome}</span>
        <ChevronsUpDown className="h-4 w-4 shrink-0 text-slate-400" />
      </button>
      {aberto && (
        <div className="fixed inset-x-4 top-16 z-40 overflow-hidden sm:absolute sm:inset-x-auto sm:left-0 sm:top-full sm:mt-1 sm:w-80 rounded-xl border border-slate-200 bg-white text-sm shadow-xl">
          <div className="px-4 pb-1 pt-3 text-[0.7rem] font-semibold uppercase tracking-wide text-slate-500">Suas empresas</div>
          <ul className="max-h-80 overflow-auto">
            {lista.map((e) => (
              <li key={e.id}>
                <button type="button" onClick={() => trocar(e)} aria-current={e.ativa || undefined} className="flex w-full items-center gap-3 px-4 py-2.5 text-left transition hover:bg-emerald-50">
                  <div className="min-w-0 flex-1">
                    <div className={`truncate text-slate-900 ${e.ativa ? 'font-semibold' : ''}`}>{e.razao_social}</div>
                    <div className="numeros text-xs text-slate-500">{documento(e.cnpj)}{PERFIS[e.perfil] ? ` · ${PERFIS[e.perfil]}` : ''}</div>
                  </div>
                  {e.ativa && <Check className="h-4 w-4 shrink-0 text-emerald-600" />}
                </button>
              </li>
            ))}
          </ul>
          {erro && <p role="alert" className="px-4 py-2 text-xs text-red-700">{erro}</p>}
          <Link to="/empresa?nova" onClick={() => setAberto(false)} className="flex items-center gap-2 border-t border-slate-100 px-4 py-3 font-semibold text-emerald-700 hover:bg-emerald-50">
            <Plus className="h-4 w-4" /> Cadastrar outra empresa
          </Link>
        </div>
      )}
    </div>
  )
}
