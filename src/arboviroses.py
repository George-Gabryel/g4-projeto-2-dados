"""Extração das notificações de arboviroses (zika, dengue e chikungunya) da API
de Dados Abertos do Ministério da Saúde para o MongoDB Atlas.

Cada doença vira uma coleção (zikavirus, dengue, chikungunya). O progresso da
paginação fica na coleção `controle_extracao`, um documento por doença:

- Coleção vazia (primeira execução): busca as páginas 1 a 5.
- Já tem dados: continua das páginas seguintes, 5 por execução.
- Se a última página veio incompleta (< limit), ela é buscada de novo na
  próxima execução, para pegar notificações novas que entraram nela.

A API não traz um identificador único da notificação, então o `_id` de cada
documento é um hash do conteúdo do registro: buscar a mesma página de novo
não duplica nada. Os registros são gravados como vieram da API (camada bruta).
"""
import hashlib
import json
import time
from datetime import datetime, timezone

import requests
from pymongo import UpdateOne

from src.logs import registrar_aviso, registrar_erro
from src.mongo import colecao

URL_BASE = "https://apidadosabertos.saude.gov.br/arboviroses"
DOENCAS = ("zikavirus", "dengue", "chikungunya")

FILTROS = {"nu_ano": "2026", "id_municip": "261160"}  # 261160 = Recife
LIMITE = 100  # itens por página (a API aceita até 1000)
PAGINAS_POR_EXECUCAO = 5
COLECAO_CONTROLE = "controle_extracao"
COLECAO_UNIDADES = "ref_cnes_unidades"  # cache dos estabelecimentos consultados no CNES
COLECAO_UFS = "ref_ibge_ufs"                # UFs do IBGE (código de 2 dígitos)
COLECAO_MUNICIPIOS = "ref_ibge_municipios"  # municípios do IBGE (código de 6 dígitos, como no Sinan)
URL_IBGE = "https://servicodados.ibge.gov.br/api/v1/localidades"

TENTATIVAS = 4
TIMEOUT_S = 60


def buscar_pagina(doenca: str, pagina: int) -> list[dict]:
    """Baixa uma página da API, com algumas tentativas em caso de erro/timeout."""
    params = {**FILTROS, "limit": LIMITE, "offset": (pagina - 1) * LIMITE, "pagina": pagina}
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            resposta = requests.get(f"{URL_BASE}/{doenca}", params=params,
                                    headers={"accept": "application/json"}, timeout=TIMEOUT_S)
            resposta.raise_for_status()
            return resposta.json().get(doenca, [])
        except (requests.RequestException, ValueError) as erro:
            if tentativa == TENTATIVAS:
                raise
            espera = 5 * tentativa
            print(f"  {doenca} p.{pagina}: falhou ({erro}); tentando de novo em {espera}s")
            registrar_aviso(f"{doenca} página {pagina}: tentativa {tentativa} falhou "
                            f"({type(erro).__name__}: {erro}); nova tentativa em {espera}s")
            time.sleep(espera)
    return []


def _id_registro(registro: dict) -> str:
    """Hash estável do conteúdo do registro, usado como _id no Mongo."""
    texto = json.dumps(registro, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(texto.encode("utf-8")).hexdigest()


def gravar(doenca: str, registros: list[dict], pagina: int) -> int:
    """Upsert dos registros na coleção da doença. Devolve quantos eram novos."""
    if not registros:
        return 0
    agora = datetime.now(timezone.utc)
    operacoes = [
        UpdateOne(
            {"_id": _id_registro(r)},
            {"$set": {**r, "_pagina": pagina, "_extraido_em": agora}},
            upsert=True,
        )
        for r in registros
    ]
    return colecao(doenca).bulk_write(operacoes, ordered=False).upserted_count


def _primeira_pagina(doenca: str) -> int:
    """De qual página começar nesta execução."""
    controle = colecao(COLECAO_CONTROLE).find_one({"_id": doenca})
    if not controle or colecao(doenca).estimated_document_count() == 0:
        return 1
    if controle["registros_ultima_pagina"] < LIMITE:
        return controle["ultima_pagina"]  # página incompleta: pode ter recebido dados novos
    return controle["ultima_pagina"] + 1


def extrair(doenca: str, paginas: int = PAGINAS_POR_EXECUCAO) -> dict:
    """Busca `paginas` páginas a partir de onde a última execução parou."""
    inicio = _primeira_pagina(doenca)
    ultima, qtd_ultima, recebidos, novos = None, 0, 0, 0

    for pagina in range(inicio, inicio + paginas):
        registros = buscar_pagina(doenca, pagina)
        if not registros:
            print(f"  {doenca} p.{pagina}: vazia, fim dos dados por enquanto")
            break
        n_novos = gravar(doenca, registros, pagina)
        ultima, qtd_ultima = pagina, len(registros)
        recebidos += len(registros)
        novos += n_novos
        print(f"  {doenca} p.{pagina}: {len(registros)} registros ({n_novos} novos)")
        if len(registros) < LIMITE:
            break  # última página disponível

    if ultima is not None:
        colecao(COLECAO_CONTROLE).update_one(
            {"_id": doenca},
            {"$set": {"ultima_pagina": ultima, "registros_ultima_pagina": qtd_ultima,
                      "filtros": FILTROS, "limit": LIMITE,
                      "atualizado_em": datetime.now(timezone.utc)}},
            upsert=True,
        )
    return {"doenca": doenca, "paginas": f"{inicio}-{ultima}" if ultima else "-",
            "recebidos": recebidos, "novos": novos,
            "total_no_banco": colecao(doenca).count_documents({})}


def buscar_unidade(cnes: str) -> dict:
    """Dados do estabelecimento no CNES. Código inexistente vira
    {"encontrado": False}, para não consultar de novo a cada execução."""
    url = f"https://apidadosabertos.saude.gov.br/cnes/estabelecimentos/{cnes}"
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            resposta = requests.get(url, headers={"accept": "application/json"}, timeout=TIMEOUT_S)
            if resposta.status_code == 404:
                return {"encontrado": False}
            resposta.raise_for_status()
            return {"encontrado": True, **resposta.json()}
        except (requests.RequestException, ValueError) as erro:
            if tentativa == TENTATIVAS:
                raise
            registrar_aviso(f"CNES {cnes}: tentativa {tentativa} falhou ({type(erro).__name__}: {erro})")
            time.sleep(5 * tentativa)
    return {"encontrado": False}


def extrair_unidades() -> dict:
    """Consulta no CNES as unidades notificadoras (id_unidade) que aparecem nas
    notificações e ainda não estão na coleção de referência. Rodar de novo só
    busca as unidades novas."""
    codigos = set()
    for doenca in DOENCAS:
        codigos |= {str(c).strip() for c in colecao(doenca).distinct("id_unidade") if c}
    codigos -= {"nan", "None", ""}
    ja_salvos = set(colecao(COLECAO_UNIDADES).distinct("_id"))
    faltando = sorted(codigos - ja_salvos)
    print(f"Unidades no CNES: {len(codigos)} nas notificações, {len(faltando)} para consultar")

    erros = 0
    for cnes in faltando:
        try:
            dados = buscar_unidade(cnes)
        except Exception as erro:
            print(f"  CNES {cnes}: falhou ({erro}); fica para a próxima execução")
            registrar_erro(erro, f"consulta da unidade {cnes} no CNES (fica para a próxima execução)")
            erros += 1
            continue
        colecao(COLECAO_UNIDADES).replace_one(
            {"_id": cnes}, {**dados, "_extraido_em": datetime.now(timezone.utc)}, upsert=True)
        if not dados["encontrado"]:
            print(f"  CNES {cnes}: não encontrado na API")
            registrar_aviso(f"Unidade {cnes} não encontrada na API do CNES; fica com o código")
    return {"unidades": len(codigos), "consultadas": len(faltando) - erros, "erros": erros}


def _baixar_json(url: str):
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            resposta = requests.get(url, timeout=TIMEOUT_S)
            resposta.raise_for_status()
            return resposta.json()
        except (requests.RequestException, ValueError) as erro:
            if tentativa == TENTATIVAS:
                raise
            registrar_aviso(f"{url}: tentativa {tentativa} falhou ({type(erro).__name__}: {erro})")
            time.sleep(5 * tentativa)


def extrair_localidades(forcar: bool = False) -> dict:
    """Baixa do IBGE a lista de UFs e de municípios (uma chamada cada) para as
    coleções de referência. Só baixa se a coleção estiver vazia (ou forcar=True),
    já que essas tabelas quase nunca mudam.

    O Sinan usa o código do município com 6 dígitos (sem o dígito
    verificador do IBGE): 2611606 -> 261160."""
    agora = datetime.now(timezone.utc)
    resumo = {}

    if forcar or colecao(COLECAO_UFS).estimated_document_count() == 0:
        ufs = _baixar_json(f"{URL_IBGE}/estados")
        colecao(COLECAO_UFS).bulk_write([
            UpdateOne({"_id": str(uf["id"])},
                      {"$set": {"nome": uf["nome"], "sigla": uf["sigla"],
                                "regiao": uf["regiao"]["nome"], "_extraido_em": agora}},
                      upsert=True)
            for uf in ufs])
        resumo["ufs"] = len(ufs)

    if forcar or colecao(COLECAO_MUNICIPIOS).estimated_document_count() == 0:
        municipios = _baixar_json(f"{URL_IBGE}/municipios")
        operacoes = []
        for m in municipios:
            uf = (m.get("microrregiao") or {}).get("mesorregiao", {}).get("UF")                 or (m.get("regiao-imediata") or {}).get("regiao-intermediaria", {}).get("UF") or {}
            operacoes.append(UpdateOne(
                {"_id": str(m["id"])[:6]},
                {"$set": {"nome": m["nome"], "id_ibge": m["id"], "uf_sigla": uf.get("sigla"),
                          "_extraido_em": agora}},
                upsert=True))
        colecao(COLECAO_MUNICIPIOS).bulk_write(operacoes, ordered=False)
        resumo["municipios"] = len(municipios)

    print(f"Localidades do IBGE: {resumo or 'já estavam no banco'}")
    return resumo


def extrair_todas() -> list[dict]:
    resumo = []
    for doenca in DOENCAS:
        print(f"Extraindo {doenca}...")
        try:
            resumo.append(extrair(doenca))
        except Exception as erro:  # uma API fora do ar não impede as outras
            print(f"  ERRO em {doenca}: {erro}")
            registrar_erro(erro, f"extração de {doenca}")
            resumo.append({"doenca": doenca, "erro": str(erro)})
    try:
        resumo.append(extrair_localidades())
    except Exception as erro:
        print(f"  ERRO nas localidades do IBGE: {erro}")
        registrar_erro(erro, "extração das localidades do IBGE")
        resumo.append({"localidades": "erro", "erro": str(erro)})
    try:
        resumo.append(extrair_unidades())
    except Exception as erro:
        print(f"  ERRO nas unidades do CNES: {erro}")
        registrar_erro(erro, "extração das unidades do CNES")
        resumo.append({"unidades": "erro", "erro": str(erro)})
    return resumo


if __name__ == "__main__":
    for linha in extrair_todas():
        print(linha)
