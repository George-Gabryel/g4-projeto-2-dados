# g4-projeto-2-dados · ARGOS GeoVigilância

Projeto do Grupo 4 (Análise de Dados, CESAR School 2026.2) com a GEVACZ, a Vigilância Ambiental da Prefeitura do Recife.

A pergunta central do projeto é: **as Estações Disseminadoras de Larvicida (EDL) reduzem a quantidade de ovos de *Aedes aegypti* nas ovitrampas (OVT) instaladas num raio de 300 a 400 m?** Os termos usados no projeto estão em [`GLOSSARIO.md`](GLOSSARIO.md), e o planejamento CRISP-DM está em [`docs/planejamento-crispdm.md`](docs/planejamento-crispdm.md).

O repositório tem três partes independentes:

| Parte | Pasta | O que faz |
| --- | --- | --- |
| **Pipeline ETL** | `main.py`, `flows.py`, `src/` | Baixa as planilhas da GEVACZ de um bucket S3 e as notificações de arboviroses da API do Ministério da Saúde, limpa os dados e grava no Postgres do Neon (com backup em SQLite). Orquestrado pelo Prefect |
| **Análise** | `argos-analise/` | Lê o banco já limpo e gera as tabelas de análise, o modelo dimensional e os gráficos (PNG, HTML com filtros e R) |
| **Frontend** | `frontend/` | Protótipo web para cadastrar OVT e EDL, registrar coletas e contagens de ovos |

```
planilhas .xlsx (bucket S3 do Neon)
        │  src/extract.py      baixa e lê tudo como texto
        ▼
   DataFrames brutos
        │  src/transform.py    limpa colunas, datas, coordenadas, DS
        ▼
   DataFrames limpos
        │  src/load.py + src/sqlite_schema.py
        ▼
 Neon/Postgres (principal)  ──►  saida/*.db (SQLite, backup)
        │
        ▼
 argos-analise/gerar_tabelas.py  ──►  CSV · Excel · gráficos PNG/PDF · HTML com filtros
```

---

## 1. Pipeline ETL (`main.py` + `src/`)

### Como funciona

O pipeline tem duas partes, orquestradas pelo Prefect (ver [Orquestração](#orquestração-com-prefect)): as **planilhas** da GEVACZ e as **arboviroses** (seção [1.1](#11-arboviroses-zika-dengue-e-chikungunya)). As planilhas estão em `src/planilhas.py`, em três cargas que seguem o caminho **extrair → transformar → carregar**:

| Função | Planilha de origem | Banco gerado | Tabelas |
| --- | --- | --- | --- |
| `ovitrampas()` | `Dados_2026/Total Ovtrampas.xlsx` (aba `CICLO 1`) | `saida/total_ovt.db` | `ovt` |
| `edl_por_ds()` | `Dados_2026/TOTAL DE EDL POR DS.xlsx` (todas as abas) | `saida/edl_por_ds.db` | `edl_ds_i` … `edl_ds_viii`, `edl_total_por_ds`, `edl_total_por_bairro` |
| `georreferenciamento()` | `Dados_2026/Georreferenciamento OVT 2026 ATUALIZAÇÃO.xlsx` (todas as abas) | `saida/georreferenciamento_ovt.db` | `georef_ovt_ds_i` … `georef_ovt_ds_viii` |

Os caminhos `Dados_2026/...` são **chaves dentro do bucket S3**. Não são arquivos locais.

#### `src/extract.py`: extração
- Cria um cliente `boto3` para o Object Storage do Neon, uma única vez (`@cache`). As credenciais vêm do `.env`.
- `extrair(chave, aba, header)` baixa o arquivo para a memória e o lê com `pandas.read_excel`. **Todas as colunas são lidas como texto** (`dtype=str`), e valores como `-`, `N/A`, `#DIV/0!` e `#N/D` viram nulos. Com `aba=None`, a função devolve um dicionário `{nome_da_aba: DataFrame}`.

#### `src/transform.py`: limpeza
As planilhas são preenchidas à mão e têm muitas inconsistências. As funções auxiliares tratam cada uma delas:

| Função | O que resolve | Exemplo |
| --- | --- | --- |
| `normalizar_nome` | Nome de coluna em `snake_case`, sem acento | `'Agente / Matrícula'` → `'agente_matricula'` |
| `texto_limpo`, `juntar` | Espaços extras, células vazias, junção de células | `'  a   b '` → `'a b'` |
| `ds_romano` | Distrito sanitário em algarismos romanos, a partir do nome da aba | `'DS 1 - TOTAL'` → `'I'` |
| `coordenadas` | Latitude e longitude em qualquer formato: decimal, GMS (`8°7'34"S`), GMS sem símbolos, ponto perdido pelo Excel, colunas trocadas. Valores fora da caixa do Recife viram `None` | `('-8.0518288','-34.916')` → `(-8.0518288, -34.916)` |
| `para_data` | Datas ISO ou `dd/mm/aaaa` → `AAAA-MM-DD`. Descarta anos absurdos (ex.: 3036) | `'20/05/2026'` → `'2026-05-20'` |
| `data_instalacao` | Data de instalação escrita em texto livre | `'Instalada em 16/05/2026'` → `'2026-05-16'` |
| `area_m2` | Área em m² escrita como texto | `'3,7 MIL M²'` → `3700.0` |

Em seguida, cada planilha tem seu transformador:
- **`transformar`** (ovitrampas): remove colunas `Unnamed`, separa `agente / matrícula`, converte números e datas, remove linhas vazias e duplicadas.
- **`transformar_edl`** (uma aba por DS): a aba tem vários blocos (`EDL - PONTO ESTRATÉGICO…`, `EDL - OUTROS EQUIPAMENTOS`…), uma linha `TOTAL` e às vezes um bloco `RETIRADO`. A função localiza as colunas pelo texto do cabeçalho, porque cada aba tem um layout diferente. O resultado é uma tabela única com `categoria` e `situacao` (`ATIVA`/`RETIRADA`).
- **`transformar_resumo_edl`**: separa a aba de resumo em duas tabelas, uma com o total por DS e outra com o total por bairro.
- **`transformar_georef`**: padroniza o `id_ovt` (`'SAM 1001'` → `'SAM1001'`, no mesmo formato de `total_ovt.db`) e trata coordenadas e datas.

#### `src/sqlite_schema.py` e `src/load.py`: carga
- `sqlite_schema.py` contém o DDL de cada tabela, com chaves, `CHECK`, `UNIQUE` e índices.
- `carregar_neon_com_backup()` **recria a tabela a cada execução**, porque a planilha é a fonte da verdade. Assim, rodar o pipeline de novo substitui os dados em vez de duplicá-los. O `DROP` + `CREATE` + `INSERT` acontecem numa única transação: se algo falhar, a versão anterior da tabela é mantida.
- O **Neon (Postgres) é o destino principal** (`carregar_neon_com_backup()`): a tabela é recriada lá primeiro, numa transação, e uma falha interrompe a carga (a versão anterior no Neon é mantida). Depois, a mesma tabela é copiada para o SQLite em `saida/`, que serve só de backup; uma falha no backup gera apenas um aviso.
- `para_postgres()` converte o DDL (`AUTOINCREMENT` → `IDENTITY`, `REAL` → `DOUBLE PRECISION`). A inserção usa os tipos das colunas da tabela criada no Neon, e não os inferidos pelo pandas, para que colunas inteiramente vazias não sejam enviadas como texto.

O arquivo `dados/alteracoes_planilhas_2026-10-27.csv` registra as correções feitas à mão nas planilhas originais (célula, valor antigo, valor novo e motivo).

### 1.1 Arboviroses (zika, dengue e chikungunya)

Notificações do Sinan de 2026 em Recife, vindas da [API de Dados Abertos do Ministério da Saúde](https://apidadosabertos.saude.gov.br) (`/arboviroses/zikavirus`, `/dengue`, `/chikungunya`, com `nu_ano=2026`, `id_municip=261160` e `limit=100`).

```
APIs do Ministério da Saúde ──► MongoDB Atlas (bruto) ──► Neon/Postgres (transformado) + saida/arboviroses.db (backup)
          │ src/arboviroses.py              │ src/arbo_transform.py
          │ IBGE (UFs, municípios) e CNES (unidades) ──► coleções ref_* no Mongo
```

| Arquivo | O que faz |
| --- | --- |
| `src/mongo.py` | Conexão com o MongoDB Atlas (`colecao()`, `testar_conexao()`) |
| `src/arboviroses.py` | **Extração.** Cada doença vira uma coleção no Mongo. Na primeira execução busca as páginas 1 a 5; depois, as 5 seguintes, a partir do controle em `controle_extracao`. O `_id` é um hash do registro, então repetir uma página não duplica nada. Também guarda as referências do IBGE (`ref_ibge_ufs`, `ref_ibge_municipios`) e do CNES (`ref_cnes_unidades`, só as unidades ainda não consultadas) |
| `src/arbo_transform.py` | **Transformação e carga.** Uma tabela por API (`arbo_zika`, `arbo_dengue`, `arbo_chikungunya`). Decodifica os campos conforme os dicionários em `dados/dic_dados_*.pdf` (código + descrição), troca o `id_agravo` pela descrição da CID-10 (`dados/CID10CSV/`) e os códigos de localização pelos nomes. Notificação e residência mostram só Pernambuco/Recife (o resto vira "Outra UF"/"Outro Município"); o local de infecção mostra o nome real. Grava no Neon e copia para o SQLite |

As colunas de cada tabela estão em `ARBO_COLUNAS` (`src/sqlite_schema.py`). Dengue e chikungunya usam a mesma ficha do Sinan e têm as mesmas colunas.

### Orquestração com Prefect

`flows.py` define os flows:

| Flow | O que faz | Agendamento (`python flows.py agendar`) |
| --- | --- | --- |
| `pipeline-arboviroses` | Extrai as 3 APIs e o IBGE em paralelo, depois o CNES, depois transforma e carrega cada doença | todo dia às 06:00 (`CRON_ARBOVIROSES`) |
| `pipeline-planilhas` | As 3 planilhas, em paralelo | todo dia às 05:00 (`CRON_PLANILHAS`) |
| `pipeline-completo` | Os dois acima; a falha de um não impede o outro | manual |

- As tasks repetem até 2 vezes erros passageiros (rede, API fora do ar). Erro de configuração (variável faltando no `.env`) ou planilha inexistente falha na hora, sem repetir.
- Se a extração de uma doença falhar, a transformação roda mesmo assim com o que já está no Mongo, e o flow termina como falho para avisar.

```bash
python flows.py                 # pipeline completo, uma vez (o mesmo que python main.py)
python flows.py arboviroses     # só um flow: arboviroses | planilhas | completo
python flows.py agendar         # sobe o agendador; fica rodando
```

Sem configuração, o Prefect sobe um servidor temporário a cada execução. Para acompanhar as execuções na interface e manter o agendador estável, rode um servidor dedicado num terminal à parte e aponte o projeto para ele:

```bash
prefect server start                                    # interface em http://127.0.0.1:4200
prefect config set PREFECT_API_URL=http://127.0.0.1:4200/api
python flows.py agendar
```

### Logs de falhas

`src/logs.py` grava em `./logs` tudo o que deu errado durante o pipeline. O arquivo tem o **nome do arquivo de código onde o erro aconteceu e a data**: `logs/extract_2026-12-01.log`, `logs/arboviroses_2026-12-01.log` etc. Erros do mesmo arquivo no mesmo dia vão para o mesmo log, um bloco por ocorrência:

```
[2026-12-01 21:40:33] ERRO | extract.py:24 em _baixar()
Contexto: planilha_edl_por_ds()
RuntimeError: S3_BUCKET não definido no .env (ex.: S3_BUCKET=projeto-gevacz)
Traceback (most recent call last):
  ...
--------------------------------------------------------------------------------
```

- **ERRO**: falhas que interrompem uma etapa. Toda task e todo flow do Prefect usam o decorador `@registrar_erros`, então cada tentativa que falha é registrada. Quando o erro acontece dentro de uma biblioteca (ex.: timeout no `requests`), o log aponta para a linha do projeto que a chamou.
- **AVISO**: problemas que não param o pipeline, como uma tentativa de requisição que falhou e foi repetida, unidade não encontrada no CNES, código da CID-10 desconhecido, campo novo da API que ainda não vira coluna ou falha no backup em SQLite.
- Uma execução sem problemas não cria nenhum arquivo. Os horários seguem o fuso de Recife, e a pasta `logs/` está no `.gitignore`.

Para registrar erros em código novo:

```python
from src.logs import registrar_erro, registrar_aviso, registrar_erros

@registrar_erros                       # grava qualquer erro da função e o relança
def minha_etapa(): ...

try:
    ...
except Exception as erro:
    registrar_erro(erro, "o que estava sendo feito")   # grava e segue

registrar_aviso("algo que merece atenção")
```

### Como executar

Pré-requisito: Python 3.11 ou superior. O código usa sintaxe `X | None`; o `requirements.txt` fixa `pandas 3.0`.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # preencha as variáveis abaixo
python main.py                     # roda o pipeline completo (planilhas + arboviroses) pelo Prefect
```

Variáveis do `.env`:

| Variável | Obrigatória | Uso |
| --- | --- | --- |
| `AWS_ENDPOINT_URL_S3`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION` | sim | Acesso ao Object Storage do Neon |
| `S3_BUCKET` | sim | Bucket que contém a pasta `Dados_2026/` |
| `NEON_DB` | sim | URL do Postgres (`postgres://…`). É o destino principal das cargas; sem ela, as cargas falham |
| `MONGODB_URI`, `MONGODB_DB` | sim para arboviroses | Conexão com o MongoDB Atlas (camada bruta das APIs). Na falta, o código usa o `atlas-credentials.env` |
| `CRON_ARBOVIROSES`, `CRON_PLANILHAS` | não | Horários do agendador do Prefect (cron, fuso de Recife). Padrão: 06:00 e 05:00 |

Saída esperada (uma linha por aba):

```
Lidas N linhas da aba 'CICLO 1' de Dados_2026/Total Ovtrampas.xlsx
Restaram M linhas após a limpeza
Tabela 'ovt' agora tem M registros em saida/total_ovt.db
Aba 'DS 1 - TOTAL' -> tabela 'edl_ds_i' com X registros em saida/edl_por_ds.db
...
```

> As planilhas e os `.db` gerados estão no `.gitignore` porque contêm dados do parceiro. Sem acesso ao bucket, não é possível rodar o `main.py` de ponta a ponta, mas dá para testar as transformações (próxima seção).

### Como testar

O pipeline ainda não tem testes automatizados. As funções de `src/transform.py` são puras e podem ser testadas sem bucket nem banco. Na raiz do repositório:

```bash
python -c "
import src.transform as t
assert t.ds_romano('DS 1 - TOTAL') == 'I'
assert t.ds_romano('DISTRITO SANITÁRIO III') == 'III'
assert t.coordenadas('-8.0518288', '-34.916') == (-8.0518288, -34.916)
lat, lon = t.coordenadas('8°7\'34.735\"S', '34°53\'14\"W')
assert -8.2 < lat < -7.9 and -35.05 < lon < -34.8
assert t.coordenadas('-34.916', '-8.0518288') == (-8.0518288, -34.916)  # colunas trocadas
assert t.coordenadas('-12.5', '-40.1') == (None, None)                 # fora do Recife
assert t.area_m2('3,7 MIL M²') == 3700.0
assert t.data_instalacao('Instalada em 16/05/2026') == '2026-05-16'
assert t.data_instalacao('INSTALAÇÃO ABRIL 2026') == '2026-04'
assert t.normalizar_nome('Agente / Matrícula') == 'agente_matricula'
print('ok')
"
```

Para testar a carga sem S3 nem Neon, monte um DataFrame pequeno e grave num SQLite temporário:

```bash
python -c "
from pathlib import Path
import pandas as pd, sqlite3
import src.load as load, src.sqlite_schema as schema
df = pd.DataFrame([{'ds':'I','bairro':'A','locais':1,'edls':2}])
db = Path('saida/teste.db')
print(load.carregar_sqlite(df, db, 'resumo', schema.criar_tabela_resumo_bairro('resumo')))  # 1
print(load.carregar_sqlite(df, db, 'resumo', schema.criar_tabela_resumo_bairro('resumo')))  # 1 de novo: não duplica
"
rm saida/teste.db
```

O teste usa só o SQLite (`carregar_sqlite`), então não grava nada no Neon.

Depois de rodar o `main.py`, confira os bancos com `sqlite3 saida/total_ovt.db ".tables"` ou num visualizador como o DB Browser for SQLite.

---

## 2. Análise (`argos-analise/`)

`gerar_tabelas.py` lê o banco limpo `argos-analise/dados/argos.db`, que já está no repositório (tabelas `ovt`, `ovt_cadastro`, `ovt_proximidade` e `edl_local`), e executa:

1. **`carregar` → `modelar`**: monta o modelo em estrela. `fato_leitura` tem uma linha por OVT e ciclo, com `A`, `P` e `O` já calculados e a distância até a EDL mais próxima. As dimensões são `dim_ovt`, `dim_edl` e `dim_ciclo`.
2. **`tabelas_analise`**: gera as tabelas T00 a T15 (por ciclo, por DS, por bairro, por faixa de distância, dentro × fora de 300/400 m, antes × depois da instalação, Spearman e outras). A T00 traz conferências internas, como "soma dos grupos = total".
3. **`salvar_csv` / `salvar_excel`**: grava `tabelas/*.csv` e `ARGOS_tabelas_de_analise.xlsx`.
4. **`graficos`**: gera os PNGs em `graficos/` (g1, g2, g4–g7 e g9) e `todos_os_graficos.pdf`.
5. **`grafico_interativo`**: preenche o modelo `modelo_barras_interativas.html` com os dados em JSON e grava `graficos/barras_com_filtros.html`. É uma página que funciona offline e tem seis gráficos (V1–V6) com filtros por DS, ciclo e bairro, incluindo um ranking de bairros e a linha do tempo das instalações. Antes de gravar, o script confere com `assert` se as somas do HTML batem com as tabelas.

Os indicadores seguem a Nota Técnica nº 3/2025:
`A` = armadilhas examinadas, `P` = positivas, `O` = ovos; **IPO = P/A·100**, **IDO = O/P**, **IDV = O/A**. Os valores são sempre somados no grupo antes da divisão; o script nunca tira média de taxas.

> O MongoDB foi removido do projeto: não existe mais a pasta `mongo/`, e os mapas de calor foram substituídos pelas barras com filtros.

### Como executar e testar

```bash
cd argos-analise
pip install -r requirements.txt     # pandas, numpy, scipy, openpyxl, matplotlib
python gerar_tabelas.py
```

Saída esperada:

```
17 tabelas de análise, fato_leitura com 31455 linhas.
conferências internas: todas OK
```

O script funciona como teste de si mesmo:
- se alguma conferência da T00 falhar, a segunda linha mostra `FALHARAM:` e as linhas com problema;
- se as somas do HTML interativo não baterem com as tabelas, um `assert` interrompe a execução;
- para conferir visualmente, abra `graficos/barras_com_filtros.html` no navegador, troque os filtros e use **"Ver tabela equivalente"** para comparar os números com os CSVs de `tabelas/`.

> `gerar_tabelas.py` sobrescreve os arquivos versionados (CSV, Excel, PNG, HTML). Rode com o git limpo e use `git diff --stat` para ver o que mudou.

A versão em R está em `r/analise_argos.R` (`Rscript r/analise_argos.R`, precisa do `tidyverse`) e gera `graficos_r/`.

Os detalhes de cada tabela e gráfico, os resultados e os cuidados com os dados estão em [`argos-analise/README.md`](argos-analise/README.md).

---

## 3. Frontend (`frontend/`)

Protótipo em HTML/JS puro, sem dependências, com quatro fluxos:

1. **Cadastro de OVT** e 2. **Cadastro de EDL**: código (`OVT-…`/`EDL-…`), distrito, bairro (lista em `territorios.json`), coordenadas dentro do Recife, data de instalação e situação. A EDL também tem data de manutenção.
3. **Coleta de campo**: só para OVT ativa. Não é possível repetir a mesma OVT no mesmo ciclo e ano. O calendário sugere a próxima coleta a cada 15 dias.
4. **Contagem de ovos**: uma leitura por coleta. Zero ovos significa "examinada e sem ovos"; "Não examinada" deixa a contagem vazia e exige um motivo.

Organização do código:
- `model.mjs`: regras de negócio puras, sem DOM. `validate`/`makeRecord` validam e montam os registros, `parseState` valida o que está no `localStorage`, `csvCell` exporta o CSV e neutraliza fórmulas (`=`, `+`, `-`, `@`), e `nextCollectionDate` calcula o calendário de 15 dias.
- `app.js`: interface que liga os formulários ao `model.mjs` e salva os dados no `localStorage` do navegador.
- `server.mjs`: servidor estático mínimo em `127.0.0.1:8090` que só entrega a lista fixa de arquivos do front.

### Como executar e testar

Requer Node.js 18 ou superior.

```bash
cd frontend
npm start        # abra http://127.0.0.1:8090 (para outra porta: node server.mjs 3000)
npm test         # roda tests/fluxo.test.mjs com o node:test
```

`npm test` executa 6 testes das regras do `model.mjs`: código duplicado, coordenada fora do Recife, EDL sem contagem de ovos, coleta repetida no ciclo, distinção entre zero e "não examinada", leitura sem coleta ou com data incoerente e escape do CSV. O resultado esperado é `# pass 6` e `# fail 0`.

Para o teste manual, siga o roteiro de [`frontend/README.md`](frontend/README.md): cadastre uma OVT, registre uma coleta, abra o calendário e lance a contagem. Use dados fictícios. Tudo fica no navegador, e o botão **Exportar CSV** baixa os registros.

---

## Outros arquivos

| Arquivo | Conteúdo |
| --- | --- |
| `GLOSSARIO.md` | Termos de vigilância ambiental (OVT, EDL, IPO, IDO, LIRAa…) |
| `docs/planejamento-crispdm.md` | Planejamento do projeto nas fases do CRISP-DM |
| `dados/alteracoes_planilhas_*.csv` | Registro das correções feitas à mão nas planilhas de origem |
| `data/parana_*.json` | Séries do IBGE (desocupação e informalidade no Paraná), usadas como dados de apoio e fora do pipeline principal |
