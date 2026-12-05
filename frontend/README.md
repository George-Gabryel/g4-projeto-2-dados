# ARGOS integrado

Aplicação de campo, laboratório e análise territorial. Usa os bancos, gráficos, tabelas e arquivos da main.

## Executar

Requer Node.js 22.13 ou superior. Na raiz do repositório:

```powershell
cd frontend
npm ci
npm start
```

Abra http://127.0.0.1:8090. Outra porta pode ser usada com `npm start -- 8092`.

## Login e perfis

A tela de acesso oferece contas de demonstração no servidor local. Gestão acessa todas as áreas. Laboratório registra e valida leituras. Agente de Campo registra coletas e acompanha suas próprias devolutivas. Diretoria consulta indicadores, mapas e relatórios.

A conta administrativa inicial é admin@argos.local. A senha é gerada e exibida no terminal na primeira execução. Para escolher a senha antes da criação do banco, copie .env.example para .env e defina ARGOS_ADMIN_PASSWORD com pelo menos 12 caracteres. A gestão cria contas em Configurações. Uma conta cadastrada pode alterar a própria senha.

As permissões são verificadas na API. Contas de demonstração são habilitadas com o servidor vinculado a loopback, ou em qualquer endereço com ARGOS_PUBLIC_DEMO=true, desde que ARGOS_ALLOW_DEMO seja diferente de false. Fora do loopback, as contas de demonstração não criam usuários.

## Publicar no Render

O arquivo [`render.yaml`](../render.yaml), na raiz, descreve o serviço. Para publicar:

1. Em [render.com](https://render.com), entre com o GitHub e escolha **New → Blueprint**.
2. Selecione o repositório e a branch. O Render lê o `render.yaml` e pede o valor de `ARGOS_ADMIN_PASSWORD` (mínimo de 12 caracteres).
3. Confirme. O link fica em `https://argos-xxxx.onrender.com`, e cada push na branch publica de novo.

O serviço usa o plano gratuito: dorme após cerca de 15 minutos sem acesso (a primeira visita depois leva uns 50 segundos) e o disco não é persistente. Usuários, coletas e leituras criados no site somem quando o serviço reinicia ou é publicado de novo. O histórico e os gráficos vêm do repositório e não se perdem. O assistente de dados fica desativado, porque exige Python e `OPENAI_API_KEY`.

## Assistente de dados

Em **Gestão** ou **Diretoria**, abra **Assistente de dados**. Pergunte, por exemplo, quantas
ovitrampas distintas há no histórico, como o IDV varia dentro e fora de 400 m ou quantas notificações
de dengue foram registradas em Recife. Cada resposta mostra as fontes efetivamente consultadas.
A conversa fica na aba do navegador até iniciar uma nova ou recarregar a página.

Na raiz do repositório, prepare o ambiente Python do servidor MCP:

```powershell
python -m venv .venv-assistente
.\.venv-assistente\Scripts\python.exe -m pip install -r requirements-assistente.txt
```

No Linux e macOS, use `.venv-assistente/bin/python`. Crie `frontend/.env` usando
`frontend/.env.example` e preencha `OPENAI_API_KEY` com uma chave válida. O modelo padrão é
`gpt-6-luna`, configurável com `ARGOS_OPENAI_MODEL`. Em `frontend/`, rode `npm ci` e
`npm start`. Use `ARGOS_MCP_PYTHON` se o Python estiver em outro ambiente.

O backend Node usa a API Responses da OpenAI em [`backend/assistant.mjs`](backend/assistant.mjs)
e chama o servidor FastMCP em Python via stdio. Em [`src/argos_mcp/`](../src/argos_mcp/),
`servidor.py` registra as ferramentas, `consultas.py` define as consultas e `banco.py`
abre as conexões de leitura.
O servidor expõe consultas agregadas de leitura com parâmetros definidos e envia somente
o resultado dessas consultas e a conversa à API. As ferramentas de OVT e EDL leem o banco
histórico do repositório. A ferramenta do Sinan usa o Neon se `ARGOS_MCP_NEON_URL` estiver
configurada, com uma conta de leitura das tabelas `arbo_*`. Quando essa fonte não retorna
dados, tenta o backup SQLite do pipeline e depois a cópia pública agregada versionada.

Para conectar um cliente MCP independente, configure o executável Python do ambiente como comando,
os argumentos `["-m", "src.argos_mcp"]` e a raiz do repositório como diretório de trabalho.
As ferramentas podem ser chamadas sem chave da OpenAI em um cliente MCP. Passe
`ARGOS_MCP_NEON_URL` no ambiente do cliente para usar o Neon.

## Banco e fontes

- runtime/operacional.db armazena usuários, sessões, cadastros, coletas, leituras, manutenção e auditoria. Esse diretório é ignorado pelo Git.
- ../argos-analise/dados/argos.db é aberto somente para leitura. O catálogo inicial de OVTs e locais de EDL é carregado dele.
- Os seis gráficos históricos da main estão distribuídos entre Visão geral (ciclos por distrito), Mapa territorial (distância por distrito), Relatórios (distância por ciclo e evolução por bairro), Priorização (ranking) e Análise por EDL (série das instalações). Cada gráfico histórico conserva seus próprios filtros e usa a base consolidada, com contagens estimadas por média. Os arquivos analíticos continuam disponíveis em Relatórios.
- As três figuras Python que repetem o tema dos gráficos interativos estão disponíveis pelo link **Baixar PNG do Recife** nos filtros de Visão geral, Mapa territorial e Priorização. As demais figuras complementam Relatórios (comparação por distrito), Análise por EDL (dentro e fora do raio) e Laboratório (leituras sem resultado).
- A opção Somente contagens observadas exclui as leituras estimadas nos indicadores da aplicação.
- Leituras novas só entram nos indicadores da Operação atual depois da validação do laboratório.
- A gestão pode importar em Configurações os registros da versão anterior que estejam no navegador. A importação é transacional e idempotente por identificador.

## Fluxo e análises

**Arboviroses (Gestão e Diretoria).** A fonte prioritária é o backup `saida/arboviroses.db` produzido pelo fluxo `python flows.py arboviroses` com Atlas e Neon configurados. Se o pipeline roda em outro ambiente, disponibilize o backup nesse caminho ou defina `ARGOS_SINAN_DB` no `frontend/.env`.

Quando o backup está ausente, ilegível ou sem registros válidos em Recife, o ARGOS usa `data/sinan-recife-2026.json`. Essa cópia contém apenas totais mensais da API de Dados Abertos do Ministério da Saúde, com data da extração e de última notificação por doença. Para gerar uma cópia nova, rode `npm run sinan:atualizar` em `frontend/`. O script busca as páginas completas e só troca o arquivo após obter as três séries. O botão **Atualizar dados** relê a fonte disponível no servidor.

O módulo `backend/arboviruses.mjs` lê o SQLite em modo somente leitura e envia agregados mensais ao navegador. A comparação usa o mês da notificação no município notificante Recife e o mês de instalação das estações no cadastro histórico de EDL. Locais sem data ficam fora da série mensal. Datas com precisão de mês entram na série.

O mapa coloca no mesmo fundo de ruas os locais históricos de EDL e as contagens mensais por unidade notificadora. A atualização resolve o código da unidade nas coordenadas públicas do [CNES](https://apidadosabertos.saude.gov.br/#/CNES) e salva apenas contagens e referências de estabelecimentos. Para o SQLite, a junção usa o código CNES ou o nome exato e único do estabelecimento. Registros sem unidade localizada ficam apenas no total municipal. Os pontos mostram onde a notificação foi registrada. A série pública de 2026 não traz a localização do contágio nem o bairro de residência.

A validação geográfica das unidades usa os [limites por RPA da Prefeitura do Recife](https://dados.recife.pe.gov.br/dataset/mapas-de-limites-e-divisoes-territoriais/resource/44682388-5a26-4190-9138-fd72a1048de1), sob licença ODbL. O arquivo `assets/recife-rpa-wgs84.geojson` foi reprojetado do SIRGAS 2000 / UTM 25S (EPSG:31985) para WGS84, com seis casas decimais. Coordenadas do CNES que caem fora desses limites ficam fora do mapa.

Cadastre uma OVT ou escolha uma do catálogo. O agente registra amostra, ciclo e data da coleta. O calendário prevê novas visitas a cada 15 dias. O laboratório registra a contagem, pode solicitar revisão, corrigir e validar. Zero ovos e amostra não examinada têm tratamentos distintos.

O mapa apresenta OVTs e locais de EDL, com raios de 300 e 400 metros. O contorno municipal oficial do IBGE fica disponível offline. A camada opcional de ruas OpenStreetMap exige internet. As posições estimadas são identificadas no detalhe do ponto.

Na Visão geral do agente, os filtros de distrito e bairro permitem consultar até seis ciclos históricos com pelo menos dez leituras examinadas por ciclo. A variação exige ciclos consecutivos e média anterior maior que zero. O agente acompanha somente as próprias devolutivas operacionais.

A análise por estação usa a data real de coleta, em 28 dias anteriores e 28 dias posteriores. O dia da instalação é excluído. A comparação exige dia exato de instalação. A fonte pode ser histórica ou operacional. As diferenças são descritivas.

A priorização oferece triagem por IDV e agenda de manutenção. O score com população e a decisão de novas intervenções dependem de validação metodológica. Datas e coordenadas incompletas ficam sinalizadas.

## Organização

```text
frontend/
  app.js                  login e navegação
  model.mjs               validação compartilhada entre interface e API
  server.mjs              inicialização do servidor
  backend/
    paths.mjs             caminhos e configuração
    schema.sql            esquema do banco operacional
    auth.mjs              senhas, sessões e permissões
    store.mjs             persistência e auditoria
    analytics.mjs         histórico, indicadores e geografia
    http.mjs              rotas e arquivos autorizados
  ui/
    api.mjs               cliente HTTP e formatação
    icons.mjs             ícones compartilhados
    forms.mjs             estrutura dos formulários
    operations.mjs        cadastros, coletas, laboratório e calendário
    panels.mjs            indicadores, barras e filtros
    map.mjs               mapa e camadas
    field-overview.mjs    histórico do bairro e resumo para visitas
    workspace.mjs         áreas analíticas e configurações
  tests/                  regras e integração da API
  runtime/                SQLite local, ignorado pelo Git
```

## Testes

Execute `npm test` na pasta frontend. Os testes usam bancos temporários e verificam autenticação, permissões, banco, fluxo campo/laboratório, persistência, mapa e conciliação com os totais da main.

O sistema integrado depende deste servidor para autenticação e gravação. O GitHub Pages pode hospedar os gráficos HTML independentes da análise.

Fonte do contorno municipal: https://servicodados.ibge.gov.br/api/v3/malhas/municipios/2611606?formato=application/vnd.geo+json&qualidade=minima . Código IBGE 2611606 (Recife). A geometria é usada como referência territorial, sem subdivisões de bairros inferidas.
