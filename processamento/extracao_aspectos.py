# -*- coding: utf-8 -*-
"""
Etapa 4 do LIAA - Analise de Sentimentos Baseada em Aspectos (ABSA).

O modulo identifica aspectos do produto citados nas avaliacoes, extrai o
trecho exato que sustenta cada mencao e classifica o sentimento associado a
cada aspecto, reutilizando o lexico e os modificadores da Etapa 3
(``processamento/analise_sentimentos.py``).

Principios:

* o sentimento geral da avaliacao NAO e copiado para todos os aspectos;
* a polaridade de cada aspecto vem apenas das evidencias atribuidas a ele;
* mencao sem opiniao explicita fica neutra (ou indeterminada quando a propria
  Etapa 3 ja era indeterminada);
* opinioes sobre entrega, vendedor, atendimento, embalagem e pagamento nao
  sao atribuidas a aspectos do produto;
* cada registro anterior e preservado; apenas ``analise_aspectos`` e criado.

Uso:
    python -X utf8 processamento/extracao_aspectos.py
    python -X utf8 processamento/extracao_aspectos.py --verificar
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "processamento"))

import analise_sentimentos as s3  # noqa: E402

DIR_DADOS = RAIZ / "dados"
DIR_TRATADOS = DIR_DADOS / "dados_tratados"
ENTRADA = DIR_TRATADOS / "base_sentimentos.json"
SAIDA = DIR_TRATADOS / "base_absa.json"
RELATORIO = DIR_TRATADOS / "relatorio_absa.json"

REGISTROS_ESPERADOS = 1071
METODO = "absa_lexical_ptbr_v1"
METODO_BASE = s3.METODO
VERSAO_MODULO = "1.0.0"
SCHEMA_VERSION = "1.0"

# Saidas que este modulo nunca pode sobrescrever.
PROTEGIDOS = {
    "base_bruta_unificada.json",
    "base_avaliacoes.json",
    "base_sentimentos.json",
    "relatorio_qualidade.json",
    "relatorio_integracao.json",
    "relatorio_sentimentos.json",
    "produtos.json",
    "manifesto_originais.json",
}

# ---------------------------------------------------------------------------
# Parametros do ABSA
# ---------------------------------------------------------------------------
MAX_DISTANCIA_ATRIBUICAO = 10   # tokens entre evidencia e mencao na oracao vizinha
MAX_TRECHO_EVIDENCIA = 240      # caracteres do trecho exibido
JANELA_CONTEXTO = 3             # tokens antes/depois para mencao sem opiniao
FATOR_EVIDENCIA_VIZINHA = 0.85  # evidencia em oracao vizinha vale um pouco menos
MIN_EVIDENCIA_ASPECTO = s3.MIN_EVIDENCIA
LIMIAR_ASPECTO = s3.LIMIAR_POLARIDADE
ENCOLHIMENTO_ASPECTO = s3.ENCOLHIMENTO

# Sinais de que a evidencia fala de transacao/entrega, nao do produto.
RE_EVIDENCIA_SERVICO = re.compile(
    r"\b(?:entrega|entregue|prazo|transportadora|correio|sedex|loggi|"
    r"rastreio|rastreamento|frete|chegou|chegar|recebi|recebido|"
    r"embalagem|embalado|acondicionado|lacrado|violado|avariado|"
    r"vendedor|loja|atendimento|marketplace|amazon|mercado\s+livre|"
    r"pedido|pagamento|paguei|compra|comprei|comprar|devolucao|"
    r"devolvido|estorno|garantia|nota\s+fiscal|"
    r"atras\w*|demor\w*|extravio\w*|nao\s+chegou)\b"
)

# Sujeito generico: opiniao sobre o produto como um todo, sem aspecto.
RE_SUJEITO_GENERICO = re.compile(
    r"\b(?:produto|aparelho|celular|smartphone|notebook|fone|fones|"
    r"marca|modelo)\b"
)

# Marcadores anaforicos: os fortes retomam um aspecto proximo; "tambem" e
# fraco demais para autorizar atribuicao automatica.
RE_ANAFORA_FORTE = re.compile(
    r"\b(?:dele|dela|nele|nela|nesse|nessa|nisso|esse|essa|este|esta|"
    r"aquele|aquela|mesmo|mesma|ele|ela)\b"
)
RE_ANAFORA_FRACA = re.compile(r"\b(?:tambem|tb|tbm)\b")

# Predicados frequentes de aspecto que o lexico geral da Etapa 3 nao cobre
# (ou cobre com expressao mais curta). Aplicados antes do lexico geral.
EVIDENCIAS_COMPLEMENTARES: list[tuple[re.Pattern, float, str, int]] = [
    (re.compile(r"\bbateria\s+dura\s+(?:pouco|menos)\b"), 1.4, "negativo", 3),
    (re.compile(r"\b(?:dura|durou|durando)\s+(?:pouco|menos)\b"), 1.0,
     "negativo", 2),
    (re.compile(r"\b(?:nao|nunca)\s+dura\s+(?:muito|bastante|o\s+dia|"
                r"o\s+dia\s+todo)\b"), 1.2, "negativo", 3),
    (re.compile(r"\b(?:responde|respondeu|resposta)\s+(?:bem|rapido|rapida)\b"),
     0.9, "positivo", 2),
    (re.compile(r"\bbem\s+responsivo\b|\bresponsivo\b"), 0.8, "positivo", 1),
    (re.compile(r"\bcarrega\s+(?:rapido|rapida|super\s+rapido)\b"), 0.8,
     "positivo", 2),
    (re.compile(r"\bdur(?:a|ar|ou)\s+(?:ate\s+)?(?:o\s+)?(?:final\s+do\s+)?"
                r"dia(?: todo)?\b"), 0.9, "positivo", 3),
    (re.compile(r"\bincontestavel\b"), 1.0, "positivo", 1),
    (re.compile(r"\bpronunciad[oa]s?\b|\bdefinid[oa]s?\b"), 0.8,
     "positivo", 1),
    (re.compile(r"\bclar[oa]s?\b|\bnitidez\b"), 0.7, "positivo", 1),
    (re.compile(r"\bequilibrad[oa]s?\b"), 0.6, "positivo", 1),
    (re.compile(r"\bvolume\s+(?:alto|bom|otimo|excelente)\b"), 0.9,
     "positivo", 2),
    (re.compile(r"\bvaleu?\s+(?:muito\s+)?a\s+pena\b"), 1.3, "positivo", 4),
]
IDS_COMPLEMENTARES = {id(regex) for regex, _, _, _ in EVIDENCIAS_COMPLEMENTARES}
LEXICO_ASPECTO = EVIDENCIAS_COMPLEMENTARES + s3.LEXICO_COMPILADO

# Ausencia de um recurso do produto ("nao tem ANC", "sem bluetooth") e
# reclamacao do aspecto correspondente. So vale para atributos, nunca para
# acessorios ("sem cabo") nem quando o objeto e um defeito ("sem problemas").
RE_ALVO_AUSENCIA = re.compile(
    r"cancelamento\s+de\s+ruido|\banc\b|\bbluetooth\b|\bwi[\s-]?fi\b|"
    r"\b5g\b|\b4g\b|\bnfc\b|\bgps\b|\bchip\b|\bsinal\b|\bconexao\b|"
    r"\busb\b|\bhdmi\b|\bentrada\b|\bp2\b|\bjack\b|\btouchpad\b|"
    r"\bteclado\b|\bcamera\b|\bflash\b|\bzoom\b|\bestabilizacao\b|"
    r"\bsom\b|\baudio\b|\bmicrofone\b|\btela\b"
)
RE_OBJETO_DEFEITO = re.compile(
    r"\b(?:problemas?|defeitos?|falhas?|erros?|atrasos?|ruim|pessim\w*)\b"
)
MARCADORES_AUSENCIA_ASPECTO = {
    "nao", "nunca", "nem", "sem", "falta", "faltou", "faltando",
    "ausencia", "carece",
}

MARCADORES_SEGMENTO = {",", ";", ":", ".", "!", "?", "\n"}

# ---------------------------------------------------------------------------
# Aspectos por produto
# ---------------------------------------------------------------------------
# Cada item: (canonico, rotulo legivel, padrao regex sobre texto sem acento).
# Os padroes descrevem o ASPECTO; termos de opiniao ficam no lexico da Etapa 3.
ASPECTOS_POR_PRODUTO: dict[str, list[tuple[str, str, str]]] = {
    "iphone17-256": [
        ("camera", "câmera", r"\bcamera(?:s)?\b|\blente(?:s)?\b|\bfoto(?:s)?\b|"
         r"\bfotografia(?:s)?\b|\bimagem(?:ns)?\b|\bretrato(?:s)?\b|"
         r"\bvideo(?:s)?\b|\bfilmagem(?:ns)?\b|\bzoom\b|\bselfie(?:s)?\b"),
        ("bateria", "bateria", r"\bbateria(?:s)?\b|\bautonomia\b|\bcarga\b|"
         r"\bcarregamento\b|\bcarrega(?:r|ndo)?\b|\bdescarrega(?:r|ndo)?\b|"
         r"\bduracao\b|\bdura(?:m|r|ram|va|vam)?\b|\bmah\b|"
         r"\btempo\s+de\s+uso\b"),
        ("desempenho", "desempenho", r"\bdesempenho\b|\bperformance\b|"
         r"\bvelocidade\b|\bfluidez\b|\bfluido\b|\btrava(?:ndo|mento(?:s)?|r|ou)?\b|"
         r"\blentidao\b|\bprocessamento\b|\bcpu\b|\bgpu\b|\bjogos?\b|"
         r"\broda(?:ndo)?\b|\bdesempenha\b"),
        ("tela", "tela", r"\btela(?:s)?\b|\bdisplay\b|\bbrilho\b|\bresolucao\b|"
         r"\boled\b|\bamoled\b|\bhz\b|\bpolegadas?\b"),
        ("design", "design", r"\bdesign\b|\bvisual\b|\bestetica\b|\baparencia\b|"
         r"\bbonit[oa]s?\b|\blind[oa]s?\b|\bfei[oa]s?\b|\belegante(?:s)?\b|"
         r"\bcharmoso(?:s)?\b|\bcharmosa(?:s)?\b|"
         r"\bcor(?:es)?\b|\bformato\b|\bespessura\b"),
        ("preco", "preço", r"\bpreco(?:s)?\b|\bcusto\b|\bcusta\b|\bcustou\b|"
         r"\bbarato(?:s|a|as)?\b|\bcaro(?:s|a|as)?\b|\bvalor(?:es)?\b|"
         r"\bdesconto(?:s)?\b|\bpromocao\b|\bpaguei\b"),
        ("armazenamento", "armazenamento", r"\barmazenamento\b|\bmemoria\b|"
         r"\bespaco\b|\b(?:64|128|256|512|1024)\s*gb\b|\b1\s*tb\b"),
        ("sistema", "sistema operacional", r"\bsistema\b|\bandroid\b|\bios\b|"
         r"\bsoftware\b|\batualizacao(?:oes)?\b|\binterface\b|\bone\s+ui\b|"
         r"\baplicativo(?:s)?\b"),
        ("audio", "áudio", r"\baudio\b|\bsom\b|\balto[s]?[\s-]?falante(?:s)?\b|"
         r"\bfalante(?:s)?\b|\bvolume\b|\bgrave(?:s)?\b|\bagudo(?:s)?\b|"
         r"\bcaixa\s+de\s+som\b|\bequalizacao\b"),
        ("conectividade", "conectividade", r"\bbluetooth\b|\bwi[\s-]?fi\b|"
         r"\bconexao\b|\bconecta(?:r|ndo|do|da)?\b|\b5g\b|\b4g\b|\bsinal\b|"
         r"\bchip\b|\boperadora\b|\busb\b|\binternet\b|\bnfc\b|\bpair(?:ear|ing)?\b"),
        ("aquecimento", "aquecimento", r"\baquec\w*\b|\besquenta(?:ndo|r|ou|ram)?\b|"
         r"\bquente(?:s)?\b|\bsuperaquec\w*\b|\btemperatura\b"),
        ("construcao", "construção", r"\bconstrucao\b|\bcontrucao\b|\bmaterial(?:is)?\b|"
         r"\bplastico\b|\bvidro\b|\bmetal\b|\bacabamento\b|\bcarcaca\b|"
         r"\bmontagem\b|\bresistencia\b"),
    ],
    "galaxy-s25-256": [
        ("camera", "câmera", r"\bcamera(?:s)?\b|\blente(?:s)?\b|\bfoto(?:s)?\b|"
         r"\bfotografia(?:s)?\b|\bimagem(?:ns)?\b|\bretrato(?:s)?\b|"
         r"\bvideo(?:s)?\b|\bfilmagem(?:ns)?\b|\bzoom\b|\bselfie(?:s)?\b"),
        ("bateria", "bateria", r"\bbateria(?:s)?\b|\bautonomia\b|\bcarga\b|"
         r"\bcarregamento\b|\bcarrega(?:r|ndo)?\b|\bdescarrega(?:r|ndo)?\b|"
         r"\bduracao\b|\bdura(?:m|r|ram|va|vam)?\b|\bmah\b|"
         r"\btempo\s+de\s+uso\b"),
        ("desempenho", "desempenho", r"\bdesempenho\b|\bperformance\b|"
         r"\bvelocidade\b|\bfluidez\b|\bfluido\b|\btrava(?:ndo|mento(?:s)?|r|ou)?\b|"
         r"\blentidao\b|\bprocessamento\b|\bcpu\b|\bgpu\b|\bjogos?\b|"
         r"\broda(?:ndo)?\b|\bdesempenha\b"),
        ("tela", "tela", r"\btela(?:s)?\b|\bdisplay\b|\bbrilho\b|\bresolucao\b|"
         r"\boled\b|\bamoled\b|\bhz\b|\bpolegadas?\b"),
        ("design", "design", r"\bdesign\b|\bvisual\b|\bestetica\b|\baparencia\b|"
         r"\bbonit[oa]s?\b|\blind[oa]s?\b|\bfei[oa]s?\b|\belegante(?:s)?\b|"
         r"\bcharmoso(?:s)?\b|\bcharmosa(?:s)?\b|"
         r"\bcor(?:es)?\b|\bformato\b|\bespessura\b"),
        ("preco", "preço", r"\bpreco(?:s)?\b|\bcusto\b|\bcusta\b|\bcustou\b|"
         r"\bbarato(?:s|a|as)?\b|\bcaro(?:s|a|as)?\b|\bvalor(?:es)?\b|"
         r"\bdesconto(?:s)?\b|\bpromocao\b|\bpaguei\b"),
        ("armazenamento", "armazenamento", r"\barmazenamento\b|\bmemoria\b|"
         r"\bespaco\b|\b(?:64|128|256|512|1024)\s*gb\b|\b1\s*tb\b"),
        ("sistema", "sistema operacional", r"\bsistema\b|\bandroid\b|\bios\b|"
         r"\bsoftware\b|\batualizacao(?:oes)?\b|\binterface\b|\bone\s+ui\b|"
         r"\baplicativo(?:s)?\b"),
        ("audio", "áudio", r"\baudio\b|\bsom\b|\balto[s]?[\s-]?falante(?:s)?\b|"
         r"\bfalante(?:s)?\b|\bvolume\b|\bgrave(?:s)?\b|\bagudo(?:s)?\b|"
         r"\bcaixa\s+de\s+som\b|\bequalizacao\b"),
        ("conectividade", "conectividade", r"\bbluetooth\b|\bwi[\s-]?fi\b|"
         r"\bconexao\b|\bconecta(?:r|ndo|do|da)?\b|\b5g\b|\b4g\b|\bsinal\b|"
         r"\bchip\b|\boperadora\b|\busb\b|\binternet\b|\bnfc\b|\bpair(?:ear|ing)?\b"),
        ("aquecimento", "aquecimento", r"\baquec\w*\b|\besquenta(?:ndo|r|ou|ram)?\b|"
         r"\bquente(?:s)?\b|\bsuperaquec\w*\b|\btemperatura\b"),
        ("construcao", "construção", r"\bconstrucao\b|\bcontrucao\b|\bmaterial(?:is)?\b|"
         r"\bplastico\b|\bvidro\b|\bmetal\b|\bacabamento\b|\bcarcaca\b|"
         r"\bmontagem\b|\bresistencia\b"),
    ],
    "jbl-tune-730bt": [
        ("qualidade_som", "qualidade do som", r"\bsom\b|\baudio\b|"
         r"\bqualidade\s+sonora\b|\bgrave(?:s)?\b|\bagudo(?:s)?\b|\bmedios\b|"
         r"\bvolume\b|\bequaliza(?:dor|cao|r)?\b|\bdistorcao\b|\bchiado\b|"
         r"\bcortando\b|\bestalando\b|\bsonoridade\b"),
        ("bateria", "bateria", r"\bbateria(?:s)?\b|\bautonomia\b|\bcarga\b|"
         r"\bcarregamento\b|\bcarrega(?:r|ndo)?\b|\bdescarrega(?:r|ndo)?\b|"
         r"\bduracao\b|\bdura(?:m|r|ram|va|vam)?\b|\bmah\b|"
         r"\btempo\s+de\s+uso\b"),
        ("conforto", "conforto", r"\bconforto\b|\bconfortavel(?:is|zinho|zinha)?\b|"
         r"\bdesconfortavel(?:is)?\b|\baperta(?:ndo|r|ou)?\b|"
         r"\bmachuca(?:ndo|r|ou)?\b|\bencaixe\b|\balmofada(?:s)?\b|"
         r"\bespuma(?:s)?\b|\borelha(?:s)?\b|\bcabeca\b|\bouvido(?:s)?\b|"
         r"\bfolgado\b"),
        ("conectividade", "conectividade", r"\bbluetooth\b|\bconexao\b|"
         r"\bconecta(?:r|ndo|do|da)?\b|\bpareamento\b|\bpair(?:ear|ing)?\b|"
         r"\bmultiponto\b|\bjack\b|\bp2\b|\busb[\s-]?c\b|\balcance\b"),
        ("design", "design", r"\bdesign\b|\bvisual\b|\bestetica\b|\baparencia\b|"
         r"\bbonit[oa]s?\b|\blind[oa]s?\b|\bfei[oa]s?\b|\belegante(?:s)?\b|"
         r"\bcharmoso(?:s)?\b|\bcharmosa(?:s)?\b|"
         r"\bcor(?:es)?\b|\bformato\b"),
        ("preco", "preço", r"\bpreco(?:s)?\b|\bcusto\b|\bcusta\b|\bcustou\b|"
         r"\bbarato(?:s|a|as)?\b|\bcaro(?:s|a|as)?\b|\bvalor(?:es)?\b|"
         r"\bdesconto(?:s)?\b|\bpromocao\b|\bpaguei\b"),
        ("microfone", "microfone", r"\bmicrofone(?:s)?\b|\bchamada(?:s)?\b|"
         r"\bligacao(?:oes)?\b|\bviva\s+voz\b|\batender\b"),
        ("isolamento", "isolamento acústico", r"\bisolamento\b|"
         r"\bisola(?:r|ndo|do|da)?\b|\banc\b|\bcancelamento\s+de\s+ruido\b|"
         r"\babafa(?:ndo|r|mento)?\b|\bruido(?:s)?\s+externo(?:s)?\b|"
         r"\bvedacao\b"),
        ("construcao", "construção", r"\bconstrucao\b|\bcontrucao\b|\bmaterial(?:is)?\b|"
         r"\bplastico\b|\bmetal\b|\bacabamento\b|\bcarcaca\b|\bresistencia\b|"
         r"\bdobradica\b|\bhaste\b|\barticulacao\b"),
    ],
    "acer-aspire-go-15": [
        ("desempenho", "desempenho", r"\bdesempenho\b|\bperformance\b|"
         r"\bvelocidade\b|\bfluidez\b|\bfluido\b|\btrava(?:ndo|mento(?:s)?|r|ou)?\b|"
         r"\blentidao\b|\bprocessamento\b|\bcpu\b|\bgpu\b|\bjogos?\b|"
         r"\broda(?:ndo)?\b|\bdesempenha\b"),
        ("tela", "tela", r"\btela(?:s)?\b|\bdisplay\b|\bbrilho\b|\bresolucao\b|"
         r"\boled\b|\bhz\b|\bpolegadas?\b"),
        ("bateria", "bateria", r"\bbateria(?:s)?\b|\bautonomia\b|\bcarga\b|"
         r"\bcarregamento\b|\bcarrega(?:r|ndo)?\b|\bdescarrega(?:r|ndo)?\b|"
         r"\bduracao\b|\bdura(?:m|r|ram|va|vam)?\b|\bmah\b|"
         r"\btempo\s+de\s+uso\b"),
        ("teclado", "teclado", r"\bteclado(?:s)?\b|\btecla(?:s)?\b|"
         r"\bdigitacao\b|\bdigitar\b"),
        ("touchpad", "touchpad", r"\btouchpad\b|\btrackpad\b|\bpad\b"),
        ("armazenamento", "armazenamento", r"\barmazenamento\b|\bssd\b|\bhd\b|"
         r"\bdisco\b|\b(?:128|256|512|1024)\s*gb\b|\b1\s*tb\b"),
        ("ram", "memória RAM", r"\bmemoria\s+ram\b|\bram\b|\bmemoria\b"),
        ("construcao", "construção", r"\bconstrucao\b|\bcontrucao\b|\bmaterial(?:is)?\b|"
         r"\bplastico\b|\bmetal\b|\bacabamento\b|\bcarcaca\b|"
         r"\bmontagem\b|\bresistencia\b|\bdobradica\b"),
        ("temperatura", "temperatura", r"\btemperatura\b|\baquec\w*\b|"
         r"\besquenta(?:ndo|r|ou|ram)?\b|\bquente(?:s)?\b|"
         r"\bsuperaquec\w*\b|\bventoinha\b|\bventilador\b"),
        ("preco", "preço", r"\bpreco(?:s)?\b|\bcusto\b|\bcusta\b|\bcustou\b|"
         r"\bbarato(?:s|a|as)?\b|\bcaro(?:s|a|as)?\b|\bvalor(?:es)?\b|"
         r"\bdesconto(?:s)?\b|\bpromocao\b|\bpaguei\b"),
        ("conectividade", "conectividade", r"\bbluetooth\b|\bwi[\s-]?fi\b|"
         r"\bconexao\b|\bconecta(?:r|ndo|do|da)?\b|\bsinal\b|\busb\b|"
         r"\binternet\b|\bhdmi\b|\bredes?\b|\beth?ernet\b"),
    ],
}

ASPECTOS_COMPILADOS: dict[str, list[tuple[str, str, re.Pattern]]] = {
    produto: [
        (canon, rotulo, re.compile(r"(?:" + padrao + r")", re.IGNORECASE))
        for canon, rotulo, padrao in itens
    ]
    for produto, itens in ASPECTOS_POR_PRODUTO.items()
}

ROTULOS = {
    canon: rotulo
    for itens in ASPECTOS_POR_PRODUTO.values()
    for canon, rotulo, _ in itens
}

SENTIMENTOS = ("positivo", "negativo", "neutro", "indeterminado")


# ---------------------------------------------------------------------------
# Utilitarios de texto
# ---------------------------------------------------------------------------
def _sem_acento(conteudo: str) -> str:
    decomposto = unicodedata.normalize("NFKD", conteudo)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def _mapa_original(original: str, limpo: str) -> list[int]:
    """Mapeia indices de ``limpo`` para ``original``.

    ``separar_concatenacoes`` apenas insere espacos; o mapa permite devolver
    o trecho de evidencia como substring exata do comentario original.
    """
    mapa = [0] * len(limpo)
    i = j = 0
    while i < len(limpo) and j < len(original):
        if limpo[i] == original[j]:
            mapa[i] = j
            i += 1
            j += 1
        elif limpo[i] == " ":
            # Espaco inserido pela separacao de concatenacoes.
            mapa[i] = j
            i += 1
        else:
            # Defensivo: avanca no original mantendo o alinhamento.
            j += 1
    while i < len(limpo):
        mapa[i] = min(j, len(original))
        i += 1
    return mapa


def _segmentos(tokens: list[s3.Token]) -> tuple[list[int], int]:
    """Divide o texto em unidades de atribuicao (pontuacao + adversativas)."""
    segmentos = [0] * len(tokens)
    atual = 0
    for i, token in enumerate(tokens):
        novo = False
        if i > 0:
            anterior = tokens[i - 1]
            if anterior.tipo == "pontuacao" and anterior.texto in MARCADORES_SEGMENTO:
                novo = True
        if token.tipo == "palavra" and token.norm in s3.CONTRASTES_SIMPLES:
            novo = True
        if not novo:
            for sequencia, tamanho in s3.CONTRASTES_COMPOSTOS:
                fim = i + tamanho
                if fim <= len(tokens) and all(
                    tokens[i + k].tipo == "palavra"
                    and tokens[i + k].norm == sequencia[k]
                    for k in range(tamanho)
                ):
                    novo = True
                    break
        if novo:
            atual += 1
        segmentos[i] = atual
    return segmentos, atual


def _texto_tokens(original: str, limpo: str, mapa: list[int],
                  tokens: list[s3.Token], inicio: int, fim: int,
                  limite: int = MAX_TRECHO_EVIDENCIA) -> str:
    """Recorta o trecho entre dois tokens como substring do texto original."""
    if inicio > fim:
        inicio, fim = fim, inicio
    inicio = max(0, inicio)
    fim = min(len(tokens) - 1, fim)
    if not tokens or inicio > fim:
        return ""
    ini_char = tokens[inicio].inicio
    fim_char = tokens[fim].fim
    ini_orig = mapa[ini_char] if ini_char < len(mapa) else 0
    fim_orig = mapa[fim_char - 1] + 1 if 0 < fim_char <= len(mapa) else len(original)
    trecho = original[ini_orig:fim_orig].strip()
    if len(trecho) > limite:
        trecho = trecho[:limite].rstrip() + "..."
    return trecho


# ---------------------------------------------------------------------------
# Extracao de mencoes e evidencias
# ---------------------------------------------------------------------------
def extrair_mencoes(tokens: list[s3.Token], segmentos: list[int],
                    produto: str) -> list[dict]:
    """Encontra mencoes explicitas de aspectos do produto."""
    busca, mapa = s3._construir_busca(tokens)
    mencoes: list[dict] = []
    for canonico, rotulo, regex in ASPECTOS_COMPILADOS.get(produto, []):
        ocupados: list[tuple[int, int]] = []
        for achado in regex.finditer(busca):
            intervalo = s3._tokens_do_match(mapa, achado.start(), achado.end())
            if intervalo is None:
                continue
            inicio, fim = intervalo
            if any(not (fim < a or inicio > b) for a, b in ocupados):
                continue
            ocupados.append((inicio, fim))
            mencoes.append({
                "canonico": canonico,
                "rotulo": rotulo,
                "inicio": inicio,
                "fim": fim,
                "segmento": segmentos[inicio],
                "tipo_mencao": "explicita",
            })
    mencoes.sort(key=lambda item: (item["inicio"], item["fim"], item["canonico"]))
    return mencoes


def _evidencia_de_servico(tokens: list[s3.Token], segmentos: list[int],
                          inicio: int, termo_normalizado: str) -> bool:
    """Entrega/vendedor, inclusive quando o termo e so um adjetivo vizinho."""
    if RE_EVIDENCIA_SERVICO.search(termo_normalizado):
        return True
    j = inicio - 1
    vistos = 0
    while j >= 0 and vistos < 2:
        if segmentos[j] != segmentos[inicio]:
            break
        token = tokens[j]
        if token.tipo == "palavra":
            if RE_EVIDENCIA_SERVICO.search(token.norm):
                return True
            vistos += 1
        j -= 1
    return False


def extrair_evidencias(tokens: list[s3.Token], limpo: str,
                       segmentos: list[int], clausulas: list[int],
                       ultima_clausula: int) -> list[dict]:
    """Reaproveita o lexico e os modificadores da Etapa 3 por evidencia."""
    busca, mapa = s3._construir_busca(tokens)
    usados: set[int] = set()
    evidencias: list[dict] = []

    for regex, peso, categoria, _tamanho in LEXICO_ASPECTO:
        for achado in regex.finditer(busca):
            intervalo = s3._tokens_do_match(mapa, achado.start(), achado.end())
            if intervalo is None:
                continue
            inicio, fim = intervalo
            if any(i in usados for i in range(inicio, fim + 1)):
                continue
            usados.update(range(inicio, fim + 1))

            mod = s3._modificadores(tokens, inicio, clausulas)
            clausula = clausulas[inicio]
            peso_clausula = s3._peso_clausula(clausula, ultima_clausula)
            aplicado = (peso if categoria == "positivo" else -peso) * peso_clausula
            if mod["intensificador"]:
                aplicado *= mod["intensidade"]
            if mod["atenuador"]:
                aplicado *= mod["fator_atenuacao"]
                if categoria == "positivo" and mod["atenuador"] in s3.INVERSORES:
                    aplicado = -abs(aplicado)
            negado = bool(mod["negacao"]) and tokens[inicio].norm not in s3.NEGADORES
            if negado:
                aplicado *= s3.FATOR_NEGACAO

            termo = limpo[tokens[inicio].inicio:tokens[fim].fim]
            normalizado = s3.normalizar_busca(termo)
            evidencias.append({
                "termo": termo[:60],
                "termo_normalizado": normalizado,
                "peso_base": round(peso, 2),
                "peso_aplicado": round(aplicado, 3),
                "categoria": categoria,
                "negado": negado,
                "intensificador": mod["intensificador"],
                "atenuador": mod["atenuador"],
                "negacao": mod["negacao"],
                "inicio": inicio,
                "fim": fim,
                "segmento": segmentos[inicio],
                "clausula": clausula,
                "servico": _evidencia_de_servico(
                    tokens, segmentos, inicio, normalizado
                ),
                "origem": ("complementar" if id(regex) in IDS_COMPLEMENTARES
                           else "lexico"),
            })

    # Emojis: peso fixo, sem modificadores (mesma tabela da Etapa 3).
    for indice, token in enumerate(tokens):
        if token.tipo != "emoji":
            continue
        peso = s3.EMOJIS_POLARIDADE.get(token.texto)
        if peso is None or peso == 0:
            continue
        evidencia = {
            "termo": token.texto,
            "termo_normalizado": token.norm,
            "peso_base": round(peso, 2),
            "peso_aplicado": round(peso, 3),
            "categoria": "emoji",
            "negado": False,
            "intensificador": None,
            "atenuador": None,
            "negacao": None,
            "inicio": indice,
            "fim": indice,
            "segmento": segmentos[indice],
            "clausula": clausulas[indice],
            "servico": False,
            "origem": "emoji",
        }
        evidencias.append(evidencia)
    return evidencias


def _distancia(mencao: dict, evidencia: dict) -> int:
    if evidencia["fim"] < mencao["inicio"]:
        return mencao["inicio"] - evidencia["fim"]
    if mencao["fim"] < evidencia["inicio"]:
        return evidencia["inicio"] - mencao["fim"]
    return 0


def extrair_ausencias(tokens: list[s3.Token], limpo: str,
                      mencoes: list[dict], segmentos: list[int],
                      clausulas: list[int], ultima_clausula: int) -> list[dict]:
    """Marcas de ausencia de atributo ("nao tem ANC", "sem bluetooth")."""
    evidencias: list[dict] = []
    for mencao in mencoes:
        inicio, fim = mencao["inicio"], mencao["fim"]
        superficie = s3.normalizar_busca(
            limpo[tokens[inicio].inicio:tokens[fim].fim]
        )
        if not RE_ALVO_AUSENCIA.search(superficie):
            continue
        marcador = None
        defeito = False
        j = inicio - 1
        vistos = 0
        while j >= 0 and vistos < s3.JANELA_AUSENCIA:
            token = tokens[j]
            j -= 1
            if token.tipo == "pontuacao":
                if token.texto not in {"'", "\u2019"}:
                    break
                continue
            if token.tipo != "palavra":
                vistos += 1
                continue
            if segmentos[j + 1] != segmentos[inicio]:
                break
            vistos += 1
            if RE_OBJETO_DEFEITO.fullmatch(token.norm):
                defeito = True
            if token.norm in MARCADORES_AUSENCIA_ASPECTO:
                marcador = j + 1
                break
        if marcador is None or defeito:
            continue
        aplicado = s3.PESO_AUSENCIA * s3._peso_clausula(
            clausulas[inicio], ultima_clausula
        )
        termo = limpo[tokens[marcador].inicio:tokens[fim].fim]
        evidencias.append({
            "termo": termo[:60],
            "termo_normalizado": s3.normalizar_busca(termo),
            "peso_base": round(abs(s3.PESO_AUSENCIA), 2),
            "peso_aplicado": round(aplicado, 3),
            "categoria": "ausencia_aspecto",
            "negado": False,
            "intensificador": None,
            "atenuador": None,
            "negacao": tokens[marcador].texto,
            "inicio": marcador,
            "fim": fim,
            "segmento": segmentos[inicio],
            "clausula": clausulas[inicio],
            "servico": False,
            "origem": "ausencia",
        })
    return evidencias


def _segmentos_genericos(tokens: list[s3.Token],
                         segmentos: list[int]) -> set[int]:
    """Segmentos cujo sujeito principal e generico ("Produto excelente")."""
    genericos: set[int] = set()
    artigos = {"a", "o", "os", "as", "um", "uma", "meu", "minha",
               "esse", "essa", "este", "esta"}
    for segmento in sorted(set(segmentos)):
        palavras = [token for token, seg in zip(tokens, segmentos)
                    if seg == segmento and token.tipo == "palavra"]
        for token in palavras[:2]:
            if token.norm in artigos:
                continue
            if RE_SUJEITO_GENERICO.fullmatch(token.norm):
                genericos.add(segmento)
            break
    return genericos


def atribuir_evidencias(tokens: list[s3.Token], mencoes: list[dict],
                        evidencias: list[dict], segmentos: list[int]
                        ) -> tuple[list[dict], list[dict]]:
    """Atribui cada evidencia a no maximo um aspecto.

    Devolve (mencoes, evidencias) com ``evidencias`` recebendo ``mencao_idx``
    e ``fator_atribuicao``. Evidencias de servico/entrega ficam sem atribuicao.
    """
    genericos = _segmentos_genericos(tokens, segmentos)
    textos: dict[int, str] = defaultdict(str)
    for token, segmento in zip(tokens, segmentos):
        textos[segmento] += " " + token.norm
    por_segmento: dict[int, list[int]] = defaultdict(list)
    for indice, mencao in enumerate(mencoes):
        por_segmento[mencao["segmento"]].append(indice)

    for evidencia in evidencias:
        evidencia["mencao_idx"] = None
        evidencia["fator_atribuicao"] = 1.0
        if evidencia["servico"] or evidencia["categoria"] == "neutro":
            continue

        candidatos = por_segmento.get(evidencia["segmento"], [])
        if candidatos:
            indice = min(candidatos,
                         key=lambda i: (_distancia(mencoes[i], evidencia), i))
            evidencia["mencao_idx"] = indice
            continue

        # Nao atravessa oracao com sujeito generico ("produto excelente").
        if evidencia["segmento"] in genericos:
            continue
        # Anafora pede tratamento conservador: nao herda por proximidade.
        texto_evidencia = textos[evidencia["segmento"]]
        if (RE_ANAFORA_FORTE.search(texto_evidencia)
                or RE_ANAFORA_FRACA.search(texto_evidencia)):
            continue

        vizinhos: list[tuple[int, int]] = []
        for indice, mencao in enumerate(mencoes):
            if abs(mencao["segmento"] - evidencia["segmento"]) != 1:
                continue
            distancia = _distancia(mencao, evidencia)
            if distancia <= MAX_DISTANCIA_ATRIBUICAO:
                vizinhos.append((distancia, indice))
        if not vizinhos:
            continue
        # Em empate, prefere o aspecto que vem depois ("o unico problema e a
        # conexao"): avaliacoes costumam anunciar o julgamento antes do alvo.
        _, indice = min(
            vizinhos,
            key=lambda par: (
                par[0],
                0 if mencoes[par[1]]["segmento"] > evidencia["segmento"] else 1,
                par[1],
            ),
        )
        evidencia["mencao_idx"] = indice
        evidencia["fator_atribuicao"] = FATOR_EVIDENCIA_VIZINHA

    # Mencoes implicitas: oracao com opiniao + anafora, sem mencao explicita,
    # retomando um unico aspecto da oracao anterior. Regra conservadora.
    atribuidas = {ev["mencao_idx"] for ev in evidencias
                  if ev.get("mencao_idx") is not None}
    segmentos_com_mencao = set(por_segmento)
    segmentos_por_numero = sorted(set(segmentos))
    for segmento in segmentos_por_numero:
        if segmento in segmentos_com_mencao or segmento in genericos:
            continue
        livres = [ev for ev in evidencias
                  if ev["segmento"] == segmento
                  and ev["mencao_idx"] is None
                  and not ev["servico"]
                  and ev["categoria"] != "neutro"]
        if not livres:
            continue
        texto_segmento = textos[segmento]
        if not RE_ANAFORA_FORTE.search(texto_segmento):
            continue
        anterior = [s for s in segmentos_com_mencao if s < segmento]
        if not anterior:
            continue
        alvo = max(anterior)
        if segmento - alvo > 2:
            continue
        canonicos = {mencoes[i]["canonico"] for i in por_segmento[alvo]}
        if len(canonicos) != 1:
            continue
        canonico = next(iter(canonicos))
        rotulo = ROTULOS[canonico]
        nova = {
            "canonico": canonico,
            "rotulo": rotulo,
            "inicio": min(ev["inicio"] for ev in livres),
            "fim": max(ev["fim"] for ev in livres),
            "segmento": segmento,
            "tipo_mencao": "implicita",
        }
        mencoes.append(nova)
        indice_novo = len(mencoes) - 1
        por_segmento[segmento].append(indice_novo)
        for ev in livres:
            ev["mencao_idx"] = indice_novo
            ev["fator_atribuicao"] = FATOR_EVIDENCIA_VIZINHA
            atribuidas.add(indice_novo)

    return mencoes, evidencias


# ---------------------------------------------------------------------------
# Analise por aspecto
# ---------------------------------------------------------------------------
def _classificar_aspecto(analise_geral: dict, positivo: float,
                         negativo: float, misto: bool,
                         marcador_neutro: bool, n_evidencias: int) -> dict:
    massa = positivo + negativo
    liquido = positivo - negativo
    score = 0.0 if massa == 0 else max(
        -1.0, min(1.0, liquido / (massa + ENCOLHIMENTO_ASPECTO))
    )

    if analise_geral.get("classificacao") == "indeterminado":
        return {
            "sentimento": "indeterminado",
            "score": 0.0,
            "confianca": 0.0,
            "justificativa": (
                "Comentario indeterminado na Etapa 3; mencao de aspecto sem "
                "evidencia de opiniao suficiente."
            ),
        }

    if massa < MIN_EVIDENCIA_ASPECTO:
        if marcador_neutro:
            justificativa = "Marcador neutro explicito, sem polaridade definida."
        elif n_evidencias == 0:
            justificativa = "Aspecto mencionado, mas sem opiniao explicita associada."
        else:
            justificativa = "Evidencias insuficientes para definir a polaridade do aspecto."
        return {
            "sentimento": "neutro",
            "score": round(score, 3),
            "confianca": 0.30 if n_evidencias == 0 else 0.35,
            "justificativa": justificativa,
        }

    if abs(score) >= LIMIAR_ASPECTO:
        if score > 0:
            sentimento = "positivo"
            justificativa = (
                f"Evidencias positivas predominam no aspecto "
                f"({positivo:.2f} positiva(s), {negativo:.2f} negativa(s))."
            )
        else:
            sentimento = "negativo"
            justificativa = (
                f"Evidencias negativas predominam no aspecto "
                f"({negativo:.2f} negativa(s), {positivo:.2f} positiva(s))."
            )
    else:
        sentimento = "neutro"
        justificativa = (
            "Evidencias positivas e negativas se equilibram no aspecto."
            if misto else "Polaridade fraca ou ambigua para o aspecto."
        )

    confianca = s3._confianca(score, n_evidencias, misto, sentimento)
    if misto:
        justificativa += " Sentimento misto dentro do mesmo aspecto."
    return {
        "sentimento": sentimento,
        "score": round(score, 3),
        "confianca": confianca,
        "justificativa": justificativa,
    }


def _trecho_do_grupo(original: str, limpo: str, mapa: list[int],
                     tokens: list[s3.Token], mencoes: list[dict],
                     indices: list[int], evidencias: list[dict]) -> str:
    """Recorta o trecho da mencao com a evidencia mais forte do grupo."""
    def massa_local(indice: int) -> float:
        return sum(abs(ev["peso_aplicado"]) for ev in evidencias
                   if ev["mencao_idx"] == indice)

    escolhida = max(indices, key=lambda i: (massa_local(i), -mencoes[i]["inicio"]))
    locais = [ev for ev in evidencias if ev["mencao_idx"] == escolhida]
    inicio = mencoes[escolhida]["inicio"]
    fim = mencoes[escolhida]["fim"]
    if locais:
        inicio = min(inicio, min(ev["inicio"] for ev in locais))
        fim = max(fim, max(ev["fim"] for ev in locais))
    else:
        inicio = max(0, inicio - JANELA_CONTEXTO)
        fim = min(len(tokens) - 1, fim + JANELA_CONTEXTO)
    trecho = _texto_tokens(original, limpo, mapa, tokens, inicio, fim)
    if not trecho:
        trecho = mencoes[escolhida]["rotulo"]
    return trecho


def analisar_aspectos(registro: dict) -> list[dict]:
    """Gera a lista ``analise_aspectos`` para um registro da Etapa 3."""
    if not registro.get("apto_para_analise"):
        return []
    original = (registro.get("comentario_limpo") or "").strip()
    if not original:
        return []
    limpo = s3.separar_concatenacoes(original)
    tokens = s3.tokenizar(limpo)
    if not tokens:
        return []

    mapa = _mapa_original(original, limpo)
    segmentos, _ = _segmentos(tokens)
    clausulas, ultima_clausula = s3._clausulas(tokens)
    mencoes = extrair_mencoes(tokens, segmentos, registro.get("produto_ref", ""))
    if not mencoes:
        return []
    evidencias = extrair_evidencias(tokens, limpo, segmentos, clausulas,
                                    ultima_clausula)
    evidencias.extend(extrair_ausencias(tokens, limpo, mencoes, segmentos,
                                        clausulas, ultima_clausula))
    mencoes, evidencias = atribuir_evidencias(tokens, mencoes, evidencias,
                                              segmentos)

    grupos: dict[str, list[int]] = defaultdict(list)
    for indice, mencao in enumerate(mencoes):
        grupos[mencao["canonico"]].append(indice)

    analise_geral = registro.get("analise_sentimento") or {}
    resultados: list[dict] = []
    for canonico, indices in grupos.items():
        indices.sort(key=lambda i: (mencoes[i]["inicio"], mencoes[i]["fim"]))
        atribuidas = [ev for ev in evidencias if ev["mencao_idx"] in indices]
        positivos = 0.0
        negativos = 0.0
        marcador_neutro = False
        negacoes: list[str] = []
        intensificadores: list[str] = []
        for ev in atribuidas:
            aplicado = ev["peso_aplicado"] * ev["fator_atribuicao"]
            if ev["categoria"] == "neutro":
                marcador_neutro = True
            elif ev["categoria"] == "emoji":
                if aplicado > 0:
                    positivos += aplicado
                elif aplicado < 0:
                    negativos += -aplicado
            elif aplicado > 0:
                positivos += aplicado
            else:
                negativos += -aplicado
            if ev["negado"] and ev["negacao"] and ev["negacao"] not in negacoes:
                negacoes.append(ev["negacao"])
            if ev["intensificador"] and ev["intensificador"] not in intensificadores:
                intensificadores.append(ev["intensificador"])

        classificacao = _classificar_aspecto(
            analise_geral, positivos, negativos,
            positivos >= s3.MISTO_MINIMO and negativos >= s3.MISTO_MINIMO,
            marcador_neutro, len(atribuidas),
        )
        justificativa = classificacao["justificativa"]
        termos = [ev["termo"] for ev in atribuidas
                  if ev["categoria"] != "neutro"]
        if termos:
            justificativa += " Termos: " + ", ".join(
                dict.fromkeys(t.strip() for t in termos if t.strip())
            ) + "."
        if negacoes:
            justificativa += " Negacao aplicada em: " + ", ".join(negacoes) + "."
        if intensificadores:
            justificativa += " Intensificador(es): " + ", ".join(intensificadores) + "."

        tipo = "explicita" if any(
            mencoes[i]["tipo_mencao"] == "explicita" for i in indices
        ) else "implicita"
        explicitas = sum(1 for i in indices
                         if mencoes[i]["tipo_mencao"] == "explicita")
        implicitas = len(indices) - explicitas
        massa_explicita = sum(
            abs(ev["peso_aplicado"] * ev["fator_atribuicao"])
            for ev in atribuidas
            if mencoes[ev["mencao_idx"]]["tipo_mencao"] == "explicita"
        )
        massa_implicita = sum(
            abs(ev["peso_aplicado"] * ev["fator_atribuicao"])
            for ev in atribuidas
            if mencoes[ev["mencao_idx"]]["tipo_mencao"] == "implicita"
        )
        if massa_implicita > massa_explicita:
            tipo = "implicita"
        resultados.append({
            "_ordem": min(mencoes[i]["inicio"] for i in indices),
            "aspecto": mencoes[indices[0]]["rotulo"],
            "aspecto_canonico": canonico,
            "trecho_evidencia": _trecho_do_grupo(
                original, limpo, mapa, tokens, mencoes, indices, atribuidas
            ),
            "sentimento": classificacao["sentimento"],
            "score": classificacao["score"],
            "confianca": classificacao["confianca"],
            "tipo_mencao": tipo,
            "metodo": METODO,
            "justificativa": justificativa,
            "misto": positivos >= s3.MISTO_MINIMO and negativos >= s3.MISTO_MINIMO,
            "qtd_evidencias": len(atribuidas),
            "ocorrencias": len(indices),
            "ocorrencias_explicitas": explicitas,
            "ocorrencias_implicitas": implicitas,
            "evidencias": [
                {
                    "termo": ev["termo"],
                    "categoria": ev["categoria"],
                    "peso_aplicado": round(
                        ev["peso_aplicado"] * ev["fator_atribuicao"], 3
                    ),
                    "negado": ev["negado"],
                }
                for ev in atribuidas
            ],
        })

    resultados.sort(key=lambda item: item.pop("_ordem"))
    return resultados


def analisar_registros(registros: list[dict]) -> list[dict]:
    """Copia cada registro preservando os campos e adiciona analise_aspectos."""
    saida = []
    for registro in registros:
        novo = dict(registro)
        novo["analise_aspectos"] = analisar_aspectos(registro)
        saida.append(novo)
    return saida


# ---------------------------------------------------------------------------
# Estatisticas e relatorio
# ---------------------------------------------------------------------------
def _entradas(registros: list[dict]) -> list[tuple[dict, dict]]:
    return [
        (registro, entrada)
        for registro in registros
        for entrada in registro.get("analise_aspectos", [])
    ]


def _distribuicao(entradas: list[tuple[dict, dict]]) -> dict:
    contagem = Counter(entrada["sentimento"] for _, entrada in entradas)
    return {classe: contagem.get(classe, 0) for classe in SENTIMENTOS}


def _media(valores: list[float]) -> float | None:
    return round(sum(valores) / len(valores), 4) if valores else None


def _por_produto(registros: list[dict]) -> dict:
    resultado = {}
    for produto in sorted({r.get("produto_ref", "") for r in registros}):
        sub = [r for r in registros if r.get("produto_ref") == produto]
        com = [r for r in sub if r.get("analise_aspectos")]
        entradas = _entradas(sub)
        por_aspecto: dict[str, dict] = {}
        for registro, entrada in entradas:
            canonico = entrada["aspecto_canonico"]
            item = por_aspecto.setdefault(canonico, {                "rotulo": entrada["aspecto"],
                "mencoes": 0,
                "registros": set(),
                "distribuicao": Counter(),
                "scores": [],
                "confiancas": [],
            })
            item["mencoes"] += 1
            item["registros"].add(_id_registro(registro))
            item["distribuicao"][entrada["sentimento"]] += 1
            item["scores"].append(entrada["score"])
            item["confiancas"].append(entrada["confianca"])
        aspectos = {}
        for canonico in [c for c, _, _ in ASPECTOS_POR_PRODUTO.get(produto, [])]:
            item = por_aspecto.get(canonico)
            if item is None:
                aspectos[canonico] = {
                    "rotulo": ROTULOS[canonico],
                    "mencoes": 0,
                    "registros": 0,
                    "distribuicao": {classe: 0 for classe in SENTIMENTOS},
                    "score_medio": None,
                    "confianca_media": None,
                }
                continue
            aspectos[canonico] = {
                "rotulo": item["rotulo"],
                "mencoes": item["mencoes"],
                "registros": len(item["registros"]),
                "distribuicao": {
                    classe: item["distribuicao"].get(classe, 0)
                    for classe in SENTIMENTOS
                },
                "score_medio": _media(item["scores"]),
                "confianca_media": _media(item["confiancas"]),
            }
        resultado[produto] = {
            "registros": len(sub),
            "registros_com_aspectos": len(com),
            "cobertura": round(len(com) / len(sub), 4) if sub else None,
            "total_mencoes": len(entradas),
            "mencoes_explicitas": sum(
                e["ocorrencias_explicitas"] for _, e in entradas
            ),
            "mencoes_implicitas": sum(
                e["ocorrencias_implicitas"] for _, e in entradas
            ),
            "distribuicao": _distribuicao(entradas),
            "aspectos": aspectos,
        }
    return resultado


def _id_registro(registro: dict) -> str:
    return registro.get("id_registro", "")


def _sentimento_dominante(entrada_registro: list[dict]) -> str | None:
    votos = Counter(
        e["sentimento"] for e in entrada_registro
        if e["sentimento"] in {"positivo", "negativo", "neutro"}
    )
    if not votos:
        return None
    ordem = votos.most_common()
    if len(ordem) > 1 and ordem[0][1] == ordem[1][1]:
        return None
    return ordem[0][0]


def _comparacao_geral(registros: list[dict]) -> dict:
    com_ambos = [r for r in registros if r.get("analise_aspectos")]
    concordantes = 0
    divergentes = 0
    sem_dominante = 0
    for registro in com_ambos:
        dominante = _sentimento_dominante(registro["analise_aspectos"])
        geral = (registro.get("analise_sentimento") or {}).get("classificacao")
        if dominante is None or geral not in {"positivo", "negativo", "neutro"}:
            sem_dominante += 1
        elif dominante == geral:
            concordantes += 1
        else:
            divergentes += 1
    return {
        "registros_com_aspectos": len(com_ambos),
        "registros_comparaveis": concordantes + divergentes,
        "concordancia_dominante": concordantes,
        "divergencia_dominante": divergentes,
        "sem_sentimento_dominante": sem_dominante,
        "taxa_concordancia": (
            round(concordantes / (concordantes + divergentes), 4)
            if concordantes + divergentes else None
        ),
        "aviso": (
            "Comparacao descritiva com o sentimento geral da Etapa 3; nao ha "
            "rotulos manuais por aspecto, portanto nao se calcula precisao, "
            "recall ou F1 do ABSA."
        ),
    }


def _compacto(registro: dict, limite: int = 4) -> dict:
    return {
        "id_registro": _id_registro(registro),
        "produto_ref": registro.get("produto_ref"),
        "nota": registro.get("nota"),
        "comentario_limpo": (registro.get("comentario_limpo") or "")[:400],
        "sentimento_geral": (
            registro.get("analise_sentimento") or {}
        ).get("classificacao"),
        "aspectos": [
            {
                "aspecto": e["aspecto"],
                "sentimento": e["sentimento"],
                "tipo_mencao": e["tipo_mencao"],
                "trecho_evidencia": e["trecho_evidencia"],
            }
            for e in registro.get("analise_aspectos", [])[:limite]
        ],
    }


def _exemplos(registros: list[dict]) -> dict:
    def primeiro(predicado, limite=2):
        achados = []
        for registro in registros:
            if predicado(registro):
                achados.append(_compacto(registro))
                if len(achados) >= limite:
                    break
        return achados

    def multi(registro):
        aspectos = registro.get("analise_aspectos", [])
        return len(aspectos) >= 2 and len(
            {a["sentimento"] for a in aspectos}
        ) >= 2

    def negacao(registro):
        return any(a["qtd_evidencias"] and "Negacao aplicada" in a["justificativa"]
                   for a in registro.get("analise_aspectos", []))

    def implicito(registro):
        return any(a["ocorrencias_implicitas"] > 0
                   for a in registro.get("analise_aspectos", []))

    def sem_opiniao(registro):
        return any(a["qtd_evidencias"] == 0 and a["sentimento"] == "neutro"
                   for a in registro.get("analise_aspectos", []))

    def entrega(registro):
        texto = (registro.get("comentario_minusculo") or "")
        return (re.search(r"entrega|prazo|vendedor|embalagem", texto)
                and registro.get("analise_aspectos"))

    return {
        "multiplos_aspectos_com_sentimentos_distintos": primeiro(multi),
        "negacao_no_aspecto": primeiro(negacao),
        "mencao_implicita": primeiro(implicito),
        "aspecto_sem_opiniao": primeiro(sem_opiniao),
        "contexto_de_entrega_nao_atribuido": primeiro(entrega),
    }


def _ambiente() -> dict:
    try:
        base = s3._versoes()
    except Exception:  # pragma: no cover - defensivo
        base = {}
    base["modulo_absa"] = VERSAO_MODULO
    base["metodo_base"] = METODO_BASE
    return base


def _parametros() -> dict:
    return {
        "limiar_polaridade": LIMIAR_ASPECTO,
        "min_evidencia": MIN_EVIDENCIA_ASPECTO,
        "encolhimento_score": ENCOLHIMENTO_ASPECTO,
        "max_distancia_atribuicao_tokens": MAX_DISTANCIA_ATRIBUICAO,
        "fator_evidencia_oracao_vizinha": FATOR_EVIDENCIA_VIZINHA,
        "janela_contexto_mencao_sem_opiniao": JANELA_CONTEXTO,
        "max_caracteres_trecho": MAX_TRECHO_EVIDENCIA,
        "total_aspectos_canonicos": len(ROTULOS),
        "aspectos_por_produto": {
            produto: [canon for canon, _, _ in itens]
            for produto, itens in ASPECTOS_POR_PRODUTO.items()
        },
    }


def montar_relatorio(registros: list[dict], validacao: dict,
                     hash_entrada: str) -> dict:
    entradas = _entradas(registros)
    com_aspectos = [r for r in registros if r.get("analise_aspectos")]
    distintos = {e["aspecto_canonico"] for _, e in entradas}
    return {
        "schema_version": SCHEMA_VERSION,
        "etapa": "4_absa",
        "gerado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        "metodo": METODO,
        "metodo_base": METODO_BASE,
        "base_origem": "dados/dados_tratados/base_sentimentos.json",
        "hash_base_origem": hash_entrada,
        "total_registros": len(registros),
        "parametros": _parametros(),
        "distribuicao": _distribuicao(entradas),
        "cobertura": {
            "registros": len(registros),
            "registros_com_algum_aspecto": len(com_aspectos),
            "registros_sem_aspecto": len(registros) - len(com_aspectos),
            "taxa_cobertura": round(len(com_aspectos) / len(registros), 4),
            "total_mencoes": len(entradas),
            "aspectos_distintos": len(distintos),
        },
        "tipos_mencao": {
            "explicita": sum(e["ocorrencias_explicitas"] for _, e in entradas),
            "implicita": sum(e["ocorrencias_implicitas"] for _, e in entradas),
        },
        "entradas_por_tipo_mencao": {
            "explicita": sum(1 for _, e in entradas
                             if e["tipo_mencao"] == "explicita"),
            "implicita": sum(1 for _, e in entradas
                             if e["tipo_mencao"] == "implicita"),
        },
        "por_produto": _por_produto(registros),
        "por_aspecto": {
            canonico: {
                "rotulo": ROTULOS.get(canonico, canonico),
                "mencoes": sum(1 for _, e in entradas
                               if e["aspecto_canonico"] == canonico),
                "distribuicao": {
                    classe: sum(
                        1 for _, e in entradas
                        if e["aspecto_canonico"] == canonico
                        and e["sentimento"] == classe
                    )
                    for classe in SENTIMENTOS
                },
            }
            for canonico in sorted(ROTULOS)
            if any(e["aspecto_canonico"] == canonico for _, e in entradas)
        },
        "comparacao_sentimento_geral": _comparacao_geral(registros),
        "exemplos": _exemplos(registros),
        "ambiente": _ambiente(),
        "limitacoes": [
            "Nao existem rotulos manuais por aspecto; as metricas do ABSA sao "
            "descritivas (cobertura e distribuicao), nao precisao/recall/F1.",
            "A polaridade de aspecto herda o lexico lexical PT-BR da Etapa 3; "
            "ironia, sarcasmo e contexto longo continuam fora de alcance.",
            "A atribuicao usa proximidade e oracoes; opinioes muito distantes "
            "ou com sujeito elidido podem nao ser associadas ao aspecto certo.",
            "Mensoes de caracteristica sem juizo de valor (ex.: 'bateria de "
            "5000 mAh') ficam neutras, nao positivas.",
            "Aspectos fora da lista do produto nao sao extraidos.",
            "Confianca e heuristica, nao probabilidade calibrada.",
            "Comentarios vazios ou inaptos permanecem sem analise_aspectos.",
        ],
        "observacoes": [
            "Todos os campos da Etapa 2 e da Etapa 3 foram preservados.",
            "Nenhum registro foi excluido.",
            "Comentario e analise da Etapa 3 nao foram alterados.",
            "Analise gravada na chave analise_aspectos de cada registro.",
            "Opinioes sobre entrega, vendedor e atendimento nao foram "
            "atribuidas a aspectos do produto.",
        ],
        "validacao": validacao,
    }


# ---------------------------------------------------------------------------
# Validacao
# ---------------------------------------------------------------------------
def _adicionar(checks: list[dict], nome: str, ok: bool,
               detalhe: str, critico: bool = True) -> None:
    checks.append({"nome": nome, "ok": bool(ok), "critico": critico,
                   "detalhe": detalhe})


def _trecho_valido(trecho: str, comentario: str) -> bool:
    if not trecho or not comentario:
        return False
    base = trecho[:-3].rstrip() if trecho.endswith("...") else trecho
    return bool(base) and base in comentario


def validar(entrada: list[dict], saida: list[dict], hash_entrada_antes: str,
            hash_entrada_depois: str | None = None) -> dict:
    checks: list[dict] = []
    _adicionar(checks, "total_preservado",
               len(entrada) == len(saida) == REGISTROS_ESPERADOS,
               f"entrada={len(entrada)} saida={len(saida)} "
               f"esperado={REGISTROS_ESPERADOS}")

    ids_entrada = [r.get("id_registro") for r in entrada]
    ids_saida = [r.get("id_registro") for r in saida]
    _adicionar(checks, "ids_e_ordem_preservados",
               ids_entrada == ids_saida and len(set(ids_saida)) == len(ids_saida),
               f"ids={len(ids_saida)} unicos={len(set(ids_saida))}")

    campos_ok = True
    detalhe_campos = "todos os campos anteriores conferem"
    for antes, depois in zip(entrada, saida):
        if set(antes) - set(depois):
            campos_ok = False
            detalhe_campos = "campo removido em algum registro"
            break
        if set(depois) - set(antes) != {"analise_aspectos"}:
            campos_ok = False
            detalhe_campos = "campo inesperado adicionado"
            break
        if any(antes[chave] != depois[chave] for chave in antes):
            campos_ok = False
            detalhe_campos = "valor alterado em campo anterior"
            break
    _adicionar(checks, "campos_anteriores_preservados", campos_ok, detalhe_campos)

    _adicionar(checks, "analise_aspectos_presente",
               all(isinstance(r.get("analise_aspectos"), list) for r in saida),
               f"registros={len(saida)}")

    invalidos = 0
    duplicados = 0
    tipos_invalidos = 0
    sentimentos_invalidos = 0
    scores_fora = 0
    confiancas_fora = 0
    trechos_invalidos = 0
    vazios_com_aspecto = 0
    indet_com_sentimento = 0
    total_entradas = 0

    for registro, depois in zip(entrada, saida):
        aspectos = depois.get("analise_aspectos", [])
        total_entradas += len(aspectos)
        validos = {canon for canon, _, _ in ASPECTOS_POR_PRODUTO.get(
            depois.get("produto_ref", ""), []
        )}
        vistos = set()
        for item in aspectos:
            if item.get("aspecto_canonico") not in validos:
                invalidos += 1
            if item.get("aspecto_canonico") in vistos:
                duplicados += 1
            vistos.add(item.get("aspecto_canonico"))
            if item.get("tipo_mencao") not in {"explicita", "implicita"}:
                tipos_invalidos += 1
            if item.get("sentimento") not in SENTIMENTOS:
                sentimentos_invalidos += 1
            score = item.get("score")
            confianca = item.get("confianca")
            if not isinstance(score, (int, float)) or not -1.0 <= score <= 1.0:
                scores_fora += 1
            if not isinstance(confianca, (int, float)) or not 0.0 <= confianca <= 1.0:
                confiancas_fora += 1
            if not _trecho_valido(item.get("trecho_evidencia", ""),
                                  depois.get("comentario_limpo") or ""):
                trechos_invalidos += 1
        if not (depois.get("comentario_limpo") or "").strip() and aspectos:
            vazios_com_aspecto += 1
        if (registro.get("analise_sentimento") or {}).get("classificacao") == "indeterminado":
            if any(item.get("sentimento") != "indeterminado" for item in aspectos):
                indet_com_sentimento += 1

    _adicionar(checks, "aspectos_canonicos_validos", invalidos == 0,
               f"invalidos={invalidos}")
    _adicionar(checks, "sem_duplicatas_por_registro", duplicados == 0,
               f"duplicados={duplicados}")
    _adicionar(checks, "tipos_mencao_validos", tipos_invalidos == 0,
               f"invalidos={tipos_invalidos}")
    _adicionar(checks, "sentimentos_validos", sentimentos_invalidos == 0,
               f"invalidos={sentimentos_invalidos}")
    _adicionar(checks, "scores_na_faixa", scores_fora == 0,
               f"fora_de [-1,1]={scores_fora}")
    _adicionar(checks, "confiancas_na_faixa", confiancas_fora == 0,
               f"fora_de [0,1]={confiancas_fora}")
    _adicionar(checks, "trechos_sao_substrings", trechos_invalidos == 0,
               f"invalidos={trechos_invalidos}")
    _adicionar(checks, "vazios_sem_aspecto", vazios_com_aspecto == 0,
               f"vazios_com_aspecto={vazios_com_aspecto}")
    _adicionar(checks, "indeterminados_sem_sentimento_de_aspecto",
               indet_com_sentimento == 0,
               f"registros_com_violacao={indet_com_sentimento}")

    soma = sum(len(r.get("analise_aspectos", [])) for r in saida)
    _adicionar(checks, "contagem_de_mencoes_coerente", soma == total_entradas,
               f"soma={soma} total={total_entradas}")

    if hash_entrada_depois is None:
        hash_entrada_depois = sha256_arquivo(ENTRADA)
    _adicionar(checks, "entrada_nao_alterada",
               hash_entrada_antes == hash_entrada_depois,
               "sha256 da base_sentimentos.json antes e depois")

    falhas = [c for c in checks if c["critico"] and not c["ok"]]
    return {
        "checks": checks,
        "total_checks": len(checks),
        "falhas_criticas": len(falhas),
        "aprovado": not falhas,
        "hash_entrada": hash_entrada_antes,
    }


# ---------------------------------------------------------------------------
# Entrada/saida e CLI
# ---------------------------------------------------------------------------
def resolver_caminho(valor: str | Path) -> Path:
    caminho = Path(valor)
    return caminho if caminho.is_absolute() else (RAIZ / caminho)


def sha256_arquivo(caminho: Path) -> str:
    digest = hashlib.sha256()
    with caminho.open("rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1024 * 1024), b""):
            digest.update(bloco)
    return digest.hexdigest()


def escrever_json(caminho: Path, conteudo: dict) -> None:
    if caminho.name in PROTEGIDOS:
        raise SystemExit(f"Recusando sobrescrever arquivo protegido: {caminho.name}")
    caminho.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(conteudo, ensure_ascii=False, indent=1)
    with caminho.open("w", encoding="utf-8", newline="\n") as arquivo:
        arquivo.write(texto + "\n")


def carregar_base(caminho: Path) -> tuple[dict, list[dict]]:
    if not caminho.exists():
        raise SystemExit(f"Entrada nao encontrada: {caminho}")
    with caminho.open("r", encoding="utf-8") as arquivo:
        base = json.load(arquivo)
    registros = base.get("registros")
    if not isinstance(registros, list):
        raise SystemExit("Estrutura invalida: chave 'registros' ausente.")
    if len(registros) != REGISTROS_ESPERADOS:
        raise SystemExit(
            f"Esperados {REGISTROS_ESPERADOS} registros, encontrados {len(registros)}."
        )
    if len({r.get("id_registro") for r in registros}) != len(registros):
        raise SystemExit("IDs duplicados na entrada.")
    obrigatorios = {"id_registro", "produto_ref", "comentario_limpo",
                    "analise_sentimento", "apto_para_analise"}
    faltando = obrigatorios - set(registros[0])
    if faltando:
        raise SystemExit(f"Campos obrigatorios ausentes: {sorted(faltando)}")
    return base, registros


def montar_base(meta: dict, saida: list[dict]) -> dict:
    entradas = _entradas(saida)
    return {
        "schema_version": meta.get("schema_version", 1),
        "etapa": "4_absa",
        "gerado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        "base_origem": "dados/dados_tratados/base_sentimentos.json",
        "metodo": METODO,
        "metodo_base": METODO_BASE,
        "total_registros": len(saida),
        "distribuicao_sentimento_aspectos": _distribuicao(entradas),
        "cobertura": {
            "registros_com_algum_aspecto": sum(
                1 for r in saida if r.get("analise_aspectos")
            ),
            "total_mencoes": len(entradas),
        },
        "observacoes": [
            "Campos das Etapas 2 e 3 preservados; analise adicionada em analise_aspectos.",
            "Nenhum registro excluido.",
            "Confianca e heuristica, nao probabilidade calibrada.",
            "comentario_original, comentario_limpo e analise_sentimento nao foram alterados.",
        ],
        "registros": saida,
    }


def imprimir_resumo(relatorio: dict) -> None:
    cobertura = relatorio["cobertura"]
    print("\nEtapa 4 - ABSA (analise por aspecto)")
    print(f"  registros: {relatorio['total_registros']}")
    print(f"  com algum aspecto: {cobertura['registros_com_algum_aspecto']} "
          f"({cobertura['taxa_cobertura']:.2%})")
    print(f"  mencoes: {cobertura['total_mencoes']} | "
          f"aspectos distintos: {cobertura['aspectos_distintos']}")
    print("  sentimento dos aspectos: " + ", ".join(
        f"{classe}={qtd}" for classe, qtd in relatorio["distribuicao"].items()
    ))
    print("  tipos de mencao: " + ", ".join(
        f"{tipo}={qtd}" for tipo, qtd in relatorio["tipos_mencao"].items()
    ))
    print("  entradas por tipo: " + ", ".join(
        f"{tipo}={qtd}"
        for tipo, qtd in relatorio["entradas_por_tipo_mencao"].items()
    ))
    print("  por produto:")
    for produto, dados in relatorio["por_produto"].items():
        print(f"    {produto}: {dados['registros_com_aspectos']}/"
              f"{dados['registros']} registros, {dados['total_mencoes']} mencoes")
    comparacao = relatorio["comparacao_sentimento_geral"]
    print(f"  concordancia com sentimento geral: "
          f"{comparacao['taxa_concordancia']:.2%} "
          f"({comparacao['registros_comparaveis']} registros comparaveis)")


def imprimir_validacao(validacao: dict) -> None:
    print(f"\nValidacao: {validacao['total_checks']} checks, "
          f"{validacao['falhas_criticas']} falhas criticas -> "
          f"{'OK' if validacao['aprovado'] else 'FALHOU'}")
    for check in validacao["checks"]:
        marca = "OK " if check["ok"] else "FALHA"
        print(f"  [{marca}] {check['nome']}: {check['detalhe']}")


def verificar() -> int:
    if not SAIDA.exists() or not RELATORIO.exists():
        print("Saidas da Etapa 4 ausentes. Execute o modulo sem --verificar.")
        return 1
    with SAIDA.open("r", encoding="utf-8") as arquivo:
        base_saida = json.load(arquivo)
    with RELATORIO.open("r", encoding="utf-8") as arquivo:
        relatorio = json.load(arquivo)
    _, entrada = carregar_base(ENTRADA)
    saida = base_saida.get("registros", [])
    hash_relatorio = (relatorio.get("hash_base_origem")
                      or (relatorio.get("validacao") or {}).get("hash_entrada"))
    hash_atual = sha256_arquivo(ENTRADA)
    validacao = validar(entrada, saida, hash_relatorio or hash_atual, hash_atual)
    if hash_relatorio and hash_relatorio != hash_atual:
        validacao["checks"].append({
            "nome": "hash_da_entrada_confere_com_relatorio",
            "ok": False,
            "critico": True,
            "detalhe": "base_sentimentos.json mudou desde a geracao",
        })
        validacao["total_checks"] += 1
        validacao["falhas_criticas"] += 1
        validacao["aprovado"] = False
    imprimir_validacao(validacao)
    return 0 if validacao["aprovado"] else 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--verificar" in argv:
        return verificar()

    meta, entrada = carregar_base(ENTRADA)
    hash_antes = sha256_arquivo(ENTRADA)
    saida = analisar_registros(entrada)
    validacao = validar(entrada, saida, hash_antes)
    if not validacao["aprovado"]:
        imprimir_validacao(validacao)
        print("\nGeracao abortada: ha falhas criticas de validacao.")
        return 1

    escrever_json(SAIDA, montar_base(meta, saida))
    relatorio = montar_relatorio(saida, validacao, hash_antes)
    escrever_json(RELATORIO, relatorio)
    imprimir_resumo(relatorio)
    imprimir_validacao(validacao)
    print(f"\nSaidas: {SAIDA.relative_to(RAIZ)} | "
          f"{RELATORIO.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
