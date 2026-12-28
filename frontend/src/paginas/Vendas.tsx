import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ChevronRight, Download, FileSpreadsheet, Plus } from 'lucide-react'
import { api, baixarArquivo, data, formatarNumero, hoje, mensagens, paraNumero, reais, type Cliente, type NotaAutomatica, type Servico, type TotaisVendas, type Venda } from '../api'
import { BoletoDaVenda } from '../banco'
import { confirmar } from '../confirmar'
import { PreviaMargem } from '../margem'
import { useModulos } from '../modulos'
import { Aviso, Botao, Campo, CampoNumero, Cartao, Erros, Escolha, Etiqueta, Janela, Situacao, Titulo, Vazio } from '../ui'

const FILTROS = [['todas', 'Todas'], ['a_receber', 'A receber'], ['vencidas', 'Vencidas'], ['recebidas', 'Recebidas'], ['nota_devida', 'Nota ainda não emitida']] as const
type NotaAvulsa = { id: number; numero_nfse: string | null; cliente: string; valor: string; competencia: string; anterior: boolean }

export default function Vendas() {
  const { notas: comNotas, consulta } = useModulos()
  const [lista, setLista] = useState<Venda[] | null>(null)
  const [totais, setTotais] = useState<TotaisVendas | null>(null)
  const [filtro, setFiltro] = useState('todas')
  const [busca, setBusca] = useState('')
  const [erros, setErros] = useState<string[]>([])
  const [editando, setEditando] = useState<Partial<Venda> | null>(null)
  const [aberta, setAberta] = useState<Venda | null>(null)
  const [corrigindo, setCorrigindo] = useState<Venda | null>(null)
  const [params, setParams] = useSearchParams()
  const pedida = params.get('venda')                       // veio de Minhas notas para corrigir esta venda
  useEffect(() => {
    if (!pedida) return
    api.get(`/vendas/${pedida}`).then(setAberta).catch((ex) => setErros(mensagens(ex)))
    setParams({}, { replace: true })
  }, [pedida, setParams])
  const nova = params.get('nova')                          // veio do botão Nova venda do menu
  useEffect(() => {
    if (!nova) return
    setEditando({ data: hoje(), vencimento: hoje() })
    setParams({}, { replace: true })
  }, [nova, setParams])
  const [avulsas, setAvulsas] = useState<NotaAvulsa[]>([])
  const [trazendo, setTrazendo] = useState(false)

  // a lista e o total chegam juntos; a resposta de uma aba ou busca que já mudou é descartada
  const pedido = useRef(0)
  const buscar = useCallback(async () => {
    const n = ++pedido.current
    const q = `situacao=${filtro}&busca=${encodeURIComponent(busca)}`
    try {
      const [l, t] = await Promise.all([api.get(`/vendas?${q}`), api.get(`/vendas/totais?${q}`)])
      if (n === pedido.current) { setLista(l); setTotais(t); setErros([]) }
    } catch (ex) { if (n === pedido.current) throw ex }
  }, [filtro, busca])
  const carregar = useCallback(() => {
    buscar().catch((ex) => { setLista([]); setTotais(null); setErros(mensagens(ex)) })
    if (comNotas) api.get('/vendas/notas-sem-venda').then(setAvulsas).catch(() => {})
  }, [buscar, comNotas])
  const novas = avulsas.filter((n) => !n.anterior).length
  useEffect(() => { const t = setTimeout(carregar, busca ? 300 : 0); return () => clearTimeout(t) }, [carregar, busca])
  // o pagamento entra pelo banco com a tela aberta: atualiza sem recarregar a página
  useEffect(() => {
    let vivo = true
    const atualizar = () => {
      if (document.hidden) return
      buscar().catch(() => {})
      if (aberta) api.get(`/vendas/${aberta.id}`).then((v) => { if (vivo) setAberta(v) }).catch(() => {})
    }
    const t = setInterval(atualizar, 10000)
    document.addEventListener('visibilitychange', atualizar)
    return () => { vivo = false; clearInterval(t); document.removeEventListener('visibilitychange', atualizar) }
  }, [buscar, aberta])

  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-x-4">
        <Titulo sub={comNotas ? 'Do pedido ao recebimento e à nota.' : 'Do pedido ao recebimento.'}>Vendas</Titulo>
        {!consulta && <div className="mb-6 flex flex-wrap gap-2">
          <Link to="/vendas/importar" className="inline-flex h-10 items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 text-sm font-semibold text-slate-700 shadow-sm transition hover:border-slate-300 hover:bg-slate-50"><FileSpreadsheet className="h-4 w-4" />Importar pedidos</Link>
          <Botao onClick={() => setEditando({ data: hoje(), vencimento: hoje() })}><Plus className="h-4 w-4" strokeWidth={2.5} />Nova venda</Botao>
        </div>}
      </div>
      {!comNotas && <div className="mb-4"><Aviso>Seu plano não emite notas. A nota fiscal continua obrigatória a cada serviço prestado: emita pelo Portal Nacional ou pelo sistema que você já usa.</Aviso></div>}
      {avulsas.length > 0 && !novas && (
        <p className="mb-4 text-sm text-slate-500">Falta receber alguma nota de antes do Financeiro? <button className="font-semibold text-emerald-700 underline" onClick={() => setTrazendo(true)}>Trazer nota anterior</button></p>
      )}
      {novas > 0 && (
        <div className="mb-4"><Aviso>
          {novas === 1 ? 'Há 1 nota emitida que ainda não está nas vendas.' : `Há ${novas} notas emitidas que ainda não estão nas vendas.`}{' '}
          <button className="font-semibold underline" onClick={() => setTrazendo(true)}>Trazer para o financeiro</button>
        </Aviso></div>
      )}
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="flex flex-wrap gap-2">
          {FILTROS.filter(([k]) => comNotas || k !== 'nota_devida').map(([k, t]) => (
            <button key={k} onClick={() => setFiltro(k)} aria-pressed={filtro === k}
              className={`h-9 rounded-full px-3.5 text-sm font-medium transition ${filtro === k ? 'bg-slate-900 text-white' : 'border border-slate-200 bg-white text-slate-600 hover:border-slate-300'}`}>{t}</button>
          ))}
        </div>
        <Campo className="w-full sm:ml-auto sm:w-72" rotulo="Buscar" placeholder="Cliente, pedido ou descrição" value={busca} onChange={(e) => setBusca(e.target.value)} />
      </div>
      <Erros lista={erros} />
      {lista === null ? <p className="text-slate-500">Carregando…</p> : !lista.length ? !erros.length && <Vazio>Nenhuma venda aqui.</Vazio> : (
        <>
        {totais && <Cartao className="mb-4 overflow-hidden p-0"><Total t={totais} busca={busca} mostradas={lista.length} /></Cartao>}
        <Cartao className="divide-y divide-slate-100 overflow-hidden p-0">
          {lista.map((v) => (
            <button key={v.id} onClick={() => setAberta(v)} className="flex w-full items-center gap-4 px-5 py-4 text-left transition hover:bg-emerald-50/40">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium text-slate-900">{v.cliente}</div>
                <div className="truncate text-xs text-slate-500">{v.numero_pedido ? `Pedido ${v.numero_pedido} · ` : ''}{v.servico} · {v.recebido_em ? `recebida em ${data(v.recebido_em)}` : `vence em ${data(v.vencimento)}`}</div>
                <div className="mt-2 flex flex-wrap gap-1.5"><Etiqueta s={v.pagamento} />{v.nota_devida && <Etiqueta s="nota_devida" />}{!v.prestado_em && !v.nota && v.pagamento !== 'cancelada' && <Etiqueta s="aguarda_servico" />}<EtiquetaNota v={v} /></div>
              </div>
              <div className="numeros shrink-0 font-semibold text-slate-900">{reais(v.valor)}</div>
              <ChevronRight className="hidden h-4 w-4 shrink-0 text-slate-300 sm:block" />
            </button>
          ))}
          {totais && <section aria-label="Total no fim da lista" className="bg-slate-50 px-5 py-4"><LinhaTotal t={totais} busca={busca} /></section>}
        </Cartao>
        </>
      )}
      {editando && <FormVenda inicial={editando} fechar={() => setEditando(null)} salvo={(v) => { setEditando(null); setAberta(v); carregar() }} />}
      {aberta && <Detalhe v={aberta} mudou={(v) => { setAberta(v); carregar() }} excluida={() => { setAberta(null); carregar() }} fechar={() => setAberta(null)} editar={() => { setEditando(aberta); setAberta(null) }} corrigir={() => { setCorrigindo(aberta); setAberta(null) }} />}
      {corrigindo && <FormVenda inicial={{ ...corrigindo, id: undefined, nota: null, confirmada_por: null }} corrige={corrigindo} fechar={() => setCorrigindo(null)} salvo={(v) => { setCorrigindo(null); setAberta(v); carregar() }} />}
      {trazendo && <TrazerNotas notas={avulsas} fechar={() => setTrazendo(false)} mudou={carregar} />}
    </>
  )
}

const ROTULO_TOTAL = { todas: 'Total vendido', a_receber: 'Total a receber', vencidas: 'Total vencido', recebidas: 'Total recebido', nota_devida: 'Total sem nota emitida' }
const contar = (n: number) => `${n} ${n === 1 ? 'venda' : 'vendas'}`

function LinhaTotal({ t, busca }: { t: TotaisVendas; busca: string }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-4">
      <div className="font-semibold text-slate-900">{ROTULO_TOTAL[t.situacao]}{busca.trim() && ' nesta busca'} <span className="text-sm font-normal text-slate-500">({contar(t.quantidade)})</span></div>
      <div className="numeros text-lg font-semibold text-slate-900">{reais(t.total)}</div>
    </div>
  )
}

/** O resumo completo da aba, no início. No fim da lista fica só a linha do total. */
function Total({ t, busca, mostradas }: { t: TotaisVendas; busca: string; mostradas: number }) {
  const [baixando, setBaixando] = useState(false)
  const [erros, setErros] = useState<string[]>([])
  async function baixar() {
    setErros([]); setBaixando(true)
    try { await baixarArquivo(`/vendas/nota-devida/pdf?busca=${encodeURIComponent(busca)}`, `notas-a-emitir-${hoje()}.pdf`) }
    catch (ex) { setErros(mensagens(ex)) } finally { setBaixando(false) }
  }
  const linhas = t.situacao === 'todas' ? [['Recebido', t.recebidas, t.recebido], ['A receber', t.abertas, t.a_receber], ['Desse valor, vencido', t.vencidas, t.vencido]] as const
    : t.situacao === 'a_receber' && t.vencidas ? [['Desse valor, vencido', t.vencidas, t.vencido]] as const : []
  const diferenca = Number(t.recebido) + Number(t.a_receber) - Number(t.vendido)
  const notas = [
    t.canceladas > 0 && `${t.canceladas === 1 ? 'A venda cancelada não entra' : `As ${t.canceladas} vendas canceladas não entram`} na soma.`,
    (t.situacao === 'todas' || t.situacao === 'recebidas') && Math.abs(diferenca) >= 0.005 && `O recebido é o que entrou: ${reais(Math.abs(diferenca))} a ${diferenca > 0 ? 'mais' : 'menos'} que o valor das vendas.`,
    t.quantidade + t.canceladas > mostradas && `A lista mostra as ${mostradas} mais recentes, e o total soma todas.`,
  ].filter(Boolean)
  return (
    <section aria-label="Total" className="px-5 py-4">
      <LinhaTotal t={t} busca={busca} />
      {linhas.map(([nome, n, valor]) => (
        <div key={nome} className="mt-1.5 flex items-baseline justify-between gap-4 text-sm text-slate-600"><span>{nome} ({n})</span><span className="numeros">{reais(valor)}</span></div>
      ))}
      {notas.length > 0 && <p className="mt-2 text-xs text-slate-500">{notas.join(' ')}</p>}
      {t.situacao === 'nota_devida' && <div className="mt-3"><Botao tipo="secundario" carregando={baixando} onClick={baixar}><Download className="h-4 w-4" />Baixar relatório em PDF</Botao></div>}
      <Erros lista={erros} />
    </section>
  )
}

function EtiquetaNota({ v }: { v: Venda }) {
  if (!v.nota) return null
  return v.nota.situacao === 'autorizada' ? <Etiqueta s="recebida" texto={`Nota ${v.nota.numero_nfse ?? 'emitida'}`} /> : <Situacao s={v.nota.situacao} />
}

function Detalhe({ v, mudou, excluida, fechar, editar, corrigir }: { v: Venda; mudou: (v: Venda) => void; excluida: () => void; fechar: () => void; editar: () => void; corrigir: () => void }) {
  const { notas: comNotas } = useModulos()
  const [passando, setPassando] = useState(false)
  const [dataServico, setDataServico] = useState(hoje)
  const [dataPago, setDataPago] = useState(hoje)
  const [valor, setValor] = useState(formatarNumero(v.valor))
  const [erros, setErros] = useState<string[]>([])
  const [ocupado, setOcupado] = useState(false)
  const [boletoAberto, setBoletoAberto] = useState(false)
  const cancelada = v.pagamento === 'cancelada'

  async function agir(caminho: string, corpo?: unknown) {
    setErros([]); setOcupado(true)
    try { mudou(await api.post(`/vendas/${v.id}/${caminho}`, corpo)) } catch (ex) { setErros(mensagens(ex)) } finally { setOcupado(false) }
  }

  async function excluir() {
    const texto = v.recebido_em ? `O recebimento de ${reais(v.valor_recebido)} também sai do Financeiro. Isso não pode ser desfeito.` : 'Ela some da lista. Isso não pode ser desfeito.'
    if (!await confirmar({ titulo: 'Excluir esta venda?', texto, acao: 'Excluir venda', perigo: true })) return
    setErros([]); setOcupado(true)
    try { await api.del(`/vendas/${v.id}`); excluida() } catch (ex) { setErros(mensagens(ex)); setOcupado(false) }
  }
  const naoExclui = v.nota ? 'Não dá para excluir uma venda com nota.'
    : v.confirmada_por === 'boleto' ? 'Não dá para excluir uma venda com boleto pago. Se ela está errada, corrija e mantenha o recebimento.'
      : v.confirmada_por === 'extrato' ? 'Para excluir, desvincule antes o recebimento do extrato.'
        : boletoAberto && !v.recebido_em ? 'Para excluir ou cancelar, cancele antes o boleto.' : ''

  return (
    <Janela titulo={v.numero_pedido ? `Venda do pedido ${v.numero_pedido}` : 'Venda'} aberta fechar={fechar}>
      <div className="space-y-5">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0"><div className="font-medium text-slate-900">{v.cliente}</div><div className="text-sm text-slate-500">{v.descricao}</div></div>
          <div className="text-right"><div className="numeros text-lg font-semibold">{reais(v.valor)}</div><div className="mt-1"><Etiqueta s={v.pagamento} /></div></div>
        </div>
        {v.observacao && <p className="text-sm text-slate-600">{v.observacao}</p>}

        <Etapa titulo="Recebimento">
          {v.recebido_em ? (
            <>
              <Feito texto={`Recebida em ${data(v.recebido_em)}: ${reais(v.valor_recebido)}`} ocupado={ocupado} textoDesfazer={v.confirmada_por === 'extrato' ? 'Desvincular' : undefined}
                desfazer={v.confirmada_por === 'boleto' ? undefined : async () => { if (v.confirmada_por !== 'extrato' || await confirmar({ titulo: 'Desvincular do extrato?', texto: 'A venda volta a ficar a receber, e o movimento do banco volta a esperar identificação.', acao: 'Desvincular' })) agir('recebimento', {}) }} />
              {v.confirmada_por && <p className="mt-1 text-xs text-slate-500">{v.confirmada_por === 'boleto' ? 'Confirmada pelo banco: boleto pago.' : 'Confirmada pelo extrato do banco.'}{v.corrige_id && ' Veio de uma venda corrigida.'}</p>}
              {v.confirmada_por && (v.nota
                ? <p className="mt-2 text-xs text-slate-500">Venda ou nota errada? Resolva antes a nota em <Link className="underline" to="/notas">Minhas notas</Link>. Depois, passe este recebimento para a venda certa por aqui.</p>
                : !passando ? <button className="mt-2 text-sm font-semibold text-emerald-700 underline" onClick={() => setPassando(true)}>Corrigir a venda e manter o recebimento</button>
                  : <PassarRecebimento v={v} nova={corrigir} passou={mudou} desistir={() => setPassando(false)} />)}
            </>
          ) : cancelada ? <p className="text-sm text-slate-500">{v.recebimento_em ? 'Venda cancelada. O recebimento passou para a venda corrigida.' : 'Venda cancelada.'}</p> : (
            <>
              <BoletoDaVenda v={v} aberto={setBoletoAberto} mudou={async () => mudou(await api.get(`/vendas/${v.id}`))} />
              {!boletoAberto && <>
              <p className="mb-3 text-sm text-slate-500">Vence em {data(v.vencimento)}. Se houve juros, desconto ou imposto retido, informe o valor que entrou.</p>
              <div className="grid items-end gap-3 sm:grid-cols-3">
                <Campo rotulo="Recebido em" type="date" max={hoje()} value={dataPago} onChange={(e) => setDataPago(e.target.value)} />
                <CampoNumero rotulo="Valor que entrou" unidade="R$" valor={valor} mudar={setValor} />
                <Botao carregando={ocupado} disabled={!dataPago || !Number(paraNumero(valor))} onClick={() => agir('recebimento', { data: dataPago, valor: paraNumero(valor) })}>Dar baixa</Botao>
              </div>
              </>}
            </>
          )}
        </Etapa>

        <Etapa titulo="Serviço">
          {v.prestado_em ? (
            <Feito texto={`Prestado em ${data(v.prestado_em)}`} desfazer={v.nota || cancelada ? undefined : () => agir('prestado', {})} ocupado={ocupado} />
          ) : cancelada ? <p className="text-sm text-slate-500">Não prestado.</p> : (
            <div className="grid items-end gap-3 sm:grid-cols-3">
              <Campo rotulo="Prestado em" type="date" max={hoje()} value={dataServico} onChange={(e) => setDataServico(e.target.value)} />
              <Botao carregando={ocupado} disabled={!dataServico} onClick={() => agir('prestado', { data: dataServico })}>Marcar como prestado</Botao>
            </div>
          )}
        </Etapa>

        {!cancelada && (comNotas || v.nota) && (
          <Etapa titulo="Nota fiscal">
            {v.nota ? (
              <div className="flex flex-wrap items-center gap-3 text-sm">
                <Situacao s={v.nota.situacao} />{v.nota.numero_nfse && <span>Nota nº {v.nota.numero_nfse}</span>}
                {Number(v.nota.valor) !== Number(v.valor) && <span className="text-amber-800">Valor da nota: {reais(v.nota.valor)}</span>}
                <Link className="font-semibold text-emerald-700 underline" to="/notas">Ver em Minhas notas</Link>
              </div>
            ) : v.nota_devida ? (
              <>
                {v.nota_auto === 'pendente' ? <Aviso>A nota sai sozinha em cerca de um minuto. Se algo estiver errado, desfaça agora a data do serviço.</Aviso>
                  : v.nota_auto === 'erro' ? <Aviso tipo="atencao">A nota automática não saiu e depende de você. {v.nota_auto_erro}</Aviso>
                    : <Aviso tipo="atencao">O serviço já foi prestado e a nota ainda não foi emitida. Emita agora{v.recebido_em ? '.' : ', mesmo sem o pagamento.'}</Aviso>}
                <Link to={`/emitir?venda=${v.id}`} className="mt-3 inline-flex h-10 items-center rounded-xl bg-emerald-600 px-4 text-sm font-semibold text-white shadow-sm hover:bg-emerald-700">Emitir nota</Link>
              </>
            ) : v.prestado_em ? (
              <>
                <p className="text-sm text-slate-500">O serviço é de antes da contratação do módulo Notas, então o Drux não cobra esta nota. Se ela ainda não foi emitida em outro sistema, emita por aqui.</p>
                <Link to={`/emitir?venda=${v.id}`} className="mt-2 inline-block text-sm font-semibold text-emerald-700 underline">Emitir nota</Link>
              </>
            ) : v.recebido_em
              ? <Aviso>Pagamento adiantado: marque a data do serviço quando ele for prestado para emitir a nota. Confirme com seu contador como tratar o adiantamento.</Aviso>
              : <p className="text-sm text-slate-500">Liberada quando o serviço for marcado como prestado.</p>}
          </Etapa>
        )}

        {!cancelada && (
          <Etapa titulo="Margem">
            {v.sobra === null ? <p className="text-sm text-slate-500">Sem custo informado. Use Editar para incluir e ver quanto sobra.</p> : (
              <>
                <div className="flex items-baseline justify-between gap-3 text-sm">
                  <span>{Number(v.sobra) < 0 ? 'Prejuízo estimado' : v.recebido_em ? 'Sobrou' : 'Deve sobrar'}</span>
                  <span className={`numeros font-semibold ${Number(v.sobra) < 0 ? 'text-red-700' : 'text-slate-900'}`}>{reais(Math.abs(Number(v.sobra)))}</span>
                </div>
                <p className="mt-1 text-xs text-slate-500">Já descontados o custo de {reais(v.custo)} e o imposto estimado.{v.valor_minimo && ` Valor mínimo: ${reais(v.valor_minimo)}.`}</p>
                {v.valor_minimo && Number(v.valor) < Number(v.valor_minimo) && <p className="mt-1 text-xs font-medium text-amber-800">Vendida abaixo do valor mínimo.</p>}
              </>
            )}
          </Etapa>
        )}

        <Erros lista={erros} />
        <div className="border-t border-slate-100 pt-4">
          <div className="flex flex-wrap gap-2">
            <Botao tipo="perigo" disabled={ocupado || !!naoExclui} onClick={excluir}>Excluir venda</Botao>
            {!cancelada && <>
            <Botao tipo="perigo" disabled={ocupado} onClick={async () => { if (await confirmar({ titulo: 'Cancelar esta venda?', texto: 'Isso não pode ser desfeito.', acao: 'Cancelar venda', perigo: true })) agir('cancelar') }}>Cancelar venda</Botao>
            <Botao tipo="secundario" className="ml-auto" onClick={editar}>Editar</Botao>
            </>}
          </div>
          {naoExclui && <p className="mt-2 text-xs text-slate-500">{naoExclui}</p>}
        </div>
      </div>
    </Janela>
  )
}

function PassarRecebimento({ v, nova, passou, desistir }: { v: Venda; nova: () => void; passou: (v: Venda) => void; desistir: () => void }) {
  const [vendas, setVendas] = useState<Venda[]>([])
  const [destino, setDestino] = useState('')
  const [erros, setErros] = useState<string[]>([])
  const [ocupado, setOcupado] = useState(false)
  useEffect(() => { api.get('/vendas?situacao=a_receber').then(setVendas).catch(() => {}) }, [])
  const escolhida = vendas.find((x) => String(x.id) === destino)

  async function passar() {
    if (!escolhida || !await confirmar({ titulo: 'Passar o recebimento?', acao: 'Passar recebimento',
      texto: `Os ${reais(v.valor_recebido)} passam para a venda de ${escolhida.cliente}, de ${reais(escolhida.valor)}. Esta venda fica cancelada. Nada muda no banco.` })) return
    setErros([]); setOcupado(true)
    try { passou(await api.post(`/vendas/${v.id}/passar-recebimento`, { venda_id: escolhida.id })) } catch (ex) { setErros(mensagens(ex)); setOcupado(false) }
  }

  return (
    <div className="mt-3 space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
      <p className="text-sm text-slate-600">O dinheiro continua no banco. Esta venda fica cancelada, e o recebimento passa para a venda certa.</p>
      <Botao onClick={nova}>Criar venda corrigida</Botao>
      {vendas.length > 0 && (
        <div className="grid items-end gap-3 border-t border-slate-200 pt-3 sm:grid-cols-3">
          <Escolha className="sm:col-span-2" rotulo="Ou use uma venda já lançada" value={destino} onChange={(e) => setDestino(e.target.value)}
            opcoes={[['', 'Escolha'], ...vendas.map((x) => [x.id, `${x.cliente}, ${reais(x.valor)}${x.numero_pedido ? `, pedido ${x.numero_pedido}` : ''}`] as [number, string])]} />
          <Botao tipo="secundario" carregando={ocupado} disabled={!destino} onClick={passar}>Passar recebimento</Botao>
        </div>
      )}
      <Erros lista={erros} />
      <button className="text-sm font-semibold text-slate-600 underline" onClick={desistir}>Voltar</button>
    </div>
  )
}

function Etapa({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  return <section className="rounded-xl border border-slate-200 p-4"><h3 className="mb-3 text-sm font-semibold text-slate-900">{titulo}</h3>{children}</section>
}

function Feito({ texto, desfazer, ocupado, textoDesfazer = 'Desfazer' }: { texto: string; textoDesfazer?: string; desfazer?: () => void; ocupado: boolean }) {
  return (
    <div className="flex items-center justify-between gap-3 text-sm"><span>{texto}</span>
      {desfazer && <button disabled={ocupado} onClick={desfazer} className="shrink-0 font-semibold text-slate-600 underline disabled:opacity-50">{textoDesfazer}</button>}</div>
  )
}

function FormVenda({ inicial, corrige, fechar, salvo }: { inicial: Partial<Venda>; corrige?: Venda; fechar: () => void; salvo: (v: Venda) => void }) {
  const { notas: comNotas } = useModulos()
  const [f, setF] = useState<Partial<Venda>>({ ...inicial, valor: formatarNumero(inicial.valor), custo: formatarNumero(inicial.custo) })
  const [clientes, setClientes] = useState<Cliente[] | null>(null)
  const [servicos, setServicos] = useState<Servico[]>([])
  const [automatica, setAutomatica] = useState<NotaAutomatica | null>(null)
  const [erros, setErros] = useState<string[]>([])
  const [ocupado, setOcupado] = useState(false)
  useEffect(() => {
    api.get('/nota-automatica').then(setAutomatica).catch(() => {})
    Promise.all([api.get('/clientes'), api.get('/servicos')]).then(([c, s]) => { setServicos(s); setClientes(c) }).catch((ex) => setErros(mensagens(ex)))
  }, [])
  const set = (k: keyof Venda) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value })
  const comNota = !!inicial.nota && inicial.nota.situacao !== 'rejeitada'
  const travada = !!inicial.confirmada_por || comNota        // cliente e valor
  // cadastro removido depois da venda continua aparecendo na edição dela
  const opcoes = (l: { id: number; nome: string }[], id?: number, nome?: string): [string | number, string][] =>
    [['', 'Escolha'], ...l.map((x) => [x.id, x.nome] as [number, string]), ...(id && nome && !l.some((x) => x.id === id) ? [[id, nome] as [number, string]] : [])]

  function escolherServico(id: number) {
    const s = servicos.find((x) => x.id === id)
    setF({ ...f, servico_id: id || undefined, descricao: s?.descricao ?? f.descricao, valor: f.valor || formatarNumero(s?.valor_padrao), custo: formatarNumero(s?.custo) })
  }
  async function salvar(e: React.FormEvent) {
    e.preventDefault(); setErros([]); setOcupado(true)
    const corpo = { cliente_id: f.cliente_id, servico_id: f.servico_id, numero_pedido: f.numero_pedido, descricao: f.descricao, valor: paraNumero(f.valor), custo: paraNumero(f.custo),
      data: f.data, vencimento: f.vencimento, prestado_em: f.prestado_em, observacao: f.observacao, nota_quando: f.nota_quando }
    try { salvo(await (f.id ? api.put(`/vendas/${f.id}`, corpo) : api.post(corrige ? `/vendas/${corrige.id}/corrigir` : '/vendas', corpo))) } catch (ex) { setErros(mensagens(ex)) } finally { setOcupado(false) }
  }

  return (
    <Janela titulo={corrige ? 'Venda corrigida' : f.id ? 'Editar venda' : 'Nova venda'} aberta fechar={fechar}>
      {clientes && (!clientes.length || !servicos.length) && !f.id && (
        <div className="mb-4"><Aviso tipo="atencao">Cadastre antes {!clientes.length && <Link className="underline" to="/clientes">um cliente</Link>}{!clientes.length && !servicos.length && ' e '}{!servicos.length && <Link className="underline" to="/servicos">um serviço</Link>}.</Aviso></div>
      )}
      {corrige && <div className="mb-4"><Aviso>Corrija o que estava errado. Ao salvar, o recebimento de {reais(corrige.valor_recebido)} passa para esta venda, e a anterior fica cancelada.{comNotas && ' A nota nova não sai sozinha: confira e emita depois.'}</Aviso></div>}
      {inicial.confirmada_por && <div className="mb-4"><Aviso>O banco confirmou o recebimento, então cliente, valor e vencimento estão travados. Para mudar, volte à venda e use "Corrigir a venda e manter o recebimento".</Aviso></div>}
      {comNota && <div className="mb-4"><Aviso>Esta venda já tem nota, então os dados que constam nela estão travados.</Aviso></div>}
      <form onSubmit={salvar} className="grid gap-4 sm:grid-cols-6">
        <Escolha className="sm:col-span-6" rotulo="Cliente" required disabled={travada} value={f.cliente_id ?? ''} onChange={(e) => setF({ ...f, cliente_id: Number(e.target.value) || undefined })} opcoes={opcoes(clientes ?? [], f.cliente_id, f.cliente)} />
        <Escolha className="sm:col-span-4" rotulo="Serviço" required disabled={comNota} value={f.servico_id ?? ''} onChange={(e) => escolherServico(Number(e.target.value))} opcoes={opcoes(servicos, f.servico_id, f.servico)} />
        <CampoNumero className="sm:col-span-2" rotulo="Valor" required disabled={travada} unidade="R$" valor={f.valor ?? ''} mudar={(v) => setF((x) => ({ ...x, valor: v }))} />
        <Campo className="sm:col-span-6" rotulo={comNotas ? 'Descrição (vai na nota)' : 'Descrição'} required disabled={comNota} minLength={3} value={f.descricao ?? ''} onChange={set('descricao')} />
        <Campo className="sm:col-span-2" rotulo="Nº do pedido" maxLength={40} value={f.numero_pedido ?? ''} onChange={set('numero_pedido')} />
        <Campo className="sm:col-span-2" rotulo="Data da venda" type="date" required value={f.data ?? ''} onChange={set('data')} />
        <Campo className="sm:col-span-2" rotulo="Vencimento" type="date" required disabled={!!inicial.confirmada_por || !!corrige} value={f.vencimento ?? ''} onChange={set('vencimento')} />
        <Campo className="sm:col-span-6" rotulo="Serviço prestado em" type="date" disabled={comNota} max={hoje()} value={f.prestado_em ?? ''} onChange={set('prestado_em')} ajuda={`Deixe vazio se ainda não foi prestado.${comNotas ? ' A nota deve ser emitida a partir dessa data.' : ''}`} />
        <CampoNumero className="sm:col-span-2" rotulo="Custo" unidade="R$" valor={f.custo ?? ''} mudar={(v) => setF((x) => ({ ...x, custo: v }))} />
        <p className="self-center text-xs text-slate-500 sm:col-span-4">Só para você ver a margem. {comNotas ? 'Não vai na nota nem entra como despesa.' : 'Não entra como despesa.'}</p>
        <div className="empty:hidden sm:col-span-6"><PreviaMargem custo={f.custo} valor={f.valor} /></div>
        {automatica?.ligada && !corrige && (
          <Escolha className="sm:col-span-6" rotulo="Nota fiscal" value={f.nota_quando ?? ''} onChange={(e) => setF({ ...f, nota_quando: (e.target.value || null) as Venda['nota_quando'] })}
            opcoes={[['', `Como na empresa: ${automatica.quando === 'venda' ? 'no dia da venda' : 'no dia do recebimento'}`], ['recebimento', 'Sai sozinha no dia do recebimento'], ['venda', 'Sai sozinha no dia da venda'], ['manual', 'Eu emito']]}
            ajuda={(f.nota_quando ?? automatica.quando) === 'venda' && !f.prestado_em ? 'Para a nota sair hoje, preencha a data em que o serviço foi prestado.' : 'A nota só sai com o serviço prestado.'} />
        )}
        <Campo className="sm:col-span-6" rotulo="Observação (só para você)" maxLength={500} value={f.observacao ?? ''} onChange={set('observacao')} />
        <div className="sm:col-span-6"><Erros lista={erros} /></div>
        <div className="flex justify-end sm:col-span-6"><Botao carregando={ocupado}>Salvar</Botao></div>
      </form>
    </Janela>
  )
}

function TrazerNotas({ notas, fechar, mudou }: { notas: NotaAvulsa[]; fechar: () => void; mudou: () => void }) {
  const temAnterior = notas.some((n) => n.anterior)
  const [datas, setDatas] = useState<Record<number, string>>({})
  const [erros, setErros] = useState<string[]>([])
  const [ocupada, setOcupada] = useState<number | null>(null)
  async function trazer(id: number) {
    setErros([]); setOcupada(id)
    try { await api.post('/vendas/da-nota', { nota_id: id, recebido_em: datas[id] || null }); mudou() } catch (ex) { setErros(mensagens(ex)) } finally { setOcupada(null) }
  }
  return (
    <Janela titulo="Notas fora do financeiro" aberta fechar={fechar}>
      <p className="mb-4 text-sm text-slate-500">Informe quando cada nota foi paga. Sem data, ela entra como valor a receber.{temAnterior && ' As anteriores ao Financeiro são opcionais: traga só as que você quer acompanhar.'}</p>
      <Erros lista={erros} />
      {!notas.length ? <p className="text-sm">Tudo certo: todas as notas estão nas vendas.</p> : (
        <ul className="divide-y divide-slate-100">
          {[...notas].sort((a, b) => Number(a.anterior) - Number(b.anterior)).map((n) => (
            <li key={n.id} className="flex flex-wrap items-end gap-3 py-3">
              <div className="min-w-0 flex-1 basis-52"><div className="truncate text-sm font-medium">{n.cliente}</div><div className="numeros text-xs text-slate-500">Nota {n.numero_nfse ?? '—'} · {data(n.competencia)} · {reais(n.valor)}{n.anterior && ' · anterior ao Financeiro'}</div></div>
              <Campo rotulo="Recebida em" type="date" max={hoje()} value={datas[n.id] ?? ''} onChange={(e) => setDatas({ ...datas, [n.id]: e.target.value })} />
              <Botao tipo="secundario" className="h-11" carregando={ocupada === n.id} disabled={ocupada !== null} onClick={() => trazer(n.id)}>Trazer</Botao>
            </li>
          ))}
        </ul>
      )}
    </Janela>
  )
}
