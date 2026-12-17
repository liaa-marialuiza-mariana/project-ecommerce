# -*- coding: utf-8 -*-
"""Testes da exportação estática para GitHub Pages.

Verifica JSONs gerados a partir dos dados reais (contagens × servidor),
integridade referencial, ausência de duplicados, equivalência Python×JS
do recomendador e dos filtros/paginação (via Node), caminhos relativos
compatíveis com o subdiretório /project-ecommerce/, sintaxe JS e que uma
falha de geração não sobrescreve os arquivos publicados.
Uso: python -X utf8 testes/test_exportacao_github_pages.py
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "processamento"))

import exportar_dados_publicos  # noqa: E402
import servidor  # noqa: E402

ARQUIVOS_ESPERADOS = {
    "resumo.json", "produtos.json", "relatorio_integracao.json",
    "relatorio_qualidade.json", "relatorio_sentimentos.json",
    "relatorio_absa.json", "avaliacoes.json", "mencoes_absa.json",
    "recomendador.json", "manifesto.json",
}
NODE = shutil.which("node")


def _comparar(esperado, obtido, caminho="raiz", diffs=None, tol=1e-6):
    diffs = [] if diffs is None else diffs
    if isinstance(esperado, dict):
        if not isinstance(obtido, dict):
            diffs.append(f"{caminho}: tipo")
            return diffs
        for k in esperado:
            if k not in obtido:
                diffs.append(f"{caminho}.{k}: ausente")
            else:
                _comparar(esperado[k], obtido[k], f"{caminho}.{k}", diffs, tol)
        for k in obtido:
            if k not in esperado:
                diffs.append(f"{caminho}.{k}: extra")
    elif isinstance(esperado, list):
        if not isinstance(obtido, list) or len(esperado) != len(obtido):
            diffs.append(f"{caminho}: lista difere ({len(esperado) if isinstance(esperado,list) else '?'} vs {len(obtido) if isinstance(obtido,list) else '?'})")
        else:
            for i, (a, b) in enumerate(zip(esperado, obtido)):
                _comparar(a, b, f"{caminho}[{i}]", diffs, tol)
    elif isinstance(esperado, float) or isinstance(obtido, float):
        if esperado is None or obtido is None or abs(float(esperado) - float(obtido)) > tol:
            diffs.append(f"{caminho}: {esperado!r} vs {obtido!r}")
    elif esperado != obtido:
        diffs.append(f"{caminho}: {esperado!r} vs {obtido!r}")
    return diffs


class TestExportacao(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="export_ghpages_"))
        cls.resumo_export = exportar_dados_publicos.exportar(cls.tmp)
        cls.payloads = {}
        for nome in ARQUIVOS_ESPERADOS:
            texto = (cls.tmp / nome).read_text(encoding="utf-8")
            cls.payloads[nome] = json.loads(texto)["dados"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_todos_arquivos_gerados_e_json_validos(self):
        self.assertEqual({p.name for p in self.tmp.iterdir()}, ARQUIVOS_ESPERADOS)
        for nome in ARQUIVOS_ESPERADOS:
            envelope = json.loads((self.tmp / nome).read_text(encoding="utf-8"))
            self.assertIn("_meta", envelope, nome)
            self.assertEqual(envelope["_meta"]["versao_esquema"],
                             exportar_dados_publicos.VERSAO_ESQUEMA, nome)
            self.assertIn("dados", envelope, nome)

    def test_numeros_correspondem_ao_backend(self):
        dados = servidor._dados()
        resumo = self.payloads["resumo.json"]
        self.assertEqual(resumo, servidor._resumo())
        self.assertEqual(self.payloads["produtos.json"], servidor._produtos())
        for nome, chave in (("relatorio_integracao.json", "integracao"),
                            ("relatorio_qualidade.json", "qualidade"),
                            ("relatorio_sentimentos.json", "sentimentos"),
                            ("relatorio_absa.json", "absa")):
            self.assertEqual(
                self.payloads[nome],
                servidor._remover_chaves(dados["relatorios"][chave]), nome)
        self.assertEqual(self.payloads["avaliacoes.json"]["total"],
                         len(dados["registros"]))
        self.assertEqual(self.payloads["mencoes_absa.json"]["total"],
                         len(dados["mencoes"]))

    def test_sem_duplicados_e_relacionamentos(self):
        avaliacoes = self.payloads["avaliacoes.json"]["itens"]
        ids = [a["id_registro"] for a in avaliacoes]
        self.assertEqual(len(ids), len(set(ids)))
        ids_set = set(ids)
        refs = {p["produto_ref"] for p in self.payloads["produtos.json"]["itens"]}
        for m in self.payloads["mencoes_absa.json"]["itens"]:
            self.assertIn(m["id_registro"], ids_set)
            self.assertIn(m["produto_ref"], refs)
            self.assertTrue(m["aspecto_canonico"])
        # reconstrução independente a partir da base
        registros = servidor._dados()["registros"]
        self.assertEqual(sum(len(r.get("analise_aspectos") or [])
                             for r in registros),
                         self.payloads["mencoes_absa.json"]["total"])

    def test_lf_e_hashes_do_manifesto_conferem_9_de_9(self):
        # Vale para a exportação de teste e para os arquivos publicados.
        for diretorio in (self.tmp, RAIZ / "assets" / "data"):
            manifesto = json.loads(
                (diretorio / "manifesto.json").read_text(encoding="utf-8"))["dados"]
            hashes = manifesto["sha256_saidas"]
            self.assertEqual(len(hashes), 9, diretorio)
            for nome, esperado in hashes.items():
                bruto = (diretorio / nome).read_bytes()
                self.assertNotIn(b"\r\n", bruto, f"{diretorio}/{nome}: CRLF presente")
                self.assertEqual(hashlib.sha256(bruto).hexdigest(), esperado,
                                 f"{diretorio}/{nome}: hash do manifesto diverge dos bytes")
            for nome in ARQUIVOS_ESPERADOS:
                self.assertNotIn(b"\r\n", (diretorio / nome).read_bytes(),
                                 f"{diretorio}/{nome}: CRLF presente")

    def test_falha_nao_sobrescreve_publicados(self):
        antes = {n: (self.tmp / n).read_bytes() for n in ARQUIVOS_ESPERADOS}
        original = exportar_dados_publicos.gerar_payloads
        def _falhar():
            raise RuntimeError("falha sintética")
        exportar_dados_publicos.gerar_payloads = _falhar
        try:
            with self.assertRaises(RuntimeError):
                exportar_dados_publicos.exportar(self.tmp)
        finally:
            exportar_dados_publicos.gerar_payloads = original
        for nome, conteudo in antes.items():
            self.assertEqual((self.tmp / nome).read_bytes(), conteudo, nome)

    def test_caminhos_relativos_e_paginas_adaptadas(self):
        camada = (RAIZ / "assets" / "js" / "dados-publicos.js").read_text(encoding="utf-8")
        self.assertIn("assets/data/", camada)
        self.assertNotIn("fetch('/api", camada)
        for js in (RAIZ / "assets" / "js").glob("*.js"):
            texto = js.read_text(encoding="utf-8")
            self.assertNotIn("fetch('/api", texto, js.name)
            self.assertNotIn('fetch("/api', texto, js.name)
        for pagina, script in (("index.html", "dashboard.js"),
                               ("base-dados.html", "base-dados.js"),
                               ("integracao.html", "integracao.js"),
                               ("qualidade.html", "qualidade.js"),
                               ("sentimentos.html", "sentimentos.js"),
                               ("absa.html", "absa.js"),
                               ("recomendacao.html", "recomendacao.js")):
            html = (RAIZ / pagina).read_text(encoding="utf-8")
            self.assertIn("assets/js/dados-publicos.js", html, pagina)
            self.assertLess(html.index("dados-publicos.js"), html.index(script), pagina)

    def test_servidor_local_serve_assets_data(self):
        self.assertIsNotNone(servidor.resolver_arquivo("/assets/data/resumo.json"))
        self.assertIsNone(servidor.resolver_arquivo("/assets/js/arquivo.json"))
        self.assertIsNone(servidor.resolver_arquivo("/dados/produtos.json"))


@unittest.skipUnless(NODE, "Node.js não disponível para o teste de equivalência")
class TestEquivalenciaJS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="equiv_ghpages_"))
        # usa os JSONs PUBLICADOS em assets/data (os mesmos do GitHub Pages)
        cls.dir_dados = RAIZ / "assets" / "data"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _rodar_node(self, casos):
        casos_path = self.tmp / "casos.json"
        saida_path = self.tmp / "saida.json"
        casos_path.write_text(json.dumps(casos, ensure_ascii=False), encoding="utf-8")
        r = subprocess.run(
            [NODE, str(RAIZ / "testes" / "equivalencia_dados_publicos.js"),
             str(self.dir_dados), str(casos_path), str(saida_path)],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(saida_path.read_text(encoding="utf-8"))

    def test_recomendador_equivalente_ao_python(self):
        perfis = [
            "camera=0.6,bateria=0.4",
            "bateria=1",
            "qualidade_som=0.7,conforto=0.3",
            "camera=0.1,tela=0.9,preco=2",
            "teclado=1",
            "desempenho=3,camera=1,bateria=1,preco=1,design=2",
            "inexistente=1",
            "camera=0",
        ]
        saida = self._rodar_node({"perfis": perfis})
        for perfil, obtido in zip(perfis, saida["perfis"]):
            if "erro" in obtido:
                with self.assertRaises(servidor.ErroApi, msg=perfil):
                    servidor._api_recomendador(perfil)
                continue
            esperado = servidor._api_recomendador(perfil)
            diffs = _comparar(esperado, obtido, tol=1e-6)
            self.assertEqual(diffs, [], f"perfil {perfil}:\n" + "\n".join(diffs[:20]))

    def test_filtros_equivalentes_ao_servidor(self):
        casos_av = [
            {},
            {"pagina": "2", "por_pagina": "10"},
            {"produto": "iphone17-256", "por_pagina": "10"},
            {"plataforma": "amazon", "nota": "5", "por_pagina": "50"},
            {"sentimento": "negativo", "apto": "true"},
            {"busca": "camera"},
            {"busca": "câmera", "por_pagina": "10"},
            {"validade": "texto_vazio"},
        ]
        casos_men = [
            {},
            {"aspecto": "camera", "sentimento": "positivo", "por_pagina": "10"},
            {"produto": "jbl-tune-730bt", "tipo_mencao": "implicita"},
            {"busca": "bateria"},
        ]
        saida = self._rodar_node({"avaliacoes": casos_av, "mencoes": casos_men})
        for params, obtido in zip(casos_av, saida["avaliacoes"]):
            esperado = servidor._avaliacoes(urlencode(params))
            self.assertEqual(_comparar(esperado, obtido), [], str(params))
        for params, obtido in zip(casos_men, saida["mencoes"]):
            esperado = servidor._mencoes_absa(urlencode(params))
            self.assertEqual(_comparar(esperado, obtido), [], str(params))

    def test_sintaxe_javascript(self):
        for js in sorted((RAIZ / "assets" / "js").glob("*.js")):
            r = subprocess.run([NODE, "--check", str(js)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{js.name}: {r.stderr}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
