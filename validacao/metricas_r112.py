# -*- coding: utf-8 -*-
"""
R11.2 (correção C1/C2/C3) — Concordância entre avaliadoras e avaliação do
sistema contra o gabarito humano adjudicado.

GUARDAS METODOLÓGICAS (invioláveis):
- Gates independentes por estrato: as métricas dos 300 principais só são
  liberadas com os 300 completos/válidos nas duas avaliadoras; as dos 42
  complementares, só com os 42. Preenchimento parcial gera status
  ``parcial``/``nao_calculado`` com pendências por estrato — nunca um
  número de estrato incompleto como definitivo, e os estratos nunca se
  misturam.
- ABSA exige revisão explícita por avaliação (``revisao_absa_concluida``
  = ``sim``) em cada avaliadora: revisão concluída sem menções é válida;
  ausência dessa confirmação bloqueia o ABSA mesmo sem nenhuma menção.
  Completude de sentimento NÃO substitui a revisão ABSA explícita.
- As sugestões da IA (``anotacao_ia_*.csv``) jamais são lidas aqui nem
  usadas como gabarito; concordância IA×humano jamais é rotulada como
  Kappa entre avaliadores humanos.
- A avaliação do sistema compara SOMENTE as previsões congeladas
  (``previsoes_*_sistema.csv``, integridade por hash) com o gabarito
  consolidado adjudicado. Sem gabarito completo/adjudicado, bloqueia.

UNIDADES E FÓRMULAS (resumo; texto completo em protocolo_anotacao_ia.md):
- Sentimento (concordância): unidade = avaliação (1 par/avaliadora).
  Kappa de Cohen não ponderado nas 4 classes, por estrato (300/42).
- ABSA presença: unidade = (avaliação × aspecto canônico do produto).
  Binário presente/ausente por avaliadora; vários menções colapsam em
  "presente" SÓ nesta camada. Kappa por aspecto e por estrato, com
  contagens ambos-presentes/só-uma/ambos-ausentes como denominadores.
- ABSA polaridade: unidade = (avaliação × aspecto) com menção nas DUAS
  avaliadoras. Polaridade agregada por avaliadora-aspecto: única →
  ela mesma; >1 distintas → ``misto``. Kappa multiclasse sobre as
  categorias (positivo, negativo, neutro, indeterminado, misto).
  Tipo de menção e multiplicidade são concordâncias descritivas
  (taxa de conjuntos/tamanhos idênticos), não Kappa.
- Sistema×gabarito sentimento: precisão/recall/F1 por classe e macro-F1
  (média dos F1 das 4 classes; denominador zero → métrica 0, com suporte
  reportado), matriz gold×pred, por estrato.
- Sistema×gabarito ABSA: correspondência 1-para-1 de menções exigindo
  mesmo id_humano, aspecto e polaridade (greedy determinístico); P/R/F1
  por aspecto e macro-F1 sobre a união de aspectos gold∪pred.

Uso: python -X utf8 validacao/metricas_r112.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DIR_VALIDACAO = RAIZ / "validacao"
sys.path.insert(0, str(DIR_VALIDACAO))

CLASSES = ("POSITIVO", "NEGATIVO", "NEUTRO", "INDETERMINADO")
POLARIDADES = ("positivo", "negativo", "neutro", "indeterminado")
CATEGORIAS_POLARIDADE = POLARIDADES + ("misto",)
TIPOS_MENCAO = ("explicita", "implicita")
ORIGENS_MENCAO_CONSOLIDADA = ("avaliadora_1", "avaliadora_2", "ambas", "adjudicacao")
def _norm(texto: str) -> str:
    return (texto or "").replace("\r\n", "\n").replace("\r", "\n")


# ---------------------------------------------------------------------------
# Estatística básica
# ---------------------------------------------------------------------------

def cohen_kappa(pares, classes=None):
    """Kappa de Cohen não ponderado. ``classes`` define o espaço de rótulos
    para as marginais; sem ele, usa a união observada. Retorna ``None``
    quando n=0 ou pₑ≥1 (sem variabilidade — Kappa indefinido, não zero)."""
    n = len(pares)
    if n == 0:
        return None
    rotulos = tuple(classes) if classes else tuple(
        sorted({a for a, _ in pares} | {b for _, b in pares}))
    po = sum(1 for a, b in pares if a == b) / n
    marg_a = Counter(a for a, _ in pares)
    marg_b = Counter(b for _, b in pares)
    pe = sum((marg_a[c] / n) * (marg_b[c] / n) for c in rotulos)
    if pe >= 1.0:
        return None
    return (po - pe) / (1 - pe)


def matriz_confusao(pares, classes=CLASSES, linhas="gold_ou_avaliadora_1"):
    indice = {c: i for i, c in enumerate(classes)}
    matriz = [[0] * len(classes) for _ in classes]
    for a, b in pares:
        if a in indice and b in indice:
            matriz[indice[a]][indice[b]] += 1
    return {"classes": list(classes), "linhas": linhas,
            "matriz": matriz}


def _prf(tp: int, fp: int, fn: int) -> dict:
    precisao = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precisao * recall / (precisao + recall)
          if (precisao + recall) else 0.0)
    return {"precisao": precisao, "recall": recall, "f1": f1,
            "tp": tp, "fp": fp, "fn": fn}


# ---------------------------------------------------------------------------
# Auditoria de completude/validação (gate C3)
# ---------------------------------------------------------------------------

def auditar_rotulos_sentimento(linhas, ids_esperados, coluna="sentimento_humano"):
    """Pendências de uma planilha de sentimento: faltantes (esperado sem
    rótulo válido), duplicados, inválidos e extras."""
    contagem = Counter(r.get("id_humano", "") for r in linhas)
    duplicados = sorted(i for i, c in contagem.items() if c > 1)
    esperado = set(ids_esperados)
    invalidos, preenchidos_validos = [], set()
    for r in linhas:
        valor = (r.get(coluna) or "").strip()
        if not valor:
            continue
        if valor not in CLASSES:
            invalidos.append({"id_humano": r.get("id_humano", ""), "valor": valor})
        elif r.get("id_humano") in esperado:
            preenchidos_validos.add(r["id_humano"])
    return {
        "esperados": len(ids_esperados),
        "respondidos_validos": len(preenchidos_validos),
        "faltantes": sorted(esperado - preenchidos_validos),
        "duplicados": duplicados,
        "invalidos": invalidos,
        "extras": sorted(set(contagem) - esperado),
    }


def _auditoria_limpa(aud: dict) -> bool:
    return not (aud["faltantes"] or aud["duplicados"] or aud["invalidos"]
                or aud["extras"])


def validar_mencoes_absa(linhas, por_id_amostra, catalogo):
    """Erros de menções ABSA preenchidas (avaliadora ou consolidado):
    ID válido, aspecto do produto, polaridade/tipo válidos, trecho literal,
    justificativa em implícita e id_mencao único/não vazio."""
    erros, mencoes_vistas = [], set()
    for r in linhas:
        if "revisao_absa_concluida" in r:
            rev = (r.get("revisao_absa_concluida") or "").strip()
            if rev not in ("", "sim", "nao"):
                erros.append(
                    f"{r.get('id_humano', '')}: revisao_absa_concluida inválida {rev!r}")
        aspecto = (r.get("aspecto_canonico") or "").strip()
        if not aspecto:
            continue
        hid = r.get("id_humano", "")
        registro = por_id_amostra.get(hid)
        if registro is None:
            erros.append(f"{hid or '?'}: id_humano inexistente na amostra")
            continue
        id_mencao = (r.get("id_mencao_humana") or r.get("id_mencao_consolidada") or "").strip()
        if not id_mencao:
            erros.append(f"{hid}: menção {aspecto!r} sem id de menção")
        elif id_mencao in mencoes_vistas:
            erros.append(f"{hid}: id_mencao duplicado {id_mencao!r}")
        mencoes_vistas.add(id_mencao)
        produto = registro.get("produto_ref", "")
        if aspecto not in catalogo.get(produto, {}):
            erros.append(f"{hid}: aspecto {aspecto!r} fora do catálogo de {produto}")
        trecho = _norm(r.get("trecho") or "")
        if not trecho.strip():
            erros.append(f"{hid}: menção {aspecto!r} sem trecho")
        elif trecho not in _norm(registro.get("texto_avaliacao", "")):
            erros.append(f"{hid}: trecho não consta literalmente no texto")
        col_pol = "polaridade" if "polaridade" in r else "polaridade_humana"
        if (r.get(col_pol) or "").strip() not in POLARIDADES:
            erros.append(f"{hid}: polaridade inválida {(r.get(col_pol) or '')!r}")
        tipo = (r.get("tipo_mencao") or "").strip()
        if tipo not in TIPOS_MENCAO:
            erros.append(f"{hid}: tipo_mencao inválido {tipo!r}")
        elif tipo == "implicita" and not (r.get("justificativa") or "").strip():
            erros.append(f"{hid}: menção implícita de {aspecto!r} sem justificativa")
    return erros


def auditar_revisao_absa(linhas, ids_esperados):
    """Revisão ABSA explícita por avaliação: ``sim`` = revisada (com ou sem
    menções). Pendentes = esperado sem nenhum ``sim``; conflitos = ``sim``
    e ``nao`` no mesmo id; inválidos = valor fora de {sim, nao, vazio}."""
    valores = defaultdict(set)
    invalidos = []
    for r in linhas:
        hid = r.get("id_humano", "")
        rev = (r.get("revisao_absa_concluida") or "").strip()
        if rev not in ("", "sim", "nao"):
            invalidos.append({"id_humano": hid, "valor": rev})
        elif rev:
            valores[hid].add(rev)
    esperado = set(ids_esperados)
    return {
        "esperados": len(ids_esperados),
        "revisados_sim": len([i for i in esperado if "sim" in valores.get(i, set())]),
        "pendentes_sem_confirmacao": sorted(
            i for i in esperado if "sim" not in valores.get(i, set())),
        "conflitos_sim_e_nao": sorted(
            i for i in esperado if valores.get(i) == {"sim", "nao"}),
        "invalidos": invalidos,
        "extras": sorted(set(valores) - esperado),
    }


def _revisao_limpa(aud: dict) -> bool:
    return not (aud["pendentes_sem_confirmacao"] or aud["conflitos_sim_e_nao"]
                or aud["invalidos"] or aud["extras"])


def avaliar_liberacao_por_estrato(sent1, sent2, absa1, absa2, amostra,
                                  estratos, por_id, catalogo):
    """Gate independente por estrato (função pura, testável com fixtures).

    Sentimento de um estrato é liberado só com os dois rótulos completos/
    válidos naquele estrato. ABSA do estrato exige adicionalmente:
    revisão explícita ``sim`` para todos os ids do estrato nas duas
    avaliadoras e zero erros de validação de menções naquele estrato."""
    ids_por_estrato = {
        e: [r["id_humano"] for r in amostra if estratos.get(r["id_humano"]) == e]
        for e in ("representativa", "complementar")}
    erros1 = validar_mencoes_absa(absa1, por_id, catalogo)
    erros2 = validar_mencoes_absa(absa2, por_id, catalogo)
    liberacao = {}
    for estrato, ids_e in ids_por_estrato.items():
        conjunto = set(ids_e)
        # audita SOMENTE as linhas deste estrato (IDs do outro estrato
        # nunca contam como extras nem entram nas contagens)
        aud_s1 = auditar_rotulos_sentimento(
            [r for r in sent1 if r.get("id_humano") in conjunto], ids_e)
        aud_s2 = auditar_rotulos_sentimento(
            [r for r in sent2 if r.get("id_humano") in conjunto], ids_e)
        rev1 = auditar_revisao_absa(
            [r for r in absa1 if r.get("id_humano") in conjunto], ids_e)
        rev2 = auditar_revisao_absa(
            [r for r in absa2 if r.get("id_humano") in conjunto], ids_e)
        erros_e = [e for e in erros1 + erros2
                   if e.split(":", 1)[0].strip() in conjunto]
        sent_ok = _auditoria_limpa(aud_s1) and _auditoria_limpa(aud_s2)
        absa_ok = bool(sent_ok and _revisao_limpa(rev1) and _revisao_limpa(rev2)
                       and not erros_e)
        liberacao[estrato] = {
            "n": len(ids_e),
            "sentimento_liberado": sent_ok,
            "absa_liberado": absa_ok,
            "auditoria_sentimento": {"avaliadora_1": aud_s1, "avaliadora_2": aud_s2},
            "auditoria_revisao_absa": {"avaliadora_1": rev1, "avaliadora_2": rev2},
            "erros_absa": erros_e,
        }
    return liberacao


# ---------------------------------------------------------------------------
# Concordância de sentimento (definitiva apenas com gate limpo)
# ---------------------------------------------------------------------------

def concordancia_sentimento(linhas1, linhas2, estratos, ids_esperados):
    """Kappa por estrato entre avaliadoras. Pressupõe auditoria limpa
    (ver ``calcular_metricas``); aqui apenas calcula, com n por estrato."""
    por_id_1 = {r["id_humano"]: (r.get("sentimento_humano") or "").strip()
                for r in linhas1}
    pares = [(r["id_humano"], por_id_1.get(r["id_humano"], ""),
              (r.get("sentimento_humano") or "").strip())
             for r in linhas2 if r.get("id_humano") in ids_esperados]
    resultado = {}
    for estrato in ("representativa", "complementar"):
        subconjunto = [(a, b) for hid, a, b in pares if estratos.get(hid) == estrato]
        resultado[estrato] = {
            "n": len(subconjunto),
            "kappa_cohen": cohen_kappa(subconjunto, CLASSES),
            **matriz_confusao(subconjunto, CLASSES),
        }
    return resultado


# ---------------------------------------------------------------------------
# Concordância ABSA (C2): presença por aspecto + polaridade agregada
# ---------------------------------------------------------------------------

def agregar_polaridade(mencoes) -> str:
    """Polaridade agregada de um (avaliação × aspecto) numa avaliadora:
    uma polaridade distinta → ela mesma; mais de uma → ``misto``."""
    distintas = {
        (m.get("polaridade_humana") or m.get("polaridade") or "").strip()
        for m in mencoes}
    if len(distintas) == 1:
        return next(iter(distintas))
    return "misto"


def _agrupar_mencoes(linhas):
    grupos = defaultdict(list)
    for r in linhas:
        aspecto = (r.get("aspecto_canonico") or "").strip()
        if aspecto:
            grupos[(r["id_humano"], aspecto)].append(r)
    return grupos


def concordancia_absa(absa1, absa2, amostra, estratos, catalogo):
    """Concordância ABSA formal (ver docstring do módulo):
    - presença: unidade (avaliação × aspecto do produto), Kappa binário
      por aspecto, denominador = avaliações do estrato cujo produto tem
      o aspecto (inclui ambos-ausentes, reportados separadamente);
    - polaridade: só unidades presentes nas DUAS avaliadoras; Kappa
      multiclasse sobre polaridade agregada (misto incluso), por aspecto;
    - tipo/multiplicidade: taxas descritivas de igualdade de conjuntos
      de tipos e de contagens, sobre as mesmas unidades coincidentes;
      NÃO são Kappa.
    Pressupõe menções validadas e sentimento completo (gate do chamador).
    """
    por_id = {r["id_humano"]: r for r in amostra}
    g1, g2 = _agrupar_mencoes(absa1), _agrupar_mencoes(absa2)
    resultado = {}
    for estrato in ("representativa", "complementar"):
        linhas_estrato = [r for r in amostra if estratos.get(r["id_humano"]) == estrato]
        aspectos_do_estrato = sorted({
            aspecto for r in linhas_estrato
            for aspecto in catalogo.get(r.get("produto_ref", ""), {})})
        por_aspecto, pares_presenca_agregados = {}, []
        for aspecto in aspectos_do_estrato:
            avaliacoes = [r for r in linhas_estrato
                          if aspecto in catalogo.get(r.get("produto_ref", ""), {})]
            pares_presenca, pares_polaridade = [], []
            ambos_presentes = so_av1 = so_av2 = ambos_ausentes = 0
            tipos_iguais = contagens_iguais = 0
            divergencias = Counter()
            for reg in avaliacoes:
                chave = (reg["id_humano"], aspecto)
                m1, m2 = g1.get(chave, []), g2.get(chave, [])
                p1, p2 = bool(m1), bool(m2)
                pares_presenca.append((("presente" if p1 else "ausente"),
                                       ("presente" if p2 else "ausente")))
                if p1 and p2:
                    ambos_presentes += 1
                    par_pol = (agregar_polaridade(m1), agregar_polaridade(m2))
                    pares_polaridade.append(par_pol)
                    if par_pol[0] != par_pol[1]:
                        divergencias[par_pol] += 1
                    if ({(m.get("tipo_mencao") or "").strip() for m in m1}
                            == {(m.get("tipo_mencao") or "").strip() for m in m2}):
                        tipos_iguais += 1
                    if len(m1) == len(m2):
                        contagens_iguais += 1
                elif p1:
                    so_av1 += 1
                elif p2:
                    so_av2 += 1
                else:
                    ambos_ausentes += 1
            pares_presenca_agregados += pares_presenca
            n_coincidentes = len(pares_polaridade)
            por_aspecto[aspecto] = {
                "produto_avaliacoes_n": len(avaliacoes),
                "presenca": {
                    "ambos_presentes": ambos_presentes,
                    "so_avaliadora_1": so_av1,
                    "so_avaliadora_2": so_av2,
                    "ambos_ausentes": ambos_ausentes,
                    "kappa_cohen": cohen_kappa(pares_presenca, ("presente", "ausente")),
                },
                "polaridade_sobre_coincidentes": {
                    "denominador_coincidentes": n_coincidentes,
                    "concordantes": sum(1 for a, b in pares_polaridade if a == b),
                    "kappa_cohen": cohen_kappa(pares_polaridade, CATEGORIAS_POLARIDADE)
                    if n_coincidentes else None,
                    "divergencias": [
                        {"avaliadora_1": a, "avaliadora_2": b, "n": c}
                        for (a, b), c in sorted(divergencias.items())],
                    "taxa_tipos_iguais_descritiva": (
                        tipos_iguais / n_coincidentes if n_coincidentes else None),
                    "taxa_multiplicidade_igual_descritiva": (
                        contagens_iguais / n_coincidentes if n_coincidentes else None),
                },
            }
        resultado[estrato] = {
            "n_avaliacoes": len(linhas_estrato),
            "por_aspecto": por_aspecto,
            "agregado_presenca_todas_unidades_secundario": {
                "nota": ("Kappa sobre todas as unidades avaliação×aspecto; "
                         "secundário porque mistura prevalências — use "
                         "o Kappa por aspecto como primário"),
                "n_unidades": len(pares_presenca_agregados),
                "kappa_cohen": cohen_kappa(
                    pares_presenca_agregados, ("presente", "ausente")),
            },
        }
    return resultado


# ---------------------------------------------------------------------------
# Macro-F1 do sistema × gabarito consolidado (C1)
# ---------------------------------------------------------------------------

def macro_f1_sentimento(ouro: dict, predito: dict, ids) -> dict:
    """ouro/predito: id_humano -> classe (POSITIVO/NEGATIVO/NEUTRO/INDETERMINADO).
    Precisão/recall/F1 por classe (denominador zero → 0.0), macro-F1 =
    média dos F1 das 4 classes, matriz linhas=ouro × colunas=predito."""
    ids = list(ids)
    pares = [(ouro[i], predito[i]) for i in ids]
    por_classe = {}
    for classe in CLASSES:
        tp = sum(1 for g, p in pares if g == classe == p)
        fp = sum(1 for g, p in pares if g != classe and p == classe)
        fn = sum(1 for g, p in pares if g == classe and p != classe)
        por_classe[classe] = {**_prf(tp, fp, fn),
                              "suporte_ouro": tp + fn, "n_predito": tp + fp}
    macro = sum(v["f1"] for v in por_classe.values()) / len(CLASSES)
    return {"n": len(ids), "por_classe": por_classe, "macro_f1": macro,
            **matriz_confusao(pares, CLASSES)}


def _chave_mencao_gold(r):
    return (r.get("id_humano", ""), (r.get("aspecto_canonico") or "").strip(),
            (r.get("polaridade") or "").strip().lower())


def _chave_mencao_pred(r):
    return (r.get("id_humano", ""), (r.get("aspecto_canonico") or "").strip(),
            (r.get("sentimento_automatico") or "").strip().lower())


def casar_mencoes_absa(gold_rows, pred_rows):
    """Correspondência 1-para-1 greedy determinístico: uma predição só casa
    uma menção do gabarito com mesmo (id_humano, aspecto, polaridade).
    Polaridade divergente ⇒ sem casamento (FP da predição + FN do gold).
    Múltiplas menções exigem multiplicidade correspondente.
    Retorna (casadas, gold_sem_par, pred_sem_par) como listas de linhas."""
    pred_ordenadas = sorted(pred_rows, key=lambda r: (
        _chave_mencao_pred(r), (r.get("trecho_evidencia_sistema") or "")))
    pool = defaultdict(list)
    for pred in pred_ordenadas:
        pool[_chave_mencao_pred(pred)].append(pred)
    casadas, sem_par = [], []
    for gold in sorted(gold_rows, key=lambda r: (
            _chave_mencao_gold(r), (r.get("trecho") or ""))):
        fila = pool.get(_chave_mencao_gold(gold))
        if fila:
            casadas.append((gold, fila.pop(0)))
        else:
            sem_par.append(gold)
    pred_sem_par = [p for fila in pool.values() for p in fila]
    return casadas, sem_par, pred_sem_par


def macro_f1_absa(gold_rows, pred_rows) -> dict:
    """P/R/F1 por aspecto a partir do casamento 1-para-1; macro-F1 =
    média dos F1 dos aspectos em gold∪pred. Micro (totais) é suplementar.
    O tipo de menção não entra no casamento (limitação documentada)."""
    casadas, gold_sem, pred_sem = casar_mencoes_absa(gold_rows, pred_rows)
    aspectos = sorted(
        {(r.get("aspecto_canonico") or "").strip() for r in gold_rows}
        | {(r.get("aspecto_canonico") or "").strip() for r in pred_rows})
    por_aspecto = {}
    for aspecto in aspectos:
        tp = sum(1 for g, _p in casadas
                 if (g.get("aspecto_canonico") or "").strip() == aspecto)
        fn = sum(1 for g in gold_sem
                 if (g.get("aspecto_canonico") or "").strip() == aspecto)
        fp = sum(1 for p in pred_sem
                 if (p.get("aspecto_canonico") or "").strip() == aspecto)
        por_aspecto[aspecto] = _prf(tp, fp, fn)
    macro = (sum(v["f1"] for v in por_aspecto.values()) / len(por_aspecto)
             if por_aspecto else None)
    micro = _prf(len(casadas), len(pred_sem), len(gold_sem))
    return {"por_aspecto": por_aspecto, "macro_f1": macro,
            "micro_F1_suplementar": micro,
            "n_mencoes_ouro": len(gold_rows), "n_mencoes_preditas": len(pred_rows)}


# ---------------------------------------------------------------------------
# Orquestração sobre os arquivos reais
# ---------------------------------------------------------------------------

def _ler(nome):
    caminho = DIR_VALIDACAO / nome
    if not caminho.exists():
        return [], []
    with caminho.open(encoding="utf-8", newline="") as f:
        leitor = csv.DictReader(f)
        return leitor.fieldnames or [], list(leitor)


def _carregar_contexto():
    import anotacao_ia

    amostra = anotacao_ia.carregar_amostra()
    return (amostra,
            [r["id_humano"] for r in amostra],
            anotacao_ia.carregar_estratos(),
            anotacao_ia.catalogo_aspectos(),
            {r["id_humano"]: r for r in amostra})


def _integridade_previsoes() -> dict:
    import verificar_r112

    falhas = {}
    for nome in ("previsoes_sentimento_sistema.csv", "previsoes_absa_sistema.csv"):
        caminho = DIR_VALIDACAO / nome
        esperado = verificar_r112.HASHES_ORIGINAIS_R111.get(nome, "")
        falhas[nome] = (not caminho.exists()
                        or hashlib.sha256(caminho.read_bytes()).hexdigest() != esperado)
    return falhas


CAMPOS_ADJUDICACAO = ("justificativa_criterio", "adjudicador", "data_adjudicacao")


def avaliar_sistema_contra_consolidado(amostra=None, estratos=None, catalogo=None):
    """C1: previsões congeladas × gabarito consolidado adjudicado, por
    estrato. Bloqueia (status por estrato) sem integridade das previsões,
    sem gabarito completo/adjudicado ou com menções inválidas."""
    if amostra is None:
        amostra, ids, estratos, catalogo, _por_id = _carregar_contexto()
    else:
        ids = [r["id_humano"] for r in amostra]
    por_id = {r["id_humano"]: r for r in amostra}
    integridade = _integridade_previsoes()
    _cs, consol_sent = _ler("gabarito_consolidado_sentimento.csv")
    _ca, consol_absa = _ler("gabarito_consolidado_absa.csv")
    _cp, pred_sent = _ler("previsoes_sentimento_sistema.csv")
    _cpa, pred_absa = _ler("previsoes_absa_sistema.csv")

    auditoria_sent = auditar_rotulos_sentimento(
        consol_sent, ids, coluna="sentimento_final_consolidado")
    erros_absa = validar_mencoes_absa(consol_absa, por_id, catalogo)
    for r in consol_absa:
        if (r.get("aspecto_canonico") or "").strip() and \
                (r.get("origem_mencao") or "").strip() not in ORIGENS_MENCAO_CONSOLIDADA:
            erros_absa.append(
                f"{r.get('id_humano','')}: origem_mencao inválida/vazia")
    linhas_por_id = {r["id_humano"]: r for r in consol_sent}
    sem_lastro = [i for i in ids
                  if (linhas_por_id.get(i, {}).get("sentimento_final_consolidado") or "").strip()
                  and not all((linhas_por_id[i].get(c) or "").strip() for c in
                              ("sentimento_avaliadora_1", "sentimento_avaliadora_2")
                              + CAMPOS_ADJUDICACAO)]

    resultado = {
        "integridade_previsoes_congeladas": {
            nome: ("ALTERADO/AUSENTE" if falha else "integro")
            for nome, falha in integridade.items()},
        "auditoria_gabarito_sentimento": auditoria_sent,
        "erros_gabarito_absa_total": len(erros_absa),
        "sem_lastro_adjudicacao": sem_lastro,
        "pendencias": auditoria_sent["faltantes"],
        "por_estrato": {},
    }
    bloqueado_geral = any(integridade.values())
    ouro = {i: (linhas_por_id.get(i, {}).get("sentimento_final_consolidado") or "").strip()
            for i in ids}
    predito = {r["id_humano"]: (r.get("sentimento_automatico") or "").strip().upper()
               for r in pred_sent}
    for estrato in ("representativa", "complementar"):
        ids_estrato = [i for i in ids if estratos.get(i) == estrato]
        faltantes = [i for i in ids_estrato if i not in
                     set(ids) - set(auditoria_sent["faltantes"])]
        completo = (not faltantes
                    and not [i for i in sem_lastro if estratos.get(i) == estrato]
                    and not [e for e in erros_absa
                             if estratos.get(e.split(":", 1)[0]) == estrato]
                    and not bloqueado_geral)
        if not completo:
            resultado["por_estrato"][estrato] = {
                "status": "bloqueado_sem_gabarito_adjudicado_completo",
                "motivo": ("previsões alteradas" if bloqueado_geral else
                           "gabarito incompleto/não adjudicado/inválido neste estrato"),
                "n": len(ids_estrato)}
            continue
        gold_absa = [r for r in consol_absa
                     if (r.get("aspecto_canonico") or "").strip()
                     and estratos.get(r["id_humano"]) == estrato]
        pred_absa_estrato = [r for r in pred_absa
                             if estratos.get(r.get("id_humano", "")) == estrato]
        resultado["por_estrato"][estrato] = {
            "status": "calculado_contra_gabarito_consolidado_adjudicado",
            "sentimento": macro_f1_sentimento(ouro, predito, ids_estrato),
            "absa": macro_f1_absa(gold_absa, pred_absa_estrato),
        }
    return resultado


def calcular_metricas():
    """Concordância entre avaliadoras com gates independentes por estrato:
    cada estrato libera suas métricas somente quando completo/válido
    (sentimento + revisão ABSA explícita + menções válidas). Estrato
    bloqueado aparece como bloqueado com pendências — nunca misturado
    ao outro nem apresentado como definitivo."""
    amostra, ids, estratos, catalogo, por_id = _carregar_contexto()
    _c1, linhas1 = _ler("anotacao_avaliadora_1_sentimento.csv")
    _c2, linhas2 = _ler("anotacao_avaliadora_2_sentimento.csv")
    _ca1, absa1 = _ler("anotacao_avaliadora_1_absa.csv")
    _ca2, absa2 = _ler("anotacao_avaliadora_2_absa.csv")

    liberacao = avaliar_liberacao_por_estrato(
        linhas1, linhas2, absa1, absa2, amostra, estratos, por_id, catalogo)
    sent_calc = concordancia_sentimento(linhas1, linhas2, estratos, ids) \
        if any(v["sentimento_liberado"] for v in liberacao.values()) else {}
    absa_calc = concordancia_absa(absa1, absa2, amostra, estratos, catalogo) \
        if any(v["absa_liberado"] for v in liberacao.values()) else {}

    sent_por_estrato, absa_por_estrato = {}, {}
    for estrato, gate in liberacao.items():
        if gate["sentimento_liberado"]:
            sent_por_estrato[estrato] = {"status": "liberado", **sent_calc[estrato]}
        else:
            sent_por_estrato[estrato] = {
                "status": "bloqueado",
                "pendencias": {
                    "avaliadora_1": gate["auditoria_sentimento"]["avaliadora_1"],
                    "avaliadora_2": gate["auditoria_sentimento"]["avaliadora_2"]}}
        if gate["absa_liberado"]:
            absa_por_estrato[estrato] = {"status": "liberado", **absa_calc[estrato]}
        else:
            absa_por_estrato[estrato] = {
                "status": "bloqueado",
                "pendencias": {
                    "revisao_absa": gate["auditoria_revisao_absa"],
                    "erros_absa_n": len(gate["erros_absa"])},
                "motivo": ("exige sentimento liberado neste estrato + revisão "
                           "ABSA explícita (sim) nas duas avaliadoras + "
                           "menções válidas")}

    tudo_liberado = all(v["sentimento_liberado"] and v["absa_liberado"]
                        for v in liberacao.values())
    algo_liberado = any(v["sentimento_liberado"] or v["absa_liberado"]
                        for v in liberacao.values())
    alguma_resposta = any(
        gate["auditoria_sentimento"]["avaliadora_1"]["respondidos_validos"]
        or gate["auditoria_sentimento"]["avaliadora_2"]["respondidos_validos"]
        or gate["auditoria_revisao_absa"]["avaliadora_1"]["revisados_sim"]
        or gate["auditoria_revisao_absa"]["avaliadora_2"]["revisados_sim"]
        for gate in liberacao.values())

    return {
        "status": ("calculado_definitivo" if tudo_liberado else
                   ("parcial" if (algo_liberado or alguma_resposta)
                    else "nao_calculado")),
        "liberacao_por_estrato": liberacao,
        "sentimento_por_estrato": sent_por_estrato,
        "absa_por_estrato": absa_por_estrato,
        "nota_metodologica": (
            "Métricas liberadas por estrato usam somente os IDs daquele "
            "estrato; Kappa entre avaliadoras é calculado ANTES da "
            "adjudicação e nunca é concordância IA×humano."),
        "avaliacao_sistema_vs_consolidado": avaliar_sistema_contra_consolidado(
            amostra, estratos, catalogo),
    }


def main() -> int:
    print(json.dumps(calcular_metricas(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
