# -*- coding: utf-8 -*-
"""
R11.1 — Geração determinística da amostra para a base de referência humana.

Isolado do pipeline de produção: lê as bases já existentes (somente leitura),
seleciona a amostra, e escreve apenas arquivos em ``validacao/``.
Nenhum rótulo humano é gerado aqui: as colunas de classificação nos gabaritos
permanecem vazias. As previsões automáticas ficam em arquivo separado e
nunca são expostas nos arquivos do anotador.

Uso:
    python -X utf8 validacao/gerar_amostra.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DIR_VALIDACAO = RAIZ / "validacao"
BASE_ABSA = RAIZ / "dados" / "dados_tratados" / "base_absa.json"
CATALOGO = RAIZ / "dados" / "produtos.json"

SEMENTE = 20261215
ALVO_REPRESENTATIVA = 300
ALVO_COMPLEMENTAR = 60
VERSAO_METODO = "amostragem_r11_1_v1"


def _sha256(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def selecionar_amostra(registros: list[dict]) -> dict:
    """Seleção determinística (função pura sobre os registros, sem I/O).

    Estrato principal (representativo): alocação proporcional por
    (produto_ref × nota) sobre os aptos para análise, com arredondamento
    por maiores restos. Estrato complementar (casos raros/difíceis):
    negativos automáticos, neutros automáticos, divergências nota×texto
    e casos mistos do ABSA, até o teto complementar — sempre identificados
    como complementares, nunca misturados silenciosamente ao principal.
    """
    aptos = [r for r in registros if r.get("apto_para_analise")]
    aptos.sort(key=lambda r: r.get("id_registro", ""))

    # --- alocação proporcional produto × nota (maiores restos) ---
    estratos: dict[tuple, list[dict]] = {}
    for registro in aptos:
        chave = (registro.get("produto_ref", ""), registro.get("nota"))
        estratos.setdefault(chave, []).append(registro)
    total = len(aptos)
    cotas: dict[tuple, int] = {}
    restos = []
    for indice, (chave, itens) in enumerate(sorted(estratos.items(), key=lambda kv: str(kv[0]))):
        bruto = ALVO_REPRESENTATIVA * len(itens) / total if total else 0
        cotas[chave] = int(bruto)
        restos.append((bruto - int(bruto), indice, chave))
    faltam = ALVO_REPRESENTATIVA - sum(cotas.values())
    for _resto, _indice, chave in sorted(restos, reverse=True)[:faltam]:
        cotas[chave] += 1

    selecionados: dict[str, dict] = {}  # id_registro -> registro (com estrato)
    for indice, (chave, itens) in enumerate(sorted(estratos.items(), key=lambda kv: str(kv[0]))):
        embaralhados = list(itens)
        random.Random(SEMENTE + indice).shuffle(embaralhados)
        for registro in embaralhados[:cotas.get(chave, 0)]:
            selecionados[registro["id_registro"]] = {**registro, "_estrato": "representativa"}

    # --- estrato complementar de casos raros/difíceis ---
    restantes = [r for r in aptos if r["id_registro"] not in selecionados]

    def sentimento_geral(r):
        return (r.get("analise_sentimento") or {}).get("classificacao")

    def tem_misto(r):
        return any(e.get("misto") for e in r.get("analise_aspectos") or [])

    grupos_complementares = [
        [r for r in restantes if sentimento_geral(r) == "negativo"],
        [r for r in restantes if sentimento_geral(r) == "neutro"],
        [r for r in restantes if r.get("nota", 0) >= 4 and sentimento_geral(r) == "negativo"],
        [r for r in restantes if r.get("nota", 0) <= 2 and sentimento_geral(r) == "positivo"],
        [r for r in restantes if tem_misto(r)],
    ]
    complementares: list[str] = []
    for numero_grupo, grupo in enumerate(grupos_complementares):
        embaralhados = list(grupo)
        random.Random(SEMENTE + 1000 + numero_grupo).shuffle(embaralhados)
        tetos = [20, 15, 10, 10, 10]
        for registro in embaralhados[:tetos[numero_grupo]]:
            if registro["id_registro"] in selecionados:
                continue
            if len(complementares) >= ALVO_COMPLEMENTAR:
                break
            selecionados[registro["id_registro"]] = {**registro, "_estrato": "complementar"}
            complementares.append(registro["id_registro"])
        if len(complementares) >= ALVO_COMPLEMENTAR:
            break

    itens = sorted(selecionados.values(),
                   key=lambda r: (r.get("produto_ref", ""), r.get("id_registro", "")))
    for indice, registro in enumerate(itens, start=1):
        registro["_id_humano"] = f"HUM-{indice:06d}"
    return {
        "itens": itens,
        "quantidade_disponivel": len(registros),
        "aptos_disponiveis": len(aptos),
        "sem_texto": sum(1 for r in registros
                         if not (r.get("comentario_limpo") or "").strip()),
        "duplicatas_suspeitas_disponiveis": sum(
            1 for r in registros if r.get("duplicado_suspeito")),
    }


def _escrever_csv(caminho: Path, colunas: list[str], linhas: list[dict]) -> None:
    with caminho.open("w", encoding="utf-8", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=colunas)
        escritor.writeheader()
        for linha in linhas:
            escritor.writerow({coluna: linha.get(coluna, "") for coluna in colunas})


def gerar() -> dict:
    base = json.loads(BASE_ABSA.read_text(encoding="utf-8"))
    registros = base.get("registros", base)
    catalogo = json.loads(CATALOGO.read_text(encoding="utf-8")).get("produtos", [])
    selecao = selecionar_amostra(registros)
    itens = selecao["itens"]

    def texto_ilustrativo(r):
        return r.get("comentario_limpo") or ""

    linhas_amostra = [{
        "id_humano": r["_id_humano"],
        "produto_ref": r.get("produto_ref", ""),
        "plataforma": r.get("plataforma", ""),
        "idioma": r.get("idioma", ""),
        "validade_comentario": r.get("validade_comentario", ""),
        "texto_avaliacao": texto_ilustrativo(r),
    } for r in itens]
    _escrever_csv(DIR_VALIDACAO / "amostra_sentimento.csv",
                  list(linhas_amostra[0].keys()) if linhas_amostra else
                  ["id_humano", "produto_ref", "plataforma", "idioma",
                   "validade_comentario", "texto_avaliacao"], linhas_amostra)
    _escrever_csv(DIR_VALIDACAO / "amostra_absa.csv",
                  list(linhas_amostra[0].keys()) if linhas_amostra else
                  ["id_humano", "produto_ref", "plataforma", "idioma",
                   "validade_comentario", "texto_avaliacao"], linhas_amostra)

    _escrever_csv(
        DIR_VALIDACAO / "gabarito_sentimento_template.csv",
        ["id_humano", "sentimento_humano", "confianca_avaliador", "observacao"],
        [{"id_humano": r["_id_humano"], "sentimento_humano": "",
          "confianca_avaliador": "", "observacao": ""} for r in itens],
    )
    _escrever_csv(
        DIR_VALIDACAO / "gabarito_absa_template.csv",
        ["id_humano", "id_mencao_humana", "aspecto_canonico", "trecho",
         "polaridade_humana", "tipo_mencao", "justificativa"],
        [{"id_humano": r["_id_humano"], "id_mencao_humana": "",
          "aspecto_canonico": "", "trecho": "", "polaridade_humana": "",
          "tipo_mencao": "", "justificativa": ""} for r in itens],
    )
    # Previsões do sistema: arquivo separado, nunca entregue ao anotador.
    _escrever_csv(
        DIR_VALIDACAO / "previsoes_sentimento_sistema.csv",
        ["id_humano", "id_registro", "nota_estrelas", "sentimento_automatico",
         "score_automatico", "confianca_automatica"],
        [{
            "id_humano": r["_id_humano"],
            "id_registro": r.get("id_registro", ""),
            "nota_estrelas": r.get("nota", ""),
            "sentimento_automatico":
                (r.get("analise_sentimento") or {}).get("classificacao", ""),
            "score_automatico":
                (r.get("analise_sentimento") or {}).get("score", ""),
            "confianca_automatica":
                (r.get("analise_sentimento") or {}).get("confianca", ""),
        } for r in itens],
    )
    linhas_absa_sistema = []
    for r in itens:
        for entrada in r.get("analise_aspectos") or []:
            linhas_absa_sistema.append({
                "id_humano": r["_id_humano"],
                "id_registro": r.get("id_registro", ""),
                "aspecto_canonico": entrada.get("aspecto_canonico", ""),
                "trecho_evidencia_sistema": entrada.get("trecho_evidencia", ""),
                "sentimento_automatico": entrada.get("sentimento", ""),
                "score_automatico": entrada.get("score", ""),
                "tipo_mencao_automatico": entrada.get("tipo_mencao", ""),
                "misto_automatico": entrada.get("misto", ""),
            })
    _escrever_csv(
        DIR_VALIDACAO / "previsoes_absa_sistema.csv",
        ["id_humano", "id_registro", "aspecto_canonico",
         "trecho_evidencia_sistema", "sentimento_automatico",
         "score_automatico", "tipo_mencao_automatico", "misto_automatico"],
        linhas_absa_sistema,
    )

    mapeamento = [{
        "id_humano": r["_id_humano"],
        "id_registro": r.get("id_registro", ""),
        "produto_ref": r.get("produto_ref", ""),
        "plataforma": r.get("plataforma", ""),
        "nota_estrelas": r.get("nota"),
        "estrato": r.get("_estrato", ""),
        "duplicado_suspeito": bool(r.get("duplicado_suspeito")),
        "grupo_duplicata": r.get("grupo_duplicata", ""),
        "sha256_texto": hashlib.sha256(
            texto_ilustrativo(r).encode("utf-8")).hexdigest(),
    } for r in itens]
    (DIR_VALIDACAO / "mapeamento_interno.json").write_text(
        json.dumps(mapeamento, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")

    def distribuicao(chave):
        return dict(sorted(Counter(
            str(r.get(chave)) for r in itens).items()))

    manifesto = {
        "metodo": VERSAO_METODO,
        "semente": SEMENTE,
        "alvo_representativa": ALVO_REPRESENTATIVA,
        "alvo_complementar_maximo": ALVO_COMPLEMENTAR,
        "quantidade_disponivel": selecao["quantidade_disponivel"],
        "aptos_disponiveis": selecao["aptos_disponiveis"],
        "selecionados": len(itens),
        "por_estrato": dict(Counter(r["_estrato"] for r in itens)),
        "por_plataforma": distribuicao("plataforma"),
        "por_produto": distribuicao("produto_ref"),
        "por_nota": distribuicao("nota"),
        "sem_texto_na_base": selecao["sem_texto"],
        "duplicatas_suspeitas_na_base": selecao["duplicatas_suspeitas_disponiveis"],
        "duplicatas_suspeitas_na_amostra": sum(
            1 for r in itens if r.get("duplicado_suspeito")),
        "criterios": {
            "elegibilidade_principal":
                "apto_para_analise na Etapa 2 (texto válido ou potencialmente útil)",
            "alocacao_principal":
                "proporcional por produto × nota, maiores restos, embaralhamento com Random(semente)",
            "estrato_complementar":
                "negativos/neutros automáticos, divergências nota×texto e mistos ABSA, teto por grupo, identificados à parte",
            "texto_exibido":
                "comentario_limpo (tratado, Etapa 2); original preservado na base",
            "excluidos_da_amostra":
                "não aptos (144), incluindo vazios/curtos/somente-emojis — contados no manifesto, nunca apagados da base",
        },
        "hashes_fontes": {
            "base_absa.json": _sha256(BASE_ABSA),
            "produtos.json": _sha256(CATALOGO),
        },
        "catalogo_produtos": [p.get("produto_ref") for p in catalogo],
        "limitacoes": [
            "Amostra principal é proporcional a produto×nota sobre os aptos; notas raras têm poucos casos por construção.",
            "Estrato complementar foi localizado com auxílio das previsões do sistema; seus rótulos humanos continuam independentes e cegos às previsões.",
            "Data e país estão ausentes na base e não entram na amostragem.",
        ],
    }
    (DIR_VALIDACAO / "manifesto_amostra.json").write_text(
        json.dumps(manifesto, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return manifesto


def main() -> int:
    manifesto = gerar()
    print(f"Amostra gerada: {manifesto['selecionados']} registros "
          f"(representativa={manifesto['por_estrato'].get('representativa', 0)}, "
          f"complementar={manifesto['por_estrato'].get('complementar', 0)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
