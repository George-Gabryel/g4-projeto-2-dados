"""Orquestração dos pipelines com o Prefect.

Flows:
    pipeline_arboviroses  APIs do Ministério da Saúde -> MongoDB -> Neon (backup SQLite)
    pipeline_planilhas    planilhas do bucket S3 -> SQLite/Neon
    pipeline_completo     os dois acima, em sequência

Uso:
    python flows.py                     roda o pipeline completo uma vez
    python flows.py arboviroses         roda só um flow (arboviroses | planilhas | completo)
    python flows.py agendar             sobe o agendador (ver AGENDAS abaixo); fica rodando

Os horários vêm do .env (CRON_ARBOVIROSES, CRON_PLANILHAS) e usam o fuso de
Recife. Para ver as execuções na interface do Prefect, rode `prefect server start`
em outro terminal e defina PREFECT_API_URL=http://127.0.0.1:4200/api.
"""
import os
import sys

from dotenv import load_dotenv
from prefect import flow, serve, task
from prefect.futures import wait
from prefect.schedules import Cron

import src.arbo_transform as arbo_transform
import src.arboviroses as arboviroses
import src.planilhas as planilhas
from src.logs import registrar_erros

load_dotenv()

FUSO = "America/Recife"
AGENDAS = {
    "arboviroses": os.getenv("CRON_ARBOVIROSES", "0 6 * * *"),  # todo dia às 06:00
    "planilhas": os.getenv("CRON_PLANILHAS", "0 5 * * *"),      # todo dia às 05:00
}


# Erros que não se resolvem tentando de novo: variável faltando no .env
# (RuntimeError), planilha inexistente no bucket (FileNotFoundError).
ERROS_SEM_RETRY = (RuntimeError, FileNotFoundError)


def repetir_se_temporario(task, task_run, state) -> bool:
    """retry_condition_fn do Prefect: só repete falhas que podem ser
    passageiras (rede, timeout, API fora do ar)."""
    try:
        state.result()
    except ERROS_SEM_RETRY:
        return False
    except Exception:
        return True
    return True


RETRY = {"retries": 2, "retry_delay_seconds": 60, "retry_condition_fn": repetir_se_temporario}


# ---------------------------------------------------------------------------
# Tasks: arboviroses
# ---------------------------------------------------------------------------
# A extração é idempotente (upsert por hash e controle de página no Mongo),
# então repetir uma task que falhou no meio é seguro.
@task(name="extrair-arbovirose", **RETRY, task_run_name="extrair-{doenca}")
@registrar_erros
def extrair_arbovirose(doenca: str) -> dict:
    return arboviroses.extrair(doenca)


@task(name="extrair-localidades-ibge", **RETRY)
@registrar_erros
def extrair_localidades() -> dict:
    return arboviroses.extrair_localidades()


@task(name="extrair-unidades-cnes", **RETRY)
@registrar_erros
def extrair_unidades() -> dict:
    return arboviroses.extrair_unidades()


@task(name="transformar-carregar-arbovirose", retries=1, retry_delay_seconds=30,
      retry_condition_fn=repetir_se_temporario, task_run_name="transformar-carregar-{doenca}")
@registrar_erros
def transformar_carregar_arbovirose(doenca: str) -> int:
    return arbo_transform.transformar_e_carregar(doenca)


# ---------------------------------------------------------------------------
# Tasks: planilhas
# ---------------------------------------------------------------------------
@task(name="planilha-ovitrampas", **RETRY)
@registrar_erros
def planilha_ovitrampas() -> None:
    planilhas.ovitrampas()


@task(name="planilha-edl-por-ds", **RETRY)
@registrar_erros
def planilha_edl_por_ds() -> None:
    planilhas.edl_por_ds()


@task(name="planilha-georreferenciamento", **RETRY)
@registrar_erros
def planilha_georreferenciamento() -> None:
    planilhas.georreferenciamento()


# ---------------------------------------------------------------------------
# Flows
# ---------------------------------------------------------------------------
def _falhas(futuros: dict) -> list[str]:
    """Nome das tasks que terminaram com erro."""
    return [nome for nome, futuro in futuros.items() if not futuro.state.is_completed()]


@flow(name="pipeline-arboviroses", log_prints=True)
@registrar_erros
def pipeline_arboviroses() -> dict:
    """Extrai as 3 APIs em paralelo, atualiza as referências (IBGE e CNES) e
    transforma/carrega cada doença no Neon.

    Se a extração de uma doença falhar, a transformação roda mesmo assim com o
    que já está no Mongo, e o flow termina como falho no fim para avisar."""
    extracoes = {f"extrair-{d}": extrair_arbovirose.submit(d) for d in arboviroses.DOENCAS}
    extracoes["localidades-ibge"] = extrair_localidades.submit()
    wait(list(extracoes.values()))

    # As unidades dependem das notificações recém-extraídas
    unidades = extrair_unidades.submit()
    wait([unidades])
    extracoes["unidades-cnes"] = unidades

    # Mesmo arquivo SQLite de backup para as 3 tabelas: carga em sequência
    arbo_transform.limpar_caches()
    cargas = {}
    for doenca in arbo_transform.APIS:
        futuro = transformar_carregar_arbovirose.submit(doenca)
        wait([futuro])
        cargas[f"carregar-{doenca}"] = futuro

    falhas = _falhas(extracoes) + _falhas(cargas)
    if falhas:
        raise RuntimeError(f"Etapas com erro: {', '.join(falhas)}")
    return {nome: f.result() for nome, f in {**extracoes, **cargas}.items()}


@flow(name="pipeline-planilhas", log_prints=True)
@registrar_erros
def pipeline_planilhas() -> None:
    """As três planilhas são independentes (arquivos e tabelas diferentes),
    então rodam em paralelo."""
    futuros = {
        "ovitrampas": planilha_ovitrampas.submit(),
        "edl-por-ds": planilha_edl_por_ds.submit(),
        "georreferenciamento": planilha_georreferenciamento.submit(),
    }
    wait(list(futuros.values()))
    falhas = _falhas(futuros)
    if falhas:
        raise RuntimeError(f"Planilhas com erro: {', '.join(falhas)}")


@flow(name="pipeline-completo", log_prints=True)
@registrar_erros
def pipeline_completo() -> None:
    """Roda os dois pipelines; a falha de um não impede o outro."""
    estados = {
        "planilhas": pipeline_planilhas(return_state=True),
        "arboviroses": pipeline_arboviroses(return_state=True),
    }
    falhas = [nome for nome, estado in estados.items() if not estado.is_completed()]
    if falhas:
        raise RuntimeError(f"Pipelines com erro: {', '.join(falhas)}")


def agendar() -> None:
    """Sobe um processo que executa os flows nos horários de AGENDAS. O
    pipeline completo fica disponível para execução manual pela interface."""
    serve(
        pipeline_arboviroses.to_deployment(
            name="arboviroses-diario", schedule=Cron(AGENDAS["arboviroses"], timezone=FUSO)),
        pipeline_planilhas.to_deployment(
            name="planilhas-diario", schedule=Cron(AGENDAS["planilhas"], timezone=FUSO)),
        pipeline_completo.to_deployment(name="completo-manual"),
    )


FLOWS = {"arboviroses": pipeline_arboviroses, "planilhas": pipeline_planilhas,
         "completo": pipeline_completo}

if __name__ == "__main__":
    comando = sys.argv[1] if len(sys.argv) > 1 else "completo"
    if comando == "agendar":
        agendar()
    elif comando in FLOWS:
        FLOWS[comando]()
    else:
        sys.exit(f"Uso: python flows.py [{' | '.join(FLOWS)} | agendar]")
