# -*- coding: utf-8 -*-
"""
R11.2 — Prepara as cópias independentes das duas avaliadoras e os gabaritos
consolidados (vazios), a partir da amostra R11.1.

Cada avaliadora recebe somente: id_humano, produto_ref, texto_avaliacao e as
colunas de resposta EM BRANCO. Nunca entram: sugestões da IA, previsões do
sistema, nota em estrelas, id_registro ou qualquer identificador original.

Idempotente e seguro: se um arquivo já existir com respostas preenchidas,
a preparação aborta (nada é sobrescrito) — refaça manualmente apenas com
consciência de que apaga anotações humanas.

Uso: python -X utf8 validacao/preparar_planilhas_r112.py
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DIR_VALIDACAO = RAIZ / "validacao"

COLUNAS_SENTIMENTO_AVALIADORA = [
    "id_humano", "produto_ref", "texto_avaliacao",
    "sentimento_humano", "confianca_avaliador", "observacao",
]
COLUNAS_ABSA_AVALIADORA = [
    "id_humano", "produto_ref", "texto_avaliacao", "id_mencao_humana",
    "aspecto_canonico", "trecho", "polaridade_humana", "tipo_mencao",
    "justificativa", "revisao_absa_concluida",
]
COLUNAS_SENTIMENTO_CONSOLIDADO = [
    "id_humano", "produto_ref", "texto_avaliacao", "estrato",
    "sentimento_avaliadora_1", "sentimento_avaliadora_2",
    "sentimento_final_consolidado", "confianca_final",
    "justificativa_criterio", "adjudicador", "data_adjudicacao",
    "observacao_adjudicacao",
]
COLUNAS_ABSA_CONSOLIDADO = [
    "id_humano", "produto_ref", "texto_avaliacao", "estrato",
    "id_mencao_consolidada", "aspecto_canonico", "trecho", "polaridade",
    "tipo_mencao", "justificativa", "origem_mencao",
    "decidido_em_adjudicacao", "observacao_adjudicacao",
]

COLUNAS_RESPOSTA_SENTIMENTO = ("sentimento_humano", "confianca_avaliador", "observacao")
COLUNAS_RESPOSTA_ABSA = ("id_mencao_humana", "aspecto_canonico", "trecho",
                         "polaridade_humana", "tipo_mencao", "justificativa",
                         "revisao_absa_concluida")


def ler_amostra() -> list[dict]:
    with (DIR_VALIDACAO / "amostra_absa.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _estrato_por_id() -> dict[str, str]:
    import json

    caminho = DIR_VALIDACAO / "mapeamento_interno.json"
    if not caminho.exists():
        return {}
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    return {m["id_humano"]: m.get("estrato", "") for m in dados}


def _tem_resposta(caminho: Path, colunas_resposta) -> bool:
    if not caminho.exists():
        return False
    with caminho.open(encoding="utf-8", newline="") as f:
        for linha in csv.DictReader(f):
            if any((linha.get(c) or "").strip() for c in colunas_resposta):
                return True
    return False


def escrever(caminho: Path, colunas: list[str], linhas: list[dict]) -> None:
    with caminho.open("w", encoding="utf-8", newline="") as f:
        escritor = csv.DictWriter(f, fieldnames=colunas)
        escritor.writeheader()
        for linha in linhas:
            escritor.writerow({c: linha.get(c, "") for c in colunas})


def preparar() -> list[str]:
    amostra = ler_amostra()
    estratos = _estrato_por_id()

    alvos = {}
    for numero in (1, 2):
        alvos[f"anotacao_avaliadora_{numero}_sentimento.csv"] = (
            COLUNAS_SENTIMENTO_AVALIADORA, COLUNAS_RESPOSTA_SENTIMENTO)
        alvos[f"anotacao_avaliadora_{numero}_absa.csv"] = (
            COLUNAS_ABSA_AVALIADORA, COLUNAS_RESPOSTA_ABSA)
    alvos["gabarito_consolidado_sentimento.csv"] = (
        COLUNAS_SENTIMENTO_CONSOLIDADO,
        ("sentimento_final_consolidado", "confianca_final"))
    alvos["gabarito_consolidado_absa.csv"] = (
        COLUNAS_ABSA_CONSOLIDADO,
        ("id_mencao_consolidada", "aspecto_canonico", "polaridade"))

    for nome, (_colunas, colunas_resposta) in alvos.items():
        if _tem_resposta(DIR_VALIDACAO / nome, colunas_resposta):
            raise SystemExit(
                f"ABORTADO: {nome} já contém respostas preenchidas; "
                "nada foi sobrescrito.")

    criados = []
    for numero in (1, 2):
        escrever(
            DIR_VALIDACAO / f"anotacao_avaliadora_{numero}_sentimento.csv",
            COLUNAS_SENTIMENTO_AVALIADORA,
            [{"id_humano": r["id_humano"], "produto_ref": r.get("produto_ref", ""),
              "texto_avaliacao": r.get("texto_avaliacao", "")} for r in amostra])
        # Uma linha-modelo em branco por avaliação (duplicar por menção).
        escrever(
            DIR_VALIDACAO / f"anotacao_avaliadora_{numero}_absa.csv",
            COLUNAS_ABSA_AVALIADORA,
            [{"id_humano": r["id_humano"], "produto_ref": r.get("produto_ref", ""),
              "texto_avaliacao": r.get("texto_avaliacao", "")} for r in amostra])
        criados += [f"anotacao_avaliadora_{numero}_sentimento.csv",
                    f"anotacao_avaliadora_{numero}_absa.csv"]

    escrever(
        DIR_VALIDACAO / "gabarito_consolidado_sentimento.csv",
        COLUNAS_SENTIMENTO_CONSOLIDADO,
        [{"id_humano": r["id_humano"], "produto_ref": r.get("produto_ref", ""),
          "texto_avaliacao": r.get("texto_avaliacao", ""),
          "estrato": estratos.get(r["id_humano"], "")} for r in amostra])
    escrever(
        DIR_VALIDACAO / "gabarito_consolidado_absa.csv",
        COLUNAS_ABSA_CONSOLIDADO,
        [{"id_humano": r["id_humano"], "produto_ref": r.get("produto_ref", ""),
          "texto_avaliacao": r.get("texto_avaliacao", ""),
          "estrato": estratos.get(r["id_humano"], "")} for r in amostra])
    criados += ["gabarito_consolidado_sentimento.csv",
                "gabarito_consolidado_absa.csv"]
    return criados


def main() -> int:
    criados = preparar()
    print(f"Planilhas R11.2 preparadas ({len(ler_amostra())} avaliações cada):")
    for nome in criados:
        print(" -", nome)
    return 0


if __name__ == "__main__":
    sys.exit(main())
