import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { baixarArquivo, api, data, documento, ErroApi, formatarNumero, paraNumero, reais, textoErro, type Nota } from '../api'
import { ChevronRight, Download, Repeat, RotateCw } from 'lucide-react'
import { useModulos } from '../modulos'
import { Aviso, Botao, Campo, CampoNumero, Cartao, Erros, Escolha, Janela, Situacao, Titulo, Vazio } from '../ui'

const MOTIVOS_CANCELAMENTO: [string, string][] = [['1', 'Erro na emissão'], ['2', 'Serviço não prestado'], ['9', 'Outros']]
// Texto pronto para os motivos de cancelamento do leiaute (cMotivo 1 e 2); o usuário pode editar.
const TEXTO_CANCELAMENTO: Record<string, string> = {
  '1': 'Nota fiscal emitida com erro nos dados informados.',
  '2': 'O serviço descrito nesta nota fiscal não foi prestado ao tomador.',
}
const MOTIVOS_SUBSTITUICAO: [string, string][] = [
  ['99', 'Outros (ex.: corrigir valor ou descrição)'], ['01', 'Desenquadramento do Simples Nacional'],
  ['02', 'Enquadramento no Simples Nacional'], ['03', 'Inclusão retroativa de imunidade/isenção'],
  ['04', 'Exclusão retroativa de imunidade/isenção'], ['05', 'Rejeição da nota pelo tomador'],
]

function mesAtual() {
  const h = new Date()
  const ini = new Date(h.getFullYear(), h.getMonth(), 1)
  const fim = new Date(h.getFullYear(), h.getMonth() + 1, 0)
  const f = (d: Date) => d.toISOString().slice(0, 10)
  return [f(ini), f(fim)]
}

export default function Notas() {
  const modulos = useModulos()
  const [notas, setNotas] = useState<Nota[] | null>(null)
  const [filtro, setFiltro] = useState({ situacao: '', busca: '' })
  const [aberta, setAberta] = useState<Nota | null>(null)
  const [exportar, setExportar] = useState(false)
  const [testes, setTestes] = useState(false)   // a lista traz só as notas do ambiente em uso
  const [df, setDf] = useState(false)
  useEffect(() => { api.get('/empresa').then((e) => { setTestes(e?.ambiente === 'restrita'); setDf(e?.uf === 'DF') }).catch(() => {}) }, [])
  const [reenvio, setReenvio] = useState<{ carregando: boolean; texto?: string; erros?: string[] }>({ carregando: false })

  async function reenviarTodas() {
    setReenvio({ carregando: true })
    marcarEnviando((notas ?? []).filter((n) => ['rejeitada', 'pendente'].includes(n.situacao)).map((n) => n.id))
    try {
      const r = await api.post('/notas/reenviar')
      const total = r.emitidas + r.ainda_com_erro + r.aguardando
      setReenvio({ carregando: false, erros: r.mensagens,
        texto: total ? `Reenvio concluído: ${r.emitidas} emitida(s), ${r.aguardando} aguardando o portal, ${r.ainda_com_erro} ainda com erro.`
          : 'Não há notas recusadas ou aguardando o portal neste ambiente.' })
      carregar()
    } catch (ex) { setReenvio({ carregando: false, erros: ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.'] }) }
  }

  function carregar() {
    const q = new URLSearchParams(Object.entries(filtro).filter(([, v]) => v))
    api.get(`/notas?${q}`).then(setNotas).catch(() => setNotas([]))
  }
  useEffect(carregar, [filtro.situacao]) // eslint-disable-line react-hooks/exhaustive-deps
  // enquanto alguma nota estiver "Enviando", a lista se atualiza sozinha a cada 3 segundos
  const temEnviando = !!notas?.some((n) => n.situacao === 'enviando')
  useEffect(() => {
    if (!temEnviando) return
    const t = setInterval(carregar, 3000)
    return () => clearInterval(t)
  }, [temEnviando, filtro.situacao]) // eslint-disable-line react-hooks/exhaustive-deps
  // mostra "Enviando" na hora, sem esperar a resposta do portal
  function marcarEnviando(ids: number[]) {
    setNotas((l) => l && l.map((n) => (ids.includes(n.id) ? { ...n, situacao: 'enviando' } : n)))
  }

  async function abrir(id: number) { setAberta(await api.get(`/notas/${id}`)) }
  const [params, setParams] = useSearchParams()
  const pedida = params.get('nota')                       // veio do Financeiro para ver esta nota
  useEffect(() => {
    if (!pedida) return
    api.get(`/notas/${pedida}`).then(setAberta).catch(() => {})
    setParams({}, { replace: true })
  }, [pedida, setParams])

  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <Titulo sub={testes ? 'Notas de teste, sem validade jurídica. As notas reais aparecem no ambiente de produção.' : undefined}>Minhas notas</Titulo>
        <div className="mb-6 grid grid-cols-2 gap-2 sm:flex sm:flex-wrap">
          {modulos.notas && !modulos.consulta && <Botao tipo="secundario" carregando={reenvio.carregando} onClick={reenviarTodas}
            title="Reenvia as notas recusadas ou aguardando o portal, com os cadastros atuais">{!reenvio.carregando && <RotateCw className="h-4 w-4" />}Reenviar<span className="hidden sm:inline"> não emitidas</span></Botao>}
          <Botao tipo="secundario" onClick={() => setExportar(true)}><Download className="h-4 w-4" />Exportar{!modulos.consulta && <span className="hidden sm:inline"> para o contador</span>}</Botao>
        </div>
      </div>
      {!modulos.notas && !modulos.consulta && <div className="mb-4"><Aviso>Seu plano não inclui a emissão de notas novas. As que você já emitiu continuam aqui para baixar, cancelar e corrigir.</Aviso></div>}
      {reenvio.texto && <div className="mb-3"><Aviso tipo={reenvio.erros?.length ? 'atencao' : 'ok'}>{reenvio.texto}</Aviso></div>}
      {!!reenvio.erros?.length && <div className="mb-3"><Erros lista={reenvio.erros} /></div>}
      <div className="mb-4 flex flex-col gap-3 sm:flex-row">
        <form className="flex-1" onSubmit={(e) => { e.preventDefault(); carregar() }}>
          <Campo rotulo="Buscar" placeholder="Cliente, descrição, nº da nota ou da DPS" value={filtro.busca} onChange={(e) => setFiltro({ ...filtro, busca: e.target.value })} />
        </form>
        <Escolha rotulo="Situação" value={filtro.situacao} onChange={(e) => setFiltro({ ...filtro, situacao: e.target.value })}
          opcoes={[['', 'Todas'], ['autorizada', 'Autorizadas'], ['pendente', 'Aguardando portal'], ['rejeitada', 'Recusadas'], ['cancelada', 'Canceladas'], ['substituida', 'Substituídas']]} />
      </div>

      {notas === null ? <p className="text-slate-500">Carregando…</p> : !notas.length ? <Vazio>Nenhuma nota por aqui ainda.</Vazio> : (
        <>
        {/* Computador: tabela */}
        <Cartao className="hidden overflow-x-auto p-0 md:block">
          <table className="w-full text-sm">
            <thead className="whitespace-nowrap border-b border-slate-200 bg-slate-50/70 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr><th className="px-5 py-3">Nº NFS-e</th><th className="px-4 py-3" title="Número da DPS: é o número que o portal usa nas mensagens de erro">Nº DPS</th><th className="px-4 py-3">Cliente</th><th className="px-4 py-3">Data</th><th className="px-4 py-3 text-right">Valor</th><th className="px-5 py-3">Situação</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {notas.map((n) => (
                <tr key={n.id} className="cursor-pointer transition hover:bg-emerald-50/40" onClick={() => abrir(n.id)}>
                  <td className="numeros px-5 py-4 font-semibold text-slate-900">{n.numero_nfse ?? '—'}</td>
                  <td className="numeros px-4 py-4 text-slate-500">{n.numero_dps ?? '—'}</td>
                  <td className="px-4 py-4"><div className="font-medium text-slate-900">{n.cliente}</div><div className="text-xs text-slate-500">{n.descricao.slice(0, 60)}</div>
                    {n.substitui_id && <div className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-violet-700"><Repeat className="h-3 w-3" />Substituta da NFS-e nº {n.substitui_numero ?? '—'}</div>}</td>
                  <td className="numeros whitespace-nowrap px-4 py-4 text-slate-600">{data(n.criado_em)}</td>
                  <td className="numeros whitespace-nowrap px-4 py-4 text-right font-semibold text-slate-900">{reais(n.valor)}</td>
                  <td className="px-5 py-4"><Situacao s={n.situacao} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Cartao>
        {/* Celular: cartões */}
        <ul className="space-y-3 md:hidden">
          {notas.map((n) => (
            <li key={n.id}>
              <button onClick={() => abrir(n.id)} className="w-full rounded-2xl border border-slate-200/80 bg-white p-4 text-left shadow-sm transition active:scale-[0.99]">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="truncate font-medium text-slate-900">{n.cliente}</div>
                    <div className="numeros mt-0.5 text-xs text-slate-500">NFS-e {n.numero_nfse ?? '—'} · DPS {n.numero_dps ?? '—'} · {data(n.criado_em)}</div>
                  </div>
                  <div className="numeros shrink-0 font-semibold text-slate-900">{reais(n.valor)}</div>
                </div>
                <div className="mt-3 flex items-center justify-between gap-2">
                  <Situacao s={n.situacao} />
                  {n.substitui_id
                    ? <span className="inline-flex items-center gap-1 text-xs font-medium text-violet-700"><Repeat className="h-3 w-3" />Substitui a nº {n.substitui_numero ?? '—'}</span>
                    : <ChevronRight className="h-4 w-4 text-slate-300" />}
                </div>
              </button>
            </li>
          ))}
        </ul>
        </>
      )}
      {aberta && <Detalhe nota={aberta} df={df} fechar={() => setAberta(null)} atualizar={(n) => { setAberta(n); carregar() }}
        enviando={(n) => { setAberta(n); marcarEnviando([n.id]) }}
        removida={() => { setAberta(null); carregar() }} />}
      <Exportar aberta={exportar} testes={testes} fechar={() => setExportar(false)} />
    </>
  )
}

function Detalhe({ nota, df, fechar, atualizar, removida, enviando }:
  { nota: Nota; df: boolean; fechar: () => void; atualizar: (n: Nota) => void; removida: () => void; enviando: (n: Nota) => void }) {
  // nota aberta em "Enviando" (por exemplo, enviada em outra aba): confere sozinha a cada 3 segundos
  useEffect(() => {
    if (nota.situacao !== 'enviando' || carregandoRef.current) return
    const t = setInterval(async () => {
      try { const n = await api.get(`/notas/${nota.id}`); if (n.situacao !== 'enviando') atualizar(n) } catch { /* tenta de novo */ }
    }, 3000)
    return () => clearInterval(t)
  }, [nota.id, nota.situacao]) // eslint-disable-line react-hooks/exhaustive-deps
  const carregandoRef = useRef(false)
  const nav = useNavigate()
  const modulos = useModulos()
  const [acao, setAcao] = useState<'' | 'cancelar' | 'substituir' | 'corrigir' | 'excluir' | 'email'>('')
  const [emailPara, setEmailPara] = useState('')
  const [f, setF] = useState({ codigo: '1', motivo: nota.motivo_substituicao ?? '', valor: formatarNumero(nota.valor), descricao: nota.descricao })
  const ehSubstituta = !!nota.substitui
  // valor travado: regra E0063 (substituta de nota de empresa ME/EPP)
  const valorTravado = ehSubstituta ? !!nota.substituicao_restrita : false
  async function excluir() {
    setErros([]); setCarregando(true)
    try { await api.del(`/notas/${nota.id}`); removida() }
    catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']) }
    finally { setCarregando(false) }
  }
  const [erros, setErros] = useState<string[]>([])
  const [pedeCiencia, setPedeCiencia] = useState(false)   // faltam informações fiscais (HTTP 428)
  const [ciente, setCiente] = useState(false)
  const [carregando, setCarregando] = useState(false)

  async function executar(fn: () => Promise<Nota>, envia = false) {
    setErros([]); setCarregando(true)
    const antes = nota
    if (envia) { carregandoRef.current = true; enviando({ ...nota, situacao: 'enviando', erros: [] }); setAcao('') }
    try { atualizar(await fn()); setAcao('') }
    catch (ex) {
      if (envia) atualizar(antes)
      setPedeCiencia(ex instanceof ErroApi && ex.status === 428)
      setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.'])
    }
    finally { setCarregando(false); carregandoRef.current = false }
  }

  const ok = nota.situacao === 'autorizada'
  const muda = !modulos.consulta
  const temPdf = ['autorizada', 'cancelada', 'substituida'].includes(nota.situacao)
  return (
    <Janela titulo={nota.numero_nfse ? `Nota nº ${nota.numero_nfse} · DPS nº ${nota.numero_dps}` : `DPS nº ${nota.numero_dps}`} aberta fechar={fechar}>
      <div className="space-y-4">
        <div className="flex items-center gap-3"><Situacao s={nota.situacao} />{nota.ambiente === 'restrita' && <span className="text-xs text-slate-500">ambiente de testes</span>}</div>
        <dl className="grid grid-cols-3 gap-x-4 gap-y-3 rounded-xl bg-slate-50 p-4 text-sm">
          <dt className="text-slate-500">Cliente</dt><dd className="col-span-2">{nota.cliente} <span className="text-slate-500">{documento(nota.documento)}</span></dd>
          <dt className="text-slate-500">Descrição</dt><dd className="col-span-2">{nota.descricao}</dd>
          <dt className="text-slate-500">Valor</dt><dd className="col-span-2 font-semibold">{reais(nota.valor)}</dd>
          {nota.retencoes && Object.keys(nota.retencoes).length > 0 && (
            <><dt className="text-slate-500">Retenções</dt><dd className="col-span-2">{[
              nota.retencoes.tp_ret_issqn && nota.retencoes.tp_ret_issqn !== '1' && Number(nota.retencoes.tp_ret_issqn) !== 1 ? `ISS retido${nota.retencoes.aliquota_iss ? ` (${formatarNumero(nota.retencoes.aliquota_iss)}%)` : ''}` : '',
              ...(['irrf', 'cp', 'csll', 'pis', 'cofins'] as const).filter((k) => nota.retencoes?.[k]).map((k) =>
                `${{ irrf: 'IRRF', cp: 'INSS', csll: 'CSLL', pis: 'PIS', cofins: 'COFINS' }[k]} ${reais(nota.retencoes![k]!)}`),
            ].filter(Boolean).join(' · ') || '—'}</dd></>
          )}
          <dt className="text-slate-500">DPS</dt><dd className="col-span-2">série {nota.serie}, nº {nota.numero_dps}</dd>
          <dt className="text-slate-500">Competência</dt><dd className="col-span-2">{data(nota.competencia)}</dd>
          {nota.email_situacao && nota.email_situacao !== 'pendente' && (
            <><dt className="text-slate-500">E-mail</dt><dd className="col-span-2">{{
              enviado: `Enviada para ${nota.email_para}${nota.email_em ? ` em ${new Date(nota.email_em).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })}` : ''}`,
              erro: `Não enviada. ${nota.email_motivo ?? ''}${nota.email_proxima ? ' O Drux vai tentar de novo sozinho.' : ' Depois, use "Enviar por e-mail".'}`,
              sem_email: 'Não enviada: o cliente não tem e-mail no cadastro.',
              desligado: 'Envio automático desligado em Minha empresa.',
              nao_configurado: 'Envio de e-mails ainda não configurado no Drux.',
            }[nota.email_situacao] ?? nota.email_situacao}</dd></>
          )}
          {nota.chave && <><dt className="text-slate-500">Chave</dt><dd className="col-span-2 break-all font-mono text-xs">{nota.chave}</dd></>}
        </dl>
        {nota.substitui && (
          <Aviso tipo="atencao">
            Esta é a nota que substitui a NFS-e nº {nota.substitui.numero_nfse ?? '—'} ({reais(nota.substitui.valor)}, competência {data(nota.substitui.competencia)}).
            {nota.situacao === 'rejeitada' && ' Enquanto ela não for autorizada, a nota original continua valendo.'}
          </Aviso>
        )}
        <Erros lista={nota.erros.map(textoErro)} />
        {nota.eventos?.map((ev) => (
          <Aviso key={ev.criado_em} tipo={ev.situacao === 'registrado' ? 'info' : 'erro'}>
            {ev.tipo === 'cancelamento' ? 'Cancelamento' : 'Substituição'} em {data(ev.criado_em)}: {ev.motivo}
          </Aviso>
        ))}

        {nota.situacao === 'cancelada' && nota.venda_id && modulos.financeiro && modulos.notas && muda && (
          <Aviso>O serviço foi prestado e falta a nota certa? <Link className="font-semibold underline" to={`/vendas?venda=${nota.venda_id}`}>Abrir a venda</Link> para corrigir e emitir de novo. O recebimento do banco é mantido.</Aviso>
        )}

        <div className="flex flex-wrap gap-2">
          {temPdf && <Botao onClick={() => window.open(`/notas/${nota.id}/pdf`, '_blank')}>PDF</Botao>}
          {temPdf && <Botao tipo="secundario" onClick={() => baixarArquivo(`/notas/${nota.id}/xml`, `${nota.chave}.xml`)}>XML</Botao>}
          {temPdf && muda && <Botao tipo="secundario" onClick={() => { setAcao('email'); setEmailPara(nota.email_para ?? '') }}>Enviar por e-mail</Botao>}
          {modulos.notas && muda && <Botao tipo="secundario" onClick={() => nav(`/emitir?de=${nota.id}`)}>Emitir igual</Botao>}
          {ok && muda && <Botao tipo="secundario" onClick={() => { setAcao('substituir'); setF({ ...f, codigo: '99' }) }}>Corrigir (substituir)</Botao>}
          {ok && muda && <Botao tipo="perigo" onClick={() => { setAcao('cancelar'); setF({ ...f, codigo: '1', motivo: TEXTO_CANCELAMENTO['1'] }) }}>Cancelar nota</Botao>}
          {nota.situacao === 'rejeitada' && muda && (
            <>
              {(modulos.notas || ehSubstituta) && <Botao onClick={() => { setAcao('corrigir'); setF({ ...f, codigo: '99', valor: formatarNumero(valorTravado && nota.substitui ? nota.substitui.valor : nota.valor) }) }}>Corrigir e reenviar</Botao>}
              <Botao tipo="perigo" onClick={() => setAcao('excluir')}>Excluir</Botao>
            </>
          )}
          {['pendente', 'enviando'].includes(nota.situacao) && (
            <Botao carregando={carregando} onClick={() => executar(() => api.post(`/notas/${nota.id}/atualizar`), true)}>Conferir no portal</Botao>
          )}
        </div>
        {!acao && <Erros lista={erros} />}
        {!acao && nota.situacao === 'pendente' && (
          <Aviso>{nota.proxima_tentativa
            ? `O Drux vai tentar de novo sozinho por volta das ${new Date(nota.proxima_tentativa.endsWith('Z') || nota.proxima_tentativa.includes('+') ? nota.proxima_tentativa : nota.proxima_tentativa + 'Z').toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}. Não precisa fazer nada: o reenvio usa o mesmo número de DPS, sem risco de nota duplicada.`
            : 'O Drux tenta reenviar sozinho esta nota por até 48 horas. Depois disso, use "Conferir no portal".'}</Aviso>
        )}

        {acao === 'email' && (
          <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
            <Campo rotulo="Enviar para" type="email" placeholder="E-mail do cadastro do cliente" value={emailPara}
              onChange={(e) => setEmailPara(e.target.value)} ajuda="Vazio: usa o e-mail do cadastro do cliente. Vão o PDF e o XML da nota." />
            <Erros lista={erros} />
            <div className="flex justify-end gap-2">
              <Botao tipo="secundario" onClick={() => setAcao('')}>Voltar</Botao>
              <Botao carregando={carregando} onClick={() => executar(() => api.post(`/notas/${nota.id}/email`, { para: emailPara || null }))}>Enviar</Botao>
            </div>
          </div>
        )}
        {acao === 'excluir' && (
          <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
            <Aviso>Esta nota foi recusada, então o portal não a registrou. Excluir apaga só o rascunho do Drux; nenhuma nota fiscal é afetada.</Aviso>
            <Erros lista={erros} />
            <div className="flex justify-end gap-2">
              <Botao tipo="secundario" onClick={() => setAcao('')}>Voltar</Botao>
              <Botao tipo="perigo" carregando={carregando} onClick={excluir}>Excluir rascunho</Botao>
            </div>
          </div>
        )}
        {acao === 'corrigir' && (
          <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
            <Aviso>Ajuste o que for preciso. A nota é montada de novo com os cadastros atuais do cliente e do serviço e enviada ao portal.</Aviso>
            {valorTravado && (
              <Aviso tipo="atencao">Regra do portal (E0063) para empresa do Simples: a substituta precisa ter o mesmo valor, a mesma competência e o mesmo cliente da nota original. Por isso o valor está travado em {reais(nota.substitui!.valor)}.</Aviso>
            )}
            <div className="grid gap-3 sm:grid-cols-3">
              <CampoNumero rotulo="Valor" unidade="R$" valor={f.valor} mudar={(v) => setF({ ...f, valor: v })} disabled={valorTravado} />
              <Campo className="sm:col-span-2" rotulo="Descrição" value={f.descricao} onChange={(e) => setF({ ...f, descricao: e.target.value })} />
            </div>
            {ehSubstituta && (
              <Campo rotulo="Motivo da substituição" obrigatorio ajuda="Entre 15 e 255 caracteres." value={f.motivo} onChange={(e) => setF({ ...f, motivo: e.target.value })} />
            )}
            <Erros lista={erros} />
            <div className="flex justify-end gap-2">
              <Botao tipo="secundario" onClick={() => setAcao('')}>Voltar</Botao>
              <Botao carregando={carregando} disabled={ehSubstituta && f.motivo.trim().length < 15}
                onClick={() => executar(() => api.post(`/notas/${nota.id}/reenviar`, {
                  valor: valorTravado ? nota.substitui!.valor : paraNumero(f.valor), descricao: f.descricao,
                  competencia: ehSubstituta ? nota.substitui!.competencia : undefined,
                  motivo: ehSubstituta ? f.motivo : undefined }), true)}>Reenviar ao portal</Botao>
            </div>
          </div>
        )}
        {(acao === 'cancelar' || acao === 'substituir') && (
          <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
            {acao === 'cancelar'
              ? <Aviso tipo="atencao">O cancelamento é definitivo. Alguns municípios têm prazo para cancelar; fora dele, o pedido vai para análise da prefeitura.
                {df && <span className="mt-2 block">No DF, só cabe cancelar se o serviço não foi prestado ou se a nota saiu em duplicidade, até o dia 15 do mês seguinte ao da emissão (Portaria 317/2024). Se o serviço foi prestado e a nota tem erro, use "Corrigir (substituir)".
                  {nota.substituicao_restrita && ' Só que o portal não deixa empresa do Simples trocar cliente, valor ou data ao substituir: nesses casos, confirme com seu contador antes de cancelar.'}</span>}</Aviso>
              : <Aviso>Uma nova nota será emitida com os dados corrigidos, e esta ficará marcada como substituída.</Aviso>}
            {acao === 'substituir' && nota.substituicao_restrita && (
              <Aviso tipo="atencao">
                Regra do portal para empresas do Simples (ME/EPP): na substituição não é possível mudar o valor, a data de
                competência nem o CPF/CNPJ do cliente. Dá para corrigir a descrição e os demais dados.
                Se o erro for no valor, na data ou no cliente, {df ? 'fale com seu contador antes de cancelar: a regra do DF só prevê cancelamento de serviço não prestado ou nota em duplicidade.' : 'cancele esta nota (dentro do prazo do município) e emita uma nova.'}
              </Aviso>
            )}
            <Escolha rotulo="Motivo" value={f.codigo} onChange={(e) => {
              const codigo = e.target.value
              // no cancelamento, troca o texto pronto (se o usuário não tiver escrito outro)
              const pronto = acao === 'cancelar' && (!f.motivo.trim() || Object.values(TEXTO_CANCELAMENTO).includes(f.motivo))
              setF({ ...f, codigo, motivo: pronto ? (TEXTO_CANCELAMENTO[codigo] ?? '') : f.motivo })
            }}
              opcoes={acao === 'cancelar' ? MOTIVOS_CANCELAMENTO : MOTIVOS_SUBSTITUICAO} />
            <Campo rotulo="Explique o motivo" ajuda="Entre 15 e 255 caracteres." value={f.motivo} onChange={(e) => setF({ ...f, motivo: e.target.value })} />
            {acao === 'substituir' && (
              <div className="grid gap-3 sm:grid-cols-3">
                <CampoNumero rotulo="Novo valor" unidade="R$" valor={f.valor} mudar={(v) => setF({ ...f, valor: v })}
                  disabled={nota.substituicao_restrita} ajuda={nota.substituicao_restrita ? 'Travado pela regra do portal.' : undefined} />
                <Campo className="sm:col-span-2" rotulo="Nova descrição" value={f.descricao} onChange={(e) => setF({ ...f, descricao: e.target.value })} />
              </div>
            )}
            <Erros lista={erros} />
            {acao === 'substituir' && pedeCiencia && (
              <label className="flex cursor-pointer items-start gap-2.5 text-sm font-medium">
                <input type="checkbox" className="mt-1" checked={ciente} onChange={(e) => setCiente(e.target.checked)} />
                <span>Li e confirmo o que está acima. Quero emitir mesmo assim.</span>
              </label>
            )}
            <div className="flex justify-end gap-2">
              <Botao tipo="secundario" onClick={() => setAcao('')}>Voltar</Botao>
              {acao === 'cancelar'
                ? <Botao tipo="perigo" carregando={carregando} disabled={f.motivo.trim().length < 15}
                    onClick={() => executar(() => api.post(`/notas/${nota.id}/cancelar`, { codigo: f.codigo, motivo: f.motivo }))}>Confirmar cancelamento</Botao>
                : <Botao carregando={carregando} disabled={f.motivo.trim().length < 15}
                    onClick={() => executar(() => api.post(`/notas/${nota.id}/substituir`, {
                      cliente_id: nota.cliente_id, servico_id: nota.servico_id, valor: nota.substituicao_restrita ? nota.valor : paraNumero(f.valor), competencia: nota.competencia,
                      descricao: f.descricao, codigo: f.codigo, motivo: f.motivo, ciente_pendencias: ciente }))}>Emitir nota corrigida</Botao>}
            </div>
          </div>
        )}
      </div>
    </Janela>
  )
}

function Exportar({ aberta, testes, fechar }: { aberta: boolean; testes: boolean; fechar: () => void }) {
  const [ini, fim] = mesAtual()
  const [p, setP] = useState({ inicio: ini, fim })
  const [carregando, setCarregando] = useState(false)
  return (
    <Janela titulo="Exportar notas para o contador" aberta={aberta} fechar={fechar}>
      <p className="mb-4 text-sm text-slate-600">Gera um arquivo ZIP com o XML e o PDF de cada nota do período.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Campo rotulo="De" type="date" value={p.inicio} onChange={(e) => setP({ ...p, inicio: e.target.value })} />
        <Campo rotulo="Até" type="date" value={p.fim} onChange={(e) => setP({ ...p, fim: e.target.value })} />
      </div>
      <div className="mt-4 flex justify-end">
        <Botao carregando={carregando} onClick={async () => {
          setCarregando(true)
          try { await baixarArquivo(`/exportar?inicio=${p.inicio}&fim=${p.fim}`, `notas-${testes ? 'teste-' : ''}${p.inicio}-a-${p.fim}.zip`) }
          finally { setCarregando(false) }
        }}>Baixar ZIP</Botao>
      </div>
    </Janela>
  )
}
