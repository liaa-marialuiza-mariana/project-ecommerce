# -*- coding: utf-8 -*-
"""
R11.2 — Anotação assistida por IA (sugestões, NÃO gabarito humano).

Mecanismo configurável para produzir uma primeira sugestão de anotação de
sentimento geral e de aspectos (ABSA) das 342 avaliações da amostra R11.1,
a partir **exclusivamente** de ``amostra_sentimento.csv`` (id_humano,
produto_ref e texto). Este módulo:

- nunca lê ``previsoes_*_sistema.csv``, notas ou ``mapeamento_interno.json``
  para montar o prompt (o mapeamento é lido apenas, no pós-processamento,
  para etiquetar o estrato representativa/complementar de cada sugestão);
- não faz nenhuma chamada externa sem configuração explícita por variáveis
  de ambiente (provedor, modelo, URL e chave) — sem isso, apenas registra
  em ``metadados_anotacao_ia.json`` o estado ``nao_executado`` e deixa os
  CSVs de sugestão somente com cabeçalho. Nenhum resultado é simulado;
- valida integralmente o resultado recebido (classes, aspectos do catálogo
  do produto, trechos literais, polaridades, justificativas) antes de
  escrever qualquer sugestão; em caso de erro, não sobrescreve resultados.

Alternativa offline: ``--from-json arquivo.json`` importa anotações já
produzidas fora deste script (ex.: exportadas de outra ferramenta), no
formato documentado em ``protocolo_anotacao_ia.md``, passando pela mesma
validação. Nenhuma dependência nova: a chamada HTTP usa apenas a stdlib
(``urllib``), para um endpoint compatível com o formato de chat completions
definido pela variável ``PERSPECTA_IA_API_URL``.

Uso (sem credenciais configuradas — apenas prepara a estrutura):
    python -X utf8 validacao/anotacao_ia.py
Uso com provedor configurado (requer as 4+ variáveis PERSPECTA_IA_*):
    python -X utf8 validacao/anotacao_ia.py --executar
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DIR_VALIDACAO = RAIZ / "validacao"
sys.path.insert(0, str(RAIZ))

VERSAO_PROMPT = "anotacao_ia_r112_v1"
CLASSES_SENTIMENTO = ("POSITIVO", "NEGATIVO", "NEUTRO", "INDETERMINADO")
POLARIDADES = ("positivo", "negativo", "neutro", "indeterminado")
TIPOS_MENCAO = ("explicita", "implicita")

ARQUIVOS_ENTRADA_PROMPT = ["amostra_sentimento.csv"]
ARQUIVOS_NAO_CONSULTADOS = [
    "previsoes_sentimento_sistema.csv",
    "previsoes_absa_sistema.csv",
]

COLUNAS_IA_SENTIMENTO = [
    "id_humano", "produto_ref", "estrato", "sentimento_sugerido_ia",
    "justificativa_ia", "confianca_modelo", "provedor", "modelo",
    "versao_modelo", "versao_prompt", "data_execucao",
]
COLUNAS_IA_ABSA = [
    "id_humano", "id_mencao_ia", "produto_ref", "estrato", "aspecto",
    "trecho_literal", "polaridade", "tipo_mencao", "justificativa",
    "confianca_modelo", "provedor", "modelo", "versao_modelo",
    "versao_prompt", "data_execucao",
]

ENV_PROVEDOR = "PERSPECTA_IA_PROVEDOR"
ENV_MODELO = "PERSPECTA_IA_MODELO"
ENV_API_URL = "PERSPECTA_IA_API_URL"
ENV_API_KEY = "PERSPECTA_IA_API_KEY"
ENV_VERSAO_MODELO = "PERSPECTA_IA_VERSAO_MODELO"
ENV_IDIOMA = "PERSPECTA_IA_IDIOMA"


def _agora_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def _normalizar(texto: str) -> str:
    return (texto or "").replace("\r\n", "\n").replace("\r", "\n")


def ler_csv(caminho: Path) -> tuple[list[str], list[dict]]:
    with caminho.open(encoding="utf-8", newline="") as f:
        leitor = csv.DictReader(f)
        return leitor.fieldnames or [], list(leitor)


def escrever_csv(caminho: Path, colunas: list[str], linhas: list[dict]) -> None:
    with caminho.open("w", encoding="utf-8", newline="") as f:
        escritor = csv.DictWriter(f, fieldnames=colunas)
        escritor.writeheader()
        for linha in linhas:
            escritor.writerow({c: linha.get(c, "") for c in colunas})


def catalogo_aspectos() -> dict[str, dict[str, str]]:
    """Aspectos canônicos por produto: {produto: {canonico: rotulo}}.

    Reutiliza ``ASPECTOS_POR_PRODUTO`` de ``processamento/extracao_aspectos.py``
    (fonte única do projeto) — nenhum catálogo novo é criado aqui.
    """
    from processamento.extracao_aspectos import ASPECTOS_POR_PRODUTO

    return {
        produto: {canon: rotulo for canon, rotulo, _padrao in itens}
        for produto, itens in ASPECTOS_POR_PRODUTO.items()
    }


def carregar_amostra() -> list[dict]:
    """Lê somente ``amostra_sentimento.csv`` — nunca as previsões do sistema."""
    _campos, linhas = ler_csv(DIR_VALIDACAO / "amostra_sentimento.csv")
    return linhas


def carregar_estratos() -> dict[str, str]:
    """Estrato (representativa/complementar) por id_humano, para etiquetar a
    saída. Lido apenas para contagem/etiqueta — jamais entra no prompt."""
    caminho = DIR_VALIDACAO / "mapeamento_interno.json"
    if not caminho.exists():
        return {}
    mapeamento = json.loads(caminho.read_text(encoding="utf-8"))
    return {m["id_humano"]: m.get("estrato", "") for m in mapeamento}


PROMPT_TEMPLATE = """Você é um anotador assistido que produz SUGESTÕES de anotação \
para uma avaliação de consumidores. Suas sugestões NÃO são verdade de \
referência: serão revisadas independentemente por duas pessoas. Classifique \
EXCLUSIVELY a partir do texto abaixo. Não há nota em estrelas disponível e \
ela não deve ser inferida. Não use conhecimento sobre o produto além do texto.

## Tarefa 1 — sentimento geral (uma classe)
Classes permitidas: POSITIVO, NEGATIVO, NEUTRO, INDETERMINADO.
- POSITIVO: predomina opinião favorável. NEGATIVO: predomina desfavorável.
- NEUTRO: texto informativo/sem polaridade predominante, COM informação \
suficiente para afirmar que não há polaridade.
- INDETERMINADO: informação insuficiente (vazio/curto, só emoji ambíguo, \
contradição sem predominância, ironia ambígua). Não confunda NEUTRO com \
INDETERMINADO: ausência de opinião com texto informativo é NEUTRO; falta de \
informação para decidir é INDETERMINADO.
- Negação: classifique o sentido final da frase inteira.
- Ironia: só classifique a intenção se houver confiança; ambíguo → \
INDETERMINADO.
- Contradição: predominância clara → esse polo; equilíbrio → INDETERMINADO.
- Emojis inequívocos (👍/❤️ → POSITIVO; 👎/😡 → NEGATIVO); ambíguos → \
INDETERMINADO.

## Tarefa 2 — aspectos do produto (ABSA; pode ser zero ou várias menções)
Use SOMENTE os aspectos canônicos listados para este produto:
{aspectos_produto}
Para cada menção: aspecto canônico, trecho_literal (menor trecho copiado \
VERBATIM do texto — nunca reescreva), polaridade \
(positivo|negativo|neutro|indeterminado), tipo_mencao \
(explicita|implicita) e justificativa (obrigatória para implicitas).
Regras: entrega, vendedor, pagamento e embalagem NÃO são aspectos do \
produto; menção sem opinião explícita → polaridade neutro + justificativa \
"menção sem opinião explícita"; sentimentos mistos sobre o mesmo aspecto → \
menções separadas, uma por trecho; não copie o sentimento geral para os \
aspectos; se nenhum aspecto é identificável, liste zero menções.

## Formato de saída (JSON puro, sem markdown)
{{"sentimento_sugerido": "...", "justificativa_sentimento": "...", \
"confianca_modelo": 0.0, "mencoes": [{{"aspecto": "...", \
"trecho_literal": "...", "polaridade": "...", "tipo_mencao": "...", \
"justificativa": "...", "confianca_modelo": 0.0}}]}}

## Avaliação a anotar
id_humano: {id_humano}
produto_ref: {produto_ref}
texto_avaliacao:
\"\"\"{texto}\"\"\""""


def montar_prompt(linha: dict, catalogo: dict[str, dict[str, str]]) -> str:
    produto = linha.get("produto_ref", "")
    aspectos = catalogo.get(produto, {})
    lista = "; ".join(
        f"{canon} ({rotulo})" for canon, rotulo in sorted(aspectos.items()))
    return PROMPT_TEMPLATE.format(
        aspectos_produto=lista or "(nenhum aspecto configurado para este produto)",
        id_humano=linha.get("id_humano", ""),
        produto_ref=produto,
        texto=_normalizar(linha.get("texto_avaliacao", "")),
    )


def hash_prompt(amostra: list[dict], catalogo: dict[str, dict[str, str]]) -> str:
    """Hash do template + catálogo: identifica a versão efetiva do prompt."""
    base = VERSAO_PROMPT + "|" + json.dumps(
        {p: sorted(a) for p, a in catalogo.items()}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Validação (funções puras, reutilizadas pelo verificador e pelos testes)
# ---------------------------------------------------------------------------

def _confianca_ok(valor) -> bool:
    if valor in (None, ""):
        return True
    try:
        return 0.0 <= float(valor) <= 1.0
    except (TypeError, ValueError):
        return False


def validar_resultados(resultados: list[dict], amostra: list[dict],
                       catalogo: dict[str, dict[str, str]]) -> list[str]:
    """Valida sugestões da IA. Cada item de ``resultados``:
    {id_humano, sentimento_sugerido, justificativa_sentimento,
     confianca_modelo, mencoes: [{aspecto, trecho_literal, polaridade,
     tipo_mencao, justificativa, confianca_modelo}]}.
    Retorna a lista de erros (vazia = válido). Nada é corrigido em silêncio.
    """
    erros: list[str] = []
    por_id = {r["id_humano"]: r for r in amostra}
    vistos: set[str] = set()
    for item in resultados:
        hid = item.get("id_humano", "")
        if hid not in por_id:
            erros.append(f"{hid or '?'}: id_humano inexistente na amostra R11.1")
            continue
        if hid in vistos:
            erros.append(f"{hid}: id_humano duplicado nas sugestões")
        vistos.add(hid)
        registro = por_id[hid]
        texto = _normalizar(registro.get("texto_avaliacao", ""))
        produto = registro.get("produto_ref", "")
        sentimento = item.get("sentimento_sugerido", "")
        if sentimento not in CLASSES_SENTIMENTO:
            erros.append(f"{hid}: sentimento_sugerido inválido: {sentimento!r}")
        if not _confianca_ok(item.get("confianca_modelo")):
            erros.append(f"{hid}: confianca_modelo fora de [0,1]")
        for mencao in item.get("mencoes") or []:
            aspecto = mencao.get("aspecto", "")
            if aspecto not in catalogo.get(produto, {}):
                erros.append(
                    f"{hid}: aspecto {aspecto!r} fora do catálogo de {produto}")
            trecho = _normalizar(mencao.get("trecho_literal", ""))
            if not trecho.strip():
                erros.append(f"{hid}: menção {aspecto!r} sem trecho_literal")
            elif trecho not in texto:
                erros.append(
                    f"{hid}: trecho_literal não consta literalmente no texto: {trecho[:60]!r}")
            if mencao.get("polaridade", "") not in POLARIDADES:
                erros.append(f"{hid}: polaridade inválida: {mencao.get('polaridade')!r}")
            if mencao.get("tipo_mencao", "") not in TIPOS_MENCAO:
                erros.append(f"{hid}: tipo_mencao inválido: {mencao.get('tipo_mencao')!r}")
            if mencao.get("tipo_mencao") == "implicita" and not (mencao.get("justificativa") or "").strip():
                erros.append(f"{hid}: menção implícita de {aspecto!r} sem justificativa")
            if not _confianca_ok(mencao.get("confianca_modelo")):
                erros.append(f"{hid}: confianca_modelo de menção fora de [0,1]")
    faltantes = set(por_id) - vistos
    if faltantes:
        erros.append(
            f"{len(faltantes)} avaliações da amostra sem sugestão da IA "
            f"(ex.: {sorted(faltantes)[:3]})")
    return erros


# ---------------------------------------------------------------------------
# Provedor (chamada externa somente com configuração explícita)
# ---------------------------------------------------------------------------

def configuracao_ia() -> dict:
    return {
        "provedor": os.environ.get(ENV_PROVEDOR, ""),
        "modelo": os.environ.get(ENV_MODELO, ""),
        "api_url": os.environ.get(ENV_API_URL, ""),
        "versao_modelo": os.environ.get(ENV_VERSAO_MODELO, ""),
        "temperatura": float(os.environ.get("PERSPECTA_IA_TEMPERATURA", "0")),
        "timeout_s": int(os.environ.get("PERSPECTA_IA_TIMEOUT_S", "60")),
        "tem_chave": bool(os.environ.get(ENV_API_KEY)),
    }


def faltando_configuracao(cfg: dict) -> list[str]:
    faltam = []
    if not cfg["provedor"]:
        faltam.append(ENV_PROVEDOR)
    if not cfg["modelo"]:
        faltam.append(ENV_MODELO)
    if not cfg["api_url"]:
        faltam.append(ENV_API_URL)
    if not cfg["tem_chave"]:
        faltam.append(ENV_API_KEY)
    return faltam


def chamar_provedor(prompt: str, cfg: dict) -> dict:
    """POST no estilo chat-completions. Levanta ValueError em falha —
    nenhum resultado parcial/fictício é fabricado."""
    corpo = json.dumps({
        "model": cfg["modelo"],
        "temperature": cfg["temperatura"],
        "messages": [{"role": "user", "content": prompt}],
        "response_format": {"type": "json_object"},
    }).encode("utf-8")
    requisicao = urllib.request.Request(
        cfg["api_url"], data=corpo, method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {os.environ[ENV_API_KEY]}",
        })
    try:
        with urllib.request.urlopen(requisicao, timeout=cfg["timeout_s"]) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise ValueError(f"falha na chamada ao provedor configurado: {exc}") from exc
    try:
        conteudo = payload["choices"][0]["message"]["content"]
        return json.loads(conteudo)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError(
            "resposta do provedor fora do formato esperado "
            "(choices[0].message.content JSON)") from exc


def executar_sobre_amostra(amostra, catalogo, cfg, limitador=None):
    resultados = []
    for linha in amostra:
        if limitador is not None and len(resultados) >= limitador:
            break
        bruto = chamar_provedor(montar_prompt(linha, catalogo), cfg)
        resultados.append({
            "id_humano": linha["id_humano"],
            "sentimento_sugerido": bruto.get("sentimento_sugerido", ""),
            "justificativa_sentimento": bruto.get("justificativa_sentimento", ""),
            "confianca_modelo": bruto.get("confianca_modelo", ""),
            "mencoes": bruto.get("mencoes") or [],
        })
    return resultados


# ---------------------------------------------------------------------------
# Escrita dos artefatos
# ---------------------------------------------------------------------------

def _metadados_base(status: str, cfg: dict, amostra, estratos, catalogo,
                    extra: dict | None = None) -> dict:
    meta = {
        "protocolo": "R11.2",
        "status": status,
        "data_execucao": _agora_iso(),
        "provedor": cfg.get("provedor", ""),
        "modelo": cfg.get("modelo", ""),
        "versao_modelo": cfg.get("versao_modelo", ""),
        "versao_prompt": VERSAO_PROMPT,
        "hash_prompt_e_catalogo": hash_prompt(amostra, catalogo),
        "parametros": {
            "temperatura": cfg.get("temperatura", 0),
            "timeout_s": cfg.get("timeout_s", 60),
            "idioma_resposta": os.environ.get(ENV_IDIOMA, "pt-BR"),
        },
        "arquivos_entrada_do_prompt": ARQUIVOS_ENTRADA_PROMPT,
        "arquivos_nao_consultados": ARQUIVOS_NAO_CONSULTADOS,
        "sha256_amostra_sentimento": _sha256(
            DIR_VALIDACAO / "amostra_sentimento.csv"),
        "quantidade_amostra": {
            "total": len(amostra),
            "representativa": sum(1 for e in estratos.values() if e == "representativa"),
            "complementar": sum(1 for e in estratos.values() if e == "complementar"),
        },
        "observacao": (
            "Sugestões da IA não são gabarito: a referência final depende da "
            "anotação independente de duas avaliadoras e da adjudicação "
            "documentada. Concordância IA×humano nunca é reportada como "
            "Kappa entre avaliadores humanos."),
    }
    if extra:
        meta.update(extra)
    return meta


def gravar_sugestoes(resultados, amostra, estratos, cfg, meta_extra=None):
    """Grava os dois CSVs de sugestão + metadados com status 'executado'."""
    por_id = {r["id_humano"]: r for r in amostra}
    linhas_sent, linhas_absa = [], []
    for item in resultados:
        reg = por_id[item["id_humano"]]
        base = {
            "produto_ref": reg.get("produto_ref", ""),
            "estrato": estratos.get(item["id_humano"], ""),
            "provedor": cfg.get("provedor", ""),
            "modelo": cfg.get("modelo", ""),
            "versao_modelo": cfg.get("versao_modelo", ""),
            "versao_prompt": VERSAO_PROMPT,
            "data_execucao": _agora_iso(),
        }
        linhas_sent.append({
            "id_humano": item["id_humano"], **base,
            "sentimento_sugerido_ia": item.get("sentimento_sugerido", ""),
            "justificativa_ia": item.get("justificativa_sentimento", ""),
            "confianca_modelo": item.get("confianca_modelo", ""),
        })
        for n, mencao in enumerate(item.get("mencoes") or [], start=1):
            linhas_absa.append({
                "id_humano": item["id_humano"],
                "id_mencao_ia": f"{item['id_humano']}-IA{n:02d}", **base,
                "aspecto": mencao.get("aspecto", ""),
                "trecho_literal": mencao.get("trecho_literal", ""),
                "polaridade": mencao.get("polaridade", ""),
                "tipo_mencao": mencao.get("tipo_mencao", ""),
                "justificativa": mencao.get("justificativa", ""),
                "confianca_modelo": mencao.get("confianca_modelo", ""),
            })
    escrever_csv(DIR_VALIDACAO / "anotacao_ia_sentimento.csv",
                 COLUNAS_IA_SENTIMENTO, linhas_sent)
    escrever_csv(DIR_VALIDACAO / "anotacao_ia_absa.csv",
                 COLUNAS_IA_ABSA, linhas_absa)
    return len(linhas_sent), len(linhas_absa)


def preparar_estrutura_sem_execucao(cfg, amostra, estratos, catalogo, motivo):
    """Cria CSVs só com cabeçalho (se vazios/inexistentes) e metadados
    'nao_executado'. Nunca apaga sugestões existentes."""
    for nome, colunas in (("anotacao_ia_sentimento.csv", COLUNAS_IA_SENTIMENTO),
                          ("anotacao_ia_absa.csv", COLUNAS_IA_ABSA)):
        caminho = DIR_VALIDACAO / nome
        if not caminho.exists():
            escrever_csv(caminho, colunas, [])
    meta = _metadados_base("nao_executado", cfg, amostra, estratos, catalogo, {
        "motivo": motivo,
        "variaveis_faltantes": faltando_configuracao(cfg),
        "resultados": {"sentimento": 0, "mencoes_absa": 0},
    })
    (DIR_VALIDACAO / "metadados_anotacao_ia.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return meta


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cfg = configuracao_ia()
    amostra = carregar_amostra()
    estratos = carregar_estratos()
    catalogo = catalogo_aspectos()

    if "--from-json" in argv:
        indice = argv.index("--from-json")
        origem = Path(argv[indice + 1])
        resultados = json.loads(origem.read_text(encoding="utf-8"))
        fonte = f"importado de {origem.name}"
    elif "--executar" in argv:
        faltam = faltando_configuracao(cfg)
        if faltam:
            meta = preparar_estrutura_sem_execucao(
                cfg, amostra, estratos, catalogo,
                "execução solicitada sem configuração completa")
            print(f"NAO EXECUTADO: faltam {faltam}. "
                  f"Metadados em metadados_anotacao_ia.json (status={meta['status']}).")
            return 2
        resultados = executar_sobre_amostra(amostra, catalogo, cfg)
        fonte = "provedor configurado"
    else:
        faltam = faltando_configuracao(cfg)
        meta = preparar_estrutura_sem_execucao(
            cfg, amostra, estratos, catalogo,
            "nenhuma execução solicitada")
        print(f"ESTRUTURA PREPARADA (status={meta['status']}): "
              f"{len(amostra)} avaliações prontas; configuração da IA "
              f"{'presente' if not faltam else 'ausente (faltam: ' + ', '.join(faltam) + ')'}; "
              "nenhuma chamada externa feita e nenhuma sugestão simulada.")
        return 0

    erros = validar_resultados(resultados, amostra, catalogo)
    if erros:
        meta = _metadados_base("erro_validacao", cfg, amostra, estratos, catalogo, {
            "fonte_resultados": fonte, "erros": erros[:50],
            "total_erros": len(erros),
        })
        (DIR_VALIDACAO / "metadados_anotacao_ia.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"ERRO DE VALIDAÇÃO ({len(erros)} erros; exibindo até 50):")
        for erro in erros[:50]:
            print(" -", erro)
        print("Nenhum CSV de sugestão foi sobrescrito.")
        return 1

    n_sent, n_absa = gravar_sugestoes(resultados, amostra, estratos, cfg)
    meta = _metadados_base("executado", cfg, amostra, estratos, catalogo, {
        "fonte_resultados": fonte,
        "resultados": {"sentimento": n_sent, "mencoes_absa": n_absa},
    })
    (DIR_VALIDACAO / "metadados_anotacao_ia.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Executado ({fonte}): {n_sent} sugestões de sentimento, "
          f"{n_absa} menções ABSA.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
