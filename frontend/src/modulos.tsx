// Módulos contratados pela empresa. Aqui só se escolhe o que mostrar: quem barra de verdade é o servidor (planos.py).
import { createContext, useContext } from 'react'
import { Link } from 'react-router-dom'
import { LockKeyhole, Package } from 'lucide-react'
import { Cartao } from './ui'

export type Plano = 'notas' | 'financeiro' | 'completo'
export type Modulos = { plano: Plano; notas: boolean; financeiro: boolean; temNotas: boolean; administrador: boolean
  consulta: boolean     // contador convidado: vê tudo e confere os códigos, mas não muda nada
}

export const NOMES_PLANO: Record<Plano, string> = { notas: 'Notas', financeiro: 'Financeiro', completo: 'Notas e Financeiro' }

export const TUDO: Modulos = { plano: 'completo', notas: true, financeiro: true, temNotas: false, administrador: false, consulta: false }
export const ContextoModulos = createContext<Modulos>(TUDO)
export const useModulos = () => useContext(ContextoModulos)

const INCLUI = {
  notas: 'emissão, cancelamento e envio das notas por e-mail',
  financeiro: 'vendas, despesas, boletos, extrato do banco e margem',
}

/** Aparece quando a pessoa chega ao endereço de um módulo que não contratou. */
export function ForaDoPlano({ modulo }: { modulo: 'notas' | 'financeiro' }) {
  return (
    <Cartao className="mx-auto mt-8 max-w-lg text-center">
      <span className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl bg-slate-100 text-slate-500"><LockKeyhole className="h-5 w-5" /></span>
      <h1 className="mt-4 text-lg font-semibold text-slate-900">O módulo {NOMES_PLANO[modulo]} não está no seu plano</h1>
      <p className="mt-2 text-sm text-slate-600">Ele inclui {INCLUI[modulo]}. Para contratar, fale com a equipe do Drux.</p>
      <Link to="/" className="mt-4 inline-block text-sm font-semibold text-emerald-700 underline">Voltar ao Início</Link>
    </Cartao>
  )
}

export function MeuPlano() {
  const { plano, notas, financeiro } = useModulos()
  const falta = !financeiro ? 'financeiro' : !notas ? 'notas' : null
  return (
    <Cartao className="mt-6">
      <div className="flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600"><Package className="h-5 w-5" /></span>
        <div className="pt-0.5">
          <h2 className="font-semibold text-slate-900">Seu plano: {NOMES_PLANO[plano]}</h2>
          {falta && <p className="mt-0.5 text-sm text-slate-500">O módulo {NOMES_PLANO[falta]} pode ser incluído quando você quiser, com os mesmos clientes e serviços. {falta === 'financeiro'
            ? 'O controle começa na contratação: as notas anteriores não viram vendas sozinhas.'
            : 'Os avisos de nota a emitir começam na contratação.'} Para contratar, fale com a equipe do Drux.</p>}
        </div>
      </div>
    </Cartao>
  )
}
