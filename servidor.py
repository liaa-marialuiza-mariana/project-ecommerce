# -*- coding: utf-8 -*-
"""
Servidor local da plataforma web do LIAA (Etapa 6.1) — somente biblioteca padrão.

Serve EXCLUSIVAMENTE:
  * as nove páginas da plataforma (index + oito módulos);
  * arquivos sob assets/css/, assets/js/ e assets/video/.

Todo o resto (dados/, processamento/, recomendador/, testes/, avaliacoes/,
multidimensional-ecom-ai/, scripts Python, JSONs de dados, backups e manifesto)
retorna 404. A URL nunca é interpretada como comando e não há subprocess/shell.

R2: API de leitura GET-only sob /api/* (rotas exatas, projeções allowlistadas,
paginação/filtros validados, nenhum arquivo bruto exposto). A interface do
recomendador continua fora de escopo; apenas a infraestrutura de aquecimento
do módulo Python existente é preparada (ver `aquecer_recomendador`).

Uso:
    python -X utf8 servidor.py [--host 127.0.0.1] [--porta 8000]
    -> http://127.0.0.1:8000
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import mimetypes
import posixpath
import re
import sys
import threading
import unicodedata
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlparse

RAIZ = Path(__file__).resolve().parent
HOST_PADRAO = "127.0.0.1"
PORTA_PADRAO = 8000

PAGINAS = (
    "index.html",
    "base-dados.html",
    "integracao.html",
    "qualidade.html",
    "sentimentos.html",
    "absa.html",
    "recomendacao.html",
    "metodologia.html",
    "documentacao.html",
)
PREFIXOS_ASSETS_PERMITIDOS = ("/assets/css/", "/assets/js/", "/assets/video/",
                              "/assets/data/")
EXTENSOES_ASSETS_PERMITIDAS = {".css", ".js", ".mp4", ".svg", ".png", ".jpg",
                               ".jpeg", ".gif", ".webp", ".ico", ".json"}


def _caminho_url(caminho_bruto: str) -> str:
    """Normaliza o caminho da URL; traversal vira caminho comum (negado adiante)."""
    decodificado = unquote(caminho_bruto or "/").replace("\\", "/")
    normalizado = posixpath.normpath("/" + decodificado.lstrip("/"))
    return "/" if normalizado == "." else normalizado


def resolver_arquivo(caminho_bruto: str) -> Path | None:
    """Resolve o caminho da URL para um arquivo PERMITIDO ou None (404).

    Allowlist estrita: páginas na raiz ou assets autorizados, sempre dentro
    da raiz do projeto. Qualquer outra coisa — inclusive tentativas de
    traversal para dados/ ou processamento/ — retorna None.
    """
    url = _caminho_url(caminho_bruto)
    nome = url.lstrip("/")
    if url == "/" or nome == "":
        nome = "index.html"
    if "/" not in nome and nome in PAGINAS:
        alvo = RAIZ / nome
        return alvo if alvo.is_file() else None
    if url.startswith(PREFIXOS_ASSETS_PERMITIDOS):
        if Path(nome).suffix.lower() not in EXTENSOES_ASSETS_PERMITIDAS:
            return None
        # JSONs de dados exportados (GitHub Pages) só sob assets/data/.
        if Path(nome).suffix.lower() == ".json" \
                and not url.startswith("/assets/data/"):
            return None
        base_assets = (RAIZ / "assets").resolve()
        alvo = (RAIZ / nome).resolve()
        if base_assets not in alvo.parents or not alvo.is_file():
            return None
        return alvo
    return None


# ===========================================================================
# R2 — API de leitura (GET-only, rotas exatas, projeções allowlistadas)
# ===========================================================================
DIR_TRATADOS = RAIZ / "dados" / "dados_tratados"
ARQUIVOS_RELATORIO = {
    "integracao": DIR_TRATADOS / "relatorio_integracao.json",
    "qualidade": DIR_TRATADOS / "relatorio_qualidade.json",
    "sentimentos": DIR_TRATADOS / "relatorio_sentimentos.json",
    "absa": DIR_TRATADOS / "relatorio_absa.json",
}
CAMINHO_CATALOGO = RAIZ / "dados" / "produtos.json"
CAMINHO_BASE_ABSA = DIR_TRATADOS / "base_absa.json"
CAMINHO_RECOMENDADOR = RAIZ / "recomendador" / "recomendacao.py"

POR_PAGINA_MAX = 50
TEXTO_MAX_BUSCA = 200
TEXTO_MAX_EXIBICAO = 1000
PLATAFORMAS_VALIDAS = {"amazon", "mercadolivre"}
SENTIMENTOS_VALIDOS = {"positivo", "negativo", "neutro", "indeterminado"}
VALIDADES_VALIDAS = {"texto_valido", "texto_potencialmente_util",
                     "texto_muito_curto", "texto_vazio", "somente_emojis"}
IDIOMAS_VALIDOS = {"pt", "es", "nao_identificado"}
TIPOS_MENCAO_VALIDOS = {"explicita", "implicita"}
CHAVES_REMOVIDAS_RELATORIO = {"caminho"}

_CACHE_DADOS: dict = {}
_CACHE_LOCK = threading.Lock()
_RECOMENDADOR_LOCK = threading.Lock()
_RECOMENDADOR_ESTADO: dict = {}


class ErroApi(Exception):
    """Erro tratado da API: status HTTP + mensagem genérica (sem detalhes internos)."""

    def __init__(self, status: int, mensagem: str) -> None:
        super().__init__(mensagem)
        self.status = status
        self.mensagem = mensagem


def _erro(mensagem: str, status: int = 400) -> ErroApi:
    return ErroApi(status, mensagem)


def _sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def _norm_busca(texto: str) -> str:
    return " ".join(_sem_acento(texto).casefold().split())


def _ler_json(caminho: Path):
    """Lê um JSON de caminho FIXO interno (nunca derivado da URL)."""
    return json.loads(caminho.read_text(encoding="utf-8"))


def _dados():
    """Registros/catálogo/relatórios em cache (carregamento único, com lock)."""
    if _CACHE_DADOS:
        return _CACHE_DADOS
    with _CACHE_LOCK:
        if _CACHE_DADOS:
            return _CACHE_DADOS
        try:
            base = _ler_json(CAMINHO_BASE_ABSA)
            registros = base.get("registros", base) if isinstance(base, dict) else base
            catalogo = _ler_json(CAMINHO_CATALOGO).get("produtos", [])
            relatorios = {nome: _ler_json(caminho)
                          for nome, caminho in ARQUIVOS_RELATORIO.items()}
        except Exception:
            raise _erro("dados internos indisponíveis", 500) from None
        mencoes = []
        for registro in registros:
            for entrada in registro.get("analise_aspectos") or []:
                mencoes.append((registro, entrada))
        aspectos_validos = {
            entrada.get("aspecto_canonico")
            for _reg, entrada in mencoes
        }
        declarados = (relatorios["absa"].get("parametros", {})
                      .get("aspectos_por_produto", {}))
        for itens in declarados.values():
            aspectos_validos.update(itens)
        aspectos_validos.discard(None)
        _CACHE_DADOS.update({
            "registros": registros,
            "catalogo": catalogo,
            "produtos_ref": {p.get("produto_ref") for p in catalogo},
            "relatorios": relatorios,
            "mencoes": mencoes,
            "aspectos_validos": aspectos_validos,
        })
        return _CACHE_DADOS


def _remover_chaves(valor, proibidas=CHAVES_REMOVIDAS_RELATORIO):
    if isinstance(valor, dict):
        return {k: _remover_chaves(v, proibidas) for k, v in valor.items()
                if k not in proibidas}
    if isinstance(valor, list):
        return [_remover_chaves(item, proibidas) for item in valor]
    return valor


def _parametros(query: str, permitidos: set[str]) -> dict[str, str]:
    """Valida query string: só parâmetros permitidos, sem duplicados/vazios."""
    parametros: dict[str, str] = {}
    for nome, valor in parse_qsl(query, keep_blank_values=True):
        if nome not in permitidos:
            raise _erro(f"parâmetro não permitido: {nome}")
        if nome in parametros:
            raise _erro(f"parâmetro duplicado: {nome}")
        if valor == "":
            raise _erro(f"parâmetro vazio: {nome}")
        parametros[nome] = valor
    return parametros


def _paginacao(parametros: dict[str, str]) -> tuple[int, int]:
    pagina_txt = parametros.get("pagina", "1")
    por_txt = parametros.get("por_pagina", "25")
    if not re.fullmatch(r"\d+", pagina_txt) or not re.fullmatch(r"\d+", por_txt):
        raise _erro("pagina e por_pagina devem ser inteiros positivos")
    pagina, por_pagina = int(pagina_txt), int(por_txt)
    if pagina < 1:
        raise _erro("pagina deve ser >= 1")
    if not 1 <= por_pagina <= POR_PAGINA_MAX:
        raise _erro(f"por_pagina deve estar entre 1 e {POR_PAGINA_MAX}")
    return pagina, por_pagina


def _enum(parametros, nome, validos, rotulo=None):
    valor = parametros.get(nome)
    if valor is not None and valor not in validos:
        raise _erro(f"{rotulo or nome} inválido")
    return valor


def _busca(parametros) -> str:
    valor = parametros.get("busca", "")
    if len(valor) > TEXTO_MAX_BUSCA:
        raise _erro("busca excede o tamanho máximo")
    return _norm_busca(valor)


def _envelope(itens_todos: list, pagina: int, por_pagina: int) -> dict:
    total = len(itens_todos)
    inicio = (pagina - 1) * por_pagina
    return {
        "pagina": pagina,
        "por_pagina": por_pagina,
        "total": total,
        "total_paginas": (total + por_pagina - 1) // por_pagina if total else 0,
        "itens": itens_todos[inicio:inicio + por_pagina],
    }


def _resumo() -> dict:
    dados = _dados()
    registros, catalogo = dados["registros"], dados["catalogo"]
    rel = dados["relatorios"]
    notas = Counter(str(int(r["nota"])) if isinstance(r.get("nota"), (int, float))
                    and float(r["nota"]).is_integer() else str(r.get("nota"))
                    for r in registros)
    return {
        "total_avaliacoes": len(registros),
        "total_produtos": len(catalogo),
        "total_anuncios": sum(len(p.get("anuncios") or []) for p in catalogo),
        "categorias": dict(sorted(Counter(
            p.get("categoria", "desconhecida") for p in catalogo).items())),
        "por_plataforma": dict(sorted(Counter(
            r.get("plataforma") for r in registros).items())),
        "por_produto": dict(sorted(Counter(
            r.get("produto_ref") for r in registros).items())),
        "distribuicao_notas": dict(sorted(notas.items())),
        "sentimentos": rel["sentimentos"].get("distribuicao"),
        "qualidade": {
            "aptos_para_analise": rel["qualidade"].get("totais", {}).get(
                "aptos_para_analise"),
            "validade": rel["qualidade"].get("validade"),
        },
        "absa": {
            "cobertura": rel["absa"].get("cobertura"),
            "distribuicao": rel["absa"].get("distribuicao"),
        },
        "integracao": {
            "por_plataforma": rel["integracao"].get("por_plataforma"),
            "sem_correspondencia_total": rel["integracao"].get(
                "sem_correspondencia", {}).get("total"),
        },
    }


def _produtos() -> dict:
    itens = []
    for produto in _dados()["catalogo"]:
        anuncios = [{
            "plataforma": a.get("plataforma"),
            "id_produto": a.get("id_produto"),
            "id_tipo": a.get("id_tipo"),
            "id_confiavel": a.get("id_confiavel"),
            "titulo_anuncio": a.get("titulo_anuncio"),
            "variante": a.get("variante"),
        } for a in produto.get("anuncios") or []]
        itens.append({
            "produto_ref": produto.get("produto_ref"),
            "nome_logico": produto.get("nome_logico"),
            "categoria": produto.get("categoria"),
            "atributos": produto.get("atributos"),
            "anuncios": anuncios,
            "variantes": produto.get("variantes"),
        })
    return {"total": len(itens), "itens": itens}


def _projetar_avaliacao(registro: dict) -> dict:
    texto = registro.get("comentario_limpo") or ""
    geral = registro.get("analise_sentimento") or {}
    return {
        "id_registro": registro.get("id_registro"),
        "produto_ref": registro.get("produto_ref"),
        "plataforma": registro.get("plataforma"),
        "nota": registro.get("nota"),
        "comentario_limpo": texto[:TEXTO_MAX_EXIBICAO],
        "texto_truncado": len(texto) > TEXTO_MAX_EXIBICAO,
        "validade_comentario": registro.get("validade_comentario"),
        "idioma": registro.get("idioma"),
        "apto_para_analise": registro.get("apto_para_analise"),
        "qtd_palavras": registro.get("qtd_palavras"),
        "sentimento_geral": geral.get("classificacao"),
        "score_sentimento": geral.get("score"),
        "confianca_sentimento": geral.get("confianca"),
        "n_aspectos": len(registro.get("analise_aspectos") or []),
    }


def _avaliacoes(query: str) -> dict:
    parametros = _parametros(query, {"pagina", "por_pagina", "produto",
                                     "plataforma", "nota", "validade",
                                     "idioma", "sentimento", "apto", "busca"})
    pagina, por_pagina = _paginacao(parametros)
    dados = _dados()
    produto = _enum(parametros, "produto", dados["produtos_ref"], "produto")
    plataforma = _enum(parametros, "plataforma", PLATAFORMAS_VALIDAS)
    validade = _enum(parametros, "validade", VALIDADES_VALIDAS)
    idioma = _enum(parametros, "idioma", IDIOMAS_VALIDOS)
    sentimento = _enum(parametros, "sentimento", SENTIMENTOS_VALIDOS)
    nota = None
    if "nota" in parametros:
        if not re.fullmatch(r"[1-5](\.0)?", parametros["nota"]):
            raise _erro("nota inválida (use 1 a 5)")
        nota = float(parametros["nota"])
    apto = None
    if "apto" in parametros:
        if parametros["apto"] not in {"true", "false"}:
            raise _erro("apto deve ser true ou false")
        apto = parametros["apto"] == "true"
    termo = _busca(parametros)

    itens = []
    for registro in dados["registros"]:
        if produto and registro.get("produto_ref") != produto:
            continue
        if plataforma and registro.get("plataforma") != plataforma:
            continue
        if nota is not None and registro.get("nota") != nota:
            continue
        if validade and registro.get("validade_comentario") != validade:
            continue
        if idioma and registro.get("idioma") != idioma:
            continue
        if apto is not None and bool(registro.get("apto_para_analise")) != apto:
            continue
        geral = (registro.get("analise_sentimento") or {}).get("classificacao")
        if sentimento and geral != sentimento:
            continue
        if termo and termo not in _norm_busca(
                registro.get("comentario_limpo") or ""):
            continue
        itens.append(_projetar_avaliacao(registro))
    return _envelope(itens, pagina, por_pagina)


def _projetar_mencao(registro: dict, entrada: dict) -> dict:
    return {
        "id_registro": registro.get("id_registro"),
        "produto_ref": registro.get("produto_ref"),
        "plataforma": registro.get("plataforma"),
        "aspecto_canonico": entrada.get("aspecto_canonico"),
        "aspecto": entrada.get("aspecto"),
        "sentimento": entrada.get("sentimento"),
        "score": entrada.get("score"),
        "confianca": entrada.get("confianca"),
        "tipo_mencao": entrada.get("tipo_mencao"),
        "trecho_evidencia": entrada.get("trecho_evidencia"),
        "misto": entrada.get("misto"),
        "qtd_evidencias": entrada.get("qtd_evidencias"),
        "termos_evidencia": [str(ev.get("termo"))
                             for ev in (entrada.get("evidencias") or [])
                             if ev.get("termo")],
    }


def _mencoes_absa(query: str) -> dict:
    parametros = _parametros(query, {"pagina", "por_pagina", "produto",
                                     "plataforma", "aspecto", "sentimento",
                                     "tipo_mencao", "busca"})
    pagina, por_pagina = _paginacao(parametros)
    dados = _dados()
    produto = _enum(parametros, "produto", dados["produtos_ref"], "produto")
    plataforma = _enum(parametros, "plataforma", PLATAFORMAS_VALIDAS)
    aspecto = _enum(parametros, "aspecto", dados["aspectos_validos"], "aspecto")
    sentimento = _enum(parametros, "sentimento", SENTIMENTOS_VALIDOS)
    tipo = _enum(parametros, "tipo_mencao", TIPOS_MENCAO_VALIDOS)
    termo = _busca(parametros)

    itens = []
    for registro, entrada in dados["mencoes"]:
        if produto and registro.get("produto_ref") != produto:
            continue
        if plataforma and registro.get("plataforma") != plataforma:
            continue
        if aspecto and entrada.get("aspecto_canonico") != aspecto:
            continue
        if sentimento and entrada.get("sentimento") != sentimento:
            continue
        if tipo and entrada.get("tipo_mencao") != tipo:
            continue
        if termo and termo not in _norm_busca(
                entrada.get("trecho_evidencia") or ""):
            continue
        itens.append(_projetar_mencao(registro, entrada))
    return _envelope(itens, pagina, por_pagina)


def _projetar_evidencias_rec(item: dict) -> dict:
    return {
        "aspecto": item.get("aspecto"),
        "polaridade_ajustada": item.get("polaridade_ajustada"),
        "n_pos": item.get("n_pos"), "n_neg": item.get("n_neg"),
        "nivel_evidencia": item.get("nivel_evidencia"),
        "evidencia_validada": item.get("evidencia_validada"),
        "qtd_evidencias_rejeitadas": item.get("qtd_evidencias_rejeitadas"),
        "evidencias": [{
            "id_registro": ev.get("id_registro"),
            "trecho": ev.get("trecho"),
            "sentimento": ev.get("sentimento"),
            "termos_evidencia": ev.get("termos_evidencia"),
        } for ev in item.get("evidencias") or []],
    }


def _projetar_ficha_rec(ficha: dict) -> dict:
    return {
        "produto_ref": ficha.get("produto_ref"),
        "nome": ficha.get("nome"),
        "categoria": ficha.get("categoria"),
        "status": ficha.get("status"),
        "rank_na_categoria": ficha.get("rank_na_categoria"),
        "score_principal": ficha.get("score_principal"),
        "cobertura_prioridades": ficha.get("cobertura_prioridades"),
        "cobertura_prioridades_aplicaveis":
            ficha.get("cobertura_prioridades_aplicaveis"),
        "peso_total_aplicavel": ficha.get("peso_total_aplicavel"),
        "aspectos_nao_aplicaveis": ficha.get("aspectos_nao_aplicaveis"),
        "aspectos_aplicaveis_sem_polaridade":
            ficha.get("aspectos_aplicaveis_sem_polaridade"),
        "aspectos_aplicaveis_com_polaridade":
            ficha.get("aspectos_aplicaveis_com_polaridade"),
        "similaridade_cosseno": ficha.get("similaridade_cosseno"),
        "cosseno_detalhe": {
            "dimensao": (ficha.get("cosseno_detalhe") or {}).get("dimensao"),
            "aspectos": (ficha.get("cosseno_detalhe") or {}).get("aspectos"),
            "motivo": (ficha.get("cosseno_detalhe") or {}).get("motivo"),
        },
        "nivel_evidencia": ficha.get("nivel_evidencia"),
        "qtd_avaliacoes_consideradas": ficha.get("qtd_avaliacoes_consideradas"),
        "qtd_evidencias_prioridades": ficha.get("qtd_evidencias_prioridades"),
        "detalhe_prioridades": ficha.get("detalhe_prioridades"),
        "aspectos_favoraveis": [_projetar_evidencias_rec(i)
                                for i in ficha.get("aspectos_favoraveis") or []],
        "aspectos_desfavoraveis": [_projetar_evidencias_rec(i)
                                   for i in ficha.get("aspectos_desfavoraveis") or []],
        "justificativa": ficha.get("justificativa"),
    }


def _api_recomendador(perfil_texto: str) -> dict:
    """Executa o recomendador Python existente (sem subprocesso/CLI).

    Valida o perfil com `validar_perfil`/`parse_perfil` reais e reutiliza o
    cache de registros/catálogo já carregado pela API de leitura.
    """
    if len(perfil_texto) > 500:
        raise _erro("perfil excede o tamanho máximo")
    if perfil_texto.count(",") + 1 > 20:
        raise _erro("perfil excede o número máximo de aspectos (20)")
    dados = _dados()
    catalogo = {
        p.get("produto_ref"): {
            "nome_logico": p.get("nome_logico"),
            "categoria": p.get("categoria"),
        }
        for p in dados["catalogo"]
    }
    with _EXECUCAO_RECOMENDADOR_LOCK:
        aquecer_recomendador()
        modulo = _MODULO_RECOMENDADOR
        if modulo is None:
            raise _erro("módulo do recomendador indisponível", 500)
        try:
            perfil = modulo.parse_perfil(
                perfil_texto, registros=dados["registros"])
        except ValueError as exc:
            raise _erro(str(exc)[:300]) from None
        except Exception:
            raise _erro("erro interno", 500) from None
        try:
            resultado = modulo.recomendar(
                dados["registros"], catalogo, perfil)
        except ErroApi:
            raise
        except Exception:
            raise _erro("erro interno", 500) from None
    por_categoria = {}
    for categoria, grupo in resultado["por_categoria"].items():
        por_categoria[categoria] = {
            "produto_unico": grupo.get("produto_unico"),
            "ranking": grupo.get("ranking"),
            "recomendacao": grupo.get("recomendacao"),
            "produtos_insuficientes": grupo.get("produtos_insuficientes"),
            "produtos_perfil_incompativel":
                grupo.get("produtos_perfil_incompativel"),
            "observacao": grupo.get("observacao"),
            "produtos": [_projetar_ficha_rec(f) for f in grupo.get("produtos") or []],
        }
    parametros = resultado.get("parametros") or {}
    return {
        "perfil_normalizado": resultado.get("perfil_normalizado"),
        "interpretacao_score": parametros.get("interpretacao_score"),
        "parametros": {
            "k_encolhimento": parametros.get("k_encolhimento"),
            "limiar_cobertura_prioridades":
                parametros.get("limiar_cobertura_prioridades"),
            "formula_polaridade_ajustada":
                parametros.get("formula_polaridade_ajustada"),
            "formula_score": parametros.get("formula_score"),
            "nota_cosseno": parametros.get("nota_cosseno"),
        },
        "por_categoria": por_categoria,
    }


def despachar_api(caminho: str, query: str) -> dict:
    """Roteia rotas EXATAS da API; qualquer outra rota /api/* é 404."""
    dados = _dados()
    if caminho == "/api/resumo":
        _parametros(query, set())
        return _resumo()
    if caminho == "/api/produtos":
        _parametros(query, set())
        return _produtos()
    if caminho.startswith("/api/relatorio/"):
        nome = caminho[len("/api/relatorio/"):]
        if nome in ARQUIVOS_RELATORIO:
            _parametros(query, set())
            return _remover_chaves(dados["relatorios"][nome])
        raise _erro("relatório não encontrado", 404)
    if caminho == "/api/avaliacoes":
        return _avaliacoes(query)
    if caminho == "/api/mencoes-absa":
        return _mencoes_absa(query)
    if caminho == "/api/recomendador":
        parametros = _parametros(query, {"perfil"})
        if "perfil" not in parametros:
            raise _erro("parâmetro perfil é obrigatório (ex.: perfil=camera=0.6,bateria=0.4)")
        return _api_recomendador(parametros["perfil"])
    raise _erro("rota não encontrada", 404)


_MODULO_RECOMENDADOR = None
_EXECUCAO_RECOMENDADOR_LOCK = threading.Lock()


def _obter_modulo_recomendador():
    """Carrega recomendador/recomendacao.py por caminho (sem tocar sys.path)."""
    global _MODULO_RECOMENDADOR
    if _MODULO_RECOMENDADOR is not None:
        return _MODULO_RECOMENDADOR
    spec = importlib.util.spec_from_file_location(
        "liaa_recomendacao_api", CAMINHO_RECOMENDADOR)
    if spec is None or spec.loader is None:
        raise RuntimeError("módulo do recomendador indisponível")
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo  # dataclasses (anotações futuras) exigem isto
    try:
        spec.loader.exec_module(modulo)
    except Exception:
        sys.modules.pop(spec.name, None)
        raise
    _MODULO_RECOMENDADOR = modulo
    return modulo


def aquecer_recomendador(modulo=None) -> dict:
    """Prepara (uma única vez, com lock) a infraestrutura do recomendador.

    Carrega o módulo existente por caminho, registra catálogo/registros em
    cache e dispara o carregamento preguiçoso do cosseno legado — a parte
    cara (muitos segundos) sai da primeira requisição futura (R7). Falhas
    do legado são registradas como indisponibilidade, sem derrubar o
    servidor estático/ API de leitura. Não escreve arquivos.
    """
    with _RECOMENDADOR_LOCK:
        if _RECOMENDADOR_ESTADO.get("aquecido"):
            return dict(_RECOMENDADOR_ESTADO)
        try:
            modulo = modulo if modulo is not None else _obter_modulo_recomendador()
            estado = {
                "aquecido": True,
                "registros": len(modulo.carregar_registros()),
                "catalogo": len(modulo.carregar_catalogo()),
                "cosseno_legado_disponivel": True,
            }
        except Exception:
            estado = {"aquecido": False, "cosseno_legado_disponivel": False}
        _RECOMENDADOR_ESTADO.update(estado)
        return dict(_RECOMENDADOR_ESTADO)


def aquecer_em_segundo_plano() -> threading.Thread:
    """Dispara o aquecimento em thread daemon (não bloqueia a subida)."""
    def _trabalhar():
        try:
            aquecer_recomendador()
        except Exception:  # defensivo: aquecimento nunca derruba o servidor
            pass

    thread = threading.Thread(target=_trabalhar, daemon=True,
                              name="liaa-aquecimento-recomendador")
    thread.start()
    return thread


class ManipuladorPlataforma(BaseHTTPRequestHandler):
    """Somente leitura; nenhum parâmetro da URL é executado ou interpretado."""

    server_version = "LIAA/1.0"

    def log_message(self, formato: str, *args: object) -> None:  # silencia o log padrão
        pass

    def do_GET(self) -> None:
        self._servir(head_only=False)

    def do_HEAD(self) -> None:
        self._servir(head_only=True)

    # API e servidor são somente leitura: demais métodos são recusados (405).
    def do_POST(self) -> None:
        self._metodo_nao_permitido()

    def do_PUT(self) -> None:
        self._metodo_nao_permitido()

    def do_DELETE(self) -> None:
        self._metodo_nao_permitido()

    def do_PATCH(self) -> None:
        self._metodo_nao_permitido()

    def _metodo_nao_permitido(self) -> None:
        caminho = _caminho_url(urlparse(self.path).path)
        if caminho == "/api" or caminho.startswith("/api/"):
            self._responder_json(405, {"erro": "método não permitido; use GET"},
                                 allow="GET")
        else:
            self._responder_texto(405, "405 — método não permitido.\n", False,
                                  allow="GET, HEAD")

    def _responder_json(self, codigo: int, objeto, allow: str | None = None) -> None:
        corpo = json.dumps(objeto, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        if allow:
            self.send_header("Allow", allow)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _servir_api(self, caminho: str, query: str) -> None:
        try:
            resultado = despachar_api(caminho, query)
        except ErroApi as exc:
            self._responder_json(exc.status, {"erro": exc.mensagem})
            return
        except Exception:  # nunca expor traceback/caminhos internos ao cliente
            self._responder_json(500, {"erro": "erro interno"})
            return
        self._responder_json(200, resultado)

    def _responder_texto(self, codigo: int, texto: str, head_only: bool,
                         allow: str | None = None) -> None:
        corpo = texto.encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        if allow:
            self.send_header("Allow", allow)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        if not head_only:
            self.wfile.write(corpo)

    def _servir(self, head_only: bool) -> None:
        analise = urlparse(self.path)
        caminho_api = _caminho_url(analise.path)
        if caminho_api == "/api" or caminho_api.startswith("/api/"):
            if analise.path.endswith("/") and len(analise.path) > 1:
                # Rotas da API são exatas: barra final não é a mesma rota.
                self._responder_json(404, {"erro": "rota não encontrada"})
                return
            if head_only:  # API é GET-only
                self._metodo_nao_permitido()
                return
            self._servir_api(caminho_api, analise.query)
            return
        caminho = resolver_arquivo(analise.path)
        if caminho is None:
            self._responder_texto(
                404, "404 — página ou recurso não encontrado na plataforma LIAA.\n",
                head_only)
            return
        tipo = mimetypes.guess_type(caminho.name)[0] or "application/octet-stream"
        if caminho.suffix == ".html":
            tipo = "text/html; charset=utf-8"
        elif caminho.suffix == ".css":
            tipo = "text/css; charset=utf-8"
        elif caminho.suffix == ".js":
            tipo = "text/javascript; charset=utf-8"

        tamanho = caminho.stat().st_size
        inicio, fim = 0, tamanho - 1
        codigo = 200
        faixa = self.headers.get("Range", "")
        if faixa.startswith("bytes=") and "-" in faixa:
            try:
                ini_txt, fim_txt = faixa[6:].split("-", 1)
                inicio = int(ini_txt) if ini_txt else max(0, tamanho - int(fim_txt or 0))
                fim = int(fim_txt) if fim_txt and ini_txt else tamanho - 1
            except ValueError:
                inicio, fim = 0, tamanho - 1
            if inicio > fim or inicio >= tamanho:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{tamanho}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            fim = min(fim, tamanho - 1)
            codigo = 206

        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(fim - inicio + 1))
        if codigo == 206:
            self.send_header("Content-Range", f"bytes {inicio}-{fim}/{tamanho}")
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        if head_only:
            return
        with caminho.open("rb") as arquivo:
            arquivo.seek(inicio)
            restante = fim - inicio + 1
            while restante > 0:
                bloco = arquivo.read(min(65536, restante))
                if not bloco:
                    break
                self.wfile.write(bloco)
                restante -= len(bloco)


def criar_servidor(host: str = HOST_PADRAO, porta: int = PORTA_PADRAO) -> ThreadingHTTPServer:
    """Cria o servidor (sem iniciar o atendimento) — usado também pelos testes."""
    servidor = ThreadingHTTPServer((host, int(porta)), ManipuladorPlataforma)
    servidor.daemon_threads = True
    return servidor


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plataforma web do LIAA (servidor local)")
    parser.add_argument("--host", default=HOST_PADRAO,
                        help="interface de escuta (padrão: 127.0.0.1, apenas local)")
    parser.add_argument("--porta", type=int, default=PORTA_PADRAO,
                        help="porta TCP (padrão: 8000)")
    args = parser.parse_args(argv)
    servidor = criar_servidor(args.host, args.porta)
    host, porta = servidor.server_address[:2]
    print(f"Plataforma LIAA em http://{host}:{porta}  (Ctrl+C para encerrar)")
    aquecer_em_segundo_plano()  # R2: prepara o recomendador sem bloquear a subida
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
