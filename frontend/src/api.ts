// Comunicação com o servidor. O token da sessão fica no navegador.
export class ErroApi extends Error {
  mensagens: string[]
  status: number
  constructor(status: number, mensagens: string[]) {
    super(mensagens.join(' '))
    this.mensagens = mensagens
    this.status = status
  }
}

export const sessao = {
  token: () => localStorage.getItem('token'),
  salvar: (t: string) => localStorage.setItem('token', t),
  sair: () => localStorage.removeItem('token'),
}

// Com qual empresa esta aba foi aberta. O servidor recusa se a pessoa trocou de empresa em outra aba.
let empresaDaTela: number | null = null
export const definirEmpresa = (id: number | null) => { empresaDaTela = id }

async function pedir(metodo: string, caminho: string, corpo?: unknown, bruto = false) {
  const headers: Record<string, string> = {}
  const t = sessao.token()
  if (t) headers.Authorization = `Bearer ${t}`
  if (empresaDaTela) headers['X-Empresa'] = String(empresaDaTela)
  let body: BodyInit | undefined
  if (corpo instanceof FormData) body = corpo
  else if (corpo !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(corpo)
  }
  let r: Response
  try {
    r = await fetch(`/api${caminho}`, { method: metodo, headers, body })
  } catch {
    throw new ErroApi(0, ['Sem conexão com o servidor. Confira sua internet.'])
  }
  if (r.status === 401 && !caminho.startsWith('/auth/')) {
    sessao.sair()
    window.location.href = '/entrar'
  }
  if (!r.ok) {
    let msgs = ['Algo deu errado. Tente novamente.']
    try {
      const d = await r.json()
      if (d.detail?.mensagens) msgs = d.detail.mensagens
      else if (Array.isArray(d.detail))
        msgs = d.detail.map((x: { loc: string[]; msg: string }) => `${x.loc.at(-1)}: ${x.msg}`)
    } catch { /* corpo não é JSON */ }
    throw new ErroApi(r.status, msgs)
  }
  if (bruto) return r.blob()
  return r.json()
}

export const api = {
  get: (c: string) => pedir('GET', c),
  post: (c: string, d?: unknown) => pedir('POST', c, d ?? {}),
  put: (c: string, d: unknown) => pedir('PUT', c, d),
  del: (c: string) => pedir('DELETE', c),
  arquivo: (c: string) => pedir('GET', c, undefined, true) as Promise<Blob>,
}

export async function baixarArquivo(caminho: string, nome: string) {
  const blob = await api.arquivo(caminho)
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = nome
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
}

// ---------------------------------------------------------------- tipos
// Mensagem em português + detalhe técnico do portal (ajuda a achar o campo recusado).
export function textoErro(e: { codigo: string; mensagem: string; descricao?: string }) {
  const tec = e.descricao && e.descricao !== e.mensagem ? ` — Detalhe técnico do portal (${e.codigo}): ${e.descricao}` : ''
  return e.mensagem + tec
}

export type Cliente = {
  id: number; nome: string; documento?: string | null; nif?: string | null; cod_pais: string
  cod_municipio?: string | null; cidade?: string | null; uf?: string | null; cep?: string | null
  logradouro?: string | null; numero?: string | null; complemento?: string | null; bairro?: string | null
  inscricao_municipal?: string | null; fone?: string | null; email?: string | null; retem_iss?: boolean
}

// Informação fiscal que falta (ver backend/app/pendencias.py)
export type Pendencia = {
  campo: string; onde: 'servico' | 'empresa'; titulo: string; texto: string
  nivel: 'opcional' | 'declarar' | 'obrigatoria'; desde: string | null; confirmacao: string; servicos?: string[]
}

// O que o contador respondeu sobre os códigos do serviço (ver backend/app/contador.py)
export type Conferencia = {
  situacao: 'sem' | 'conferido' | 'corrigir' | 'rever'; impressao: string; motivo?: string | null
  resultado?: 'conferido' | 'corrigir'; nome?: string; crc?: string | null; em?: string; observacao?: string | null
}

export type Servico = {
  id: number; nome: string; descricao: string; cod_trib_nac: string; cod_nbs?: string | null
  valor_padrao?: string | null; custo?: string | null; valor_minimo?: string | null; trib_issqn: number; tp_ret_issqn: number; aliquota_iss?: string | null
  aliq_pis?: string | null; aliq_cofins?: string | null; p_trib_fed?: string | null; p_trib_est?: string | null; p_trib_mun?: string | null
  piscofins_cst?: string | null; tp_ret_piscofins: number; ibscbs_c_ind_op?: string | null
  ibscbs_cst?: string | null; ibscbs_c_class_trib?: string | null
  pendencias?: Pendencia[]
  avisos_codigos?: string[]
  conferencia?: Conferencia | null
}

export type Nota = {
  id: number; situacao: string; numero_nfse?: string | null; numero_dps: number; serie: string
  chave?: string | null; cliente: string; cliente_id: number; servico_id: number; documento?: string
  descricao: string; valor: string; competencia: string; criado_em: string; ambiente: string
  erros: { codigo: string; mensagem: string; descricao?: string }[]; substituicao_restrita?: boolean
  extras?: Record<string, unknown>
  retencoes?: Partial<Record<'tp_ret_issqn' | 'aliquota_iss' | 'irrf' | 'cp' | 'csll' | 'pis' | 'cofins', string>>
  substitui_numero?: string | null; motivo_substituicao?: string | null; proxima_tentativa?: string | null
  email_situacao?: string | null; email_para?: string | null; email_em?: string | null
  email_motivo?: string | null; email_proxima?: string | null
  substitui?: { id: number; numero_nfse: string | null; valor: string; competencia: string; situacao: string } | null; substitui_id?: number | null
  venda_id?: number | null
  eventos?: { tipo: string; motivo: string; situacao: string; criado_em: string }[]
}

export type Venda = {
  id: number; cliente_id: number; cliente: string; servico_id: number; servico: string; numero_pedido: string | null
  descricao: string; valor: string; data: string; vencimento: string; prestado_em: string | null
  recebido_em: string | null; valor_recebido: string | null; observacao: string | null
  custo: string | null; valor_minimo: string | null; sobra: string | null       // margem: nunca vai na nota
  pagamento: 'a_receber' | 'vencida' | 'recebida' | 'cancelada'; nota_devida: boolean
  confirmada_por: 'boleto' | 'extrato' | null; corrige_id: number | null; recebimento_em?: number | null
  nota_quando: MomentoNota | 'manual' | null; nota_auto: 'pendente' | 'feita' | 'erro' | null; nota_auto_erro: string | null
  nota: { id: number; situacao: string; numero_nfse: string | null; valor: string } | null
}

// soma da aba inteira de Vendas, sem as canceladas; em "recebidas" o total é o que entrou
export type TotaisVendas = {
  situacao: 'todas' | 'a_receber' | 'vencidas' | 'recebidas' | 'nota_devida'; quantidade: number; canceladas: number
  total: string; vendido: string; recebido: string; recebidas: number; a_receber: string; abertas: number; vencido: string; vencidas: number
}

export type MomentoNota = 'recebimento' | 'venda'
export type NotaAutomatica = { ligada: boolean; ambiente: string; quando: MomentoNota }

export type Margem = { tipo: 'percentual' | 'reais' | null; margem: string | null; imposto: string; imposto_do_cadastro: boolean }

export type Lancamento = {
  id: number; tipo: 'despesa' | 'receita'; descricao: string; categoria: string; pessoa: string | null
  valor: string; vencimento: string; pago_em: string | null; observacao: string | null; situacao: 'pago' | 'aberto' | 'vencido'; no_extrato: boolean
}

export type Boleto = {
  id: number; venda_id: number; situacao: string; valor: string; vencimento: string; linha_digitavel: string | null; pix: string | null
  recebido_em: string | null; valor_recebido: string | null; aberto: boolean; cancelando: boolean; pdf: boolean
}

export type ContaBanco = { conectado: false } | {
  conectado: true; conta: string | null; validade: string; dias_restantes: number; aviso_ligado: boolean; extrato_desde: string
  extrato_em: string | null; saldo: string | null; erro: string | null; a_identificar: number
}

// a nota da venda que explica uma entrada, ou por que ela ainda não existe
export type NotaDoDinheiro = { id: number | null; numero_nfse: string | null; situacao: string }

export type Movimentacao = {
  origem: 'venda' | 'lancamento'; id: number; entrada: boolean; titulo: string; categoria: string; detalhe: string | null
  valor: string; pago_em: string | null; vencimento: string; vencido: boolean; no_banco: boolean
  nota: NotaDoDinheiro | null; lancamento: Lancamento | null
}

export type Movimento = {
  id: number; data: string; entrada: boolean; valor: string; titulo: string; descricao: string | null; pessoa: string | null
  ligado: string | null; ignorado: boolean; pelo_boleto: boolean; venda_id: number | null; nota: NotaDoDinheiro | null
}

export const CATEGORIAS = {
  despesa: ['Impostos e taxas', 'Recarga de certificados digitais', 'Fornecedores', 'Salários e pró-labore', 'Aluguel e condomínio', 'Água, luz e telefone', 'Sistemas e internet', 'Contabilidade', 'Tarifas bancárias', 'Seguros', 'Marketing', 'Transporte e viagens', 'Materiais e equipamentos', 'Outras despesas'],
  receita: ['Rendimentos', 'Reembolsos', 'Aporte dos sócios', 'Empréstimos', 'Outras receitas'],
}

// ---------------------------------------------------------------- formatos
// Data de hoje em Brasília, no formato AAAA-MM-DD
export const hoje = () => new Date().toLocaleDateString('sv-SE', { timeZone: 'America/Sao_Paulo' })
export const mensagens = (ex: unknown) => ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']

export const reais = (v: string | number | null | undefined) =>
  Number(v ?? 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })

export const data = (iso: string) => new Date(iso.length === 10 ? iso + 'T12:00' : iso).toLocaleDateString('pt-BR')

export function documento(d?: string | null) {
  if (!d) return ''
  if (d.length === 14) return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8, 12)}-${d.slice(12)}`
  if (d.length === 11) return `${d.slice(0, 3)}.${d.slice(3, 6)}.${d.slice(6, 9)}-${d.slice(9)}`
  return d
}

export const soDigitos = (v: string) => v.replace(/[^0-9A-Za-z]/g, '').toUpperCase()

// Números em R$ e %: o usuário vê "1.500,00"; o servidor recebe "1500.00".
export function paraNumero(v: string | number | null | undefined): string | null {
  if (v === null || v === undefined || String(v).trim() === '') return null
  let t = String(v).trim().replace(/[^0-9.,-]/g, '')
  if (t.includes(',')) t = t.replace(/\./g, '').replace(',', '.')
  const n = Number(t)
  return Number.isFinite(n) ? n.toFixed(2) : null
}

export function formatarNumero(v: string | number | null | undefined): string {
  const n = paraNumero(typeof v === 'number' ? v.toFixed(2) : v)
  if (n === null) return ''
  return Number(n).toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}
