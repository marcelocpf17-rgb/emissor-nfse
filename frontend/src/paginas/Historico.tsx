// Histórico de antes do Drux: a planilha de controle e o extrato em OFX, cruzados e conferidos antes de gravar. Só para o usuário master.
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft, FileSpreadsheet, Landmark } from 'lucide-react'
import { api, CATEGORIAS, data, mensagens, reais, type Servico } from '../api'
import { confirmar } from '../confirmar'
import { Aviso, Botao, Cartao, Erros, Escolha, Passo, Titulo } from '../ui'

type Linha = {
  linha: number; situacao: 'novo' | 'existente' | 'sem_data' | 'cortesia' | 'repetida' | 'problema'; cliente: string; documento: string | null; modelo: string
  valor: string | null; recebido_em: string | null; valor_recebido: string | null; nota: string | null; no_portal: boolean | null
  como: 'nome' | 'juntas' | 'valor' | null; pagador: string | null; avisos: string[]
}
type Leitura = {
  linhas: Linha[]; meses: { mes: string; quantidade: number; vendas: string; entrou: string; saiu: string }[]
  modelos: { modelo: string; quantidade: number; servico_id: number | null }[]
  saidas: { nome: string; quantidade: number; total: string; sugestao: string }[]
  entradas_livres: { data: string; valor: string; pessoa: string }[]
  extrato: { total: number; novos: number; ja_no_drux: number; da_conexao: number }; portal: { notas: number; conferidas: number; achadas: number }
}
type Lote = { lote: string; vendas: number; extrato: number }
type Feito = Lote & { lancamentos: number; a_identificar: number }

const plural = (n: number, um: string, varios: string) => `${n} ${n === 1 ? um : varios}`
const nomeMes = (m: string) => new Date(`${m}-15T12:00`).toLocaleDateString('pt-BR', { month: 'long', year: 'numeric' })
const FORA = { existente: 'já está nas vendas do Drux', sem_data: 'sem data de recebimento e sem pagamento no extrato', cortesia: 'cortesia, sem valor recebido', repetida: 'linha repetida', problema: 'dados incompletos' }
const FILTROS = [['conferir', 'Para conferir'], ['sem_nota', 'Sem nota'], ['todas', 'Todas']] as const

export default function Historico() {
  const [planilha, setPlanilha] = useState<File | null>(null)
  const [extrato, setExtrato] = useState<File | null>(null)
  const [r, setR] = useState<Leitura | null>(null)
  const [servicos, setServicos] = useState<Servico[]>([])
  const [modelos, setModelos] = useState<Record<string, number | null>>({})
  const [saidas, setSaidas] = useState<Record<string, string>>({})
  const [fora, setFora] = useState<Set<number>>(new Set())
  const [filtro, setFiltro] = useState<typeof FILTROS[number][0]>('conferir')
  const [lotes, setLotes] = useState<Lote[]>([])
  const [feito, setFeito] = useState<Feito | null>(null)
  const [semPortal, setSemPortal] = useState('')
  const [erros, setErros] = useState<string[]>([])
  const [ocupado, setOcupado] = useState('')

  const carregar = useCallback(() => { api.get('/historico').then(setLotes).catch((ex) => setErros(mensagens(ex))) }, [])
  useEffect(() => { carregar(); api.get('/servicos').then(setServicos).catch(() => {}) }, [carregar])

  function arquivos() {
    const fd = new FormData()
    fd.append('planilha', planilha!); fd.append('extrato', extrato!)
    return fd
  }

  async function ler() {
    setErros([]); setFeito(null); setSemPortal('')
    try {
      // o portal entrega as notas em partes; sem ele a leitura continua, só sem essa conferência
      try {
        for (let nsu = 0, fim = false; !fim;) {
          setOcupado('Lendo as notas do portal…')
          const p = await api.post(`/historico/notas?nsu=${nsu}`)
          nsu = p.nsu; fim = p.terminou
        }
      } catch (ex) { setSemPortal(mensagens(ex).join(' ')) }
      setOcupado('Cruzando os arquivos…')
      const d: Leitura = await api.post('/historico/ler', arquivos())
      setR(d); setFora(new Set())
      setModelos(Object.fromEntries(d.modelos.map((x) => [x.modelo, x.servico_id])))
      setSaidas(Object.fromEntries(d.saidas.map((x) => [x.nome, x.sugestao])))
    } catch (ex) { setErros(mensagens(ex)) } finally { setOcupado('') }
  }

  const novas = r?.linhas.filter((x) => x.situacao === 'novo') ?? []
  const entram = novas.filter((x) => !fora.has(x.linha))
  const deixadas = r?.linhas.filter((x) => x.situacao !== 'novo') ?? []
  const semNota = novas.filter((x) => !x.nota)
  const conferir = novas.filter((x) => x.avisos.length || x.como === 'valor')
  const lista = filtro === 'todas' ? novas : filtro === 'sem_nota' ? semNota : conferir
  const faltam = [...new Set(entram.map((x) => x.modelo))].filter((k) => !modelos[k])

  async function gravar() {
    if (!await confirmar({ titulo: `Trazer ${plural(entram.length, 'venda', 'vendas')} para o Drux?`, acao: 'Trazer histórico',
      texto: 'Nenhuma nota é emitida. Depois de gravar, você ainda pode desfazer a importação inteira.' })) return
    setErros([]); setOcupado('Gravando…')
    try {
      const fd = arquivos()
      fd.append('escolhas', JSON.stringify({ servicos: Object.fromEntries(Object.entries(modelos).filter(([, v]) => v)), saidas, fora: [...fora] }))
      setFeito(await api.post('/historico/gravar', fd)); setR(null); setPlanilha(null); setExtrato(null)
      carregar(); window.scrollTo({ top: 0 })
    } catch (ex) { setErros(mensagens(ex)) } finally { setOcupado('') }
  }

  async function desfazer(l: Lote) {
    if (!await confirmar({ titulo: 'Desfazer esta importação?', acao: 'Desfazer', perigo: true,
      texto: `Saem do Drux ${plural(l.vendas, 'venda', 'vendas')} e ${plural(l.extrato, 'linha', 'linhas')} do extrato que vieram nela. O resto fica como está.` })) return
    setErros([]); setOcupado('Desfazendo…')
    try { await api.del(`/historico/${l.lote}`); setFeito(null); carregar() } catch (ex) { setErros(mensagens(ex)) } finally { setOcupado('') }
  }
  const trocar = (n: number) => setFora((f) => { const s = new Set(f); if (!s.delete(n)) s.add(n); return s })

  return (
    <>
      <Link to="/financeiro" className="mb-3 inline-flex items-center gap-1.5 text-sm font-medium text-slate-500 hover:text-slate-800"><ArrowLeft className="h-4 w-4" />Financeiro</Link>
      <Titulo sub="Sua planilha de controle e o extrato do banco, cruzados. Nada é gravado antes de você conferir.">Trazer histórico</Titulo>

      {feito && (
        <div className="mb-5"><Aviso tipo="ok">
          {plural(feito.vendas, 'venda criada', 'vendas criadas')}, {plural(feito.extrato, 'linha do extrato', 'linhas do extrato')} e {plural(feito.lancamentos, 'lançamento', 'lançamentos')}.{' '}
          {feito.a_identificar > 0 && `${plural(feito.a_identificar, 'linha espera', 'linhas esperam')} identificação no extrato. `}
          <Link className="font-semibold underline" to="/financeiro">Ver o Financeiro</Link>
        </Aviso></div>
      )}

      {!r && (
        <Cartao>
          <div className="grid gap-3 sm:grid-cols-2">
            <Arquivo rotulo="Planilha de controle" tipo=".xlsx" Icone={FileSpreadsheet} arquivo={planilha} mudar={setPlanilha} />
            <Arquivo rotulo="Extrato do banco em OFX" tipo=".ofx" Icone={Landmark} arquivo={extrato} mudar={setExtrato} />
          </div>
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
            <p className="max-w-xl text-xs text-slate-500">O Drux também lê as suas notas no Portal Nacional, só para conferir os números. Os arquivos não são guardados.</p>
            <Botao carregando={!!ocupado} disabled={!planilha || !extrato} onClick={ler}>{ocupado || 'Conferir'}</Botao>
          </div>
        </Cartao>
      )}

      {!r && lotes.length > 0 && (
        <Cartao className="mt-5">
          <h2 className="mb-2 font-semibold text-slate-900">Importações feitas</h2>
          <ul className="divide-y divide-slate-100">
            {lotes.map((l) => (
              <li key={l.lote} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                <span className="text-slate-600">{data(`${l.lote.slice(0, 4)}-${l.lote.slice(4, 6)}-${l.lote.slice(6, 8)}`)}: {plural(l.vendas, 'venda', 'vendas')} e {plural(l.extrato, 'linha', 'linhas')} do extrato</span>
                <button className="font-semibold text-slate-600 underline" disabled={!!ocupado} onClick={() => desfazer(l)}>Desfazer</button>
              </li>
            ))}
          </ul>
        </Cartao>
      )}

      {r && (
        <div className="space-y-5">
          <button className="text-sm font-semibold text-slate-600 underline" disabled={!!ocupado} onClick={() => setR(null)}>Trocar os arquivos</button>
          {semPortal && <Aviso tipo="atencao">{semPortal}</Aviso>}
          {!semPortal && r.portal.conferidas > 0 && (
            <Aviso tipo={r.portal.achadas === r.portal.conferidas ? 'ok' : 'atencao'}>{r.portal.achadas} de {r.portal.conferidas} vendas com nota na planilha foram achadas no Portal Nacional.</Aviso>
          )}

          <Cartao>
            <Passo n={1} titulo="Mês a mês" sub="As vendas usam a data e o valor do banco, quando o pagamento foi achado no extrato." />
            <div className="overflow-x-auto">
              <table className="numeros w-full text-right text-sm">
                <thead className="text-xs text-slate-500"><tr><th className="py-2 text-left font-medium">Mês</th><th className="px-2 font-medium">Vendas</th><th className="px-2 font-medium">Entrou no banco</th><th className="pl-2 font-medium">Saiu do banco</th></tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {r.meses.map((x) => <tr key={x.mes}><td className="whitespace-nowrap py-2 text-left"><span className="inline-block first-letter:uppercase">{nomeMes(x.mes)}</span></td><td className="whitespace-nowrap px-2">{reais(x.vendas)} <span className="text-xs text-slate-500">({x.quantidade})</span></td><td className="whitespace-nowrap px-2">{reais(x.entrou)}</td><td className="whitespace-nowrap pl-2">{reais(x.saiu)}</td></tr>)}
                </tbody>
              </table>
            </div>
            <p className="mt-3 text-xs text-slate-500">"Saiu do banco" inclui o que foi para aplicação, que não é despesa.
              {r.extrato.ja_no_drux > 0 && ` ${plural(r.extrato.ja_no_drux, 'linha do extrato já estava', 'linhas do extrato já estavam')} no Drux e não ${r.extrato.ja_no_drux === 1 ? 'entra' : 'entram'} de novo.`}
              {r.extrato.da_conexao > 0 && ` ${plural(r.extrato.da_conexao, 'linha fica', 'linhas ficam')} para a conexão com o Inter trazer.`}</p>
          </Cartao>

          {r.modelos.length > 0 && (
            <Cartao>
              <Passo n={2} titulo="Serviço de cada modelo" feito={!faltam.length} />
              <div className="grid gap-4 sm:grid-cols-2">
                {r.modelos.map((x) => <Escolha key={x.modelo} rotulo={`${x.modelo} (${plural(x.quantidade, 'venda', 'vendas')})`} value={modelos[x.modelo] ?? ''} opcoes={[['', 'Escolha'], ...servicos.map((s) => [s.id, s.nome] as [number, string])]}
                  onChange={(e) => setModelos((l) => ({ ...l, [x.modelo]: Number(e.target.value) || null }))} />)}
              </div>
            </Cartao>
          )}

          {r.saidas.length > 0 && (
            <Cartao>
              <Passo n={3} titulo="O que saiu da conta" sub="Escolha a categoria. As regras que você já criou no extrato valem antes desta escolha." />
              <div className="divide-y divide-slate-100">
                {r.saidas.map((x) => (
                  <div key={x.nome} className="grid items-center gap-2 py-3 sm:grid-cols-2">
                    <div className="min-w-0 text-sm"><div className="truncate font-medium text-slate-900">{x.nome}</div><div className="numeros text-xs text-slate-500">{plural(x.quantidade, 'saída', 'saídas')}, {reais(x.total)}</div></div>
                    <Escolha rotulo="O que é" value={saidas[x.nome]} opcoes={[['depois', 'Identificar depois'], ['ignorar', 'Não é despesa (aplicação, transferência)'], ...CATEGORIAS.despesa.map((c) => [c, c] as [string, string])]}
                      onChange={(e) => setSaidas((l) => ({ ...l, [x.nome]: e.target.value }))} />
                  </div>
                ))}
              </div>
            </Cartao>
          )}

          <Cartao>
            <Passo n={4} titulo="Confira as vendas" sub="Desmarque o que não deve entrar." />
            <div className="mb-3 flex flex-wrap gap-2">
              {FILTROS.map(([k, t]) => (
                <button key={k} onClick={() => setFiltro(k)} aria-pressed={filtro === k}
                  className={`h-9 rounded-full px-3.5 text-sm font-medium transition ${filtro === k ? 'bg-slate-900 text-white' : 'border border-slate-200 bg-white text-slate-600 hover:border-slate-300'}`}>{t} ({(k === 'todas' ? novas : k === 'sem_nota' ? semNota : conferir).length})</button>
              ))}
            </div>
            {filtro === 'sem_nota' && semNota.length > 0 && <Aviso tipo="atencao">Estas vendas estão sem nota na planilha. Entram "Aguardando o serviço": depois, informe em cada uma a data em que ele foi prestado. A nota é devida mesmo em venda antiga, e o contador pode orientar como regularizar.</Aviso>}
            {!lista.length && <p className="text-sm text-slate-500">Nenhuma venda aqui.</p>}
            <ul className="divide-y divide-slate-100">
              {lista.map((x) => (
                <li key={x.linha} className="py-3">
                  <label className="flex cursor-pointer gap-3">
                    <input type="checkbox" className="mt-1 h-4 w-4 shrink-0" checked={!fora.has(x.linha)} onChange={() => trocar(x.linha)} />
                    <span className={`min-w-0 flex-1 text-sm ${fora.has(x.linha) ? 'opacity-60' : ''}`}>
                      <span className="block font-medium text-slate-900">{x.cliente}</span>
                      <span className="block text-xs text-slate-500">Linha {x.linha} · {x.modelo} · {x.nota ? `Nota ${x.nota}` : 'Sem nota'} · recebida em {data(x.recebido_em ?? '')}</span>
                      {x.como === 'juntas' && <span className="block text-xs text-slate-500">Paga junto com outra venda, por {x.pagador}.</span>}
                      {x.como === 'valor' && <span className="block text-xs text-amber-800">Ligada pelo valor e pelo dia. No banco, quem pagou foi {x.pagador}.</span>}
                      {x.avisos.map((a) => <span key={a} className="block text-xs text-amber-800">{a}</span>)}
                    </span>
                    <span className="numeros shrink-0 text-right text-sm font-semibold text-slate-900">{reais(x.valor_recebido)}{Number(x.valor_recebido) !== Number(x.valor) && <span className="block text-xs font-normal text-slate-500">venda de {reais(x.valor)}</span>}</span>
                  </label>
                </li>
              ))}
            </ul>
          </Cartao>

          {(deixadas.length > 0 || r.entradas_livres.length > 0) && (
            <Cartao>
              {deixadas.length > 0 && <>
                <h2 className="mb-2 font-semibold text-slate-900">Ficam de fora</h2>
                <ul className="space-y-1.5 text-sm text-slate-600">
                  {deixadas.map((x) => <li key={x.linha}>Linha {x.linha}, {x.cliente}: {x.avisos.join(' ') || `${FORA[x.situacao as keyof typeof FORA]}.`}</li>)}
                </ul>
              </>}
              {r.entradas_livres.length > 0 && <>
                <h2 className="mb-2 mt-5 font-semibold text-slate-900">Entradas do banco sem venda na planilha</h2>
                <p className="mb-2 text-xs text-slate-500">Entram no extrato para você identificar depois.</p>
                <ul className="numeros space-y-1.5 text-sm text-slate-600">
                  {r.entradas_livres.map((x, i) => <li key={i}>{data(x.data)}, {x.pessoa}: {reais(x.valor)}</li>)}
                </ul>
              </>}
            </Cartao>
          )}

          <Erros lista={erros} />
          <div className="flex flex-wrap items-center justify-end gap-4">
            {faltam.length > 0 && <span className="text-sm text-slate-600">Falta o serviço de {faltam.join(', ')}.</span>}
            <Botao carregando={!!ocupado} disabled={faltam.length > 0 || (!entram.length && !r.extrato.novos)} onClick={gravar}>{ocupado || `Trazer ${plural(entram.length, 'venda', 'vendas')}`}</Botao>
          </div>
        </div>
      )}
      {!r && erros.length > 0 && <div className="mt-4"><Erros lista={erros} /></div>}
    </>
  )
}

function Arquivo({ rotulo, tipo, Icone, arquivo, mudar }: { rotulo: string; tipo: string; Icone: typeof Landmark; arquivo: File | null; mudar: (a: File) => void }) {
  return (
    <label className="flex cursor-pointer items-center gap-3 rounded-xl border border-slate-200 p-4 transition focus-within:ring-2 focus-within:ring-emerald-500 hover:border-slate-300">
      <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600"><Icone className="h-5 w-5" /></span>
      <span className="min-w-0 text-sm"><span className="block font-medium text-slate-900">{rotulo}</span><span className="block truncate text-xs text-slate-500">{arquivo?.name ?? `Escolher arquivo ${tipo}`}</span></span>
      <input type="file" accept={tipo} className="sr-only" onChange={(e) => e.target.files?.[0] && mudar(e.target.files[0])} />
    </label>
  )
}
