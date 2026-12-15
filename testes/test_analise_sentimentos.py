# -*- coding: utf-8 -*-
"""
Testes da Etapa 3 - analise de sentimentos (baseline lexical PT-BR).

Execucao:
    python -X utf8 testes/test_analise_sentimentos.py
    python -X utf8 -m unittest discover -s testes -v

Os testes de unidade usam frases sinteticas. Os testes de integracao leem a
base real da Etapa 2 e conferem a preservacao dos 1.071 registros e de todos
os campos anteriores.
"""
from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "processamento"))

import analise_sentimentos as sentimentos  # noqa: E402

BASE_TRATADA = RAIZ / "dados" / "dados_tratados" / "base_avaliacoes.json"
BASE_SENTIMENTOS = RAIZ / "dados" / "dados_tratados" / "base_sentimentos.json"
RELATORIO = RAIZ / "dados" / "dados_tratados" / "relatorio_sentimentos.json"


def analisar(texto: str, idioma: str | None = None) -> dict:
    return sentimentos.analisar_texto(texto, idioma)


class TestPositivos(unittest.TestCase):
    def test_elogio_direto(self):
        resultado = analisar("Produto excelente, recomendo!")
        self.assertEqual(resultado["classificacao"], "positivo")
        self.assertGreater(resultado["score"], 0)
        self.assertTrue(resultado["analisavel"])
        self.assertIsNone(resultado["motivo_nao_analisado"])
        self.assertGreater(resultado["confianca"], 0)

    def test_elogio_com_emocao(self):
        resultado = analisar("Amei o celular, a câmera é maravilhosa.")
        self.assertEqual(resultado["classificacao"], "positivo")

    def test_entrega_e_funcionamento(self):
        resultado = analisar("Chegou antes do prazo e funciona perfeitamente.")
        self.assertEqual(resultado["classificacao"], "positivo")
        termos = [e["termo"].lower() for e in resultado["evidencias"]]
        self.assertIn("chegou antes", termos)
        self.assertGreaterEqual(resultado["qtd_evidencias"], 2)

    def test_texto_curto_positivo(self):
        self.assertEqual(analisar("Top")["classificacao"], "positivo")
        self.assertEqual(analisar("Excelente")["classificacao"], "positivo")


class TestNegativos(unittest.TestCase):
    def test_defeito(self):
        resultado = analisar("Produto ruim, veio com defeito.")
        self.assertEqual(resultado["classificacao"], "negativo")
        self.assertLess(resultado["score"], 0)
        self.assertTrue(resultado["analisavel"])

    def test_nao_funciona(self):
        self.assertEqual(analisar("Não funciona.")["classificacao"], "negativo")

    def test_arrependimento(self):
        self.assertEqual(
            analisar("Muito ruim, me arrependi da compra.")["classificacao"],
            "negativo",
        )

    def test_texto_curto_negativo(self):
        self.assertEqual(analisar("Péssimo")["classificacao"], "negativo")


class TestNeutros(unittest.TestCase):
    def test_marcadores_neutros(self):
        for texto in ("Ok", "Razoável", "Produto normal."):
            with self.subTest(texto=texto):
                resultado = analisar(texto)
                self.assertEqual(resultado["classificacao"], "neutro")
                self.assertTrue(resultado["analisavel"])
                self.assertEqual(resultado["score"], 0.0)
                self.assertLessEqual(resultado["confianca"], 0.55)


class TestNegacao(unittest.TestCase):
    def test_negacao_simples(self):
        resultado = analisar("Não gostei.")
        self.assertEqual(resultado["classificacao"], "negativo")
        self.assertLess(resultado["score"], 0)

    def test_janela_de_negacao(self):
        resultado = analisar("Não é bom.")
        self.assertEqual(resultado["classificacao"], "negativo")
        self.assertTrue(resultado["negacoes"])
        self.assertIn("Não", resultado["negacoes"])

    def test_negacao_de_termo_negativo(self):
        # "não é ruim" e uma litotes: o termo negativo e invertido.
        self.assertEqual(analisar("Não é ruim.")["classificacao"], "positivo")
        self.assertEqual(
            analisar("Nunca decepcionou.")["classificacao"], "positivo"
        )

    def test_negacao_nao_atravessa_virgula(self):
        resultado = analisar(
            "O aparelho não tem ANC, propaganda enganosa!"
        )
        self.assertEqual(resultado["classificacao"], "negativo")

    def test_negacao_nao_atravessa_conjuncao(self):
        resultado = analisar("Chegou sem avaria e o produto é excelente.")
        self.assertEqual(resultado["classificacao"], "positivo")


class TestIntensificadores(unittest.TestCase):
    def test_intensifica_positivo(self):
        simples = analisar("Bom.")
        intenso = analisar("Muito bom.")
        self.assertGreater(intenso["score"], simples["score"])
        self.assertTrue(intenso["intensificadores"])

    def test_intensifica_negativo(self):
        simples = analisar("Ruim.")
        intenso = analisar("Extremamente ruim.")
        self.assertLess(intenso["score"], simples["score"])

    def test_atenuador_reduz(self):
        simples = analisar("Bom.")
        atenuado = analisar("Meio bom.")
        self.assertLess(abs(atenuado["score"]), abs(simples["score"]))


class TestMistos(unittest.TestCase):
    def test_misto_com_adversativa_final_negativa(self):
        resultado = analisar(
            "A câmera é excelente, mas a bateria é horrível."
        )
        self.assertTrue(resultado["misto"])
        self.assertEqual(resultado["classificacao"], "negativo")

    def test_misto_equilibrado_e_ambiguo(self):
        resultado = analisar("O produto é bom e ruim.")
        self.assertEqual(resultado["classificacao"], "neutro")
        self.assertTrue(resultado["misto"])
        self.assertTrue(resultado["ambiguo"])


class TestVaziosESimbolos(unittest.TestCase):
    def test_texto_vazio(self):
        for texto in ("", "   ", "\n\n"):
            with self.subTest(texto=repr(texto)):
                resultado = analisar(texto)
                self.assertEqual(resultado["classificacao"], "indeterminado")
                self.assertEqual(resultado["motivo_nao_analisado"], "texto_vazio")
                self.assertFalse(resultado["analisavel"])
                self.assertTrue(resultado["justificativa"])

    def test_apenas_simbolos(self):
        resultado = analisar("--- !!! ???")
        self.assertEqual(resultado["classificacao"], "indeterminado")
        self.assertEqual(resultado["motivo_nao_analisado"], "apenas_simbolos")

    def test_apenas_emojis(self):
        resultado = analisar("😍📱")
        self.assertEqual(resultado["classificacao"], "indeterminado")
        self.assertEqual(resultado["motivo_nao_analisado"], "somente_emojis")

    def test_idioma_nao_suportado(self):
        resultado = analisar("Excelente producto, muy bueno.", idioma="es")
        self.assertEqual(resultado["classificacao"], "indeterminado")
        self.assertEqual(
            resultado["motivo_nao_analisado"], "idioma_nao_suportado"
        )


class TestEmojis(unittest.TestCase):
    def test_emoji_positivo_soma(self):
        resultado = analisar("Produto bom 😍")
        self.assertEqual(resultado["classificacao"], "positivo")
        considerados = [e for e in resultado["emojis"] if e["considerado"]]
        self.assertEqual(len(considerados), 1)
        self.assertEqual(considerados[0]["emoji"], "😍")

    def test_emoji_ambiguo_nao_decide(self):
        resultado = analisar("Produto 😭")
        self.assertEqual(resultado["classificacao"], "indeterminado")
        self.assertTrue(resultado["emojis"])
        self.assertFalse(any(e["considerado"] for e in resultado["emojis"]))

    def test_emoji_nao_anula_texto(self):
        self.assertEqual(analisar("Amei😭")["classificacao"], "positivo")


class TestCasosAmbiguos(unittest.TestCase):
    def test_atenuador_reduz_evidencia(self):
        resultado = analisar("Talvez seja bom.")
        referencia = analisar("É bom.")
        self.assertLess(resultado["score"], referencia["score"])
        self.assertLess(resultado["confianca"], referencia["confianca"])

    def test_sem_termo_de_sentimento(self):
        resultado = analisar("O aparelho tem tela de 6 polegadas.")
        self.assertEqual(resultado["classificacao"], "indeterminado")
        self.assertEqual(
            resultado["motivo_nao_analisado"], "sem_evidencia_suficiente"
        )
        self.assertFalse(resultado["analisavel"])

    def test_concatenacao_sem_espaco(self):
        resultado = analisar("Muito bomSom de qualidade")
        self.assertEqual(resultado["classificacao"], "positivo")


class TestReferenciaEstrelas(unittest.TestCase):
    def test_tendencia(self):
        self.assertEqual(sentimentos.tendencia_estrelas(1), "negativo")
        self.assertEqual(sentimentos.tendencia_estrelas(2), "negativo")
        self.assertEqual(sentimentos.tendencia_estrelas(3), "neutro")
        self.assertEqual(sentimentos.tendencia_estrelas(4), "positivo")
        self.assertEqual(sentimentos.tendencia_estrelas(5), "positivo")
        self.assertIsNone(sentimentos.tendencia_estrelas(None))


class TestPreservacaoCampos(unittest.TestCase):
    def test_registro_sintetico_preservado(self):
        registro = {
            "id_registro": "teste-1",
            "produto_ref": "iphone17-256",
            "plataforma": "amazon",
            "nota": 5.0,
            "comentario_original": "Produto excelente!",
            "comentario_limpo": "Produto excelente!",
            "validade_comentario": "texto_valido",
            "idioma": "pt",
            "origem": {"arquivo": "teste.json", "indice": 1},
            "campos_originais": {"texto": "Produto excelente!"},
        }
        antes = copy.deepcopy(registro)
        saida = sentimentos.analisar_registros([registro])[0]
        self.assertEqual(registro, antes)  # entrada nao e mutada
        for chave, valor in antes.items():
            self.assertEqual(saida[chave], valor)
        self.assertIn("analise_sentimento", saida)
        self.assertEqual(
            saida["analise_sentimento"]["classificacao"], "positivo"
        )
        self.assertEqual(
            saida["analise_sentimento"]["referencia_estrelas"]["tendencia"],
            "positivo",
        )

    def test_saida_nao_sobrescreve_base_da_etapa_2(self):
        with self.assertRaises(SystemExit):
            sentimentos.main(["--saida", str(BASE_TRATADA)])


class TestIntegracaoBaseReal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entrada = json.loads(
            BASE_TRATADA.read_text(encoding="utf-8")
        )["registros"]
        cls.hash_antes = sentimentos.sha256_arquivo(BASE_TRATADA)
        cls.saida = sentimentos.analisar_registros(cls.entrada)
        cls.relatorio = sentimentos.montar_relatorio(cls.saida)
        cls.validacao = sentimentos.validar(
            cls.entrada, cls.saida, cls.hash_antes,
            sentimentos.sha256_arquivo(BASE_TRATADA), cls.relatorio,
        )

    def test_total_de_registros(self):
        self.assertEqual(len(self.entrada), 1071)
        self.assertEqual(len(self.saida), 1071)

    def test_nenhum_registro_excluido(self):
        self.assertEqual(
            [r["id_registro"] for r in self.entrada],
            [r["id_registro"] for r in self.saida],
        )
        self.assertEqual(len({r["id_registro"] for r in self.saida}), 1071)

    def test_campos_da_etapa_2_preservados(self):
        for origem, tratado in zip(self.entrada, self.saida):
            for chave, valor in origem.items():
                self.assertEqual(tratado[chave], valor, chave)

    def test_analise_em_todos_os_registros(self):
        for registro in self.saida:
            analise = registro["analise_sentimento"]
            self.assertIn(analise["classificacao"], sentimentos.CLASSES)
            self.assertGreaterEqual(analise["score"], -1.0)
            self.assertLessEqual(analise["score"], 1.0)
            self.assertGreaterEqual(analise["confianca"], 0.0)
            self.assertLessEqual(analise["confianca"], 1.0)

    def test_distribuicao_soma_total(self):
        self.assertEqual(self.relatorio["total_registros"], 1071)
        self.assertEqual(
            sum(self.relatorio["distribuicao"].values()), 1071
        )
        self.assertEqual(
            sum(v["total"] for v in self.relatorio["por_produto"].values()),
            1071,
        )
        self.assertEqual(
            sum(v["total"] for v in self.relatorio["por_plataforma"].values()),
            1071,
        )

    def test_vazios_ficam_indeterminados(self):
        vazios = [
            r for r in self.saida
            if not (r["comentario_limpo"] or "").strip()
        ]
        self.assertEqual(len(vazios), 78)
        for registro in vazios:
            self.assertEqual(
                registro["analise_sentimento"]["classificacao"],
                "indeterminado",
            )
            self.assertEqual(
                registro["analise_sentimento"]["motivo_nao_analisado"],
                "texto_vazio",
            )

    def test_metricas_de_referencia_fraca(self):
        metricas = self.relatorio["comparacao_estrelas"]
        self.assertTrue(metricas["disponivel"])
        self.assertGreater(metricas["n_pares"], 0)
        self.assertIn("matriz_confusao", metricas)
        self.assertEqual(len(metricas["por_classe"]), 3)
        self.assertIn("referencia fraca", metricas["observacao"])
        for chave in ("macro_f1", "balanced_accuracy", "cohen_kappa"):
            self.assertIn(chave, metricas)

    def test_validacao_critica(self):
        self.assertTrue(
            self.validacao["todos_ok"],
            [c for c in self.validacao["checks"] if not c["ok"]],
        )

    def test_originais_e_backup_intactos(self):
        ok, detalhe = sentimentos._verificar_originais()
        self.assertTrue(ok, detalhe)

    def test_arquivos_gerados(self):
        if not BASE_SENTIMENTOS.exists() or not RELATORIO.exists():
            self.skipTest("saidas da Etapa 3 ainda nao foram geradas")
        base = json.loads(BASE_SENTIMENTOS.read_text(encoding="utf-8"))
        self.assertEqual(base["total_registros"], 1071)
        self.assertEqual(len(base["registros"]), 1071)
        self.assertEqual(
            [r["id_registro"] for r in base["registros"]],
            [r["id_registro"] for r in self.entrada],
        )
        relatorio = json.loads(RELATORIO.read_text(encoding="utf-8"))
        self.assertEqual(relatorio["etapa"], "3_sentimentos")
        self.assertTrue(relatorio["validacao"]["todos_ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
