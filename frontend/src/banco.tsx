// Banco Inter: conexão (Minha empresa), boleto (detalhe da venda) e extrato (Financeiro).
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Copy, Landmark, RefreshCw } from 'lucide-react'
import { api, baixarArquivo, CATEGORIAS, data, formatarNumero, hoje, mensagens, paraNumero, reais, type Boleto, type ContaBanco, type Movimento, type NotaAutomatica as Automatica, type Venda } from './api'
import { confirmar } from './confirmar'
import { useModulos } from './modulos'
import { Aviso, Botao, Campo, CampoNumero, Cartao, Erros, Escolha, Etiqueta, Janela, NotaDoRecebimento, Vazio } from './ui'

const somarDias = (n: number) => new Date(Date.parse(`${hoje()}T12:00Z`) + n * 86_400_000).toISOString().slice(0, 10)
const quando = (iso: string) => new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })

// ---------------------------------------------------------------- conexão
export function ConexaoInter() {
  const { notas } = useModulos()
  const [conta, setConta] = useState<ContaBanco | null>(null)
  const [trocar, setTrocar] = useState(false)
  const [erros, setErros] = useState<string[]>([])
  const [ocupado, setOcupado] = useState(false)
  const [f, setF] = useState({ client_id: '', segredo: '', conta: '', desde: `${hoje().slice(0, 7)}-01` })
  const [arquivos, setArquivos] = useState<File[]>([])
  const [consentimento, setConsentimento] = useState(false)
  const cartao = useRef<HTMLDivElement>(null)
  useEffect(() => { api.get('/banco').then(setConta).catch(() => {}) }, [])
  useEffect(() => { if (conta && window.location.hash === '#inter') cartao.current?.scrollIntoView() }, [conta === null]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!conta) return null
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value })

  async function agir(acao: () => Promise<ContaBanco>) {
    setErros([]); setOcupado(true)
    try { setConta(await acao()); return true } catch (ex) { setErros(mensagens(ex)); return false } finally { setOcupado(false) }
  }
  async function enviar(e: React.FormEvent) {
    e.preventDefault()
    const fd = new FormData()
    Object.entries({ ...f, consentimento: String(consentimento) }).forEach(([k, v]) => fd.append(k, v))
    arquivos.forEach((a) => fd.append('arquivos', a))
    if (await agir(() => api.post('/banco', fd))) { setTrocar(false); setArquivos([]); setConsentimento(false); setF({ ...f, client_id: '', segredo: '' }) }
  }

  return (
    <div ref={cartao} id="inter" className="scroll-mt-24">
      <Cartao className="mt-6">
        <div className="mb-5 flex items-start gap-3">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600"><Landmark className="h-5 w-5" strokeWidth={1.75} /></span>
          <div><h2 className="font-semibold text-slate-900">Conta no Banco Inter</h2>
            <p className="text-sm text-slate-500">Para emitir boletos e ler o extrato. O Drux não tem como pagar, transferir ou fazer Pix.</p></div>
        </div>
        {conta.conectado && !trocar ? (
          <div className="space-y-3">
            <dl className="grid grid-cols-3 gap-x-4 gap-y-2.5 rounded-xl bg-slate-50 p-4 text-sm">
              <dt className="text-slate-500">Situação</dt><dd className="col-span-2">{conta.erro ? 'Conectada, com falha na última leitura' : 'Conectada'}</dd>
              {conta.conta && <><dt className="text-slate-500">Conta</dt><dd className="col-span-2">{conta.conta}</dd></>}
              <dt className="text-slate-500">Última leitura</dt><dd className="col-span-2">{conta.extrato_em ? quando(conta.extrato_em) : 'Ainda não houve'}</dd>
              <dt className="text-slate-500">Chaves até</dt><dd className="col-span-2">{data(conta.validade)} ({conta.dias_restantes} dias)</dd>
            </dl>
            {conta.erro && <Aviso tipo="atencao">{conta.erro}</Aviso>}
            <Erros lista={erros} />
            <div className="flex flex-wrap gap-2">
              <Botao carregando={ocupado} onClick={() => agir(() => api.post('/banco/atualizar'))}>Atualizar agora</Botao>
              <Botao tipo="secundario" onClick={() => setTrocar(true)}>Trocar chaves</Botao>
              <Botao tipo="perigo" disabled={ocupado} onClick={async () => { if (await confirmar({ titulo: 'Apagar as chaves do Inter?', texto: 'Os boletos já emitidos continuam valendo no banco, mas o Drux deixa de saber quando forem pagos.', acao: 'Apagar chaves', perigo: true })) agir(() => api.del('/banco')) }}>Desconectar</Botao>
            </div>
            {notas && <NotaAutomatica />}
          </div>
        ) : (
          <form onSubmit={enviar} className="grid gap-4 sm:grid-cols-6">
            <details className="rounded-xl border border-slate-200 px-4 py-3 text-sm sm:col-span-6">
              <summary className="cursor-pointer font-semibold text-slate-900">Como criar as chaves no Inter</summary>
              <ol className="mt-3 list-decimal space-y-1.5 pl-5 text-slate-600">
                <li>No computador, entre no Internet Banking da empresa e abra <b>Soluções para sua empresa</b>, <b>Nova integração</b>.</li>
                <li>Dê o nome Drux e escolha só a conta que recebe as vendas.</li>
                <li>Nas permissões, marque somente a consulta de extrato e saldo, e a emissão, consulta e cancelamento de cobranças (boleto com Pix). Deixe pagamentos, Pix e transferências desmarcados.</li>
                <li>Confirme com o código do celular e espere o Inter liberar a integração.</li>
                <li>Baixe a chave e o certificado e copie o Client ID e o Client Secret. O Client Secret aparece uma única vez.</li>
                <li>Preencha os campos abaixo. Não mande esses dados por e-mail nem por conversa.</li>
              </ol>
              <p className="mt-3 text-slate-500">Os nomes dos menus podem mudar no site do banco. Para o boleto sair com o QR Code do Pix, a conta precisa ter uma chave Pix.</p>
            </details>
            <Campo className="sm:col-span-3" rotulo="Client ID" required minLength={8} autoComplete="off" value={f.client_id} onChange={set('client_id')} />
            <Campo className="sm:col-span-3" rotulo="Client Secret" type="password" required minLength={6} autoComplete="new-password" value={f.segredo} onChange={set('segredo')} />
            <label className="block sm:col-span-6">
              <span className="mb-1.5 block text-[0.8rem] font-medium text-slate-600">Certificado e chave (os arquivos .crt e .key, ou o .zip do banco)</span>
              <input type="file" multiple accept=".crt,.key,.pem,.cer,.zip" required onChange={(e) => setArquivos([...(e.target.files ?? [])])} className="block w-full rounded-xl border border-dashed border-slate-300 bg-slate-50/60 p-3" />
            </label>
            {!conta.conectado && <Campo className="sm:col-span-3" rotulo="Trazer o extrato desde" type="date" required min={somarDias(-89)} max={hoje()} value={f.desde} onChange={set('desde')} />}
            <Campo className="sm:col-span-3" rotulo="Conta corrente" inputMode="numeric" maxLength={20} value={f.conta} onChange={set('conta')} ajuda="Só se a integração tiver mais de uma conta." />
            <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-slate-200 px-4 py-3 text-sm leading-relaxed transition hover:bg-slate-50 sm:col-span-6">
              <input type="checkbox" className="mt-1 shrink-0" checked={consentimento} onChange={(e) => setConsentimento(e.target.checked)} />
              <span>Autorizo o Drux a guardar estas chaves de forma criptografada e a usá-las somente para ler o saldo e o extrato e para emitir, consultar e cancelar boletos desta empresa. Posso desconectar a qualquer momento.</span>
            </label>
            <div className="sm:col-span-6"><Erros lista={erros} /></div>
            <div className="flex gap-2 sm:col-span-6">
              <Botao carregando={ocupado} disabled={!arquivos.length || !consentimento}>Conectar</Botao>
              {conta.conectado && <Botao type="button" tipo="secundario" onClick={() => { setTrocar(false); setErros([]) }}>Voltar</Botao>}
            </div>
          </form>
        )}
      </Cartao>
    </div>
  )
}

function NotaAutomatica() {
  const [estado, setEstado] = useState<Automatica | null>(null)
  const [erros, setErros] = useState<string[]>([])
  const [ocupado, setOcupado] = useState(false)
  useEffect(() => {
    const ler = () => { api.get('/nota-automatica').then(setEstado).catch(() => {}) }
    ler()
    window.addEventListener('ambiente-trocado', ler)   // a escolha vale só no ambiente em que foi feita
    return () => window.removeEventListener('ambiente-trocado', ler)
  }, [])
  if (!estado) return null
  const real = estado.ambiente === 'producao'
  async function mudar(opcao: string) {
    const ligada = opcao !== 'manual'
    if (ligada && !estado!.ligada && real && !await confirmar({ titulo: 'Ligar a nota automática?', texto: 'As notas terão validade jurídica e sairão sem você conferir uma a uma.', acao: 'Ligar' })) return
    setErros([]); setOcupado(true)
    try { setEstado(await api.put('/nota-automatica', ligada ? { ligada, quando: opcao } : { ligada })) } catch (ex) { setErros(mensagens(ex)) } finally { setOcupado(false) }
  }
  return (
    <div className="space-y-3 border-t border-slate-100 pt-4">
      <Escolha rotulo="Quando emitir a nota das vendas" value={estado.ligada ? estado.quando : 'manual'} disabled={ocupado} onChange={(e) => mudar(e.target.value)}
        opcoes={[['manual', 'Eu emito cada nota'], ['recebimento', 'Sozinha, no dia em que o banco confirmar o pagamento'], ['venda', 'Sozinha, no dia da venda, sem esperar o pagamento']]}
        ajuda="É o padrão. Em cada venda você pode escolher diferente." />
      {estado.ligada && <Aviso>
        A nota só sai com o serviço prestado, porque ela documenta o serviço (DF: Decreto 43.982/2022, art. 3º). Se o cliente pagar antes, a nota espera a data do serviço. {estado.quando === 'recebimento' && 'Se o serviço vier antes do pagamento, a nota já deve ser emitida: nessas vendas, escolha o dia da venda. '}
        {real ? 'As notas são reais, com validade jurídica.' : 'Vale só no ambiente de testes. Na produção, é preciso ligar de novo.'}
      </Aviso>}
      <Erros lista={erros} />
    </div>
  )
}

// ---------------------------------------------------------------- boleto da venda
const BOLETO: Record<string, [string, string]> = {
  CONFIRMANDO: ['aberto', 'Confirmando com o banco'], EM_PROCESSAMENTO: ['aberto', 'Em registro no banco'], A_RECEBER: ['a_receber', 'Aguardando pagamento'],
  ATRASADO: ['vencida', 'Atrasado'], PROTESTO: ['vencida', 'Em protesto'], RECEBIDO: ['recebida', 'Pago'], MARCADO_RECEBIDO: ['nota_devida', 'Marcado como recebido no Inter'],
  CANCELADO: ['cancelada', 'Cancelado'], EXPIRADO: ['cancelada', 'Expirado'], FALHA_EMISSAO: ['cancelada', 'Não emitido'],
}

export function BoletoDaVenda({ v, aberto, mudou }: { v: Venda; aberto: (sim: boolean) => void; mudou: () => void }) {
  const { notas } = useModulos()
  const [conta, setConta] = useState<ContaBanco | null>(null)
  const [lista, setLista] = useState<Boleto[]>([])
  const [emitindo, setEmitindo] = useState(false)
  const [vencimento, setVencimento] = useState(v.vencimento > hoje() ? v.vencimento : somarDias(1))
  const [valor, setValor] = useState(formatarNumero(v.valor))
  const [encargos, setEncargos] = useState(false)
  const [erros, setErros] = useState<string[]>([])
  const [ocupado, setOcupado] = useState(false)
  const [copiado, setCopiado] = useState('')
  const receber = useCallback((l: Boleto[], conectado: boolean) => { setLista(l); aberto(conectado && l.some((b) => b.aberto)) }, [aberto])
  useEffect(() => {
    // quem não vê o financeiro (sem /banco) também não emite boleto
    Promise.all([api.get('/banco'), api.get(`/vendas/${v.id}/boletos`)]).then(([c, l]) => { setConta(c); receber(l, c.conectado) }).catch(() => {})
  }, [v.id, receber])
  if (!conta?.conectado) return null
  const atual = lista[0]

  async function agir(acao: () => Promise<unknown>) {
    setErros([]); setOcupado(true)
    try { await acao(); receber(await api.get(`/vendas/${v.id}/boletos`), true); setEmitindo(false); mudou() } catch (ex) { setErros(mensagens(ex)) } finally { setOcupado(false) }
  }
  function copiar(texto: string, qual: string) {
    navigator.clipboard.writeText(texto).then(() => { setCopiado(qual); setTimeout(() => setCopiado(''), 2500) }).catch(() => setErros(['Não foi possível copiar. Abra o PDF do boleto.']))
  }
  const [cor, texto] = atual ? BOLETO[atual.situacao] ?? ['cancelada', atual.situacao] : ['', '']

  return (
    <div className={`space-y-3 ${atual?.aberto ? '' : 'mb-4 border-b border-slate-100 pb-4'}`}>
      {atual && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <Etiqueta s={cor} texto={atual.aberto && atual.cancelando ? 'Cancelando no banco' : texto} />
          <span>Boleto de {reais(atual.valor)}, vencimento {data(atual.vencimento)}</span>
        </div>
      )}
      {atual?.situacao === 'MARCADO_RECEBIDO' && <Aviso tipo="atencao">Alguém marcou este boleto como recebido no Inter, mas o banco não viu o dinheiro entrar. Se recebeu por outro meio, dê a baixa abaixo.</Aviso>}
      {atual?.aberto ? (
        <>
          <div className="flex flex-wrap gap-2">
            {atual.pdf && <Botao disabled={ocupado} onClick={() => agir(() => baixarArquivo(`/boletos/${atual.id}/pdf`, `boleto-venda-${v.id}.pdf`))}>Baixar boleto</Botao>}
            {atual.linha_digitavel && <Botao tipo="secundario" onClick={() => copiar(atual.linha_digitavel!, 'linha')}><Copy className="h-4 w-4" />{copiado === 'linha' ? 'Copiado' : 'Linha digitável'}</Botao>}
            {atual.pix && <Botao tipo="secundario" onClick={() => copiar(atual.pix!, 'pix')}><Copy className="h-4 w-4" />{copiado === 'pix' ? 'Copiado' : 'Pix copia e cola'}</Botao>}
          </div>
          <div className="flex flex-wrap gap-x-5 gap-y-2 text-sm">
            <button disabled={ocupado} className="font-semibold text-slate-600 underline disabled:opacity-50" onClick={() => agir(() => api.post('/banco/atualizar'))}>Conferir pagamento</button>
            {!atual.cancelando && <button disabled={ocupado} className="font-semibold text-red-700 underline disabled:opacity-50" onClick={async () => { if (await confirmar({ titulo: 'Cancelar este boleto no banco?', texto: 'Isso não pode ser desfeito.', acao: 'Cancelar boleto', perigo: true })) agir(() => api.post(`/boletos/${atual.id}/cancelar`)) }}>Cancelar boleto</button>}
          </div>
          <p className="text-sm text-slate-500">Quando o banco confirmar o pagamento, a baixa entra sozinha.{notas && !v.prestado_em && ' A nota continua dependendo da data do serviço.'}</p>
        </>
      ) : emitindo ? (
        <div className="grid items-end gap-3 sm:grid-cols-2">
          <Campo rotulo="Vencimento do boleto" type="date" min={hoje()} value={vencimento} onChange={(e) => setVencimento(e.target.value)} />
          <CampoNumero rotulo="Valor do boleto" unidade="R$" valor={valor} mudar={setValor} />
          <label className="flex items-start gap-2 text-sm sm:col-span-2"><input type="checkbox" className="mt-1" checked={encargos} onChange={(e) => setEncargos(e.target.checked)} />
            <span>Cobrar multa de 2% e juros de 1% ao mês depois do vencimento <span className="block text-xs text-slate-500">Só se isso foi combinado com o cliente. O boleto aceita pagamento até 30 dias após o vencimento.</span></span></label>
          <div className="flex gap-2 sm:col-span-2">
            <Botao carregando={ocupado} disabled={!vencimento || !Number(paraNumero(valor))} onClick={() => agir(() => api.post(`/vendas/${v.id}/boletos`, { vencimento, valor: paraNumero(valor), encargos }))}>Emitir boleto</Botao>
            <Botao tipo="secundario" disabled={ocupado} onClick={() => setEmitindo(false)}>Voltar</Botao>
          </div>
        </div>
      ) : <Botao tipo="secundario" onClick={() => setEmitindo(true)}>{atual ? 'Emitir outro boleto' : 'Emitir boleto do Inter'}</Botao>}
      <Erros lista={erros} />
    </div>
  )
}

// ---------------------------------------------------------------- extrato
export function Extrato({ mes, banco, mudou }: { mes: string; banco: Extract<ContaBanco, { conectado: true }>; mudou: () => void }) {
  const [pendentes, setPendentes] = useState(banco.a_identificar > 0)
  const [lista, setLista] = useState<Movimento[] | null>(null)
  const [erros, setErros] = useState<string[]>([])
  const [ocupado, setOcupado] = useState(false)
  const [aberto, setAberto] = useState<Movimento | null>(null)
  const carregar = useCallback(() => {
    api.get(`/banco/movimentos?mes=${mes}&pendentes=${pendentes}`).then((l) => { setLista(l); setErros([]) }).catch((ex) => setErros(mensagens(ex)))
  }, [mes, pendentes])
  useEffect(carregar, [carregar, banco.extrato_em])
  const [regras, setRegras] = useState<Regra[]>([])
  const lerRegras = useCallback(() => { api.get('/banco/regras').then(setRegras).catch(() => {}) }, [])
  useEffect(lerRegras, [lerRegras])

  async function agir(caminho: string) {
    setErros([]); setOcupado(true)
    try { await api.post(caminho); carregar(); mudou() } catch (ex) { setErros(mensagens(ex)) } finally { setOcupado(false) }
  }

  return (
    <div className="space-y-4">
      <Cartao className="flex flex-wrap items-center justify-between gap-4 p-4">
        <div><div className="text-[0.8rem] font-medium text-slate-500">Saldo no Inter</div>
          <div className="numeros text-xl font-semibold text-slate-900">{banco.saldo === null ? 'Ainda não lido' : reais(banco.saldo)}</div>
          {banco.extrato_em && <div className="text-xs text-slate-500">Lido em {quando(banco.extrato_em)}</div>}</div>
        <Botao tipo="secundario" carregando={ocupado} onClick={() => agir('/banco/atualizar')}><RefreshCw className="h-4 w-4" />Atualizar</Botao>
      </Cartao>
      {banco.erro && <Aviso tipo="atencao">{banco.erro} <Link className="font-semibold underline" to="/empresa#inter">Ver conexão</Link></Aviso>}
      <label className="flex w-fit cursor-pointer items-center gap-2 text-sm"><input type="checkbox" checked={pendentes} onChange={(e) => setPendentes(e.target.checked)} />Só os que faltam identificar (de todos os meses)</label>
      <Erros lista={erros} />
      {lista === null ? <p className="text-slate-500">Carregando…</p> : !lista.length ? <Vazio>{pendentes ? 'Tudo identificado.' : 'Nenhum movimento neste mês.'}</Vazio> : (
        <Cartao className="overflow-hidden p-0"><ul className="divide-y divide-slate-100">
          {lista.map((x) => (
            <li key={x.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3.5">
              <div className="min-w-0 basis-full sm:flex-1 sm:basis-52">
                <div className="truncate text-sm font-medium text-slate-900">{x.pessoa ?? x.descricao ?? x.titulo}</div>
                <div className="truncate text-xs text-slate-500">{data(x.data)} · {x.titulo}</div>
                {x.ligado && (x.venda_id ? <Link to={`/vendas?venda=${x.venda_id}`} className="block truncate text-xs text-emerald-700 hover:underline">{x.ligado}</Link> : <div className="truncate text-xs text-emerald-700">{x.ligado}</div>)}
                {x.nota && x.venda_id && <div className="mt-1.5"><NotaDoRecebimento nota={x.nota} venda={x.venda_id} /></div>}
                {x.ignorado && <div className="text-xs text-slate-500">Fora do resumo</div>}
              </div>
              <span className={`numeros text-sm font-semibold sm:w-32 sm:text-right ${x.entrada ? 'text-emerald-700' : 'text-slate-900'}`}>{x.entrada ? '+' : '−'} {reais(x.valor)}</span>
              <span className="ml-auto w-24 text-right text-sm font-semibold sm:ml-0">
                {!x.ligado && !x.ignorado ? <button className="text-emerald-700 hover:underline" onClick={() => setAberto(x)}>Identificar</button>
                  : x.pelo_boleto ? <span className="font-medium text-slate-500">Boleto</span>
                    : <button disabled={ocupado} className="text-slate-600 hover:underline disabled:opacity-50" onClick={() => agir(`/banco/movimentos/${x.id}/desfazer`)}>Desfazer</button>}
              </span>
            </li>
          ))}
        </ul></Cartao>
      )}
      {aberto && <Identificar x={aberto} fechar={() => setAberto(null)} feito={() => { setAberto(null); carregar(); lerRegras(); mudou() }} />}
      {regras.length > 0 && (
        <details className="text-sm"><summary className="cursor-pointer font-semibold text-slate-700">Regras automáticas ({regras.length})</summary>
          <ul className="mt-2 divide-y divide-slate-100">{regras.map((r) => (
            <li key={r.id} className="flex items-center justify-between gap-3 py-2"><span className="min-w-0">{r.entrada ? 'Entrada' : 'Saída'} com "{r.texto}": {r.descricao} ({r.categoria})</span>
              <button className="shrink-0 font-semibold text-slate-600 underline" onClick={async () => { if (await confirmar({ titulo: 'Apagar esta regra?', texto: 'Os lançamentos já feitos ficam.', acao: 'Apagar regra', perigo: true })) api.del(`/banco/regras/${r.id}`).then(lerRegras).catch((ex) => setErros(mensagens(ex))) }}>Apagar</button></li>
          ))}</ul></details>
      )}
    </div>
  )
}

type Regra = { id: number; texto: string; entrada: boolean; descricao: string; categoria: string }
type Opcao = { tipo: 'venda' | 'lancamento'; id: number; texto: string; pedido: string | null; valor: string; vencimento: string; baixado: boolean; provavel: boolean; nota?: string | null }

function Identificar({ x, fechar, feito }: { x: Movimento; fechar: () => void; feito: () => void }) {
  const [opcoes, setOpcoes] = useState<Opcao[] | null>(null)
  const [todas, setTodas] = useState(false)
  const [descricao, setDescricao] = useState((x.pessoa ?? x.descricao ?? x.titulo).slice(0, 200))
  const [categoria, setCategoria] = useState('')
  const [sempre, setSempre] = useState(false)
  const [texto, setTexto] = useState((x.pessoa ?? x.descricao ?? x.titulo).slice(0, 100))
  const [erros, setErros] = useState<string[]>([])
  const [ocupado, setOcupado] = useState(false)
  useEffect(() => { api.get(`/banco/movimentos/${x.id}/opcoes`).then(setOpcoes).catch((ex) => { setOpcoes([]); setErros(mensagens(ex)) }) }, [x.id])
  async function agir(caminho: string, corpo?: unknown) {
    setErros([]); setOcupado(true)
    try { await api.post(`/banco/movimentos/${x.id}/${caminho}`, corpo); feito() } catch (ex) { setErros(mensagens(ex)); setOcupado(false) }
  }
  const provaveis = (opcoes ?? []).filter((o) => o.provavel)
  const visiveis = todas ? opcoes ?? [] : provaveis

  return (
    <Janela titulo={x.entrada ? 'O que é esta entrada?' : 'O que é esta saída?'} aberta fechar={fechar}>
      <div className="space-y-5">
        <div className="flex items-start justify-between gap-4"><div className="min-w-0"><div className="font-medium text-slate-900">{x.pessoa ?? x.titulo}</div><div className="text-sm text-slate-500">{data(x.data)} · {x.titulo}{x.descricao ? ` · ${x.descricao}` : ''}</div></div>
          <div className="numeros shrink-0 text-lg font-semibold">{reais(x.valor)}</div></div>
        <section>
          <h3 className="mb-2 text-sm font-semibold text-slate-900">{x.entrada ? 'É o pagamento de uma venda ou receita registrada' : 'É uma despesa já registrada'}</h3>
          {opcoes === null ? <p className="text-sm text-slate-500">Procurando…</p> : !visiveis.length ? <p className="text-sm text-slate-500">{opcoes.length ? 'Nenhuma com o mesmo valor ou cliente.' : 'Nenhuma em aberto.'}</p> : (
            <ul className="max-h-64 divide-y divide-slate-100 overflow-y-auto rounded-xl border border-slate-200">
              {visiveis.map((o) => (
                <li key={o.tipo + o.id}><button disabled={ocupado} onClick={() => agir('ligar', o.tipo === 'venda' ? { venda_id: o.id } : { lancamento_id: o.id })} className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left text-sm hover:bg-emerald-50/40 disabled:opacity-50">
                  <span className="min-w-0"><span className="block truncate font-medium">{o.texto}</span><span className="text-xs text-slate-500">{o.pedido ? `Pedido ${o.pedido} · ` : ''}{o.nota ? `Nota nº ${o.nota} · ` : ''}{o.baixado ? 'já com baixa' : `vence em ${data(o.vencimento)}`}</span></span>
                  <span className="numeros shrink-0 font-semibold">{reais(o.valor)}</span></button></li>
              ))}
            </ul>
          )}
          {!todas && opcoes && opcoes.length > provaveis.length && <button className="mt-2 text-sm font-semibold text-emerald-700 underline" onClick={() => setTodas(true)}>Mostrar todas em aberto</button>}
        </section>
        <section className="border-t border-slate-100 pt-4">
          <h3 className="mb-3 text-sm font-semibold text-slate-900">{x.entrada ? 'É outra receita' : 'É uma despesa nova'}</h3>
          {x.entrada && <p className="mb-3 text-sm text-slate-500">Se for venda de serviço, registre antes em Vendas, porque ela precisa de nota.</p>}
          <div className="grid items-end gap-3 sm:grid-cols-2">
            <Campo rotulo="Descrição" maxLength={200} value={descricao} onChange={(e) => setDescricao(e.target.value)} />
            <Escolha rotulo="Categoria" value={categoria} onChange={(e) => setCategoria(e.target.value)} opcoes={[['', 'Escolha'], ...CATEGORIAS[x.entrada ? 'receita' : 'despesa'].map((c) => [c, c] as [string, string])]} />
          </div>
          <label className="mt-3 flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={sempre} onChange={(e) => setSempre(e.target.checked)} />
            <span>{x.entrada ? 'Toda entrada igual é isso' : 'Toda saída igual é isso'} <span className="block text-xs text-slate-500">As que esperam identificação e as próximas entram sozinhas com esta descrição e categoria.</span></span></label>
          {sempre && <Campo className="mt-3" rotulo="Texto que identifica" maxLength={100} value={texto} onChange={(e) => setTexto(e.target.value)} ajuda="Precisa aparecer no nome ou na descrição do banco. Quanto mais curto, mais movimentos pega." />}
          <Botao className="mt-3" carregando={ocupado} disabled={descricao.trim().length < 2 || !categoria || (sempre && texto.trim().length < 3)} onClick={() => agir('lancar', { descricao, categoria, sempre: sempre ? texto.trim() : null })}>{x.entrada ? 'Lançar receita' : 'Lançar despesa'}</Botao>
        </section>
        <Erros lista={erros} />
        <div className="border-t border-slate-100 pt-4 text-sm"><button disabled={ocupado} className="font-semibold text-slate-600 underline disabled:opacity-50" onClick={() => agir('ignorar')}>Deixar fora do resumo</button>
          <span className="text-slate-500"> (transferência entre contas da própria empresa, aplicação ou resgate)</span></div>
      </div>
    </Janela>
  )
}
