import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { Erros } from '../ui'

// Aba do PDF da nota. É uma página do Drux (e não o PDF solto) para a aba ter o ícone e o título certos.
export default function PdfNota() {
  const { id } = useParams()
  const [url, setUrl] = useState('')
  const [erros, setErros] = useState<string[]>([])
  useEffect(() => {
    let ativo = true
    document.title = 'NFS-e · Drux'
    api.get(`/notas/${id}/pdf/endereco`).then((d: { numero: string | null; url: string }) => {
      if (!ativo) return
      if (d.numero) document.title = `NFS-e nº ${d.numero} · Drux`
      // celulares que não mostram PDF dentro da página: abre ou baixa o arquivo direto
      if (navigator.pdfViewerEnabled === false) window.location.replace(d.url)
      else setUrl(d.url)
    }).catch((e) => { if (ativo) setErros(e instanceof ErroApi ? e.mensagens : ['Não foi possível abrir o PDF.']) })
    return () => { ativo = false }
  }, [id])
  if (erros.length) return <div className="mx-auto max-w-xl p-6"><Erros lista={erros} /></div>
  if (!url) return <p className="p-6 text-sm text-slate-500">Abrindo o PDF da nota…</p>
  return <iframe src={url} title="PDF da nota" className="block h-dvh w-full border-0" />
}
