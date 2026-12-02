"""Consultas analíticas do ARGOS, expostas como ferramentas MCP via stdio."""

import json
import os
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path
from typing import Annotated, Any, Literal

import psycopg
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from psycopg.rows import dict_row
from pydantic import Field

ROOT = Path(__file__).resolve().parents[1]
HISTORICO = ROOT / "argos-analise" / "dados" / "argos.db"
SINAN = ROOT / "saida" / "arboviroses.db"
SNAPSHOT = ROOT / "frontend" / "data" / "sinan-recife-2026.json"
DOENCAS = {
    "dengue": "arbo_dengue",
    "zika": "arbo_zika",
    "chikungunya": "arbo_chikungunya",
}
ANO_SINAN = 2026
MUNICIPIO = "Recife"

mcp = FastMCP("ARGOS GeoVigilância")
LEITURA = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, openWorldHint=False
)
Distrito = Literal["I", "II", "III", "IV", "V", "VI", "VII", "VIII"]


def sqlite_leitura(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def chave_bairro(nome: str | None) -> str:
    texto = unicodedata.normalize("NFKD", nome or "")
    sem_acentos = "".join(letra for letra in texto if not unicodedata.combining(letra))
    return " ".join(sem_acentos.casefold().split())


def filtros_territorio(distrito: str | None, bairro: str | None) -> tuple[list[str], list]:
    conditions, params = [], []
    if distrito:
        conditions.append("base.ds = ?")
        params.append(distrito)
    if bairro:
        conditions.append("chave_bairro(base.bairro) = ?")
        params.append(chave_bairro(bairro))
    return conditions, params


@mcp.tool(annotations=LEITURA)
def indicadores_ovt(
    distrito: Distrito | None = None,
    bairro: Annotated[str, Field(max_length=100)] | None = None,
    ciclo: Annotated[int, Field(ge=1, le=12)] | None = None,
    agrupar_por: Literal["total", "distrito", "bairro", "ciclo"] = "total",
    raio_m: Literal[300, 400] | None = None,
    somente_observadas: bool = False,
    minimo_examinadas: Annotated[int, Field(ge=0, le=40000)] = 0,
    limite: Annotated[int, Field(ge=1, le=25)] = 12,
) -> dict[str, Any]:
    """Consulta ovos, OVTs distintas, leituras examinadas, IPO, IDO e IDV no histórico de 2026.

    Distrito usa I a VIII. Bairro usa o nome registrado nas leituras.
    raio_m compara distância à EDL mais próxima. Rankings de bairros usam IDV; ajuste
    minimo_examinadas para evitar amostras pequenas. As leituras imputadas entram por padrão.
    """
    conditions, params = filtros_territorio(distrito, bairro)
    if ciclo is not None:
        conditions.append("base.ciclos = ?")
        params.append(ciclo)
    if somente_observadas:
        conditions.append("base.n_ovos_imputado = 0")
    fields = {
        "total": None, "distrito": "base.ds", "bairro": "base.bairro", "ciclo": "base.ciclos"
    }
    field = fields[agrupar_por]
    selected = [f"{field} AS grupo"] if field else []
    groups = ["grupo"] if field else []
    if raio_m is not None:
        selected.append(
            "CASE WHEN p.dist_m IS NULL THEN 'Sem distância válida' "
            "WHEN p.dist_m <= ? THEN 'Dentro do raio' ELSE 'Fora do raio' END AS faixa"
        )
        groups.append("faixa")
        params.insert(0, raio_m)
    selected.extend([
        "COUNT(*) AS leituras",
        "COUNT(DISTINCT base.id_ovt) AS ovts_distintas",
        "COUNT(base.n_ovos) AS examinadas",
        "COUNT(CASE WHEN base.n_ovos > 0 THEN 1 END) AS positivas",
        "COALESCE(SUM(base.n_ovos), 0) AS ovos",
        "COALESCE(SUM(base.n_ovos_imputado), 0) AS leituras_imputadas",
        "MIN(base.dt_coleta) AS coleta_inicio",
        "MAX(base.dt_coleta) AS coleta_fim",
    ])
    sql = "SELECT " + ", ".join(selected) + " FROM ovt base"
    if raio_m is not None:
        sql += " LEFT JOIN ovt_proximidade p ON p.id_ovt = base.id_ovt"
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    if groups:
        sql += " GROUP BY " + ", ".join(groups)
    sql += " HAVING COUNT(base.n_ovos) >= ?"
    params.append(minimo_examinadas)
    if agrupar_por == "bairro":
        sql += " ORDER BY 1.0 * ovos / NULLIF(examinadas, 0) DESC, grupo"
    elif groups:
        sql += " ORDER BY " + ", ".join(groups)
    sql += " LIMIT ?"
    params.append(limite)
    with closing(sqlite_leitura(Path(os.getenv("ARGOS_MCP_HISTORICAL_DB", HISTORICO)))) as db:
        db.create_function("chave_bairro", 1, chave_bairro, deterministic=True)
        rows = [dict(row) for row in db.execute(sql, params)]
    for row in rows:
        a, p, o = row["examinadas"], row["positivas"], row["ovos"]
        row.update(
            ipo_pct=round(100 * p / a, 2) if a else None,
            ido=round(o / p, 2) if p else None,
            idv=round(o / a, 2) if a else None,
        )
    return {
        "fonte": "ARGOS · histórico de ovitrampas (argos.db)",
        "recorte": {
            "distrito": distrito, "bairro": bairro, "ciclo": ciclo,
            "raio_m": raio_m, "somente_observadas": somente_observadas,
            "agrupar_por": agrupar_por, "minimo_examinadas": minimo_examinadas,
        },
        "limite_resultados": limite,
        "dados": rows,
    }


@mcp.tool(annotations=LEITURA)
def resumo_edl(
    distrito: Distrito | None = None,
    bairro: Annotated[str, Field(max_length=100)] | None = None,
    por_distrito: bool = False,
) -> dict[str, Any]:
    """Conta locais e unidades de EDL no cadastro histórico e indica lacunas de data e posição."""
    conditions, params = filtros_territorio(distrito, bairro)
    sql = (
        "SELECT " + ("base.ds AS distrito, " if por_distrito else "")
        + "COUNT(*) AS locais, COALESCE(SUM(qtd_edl), 0) AS unidades_edl, "
        + "COUNT(CASE WHEN dt_instalacao IS NULL THEN 1 END) AS locais_sem_data, "
        + "COUNT(CASE WHEN lat IS NULL OR lon IS NULL THEN 1 END) AS locais_sem_coordenadas "
        + "FROM edl_local base"
    )
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    if por_distrito:
        sql += " GROUP BY base.ds ORDER BY base.ds_num"
    with closing(sqlite_leitura(Path(os.getenv("ARGOS_MCP_HISTORICAL_DB", HISTORICO)))) as db:
        db.create_function("chave_bairro", 1, chave_bairro, deterministic=True)
        rows = [dict(row) for row in db.execute(sql, params)]
    return {
        "fonte": "ARGOS · cadastro histórico de EDLs (argos.db)",
        "recorte": {"distrito": distrito, "bairro": bairro},
        "dados": rows,
    }


def serie_sinan(tabela: str) -> tuple[str, list[dict]]:
    query = (
        "SELECT substr(dt_notific, 1, 7) AS mes, COUNT(*) AS notificacoes, "
        "SUM(CASE WHEN caso_confirmado = 1 THEN 1 ELSE 0 END) AS confirmadas, "
        "MAX(dt_notific) AS ultima_notificacao "
        "FROM {tabela} WHERE nu_ano = {p} AND municipio_notificacao = {p} "
        "AND dt_notific >= {p} AND dt_notific < {p} {valida} GROUP BY 1 ORDER BY 1"
    )
    params = (ANO_SINAN, MUNICIPIO, f"{ANO_SINAN}-01-01", f"{ANO_SINAN + 1}-01-01")
    neon_url = os.getenv("ARGOS_MCP_NEON_URL")
    if neon_url:
        try:
            with psycopg.connect(neon_url, connect_timeout=4, row_factory=dict_row) as db:
                db.read_only = True
                db.execute("SET LOCAL statement_timeout = '4s'")
                rows = db.execute(query.format(tabela=f"public.{tabela}", p="%s", valida=""), params).fetchall()
            if rows:
                return "Sinan · Neon/PostgreSQL", rows
        except (psycopg.Error, ValueError):
            pass
    try:
        path = Path(os.getenv("ARGOS_SINAN_DB", SINAN))
        with closing(sqlite_leitura(path)) as db:
            sql = query.format(tabela=tabela, p="?", valida="AND date(dt_notific, '+0 days') = dt_notific")
            rows = [dict(row) for row in db.execute(sql, params)]
        if rows:
            return "Sinan · cópia SQLite do pipeline", rows
    except sqlite3.Error:
        pass
    return "", []


@mcp.tool(annotations=LEITURA)
def notificacoes_sinan(
    doenca: Literal["dengue", "zika", "chikungunya"] | None = None,
    mes: Annotated[int, Field(ge=1, le=12)] | None = None,
    por_mes: bool = False,
) -> dict[str, Any]:
    """Consulta notificações e casos confirmados de 2026 por doença e mês no município notificante Recife."""
    snapshot = None
    result = []
    for name in ([doenca] if doenca else DOENCAS):
        source, rows = serie_sinan(DOENCAS[name])
        captured = None
        if not source:
            if snapshot is None:
                path = Path(os.getenv("ARGOS_MCP_SINAN_SNAPSHOT", SNAPSHOT))
                snapshot = json.loads(path.read_text(encoding="utf-8"))
            data = snapshot["diseases"][name]
            rows = [
                {"mes": row["month"], "notificacoes": row["notified"],
                 "confirmadas": row["confirmed"], "ultima_notificacao": data["through"]}
                for row in data["months"]
            ]
            source = "Sinan · cópia pública agregada da API do Ministério da Saúde"
            captured = snapshot["capturedAt"]
        through = max((row["ultima_notificacao"] for row in rows), default=None)
        selected = [row for row in rows if mes is None or row["mes"] == f"{ANO_SINAN}-{mes:02d}"]
        item = {
            "doenca": name,
            "fonte": source,
            "ultima_notificacao_na_fonte": through,
            "extraido_em": captured,
            "meses_com_dados_no_recorte": len(selected),
            "notificacoes": sum(row["notificacoes"] for row in selected) if selected else None,
            "confirmadas": sum(row["confirmadas"] for row in selected) if selected else None,
        }
        if por_mes:
            item["serie"] = [
                {key: row[key] for key in ("mes", "notificacoes", "confirmadas")}
                for row in selected
            ]
        result.append(item)
    return {"ano": ANO_SINAN, "municipio_notificante": MUNICIPIO, "mes": mes, "dados": result}


if __name__ == "__main__":
    mcp.run(transport="stdio")
