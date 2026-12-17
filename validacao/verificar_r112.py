# -*- coding: utf-8 -*-
"""
R11.2 — Controle de qualidade automatizado das planilhas de anotação.

Verifica: existência e esquema dos arquivos R11.2; IDs únicos/válidos e
correspondência com a amostra R11.1 (342 = 300 representativas + 42
complementares); ausência de colunas proibidas (previsões, nota, id_registro)
nas cópias das avaliadoras; planilhas das avaliadoras sem respostas
preenchidas (estado atual esperado); trechos literais presentes no texto
(IA e qualquer menção humana já preenchida); aspectos do catálogo do produto
e polaridades válidas; metadados da IA coerentes com o estado dos CSVs;
e integridade dos arquivos originais R11.1 (hashes registrados na auditoria
R11.2 — qualquer alteração neles é reportada, nunca corrigida aqui).

Uso: python -X utf8 validacao/verificar_r112.py
Saída: relatório JSON no stdout; código de saída 1 se houver erros.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DIR_VALIDACAO = RAIZ / "validacao"
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(DIR_VALIDACAO))

# Hashes SHA-256 dos arquivos R11.1 no momento da auditoria R11.2
# (qualquer divergência = alteração nos artefatos originais, a investigar).
HASHES_ORIGINAIS_R111 = {
    "amostra_absa.csv": "d4dbd4689ea14dff871e874184504626838573650d4fd75ae72166a09d4def1b",
    "amostra_sentimento.csv": "d4dbd4689ea14dff871e874184504626838573650d4fd75ae72166a09d4def1b",
    "gabarito_absa_template.csv": "d8891f0a1f863d59654ad22b26836419009de9d63c5b33fb78fabd3130ac43ac",
    "gabarito_sentimento_template.csv": "8a4e9a7f70f53f805358ae7f888470292ee422b66bc71c63aa05a32c5fdb717e",
    "gerar_amostra.py": "d021d504ac4a7cd885532982e3f66203a70bd038276b46120dcb4a584cb8a9bc",
    "manifesto_amostra.json": "0e43e386e4048d8e6d6e009a5dcbdc3aacd243ea43478f816f359ec8b34f6585",
    "manual_rotulagem.md": "d3e9f8a0284fd5de0bcb2b06d674886156d8ebf7a591b5720d435d0e8243f790",
    "mapeamento_interno.json": "da5df0d211bddeddb54f1d5c5fc09a4bcb090d8b9194d113125a55118b01f668",
    "previsoes_absa_sistema.csv": "ddeb711cd9b70fe73120115c1774a4baf39cbc01b400beef8c0cd5045a98d5d2",
    "previsoes_sentimento_sistema.csv": "33f5f5f3928765e0dd05481cdb0c0a2f9db3a8ea93e44986e4413fa6adef9fd9",
}

COLUNAS_PROIBIDAS = {
    "nota", "nota_estrelas", "sentimento_automatico", "score_automatico",
    "confianca_automatica", "id_registro", "sentimento_sugerido_ia",
    "trecho_evidencia_sistema", "misto_automatico",
    "id_avaliacao_original", "comentario_original", "url_produto",
}

ARQUIVOS_AVALIADORAS = [
    "anotacao_avaliadora_1_sentimento.csv", "anotacao_avaliadora_1_absa.csv",
    "anotacao_avaliadora_2_sentimento.csv", "anotacao_avaliadora_2_absa.csv",
]
ARQUIVOS_R112 = ARQUIVOS_AVALIADORAS + [
    "anotacao_ia_sentimento.csv", "anotacao_ia_absa.csv",
    "metadados_anotacao_ia.json", "gabarito_consolidado_sentimento.csv",
    "gabarito_consolidado_absa.csv",
]

HUM_RE = re.compile(r"^HUM-\d{6}$")
POLARIDADES = {"positivo", "negativo", "neutro", "indeterminado"}
CLASSES = {"POSITIVO", "NEGATIVO", "NEUTRO", "INDETERMINADO"}


def _ler(nome):
    import anotacao_ia

    return anotacao_ia.ler_csv(DIR_VALIDACAO / nome)


def _norm(texto):
    return (texto or "").replace("\r\n", "\n").replace("\r", "\n")


def verificar() -> dict:
    import anotacao_ia

    erros: list[str] = []
    avisos: list[str] = []
    resumo: dict = {}

    # --- integridade dos originais R11.1 ---
    alterados = []
    for nome, esperado in HASHES_ORIGINAIS_R111.items():
        caminho = DIR_VALIDACAO / nome
        if not caminho.exists():
            erros.append(f"arquivo original ausente: {nome}")
        elif hashlib.sha256(caminho.read_bytes()).hexdigest() != esperado:
            alterados.append(nome)
            erros.append(f"original R11.1 alterado (hash diverge): {nome}")
    resumo["originais_r11_1_alterados"] = alterados

    # --- amostra de referência ---
    _c, amostra = _ler("amostra_sentimento.csv")
    ids_amostra = [r["id_humano"] for r in amostra]
    texto_por_id = {r["id_humano"]: _norm(r.get("texto_avaliacao", "")) for r in amostra}
    produto_por_id = {r["id_humano"]: r.get("produto_ref", "") for r in amostra}
    resumo["amostra_total"] = len(amostra)
    if len(ids_amostra) != len(set(ids_amostra)):
        erros.append("ids HUM-* duplicados na amostra")
    if any(not HUM_RE.match(i) for i in ids_amostra):
        erros.append("id_humano fora do formato HUM-NNNNNN na amostra")

    estratos = anotacao_ia.carregar_estratos()
    resumo["por_estrato"] = dict(Counter(estratos.values()))
    if resumo["por_estrato"].get("representativa") != 300 or \
            resumo["por_estrato"].get("complementar") != 42:
        erros.append(f"estratos inesperados: {resumo['por_estrato']} (esperado 300+42)")

    catalogo = anotacao_ia.catalogo_aspectos()

    # --- existência dos arquivos R11.2 ---
    for nome in ARQUIVOS_R112:
        if not (DIR_VALIDACAO / nome).exists():
            erros.append(f"arquivo R11.2 ausente: {nome}")

    # --- avaliadoras: esquema limpo, mesmos IDs, sem vazamento ---
    for nome in ARQUIVOS_AVALIADORAS:
        caminho = DIR_VALIDACAO / nome
        if not caminho.exists():
            continue
        campos, linhas = _ler(nome)
        proibidas = set(campos) & COLUNAS_PROIBIDAS
        if proibidas:
            erros.append(f"{nome}: colunas proibidas {sorted(proibidas)}")
        ids = [r.get("id_humano", "") for r in linhas]
        if "sentimento" in nome:
            if ids != ids_amostra:
                erros.append(f"{nome}: sequência de id_humano diverge da amostra")
            preenchidas = sum(1 for r in linhas if (r.get("sentimento_humano") or "").strip())
            resumo[f"{nome}:sentimentos_preenchidos"] = preenchidas
            for r in linhas:
                v = (r.get("sentimento_humano") or "").strip()
                if v and v not in CLASSES:
                    erros.append(f"{nome}:{r['id_humano']}: classe inválida {v!r}")
        else:
            resumo[f"{nome}:mencoes_preenchidas"] = sum(
                1 for r in linhas if (r.get("aspecto_canonico") or "").strip())
            if ids != ids_amostra and len(linhas) == len(ids_amostra):
                erros.append(f"{nome}: sequência de id_humano diverge da amostra")
            if "revisao_absa_concluida" not in campos:
                erros.append(f"{nome}: coluna revisao_absa_concluida ausente")
            else:
                import metricas_r112

                aud_rev = metricas_r112.auditar_revisao_absa(linhas, ids_amostra)
                resumo[f"{nome}:revisao_absa_sim"] = aud_rev["revisados_sim"]
                resumo[f"{nome}:revisao_absa_pendentes"] = len(
                    aud_rev["pendentes_sem_confirmacao"])
                if aud_rev["invalidos"] or aud_rev["conflitos_sim_e_nao"] \
                        or aud_rev["extras"]:
                    erros.append(
                        f"{nome}: revisão ABSA inválida/conflitante "
                        f"(invalidos={aud_rev['invalidos']}, "
                        f"conflitos={aud_rev['conflitos_sim_e_nao']}, "
                        f"extras={aud_rev['extras']})")
            for r in linhas:
                _checar_mencao_humana(r, nome, produto_por_id, texto_por_id,
                                      catalogo, erros)

    # --- consolidados: mesma sequência de IDs; final só com lastro humano ---
    for nome in ("gabarito_consolidado_sentimento.csv",
                 "gabarito_consolidado_absa.csv"):
        caminho = DIR_VALIDACAO / nome
        if not caminho.exists():
            continue
        campos, linhas = _ler(nome)
        if set(campos) & COLUNAS_PROIBIDAS:
            erros.append(f"{nome}: colunas proibidas")
        if len(linhas) == len(ids_amostra) and \
                [r.get("id_humano") for r in linhas] != ids_amostra:
            erros.append(f"{nome}: sequência de id_humano diverge da amostra")
    _cc, consol = _ler("gabarito_consolidado_sentimento.csv") \
        if (DIR_VALIDACAO / "gabarito_consolidado_sentimento.csv").exists() else (None, [])
    for r in consol:
        if (r.get("sentimento_final_consolidado") or "").strip() and not (
                (r.get("sentimento_avaliadora_1") or "").strip()
                and (r.get("sentimento_avaliadora_2") or "").strip()):
            erros.append(
                f"gabarito_consolidado_sentimento.csv:{r['id_humano']}: "
                "sentimento_final sem as duas anotações humanas registradas")

    # --- IA: metadados coerentes com os CSVs; sugestões validadas se existirem ---
    meta_caminho = DIR_VALIDACAO / "metadados_anotacao_ia.json"
    if meta_caminho.exists():
        meta = json.loads(meta_caminho.read_text(encoding="utf-8"))
        resumo["ia_status"] = meta.get("status")
        _ci, linhas_ia_sent = _ler("anotacao_ia_sentimento.csv") \
            if (DIR_VALIDACAO / "anotacao_ia_sentimento.csv").exists() else (None, [])
        _cia, linhas_ia_absa = _ler("anotacao_ia_absa.csv") \
            if (DIR_VALIDACAO / "anotacao_ia_absa.csv").exists() else (None, [])
        resumo["ia_sugestoes_sentimento"] = len(linhas_ia_sent)
        resumo["ia_mencoes_absa"] = len(linhas_ia_absa)
        if meta.get("status") == "nao_executado":
            if linhas_ia_sent or linhas_ia_absa:
                erros.append("metadados dizem 'nao_executado' mas há sugestões da IA")
            if meta.get("provedor") or meta.get("modelo"):
                avisos.append("status nao_executado com provedor/modelo registrados")
        elif meta.get("status") == "executado":
            for campo in ("provedor", "modelo", "versao_prompt", "data_execucao"):
                if not meta.get(campo):
                    erros.append(f"metadados_anotacao_ia.json: campo obrigatório vazio: {campo}")
            # valida o conteúdo gravado contra amostra/catálogo
            resultados = {}
            for r in linhas_ia_sent:
                resultados[r["id_humano"]] = {
                    "id_humano": r["id_humano"],
                    "sentimento_sugerido": r.get("sentimento_sugerido_ia", ""),
                    "justificativa_sentimento": r.get("justificativa_ia", ""),
                    "confianca_modelo": r.get("confianca_modelo", ""),
                    "mencoes": [],
                }
            for r in linhas_ia_absa:
                resultados.setdefault(r["id_humano"], {
                    "id_humano": r["id_humano"], "sentimento_sugerido": "",
                    "justificativa_sentimento": "", "confianca_modelo": "",
                    "mencoes": []})["mencoes"].append({
                        "aspecto": r.get("aspecto", ""),
                        "trecho_literal": r.get("trecho_literal", ""),
                        "polaridade": r.get("polaridade", ""),
                        "tipo_mencao": r.get("tipo_mencao", ""),
                        "justificativa": r.get("justificativa", ""),
                        "confianca_modelo": r.get("confianca_modelo", ""),
                    })
                if r.get("polaridade") not in POLARIDADES:
                    erros.append(f"anotacao_ia_absa.csv:{r['id_humano']}: polaridade inválida")
            for erro in anotacao_ia.validar_resultados(
                    list(resultados.values()), amostra, catalogo):
                erros.append(f"IA: {erro}")
        else:
            erros.append(f"status da IA desconhecido: {meta.get('status')!r}")

    return {"erros": erros, "avisos": avisos, "resumo": resumo,
            "ok": not erros}


def _checar_mencao_humana(r, nome, produto_por_id, texto_por_id, catalogo, erros):
    aspecto = (r.get("aspecto_canonico") or "").strip()
    if not aspecto:
        return
    hid = r.get("id_humano", "")
    produto = produto_por_id.get(hid, "")
    if aspecto not in catalogo.get(produto, {}):
        erros.append(f"{nome}:{hid}: aspecto {aspecto!r} fora do catálogo de {produto}")
    trecho = _norm(r.get("trecho") or "")
    if not trecho.strip():
        erros.append(f"{nome}:{hid}: menção sem trecho")
    elif trecho not in texto_por_id.get(hid, ""):
        erros.append(f"{nome}:{hid}: trecho não consta literalmente no texto")
    pol = (r.get("polaridade_humana") or "").strip()
    if pol not in POLARIDADES:
        erros.append(f"{nome}:{hid}: polaridade inválida {pol!r}")
    tipo = (r.get("tipo_mencao") or "").strip()
    if tipo == "implicita" and not (r.get("justificativa") or "").strip():
        erros.append(f"{nome}:{hid}: menção implícita sem justificativa")


def main() -> int:
    relatorio = verificar()
    print(json.dumps(relatorio, ensure_ascii=False, indent=2))
    return 0 if relatorio["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
