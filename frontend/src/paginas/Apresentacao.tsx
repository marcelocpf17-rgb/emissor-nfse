// Página de apresentação, aberta em drux.com.br por quem ainda não entrou.
// Só cite aqui o que já funciona: o que a publicidade promete passa a valer como contrato (CDC, arts. 30 e 37).
import { useEffect } from 'react'
import { Building2, Check, FileCheck2, NotebookText } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Logo } from '../ui'
import { CNPJ, CONTATO, EMPRESA, ENDERECO } from './Legal'

const CONVITE = `mailto:${CONTATO}?subject=${encodeURIComponent('Quero participar do piloto do Drux')}`

const CONFERENCIA = [
  { rotulo: 'Serviço', valor: '01.03.02 · Hospedagem de sites', situacao: 'Cadastrado', sugerido: false },
  { rotulo: 'NBS', valor: '1.1506.10.00', situacao: 'Você escolheu', sugerido: false },
  { rotulo: 'Classificação IBS/CBS', valor: '000001', situacao: 'Sugerido', sugerido: true },
  { rotulo: 'Indicador da operação', valor: '100301', situacao: 'Sugerido', sugerido: true },
]

const VANTAGENS = [
  ['Códigos que combinam entre si', 'Ao cadastrar o serviço, o Drux mostra a NBS e a classificação de IBS/CBS ligadas a ele. As tabelas oficiais são conferidas todo dia, e você recebe um aviso se algo mudar.'],
  ['ISS da cidade certa', 'O sistema identifica onde o imposto é devido e consulta a alíquota da cidade. Se a sua empresa é do Simples e o ISS é retido, ele avisa que a conta é outra.'],
  ['Portal fora do ar não vira nota duplicada', 'A nota fica guardada e o Drux tenta de novo. Antes de cada tentativa, ele confere se ela já foi autorizada.'],
  ['Recusa explicada, correção guiada', 'Se o portal recusar, você lê o motivo em português simples. Para corrigir uma nota já emitida, o Drux faz a substituição e mostra o que a regra permite mudar.'],
  ['Mais de um CNPJ na mesma conta', 'Troque de empresa pelo nome no alto da tela. Certificado, clientes, serviços e notas ficam separados em cada uma.'],
]

const PASSOS = [
  { Icone: Building2, titulo: 'Cadastre a empresa', texto: 'Digite o CNPJ para preencher os dados e envie o certificado A1. Ele fica guardado com criptografia.' },
  { Icone: NotebookText, titulo: 'Salve clientes e serviços', texto: 'Os dados e códigos ficam prontos para as próximas notas. Confirme os códigos com seu contador.' },
  { Icone: FileCheck2, titulo: 'Confira e emita', texto: 'Escolha cliente, serviço e valor. Depois de autorizada, a nota pode ir por e-mail ao cliente, em PDF e XML.' },
]

const INCLUIDO = [
  'Emissão, cancelamento e substituição de NFS-e', 'PDF e XML de cada nota', 'Envio automático da nota por e-mail',
  'Sugestão de códigos e conferência diária das tabelas', 'Retenções federais e ISS retido',
  'Exportação de XML e PDF para o contador', 'Verificação em duas etapas, se você quiser ligar',
]

const DUVIDAS = [
  ['O Drux é do governo?', 'Não. É um serviço privado da NBN Certificadora Digital, integrado ao Portal Nacional da NFS-e. O governo também oferece um emissor gratuito no próprio portal.'],
  ['Preciso de certificado digital?', 'Sim, do tipo A1, em arquivo, com o CNPJ da empresa. Pode ser de qualquer certificadora da ICP-Brasil. Você não precisa comprar da NBN para usar o Drux.'],
  ['Serve para empresa do Simples Nacional?', 'Sim. Desde 1º de novembro de 2026, microempresas e empresas de pequeno porte do Simples que prestam serviço devem usar a NFS-e de padrão nacional, pelo site do governo ou por um sistema integrado.'],
  ['O Drux substitui meu contador?', 'Não. Códigos, alíquotas e avisos são sugestões. Um contador habilitado deve confirmar o que se aplica à sua empresa.'],
  ['E se eu quiser sair?', 'Você pode encerrar a conta quando quiser. Antes, exporte o XML e o PDF das suas notas.'],
]

const largura = 'mx-auto w-full max-w-6xl px-6'
const titulo = 'text-3xl font-bold leading-tight tracking-tight text-balance text-slate-900 md:text-4xl'
const botao = 'inline-flex min-h-12 items-center rounded-xl px-6 font-bold transition'
const verde = `${botao} bg-emerald-400 text-emerald-950 hover:bg-emerald-300`

export default function Apresentacao() {
  useEffect(() => {
    document.title = 'Drux · Nota de serviço certa, sem retrabalho'
    return () => { document.title = 'Drux · Emissor de NFS-e' }
  }, [])
  return (
    <div className="bg-white text-[1.05rem] leading-relaxed">
      <header className="bg-tinta pb-16 text-white md:pb-24">
        <div className={largura}>
          <nav className="flex items-center gap-7 py-5 text-slate-300">
            <div className="mr-auto"><Logo claro /></div>
            <a className="hidden hover:text-white md:block" href="#como">Como funciona</a>
            <a className="hidden hover:text-white md:block" href="#preco">Preço</a>
            <a className="hidden hover:text-white md:block" href="#duvidas">Dúvidas</a>
            <Link className="flex min-h-11 items-center font-semibold text-white hover:text-emerald-300" to="/entrar">Entrar</Link>
          </nav>
          <div className="grid items-center gap-10 pt-8 md:grid-cols-2 md:gap-14 md:pt-14">
            <div>
              <h1 className="text-4xl font-bold leading-[1.1] tracking-tight text-balance md:text-5xl lg:text-[3.5rem]">Nota de serviço certa, sem retrabalho</h1>
              <p className="mb-8 mt-6 text-lg text-slate-300">O Drux emite sua NFS-e pelo Portal Nacional e cruza os códigos fiscais com as tabelas oficiais antes do envio.</p>
              <a className={verde} href="#preco">Quero participar do piloto</a>
              <p className="mt-4 text-sm text-slate-400">Para empresas de serviço com certificado digital A1.</p>
            </div>
            <div>
              <div role="img" aria-label="Exemplo de conferência de uma nota no Drux" className="overflow-hidden rounded-3xl bg-white text-slate-900">
                <div className="flex items-center justify-between gap-3 border-b border-slate-200 px-6 py-5 font-semibold">Conferência da nota<span className="text-sm font-medium text-slate-600">Antes de enviar</span></div>
                <div className="px-6">
                  {CONFERENCIA.map((c) => (
                    <div key={c.rotulo} className="flex items-center justify-between gap-3 border-b border-slate-100 py-3">
                      <div className="min-w-0"><div className="text-sm text-slate-600">{c.rotulo}</div><div className="text-base font-semibold leading-snug">{c.valor}</div></div>
                      <span className={`shrink-0 rounded-full px-3 py-1 text-sm font-semibold ${c.sugerido ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-700'}`}>{c.situacao}</span>
                    </div>
                  ))}
                </div>
                <div className="flex items-center justify-between gap-3 px-6 py-5 text-xl font-bold">R$ 1.500,00<span className="rounded-xl bg-emerald-700 px-5 py-2.5 text-base text-white">Emitir nota</span></div>
              </div>
              <p className="mt-3 text-sm text-slate-400">Exemplo ilustrativo. Um contador habilitado deve confirmar os códigos.</p>
            </div>
          </div>
        </div>
      </header>

      <main>
        <section className={`${largura} py-16 md:py-24`}>
          <h2 className={titulo}>Menos dúvida em cada nota</h2>
          <p className="mb-10 mt-4 max-w-2xl text-lg text-slate-600">Preencher é a parte fácil. O trabalho está em acertar os códigos, entender uma recusa e corrigir sem criar outro problema.</p>
          {VANTAGENS.map(([t, texto]) => (
            <div key={t} className="grid gap-x-12 gap-y-3 border-t border-slate-200 py-7 md:grid-cols-[4fr_7fr]">
              <h3 className="text-xl font-semibold leading-snug text-slate-900">{t}</h3><p className="text-slate-600">{texto}</p>
            </div>
          ))}
        </section>

        <section id="como" className="scroll-mt-6 bg-emerald-50 py-16 md:py-24">
          <div className={largura}>
            <h2 className={titulo}>Da primeira configuração à nota emitida</h2>
            <ol className="mt-10 grid gap-9 md:grid-cols-3">
              {PASSOS.map(({ Icone, titulo: t, texto }) => (
                <li key={t}><Icone className="mb-4 h-10 w-10 text-emerald-700" strokeWidth={1.6} aria-hidden /><h3 className="text-lg font-semibold text-slate-900">{t}</h3><p className="mt-2 text-slate-600">{texto}</p></li>
              ))}
            </ol>
          </div>
        </section>

        <section id="preco" className={`${largura} grid scroll-mt-6 items-center gap-10 py-16 md:grid-cols-[1fr_1.15fr] md:gap-16 md:py-24`}>
          <div>
            <h2 className={titulo}>Grátis durante o piloto</h2>
            <p className="numeros mt-6 text-6xl font-bold tracking-tighter text-slate-900">R$ 29,90</p>
            <p className="mt-2 text-lg font-medium text-slate-600">depois do piloto, por mês e por CNPJ</p>
            <p className="mb-7 mt-4 text-lg text-slate-600">Sem fidelidade. Nada será cobrado sem o seu aceite.</p>
            <a className={verde} href={CONVITE}>Pedir meu convite</a>
            <p className="mt-4 text-base text-slate-600">Ou escreva para {CONTATO}.<br />Não envie certificado nem senha por e-mail.</p>
          </div>
          <ul>
            {INCLUIDO.map((t) => <li key={t} className="flex gap-3 border-b border-slate-200 py-3.5"><Check className="mt-1 h-5 w-5 shrink-0 text-emerald-700" strokeWidth={3} aria-hidden />{t}</li>)}
          </ul>
        </section>

        <section id="duvidas" className="scroll-mt-6 bg-emerald-50 py-16 md:py-24">
          <div className={`${largura} grid gap-6 md:grid-cols-[4fr_7fr] md:gap-12`}>
            <h2 className={titulo}>Dúvidas comuns</h2>
            <div>
              {DUVIDAS.map(([p, r], i) => (
                <details key={p} open={i === 0} className="border-b border-emerald-200"><summary className="cursor-pointer py-5 text-lg font-semibold text-slate-900">{p}</summary><p className="pb-6 text-slate-600">{r}</p></details>
              ))}
            </div>
          </div>
        </section>

        <section className="bg-emerald-700 py-16 text-white">
          <div className={`${largura} flex flex-wrap items-center justify-between gap-8`}>
            <div><h2 className="text-3xl font-bold tracking-tight md:text-4xl">Participe do piloto</h2><p className="mt-3 text-lg">As vagas são poucas, para acompanharmos cada empresa de perto.</p></div>
            <a className={`${botao} bg-white text-emerald-800 hover:bg-emerald-50`} href="#preco">Pedir meu convite</a>
          </div>
        </section>
      </main>

      <footer className="bg-tinta py-11 text-sm text-slate-400">
        <div className={`${largura} space-y-3`}>
          <p>{EMPRESA} · CNPJ {CNPJ} · {ENDERECO}</p>
          <p>O Drux não pertence à Receita Federal, às prefeituras nem ao Portal Nacional da NFS-e.</p>
          <p><Link className="text-white underline" to="/termos">Termos de Uso</Link> · <Link className="text-white underline" to="/privacidade">Política de Privacidade</Link> · {CONTATO}</p>
        </div>
      </footer>
    </div>
  )
}
