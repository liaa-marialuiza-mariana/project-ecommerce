# -*- coding: utf-8 -*-
"""
Exportador de dados públicos estáticos (GitHub Pages).

Gera os JSONs reais consumidos pelo frontend a partir das MESMAS projeções
e funções do backend (``servidor.py`` e ``recomendador/recomendacao.py``) —
nenhum número é digitado, simulado ou arredondado à mão neste script:

  assets/data/resumo.json              <- servidor._resumo()
  assets/data/produtos.json            <- servidor._produtos()
  assets/data/relatorio_integracao.json \
  assets/data/relatorio_qualidade.json  | servidor._remover_chaves(relatorio_*_ORIGINAL)
  assets/data/relatorio_sentimentos.json|
  assets/data/relatorio_absa.json      /
  assets/data/avaliacoes.json          <- servidor._projetar_avaliacao (TODAS, sem paginação)
  assets/data/mencoes_absa.json        <- servidor._projetar_mencao (TODAS, sem paginação)
  assets/data/recomendador.json        <- agregados/evidências/parâmetros REAIS do
                                          recomendador Python (ver docstring do módulo JS:
                                          o ranking é recalculado no navegador a partir
                                          destes agregados, sem mudar o algoritmo).

Cada arquivo: {"_meta": {...}, "dados": <payload idêntico ao da API>}.
A geração é integralmente em memória e validada ANTES de qualquer escrita;
os arquivos são gravados num diretório temporário e só então substituídos
(os.replace) um a um — falha de geração/validação nunca sobrescreve o
publicado. Fontes originais são apenas lidas, jamais alteradas.

Uso:
    python -X utf8 processamento/exportar_dados_publicos.py [--saida DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
SAIDA_PADRAO = RAIZ / "assets" / "data"
VERSAO_ESQUEMA = "github_pages_v1"

import servidor  # noqa: E402


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _serializar(payload) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=1) + "\n"


def _dados_recomendador(dados) -> dict:
    """Agregados, evidências validadas e parâmetros do recomendador REAL.

    O perfil do usuário é livre (aspectos × pesos contínuos), portanto o
    ranking não é pré-computável: exportamos os insumos determinísticos do
    algoritmo Python (agregação por produto×aspecto, evidências validadas
    por produto×aspecto×sentimento já selecionadas por
    ``_evidencias_literais`` e os parâmetros) e o JavaScript recalcula o
    MESMO algoritmo sobre eles (port validado por equivalência em testes).
    """
    modulo = servidor._obter_modulo_recomendador()
    registros = dados["registros"]
    catalogo = {
        p.get("produto_ref"): {
            "nome_logico": p.get("nome_logico"),
            "categoria": p.get("categoria"),
        }
        for p in dados["catalogo"]
    }
    agregados = modulo.agregar_aspectos(registros)
    declarados = modulo._aspectos_declarados_por_produto()

    por_produto = {}
    for registro in registros:
        por_produto.setdefault(registro.get("produto_ref") or "sem_produto",
                               []).append(registro)
    evidencias = {}
    for produto, regs in sorted(por_produto.items()):
        aspectos = sorted(set(declarados.get(produto, []))
                          | set(agregados.get(produto, {})))
        evidencias[produto] = {}
        for aspecto in aspectos:
            evidencias[produto][aspecto] = {}
            for sentimento in ("positivo", "negativo"):
                validas, _rej, qtd_rej = modulo._evidencias_literais(
                    regs, aspecto, sentimento,
                    modulo.CONFIG_PADRAO.max_evidencias_por_aspecto)
                evidencias[produto][aspecto][sentimento] = {
                    "evidencias": validas,
                    "qtd_evidencias_rejeitadas": qtd_rej,
                }
    parametros = modulo.recomendar(
        registros, catalogo, "camera=0.6,bateria=0.4")["parametros"]
    return {
        "catalogo": catalogo,
        "aspectos_por_produto": declarados,
        "aspectos_validos": sorted(dados["aspectos_validos"]),
        "aliases_aspecto": dict(modulo.ALIASES_ASPECTO),
        "config": {
            "k_encolhimento": modulo.CONFIG_PADRAO.k_encolhimento,
            "limiar_cobertura_prioridades":
                modulo.CONFIG_PADRAO.limiar_cobertura_prioridades,
            "evidencia_insuficiente_max":
                modulo.CONFIG_PADRAO.evidencia_insuficiente_max,
            "evidencia_baixo_max": modulo.CONFIG_PADRAO.evidencia_baixo_max,
            "evidencia_medio_max": modulo.CONFIG_PADRAO.evidencia_medio_max,
            "max_evidencias_por_aspecto":
                modulo.CONFIG_PADRAO.max_evidencias_por_aspecto,
        },
        "parametros": parametros,
        "agregacao_por_produto": agregados,
        "evidencias_validadas": evidencias,
    }


def gerar_payloads() -> tuple[dict[str, object], dict]:
    """Constroi todos os payloads em memória (nenhuma escrita aqui)."""
    dados = servidor._dados()
    registros = dados["registros"]
    relatorios = {
        nome: servidor._remover_chaves(dados["relatorios"][nome])
        for nome in servidor.ARQUIVOS_RELATORIO
    }
    avaliacoes = [servidor._projetar_avaliacao(r) for r in registros]
    mencoes = [servidor._projetar_mencao(r, e) for r, e in dados["mencoes"]]

    payloads: dict[str, object] = {
        "resumo.json": servidor._resumo(),
        "produtos.json": servidor._produtos(),
        "relatorio_integracao.json": relatorios["integracao"],
        "relatorio_qualidade.json": relatorios["qualidade"],
        "relatorio_sentimentos.json": relatorios["sentimentos"],
        "relatorio_absa.json": relatorios["absa"],
        "avaliacoes.json": {"total": len(avaliacoes), "itens": avaliacoes},
        "mencoes_absa.json": {"total": len(mencoes), "itens": mencoes},
        "recomendador.json": _dados_recomendador(dados),
    }
    contagens = {
        "avaliacoes": len(avaliacoes),
        "mencoes_absa": len(mencoes),
        "produtos": len(dados["catalogo"]),
    }
    validar(payloads, dados, contagens)
    return payloads, contagens


def validar(payloads: dict, dados, contagens: dict) -> None:
    """Estrutura e consistência ANTES de publicar qualquer arquivo."""
    resumo = payloads["resumo.json"]
    assert resumo["total_avaliacoes"] == contagens["avaliacoes"]
    assert resumo["total_produtos"] == contagens["produtos"]
    for chave in ("por_plataforma", "por_produto", "distribuicao_notas",
                  "sentimentos", "qualidade", "absa", "integracao"):
        assert chave in resumo, f"resumo sem campo obrigatório: {chave}"

    avaliacoes = payloads["avaliacoes.json"]
    ids = [a["id_registro"] for a in avaliacoes["itens"]]
    assert len(ids) == len(set(ids)), "id_registro duplicado em avaliacoes.json"
    assert avaliacoes["total"] == len(ids)
    for item in avaliacoes["itens"]:
        for campo in ("id_registro", "produto_ref", "plataforma", "nota",
                      "comentario_limpo", "sentimento_geral", "n_aspectos"):
            assert campo in item, f"avaliacao sem campo {campo}"

    mencoes = payloads["mencoes_absa.json"]
    assert mencoes["total"] == sum(
        len(r.get("analise_aspectos") or []) for r in dados["registros"])
    ids_avaliacoes = set(ids)
    refs_produtos = {p.get("produto_ref") for p in dados["catalogo"]}
    for item in mencoes["itens"]:
        assert item["id_registro"] in ids_avaliacoes, "mencao órfã de avaliação"
        assert item["aspecto_canonico"], "menção sem aspecto canônico"
        assert item["produto_ref"] in refs_produtos, "menção de produto fora do catálogo"

    rec = payloads["recomendador.json"]
    for campo in ("agregacao_por_produto", "evidencias_validadas", "parametros",
                  "aspectos_por_produto", "catalogo"):
        assert campo in rec, f"recomendador.json sem campo {campo}"
    assert set(rec["catalogo"]) <= set(rec["agregacao_por_produto"]) | set(rec["evidencias_validadas"])

    assert "caminho" not in json.dumps(
        payloads["relatorio_integracao.json"], ensure_ascii=False)


def exportar(saida: Path) -> dict:
    payloads, contagens = gerar_payloads()
    gerado_em = datetime.now(timezone.utc).isoformat(timespec="seconds")
    # Bytes finais UTF-8 com LF fixo: o hash é calculado sobre ESTES bytes
    # e eles são gravados sem tradução de quebra de linha (integridade).
    conteudos: dict[str, bytes] = {}
    hashes_fontes = {
        caminho.name: _sha256_bytes(caminho.read_bytes())
        for caminho in [servidor.CAMINHO_BASE_ABSA, servidor.CAMINHO_CATALOGO,
                        *servidor.ARQUIVOS_RELATORIO.values()]
    }
    for nome, payload in payloads.items():
        total = contagens.get(
            "avaliacoes" if nome == "avaliacoes.json" else
            "mencoes_absa" if nome == "mencoes_absa.json" else
            "produtos" if nome == "produtos.json" else None)
        meta = {
            "arquivo": nome,
            "fonte": "processamento/exportar_dados_publicos.py "
                     "(projeções de servidor.py / recomendador/recomendacao.py)",
            "gerado_em_utc": gerado_em,
            "versao_esquema": VERSAO_ESQUEMA,
            "total_registros": total,
        }
        conteudos[nome] = _serializar(
            {"_meta": meta, "dados": payload}).encode("utf-8")

    manifesto = {
        "_meta": {
            "arquivo": "manifesto.json",
            "gerado_em_utc": gerado_em,
            "versao_esquema": VERSAO_ESQUEMA,
        },
        "dados": {
            "contagens": contagens,
            "arquivos": sorted(conteudos),
            "sha256_fontes": hashes_fontes,
            "sha256_saidas": {n: _sha256_bytes(b)
                              for n, b in conteudos.items()},
        },
    }
    conteudos["manifesto.json"] = _serializar(manifesto).encode("utf-8")

    saida.mkdir(parents=True, exist_ok=True)
    temporario = Path(tempfile.mkdtemp(prefix=".tmp_export_", dir=saida))
    try:
        # write_bytes: nenhuma tradução LF->CRLF pelo Windows.
        for nome, conteudo in conteudos.items():
            (temporario / nome).write_bytes(conteudo)
        for nome in conteudos:
            os.replace(temporario / nome, saida / nome)
    finally:
        for resto in temporario.iterdir():
            resto.unlink(missing_ok=True)
        temporario.rmdir()
    # Conferência pós-publicação: reler do disco e comparar com o manifesto.
    conferidos = 0
    for nome, esperado in manifesto["dados"]["sha256_saidas"].items():
        atual = _sha256_bytes((saida / nome).read_bytes())
        if atual != esperado:
            raise RuntimeError(
                f"integridade pós-exportação falhou em {nome}: "
                f"manifesto {esperado} != disco {atual}")
        conferidos += 1
    return {"gerado_em_utc": gerado_em, "contagens": contagens,
            "arquivos": sorted(conteudos),
            "hashes_conferidos": conferidos}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Exporta os dados reais do backend para JSONs estáticos (GitHub Pages)")
    parser.add_argument("--saida", default=str(SAIDA_PADRAO),
                        help="diretório de saída (padrão: assets/data)")
    args = parser.parse_args(argv)
    resumo = exportar(Path(args.saida))
    print(f"Exportação concluída em {resumo['gerado_em_utc']}: "
          f"{resumo['contagens']}")
    for nome in resumo["arquivos"]:
        print(" -", nome)
    return 0


if __name__ == "__main__":
    sys.exit(main())
