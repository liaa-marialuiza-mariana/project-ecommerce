#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Coleta de avaliações (nota em estrelas, comentário e data) de produtos da
Amazon Brasil e do Mercado Livre, com Selenium + BeautifulSoup + pandas.

Uso básico:
    1) python coleta_avaliacoes.py --login          (faz login manual, uma vez)
    2) edite produtos.txt (um produto por linha: rotulo | URL)
    3) python coleta_avaliacoes.py --debug          (primeira execução)
    4) python coleta_avaliacoes.py                  (execuções seguintes)
    5) python coleta_avaliacoes.py --resumo         (qualidade da coleta)
    6) python coleta_avaliacoes.py --amostra 10     (gera amostra para conferir as
                                                     notas à mão; depois preencha a
                                                     coluna nota_conferida e rode
                                                     --resumo de novo)
    7) python coleta_avaliacoes.py --testar-debug   (testa o parsing nos HTMLs salvos
                                                     em ./debug, SEM abrir o site)

Saídas:
    avaliacoes.csv        uma linha por avaliação (UTF-8 com BOM, abre no Excel)
    produtos.csv          uma linha por produto coletado (liga as lojas pelo rótulo)
    amostra_validacao.csv amostra para a comparação manual das notas

IMPORTANTE
- Os seletores HTML de sites mudam com frequência. Se vier nota vazia ou
  nenhuma avaliação, rode com --debug, abra os arquivos salvos em ./debug/ e
  ajuste os seletores nas constantes SEL_* abaixo.
- Use com moderação: o script espera alguns segundos entre as páginas e
  PARA se detectar captcha. Ele não tenta contornar bloqueios.
- Respeite os termos de uso e o robots.txt dos sites. Coletamos apenas
  nota, texto e data (sem nome ou perfil dos avaliadores).
"""
import argparse
import glob
import hashlib
import random
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.common.exceptions import NoSuchElementException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By

# ----------------------------------------------------------------------------
# Seletores (ajuste aqui se o site mudar o HTML)
# ----------------------------------------------------------------------------
# Amazon
SEL_AMZ_BLOCO = '[data-hook="review"]'
SEL_AMZ_NOTA = '[data-hook="review-star-rating"], [data-hook="cmps-review-star-rating"]'
SEL_AMZ_TEXTO = '[data-hook="review-body"]'
SEL_AMZ_DATA = '[data-hook="review-date"]'
SEL_AMZ_TITULO = '[data-hook="product-link"]'
SEL_AMZ_MEDIA_SITE = '[data-hook="rating-out-of-text"]'      # ex.: "4,8 de 5"
SEL_AMZ_TOTAL_SITE = '[data-hook="total-review-count"]'      # ex.: "1.234 avaliações globais"

# Mercado Livre (tentados em ordem até um deles encontrar blocos)
SELETORES_ML_BLOCO = [
    "article.ui-review-capability-comments__comment",
    "article[class*='review']",
    "div[class*='review-comment']",
]
# Texto do comentário: o <p> escondido "Avaliação 5 de 5" é removido antes (ver parse_blocos_ml)
SEL_ML_TEXTO = "[class*='comment__content'], [class*='content'] p, p"
# Spans de data: um traz o país ("Brasil") e outro a data ("Há 1 ano" ou "12 mar. 2025")
SEL_ML_DATAS = "span.ui-review-capability-comments__comment__date"
SEL_ML_DATA_RESERVA = "time, [class*='date']"
SEL_ML_TITULO = "h1.ui-pdp-title"
# Nota média e total mostrados pelo site (melhor esforço; confira no --debug)
SEL_ML_MEDIA_SITE = "[class*='ui-pdp-review__rating'], [class*='review__rating']"
SEL_ML_TOTAL_SITE = "[class*='ui-pdp-review__amount'], [class*='review__amount']"

# Botões de "carregar mais" (clicados em loop enquanto estiverem visíveis):
#   Amazon:        "Exibir mais 10 avaliações"
#   Mercado Livre: "Mostrar todas as opiniões" / "Mostrar mais opiniões"
# O botão é achado pelo TEXTO, e não pelo id/XPath: o id da Amazon
# (#a-autoid-19-announce) e os caminhos absolutos mudam a cada carregamento.
RE_BOTAO_MAIS = r"^\s*(mostrar|exibir|ver|carregar)\s+(todas\s+as|mais)(\s+\d+)?\s*(avalia|opini)"
SEL_ML_CARD = ".ui-review-capability-comments__comment"

MESES = {
    "janeiro": 1, "fevereiro": 2, "março": 3, "marco": 3, "abril": 4,
    "maio": 5, "junho": 6, "julho": 7, "agosto": 8, "setembro": 9,
    "outubro": 10, "novembro": 11, "dezembro": 12,
    "jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6,
    "jul": 7, "ago": 8, "set": 9, "out": 10, "nov": 11, "dez": 12,
}

CAMPOS_CSV = [
    "produto_ref", "plataforma", "id_produto", "titulo_produto", "url_produto",
    "id_avaliacao", "nota", "comentario", "data", "pais", "coletado_em",
]
CHAVE_AVALIACAO = ["plataforma", "id_produto", "id_avaliacao"]

CAMPOS_PRODUTOS = [
    "produto_ref", "plataforma", "id_produto", "titulo_produto",
    "url_produto", "n_avaliacoes", "nota_media_site", "total_avaliacoes_site",
    "coletado_em",
]

ARQ_AMOSTRA = "amostra_validacao.csv"

# Links curtos de compartilhamento: o navegador abre e segue o redirecionamento
HOSTS_CURTOS = ("a.co", "amzn.to", "meli.la")


class LoginNecessario(Exception):
    pass


class BloqueioDetectado(Exception):
    pass


# ----------------------------------------------------------------------------
# Funções de parsing (puras, não dependem do navegador)
# ----------------------------------------------------------------------------
def pausa(minimo=2.0, maximo=5.0):
    time.sleep(random.uniform(minimo, maximo))


def converter_nota(texto):
    """'5,0 de 5 estrelas' -> 5.0 ; devolve None se não achar nota entre 0 e 5."""
    if not texto:
        return None
    m = re.search(r"(\d+(?:[.,]\d+)?)", texto)
    if not m:
        return None
    valor = float(m.group(1).replace(",", "."))
    return valor if 0 <= valor <= 5 else None


def converter_inteiro(texto):
    """'(14.729)' ou '1.234 avaliações globais' -> 14729 / 1234. Vazio se não achar."""
    if not texto:
        return ""
    m = re.search(r"\d[\d.\s]*", texto)
    if not m:
        return ""
    digitos = re.sub(r"\D", "", m.group(0))
    return int(digitos) if digitos else ""


def data_iso(dia, mes, ano):
    mes_num = MESES.get(str(mes).lower().strip("."))
    if not mes_num:
        return None
    return f"{int(ano):04d}-{mes_num:02d}-{int(dia):02d}"


def parse_data_amazon(texto):
    """'Avaliado no Brasil em 5 de março de 2025' -> ('2025-03-05', 'Brasil')."""
    m = re.search(
        r"Avaliado\s+(?:no|na|nos|nas)\s+(.+?)\s+em\s+(\d{1,2})\s+de\s+(\w+)\s+de\s+(\d{4})",
        texto or "", re.I,
    )
    if not m:
        return None, None
    return data_iso(m.group(2), m.group(3), m.group(4)), m.group(1)


def parse_data_ml(texto):
    """'12 mar. 2025' ou '12 de março de 2025' -> '2025-03-12'.
    Datas relativas ('Há 1 ano') e qualquer outro texto são devolvidos como estão."""
    m = re.search(r"(\d{1,2})\s+(?:de\s+)?(\w{3,9})\.?\s+(?:de\s+)?(\d{4})", texto or "")
    if m:
        d = data_iso(m.group(1), m.group(2), m.group(3))
        if d:
            return d
    return (texto or "").strip() or None


def separar_pais_data_ml(textos):
    """Recebe os textos dos spans de data (['Brasil', 'Há 1 ano']) e devolve (pais, data)."""
    pais, data = "", ""
    for t in textos:
        t = (t or "").strip()
        if not t:
            continue
        if re.search(r"\d|\bh[áa]\b|hoje|ontem", t, re.I):
            data = t
        elif not pais:
            pais = t
    return pais or "Brasil", data


# ----------------------------------------------------------------------------
# Normalização de links (tira o rastreamento e extrai o ID do produto)
# ----------------------------------------------------------------------------
def extrair_asin(url):
    """ASIN da Amazon: /dp/, /gp/product/, /gp/aw/d/ (link do app) ou /product-reviews/."""
    m = re.search(r"/(?:dp|gp/product|gp/aw/d|product-reviews)/([A-Z0-9]{10})", url)
    return m.group(1) if m else None


def extrair_mlb(url):
    """ID do Mercado Livre. Prefere o de catálogo (/p/MLB123); senão o MLB do caminho.
    Só olha o caminho da URL, para não confundir com item_id=MLB... da query."""
    caminho = urlsplit(url).path
    m = re.search(r"/p/(MLB\d+)", caminho, re.I)
    if m:
        return m.group(1).upper()
    m = re.search(r"MLB-?(\d+)", caminho, re.I)
    return f"MLB{m.group(1)}" if m else None


def detectar_plataforma(url):
    u = url.lower()
    if "amazon.com.br" in u:
        return "amazon"
    if "mercadolivre.com.br" in u or "mercadolibre" in u:
        return "mercadolivre"
    return None


def normalizar_url(url):
    """Devolve (plataforma, id_produto, url_limpa) ou (None, None, None).

    Amazon:        https://www.amazon.com.br/dp/ASIN
    Mercado Livre: https://www.mercadolivre.com.br/p/MLB...  (catálogo)
                   ou a própria URL sem query e sem fragmento (anúncio avulso)
    """
    plataforma = detectar_plataforma(url)
    if plataforma == "amazon":
        asin = extrair_asin(url)
        if not asin:
            return None, None, None
        return plataforma, asin, f"https://www.amazon.com.br/dp/{asin}"
    if plataforma == "mercadolivre":
        mlb = extrair_mlb(url)
        if not mlb:
            return None, None, None
        partes = urlsplit(url)
        if "/p/" in partes.path:
            return plataforma, mlb, f"https://www.mercadolivre.com.br/p/{mlb}"
        return plataforma, mlb, f"{partes.scheme}://{partes.netloc}{partes.path}"
    return None, None, None


def eh_link_curto(url):
    host = urlsplit(url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host in HOSTS_CURTOS


def resolver_link_curto(driver, url):
    """Abre um link curto (a.co, amzn.to, meli.la) e devolve a URL final."""
    driver.get(url)
    pausa(2, 4)
    verificar_pagina(driver)
    return driver.current_url


def ler_produtos(caminho):
    """Lê produtos.txt. Formato por linha:  [rotulo |] URL   (# comenta a linha).
    O rótulo (ex.: iphone17-256) liga o mesmo produto nas duas lojas."""
    itens = []
    for linha in Path(caminho).read_text(encoding="utf-8-sig").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        if "|" in linha:
            ref, url = (p.strip() for p in linha.split("|", 1))
        else:
            ref, url = "", linha
        itens.append((ref, url))
    return itens


# ----------------------------------------------------------------------------
# Parsing das páginas
# ----------------------------------------------------------------------------
def media_total_site(html, sel_media, sel_total):
    """Nota média e total de avaliações que o próprio site mostra (melhor esforço)."""
    soup = BeautifulSoup(html, "html.parser")
    media, total = "", ""
    el = soup.select_one(sel_media)
    if el:
        nota = converter_nota(el.get_text(" ", strip=True))
        media = nota if nota is not None else ""
    el = soup.select_one(sel_total)
    if el:
        total = converter_inteiro(el.get_text(" ", strip=True))
    return media, total


def parse_blocos_amazon(html, apenas_brasil=True):
    """Devolve (titulo, [avaliações]) a partir do HTML da página de avaliações."""
    soup = BeautifulSoup(html, "html.parser")
    t = soup.select_one(SEL_AMZ_TITULO)
    titulo = t.get_text(" ", strip=True) if t else ""
    resultados = []
    for bloco in soup.select(SEL_AMZ_BLOCO):
        data_el = bloco.select_one(SEL_AMZ_DATA)
        data, pais = parse_data_amazon(data_el.get_text(" ", strip=True) if data_el else "")
        if apenas_brasil and pais and pais.strip().lower() != "brasil":
            continue
        nota_el = bloco.select_one(SEL_AMZ_NOTA)
        nota = converter_nota(nota_el.get_text(" ", strip=True)) if nota_el else None
        corpo = bloco.select_one(SEL_AMZ_TEXTO)
        texto = corpo.get_text(" ", strip=True) if corpo else ""
        if not texto and nota is None:
            continue
        # Sem id no HTML, usa um hash para não colapsar avaliações diferentes
        chave = bloco.get("id") or hashlib.md5(f"{texto}|{data}".encode("utf-8")).hexdigest()[:12]
        resultados.append({
            "id_avaliacao": chave,
            "nota": nota,
            "comentario": texto,
            "data": data or "",
            "pais": pais or "",
        })
    return titulo, resultados


RE_NOTA_DE_5 = re.compile(r"(\d(?:[.,]\d)?)\s*(?:de|/)\s*5")
RE_SO_NOTA = re.compile(r"^\s*avalia[çc][ãa]o\s+\d(?:[.,]\d)?\s*(?:de|/)\s*5\s*$", re.I)


def nota_estrelas_ml(bloco):
    """Nota do Mercado Livre.
    1) texto escondido 'Avaliação 5 de 5' (mais confiável)
    2) aria-label / title com 'N de 5'
    3) contagem dos ícones <use href="#poly_star_fill">
    Devolve None (e não 0.0) quando não consegue ler."""
    for el in bloco.select(".andes-visually-hidden"):
        m = RE_NOTA_DE_5.search(el.get_text(" ", strip=True))
        if m:
            return float(m.group(1).replace(",", "."))

    for el in [bloco] + bloco.find_all(True):
        for chave in ("aria-label", "title"):
            valor = el.get(chave)
            if valor:
                m = RE_NOTA_DE_5.search(valor)
                if m:
                    return float(m.group(1).replace(",", "."))

    total, qtd = 0.0, 0
    for svg in bloco.select("svg[class*='star']"):
        qtd += 1
        uso = svg.find("use")
        href = (uso.get("href") or uso.get("xlink:href") or "") if uso else ""
        href = href.lower()
        if "half" in href:
            total += 0.5
        elif "fill" in href:
            total += 1.0
    return total if qtd == 5 and total > 0 else None


def parse_blocos_ml(html):
    """Devolve lista de avaliações a partir do HTML (já dentro do iframe, se houver)."""
    soup = BeautifulSoup(html, "html.parser")
    blocos = []
    for sel in SELETORES_ML_BLOCO:
        blocos = soup.select(sel)
        if blocos:
            break
    resultados = []
    for bloco in blocos:
        # 1) nota (usa o texto escondido, por isso vem ANTES de limpar)
        nota = nota_estrelas_ml(bloco)

        # 2) país e data (dois spans: "Brasil" e "Há 1 ano")
        textos_data = [e.get_text(" ", strip=True) for e in bloco.select(SEL_ML_DATAS)]
        if not textos_data:
            textos_data = [e.get_text(" ", strip=True) for e in bloco.select(SEL_ML_DATA_RESERVA)]
        pais, data_txt = separar_pais_data_ml(textos_data)
        data = parse_data_ml(data_txt)

        # 3) comentário: tira os textos escondidos e os spans de data antes de procurar o <p>
        for el in bloco.select(".andes-visually-hidden"):
            el.decompose()
        corpo = bloco.select_one(SEL_ML_TEXTO)
        texto = corpo.get_text(" ", strip=True) if corpo else ""
        if RE_SO_NOTA.match(texto):  # nunca gravar "Avaliação 5 de 5" como comentário
            texto = ""

        if not texto and nota is None:
            continue
        chave = hashlib.md5(f"{texto}|{data_txt}".encode("utf-8")).hexdigest()[:12]
        resultados.append({
            "id_avaliacao": chave,
            "nota": nota,
            "comentario": texto,
            "data": data or "",
            "pais": pais,
        })
    return resultados


# ----------------------------------------------------------------------------
# Navegador
# ----------------------------------------------------------------------------
def criar_driver(perfil, headless=False, driver_path=None):
    opcoes = Options()
    opcoes.add_argument(f"--user-data-dir={Path(perfil).resolve()}")
    opcoes.add_argument("--lang=pt-BR")
    opcoes.add_argument("--window-size=1280,1000")
    if headless:
        opcoes.add_argument("--headless=new")
    if driver_path:  # chromedriver baixado manualmente
        return webdriver.Chrome(service=Service(executable_path=driver_path), options=opcoes)
    return webdriver.Chrome(options=opcoes)  # Selenium Manager baixa o chromedriver


def verificar_pagina(driver):
    url = driver.current_url.lower()
    if "/ap/signin" in url or "/login" in url:
        raise LoginNecessario(
            "A página pediu login. Rode: python coleta_avaliacoes.py --login"
        )
    fonte = driver.page_source.lower()
    if "captcha" in url or "digite os caracteres" in fonte or "enter the characters you see" in fonte:
        raise BloqueioDetectado(
            "Captcha detectado. Pare, aguarde um tempo e reduza o ritmo/volume de coleta."
        )


def salvar_debug(nome, html):
    pasta = Path("debug")
    pasta.mkdir(exist_ok=True)
    (pasta / f"{nome}.html").write_text(html, encoding="utf-8")
    print(f"    [debug] HTML salvo em debug/{nome}.html")


# JavaScript executado DENTRO da página pelo Selenium.
# Os scripts devolvem objetos diretamente ao Python (não fazem download de JSON).
JS_AMAZON_REVIEWS = r"""
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const CARD = '[data-hook="review"]';
if (!document.querySelector(CARD)) return null;

let scroller = document.querySelector(CARD).parentElement;
while (scroller && scroller.scrollHeight <= scroller.clientHeight) {
  scroller = scroller.parentElement;
}
scroller = scroller || document.scrollingElement;

let previous = -1;
let withoutNew = 0;
while (withoutNew < 3) {
  if (scroller) scroller.scrollTop = scroller.scrollHeight;
  await sleep(1200);
  const count = document.querySelectorAll(CARD).length;
  withoutNew = count === previous ? withoutNew + 1 : 0;
  previous = count;
}

const getRating = card => {
  const ratingEl = card.querySelector(
    '[data-hook="review-star-rating"], [data-hook="cmps-review-star-rating"]'
  ) || card;
  const txt = (
    ratingEl.querySelector('.a-icon-alt')?.textContent ||
    ratingEl.textContent || ''
  ).replace(/\u00a0/g, ' ');
  const match = txt.match(/(\d+(?:[.,]\d+)?)\s*de\s*5/i);
  if (match) return Number(match[1].replace(',', '.'));
  const cls = ratingEl.querySelector('[class*="a-star-"]')?.className ||
              ratingEl.className || '';
  const matchClass = cls.match(/a-star-(?:small-)?(\d)(?:-(\d))?/);
  if (matchClass) {
    return Number(matchClass[2]
      ? `${matchClass[1]}.${matchClass[2]}` : matchClass[1]);
  }
  return null;
};

const getText = card => {
  const body = card.querySelector('[data-hook="review-body"]');
  if (!body) return '';
  const clone = body.cloneNode(true);
  clone.querySelectorAll(
    '.a-expander-prompt, [data-hook="review-voting-widget"], button, script, style'
  ).forEach(el => el.remove());
  return (clone.textContent || '').trim();
};

const results = [];
document.querySelectorAll(CARD).forEach(card => {
  const raw = (card.innerText || '').toLowerCase();
  if (raw.includes('opinião gerada por ia') ||
      raw.includes('resumo de opiniões')) return;

  const date = card.querySelector('[data-hook="review-date"]')?.textContent || '';
  const text = getText(card)
    .replace(/\u00a0/g, ' ')
    .replace(/\s*Ler mais\s*$/i, '')
    .replace(/Avaliação\s*\d+\s*de\s*5/gi, '')
    .replace(/\d+(?:[.,]\d+)?\s*de\s*5\s*estrelas/gi, '')
    .replace(/Denunciar/gi, '')
    .replace(/\s+\n/g, '\n')
    .trim();

  const rating = getRating(card);
  if (!text && rating === null) return;
  results.push({stars: rating, review_text: text, review_date: date.trim()});
});
return results;
"""

JS_MERCADOLIVRE_REVIEWS = r"""
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const CARD = '.ui-review-capability-comments__comment';
if (!document.querySelector(CARD)) return null;

let scroller = document.querySelector(CARD).parentElement;
while (scroller && scroller.scrollHeight <= scroller.clientHeight) {
  scroller = scroller.parentElement;
}
scroller = scroller || document.scrollingElement;

let previous = -1;
let withoutNew = 0;
while (withoutNew < 3) {
  if (scroller) scroller.scrollTop = scroller.scrollHeight;
  await sleep(1200);
  const count = document.querySelectorAll(CARD).length;
  withoutNew = count === previous ? withoutNew + 1 : 0;
  previous = count;
}

const getRating = card => {
  const ratingEl = card.querySelector('[class*="comment__rating"]') || card;
  const txt = (
    ratingEl.querySelector('.andes-visually-hidden')?.textContent ||
    ratingEl.textContent || ''
  ).replace(/\u00a0/g, ' ');
  const match = txt.match(/(\d+(?:[.,]\d+)?)\s*de\s*5/i);
  if (match) return Number(match[1].replace(',', '.'));
  const filled = [...ratingEl.querySelectorAll('use')].filter(use =>
    /#poly_star_fill/.test(
      use.getAttribute('href') || use.getAttribute('xlink:href') || ''
    )
  ).length;
  return filled || null;
};

const getText = card => {
  const clone = card.cloneNode(true);
  clone.querySelectorAll(
    '[class*="comment__rating"], .andes-visually-hidden, svg, button, ' +
    '[class*="date"], [class*="useful"], [class*="report"]'
  ).forEach(el => el.remove());
  const content = clone.querySelector(
    '[class*="comment__content"], [class*="comment__text"]'
  );
  if (content) return content.innerText.trim();
  const paragraphs = [...clone.querySelectorAll('p')]
    .map(p => p.innerText.trim()).filter(Boolean);
  return (paragraphs.sort((a, b) => b.length - a.length)[0] ||
          clone.innerText || '').trim();
};

const clean = value => (value || '')
  .replace(/\u00a0/g, ' ')
  .replace(/Avaliação\s*\d+\s*de\s*5/gi, '')
  .replace(/Classificado com \d.*/gi, '')
  .replace(/Brasil\s*Há mais de \d+ (ano|anos|mês|meses|dia|dias)/gi, '')
  .replace(/Denunciar/gi, '')
  .trim();

const results = [];
document.querySelectorAll(CARD).forEach(card => {
  const raw = (card.innerText || '').toLowerCase();
  if (raw.includes('opinião gerada por ia') ||
      raw.includes('resumo de opiniões')) return;

  const rating = getRating(card);
  const text = clean(getText(card));
  const dateNodes = [...card.querySelectorAll(
    'span.ui-review-capability-comments__comment__date, time, [class*="date"]'
  )];
  const dateTexts = dateNodes.map(el => (el.innerText || el.textContent || '').trim())
    .filter(Boolean);
  const date = dateTexts.find(value =>
    /\d|\bhá\b|hoje|ontem/i.test(value)
  ) || '';
  const country = dateTexts.find(value =>
    !/\d|\bhá\b|hoje|ontem/i.test(value)
  ) || 'Brasil';

  if (!text && rating === null) return;
  results.push({
    stars: rating,
    review_text: text,
    review_date: date,
    country: country
  });
});
return results;
"""


# Clica no botão "mostrar/exibir mais ..." visível. Devolve true se clicou.
# Escolhe o elemento mais interno com o texto e clica no <a>/<button> que o contém.
JS_CLICAR_MAIS = r"""
const re = new RegExp(arguments[0], 'i');
const visivel = el => {
  const r = el.getBoundingClientRect();
  const s = getComputedStyle(el);
  return r.width > 0 && r.height > 0 &&
         s.visibility !== 'hidden' && s.display !== 'none';
};
const textoDe = el => (el.innerText || el.textContent || '')
  .replace(/ /g, ' ').trim();
const candidatos = [...document.querySelectorAll(
  'a, button, [role="button"], [class*="button"]'
)].filter(el => {
  const t = textoDe(el);
  return t.length > 0 && t.length <= 60 && re.test(t) && visivel(el);
});
const alvos = candidatos.filter(
  el => !candidatos.some(o => o !== el && el.contains(o))
);
if (!alvos.length) return false;
const alvo = alvos[0];
const clicavel = alvo.closest('a, button, [role="button"]') || alvo;
if (clicavel.disabled || clicavel.getAttribute('aria-disabled') === 'true') {
  return false;
}
clicavel.scrollIntoView({block: 'center'});
clicavel.click();
return true;
"""


def _contar_cards(driver, css_card):
    """Conta os cards de avaliação. Se não houver na página, procura nos iframes
    e deixa o driver dentro do iframe que tiver cards."""
    driver.switch_to.default_content()
    try:
        n = driver.execute_script("return document.querySelectorAll(arguments[0]).length;", css_card)
    except WebDriverException:
        return 0
    if n:
        return n
    for frame in driver.find_elements(By.TAG_NAME, "iframe"):
        try:
            driver.switch_to.frame(frame)
            n = driver.execute_script(
                "return document.querySelectorAll(arguments[0]).length;", css_card
            )
            if n:
                return n
        except WebDriverException:
            pass
        driver.switch_to.default_content()
    return 0


def _clicar_botao_mais(driver):
    """Tenta clicar no botão no contexto atual e, se não achar, na página principal."""
    try:
        if driver.execute_script(JS_CLICAR_MAIS, RE_BOTAO_MAIS):
            return True
        driver.switch_to.default_content()
        return bool(driver.execute_script(JS_CLICAR_MAIS, RE_BOTAO_MAIS))
    except WebDriverException:
        return False


def clicar_enquanto_exibir(driver, css_card, max_coment, limite=1000):
    """Clica no botão de 'mais avaliações' enquanto ele aparecer na tela.

    Para quando: o botão some (2 checagens seguidas), 3 cliques seguidos não
    trazem avaliações novas, --max é atingido, ou o limite de segurança acaba.
    Devolve o número de cliques dados."""
    cliques = sem_novos = ausente = 0
    visiveis = _contar_cards(driver, css_card)
    try:
        while cliques < limite:
            if max_coment > 0 and visiveis >= max_coment:
                break
            if not _clicar_botao_mais(driver):
                ausente += 1
                if ausente >= 2:  # o botão pode estar só sendo recriado pelo site
                    break
                time.sleep(2)
                visiveis = _contar_cards(driver, css_card)
                continue
            ausente = 0
            cliques += 1
            pausa(1.5, 3.0)
            if cliques % 10 == 0:
                driver.switch_to.default_content()
                verificar_pagina(driver)  # para se aparecer captcha/login
            atual = _contar_cards(driver, css_card)
            sem_novos = 0 if atual > visiveis else sem_novos + 1
            visiveis = atual
            if cliques % 5 == 0:
                print(f"    {cliques} cliques, {visiveis} avaliações na tela")
            if sem_novos >= 3:
                break
    finally:
        driver.switch_to.default_content()
    print(f"    botão clicado {cliques}x; {visiveis} avaliações na tela")
    return cliques


def _avaliacoes_do_javascript(driver, script, plataforma):
    """Executa o extrator na página atual e, no ML, tenta também iframes."""
    resultado = driver.execute_async_script("const done = arguments[arguments.length - 1]; (async () => { " + script + " })().then(done).catch(() => done(null));")
    if resultado is not None:
        return resultado

    if plataforma != "mercadolivre":
        return []

    # A lista de opiniões do Mercado Livre pode estar em um iframe.
    frames = driver.find_elements(By.TAG_NAME, "iframe")
    for frame in frames:
        try:
            driver.switch_to.frame(frame)
            resultado = driver.execute_async_script("const done = arguments[arguments.length - 1]; (async () => { " + script + " })().then(done).catch(() => done(null));")
            if resultado is not None:
                return resultado
        except WebDriverException:
            pass
        finally:
            try:
                driver.switch_to.default_content()
            except WebDriverException:
                pass
    return []


def _normalizar_retorno_javascript(registros, plataforma):
    """Converte o retorno dos JS para o esquema original do avaliacoes.csv."""
    normalizados = []
    for registro in registros or []:
        texto = re.sub(r"\s+", " ", str(registro.get("review_text") or "")).strip()
        nota_bruta = registro.get("stars")
        try:
            nota = float(str(nota_bruta).replace(",", ".")) if nota_bruta is not None else None
            if nota is not None and not 0 <= nota <= 5:
                nota = None
        except (TypeError, ValueError):
            nota = None

        data_bruta = str(registro.get("review_date") or "").strip()
        if plataforma == "amazon":
            data, pais = parse_data_amazon(data_bruta)
        else:
            pais = str(registro.get("country") or "Brasil").strip()
            data = parse_data_ml(data_bruta)

        if not texto and nota is None:
            continue
        # Os JS fornecidos não extraem um ID estável do card; hash evita duplicar
        # o mesmo comentário/data entre páginas e execuções.
        chave = hashlib.md5(
            f"{plataforma}|{nota}|{texto}|{data_bruta}".encode("utf-8")
        ).hexdigest()[:16]
        normalizados.append({
            "id_avaliacao": chave,
            "nota": nota,
            "comentario": texto,
            "data": data or "",
            "pais": pais or ("Brasil" if plataforma == "mercadolivre" else ""),
        })
    return normalizados


# ----------------------------------------------------------------------------
# Coleta por plataforma (devolvem: id, titulo, avaliacoes, media_site, total_site)
# ----------------------------------------------------------------------------
def coletar_amazon(driver, url, max_coment, debug, ordem="recent"):
    asin = extrair_asin(url)
    if not asin:
        raise ValueError(f"Não achei o ASIN na URL: {url}")

    titulo, coletados, vistos = "", [], set()
    media_site, total_site = "", ""
    pagina = 1

    while True:
        alvo = (
            f"https://www.amazon.com.br/product-reviews/{asin}/"
            f"?reviewerType=all_reviews&sortBy={ordem}&pageNumber={pagina}"
        )
        driver.get(alvo)
        pausa()
        verificar_pagina(driver)

        html = driver.page_source
        if debug and pagina == 1:
            salvar_debug(f"amazon_{asin}", html)
        if pagina == 1:
            media_site, total_site = media_total_site(
                html, SEL_AMZ_MEDIA_SITE, SEL_AMZ_TOTAL_SITE
            )
            t, _ = parse_blocos_amazon(html)
            titulo = t

        # Clica em "Exibir mais 10 avaliações" enquanto o botão aparecer
        cliques = clicar_enquanto_exibir(driver, SEL_AMZ_BLOCO, max_coment)
        if pagina == 1:
            if cliques == 0:
                print("    [aviso] botão 'Exibir mais ... avaliações' não encontrado; "
                      "usando a paginação por número de página.")
            elif debug:
                salvar_debug(f"amazon_{asin}_expandida", driver.page_source)

        registros_js = _avaliacoes_do_javascript(
            driver, JS_AMAZON_REVIEWS, "amazon"
        )
        avaliacoes = _normalizar_retorno_javascript(registros_js, "amazon")

        novos = 0
        for av in avaliacoes:
            chave = av["id_avaliacao"]
            if chave in vistos:
                continue
            vistos.add(chave)
            coletados.append(av)
            novos += 1
            if max_coment > 0 and len(coletados) >= max_coment:
                break

        print(f"    página {pagina}: {len(avaliacoes)} lidas, {novos} novas")
        # Com o botão, a página 1 já carregou tudo: não precisa paginar.
        if (max_coment > 0 and len(coletados) >= max_coment) or novos == 0 or cliques > 0:
            break

        pagina += 1
        pausa(2, 4)

    return asin, titulo, coletados, media_site, total_site


def rolar(driver):
    driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
    try:
        blocos = driver.find_elements(By.CSS_SELECTOR, SELETORES_ML_BLOCO[0])
        if blocos:
            driver.execute_script("arguments[0].scrollIntoView();", blocos[-1])
    except WebDriverException:
        pass


def coletar_mercadolivre(driver, url, max_coment, debug, ordem=None):
    mlb = extrair_mlb(url) or "MLB_desconhecido"
    driver.get(url)
    pausa()
    verificar_pagina(driver)

    titulo = ""
    try:
        titulo = driver.find_element(By.CSS_SELECTOR, SEL_ML_TITULO).text.strip()
    except NoSuchElementException:
        pass

    media_site, total_site = media_total_site(
        driver.page_source, SEL_ML_MEDIA_SITE, SEL_ML_TOTAL_SITE
    )

    # Um único clique em "Mostrar todas as opiniões". A lista completa é carregada
    # pela rolagem do JS_MERCADOLIVRE_REVIEWS (que rola até não vir mais nada).
    driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
    pausa(1, 2)
    if _clicar_botao_mais(driver):
        print("    botão 'Mostrar todas as opiniões' clicado")
        pausa(3, 5)
        driver.switch_to.default_content()
    else:
        print("    [aviso] botão 'Mostrar todas as opiniões' não encontrado; "
              "tentando na própria página.")

    verificar_pagina(driver)
    if debug:
        salvar_debug(f"mercadolivre_{mlb}", driver.page_source)

    registros_js = _avaliacoes_do_javascript(
        driver, JS_MERCADOLIVRE_REVIEWS, "mercadolivre"
    )
    coletados = _normalizar_retorno_javascript(
        registros_js, "mercadolivre"
    )

    # Respeita --max quando for maior que zero; zero significa sem limite
    # artificial, até o fim do conteúdo que a página disponibilizar.
    if max_coment > 0:
        coletados = coletados[:max_coment]

    print(f"    JavaScript: {len(registros_js or [])} cards extraídos")
    return mlb, titulo, coletados, media_site, total_site


# ----------------------------------------------------------------------------
# Gravação e conferência (pandas)
# ----------------------------------------------------------------------------
def _para_texto(df):
    """Tudo como texto, com vazio no lugar de None/NaN (evita 'None' e '5.0' trocando de tipo)."""
    return df.astype(object).where(df.notna(), "").astype(str)


def _ler_csv(caminho, campos):
    df = pd.read_csv(caminho, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    return df.reindex(columns=campos, fill_value="")  # aceita CSVs de versões antigas


def salvar_csv(caminho, linhas):
    """Acrescenta as avaliações ao CSV sem duplicar: rodar de novo não repete linhas."""
    novo = _para_texto(pd.DataFrame(linhas, columns=CAMPOS_CSV))
    if Path(caminho).exists():
        novo = pd.concat([_ler_csv(caminho, CAMPOS_CSV), novo], ignore_index=True)
    novo = novo.drop_duplicates(subset=CHAVE_AVALIACAO, keep="last")
    novo.to_csv(caminho, index=False, encoding="utf-8-sig")
    return len(novo)


def salvar_produto(caminho, registro):
    """Mantém produtos.csv com uma linha por (plataforma, id_produto)."""
    novo = _para_texto(pd.DataFrame([registro], columns=CAMPOS_PRODUTOS))
    if Path(caminho).exists():
        novo = pd.concat([_ler_csv(caminho, CAMPOS_PRODUTOS), novo], ignore_index=True)
    novo = novo.drop_duplicates(subset=["plataforma", "id_produto"], keep="last")
    novo.to_csv(caminho, index=False, encoding="utf-8-sig")


def gerar_amostra(caminho_csv, n):
    """Sorteia n avaliações por plataforma para conferir a nota à mão."""
    if Path(ARQ_AMOSTRA).exists():
        sys.exit(
            f"{ARQ_AMOSTRA} já existe. Renomeie ou apague para gerar outra "
            "(isso evita perder as notas que você já conferiu)."
        )
    df = _ler_csv(caminho_csv, CAMPOS_CSV)
    partes = [g.sample(min(n, len(g)), random_state=42) for _, g in df.groupby("plataforma")]
    amostra = pd.concat(partes)[
        ["plataforma", "id_produto", "id_avaliacao", "url_produto", "data", "comentario", "nota"]
    ].rename(columns={"nota": "nota_coletada"})
    amostra["nota_conferida"] = ""
    amostra.to_csv(ARQ_AMOSTRA, index=False, encoding="utf-8-sig")
    print(f"{len(amostra)} avaliações em {ARQ_AMOSTRA}. Abra cada link, confira a nota "
          "e preencha nota_conferida; depois rode --resumo.")


def resumo(caminho_csv):
    """Tabela de qualidade da coleta e, se houver, a concordância da amostra conferida."""
    df = _ler_csv(caminho_csv, CAMPOS_CSV)
    df["nota_num"] = pd.to_numeric(df["nota"], errors="coerce")
    df["tem_texto"] = df["comentario"].str.strip() != ""
    df["tem_data"] = df["data"].str.strip() != ""
    tabela = df.groupby(["produto_ref", "plataforma"]).agg(
        avaliacoes=("id_avaliacao", "count"),
        nota_media=("nota_num", "mean"),
        sem_nota=("nota_num", lambda s: int(s.isna().sum())),
        sem_texto=("tem_texto", lambda s: int((~s).sum())),
        sem_data=("tem_data", lambda s: int((~s).sum())),
    ).round(2)
    print(tabela.to_string())

    # Referência: nota média e total que o próprio site mostra
    if Path("produtos.csv").exists():
        p = _ler_csv("produtos.csv", CAMPOS_PRODUTOS)
        print("\nReferência dos sites (nota média e total de avaliações exibidos pela loja):")
        print(p[["produto_ref", "plataforma", "nota_media_site", "total_avaliacoes_site"]]
              .to_string(index=False))

    if Path(ARQ_AMOSTRA).exists():
        a = pd.read_csv(ARQ_AMOSTRA, encoding="utf-8-sig", dtype=str, keep_default_na=False)
        a["conferida"] = pd.to_numeric(a["nota_conferida"].str.replace(",", "."), errors="coerce")
        a["coletada"] = pd.to_numeric(a["nota_coletada"], errors="coerce")
        feitas = a.dropna(subset=["conferida"])
        if feitas.empty:
            print(f"\n{ARQ_AMOSTRA}: ainda sem notas conferidas.")
            return
        feitas = feitas.assign(igual=feitas["conferida"] == feitas["coletada"])
        conc = feitas.groupby("plataforma")["igual"].agg(["mean", "sum", "count"])
        conc.columns = ["concordancia", "iguais", "conferidas"]
        print("\nConcordância da nota coletada com a conferida à mão:")
        print(conc.round(2).to_string())


def testar_debug():
    """Roda o parsing nos HTMLs salvos em ./debug, sem abrir navegador nem acessar o site."""
    arquivos = sorted(glob.glob("debug/*.html"))
    if not arquivos:
        sys.exit("Nenhum arquivo em debug/. Rode a coleta com --debug primeiro.")
    for arq in arquivos:
        html = Path(arq).read_text(encoding="utf-8")
        print(f"\n=== {arq}")
        if Path(arq).name.startswith("amazon"):
            _, avs = parse_blocos_amazon(html)
            media, total = media_total_site(html, SEL_AMZ_MEDIA_SITE, SEL_AMZ_TOTAL_SITE)
        else:
            avs = parse_blocos_ml(html)
            media, total = media_total_site(html, SEL_ML_MEDIA_SITE, SEL_ML_TOTAL_SITE)
        print(f"site mostra: nota média={media or '?'} | total={total or '?'}")
        print(f"{len(avs)} avaliações lidas:")
        for av in avs:
            print(f"  nota={av['nota']} | data={av['data']!r} | pais={av['pais']!r} | "
                  f"{av['comentario'][:60]!r}")


# ----------------------------------------------------------------------------
# Programa principal
# ----------------------------------------------------------------------------
def modo_login(perfil, driver_path=None):
    driver = criar_driver(perfil, driver_path=driver_path)
    driver.get("https://www.amazon.com.br/")
    driver.switch_to.new_window("tab")
    driver.get("https://www.mercadolivre.com.br/")
    print("\nFaça login MANUALMENTE na Amazon (1ª aba) e no Mercado Livre (2ª aba).")
    print("Depois volte aqui e pressione Enter. A sessão fica salva em:", perfil)
    input("Pressione Enter quando terminar... ")
    driver.quit()


def main():
    ap = argparse.ArgumentParser(description="Coleta de avaliações Amazon BR / Mercado Livre")
    ap.add_argument("--urls", default="produtos.txt", help="arquivo com um produto por linha (rotulo | URL)")
    ap.add_argument("--max", type=int, default=10, help="máx. de avaliações por produto; use 0 para coletar todas as disponíveis")
    ap.add_argument("--saida", default="avaliacoes.csv")
    ap.add_argument("--produtos-saida", default="produtos.csv")
    ap.add_argument("--perfil", default="perfil_chrome", help="pasta do perfil do Chrome (guarda o login)")
    ap.add_argument("--ordem-amazon", default="recent", choices=["recent", "helpful"],
                    help="ordem das avaliações na Amazon: recent (mais recentes) ou helpful (mais úteis)")
    ap.add_argument("--login", action="store_true", help="abre o navegador para login manual")
    ap.add_argument("--headless", action="store_true", help="sem janela (não recomendado)")
    ap.add_argument("--debug", action="store_true", help="salva o HTML das páginas em ./debug")
    ap.add_argument("--driver", default=None, help="caminho do chromedriver.exe (se o download automático falhar)")
    ap.add_argument("--resumo", action="store_true", help="mostra a qualidade da coleta (sem navegador)")
    ap.add_argument("--testar-debug", action="store_true",
                    help="testa o parsing nos HTMLs de ./debug, sem acessar os sites")
    ap.add_argument("--amostra", type=int, default=0, metavar="N",
                    help="gera amostra de N avaliações por loja para conferir as notas à mão")
    args = ap.parse_args()

    if args.login:
        modo_login(args.perfil, args.driver)
        return

    if args.testar_debug:
        testar_debug()
        return

    if args.resumo or args.amostra:
        if not Path(args.saida).exists():
            sys.exit(f"{args.saida} não encontrado. Rode a coleta primeiro.")
        if args.amostra:
            gerar_amostra(args.saida, args.amostra)
        if args.resumo:
            resumo(args.saida)
        return

    if not Path(args.urls).exists():
        sys.exit(f"Arquivo {args.urls} não encontrado. Crie-o com um produto por linha (rotulo | URL).")
    itens = ler_produtos(args.urls)
    if not itens:
        sys.exit("Nenhuma URL em " + args.urls)

    driver = criar_driver(args.perfil, args.headless, args.driver)
    total = 0
    try:
        for i, (ref, url_original) in enumerate(itens, 1):
            print(f"[{i}/{len(itens)}] {ref or '-'}: {url_original[:90]}")
            try:
                url = url_original
                if eh_link_curto(url):
                    url = resolver_link_curto(driver, url)
                plataforma, _, url_limpa = normalizar_url(url)
                if plataforma is None:
                    print("    ignorado (não achei o ID do produto; use URLs de "
                          "amazon.com.br ou mercadolivre.com.br)")
                    continue
                print(f"    -> {plataforma}: {url_limpa}")
                if plataforma == "amazon":
                    id_prod, titulo, avs, media_site, total_site = coletar_amazon(
                        driver, url_limpa, args.max, args.debug, args.ordem_amazon)
                else:
                    id_prod, titulo, avs, media_site, total_site = coletar_mercadolivre(
                        driver, url_limpa, args.max, args.debug)
            except (LoginNecessario, BloqueioDetectado) as e:
                print("    PARANDO:", e)
                break
            except Exception as e:  # erro isolado de um produto não derruba o resto
                print(f"    erro neste produto: {type(e).__name__}: {e}")
                continue

            agora = datetime.now().isoformat(timespec="seconds")
            linhas = [
                {"produto_ref": ref, "plataforma": plataforma, "id_produto": id_prod,
                 "titulo_produto": titulo, "url_produto": url_limpa, "coletado_em": agora, **av}
                for av in avs
            ]
            salvar_csv(args.saida, linhas)
            salvar_produto(args.produtos_saida, {
                "produto_ref": ref, "plataforma": plataforma, "id_produto": id_prod,
                "titulo_produto": titulo, "url_produto": url_limpa,
                "n_avaliacoes": len(avs), "nota_media_site": media_site,
                "total_avaliacoes_site": total_site, "coletado_em": agora,
            })
            sem_nota = sum(1 for av in avs if av["nota"] is None)
            print(f"    {len(avs)} avaliações salvas ({sem_nota} sem nota) | "
                  f"site mostra: média {media_site or '?'}, total {total_site or '?'}")
            total += len(avs)
            pausa(3, 6)
    finally:
        driver.quit()
    print(f"\nConcluído: {total} avaliações em {args.saida}")


if __name__ == "__main__":
    main()