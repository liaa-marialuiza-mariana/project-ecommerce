# -*- coding: utf-8 -*-
"""Testes da Etapa 6.1 — servidor local e estrutura da plataforma.

Sobe o servidor real (stdlib, loopback, porta efêmera) e verifica por HTTP:
inicialização, as nove páginas, assets, bloqueio de caminhos internos e de
traversal, respostas HTTP, navegação entre páginas e preservação do Index.
Responsividade/teclado são verificados estruturalmente no HTML/CSS/JS
(pontos de quebra, :focus-visible, skip link, aria-current, viewport).

Uso:
    python -X utf8 testes/test_servidor.py
    python -X utf8 -m unittest discover -s testes -v
"""
from __future__ import annotations

import http.client
import re
import sys
import threading
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import servidor  # noqa: E402

PAGINAS = [
    "index.html", "base-dados.html", "integracao.html", "qualidade.html",
    "sentimentos.html", "absa.html", "recomendacao.html", "metodologia.html",
    "documentacao.html",
]
ROTULOS_MENU = [
    "Visão geral", "Base de dados", "Integração", "Qualidade dos dados",
    "Análise de sentimentos", "Análise ABSA", "Recomendador",
    "Metodologia", "Documentação",
]


class TestServidorPlataforma(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = servidor.criar_servidor("127.0.0.1", 0)
        cls.porta = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def _pedir(self, caminho: str, metodo: str = "GET", cabecalhos=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=10)
        try:
            conn.request(metodo, caminho, headers=cabecalhos or {})
            resp = conn.getresponse()
            corpo = resp.read()
            return resp.status, resp.getheader("Content-Type") or "", corpo
        finally:
            conn.close()

    # --- inicialização e padrão loopback -----------------------------------
    def test_padrao_loopback_e_porta(self):
        self.assertEqual(servidor.HOST_PADRAO, "127.0.0.1")
        self.assertEqual(servidor.PORTA_PADRAO, 8000)
        self.assertGreater(self.porta, 0)

    # --- acesso às páginas --------------------------------------------------
    def test_acesso_as_nove_paginas(self):
        for pagina in PAGINAS:
            with self.subTest(pagina=pagina):
                status, tipo, corpo = self._pedir("/" + pagina)
                self.assertEqual(status, 200)
                self.assertIn("text/html", tipo)
                self.assertGreater(len(corpo), 500)
        status, _tipo, _corpo = self._pedir("/")
        self.assertEqual(status, 200)  # raiz = index

    def test_assets_carregam(self):
        for caminho, trecho in (
            ("/assets/css/plataforma.css", "--ink"),
            ("/assets/js/plataforma.js", "aria-current"),
        ):
            with self.subTest(caminho=caminho):
                status, _tipo, corpo = self._pedir(caminho)
                self.assertEqual(status, 200)
                self.assertIn(trecho, corpo.decode("utf-8"))

    def test_video_suporta_range_e_head(self):
        status, _tipo, corpo = self._pedir(
            "/assets/video/Multidimensional_Ecom_AI%20(2).mp4",
            cabecalhos={"Range": "bytes=0-99"})
        self.assertEqual(status, 206)
        self.assertEqual(len(corpo), 100)
        status, _tipo, corpo = self._pedir(
            "/assets/video/Multidimensional_Ecom_AI%20(2).mp4", metodo="HEAD")
        self.assertEqual(status, 200)
        self.assertEqual(corpo, b"")

    # --- bloqueio de internos e traversal -----------------------------------
    def test_caminhos_internos_bloqueados_404(self):
        internos = [
            "/dados/produtos.json",
            "/dados/dados_tratados/base_absa.json",
            "/dados/dados_tratados/relatorio_absa.json",
            "/dados/manifesto_originais.json",
            "/processamento/limpeza.py",
            "/processamento/extracao_aspectos.py",
            "/recomendador/recomendacao.py",
            "/testes/test_limpeza.py",
            "/servidor.py",
            "/main.py",
            "/multidimensional-ecom-ai/src/recommender.py",
            "/avaliacoes/coleta_avaliacoes.py",
            "/amazon.js",
            "/requirements.txt",
            "/README.md",
        ]
        for caminho in internos:
            with self.subTest(caminho=caminho):
                status, _tipo, corpo = self._pedir(caminho)
                self.assertEqual(status, 404)
                self.assertNotIn(b"iphone17-256", corpo)

    def test_traversal_bloqueado(self):
        tentativas = [
            "/../dados/produtos.json",
            "/%2e%2e/dados/produtos.json",
            "/assets/../../dados/produtos.json",
            "/assets/%2e%2e/%2e%2e/dados/produtos.json",
            "/..%2fdados%2fprodutos.json",
            "/assets/css/../../../../processamento/limpeza.py",
        ]
        for caminho in tentativas:
            with self.subTest(caminho=caminho):
                status, _tipo, corpo = self._pedir(caminho)
                self.assertIn(status, (400, 404))
                self.assertNotIn(b"iphone17-256", corpo)
                self.assertNotIn(b"def ", corpo[:200])

    def test_pagina_inexistente_eh_404(self):
        status, _tipo, _corpo = self._pedir("/nao-existe.html")
        self.assertEqual(status, 404)

    def test_resolver_arquivo_allowlist(self):
        self.assertIsNone(servidor.resolver_arquivo("/dados/produtos.json"))
        self.assertIsNone(servidor.resolver_arquivo("/../servidor.py"))
        self.assertIsNotNone(servidor.resolver_arquivo("/"))
        self.assertIsNotNone(servidor.resolver_arquivo("/absa.html"))

    # --- navegação entre páginas ---------------------------------------------
    def _html(self, pagina: str) -> str:
        return (RAIZ / pagina).read_text(encoding="utf-8")

    def test_menu_lateral_completo_e_ativo_em_todas_as_paginas(self):
        for pagina in PAGINAS[1:]:  # as oito novas páginas têm menu lateral
            with self.subTest(pagina=pagina):
                html = self._html(pagina)
                for href, rotulo in zip(PAGINAS, ROTULOS_MENU):
                    self.assertIn(f'href="{href}"', html)
                    self.assertIn(rotulo, html)
                # exatamente um item ativo, o da própria página
                self.assertEqual(html.count('aria-current="page"'), 1)
                self.assertIn(f'href="{pagina}" class="ativa" aria-current="page"', html)
                self.assertIn('class="menu-lateral"', html)
                self.assertIn('href="#conteudo"', html)  # skip link
                self.assertIn('name="viewport"', html)
        # index (R1): sidebar compartilhada com os nove links, Visão geral ativa;
        # a barra plat-nav antiga permanece no markup (apresentação via CSS).
        index = self._html("index.html")
        self.assertIn('class="menu-lateral"', index)
        self.assertIn('class="plat-nav"', index)
        for href in PAGINAS:
            self.assertIn(f'href="{href}"', index)
        self.assertIn('href="index.html" class="ativa" aria-current="page"', index)
        # R1: cabeçalho premium, fontes e rodapé compartilhados
        for pagina in PAGINAS[1:]:
            html = self._html(pagina)
            self.assertIn("fonts.googleapis.com", html)
            self.assertIn('class="cabecalho-pagina"', html)
            self.assertIn('class="rodape-plataforma"', html)
            if pagina not in PAGINAS[1:]:
                # Páginas ainda não implementadas mantêm o painel honesto.
                self.assertIn('class="grafico-vazio"', html)

    def test_todas_as_paginas_linkam_de_volta_ao_index(self):
        for pagina in PAGINAS[1:]:
            self.assertIn('href="index.html"', self._html(pagina))

    # --- responsividade / teclado (estrutural) --------------------------------
    def test_responsividade_e_teclado_no_css_e_js(self):
        css = (RAIZ / "assets" / "css" / "plataforma.css").read_text(encoding="utf-8")
        self.assertIn("@media (max-width: 860px)", css)      # breakpoint móvel
        self.assertIn(":focus-visible", css)                  # foco visível
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("--brand: #38bdf8", css)                # R1: ciano de marca
        self.assertIn("--grafite:", css)                      # R1: superfícies grafite
        self.assertIn(".cabecalho-pagina", css)               # R1: componente de página
        js = (RAIZ / "assets" / "js" / "plataforma.js").read_text(encoding="utf-8")
        self.assertIn("aria-expanded", js)                    # menu mobile acessível
        self.assertIn("aria-current", js)
        for pagina in PAGINAS[1:]:
            html = self._html(pagina)
            self.assertIn('class="skip" href="#conteudo"', html)
            self.assertIn('aria-controls="menu-plataforma"', html)

    # --- preservação do Index ---------------------------------------------------
    def test_explorador_r4_base_dados(self):
        html = self._html("base-dados.html")
        for marcador in (
            'id="busca-input"', 'id="btn-limpar-busca"', 'id="filtro-produto"',
            'id="filtro-plataforma"', 'id="filtro-nota"', 'id="filtro-sentimento"',
            'id="filtro-validade"', 'id="filtro-idioma"', 'id="filtro-apto"',
            'id="filtro-por-pagina"', 'id="btn-limpar-filtros"',
            'id="resultados-info"', 'id="corpo-tabela"', 'id="btn-anterior"',
            'id="btn-proxima"', 'id="detalhe-avaliacao"', 'id="det-comentario"',
            'src="assets/js/base-dados.js"', "Limpar filtros",
        ):
            with self.subTest(marcador=marcador):
                self.assertIn(marcador, html)
        for opcao in ('value="10"', 'value="25"', 'value="50"',
                      'value="mercadolivre"', 'value="positivo"',
                      'value="texto_vazio"', 'value="nao_identificado"'):
            self.assertIn(opcao, html)
        js = (RAIZ / "assets" / "js" / "base-dados.js").read_text(encoding="utf-8")
        self.assertIn("DadosPublicos.getAvaliacoes", js)
        self.assertIn("DadosPublicos.getProdutos", js)
        self.assertIn("AbortController", js)          # cancela resposta antiga
        self.assertIn("estado.token", js)             # ignora resposta fora de ordem
        self.assertIn("Nenhum resultado encontrado", js)
        self.assertIn("'Detalhar'", js)
        self.assertIn("textContent", js)
        self.assertNotIn("innerHTML", js)             # comentários nunca viram HTML
        status, _tipo, _corpo = self._pedir("/assets/js/base-dados.js")
        self.assertEqual(status, 200)

    def test_integracao_r4_funcional(self):
        html = self._html("integracao.html")
        for marcador in (
            'id="int-arquivos"', 'id="int-avaliacoes"', 'id="int-produtos"',
            'id="int-anuncios"', 'id="int-sem-correspondencia"',
            'id="grafico-int-plataformas"', 'id="grafico-int-produtos"',
            'id="corpo-arquivos"', 'id="corpo-produtos"',
            'id="corpo-campos-ausentes"', 'id="sem-correspondencia-lista"',
            'src="assets/js/graficos.js"', 'src="assets/js/integracao.js"',
            "sem correspondência", "catálogo",
        ):
            with self.subTest(marcador=marcador):
                self.assertIn(marcador, html)
        js = (RAIZ / "assets" / "js" / "integracao.js").read_text(encoding="utf-8")
        self.assertIn("DadosPublicos.getRelatorio", js)
        self.assertIn("DadosPublicos.getProdutos", js)
        self.assertIn("textContent", js)
        self.assertNotIn("innerHTML", js)
        status, _tipo, _corpo = self._pedir("/assets/js/integracao.js")
        self.assertEqual(status, 200)

    def test_qualidade_r5_funcional(self):
        import json as _json
        html = self._html("qualidade.html")
        for marcador in (
            'id="q-total"', 'id="q-com-texto"', 'id="q-vazios"', 'id="q-curtos"',
            'id="q-somente-emojis"', 'id="q-com-emoji"', 'id="q-ocorrencias-emoji"',
            'id="q-artefatos"', 'id="q-grupos-dup"', 'id="q-registros-dup"',
            'id="q-excedentes-dup"', 'id="q-aptos"',
            'id="grafico-qual-idiomas"', 'id="grafico-qual-texto"',
            'id="grafico-qual-validade"', 'id="grafico-qual-plataforma"',
            'id="corpo-qual-plataforma"', 'id="corpo-top-emojis"',
            'id="ex-produto"', 'id="ex-plataforma"', 'id="ex-validade"',
            'id="ex-idioma"', 'id="ex-apto"', 'id="exemplos-lista"',
            'id="ex-anterior"', 'id="ex-proxima"',
            'src="assets/js/graficos.js"', 'src="assets/js/qualidade.js"',
            "não excluídos", "garante ausência de erros",
            "Impacto no pipeline",
        ):
            with self.subTest(marcador=marcador):
                self.assertIn(marcador, html)
        js = (RAIZ / "assets" / "js" / "qualidade.js").read_text(encoding="utf-8")
        self.assertIn("DadosPublicos.getRelatorio", js)
        self.assertIn("DadosPublicos.getAvaliacoes", js)
        self.assertIn("DadosPublicos.getProdutos", js)
        self.assertIn("AbortController", js)
        self.assertIn("textContent", js)
        self.assertNotIn("innerHTML", js)
        for fixo in ("993", "1071"):
            self.assertNotIn(fixo, js)  # nenhum indicador fixo no cliente
        status, _tipo, _corpo = self._pedir("/assets/js/qualidade.js")
        self.assertEqual(status, 200)
        # Coerência: totais do relatório batem com o resumo da API.
        _s, _c, corpo = self._pedir("/api/relatorio/qualidade")
        rel = _json.loads(corpo)
        self.assertEqual(rel["validade"]["texto_vazio"], 78)
        self.assertEqual(rel["totais"]["com_texto"] + rel["totais"]["sem_texto"],
                         rel["totais"]["avaliacoes_processadas"])
        self.assertEqual(sum(rel["validade"].values()),
                         rel["totais"]["avaliacoes_processadas"])
        self.assertGreater(rel["totais"]["aptos_para_analise"], 0)
        status, _tipo, _corpo = self._pedir(
            "/api/avaliacoes?validade=texto_vazio&apto=false&por_pagina=10")
        self.assertEqual(status, 200)

    def test_absa_r6_funcional(self):
        import json as _json
        html = self._html("absa.html")
        for marcador in (
            'id="absa-total"', 'id="absa-com-aspectos"', 'id="absa-cobertura"',
            'id="absa-mencoes"', 'id="absa-distintos"', 'id="absa-mistos"',
            'id="absa-sem-opiniao"', 'id="absa-pos"', 'id="absa-neg"',
            'id="absa-neu"', 'id="absa-indet"', 'id="absa-impl-ocorrencias"',
            'id="absa-impl-entradas"', 'id="absa-concordancia"',
            'id="grafico-absa-distribuicao"', 'id="grafico-absa-frequencia"',
            'id="grafico-absa-polaridade"', 'id="grafico-absa-produto"',
            'id="corpo-aspectos-geral"', 'id="corpo-absa-produto"',
            'id="comparar-produto"', 'id="ev-produto"', 'id="ev-plataforma"',
            'id="ev-aspecto"', 'id="ev-sentimento"', 'id="ev-tipo"',
            'id="evidencias-lista"', 'id="evidencias-info"',
            'id="absa-limitacoes"', 'id="absa-aviso-concordancia"',
            'src="assets/js/graficos.js"', 'src="assets/js/absa.js"',
            "não acurácia", "não um ranking de satisfação",
            "no máximo um aspecto por evidência",
        ):
            with self.subTest(marcador=marcador):
                self.assertIn(marcador, html)
        js = (RAIZ / "assets" / "js" / "absa.js").read_text(encoding="utf-8")
        for endpoint in ("DadosPublicos.getRelatorio", "DadosPublicos.getProdutos",
                         "DadosPublicos.getMencoesAbsa"):
            self.assertIn(endpoint, js)
        self.assertIn("AbortController", js)
        self.assertIn("textContent", js)
        self.assertNotIn("innerHTML", js)
        for fixo in ("1549", "1.549Recip", "660"):
            # 660 como número solto não deve aparecer (pode surgir em ids? não)
            if fixo == "1.549Recip":
                continue
            self.assertNotIn(fixo, js)
        status, _tipo, _corpo = self._pedir("/assets/js/absa.js")
        self.assertEqual(status, 200)
        # Coerência relatório × endpoint de menções.
        _s, _c, corpo = self._pedir("/api/relatorio/absa")
        rel = _json.loads(corpo)
        self.assertEqual(sum(rel["distribuicao"].values()),
                         rel["cobertura"]["total_mencoes"])
        _s, _c, corpo = self._pedir("/api/mencoes-absa?por_pagina=1")
        mencoes = _json.loads(corpo)
        self.assertEqual(mencoes["total"],
                         rel["cobertura"]["total_mencoes"])
        _s, _c, corpo = self._pedir(
            "/api/mencoes-absa?aspecto=camera&sentimento=positivo&por_pagina=5")
        filtradas = _json.loads(corpo)
        self.assertTrue(all(i["aspecto_canonico"] == "camera"
                            and i["sentimento"] == "positivo"
                            for i in filtradas["itens"]))

    def test_sentimentos_r7_funcional(self):
        import json as _json
        html = self._html("sentimentos.html")
        for marcador in (
            'id="sent-total"', 'id="sent-positivo"', 'id="sent-negativo"',
            'id="sent-neutro"', 'id="sent-indeterminado"', 'id="sent-acuracia"',
            'id="sent-macro-f1"', 'id="sent-balanced"', 'id="sent-kappa"',
            'id="sent-n-pares"', 'id="sent-observacao"',
            'id="grafico-sent-geral"', 'id="grafico-sent-produto"',
            'id="grafico-sent-plataforma"', 'id="grafico-sent-nota"',
            'id="matriz-cabeca"', 'id="corpo-matriz"', 'id="corpo-metricas"',
            'id="exs-produto"', 'id="exs-plataforma"', 'id="exs-nota"',
            'id="exs-sentimento"', 'id="exs-idioma"', 'id="exs-apto"',
            'id="exs-busca"', 'id="exemplos-sent-lista"',
            'id="exemplos-sent-info"', 'id="exs-anterior"', 'id="exs-proxima"',
            'data-preset-sentimento="positivo"',
            'data-preset-sentimento="negativo" data-preset-nota="5"',
            'src="assets/js/graficos.js"', 'src="assets/js/sentimentos.js"',
            "rótulos fracos", "significa 93% de precisão na identificação",
            "sem redes neurais, sem LLMs", "linhas = tendência das estrelas",
        ):
            with self.subTest(marcador=marcador):
                self.assertIn(marcador, html)
        js = (RAIZ / "assets" / "js" / "sentimentos.js").read_text(encoding="utf-8")
        for endpoint in ("DadosPublicos.getRelatorio", "DadosPublicos.getAvaliacoes",
                         "DadosPublicos.getProdutos"):
            self.assertIn(endpoint, js)
        self.assertIn("AbortController", js)
        self.assertIn("textContent", js)
        self.assertNotIn("innerHTML", js)
        for fixo in ("896", "1071", "982"):
            self.assertNotIn(fixo, js)
        status, _tipo, _corpo = self._pedir("/assets/js/sentimentos.js")
        self.assertEqual(status, 200)
        # Coerência: soma das classes = total; matriz soma = pares comparáveis.
        _s, _c, corpo = self._pedir("/api/relatorio/sentimentos")
        rel = _json.loads(corpo)
        self.assertEqual(sum(rel["distribuicao"].values()),
                         rel["total_registros"])
        matriz = rel["comparacao_estrelas"]["matriz_confusao"]
        self.assertEqual(matriz["linhas"], "tendencia_das_estrelas")
        self.assertEqual(matriz["colunas"], "sentimento_previsto")
        self.assertEqual(sum(sum(linha) for linha in matriz["valores"]),
                         rel["comparacao_estrelas"]["n_pares"])
        # Divergência explorável: nota 5 com sentimento negativo existe.
        _s, _c, corpo = self._pedir(
            "/api/avaliacoes?nota=5&sentimento=negativo&por_pagina=5")
        divergentes = _json.loads(corpo)
        self.assertGreater(divergentes["total"], 0)
        self.assertTrue(all(i["nota"] == 5.0 and i["sentimento_geral"] == "negativo"
                            for i in divergentes["itens"]))

    def test_fluxograma_visivel_na_visao_geral_r8(self):
        html = self._html("index.html")
        # Causa do bug (R1): <script> aninhado impedia index.js de executar.
        self.assertNotIn("<script><script", html)
        self.assertIn('<script src="assets/js/index.js"></script>', html)
        # Seção dentro da Visão Geral: após o painel, antes do vídeo.
        self.assertLess(html.index('id="painel-geral"'), html.index('id="fluxo"'))
        self.assertLess(html.index('id="fluxo"'),
                        html.index("VÍDEO DE APRESENTAÇÃO"))
        self.assertIn("Arquitetura e fluxo de processamento do LIAA", html)
        self.assertNotIn('id="fluxo" class="grafico-vazio"', html)

    def test_recomendacao_r8_interface(self):
        html = self._html("recomendacao.html")
        for marcador in (
            'id="perfil-aspectos"', 'id="btn-executar"', 'id="btn-restaurar"',
            'id="rec-categoria"', 'id="perfil-aplicado"',
            'id="resultados-recomendacao"', 'id="nenhum-elegivel"',
            'id="recomendacao-erro"', 'src="assets/js/recomendacao.js"',
            "(positivos − negativos) / (positivos + negativos + 5)",
            "não uma probabilidade de",
            "Cosseno (apenas desempate)",
        ):
            with self.subTest(marcador=marcador):
                self.assertIn(marcador, html)
        js = (RAIZ / "assets" / "js" / "recomendacao.js").read_text(encoding="utf-8")
        self.assertIn("DadosPublicos.recomendar", js)
        self.assertIn("DadosPublicos.getRelatorio", js)
        self.assertIn("AbortController", js)
        self.assertIn("textContent", js)
        self.assertNotIn("innerHTML", js)
        status, _tipo, _corpo = self._pedir("/assets/js/recomendacao.js")
        self.assertEqual(status, 200)

    def test_documentacao_r9_metodologia_e_manual(self):
        import json as _json
        import re as _re

        met = self._html("metodologia.html")
        doc = self._html("documentacao.html")
        for marcador in (
            'id="problema"', 'id="objetivos"', 'id="arquitetura"',
            'id="etapa0"', 'id="etapa1"', 'id="etapa2"', 'id="etapa3"',
            'id="etapa4"', 'id="etapa5"', 'id="amostra"', 'id="limitacoes"',
            "não é probabilidade de satisfação", "rótulos fracos",
            "não se calculam precisão/recall/F1 do ABSA",
            'href="integracao.html"', 'href="qualidade.html"',
            'href="sentimentos.html"', 'href="absa.html"',
            'href="recomendacao.html"', 'href="documentacao.html"',
            'src="assets/js/documentacao.js"',
        ):
            with self.subTest(metodologia=marcador):
                self.assertIn(marcador, met)
        for marcador in (
            'id="visao"', 'id="tecnologias"', 'id="ferramentas-ia"',
            'id="estrutura"', 'id="instalacao"', 'id="dados-relatorios"',
            'id="api-local"', 'id="testes-reproducao"', 'id="limitacoes-futuro"',
            "Antigravity", "OpenCode", "Encode", "DeepSeek", "Musi",
            "NotebookLM", "ChatGPT",
            "Ambientes e ferramentas de desenvolvimento",
            "Modelos de IA utilizados como assistentes",
            "Geração de conteúdo audiovisual",
            "Apoio intelectual e metodológico",
            "dependência de execução dos algoritmos",
            "python -X utf8 servidor.py",
            "http://127.0.0.1:8000/index.html",
            "http://127.0.0.1:8000/base-dados.html",
            "http://127.0.0.1:8000/recomendacao.html",
            "GET /api/resumo", "GET /api/produtos",
            "GET /api/relatorio/integracao", "GET /api/avaliacoes",
            "GET /api/mencoes-absa", "GET /api/recomendador",
            "python -X utf8 -m unittest discover -s testes -v",
            "python -X utf8 processamento/seguranca_dados.py --verificar",
            "python -X utf8 recomendador/recomendacao.py --perfil camera=0.6,bateria=0.4",
            "Referências bibliográficas:",
        ):
            with self.subTest(documentacao=marcador):
                self.assertIn(marcador, doc)
        # Âncoras do sumário resolvem na própria página; links internos existem.
        for nome, pagina_html in (("metodologia", met), ("documentacao", doc)):
            ids = set(_re.findall(r'id="([^"]+)"', pagina_html))
            for ancora in _re.findall(r'href="#([^"]+)"', pagina_html):
                self.assertIn(ancora, ids, f"{nome}: âncora #{ancora} sem destino")
            for href in _re.findall(r'href="([a-z0-9-]+\.html)"', pagina_html):
                self.assertIn(href, PAGINAS, f"{nome}: link inexistente {href}")
        # Consistência numérica documentada × API real (formato pt-BR).
        _s, _c, corpo = self._pedir("/api/resumo")
        resumo = _json.loads(corpo)
        def pt(n):
            return f"{int(n):,}".replace(",", ".")
        self.assertIn(pt(resumo["total_avaliacoes"]), met)
        self.assertIn(pt(resumo["por_plataforma"]["amazon"]), met)
        self.assertIn(pt(resumo["por_plataforma"]["mercadolivre"]), met)
        self.assertIn(pt(resumo["total_produtos"]), met)
        _s, _c, corpo = self._pedir("/api/relatorio/absa")
        absa_rel = _json.loads(corpo)
        self.assertIn(pt(absa_rel["cobertura"]["registros_com_algum_aspecto"]), met)
        self.assertIn(pt(absa_rel["cobertura"]["total_mencoes"]), met)
        status, _tipo, _corpo = self._pedir("/assets/js/documentacao.js")
        self.assertEqual(status, 200)

    def test_consistencia_r10_index(self):
        html = self._html("index.html")
        js = (RAIZ / "assets" / "js" / "index.js").read_text(encoding="utf-8")
        self.assertIn("<title>LIAA — Laboratório de Inteligência", html)
        self.assertNotIn("modelos de ABSA na etapa E2", html)
        self.assertIn("análise lexical por aspectos (ABSA, Etapa 4)", html)
        self.assertIn("Seis etapas conectam", html)
        for etapa in ("Etapa 0", "Etapa 1", "Etapa 2", "Etapa 3", "Etapa 4", "Etapa 5"):
            self.assertIn(f"id: '{etapa}'", js)
        css = (RAIZ / "assets" / "css" / "plataforma.css").read_text(encoding="utf-8")
        self.assertIn("body.pagina-inicial .hero { overflow: hidden; }", css)

    def test_dashboard_r3_presente_sem_valores_fixos(self):
        html = self._html("index.html")
        for marcador in (
            'id="painel-geral"', 'id="kpi-total-avaliacoes"', 'id="kpi-produtos"',
            'id="kpi-anuncios"', 'id="kpi-plataformas"', 'id="kpi-aptos"',
            'id="kpi-cobertura"', 'id="kpi-mencoes"',
            'id="grafico-plataformas"', 'id="grafico-notas"',
            'id="grafico-sentimentos"', 'id="grafico-cobertura-absa"',
            'id="dashboard-erro"', "Carregando",
            'src="assets/js/graficos.js"', 'src="assets/js/dashboard.js"',
            'src="assets/js/plataforma.js"',
        ):
            with self.subTest(marcador=marcador):
                self.assertIn(marcador, html)
        # Nenhum indicador fixo no HTML/JS do dashboard: tudo vem da API.
        dashboard_js = (RAIZ / "assets" / "js" / "dashboard.js").read_text(
            encoding="utf-8")
        texto_painel = html.split('id="painel-geral"', 1)[1].split(
            "<!-- VÍDEO", 1)[0]
        for fixo in ("1.071", "1071", "763", "308"):
            self.assertNotIn(fixo, texto_painel)
            self.assertNotIn(fixo, dashboard_js)
        self.assertIn("DadosPublicos.getResumo", dashboard_js)
        self.assertNotIn("innerHTML", dashboard_js)
        graficos_js = (RAIZ / "assets" / "js" / "graficos.js").read_text(
            encoding="utf-8")
        self.assertIn("createElementNS", graficos_js)
        self.assertNotIn("innerHTML", graficos_js)
        self.assertNotIn("http://", graficos_js.replace(
            "http://www.w3.org/2000/svg", ""))
        for caminho in ("/assets/js/graficos.js", "/assets/js/dashboard.js"):
            status, _tipo, _corpo = self._pedir(caminho)
            self.assertEqual(status, 200)

    def test_fluxograma_r3_nos_reais_e_conexoes(self):
        js = (RAIZ / "assets" / "js" / "index.js").read_text(encoding="utf-8")
        for marcador in (
            "id: 'amazon'", "id: 'mercado'", "id: 'seguranca'",
            "id: 'integracao'", "id: 'limpeza'", "id: 'sentimentos'",
            "id: 'absa'", "id: 'recomendacao'", "id: 'rel'",
            "['amazon', 'seguranca'", "['absa', 'recomendacao'",
            "marker-end", "fx-edge-label", "fx-vizinho", "fx-link",
            "pagina: 'absa.html'", "pagina: 'recomendacao.html'",
            "pagina: 'qualidade.html'", "function fxPick", "function fxDraw",
        ):
            with self.subTest(marcador=marcador):
                self.assertIn(marcador, js)
        bloco_fxn = js.split("var FXN", 1)[1].split("var FXE", 1)[0]
        self.assertNotIn("id: 'E1'", bloco_fxn)  # abas STAGES legadas ficam fora
        self.assertNotIn("fxPick('E1')", js)
        css = (RAIZ / "assets" / "css" / "plataforma.css").read_text(
            encoding="utf-8")
        self.assertIn("repeat(8, minmax(0, 1fr))", css)
        self.assertIn(".fx-edge-label", css)

    def test_index_preserva_suas_funcionalidades(self):
        html = self._html("index.html")
        # R1: CSS/JS extraídos para assets/ (conteúdo preservado, links no HTML)
        js = (RAIZ / "assets" / "js" / "index.js").read_text(encoding="utf-8")
        self.assertIn('href="assets/css/index.css"', html)
        self.assertIn('href="assets/css/plataforma.css"', html)
        self.assertIn('src="assets/js/index.js"', html)
        self.assertIn('<body class="pagina-inicial">', html)
        for marcador in (
            'id="samples"', 'id="review"', 'id="aspects"', 'id="txt"',
            'id="steps"', 'id="stepPanel"', 'id="fx"', 'id="fxLines"',
            'id="q"', 'id="gfilters"', 'id="gloss"', 'id="runTabs"',
            'id="menuBtn"', 'id="bar"',
            "assets/video/Multidimensional_Ecom_AI%20(2).mp4",
        ):
            with self.subTest(marcador=marcador):
                self.assertIn(marcador, html)
        for marcador in ("function analyzeSeg", "function fxPick",
                         "IntersectionObserver"):
            with self.subTest(marcador_js=marcador):
                self.assertIn(marcador, js)
        css_index = (RAIZ / "assets" / "css" / "index.css").read_text(encoding="utf-8")
        self.assertIn("prefers-reduced-motion", css_index)


class TestApiLeitura(unittest.TestCase):
    """R2 — API GET-only de leitura: rotas, paginação, filtros, projeções."""

    @classmethod
    def setUpClass(cls):
        cls.httpd = servidor.criar_servidor("127.0.0.1", 0)
        cls.porta = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    PROIBIDOS = {"campos_originais", "comentario_original", "comentario_minusculo",
                 "comentario_comparacao", "titulo_produto_origem",
                 "url_produto_origem", "url_produto", "id_avaliacao_original",
                 "caminho", "arquivo_origem", "url_origem", "id_origem"}

    def _pedir_json(self, caminho: str, metodo: str = "GET"):
        conn = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=15)
        try:
            conn.request(metodo, caminho)
            resp = conn.getresponse()
            corpo = resp.read()
            cabecalhos = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, cabecalhos, corpo
        finally:
            conn.close()

    def _chaves(self, valor, acc=None):
        acc = set() if acc is None else acc
        if isinstance(valor, dict):
            acc.update(valor.keys())
            for item in valor.values():
                self._chaves(item, acc)
        elif isinstance(valor, list):
            for item in valor:
                self._chaves(item, acc)
        return acc

    def test_resumo_e_produtos_200(self):
        import json as _json
        status, cab, corpo = self._pedir_json("/api/resumo")
        self.assertEqual(status, 200)
        self.assertIn("application/json", cab.get("content-type", ""))
        dados = _json.loads(corpo)
        self.assertEqual(dados["total_avaliacoes"], 1071)
        self.assertEqual(dados["total_produtos"], 4)
        self.assertEqual(dados["total_anuncios"], 8)
        self.assertEqual(dados["por_plataforma"],
                         {"amazon": 308, "mercadolivre": 763})
        status, _cab, corpo = self._pedir_json("/api/produtos")
        self.assertEqual(status, 200)
        produtos = _json.loads(corpo)
        self.assertEqual(produtos["total"], 4)
        refs = {p["produto_ref"] for p in produtos["itens"]}
        self.assertEqual(refs, {"iphone17-256", "galaxy-s25-256",
                                "jbl-tune-730bt", "acer-aspire-go-15"})
        self.assertTrue(self._chaves(produtos).isdisjoint(self.PROIBIDOS))

    def test_relatorios_200_sem_caminhos_internos(self):
        import json as _json
        for nome, chave in (("integracao", "por_plataforma"),
                            ("qualidade", "validade"),
                            ("sentimentos", "distribuicao"),
                            ("absa", "cobertura")):
            with self.subTest(relatorio=nome):
                status, _cab, corpo = self._pedir_json(f"/api/relatorio/{nome}")
                self.assertEqual(status, 200)
                dados = _json.loads(corpo)
                self.assertIn(chave, dados)
                self.assertNotIn("caminho", self._chaves(dados))
        status, _cab, _corpo = self._pedir_json("/api/relatorio/recomendacao")
        self.assertEqual(status, 404)  # não autorizado nesta etapa

    def test_avaliacoes_paginacao_e_projecao(self):
        import json as _json
        status, _cab, corpo = self._pedir_json("/api/avaliacoes?por_pagina=2")
        self.assertEqual(status, 200)
        dados = _json.loads(corpo)
        self.assertEqual(dados["total"], 1071)
        self.assertEqual(dados["total_paginas"], 536)
        self.assertEqual(len(dados["itens"]), 2)
        esperado = {"id_registro", "produto_ref", "plataforma", "nota",
                    "comentario_limpo", "texto_truncado", "validade_comentario",
                    "idioma", "apto_para_analise", "qtd_palavras",
                    "sentimento_geral", "score_sentimento",
                    "confianca_sentimento", "n_aspectos"}
        self.assertEqual(set(dados["itens"][0].keys()), esperado)
        self.assertTrue(self._chaves(dados).isdisjoint(self.PROIBIDOS))
        # página 2 não se sobrepõe à 1; página além do fim volta vazia (200)
        _s, _c, corpo2 = self._pedir_json("/api/avaliacoes?pagina=2&por_pagina=2")
        ids2 = {i["id_registro"] for i in _json.loads(corpo2)["itens"]}
        ids1 = {i["id_registro"] for i in dados["itens"]}
        self.assertTrue(ids1.isdisjoint(ids2))
        status, _cab, corpo3 = self._pedir_json("/api/avaliacoes?pagina=9999")
        self.assertEqual(status, 200)
        self.assertEqual(_json.loads(corpo3)["itens"], [])

    def test_avaliacoes_filtros_validos(self):
        import json as _json
        casos = [
            ("/api/avaliacoes?plataforma=amazon", "amazon"),
            ("/api/avaliacoes?produto=acer-aspire-go-15", "acer-aspire-go-15"),
        ]
        for caminho, esperado in casos:
            with self.subTest(caminho=caminho):
                status, _cab, corpo = self._pedir_json(caminho)
                self.assertEqual(status, 200)
                dados = _json.loads(corpo)
                self.assertGreater(dados["total"], 0)
                chave = "plataforma" if "plataforma=" in caminho else "produto_ref"
                self.assertTrue(all(i[chave] == esperado for i in dados["itens"]))
        status, _cab, corpo = self._pedir_json(
            "/api/avaliacoes?sentimento=positivo&busca=bateria")
        self.assertEqual(status, 200)
        dados = _json.loads(corpo)
        self.assertGreater(dados["total"], 0)
        self.assertTrue(all(i["sentimento_geral"] == "positivo"
                            for i in dados["itens"]))

    def test_parametros_invalidos_400(self):
        invalidos = [
            "/api/avaliacoes?por_pagina=51",
            "/api/avaliacoes?por_pagina=0",
            "/api/avaliacoes?pagina=0",
            "/api/avaliacoes?pagina=abc",
            "/api/avaliacoes?produto=inexistente",
            "/api/avaliacoes?plataforma=ebay",
            "/api/avaliacoes?nota=9",
            "/api/avaliacoes?nota=abc",
            "/api/avaliacoes?sentimento=feliz",
            "/api/avaliacoes?validade=foo",
            "/api/avaliacoes?idioma=fr",
            "/api/avaliacoes?apto=sim",
            "/api/avaliacoes?desconhecido=1",
            "/api/avaliacoes?pagina=1&pagina=2",
            "/api/avaliacoes?pagina=",
            "/api/resumo?pagina=1",
            "/api/mencoes-absa?aspecto=inexistente",
            "/api/mencoes-absa?tipo_mencao=foo",
            "/api/mencoes-absa?por_pagina=999",
        ]
        for caminho in invalidos:
            with self.subTest(caminho=caminho):
                status, _cab, corpo = self._pedir_json(caminho)
                self.assertEqual(status, 400)
                self.assertIn("erro", corpo.decode("utf-8"))
                self.assertNotIn("Traceback", corpo.decode("utf-8"))

    def test_mencoes_absa_paginacao_e_filtros(self):
        import json as _json
        status, _cab, corpo = self._pedir_json("/api/mencoes-absa?por_pagina=3")
        self.assertEqual(status, 200)
        dados = _json.loads(corpo)
        self.assertEqual(dados["total"], 1549)
        esperado = {"id_registro", "produto_ref", "plataforma",
                    "aspecto_canonico", "aspecto", "sentimento", "score",
                    "confianca", "tipo_mencao", "trecho_evidencia", "misto",
                    "qtd_evidencias", "termos_evidencia"}
        self.assertEqual(set(dados["itens"][0].keys()), esperado)
        status, _cab, corpo = self._pedir_json(
            "/api/mencoes-absa?aspecto=camera&sentimento=positivo")
        self.assertEqual(status, 200)
        dados = _json.loads(corpo)
        self.assertGreater(dados["total"], 0)
        self.assertTrue(all(i["aspecto_canonico"] == "camera"
                            and i["sentimento"] == "positivo"
                            for i in dados["itens"]))
        self.assertTrue(self._chaves(dados).isdisjoint(self.PROIBIDOS))

    def test_rotas_inexistentes_404_e_metodos_405(self):
        for caminho in ("/api/foo", "/api", "/api/relatorio/", "/api/avaliacoes/"):
            with self.subTest(caminho=caminho):
                status, _cab, _corpo = self._pedir_json(caminho)
                self.assertEqual(status, 404)
        for metodo in ("POST", "PUT", "DELETE", "PATCH"):
            with self.subTest(metodo=metodo):
                status, cab, _corpo = self._pedir_json("/api/resumo", metodo)
                self.assertEqual(status, 405)
                self.assertEqual(cab.get("allow"), "GET")
        status, cab, _corpo = self._pedir_json("/api/avaliacoes", "POST")
        self.assertEqual(status, 405)
        status, cab, _corpo = self._pedir_json("/api/resumo", "HEAD")
        self.assertEqual(status, 405)

    def test_traversal_e_bases_brutas_seguem_bloqueados(self):
        for caminho in ("/api/../dados/produtos.json",
                        "/api/%2e%2e/dados/produtos.json",
                        "/dados/dados_tratados/base_absa.json",
                        "/dados/_backup_originais/amazon_apple-iphone-17-de-256-gb-preto_B0GQW2J4SK.json",
                        "/dados/manifesto_originais.json"):
            with self.subTest(caminho=caminho):
                status, _cab, corpo = self._pedir_json(caminho)
                self.assertIn(status, (404, 400))
                self.assertNotIn(b"campos_originais", corpo)

    def test_coerencia_totais_resumo_integracao_avaliacoes(self):  # R4
        import json as _json
        _s, _c, corpo = self._pedir_json("/api/resumo")
        resumo = _json.loads(corpo)
        _s, _c, corpo = self._pedir_json("/api/relatorio/integracao")
        integracao = _json.loads(corpo)
        _s, _c, corpo = self._pedir_json("/api/produtos")
        produtos = _json.loads(corpo)
        self.assertEqual(resumo["total_avaliacoes"],
                         integracao["saida"]["registros"])
        self.assertEqual(sum(resumo["por_plataforma"].values()),
                         resumo["total_avaliacoes"])
        self.assertEqual(sum(resumo["por_produto"].values()),
                         resumo["total_avaliacoes"])
        self.assertEqual(resumo["total_produtos"], produtos["total"])
        self.assertEqual(resumo["total_anuncios"],
                         sum(len(p["anuncios"]) for p in produtos["itens"]))
        self.assertEqual(integracao["sem_correspondencia"]["total"], 0)
        self.assertEqual(integracao["entrada"]["registros_total"],
                         resumo["total_avaliacoes"])

    def test_recomendador_endpoint_e_projecaos(self):  # R8
        import json as _json
        from urllib.parse import quote
        status, _cab, corpo = self._pedir_json(
            "/api/recomendador?perfil=" + quote("camera=0.6,bateria=0.4", safe=""))
        self.assertEqual(status, 200)
        dados = _json.loads(corpo)
        self.assertEqual(dados["perfil_normalizado"],
                         {"bateria": 0.4, "camera": 0.6})
        self.assertIn("não uma probabilidade de satisfação"
                      if False else "NAO e probabilidade",
                      dados["interpretacao_score"] + dados["interpretacao_score"].replace("Ã", "A"))
        smartphone = dados["por_categoria"]["smartphone"]
        self.assertEqual(len(smartphone["ranking"]), 2)
        fichas = {f["produto_ref"]: f for f in smartphone["produtos"]}
        scores = [fichas[r]["score_principal"] for r in smartphone["ranking"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(smartphone["recomendacao"], smartphone["ranking"][0])
        # Rastreabilidade: toda evidência exibida existe na base ABSA.
        validos = {
            (r["id_registro"], e["trecho_evidencia"])
            for r in servidor._dados()["registros"]
            for e in (r.get("analise_aspectos") or [])
        }
        total_evidencias = 0
        for grupo in dados["por_categoria"].values():
            for ficha in grupo["produtos"]:
                for chave in ("aspectos_favoraveis", "aspectos_desfavoraveis"):
                    for item in ficha[chave]:
                        for ev in item["evidencias"]:
                            total_evidencias += 1
                            self.assertIn((ev["id_registro"], ev["trecho"]), validos)
        self.assertGreater(total_evidencias, 0)
        # Categoria de produto único: ficha elegível, sem ranking.
        jbl = dados["por_categoria"]["fone_de_ouvido"]
        self.assertTrue(jbl["produto_unico"])
        self.assertEqual(jbl["ranking"], [])
        self.assertEqual(jbl["produtos"][0]["status"], "elegivel")
        self.assertIn("camera", jbl["produtos"][0]["aspectos_nao_aplicaveis"])
        # Acer: só bateria com 1 menção -> evidência insuficiente, não elegível.
        acer = dados["por_categoria"]["notebook"]["produtos"][0]
        self.assertEqual(acer["status"], "dados_insuficientes")
        self.assertIsNone(acer["rank_na_categoria"])

    def test_recomendador_parametros_invalidos_400(self):
        from urllib.parse import quote
        invalidos = [
            "/api/recomendador",
            "/api/recomendador?perfil=",
            "/api/recomendador?perfil=" + quote("camera=-1", safe=""),
            "/api/recomendador?perfil=" + quote("aspecto-falso=1", safe=""),
            "/api/recomendador?perfil=" + quote("camera=abc", safe=""),
            "/api/recomendador?perfil=" + quote("camera=0", safe=""),
            "/api/recomendador?perfil=camera=1&extra=2",
            "/api/recomendador?perfil=" + quote(",".join(f"a{i}=1" for i in range(21)), safe=""),
        ]
        for caminho in invalidos:
            with self.subTest(caminho=caminho):
                status, _cab, corpo = self._pedir_json(caminho)
                self.assertEqual(status, 400)
                self.assertNotIn("Traceback", corpo.decode("utf-8"))
        status, cab, _corpo = self._pedir_json(
            "/api/recomendador?perfil=camera=1", "POST")
        self.assertEqual(status, 405)
        self.assertEqual(cab.get("allow"), "GET")

    def test_aquecimento_recomendador_com_fake(self):
        # Sem tocar no módulo real: injeta um fake e verifica lock/cache/falha.
        estado_salvo = dict(servidor._RECOMENDADOR_ESTADO)
        try:
            servidor._RECOMENDADOR_ESTADO.clear()
            chamadas = []

            class ModuloFake:
                def carregar_registros(self):
                    chamadas.append("registros")
                    return [{}, {}]

                def carregar_catalogo(self):
                    chamadas.append("catalogo")
                    return {"a": {}, "b": {}}

                def carregar_modulo_legado(self):
                    chamadas.append("legado")
                    return object()

            estado = servidor.aquecer_recomendador(ModuloFake())
            self.assertTrue(estado["aquecido"])
            self.assertEqual(estado["registros"], 2)
            estado2 = servidor.aquecer_recomendador(ModuloFake())
            self.assertEqual(estado2, estado)
            self.assertEqual(chamadas.count("registros"), 1)  # cache: 1x só
            # falha do legado não derruba o aquecimento de registros/catálogo
            servidor._RECOMENDADOR_ESTADO.clear()

            class ModuloQuebrado:
                def carregar_registros(self):
                    raise ImportError("sem dependências")

                def carregar_catalogo(self):
                    return {}

                def carregar_modulo_legado(self):
                    return object()

            estado3 = servidor.aquecer_recomendador(ModuloQuebrado())
            self.assertFalse(estado3["aquecido"])
        finally:
            servidor._RECOMENDADOR_ESTADO.clear()
            servidor._RECOMENDADOR_ESTADO.update(estado_salvo)


if __name__ == "__main__":
    unittest.main(verbosity=2)
