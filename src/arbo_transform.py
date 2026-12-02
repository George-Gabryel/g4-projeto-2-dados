"""Transformação das notificações de arboviroses (camada bruta no MongoDB) em
tabelas relacionais no Neon (Postgres), seguindo os dicionários de dados do Sinan
(dados/dic_dados_*.pdf).

Uma tabela por API, com o `_id` do documento no Mongo como `id_registro`:
    arbo_zika          ficha de notificação
    arbo_dengue        ficha + hospitalização, sinais clínicos, doenças
                       pré-existentes, sinais de alarme/gravidade, sorotipo e exames
    arbo_chikungunya   ficha + hospitalização, apresentação clínica, sinais
                       clínicos, doenças pré-existentes e exames

As colunas de cada tabela estão em src/sqlite_schema.py (ARBO_COLUNAS).
O Mongo é a fonte da verdade: cada execução recria as tabelas inteiras.
O Neon é o destino principal (falha lá interrompe a carga); o SQLite em
saida/arboviroses.db é só um backup das tabelas transformadas.
"""
import re
from functools import cache
from pathlib import Path

import pandas as pd

import src.load as carregar
import src.sqlite_schema as SCHEMA
from src.logs import registrar_aviso, registrar_erros
from src.mongo import colecao

CAMINHO_DB = Path("saida/arboviroses.db")

# Tabelas da CID-10 do DATASUS (CID10CSV.zip): latin1, separadas por ";"
PASTA_CID10 = Path(__file__).resolve().parent.parent / "dados" / "CID10CSV"
ARQUIVOS_CID10 = ("CID-10-SUBCATEGORIAS.CSV", "CID-10-CATEGORIAS.CSV")


@cache
def tabela_cid10() -> dict[str, str]:
    """Código CID-10 sem ponto (A90, A920, A928...) -> descrição. As
    subcategorias têm prioridade; as categorias cobrem os códigos de 3 dígitos."""
    descricoes: dict[str, str] = {}
    for arquivo in reversed(ARQUIVOS_CID10):  # o primeiro da lista sobrescreve
        quadro = pd.read_csv(PASTA_CID10 / arquivo, sep=";", encoding="latin-1", dtype=str)
        codigo = quadro.columns[0]  # SUBCAT ou CAT
        descricoes.update(zip(quadro[codigo].str.strip(), quadro["DESCRICAO"].str.strip()))
    return descricoes


def descricao_agravo(id_agravo: str | None) -> str | None:
    """A API manda o código ora com ponto (A92.0), ora sem (A928)."""
    if id_agravo is None:
        return None
    codigo = id_agravo.replace(".", "").strip().upper()
    descricao = tabela_cid10().get(codigo)
    if descricao is None:
        print(f"  Aviso: id_agravo {id_agravo} não encontrado na CID-10; mantido o código")
        registrar_aviso(f"id_agravo {id_agravo} não encontrado na CID-10; mantido o código")
        return id_agravo
    return descricao

# ---------------------------------------------------------------------------
# Domínios (códigos -> descrição) conforme os dicionários de dados
# ---------------------------------------------------------------------------
TIPO_NOTIFICACAO = {1: "Negativa", 2: "Individual", 3: "Surto", 4: "Agregado"}
SEXO = {"M": "Masculino", "F": "Feminino", "I": "Ignorado"}
GESTANTE = {1: "1º trimestre", 2: "2º trimestre", 3: "3º trimestre", 4: "Idade gestacional ignorada",
            5: "Não", 6: "Não se aplica", 9: "Ignorado", 0: "Ignorado"}
RACA = {1: "Branca", 2: "Preta", 3: "Amarela", 4: "Parda", 5: "Indígena", 9: "Ignorado"}
ESCOLARIDADE = {0: "Analfabeto", 1: "1ª a 4ª série incompleta do EF", 2: "4ª série completa do EF",
                3: "5ª a 8ª série incompleta do EF", 4: "Ensino fundamental completo",
                5: "Ensino médio incompleto", 6: "Ensino médio completo",
                7: "Educação superior incompleta", 8: "Educação superior completa",
                9: "Ignorado", 99: "Ignorado", 10: "Não se aplica"}
# Os dicionários de dengue/chik listam só 1/2/8, mas a API traz os códigos do
# Sinan Online (5, 10, 11, 12, 13), que são os que aparecem nos dados.
CLASSIFICACAO = {1: "Confirmado", 2: "Descartado", 5: "Descartado", 8: "Inconclusivo",
                 9: "Ignorado", 0: "Ignorado", 10: "Dengue", 11: "Dengue com sinais de alarme",
                 12: "Dengue grave", 13: "Chikungunya"}
CONFIRMADO = {"zika": {1}, "dengue": {10, 11, 12}, "chikungunya": {13}}
CRITERIO = {  # o código 3 muda de significado entre os dicionários
    "zika": {1: "Laboratório", 2: "Clínico-epidemiológico", 3: "Em investigação"},
    "dengue": {1: "Laboratório", 2: "Clínico-epidemiológico", 3: "Clínico", 9: "Ignorado", 0: "Ignorado"},
    "chikungunya": {1: "Laboratório", 2: "Clínico-epidemiológico", 3: "Clínico", 9: "Ignorado", 0: "Ignorado"},
}
APRESENTACAO_CHIK = {1: "Aguda", 2: "Crônica"}
SOROTIPO = {1: "DENV-1", 2: "DENV-2", 3: "DENV-3", 4: "DENV-4"}
AUTOCTONE = {1: "Sim", 2: "Não", 3: "Indeterminado"}
SIM_NAO_IGN = {1: "Sim", 2: "Não", 9: "Ignorado"}
EVOLUCAO = {1: "Cura", 2: "Óbito pelo agravo", 3: "Óbito por outras causas",
            4: "Óbito em investigação", 9: "Ignorado", 0: "Ignorado"}
RESULTADO_EXAME = {1: "Reagente", 2: "Não reagente", 3: "Inconclusivo", 4: "Não realizado"}
FLUXO_RETORNO = {0: "Não", 1: "Habilitado para envio", 2: "Enviado"}
SISTEMA = {1: "Sinan Net", 2: "Sinan Online"}

FAIXAS_ETARIAS = [(0, "<1"), (1, "1-4"), (5, "5-9"), (10, "10-14"), (15, "15-19"), (20, "20-39"),
                  (40, "40-59"), (60, "60-64"), (65, "65-69"), (70, "70-79"), (80, "80+")]

DATA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---------------------------------------------------------------------------
# Localização
# - Notificação e residência: só Pernambuco e Recife viram nome; os demais
#   municípios e UFs são agrupados em "Outro Município" / "Outra UF".
# - Local provável de infecção: todo município e UF vira o nome real, pelas
#   tabelas do IBGE que a extração guarda no Mongo (ref_ibge_*).
# - País: só o Brasil vira nome; outros ficam como vieram da API.
# ---------------------------------------------------------------------------
UFS = {"26": "Pernambuco"}          # código IBGE da UF
MUNICIPIOS = {"261160": "Recife"}   # código IBGE do município (6 dígitos, como no Sinan)
PAISES = {"1": "Brasil"}            # tabela de países do Sinan
COLECAO_UNIDADES = "ref_cnes_unidades"  # preenchida por src/arboviroses.extrair_unidades()
COLECAO_UFS = "ref_ibge_ufs"            # preenchidas por src/arboviroses.extrair_localidades()
COLECAO_MUNICIPIOS = "ref_ibge_municipios"

# Campos da API que viram colunas com outro nome
CAMPOS_RENOMEADOS = {"id_agravo", "sg_uf_not", "id_municip", "id_unidade", "sg_uf",
                     "id_mn_resi", "id_pais", "coufinf", "copaisinf", "comuninf"}


OUTRA_UF = "Outra UF"
OUTRO_MUNICIPIO = "Outro Município"


def nome_uf(codigo) -> str | None:
    codigo = texto(codigo)
    return None if codigo is None else UFS.get(codigo, OUTRA_UF)


def nome_municipio(codigo) -> str | None:
    codigo = texto(codigo)
    return None if codigo is None else MUNICIPIOS.get(codigo, OUTRO_MUNICIPIO)


@cache
def tabela_ibge(nome_colecao: str) -> dict[str, str]:
    """Código (UF com 2 dígitos, município com 6) -> nome, do cache do IBGE no Mongo."""
    return {doc["_id"]: doc["nome"] for doc in colecao(nome_colecao).find({}, {"nome": 1})}


def nome_uf_infeccao(codigo) -> str | None:
    """Nome real da UF; código que não está no IBGE fica como veio."""
    codigo = texto(codigo)
    return None if codigo is None else tabela_ibge(COLECAO_UFS).get(codigo, codigo)


def nome_municipio_infeccao(codigo) -> str | None:
    """Nome real do município; código que não está no IBGE fica como veio."""
    codigo = texto(codigo)
    return None if codigo is None else tabela_ibge(COLECAO_MUNICIPIOS).get(codigo, codigo)


def nome_pais(codigo) -> str | None:
    codigo = texto(codigo)
    return PAISES.get(codigo, codigo)


@cache
def tabela_unidades() -> dict[str, str]:
    """CNES -> nome fantasia, a partir do cache do CNES no Mongo."""
    nomes = {}
    for unidade in colecao(COLECAO_UNIDADES).find({"encontrado": True}):
        nome = unidade.get("nome_fantasia") or unidade.get("nome_razao_social")
        if nome:
            nomes[unidade["_id"]] = " ".join(str(nome).split())
    return nomes


def nome_unidade(cnes: str | None) -> str | None:
    """Unidade fora do cache (não encontrada no CNES ou ainda não consultada)
    fica com o próprio código."""
    if cnes is None:
        return None
    return tabela_unidades().get(cnes, cnes)

# ---------------------------------------------------------------------------
# Limpeza de valores
# ---------------------------------------------------------------------------
def vazio(valor) -> bool:
    """A API usa None, "nan" e "" para campo não preenchido."""
    return valor is None or (isinstance(valor, float) and pd.isna(valor)) or \
        str(valor).strip().lower() in ("", "nan", "none", "null")


def texto(valor) -> str | None:
    if vazio(valor):
        return None
    valor = str(valor).strip()
    return valor[:-2] if valor.endswith(".0") else valor  # 261160.0 -> "261160"


def inteiro(valor) -> int | None:
    if vazio(valor):
        return None
    try:
        return int(float(valor))
    except ValueError:
        return None


def data(valor) -> str | None:
    """Mantém as datas como texto ISO (AAAA-MM-DD), igual ao resto do projeto."""
    valor = texto(valor)
    return valor if valor and DATA_ISO.match(valor) else None


def sim_nao(valor) -> int | None:
    """Campos 1-Sim / 2-Não viram 1 / 0."""
    return {1: 1, 2: 0}.get(inteiro(valor))


def decodificar(dominio: dict, codigo):
    return None if codigo is None else dominio.get(codigo, f"Código {codigo}")


def idade_em_anos(nu_idade_n: int | None) -> int | None:
    """nu_idade_n: 1º dígito é a unidade (1 hora, 2 dia, 3 mês, 4 ano) e o
    resto é o valor. Ex.: 3009 = 9 meses (0 anos), 4018 = 18 anos."""
    if nu_idade_n is None or nu_idade_n < 1000:
        return None
    unidade, valor = divmod(nu_idade_n, 1000)
    if unidade == 4:
        return valor if valor <= 130 else None
    return 0 if unidade in (1, 2, 3) else None


def faixa_etaria(idade: int | None) -> str | None:
    if idade is None:
        return None
    return [rotulo for minimo, rotulo in FAIXAS_ETARIAS if idade >= minimo][-1]


# ---------------------------------------------------------------------------
# Transformação de um documento
# ---------------------------------------------------------------------------
def notificacao(doc: dict, doenca: str) -> dict:
    idade_cod = inteiro(doc.get("nu_idade_n"))
    idade = idade_em_anos(idade_cod)
    sexo = texto(doc.get("cs_sexo"))
    gestant = inteiro(doc.get("cs_gestant"))
    raca = inteiro(doc.get("cs_raca"))
    escol = inteiro(doc.get("cs_escol_n"))
    classi = inteiro(doc.get("classi_fin"))
    criterio = inteiro(doc.get("criterio"))
    autocto = inteiro(doc.get("tpautocto"))
    evol = inteiro(doc.get("evolucao"))
    mn_resi = texto(doc.get("id_mn_resi"))
    municip = texto(doc.get("id_municip"))
    trabalho = inteiro(doc.get("doenca_tra"))
    flxret = inteiro(doc.get("cs_flxret"))
    sistema = inteiro(doc.get("tp_sistema"))

    return {
        "id_registro": doc["_id"],
        "tp_not": inteiro(doc.get("tp_not")),
        "tipo_notificacao": decodificar(TIPO_NOTIFICACAO, inteiro(doc.get("tp_not"))),
        "agravo": descricao_agravo(None if vazio(doc.get("id_agravo")) else str(doc["id_agravo"])),
        "nu_ano": inteiro(doc.get("nu_ano")),
        "dt_notific": data(doc.get("dt_notific")),
        "sem_not": texto(doc.get("sem_not")),
        "uf_notificacao": nome_uf(doc.get("sg_uf_not")),
        "municipio_notificacao": nome_municipio(municip),
        "id_regiona": texto(doc.get("id_regiona")),
        "unidade_notificadora": nome_unidade(texto(doc.get("id_unidade"))),
        "dt_sin_pri": data(doc.get("dt_sin_pri")),
        "sem_pri": texto(doc.get("sem_pri")),
        "ano_nasc": inteiro(doc.get("ano_nasc")),
        "nu_idade_n": idade_cod,
        "idade_anos": idade,
        "faixa_etaria": faixa_etaria(idade),
        "cs_sexo": sexo,
        "sexo": SEXO.get(sexo) if sexo else None,
        "cs_gestant": gestant,
        "gestante": decodificar(GESTANTE, gestant),
        "cs_raca": raca,
        "raca_cor": decodificar(RACA, raca),
        "cs_escol_n": escol,
        "escolaridade": decodificar(ESCOLARIDADE, escol),
        "uf_residencia": nome_uf(doc.get("sg_uf")),
        "municipio_residencia": nome_municipio(mn_resi),
        "id_rg_resi": texto(doc.get("id_rg_resi")),
        "pais_residencia": nome_pais(doc.get("id_pais")),
        "reside_no_municipio": None if mn_resi is None else int(mn_resi == municip),
        "dt_invest": data(doc.get("dt_invest")),
        "id_ocupa_n": texto(doc.get("id_ocupa_n")),
        "classi_fin": classi,
        "classificacao": decodificar(CLASSIFICACAO, classi) if classi is not None else "Em investigação",
        "caso_confirmado": int(classi in CONFIRMADO[doenca]),
        "criterio": criterio,
        "criterio_desc": decodificar(CRITERIO[doenca], criterio),
        "tpautocto": autocto,
        "autoctone": decodificar(AUTOCTONE, autocto),
        # dengue/chik às vezes trazem o local de infecção em uf/municipio (que
        # também ficam nas suas próprias colunas); aqui junta os dois
        "uf_infeccao": nome_uf_infeccao(texto(doc.get("coufinf")) or texto(doc.get("uf"))),
        "pais_infeccao": nome_pais(doc.get("copaisinf")),
        "municipio_infeccao": nome_municipio_infeccao(texto(doc.get("comuninf")) or texto(doc.get("municipio"))),
        "doenca_tra": trabalho,
        "doenca_trabalho": decodificar(SIM_NAO_IGN, trabalho),
        "evolucao": evol,
        "evolucao_desc": decodificar(EVOLUCAO, evol),
        "obito_pelo_agravo": int(evol == 2),
        "dt_obito": data(doc.get("dt_obito")),
        "dt_encerra": data(doc.get("dt_encerra")),
        "dt_digita": data(doc.get("dt_digita")),
        "nduplic_n": inteiro(doc.get("nduplic_n")),
        "cs_flxret": flxret,
        "fluxo_retorno": decodificar(FLUXO_RETORNO, flxret),
        "tp_sistema": sistema,
        "sistema": decodificar(SISTEMA, sistema),
    }


def sim_nao_campos(doc: dict, campos) -> dict:
    return {c: sim_nao(doc.get(c)) for c in campos}


def exames(doc: dict, definicoes: dict) -> dict:
    """Exames em colunas: dt_<exame> (data da coleta) e <exame>_resultado."""
    linha = {}
    for exame, (campo_data, campo_resultado) in definicoes.items():
        if campo_data:
            linha[f"dt_{exame}"] = data(doc.get(campo_data))
        linha[f"{exame}_resultado"] = decodificar(RESULTADO_EXAME, inteiro(doc.get(campo_resultado)))
    return linha


def hospitalizacao(doc: dict) -> dict:
    hosp = inteiro(doc.get("hospitaliz"))
    return {"hospitaliz": hosp, "hospitalizado": decodificar(SIM_NAO_IGN, hosp),
            "dt_interna": data(doc.get("dt_interna"))}


def linha_zika(doc: dict) -> dict:
    return notificacao(doc, "zika")


def ficha_dengue_chik(doc: dict, doenca: str) -> dict:
    """Dengue e chikungunya usam a mesma ficha do Sinan, então as duas tabelas
    têm as mesmas colunas."""
    clinc = inteiro(doc.get("clinc_chik"))
    return {
        **notificacao(doc, doenca),
        **hospitalizacao(doc),
        "clinc_chik": clinc,
        "apresentacao_clinica": decodificar(APRESENTACAO_CHIK, clinc),
        **sim_nao_campos(doc, SCHEMA.SINAIS_CLINICOS + SCHEMA.DOENCAS_PREEXISTENTES),
        "dt_alrm": data(doc.get("dt_alrm")),
        **sim_nao_campos(doc, SCHEMA.SINAIS_ALARME),
        "dt_grav": data(doc.get("dt_grav")),
        **sim_nao_campos(doc, SCHEMA.SINAIS_GRAVIDADE),
        "sorotipo": decodificar(SOROTIPO, inteiro(doc.get("sorotipo"))),
        **exames(doc, SCHEMA.EXAMES),
        "uf": nome_uf_infeccao(doc.get("uf")),
        "municipio": nome_municipio_infeccao(doc.get("municipio")),
    }


def linha_dengue(doc: dict) -> dict:
    return ficha_dengue_chik(doc, "dengue")


def linha_chikungunya(doc: dict) -> dict:
    return ficha_dengue_chik(doc, "chikungunya")


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------
# doença -> (coleção no Mongo, tabela no SQL, função que monta a linha)
APIS = {
    "zika": ("zikavirus", "arbo_zika", linha_zika),
    "dengue": ("dengue", "arbo_dengue", linha_dengue),
    "chikungunya": ("chikungunya", "arbo_chikungunya", linha_chikungunya),
}


def campos_lidos(doenca: str) -> set[str]:
    """Campos do JSON da API que a transformação aproveita."""
    colunas = {nome for nome, _ in SCHEMA.ARBO_COLUNAS[doenca]}
    exames = {campo for par in SCHEMA.EXAMES.values() for campo in par if campo}
    return colunas | exames | CAMPOS_RENOMEADOS | {"_id", "_pagina", "_extraido_em"}


def transformar(doenca: str) -> pd.DataFrame:
    """Lê a coleção da doença no Mongo e devolve o DataFrame da tabela, com as
    colunas na ordem do schema. Avisa se a API trouxer algum campo preenchido
    que ainda não vira coluna (ex.: campo novo), para não perder dado calado."""
    nome_colecao, _, montar_linha = APIS[doenca]
    lidos = campos_lidos(doenca)
    nao_mapeados: dict[str, int] = {}
    linhas = []
    for doc in colecao(nome_colecao).find():
        for campo, valor in doc.items():
            if campo not in lidos and not vazio(valor):
                nao_mapeados[campo] = nao_mapeados.get(campo, 0) + 1
        linha = montar_linha(doc)
        if linha["dt_notific"] is None or linha["nu_ano"] is None:
            print(f"  Registro {doc['_id']} de {doenca} ignorado: sem data/ano de notificação")
            registrar_aviso(f"Registro {doc['_id']} de {doenca} ignorado: sem data/ano de notificação")
            continue
        linhas.append(linha)

    if nao_mapeados:
        print(f"  Aviso: campos de {doenca} com dados que não viraram coluna: {nao_mapeados}")
        registrar_aviso(f"Campos de {doenca} com dados que não viraram coluna: {nao_mapeados}")

    colunas = SCHEMA.ARBO_COLUNAS[doenca]
    quadro = pd.DataFrame(linhas, columns=[nome for nome, _ in colunas])
    for nome, tipo in colunas:  # mantém inteiro mesmo com NULL (senão vira 1.0)
        if tipo.startswith("INTEGER"):
            quadro[nome] = quadro[nome].astype("Int64")
    return quadro


def limpar_caches() -> None:
    """As tabelas de referência (CNES e IBGE) são lidas do Mongo uma vez e
    guardadas em memória. Num processo que fica rodando (o agendador do
    Prefect), isso precisa ser zerado a cada execução para pegar o que a
    extração acabou de gravar."""
    tabela_unidades.cache_clear()
    tabela_ibge.cache_clear()


def transformar_e_carregar(doenca: str, caminho_db: Path = CAMINHO_DB) -> int:
    """Transforma a coleção de uma doença e grava a tabela no Neon (backup no SQLite)."""
    _, tabela, _ = APIS[doenca]
    quadro = transformar(doenca)
    total = carregar.carregar_neon_com_backup(
        quadro, caminho_db, tabela, SCHEMA.criar_tabela_arbo(doenca)(tabela))
    print(f"Tabela '{tabela}' com {total} registros no Neon (backup em {caminho_db})")
    return total


@registrar_erros
def executar(caminho_db: Path = CAMINHO_DB) -> dict[str, int]:
    limpar_caches()
    return {APIS[doenca][1]: transformar_e_carregar(doenca, caminho_db) for doenca in APIS}


if __name__ == "__main__":
    executar()
