#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Etapa 0 - Seguranca dos dados originais.

Cria uma copia de seguranca dos JSONs de dados/avaliacoes e gere um manifesto
com nome, tamanho, SHA-256 e quantidade de avaliacoes de cada arquivo.

Os arquivos originais sao apenas lidos. Nada e renomeado, sobrescrito ou
excluido.

Uso:
    python processamento/seguranca_dados.py --criar
    python processamento/seguranca_dados.py --verificar
    python processamento/seguranca_dados.py            (cria se nao existir; senao verifica)

Saidas:
    dados/_backup_originais/            copia byte a byte dos 8 JSONs
    dados/manifesto_originais.json      manifesto com hashes e contagens
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DIR_ORIGEM = RAIZ / "dados" / "avaliacoes"
DIR_BACKUP = RAIZ / "dados" / "_backup_originais"
MANIFESTO = RAIZ / "dados" / "manifesto_originais.json"

TOTAL_ESPERADO = 1071
ARQUIVOS_ESPERADOS = 8


def _configurar_saida() -> None:
    """Garante acentos no console do Windows sem quebrar a execucao."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def agora_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def rel(caminho: Path) -> str:
    """Caminho relativo a raiz do projeto, com barras normais."""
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


def contar_avaliacoes(caminho: Path) -> int:
    """Conta os registros de um JSON de avaliacoes (lista ou envelope)."""
    with open(caminho, encoding="utf-8-sig") as fh:
        dados = json.load(fh)
    if isinstance(dados, list):
        return len(dados)
    if isinstance(dados, dict):
        for chave in ("registros", "avaliacoes", "reviews", "data"):
            valor = dados.get(chave)
            if isinstance(valor, list):
                return len(valor)
    raise ValueError(f"Formato de JSON nao reconhecido em {caminho.name}")


def listar_originais() -> list[Path]:
    if not DIR_ORIGEM.is_dir():
        raise SystemExit(f"Pasta de origem nao encontrada: {rel(DIR_ORIGEM)}")
    arquivos = sorted(DIR_ORIGEM.glob("*.json"), key=lambda p: p.name.lower())
    if len(arquivos) != ARQUIVOS_ESPERADOS:
        raise SystemExit(
            f"Esperava {ARQUIVOS_ESPERADOS} JSONs em {rel(DIR_ORIGEM)}, "
            f"encontrei {len(arquivos)}."
        )
    return arquivos


def _escrever_json(caminho: Path, conteudo: dict) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_suffix(caminho.suffix + ".tmp")
    temporario.write_text(
        json.dumps(conteudo, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporario.replace(caminho)


def criar_manifesto() -> int:
    arquivos = listar_originais()
    DIR_BACKUP.mkdir(parents=True, exist_ok=True)

    entradas = []
    total = 0
    print("=== ETAPA 0 - COPIA DE SEGURANCA E MANIFESTO ===")
    for origem in arquivos:
        hash_origem = sha256_arquivo(origem)
        quantidade = contar_avaliacoes(origem)
        total += quantidade

        destino = DIR_BACKUP / origem.name
        if destino.exists():
            hash_copia = sha256_arquivo(destino)
            if hash_copia != hash_origem:
                raise SystemExit(
                    f"Backup divergente para {origem.name}. "
                    "Nada foi sobrescrito. Investigue antes de continuar."
                )
            acao = "copia existente validada"
        else:
            shutil.copy2(origem, destino)
            hash_copia = sha256_arquivo(destino)
            if hash_copia != hash_origem:
                raise SystemExit(
                    f"Falha ao copiar {origem.name}: hash da copia difere do original."
                )
            acao = "copia criada"

        entradas.append(
            {
                "nome": origem.name,
                "caminho_original": rel(origem),
                "tamanho_bytes": origem.stat().st_size,
                "sha256": hash_origem,
                "quantidade_avaliacoes": quantidade,
                "copia_seguranca": rel(destino),
                "sha256_copia": hash_copia,
            }
        )
        print(
            f"  [OK] {origem.name} | {quantidade} avaliacoes | "
            f"{origem.stat().st_size} bytes | {acao}"
        )

    if total != TOTAL_ESPERADO:
        raise SystemExit(
            f"Total de avaliacoes divergente: {total} (esperado {TOTAL_ESPERADO}). "
            "Manifesto nao foi gravado."
        )

    manifesto = {
        "schema_version": 1,
        "gerado_em": agora_iso(),
        "algoritmo": "sha256",
        "diretorio_origem": rel(DIR_ORIGEM),
        "diretorio_backup": rel(DIR_BACKUP),
        "total_arquivos": len(entradas),
        "total_avaliacoes": total,
        "observacao": (
            "Arquivos originais preservados e somente lidos. "
            "As copias em dados/_backup_originais sao byte a byte identicas."
        ),
        "arquivos": entradas,
    }
    _escrever_json(MANIFESTO, manifesto)

    print()
    print(f"Manifesto: {rel(MANIFESTO)}")
    print(f"Backup:    {rel(DIR_BACKUP)}")
    print(f"Total:     {total} avaliacoes em {len(entradas)} arquivos")
    return 0


def verificar_manifesto() -> int:
    if not MANIFESTO.exists():
        raise SystemExit(
            f"Manifesto nao encontrado: {rel(MANIFESTO)}. "
            "Rode primeiro com --criar."
        )

    with open(MANIFESTO, encoding="utf-8") as fh:
        manifesto = json.load(fh)

    entradas = manifesto.get("arquivos") or []
    nomes_manifesto = {entrada["nome"] for entrada in entradas}
    arquivos = listar_originais()
    nomes_disco = {arquivo.name for arquivo in arquivos}

    falhas = []
    total = 0
    print("=== ETAPA 0 - VERIFICACAO DOS ORIGINAIS ===")

    if nomes_manifesto != nomes_disco:
        faltando = sorted(nomes_manifesto - nomes_disco)
        novos = sorted(nomes_disco - nomes_manifesto)
        if faltando:
            falhas.append(f"Arquivos do manifesto ausentes: {faltando}")
        if novos:
            falhas.append(f"Arquivos novos fora do manifesto: {novos}")

    for entrada in entradas:
        nome = entrada["nome"]
        origem = DIR_ORIGEM / nome
        copia = DIR_BACKUP / nome
        if not origem.exists():
            falhas.append(f"{nome}: original ausente")
            continue
        if not copia.exists():
            falhas.append(f"{nome}: copia de seguranca ausente")
            continue

        hash_origem = sha256_arquivo(origem)
        hash_copia = sha256_arquivo(copia)
        tamanho = origem.stat().st_size
        quantidade = contar_avaliacoes(origem)
        total += quantidade

        problemas = []
        if hash_origem != entrada["sha256"]:
            problemas.append("hash do original mudou")
        if hash_copia != entrada["sha256_copia"]:
            problemas.append("hash da copia mudou")
        if tamanho != entrada["tamanho_bytes"]:
            problemas.append("tamanho do original mudou")
        if quantidade != entrada["quantidade_avaliacoes"]:
            problemas.append("quantidade de avaliacoes mudou")

        if problemas:
            falhas.append(f"{nome}: " + "; ".join(problemas))
            print(f"  [FALHA] {nome}: " + "; ".join(problemas))
        else:
            print(f"  [OK] {nome} | {quantidade} avaliacoes | hash confere")

    if total != manifesto.get("total_avaliacoes"):
        falhas.append(
            f"Total atual ({total}) difere do manifesto "
            f"({manifesto.get('total_avaliacoes')})"
        )

    print()
    print(f"Total verificado: {total} avaliacoes")
    if falhas:
        print("Resultado: FALHOU")
        for falha in falhas:
            print(f"  - {falha}")
        return 1
    print("Resultado: OK - originais e backup intactos.")
    return 0


def main(argv: list[str] | None = None) -> int:
    _configurar_saida()
    parser = argparse.ArgumentParser(description="Backup e manifesto dos JSONs originais")
    parser.add_argument("--criar", action="store_true", help="cria backup e manifesto")
    parser.add_argument("--verificar", action="store_true", help="verifica hashes e contagens")
    parser.add_argument(
        "--recriar",
        action="store_true",
        help="recria o manifesto (use apenas se os originais foram alterados de proposito)",
    )
    args = parser.parse_args(argv)

    if args.verificar and (args.criar or args.recriar):
        parser.error("use apenas um modo por vez: --criar, --verificar ou --recriar")

    if args.recriar:
        if MANIFESTO.exists():
            print(
                "[AVISO] Recriando o manifesto. O manifesto anterior sera "
                "substituido; confirme que isso e intencional."
            )
        return criar_manifesto()

    if args.criar:
        if MANIFESTO.exists():
            raise SystemExit(
                f"Manifesto ja existe: {rel(MANIFESTO)}. "
                "Use --verificar para conferir ou --recriar para substituir."
            )
        return criar_manifesto()

    if args.verificar:
        return verificar_manifesto()

    if MANIFESTO.exists():
        return verificar_manifesto()
    return criar_manifesto()


if __name__ == "__main__":
    raise SystemExit(main())
