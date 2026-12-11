import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { abrirArquivo, api, documento, ErroApi, formatarNumero, paraNumero, reais, textoErro, type Cliente, type Nota, type Servico } from '../api'
import { Aviso, Botao, Campo, CampoNumero, Cartao, Erros, Situacao, Titulo, Vazio } from '../ui'

type Previa = {
  ok: boolean; mensagens: string[]; numero_dps?: number; ambiente?: string; tomador?: string; servico?: string
  descricao?: string; valor?: string; iss_retido?: boolean; com_ibscbs?: boolean; tem_certificado?: boolean
}

export default function Emitir() {
  const [params] = useSearchParams()
  const [clientes, setClientes] = useState<Cliente[]>([])
  const [servicos, setServicos] = useState<Servico[]>([])
  const [busca, setBusca] = useState('')
  const [clienteId, setClienteId] = useState<number | null>(null)
  const [servicoId, setServicoId] = useState<number | null>(null)
  const [valor, setValor] = useState('')
  const [descricao, setDescricao] = useState('')
  const [previa, setPrevia] = useState<Previa | null>(null)
  const [nota, setNota] = useState<Nota | null>(null)
  const [erros, setErros] = useState<string[]>([])
  const [carregando, setCarregando] = useState(false)

  useEffect(() => {
    Promise.all([api.get('/clientes'), api.get('/servicos')]).then(async ([c, s]) => {
      setClientes(c)
      setServicos(s)
      const de = params.get('de')   // "emitir igual" a partir de uma nota anterior
      if (de) {
        const n: Nota = await api.get(`/notas/${de}`)
        setClienteId(n.cliente_id); setServicoId(n.servico_id); setValor(formatarNumero(n.valor)); setDescricao(n.descricao)
      }
    }).catch(() => {})
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const cliente = clientes.find((c) => c.id === clienteId)
  const filtrados = useMemo(() => clientes.filter((c) =>
    !busca || c.nome.toLowerCase().includes(busca.toLowerCase()) || (c.documento ?? '').includes(busca.replace(/\D/g, ''))), [clientes, busca])

  function escolherServico(s: Servico) {
    setServicoId(s.id)
    setDescricao(s.descricao)
    if (s.valor_padrao && !valor) setValor(formatarNumero(s.valor_padrao))
    setPrevia(null)
  }

  const corpo = () => ({ cliente_id: clienteId, servico_id: servicoId, valor: paraNumero(valor), descricao })

  async function revisar() {
    setErros([]); setCarregando(true)
    try { setPrevia(await api.post('/notas/previa', corpo())) }
    catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']) }
    finally { setCarregando(false) }
  }

  const [enviando, setEnviando] = useState(false)
  async function emitir() {
    setErros([]); setCarregando(true); setEnviando(true)
    try { setNota(await api.post('/notas', corpo())) }
    catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']) }
    finally { setCarregando(false); setEnviando(false) }
  }

  function recomecar() {
    setNota(null); setPrevia(null); setClienteId(null); setServicoId(null); setValor(''); setDescricao(''); setBusca('')
  }

  if (nota) return <Resultado nota={nota} recomecar={recomecar} />
  if (enviando && previa) {
    return (
      <>
        <Titulo>Enviando a nota ao portal</Titulo>
        <Cartao className="space-y-4">
          <div className="flex items-center gap-3">
            <Situacao s="enviando" />
            <span className="h-4 w-4 animate-spin rounded-full border-2 border-emerald-600 border-t-transparent" aria-hidden />
          </div>
          <p className="text-sm text-slate-600">{previa.tomador} · {reais(previa.valor)}</p>
          <p className="text-sm text-slate-500">Aguarde: a situação muda sozinha aqui assim que o portal responder (normalmente em poucos segundos). Não feche esta página.</p>
        </Cartao>
      </>
    )
  }

  if (!servicos.length || !clientes.length) {
    return (
      <>
        <Titulo>Emitir nota</Titulo>
        <Vazio>
          Antes da primeira nota, cadastre {!clientes.length && <Link className="text-emerald-700 underline" to="/clientes">um cliente</Link>}
          {!clientes.length && !servicos.length && ' e '}
          {!servicos.length && <Link className="text-emerald-700 underline" to="/servicos">um serviço</Link>}.
          É só uma vez: depois a emissão leva poucos cliques.
        </Vazio>
      </>
    )
  }

  return (
    <>
      <Titulo sub="Três passos: cliente, serviço e valor.">Emitir nota</Titulo>
      <div className="space-y-4">
        <Cartao>
          <h2 className="mb-3 font-medium">1. Para quem é a nota?</h2>
          {cliente ? (
            <div className="flex items-center justify-between rounded-lg bg-emerald-50 px-4 py-3">
              <div><div className="font-medium">{cliente.nome}</div><div className="text-xs text-slate-600">{documento(cliente.documento) || cliente.nif}</div></div>
              <button className="text-sm text-emerald-700 underline" onClick={() => { setClienteId(null); setPrevia(null) }}>trocar</button>
            </div>
          ) : (
            <>
              <Campo rotulo="Buscar cliente" placeholder="Nome ou CPF/CNPJ" value={busca} onChange={(e) => setBusca(e.target.value)} />
              <div className="mt-2 max-h-60 divide-y overflow-y-auto rounded-lg border">
                {filtrados.map((c) => (
                  <button key={c.id} onClick={() => { setClienteId(c.id); setPrevia(null) }} className="block w-full px-4 py-2 text-left hover:bg-slate-50">
                    <div className="text-sm font-medium">{c.nome}</div>
                    <div className="text-xs text-slate-500">{documento(c.documento) || c.nif}</div>
                  </button>
                ))}
                {!filtrados.length && <div className="px-4 py-3 text-sm text-slate-500">Nenhum cliente encontrado. <Link to="/clientes" className="text-emerald-700 underline">Cadastrar novo</Link></div>}
              </div>
            </>
          )}
        </Cartao>

        <Cartao>
          <h2 className="mb-3 font-medium">2. Qual serviço?</h2>
          <div className="grid gap-2 sm:grid-cols-2">
            {servicos.map((s) => (
              <button key={s.id} onClick={() => escolherServico(s)}
                className={`rounded-lg border px-4 py-3 text-left ${s.id === servicoId ? 'border-emerald-500 bg-emerald-50' : 'hover:bg-slate-50'}`}>
                <div className="text-sm font-medium">{s.nome}</div>
                <div className="text-xs text-slate-500">Código {s.cod_trib_nac}{s.valor_padrao ? ` · ${reais(s.valor_padrao)}` : ''}</div>
              </button>
            ))}
          </div>
        </Cartao>

        <Cartao>
          <h2 className="mb-3 font-medium">3. Valor e descrição</h2>
          <div className="grid gap-4 sm:grid-cols-3">
            <CampoNumero rotulo="Valor" unidade="R$" valor={valor} mudar={(v) => { setValor(v); setPrevia(null) }} />
            <label className="block sm:col-span-2">
              <span className="mb-1 block text-sm font-medium text-slate-700">Descrição que vai na nota</span>
              <textarea rows={3} value={descricao} onChange={(e) => { setDescricao(e.target.value); setPrevia(null) }}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-emerald-500" />
            </label>
          </div>
        </Cartao>

        <Erros lista={erros} />

        {previa && !previa.ok && <Erros lista={previa.mensagens} />}
        {previa?.ok && (
          <Cartao className="border-emerald-300">
            <h2 className="mb-3 font-medium">Confira antes de enviar</h2>
            <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
              <dt className="text-slate-500">Cliente</dt><dd>{previa.tomador}</dd>
              <dt className="text-slate-500">Serviço</dt><dd>{previa.servico}</dd>
              <dt className="text-slate-500">Descrição</dt><dd>{previa.descricao}</dd>
              <dt className="text-slate-500">Valor</dt><dd className="font-semibold">{reais(previa.valor)}</dd>
              <dt className="text-slate-500">ISS</dt><dd>{previa.iss_retido ? 'Retido pelo cliente' : 'Não retido'}</dd>
              <dt className="text-slate-500">IBS/CBS</dt><dd>{previa.com_ibscbs ? 'Informado' : 'Não informado'}</dd>
            </dl>
            {previa.ambiente === 'restrita' && <div className="mt-3"><Aviso>Ambiente de testes: esta nota não terá validade jurídica.</Aviso></div>}
            {!previa.tem_certificado && <div className="mt-3"><Aviso tipo="atencao">Falta o certificado digital. <Link className="underline" to="/empresa">Enviar agora</Link></Aviso></div>}
          </Cartao>
        )}

        <div className="flex justify-end gap-3">
          {!previa?.ok
            ? <Botao onClick={revisar} carregando={carregando} disabled={!clienteId || !servicoId || !valor}>Revisar nota</Botao>
            : <Botao onClick={emitir} carregando={carregando} disabled={!previa.tem_certificado}>{carregando ? 'Enviando ao portal…' : 'Emitir nota'}</Botao>}
        </div>
      </div>
    </>
  )
}

function Resultado({ nota, recomecar }: { nota: Nota; recomecar: () => void }) {
  const ok = nota.situacao === 'autorizada'
  return (
    <>
      <Titulo>{ok ? 'Nota emitida!' : nota.situacao === 'pendente' ? 'Aguardando o portal' : 'O portal recusou a nota'}</Titulo>
      <Cartao className="space-y-4">
        <div className="flex items-center gap-3"><Situacao s={nota.situacao} />{nota.numero_nfse && <span className="text-sm">Nota nº {nota.numero_nfse}</span>}</div>
        {ok && <p className="text-sm text-slate-600">{nota.cliente} · {reais(nota.valor)}</p>}
        {nota.situacao === 'pendente' && <Aviso tipo="atencao">O portal nacional está instável. A nota foi guardada e pode ser conferida em "Minhas notas" sem risco de sair duplicada.</Aviso>}
        <Erros lista={nota.erros.map(textoErro)} />
        <div className="flex flex-wrap gap-3">
          {ok && <Botao onClick={() => abrirArquivo(`/notas/${nota.id}/pdf`)}>Abrir PDF (DANFSe)</Botao>}
          {ok && <Botao tipo="secundario" onClick={() => abrirArquivo(`/notas/${nota.id}/xml`, `NFSe-${nota.chave}.xml`)}>Baixar XML</Botao>}
          <Botao tipo="secundario" onClick={recomecar}>Emitir outra</Botao>
          <Link to="/notas" className="self-center text-sm text-emerald-700 underline">Ver minhas notas</Link>
        </div>
      </Cartao>
    </>
  )
}
