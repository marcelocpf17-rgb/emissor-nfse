import { ChevronRight, Plus, UserRound } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, documento, ErroApi, soDigitos, type Cliente } from '../api'
import { combina } from '../busca'
import { ImportarXml } from './Servicos'
import { useModulos } from '../modulos'
import { Botao, Campo, Cartao, Erros, Escolha, Janela, LegendaObrigatorio, Titulo, Vazio } from '../ui'
import { CampoCidade } from '../cidade'

const VAZIO: Omit<Cliente, 'id'> = { nome: '', documento: '', cod_pais: 'BR', cep: '', logradouro: '', numero: '', complemento: '', bairro: '', cidade: '', uf: '', cod_municipio: '', email: '', fone: '', nif: '' }

export default function Clientes() {
  const { notas, consulta } = useModulos()
  const [lista, setLista] = useState<Cliente[] | null>(null)
  const [editando, setEditando] = useState<Partial<Cliente> | null>(null)
  const [busca, setBusca] = useState('')
  const achados = (lista ?? []).filter((c) => combina(busca, [c.nome, c.cidade, c.uf], [c.documento, c.nif]))
  const carregar = () => api.get('/clientes').then(setLista).catch(() => setLista([]))
  useEffect(() => { carregar() }, [])

  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-x-4">
        <Titulo sub={notas ? 'Quem recebe as suas notas.' : 'Para quem você vende.'}>Clientes</Titulo>
        {!consulta && <div className="mb-6 flex flex-wrap items-start gap-2">
          <ImportarXml parte="cliente" aoLer={(c) => setEditando({ ...VAZIO, ...Object.fromEntries(Object.entries(c).filter(([, v]) => v != null)) })} />
          <Botao onClick={() => setEditando({ ...VAZIO })}><Plus className="h-4 w-4" strokeWidth={2.5} />Novo cliente</Botao>
        </div>}
      </div>
      {!!lista?.length && <Campo className="mb-4 w-full sm:w-96" type="search" rotulo="Buscar" placeholder="Nome, CPF/CNPJ ou cidade" value={busca} onChange={(e) => setBusca(e.target.value)} />}
      {lista === null ? <p className="text-slate-500">Carregando…</p> : !lista.length ? <Vazio>Nenhum cliente cadastrado.</Vazio> : !achados.length ? <Vazio>Nenhum cliente encontrado para “{busca.trim()}”.</Vazio> : (
        <Cartao className="divide-y divide-slate-100 overflow-hidden p-0">
          {achados.map((c) => (
            <button key={c.id} onClick={() => setEditando(c)} className="flex w-full items-center gap-4 px-5 py-4 text-left transition hover:bg-emerald-50/40">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-500"><UserRound className="h-[18px] w-[18px]" /></span>
              <div className="min-w-0 flex-1"><div className="truncate font-medium text-slate-900">{c.nome}</div><div className="text-xs text-slate-500">{documento(c.documento) || `NIF ${c.nif}`}{c.cidade ? ` · ${c.cidade}${c.uf ? `/${c.uf}` : ''}` : ''}</div></div>
              <ChevronRight className="h-4 w-4 shrink-0 text-slate-300" />
            </button>
          ))}
        </Cartao>
      )}
      {editando && <FormCliente inicial={editando} fechar={() => setEditando(null)} salvo={() => { if (!editando.id) setBusca(''); setEditando(null); carregar() }} />}
    </>
  )
}

function FormCliente({ inicial, fechar, salvo }: { inicial: Partial<Cliente>; fechar: () => void; salvo: () => void }) {
  const { notas, consulta } = useModulos()
  const [f, setF] = useState<Partial<Cliente>>(inicial)
  const [erros, setErros] = useState<string[]>([])
  const [info, setInfo] = useState('')
  const [erroBusca, setErroBusca] = useState('')
  const [carregando, setCarregando] = useState(false)
  const exterior = f.cod_pais !== 'BR'
  const set = (k: keyof Cliente) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value })

  const buscado = useRef('')                       // último CNPJ consultado, para não repetir a busca
  const preenchido = useRef<Partial<Cliente>>({})  // o que veio do CNPJ: pode ser trocado se o CNPJ mudar

  function mudarDocumento(e: React.ChangeEvent<HTMLInputElement>) {
    const v = e.target.value, d = soDigitos(v)
    const completou = d.length === 14 && d !== soDigitos(f.documento ?? '')
    setF({ ...f, documento: completou ? documento(d) : v })
    if (completou) buscarDocumento(d)
    else if (d !== soDigitos(f.documento ?? '')) { buscado.current = ''; setInfo(''); setErroBusca('') }
  }

  async function buscarDocumento(d: string) {
    if (d.length !== 14 || d === buscado.current) return
    buscado.current = d
    setErroBusca(''); setInfo('Buscando dados do CNPJ…')
    try {
      const r = await api.get(`/cnpj/${d}`)
      if (buscado.current !== d) return
      const antes = preenchido.current
      const manter = (k: 'nome' | 'email' | 'fone', x: Partial<Cliente>, novo: string | null) => x[k] && x[k] !== antes[k] ? x[k] : novo ?? ''
      preenchido.current = { nome: r.razao_social, email: r.email, fone: r.fone }
      setF((x) => ({ ...x, nome: manter('nome', x, r.razao_social), cep: r.cep, logradouro: r.logradouro, numero: r.numero, complemento: r.complemento,
        bairro: r.bairro, cidade: r.cidade, uf: r.uf, cod_municipio: r.cod_municipio, email: manter('email', x, r.email), fone: manter('fone', x, r.fone) }))
      const faltou = [!r.complemento && 'complemento', !r.email && 'e-mail', !r.fone && 'telefone'].filter(Boolean).join(', ')
      setInfo(`Dados preenchidos pelo CNPJ. Confira antes de salvar.${r.email ? ' O e-mail do CNPJ às vezes é o do contador: veja se é para ele que a nota deve ir.' : ''}${faltou ? ` Não encontramos no cadastro público: ${faltou}.` : ''}`)
    } catch (ex) {
      if (buscado.current !== d) return
      buscado.current = ''
      setInfo(''); setErroBusca(ex instanceof ErroApi ? ex.mensagens.join(' ') : 'Não foi possível consultar o CNPJ agora. Preencha manualmente.')
    }
  }

  async function buscarCep() {
    const c = (f.cep ?? '').replace(/\D/g, '')
    if (c.length !== 8 || exterior) return
    try {
      const r = await api.get(`/cep/${c}`)
      setF((x) => ({ ...x, logradouro: x.logradouro || r.logradouro, bairro: x.bairro || r.bairro, cidade: r.cidade, uf: r.uf, cod_municipio: r.cod_municipio }))
    } catch { /* usuário preenche */ }
  }

  async function salvar(e: React.FormEvent) {
    e.preventDefault(); setErros([]); setCarregando(true)
    try {
      const { id, ...dados } = f
      if (id) await api.put(`/clientes/${id}`, dados)
      else await api.post('/clientes', dados)
      salvo()
    } catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']) }
    finally { setCarregando(false) }
  }

  async function remover() {
    if (!f.id) return
    await api.del(`/clientes/${f.id}`)
    salvo()
  }

  return (
    <Janela titulo={consulta ? 'Cliente' : f.id ? 'Editar cliente' : 'Novo cliente'} aberta fechar={fechar}>
      <form onSubmit={salvar}><fieldset disabled={consulta} className="grid gap-4 sm:grid-cols-6">
        <Escolha className="sm:col-span-2" rotulo="Onde fica o cliente?" value={f.cod_pais === 'BR' ? 'BR' : 'EX'}
          onChange={(e) => setF({ ...f, cod_pais: e.target.value === 'BR' ? 'BR' : '' })} opcoes={[['BR', 'No Brasil'], ['EX', 'No exterior']]} />
        {exterior ? (
          <>
            <Campo className="sm:col-span-2" obrigatorio rotulo="País (sigla)" placeholder="US" maxLength={2} value={f.cod_pais ?? ''} onChange={(e) => setF({ ...f, cod_pais: e.target.value.toUpperCase() })} />
            <Campo className="sm:col-span-2" obrigatorio rotulo="NIF (identificação fiscal)" value={f.nif ?? ''} onChange={set('nif')} />
          </>
        ) : (
          <Campo className="sm:col-span-4" obrigatorio rotulo="CPF ou CNPJ" value={f.documento ?? ''} onChange={mudarDocumento} onBlur={() => buscarDocumento(soDigitos(f.documento ?? ''))}
            ajuda="Com CNPJ, os dados são preenchidos sozinhos. Pode digitar com ou sem pontos." />
        )}
        <Campo className="sm:col-span-6" rotulo="Nome ou razão social" required value={f.nome ?? ''} onChange={set('nome')} />
        {erroBusca && <p role="alert" className="text-xs text-red-700 sm:col-span-6">{erroBusca}</p>}
        {info && <p className="text-xs text-emerald-700 sm:col-span-6">{info}</p>}
        <Campo className="sm:col-span-2" obrigatorio={!exterior} rotulo={exterior ? 'Código postal' : 'CEP'} value={f.cep ?? ''} onChange={set('cep')} onBlur={buscarCep} />
        {exterior ? (
          <>
            <Campo className="sm:col-span-3" rotulo="Cidade" value={f.cidade ?? ''} onChange={set('cidade')} />
            <Campo className="sm:col-span-1" rotulo="Estado" value={f.uf ?? ''} onChange={set('uf')} />
          </>
        ) : (
          <CampoCidade className="sm:col-span-4" obrigatorio codigo={f.cod_municipio ?? ''} uf={f.uf}
            ajuda="Preenchida sozinha pelo CEP, ou escolha na lista."
            mudar={(cod, nome, uf) => setF({ ...f, cod_municipio: cod, cidade: nome || f.cidade, uf })} />
        )}
        <Campo className="sm:col-span-4" obrigatorio rotulo="Rua / logradouro" value={f.logradouro ?? ''} onChange={set('logradouro')} />
        <Campo className="sm:col-span-2" rotulo="Número" ajuda="Sem número: deixe vazio (vai S/N)." value={f.numero ?? ''} onChange={set('numero')} />
        <Campo className="sm:col-span-3" rotulo="Complemento" value={f.complemento ?? ''} onChange={set('complemento')} />
        <Campo className="sm:col-span-3" obrigatorio rotulo="Bairro" value={f.bairro ?? ''} onChange={set('bairro')} />
        <Campo className="sm:col-span-4" rotulo={notas ? 'E-mail (para enviar a nota)' : 'E-mail'} type="email" value={f.email ?? ''} onChange={set('email')} />
        <Campo className="sm:col-span-2" rotulo="Telefone" value={f.fone ?? ''} onChange={set('fone')} />
        {notas && <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-slate-200 px-4 py-3 text-sm transition hover:bg-slate-50 sm:col-span-6">
          <input type="checkbox" className="mt-1" checked={!!f.retem_iss} onChange={(e) => setF({ ...f, retem_iss: e.target.checked })} />
          <span>Este cliente retém o ISS (substituto tributário)
            <span className="block text-xs text-slate-500">Marcado: as notas para este cliente saem com "ISS retido pelo tomador", mesmo que o serviço diga "não retido". Confirme com seu contador.</span></span>
        </label>}
        {notas && <div className="sm:col-span-6"><LegendaObrigatorio /></div>}
        <div className="sm:col-span-6"><Erros lista={erros} /></div>
        {!consulta && <div className="flex justify-between border-t border-slate-100 pt-4 sm:col-span-6">
          {f.id ? <Botao type="button" tipo="perigo" onClick={remover}>Remover</Botao> : <span />}
          <Botao carregando={carregando}>Salvar</Botao>
        </div>}
      </fieldset></form>
    </Janela>
  )
}
