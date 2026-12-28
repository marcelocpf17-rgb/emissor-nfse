# Drux · Emissor de NFS-e Nacional

App web que emite Nota Fiscal de Serviço eletrônica direto na API da Sefin
Nacional (Emissor Nacional), sem prefeitura nem intermediário. Público inicial:
MEI e empresas do Simples Nacional.

## O que já faz (MVP, versão 0.1)

- Conta com e-mail e senha; cadastro da empresa (preenche pelo CNPJ).
- Certificado A1: envio do .pfx com autorização expressa, guarda criptografada,
  conferência do CNPJ e da validade, alerta de vencimento, teste de conexão.
- Clientes (no Brasil ou no exterior), com endereço pelo CEP e dados pelo CNPJ.
- Serviços com os códigos fiscais (código nacional, NBS, ISS, retenção, IBS/CBS). O botão Clonar abre um cadastro novo com os
  dados de outro, para mudar só o nome e a descrição.
- Emissão em três passos com revisão antes do envio e erros em português simples.
- Reenvio seguro: se o portal falha (E999, timeout), o app confere se a nota já
  existe antes de reenviar, então nunca sai nota duplicada.
- DANFSe em PDF no modelo do portal (NT 008 v1.03.01, "DANFSe v2.1"), com o arquivo nomeado
  pela chave de acesso, e XML; cancelamento; substituição (corrigir nota);
  "emitir igual"; lista com filtros; painel do mês/ano e limite do MEI;
  exportação ZIP (XML + PDF) para o contador.
- Notas de teste e de produção separadas: lista, painel e exportação mostram só as do ambiente
  em uso, e uma nota só pode ser cancelada ou substituída no ambiente em que foi emitida.
- Leiaute versionado (`backend/app/motor/dps.py`, `LEIAUTES`): uma versão nova
  da Sefin entra como uma nova função, e a troca é feita na configuração.

Regras aprendidas na prova de conceito e já embutidas: no DF a inscrição
municipal não vai na nota (E0120); MEI e Simples sem retenção não enviam
alíquota de ISS (E0625); finNFSe/indDest na raiz e cNBS antes da descrição
(leiaute 1.02, NT 009); chave de acesso e CNPJ tratados como texto.

## Estrutura

```
backend/   servidor em Python (FastAPI)
  app/motor/      tudo que fala com a Sefin (DPS, assinatura, envio, DANFSe)
  app/emissao.py  regras de emissão, cancelamento e substituição
  app/api/        rotas usadas pelas telas
  tests/          testes automáticos (Sefin simulada)
frontend/  telas em React
```

## Rodar no computador (desenvolvimento)

Requer Python 3.11+ e Node.js 20+.

```bash
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip
cp .env.exemplo .env      # preencha NFSE_CHAVE_COFRE com: python -m app.gerar_chave
python -m pytest          # testes
python -m uvicorn app.main:app --reload

cd ../frontend
npm install
npm run dev               # abre em http://localhost:5173
```

Modo demonstração (sem certificado real nem portal): `NFSE_SIMULAR_SEFIN=true`
no `.env` e um certificado fictício gerado com `python -m app.demo SEU_CNPJ`
(senha `senha-teste`).

## Planos e módulos

Regras em `backend/app/planos.py`; nas telas, `frontend/src/modulos.tsx` escolhe o que mostrar, e o servidor é que barra.

- Planos: `notas` (emissão, clientes e serviços), `financeiro` (vendas, despesas, banco e margem) e `completo`. Empresa de
  antes dos planos (coluna vazia) fica no completo; quem se cadastra agora entra em `NFSE_PLANO_INICIAL` (padrão: `notas`).
- Módulo contratado depois vale a partir da contratação (`financeiro_desde`, `notas_desde`): notas antigas não viram vendas
  nem aviso, mas podem ser trazidas uma a uma; serviço prestado antes do módulo de notas não é cobrado como nota devida.
- Só o Financeiro: não emite nem cobra a nota, mas lembra em Vendas que ela continua obrigatória. O serviço pode ficar sem
  código fiscal; ao contratar Notas, ele aparece como pendência e a emissão espera o código.
- Tirar um módulo esconde e não apaga. Notas já emitidas continuam podendo ser vistas, canceladas e substituídas.
- Quem muda os planos é o dono de uma empresa de `NFSE_ADMIN_CNPJS`, na tela Planos dos clientes. Ainda não há cobrança.

## Várias empresas e contador

Troca de empresa em `frontend/src/empresas.tsx`; regras do contador em `backend/app/contador.py`, telas em
`frontend/src/contador.tsx` e `paginas/Convite.tsx`.

- A pessoa troca de empresa pelo nome no alto da tela. A empresa ativa fica no servidor, então cada aba manda com qual foi
  aberta (`X-Empresa`) e o servidor recusa (412) se ela mudou em outra aba, para nada ser gravado na empresa errada.
- A empresa convida o contador por e-mail (link de 7 dias, só para a conta com aquele e-mail). Ele informa o CRC, que o
  Drux não confere no conselho, e recebe o perfil `contador`: consulta tudo da empresa, sem mudar nada.
- Em cada serviço, o contador confirma os códigos ou pede correção com um recado. Cada resposta é uma linha nova em
  `conferencias`, com nome, CRC, data e os códigos vistos. Se a descrição, um código, o regime da empresa ou a tabela
  oficial mudar, o serviço volta para "conferir de novo". Código que o portal recusaria não pode ser confirmado.
- A conferência não bloqueia a emissão nem muda a responsabilidade da empresa pela nota.

## Vendas e financeiro

Regras em `backend/app/financeiro.py`; telas Vendas e Financeiro.

- A venda guarda recebimento e prestação do serviço em separado. A nota é devida quando o serviço é prestado, mesmo sem
  pagamento (DF: Decreto 25.508/2005, art. 75, § 1º; Decreto 43.982/2022, art. 3º). O Drux avisa e não espera o boleto.
- A nota emitida pela venda usa os mesmos cliente, serviço, valor e data do serviço, e cada venda só tem uma nota valendo
  por ambiente. A substituta continua ligada à venda.
- Despesas e outras receitas ficam em lançamentos, com repetição mensal. O resumo é de caixa (o que entrou e saiu).
- Excluir uma venda só é possível sem nota (em produção, nem cancelada), sem boleto pago ou em aberto e sem ligação com o
  extrato. A linha fica no banco de dados com `excluida_em`, para o número não ser reaproveitado; as telas não a mostram.
- A lista do Financeiro (`movimentacao`) junta vendas, outras receitas e despesas com o mesmo critério do resumo, para a
  soma bater com os totais. Cada venda mostra a nota que vale; o extrato também.
- Totais de Vendas (`totais_das_vendas`): cada aba soma tudo o que se encaixa nela e na busca, sem as canceladas, mesmo
  além das 500 linhas da lista. Em Recebidas vale o que entrou; nas outras, o valor da venda. "Nota ainda não emitida" tem
  também um relatório em PDF (`backend/app/relatorio.py`).
- É controle gerencial: não substitui a contabilidade, e o único imposto que aparece é a estimativa da margem.
- Margem (`backend/app/margem.py`): o serviço e a venda têm `custo`. A venda nova copia o do serviço e depois guarda o seu,
  que pode mudar mesmo com nota, porque não é dado fiscal. Valor mínimo = custo ÷ (1 − imposto − margem), ou
  (custo + margem em R$) ÷ (1 − imposto), arredondado para cima. Vender abaixo gera aviso, sem bloquear. O custo não é
  despesa: as recargas de crédito já entram como despesa quando pagas.
- Importação de pedidos (`backend/app/pedidos.py`, tela Vendas > Importar pedidos): lê o relatório em Excel do sistema de
  gestão de pedidos e mostra tudo para conferência antes de gravar. O arquivo não é guardado. Recargas e cancelados ficam de
  fora, e o número do pedido impede repetição. Do relatório valem cliente, CPF/CNPJ, produto, custo unitário e data do
  pedido (a data da venda). As vendas entram a receber e sem data do serviço, que a pessoa informa antes da nota. O produto
  lembra o serviço e o último preço; o que não existe em Serviços pode ser cadastrado na hora com a classificação tributária
  de outro serviço da empresa.

## Banco Inter (boletos e extrato)

Chamadas em `backend/app/motor/inter.py`, regras em `backend/app/banco.py`, telas em `frontend/src/banco.tsx`.

- As chaves entram por Minha empresa e ficam cifradas no cofre. O token só é pedido com `extrato.read`,
  `boleto-cobranca.read` e `boleto-cobranca.write`: não há código para pagar, transferir ou fazer Pix.
- O aviso de pagamento do banco (`NFSE_URL_PUBLICA` + endereço secreto) não é assinado, então só faz o Drux perguntar
  ao banco; a baixa usa a resposta do banco. Há também uma conferência a cada 30 minutos com o servidor ligado.
- Com o recebimento confirmado pelo banco, cliente, valor e vencimento da venda ficam travados: pelo extrato, até
  desvincular; pelo boleto pago, até passar o recebimento. Lançamentos ligados ao extrato travam valor e data de pagamento.
- Venda errada já recebida pelo banco: `passar_recebimento` leva o boleto pago e a linha do extrato para a venda corrigida
  (nova ou já lançada) e cancela a errada, sem mexer no banco. Só sem nota valendo, e a nota nova não sai sozinha. O Drux
  não cancela nota junto: no DF, o cancelamento só cabe com serviço não prestado ou nota em duplicidade, e o serviço
  prestado pede substituição (Portaria 317/2024, arts. 2º, 3º e 6º), que no Simples não muda cliente, valor nem competência (E0063).
- O boleto é gravado antes do envio. Se a resposta se perder, fica "Confirmando com o banco" e é procurado pelo
  "seu número", sem emitir outro. Com boleto em aberto, a venda não muda de valor nem recebe baixa à mão.
- O extrato não soma no resumo: cada linha confirma uma venda ou um lançamento, para o dinheiro não contar em dobro.
  Uma regra (`RegraExtrato`) lança sozinha as linhas que são sempre a mesma coisa.
- A API do Inter não mostra os itens da fatura do cartão de crédito, só o pagamento dela no extrato.
- Nota automática (`backend/app/nota_automatica.py`): no dia do recebimento confirmado pelo banco ou no dia da venda,
  sempre com o serviço prestado. Pagamento antecipado não gera nota (DF: Decreto 43.982/2022, art. 3º; Solução de Consulta
  COTRI 25/2022). Nasce desligada, vale só no ambiente em que foi ligada e não é retroativa. Valor pago diferente ou informação fiscal faltando esperam a pessoa.
- O modo de demonstração (`NFSE_SIMULAR_SEFIN`) usa um banco simulado (`motor/inter_simulado.py`).

## Códigos fiscais do serviço

`backend/app/codigos_fiscais.py` cruza o código de tributação nacional com NBS, cClassTrib e cIndOp; telas em
`frontend/src/codigos.tsx`.

- Fontes: Anexo VIII (correlação) e Anexo B (listas) do Portal Nacional, e a base da calculadora da Receita no GitHub
  (cClassTrib aceitos em NFS-e e segunda opinião). Onde as fontes divergem, o Drux mostra a opção e não preenche.
- Com uma só opção, o campo é preenchido; o que a pessoa escolheu nunca é trocado. Códigos fora da tabela são aceitos,
  com aviso, porque a correlação só orienta. Tratamentos especiais (CST 2xx e 5xx) avisam que há condições na lei.
- Conferência diária no laço do servidor. O site dorme sem uso, então `.github/workflows/codigos-fiscais.yml` o acorda às
  6h17 e falha (e-mail do GitHub) se a conferência do dia não acontecer. Se a fonte mudar de formato ou vier
  incompleta, a tabela em uso continua valendo.
- Lista nova entra sozinha nas opções, mas não altera serviço cadastrado: os afetados aparecem em Serviços e no Início
  até a pessoa conferir e salvar.
- A tabela do cIndOp (`motor/cindop.json`, Anexo VII) ainda é atualizada à mão.
- CNAE: não achamos correspondência nacional oficial com a LC 116, e ele não vai na nota. Fica para depois, só como busca.

## Alíquota do ISS pela cidade

`backend/app/parametros_municipais.py` descobre a cidade onde o ISS é devido (LC 116 e Anexo I) e consulta a
alíquota e o convênio na API de Parâmetros Municipais do ADN, com o certificado da empresa. Sem resposta, usa a
tabela oficial guardada em `backend/app/motor/aliquotas_iss.json.gz` (publicada em 03/09/2026; não traz Brasília,
São Paulo, Rio de Janeiro e Belo Horizonte, entre outras). Para atualizar a tabela: baixe o ZIP em
https://www.gov.br/nfse/pt-br/biblioteca/aliquotas e rode `python ferramentas/gerar_aliquotas.py ARQUIVO.txt`.

- A alíquota só vai na nota quando o portal exige (regras E0600 a E0640, em `motor/dps.py`).
- Empresa do Simples com ISS retido não usa a alíquota da cidade, e sim a efetiva do Simples no mês anterior
  (LC 123/2006, art. 21, § 4º): o Drux avisa, não preenche e só aceita a digitada na própria nota.
- Lucro presumido e real (e ME/EPP que apura o ISS por fora): o campo aparece preenchido com a alíquota fixa do
  serviço na cidade. A do cadastro só vale quando o ISS é devido na cidade da empresa.

## Ideias registradas para o futuro

- **Alíquota efetiva do Simples Nacional** calculada a partir de uma declaração
  do Simples (por exemplo, o extrato do PGDAS-D enviado pelo usuário), para
  preencher sozinho o percentual da nota.
- ~~Nova tentativa automática de envio~~: feito. Notas "aguardando portal" são reenviadas
  sozinhas (5, 10, 20, 30, 60 e depois a cada 120 min, por até 48 h), sempre conferindo
  antes se a DPS já virou nota e com o mesmo XML, sem risco de duplicidade.
- **Teste real com outros regimes**: Lucro Presumido, Lucro Real, MEI e benefício municipal já
  são conferidos no XSD oficial (sem certificado), mas o portal confere o regime real do CNPJ.
  Falta emitir no ambiente de testes com o certificado de uma empresa de cada perfil.
- **Busca automática do regime tributário** pelo CNPJ.
- **IBS/CBS**: as datas de obrigatoriedade ficam em `backend/app/motor/ibscbs.py` (hoje: ME/EPP do
  Simples em 01/03/2027). O que falta em cada nota
  (e o que bloqueia ou só alerta) fica em `backend/app/pendencias.py`. Rever se o Plenário do STF ou um novo Ato Conjunto mudar o calendário.
  Falta: campos novos do Simples (`regApIBSCBSSN`, `cAtvSN`) quando sair o XSD da Release 4 da NT 009,
  listas oficiais de CST/cClassTrib (a de cIndOp já está no cadastro do serviço), os dados do imóvel (E0932) e o fim do PIS/COFINS previsto para 01/03/2027.
- **Trazer o histórico financeiro** (planilha de controle + extrato OFX): feito no PR 38 e retirado a pedido do Marcelo em
  27/12/2026, por exigir muito preenchimento. Se voltar, precisa pedir bem menos da pessoa.
- **Busca do serviço pelo CNAE**, só como sugestão (o cruzamento dos outros códigos já está feito).
- **Esconder o ambiente de testes dos clientes** quando a fase de testes acabar
  (fica só para a equipe), já que o cliente final emite em produção.
- **Administração do Drux** (pedido do Marcelo em 27/12/2026): uma área com login próprio, separado do login da NBN, para
  acompanhar os clientes, o plano de cada um e quem está adimplente ou inadimplente. O login da NBN fica só para emitir as
  notas e cuidar do financeiro dela. A situação de pagamento depende da cobrança da assinatura, que ainda não existe; a
  tela Planos dos clientes é o ponto de partida.
- **Excluir a conta e o certificado pela própria tela.** Hoje o pedido é feito pelo e-mail de contato dos Termos.
- **Aplicativo para Android e iOS.** As telas já se ajustam ao celular; o passo
  seguinte é empacotar como app instalável (PWA ou React Native).

## Por que o certificado digital é obrigatório

O login com CPF/CNPJ e senha vale só para o site do Emissor Nacional, usado por
uma pessoa. A API da Sefin Nacional, que este app usa, identifica a empresa pelo
certificado digital na própria conexão (mTLS) e exige a DPS assinada com ele.
Não existe usuário e senha de API. Automatizar o site com login e senha seria
frágil (o site muda e tem verificações contra robôs) e arriscado para o cliente.

## Segurança

- O .pfx e a senha nunca vão para o repositório nem para o chat; ficam
  cifrados no banco e só são abertos na hora de falar com o portal.
- Cada uso do certificado e cada login ficam registrados (Marco Civil, 6 meses).
- Verificação em duas etapas (menu Segurança): código do aplicativo autenticador (TOTP), com 10 códigos de reserva.
  Ligar ou desligar encerra as sessões abertas em outros aparelhos. É opcional para cada usuário.
- Limite de tentativas: 5 senhas erradas (por conta e IP) ou 5 códigos errados bloqueiam por 15 minutos. O IP vem do
  cabeçalho da hospedagem (`NFSE_CABECALHO_IP`); ao trocar de hospedagem, ajuste para o cabeçalho dela.
- Emissão em produção fica bloqueada até `NFSE_PERMITIR_PRODUCAO=true`, e mesmo assim só para os CNPJs listados em
  `NFSE_PRODUCAO_CNPJS` (separados por vírgula). Lista vazia = ninguém emite em produção.
- Cópia de segurança: uma por dia em `/data/copias` (guarda 7), conferida depois de feita. As cópias do disco inteiro são
  da Fly; o workflow "Cópia de segurança" ajusta por quantos dias ficam guardadas e testa a restauração num disco separado.

- Senha esquecida e confirmação do e-mail (`backend/app/contas.py`): link de uso único por e-mail (1 hora para a senha, 48 para
  confirmar), só com o resumo dele no banco e endereço montado com `NFSE_URL_PUBLICA`. A tela nunca diz se o e-mail tem
  conta. Trocar a senha encerra as sessões e não desliga as duas etapas. Sem e-mail confirmado, não é possível enviar o
  certificado nem conectar o banco (se o envio de e-mails estiver desligado, nada trava).
- Troca do e-mail de entrada (menu Segurança): pede a senha e, se ligadas, as duas etapas. Só vale depois do link aberto no
  endereço novo, e o antigo é avisado. O e-mail é só o login: empresa, permissões e notas são ligadas à conta, não a ele.
- Termos de Uso e Política de Privacidade: `frontend/src/paginas/Legal.tsx` (`/termos` e `/privacidade`). O aceite fica com versão
  e data. Mudou o texto: trocar a versão ali e em `contas.py`, e todos recebem o pedido de novo aceite. A Política cita os
  fornecedores, o país da hospedagem e os prazos de guarda: revisar sempre que algum deles mudar, e **antes** de mudar a
  hospedagem para fora do Brasil (LGPD, art. 33; Resolução CD/ANPD 19/2024).

## Próximos passos

Hospedagem (região São Paulo) com PostgreSQL e chave do cofre no KMS; envio do
DANFSe por e-mail ao cliente; validação no XSD oficial antes do envio; homologação em produção
restrita com o CNPJ de testes (tomador PF, exterior, ISS retido, IBS/CBS).

## Publicação (Fly.io, São Paulo)

O GitHub publica sozinho a cada alteração na branch `main`
(`.github/workflows/publicar.yml`): roda os testes, cria na primeira vez o app,
o disco de dados (região `gru`) e as chaves secretas, e sobe a nova versão.
Basta existir o segredo `FLY_API_TOKEN` nas configurações do repositório.
Nesta fase o banco é SQLite num disco da própria Fly; antes de abrir para
clientes, migrar para PostgreSQL gerenciado.

A Fly anunciou em 10/12/2026 o fechamento da região `gru`: bancos gerenciados começam a mudar em 15/01/2027 e os
demais serviços em 01/02/2027, para San José, nos Estados Unidos (https://fly.io/changelog/2027-region-consolidation.md).
