// Balão de confirmação no meio da tela, no lugar do aviso do navegador (window.confirm).
import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { CircleHelp, TriangleAlert } from 'lucide-react'
import { Botao } from './ui'

type Pergunta = { titulo: string; texto?: string; acao: string; perigo?: boolean }
type Pedido = Pergunta & { responder: (sim: boolean) => void }
let mostrar: ((p: Pedido) => void) | null = null

/** Pergunta antes de agir. Só devolve true quando a pessoa clica no botão da ação; Esc e Voltar devolvem false. */
export function confirmar(pergunta: Pergunta): Promise<boolean> {
  return new Promise((responder) => { if (mostrar) mostrar({ ...pergunta, responder }); else responder(false) })
}

export function BalaoConfirmacao() {
  const [pedido, setPedido] = useState<Pedido | null>(null)
  const balao = useRef<HTMLDialogElement>(null)
  const { pathname } = useLocation()
  useEffect(() => { mostrar = setPedido; return () => { mostrar = null } }, [])
  useEffect(() => {
    if (!pedido || !balao.current) return
    balao.current.returnValue = ''
    balao.current.showModal()
  }, [pedido])
  useEffect(() => { balao.current?.close() }, [pathname])   // trocar de tela (botão voltar) vale como desistir

  const Icone = pedido?.perigo ? TriangleAlert : CircleHelp
  return (
    <dialog ref={balao} role="alertdialog" aria-labelledby="balao-titulo" aria-describedby={pedido?.texto && 'balao-texto'}
      onClose={(e) => { pedido?.responder(e.currentTarget.returnValue === 'sim'); setPedido(null) }}
      className="m-auto w-[calc(100%-2rem)] max-w-md rounded-2xl bg-white p-6 text-slate-800 shadow-2xl ring-1 ring-slate-900/5 backdrop:bg-slate-950/40 backdrop:backdrop-blur-[2px]">
      {pedido && (
        <form method="dialog">
          <div className="flex items-start gap-4">
            <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full ${pedido.perigo ? 'bg-red-50 text-red-600' : 'bg-emerald-50 text-emerald-600'}`}>
              <Icone className="h-5 w-5" />
            </span>
            <div className="min-w-0 flex-1 pt-1.5">
              <h2 id="balao-titulo" className="text-lg font-semibold leading-tight tracking-tight text-slate-900">{pedido.titulo}</h2>
              {pedido.texto && <p id="balao-texto" className="mt-2 text-sm leading-relaxed text-slate-600">{pedido.texto}</p>}
            </div>
          </div>
          <div className="mt-6 flex flex-wrap justify-end gap-3">
            <Botao tipo="secundario" value="nao">Voltar</Botao>
            <Botao tipo={pedido.perigo ? 'perigo' : 'primario'} value="sim">{pedido.acao}</Botao>
          </div>
        </form>
      )}
    </dialog>
  )
}
