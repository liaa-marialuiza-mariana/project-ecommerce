# -*- coding: utf-8 -*-
"""
Testes da Etapa 4 - ABSA (analise de sentimentos por aspecto).

Execucao:
    python -X utf8 testes/test_extracao_aspectos.py
    python -X utf8 -m unittest discover -s testes -v

Testes de unidade usam frases sinteticas; os de integracao leem a base real da
Etapa 3 e conferem preservacao, cobertura e consistencia das saidas.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "processamento"))

import extracao_aspectos as aspectos  # noqa: E402

BASE_SENTIMENTOS = RAIZ / "dados" / "dados_tratados" / "base_sentimentos.json"
BASE_ABSA = RAIZ / "dados" / "dados_tratados" / "base_absa.json"
RELATORIO = RAIZ / "dados" / "dados_tratados" / "relatorio_absa.json"
REGISTROS_ESPERADOS = 1071


def registro(texto: str, produto: str = "iphone17-256") -> dict:
    return {
        "id_registro": "TESTE-1",
        "produto_ref": produto,
        "comentario_limpo": texto,
        "comentario_minusculo": texto.casefold(),
        "apto_para_analise": bool(texto.strip()),
        "nota": 5.0,
        "analise_sentimento": aspectos.s3.analisar_texto(texto),
    }


def analisar(texto: str, produto: str = "iphone17-256") -> list[dict]:
    return aspectos.analisar_aspectos(registro(texto, produto))


def por_canonico(resultados: list[dict]) -> dict[str, dict]:
    return {item["aspecto_canonico"]: item for item in resultados}


class TestExtracaoBasica(unittest.TestCase):
    def test_exemplo_do_enunciado(self):
        resultados = por_canonico(analisar(
            "A bateria é ótima, mas o som é baixo."
        ))
        self.assertEqual(resultados["bateria"]["sentimento"], "positivo")
        self.assertEqual(resultados["audio"]["sentimento"], "negativo")

    def test_multiplos_aspectos_com_sentimentos_distintos(self):
        resultados = por_canonico(analisar(
            "A câmera é excelente, mas a bateria é ruim."
        ))
        self.assertEqual(resultados["camera"]["sentimento"], "positivo")
        self.assertEqual(resultados["bateria"]["sentimento"], "negativo")

    def test_sinonimos_de_bateria(self):
        resultados = por_canonico(analisar("A autonomia é ótima."))
        self.assertIn("bateria", resultados)
        self.assertEqual(resultados["bateria"]["sentimento"], "positivo")

    def test_sinonimos_de_tela(self):
        resultados = por_canonico(analisar("O display é excelente."))
        self.assertEqual(resultados["tela"]["sentimento"], "positivo")

    def test_sinonimos_de_som(self):
        resultados = por_canonico(analisar(
            "Os graves são ótimos.", "jbl-tune-730bt"
        ))
        self.assertEqual(resultados["qualidade_som"]["sentimento"], "positivo")

    def test_sinonimos_de_conforto(self):
        resultados = por_canonico(analisar(
            "O encaixe é ótimo.", "jbl-tune-730bt"
        ))
        self.assertEqual(resultados["conforto"]["sentimento"], "positivo")

    def test_nao_cria_aspecto_de_outro_produto(self):
        self.assertEqual(analisar("O touchpad é ótimo."), [])
        resultados = analisar("O touchpad é ótimo.", "acer-aspire-go-15")
        self.assertEqual(resultados[0]["aspecto_canonico"], "touchpad")

    def test_deduplica_mesmo_aspecto(self):
        resultados = analisar(
            "A bateria é boa. A bateria dura bastante."
        )
        bateria = por_canonico(resultados)["bateria"]
        self.assertEqual(len([r for r in resultados
                              if r["aspecto_canonico"] == "bateria"]), 1)
        self.assertGreaterEqual(bateria["ocorrencias"], 2)

    def test_trecho_contem_mencao(self):
        item = analisar("A tela é muito boa.")[0]
        self.assertIn("tela", item["trecho_evidencia"].casefold())


class TestPolaridade(unittest.TestCase):
    def test_negacao_simples(self):
        item = analisar("A tela não é boa.")[0]
        self.assertEqual(item["sentimento"], "negativo")
        self.assertLess(item["score"], 0)

    def test_negacao_em_termo_positivo(self):
        item = analisar("A bateria não dura muito.")[0]
        self.assertEqual(item["sentimento"], "negativo")

    def test_intensificador_aumenta_score(self):
        simples = analisar("A bateria é boa.")[0]
        intenso = analisar("A bateria é muito boa.")[0]
        self.assertGreater(intenso["score"], simples["score"])

    def test_atenuador_reduz_score(self):
        atenuado = analisar("A tela é meio ruim.")[0]
        intenso = analisar("A tela é muito ruim.")[0]
        self.assertLess(abs(atenuado["score"]), abs(intenso["score"]))

    def test_sentimento_misto_no_mesmo_aspecto(self):
        item = analisar("A câmera é excelente, mas é horrível à noite.")[0]
        self.assertTrue(item["misto"])
        self.assertEqual(item["qtd_evidencias"], 2)

    def test_sinal_do_lexico_negativo(self):
        item = analisar("O som é horrível.", "jbl-tune-730bt")[0]
        self.assertEqual(item["sentimento"], "negativo")
        self.assertLess(item["score"], 0)

    def test_ausencia_de_recurso(self):
        item = analisar(
            "O fone não tem cancelamento de ruído.", "jbl-tune-730bt"
        )[0]
        self.assertEqual(item["aspecto_canonico"], "isolamento")
        self.assertEqual(item["sentimento"], "negativo")

    def test_ausencia_de_defeito_e_positiva(self):
        resultados = por_canonico(analisar(
            "Sem problemas na conexão e a bateria é ótima."
        ))
        self.assertEqual(resultados["conectividade"]["sentimento"], "positivo")

    def test_emoji_como_evidencia(self):
        item = analisar("A câmera 😍")[0]
        self.assertEqual(item["sentimento"], "positivo")

    def test_emoji_ambiguo_nao_gera_aspecto(self):
        self.assertEqual(analisar("😍😍😍"), [])

    def test_acentos_e_maiusculas(self):
        item = analisar("A CÂMERA É ÓTIMA.")[0]
        self.assertEqual(item["aspecto_canonico"], "camera")
        self.assertEqual(item["sentimento"], "positivo")


class TestAtribuicao(unittest.TestCase):
    def test_nao_copia_sentimento_geral_para_aspecto(self):
        resultados = por_canonico(analisar(
            "O som é ótimo, mas a entrega atrasou.", "jbl-tune-730bt"
        ))
        self.assertEqual(resultados["qualidade_som"]["sentimento"], "positivo")
        self.assertNotIn("qualidade_som", {
            k for k, v in resultados.items() if v["sentimento"] == "negativo"
        })

    def test_entrega_nao_vira_aspecto(self):
        self.assertEqual(analisar("Entrega rápida e produto bem embalado."), [])

    def test_entrega_nao_contamina_aspecto(self):
        resultados = por_canonico(analisar(
            "Chegou antes do prazo, entrega rápida. A câmera é ótima."
        ))
        self.assertEqual(list(resultados), ["camera"])
        self.assertNotIn("rápida", resultados["camera"]["trecho_evidencia"])

    def test_vendedor_nao_vira_aspecto(self):
        resultados = por_canonico(analisar(
            "O vendedor foi atencioso, mas a bateria é ruim."
        ))
        self.assertEqual(list(resultados), ["bateria"])

    def test_produto_generico_nao_cria_aspecto(self):
        self.assertEqual(analisar("Produto excelente, recomendo."), [])

    def test_mencao_sem_opiniao_fica_neutra(self):
        resultados = por_canonico(analisar(
            "A tela tem 6,1 polegadas e a bateria é ótima."
        ))
        self.assertEqual(resultados["tela"]["sentimento"], "neutro")
        self.assertEqual(resultados["tela"]["qtd_evidencias"], 0)
        self.assertEqual(resultados["tela"]["confianca"], 0.30)

    def test_anafora_gera_mencao_implicita(self):
        item = analisar("Bateria boa. Ela é maravilhosa.")[0]
        self.assertEqual(item["aspecto_canonico"], "bateria")
        self.assertEqual(item["ocorrencias_implicitas"], 1)
        self.assertEqual(item["tipo_mencao"], "implicita")

    def test_anafora_fraca_nao_atribui(self):
        item = analisar("Bateria ótima. Também é muito rápida.")[0]
        self.assertEqual(item["qtd_evidencias"], 1)
        self.assertNotIn("rápida", item["trecho_evidencia"].casefold())

    def test_comentario_indeterminado_nao_recebe_sentimento(self):
        item = analisar("Celular com câmera.")[0]
        self.assertEqual(item["sentimento"], "indeterminado")
        self.assertEqual(item["confianca"], 0.0)

    def test_comentario_vazio_sem_aspectos(self):
        self.assertEqual(analisar(""), [])

    def test_comentario_inapto_sem_aspectos(self):
        reg = registro("A tela é boa.")
        reg["apto_para_analise"] = False
        self.assertEqual(aspectos.analisar_aspectos(reg), [])


class TestFormato(unittest.TestCase):
    def test_campos_obrigatorios(self):
        item = analisar("A tela é boa.")[0]
        for campo in ("aspecto", "aspecto_canonico", "trecho_evidencia",
                      "sentimento", "score", "confianca", "tipo_mencao",
                      "metodo", "justificativa"):
            self.assertIn(campo, item)

    def test_metodo_declarado(self):
        item = analisar("A tela é boa.")[0]
        self.assertEqual(item["metodo"], aspectos.METODO)

    def test_score_e_confianca_nas_faixas(self):
        for texto in ("A tela é boa.", "A tela é ruim.", "A tela é ok."):
            item = analisar(texto)[0]
            self.assertGreaterEqual(item["score"], -1.0)
            self.assertLessEqual(item["score"], 1.0)
            self.assertGreaterEqual(item["confianca"], 0.0)
            self.assertLessEqual(item["confianca"], 1.0)

    def test_trecho_e_substring_do_comentario(self):
        texto = "A câmera é ótima e a bateriaBoa."
        item = por_canonico(analisar(texto))["bateria"]
        self.assertIn(item["trecho_evidencia"], texto)

    def test_tipo_mencao_valido(self):
        for item in analisar("A tela é boa. Ela tem bom brilho."):
            self.assertIn(item["tipo_mencao"], {"explicita", "implicita"})


class TestIntegracaoBaseReal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with BASE_SENTIMENTOS.open("r", encoding="utf-8") as arquivo:
            cls.entrada = json.load(arquivo)["registros"]
        with BASE_ABSA.open("r", encoding="utf-8") as arquivo:
            cls.base = json.load(arquivo)
        with RELATORIO.open("r", encoding="utf-8") as arquivo:
            cls.relatorio = json.load(arquivo)
        cls.saida = cls.base["registros"]

    def test_total_preservado(self):
        self.assertEqual(len(self.entrada), REGISTROS_ESPERADOS)
        self.assertEqual(len(self.saida), REGISTROS_ESPERADOS)

    def test_ids_e_ordem_preservados(self):
        self.assertEqual(
            [r["id_registro"] for r in self.entrada],
            [r["id_registro"] for r in self.saida],
        )

    def test_campos_anteriores_preservados(self):
        for antes, depois in zip(self.entrada, self.saida):
            for chave, valor in antes.items():
                self.assertEqual(depois[chave], valor, chave)
            self.assertEqual(set(depois) - set(antes), {"analise_aspectos"})

    def test_todos_tem_lista_de_aspectos(self):
        for registro_saida in self.saida:
            self.assertIsInstance(registro_saida["analise_aspectos"], list)

    def test_aspectos_canonicos_pertencem_ao_produto(self):
        for registro_saida in self.saida:
            validos = {
                canon for canon, _, _ in aspectos.ASPECTOS_POR_PRODUTO[
                    registro_saida["produto_ref"]
                ]
            }
            for item in registro_saida["analise_aspectos"]:
                self.assertIn(item["aspecto_canonico"], validos)

    def test_sem_duplicatas_por_registro(self):
        for registro_saida in self.saida:
            canonicos = [i["aspecto_canonico"]
                         for i in registro_saida["analise_aspectos"]]
            self.assertEqual(len(canonicos), len(set(canonicos)))

    def test_trechos_sao_substrings(self):
        for registro_saida in self.saida:
            texto = registro_saida["comentario_limpo"] or ""
            for item in registro_saida["analise_aspectos"]:
                trecho = item["trecho_evidencia"]
                base = trecho[:-3].rstrip() if trecho.endswith("...") else trecho
                self.assertIn(base, texto)

    def test_indeterminados_sem_sentimento_de_aspecto(self):
        for registro_saida in self.saida:
            if registro_saida["analise_sentimento"]["classificacao"] != "indeterminado":
                continue
            for item in registro_saida["analise_aspectos"]:
                self.assertEqual(item["sentimento"], "indeterminado")

    def test_vazios_sem_aspectos(self):
        for registro_saida in self.saida:
            if not (registro_saida["comentario_limpo"] or "").strip():
                self.assertEqual(registro_saida["analise_aspectos"], [])

    def test_relatorio_cobertura_coerente(self):
        cobertura = self.relatorio["cobertura"]
        self.assertEqual(cobertura["registros"], len(self.saida))
        self.assertEqual(
            cobertura["registros_com_algum_aspecto"],
            sum(1 for r in self.saida if r["analise_aspectos"]),
        )
        self.assertEqual(
            cobertura["total_mencoes"],
            sum(len(r["analise_aspectos"]) for r in self.saida),
        )

    def test_relatorio_distribuicao_soma_mencoes(self):
        total = sum(self.relatorio["distribuicao"].values())
        self.assertEqual(total, self.relatorio["cobertura"]["total_mencoes"])

    def test_relatorio_tipos_de_mencao_somam_entradas(self):
        tipos = self.relatorio["entradas_por_tipo_mencao"]
        self.assertEqual(
            sum(tipos.values()), self.relatorio["cobertura"]["total_mencoes"]
        )

    def test_relatorio_aprovado(self):
        self.assertTrue(self.relatorio["validacao"]["aprovado"])
        self.assertEqual(self.relatorio["validacao"]["falhas_criticas"], 0)

    def test_hash_da_entrada_confere(self):
        self.assertEqual(
            self.relatorio["validacao"]["hash_entrada"],
            self.relatorio["hash_base_origem"],
        )
        self.assertEqual(
            self.relatorio["hash_base_origem"],
            aspectos.sha256_arquivo(BASE_SENTIMENTOS),
        )

    def test_verificacao_interna(self):
        self.assertEqual(aspectos.verificar(), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
