"""Logs de falhas do pipeline, gravados em ./logs.

Cada arquivo de log tem o nome do arquivo de código onde o erro aconteceu e a
data, por exemplo:

    logs/arboviroses_2026-12-02.log
    logs/extract_2026-12-02.log

Erros do mesmo arquivo no mesmo dia vão para o mesmo log, um bloco por
ocorrência, com data/hora, onde aconteceu, a mensagem e o traceback.

Uso:
    from src.logs import registrar_erro, registrar_aviso, registrar_erros

    try:
        ...
    except Exception as erro:
        registrar_erro(erro, "extração da dengue")   # grava e segue

    @registrar_erros          # grava qualquer erro da função e o relança
    def minha_etapa(): ...

    registrar_aviso("3 unidades não encontradas no CNES")
"""
import functools
import inspect
import threading
import traceback
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parent.parent
PASTA_LOGS = RAIZ / "logs"
FUSO = ZoneInfo("America/Recife")

# As tasks do Prefect rodam em threads: evita dois blocos misturados no arquivo
_trava = threading.Lock()


def _do_projeto(caminho: str) -> bool:
    """Arquivo de código do projeto (e não do Python ou de uma biblioteca)."""
    caminho = Path(caminho).resolve()
    return RAIZ in caminho.parents and ".venv" not in caminho.parts \
        and "site-packages" not in caminho.parts


def _origem(erro: BaseException) -> traceback.FrameSummary | None:
    """Ponto do código do projeto mais próximo de onde o erro foi lançado.
    Um timeout dentro da biblioteca requests, por exemplo, aponta para a linha
    de src/arboviroses.py que fez a requisição."""
    quadros = traceback.extract_tb(erro.__traceback__)
    do_projeto = [q for q in quadros if _do_projeto(q.filename)]
    if do_projeto:
        return do_projeto[-1]
    return quadros[-1] if quadros else None


def _gravar(arquivo_origem: str, bloco: str) -> Path:
    agora = datetime.now(FUSO)
    nome = Path(arquivo_origem).stem if arquivo_origem else "desconhecido"
    caminho = PASTA_LOGS / f"{nome}_{agora:%Y-%m-%d}.log"
    with _trava:
        PASTA_LOGS.mkdir(parents=True, exist_ok=True)
        with open(caminho, "a", encoding="utf-8") as log:
            log.write(f"[{agora:%Y-%m-%d %H:%M:%S}] {bloco.rstrip()}\n{'-' * 80}\n")
    return caminho


def _traceback(erro: BaseException) -> str:
    """Traceback completo (incluindo erros encadeados), sem as linhas deste
    módulo, que só aparecem porque o decorador registrar_erros envolve a função."""
    este_arquivo = str(Path(__file__).resolve())
    texto = traceback.TracebackException.from_exception(erro)
    partes = []
    for bloco in texto.format():
        if f'File "{este_arquivo}"' in bloco:
            continue
        partes.append(bloco)
    return "".join(partes)


def registrar_erro(erro: BaseException, contexto: str | None = None) -> Path | None:
    """Grava o erro no log do arquivo onde ele aconteceu. Um mesmo erro só é
    gravado uma vez, mesmo que passe por várias funções que o registram."""
    if getattr(erro, "_registrado_em_log", False):
        return None
    origem = _origem(erro)
    onde = f"{Path(origem.filename).name}:{origem.lineno} em {origem.name}()" if origem else "?"
    linhas = [f"ERRO | {onde}"]
    if contexto:
        linhas.append(f"Contexto: {contexto}")
    linhas.append(f"{type(erro).__name__}: {erro}")
    linhas.append(_traceback(erro))
    caminho = _gravar(origem.filename if origem else "", "\n".join(linhas))
    try:
        erro._registrado_em_log = True
    except AttributeError:  # alguns tipos de exceção não aceitam atributos novos
        pass
    return caminho


def registrar_aviso(mensagem: str) -> Path:
    """Grava um aviso (algo que não interrompe o pipeline, mas merece
    atenção) no log do arquivo que chamou esta função."""
    chamador = inspect.stack()[1]
    onde = f"{Path(chamador.filename).name}:{chamador.lineno} em {chamador.function}()"
    return _gravar(chamador.filename, f"AVISO | {onde}\n{mensagem}")


def registrar_erros(funcao):
    """Decorador: grava no log qualquer erro que sair da função e o relança,
    para que o comportamento (e o Prefect) continue vendo a falha."""
    @functools.wraps(funcao)
    def envoltorio(*args, **kwargs):
        try:
            return funcao(*args, **kwargs)
        except Exception as erro:
            registrar_erro(erro, f"{funcao.__qualname__}()")
            raise
    return envoltorio
