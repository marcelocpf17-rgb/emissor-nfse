import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ErroApi, reais } from '../api'
import { Aviso, Cartao, Titulo } from '../ui'

type Passos = { empresa: boolean; certificado: boolean; cliente: boolean; servico: boolean }
type DadosPainel = {
  mes: { total: string; quantidade: number }; ano: { total: string; quantidade: number }
  limite_mei: string | null; alertas: string[]; empresa: string; ambiente: string
  certificado: { validade: string; dias_restantes: number } | null; passos: Passos
}

const SEM_EMPRESA: Passos = { empresa: false, certificado: false, cliente: false, servico: false }

// Enquanto a configuração não termina, o Início mostra o que falta, em ordem.
function PrimeirosPassos({ passos }: { passos: Passos }) {
  const itens: [keyof Passos, string, string, string][] = [
    ['empresa', 'Cadastrar os dados da empresa', 'CNPJ, município e regime tributário.', '/empresa'],
    ['certificado', 'Enviar o certificado digital A1', 'É ele que assina as notas no Portal Nacional.', '/empresa'],
    ['cliente', 'Cadastrar o primeiro cliente', 'Para quem você emite as notas.', '/clientes'],
    ['servico', 'Cadastrar o primeiro serviço', 'O que você vende, com os códigos fiscais.', '/servicos'],
  ]
  const proximo = itens.find(([k]) => !passos[k])
  return (
    <Cartao className="mb-6">
      <h2 className="text-lg font-semibold">Falta pouco para emitir sua primeira nota</h2>
      <p className="mb-4 text-sm text-slate-500">Conclua a configuração abaixo. O resumo do seu faturamento aparece aqui depois disso.</p>
      <ol className="space-y-2">
        {itens.map(([k, titulo, sub, link], i) => {
          const feito = passos[k]
          const atual = proximo?.[0] === k
          const bloqueado = !passos.empresa && k !== 'empresa'
          return (
            <li key={k} className={`flex items-center gap-4 rounded-lg border px-4 py-3 ${atual ? 'border-emerald-400 bg-emerald-50' : ''}`}>
              <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-sm font-semibold ${feito ? 'bg-emerald-600 text-white' : 'bg-slate-100 text-slate-600'}`}>
                {feito ? '✓' : i + 1}
              </span>
              <div className="flex-1">
                <div className={`text-sm font-medium ${feito ? 'text-slate-400 line-through' : ''}`}>{titulo}</div>
                <div className="text-xs text-slate-500">{sub}</div>
              </div>
              {!feito && !bloqueado && (
                <Link to={link} className={`rounded-lg px-3 py-1.5 text-sm font-medium ${atual ? 'bg-emerald-600 text-white' : 'border text-slate-700'}`}>Fazer agora</Link>
              )}
            </li>
          )
        })}
      </ol>
    </Cartao>
  )
}

export default function Painel() {
  const [d, setD] = useState<DadosPainel | null>(null)
  const [semEmpresa, setSemEmpresa] = useState(false)
  useEffect(() => {
    api.get('/painel').then(setD).catch((ex) => { if (ex instanceof ErroApi && ex.status === 409) setSemEmpresa(true) })
  }, [])

  if (semEmpresa) return <><Titulo>Início</Titulo><PrimeirosPassos passos={SEM_EMPRESA} /></>
  if (!d) return <p className="text-slate-500">Carregando…</p>
  const pronto = Object.values(d.passos).every(Boolean)
  const pctMei = d.limite_mei ? Math.min(100, (Number(d.ano.total) / Number(d.limite_mei)) * 100) : null

  return (
    <>
      <Titulo sub={d.empresa}>Início</Titulo>
      {!pronto && <PrimeirosPassos passos={d.passos} />}
      <div className="mb-6 space-y-2">
        {d.alertas.filter((a) => pronto || !a.startsWith('Envie o certificado')).map((a) =>
          <Aviso key={a} tipo={a.startsWith('Ambiente') ? 'info' : 'atencao'}>{a}</Aviso>)}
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
      {pronto && (
        <Link to="/emitir" className="mt-8 flex items-center justify-center gap-2 rounded-xl bg-emerald-600 px-6 py-5 text-lg font-semibold text-white shadow hover:bg-emerald-700">
          ➕ Emitir uma nota agora
        </Link>
      )}
    </>
  )
}
