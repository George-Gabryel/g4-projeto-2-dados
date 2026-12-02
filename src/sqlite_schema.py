def criar_tabela():
    SCHEMA = """
    CREATE TABLE IF NOT EXISTS ovt (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    ano                 INTEGER NOT NULL,
    ciclos              INTEGER NOT NULL,
    ds                  TEXT NOT NULL,
    bairro              TEXT NOT NULL,
    bairro_area         TEXT NOT NULL,
    agente              TEXT NOT NULL,
    matricula           TEXT,
    qt                  INTEGER NOT NULL,
    id_ovt              TEXT NOT NULL,
    dt_coleta           TEXT,
    dt_entrega_apoio    TEXT,
    dt_entrega_lab      TEXT,
    dt_leitura          TEXT,
    nm_tec_lab          TEXT,
    dt_dig              TEXT,
    dt_envio_ds         TEXT,
    n_ovos              INTEGER,
    obs                 TEXT,
    UNIQUE (ds, id_ovt, ciclos, dt_coleta)
    );
    CREATE INDEX IF NOT EXISTS idx_dt_coleta ON ovt (dt_coleta);
    CREATE INDEX IF NOT EXISTS idx_ds ON ovt (ds);
    CREATE INDEX IF NOT EXISTS idx_bairro_area ON ovt (bairro_area);
    """

    return SCHEMA


def criar_tabela_edl(tabela):
    SCHEMA = f"""
    CREATE TABLE IF NOT EXISTS {tabela} (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    ds                    TEXT NOT NULL,
    categoria             TEXT,
    situacao              TEXT NOT NULL CHECK (situacao IN ('ATIVA', 'RETIRADA')),
    numero                INTEGER,
    qt                    INTEGER,
    resp_pe               TEXT,
    tipo_pe               TEXT,
    nome                  TEXT,
    logradouro            TEXT,
    bairro                TEXT,
    latitude              REAL,
    longitude             REAL,
    coordenadas_original  TEXT,
    tamanho               TEXT,
    tamanho_m2            REAL,
    qt_edl_ideal          INTEGER,
    qt_edl_real           INTEGER NOT NULL,
    dt_instalacao         TEXT,
    obs                   TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_{tabela}_categoria ON {tabela} (categoria);
    CREATE INDEX IF NOT EXISTS idx_{tabela}_bairro ON {tabela} (bairro);
    """

    return SCHEMA


def criar_tabela_resumo_ds(tabela):
    SCHEMA = f"""
    CREATE TABLE IF NOT EXISTS {tabela} (
    ds                    TEXT PRIMARY KEY,
    pe_com_edl            INTEGER,
    edl_em_pe             INTEGER,
    outros_equipamentos   INTEGER,
    edl_em_outros         INTEGER,
    us_pa_com_edl         INTEGER,
    edl_em_us_pa          INTEGER,
    demais_us_com_edl     INTEGER,
    edl_demais_us         INTEGER,
    total_de_edl          INTEGER
    );
    """

    return SCHEMA


def criar_tabela_resumo_bairro(tabela):
    SCHEMA = f"""
    CREATE TABLE IF NOT EXISTS {tabela} (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    ds                  TEXT NOT NULL,
    bairro              TEXT NOT NULL,
    locais              INTEGER,
    edls                INTEGER,
    UNIQUE (ds, bairro)
    );
    """

    return SCHEMA


def criar_tabela_georef(tabela):
    SCHEMA = f"""
    CREATE TABLE IF NOT EXISTS {tabela} (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    ds                    TEXT NOT NULL,
    bairro                TEXT NOT NULL,
    id_ovt                TEXT NOT NULL UNIQUE,
    latitude              REAL,
    longitude             REAL,
    coordenadas_original  TEXT,
    endereco              TEXT,
    qt                    INTEGER,
    agente                TEXT,
    matricula             TEXT,
    data                  TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_{tabela}_bairro ON {tabela} (bairro);
    """

    return SCHEMA

# ---------------------------------------------------------------------------
# Arboviroses vindas da API do Ministério da Saúde: uma tabela por API
# (arbo_zika, arbo_dengue, arbo_chikungunya). As colunas de cada tabela são
# as listas abaixo; o src/arbo_transform.py monta as linhas na mesma ordem.
# ---------------------------------------------------------------------------

# Campos da ficha de notificação, presentes nas três APIs. Para cada campo
# categórico há o código (como no Sinan) e a descrição.
ARBO_COLUNAS_COMUNS = [
    ("id_registro", "TEXT PRIMARY KEY"),
    ("tp_not", "INTEGER"),
    ("tipo_notificacao", "TEXT"),
    ("agravo", "TEXT"),  # descrição CID-10 do id_agravo da API
    ("nu_ano", "INTEGER NOT NULL"),
    ("dt_notific", "TEXT NOT NULL"),
    ("sem_not", "TEXT"),
    ("uf_notificacao", "TEXT"),
    ("municipio_notificacao", "TEXT"),
    ("id_regiona", "TEXT"),
    ("unidade_notificadora", "TEXT"),
    ("dt_sin_pri", "TEXT"),
    ("sem_pri", "TEXT"),
    ("ano_nasc", "INTEGER"),
    ("nu_idade_n", "INTEGER"),
    ("idade_anos", "INTEGER"),
    ("faixa_etaria", "TEXT"),
    ("cs_sexo", "TEXT"),
    ("sexo", "TEXT"),
    ("cs_gestant", "INTEGER"),
    ("gestante", "TEXT"),
    ("cs_raca", "INTEGER"),
    ("raca_cor", "TEXT"),
    ("cs_escol_n", "INTEGER"),
    ("escolaridade", "TEXT"),
    ("uf_residencia", "TEXT"),
    ("municipio_residencia", "TEXT"),
    ("id_rg_resi", "TEXT"),
    ("pais_residencia", "TEXT"),
    ("reside_no_municipio", "INTEGER"),
    ("dt_invest", "TEXT"),
    ("id_ocupa_n", "TEXT"),
    ("classi_fin", "INTEGER"),
    ("classificacao", "TEXT"),
    ("caso_confirmado", "INTEGER NOT NULL"),
    ("criterio", "INTEGER"),
    ("criterio_desc", "TEXT"),
    ("tpautocto", "INTEGER"),
    ("autoctone", "TEXT"),
    ("uf_infeccao", "TEXT"),
    ("pais_infeccao", "TEXT"),
    ("municipio_infeccao", "TEXT"),
    ("doenca_tra", "INTEGER"),
    ("doenca_trabalho", "TEXT"),
    ("evolucao", "INTEGER"),
    ("evolucao_desc", "TEXT"),
    ("obito_pelo_agravo", "INTEGER NOT NULL"),
    ("dt_obito", "TEXT"),
    ("dt_encerra", "TEXT"),
    ("dt_digita", "TEXT"),
    ("nduplic_n", "INTEGER"),
    ("cs_flxret", "INTEGER"),
    ("fluxo_retorno", "TEXT"),
    ("tp_sistema", "INTEGER"),
    ("sistema", "TEXT"),
]

# Campos só da ficha de dengue/chikungunya (1 = sim, 0 = não, NULL = vazio)
SINAIS_CLINICOS = ("febre", "mialgia", "cefaleia", "exantema", "vomito", "nausea", "dor_costas",
                   "conjuntvit", "artrite", "artralgia", "petequia_n", "leucopenia", "laco", "dor_retro")
DOENCAS_PREEXISTENTES = ("diabetes", "hematolog", "hepatopat", "renal", "hipertensa",
                         "acido_pept", "auto_imune")
SINAIS_ALARME = ("alrm_hipot", "alrm_plaq", "alrm_vom", "alrm_sang", "alrm_hemat",
                 "alrm_abdom", "alrm_letar", "alrm_hepat", "alrm_liq")
SINAIS_GRAVIDADE = ("grav_pulso", "grav_conv", "grav_ench", "grav_insuf", "grav_taqui",
                    "grav_extre", "grav_hipot", "grav_hemat", "grav_melen", "grav_metro",
                    "grav_sang", "grav_ast", "grav_mioc", "grav_consc", "grav_orgao")

# exame -> (campo da data de coleta, campo do resultado) na API. Dengue e
# chikungunya usam a mesma ficha, então as duas tabelas têm todos os exames.
EXAMES = {
    "igm_chik_s1": ("dt_chik_s1", "res_chiks1"),
    "igm_chik_s2": ("dt_chik_s2", "res_chiks2"),
    "prnt": ("dt_prnt", "resul_prnt"),
    "igm_dengue": ("dt_soro", "resul_soro"),
    "ns1": ("dt_ns1", "resul_ns1"),
    "isolamento_viral": ("dt_viral", "resul_vi_n"),
    "rt_pcr": ("dt_pcr", "resul_pcr_"),
    "histopatologia": (None, "histopa_n"),
    "imunohistoquimica": (None, "imunoh_n"),
}


def _sim_nao(campos):
    return [(c, f"INTEGER CHECK ({c} IN (0, 1))") for c in campos]


def _exames(exames):
    colunas = []
    for exame, (campo_data, _) in exames.items():
        if campo_data:
            colunas.append((f"dt_{exame}", "TEXT"))
        colunas.append((f"{exame}_resultado", "TEXT"))
    return colunas


_HOSPITALIZACAO = [("hospitaliz", "INTEGER"), ("hospitalizado", "TEXT"), ("dt_interna", "TEXT")]

# Ficha de dengue/chikungunya (a mesma para as duas doenças)
_FICHA_DENGUE_CHIK = (
    _HOSPITALIZACAO
    + [("clinc_chik", "INTEGER"), ("apresentacao_clinica", "TEXT")]
    + _sim_nao(SINAIS_CLINICOS + DOENCAS_PREEXISTENTES)
    + [("dt_alrm", "TEXT")] + _sim_nao(SINAIS_ALARME)
    + [("dt_grav", "TEXT")] + _sim_nao(SINAIS_GRAVIDADE)
    + [("sorotipo", "TEXT")] + _exames(EXAMES)
    + [("uf", "TEXT"), ("municipio", "TEXT")]  # local provável de infecção, como veio da API
)

ARBO_COLUNAS = {
    "zika": ARBO_COLUNAS_COMUNS,
    "dengue": ARBO_COLUNAS_COMUNS + _FICHA_DENGUE_CHIK,
    "chikungunya": ARBO_COLUNAS_COMUNS + _FICHA_DENGUE_CHIK,
}


def criar_tabela_arbo(doenca):
    """Devolve a função de schema da tabela da doença (mesma assinatura das
    demais: recebe o nome da tabela)."""
    def schema(tabela):
        colunas = ",\n    ".join(f"{nome:<28} {tipo}" for nome, tipo in ARBO_COLUNAS[doenca])
        return f"""
    CREATE TABLE IF NOT EXISTS {tabela} (
    {colunas}
    );
    CREATE INDEX IF NOT EXISTS idx_{tabela}_dt_notific ON {tabela} (dt_notific);
    CREATE INDEX IF NOT EXISTS idx_{tabela}_sem_pri ON {tabela} (sem_pri);
    CREATE INDEX IF NOT EXISTS idx_{tabela}_classificacao ON {tabela} (classificacao);
    """
    return schema
