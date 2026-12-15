# -*- coding: utf-8 -*-


"""
Recomendador 

Etapa 5 do LIAA - Sistema de recomendacao inteligente.

Compara produtos da MESMA categoria a partir das evidencias reais do ABSA
(Etapa 4, ``dados/dados_tratados/base_absa.json``), ponderadas pelas
prioridades declaradas pelo consumidor.

Algoritmo (deterministico):
  1. Agrega, por produto e aspecto canonico, as mencoes do ABSA em
     positivos / negativos / neutros com evidencia / sem opiniao /
     indeterminados (ver ``agregar_aspectos`` para a definicao de cada classe).
  2. Calcula polaridade bruta ``(pos-neg)/(pos+neg)`` e polaridade ajustada
     ``(pos-neg)/(pos+neg+k)`` com ``k=5`` (encolhimento). Sem pos/neg, a
     polaridade e ``None`` - nunca se inventa polaridade.
  3. Valida e normaliza o perfil do consumidor (soma 1). Nenhuma
     preferencia e presumida: perfil vazio e erro.
  4. Score principal = media ponderada das polaridades ajustadas das
     prioridades, com pesos = peso do consumidor x confiabilidade da
     evidencia (``n/(n+k)``), sobre apenas os aspectos com polaridade
     (mascaramento + renormalizacao). Por ser media ponderada de valores em
     [-1, 1], o score permanece em [-1, 1].
  5. Similaridade por cosseno do modulo legado
     (``multidimensional-ecom-ai/src/recommender.py``, reutilizado por
     importacao por caminho, sem duplicar a implementacao) e metrica
     complementar e criterio de desempate - nao substitui o score.
     Usa dimensoes comuns a categoria (aspectos aplicaveis com polaridade
     em todos os produtos); dimensao < 2 => null (1 aspecto degeneraria
     para 1.0). O cosseno ignora magnitude: vetores positivos proporcionais
     dao ~1.0 mesmo com scores diferentes.
  6. Aspectos nao aplicaveis ao produto (nao declarados no ABSA) sao
     excluidos sem penalidade; a elegibilidade usa a cobertura renormalizada
     sobre os aspectos APLICAVEIS. Produtos com cobertura aplicavel < 50%
     ou evidencia insuficiente sao ``dados_insuficientes``; sem nenhum
     aspecto aplicavel, ``perfil_incompativel``. Nenhum fica no ranking.
     Categorias com um unico produto mostram apenas a ficha.

O score e uma pontuacao relativa do metodo em [-1, 1], NAO uma
probabilidade de satisfacao. Cada ficha traz aspectos favoraveis/
desfavoraveis com ate duas evidencias literais VALIDADAS por aspecto
(``id_registro``, trecho do ABSA, sentimento e termos; ver
``validar_evidencia``); evidencias rejeitadas sao sinalizadas com o
motivo e nao sustentam a justificativa.

Uso:
    python -X utf8 recomendador/recomendacao.py --perfil camera=0.6,bateria=0.4 --json
    python -X utf8 recomendador/recomendacao.py --perfil camera=0.6,bateria=0.4

A execucao grava ``dados/dados_tratados/relatorio_recomendacao.json``.
Somente leitura sobre as bases das etapas anteriores.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import sys
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DIR_TRATADOS = RAIZ / "dados" / "dados_tratados"
BASE_ABSA = DIR_TRATADOS / "base_absa.json"
CATALOGO = RAIZ / "dados" / "produtos.json"
RELATORIO_SAIDA = DIR_TRATADOS / "relatorio_recomendacao.json"
CAMINHO_LEGADO = RAIZ / "multidimensional-ecom-ai" / "src" / "recommender.py"

METODO = "recomendacao_absa_v1"
VERSAO_MODULO = "1.1.0"
SCHEMA_VERSION = "1.0"

# Aliases de rotulo -> canonico, alem da normalizacao (sem acento, espaco/_).
ALIASES_ASPECTO = {
    "som": "qualidade_som",
    "qualidade_do_som": "qualidade_som",
    "qualidade_sonora": "qualidade_som",
    "memoria_ram": "ram",
    "bateria_duracao": "bateria",
}


@dataclass(frozen=True)
class ConfigRecomendacao:
    """Parametros configuraveis centralizados da Etapa 5."""

    k_encolhimento: float = 5.0
    limiar_cobertura_prioridades: float = 0.5
    # Niveis de evidencia sobre n_pos + n_neg (contagem de mencoes com polaridade):
    # insuficiente 0-2, baixo 3-9, medio 10-29, alto >=30.
    evidencia_insuficiente_max: int = 2
    evidencia_baixo_max: int = 9
    evidencia_medio_max: int = 29
    max_evidencias_por_aspecto: int = 2

    def __post_init__(self) -> None:
        if self.k_encolhimento < 0:
            raise ValueError("k_encolhimento nao pode ser negativo")
        if not 0.0 <= self.limiar_cobertura_prioridades <= 1.0:
            raise ValueError("limiar_cobertura_prioridades deve estar em [0, 1]")
        limites = (
            self.evidencia_insuficiente_max,
            self.evidencia_baixo_max,
            self.evidencia_medio_max,
        )
        if tuple(sorted(limites)) != limites or min(limites) < 0:
            raise ValueError("limites de evidencia devem ser nao-negativos e crescentes")
        if self.max_evidencias_por_aspecto < 1:
            raise ValueError("max_evidencias_por_aspecto deve ser >= 1")


CONFIG_PADRAO = ConfigRecomendacao()


def _sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def normalizar_aspecto(nome: object) -> str:
    """Forma canonica provavel de um aspecto informado pelo usuario."""
    if not isinstance(nome, str) or not nome.strip():
        raise ValueError(f"aspecto invalido: {nome!r}")
    base = _sem_acento(nome.strip().casefold()).replace("-", " ").replace("_", " ")
    base = "_".join(base.split())
    return ALIASES_ASPECTO.get(base, base)


def _aspectos_conhecidos(registros: list[dict]) -> set[str]:
    """Aspectos validos: observados na base + declarados no ABSA (Etapa 4)."""
    conhecidos = {
        entrada.get("aspecto_canonico")
        for registro in registros
        for entrada in (registro.get("analise_aspectos") or [])
    }
    conhecidos.discard(None)
    try:
        sys.path.insert(0, str(RAIZ / "processamento"))
        import extracao_aspectos as absa  # noqa: PLC0415

        for itens in absa.ASPECTOS_POR_PRODUTO.values():
            conhecidos.update(canon for canon, _rotulo, _padrao in itens)
    except Exception:  # pragma: no cover - ABSA continua usavel via base observada
        pass
    return conhecidos


def validar_perfil(perfil, registros: list[dict] | None = None,
                   aspectos_validos: set[str] | None = None) -> dict[str, float]:
    """Valida o perfil e o normaliza para soma 1.

    Aceita dict ``{aspecto: peso}`` ou texto ``"camera=0.6,bateria=0.4"``.
    Rejeita perfil vazio, aspecto inexistente, peso negativo/zero isolado,
    nao numerico, nao finito ou duplicado apos normalizacao. Pesos zero
    individuais sao descartados; se nenhum peso positivo restar, erro.
    """
    if isinstance(perfil, str):
        bruto: dict[str, object] = {}
        texto = perfil.strip()
        if not texto:
            raise ValueError("perfil vazio: informe ao menos uma prioridade (ex.: camera=0.6)")
        for parte in texto.split(","):
            parte = parte.strip()
            if not parte:
                continue
            if "=" not in parte:
                raise ValueError(f"item de perfil invalido (esperado aspecto=peso): {parte!r}")
            nome, valor = parte.split("=", 1)
            canonico = normalizar_aspecto(nome)
            if canonico in bruto:
                raise ValueError(f"aspecto duplicado no perfil: {canonico}")
            bruto[canonico] = valor.strip()
    elif isinstance(perfil, dict):
        bruto = {}
        for nome, valor in perfil.items():
            canonico = normalizar_aspecto(nome)
            if canonico in bruto:
                raise ValueError(f"aspecto duplicado no perfil: {canonico}")
            bruto[canonico] = valor
    else:
        raise ValueError("perfil deve ser dict ou texto 'aspecto=peso,...'")

    validos = aspectos_validos
    if validos is None and registros is not None:
        validos = _aspectos_conhecidos(registros)

    pesos: dict[str, float] = {}
    for canonico, valor in bruto.items():
        if validos is not None and canonico not in validos:
            raise ValueError(
                f"aspecto inexistente: {canonico!r}; validos: {sorted(validos)}"
            )
        try:
            peso = float(valor)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            raise ValueError(f"peso nao numerico para {canonico!r}: {valor!r}") from None
        if math.isnan(peso) or math.isinf(peso):
            raise ValueError(f"peso nao finito para {canonico!r}: {valor!r}")
        if peso < 0:
            raise ValueError(f"peso negativo para {canonico!r}: {peso}")
        if peso == 0:
            continue
        pesos[canonico] = peso
    if not pesos:
        raise ValueError("perfil vazio: nenhum peso positivo informado")
    soma = sum(pesos.values())
    return {nome: pesos[nome] / soma for nome in sorted(pesos)}


def parse_perfil(texto: str, registros: list[dict] | None = None) -> dict[str, float]:
    return validar_perfil(texto, registros=registros)


def nivel_evidencia(n_polaridade: int, config: ConfigRecomendacao = CONFIG_PADRAO) -> str:
    if n_polaridade <= config.evidencia_insuficiente_max:
        return "insuficiente"
    if n_polaridade <= config.evidencia_baixo_max:
        return "baixo"
    if n_polaridade <= config.evidencia_medio_max:
        return "medio"
    return "alto"


def confiabilidade_evidencia(n_polaridade: int,
                             config: ConfigRecomendacao = CONFIG_PADRAO) -> float:
    """Confiabilidade continua em [0, 1): n/(n+k), com o k do encolhimento."""
    if n_polaridade <= 0:
        return 0.0
    return n_polaridade / (n_polaridade + config.k_encolhimento)


def calcular_polaridades(n_pos: int, n_neg: int,
                         config: ConfigRecomendacao = CONFIG_PADRAO) -> dict:
    """Polaridade bruta e ajustada; (None, None) sem pos/neg nao ha base."""
    total = n_pos + n_neg
    if total == 0:
        return {"polaridade_bruta": None, "polaridade_ajustada": None}
    return {
        "polaridade_bruta": round((n_pos - n_neg) / total, 6),
        "polaridade_ajustada": round(
            (n_pos - n_neg) / (total + config.k_encolhimento), 6),
    }


def _classe_mencao(entrada: dict) -> str:
    """Classifica uma entrada ABSA (produto/aspecto) para a agregacao.

    - positivo/negativo: conforme o sentimento ABSA;
    - neutro_com_evidencia: sentimento neutro COM evidencias atribuidas
      (marcador neutro, massa insuficiente ou pos/neg equilibrados);
    - sem_opiniao: neutro com qtd_evidencias == 0 (mencao sem opiniao
      explicita). NUNCA conta como negativo nem como neutro com evidencia;
    - indeterminado: sentimento indeterminado (ou nao reconhecido).
    """
    sentimento = entrada.get("sentimento")
    if sentimento == "positivo":
        return "positivo"
    if sentimento == "negativo":
        return "negativo"
    if sentimento == "neutro":
        qtd = entrada.get("qtd_evidencias")
        if qtd is None:
            qtd = len(entrada.get("evidencias") or [])
        return "neutro_com_evidencia" if qtd and int(qtd) > 0 else "sem_opiniao"
    return "indeterminado"


def _aspectos_declarados_por_produto() -> dict[str, list[str]]:
    try:
        sys.path.insert(0, str(RAIZ / "processamento"))
        import extracao_aspectos as absa  # noqa: PLC0415

        return {
            produto: [canon for canon, _r, _p in itens]
            for produto, itens in absa.ASPECTOS_POR_PRODUTO.items()
        }
    except Exception:  # pragma: no cover - observado na base continua valido
        return {}


_padroes_aspecto_cache: dict | None = None


def _padroes_aspecto():
    """Padroes regex do ABSA por produto/aspecto (validacao de trecho), se houver."""
    global _padroes_aspecto_cache
    if _padroes_aspecto_cache is not None:
        return _padroes_aspecto_cache
    _padroes_aspecto_cache = {}
    try:
        sys.path.insert(0, str(RAIZ / "processamento"))
        import extracao_aspectos as absa  # noqa: PLC0415

        _padroes_aspecto_cache = {
            produto: {canon: regex for canon, _r, regex in itens}
            for produto, itens in absa.ASPECTOS_COMPILADOS.items()
        }
    except Exception:  # pragma: no cover - validacao usa o fallback textual
        _padroes_aspecto_cache = {}
    return _padroes_aspecto_cache


def _norm_texto(texto: str) -> str:
    return " ".join(_sem_acento(texto or "").casefold().split())


def validar_evidencia(registro: dict, entrada: dict) -> list[str]:
    """Motivos pelos quais uma entrada ABSA NAO pode sustentar uma justificativa.

    Lista vazia = evidencia utilizavel. Criterios (nenhum reescreve o trecho):
    sentimento positivo/negativo; nao misto; trecho com >= 3 tokens, nao
    truncado ("..."), presente (normalizado) no comentario_limpo do registro;
    ao menos um termo de evidencia compativel com o sentimento, com peso de
    sinal consistente, presente no trecho; trecho menciona o aspecto
    (padrao ABSA do produto ou, na falta dele, o nome/rotulo do aspecto).
    Uma palavra isolada nao basta: trechos curtos sao rejeitados.
    """
    motivos: list[str] = []
    sentimento = entrada.get("sentimento")
    if sentimento not in {"positivo", "negativo"}:
        return ["sentimento_sem_polaridade"]
    if entrada.get("misto"):
        motivos.append("sentimento_misto_ambiguo")
    trecho = (entrada.get("trecho_evidencia") or "").strip()
    if not trecho:
        return motivos + ["trecho_ausente"]
    if trecho.endswith("..."):
        motivos.append("trecho_truncado")
    if len(trecho.split()) < 3:
        motivos.append("trecho_curto_sem_contexto")
    comentario = registro.get("comentario_limpo") or ""
    if not comentario.strip():
        motivos.append("comentario_ausente_na_base")
    else:
        trecho_limpo = trecho[:-3].strip() if trecho.endswith("...") else trecho
        if _norm_texto(trecho_limpo) not in _norm_texto(comentario):
            motivos.append("trecho_nao_verificavel_no_comentario")
    texto_norm = _norm_texto(trecho)
    evidencias = entrada.get("evidencias") or []
    if int(entrada.get("qtd_evidencias") or len(evidencias)) == 0 or not evidencias:
        motivos.append("sem_evidencias_na_entrada")
    sinal = 1.0 if sentimento == "positivo" else -1.0
    termos_ok = []
    for ev in evidencias:
        termo = _norm_texto(str(ev.get("termo") or ""))
        peso = ev.get("peso_aplicado")
        if not termo:
            continue
        if isinstance(peso, (int, float)) and peso * sinal <= 0:
            continue
        if termo in texto_norm:
            termos_ok.append(termo)
    if evidencias and not termos_ok:
        motivos.append("sem_termo_compativel_no_trecho")
    produto = registro.get("produto_ref") or ""
    canonico = entrada.get("aspecto_canonico") or ""
    regex = _padroes_aspecto().get(produto, {}).get(canonico)
    if regex is not None:
        if not regex.search(texto_norm):
            motivos.append("trecho_nao_menciona_o_aspecto")
    elif canonico and _norm_texto(canonico.replace("_", " ")) not in texto_norm \
            and _norm_texto(entrada.get("aspecto") or "") not in texto_norm:
        motivos.append("trecho_nao_menciona_o_aspecto")
    return motivos


def agregar_aspectos(registros: list[dict],
                     config: ConfigRecomendacao = CONFIG_PADRAO) -> dict[str, dict]:
    """Agrega por produto/aspecto. Cada entrada ABSA conta como 1 mencao."""
    declarados = _aspectos_declarados_por_produto()
    contagens: dict[str, dict[str, dict[str, int]]] = {}

    def novo_item() -> dict[str, int]:
        return {"n_pos": 0, "n_neg": 0, "n_neutro_com_evidencia": 0,
                "n_sem_opiniao": 0, "n_indeterminado": 0}

    produtos_vistos: set[str] = set()
    for registro in registros:
        produto = registro.get("produto_ref") or "sem_produto"
        produtos_vistos.add(produto)
        por_produto = contagens.setdefault(produto, {})
        for entrada in registro.get("analise_aspectos") or []:
            canonico = entrada.get("aspecto_canonico")
            if not canonico:
                continue
            item = por_produto.setdefault(canonico, novo_item())
            classe = _classe_mencao(entrada)
            chave = {"positivo": "n_pos", "negativo": "n_neg",
                     "neutro_com_evidencia": "n_neutro_com_evidencia",
                     "sem_opiniao": "n_sem_opiniao",
                     "indeterminado": "n_indeterminado"}[classe]
            item[chave] += 1

    resultado: dict[str, dict] = {}
    for produto in sorted(produtos_vistos | set(contagens)):
        nomes = set(declarados.get(produto, [])) | set(contagens.get(produto, {}))
        aspectos: dict[str, dict] = {}
        for canonico in sorted(nomes):
            c = contagens.get(produto, {}).get(canonico) or {
                "n_pos": 0, "n_neg": 0, "n_neutro_com_evidencia": 0,
                "n_sem_opiniao": 0, "n_indeterminado": 0}
            total_mencoes = sum(c.values())
            n_pol = c["n_pos"] + c["n_neg"]
            com_opiniao = n_pol + c["n_neutro_com_evidencia"]
            polaridades = calcular_polaridades(c["n_pos"], c["n_neg"], config)
            aspectos[canonico] = {
                **c,
                "total_mencoes": total_mencoes,
                "n_evidencias_polaridade": n_pol,
                **polaridades,
                # Fracao das mencoes do aspecto que carregam opiniao (pos, neg
                # ou neutro com evidencia); sem opiniao/indet. nao entram.
                # None (nao 0.0) quando nao ha mencao alguma: cobertura indefinida.
                "cobertura_aspecto": (round(com_opiniao / total_mencoes, 6)
                                      if total_mencoes else None),
                "nivel_evidencia": nivel_evidencia(n_pol, config),
                "confiabilidade_evidencia": round(
                    confiabilidade_evidencia(n_pol, config), 6),
            }
        resultado[produto] = aspectos
    return resultado


# ---------------------------------------------------------------------------
# Cosseno legitimo: reutilizacao efetiva do modulo legado (sem duplicar).
# ---------------------------------------------------------------------------
_modulo_legado = None


def carregar_modulo_legado():
    """Carrega ``multidimensional-ecom-ai/src/recommender.py`` por caminho."""
    global _modulo_legado
    if _modulo_legado is not None:
        return _modulo_legado
    if not CAMINHO_LEGADO.exists():
        raise RuntimeError(f"modulo legado de cosseno nao encontrado: {CAMINHO_LEGADO}")
    spec = importlib.util.spec_from_file_location("recommender_legado", CAMINHO_LEGADO)
    if spec is None or spec.loader is None:  # pragma: no cover - defensivo
        raise RuntimeError(f"falha ao carregar modulo legado: {CAMINHO_LEGADO}")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    _modulo_legado = modulo
    return modulo


def obter_funcao_cosseno_legado():
    return carregar_modulo_legado().calculate_recommendations


def similaridade_cosseno_legada(vetor_produto: list[float],
                                vetor_usuario: list[float]) -> float | None:
    """Cosseno via funcao legada; None se algum vetor tiver norma zero.

    Chama a funcao legada com uma unica linha (produto) para nao depender da
    ordenacao interna do DataFrame retornado pelo legado.
    """
    import numpy as np  # import tardio: dependencia ja usada pelo legado

    arr_produto = np.array(vetor_produto, dtype=float).reshape(1, -1)
    arr_usuario = np.array(vetor_usuario, dtype=float)
    if arr_produto.size == 0 or arr_produto.shape[1] != arr_usuario.size:
        return None
    if np.linalg.norm(arr_produto) == 0 or np.linalg.norm(arr_usuario) == 0:
        return None
    funcao = obter_funcao_cosseno_legado()
    resultado = funcao(arr_produto, arr_usuario)
    try:
        return round(float(resultado.iloc[0]["Score"]), 6)
    except Exception:  # pragma: no cover - defensivo sobre o retorno legado
        return float(resultado["Score"].iloc[0]) if hasattr(resultado, "__getitem__") else None


def _l2(vetor: list[float]) -> list[float] | None:
    norma = math.sqrt(sum(v * v for v in vetor))
    if norma == 0:
        return None
    return [v / norma for v in vetor]


def _evidencias_literais(registros_produto: list[dict], canonico: str,
                         sentimento: str, limite: int,
                         max_rejeitadas: int = 3) -> tuple[list[dict], list[dict], int]:
    """Seleciona evidencias VALIDADAS; rejeitadas sao sinalizadas, nao usadas.

    Candidatos validos sao ordenados por: mencao explicita, mais evidencias
    atribuidas, trecho mais longo, ordem original (deterministico).
    Devolve (validas[:limite], exemplos_rejeitados[:max], total_rejeitados).
    """
    candidatas = []
    rejeitadas: list[dict] = []
    for ordem, registro in enumerate(registros_produto):
        for entrada in registro.get("analise_aspectos") or []:
            if entrada.get("aspecto_canonico") != canonico:
                continue
            if entrada.get("sentimento") != sentimento:
                continue
            termos = [str(ev.get("termo")) for ev in (entrada.get("evidencias") or [])
                      if ev.get("termo")]
            item = {
                "id_registro": registro.get("id_registro"),
                "trecho": entrada.get("trecho_evidencia", ""),
                "sentimento": entrada.get("sentimento"),
                "termos_evidencia": termos,
            }
            motivos = validar_evidencia(registro, entrada)
            if motivos:
                rejeitadas.append({**item, "motivos_rejeicao": motivos,
                                   "utilizada_como_justificativa": False})
            else:
                candidatas.append((ordem, item, entrada))
    candidatas.sort(key=lambda par: (
        0 if par[2].get("tipo_mencao") == "explicita" else 1,
        -int(par[2].get("qtd_evidencias") or 0),
        -len(par[1]["trecho"]), par[0]))
    return ([item for _o, item, _e in candidatas[:limite]],
            rejeitadas[:max_rejeitadas], len(rejeitadas))


def recomendar(registros: list[dict], catalogo: dict[str, dict], perfil,
               config: ConfigRecomendacao = CONFIG_PADRAO,
               aspectos_declarados_por_produto: dict[str, list[str]] | None = None) -> dict:
    """Recomenda por categoria. `catalogo`: produto_ref -> {nome, categoria}.

    `aspectos_declarados_por_produto` define quais aspectos sao APLICAVEIS a
    cada produto (padrao: declarados do ABSA/Etapa 4). Aspecto nao aplicavel
    nao entra no denominador de cobertura nem penaliza o produto; aspecto
    aplicavel sem polaridade entra e reduz a cobertura aplicavel. Produto
    fora do mapa declarado tem aplicabilidade desconhecida (todos aplicaveis).
    """
    perfil_normalizado = validar_perfil(perfil, registros=registros)
    declarados_map = (aspectos_declarados_por_produto
                      if aspectos_declarados_por_produto is not None
                      else _aspectos_declarados_por_produto())
    agregados = agregar_aspectos(registros, config)
    por_produto_registros: dict[str, list[dict]] = {}
    for registro in registros:
        por_produto_registros.setdefault(
            registro.get("produto_ref") or "sem_produto", []).append(registro)

    produtos = sorted(set(agregados) | set(catalogo))
    fichas: dict[str, dict] = {}
    interinos: dict[str, dict] = {}
    for produto in produtos:
        info = catalogo.get(produto, {})
        categoria = info.get("categoria") or "desconhecida"
        aspectos = agregados.get(produto, {})
        regs = por_produto_registros.get(produto, [])

        detalhe_prioridades: dict[str, dict] = {}
        mascarados: list[str] = []
        nao_aplicaveis: list[str] = []
        aplicaveis_sem_polaridade: list[str] = []
        aplicaveis_com_polaridade: list[str] = []
        numerador = 0.0
        denominador = 0.0
        cobertura = 0.0              # sobre TODAS as prioridades (transparencia)
        cobertura_aplic_num = 0.0    # sobre as prioridades APLICAVEIS ao produto
        peso_aplicavel_total = 0.0
        pol_por_aspecto: dict[str, float] = {}
        ids_considerados: set[str] = set()
        niveis: dict[str, str] = {}
        declarados_produto = declarados_map.get(produto)
        for canonico in sorted(perfil_normalizado):
            peso = perfil_normalizado[canonico]
            aplicavel = (declarados_produto is None
                         or canonico in declarados_produto)
            agg = aspectos.get(canonico)
            if agg is None:
                agg = {**calcular_polaridades(0, 0, config), "n_pos": 0, "n_neg": 0,
                       "n_neutro_com_evidencia": 0, "n_sem_opiniao": 0,
                       "n_indeterminado": 0, "total_mencoes": 0,
                       "n_evidencias_polaridade": 0, "cobertura_aspecto": None,
                       "nivel_evidencia": nivel_evidencia(0, config),
                       "confiabilidade_evidencia": 0.0}
            niveis[canonico] = agg["nivel_evidencia"] if aplicavel else "nao_aplicavel"
            polaridade = agg["polaridade_ajustada"]
            if not aplicavel:
                situacao = "nao_aplicavel"
                nao_aplicaveis.append(canonico)
            elif polaridade is None:
                situacao = ("sem_mencoes" if agg["total_mencoes"] == 0
                            else "sem_polaridade")
                aplicaveis_sem_polaridade.append(canonico)
            else:
                situacao = "com_polaridade"
                aplicaveis_com_polaridade.append(canonico)
            detalhe_prioridades[canonico] = {
                "peso": round(peso, 6),
                "aplicavel": aplicavel,
                "situacao": situacao,
                "n_pos": agg["n_pos"], "n_neg": agg["n_neg"],
                "n_neutro_com_evidencia": agg["n_neutro_com_evidencia"],
                "n_sem_opiniao": agg["n_sem_opiniao"],
                "n_indeterminado": agg["n_indeterminado"],
                "polaridade_bruta": agg["polaridade_bruta"],
                "polaridade_ajustada": polaridade,
                "cobertura_aspecto": agg["cobertura_aspecto"],
                "nivel_evidencia": agg["nivel_evidencia"],
                "confiabilidade_evidencia": agg["confiabilidade_evidencia"],
            }
            if aplicavel:
                peso_aplicavel_total += peso
            if polaridade is None or not aplicavel:
                mascarados.append(canonico)
                continue
            cobertura += peso
            cobertura_aplic_num += peso
            pol_por_aspecto[canonico] = float(polaridade)
            confiab = agg["confiabilidade_evidencia"]
            numerador += peso * confiab * polaridade
            denominador += peso * confiab
            for registro in regs:
                for entrada in registro.get("analise_aspectos") or []:
                    if (entrada.get("aspecto_canonico") == canonico
                            and entrada.get("sentimento") in {"positivo", "negativo"}):
                        ids_considerados.add(registro.get("id_registro", ""))
        qtd_avaliacoes = len(ids_considerados - {""})
        cobertura_aplicaveis = (
            round(cobertura_aplic_num / peso_aplicavel_total, 6)
            if peso_aplicavel_total > 0 else None)
        perfil_incompativel = peso_aplicavel_total == 0

        score = round(numerador / denominador, 6) if denominador > 0 else None
        if score is not None:
            score = max(-1.0, min(1.0, score))

        n_evid_prioridades = sum(
            d["n_pos"] + d["n_neg"] for d in detalhe_prioridades.values()
            if d["aplicavel"])
        # Elegivel exige tambem evidencia minima (nivel nao insuficiente):
        # cobertura cheia sustentada por 1-2 mencoes nao basta para ranking.
        evidencia_minima = n_evid_prioridades > config.evidencia_insuficiente_max
        suficiente = (not perfil_incompativel and cobertura_aplicaveis is not None
                      and cobertura_aplicaveis >= config.limiar_cobertura_prioridades
                      and evidencia_minima)
        nivel_geral = nivel_evidencia(n_evid_prioridades, config)
        # Cosseno calculado depois, por categoria, sobre dimensoes comuns.
        cosseno = None
        cosseno_info = {"dimensao": 0, "aspectos": [], "motivo": None}
        interinos[produto] = {
            "pol_por_aspecto": pol_por_aspecto,
            "cobertura_aplicaveis": cobertura_aplicaveis,
            "perfil_incompativel": perfil_incompativel,
        }

        favoraveis, desfavoraveis = [], []
        for canonico in sorted(perfil_normalizado):
            d = detalhe_prioridades[canonico]
            if (not d["aplicavel"] or d["polaridade_ajustada"] is None
                    or d["polaridade_ajustada"] == 0):
                continue
            sentimento = "positivo" if d["polaridade_ajustada"] > 0 else "negativo"
            ev_validas, ev_rejeitadas, qtd_rejeitadas = _evidencias_literais(
                regs, canonico, sentimento, config.max_evidencias_por_aspecto)
            item = {
                "aspecto": canonico,
                "polaridade_ajustada": d["polaridade_ajustada"],
                "n_pos": d["n_pos"], "n_neg": d["n_neg"],
                "nivel_evidencia": d["nivel_evidencia"],
                # Somente evidencias VALIDADAS (>1 palavra, verificaveis e
                # compativeis) sustentam a justificativa; rejeitadas ficam
                # sinalizadas com o motivo e nunca sao usadas como prova.
                "evidencias": ev_validas,
                "evidencia_validada": len(ev_validas) > 0,
                "evidencias_rejeitadas": ev_rejeitadas,
                "qtd_evidencias_rejeitadas": qtd_rejeitadas,
            }
            (favoraveis if sentimento == "positivo" else desfavoraveis).append(item)

        if perfil_incompativel:
            justificativa = (
                "Nenhuma prioridade do perfil e aplicavel a este produto "
                f"({', '.join(nao_aplicaveis)}): perfil incompativel com a "
                "categoria; o produto nao e penalizado nem recomendado."
            )
        elif score is None or not suficiente:
            justificativa = (
                f"Cobertura das prioridades APLICAVEIS "
                f"{(cobertura_aplicaveis or 0.0):.2f} abaixo do limiar "
                f"{config.limiar_cobertura_prioridades:.2f} (ou sem polaridade): "
                "dados insuficientes para recomendar este produto neste perfil. "
                f"Aspectos nao aplicaveis (excluidos, sem penalidade): "
                f"{', '.join(nao_aplicaveis) or 'nenhum'}; aplicaveis sem "
                f"polaridade: {', '.join(aplicaveis_sem_polaridade) or 'nenhum'}."
            )
        else:
            fav = ", ".join(f["aspecto"] for f in favoraveis) or "nenhum aspecto prioritario positivo"
            desf = (", ".join(f["aspecto"] for f in desfavoraveis)
                    or "nenhum aspecto prioritario negativo")
            justificativa = (
                f"Score {score:.3f} (pontuacao relativa do metodo: media "
                f"ponderada das polaridades ajustadas das prioridades "
                f"aplicaveis, k={config.k_encolhimento:g}; NAO e probabilidade "
                f"de satisfacao) com cobertura aplicavel "
                f"{cobertura_aplicaveis:.2f}; aspectos favoraveis: {fav}; "
                f"desfavoraveis: {desf}; nivel de evidencia das prioridades: "
                f"{nivel_geral} ({n_evid_prioridades} mencoes com polaridade)."
            )

        fichas[produto] = {
            "produto_ref": produto,
            "nome": info.get("nome_logico") or info.get("nome") or produto,
            "categoria": categoria,
            "score_principal": score,
            # Cobertura sobre o perfil inteiro (transparencia) e cobertura
            # renormalizada sobre os aspectos APLICAVEIS (elegibilidade).
            "cobertura_prioridades": round(cobertura, 6),
            "cobertura_prioridades_aplicaveis": cobertura_aplicaveis,
            "peso_total_aplicavel": round(peso_aplicavel_total, 6),
            "aspectos_nao_aplicaveis": nao_aplicaveis,
            "aspectos_aplicaveis_sem_polaridade": aplicaveis_sem_polaridade,
            "aspectos_aplicaveis_com_polaridade": aplicaveis_com_polaridade,
            "similaridade_cosseno": cosseno,
            "cosseno_detalhe": cosseno_info,
            "nivel_evidencia": nivel_geral,
            "niveis_evidencia_por_aspecto": niveis,
            "qtd_avaliacoes_consideradas": qtd_avaliacoes,
            "qtd_evidencias_prioridades": n_evid_prioridades,
            "total_registros": len(regs),
            "registros_com_aspectos": sum(
                1 for r in regs if r.get("analise_aspectos")),
            "status": ("perfil_incompativel" if perfil_incompativel else
                       "elegivel" if suficiente and score is not None
                       else "dados_insuficientes"),
            "aspectos_mascarados": mascarados,
            "detalhe_prioridades": detalhe_prioridades,
            "aspectos_favoraveis": favoraveis,
            "aspectos_desfavoraveis": desfavoraveis,
            "justificativa": justificativa,
            "rank_na_categoria": None,
        }

    # --- Cosseno por categoria, sobre DIMENSOES COMUNS a todos os produtos.
    # Antes, cada produto tinha sua mascara: com 1 aspecto restante o cosseno
    # degenera para exatamente 1.0 (JBL/Acer) e, entre smartphones, vetores
    # todos positivos e quase proporcionais ao perfil dao ~0.99 para ambos
    # (o cosseno ignora magnitude). Agora: dimensao = aspectos aplicaveis com
    # polaridade em TODOS os produtos da categoria; < 2 dimensoes -> None
    # (comparacao indefinida), nunca 1.0 artificial. Continua apenas como
    # metrica complementar/desempate do score ABSA.
    por_cat_interino: dict[str, list[str]] = {}
    for produto in sorted(fichas):
        por_cat_interino.setdefault(fichas[produto]["categoria"], []).append(produto)
    for categoria, membros_ref in por_cat_interino.items():
        conjuntos = [set(interinos[p]["pol_por_aspecto"]) for p in membros_ref
                     if interinos[p]["pol_por_aspecto"]]
        comum = sorted(set.intersection(*conjuntos)) if conjuntos else []
        for produto in membros_ref:
            ficha = fichas[produto]
            if len(comum) < 2:
                ficha["similaridade_cosseno"] = None
                ficha["cosseno_detalhe"] = {
                    "dimensao": len(comum), "aspectos": comum,
                    "motivo": ("dimensao_comum_insuficiente_menor_que_2"
                               if comum else "sem_aspectos_comuns_com_polaridade"),
                }
                continue
            pol = interinos[produto]["pol_por_aspecto"]
            vp = _l2([pol[a] for a in comum])
            vu = _l2([float(perfil_normalizado[a]) for a in comum])
            valor = (similaridade_cosseno_legada(vp, vu)
                     if vp is not None and vu is not None else None)
            ficha["similaridade_cosseno"] = valor
            ficha["cosseno_detalhe"] = {
                "dimensao": len(comum), "aspectos": comum,
                "motivo": None if valor is not None else "vetor_produto_de_norma_zero",
                "nota": ("Cosseno mede apenas a direcao (proporcao entre "
                         "aspectos), nao a magnitude das polaridades; "
                         "valores ~1 em vetores todos positivos sao esperados "
                         "e nao significam produtos equivalentes."),
            }

    por_categoria: dict[str, dict] = {}
    for produto in sorted(fichas):
        por_categoria.setdefault(fichas[produto]["categoria"], {"produtos": []})
    for categoria in sorted(por_categoria):
        membros = [fichas[p] for p in sorted(fichas)
                   if fichas[p]["categoria"] == categoria]
        unico = len(membros) == 1
        elegiveis = [f for f in membros if f["status"] == "elegivel"]

        def chave_rank(f: dict):
            return (-(f["score_principal"] or 0.0),
                    -(f["similaridade_cosseno"]
                      if f["similaridade_cosseno"] is not None else -math.inf),
                    -f["qtd_evidencias_prioridades"], f["produto_ref"])

        elegiveis.sort(key=chave_rank)
        ranking: list[str] = []
        recomendacao = None
        if not unico:
            ranking = [f["produto_ref"] for f in elegiveis]
            for posicao, ficha in enumerate(elegiveis, start=1):
                ficha["rank_na_categoria"] = posicao
            recomendacao = ranking[0] if ranking else None
        por_categoria[categoria] = {
            "produto_unico": unico,
            "ranking": ranking,
            "recomendacao": recomendacao,
            "produtos_insuficientes": sorted(
                f["produto_ref"] for f in membros
                if f["status"] == "dados_insuficientes"),
            "produtos_perfil_incompativel": sorted(
                f["produto_ref"] for f in membros
                if f["status"] == "perfil_incompativel"),
            "produtos": membros,
            "observacao": (
                "Categoria com um unico produto: ficha de analise, sem ranking."
                if unico else
                "Ranking somente entre elegiveis (cobertura aplicavel >= limiar "
                "e score nao nulo); insuficientes nao sao os piores produtos e "
                "perfis incompativeis nao sao penalizados."),
        }

    return {
        "schema_version": SCHEMA_VERSION,
        "etapa": "5_recomendacao",
        "metodo": METODO,
        "perfil_normalizado": perfil_normalizado,
        "parametros": {
            "k_encolhimento": config.k_encolhimento,
            "limiar_cobertura_prioridades": config.limiar_cobertura_prioridades,
            "niveis_evidencia": {
                "insuficiente": [0, config.evidencia_insuficiente_max],
                "baixo": [config.evidencia_insuficiente_max + 1,
                          config.evidencia_baixo_max],
                "medio": [config.evidencia_baixo_max + 1,
                          config.evidencia_medio_max],
                "alto": [config.evidencia_medio_max + 1, None],
            },
            "max_evidencias_por_aspecto": config.max_evidencias_por_aspecto,
            "confiabilidade": "n_pos+n_neg / (n_pos+n_neg+k)",
            "formula_score": ("media ponderada (peso_perfil x confiabilidade) "
                              "das polaridades ajustadas, aspectos com "
                              "polaridade; denominador renormalizado"),
            "formula_polaridade_ajustada": "(n_pos-n_neg)/(n_pos+n_neg+k)",
            "fonte_cosseno": str(CAMINHO_LEGADO.relative_to(RAIZ)),
            "nota_cosseno": (
                "Similaridade sobre as dimensoes comuns (aspectos aplicaveis "
                "com polaridade em todos os produtos da categoria); dimensao "
                "< 2 => null (um unico aspecto degeneraria para 1.0). O "
                "cosseno ignora magnitude: vetores de polaridade todos "
                "positivos e quase proporcionais ao perfil dao ~1.0 mesmo "
                "com scores ABSA bem diferentes. Uso: complementar/desempate."
            ),
            "interpretacao_score": (
                "O score e uma pontuacao RELATIVA do metodo em [-1, 1], para "
                "comparar produtos da mesma categoria sob o mesmo perfil; "
                "NAO e probabilidade de satisfacao nem percentual de "
                "clientes satisfeitos."
            ),
            "criterios_elegibilidade": {
                "elegivel": ("ao menos uma prioridade aplicavel, cobertura "
                             "sobre as prioridades APLICAVEIS >= limiar, "
                             "score nao nulo e evidencia minima (n_pos+n_neg "
                             "das prioridades aplicaveis acima do nivel "
                             "insuficiente)"),
                "dados_insuficientes": ("ha prioridade aplicavel, mas a "
                                        "cobertura aplicavel < limiar ou nao "
                                        "ha polaridade (ausencia de evidencia "
                                        "nunca conta como negativa)"),
                "perfil_incompativel": ("nenhuma prioridade e aplicavel ao "
                                        "produto/categoria (aspectos nao "
                                        "declarados para o produto no ABSA); "
                                        "sem penalidade e sem ranking"),
                "aspecto_nao_aplicavel": ("fora dos aspectos declarados do "
                                          "produto; excluido de cobertura, "
                                          "score e cosseno"),
                "aspecto_aplicavel_sem_polaridade": ("declarado, mas sem "
                                                     "mencoes positivo/negativo "
                                                     "suficientes; reduz a "
                                                     "cobertura aplicavel"),
            },
            "validacao_evidencias": (
                "Justificativa usa apenas evidencias validadas: trecho >= 3 "
                "tokens, nao truncado, verificavel no comentario, termo "
                "compativel presente no trecho e trecho que menciona o "
                "aspecto. Rejeitadas sao listadas com motivo e nao usadas."
            ),
        },
        "por_categoria": por_categoria,
        "agregacao_por_produto": agregados,
        "limitacoes": [
            "Score depende do perfil declarado; sem perfil nao ha recomendacao.",
            "O score e uma pontuacao relativa do metodo em [-1, 1], nao uma probabilidade de satisfacao.",
            "Cosseno e complementar/desempate; NAO substitui o score principal e nao mede magnitude (vetores positivos proporcionais dao ~1.0).",
            "Cosseno exige >= 2 dimensoes comuns na categoria; abaixo disso e null, nao 1.0.",
            "Polaridade de aspecto com poucas mencoes e encolhida (k=5) e tem nivel de evidencia baixo/insuficiente.",
            "Mencoes sem opiniao ou indeterminadas nao contam como negativas nem como neutras com evidencia; ausencia de evidencia resulta em polaridade null, nunca negativa.",
            "Citacoes sao trechos do ABSA (Etapa 4); nao foram reescritas. Apenas evidencias validadas sustentam justificativas; as demais sao sinalizadas com o motivo da rejeicao.",
            "Aspectos nao aplicaveis a um produto (nao declarados no ABSA) sao excluidos sem penalidade; aspectos aplicaveis sem polaridade reduzem a cobertura aplicavel.",
            "Smartphones sao a unica categoria com mais de um produto na base atual.",
        ],
    }


def carregar_catalogo(caminho: Path = CATALOGO) -> dict[str, dict]:
    dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    return {
        item["produto_ref"]: {
            "nome_logico": item.get("nome_logico", item["produto_ref"]),
            "categoria": item.get("categoria", "desconhecida"),
        }
        for item in dados.get("produtos", [])
    }


def carregar_registros(caminho: Path = BASE_ABSA) -> list[dict]:
    dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    return dados.get("registros", dados) if isinstance(dados, dict) else dados


def _hash_arquivo(caminho: Path) -> str:
    return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()


def montar_relatorio(resultado: dict, hash_base_absa: str | None = None) -> dict:
    relatorio = dict(resultado)
    relatorio["gerado_em"] = datetime.now().astimezone().isoformat(timespec="seconds")
    relatorio["versao_modulo"] = VERSAO_MODULO
    relatorio["base_origem"] = "dados/dados_tratados/base_absa.json"
    if hash_base_absa is None and BASE_ABSA.exists():
        hash_base_absa = _hash_arquivo(BASE_ABSA)
    relatorio["hash_base_origem"] = hash_base_absa
    return relatorio


def _resumo(resultado: dict) -> str:
    linhas = [f"Perfil (normalizado): {resultado['perfil_normalizado']}"]
    for categoria in sorted(resultado["por_categoria"]):
        grupo = resultado["por_categoria"][categoria]
        linhas.append(f"\n[{categoria}]")
        if grupo["produto_unico"]:
            linhas.append("  produto unico na categoria: apenas ficha, sem ranking.")
        elif grupo["recomendacao"]:
            linhas.append(f"  recomendado: {grupo['recomendacao']}")
            linhas.append(f"  ranking elegivel: {' > '.join(grupo['ranking'])}")
        else:
            linhas.append("  nenhum produto elegivel neste perfil.")
        if grupo["produtos_insuficientes"]:
            linhas.append(f"  dados insuficientes: {', '.join(grupo['produtos_insuficientes'])}")
        if grupo.get("produtos_perfil_incompativel"):
            linhas.append(f"  perfil incompativel: {', '.join(grupo['produtos_perfil_incompativel'])}")
        for ficha in grupo["produtos"]:
            linhas.append(
                f"  - {ficha['produto_ref']}: score={ficha['score_principal']} "
                f"cosseno={ficha['similaridade_cosseno']} "
                f"cobertura_aplicavel={ficha['cobertura_prioridades_aplicaveis']} "
                f"evidencia={ficha['nivel_evidencia']} status={ficha['status']}"
            )
    return "\n".join(linhas)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Etapa 5 - recomendacao inteligente (ABSA)")
    parser.add_argument("--perfil", required=True,
                        help="prioridades do consumidor, ex.: camera=0.6,bateria=0.4")
    parser.add_argument("--json", action="store_true",
                        help="imprime o resultado completo em JSON")
    parser.add_argument("--relatorio", default=str(RELATORIO_SAIDA),
                        help="caminho do relatorio (padrao: etapa 5)")
    parser.add_argument("--sem-relatorio", action="store_true",
                        help="nao grava o relatorio")
    args = parser.parse_args(argv)

    try:
        registros = carregar_registros()
        catalogo = carregar_catalogo()
        resultado = recomendar(registros, catalogo, args.perfil)
    except (ValueError, RuntimeError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2

    if not args.sem_relatorio:
        relatorio = montar_relatorio(resultado)
        destino = Path(args.relatorio)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(
            json.dumps(relatorio, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")

    if args.json:
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
    else:
        print(_resumo(resultado))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
