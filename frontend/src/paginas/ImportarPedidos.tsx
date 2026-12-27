// Importação do relatório de pedidos (Excel): escolher o arquivo, conferir e só então criar as vendas.
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft, FileSpreadsheet } from 'lucide-react'
import { api, data, documento, hoje, mensagens, paraNumero, formatarNumero, reais, type NotaAutomatica, type Servico, type Venda } from '../api'
import { confirmar } from '../confirmar'
import { Aviso, Botao, Campo, CampoNumero, Cartao, Erros, Escolha, Passo, Titulo } from '../ui'

type Pedido = {
  pedido: string; situacao: 'novo' | 'concluir' | 'existente' | 'cancelado' | 'problema'; aviso: string | null; venda_id: number | null
  cliente: string; documento: string; cliente_id: number | null; email: string | null; fone: string | null; protocolo: string | null
  produto: string; status: string | null; custo: string | null; minimo: string | null; valor: string | null; data: string; vencimento: string; prestado_em: string | null
}
type Produto = { produto: string; quantidade: number; servico_id: number | null; valor: string | null }
type Leitura = { pedidos: Pedido[]; produtos: Produto[]; recargas: { quantidade: number; total: string }; margem_definida: boolean }
type Resultado = { criadas: number; concluidas: number; pulados: number; sem_endereco: string[] }
// valor próprio da linha; null = o preço do produto
type Linha = Pedido & { marcada: boolean; proprio: string | null }

const plural = (n: number, um: string, varios: string) => `${n} ${n === 1 ? um : varios}`

export default function ImportarPedidos() {
  const [linhas, setLinhas] = useState<Linha[] | null>(null)
  const [produtos, setProdutos] = useState<Produto[]>([])
  const [recargas, setRecargas] = useState<Leitura['recargas']>({ quantidade: 0, total: '0' })
  const [margemDefinida, setMargemDefinida] = useState(false)
  const [servicos, setServicos] = useState<Servico[]>([])
  const [automatica, setAutomatica] = useState<NotaAutomatica | null>(null)
  const [notaQuando, setNotaQuando] = useState<NonNullable<Venda['nota_quando']> | ''>('')
  const [erros, setErros] = useState<string[]>([])
  const [ocupado, setOcupado] = useState('')
  const [resultado, setResultado] = useState<Resultado | null>(null)
  const [arquivo, setArquivo] = useState('')
  const seletor = useRef<HTMLInputElement>(null)

  useEffect(() => {
    api.get('/servicos').then(setServicos).catch((ex) => setErros(mensagens(ex)))
    api.get('/nota-automatica').then((a: NotaAutomatica) => {
      setAutomatica(a)
      if (a.ligada && a.quando === 'venda') setNotaQuando('manual')     // várias notas de uma vez só com escolha da pessoa
    }).catch(() => {})
  }, [])

  async function ler(arq: File) {
    setErros([]); setOcupado('Lendo o relatório…')
    const fd = new FormData()
    fd.append('arquivo', arq)
    try {
      const r: Leitura = await api.post('/vendas/pedidos/ler', fd)
      setLinhas(r.pedidos.map((p) => ({ ...p, marcada: p.situacao === 'concluir' || (p.situacao === 'novo' && !p.aviso), proprio: p.valor && formatarNumero(p.valor) })))
      setProdutos(r.produtos.map((p) => ({ ...p, valor: formatarNumero(p.valor) })))
      setRecargas(r.recargas); setMargemDefinida(r.margem_definida); setArquivo(arq.name); setResultado(null)
    } catch (ex) { setErros(mensagens(ex)) } finally {
      setOcupado('')
      if (seletor.current) seletor.current.value = ''
    }
  }

  const mudar = (i: number, x: Partial<Linha>) => setLinhas((l) => l!.map((y, j) => (j === i ? { ...y, ...x } : y)))
  const mudarProduto = (nome: string, x: Partial<Produto>) => setProdutos((l) => l.map((p) => (p.produto === nome ? { ...p, ...x } : p)))
  const produto = (p: Linha) => produtos.find((x) => x.produto === p.produto)
  const preco = (p: Linha) => paraNumero(p.proprio ?? produto(p)?.valor)
  // com custos diferentes no mesmo produto, vale o mais alto
  const maior = (nome: string, k: 'custo' | 'minimo') => Math.max(0, ...linhas!.filter((p) => p.situacao === 'novo' && p.produto === nome).map((p) => Number(p[k] ?? 0)))
  const abaixo = (p: Linha) => Number(preco(p)) > 0 && Number(preco(p)) < Number(p.minimo ?? 0)
  const incompleta = (p: Linha) => p.situacao === 'novo' && (!produto(p)?.servico_id || !Number(preco(p)))

  const marcadas = linhas?.filter((p) => p.marcada) ?? []
  const novas = marcadas.filter((p) => p.situacao === 'novo')
  const concluir = marcadas.filter((p) => p.situacao === 'concluir')
  const faltando = marcadas.filter(incompleta).length
  const total = novas.reduce((s, p) => s + Number(preco(p) ?? 0), 0)
  const fora = linhas?.filter((p) => !['novo', 'concluir'].includes(p.situacao)) ?? []

  async function importar() {
    const saemAgora = automatica?.ligada && (notaQuando || automatica.quando) === 'venda' ? novas.filter((p) => p.prestado_em).length : 0
    if (saemAgora && !await confirmar({ titulo: `Emitir ${plural(saemAgora, 'nota', 'notas')} agora?`, acao: 'Importar e emitir',
      texto: 'Pela sua escolha, a nota das vendas com serviço já prestado sai sozinha em cerca de um minuto.' })) return
    setErros([]); setOcupado('Preparando…')
    try {
      // o relatório não traz endereço, e a nota precisa dele: para empresa, vem do cadastro público do CNPJ
      const cadastros = new Map<string, Record<string, unknown>>()
      const buscar = [...new Set(novas.filter((p) => !p.cliente_id && p.documento.length === 14).map((p) => p.documento))]
      for (const [i, doc] of buscar.entries()) {
        setOcupado(`Buscando endereços: ${i + 1} de ${buscar.length}`)
        try {
          const { razao_social, cep, logradouro, numero, complemento, bairro, cidade, uf, cod_municipio, email, fone } = await api.get(`/cnpj/${doc}`)
          cadastros.set(doc, { nome: razao_social, cep, logradouro, numero, complemento, bairro, cidade, uf, cod_municipio, email, fone })
        } catch { /* entra sem endereço, e o resultado avisa */ }
      }
      setOcupado('Importando…')
      const cliente = (p: Linha) => {
        const c = cadastros.get(p.documento) ?? {}
        return { ...c, nome: c.nome || p.cliente, documento: p.documento, email: p.email ?? c.email, fone: p.fone ?? c.fone }
      }
      const r: Resultado = await api.post('/vendas/pedidos/importar', {
        nota_quando: notaQuando || null,
        concluir: concluir.map((p) => ({ venda_id: p.venda_id, prestado_em: p.prestado_em })),
        novos: novas.map((p) => ({ pedido: p.pedido, protocolo: p.protocolo, produto: p.produto, data: p.data, vencimento: p.vencimento,
          prestado_em: p.prestado_em, servico_id: produto(p)!.servico_id, valor: preco(p), custo: p.custo, cliente: cliente(p) })),
      })
      setResultado(r); setLinhas(null)
      window.scrollTo({ top: 0 })
    } catch (ex) { setErros(mensagens(ex)) } finally { setOcupado('') }
  }

  return (
    <>
      <Link to="/vendas" className="mb-3 inline-flex items-center gap-1.5 text-sm font-medium text-slate-500 hover:text-slate-800"><ArrowLeft className="h-4 w-4" />Vendas</Link>
      <Titulo sub="Traga os pedidos do relatório em Excel. Nada é gravado antes de você conferir.">Importar pedidos</Titulo>
      <input ref={seletor} type="file" accept=".xlsx" aria-label="Relatório de pedidos" className="hidden" onChange={(e) => e.target.files?.[0] && ler(e.target.files[0])} />

      {resultado && <Pronto r={resultado} />}
      {!linhas && (
        <Cartao>
          <div className="flex flex-wrap items-center gap-4">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600"><FileSpreadsheet className="h-5 w-5" /></span>
            <div className="min-w-0 flex-1 basis-60 text-sm text-slate-600">
              Use o arquivo .xlsx do relatório de pedidos. Pode repetir o período: o que já foi importado não entra de novo. O Drux lê o arquivo e não o guarda.
            </div>
            <Botao tipo={resultado ? 'secundario' : 'primario'} carregando={!!ocupado} onClick={() => seletor.current?.click()}>{resultado ? 'Importar outro' : 'Escolher arquivo'}</Botao>
          </div>
        </Cartao>
      )}

      {linhas && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-500">
            <span className="min-w-0 truncate">{arquivo}</span>
            <button className="font-semibold text-slate-600 underline" disabled={!!ocupado} onClick={() => seletor.current?.click()}>Trocar arquivo</button>
          </div>

          {produtos.length > 0 && (
            <Cartao>
              <Passo n={1} titulo="Serviço e preço de cada produto" feito={produtos.every((p) => p.servico_id && Number(paraNumero(p.valor)))}
                sub="O relatório traz o custo, mas não o preço que você cobrou. O Drux lembra a sua escolha na próxima vez." />
              {!servicos.length && <div className="mb-4"><Aviso tipo="atencao">Cadastre antes o serviço em <Link className="underline" to="/servicos">Serviços</Link>.</Aviso></div>}
              <div className="divide-y divide-slate-100">
                {produtos.map((p) => (
                  <div key={p.produto} className="grid items-end gap-3 py-4 first:pt-0 last:pb-0 sm:grid-cols-6">
                    <div className="sm:col-span-6"><span className="text-sm font-medium text-slate-900">{p.produto}</span> <span className="text-xs text-slate-500">{plural(p.quantidade, 'pedido', 'pedidos')}</span></div>
                    <Escolha className="sm:col-span-4" rotulo="Serviço no Drux" value={p.servico_id ?? ''} opcoes={[['', 'Escolha'], ...servicos.map((s) => [s.id, s.nome] as [number, string])]}
                      onChange={(e) => {
                        const s = servicos.find((x) => x.id === Number(e.target.value))
                        mudarProduto(p.produto, { servico_id: s?.id ?? null, valor: p.valor || formatarNumero(s?.valor_padrao) })
                      }} />
                    <CampoNumero className="sm:col-span-2" rotulo="Preço de venda" unidade="R$" valor={p.valor ?? ''} mudar={(v) => mudarProduto(p.produto, { valor: v })} />
                    {maior(p.produto, 'minimo') > 0 && <p className="numeros text-xs text-slate-500 sm:col-span-6">Custo de {reais(maior(p.produto, 'custo'))}. {margemDefinida ? 'Valor mínimo' : 'Valor para empatar'}: {reais(maior(p.produto, 'minimo'))}, com o imposto estimado.</p>}
                  </div>
                ))}
              </div>
            </Cartao>
          )}

          <Cartao>
            <Passo n={2} titulo="Confira os pedidos" sub="Desmarque o que não deve entrar. O valor pode ser mudado em cada pedido." />
            {!linhas.some((p) => ['novo', 'concluir'].includes(p.situacao)) && <Aviso tipo="ok">Não há pedido novo neste relatório.</Aviso>}
            <ul className="divide-y divide-slate-100">
              {linhas.map((p, i) => p.situacao === 'novo' ? (
                <li key={i} className="py-4">
                  <div className="flex gap-3">
                    <input type="checkbox" className="mt-1 h-4 w-4 shrink-0" aria-label={`Importar o pedido ${p.pedido}`} checked={p.marcada} onChange={(e) => mudar(i, { marcada: e.target.checked })} />
                    <div className={`min-w-0 flex-1 ${p.marcada ? '' : 'opacity-60'}`}>
                      <div className="font-medium text-slate-900">{p.cliente} {!p.cliente_id && <span className="ml-1 whitespace-nowrap rounded-full bg-sky-50 px-2 py-0.5 text-xs font-medium text-sky-700">Cliente novo</span>}</div>
                      <div className="numeros text-xs text-slate-500">{documento(p.documento)} · Pedido {p.pedido} de {data(p.data)}{p.status ? ` · ${p.status}` : ''}</div>
                      <div className="text-xs text-slate-500">{p.produto}{p.custo ? ` · custo ${reais(p.custo)}` : ''}</div>
                    </div>
                  </div>
                  {p.aviso && <div className="mt-3 sm:pl-7"><Aviso tipo="atencao">{p.aviso}</Aviso></div>}
                  {p.marcada && (
                    <div className="mt-3 grid gap-3 sm:grid-cols-3 sm:pl-7">
                      <CampoNumero rotulo="Valor da venda" unidade="R$" valor={p.proprio ?? produto(p)?.valor ?? ''} mudar={(v) => mudar(i, { proprio: v === (produto(p)?.valor ?? '') ? null : v })} />
                      <Campo rotulo="Vencimento" type="date" value={p.vencimento} onChange={(e) => e.target.value && mudar(i, { vencimento: e.target.value })} />
                      <Campo rotulo="Serviço prestado em" type="date" max={hoje()} value={p.prestado_em ?? ''} onChange={(e) => mudar(i, { prestado_em: e.target.value || null })} />
                      {abaixo(p) && <p className="text-xs font-medium text-amber-800 sm:col-span-3">Abaixo {margemDefinida ? 'do valor mínimo' : 'do valor para empatar'}, de {reais(p.minimo)}. Você pode importar mesmo assim.</p>}
                    </div>
                  )}
                </li>
              ) : p.situacao === 'concluir' ? (
                <li key={i} className="flex gap-3 py-4">
                  <input type="checkbox" className="mt-1 h-4 w-4 shrink-0" aria-label={`Atualizar o pedido ${p.pedido}`} checked={p.marcada} onChange={(e) => mudar(i, { marcada: e.target.checked })} />
                  <div className="min-w-0 flex-1">
                    <div className="font-medium text-slate-900">{p.cliente}</div>
                    <div className="text-xs text-slate-500">Pedido {p.pedido}, já nas vendas. O relatório mostra que foi concluído: marcar o serviço como prestado em {data(p.prestado_em!)}.</div>
                  </div>
                </li>
              ) : null)}
            </ul>
            <p className="mt-4 text-xs text-slate-500">A data do serviço vem da validação do cliente (AVP) nos pedidos arquivados, e a nota usa essa data. Todas as vendas entram a receber, porque a situação de pagamento do relatório é a da plataforma, e não a do seu cliente.</p>
          </Cartao>

          {(fora.length > 0 || recargas.quantidade > 0) && (
            <Cartao>
              <h2 className="mb-2 font-semibold text-slate-900">Ficam de fora</h2>
              <ul className="space-y-2 text-sm text-slate-600">
                {recargas.quantidade > 0 && <li>{plural(recargas.quantidade, 'recarga', 'recargas')}, {reais(recargas.total)}: é compra de crédito, e não venda. Confira se {recargas.quantidade === 1 ? 'ela está' : 'elas estão'} nas despesas do <Link className="underline" to="/financeiro">Financeiro</Link>.</li>}
                {fora.map((p, i) => (
                  <li key={i} className={p.aviso ? 'text-amber-800' : ''}>Pedido {p.pedido || 'sem número'}, {p.cliente || 'sem nome'}: {p.aviso ?? (p.situacao === 'cancelado' ? 'cancelado no relatório.' : 'já está nas vendas.')}</li>
                ))}
              </ul>
            </Cartao>
          )}

          {automatica?.ligada && novas.length > 0 && (
            <Cartao>
              <Escolha rotulo="Nota fiscal destas vendas" value={notaQuando} onChange={(e) => setNotaQuando(e.target.value as typeof notaQuando)}
                opcoes={[['manual', 'Eu emito'], ['', `Como na empresa: ${automatica.quando === 'venda' ? 'no dia da venda' : 'no dia do recebimento'}`], ['recebimento', 'Sai sozinha no dia do recebimento'], ['venda', 'Sai sozinha agora, se o serviço já foi prestado']]} />
            </Cartao>
          )}

          <Erros lista={erros} />
          {marcadas.length > 0 && (
            <div className="flex flex-wrap items-center justify-end gap-4">
              <span className="text-sm text-slate-600">{faltando ? `Falta o serviço ou o preço em ${plural(faltando, 'pedido', 'pedidos')}.` : novas.length > 0 && <>Total: <b className="numeros">{reais(total)}</b></>}</span>
              <Botao carregando={!!ocupado} disabled={faltando > 0} onClick={importar}>
                {ocupado || (novas.length ? `Importar ${plural(novas.length, 'venda', 'vendas')}` : `Atualizar ${plural(concluir.length, 'venda', 'vendas')}`)}
              </Botao>
            </div>
          )}
        </div>
      )}
      {!linhas && erros.length > 0 && <div className="mt-4"><Erros lista={erros} /></div>}
    </>
  )
}

function Pronto({ r }: { r: Resultado }) {
  return (
    <div className="mb-5 space-y-3">
      <Aviso tipo="ok">
        {[r.criadas > 0 && `${plural(r.criadas, 'venda criada', 'vendas criadas')}.`, r.concluidas > 0 && `${plural(r.concluidas, 'venda atualizada', 'vendas atualizadas')} com a data do serviço.`,
          r.pulados > 0 && `${plural(r.pulados, 'pedido já estava', 'pedidos já estavam')} nas vendas.`].filter(Boolean).join(' ') || 'Nada mudou.'}{' '}
        <Link className="font-semibold underline" to="/vendas">Ver as vendas</Link>
      </Aviso>
      {r.sem_endereco.length > 0 && (
        <Aviso tipo="atencao">
          Complete o endereço em <Link className="font-semibold underline" to="/clientes">Clientes</Link> antes de emitir a nota de: {r.sem_endereco.join(', ')}. O relatório não traz endereço.
        </Aviso>
      )}
    </div>
  )
}
