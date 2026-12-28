import { useEffect, useState } from 'react'
import { api, data, ErroApi, sessao } from '../api'
import { TrocarEmail } from './Conta'
import { Aviso, Botao, Campo, Cartao, Erros, Titulo } from '../ui'

type Estado = { ativa: boolean; desde: string | null; codigos_restantes: number }
type Passo = 'inicio' | 'senha' | 'qrcode' | 'novos-codigos' | 'desligar'

// Verificação em duas etapas: além da senha, um código do aplicativo autenticador do celular.
export default function Seguranca() {
  const [estado, setEstado] = useState<Estado | null>(null)
  const [passo, setPasso] = useState<Passo>('inicio')
  const [senha, setSenha] = useState('')
  const [codigo, setCodigo] = useState('')
  const [app, setApp] = useState<{ chave: string; qrcode: string } | null>(null)
  const [reserva, setReserva] = useState<string[]>([])
  const [erros, setErros] = useState<string[]>([])
  const [ok, setOk] = useState('')
  const [carregando, setCarregando] = useState(false)

  const carregar = () => api.get('/conta/segunda-etapa').then(setEstado)
    .catch((ex) => setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']))
  useEffect(() => { carregar() }, [])

  function ir(p: Passo) {
    setPasso(p); setSenha(''); setCodigo(''); setErros([]); setOk('')
  }

  async function executar(acao: () => Promise<void>) {
    setErros([]); setCarregando(true)
    try { await acao() }
    catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']); setCodigo('') }
    finally { setCarregando(false) }
  }

  const preparar = () => executar(async () => {
    setApp(await api.post('/conta/segunda-etapa/preparar', { senha })); ir('qrcode')
  })
  const ligar = () => executar(async () => {
    const r = await api.post('/conta/segunda-etapa/ligar', { codigo })
    sessao.salvar(r.token); setApp(null); setReserva(r.codigos); ir('inicio'); await carregar()
  })
  const novosCodigos = () => executar(async () => {
    const r = await api.post('/conta/segunda-etapa/codigos', { senha, codigo })
    setReserva(r.codigos); ir('inicio'); await carregar()
  })
  const desligar = () => executar(async () => {
    const r = await api.post('/conta/segunda-etapa/desligar', { senha, codigo })
    sessao.salvar(r.token); setReserva([]); ir('inicio'); setOk('Verificação em duas etapas desligada.'); await carregar()
  })

  const formulario = (enviar: () => void, botao: string, campos: React.ReactNode, tipo: 'primario' | 'perigo' = 'primario') => (
    <form className="max-w-sm space-y-4" onSubmit={(e) => { e.preventDefault(); enviar() }}>
      {campos}
      <Erros lista={erros} />
      <div className="flex gap-2">
        <Botao tipo={tipo} carregando={carregando}>{botao}</Botao>
        <Botao type="button" tipo="secundario" onClick={() => { setApp(null); ir('inicio') }}>Cancelar</Botao>
      </div>
    </form>
  )
  const campoSenha = <Campo rotulo="Sua senha do Drux" type="password" required autoComplete="current-password" value={senha} onChange={(e) => setSenha(e.target.value)} />
  const campoCodigo = (rotulo: string) => <Campo rotulo={rotulo} required autoComplete="one-time-code" value={codigo} onChange={(e) => setCodigo(e.target.value)} />

  return (
    <>
      <Titulo sub="Proteja o acesso à sua conta e às notas da empresa.">Segurança</Titulo>
      {reserva.length > 0 && <CodigosReserva codigos={reserva} fechar={() => setReserva([])} />}
      <TrocarEmail />
      <Cartao className="space-y-4">
        <div>
          <h2 className="font-semibold text-slate-900">Verificação em duas etapas</h2>
          <p className="mt-0.5 text-sm text-slate-500">
            Além da senha, o Drux pede um código que só aparece no seu celular. Assim, quem descobrir a sua senha não consegue entrar.
          </p>
        </div>
        {ok && <Aviso tipo="ok">{ok}</Aviso>}
        {passo === 'inicio' && <Erros lista={erros} />}

        {passo === 'inicio' && estado && !estado.ativa && (
          <>
            <Aviso tipo="atencao">Está desligada. Recomendamos ligar, porque a sua conta usa o certificado digital da empresa.</Aviso>
            <Botao onClick={() => ir('senha')}>Ligar verificação em duas etapas</Botao>
          </>
        )}
        {passo === 'inicio' && estado?.ativa && (
          <>
            <Aviso tipo="ok">Ligada{estado.desde ? ` desde ${data(estado.desde)}` : ''}. Códigos de reserva que você ainda pode usar: {estado.codigos_restantes}.</Aviso>
            {estado.codigos_restantes <= 2 && <Aviso tipo="atencao">Seus códigos de reserva estão acabando. Crie novos para não ficar sem acesso se perder o celular.</Aviso>}
            <div className="flex flex-wrap gap-2">
              <Botao tipo="secundario" onClick={() => ir('novos-codigos')}>Criar novos códigos de reserva</Botao>
              <Botao tipo="perigo" onClick={() => ir('desligar')}>Desligar</Botao>
            </div>
          </>
        )}
        {passo === 'senha' && formulario(preparar, 'Continuar', campoSenha)}
        {passo === 'qrcode' && app && (
          <div className="grid gap-6 md:grid-cols-[auto_1fr]">
            <img src={app.qrcode} alt="QR code para o aplicativo autenticador" className="h-52 w-52 rounded-xl border border-slate-200" />
            <div className="space-y-4">
              <ol className="list-decimal space-y-1.5 pl-5 text-sm text-slate-700">
                <li>Instale no celular um aplicativo autenticador, como o Google Authenticator ou o Microsoft Authenticator.</li>
                <li>No aplicativo, escolha adicionar uma conta e leia este QR code.</li>
                <li>Digite abaixo o código de 6 números que aparecer.</li>
              </ol>
              <details className="text-sm text-slate-600">
                <summary className="cursor-pointer">Não consigo ler o QR code</summary>
                <p className="mt-2">Digite esta chave no aplicativo: <b className="break-all font-mono">{app.chave}</b></p>
              </details>
              {formulario(ligar, 'Ligar', campoCodigo('Código do aplicativo'))}
            </div>
          </div>
        )}
        {passo === 'novos-codigos' && formulario(novosCodigos, 'Criar novos códigos', <>
          <p className="text-sm text-slate-600">Os códigos de reserva antigos deixam de valer.</p>
          {campoSenha}{campoCodigo('Código do aplicativo ou de reserva')}</>)}
        {passo === 'desligar' && formulario(desligar, 'Desligar', <>{campoSenha}{campoCodigo('Código do aplicativo ou de reserva')}</>, 'perigo')}
      </Cartao>
    </>
  )
}

function CodigosReserva({ codigos, fechar }: { codigos: string[]; fechar: () => void }) {
  const [guardei, setGuardei] = useState(false)
  function baixar() {
    const url = URL.createObjectURL(new Blob([`Códigos de reserva do Drux (cada um vale uma vez)\r\n\r\n${codigos.join('\r\n')}\r\n`], { type: 'text/plain' }))
    const a = document.createElement('a')
    a.href = url
    a.download = 'drux-codigos-de-reserva.txt'
    a.click()
    URL.revokeObjectURL(url)
  }
  return (
    <Cartao className="mb-6 space-y-4">
      <div>
        <h2 className="font-semibold text-slate-900">Guarde os seus códigos de reserva</h2>
        <p className="mt-0.5 text-sm text-slate-500">Se perder o celular, você entra com um destes códigos. Cada um vale uma vez, e eles não aparecem de novo.</p>
      </div>
      <ul className="grid gap-2 rounded-xl bg-slate-50 p-4 font-mono text-sm sm:grid-cols-2">
        {codigos.map((c) => <li key={c}>{c}</li>)}
      </ul>
      <label className="flex cursor-pointer items-center gap-2 text-sm">
        <input type="checkbox" checked={guardei} onChange={(e) => setGuardei(e.target.checked)} />
        Guardei os códigos em um lugar seguro
      </label>
      <div className="flex gap-2">
        <Botao onClick={baixar} tipo="secundario">Baixar códigos</Botao>
        <Botao onClick={fechar} disabled={!guardei}>Concluir</Botao>
      </div>
    </Cartao>
  )
}
