"""Roda o pipeline completo (planilhas + arboviroses) uma vez, pelo Prefect.

Para rodar só uma parte ou subir o agendador, use flows.py:
    python flows.py arboviroses | planilhas | completo | agendar
"""
from flows import pipeline_completo


def main() -> None:
    pipeline_completo()


if __name__ == "__main__":
    main()
