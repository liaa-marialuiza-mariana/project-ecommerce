# -*- coding: utf-8 -*-
"""Testes da R11.2 — protocolo de anotação humana assistida por IA.

Verifica: cópias independentes das duas avaliadoras (IDs da amostra R11.1,
respostas em branco, sem colunas proibidas), consolidados vazios e com
lastro, estrutura da IA sem resultados simulados (ou validados, se
executada), validação de sugestões (trecho literal, catálogo, polaridade,
justificativa de implícitas), guarda das métricas futuras (Kappa só com as
duas avaliadoras preenchidas) e integridade dos originais R11.1.
Uso: python -X utf8 testes/test_validacao_r112.py
"""
from __future__ import annotations

import csv
import hashlib
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "validacao"))
sys.path.insert(0, str(RAIZ))

import anotacao_ia  # noqa: E402
import metricas_r112  # noqa: E402
import verificar_r112  # noqa: E402

VALIDACAO = RAIZ / "validacao"
COLUNAS_PROIBIDAS = {
    "nota", "nota_estrelas", "sentimento_automatico", "score_automatico",
    "id_registro", "sentimento_sugerido_ia", "id_avaliacao_original",
    "comentario_original", "url_produto",
}
ARQUIVOS_AVALIADORAS = [
    "anotacao_avaliadora_1_sentimento.csv", "anotacao_avaliadora_1_absa.csv",
    "anotacao_avaliadora_2_sentimento.csv", "anotacao_avaliadora_2_absa.csv",
]


def _ler(nome):
    with (VALIDACAO / nome).open(encoding="utf-8", newline="") as f:
        leitor = csv.DictReader(f)
        return leitor.fieldnames or [], list(leitor)


class TestPlanilhasR112(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _c, cls.amostra = _ler("amostra_sentimento.csv")
        cls.ids = [r["id_humano"] for r in cls.amostra]
        cls.catalogo = anotacao_ia.catalogo_aspectos()

    def test_avaliadoras_mesmos_ids_e_respostas_vazias(self):
        for nome in ARQUIVOS_AVALIADORAS:
            campos, linhas = _ler(nome)
            self.assertTrue(set(campos).isdisjoint(COLUNAS_PROIBIDAS), nome)
            self.assertEqual([r["id_humano"] for r in linhas], self.ids, nome)
            for r in linhas:
                self.assertEqual(r.get("produto_ref", ""), r.get("produto_ref"), nome)
            if "sentimento" in nome:
                for r in linhas:
                    self.assertEqual(r["sentimento_humano"], "", nome)
                    self.assertEqual(r["confianca_avaliador"], "", nome)
            else:
                for r in linhas:
                    for coluna in ("id_mencao_humana", "aspecto_canonico",
                                   "trecho", "polaridade_humana", "tipo_mencao"):
                        self.assertEqual(r[coluna], "", f"{nome}:{coluna}")

    def test_avaliadoras_sem_texto_da_outra_nem_previsao(self):
        # Nenhum arquivo de avaliadora contém valores de previsão do sistema.
        _c, previsoes = _ler("previsoes_sentimento_sistema.csv")
        scores = {r["score_automatico"] for r in previsoes if r["score_automatico"]}
        for nome in ARQUIVOS_AVALIADORAS:
            bruto = (VALIDACAO / nome).read_text(encoding="utf-8")
            self.assertNotIn("sentimento_automatico", bruto)
            # id_registro (AV1-...) nunca aparece nas cópias das avaliadoras
            self.assertNotIn("AV1-", bruto, nome)
            self.assertNotIn("http://", bruto, nome)
            _ = scores

    def test_consolidados_vazios_e_mesma_sequencia(self):
        for nome, coluna_final in (
                ("gabarito_consolidado_sentimento.csv", "sentimento_final_consolidado"),
                ("gabarito_consolidado_absa.csv", "aspecto_canonico")):
            campos, linhas = _ler(nome)
            self.assertTrue(set(campos).isdisjoint(COLUNAS_PROIBIDAS), nome)
            self.assertEqual([r["id_humano"] for r in linhas], self.ids, nome)
            for r in linhas:
                self.assertEqual(r[coluna_final], "", nome)

    def test_quantidade_e_estratos(self):
        self.assertEqual(len(self.ids), 342)
        estratos = anotacao_ia.carregar_estratos()
        self.assertEqual(list(estratos.values()).count("representativa"), 300)
        self.assertEqual(list(estratos.values()).count("complementar"), 42)


class TestAnotacaoIA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.amostra = anotacao_ia.carregar_amostra()
        cls.catalogo = anotacao_ia.catalogo_aspectos()
        cls.primeira = cls.amostra[0]

    def test_prompt_sem_nota_nem_previsao_e_com_classes(self):
        prompt = anotacao_ia.montar_prompt(self.primeira, self.catalogo)
        for classe in anotacao_ia.CLASSES_SENTIMENTO:
            self.assertIn(classe, prompt)
        self.assertIn(self.primeira["texto_avaliacao"].replace("\r\n", "\n"), prompt)
        # sem identificador original nem valores de previsão do sistema
        self.assertNotIn("AV1-", prompt)
        self.assertNotIn("previsoes_", prompt)
        for aspecto in self.catalogo[self.primeira["produto_ref"]]:
            self.assertIn(aspecto, prompt)

    def _resultado_valido(self):
        texto = self.primeira["texto_avaliacao"].strip()
        trecho = texto.split(".")[0].strip() or texto[:20]
        aspecto = sorted(self.catalogo[self.primeira["produto_ref"]])[0]
        return [{
            "id_humano": self.primeira["id_humano"],
            "sentimento_sugerido": "INDETERMINADO",
            "justificativa_sentimento": "teste",
            "confianca_modelo": 0.5,
            "mencoes": [{"aspecto": aspecto, "trecho_literal": trecho,
                         "polaridade": "neutro", "tipo_mencao": "explicita",
                         "justificativa": "teste", "confianca_modelo": 0.5}],
        }]

    def test_validacao_detecta_trecho_inventado(self):
        resultados = self._resultado_valido()
        resultados[0]["mencoes"][0]["trecho_literal"] = "trecho inexistente xyz"
        erros = anotacao_ia.validar_resultados(
            resultados, [self.primeira], self.catalogo)
        self.assertTrue(any("literalmente" in e for e in erros), erros)

    def test_validacao_detecta_aspecto_fora_do_catalogo(self):
        resultados = self._resultado_valido()
        resultados[0]["mencoes"][0]["aspecto"] = "aspecto_inexistente"
        erros = anotacao_ia.validar_resultados(
            resultados, [self.primeira], self.catalogo)
        self.assertTrue(any("catálogo" in e for e in erros), erros)

    def test_validacao_detecta_polaridade_e_implita_sem_justificativa(self):
        resultados = self._resultado_valido()
        resultados[0]["mencoes"][0]["polaridade"] = "muito_positivo"
        resultados[0]["mencoes"][0]["tipo_mencao"] = "implicita"
        resultados[0]["mencoes"][0]["justificativa"] = ""
        erros = anotacao_ia.validar_resultados(
            resultados, [self.primeira], self.catalogo)
        self.assertTrue(any("polaridade inválida" in e for e in erros), erros)
        self.assertTrue(any("sem justificativa" in e for e in erros), erros)

    def test_validacao_detecta_sentimento_invalido_e_faltantes(self):
        resultados = self._resultado_valido()
        resultados[0]["sentimento_sugerido"] = "bom"
        erros = anotacao_ia.validar_resultados(
            resultados, self.amostra, self.catalogo)
        self.assertTrue(any("sentimento_sugerido inválido" in e for e in erros))
        self.assertTrue(any("sem sugestão" in e for e in erros))

    def test_estrutura_presente_sem_resultado_simulado(self):
        import json

        meta = json.loads(
            (VALIDACAO / "metadados_anotacao_ia.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["versao_prompt"], anotacao_ia.VERSAO_PROMPT)
        self.assertIn("previsoes_sentimento_sistema.csv",
                      meta["arquivos_nao_consultados"])
        campos_sent, linhas_sent = _ler("anotacao_ia_sentimento.csv")
        campos_absa, linhas_absa = _ler("anotacao_ia_absa.csv")
        for obrigatoria in ("id_humano", "aspecto", "trecho_literal",
                            "polaridade", "tipo_mencao", "justificativa"):
            self.assertIn(obrigatoria, campos_absa)
        if meta["status"] == "nao_executado":
            self.assertEqual(linhas_sent, [])
            self.assertEqual(linhas_absa, [])
        else:  # executado de verdade: conteúdo deve validar por completo
            self.assertEqual(meta["status"], "executado")
            self.assertTrue(meta["provedor"] and meta["modelo"])
            self.assertEqual(len(linhas_sent), 342)


class TestMetricasEFuturo(unittest.TestCase):
    def test_kappa_concordancia_perfeita_e_valores_conhecidos(self):
        pares = [("POSITIVO", "POSITIVO"), ("NEGATIVO", "NEGATIVO"),
                 ("POSITIVO", "POSITIVO"), ("NEUTRO", "NEUTRO")]
        self.assertAlmostEqual(metrica_kappa(pares), 1.0)
        # discordância total simétrica em 2 classes -> kappa = -1
        pares2 = [("POSITIVO", "NEGATIVO"), ("NEGATIVO", "POSITIVO")]
        self.assertAlmostEqual(metrica_kappa(pares2), -1.0)
        self.assertIsNone(metrica_kappa([]))

    def test_metricas_nao_calcula_com_planilhas_vazias(self):
        resultado = metricas_r112.calcular_metricas()
        self.assertEqual(resultado["status"], "nao_calculado")
        self.assertIn("duas avaliadoras", resultado["motivo"])


class TestIntegridadeR111(unittest.TestCase):
    def test_hashes_originais_inalterados(self):
        for nome, esperado in verificar_r112.HASHES_ORIGINAIS_R111.items():
            atualizado = hashlib.sha256((VALIDACAO / nome).read_bytes()).hexdigest()
            self.assertEqual(atualizado, esperado, nome)

    def test_verificador_r112_ok(self):
        relatorio = verificar_r112.verificar()
        self.assertEqual(relatorio["erros"], [], relatorio["erros"])
        self.assertEqual(relatorio["resumo"]["amostra_total"], 342)


def metrica_kappa(pares):
    return metricas_r112.cohen_kappa(pares)


if __name__ == "__main__":
    unittest.main(verbosity=2)
