#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Etapa 2 - Limpeza e qualidade dos dados.

Le a base bruta unificada (dados/dados_tratados/base_bruta_unificada.json),
normaliza o texto das avaliacoes sem descartar nenhum registro e grava:

    dados/dados_tratados/base_avaliacoes.json
    dados/dados_tratados/relatorio_qualidade.json

Detalhes:
- o bloco gerado de player de video (descricao automatica "O video mostra o
  produto em uso..." + "Video Player is loading... This is a modal window.")
  e removido apenas quando aparece exatamente no inicio do texto;
- nenhum registro e excluido, inclusive avaliacoes sem texto;
- comentario_original nunca e substituido; o texto tratado vai em
  comentario_limpo (e em versoes derivadas apenas para analise);
- acentos, pontuacao, capitalizacao e emojis sao preservados;
- apenas linhas inteiras comprovadamente geradas pela interface sao removidas;
- registros sem idioma identificavel recebem "nao_identificado";
- duplicatas sao apenas sinalizadas (texto normalizado + nota + produto),
  sem excluir nada e sem afirmar que vieram do mesmo usuario;
- os oito JSONs originais, o backup e o manifesto sao apenas lidos.

Uso:
    python processamento/limpeza.py
    python processamento/limpeza.py --entrada ... --saida ... --relatorio ...

Saidas:
    base_avaliacoes.json     base tratada, pronta para sentimentos/ABSA
    relatorio_qualidade.json contagens e estatisticas de qualidade
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, median

RAIZ = Path(__file__).resolve().parents[1]
DIR_DADOS = RAIZ / "dados"
DIR_TRATADOS = DIR_DADOS / "dados_tratados"
DIR_AVALIACOES = DIR_DADOS / "avaliacoes"
DIR_BACKUP = DIR_DADOS / "_backup_originais"
MANIFESTO = DIR_DADOS / "manifesto_originais.json"
CATALOGO = DIR_DADOS / "produtos.json"
ENTRADA = DIR_TRATADOS / "base_bruta_unificada.json"
SAIDA = DIR_TRATADOS / "base_avaliacoes.json"
RELATORIO = DIR_TRATADOS / "relatorio_qualidade.json"

REGISTROS_ESPERADOS = 1071
ARQUIVOS_ORIGINAIS_ESPERADOS = 8

# Limiares de classificacao (documentados no relatorio e faceis de ajustar).
MIN_PALAVRAS_MUITO_CURTO = 3      # menos que 3 palavras...
MIN_LETRAS_MUITO_CURTO = 12       # ...e menos que 12 letras
MIN_PALAVRAS_UTIL = 8             # texto rico para sentimentos/ABSA
MIN_LETRAS_UTIL = 40
MIN_TEXTO_COMPARACAO = 5          # ignora textos minusculos ao procurar duplicatas

CLASSIFICACOES = (
    "texto_vazio",
    "texto_muito_curto",
    "somente_emojis",
    "texto_com_artefatos",
    "texto_valido",
    "texto_potencialmente_util",
)
IDIOMAS = ("pt", "es", "nao_identificado")

# ---------------------------------------------------------------------------
# Caracteres invisiveis e emojis
# ---------------------------------------------------------------------------
# Remove controles, BOM, espacos de largura zero, marcas de direcao e
# preenchedores. NAO remove U+200D (ZWJ) nem U+FE0E/U+FE0F (seletores de
# variacao), porque fazem parte de sequencias de emoji e devem ser preservados.
RE_INVISIVEIS = re.compile(
    "[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F"
    "\u00AD\u034F\u061C\u115F\u1160\u17B4\u17B5\u180B-\u180D"
    "\u200B\u200C\u200E\u200F\u202A-\u202E\u2060-\u2064"
    "\u2066-\u206F\u3164\uFEFF\uFFA0\uFFF0-\uFFF8]"
)

# Faixas de emoji (base). Modificadores de tom de pele, ZWJ e seletores de
# variacao NAO entram na contagem, para nao inflar o numero de emojis.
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

RE_PALAVRA = re.compile(r"[^\W\d_]+", re.UNICODE)
RE_LETRA = re.compile(r"[^\W\d_]", re.UNICODE)
RE_ESPACOS = re.compile(r"[ \t\f\v]+")
RE_LINHAS_VAZIAS = re.compile(r"\n{2,}")

# ---------------------------------------------------------------------------
# Artefatos de coleta (apenas linhas inteiras, para nao apagar texto real)
# ---------------------------------------------------------------------------
PADROES_ARTEFATO = (
    (
        "avaliacao_x_de_5",
        re.compile(
            r"^[ \t]*avalia(?:ç|c)[ãa]o[ \t]*:?[ \t]*\d+(?:[.,]\d+)?[ \t]+de[ \t]+5[ \t]*$",
            re.IGNORECASE | re.MULTILINE,
        ),
    ),
    (
        "denunciar",
        re.compile(
            r"^[ \t]*(?:[-–—•*][ \t]*)?denunciar[ \t]*$",
            re.IGNORECASE | re.MULTILINE,
        ),
    ),
    (
        "ler_mais",
        re.compile(
            r"^[ \t]*(?:ler|ver)[ \t]+mais[ \t]*$",
            re.IGNORECASE | re.MULTILINE,
        ),
    ),
    (
        "ler_menos",
        re.compile(
            r"^[ \t]*(?:ler|ver)[ \t]+menos[ \t]*$",
            re.IGNORECASE | re.MULTILINE,
        ),
    ),
)

# Bloco gerado automaticamente quando a avaliacao tem video: descricao
# automatica + rotulos do player em ingles. E identico em 14 registros e
# sempre aparece no inicio, imediatamente antes do comentario real.
RE_BLOCO_PLAYER_VIDEO = re.compile(
    r"\A\s*O v[íi]deo mostra o produto em uso\."
    r"\s*O v[íi]deo orienta voc[êe] na configura[çc][ãa]o do produto\."
    r"\s*O v[íi]deo compara v[áa]rios produtos\."
    r"\s*O v[íi]deo mostra o produto sendo desembalado\."
    r"\s*Video Player is loading\."
    r".*?"
    r"This is a modal window\.",
    re.IGNORECASE | re.DOTALL,
)

# ---------------------------------------------------------------------------
# Idioma: marcadores exclusivos de portugues e espanhol
# ---------------------------------------------------------------------------
# Palavras ambiguas (ex.: "excelente", "celular", "entrega", "produto" vs
# "producto" nao e ambiguo) ficam de fora para nao inventar idioma.
PT_FORTES = {
    "não", "nao", "muito", "muita", "muitos", "muitas", "produto", "produtos",
    "você", "voce", "vocês", "voces", "também", "tambem", "preço", "preços",
    "precos", "qualidade", "ótimo", "otimo", "ótima", "otima", "fone", "fones",
    "aparelho", "aparelhos", "chegou", "câmera", "câmeras", "comprei",
    "gostei", "amei", "adorei", "embalagem", "embalagens", "lacrado",
    "lacrada", "atendimento", "vendedor", "vendedora", "rápido", "rapido",
    "rápida", "rapida", "tudo", "sem", "palavra", "palavras", "meu", "minha",
    "meus", "minhas", "eu", "consegui", "ficou", "deixou", "foi", "são",
    "sao", "tem", "mais", "uma", "pelo", "pela", "isso", "esse", "essa",
    "ainda", "depois", "porém", "porem", "então", "entao", "pois", "assim",
    "até", "ate", "fazer", "fez", "veio", "vem", "estou", "estava", "sendo",
    "achei", "acho", "ano", "anos", "dias",
}
PT_FRACOS = {
    "tela", "telas", "bateria", "som", "graves", "garantia", "acabamento",
    "útil", "util", "prático", "pratico", "prática", "pratica",
}
ES_FORTES = {
    "muy", "producto", "productos", "calidad", "también", "tambien", "llegó",
    "llego", "pantalla", "pantallas", "precio", "precios", "bueno", "buena",
    "buenos", "buenas", "cámara", "cámaras", "compré", "batería",
    "audífonos", "audifonos", "computadora", "portátil", "portatil", "pero",
    "porque", "cuando", "donde", "estos", "estas", "del", "los", "las",
    "es", "son", "fue", "tiene", "tengo", "más", "así", "él", "llevo",
    "casi", "incluso", "días", "podría", "traba", "dejo", "recomiendo",
    "hasta", "desde", "un", "una", "unos", "unas",
}
ES_FRACOS = {"el", "la"}

PESOS_PT = {palavra: 2 for palavra in PT_FORTES}
PESOS_PT.update({palavra: 1 for palavra in PT_FRACOS})
PESOS_ES = {palavra: 2 for palavra in ES_FORTES}
PESOS_ES.update({palavra: 1 for palavra in ES_FRACOS})


# ---------------------------------------------------------------------------
# Utilidades gerais
# ---------------------------------------------------------------------------
def configurar_saida() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def agora_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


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


def texto(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, str):
        return valor
    return str(valor)


# ---------------------------------------------------------------------------
# Normalizacao de texto
# ---------------------------------------------------------------------------
def remover_artefatos(conteudo: str) -> tuple[str, list[str]]:
    """Remove apenas elementos comprovadamente gerados pela coleta/interface.

    Devolve o texto e os tipos de artefato removidos (rotulos estaveis),
    para que o relatorio possa contar ocorrencias sem guardar texto de UI.
    """
    artefatos: list[str] = []

    if RE_BLOCO_PLAYER_VIDEO.search(conteudo):
        conteudo = RE_BLOCO_PLAYER_VIDEO.sub("", conteudo, count=1)
        artefatos.append("bloco_player_video")

    for nome, padrao in PADROES_ARTEFATO:
        if padrao.search(conteudo):
            conteudo = padrao.sub("", conteudo)
            artefatos.append(nome)

    return conteudo, artefatos


def normalizar_texto(bruto: str) -> tuple[str, list[str]]:
    """Normaliza mantendo acentos, pontuacao, caixa e emojis."""
    normalizado = unicodedata.normalize("NFKC", texto(bruto))
    normalizado = normalizado.replace("\r\n", "\n").replace("\r", "\n")
    normalizado = RE_INVISIVEIS.sub("", normalizado)
    normalizado, artefatos = remover_artefatos(normalizado)

    linhas = []
    for linha in normalizado.split("\n"):
        linha = RE_ESPACOS.sub(" ", linha).strip()
        if linha:
            linhas.append(linha)
    normalizado = "\n".join(linhas)
    normalizado = RE_LINHAS_VAZIAS.sub("\n", normalizado).strip()
    return normalizado, artefatos


def normalizar_para_comparacao(conteudo: str) -> str:
    """Minusculo, sem acentos e sem pontuacao, apenas para comparar textos."""
    decomposto = unicodedata.normalize("NFKD", conteudo)
    sem_acento = "".join(
        caractere for caractere in decomposto
        if not unicodedata.combining(caractere)
    )
    minusculo = sem_acento.casefold().replace("_", " ")
    minusculo = re.sub(r"[^\w\s]+", " ", minusculo, flags=re.UNICODE)
    return re.sub(r"\s+", " ", minusculo).strip()


def extrair_emojis(conteudo: str) -> list[str]:
    """Emojis-base em ordem de aparicao, sem repetir."""
    vistos: list[str] = []
    for emoji in RE_EMOJI.findall(conteudo):
        if emoji not in vistos:
            vistos.append(emoji)
    return vistos


def classificar_texto(limpo: str, emojis: list[str],
                      teve_artefatos: bool) -> tuple[str, int, int]:
    """Devolve (validade, quantidade de palavras, quantidade de letras)."""
    palavras = len(RE_PALAVRA.findall(limpo))
    letras = len(RE_LETRA.findall(limpo))
    tem_emoji = bool(emojis)
    muito_curto = (
        palavras < MIN_PALAVRAS_MUITO_CURTO
        and letras < MIN_LETRAS_MUITO_CURTO
    )

    if not limpo:
        validade = (
            "texto_com_artefatos" if teve_artefatos else "texto_vazio"
        )
    elif tem_emoji and letras == 0 and not re.search(r"\d", limpo):
        validade = "somente_emojis"
    elif teve_artefatos and muito_curto:
        validade = "texto_com_artefatos"
    elif muito_curto:
        validade = "texto_muito_curto"
    elif (
        palavras >= MIN_PALAVRAS_UTIL
        and letras >= MIN_LETRAS_UTIL
    ):
        validade = "texto_potencialmente_util"
    else:
        validade = "texto_valido"
    return validade, palavras, letras


# ---------------------------------------------------------------------------
# Idioma
# ---------------------------------------------------------------------------
def detectar_idioma(conteudo: str) -> tuple[str, list[str]]:
    """Heuristica simples e deterministica; nao inventa idioma."""
    low = unicodedata.normalize("NFC", texto(conteudo)).lower()
    tokens = RE_PALAVRA.findall(low)
    if not tokens:
        return "nao_identificado", []

    evidencias: list[str] = []
    pontos_pt = 0
    pontos_es = 0
    for token in tokens:
        peso_pt = PESOS_PT.get(token)
        peso_es = PESOS_ES.get(token)
        if peso_pt:
            pontos_pt += peso_pt
            if token not in evidencias:
                evidencias.append(token)
        if peso_es:
            pontos_es += peso_es
            if token not in evidencias:
                evidencias.append(token)

    # Diacriticos exclusivos sao evidencia forte e nao ambigua.
    for marca, quantidade in (
        ("ã", len(re.findall("ã", low))),
        ("õ", len(re.findall("õ", low))),
        ("ç", len(re.findall("ç", low))),
    ):
        if quantidade:
            pontos_pt += (3 if marca in {"ã", "õ"} else 1) * quantidade
            if marca not in evidencias:
                evidencias.append(marca)
    for marca in ("ñ", "¿", "¡"):
        quantidade = low.count(marca)
        if quantidade:
            pontos_es += 4 * quantidade
            if marca not in evidencias:
                evidencias.append(marca)

    if pontos_pt >= 2 and pontos_pt >= 2 * pontos_es:
        idioma = "pt"
    elif pontos_es >= 2 and pontos_es >= 2 * pontos_pt:
        idioma = "es"
    else:
        idioma = "nao_identificado"
    return idioma, evidencias[:8]


# ---------------------------------------------------------------------------
# Limpeza principal
# ---------------------------------------------------------------------------
def limpar_registros(registros: list[dict]) -> list[dict]:
    """Limpa todos os registros e sinaliza duplicatas, sem excluir nada."""
    saida: list[dict] = []

    for registro in registros:
        original = texto(registro.get("comentario_original"))
        limpo, artefatos = normalizar_texto(original)
        emojis = extrair_emojis(limpo)
        validade, palavras, letras = classificar_texto(
            limpo, emojis, bool(artefatos)
        )
        idioma, evidencias = detectar_idioma(limpo)

        registro_limpo = dict(registro)
        registro_limpo.update(
            {
                # Texto tratado: preserva caixa, acentos, pontuacao e emojis.
                "comentario_limpo": limpo,
                # Versao minuscula para analises insensiveis a caixa.
                "comentario_minusculo": limpo.casefold(),
                # Versao sem acento/pontuacao usada na deteccao de duplicatas.
                "comentario_comparacao": normalizar_para_comparacao(limpo),
                "emojis": emojis,
                "tem_emoji": bool(emojis),
                "qtd_emojis": len(RE_EMOJI.findall(limpo)),
                "artefatos_removidos": artefatos,
                "teve_artefatos": bool(artefatos),
                "validade_comentario": validade,
                "apto_para_analise": validade in {
                    "texto_valido", "texto_potencialmente_util"
                },
                "qtd_palavras": palavras,
                "qtd_letras": letras,
                "qtd_caracteres_limpos": len(limpo),
                "idioma": idioma,
                "idioma_evidencias": evidencias,
                "duplicado_suspeito": False,
                "grupo_duplicata": None,
                "duplicata_indice": None,
                "duplicata_principal": None,
            }
        )
        saida.append(registro_limpo)

    _marcar_duplicatas(saida)
    return saida


def _chave_duplicata(registro: dict) -> tuple[str, str, str] | None:
    comparacao = registro.get("comentario_comparacao") or ""
    if len(comparacao) < MIN_TEXTO_COMPARACAO:
        return None
    nota = registro.get("nota")
    if nota is None:
        nota_chave = ""
    else:
        try:
            nota_chave = f"{float(nota):g}"
        except (TypeError, ValueError):
            nota_chave = texto(nota)
    produto = texto(registro.get("produto_ref")).strip() or "sem_par"
    return produto, nota_chave, comparacao


def _marcar_duplicatas(registros: list[dict]) -> None:
    grupos: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    for indice, registro in enumerate(registros):
        chave = _chave_duplicata(registro)
        if chave is not None:
            grupos[chave].append(indice)

    for chave, indices in grupos.items():
        if len(indices) < 2:
            continue
        assinatura = hashlib.sha256(
            "|".join(chave).encode("utf-8")
        ).hexdigest()[:10]
        identificador = f"DUP-{assinatura}"
        principal = registros[indices[0]].get("id_registro")
        for posicao, indice in enumerate(indices, 1):
            registro = registros[indice]
            registro["duplicado_suspeito"] = True
            registro["grupo_duplicata"] = identificador
            registro["duplicata_indice"] = posicao
            registro["duplicata_principal"] = principal


# ---------------------------------------------------------------------------
# Carregamento e relatorio
# ---------------------------------------------------------------------------
def carregar_base(caminho: Path) -> list[dict]:
    if not caminho.exists():
        raise SystemExit(f"Base de entrada nao encontrada: {rel(caminho)}")
    with open(caminho, encoding="utf-8-sig") as fh:
        dados = json.load(fh)
    if isinstance(dados, list):
        registros = dados
    elif isinstance(dados, dict) and isinstance(dados.get("registros"), list):
        registros = dados["registros"]
    else:
        raise SystemExit(
            f"Formato nao reconhecido em {rel(caminho)}: esperava lista "
            "ou objeto com a chave 'registros'."
        )
    for indice, registro in enumerate(registros, 1):
        if not isinstance(registro, dict):
            raise SystemExit(
                f"{rel(caminho)}: registro {indice} nao e um objeto JSON."
            )
    return registros


CAMPOS_OBRIGATORIOS = (
    "id_registro", "produto_ref", "plataforma", "nota",
    "comentario_original", "origem",
)


def validar_esquema_entrada(registros: list[dict]) -> None:
    problemas = []
    for indice, registro in enumerate(registros, 1):
        faltantes = [
            campo for campo in CAMPOS_OBRIGATORIOS
            if campo not in registro
        ]
        if faltantes:
            problemas.append(f"registro {indice}: faltam {faltantes}")
            if len(problemas) >= 5:
                break
    if problemas:
        raise SystemExit(
            "A base de entrada nao tem o esquema esperado da Etapa 1: "
            + "; ".join(problemas)
        )


def _estatisticas(sub: list[dict]) -> dict:
    validade = Counter(r["validade_comentario"] for r in sub)
    idioma = Counter(r["idioma"] for r in sub)
    com_texto = [r for r in sub if r["comentario_limpo"].strip()]
    caracteres = [r["qtd_caracteres_limpos"] for r in com_texto]
    palavras = [r["qtd_palavras"] for r in com_texto]
    return {
        "total": len(sub),
        "com_texto": len(com_texto),
        "sem_texto": len(sub) - len(com_texto),
        "comentarios_vazios": validade["texto_vazio"],
        "comentarios_curtos": validade["texto_muito_curto"],
        "comentarios_com_artefatos": validade["texto_com_artefatos"],
        "comentarios_somente_emojis": validade["somente_emojis"],
        "comentarios_validos": validade["texto_valido"],
        "comentarios_potencialmente_uteis": validade["texto_potencialmente_util"],
        "aptos_para_analise": sum(
            1 for r in sub if r["apto_para_analise"]
        ),
        "com_emoji": sum(1 for r in sub if r["tem_emoji"]),
        "duplicados_suspeitos": sum(
            1 for r in sub if r["duplicado_suspeito"]
        ),
        "idiomas": dict(idioma),
        "validade": dict(validade),
        "media_caracteres": round(mean(caracteres), 1) if caracteres else 0.0,
        "mediana_caracteres": round(median(caracteres), 1) if caracteres else 0.0,
        "media_palavras": round(mean(palavras), 1) if palavras else 0.0,
    }


def montar_relatorio(registros: list[dict]) -> dict:
    validade = Counter(r["validade_comentario"] for r in registros)
    idioma = Counter(r["idioma"] for r in registros)
    plataformas = Counter(r["plataforma"] for r in registros)
    produtos = Counter(
        texto(r.get("produto_ref")).strip() or "sem_par" for r in registros
    )

    grupos: dict[str, list[dict]] = defaultdict(list)
    for registro in registros:
        if registro["grupo_duplicata"]:
            grupos[registro["grupo_duplicata"]].append(registro)

    emoji_contagem = Counter()
    for registro in registros:
        for emoji in RE_EMOJI.findall(registro["comentario_limpo"]):
            emoji_contagem[emoji] += 1
    top_emojis = [
        {"emoji": emoji, "ocorrencias": quantidade}
        for emoji, quantidade in emoji_contagem.most_common(10)
    ]

    artefatos_tipos = Counter()
    for registro in registros:
        for artefato in registro["artefatos_removidos"]:
            artefatos_tipos[artefato] += 1

    por_produto = {}
    for produto in sorted(produtos):
        sub = [
            r for r in registros
            if (texto(r.get("produto_ref")).strip() or "sem_par") == produto
        ]
        por_produto[produto] = _estatisticas(sub)

    por_plataforma = {}
    for plataforma in sorted(plataformas):
        sub = [r for r in registros if r["plataforma"] == plataforma]
        por_plataforma[plataforma] = _estatisticas(sub)

    idiomas_por_plataforma = {
        plataforma: dict(
            Counter(r["idioma"] for r in registros
                    if r["plataforma"] == plataforma)
        )
        for plataforma in sorted(plataformas)
    }

    exemplos_grupos = []
    for identificador, membros in sorted(
        grupos.items(),
        key=lambda item: (-len(item[1]), item[0]),
    )[:5]:
        primeiro = membros[0]
        exemplos_grupos.append(
            {
                "grupo": identificador,
                "produto_ref": primeiro.get("produto_ref"),
                "nota": primeiro.get("nota"),
                "quantidade": len(membros),
                "texto": (primeiro.get("comentario_limpo") or "")[:80],
                "plataformas": sorted({m["plataforma"] for m in membros}),
            }
        )

    registros_em_grupos = sum(len(membros) for membros in grupos.values())
    registros_excedentes = sum(
        len(membros) - 1 for membros in grupos.values()
    )

    return {
        "schema_version": 1,
        "etapa": "2_limpeza",
        "gerado_em": agora_iso(),
        "limiares": {
            "muito_curto": {
                "palavras_menor_que": MIN_PALAVRAS_MUITO_CURTO,
                "letras_menor_que": MIN_LETRAS_MUITO_CURTO,
            },
            "potencialmente_util": {
                "palavras_minimo": MIN_PALAVRAS_UTIL,
                "letras_minimo": MIN_LETRAS_UTIL,
            },
            "duplicata_texto_minimo": MIN_TEXTO_COMPARACAO,
        },
        "totais": {
            "avaliacoes_processadas": len(registros),
            "com_texto": sum(
                1 for r in registros if r["comentario_limpo"].strip()
            ),
            "sem_texto": validade["texto_vazio"],
            "comentarios_vazios": validade["texto_vazio"],
            "comentarios_curtos": validade["texto_muito_curto"],
            "comentarios_com_artefatos": validade["texto_com_artefatos"],
            "comentarios_somente_emojis": validade["somente_emojis"],
            "comentarios_validos": validade["texto_valido"],
            "comentarios_potencialmente_uteis": validade[
                "texto_potencialmente_util"
            ],
            "aptos_para_analise": sum(
                1 for r in registros if r["apto_para_analise"]
            ),
            "avaliacoes_com_emoji": sum(
                1 for r in registros if r["tem_emoji"]
            ),
            "avaliacoes_com_artefatos_removidos": sum(
                1 for r in registros if r["teve_artefatos"]
            ),
            "possiveis_duplicatas": registros_em_grupos,
            "duplicatas_excedentes": registros_excedentes,
        },
        "por_plataforma": dict(plataformas),
        "por_produto": dict(produtos),
        "validade": dict(validade),
        "idiomas": dict(idioma),
        "idiomas_por_plataforma": idiomas_por_plataforma,
        "emojis": {
            "avaliacoes_com_emoji": sum(
                1 for r in registros if r["tem_emoji"]
            ),
            "ocorrencias": sum(
                len(RE_EMOJI.findall(r["comentario_limpo"]))
                for r in registros
            ),
            "top_emojis": top_emojis,
        },
        "duplicatas": {
            "grupos": len(grupos),
            "registros_em_grupos": registros_em_grupos,
            "registros_excedentes": registros_excedentes,
            "criterio": (
                "mesmo produto_ref, mesma nota e mesmo texto normalizado "
                "(minusculo, sem acentos e sem pontuacao), com pelo menos "
                f"{MIN_TEXTO_COMPARACAO} caracteres. A sinalizacao nao "
                "afirma que as avaliacoes vieram do mesmo usuario."
            ),
            "exemplos": exemplos_grupos,
        },
        "artefatos": {
            "registros_com_artefatos": sum(
                1 for r in registros if r["teve_artefatos"]
            ),
            "ocorrencias": sum(
                len(r["artefatos_removidos"]) for r in registros
            ),
            "tipos": dict(artefatos_tipos),
            "observacao": (
                "Somente linhas inteiras de interface ('Avaliacao X de 5', "
                "'Denunciar', 'Ler mais/Ver mais') e o bloco gerado de player "
                "de video (descricao automatica + 'Video Player is loading... "
                "This is a modal window.') sao removidos. Palavras iguais "
                "dentro de comentarios reais sao mantidas."
            ),
        },
        "qualidade_por_produto": por_produto,
        "qualidade_por_plataforma": por_plataforma,
        "observacoes": [
            "comentario_original nunca e substituido; comentario_limpo e derivado.",
            "Capitalizacao original preservada em comentario_original e "
            "comentario_limpo; comentario_minusculo existe apenas para analise.",
            "Emojis sao preservados no texto limpo e apenas sinalizados.",
            "Nenhum registro foi excluido, inclusive os 78 sem texto.",
            "Idioma usa heuristica de marcadores exclusivos; textos curtos ou "
            "genericos ficam como 'nao_identificado'.",
        ],
    }


# ---------------------------------------------------------------------------
# Validacao
# ---------------------------------------------------------------------------
def _adicionar(checks: list[dict], nome: str, ok: bool,
               detalhe: str, critico: bool = True) -> None:
    checks.append(
        {"nome": nome, "ok": bool(ok), "critico": critico, "detalhe": detalhe}
    )


def _verificar_originais() -> tuple[bool, str]:
    if not MANIFESTO.exists():
        return False, f"manifesto ausente: {rel(MANIFESTO)}"
    try:
        with open(MANIFESTO, encoding="utf-8") as fh:
            manifesto = json.load(fh)
    except Exception as exc:  # noqa: BLE001 - relatar qualquer falha de leitura
        return False, f"falha ao ler manifesto: {exc}"

    problemas = []
    entradas = manifesto.get("arquivos") or []
    if len(entradas) != ARQUIVOS_ORIGINAIS_ESPERADOS:
        problemas.append(
            f"manifesto com {len(entradas)} arquivos "
            f"(esperado {ARQUIVOS_ORIGINAIS_ESPERADOS})"
        )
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


def validar(entrada: list[dict], saida: list[dict],
            hash_antes: str, hash_depois: str) -> dict:
    checks: list[dict] = []

    _adicionar(
        checks, "total_preservado",
        len(entrada) == len(saida) == REGISTROS_ESPERADOS,
        f"entrada={len(entrada)} saida={len(saida)} "
        f"esperado={REGISTROS_ESPERADOS}",
    )

    ids_entrada = [r.get("id_registro") for r in entrada]
    ids_saida = [r.get("id_registro") for r in saida]
    detalhe_ids = (
        f"ids={len(ids_saida)} unicos={len(set(ids_saida))}, "
        "ordem preservada"
        if ids_entrada == ids_saida
        else "ids divergentes ou fora de ordem"
    )
    _adicionar(
        checks, "ids_preservados",
        ids_entrada == ids_saida and len(set(ids_saida)) == len(ids_saida),
        detalhe_ids,
    )

    divergencias = []
    for indice, (origem, tratado) in enumerate(zip(entrada, saida), 1):
        comparacoes = {
            "nota": origem.get("nota") == tratado.get("nota"),
            "comentario_original": (
                origem.get("comentario_original")
                == tratado.get("comentario_original")
            ),
            "produto_ref": origem.get("produto_ref") == tratado.get("produto_ref"),
            "plataforma": origem.get("plataforma") == tratado.get("plataforma"),
            "origem": origem.get("origem") == tratado.get("origem"),
            "campos_originais": (
                origem.get("campos_originais")
                == tratado.get("campos_originais")
            ),
        }
        for campo, igual in comparacoes.items():
            if not igual:
                divergencias.append(f"registro {indice}: {campo}")
        if len(divergencias) >= 5:
            break

    _adicionar(
        checks, "campos_originais_preservados", not divergencias,
        "nota, texto original, produto, plataforma, origem e campos_originais "
        "conferem" if not divergencias else "; ".join(divergencias),
    )

    notas_invalidas = [
        r.get("id_registro") for r in saida
        if r.get("nota") is not None and not 0 <= float(r["nota"]) <= 5
    ]
    _adicionar(
        checks, "notas_na_faixa_0_5", not notas_invalidas,
        f"notas fora da faixa={len(notas_invalidas)}", critico=False,
    )

    classificacoes_invalidas = [
        r.get("id_registro") for r in saida
        if r.get("validade_comentario") not in CLASSIFICACOES
    ]
    _adicionar(
        checks, "classificacoes_validas", not classificacoes_invalidas,
        f"invalidas={len(classificacoes_invalidas)}",
    )

    idiomas_invalidos = [
        r.get("id_registro") for r in saida
        if r.get("idioma") not in IDIOMAS
    ]
    _adicionar(
        checks, "idiomas_validos", not idiomas_invalidos,
        f"invalidos={len(idiomas_invalidos)}",
    )

    soma_validade = sum(
        1 for r in saida if r.get("validade_comentario") in CLASSIFICACOES
    )
    _adicionar(
        checks, "classes_somam_total", soma_validade == len(saida),
        f"classificados={soma_validade} total={len(saida)}",
    )

    grupos: dict[str, list[dict]] = defaultdict(list)
    for registro in saida:
        if registro.get("duplicado_suspeito"):
            grupo = registro.get("grupo_duplicata")
            if not grupo:
                grupos["<sem_grupo>"].append(registro)
            else:
                grupos[grupo].append(registro)
    problemas_dup = [
        grupo for grupo, membros in grupos.items()
        if len(membros) < 2
    ]
    nao_marcados = [
        r.get("id_registro") for r in saida
        if r.get("grupo_duplicata") and not r.get("duplicado_suspeito")
    ]
    _adicionar(
        checks, "duplicatas_consistentes",
        not problemas_dup and not nao_marcados,
        "grupos coerentes" if not problemas_dup and not nao_marcados
        else f"grupos invalidos={problemas_dup} nao_marcados={nao_marcados[:3]}",
    )

    emoji_divergente = [
        r.get("id_registro") for r in saida
        if bool(RE_EMOJI.search(texto(r.get("comentario_original"))))
        != bool(RE_EMOJI.search(texto(r.get("comentario_limpo"))))
    ]
    _adicionar(
        checks, "emojis_preservados", not emoji_divergente,
        f"registros com emoji removido={len(emoji_divergente)}",
    )

    _adicionar(
        checks, "base_bruta_intacta", hash_antes == hash_depois,
        "hash da base bruta estavel durante a execucao"
        if hash_antes == hash_depois else "base bruta mudou durante a execucao",
    )

    ok_originais, detalhe_originais = _verificar_originais()
    _adicionar(
        checks, "originais_e_backup_intactos", ok_originais, detalhe_originais,
    )

    criticos_ok = all(
        check["ok"] for check in checks if check["critico"]
    )
    return {
        "checks": checks,
        "avisos": [c for c in checks if not c["ok"] and not c["critico"]],
        "todos_ok": criticos_ok,
    }


# ---------------------------------------------------------------------------
# Apresentacao
# ---------------------------------------------------------------------------
def montar_base(saida: list[dict]) -> dict:
    catalogo = {}
    if CATALOGO.exists():
        try:
            with open(CATALOGO, encoding="utf-8-sig") as fh:
                dados_catalogo = json.load(fh)
            produtos = dados_catalogo.get("produtos") or []
            catalogo = {
                "arquivo": rel(CATALOGO),
                "produtos": len(produtos),
                "anuncios": sum(
                    len(produto.get("anuncios") or []) for produto in produtos
                ),
            }
        except Exception:
            catalogo = {"arquivo": rel(CATALOGO)}

    return {
        "schema_version": 1,
        "etapa": "2_limpeza",
        "gerado_em": agora_iso(),
        "base_origem": rel(ENTRADA),
        "total_registros": len(saida),
        "total_produtos": len({
            texto(r.get("produto_ref")).strip() or "sem_par" for r in saida
        }),
        "total_plataformas": len({r.get("plataforma") for r in saida}),
        "catalogo": catalogo,
        "observacoes": [
            "comentario_original preservado; comentario_limpo e derivado e "
            "nao substitui o original.",
            "Capitalizacao original preservada em comentario_original e "
            "comentario_limpo; comentario_minusculo e apenas uma versao "
            "para analise.",
            "Acentos, pontuacao e emojis preservados no texto limpo.",
            "duplicado_suspeito indica coincidencia de texto normalizado, "
            "nota e produto; nao afirma que veio do mesmo usuario.",
            "Nenhum registro foi excluido.",
        ],
        "registros": saida,
    }


def imprimir_resumo(relatorio: dict) -> None:
    totais = relatorio["totais"]
    print()
    print("=== RESUMO DA LIMPEZA ===")
    print(f"Avaliacoes processadas: {totais['avaliacoes_processadas']}")
    print(f"Com texto: {totais['com_texto']} | Sem texto: {totais['sem_texto']}")
    print(f"Por plataforma: {relatorio['por_plataforma']}")
    print(f"Por produto:    {relatorio['por_produto']}")
    print()
    print("Validade:")
    for nome, quantidade in sorted(relatorio["validade"].items()):
        print(f"  {nome:<28} {quantidade:>5}")
    print()
    print(f"Idiomas: {relatorio['idiomas']}")
    duplicatas = relatorio["duplicatas"]
    print(
        "Duplicatas suspeitas: "
        f"{duplicatas['grupos']} grupos | "
        f"{duplicatas['registros_em_grupos']} registros | "
        f"{duplicatas['registros_excedentes']} excedentes"
    )
    print(
        f"Emojis: {relatorio['emojis']['avaliacoes_com_emoji']} avaliacoes "
        f"({relatorio['emojis']['ocorrencias']} ocorrencias)"
    )
    print(
        "Artefatos removidos: "
        f"{relatorio['artefatos']['registros_com_artefatos']} registros"
    )
    print()
    print(
        f"{'Produto':<22} {'Total':>6} {'Texto':>6} {'Vazios':>7} "
        f"{'Curtos':>7} {'Validos':>8} {'Uteis':>6} {'Dupl.':>6}"
    )
    print("-" * 76)
    for produto, dados in relatorio["qualidade_por_produto"].items():
        nome = produto if len(produto) <= 21 else produto[:18] + "..."
        print(
            f"{nome:<22} {dados['total']:>6} {dados['com_texto']:>6} "
            f"{dados['comentarios_vazios']:>7} "
            f"{dados['comentarios_curtos']:>7} "
            f"{dados['comentarios_validos']:>8} "
            f"{dados['comentarios_potencialmente_uteis']:>6} "
            f"{dados['duplicados_suspeitos']:>6}"
        )


def imprimir_validacao(validacao: dict) -> None:
    print()
    print("=== VALIDACAO ===")
    for check in validacao["checks"]:
        if check["ok"]:
            marca = "[OK]   "
        elif check["critico"]:
            marca = "[FALHA]"
        else:
            marca = "[AVISO]"
        print(f"  {marca} {check['nome']}: {check['detalhe']}")
    print()
    if validacao["todos_ok"]:
        print("Resultado: OK - todos os checks criticos passaram.")
    else:
        print("Resultado: FALHOU - revise os checks criticos acima.")


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    configurar_saida()
    parser = argparse.ArgumentParser(
        description="Limpa e avalia a qualidade das avaliacoes unificadas"
    )
    parser.add_argument("--entrada", default=str(ENTRADA),
                        help="base bruta unificada (JSON)")
    parser.add_argument("--saida", default=str(SAIDA),
                        help="base tratada de saida (JSON)")
    parser.add_argument("--relatorio", default=str(RELATORIO),
                        help="relatorio de qualidade (JSON)")
    args = parser.parse_args(argv)

    entrada_path = resolver_caminho(args.entrada)
    saida_path = resolver_caminho(args.saida)
    relatorio_path = resolver_caminho(args.relatorio)

    if saida_path.resolve() == entrada_path.resolve():
        raise SystemExit(
            "A saida nao pode sobrescrever a base bruta unificada."
        )
    for caminho in (saida_path, relatorio_path):
        if caminho.resolve().parent == DIR_AVALIACOES.resolve():
            raise SystemExit(
                "As saidas nao podem ser gravadas dentro de dados/avaliacoes."
            )

    print("=== ETAPA 2 - LIMPEZA E QUALIDADE ===")
    print(f"Entrada: {rel(entrada_path)}")

    registros = carregar_base(entrada_path)
    validar_esquema_entrada(registros)

    if len(registros) != REGISTROS_ESPERADOS:
        raise SystemExit(
            f"Total de entrada divergente: {len(registros)} "
            f"(esperado {REGISTROS_ESPERADOS}). Nada foi gravado; "
            "investigue antes de continuar."
        )

    hash_antes = sha256_arquivo(entrada_path)
    tratados = limpar_registros(registros)
    hash_depois = sha256_arquivo(entrada_path)

    validacao = validar(registros, tratados, hash_antes, hash_depois)
    relatorio = montar_relatorio(tratados)
    relatorio["validacao"] = validacao

    if not validacao["todos_ok"]:
        imprimir_validacao(validacao)
        print()
        print("Nada foi gravado porque um check critico falhou.")
        return 1

    base = montar_base(tratados)
    escrever_json(saida_path, base)
    escrever_json(relatorio_path, relatorio)

    imprimir_resumo(relatorio)
    imprimir_validacao(validacao)
    print()
    print(f"Base tratada: {rel(saida_path)}")
    print(f"Relatorio:    {rel(relatorio_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
