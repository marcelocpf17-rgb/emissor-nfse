// Administração do Drux: o plano de cada empresa cliente.
import { useEffect, useState } from 'react'
import { api, data, documento, mensagens } from '../api'
import { combina } from '../busca'
import { confirmar } from '../confirmar'
import { NOMES_PLANO, type Plano } from '../modulos'
import { Campo, Cartao, Erros, Escolha, Titulo, Vazio } from '../ui'

type EmpresaCliente = { id: number; razao_social: string; cnpj: string; plano: Plano; criado_em: string; fixo: boolean }
const temNotas = (p: Plano) => p !== 'financeiro', temFinanceiro = (p: Plano) => p !== 'notas'

function consequencias(de: Plano, para: Plano) {
  return [
    temFinanceiro(para) && !temFinanceiro(de) && 'O Financeiro aparece para o cliente, com o controle a partir de agora.',
    temNotas(para) && !temNotas(de) && 'A emissão de notas aparece para o cliente, e os avisos de nota a emitir valem a partir de agora.',
    temFinanceiro(de) && !temFinanceiro(para) && 'Vendas, Financeiro e a leitura do banco param. Nada é apagado, e os boletos já emitidos continuam valendo no banco.',
    temNotas(de) && !temNotas(para) && 'O cliente deixa de emitir notas novas, mas continua vendo, cancelando e corrigindo as que já emitiu.',
  ].filter(Boolean).join(' ')
}

export default function Planos() {
  const [lista, setLista] = useState<EmpresaCliente[] | null>(null)
  const [busca, setBusca] = useState('')
  const [erros, setErros] = useState<string[]>([])
  useEffect(() => { api.get('/admin/empresas').then(setLista).catch((ex) => { setErros(mensagens(ex)); setLista([]) }) }, [])
  const achadas = (lista ?? []).filter((e) => combina(busca, [e.razao_social], [e.cnpj]))

  async function mudar(e: EmpresaCliente, para: Plano) {
    if (!await confirmar({ titulo: `Mudar ${e.razao_social} para ${NOMES_PLANO[para]}?`, texto: consequencias(e.plano, para), acao: 'Mudar plano' })) return
    setErros([])
    try {
      const nova: EmpresaCliente = await api.put(`/admin/empresas/${e.id}/plano`, { plano: para })
      setLista((l) => l!.map((x) => (x.id === nova.id ? nova : x)))
    } catch (ex) { setErros(mensagens(ex)) }
  }

  return (
    <>
      <Titulo sub="O que cada empresa contratou. Só você, que administra o Drux, vê esta página.">Planos dos clientes</Titulo>
      <Erros lista={erros} />
      {lista === null ? <p className="text-slate-500">Carregando…</p> : (
        <>
          <Campo className="mb-4 w-full sm:w-96" type="search" rotulo="Buscar" placeholder="Nome ou CNPJ" value={busca} onChange={(e) => setBusca(e.target.value)} />
          {!achadas.length ? <Vazio>Nenhuma empresa encontrada.</Vazio> : (
            <Cartao className="divide-y divide-slate-100 p-0">
              {achadas.map((e) => (
                <div key={e.id} className="flex flex-wrap items-end gap-x-4 gap-y-3 px-5 py-4">
                  <div className="min-w-0 flex-1 basis-60 self-center">
                    <div className="truncate font-medium text-slate-900">{e.razao_social}</div>
                    <div className="numeros text-xs text-slate-500">{documento(e.cnpj)} · cadastrada em {data(e.criado_em)}</div>
                  </div>
                  <Escolha className="w-full sm:w-60" rotulo="Plano" value={e.plano} disabled={e.fixo} ajuda={e.fixo ? 'Sua empresa fica sempre com os dois.' : undefined}
                    onChange={(x) => mudar(e, x.target.value as Plano)} opcoes={Object.entries(NOMES_PLANO) as [string, string][]} />
                </div>
              ))}
            </Cartao>
          )}
        </>
      )}
    </>
  )
}
