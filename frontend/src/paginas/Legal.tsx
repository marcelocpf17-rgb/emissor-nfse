// Termos de Uso e Política de Privacidade. São públicos: abrem com ou sem login.
// Mudou o texto: trocar VERSAO e VIGENCIA aqui e TERMOS_VERSAO em backend/app/contas.py, e todos verão o pedido de aceite.
import { useEffect } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Cartao, Logo } from '../ui'

export const VERSAO = '1.2'
const VIGENCIA = '28 de dezembro de 2026'
const EMPRESA = 'NBN Certificadora Digital Ltda'
const CNPJ = '36.565.605/0001-77'
const ENDERECO = 'SCS Quadra 7, Bloco A, nº 100, Sala 1323, Parte A, Asa Sul, Brasília/DF, CEP 70307-901'
export const CONTATO = 'suporte@drux.com.br'

function Pagina({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  useEffect(() => { document.title = `${titulo} · Drux`; return () => { document.title = 'Drux · Emissor de NFS-e' } }, [titulo])
  return (
    <div className="mx-auto max-w-3xl px-4 py-8 md:py-12">
      <div className="mb-8 flex items-center justify-between gap-4">
        <Logo />
        <Link to="/" className="inline-flex items-center gap-1.5 text-sm font-semibold text-emerald-700 hover:underline"><ArrowLeft className="h-4 w-4" /> Voltar ao Drux</Link>
      </div>
      <Cartao className="p-6 md:p-10">
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900 md:text-3xl">{titulo}</h1>
        <p className="mt-1 text-sm text-slate-500">Versão {VERSAO}, em vigor desde {VIGENCIA}</p>
        <div className="space-y-3 text-[0.95rem] leading-relaxed text-slate-700 [&_a]:font-medium [&_a]:text-emerald-700 [&_a]:underline [&_h2]:pt-6 [&_h2]:text-lg [&_h2]:font-semibold [&_h2]:text-slate-900 [&_li]:pl-1 [&_ul]:list-disc [&_ul]:space-y-1.5 [&_ul]:pl-5">
          {children}
        </div>
      </Cartao>
    </div>
  )
}

const Email = () => <a href={`mailto:${CONTATO}`}>{CONTATO}</a>

export function Termos() {
  return (
    <Pagina titulo="Termos de Uso">
      <p className="pt-4">Estes termos valem entre você e a {EMPRESA}, CNPJ {CNPJ}, com sede em {ENDERECO}, responsável pelo Drux (drux.com.br). Ao criar a conta, você declara que leu e aceita estes termos.</p>

      <h2>1. O que o Drux faz</h2>
      <p>O Drux é um sistema na internet para emitir notas fiscais de serviço eletrônicas (NFS-e) pelo Emissor Nacional e, conforme o plano, controlar vendas, despesas, boletos e extrato.</p>
      <p>O Drux é um serviço privado. Ele não pertence à Receita Federal, às prefeituras nem ao Portal Nacional da NFS-e, e não os representa.</p>

      <h2>2. Quem pode usar</h2>
      <ul>
        <li>Você precisa ter pelo menos 18 anos e poder agir em nome da empresa que cadastrar.</li>
        <li>Os dados informados devem ser verdadeiros e estar atualizados.</li>
        <li>A conta é pessoal. Guarde a sua senha, não a compartilhe e avise pelo <Email /> se suspeitar de uso indevido. Recomendamos ligar a verificação em duas etapas, no menu Segurança.</li>
      </ul>

      <h2>3. Certificado digital e banco</h2>
      <p>Para emitir notas, você envia o certificado digital A1 da empresa e autoriza o Drux a usá-lo somente para emitir, consultar, cancelar e substituir notas dela, quando você pedir ou quando ligar a emissão automática. O certificado e a senha dele ficam guardados com criptografia.</p>
      <p>A conexão com o banco é opcional. Ela serve para ler o extrato e emitir ou cancelar boletos. O Drux não faz pagamentos, transferências nem Pix.</p>
      <p>Você pode pedir a exclusão do certificado a qualquer momento pelo <Email />.</p>

      <h2>4. As suas responsabilidades</h2>
      <ul>
        <li>Conferir cada nota antes de emitir: cliente, serviço, valor, datas, códigos e impostos.</li>
        <li>Emitir as notas nos prazos da lei, pagar os tributos e guardar os documentos fiscais.</li>
        <li>Usar o Drux só para operações verdadeiras. É proibido emitir nota de serviço que não existiu, usar certificado sem autorização ou tentar acessar dados de outras empresas.</li>
        <li>Ter autorização legal para cadastrar os dados dos seus clientes.</li>
      </ul>

      <h2>5. Sugestões fiscais não substituem o contador</h2>
      <p>Códigos, alíquotas, avisos e cálculos mostrados pelo Drux são sugestões baseadas em tabelas públicas. Um contador habilitado deve confirmá-los. O controle financeiro é gerencial e não substitui a contabilidade.</p>
      <p>Você pode convidar o seu contador para consultar a empresa e conferir os códigos dos serviços no Drux. A resposta dele fica registrada com nome, CRC informado por ele e data. O Drux não verifica o registro no conselho, e a conferência não muda a responsabilidade da empresa pelas notas que emite. Você pode tirar o acesso quando quiser, em Minha empresa.</p>

      <h2>6. Funcionamento e serviços de terceiros</h2>
      <p>A emissão depende do Portal Nacional da NFS-e, e outros recursos dependem de bancos e serviços de terceiros, que podem ficar fora do ar ou mudar as suas regras. Quando o portal falha, o Drux guarda a nota e tenta de novo, mas uma nota só vale depois de autorizada por ele. Se houver prazo a cumprir, confira a situação da nota e, se preciso, use o site oficial.</p>
      <p>Notas do ambiente de testes não têm valor fiscal.</p>

      <h2>7. Planos e pagamento</h2>
      <p>O seu plano define os módulos disponíveis. Preço, forma de pagamento e prazo serão informados antes de qualquer contratação paga, e nada será cobrado sem o seu aceite. Se um módulo sair do plano, os dados dele não são apagados, e as notas já emitidas continuam acessíveis enquanto a conta existir.</p>

      <h2>8. Encerramento</h2>
      <p>Você pode encerrar a conta quando quiser, pelo <Email />. Antes, exporte as suas notas (XML e PDF) em Minhas notas, porque a guarda dos documentos fiscais é da sua empresa.</p>
      <p>Podemos suspender a conta usada para fraude, em desacordo com estes termos ou por ordem de autoridade. Sempre que a lei e a segurança permitirem, avisaremos antes e daremos tempo para exportar os dados.</p>

      <h2>9. Limites da nossa responsabilidade</h2>
      <p>Respondemos pelos danos causados por falhas do Drux, na forma da lei. Não respondemos por informações erradas fornecidas por você, por decisões tributárias da empresa nem por falhas do portal, do banco ou da sua internet. Nada nestes termos retira direitos que a lei garante a você, inclusive os do Código de Defesa do Consumidor, quando ele se aplicar.</p>

      <h2>10. Dados pessoais</h2>
      <p>A <Link to="/privacidade">Política de Privacidade</Link> explica como tratamos dados pessoais. Sobre os dados dos seus clientes, a sua empresa decide o que cadastrar e por quê (é a controladora), e nós os tratamos em nome dela (somos operadores). Nesse papel, nós:</p>
      <ul>
        <li>usamos esses dados só para prestar o serviço e cumprir a lei;</li>
        <li>protegemos os dados e exigimos cuidado equivalente dos fornecedores que usamos, listados na Política;</li>
        <li>avisamos a sua empresa se houver incidente de segurança que possa causar risco ou dano relevante;</li>
        <li>ajudamos a sua empresa a atender os pedidos dos titulares;</li>
        <li>apagamos ou devolvemos os dados no fim do contrato, salvo os que a lei manda guardar.</li>
      </ul>

      <h2>11. Propriedade do sistema e dos dados</h2>
      <p>O programa e a marca Drux são nossos, e você recebe o direito de usá-los enquanto tiver a conta. Os dados e as notas da sua empresa são dela.</p>

      <h2>12. Mudanças nestes termos</h2>
      <p>Quando os termos mudarem, avisaremos dentro do Drux e pediremos um novo aceite. Se você não concordar, pode encerrar a conta e exportar as suas notas.</p>

      <h2>13. Lei e foro</h2>
      <p>Valem as leis do Brasil. O foro é o de Brasília/DF, sem prejuízo do direito do consumidor de usar o foro do seu domicílio.</p>

      <h2>14. Contato</h2>
      <p>Dúvidas, pedidos e relatos de erro no Drux: <Email />. Não envie o certificado digital nem senhas por e-mail.</p>
    </Pagina>
  )
}

export function Privacidade() {
  return (
    <Pagina titulo="Política de Privacidade">
      <p className="pt-4">Esta política explica quais dados pessoais o Drux usa, para quê e quais são os seus direitos pela Lei Geral de Proteção de Dados (LGPD, Lei nº 13.709/2018).</p>

      <h2>1. Quem é responsável</h2>
      <p>{EMPRESA}, CNPJ {CNPJ}, {ENDERECO}.</p>
      <p>Canal para assuntos de dados pessoais: <Email />.</p>
      <ul>
        <li><b>Dados da sua conta:</b> nós decidimos como são usados (somos controladores).</li>
        <li><b>Dados dos clientes que a sua empresa cadastra:</b> a sua empresa decide (é a controladora), e nós os tratamos em nome dela (somos operadores).</li>
      </ul>
      <p>Se você recebeu uma nota ou um boleto emitido pelo Drux, fale primeiro com a empresa que o emitiu.</p>

      <h2>2. Quais dados usamos e por quê</h2>
      <ul>
        <li><b>Conta:</b> nome, e-mail e senha (guardada de forma que nem nós conseguimos ler), para criar e proteger o seu acesso. Base legal: execução do contrato.</li>
        <li><b>Empresa:</b> CNPJ, razão social, regime tributário, telefone e e-mail, para emitir as notas. Base legal: execução do contrato e cumprimento de obrigação legal.</li>
        <li><b>Contador convidado:</b> e-mail informado pela empresa e, se ele aceitar o convite, nome, número do CRC e as conferências que fizer, para dar o acesso e registrar quem conferiu os códigos. Base legal: execução do contrato e legítimo interesse da empresa em registrar a conferência.</li>
        <li><b>Certificado digital A1 e senha dele:</b> guardados com criptografia, para assinar e enviar as notas. Base legal: execução do contrato, com a sua autorização na tela de envio.</li>
        <li><b>Clientes da sua empresa:</b> nome, CPF ou CNPJ, endereço, telefone, e-mail e serviços prestados, para emitir e enviar notas e boletos. A base legal é definida pela sua empresa; em geral, é o cumprimento de obrigação fiscal e a execução do contrato com o cliente.</li>
        <li><b>Financeiro, se contratado:</b> vendas, despesas, boletos, extrato e chaves da conexão com o banco. Base legal: execução do contrato.</li>
        <li><b>Registros de acesso:</b> data, hora, endereço IP e ações de segurança, como login e uso do certificado. Base legal: obrigação legal (Marco Civil da Internet, art. 15) e prevenção a fraudes.</li>
      </ul>
      <p>Não vendemos dados, não usamos dados para publicidade e não tomamos decisões automatizadas que avaliem o seu perfil.</p>

      <h2>3. Com quem compartilhamos</h2>
      <p>Só com quem é necessário para o serviço funcionar:</p>
      <ul>
        <li><b>Portal Nacional da NFS-e e administrações tributárias:</b> os dados da nota, por exigência da lei.</li>
        <li><b>Seu cliente:</b> a nota emitida, por e-mail, quando o envio estiver ligado.</li>
        <li><b>Seu contador:</b> as notas, os clientes, os serviços e, se contratado, o financeiro da empresa, só para consulta, se você o convidar.</li>
        <li><b>Banco Inter:</b> os dados do boleto e do pagador, se você conectar a sua conta.</li>
        <li><b>Fly.io:</b> hospedagem do sistema e das cópias de segurança.</li>
        <li><b>Brevo:</b> envio dos e-mails, com o endereço de quem recebe, o texto e os anexos.</li>
        <li><b>Zoho:</b> caixa do nosso e-mail de atendimento, com as mensagens que você nos envia e as nossas respostas.</li>
        <li><b>Anthropic (Claude):</b> assistente de inteligência artificial que lê as mensagens enviadas ao nosso e-mail de atendimento e prepara respostas. Uma pessoa revisa cada resposta antes do envio.</li>
        <li><b>BrasilAPI, CNPJá, CNPJ.ws e ViaCEP:</b> recebem só o CNPJ ou o CEP que você consulta para preencher um cadastro.</li>
        <li><b>Autoridades:</b> quando houver obrigação legal ou ordem válida.</li>
      </ul>

      <h2>4. Transferência para fora do Brasil</h2>
      <ul>
        <li><b>E-mails (Brevo):</b> são processados na União Europeia, enquanto usarmos esse serviço, só para entregar as mensagens. A Autoridade brasileira reconhece que a União Europeia protege os dados de forma adequada (Resolução CD/ANPD nº 32/2026).</li>
        <li><b>Atendimento (Zoho e Anthropic):</b> os fornecedores são estrangeiros, e as mensagens trocadas com o nosso e-mail de atendimento são tratadas em servidores fora do Brasil, inclusive nos Estados Unidos, só para respondermos a você.</li>
        <li><b>Hospedagem (Fly.io):</b> o fornecedor é estrangeiro, e o servidor do Drux fica hoje em São Paulo. Se ele mudar de país, atualizaremos esta política e avisaremos você antes da mudança, com o país, a finalidade e a garantia legal usada.</li>
      </ul>
      <p>Você pode pedir mais informações sobre essas transferências pelo canal acima.</p>

      <h2>5. Por quanto tempo guardamos</h2>
      <ul>
        <li><b>Conta, empresa e cadastros:</b> enquanto a conta existir.</li>
        <li><b>Notas e dados fiscais:</b> enquanto a conta existir e, depois, pelo prazo em que a lei exigir ou permitir a guarda, em geral 5 anos.</li>
        <li><b>Registros de acesso:</b> pelo menos 6 meses, como manda a lei, e por mais tempo quando necessários para segurança ou defesa em processo.</li>
        <li><b>Cópias de segurança:</b> dados apagados do sistema saem das cópias automáticas em até 30 dias, aproximadamente.</li>
      </ul>

      <h2>6. Como protegemos</h2>
      <p>Usamos conexão criptografada, criptografia do certificado e das chaves do banco, verificação em duas etapas opcional, limite de tentativas de acesso, separação dos dados de cada empresa e cópias de segurança diárias. Nenhum sistema é totalmente imune. Se houver incidente que possa causar risco ou dano relevante, avisaremos os afetados e a Agência Nacional de Proteção de Dados (ANPD), nos prazos da lei.</p>

      <h2>7. Os seus direitos</h2>
      <p>Você pode pedir, sem custo:</p>
      <ul>
        <li>a confirmação de que tratamos os seus dados e o acesso a eles;</li>
        <li>a correção de dados incompletos, errados ou desatualizados;</li>
        <li>o bloqueio ou a exclusão de dados desnecessários ou tratados em desacordo com a lei;</li>
        <li>a portabilidade dos dados;</li>
        <li>informações sobre com quem os compartilhamos;</li>
        <li>a retirada de um consentimento e a exclusão dos dados tratados com base nele;</li>
        <li>a oposição a um tratamento que não siga a lei.</li>
      </ul>
      <p>Escreva para <Email />. Responderemos em até 15 dias e poderemos pedir uma confirmação de que você é o titular. Alguns dados não podem ser apagados na hora, como os que a lei manda guardar, e nesse caso explicaremos o motivo. Você também pode reclamar à <a href="https://www.gov.br/anpd" target="_blank" rel="noreferrer">ANPD</a>.</p>

      <h2>8. Cookies</h2>
      <p>O Drux não usa cookies de publicidade nem de rastreamento. Ele guarda no seu navegador apenas a chave da sua sessão, para você continuar conectado. Ela é apagada quando você sai.</p>

      <h2>9. Crianças e adolescentes</h2>
      <p>O Drux é destinado a empresas e não deve ser usado por menores de 18 anos.</p>

      <h2>10. Mudanças nesta política</h2>
      <p>Quando houver mudança, avisaremos dentro do Drux e mostraremos aqui a versão e a data. Veja também os <Link to="/termos">Termos de Uso</Link>.</p>
    </Pagina>
  )
}
