# -*- coding: utf-8 -*-
"""Testes da R11.1 — base de referência humana (amostra + templates).

Verifica reprodutibilidade da amostragem, unicidade dos HUM-*, correspondência
com a base real, integridade dos textos, ausência de dados proibidos nos
arquivos do anotador, separação das previsões do sistema e gabaritos vazios.
Uso: python -X utf8 testes/test_validacao_r11.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
import unittest
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "validacao"))
sys.path.insert(0, str(RAIZ))

import gerar_amostra  # noqa: E402

VALIDACAO = RAIZ / "validacao"
BASE = RAIZ / "dados" / "dados_tratados" / "base_absa.json"

COLUNAS_PROIBIDAS_ANOTADOR = {
    "nota", "nota_estrelas", "sentimento_automatico", "score_automatico",
    "confianca_automatica", "id_registro", "campos_originais",
    "comentario_original", "url_produto", "url_produto_origem",
    "titulo_produto_origem", "id_avaliacao_original", "origem",
}


def _ler_csv(nome: str):
    with (VALIDACAO / nome).open(encoding="utf-8", newline="") as f:
        leitor = csv.DictReader(f)
        return leitor.fieldnames or [], list(leitor)


class TestAmostraR11(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = json.loads(BASE.read_text(encoding="utf-8"))
        cls.registros = cls.base.get("registros", cls.base)
        cls.campos_sent, cls.amostra_sent = _ler_csv("amostra_sentimento.csv")
        cls.campos_absa, cls.amostra_absa = _ler_csv("amostra_absa.csv")
        cls.campos_gab, cls.gabarito = _ler_csv("gabarito_sentimento_template.csv")
        cls.campos_gab_absa, cls.gabarito_absa = _ler_csv("gabarito_absa_template.csv")
        cls.campos_prev, cls.previsoes = _ler_csv("previsoes_sentimento_sistema.csv")
        cls.mapeamento = json.loads(
            (VALIDACAO / "mapeamento_interno.json").read_text(encoding="utf-8"))
        cls.manifesto = json.loads(
            (VALIDACAO / "manifesto_amostra.json").read_text(encoding="utf-8"))

    # --- reprodutibilidade --------------------------------------------------
    def test_reprodutibilidade_mesma_configuracao(self):
        a = gerar_amostra.selecionar_amostra(self.registros)
        b = gerar_amostra.selecionar_amostra(self.registros)
        ids_a = [r["_id_humano"] for r in a["itens"]]
        ids_b = [r["_id_humano"] for r in b["itens"]]
        self.assertEqual(ids_a, ids_b)
        self.assertEqual([r["id_registro"] for r in a["itens"]],
                         [r["id_registro"] for r in b["itens"]])
        self.assertEqual(ids_a, [r["id_humano"] for r in self.amostra_sent])

    # --- unicidade e correspondência -----------------------------------------
    def test_ids_humanos_unicos_e_formato(self):
        ids = [r["id_humano"] for r in self.amostra_sent]
        self.assertEqual(len(ids), len(set(ids)))
        for identificador in ids:
            self.assertRegex(identificador, r"^HUM-\d{6}$")
        self.assertEqual(ids, [r["id_humano"] for r in self.amostra_absa])
        self.assertEqual(ids, [r["id_humano"] for r in self.gabarito])

    def test_correspondencia_com_registros_originais(self):
        por_id = {r["id_registro"]: r for r in self.registros}
        mapa = {m["id_humano"]: m for m in self.mapeamento}
        self.assertEqual(set(mapa), {r["id_humano"] for r in self.amostra_sent})
        for linha in self.amostra_sent:
            entrada = mapa[linha["id_humano"]]
            original = por_id[entrada["id_registro"]]
            self.assertEqual(linha["produto_ref"], original["produto_ref"])
            self.assertEqual(linha["plataforma"], original["plataforma"])
            # Integridade: texto do anotador == comentario_limpo da base
            self.assertEqual(linha["texto_avaliacao"],
                             original.get("comentario_limpo") or "")
            self.assertEqual(
                entrada["sha256_texto"],
                hashlib.sha256(linha["texto_avaliacao"].encode("utf-8")).hexdigest())

    def test_sem_textos_vazios_na_amostra(self):
        self.assertTrue(all(r["texto_avaliacao"].strip()
                            for r in self.amostra_sent))
        self.assertTrue(all(r.get("produto_ref") for r in self.amostra_sent))

    # --- privacidade / separação -----------------------------------------------
    def test_arquivos_anotador_sem_campos_proibidos(self):
        for campos in (self.campos_sent, self.campos_absa,
                       self.campos_gab, self.campos_gab_absa):
            self.assertTrue(set(campos).isdisjoint(COLUNAS_PROIBIDAS_ANOTADOR),
                            f"colunas proibidas em {campos}")
        # Nenhum identificador externo (ASIN/MLB/URL) nos textos dos arquivos
        amostra_bruta = (VALIDACAO / "amostra_sentimento.csv").read_text(
            encoding="utf-8")
        self.assertNotIn("http://", amostra_bruta)
        self.assertNotIn("https://", amostra_bruta)
        self.assertIsNone(re.search(r"\b(?:B0[A-Z0-9]{8}|MLB\d+)\b", amostra_bruta))

    def test_gabaritos_sem_rotulo_preenchido(self):
        self.assertIn("sentimento_humano", self.campos_gab)
        for linha in self.gabarito:
            self.assertEqual(linha["sentimento_humano"], "")
        for linha in self.gabarito_absa:
            self.assertEqual(linha["polaridade_humana"], "")
            self.assertEqual(linha["aspecto_canonico"], "")
            self.assertEqual(linha["trecho"], "")

    def test_previsoes_separadas_dos_arquivos_do_anotador(self):
        self.assertIn("sentimento_automatico", self.campos_prev)
        self.assertEqual(len(self.previsoes), len(self.amostra_sent))
        # Valores automáticos nunca aparecem como coluna nos arquivos do anotador
        for campos in (self.campos_sent, self.campos_absa, self.campos_gab):
            self.assertNotIn("sentimento_automatico", campos)

    # --- manifesto × arquivos --------------------------------------------------
    def test_manifesto_confere_com_amostra_e_fontes(self):
        manifesto = self.manifesto
        self.assertEqual(manifesto["selecionados"], len(self.amostra_sent))
        self.assertEqual(sum(manifesto["por_estrato"].values()),
                         manifesto["selecionados"])
        self.assertEqual(manifesto["por_estrato"]["representativa"], 300)
        self.assertEqual(
            dict(Counter(r["plataforma"] for r in self.amostra_sent)),
            {k: v for k, v in manifesto["por_plataforma"].items()})
        self.assertEqual(
            manifesto["hashes_fontes"]["base_absa.json"],
            hashlib.sha256(BASE.read_bytes()).hexdigest())
        mapa = {m["id_humano"]: m for m in self.mapeamento}
        for estrato in ("representativa", "complementar"):
            contagem = sum(1 for m in mapa.values() if m["estrato"] == estrato)
            self.assertEqual(contagem, manifesto["por_estrato"].get(estrato, 0))

    def test_manual_e_readme_existem_com_conteudo(self):
        manual = (VALIDACAO / "manual_rotulagem.md").read_text(encoding="utf-8")
        for termo in ("POSITIVO", "NEGATIVO", "NEUTRO", "INDETERMINADO",
                      "explícita", "implícita", "sem opinião explícita",
                      "Kappa", "Não" ):
            self.assertIn(termo, manual)
        readme = (VALIDACAO / "README.md").read_text(encoding="utf-8")
        self.assertIn("previsoes", readme)
        self.assertIn("manifesto_amostra.json", readme)


if __name__ == "__main__":
    unittest.main(verbosity=2)
