# -*- coding: utf-8 -*-
"""
R11.2 — Estrutura de métricas futuras (preparada, NÃO executada sobre
planilhas vazias nem sobre sugestões da IA).

Guarda metodológica central: este módulo só calcula métricas quando as
anotações das DUAS avaliadoras humanas estiverem efetivamente preenchidas.
Enquanto qualquer lado estiver vazio, retorna ``nao_calculado`` com o
motivo — concordância IA×humano nunca é rotulada como Kappa entre
avaliadores humanos, e sugestões da IA nunca são usadas como gabarito.

Métricas preparadas:
- Kappa de Cohen (sentimento geral) entre avaliadora 1 e avaliadora 2,
  calculado ANTES da adjudicação, com matriz de confusão 4×4;
- resultados separados por estrato (representativa = avaliação principal,
  n=300; complementar = análise separada de casos difíceis, n=42);
- presença/ausência de aspecto por (id_humano, aspecto_canonico) e
  concordância de polaridade nas menções coincidentes (ABSA).

Precisão/recall/F1 e macro-F1 por aspecto sistema×gabarito consolidado,
e NDCG de rankings, pertencem à etapa posterior de avaliação do sistema
(contra o gabarito consolidado adjudicado) — ver protocolo_anotacao_ia.md.

Uso: python -X utf8 validacao/metricas_r112.py
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DIR_VALIDACAO = RAIZ / "validacao"

CLASSES = ("POSITIVO", "NEGATIVO", "NEUTRO", "INDETERMINADO")


def cohen_kappa(pares: list[tuple[str, str]]) -> float | None:
    """Kappa de Cohen puro (stdlib). ``None`` se n=0 ou só uma classe marginal
    torna o esperado degenerado sem variabilidade (kappa indefinido)."""
    n = len(pares)
    if n == 0:
        return None
    concordantes = sum(1 for a, b in pares if a == b)
    po = concordantes / n
    marg_a = Counter(a for a, _ in pares)
    marg_b = Counter(b for _, b in pares)
    pe = sum((marg_a[c] / n) * (marg_b[c] / n) for c in CLASSES)
    if pe >= 1.0:
        return None
    return (po - pe) / (1 - pe)


def matriz_confusao(pares, classes=CLASSES) -> dict:
    indice = {c: i for i, c in enumerate(classes)}
    matriz = [[0] * len(classes) for _ in classes]
    for a, b in pares:
        if a in indice and b in indice:
            matriz[indice[a]][indice[b]] += 1
    return {"classes": list(classes), "matriz_linha_av1_coluna_av2": matriz}


def _ler(nome: str):
    caminho = DIR_VALIDACAO / nome
    if not caminho.exists():
        return [], []
    with caminho.open(encoding="utf-8", newline="") as f:
        leitor = csv.DictReader(f)
        return leitor.fieldnames or [], list(leitor)


def _estratos() -> dict[str, str]:
    caminho = DIR_VALIDACAO / "mapeamento_interno.json"
    if not caminho.exists():
        return {}
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    return {m["id_humano"]: m.get("estrato", "") for m in dados}


def _pares_sentimento(linhas1, linhas2):
    por_id_1 = {r["id_humano"]: (r.get("sentimento_humano") or "").strip()
                for r in linhas1}
    pares, excluidos = [], {"sem_avaliadora_1": 0, "sem_avaliadora_2": 0}
    for linha2 in linhas2:
        hid = linha2["id_humano"]
        v2 = (linha2.get("sentimento_humano") or "").strip()
        v1 = por_id_1.get(hid, "")
        if not v1:
            excluidos["sem_avaliadora_1"] += 1
        elif not v2:
            excluidos["sem_avaliadora_2"] += 1
        else:
            pares.append((hid, v1, v2))
    return pares, excluidos


def calcular_metricas() -> dict:
    """Estrutura preparada: só calcula com as duas avaliadoras preenchidas."""
    _c1, linhas1 = _ler("anotacao_avaliadora_1_sentimento.csv")
    _c2, linhas2 = _ler("anotacao_avaliadora_2_sentimento.csv")
    _ca1, absa1 = _ler("anotacao_avaliadora_1_absa.csv")
    _ca2, absa2 = _ler("anotacao_avaliadora_2_absa.csv")
    estratos = _estratos()

    preenchidas1 = sum(1 for r in linhas1 if (r.get("sentimento_humano") or "").strip())
    preenchidas2 = sum(1 for r in linhas2 if (r.get("sentimento_humano") or "").strip())
    if not linhas1 or not linhas2 or preenchidas1 == 0 or preenchidas2 == 0:
        return {
            "status": "nao_calculado",
            "motivo": (
                "anotações humanas das duas avaliadoras ainda não concluídas; "
                "nenhuma métrica é calculada sobre planilhas vazias nem "
                "sobre sugestões da IA"),
            "preenchidas": {"avaliadora_1": preenchidas1,
                            "avaliadora_2": preenchidas2},
        }

    pares, excluidos = _pares_sentimento(linhas1, linhas2)
    resultado = {
        "status": "calculado_sobre_anotacoes_humanas_independentes",
        "nota_metodologica": (
            "Kappa calculado entre as duas avaliadoras ANTES da adjudicação; "
            "não é concordância IA×humano."),
        "excluidos": excluidos,
        "geral": {},
        "por_estrato": {},
    }
    for rotulo, subconjunto in (
            ("geral", pares),
            ("representativa", [p for p in pares if estratos.get(p[0]) == "representativa"]),
            ("complementar", [p for p in pares if estratos.get(p[0]) == "complementar"])):
        simplificados = [(v1, v2) for _hid, v1, v2 in subconjunto]
        bloco = {
            "n": len(simplificados),
            "kappa_cohen": cohen_kappa(simplificados),
            **matriz_confusao(simplificados),
        }
        if rotulo == "geral":
            resultado["geral"] = bloco
        else:
            resultado["por_estrato"][rotulo] = bloco

    # ABSA: presença por (id_humano, aspecto) e polaridade nas coincidentes.
    def presenca(linhas):
        pres = {}
        for r in linhas:
            if (r.get("aspecto_canonico") or "").strip():
                pres.setdefault(r["id_humano"], set()).add(
                    r["aspecto_canonico"].strip())
        return pres

    p1, p2 = presenca(absa1), presenca(absa2)
    if p1 or p2:
        ids = sorted(set(p1) | set(p2))
        concordam = sum(1 for i in ids if p1.get(i, set()) == p2.get(i, set()))
        resultado["absa_presenca_aspecto"] = {
            "avaliacoes_com_mencao_em_ao_menos_uma": len(ids),
            "conjuntos_de_aspectos_identicos": concordam,
            "nota": ("nível de presença por aspecto; polaridade por menção "
                     "coincidente é detalhada na etapa de avaliação contra "
                     "o gabarito consolidado"),
        }
    else:
        resultado["absa_presenca_aspecto"] = {
            "status": "nao_calculado",
            "motivo": "nenhuma menção ABSA preenchida pelas avaliadoras"}
    return resultado


def main() -> int:
    resultado = calcular_metricas()
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
