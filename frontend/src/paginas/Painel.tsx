import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, reais } from '../api'
import { Aviso, Cartao, Titulo } from '../ui'

type DadosPainel = {
  mes: { total: string; quantidade: number }; ano: { total: string; quantidade: number }
  limite_mei: string | null; alertas: string[]; empresa: string; ambiente: string
  certificado: { validade: string; dias_restantes: number } | null
}

export default function Painel() {
  const [d, setD] = useState<DadosPainel | null>(null)
  useEffect(() => { api.get('/painel').then(setD).catch(() => {}) }, [])
  if (!d) return <p className="text-slate-500">Carregando…</p>
  const pctMei = d.limite_mei ? Math.min(100, (Number(d.ano.total) / Number(d.limite_mei)) * 100) : null

  return (
    <>
      <Titulo sub={d.empresa}>Início</Titulo>
      <div className="mb-6 space-y-2">
        {d.alertas.map((a) => <Aviso key={a} tipo={a.startsWith('Ambiente') ? 'info' : 'atencao'}>{a}</Aviso>)}
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <Cartao>
          <div className="text-sm text-slate-500">Faturado este mês</div>
          <div className="mt-1 text-2xl font-semibold">{reais(d.mes.total)}</div>
          <div className="text-xs text-slate-500">{d.mes.quantidade} nota(s)</div>
        </Cartao>
        <Cartao>
          <div className="text-sm text-slate-500">Faturado no ano</div>
          <div className="mt-1 text-2xl font-semibold">{reais(d.ano.total)}</div>
          <div className="text-xs text-slate-500">{d.ano.quantidade} nota(s)</div>
        </Cartao>
        <Cartao>
          <div className="text-sm text-slate-500">Certificado digital</div>
          {d.certificado ? (
            <>
              <div className="mt-1 text-2xl font-semibold">{d.certificado.dias_restantes} dias</div>
              <div className="text-xs text-slate-500">até o vencimento</div>
            </>
          ) : <Link to="/empresa" className="mt-2 block text-sm font-medium text-emerald-700 underline">Enviar certificado</Link>}
        </Cartao>
      </div>
      {pctMei !== null && (
        <Cartao className="mt-4">
          <div className="mb-2 flex justify-between text-sm"><span>Limite anual do MEI</span><span>{pctMei.toFixed(0)}% de {reais(d.limite_mei)}</span></div>
          <div className="h-3 rounded-full bg-slate-100">
            <div className={`h-3 rounded-full ${pctMei >= 80 ? 'bg-amber-500' : 'bg-emerald-500'}`} style={{ width: `${pctMei}%` }} />
          </div>
        </Cartao>
      )}
      <Link to="/emitir" className="mt-8 flex items-center justify-center gap-2 rounded-xl bg-emerald-600 px-6 py-5 text-lg font-semibold text-white shadow hover:bg-emerald-700">
        ➕ Emitir uma nota agora
      </Link>
    </>
  )
}
