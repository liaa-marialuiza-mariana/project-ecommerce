# Multidimensional Ecom AI

Plataforma Inteligente de Análise Multidimensional de E-Commerce: Consolidação de Avaliações Multi-Fonte e Diagnóstico de Satisfação.

## Site do projeto

A página institucional está em `index.html` e utiliza os arquivos estáticos de `assets/`. No GitHub Pages, mantenha a publicação pela branch `main` e pela pasta `/(root)`.

## Estrutura

- `index.html`: apresentação do projeto (GitHub Pages).
- `assets/css/styles.css`: identidade visual e layout responsivo.
- `assets/js/main.js`: interações da navegação mobile.
- `amazon.js` e `mercadolivre.js`: scripts de coleta de avaliações nas respectivas plataformas.
- `multidimensional-ecom-ai/src/`: módulos Python de carregamento de dados, classificação de satisfação e recomendação.
- `main.py`: execução de exemplo dos módulos.

> A página é uma apresentação estática. Os indicadores e gráficos ilustrativos não representam resultados reais nem executam os modelos Python ou a coleta de avaliações em tempo real.

## Publicação estática — GitHub Pages (dados reais, sem servidor Python)

As páginas de análise (`index`, `base-dados`, `integracao`, `qualidade`,
`sentimentos`, `absa`, `recomendacao`) **não** chamam mais `/api/*`:
consomem JSONs reais em `assets/data/` pela camada centralizada
`assets/js/dados-publicos.js` (caminhos relativos, compatíveis com o
subdiretório `/project-ecommerce/` e com a execução local via
`servidor.py`, que continua existindo com a mesma API).

Os JSONs são gerados pelo exportador a partir das projeções do backend
(`servidor.py`) e dos agregados/evidências do recomendador Python —
nenhum valor é digitado à mão. O recomendador é recalculado no navegador
por um porte JavaScript fiel (`DadosPublicos.recomendar`), validado por
equivalência automática contra o Python em
`testes/test_exportacao_github_pages.py`.

**Atualizar os dados publicados** (após qualquer reprocessamento das
bases em `dados/dados_tratados/`):

```
python -X utf8 processamento/exportar_dados_publicos.py
python -X utf8 testes/test_exportacao_github_pages.py
python -X utf8 testes/test_servidor.py
```

Depois, publique os arquivos alterados (`assets/data/*.json`) no GitHub.
Se a geração falhar em qualquer etapa, o exportador não sobrescreve os
JSONs já publicados (gera tudo em memória, valida e só então substitui).
