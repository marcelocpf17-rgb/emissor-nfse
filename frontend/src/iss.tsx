// Alíquota do ISS da cidade onde o imposto é devido (consulta feita pelo servidor: portal ou tabela oficial).
import { useEffect, useState } from 'react'
import { MapPin } from 'lucide-react'
import { api, formatarNumero } from './api'
import { municipios, type Municipio } from './cidade'

export type AliquotaIss = {
  aplicavel: boolean; cod_municipio: string | null; aliquota: string | null; fonte: 'portal' | 'tabela' | null
  convenio_ativo: boolean | null; automatica: boolean; na_cidade_da_empresa: boolean; editavel: boolean; atencao: boolean; textos: string[]
}

// Lucro presumido, lucro real ou ME/EPP que apura o ISS por fora do Simples: a alíquota é fixa, da cidade.
export const issPelaCidade = (e?: { op_simples?: number | string | null; reg_ap_trib_sn?: number | string | null } | null) =>
  Number(e?.op_simples) === 1 || (Number(e?.op_simples) === 3 && [2, 3].includes(Number(e?.reg_ap_trib_sn)))

// params nulo = ainda falta informação para consultar
export function useAliquotaIss(params: Record<string, string | number | null | undefined> | null) {
  const url = params && '/aliquota-iss?' + new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== '').map(([k, v]) => [k, String(v)])).toString()
  const [r, setR] = useState<{ url: string; iss: AliquotaIss | null } | null>(null)
  useEffect(() => {
    if (!url) return
    let vale = true
    api.get(url).then((iss) => vale && setR({ url, iss })).catch(() => vale && setR({ url, iss: null }))
    return () => { vale = false }
  }, [url])
  const pronto = !!url && r?.url === url
  return { iss: pronto ? r.iss : null, consultando: !!url && !pronto, falhou: pronto && !r.iss }
}

export function InfoAliquotaIss({ iss, consultando, falhou, className = '' }: ReturnType<typeof useAliquotaIss> & { className?: string }) {
  const [lista, setLista] = useState<Municipio[]>([])
  useEffect(() => { municipios().then(setLista) }, [])
  if (!iss && !consultando && !falhou) return null
  const cidade = lista.find((m) => m[0] === iss?.cod_municipio)
  const nome = cidade ? `${cidade[1]}/${cidade[2]}` : iss?.cod_municipio
  return (
    <div role="status" className={`flex gap-3 rounded-xl border px-4 py-3 text-sm ${iss?.atencao ? 'border-amber-200 bg-amber-50 text-amber-900' : 'border-slate-200 bg-slate-50 text-slate-700'} ${className}`}>
      <MapPin className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div className="space-y-1">
        {consultando && <p>Consultando a alíquota do ISS…</p>}
        {falhou && <p>Não foi possível consultar a alíquota do ISS agora. Se precisar, informe a alíquota.</p>}
        {iss?.cod_municipio && (
          <p className="font-medium">ISS devido em {nome}{iss.aliquota ? `: ${formatarNumero(iss.aliquota)}%` : ''}</p>
        )}
        {iss?.textos.map((t) => <p key={t} className="text-xs">{t}</p>)}
      </div>
    </div>
  )
}
