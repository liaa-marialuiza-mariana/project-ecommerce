#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Etapa 1 - Integracao dos dados coletados.

Le os oito JSONs de dados/avaliacoes (e, opcionalmente, CSVs gerados pelos
coletores), padroniza os campos, associa cada registro ao catalogo de produtos
e gera:

    dados/dados_tratados/base_bruta_unificada.json
    dados/dados_tratados/relatorio_integracao.json

Regras:
- nenhum registro e descartado, inclusive avaliacoes sem texto;
- o texto original e preservado em comentario_original;
- todos os campos originais ficam em campos_originais;
- registros sem correspondencia no catalogo sao mantidos e sinalizados;
- os arquivos de dados/avaliacoes sao apenas lidos.

Uso:
    python processamento/integracao.py
    python processamento/integracao.py --csv avaliacoes/avaliacoes.csv
    python processamento/integracao.py --csv-dir avaliacoes

Saidas:
    base_bruta_unificada.json   base unificada, ainda sem limpeza de texto
    relatorio_integracao.json   contagens por arquivo, plataforma e produto
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DIR_DADOS = RAIZ / "dados"
DIR_JSON = DIR_DADOS / "avaliacoes"
DIR_TRATADOS = DIR_DADOS / "dados_tratados"
CATALOGO = DIR_DADOS / "produtos.json"
MANIFESTO = DIR_DADOS / "manifesto_originais.json"
DIR_BACKUP = DIR_DADOS / "_backup_originais"
SAIDA = DIR_TRATADOS / "base_bruta_unificada.json"
RELATORIO = DIR_TRATADOS / "relatorio_integracao.json"

ARQUIVOS_JSON_ESPERADOS = 8
REGISTROS_ESPERADOS = 1071
PRODUTOS_ESPERADOS = 4
ANUNCIOS_ESPERADOS = 8

ALIAS_PLATAFORMA = ("plataforma", "fonte", "source")
ALIAS_TITULO = ("titulo_produto", "produto", "product", "titulo", "title")
ALIAS_ID_PRODUTO = ("id_produto", "product_id", "asin", "mlb")
ALIAS_NOTA = ("nota", "stars", "rating", "nota_avaliacao")
ALIAS_TEXTO = ("comentario", "review_text", "texto", "review", "comment")
ALIAS_DATA = ("data", "review_date", "date", "data_avaliacao")
ALIAS_PAIS = ("pais", "country")
ALIAS_URL = ("url_produto", "url", "product_url")
ALIAS_COLETADO = ("coletado_em", "collected_at")
ALIAS_ID_AVALIACAO = ("id_avaliacao", "review_id", "id")
ALIAS_PRODUTO_REF = ("produto_ref",)


# ---------------------------------------------------------------------------
# Utilidades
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


def resolver_caminho(valor: str | Path) -> Path:
    caminho = Path(valor)
    return caminho if caminho.is_absolute() else (RAIZ / caminho)


def texto(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, str):
        return valor
    return str(valor)


def numero(valor):
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    bruto = texto(valor).strip().replace(",", ".")
    if not bruto:
        return None
    try:
        return float(bruto)
    except ValueError:
        return None


def normalizar_plataforma(valor) -> str:
    bruto = unicodedata.normalize(
        "NFKD", texto(valor).strip().lower()
    ).encode("ascii", "ignore").decode("ascii")
    chave = re.sub(r"[^a-z0-9]+", "_", bruto).strip("_")
    if chave in {"amazon", "amazon_br", "amazon_brasil", "amz"}:
        return "amazon"
    if chave in {"mercadolivre", "mercado_livre", "mercadolibre", "meli", "ml"}:
        return "mercadolivre"
    return chave or "desconhecida"


def normalizar_titulo(valor) -> str:
    bruto = unicodedata.normalize(
        "NFKD", texto(valor)
    ).encode("ascii", "ignore").decode("ascii").lower()
    bruto = re.sub(r"[^a-z0-9]+", " ", bruto)
    return re.sub(r"\s+", " ", bruto).strip()


def primeiro_presente(registro: dict, chaves: tuple[str, ...]):
    for chave in chaves:
        if chave in registro and registro[chave] is not None:
            return registro[chave]
    return ""


def inferir_tipo_id(plataforma: str, id_produto: str) -> str:
    if not id_produto:
        return "ausente"
    if id_produto.startswith("PROV-"):
        return "provisorio"
    if plataforma == "mercadolivre" and id_produto.upper().startswith("MLB"):
        return "mlb"
    if plataforma == "amazon" and re.fullmatch(r"[A-Z0-9]{10}", id_produto):
        return "asin"
    return "desconhecido"


def chave_registro(origem: dict, plataforma: str, id_produto: str,
                   nota, comentario: str) -> str:
    base = "|".join(
        [
            origem.get("arquivo", ""),
            str(origem.get("indice", "")),
            plataforma,
            id_produto,
            "" if nota is None else f"{nota:g}",
            comentario,
        ]
    )
    return "AV1-" + hashlib.sha256(base.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Catalogo
# ---------------------------------------------------------------------------
def carregar_catalogo(caminho: Path) -> dict:
    if not caminho.exists():
        raise SystemExit(f"Catalogo nao encontrado: {rel(caminho)}")
    with open(caminho, encoding="utf-8-sig") as fh:
        catalogo = json.load(fh)

    produtos = catalogo.get("produtos") or []
    if not isinstance(produtos, list) or not produtos:
        raise SystemExit("Catalogo sem lista de produtos.")

    por_ref: dict[str, dict] = {}
    por_id: dict[tuple[str, str], dict] = {}
    por_arquivo: dict[str, dict] = {}
    por_titulo: dict[tuple[str, str], list[dict]] = defaultdict(list)
    anuncios: list[dict] = []

    for produto in produtos:
        ref = texto(produto.get("produto_ref")).strip()
        if not ref:
            raise SystemExit("Produto do catalogo sem produto_ref.")
        if ref in por_ref:
            raise SystemExit(f"produto_ref duplicado no catalogo: {ref}")
        por_ref[ref] = produto

        for bruto in produto.get("anuncios") or []:
            anuncio = dict(bruto)
            anuncio["_produto_ref"] = ref
            plataforma = normalizar_plataforma(anuncio.get("plataforma"))
            anuncio["plataforma"] = plataforma
            identificador = texto(anuncio.get("id_produto")).strip()
            if not plataforma or not identificador:
                raise SystemExit(
                    f"Anuncio incompleto em {ref}: plataforma={plataforma!r} "
                    f"id_produto={identificador!r}"
                )
            if "id_confiavel" not in anuncio:
                anuncio["id_confiavel"] = bool(identificador)
            if not isinstance(anuncio["id_confiavel"], bool):
                raise SystemExit(
                    f"id_confiavel deve ser booleano em {ref}/{identificador}"
                )
            anuncio["id_tipo"] = (
                texto(anuncio.get("id_tipo")).strip()
                or inferir_tipo_id(plataforma, identificador)
            )
            anuncios.append(anuncio)

            chave_id = (plataforma, identificador)
            if chave_id in por_id:
                raise SystemExit(f"id_produto duplicado no catalogo: {chave_id}")
            por_id[chave_id] = anuncio

            arquivo = Path(texto(anuncio.get("arquivo_origem")).strip()).name
            if arquivo:
                if arquivo in por_arquivo:
                    raise SystemExit(f"arquivo_origem duplicado no catalogo: {arquivo}")
                anuncio["arquivo_origem"] = arquivo
                por_arquivo[arquivo] = anuncio

            titulo = normalizar_titulo(anuncio.get("titulo_anuncio"))
            if titulo:
                por_titulo[(plataforma, titulo)].append(anuncio)

    indices = {
        "por_ref": por_ref,
        "por_id": por_id,
        "por_arquivo": por_arquivo,
        "por_titulo": por_titulo,
    }
    return {
        "catalogo": catalogo,
        "produtos": produtos,
        "anuncios": anuncios,
        "indices": indices,
    }


def resolver_produto(plataforma: str, id_produto: str, arquivo: str,
                     titulo: str, produto_ref_csv: str,
                     indices: dict) -> tuple[dict | None, str | None, str, str]:
    """Devolve (anuncio, produto_ref, correspondencia, motivo)."""
    if produto_ref_csv and produto_ref_csv in indices["por_ref"]:
        produto = indices["por_ref"][produto_ref_csv]
        anuncio = next(
            (a for a in produto.get("anuncios", [])
             if normalizar_plataforma(a.get("plataforma")) == plataforma),
            None,
        )
        return anuncio, produto_ref_csv, "produto_ref", ""

    if id_produto:
        anuncio = indices["por_id"].get((plataforma, id_produto))
        if anuncio is not None:
            return anuncio, anuncio["_produto_ref"], "id_produto", ""

    if arquivo:
        anuncio = indices["por_arquivo"].get(Path(arquivo).name)
        if anuncio is not None:
            return anuncio, anuncio["_produto_ref"], "arquivo_origem", ""

    chave_titulo = (plataforma, normalizar_titulo(titulo))
    candidatos = indices["por_titulo"].get(chave_titulo, [])
    if len(candidatos) == 1:
        anuncio = candidatos[0]
        return anuncio, anuncio["_produto_ref"], "titulo_exato", ""
    if len(candidatos) > 1:
        return None, None, "sem_par", "titulo_ambiguo"

    return None, None, "sem_par", "nao_encontrado_no_catalogo"


# ---------------------------------------------------------------------------
# Leitura das fontes
# ---------------------------------------------------------------------------
def ler_json_avaliacoes(caminho: Path) -> list[dict]:
    with open(caminho, encoding="utf-8-sig") as fh:
        dados = json.load(fh)
    if isinstance(dados, list):
        registros = dados
    elif isinstance(dados, dict):
        registros = None
        for chave in ("registros", "avaliacoes", "reviews", "data"):
            if isinstance(dados.get(chave), list):
                registros = dados[chave]
                break
        if registros is None:
            raise ValueError(f"Formato de JSON nao reconhecido: {caminho.name}")
    else:
        raise ValueError(f"Formato de JSON nao reconhecido: {caminho.name}")

    for indice, registro in enumerate(registros, 1):
        if not isinstance(registro, dict):
            raise ValueError(
                f"{caminho.name}: registro {indice} nao e um objeto JSON."
            )
    return registros


def csv_compativel(colunas) -> tuple[bool, str]:
    conjunto = set(colunas or [])
    if not conjunto & set(ALIAS_PLATAFORMA):
        return False, "sem coluna de plataforma/fonte"
    if not conjunto & set(ALIAS_TEXTO):
        return False, "sem coluna de comentario/texto"
    if not conjunto & set(ALIAS_NOTA):
        return False, "sem coluna de nota/estrelas"
    return True, ""


def ler_csv_avaliacoes(caminho: Path) -> tuple[list[dict], str]:
    with open(caminho, encoding="utf-8-sig", newline="") as fh:
        leitor = csv.DictReader(fh)
        colunas = leitor.fieldnames or []
        compativel, motivo = csv_compativel(colunas)
        if not compativel:
            return [], motivo
        linhas = []
        for linha in leitor:
            linhas.append({chave: (valor if valor is not None else "")
                           for chave, valor in linha.items()})
        return linhas, ""


def extrair_campos(registro: dict) -> dict:
    return {
        "plataforma": normalizar_plataforma(
            primeiro_presente(registro, ALIAS_PLATAFORMA)
        ),
        "titulo": texto(primeiro_presente(registro, ALIAS_TITULO)),
        "id_produto": texto(primeiro_presente(registro, ALIAS_ID_PRODUTO)).strip(),
        "nota_bruta": primeiro_presente(registro, ALIAS_NOTA),
        "comentario": texto(primeiro_presente(registro, ALIAS_TEXTO)),
        "data": texto(primeiro_presente(registro, ALIAS_DATA)),
        "pais": texto(primeiro_presente(registro, ALIAS_PAIS)),
        "url": texto(primeiro_presente(registro, ALIAS_URL)),
        "coletado_em": texto(primeiro_presente(registro, ALIAS_COLETADO)),
        "id_avaliacao_original": texto(
            primeiro_presente(registro, ALIAS_ID_AVALIACAO)
        ),
        "produto_ref_csv": texto(
            primeiro_presente(registro, ALIAS_PRODUTO_REF)
        ).strip(),
    }


def montar_registro(bruto: dict, campos: dict, anuncio: dict | None,
                    produto_ref: str | None, correspondencia: str,
                    motivo: str, origem: dict) -> dict:
    plataforma = campos["plataforma"]
    id_original = campos["id_produto"]
    nota = numero(campos["nota_bruta"])
    comentario = campos["comentario"]

    id_catalogo = texto((anuncio or {}).get("id_produto")).strip()
    if anuncio is not None:
        id_confiavel = bool(anuncio.get("id_confiavel", bool(id_original)))
        id_tipo = texto(anuncio.get("id_tipo")).strip() or inferir_tipo_id(
            plataforma, id_original
        )
    else:
        id_confiavel = bool(id_original)
        id_tipo = inferir_tipo_id(plataforma, id_original)

    titulo_original = campos["titulo"]
    if titulo_original.strip():
        titulo = titulo_original
        titulo_origem = "arquivo"
    elif anuncio is not None and texto(anuncio.get("titulo_anuncio")).strip():
        titulo = texto(anuncio.get("titulo_anuncio"))
        titulo_origem = "catalogo"
    else:
        titulo = ""
        titulo_origem = ""

    url_original = campos["url"]
    if url_original.strip():
        url = url_original
        url_origem = "arquivo"
    elif anuncio is not None and texto(anuncio.get("url_produto")).strip():
        url = texto(anuncio.get("url_produto"))
        url_origem = "catalogo"
    else:
        url = ""
        url_origem = ""

    registro = {
        "id_registro": chave_registro(
            origem, plataforma, id_original, nota, comentario
        ),
        "produto_ref": produto_ref,
        "correspondencia": correspondencia,
        "correspondencia_motivo": motivo,
        "plataforma": plataforma,
        "id_produto": id_original,
        "id_produto_catalogo": id_catalogo,
        "id_confiavel": id_confiavel,
        "id_tipo": id_tipo,
        "titulo_produto": titulo,
        "titulo_produto_origem": titulo_origem,
        "url_produto": url,
        "url_produto_origem": url_origem,
        "variante": (anuncio or {}).get("variante"),
        "nota": nota,
        "comentario_original": comentario,
        "tem_texto": bool(comentario.strip()),
        "data": campos["data"],
        "pais": campos["pais"],
        "coletado_em": campos["coletado_em"],
        "id_avaliacao_original": campos["id_avaliacao_original"],
        "origem": origem,
        "campos_originais": bruto,
    }
    return registro


# ---------------------------------------------------------------------------
# Processamento
# ---------------------------------------------------------------------------
def processar(json_paths: list[Path], csv_paths: list[Path],
              catalogo_info: dict) -> tuple[list[dict], list[dict], list[dict], int, int]:
    indices = catalogo_info["indices"]
    registros: list[dict] = []
    fontes: list[dict] = []
    csv_ignorados: list[dict] = []
    total_json = 0
    total_csv = 0

    for caminho in json_paths:
        dados = ler_json_avaliacoes(caminho)
        total_json += len(dados)
        fontes.append(
            {
                "arquivo": caminho.name,
                "caminho": rel(caminho),
                "formato": "json",
                "registros": len(dados),
            }
        )
        for indice, bruto in enumerate(dados, 1):
            campos = extrair_campos(bruto)
            origem = {
                "arquivo": caminho.name,
                "formato": "json",
                "indice": indice,
            }
            anuncio, produto_ref, correspondencia, motivo = resolver_produto(
                campos["plataforma"], campos["id_produto"], caminho.name,
                campos["titulo"], campos["produto_ref_csv"], indices,
            )
            registros.append(
                montar_registro(
                    bruto, campos, anuncio, produto_ref,
                    correspondencia, motivo, origem,
                )
            )

    for caminho in csv_paths:
        linhas, motivo = ler_csv_avaliacoes(caminho)
        if motivo:
            csv_ignorados.append(
                {"arquivo": rel(caminho), "motivo": motivo}
            )
            print(f"  [AVISO] CSV ignorado ({motivo}): {rel(caminho)}")
            continue
        total_csv += len(linhas)
        fontes.append(
            {
                "arquivo": rel(caminho),
                "caminho": rel(caminho),
                "formato": "csv",
                "registros": len(linhas),
            }
        )
        for indice, bruto in enumerate(linhas, 1):
            campos = extrair_campos(bruto)
            origem = {
                "arquivo": rel(caminho),
                "formato": "csv",
                "indice": indice,
                "linha": indice + 1,
            }
            anuncio, produto_ref, correspondencia, motivo_resolucao = resolver_produto(
                campos["plataforma"], campos["id_produto"], caminho.name,
                campos["titulo"], campos["produto_ref_csv"], indices,
            )
            registros.append(
                montar_registro(
                    bruto, campos, anuncio, produto_ref,
                    correspondencia, motivo_resolucao, origem,
                )
            )

    return registros, fontes, csv_ignorados, total_json, total_csv


# ---------------------------------------------------------------------------
# Relatorio e validacao
# ---------------------------------------------------------------------------
def montar_relatorio(registros: list[dict], fontes: list[dict],
                     csv_ignorados: list[dict], total_json: int,
                     total_csv: int, catalogo_info: dict,
                     json_paths: list[Path]) -> dict:
    por_plataforma = Counter(r["plataforma"] for r in registros)
    por_produto = Counter(r["produto_ref"] or "sem_par" for r in registros)
    por_produto_plataforma: dict[str, dict[str, int]] = defaultdict(
        lambda: defaultdict(int)
    )
    for registro in registros:
        ref = registro["produto_ref"] or "sem_par"
        por_produto_plataforma[ref][registro["plataforma"]] += 1

    sem_correspondencia = [
        {
            "id_registro": r["id_registro"],
            "arquivo": r["origem"]["arquivo"],
            "indice": r["origem"]["indice"],
            "plataforma": r["plataforma"],
            "id_produto": r["id_produto"],
            "titulo_produto": r["titulo_produto"],
            "motivo": r["correspondencia_motivo"],
        }
        for r in registros
        if r["correspondencia"] == "sem_par"
    ]

    campos_ausentes = {
        "data": sum(1 for r in registros if not r["data"].strip()),
        "pais": sum(1 for r in registros if not r["pais"].strip()),
        "url_produto": sum(1 for r in registros if not r["url_produto"].strip()),
        "id_produto_original": sum(1 for r in registros if not r["id_produto"]),
        "id_avaliacao_original": sum(
            1 for r in registros if not r["id_avaliacao_original"].strip()
        ),
        "comentario_vazio": sum(1 for r in registros if not r["tem_texto"]),
        "nota_ausente": sum(1 for r in registros if r["nota"] is None),
    }
    notas_fora_faixa = sum(
        1 for r in registros
        if r["nota"] is not None and not 0 <= r["nota"] <= 5
    )

    contagem_por_origem = Counter(
        (r["origem"]["arquivo"], r["origem"]["formato"]) for r in registros
    )
    por_arquivo = []
    for fonte in fontes:
        chave = (fonte["arquivo"], fonte["formato"])
        sub = [r for r in registros
               if r["origem"]["arquivo"] == fonte["arquivo"]
               and r["origem"]["formato"] == fonte["formato"]]
        por_arquivo.append(
            {
                "arquivo": fonte["arquivo"],
                "caminho": fonte["caminho"],
                "formato": fonte["formato"],
                "registros_lidos": fonte["registros"],
                "registros_na_base": contagem_por_origem[chave],
                "por_plataforma": dict(Counter(r["plataforma"] for r in sub)),
                "por_produto": dict(
                    Counter(r["produto_ref"] or "sem_par" for r in sub)
                ),
                "sem_correspondencia": sum(
                    1 for r in sub if r["correspondencia"] == "sem_par"
                ),
            }
        )

    return {
        "schema_version": 1,
        "etapa": "1_integracao",
        "gerado_em": agora_iso(),
        "entrada": {
            "arquivos_json": len(json_paths),
            "arquivos_csv": len(fontes) - len(json_paths),
            "registros_json": total_json,
            "registros_csv": total_csv,
            "registros_total": total_json + total_csv,
        },
        "saida": {
            "registros": len(registros),
            "produtos_catalogo": len(catalogo_info["produtos"]),
            "anuncios_catalogo": len(catalogo_info["anuncios"]),
        },
        "fontes": fontes,
        "csv_ignorados": csv_ignorados,
        "por_arquivo": por_arquivo,
        "por_plataforma": dict(por_plataforma),
        "por_produto": dict(por_produto),
        "por_produto_plataforma": {
            ref: dict(plataformas)
            for ref, plataformas in por_produto_plataforma.items()
        },
        "sem_correspondencia": {
            "total": len(sem_correspondencia),
            "registros": sem_correspondencia,
        },
        "campos_ausentes": campos_ausentes,
        "notas_fora_faixa": notas_fora_faixa,
    }


def adicionar_check(checks: list[dict], nome: str, ok: bool,
                    detalhe: str, critico: bool = True) -> None:
    checks.append(
        {"nome": nome, "ok": bool(ok), "critico": critico, "detalhe": detalhe}
    )


def validar(registros: list[dict], fontes: list[dict],
            json_paths: list[Path], total_json: int, total_csv: int,
            catalogo_info: dict, hashes_antes: dict[str, str],
            hashes_depois: dict[str, str]) -> dict:
    checks: list[dict] = []

    if not MANIFESTO.exists():
        adicionar_check(
            checks, "manifesto_existe", False,
            f"nao encontrado: {rel(MANIFESTO)}"
        )
        manifesto = {}
    else:
        with open(MANIFESTO, encoding="utf-8") as fh:
            manifesto = json.load(fh)
        adicionar_check(
            checks, "manifesto_existe", True, rel(MANIFESTO)
        )

    entradas_manifesto = manifesto.get("arquivos") or []
    adicionar_check(
        checks, "manifesto_total_1071",
        manifesto.get("total_avaliacoes") == REGISTROS_ESPERADOS,
        f"manifesto={manifesto.get('total_avaliacoes')} esperado={REGISTROS_ESPERADOS}",
    )
    adicionar_check(
        checks, "manifesto_oito_arquivos",
        len(entradas_manifesto) == ARQUIVOS_JSON_ESPERADOS,
        f"manifesto={len(entradas_manifesto)} esperado={ARQUIVOS_JSON_ESPERADOS}",
    )

    problemas_originais = []
    problemas_backup = []
    for entrada in entradas_manifesto:
        nome = entrada.get("nome", "")
        original = DIR_JSON / nome
        copia = DIR_BACKUP / nome
        if not original.exists():
            problemas_originais.append(f"{nome}: ausente")
        elif sha256_arquivo(original) != entrada.get("sha256"):
            problemas_originais.append(f"{nome}: hash diferente")
        if not copia.exists():
            problemas_backup.append(f"{nome}: copia ausente")
        elif sha256_arquivo(copia) != entrada.get("sha256_copia"):
            problemas_backup.append(f"{nome}: hash da copia diferente")

    adicionar_check(
        checks, "originais_intactos", not problemas_originais,
        "todos os hashes conferem" if not problemas_originais
        else "; ".join(problemas_originais),
    )
    adicionar_check(
        checks, "backup_intacto", not problemas_backup,
        "todas as copias conferem" if not problemas_backup
        else "; ".join(problemas_backup),
    )

    estaveis = hashes_antes == hashes_depois
    adicionar_check(
        checks, "originais_estaveis_na_execucao", estaveis,
        "nenhuma alteracao durante a execucao" if estaveis
        else "hash mudou durante a execucao",
    )

    adicionar_check(
        checks, "arquivos_json_processados",
        len(json_paths) == ARQUIVOS_JSON_ESPERADOS,
        f"processados={len(json_paths)} esperado={ARQUIVOS_JSON_ESPERADOS}",
    )
    adicionar_check(
        checks, "registros_json_1071", total_json == REGISTROS_ESPERADOS,
        f"lidos={total_json} esperado={REGISTROS_ESPERADOS}",
    )

    total_lido = total_json + total_csv
    adicionar_check(
        checks, "sem_perda_de_registros", len(registros) == total_lido,
        f"entrada={total_lido} saida={len(registros)}",
    )
    adicionar_check(
        checks, "produtos_catalogo",
        len(catalogo_info["produtos"]) == PRODUTOS_ESPERADOS,
        f"catalogo={len(catalogo_info['produtos'])} esperado={PRODUTOS_ESPERADOS}",
    )
    adicionar_check(
        checks, "anuncios_catalogo",
        len(catalogo_info["anuncios"]) == ANUNCIOS_ESPERADOS,
        f"catalogo={len(catalogo_info['anuncios'])} esperado={ANUNCIOS_ESPERADOS}",
    )

    sem_par = sum(1 for r in registros if r["correspondencia"] == "sem_par")
    adicionar_check(
        checks, "sem_correspondencia", sem_par == 0,
        f"registros sem par={sem_par}", critico=False,
    )

    ids = [r["id_registro"] for r in registros]
    adicionar_check(
        checks, "ids_registro_unicos", len(ids) == len(set(ids)),
        f"ids={len(ids)} unicos={len(set(ids))}",
    )

    desconhecidas = sum(1 for r in registros if r["plataforma"] == "desconhecida")
    adicionar_check(
        checks, "plataformas_reconhecidas", desconhecidas == 0,
        f"registros com plataforma desconhecida={desconhecidas}", critico=False,
    )

    fora_faixa = sum(
        1 for r in registros
        if r["nota"] is not None and not 0 <= r["nota"] <= 5
    )
    adicionar_check(
        checks, "notas_na_faixa_0_5", fora_faixa == 0,
        f"notas fora da faixa={fora_faixa}", critico=False,
    )

    campos_obrigatorios = {
        "id_registro", "produto_ref", "correspondencia", "plataforma",
        "id_produto", "titulo_produto", "nota", "comentario_original",
        "data", "pais", "origem", "campos_originais",
    }
    faltantes = [
        r["id_registro"] for r in registros
        if not campos_obrigatorios.issubset(r.keys())
    ]
    adicionar_check(
        checks, "campos_obrigatorios", not faltantes,
        "todos presentes" if not faltantes
        else f"{len(faltantes)} registros com campos faltantes",
    )

    contagem_json_por_arquivo = Counter(
        r["origem"]["arquivo"] for r in registros
        if r["origem"]["formato"] == "json"
    )
    divergencias = []
    for caminho in json_paths:
        lidos = len(ler_json_avaliacoes(caminho))
        na_base = contagem_json_por_arquivo[caminho.name]
        if lidos != na_base:
            divergencias.append(f"{caminho.name}: {lidos} -> {na_base}")
    adicionar_check(
        checks, "contagem_por_arquivo", not divergencias,
        "cada JSON teve todos os registros preservados" if not divergencias
        else "; ".join(divergencias),
    )

    arquivos_catalogo_ausentes = [
        a.get("arquivo_origem") for a in catalogo_info["anuncios"]
        if a.get("arquivo_origem")
        and not (DIR_JSON / a["arquivo_origem"]).exists()
    ]
    adicionar_check(
        checks, "arquivos_do_catalogo_existem",
        not arquivos_catalogo_ausentes,
        "todos os arquivos_origem existem" if not arquivos_catalogo_ausentes
        else f"ausentes: {arquivos_catalogo_ausentes}",
        critico=False,
    )

    criticos_ok = all(c["ok"] for c in checks if c["critico"])
    return {
        "checks": checks,
        "avisos": [c for c in checks if not c["ok"] and not c["critico"]],
        "todos_ok": criticos_ok,
    }


# ---------------------------------------------------------------------------
# Apresentacao
# ---------------------------------------------------------------------------
def imprimir_resumo(relatorio: dict) -> None:
    entrada = relatorio["entrada"]
    saida = relatorio["saida"]
    print()
    print("=== RESUMO DA INTEGRACAO ===")
    print(
        f"Entrada: {entrada['registros_total']} registros "
        f"({entrada['arquivos_json']} JSON, {entrada['arquivos_csv']} CSV)"
    )
    print(
        f"Saida:   {saida['registros']} registros | "
        f"{saida['produtos_catalogo']} produtos | "
        f"{saida['anuncios_catalogo']} anuncios"
    )
    print()
    print(f"{'Arquivo':<62} {'Form.':<5} {'Reg.':>5}  Plataformas / produtos")
    print("-" * 120)
    for item in relatorio["por_arquivo"]:
        detalhe = ", ".join(
            f"{plat}={qtd}"
            for plat, qtd in item["por_plataforma"].items()
        )
        produtos = ", ".join(
            f"{ref}={qtd}" for ref, qtd in item["por_produto"].items()
        )
        nome = item["arquivo"]
        if len(nome) > 60:
            nome = nome[:57] + "..."
        print(
            f"{nome:<62} {item['formato']:<5} "
            f"{item['registros_na_base']:>5}  {detalhe} | {produtos}"
        )
    print("-" * 120)
    print("Por plataforma:", relatorio["por_plataforma"])
    print("Por produto:   ", relatorio["por_produto"])
    print("Sem par:       ", relatorio["sem_correspondencia"]["total"])
    print("Campos ausentes:", relatorio["campos_ausentes"])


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
        description="Integra os JSONs/CSVs coletados em uma base bruta unificada"
    )
    parser.add_argument("--json-dir", default=str(DIR_JSON),
                        help="pasta com os JSONs de avaliacoes")
    parser.add_argument("--catalogo", default=str(CATALOGO),
                        help="caminho do catalogo de produtos")
    parser.add_argument("--saida", default=str(SAIDA),
                        help="caminho da base bruta unificada")
    parser.add_argument("--relatorio", default=str(RELATORIO),
                        help="caminho do relatorio de integracao")
    parser.add_argument("--csv", action="append", default=[],
                        metavar="ARQUIVO",
                        help="CSV do coletor (pode repetir a opcao)")
    parser.add_argument("--csv-dir", default=None, metavar="PASTA",
                        help="le todos os CSVs compativeis de uma pasta")
    args = parser.parse_args(argv)

    json_dir = resolver_caminho(args.json_dir)
    catalogo_path = resolver_caminho(args.catalogo)
    saida_path = resolver_caminho(args.saida)
    relatorio_path = resolver_caminho(args.relatorio)

    if not json_dir.is_dir():
        raise SystemExit(f"Pasta de JSONs nao encontrada: {rel(json_dir)}")
    if saida_path.resolve().parent == json_dir.resolve():
        raise SystemExit(
            "A base de saida nao pode ser gravada dentro de dados/avaliacoes."
        )

    json_paths = sorted(json_dir.glob("*.json"), key=lambda p: p.name.lower())
    if not json_paths:
        raise SystemExit(f"Nenhum JSON em {rel(json_dir)}")

    csv_paths: list[Path] = []
    for valor in args.csv:
        caminho = resolver_caminho(valor)
        if not caminho.exists():
            raise SystemExit(f"CSV nao encontrado: {rel(caminho)}")
        csv_paths.append(caminho)
    if args.csv_dir:
        pasta_csv = resolver_caminho(args.csv_dir)
        if not pasta_csv.is_dir():
            raise SystemExit(f"Pasta de CSVs nao encontrada: {rel(pasta_csv)}")
        csv_paths.extend(
            sorted(pasta_csv.glob("*.csv"), key=lambda p: p.name.lower())
        )
    csv_paths = sorted({p.resolve() for p in csv_paths}, key=lambda p: p.name.lower())

    print("=== ETAPA 1 - INTEGRACAO ===")
    print(f"JSONs:    {len(json_paths)} arquivo(s) em {rel(json_dir)}")
    print(f"CSVs:     {len(csv_paths)} arquivo(s)")
    print(f"Catalogo: {rel(catalogo_path)}")

    catalogo_info = carregar_catalogo(catalogo_path)
    print(
        f"Catalogo: {len(catalogo_info['produtos'])} produtos, "
        f"{len(catalogo_info['anuncios'])} anuncios"
    )

    hashes_antes = {p.name: sha256_arquivo(p) for p in json_paths}

    registros, fontes, csv_ignorados, total_json, total_csv = processar(
        json_paths, csv_paths, catalogo_info
    )

    validacao = validar(
        registros, fontes, json_paths, total_json, total_csv,
        catalogo_info, hashes_antes,
        {p.name: sha256_arquivo(p) for p in json_paths},
    )

    base = {
        "schema_version": 1,
        "etapa": "1_integracao",
        "gerado_em": agora_iso(),
        "total_registros": len(registros),
        "total_arquivos_json": len(json_paths),
        "total_arquivos_csv": len(fontes) - len(json_paths),
        "catalogo": {
            "arquivo": rel(catalogo_path),
            "produtos": len(catalogo_info["produtos"]),
            "anuncios": len(catalogo_info["anuncios"]),
        },
        "registros": registros,
    }
    escrever_json(saida_path, base)

    relatorio = montar_relatorio(
        registros, fontes, csv_ignorados, total_json, total_csv,
        catalogo_info, json_paths,
    )
    relatorio["validacao"] = validacao
    escrever_json(relatorio_path, relatorio)

    imprimir_resumo(relatorio)
    imprimir_validacao(validacao)
    print()
    print(f"Base bruta: {rel(saida_path)}")
    print(f"Relatorio:  {rel(relatorio_path)}")

    return 0 if validacao["todos_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
