#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Etapa 3 - Analise de sentimentos (baseline lexical para portugues brasileiro).

Le a base tratada da Etapa 2 (dados/dados_tratados/base_avaliacoes.json),
classifica cada avaliacao em positivo/negativo/neutro/indeterminado e grava:

    dados/dados_tratados/base_sentimentos.json
    dados/dados_tratados/relatorio_sentimentos.json

Metodo:
- baseline lexical deterministico, sem aprendizado de maquina e sem rede;
- lexico PT-BR com termos e expressoes de polaridade, incluindo girias de
  avaliacao de produto ("top", "deixa a desejar", "custo-beneficio");
- negacao (janela de 4 palavras), intensificadores, atenuadores, diminutivos
  lexicalizados e superlativos;
- peso maior para a oracao posterior a conectivos adversativos ("mas",
  "porem", "so que", "por outro lado"), que costuma carregar a conclusao do
  avaliador;
- emojis com polaridade explicita (emojis ambiguos recebem peso zero);
- ausencia de recurso citado no anuncio ("sem cancelamento de ruido",
  "nao veio o cabo") tratada como evidencia negativa;
- pontuacao normalizada em [-1, 1] e confianca heuristica (nao calibrada).

Garantias:
- nenhum registro e excluido; comentarios vazios/sem simbolos recebem
  classificacao "indeterminado" com justificativa;
- todos os campos da Etapa 2 sao preservados; a analise e adicionada na
  chave "analise_sentimento";
- a base de entrada, os oito JSONs originais, o backup, o manifesto, a base
  bruta unificada e o catalogo sao apenas lidos.

Uso:
    python processamento/analise_sentimentos.py
    python processamento/analise_sentimentos.py --entrada ... --saida ...

Saidas:
    base_sentimentos.json      avaliacoes + analise_sentimento
    relatorio_sentimentos.json metodo, distribuicoes, metricas e validacao
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

RAIZ = Path(__file__).resolve().parents[1]
DIR_DADOS = RAIZ / "dados"
DIR_TRATADOS = DIR_DADOS / "dados_tratados"
DIR_AVALIACOES = DIR_DADOS / "avaliacoes"
DIR_BACKUP = DIR_DADOS / "_backup_originais"
MANIFESTO = DIR_DADOS / "manifesto_originais.json"

ENTRADA = DIR_TRATADOS / "base_avaliacoes.json"
SAIDA = DIR_TRATADOS / "base_sentimentos.json"
RELATORIO = DIR_TRATADOS / "relatorio_sentimentos.json"

REGISTROS_ESPERADOS = 1071
ARQUIVOS_ORIGINAIS_ESPERADOS = 8
METODO = "lexical_ptbr_v1"

# Saidas que nunca podem ser sobrescritas por este modulo.
PROTEGIDOS = {
    "base_bruta_unificada.json",
    "base_avaliacoes.json",
    "relatorio_qualidade.json",
    "relatorio_integracao.json",
    "produtos.json",
    "manifesto_originais.json",
}

CLASSES = ("positivo", "negativo", "neutro", "indeterminado")
CLASSES_REFERENCIA = ("negativo", "neutro", "positivo")

# ---------------------------------------------------------------------------
# Parametros do classificador (documentados no relatorio)
# ---------------------------------------------------------------------------
LIMIAR_POLARIDADE = 0.18     # |score| a partir do qual ha polaridade definida
MIN_EVIDENCIA = 0.6          # massa minima de evidencias para sair de indeterminado
ENCOLHIMENTO = 1.5           # suaviza o score quando ha pouca evidencia
JANELA_NEGACAO = 4           # palavras antes do termo em que a negacao age
JANELA_AUSENCIA = 4          # palavras antes de um recurso para marcar ausencia
FATOR_NEGACAO = -0.70        # inversao atenuada (litotes)
PESO_CLAUSULA_ANTERIOR = 0.75
PESO_CLAUSULA_FINAL = 1.35
PESO_AUSENCIA = -1.10
MISTO_MINIMO = 1.0           # polaridade minima de cada lado para "misto"
AMBIGUIDADE_NET = 0.50       # |net| abaixo disso com evidencias = ambiguo
MAX_EVIDENCIAS_SAIDA = 12

# ---------------------------------------------------------------------------
# Emojis
# ---------------------------------------------------------------------------
FAIXAS_EMOJI = (
    "\U0001F000-\U0001F0FF"
    "\U0001F100-\U0001F1FF"
    "\U0001F200-\U0001F2FF"
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F650-\U0001F67F"
    "\U0001F680-\U0001F6FF"
    "\U0001F700-\U0001F77F"
    "\U0001F780-\U0001F7FF"
    "\U0001F800-\U0001F8FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\u2600-\u26FF\u2700-\u27BF\u2B00-\u2BFF"
    "\u3030\u303D\u3297\u3299"
    "\u203C\u2049\u2139\u24C2\u25AA\u25AB\u25B6\u25C0\u25FB-\u25FE"
    "\u2934\u2935\u2B05-\u2B07"
)
RE_EMOJI = re.compile("[" + FAIXAS_EMOJI + "]")

# Apenas emojis com polaridade clara no contexto de avaliacao de produto.
# Emojis ambiguos (choro, tedio, termometro) e simbolos graficos (estrelas,
# tons de pele, icones de produto) ficam com peso zero e nao influenciam.
EMOJIS_POLARIDADE = {
    "\U0001F60D": 1.0,   # 😍
    "\U0001F970": 1.0,   # 🥰
    "\U0001F929": 1.0,   # 🤩
    "\U0001F63B": 1.0,   # 😻
    "\U0001F973": 0.9,   # 🥳
    "\U0001F4AF": 0.9,   # 💯
    "\u2764": 0.8,       # ❤ (tambem cobre ❤️ apos a Etapa 2)
    "\U0001F496": 0.8,   # 💖
    "\U0001F49C": 0.7,   # 💜
    "\U0001F498": 0.7,   # 💘
    "\U0001F90D": 0.6,   # 🤍
    "\U0001F90E": 0.6,   # 🤎
    "\U0001F60A": 0.8,   # 😊
    "\U0001F642": 0.5,   # 🙂
    "\u263A": 0.6,       # ☺
    "\U0001F601": 0.8,   # 😁
    "\U0001F609": 0.5,   # 😉
    "\U0001F604": 0.8,   # 😄
    "\U0001F603": 0.8,   # 😃
    "\U0001F44D": 0.8,   # 👍
    "\U0001F44F": 0.7,   # 👏
    "\U0001F64C": 0.7,   # 🙌
    "\U0001F917": 0.8,   # 🤗
    "\U0001F44C": 0.7,   # 👌
    "\U0001F64F": 0.5,   # 🙏
    "\u270C": 0.5,       # ✌
    "\U0001F92D": 0.3,   # 🤭
    "\U0001F605": 0.2,   # 😅
    "\u2705": 0.4,       # ✅
    "\U0001F44E": -1.0,  # 👎
    "\U0001F621": -1.0,  # 😡
    "\U0001F620": -1.0,  # 😠
    "\U0001F61E": -0.8,  # 😞
    "\U0001F614": -0.8,  # 😔
    "\U0001F615": -0.6,  # 😕
    "\U0001F641": -0.6,  # 🙁
    "\u2639": -0.7,      # ☹
    "\U0001F622": -0.5,  # 😢
    "\U0001F624": -0.6,  # 😤
    "\U0001F92C": -1.2,  # 🤬
    "\u274C": -0.7,      # ❌
    "\U0001F4B8": -0.4,  # 💸 (preco alto)
    "\U0001F321": -0.4,  # 🌡 (aquecimento)
}

# ---------------------------------------------------------------------------
# Marcadores gramaticais
# ---------------------------------------------------------------------------
NEGADORES = {
    "nao", "nunca", "jamais", "nem", "sem", "nada", "ninguem",
    "nenhum", "nenhuma", "nenhuns", "nenhumas", "tampouco", "sequer",
    "exceto", "carece",
}
# "nada" raramente nega o que vem depois ("do nada", "nada de especial");
# por isso ele nao atua como negador de janela, apenas impede a inversao
# quando o proprio termo comeca por ele.
NEGADORES_ATIVOS = NEGADORES - {"nada"}

INTENSIFICADORES = {
    "muito": 1.30, "muita": 1.30, "muitos": 1.30, "muitas": 1.30,
    "mt": 1.30, "mtt": 1.30,
    "super": 1.50, "mega": 1.50, "ultra": 1.50, "hiper": 1.50,
    "extremamente": 1.50, "incrivelmente": 1.50, "absurdamente": 1.50,
    "muitissimo": 1.60, "muitissima": 1.60,
    "demais": 1.50, "bastante": 1.35, "realmente": 1.25,
    "totalmente": 1.30, "completamente": 1.30, "perfeitamente": 1.20,
    "tao": 1.30, "tanto": 1.25, "bem": 1.15,
}

ATENUADORES = {
    "pouco": 0.60, "pouca": 0.60, "poucos": 0.60, "poucas": 0.60,
    "meio": 0.60, "ligeiramente": 0.60, "relativamente": 0.65,
    "quase": 0.70, "talvez": 0.80, "as": 1.0,
}

# "Pouco confortavel" inverte o elogio; "quase perfeito" apenas atenua.
INVERSORES = {"pouco", "pouca", "poucos", "poucas"}

# Conectivos que separam oracoes; a posterior recebe mais peso.
CONTRASTES_SIMPLES = {
    "mas", "porem", "contudo", "entretanto", "todavia", "embora",
    "apesar", "exceto",
}
CONTRASTES_COMPOSTOS = (
    (("no", "entanto"), 2),
    (("por", "outro", "lado"), 3),
    (("so", "que"), 2),
    (("so", "q"), 2),
    (("mesmo", "assim"), 2),
    (("ainda", "que"), 2),
    (("do", "contrario"), 2),
    (("em", "compensacao"), 2),
    (("porém",), 1),
)

# Recursos cuja ausencia e reclamacao frequente em avaliacao de produto.
RE_RECURSO = re.compile(
    r"\b(?:cancelamento\s+de\s+ruidos?|anc|carregador|cabo|"
    r"leitor\s+de\s+(?:digital|impressao|biometria)|leitor\s+digital|"
    r"entrada\s+p2|case|capa|pelicula|manual|nota\s+fiscal|garantia|"
    r"controle|adaptador|fonte|espuma|bolha|protecao|bolsa)\b"
)
MARCADORES_AUSENCIA = {"nao", "nunca", "nem", "sem", "falta", "faltou",
                       "faltando", "ausencia", "carece"}

# ---------------------------------------------------------------------------
# Lexico PT-BR
# ---------------------------------------------------------------------------
# (categoria, padrao_regex, peso). Padroes sao aplicados sobre o texto sem
# acento e em minusculas; \b funciona porque so restam letras, numeros e
# pontuacao. Peso positivo = positivo; negativo = negativo; categoria
# "neutro" apenas marca evidencia sem empurrar a polaridade.
LEXICO: list[tuple[str, str, float]] = [
    # --- positivos fortes ---
    ("positivo", r"excelentes?", 1.6),
    ("positivo", r"otim(?:o|a|os|as)", 1.4),
    ("positivo", r"perfe(?:i|ei)to|perfe(?:i|ei)ta|perfe(?:i|ei)tos|perfe(?:i|ei)t(?:i|e)nhos?", 1.6),
    ("positivo", r"maravilhos(?:o|a|os|as)", 1.6),
    ("positivo", r"incrive(?:l|is)", 1.5),
    ("positivo", r"sensacional|sensacionais", 1.6),
    ("positivo", r"espetacular|espetaculares", 1.6),
    ("positivo", r"fantastic(?:o|a)", 1.5),
    ("positivo", r"excepcional|excepcionais", 1.5),
    ("positivo", r"extraordinari(?:o|a)", 1.4),
    ("positivo", r"impecavel|impecaveis", 1.5),
    ("positivo", r"surreal", 1.2),
    ("positivo", r"\btop\b", 1.2),
    ("positivo", r"\bshow\b", 1.0),
    ("positivo", r"nota\s+10", 1.3),
    ("positivo", r"amei|amamos|amando|amo\b", 1.5),
    ("positivo", r"adorei|adorando", 1.5),
    ("positivo", r"apaixonad(?:o|a|os|as)", 1.3),
    ("positivo", r"encantad(?:o|a|os|as)", 1.3),
    ("positivo", r"satisfeit(?:o|a|os|as)", 1.2),
    ("positivo", r"satisfatori(?:o|a)", 1.2),
    ("positivo", r"feliz|felizes", 1.1),
    ("positivo", r"contente|contentes", 1.1),
    ("positivo", r"empolgad(?:o|a|os|as)", 1.1),
    ("positivo", r"sonho\s+realizado", 1.3),
    ("positivo", r"conquista", 0.7),
    ("positivo", r"recomend(?:o|aria|ado|ada|ados|adas|avel|aveis)", 1.2),
    ("positivo", r"\bindico\b", 1.0),
    ("positivo", r"aprovad(?:o|a|os|as)", 1.0),
    ("positivo", r"vale\s+(?:muito\s+)?a\s+pena", 1.2),
    ("positivo", r"valeu\s+(?:muito\s+)?a\s+pena", 1.2),
    ("positivo", r"vale\s+cada\s+centavo", 1.4),
    ("positivo", r"valeu\s+cada\s+centavo", 1.4),
    ("positivo", r"custo\s+(?:x\s+)?beneficio", 1.1),
    ("positivo", r"bom\s+custo", 1.0),
    ("positivo", r"preco\s+(?:bom|otimo|excelente)", 1.0),
    # --- positivos medios ---
    ("positivo", r"\bbom\b|\bbons\b", 1.0),
    ("positivo", r"\bbem\s+avaliado\b", 0.9),
    ("positivo", r"\bboa\b|\bboas\b", 0.9),
    ("positivo", r"lind(?:o|a|os|as)", 1.2),
    ("positivo", r"lindissim(?:o|a)", 1.5),
    ("positivo", r"bonit(?:o|a|os|as)", 1.0),
    ("positivo", r"bonitinho|bonitinha", 0.8),
    ("positivo", r"elegante|elegantes", 0.9),
    ("positivo", r"charmoso|charmosa", 0.9),
    ("positivo", r"rapid(?:o|a|os|as)|rapidinho|rapidinha", 0.8),
    ("positivo", r"agil|ageis", 0.7),
    ("positivo", r"veloz|velozes", 0.7),
    ("positivo", r"confortavel|confortaveis|confortavelzinho", 1.1),
    ("positivo", r"\bconforto\b", 0.8),
    ("positivo", r"macio|macia|macios|macias", 0.8),
    ("positivo", r"leve|leves|levinho|levinha", 0.9),
    ("positivo", r"potente|potentes", 0.9),
    ("positivo", r"nitid(?:o|a)", 0.8),
    ("positivo", r"resistente|resistentes", 0.7),
    ("positivo", r"durabilidade|duravel|duraveis", 0.7),
    ("positivo", r"dura\s+bastante|bateria\s+dura|dura\s+o\s+dia", 1.0),
    ("positivo", r"autonomia", 0.5),
    ("positivo", r"veda\s+bem|vedacao", 0.7),
    ("positivo", r"isolamento", 0.4),
    ("positivo", r"fluid(?:o|a)", 0.8),
    ("positivo", r"funciona|funcionam|funcionando|funcionou", 0.9),
    ("positivo", r"atendeu|atende|atendem", 0.9),
    ("positivo", r"correspondeu|corresponde", 0.9),
    ("positivo", r"\bconforme\b", 0.5),
    ("positivo", r"certinho|certinha|tudo\s+certo|deu\s+certo", 0.9),
    ("positivo", r"tudo\s+ok", 0.6),
    ("positivo", r"chegou\s+antes|antes\s+do\s+prazo", 1.0),
    ("positivo", r"dentro\s+do\s+prazo|no\s+prazo", 0.6),
    ("positivo", r"entrega\s+rapida", 0.9),
    ("positivo", r"bem\s+embalad(?:o|a|os|as)", 0.9),
    ("positivo", r"bem\s+acondicionad(?:o|a)", 0.8),
    ("positivo", r"lacrad(?:o|a|os|as)", 0.6),
    ("positivo", r"original|originais", 0.5),
    ("positivo", r"zero(?:ado)?\b", 0.3),
    ("positivo", r"cumpre|compromisso", 0.7),
    ("positivo", r"superou|superando", 1.2),
    ("positivo", r"surpreendeu|surpreendido|surpresa\s+positiva", 1.0),
    ("positivo", r"acima\s+do\s+esperado|acima\s+das\s+expectativas", 1.2),
    ("positivo", r"atendeu\s+as\s+expectativas", 1.2),
    ("positivo", r"esperava\s+menos", 0.6),
    ("positivo", r"compraria\s+(?:de\s+novo|novamente)", 1.2),
    ("positivo", r"comprar\s+sem\s+medo", 1.0),
    ("positivo", r"recomendo\s+a\s+compra", 1.3),
    ("positivo", r"gostei|gostando|gosto", 1.0),
    ("positivo", r"gostei\s+muito", 1.3),
    ("positivo", r"otima\s+escolha|boa\s+escolha", 1.2),
    ("positivo", r"otima\s+aquisicao|boa\s+aquisicao", 1.1),
    ("positivo", r"melhor", 0.8),
    ("positivo", r"fidelidade", 0.5),
    ("positivo", r"brilho", 0.4),
    ("positivo", r"resolucao", 0.4),
    ("positivo", r"moderno|moderna", 0.6),
    ("positivo", r"premium", 0.5),
    # --- positivos complementares (expressoes frequentes nas avaliacoes) ---
    ("positivo", r"ador(?:ou|aram|amos|o|ei)", 1.4),
    ("positivo", r"curtindo|curti|curtir", 1.0),
    ("positivo", r"intacto|intacta|intactos|intactas", 0.9),
    ("positivo", r"maravilha|maravilhas", 1.2),
    ("positivo", r"sem\s+palavras", 1.0),
    ("positivo", r"direitinho|direitinha", 0.8),
    ("positivo", r"tudo\s+de\s+acordo", 0.8),
    ("positivo", r"tudo\s+conforme|conforme\s+(?:o\s+)?anuncio|conforme\s+descrito|como\s+descrito", 0.9),
    ("positivo", r"entrega\s+(?:tudo\s+)?(?:o\s+que\s+)?promete", 1.0),
    ("positivo", r"era\s+o\s+que\s+eu\s+queria|o\s+que\s+eu\s+queria", 0.9),
    ("positivo", r"superior(?:es)?", 0.3),
    ("positivo", r"confiavel|confiaveis|confianca", 0.7),
    ("positivo", r"\bjoia\b|\bjoias\b", 0.8),
    ("positivo", r"\bluxo\b", 0.7),
    ("positivo", r"espectacular|espectaculares", 1.5),
    ("positivo", r"nota\s*10|10\s*/\s*10", 1.3),
    ("positivo", r"nao\s+me\s+arrepend(?:i|o)", 1.0),
    ("positivo", r"com\s+confianca", 1.0),
    ("positivo", r"recomendavel|recomendaveis", 1.0),
    ("positivo", r"qualidade\s+absurda|absurdo\s+de\s+boa", 1.3),
    ("positivo", r"alta\s+qualidade|otima\s+qualidade|qualidade\s+excelente", 1.0),
    ("positivo", r"bem\s+completo|bem\s+completa", 0.7),
    ("positivo", r"sem\s+medo", 0.9),
    ("positivo", r"nao\s+tenho\s+o\s+que\s+reclamar|nada\s+a\s+reclamar", 1.0),
    ("positivo", r"pelo\s+preco\s+vale|preco\s+vale", 0.8),
    ("positivo", r"em\s+perfeitas\s+condicoes|perfeitas\s+condicoes", 1.0),
    ("positivo", r"perfeitamente", 1.0),
    ("positivo", r"tamanho\s+ideal", 0.8),
    ("positivo", r"so\s+alegria", 1.2),
    ("positivo", r"n\s+tem\s+erro|nao\s+tem\s+erro", 1.0),
    ("positivo", r"amou|amaram|amamos", 1.4),
    ("positivo", r"e\s+garantia|\bgarantia\b", 0.6),
    ("positivo", r"sou\s+fa|fa\s+da\s+marca", 0.8),
    ("positivo", r"qualidade\s+superior|som\s+superior", 1.0),
    ("positivo", r"tela\s+grande|tela\s+boa", 0.6),
    ("positivo", r"iluminad[ao]|brilho\s+intenso", 0.5),
    # --- neutros (evidencia sem polaridade) ---
    ("neutro", r"\bok\b|\bokay\b", 0.0),
    ("neutro", r"razoavel|razoaveis", 0.0),
    ("neutro", r"mediano|mediana", 0.0),
    ("neutro", r"\bnormal\b|\bnormais\b", 0.0),
    ("neutro", r"aceitavel|aceitaveis", 0.0),
    ("neutro", r"dentro\s+da\s+media", 0.0),
    ("neutro", r"padrao\b", 0.0),
    # --- negativos fortes ---
    ("negativo", r"ruim|ruins", 1.4),
    ("negativo", r"pessim(?:o|a|os|as)", 1.8),
    ("negativo", r"horrivel|horriveis", 1.8),
    ("negativo", r"terrivel|terriveis", 1.6),
    ("negativo", r"\blixo\b", 1.8),
    ("negativo", r"porcaria", 1.8),
    ("negativo", r"decepcionad(?:o|a|os|as)|decepcionante|decepcao", 1.5),
    ("negativo", r"decepcionou|decepcionaram|decepcionar|decepciona|decepcionam|decepcionei", 1.5),
    ("negativo", r"frustrad(?:o|a|os|as)", 1.3),
    ("negativo", r"chatead(?:o|a|os|as)", 1.2),
    ("negativo", r"arrepend(?:i|id[oa]|idos|idas|er)", 1.4),
    ("negativo", r"defeito|defeitos|defeituos[oa]", 1.4),
    ("negativo", r"problema|problemas", 1.1),
    ("negativo", r"falha|falhas|falhando|falhou|falhar", 1.0),
    ("negativo", r"nao\s+funciona|nao\s+funcionou|parou\s+de\s+funcionar|deixou\s+de\s+funcionar", 1.8),
    ("negativo", r"quebrou|quebrad[oa]|estragou|estragad[oa]", 1.4),
    ("negativo", r"devoly?i|devolver|devolucao|devolvid[oa]", 0.8),
    ("negativo", r"atraso|atrasou|atrasad[oa]|atrasaram", 0.8),
    ("negativo", r"enganos[oa]|propaganda\s+enganosa|fui\s+enganad[oa]|me\s+senti\s+enganad[oa]", 1.6),
    ("negativo", r"\berrad[oa]\b|cor\s+errada|veio\s+errado|produto\s+errado", 1.1),
    ("negativo", r"desconfortavel|desconfortaveis|desconforto", 1.3),
    ("negativo", r"incomod(?:o|a|ada|ado|ando)", 0.8),
    ("negativo", r"apertad[oa]|\baperta\b", 0.7),
    ("negativo", r"machuca|machucando|machucou", 1.1),
    ("negativo", r"frac[oa]|fracos|fracas|fraquinho|fraquinha", 0.9),
    ("negativo", r"(?:volume|som|audio)\s+(?:e\s+)?(?:muito\s+|bem\s+|meio\s+|tao\s+)?baix[oa]|som\s+baixinho", 1.1),
    ("negativo", r"graves?\s+(?:fracos?|baixos?|ausentes?)|pouco\s+grave", 1.1),
    ("negativo", r"faltando|faltou|faltam|incompleto|incompleta", 0.9),
    ("negativo", r"caro|caros|carissima|carissimo", 0.6),
    ("negativo", r"muito\s+caro", 0.9),
    ("negativo", r"demorou|demoraram|demora\s+na\s+entrega", 0.7),
    ("negativo", r"avariad[oa]|amassad[oa]|violad[oa]|rasgad[oa]", 0.9),
    ("negativo", r"riscad[oa]|arranhad[oa]", 0.9),
    ("negativo", r"travando|travou|travamento|travamentos|\btrava\b", 0.9),
    ("negativo", r"lento|lenta|lentos|lentas|lerd[oa]", 1.0),
    ("negativo", r"esquentando|esquentou|esquenta|superaquecimento", 0.8),
    ("negativo", r"desconecta|desconectando|desconectou|cai\s+a\s+conexao", 1.1),
    ("negativo", r"cortando|picotando|chiado|estalando|estalos", 0.9),
    ("negativo", r"\bdelay\b|\bdelei\b", 0.8),
    ("negativo", r"fedido|fedor|cheiro\s+ruim", 1.1),
    ("negativo", r"vazamento|vazando|vazou", 1.2),
    ("negativo", r"\bpena\b|que\s+pena|uma\s+pena", 0.7),
    ("negativo", r"infelizmente", 0.5),
    ("negativo", r"poderia\s+ser\s+melhor|esperava\s+mais|deix(?:a|ou|am)\s+a\s+desejar|abaixo\s+do\s+esperado|abaixo\s+das\s+expectativas", 1.2),
    ("negativo", r"nao\s+recomendo|nao\s+indico|nao\s+compraria|nao\s+compraria\s+novamente", 1.5),
    ("negativo", r"nao\s+gostei|nao\s+curti", 1.4),
    ("negativo", r"nao\s+vale\s+a\s+pena", 1.3),
    ("negativo", r"nao\s+atendeu|nao\s+atende", 1.2),
    ("negativo", r"placa\s+solta|\bsolt[oa]\b", 0.6),
    ("negativo", r"descasca|descascando|descascou", 0.9),
    ("negativo", r"froux[oa]|folgad[oa]", 0.8),
    ("negativo", r"pesad[oa]|pesados|pesadas", 0.6),
    ("negativo", r"fei[oa]|feios|feias", 1.1),
    ("negativo", r"mal\s+embalad[oa]|mal\s+acondicionad[oa]", 1.0),
    ("negativo", r"nada\s+de\s+(?:muito\s+)?especial", 0.8),
    ("negativo", r"nao\s+tem\s+nada\s+demais", 0.5),
    ("negativo", r"nao\s+sei\s+se\s+e\s+original|sera\s+que\s+e\s+original", 0.8),
    # --- negativos complementares (expressoes frequentes nas avaliacoes) ---
    ("negativo", r"inferior(?:es)?", 0.9),
    ("negativo", r"curto\s+alcance", 0.9),
    ("negativo", r"\bmoles?\b", 0.4),
    ("negativo", r"(?:fica|ficava|sempre)\s+caindo|\bcaindo\b", 0.6),
    ("negativo", r"nao\s+indicaria|nao\s+recomendaria", 1.4),
    ("negativo", r"(?:som|audio|volume)\s+(?:muito\s+|bem\s+|meio\s+|tao\s+)?baix[oa]", 1.1),
    ("negativo", r"(?:som|audio|grave|graves)\s+(?:muito\s+|bem\s+)?frac[oa]s?", 1.0),
    ("negativo", r"desencaixad[oa]|desencaixe", 0.9),
    ("negativo", r"sem\s+estar\s+lacrad[oa]|nao\s+lacrad[oa]|caixa\s+violada|embalagem\s+violada", 0.9),
    ("negativo", r"perde\s+(?:a\s+)?qualidade|perda\s+de\s+qualidade|perde\s+a\s+vedacao", 0.9),
    ("negativo", r"despedacar|despedacando|despedacou", 1.0),
    ("negativo", r"bateria\s+dura\s+(?:pouco|menos)", 1.0),
    ("negativo", r"dura\s+(?:pouco|menos)", 0.8),
    ("negativo", r"nao\s+passa\s+confianca", 0.9),
    ("negativo", r"\bchato\b|\bchata\b", 0.7),
    ("negativo", r"cobram\s+mais\s+caro", 0.7),
    ("negativo", r"deixou\s+de\s+acompanhar|deixou\s+de\s+vir", 0.8),
    ("negativo", r"deveria\s+ser\s+melhor", 1.1),
    ("negativo", r"regresso\s+pra\s+marca|um\s+regresso", 0.6),
    ("negativo", r"(?:muito|muita)\s+baix[oa]", 0.8),
    ("negativo", r"nao\s+tem\s+como\s+aumentar", 0.7),
    ("negativo", r"nao\s+dura\s+(?:muito|bastante|o\s+dia)", 1.0),
    ("negativo", r"durasse\s+mais|dure\s+mais", 0.7),
    ("negativo", r"tamanho\s+(?:e\s+)?pequen[oa]|tela\s+pequena", 0.7),
]

# ---------------------------------------------------------------------------
# Tokenizacao
# ---------------------------------------------------------------------------
class Token(NamedTuple):
    texto: str
    norm: str
    tipo: str          # palavra | numero | pontuacao | emoji
    inicio: int
    fim: int


RE_TOKEN = re.compile(
    "([" + FAIXAS_EMOJI + "])"
    r"|([^\W\d_]+)"
    r"|(\d+(?:[.,]\d+)?)"
    r"|(\S)",
    re.UNICODE,
)
RE_LETRA = re.compile(r"[^\W\d_]", re.UNICODE)
RE_ESPACOS = re.compile(r"\s+")

HIFENS = {"-", "\u2013", "\u2014", "'", "\u2019"}


def sem_acento(conteudo: str) -> str:
    """Remove diacriticos sem alterar o restante do texto."""
    decomposto = unicodedata.normalize("NFKD", conteudo)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def normalizar_busca(conteudo: str) -> str:
    return re.sub(r"\s+", " ", sem_acento(conteudo).casefold()).strip()


# Alguns comentarios chegam com palavras coladas ("bomSom", "LindoTamanho").
# A separacao vale apenas para a analise e exige duas letras minusculas antes
# da maiuscula, para nao quebrar marcas como "iPhone" ou "JBL".
RE_CONCATENACAO = re.compile(
    r"(?<=[a-z\u00e0-\u00ff]{2})(?=[A-Z\u00c0-\u00dd])"
)


def separar_concatenacoes(conteudo: str) -> str:
    return RE_CONCATENACAO.sub(" ", conteudo)


def tokenizar(conteudo: str) -> list[Token]:
    tokens: list[Token] = []
    for match in RE_TOKEN.finditer(conteudo):
        emoji, palavra, numero, outro = match.groups()
        if emoji is not None:
            tokens.append(Token(emoji, emoji, "emoji", match.start(), match.end()))
        elif palavra is not None:
            tokens.append(
                Token(palavra, normalizar_busca(palavra), "palavra",
                      match.start(), match.end())
            )
        elif numero is not None:
            tokens.append(Token(numero, numero, "numero", match.start(), match.end()))
        else:
            tokens.append(Token(outro, outro, "pontuacao", match.start(), match.end()))
    return tokens


def _construir_busca(tokens: list[Token]) -> tuple[str, list[tuple[int, int, int]]]:
    """Texto normalizado para regex e mapa (inicio, fim, indice_token)."""
    partes: list[str] = []
    mapa: list[tuple[int, int, int]] = []
    posicao = 0
    for indice, token in enumerate(tokens):
        if token.tipo == "pontuacao" and token.texto in HIFENS:
            continue
        if partes:
            posicao += 1
        inicio = posicao
        partes.append(token.norm)
        posicao = inicio + len(token.norm)
        mapa.append((inicio, posicao, indice))
    return " ".join(partes), mapa


def _tokens_do_match(mapa: list[tuple[int, int, int]], inicio: int,
                     fim: int) -> tuple[int, int] | None:
    if not mapa:
        return None
    inicios = [m[0] for m in mapa]
    i0 = bisect.bisect_right(inicios, inicio) - 1
    i1 = bisect.bisect_left(inicios, fim) - 1
    i0 = max(0, min(i0, len(mapa) - 1))
    i1 = max(i0, min(i1, len(mapa) - 1))
    return mapa[i0][2], mapa[i1][2]


def _clausulas(tokens: list[Token]) -> tuple[list[int], int]:
    """Numera oracoes; conectivos adversativos iniciam nova oracao.

    A pontuacao nao cria oracao por si so: ela apenas encerra a janela de
    negacao (ver _modificadores). Assim, um texto sem contraste recebe peso
    neutro em todas as evidencias, e a oracao posterior a "mas"/"porem"
    recebe o peso de conclusao.
    """
    clausulas = [0] * len(tokens)
    atual = 0
    i = 0
    while i < len(tokens):
        token = tokens[i]
        marcador = False
        if token.tipo == "palavra" and token.norm in CONTRASTES_SIMPLES:
            marcador = True
        else:
            for sequencia, tamanho in CONTRASTES_COMPOSTOS:
                fim = i + tamanho
                if fim <= len(tokens) and all(
                    tokens[i + k].tipo == "palavra"
                    and tokens[i + k].norm == sequencia[k]
                    for k in range(tamanho)
                ):
                    marcador = True
                    break
        if marcador:
            atual += 1
        clausulas[i] = atual
        i += 1
    return clausulas, atual


def _peso_clausula(clausula: int, ultima: int) -> float:
    if clausula == ultima:
        return PESO_CLAUSULA_FINAL if ultima > 0 else 1.0
    return PESO_CLAUSULA_ANTERIOR


def _modificadores(tokens: list[Token], indice: int,
                   clausulas: list[int]) -> dict:
    """Procura negacao/intensificador/atenuador antes do termo."""
    negacao = None
    intensificador = None
    intensidade = 1.0
    atenuador = None
    fator = 1.0
    vistos = 0
    j = indice - 1
    while j >= 0 and vistos < JANELA_NEGACAO:
        token = tokens[j]
        j -= 1
        if token.tipo == "emoji":
            continue
        if token.tipo == "pontuacao":
            # Virgula, ponto, dois-pontos e parenteses encerram o escopo da
            # negacao ("nao tem, propaganda enganosa").
            if token.texto not in {"'", "\u2019"}:
                break
            continue
        if token.tipo != "palavra":
            vistos += 1
            continue
        if token.norm in CONTRASTES_SIMPLES or token.texto.casefold() in {"e", "ou"}:
            break
        if clausulas[j + 1] != clausulas[indice]:
            break
        vistos += 1
        if token.norm in NEGADORES_ATIVOS and negacao is None:
            negacao = token.texto
        elif token.norm in INTENSIFICADORES:
            valor = INTENSIFICADORES[token.norm]
            if valor > intensidade:
                intensidade = valor
                intensificador = token.texto
        elif token.norm in ATENUADORES and token.norm != "as":
            valor = ATENUADORES[token.norm]
            if valor < fator:
                fator = valor
                atenuador = token.texto
    return {
        "negacao": negacao,
        "intensificador": intensificador,
        "intensidade": intensidade if intensificador else 1.0,
        "atenuador": atenuador,
        "fator_atenuacao": fator if atenuador else 1.0,
    }


def _compilar_lexico() -> list[tuple[re.Pattern, float, str, int]]:
    compilado = []
    for categoria, padrao, peso in LEXICO:
        regex = re.compile(r"\b(?:" + padrao + r")\b", re.IGNORECASE)
        tamanho = len(re.findall(r"[a-z0-9]+", padrao)) or 1
        compilado.append((regex, peso, categoria, tamanho))
    # Mais especifico primeiro; em empate, maior peso absoluto.
    compilado.sort(key=lambda item: (-item[3], -abs(item[1])))
    return compilado


LEXICO_COMPILADO = _compilar_lexico()


# ---------------------------------------------------------------------------
# Analise
# ---------------------------------------------------------------------------
def _novo_resultado() -> dict:
    return {
        "classificacao": "indeterminado",
        "score": 0.0,
        "confianca": 0.0,
        "justificativa": "",
        "analisavel": False,
        "motivo_nao_analisado": None,
        "misto": False,
        "ambiguo": False,
        "polaridade_positiva": 0.0,
        "polaridade_negativa": 0.0,
        "qtd_evidencias": 0,
        "evidencias": [],
        "negacoes": [],
        "intensificadores": [],
        "atenuadores": [],
        "emojis": [],
    }


def _confianca(score: float, evidencias: int, misto: bool,
               classificacao: str) -> float:
    forca = min(1.0, abs(score) / 0.65)
    suporte = min(1.0, max(0, evidencias - 1) / 3)
    confianca = 0.40 + 0.35 * forca + 0.20 * suporte
    if misto:
        confianca *= 0.85
    if classificacao == "neutro":
        confianca = min(confianca, 0.55)
    elif classificacao == "indeterminado":
        confianca = min(confianca, 0.25)
    return round(min(0.95, confianca), 2)


def analisar_texto(conteudo: str, idioma: str | None = None) -> dict:
    """Classifica um comentario. Funcao pura e deterministica."""
    resultado = _novo_resultado()
    limpo = separar_concatenacoes((conteudo or "").strip())

    if not limpo:
        resultado["justificativa"] = "Comentario vazio."
        resultado["motivo_nao_analisado"] = "texto_vazio"
        return resultado
    if not RE_LETRA.search(limpo):
        tem_emoji = bool(RE_EMOJI.search(limpo))
        resultado["justificativa"] = (
            "Somente emojis, sem texto analisavel."
            if tem_emoji else "Somente simbolos, sem texto analisavel."
        )
        resultado["motivo_nao_analisado"] = (
            "somente_emojis" if tem_emoji else "apenas_simbolos"
        )
        return resultado
    if idioma == "es":
        resultado["justificativa"] = (
            "Idioma espanhol fora do lexico PT-BR desta versao."
        )
        resultado["motivo_nao_analisado"] = "idioma_nao_suportado"
        return resultado

    tokens = tokenizar(limpo)
    if not tokens:
        resultado["justificativa"] = "Sem tokens analisaveis."
        resultado["motivo_nao_analisado"] = "apenas_simbolos"
        return resultado

    busca, mapa = _construir_busca(tokens)
    clausulas, ultima_clausula = _clausulas(tokens)
    usados: set[int] = set()
    evidencias: list[dict] = []
    negacoes: list[str] = []
    intensificadores: list[str] = []
    atenuadores: list[str] = []
    positivos: list[float] = []
    negativos: list[float] = []
    marcador_neutro = False

    for regex, peso, categoria, _tamanho in LEXICO_COMPILADO:
        for achado in regex.finditer(busca):
            intervalo = _tokens_do_match(mapa, achado.start(), achado.end())
            if intervalo is None:
                continue
            inicio, fim = intervalo
            if any(i in usados for i in range(inicio, fim + 1)):
                continue
            usados.update(range(inicio, fim + 1))
            mod = _modificadores(tokens, inicio, clausulas)
            clausula = clausulas[inicio]
            peso_clausula = _peso_clausula(clausula, ultima_clausula)
            # O sinal vem da categoria; os pesos do lexico sao magnitudes.
            aplicado = (peso if categoria == "positivo" else -peso) * peso_clausula
            if mod["intensificador"]:
                aplicado *= mod["intensidade"]
                if mod["intensificador"] not in intensificadores:
                    intensificadores.append(mod["intensificador"])
            if mod["atenuador"]:
                aplicado *= mod["fator_atenuacao"]
                if mod["atenuador"] not in atenuadores:
                    atenuadores.append(mod["atenuador"])
                if categoria == "positivo" and mod["atenuador"] in INVERSORES:
                    aplicado = -abs(aplicado)
            # Negacao nao se aplica quando o proprio termo ja e negativo
            # ("nada de especial", "nao gostei", "sem palavras").
            negado = bool(mod["negacao"]) and tokens[inicio].norm not in NEGADORES
            if negado:
                aplicado *= FATOR_NEGACAO
                if mod["negacao"] not in negacoes:
                    negacoes.append(mod["negacao"])

            termo = limpo[tokens[inicio].inicio:tokens[fim].fim]
            if categoria == "neutro":
                marcador_neutro = True
            elif aplicado > 0:
                positivos.append(aplicado)
            else:
                negativos.append(-aplicado)

            evidencias.append({
                "termo": termo[:60],
                "peso_base": round(peso, 2),
                "peso_aplicado": round(aplicado, 3),
                "categoria": categoria,
                "negado": negado,
                "intensificador": mod["intensificador"],
                "atenuador": mod["atenuador"],
                "clausula": clausula,
            })

    # Ausencia de recurso citado no anuncio.
    for achado in RE_RECURSO.finditer(busca):
        intervalo = _tokens_do_match(mapa, achado.start(), achado.end())
        if intervalo is None:
            continue
        inicio, fim = intervalo
        if any(i in usados for i in range(inicio, fim + 1)):
            continue
        mod = _modificadores(tokens, inicio, clausulas)
        marcador = None
        j = inicio - 1
        vistos = 0
        while j >= 0 and vistos < JANELA_AUSENCIA:
            token = tokens[j]
            j -= 1
            if token.tipo == "pontuacao":
                if token.texto not in {"'", "\u2019"}:
                    break
                continue
            if token.tipo != "palavra":
                continue
            if clausulas[j + 1] != clausulas[inicio]:
                break
            if token.norm in MARCADORES_AUSENCIA:
                marcador = token.texto
                break
            vistos += 1
        if marcador is None and mod["negacao"]:
            marcador = mod["negacao"]
        if marcador is None:
            continue
        usados.update(range(inicio, fim + 1))
        peso_clausula = _peso_clausula(clausulas[inicio], ultima_clausula)
        aplicado = PESO_AUSENCIA * peso_clausula
        negativos.append(-aplicado)
        if marcador not in negacoes:
            negacoes.append(marcador)
        termo = limpo[tokens[inicio].inicio:tokens[fim].fim]
        evidencias.append({
            "termo": termo[:60],
            "peso_base": round(PESO_AUSENCIA, 2),
            "peso_aplicado": round(aplicado, 3),
            "categoria": "ausencia_recurso",
            "negado": False,
            "intensificador": None,
            "atenuador": None,
            "clausula": clausulas[inicio],
        })

    # Emojis (peso fixo, sem modificadores).
    for indice_token, token in enumerate(tokens):
        if token.tipo != "emoji":
            continue
        peso = EMOJIS_POLARIDADE.get(token.texto)
        if peso is None:
            resultado["emojis"].append({"emoji": token.texto, "polaridade": 0.0,
                                        "considerado": False})
            continue
        resultado["emojis"].append({"emoji": token.texto, "polaridade": peso,
                                    "considerado": True})
        if peso > 0:
            positivos.append(peso)
        elif peso < 0:
            negativos.append(-peso)
        evidencias.append({
            "termo": token.texto,
            "peso_base": round(peso, 2),
            "peso_aplicado": round(peso, 3),
            "categoria": "emoji",
            "negado": False,
            "intensificador": None,
            "atenuador": None,
            "clausula": clausulas[indice_token],
        })

    pos = round(sum(positivos), 3)
    neg = round(sum(negativos), 3)
    massa = pos + neg
    liquido = pos - neg
    score = 0.0 if massa == 0 else max(-1.0, min(1.0, liquido / (massa + ENCOLHIMENTO)))

    resultado.update({
        "score": round(score, 3),
        "polaridade_positiva": pos,
        "polaridade_negativa": neg,
        "qtd_evidencias": len(evidencias),
        "evidencias": evidencias[:MAX_EVIDENCIAS_SAIDA],
        "negacoes": negacoes,
        "intensificadores": intensificadores,
        "atenuadores": atenuadores,
    })

    misto = pos >= MISTO_MINIMO and neg >= MISTO_MINIMO
    ambiguo = massa >= MIN_EVIDENCIA and abs(liquido) < AMBIGUIDADE_NET

    if massa < MIN_EVIDENCIA:
        if marcador_neutro:
            classificacao = "neutro"
            justificativa = "Marcador neutro explicito, sem polaridade definida."
            resultado["analisavel"] = True
        else:
            classificacao = "indeterminado"
            justificativa = (
                "Sem termos de sentimento reconhecidos no texto."
                if not evidencias
                else "Evidencias insuficientes para definir polaridade."
            )
            resultado["motivo_nao_analisado"] = "sem_evidencia_suficiente"
    elif abs(score) >= LIMIAR_POLARIDADE:
        if score > 0:
            classificacao = "positivo"
            justificativa = (
                f"Predominancia positiva ({len(positivos)} evidencias "
                f"positivas, {len(negativos)} negativas)."
            )
        else:
            classificacao = "negativo"
            justificativa = (
                f"Predominancia negativa ({len(negativos)} evidencias "
                f"negativas, {len(positivos)} positivas)."
            )
        resultado["analisavel"] = True
    else:
        classificacao = "neutro"
        justificativa = (
            "Evidencias positivas e negativas se equilibram."
            if misto else "Polaridade fraca ou ambigua."
        )
        resultado["analisavel"] = True

    if misto:
        justificativa += " Sentimento misto identificado."
    if ambiguo and classificacao == "neutro":
        justificativa += " Caso ambiguo (saldo liquido baixo)."

    resultado.update({
        "classificacao": classificacao,
        "justificativa": justificativa,
        "misto": misto,
        "ambiguo": ambiguo,
        "confianca": _confianca(score, len(evidencias), misto, classificacao),
    })
    return resultado


# ---------------------------------------------------------------------------
# Registros e referencia fraca das estrelas
# ---------------------------------------------------------------------------
def tendencia_estrelas(nota) -> str | None:
    if nota is None:
        return None
    try:
        valor = float(nota)
    except (TypeError, ValueError):
        return None
    if valor >= 4:
        return "positivo"
    if valor == 3:
        return "neutro"
    if valor <= 2:
        return "negativo"
    return None


def analisar_registros(registros: list[dict]) -> list[dict]:
    saida = []
    for registro in registros:
        analise = analisar_texto(
            registro.get("comentario_limpo") or "",
            registro.get("idioma"),
        )
        tendencia = tendencia_estrelas(registro.get("nota"))
        concordancia = None
        if tendencia is not None and analise["classificacao"] in CLASSES_REFERENCIA:
            concordancia = tendencia == analise["classificacao"]
        analise["referencia_estrelas"] = {
            "tendencia": tendencia,
            "concordancia": concordancia,
        }
        registro_saida = dict(registro)
        registro_saida["analise_sentimento"] = analise
        saida.append(registro_saida)
    return saida


# ---------------------------------------------------------------------------
# Relatorio e metricas
# ---------------------------------------------------------------------------
def _distribuicao(registros: list[dict]) -> dict:
    contagem = Counter(
        r["analise_sentimento"]["classificacao"] for r in registros
    )
    return {classe: contagem.get(classe, 0) for classe in CLASSES}


def _concordancia(registros: list[dict]) -> dict:
    comparaveis = [
        r for r in registros
        if r["analise_sentimento"]["referencia_estrelas"]["concordancia"] is not None
    ]
    acertos = sum(
        1 for r in comparaveis
        if r["analise_sentimento"]["referencia_estrelas"]["concordancia"]
    )
    total = len(comparaveis)
    return {
        "comparaveis": total,
        "acertos": acertos,
        "concordancia": round(acertos / total, 4) if total else None,
    }


def _metricas(registros: list[dict]) -> dict:
    pares = [
        (
            r["analise_sentimento"]["referencia_estrelas"]["tendencia"],
            r["analise_sentimento"]["classificacao"],
        )
        for r in registros
        if r["analise_sentimento"]["classificacao"] in CLASSES_REFERENCIA
        and r["analise_sentimento"]["referencia_estrelas"]["tendencia"] is not None
    ]
    vazio = {
        "disponivel": False,
        "motivo": "sem pares comparaveis",
        "n_pares": 0,
        "acuracia_referencia_estrelas": None,
        "matriz_confusao": None,
        "por_classe": [],
        "macro_f1": None,
        "balanced_accuracy": None,
        "cohen_kappa": None,
        "observacao": (
            "Estrelas nao sao rotulos verdadeiros do sentimento textual; "
            "estas metricas medem apenas concordancia com uma referencia fraca."
        ),
    }
    if not pares:
        return vazio

    from sklearn.metrics import (
        accuracy_score,
        balanced_accuracy_score,
        cohen_kappa_score,
        confusion_matrix,
        precision_recall_fscore_support,
    )

    y_ref = [p[0] for p in pares]
    y_prev = [p[1] for p in pares]
    matriz = confusion_matrix(y_ref, y_prev, labels=list(CLASSES_REFERENCIA))
    precisao, recall, f1, suporte = precision_recall_fscore_support(
        y_ref, y_prev, labels=list(CLASSES_REFERENCIA), zero_division=0
    )
    macro_f1 = float(sum(f1) / len(f1))
    try:
        kappa = float(cohen_kappa_score(y_ref, y_prev, labels=list(CLASSES_REFERENCIA)))
    except ValueError:
        kappa = None

    por_classe = []
    for indice, classe in enumerate(CLASSES_REFERENCIA):
        por_classe.append({
            "classe": classe,
            "precision": round(float(precisao[indice]), 4),
            "recall": round(float(recall[indice]), 4),
            "f1": round(float(f1[indice]), 4),
            "suporte": int(suporte[indice]),
        })

    return {
        "disponivel": True,
        "n_pares": len(pares),
        "acuracia_referencia_estrelas": round(float(accuracy_score(y_ref, y_prev)), 4),
        "matriz_confusao": {
            "linhas": "tendencia_das_estrelas",
            "colunas": "sentimento_previsto",
            "labels": list(CLASSES_REFERENCIA),
            "valores": matriz.tolist(),
        },
        "por_classe": por_classe,
        "macro_f1": round(macro_f1, 4),
        "balanced_accuracy": round(float(balanced_accuracy_score(y_ref, y_prev)), 4),
        "cohen_kappa": None if kappa is None else round(kappa, 4),
        "observacao": (
            "Estrelas nao sao rotulos verdadeiros do sentimento textual; "
            "estas metricas medem apenas concordancia com uma referencia fraca. "
            "Casos 'indeterminado' ficam fora da matriz."
        ),
    }


def _resumo_grupo(registros: list[dict]) -> dict:
    distribuicao = _distribuicao(registros)
    scores = [r["analise_sentimento"]["score"] for r in registros]
    return {
        "total": len(registros),
        "distribuicao": distribuicao,
        "avaliados": sum(
            distribuicao[c] for c in CLASSES_REFERENCIA
        ),
        "indeterminados": distribuicao["indeterminado"],
        "media_score": round(sum(scores) / len(scores), 3) if scores else 0.0,
        "mistos": sum(1 for r in registros if r["analise_sentimento"]["misto"]),
        "concordancia_estrelas": _concordancia(registros),
    }


def _exemplos(registros: list[dict], classe: str, limite: int = 3) -> list[dict]:
    exemplos = []
    for registro in registros:
        analise = registro["analise_sentimento"]
        if analise["classificacao"] != classe:
            continue
        texto = registro.get("comentario_limpo") or ""
        if not texto:
            continue
        exemplos.append({
            "id_registro": registro.get("id_registro"),
            "produto_ref": registro.get("produto_ref"),
            "plataforma": registro.get("plataforma"),
            "nota": registro.get("nota"),
            "score": analise["score"],
            "confianca": analise["confianca"],
            "texto": texto[:180],
        })
        if len(exemplos) >= limite:
            break
    return exemplos


def _versoes() -> dict:
    from importlib import metadata

    bibliotecas = {}
    for nome in ("scikit-learn", "numpy", "pandas", "torch", "transformers"):
        try:
            bibliotecas[nome] = metadata.version(nome)
        except metadata.PackageNotFoundError:
            bibliotecas[nome] = None
    return {
        "python": sys.version.split()[0],
        "plataforma": sys.platform,
        "bibliotecas": bibliotecas,
        "observacao": (
            "Somente scikit-learn/numpy sao usados para as metricas. "
            "torch/transformers estao instalados, mas nenhum modelo "
            "pre-treinado foi baixado ou utilizado."
        ),
    }


def montar_relatorio(registros: list[dict]) -> dict:
    por_produto = {}
    for produto in sorted({r.get("produto_ref") or "sem_par" for r in registros}):
        sub = [r for r in registros if (r.get("produto_ref") or "sem_par") == produto]
        por_produto[produto] = _resumo_grupo(sub)

    por_plataforma = {}
    for plataforma in sorted({r.get("plataforma") or "sem_plataforma" for r in registros}):
        sub = [r for r in registros if (r.get("plataforma") or "sem_plataforma") == plataforma]
        por_plataforma[plataforma] = _resumo_grupo(sub)

    por_validade = {}
    for validade in sorted({r.get("validade_comentario") or "sem_validade" for r in registros}):
        sub = [r for r in registros if (r.get("validade_comentario") or "sem_validade") == validade]
        por_validade[validade] = {
            "total": len(sub),
            "distribuicao": _distribuicao(sub),
        }

    motivos = Counter(
        r["analise_sentimento"]["motivo_nao_analisado"]
        for r in registros
        if r["analise_sentimento"]["motivo_nao_analisado"]
    )

    notas = Counter()
    for registro in registros:
        nota = registro.get("nota")
        notas[str(int(nota)) if isinstance(nota, (int, float)) and float(nota).is_integer() else str(nota)] += 1

    return {
        "schema_version": 1,
        "etapa": "3_sentimentos",
        "gerado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        "metodo": METODO,
        "base_origem": "dados/dados_tratados/base_avaliacoes.json",
        "total_registros": len(registros),
        "parametros": {
            "limiar_polaridade": LIMIAR_POLARIDADE,
            "min_evidencia": MIN_EVIDENCIA,
            "encolhimento_score": ENCOLHIMENTO,
            "janela_negacao_palavras": JANELA_NEGACAO,
            "janela_ausencia_palavras": JANELA_AUSENCIA,
            "fator_negacao": FATOR_NEGACAO,
            "peso_clausula_anterior": PESO_CLAUSULA_ANTERIOR,
            "peso_clausula_final": PESO_CLAUSULA_FINAL,
            "peso_ausencia_recurso": PESO_AUSENCIA,
            "misto_minimo_por_lado": MISTO_MINIMO,
            "ambiguidade_saldo_liquido": AMBIGUIDADE_NET,
            "total_termos_lexico": len(LEXICO),
            "total_emojis_mapeados": len(EMOJIS_POLARIDADE),
        },
        "distribuicao": _distribuicao(registros),
        "por_plataforma": por_plataforma,
        "por_produto": por_produto,
        "por_validade": por_validade,
        "por_nota": dict(sorted(notas.items())),
        "motivos_indeterminado": dict(motivos),
        "indicadores": {
            "com_negacao": sum(
                1 for r in registros if r["analise_sentimento"]["negacoes"]
            ),
            "com_intensificador": sum(
                1 for r in registros if r["analise_sentimento"]["intensificadores"]
            ),
            "com_atenuador": sum(
                1 for r in registros if r["analise_sentimento"]["atenuadores"]
            ),
            "com_emoji_considerado": sum(
                1 for r in registros
                if any(e["considerado"] for e in r["analise_sentimento"]["emojis"])
            ),
            "mistos": sum(1 for r in registros if r["analise_sentimento"]["misto"]),
            "ambiguos": sum(1 for r in registros if r["analise_sentimento"]["ambiguo"]),
            "analisaveis": sum(
                1 for r in registros if r["analise_sentimento"]["analisavel"]
            ),
        },
        "comparacao_estrelas": _metricas(registros),
        "exemplos": {
            classe: _exemplos(registros, classe) for classe in CLASSES
        },
        "ambiente": _versoes(),
        "limitacoes": [
            "Baseline lexical deterministico: nao compreende ironia, sarcasmo "
            "nem contextos que exigem conhecimento de mundo.",
            "A confianca e heuristica (forca da evidencia e quantidade de "
            "termos), nao e probabilidade calibrada.",
            "Emojis ambiguos (por exemplo choro) recebem peso zero.",
            "Comentarios em espanhol (2 registros) ficam indeterminados: o "
            "lexico desta versao cobre portugues brasileiro.",
            "A comparacao com estrelas mede apenas concordancia com uma "
            "referencia fraca; nao prova qualidade do classificador.",
            "Avaliacoes sobre entrega/atendimento podem divergir das estrelas "
            "do produto, o que e esperado.",
            "O lexico foi desenhado a partir de leitura das avaliacoes; nao "
            "foi otimizado para maximizar concordancia com as estrelas.",
            "Nenhum modelo pre-treinado foi baixado ou executado nesta etapa.",
        ],
        "observacoes": [
            "Todos os campos da Etapa 2 foram preservados; a classificacao "
            "foi adicionada em analise_sentimento.",
            "Nenhuma avaliacao foi excluida.",
        ],
    }


# ---------------------------------------------------------------------------
# Validacao
# ---------------------------------------------------------------------------
def _adicionar(checks: list[dict], nome: str, ok: bool, detalhe: str,
               critico: bool = True) -> None:
    checks.append({"nome": nome, "ok": bool(ok), "critico": critico,
                   "detalhe": detalhe})


def _verificar_originais() -> tuple[bool, str]:
    if not MANIFESTO.exists():
        return False, f"manifesto ausente: {MANIFESTO}"
    try:
        manifesto = json.loads(MANIFESTO.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return False, f"falha ao ler manifesto: {exc}"
    entradas = manifesto.get("arquivos") or []
    problemas = []
    if len(entradas) != ARQUIVOS_ORIGINAIS_ESPERADOS:
        problemas.append(f"manifesto com {len(entradas)} arquivos")
    for entrada in entradas:
        nome = entrada.get("nome", "")
        original = DIR_AVALIACOES / nome
        copia = DIR_BACKUP / nome
        if not original.exists():
            problemas.append(f"{nome}: original ausente")
        elif sha256_arquivo(original) != entrada.get("sha256"):
            problemas.append(f"{nome}: hash do original mudou")
        if not copia.exists():
            problemas.append(f"{nome}: backup ausente")
        elif sha256_arquivo(copia) != entrada.get("sha256_copia"):
            problemas.append(f"{nome}: hash do backup mudou")
    if problemas:
        return False, "; ".join(problemas)
    return True, f"{len(entradas)} originais e backups com hash conferido"


def validar(entrada: list[dict], saida: list[dict], hash_antes: str,
            hash_depois: str, relatorio: dict) -> dict:
    checks: list[dict] = []

    _adicionar(checks, "total_preservado",
               len(entrada) == len(saida) == REGISTROS_ESPERADOS,
               f"entrada={len(entrada)} saida={len(saida)} esperado={REGISTROS_ESPERADOS}")

    ids_entrada = [r.get("id_registro") for r in entrada]
    ids_saida = [r.get("id_registro") for r in saida]
    _adicionar(
        checks, "ids_e_ordem_preservados",
        ids_entrada == ids_saida and len(set(ids_saida)) == len(ids_saida),
        f"ids={len(ids_saida)} unicos={len(set(ids_saida))}",
    )

    divergencias = []
    for indice, (origem, tratado) in enumerate(zip(entrada, saida), 1):
        for chave, valor in origem.items():
            if tratado.get(chave) != valor:
                divergencias.append(f"registro {indice}: {chave}")
                break
        if len(divergencias) >= 5:
            break
    _adicionar(checks, "campos_da_etapa_2_preservados", not divergencias,
               "todos os campos anteriores conferem" if not divergencias
               else "; ".join(divergencias))
    _adicionar(checks, "analise_presente",
               all(isinstance(r.get("analise_sentimento"), dict) for r in saida),
               "todos os registros possuem analise_sentimento")

    classes_invalidas = [
        r.get("id_registro") for r in saida
        if r["analise_sentimento"]["classificacao"] not in CLASSES
    ]
    _adicionar(checks, "classificacoes_validas", not classes_invalidas,
               f"invalidas={len(classes_invalidas)}")

    scores_invalidos = [
        r.get("id_registro") for r in saida
        if not -1.0 <= float(r["analise_sentimento"]["score"]) <= 1.0
    ]
    _adicionar(checks, "scores_na_faixa", not scores_invalidos,
               f"fora_de [-1,1]={len(scores_invalidos)}")

    confiancas_invalidas = [
        r.get("id_registro") for r in saida
        if not 0.0 <= float(r["analise_sentimento"]["confianca"]) <= 1.0
    ]
    _adicionar(checks, "confiancas_na_faixa", not confiancas_invalidas,
               f"fora_de [0,1]={len(confiancas_invalidas)}")

    soma = sum(relatorio["distribuicao"].values())
    _adicionar(checks, "distribuicao_soma_total", soma == len(saida),
               f"soma={soma} total={len(saida)}")

    vazios = [r for r in saida if not (r.get("comentario_limpo") or "").strip()]
    _adicionar(
        checks, "vazios_indeterminados",
        all(r["analise_sentimento"]["classificacao"] == "indeterminado"
            and r["analise_sentimento"]["motivo_nao_analisado"] == "texto_vazio"
            for r in vazios),
        f"vazios={len(vazios)}",
    )

    _adicionar(checks, "base_tratada_estavel", hash_antes == hash_depois,
               "hash da base de entrada estavel durante a execucao")
    ok_originais, detalhe = _verificar_originais()
    _adicionar(checks, "originais_e_backup_intactos", ok_originais, detalhe)

    criticos_ok = all(c["ok"] for c in checks if c["critico"])
    return {
        "checks": checks,
        "avisos": [c for c in checks if not c["ok"] and not c["critico"]],
        "todos_ok": criticos_ok,
    }


# ---------------------------------------------------------------------------
# Utilidades de arquivo
# ---------------------------------------------------------------------------
def configurar_saida() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def rel(caminho: Path) -> str:
    try:
        return caminho.resolve().relative_to(RAIZ).as_posix()
    except ValueError:
        return str(caminho)


def resolver_caminho(valor: str | Path) -> Path:
    caminho = Path(valor)
    return caminho if caminho.is_absolute() else (RAIZ / caminho)


def sha256_arquivo(caminho: Path) -> str:
    digest = hashlib.sha256()
    with open(caminho, "rb") as fh:
        for bloco in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(bloco)
    return digest.hexdigest()


def escrever_json(caminho: Path, conteudo: dict) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_suffix(caminho.suffix + ".tmp")
    with open(temporario, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(conteudo, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    temporario.replace(caminho)


def carregar_base(caminho: Path) -> list[dict]:
    if not caminho.exists():
        raise SystemExit(f"Base de entrada nao encontrada: {rel(caminho)}")
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"JSON invalido em {rel(caminho)}: {exc}") from exc
    if isinstance(dados, list):
        registros = dados
    elif isinstance(dados, dict) and isinstance(dados.get("registros"), list):
        registros = dados["registros"]
    else:
        raise SystemExit(
            f"Formato nao reconhecido em {rel(caminho)}: esperava lista ou "
            "objeto com a chave 'registros'."
        )
    for indice, registro in enumerate(registros, 1):
        if not isinstance(registro, dict):
            raise SystemExit(f"{rel(caminho)}: registro {indice} nao e objeto JSON.")
    return registros


CAMPOS_OBRIGATORIOS = (
    "id_registro", "produto_ref", "plataforma", "nota",
    "comentario_original", "comentario_limpo", "validade_comentario",
    "idioma", "origem",
)


def validar_esquema_entrada(registros: list[dict]) -> None:
    problemas = []
    for indice, registro in enumerate(registros, 1):
        faltantes = [c for c in CAMPOS_OBRIGATORIOS if c not in registro]
        if faltantes:
            problemas.append(f"registro {indice}: faltam {faltantes}")
            if len(problemas) >= 5:
                break
    if problemas:
        raise SystemExit(
            "A base de entrada nao tem o esquema esperado da Etapa 2: "
            + "; ".join(problemas)
        )


def montar_base(saida: list[dict]) -> dict:
    return {
        "schema_version": 1,
        "etapa": "3_sentimentos",
        "gerado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        "base_origem": rel(ENTRADA),
        "metodo": METODO,
        "total_registros": len(saida),
        "distribuicao": _distribuicao(saida),
        "observacoes": [
            "Campos da Etapa 2 preservados; analise adicionada em analise_sentimento.",
            "Nenhum registro excluido.",
            "Confianca e heuristica, nao probabilidade calibrada.",
            "comentario_original e comentario_limpo nao foram alterados.",
        ],
        "registros": saida,
    }


# ---------------------------------------------------------------------------
# Apresentacao
# ---------------------------------------------------------------------------
def imprimir_resumo(relatorio: dict) -> None:
    print()
    print("=== ANALISE DE SENTIMENTOS ===")
    print(f"Metodo: {relatorio['metodo']}")
    print(f"Avaliacoes processadas: {relatorio['total_registros']}")
    print()
    print("Distribuicao:")
    for classe, quantidade in relatorio["distribuicao"].items():
        print(f"  {classe:<14} {quantidade:>5}")
    print()
    print("Por plataforma:")
    for nome, dados in relatorio["por_plataforma"].items():
        dist = dados["distribuicao"]
        print(f"  {nome:<14} pos={dist['positivo']:>4} neg={dist['negativo']:>4} "
              f"neu={dist['neutro']:>4} ind={dist['indeterminado']:>4}")
    print()
    print("Por produto:")
    for nome, dados in relatorio["por_produto"].items():
        dist = dados["distribuicao"]
        print(f"  {nome:<20} pos={dist['positivo']:>4} neg={dist['negativo']:>4} "
              f"neu={dist['neutro']:>4} ind={dist['indeterminado']:>4}")
    indicadores = relatorio["indicadores"]
    print()
    print(f"Negacao: {indicadores['com_negacao']} | "
          f"Intensificador: {indicadores['com_intensificador']} | "
          f"Mistos: {indicadores['mistos']} | "
          f"Ambiguos: {indicadores['ambiguos']}")
    metricas = relatorio["comparacao_estrelas"]
    if metricas["disponivel"]:
        print()
        print("Concordancia com estrelas (referencia fraca):")
        print(f"  pares={metricas['n_pares']} "
              f"acuracia={metricas['acuracia_referencia_estrelas']} "
              f"macro_f1={metricas['macro_f1']} "
              f"balanced_acc={metricas['balanced_accuracy']} "
              f"kappa={metricas['cohen_kappa']}")
        print("  matriz (linhas=estrelas, colunas=previsto):",
              metricas["matriz_confusao"]["valores"])


def imprimir_validacao(validacao: dict) -> None:
    print()
    print("=== VALIDACAO ===")
    for check in validacao["checks"]:
        marca = "[OK]   " if check["ok"] else (
            "[AVISO]" if not check["critico"] else "[FALHA]"
        )
        print(f"  {marca} {check['nome']}: {check['detalhe']}")
    print()
    print("Resultado:", "OK - todos os checks criticos passaram."
          if validacao["todos_ok"] else "FALHOU - revise os checks criticos.")


def main(argv: list[str] | None = None) -> int:
    configurar_saida()
    parser = argparse.ArgumentParser(
        description="Analisa sentimentos das avaliacoes (baseline lexical PT-BR)"
    )
    parser.add_argument("--entrada", default=str(ENTRADA))
    parser.add_argument("--saida", default=str(SAIDA))
    parser.add_argument("--relatorio", default=str(RELATORIO))
    args = parser.parse_args(argv)

    entrada_path = resolver_caminho(args.entrada)
    saida_path = resolver_caminho(args.saida)
    relatorio_path = resolver_caminho(args.relatorio)

    for caminho in (saida_path, relatorio_path):
        if caminho.name in PROTEGIDOS:
            raise SystemExit(
                f"Saida proibida: {rel(caminho)} (arquivo de etapa anterior)."
            )
        if caminho.resolve() == entrada_path.resolve():
            raise SystemExit("A saida nao pode sobrescrever a entrada.")
        if caminho.resolve().parent == DIR_AVALIACOES.resolve():
            raise SystemExit("As saidas nao podem ficar em dados/avaliacoes.")

    print("=== ETAPA 3 - ANALISE DE SENTIMENTOS ===")
    print(f"Entrada: {rel(entrada_path)}")

    registros = carregar_base(entrada_path)
    validar_esquema_entrada(registros)
    if len(registros) != REGISTROS_ESPERADOS:
        raise SystemExit(
            f"Total de entrada divergente: {len(registros)} "
            f"(esperado {REGISTROS_ESPERADOS}). Nada foi gravado."
        )

    hash_antes = sha256_arquivo(entrada_path)
    analisados = analisar_registros(registros)
    hash_depois = sha256_arquivo(entrada_path)

    relatorio = montar_relatorio(analisados)
    validacao = validar(registros, analisados, hash_antes, hash_depois, relatorio)
    relatorio["validacao"] = validacao

    if not validacao["todos_ok"]:
        imprimir_validacao(validacao)
        print()
        print("Nada foi gravado porque um check critico falhou.")
        return 1

    escrever_json(saida_path, montar_base(analisados))
    escrever_json(relatorio_path, relatorio)

    imprimir_resumo(relatorio)
    imprimir_validacao(validacao)
    print()
    print(f"Base com sentimentos: {rel(saida_path)}")
    print(f"Relatorio:            {rel(relatorio_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
