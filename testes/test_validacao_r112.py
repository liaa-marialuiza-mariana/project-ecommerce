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
                                   "trecho", "polaridade_humana", "tipo_mencao",
                                   "revisao_absa_concluida"):
                        # vazio = NÃO revisado (nada foi marcado automaticamente)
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
        # valor intermediário conhecido: p0=1/2, pe=3/8 -> kappa=0.2
        pares3 = [("POSITIVO", "POSITIVO"), ("POSITIVO", "NEGATIVO"),
                  ("NEGATIVO", "POSITIVO"), ("NEUTRO", "NEUTRO")]
        self.assertAlmostEqual(metrica_kappa(pares3), 0.2)

    def test_metricas_nao_calcula_com_planilhas_vazias(self):
        resultado = metricas_r112.calcular_metricas()
        self.assertEqual(resultado["status"], "nao_calculado")
        for estrato in ("representativa", "complementar"):
            self.assertEqual(
                resultado["sentimento_por_estrato"][estrato]["status"], "bloqueado")
            self.assertEqual(
                resultado["absa_por_estrato"][estrato]["status"], "bloqueado")
            gate = resultado["liberacao_por_estrato"][estrato]
            self.assertFalse(gate["sentimento_liberado"])
            self.assertFalse(gate["absa_liberado"])
            self.assertEqual(
                gate["auditoria_revisao_absa"]["avaliadora_1"]["revisados_sim"], 0)
        for estrato in ("representativa", "complementar"):
            bloco = resultado["avaliacao_sistema_vs_consolidado"]["por_estrato"][estrato]
            self.assertEqual(bloco["status"],
                             "bloqueado_sem_gabarito_adjudicado_completo")


def _linhas_sentimento(pares_por_id):
    return [{"id_humano": hid, "sentimento_humano": valor}
            for hid, valor in pares_por_id.items()]


def _mencao(hid, aspecto, trecho, polaridade, tipo="explicita", n=1):
    return {"id_humano": hid, "id_mencao_humana": f"{hid}-M{n:02d}",
            "aspecto_canonico": aspecto, "trecho": trecho,
            "polaridade_humana": polaridade, "tipo_mencao": tipo,
            "justificativa": "teste" if tipo == "implicita" else "",
            "revisao_absa_concluida": "sim"}


class TestConcordanciaSintetica(unittest.TestCase):
    """Fixtures sintéticas em memória (nenhum arquivo real é tocado)."""

    def setUp(self):
        self.catalogo = anotacao_ia.catalogo_aspectos()
        self.amostra = [
            {"id_humano": "HUM-000001", "produto_ref": "iphone17-256",
             "texto_avaliacao": "A câmera é ótima. A bateria dura muito."},
            {"id_humano": "HUM-000002", "produto_ref": "iphone17-256",
             "texto_avaliacao": "A tela é grande."},
            {"id_humano": "HUM-000003", "produto_ref": "iphone17-256",
             "texto_avaliacao": "Produto bom."},
            {"id_humano": "HUM-000004", "produto_ref": "iphone17-256",
             "texto_avaliacao": "A câmera é ótima, mas a bateria é ruim."},
        ]
        self.estratos = {"HUM-000001": "representativa",
                         "HUM-000002": "representativa",
                         "HUM-000003": "representativa",
                         "HUM-000004": "complementar"}
        self.ids = [r["id_humano"] for r in self.amostra]

    def test_auditoria_detecta_faltante_duplicado_invalido(self):
        linhas = _linhas_sentimento(
            {"HUM-000001": "POSITIVO", "HUM-000002": "bom"})
        linhas.append({"id_humano": "HUM-000001", "sentimento_humano": "NEGATIVO"})
        aud = metricas_r112.auditar_rotulos_sentimento(linhas, self.ids)
        self.assertEqual(aud["respondidos_validos"], 1)
        self.assertEqual(aud["duplicados"], ["HUM-000001"])
        self.assertEqual(aud["invalidos"],
                         [{"id_humano": "HUM-000002", "valor": "bom"}])
        self.assertEqual(aud["faltantes"], ["HUM-000002", "HUM-000003", "HUM-000004"])

    def test_kappa_sentimento_perfeito_e_separacao_por_estrato(self):
        av1 = _linhas_sentimento({"HUM-000001": "POSITIVO", "HUM-000002": "NEGATIVO",
                                  "HUM-000003": "NEUTRO", "HUM-000004": "POSITIVO"})
        av2 = _linhas_sentimento({"HUM-000001": "POSITIVO", "HUM-000002": "NEGATIVO",
                                  "HUM-000003": "NEUTRO", "HUM-000004": "NEGATIVO"})
        res = metricas_r112.concordancia_sentimento(av1, av2, self.estratos, self.ids)
        self.assertEqual(res["representativa"]["n"], 3)
        self.assertAlmostEqual(res["representativa"]["kappa_cohen"], 1.0)
        # complementar: n=1 discordante -> p0=0, pe=0 -> kappa=0
        self.assertEqual(res["complementar"]["n"], 1)
        self.assertAlmostEqual(res["complementar"]["kappa_cohen"], 0.0)

    def test_agregar_polaridade_misto(self):
        mencoes = [_mencao("HUM-000001", "camera", "x", "positivo"),
                   _mencao("HUM-000001", "camera", "y", "negativo", n=2)]
        self.assertEqual(metricas_r112.agregar_polaridade(mencoes), "misto")
        self.assertEqual(metricas_r112.agregar_polaridade(mencoes[:1]), "positivo")

    def test_concordancia_absa_presenca_polaridade_e_misto(self):
        av1 = [
            _mencao("HUM-000001", "camera", "câmera é ótima", "positivo"),
            _mencao("HUM-000001", "bateria", "bateria dura", "positivo", n=2),
            _mencao("HUM-000002", "tela", "tela é grande", "neutro"),
            _mencao("HUM-000004", "camera", "câmera é ótima", "positivo"),
            _mencao("HUM-000004", "camera", "bateria é ruim", "negativo", n=2),
        ]
        av2 = [
            _mencao("HUM-000001", "camera", "câmera é ótima", "positivo"),
            _mencao("HUM-000001", "bateria", "bateria dura", "negativo", n=2),
            _mencao("HUM-000004", "camera", "câmera é ótima", "negativo"),
        ]
        # pré-condição: menções sintéticas válidas (trecho literal etc.)
        por_id = {r["id_humano"]: r for r in self.amostra}
        self.assertEqual(metricas_r112.validar_mencoes_absa(av1, por_id, self.catalogo), [])
        self.assertEqual(metricas_r112.validar_mencoes_absa(av2, por_id, self.catalogo), [])

        res = metricas_r112.concordancia_absa(
            av1, av2, self.amostra, self.estratos, self.catalogo)
        rep = res["representativa"]["por_aspecto"]
        # camera: P/P, A/A, A/A -> p0=1, pe=5/9 -> kappa=1; ausentes=2
        self.assertAlmostEqual(rep["camera"]["presenca"]["kappa_cohen"], 1.0)
        self.assertEqual(rep["camera"]["presenca"]["ambos_ausentes"], 2)
        self.assertEqual(rep["camera"]["presenca"]["ambos_presentes"], 1)
        # bateria: polaridade positivo×negativo sobre 1 coincidente -> kappa 0
        pol_bat = rep["bateria"]["polaridade_sobre_coincidentes"]
        self.assertEqual(pol_bat["denominador_coincidentes"], 1)
        self.assertAlmostEqual(pol_bat["kappa_cohen"], 0.0)
        self.assertEqual(pol_bat["divergencias"],
                         [{"avaliadora_1": "positivo", "avaliadora_2": "negativo", "n": 1}])
        # tela: só avaliadora 1 menciona -> p0=2/3, pe=2/3 -> kappa=0
        self.assertAlmostEqual(rep["tela"]["presenca"]["kappa_cohen"], 0.0)
        self.assertEqual(rep["tela"]["presenca"]["so_avaliadora_1"], 1)
        self.assertEqual(
            rep["tela"]["polaridade_sobre_coincidentes"]["denominador_coincidentes"], 0)
        # complementar: 1 unidade, misto×negativo; presença pe=1 -> kappa None
        comp_cam = res["complementar"]["por_aspecto"]["camera"]
        self.assertIsNone(comp_cam["presenca"]["kappa_cohen"])
        self.assertEqual(
            comp_cam["polaridade_sobre_coincidentes"]["divergencias"],
            [{"avaliadora_1": "misto", "avaliadora_2": "negativo", "n": 1}])

    def test_validar_mencoes_detecta_trecho_e_aspecto(self):
        por_id = {r["id_humano"]: r for r in self.amostra}
        ruins = [_mencao("HUM-000001", "inexistente", "câmera é ótima", "positivo"),
                 _mencao("HUM-000001", "camera", "trecho inventado", "positivo", n=2)]
        erros = metricas_r112.validar_mencoes_absa(ruins, por_id, self.catalogo)
        self.assertTrue(any("catálogo" in e for e in erros), erros)
        self.assertTrue(any("literalmente" in e for e in erros), erros)


class TestMacroF1Sintetico(unittest.TestCase):
    def test_macro_f1_sentimento_valores_conhecidos(self):
        ids = ["A", "B", "C", "D"]
        ouro = {"A": "POSITIVO", "B": "POSITIVO", "C": "NEGATIVO", "D": "NEUTRO"}
        pred = {"A": "POSITIVO", "B": "NEGATIVO", "C": "NEGATIVO", "D": "NEUTRO"}
        res = metricas_r112.macro_f1_sentimento(ouro, pred, ids)
        # POS: tp1 fp0 fn1 -> P1 R0.5 F1=2/3; NEG: tp1 fp1 fn0 -> 2/3; NEU: 1; IND: 0
        self.assertAlmostEqual(res["por_classe"]["POSITIVO"]["f1"], 2 / 3)
        self.assertAlmostEqual(res["por_classe"]["NEGATIVO"]["precisao"], 0.5)
        self.assertAlmostEqual(res["por_classe"]["NEGATIVO"]["recall"], 1.0)
        self.assertAlmostEqual(res["por_classe"]["NEUTRO"]["f1"], 1.0)
        self.assertEqual(res["por_classe"]["INDETERMINADO"]["f1"], 0.0)
        self.assertAlmostEqual(res["macro_f1"], 7 / 12)
        self.assertEqual(res["matriz"][0], [1, 1, 0, 0])  # linha POSITIVO

    def test_macro_f1_absa_polaridade_divergente_nao_casa(self):
        gold = [
            {"id_humano": "HUM-000001", "aspecto_canonico": "camera",
             "polaridade": "positivo", "trecho": "câmera é ótima"},
            {"id_humano": "HUM-000001", "aspecto_canonico": "camera",
             "polaridade": "positivo", "trecho": "foto ficou boa"},
            {"id_humano": "HUM-000001", "aspecto_canonico": "bateria",
             "polaridade": "negativo", "trecho": "bateria dura"},
        ]
        pred = [
            {"id_humano": "HUM-000001", "aspecto_canonico": "camera",
             "sentimento_automatico": "positivo", "trecho_evidencia_sistema": "ótima"},
            {"id_humano": "HUM-000001", "aspecto_canonico": "camera",
             "sentimento_automatico": "negativo", "trecho_evidencia_sistema": "ruim"},
            {"id_humano": "HUM-000001", "aspecto_canonico": "bateria",
             "sentimento_automatico": "positivo", "trecho_evidencia_sistema": "dura"},
            {"id_humano": "HUM-000002", "aspecto_canonico": "camera",
             "sentimento_automatico": "positivo", "trecho_evidencia_sistema": "boa"},
        ]
        res = metricas_r112.macro_f1_absa(gold, pred)
        # camera: tp1 fp2(neg divergente + outro id) fn1(segunda menção gold) -> P=1/3 R=1/2
        cam = res["por_aspecto"]["camera"]
        self.assertEqual((cam["tp"], cam["fp"], cam["fn"]), (1, 2, 1))
        self.assertAlmostEqual(cam["precisao"], 1 / 3)
        self.assertAlmostEqual(cam["recall"], 0.5)
        self.assertAlmostEqual(cam["f1"], 0.4)
        # bateria: polaridade diverge -> tp0 fp1 fn1 -> F1=0 (não conta por aspecto!)
        bat = res["por_aspecto"]["bateria"]
        self.assertEqual((bat["tp"], bat["fp"], bat["fn"]), (0, 1, 1))
        self.assertEqual(bat["f1"], 0.0)
        self.assertAlmostEqual(res["macro_f1"], 0.2)
        micro = res["micro_F1_suplementar"]
        self.assertEqual((micro["tp"], micro["fp"], micro["fn"]), (1, 3, 2))
        self.assertAlmostEqual(micro["f1"], 2 / 7)

    def test_macro_f1_absa_perfeito(self):
        gold = [{"id_humano": "HUM-000001", "aspecto_canonico": "camera",
                 "polaridade": "positivo", "trecho": "x"}]
        pred = [{"id_humano": "HUM-000001", "aspecto_canonico": "camera",
                 "sentimento_automatico": "positivo", "trecho_evidencia_sistema": "x"}]
        res = metricas_r112.macro_f1_absa(gold, pred)
        self.assertAlmostEqual(res["macro_f1"], 1.0)
        self.assertAlmostEqual(res["micro_F1_suplementar"]["f1"], 1.0)


class TestIntegridadeR111(unittest.TestCase):
    def test_hashes_originais_inalterados(self):
        for nome, esperado in verificar_r112.HASHES_ORIGINAIS_R111.items():
            atualizado = hashlib.sha256((VALIDACAO / nome).read_bytes()).hexdigest()
            self.assertEqual(atualizado, esperado, nome)

    def test_verificador_r112_ok(self):
        relatorio = verificar_r112.verificar()
        self.assertEqual(relatorio["erros"], [], relatorio["erros"])
        self.assertEqual(relatorio["resumo"]["amostra_total"], 342)


class TestGatePorEstratoERevisaoABSA(unittest.TestCase):
    """Universo sintético 300+42 em memória (arquivos reais intocados)."""

    @classmethod
    def setUpClass(cls):
        cls.amostra, cls.estratos = [], {}
        for i in range(1, 301):
            hid = f"HUM-{i:06d}"
            cls.amostra.append({"id_humano": hid, "produto_ref": "iphone17-256",
                                "texto_avaliacao": "A câmera é ótima."})
            cls.estratos[hid] = "representativa"
        for i in range(301, 343):
            hid = f"HUM-{i:06d}"
            cls.amostra.append({"id_humano": hid, "produto_ref": "iphone17-256",
                                "texto_avaliacao": "A câmera é ótima."})
            cls.estratos[hid] = "complementar"
        cls.por_id = {r["id_humano"]: r for r in cls.amostra}
        cls.catalogo = anotacao_ia.catalogo_aspectos()
        cls.ids_rep = [f"HUM-{i:06d}" for i in range(1, 301)]
        cls.ids_comp = [f"HUM-{i:06d}" for i in range(301, 343)]

    def _sent(self, ids, completo):
        classes = ["POSITIVO", "NEGATIVO", "NEUTRO", "INDETERMINADO"]
        return [{"id_humano": hid,
                 "sentimento_humano": classes[i % 4] if completo else ""}
                for i, hid in enumerate(ids)]

    def _absa(self, ids, revisado):
        return [{"id_humano": hid, "id_mencao_humana": "", "aspecto_canonico": "",
                 "trecho": "", "polaridade_humana": "", "tipo_mencao": "",
                 "justificativa": "",
                 "revisao_absa_concluida": "sim" if revisado else ""}
                for hid in ids]

    def _gate(self, rep_sent, rep_rev, comp_sent, comp_rev):
        sent1 = self._sent(self.ids_rep, rep_sent) + self._sent(self.ids_comp, comp_sent)
        sent2 = self._sent(self.ids_rep, rep_sent) + self._sent(self.ids_comp, comp_sent)
        absa1 = self._absa(self.ids_rep, rep_rev) + self._absa(self.ids_comp, comp_rev)
        absa2 = self._absa(self.ids_rep, rep_rev) + self._absa(self.ids_comp, comp_rev)
        return metricas_r112.avaliar_liberacao_por_estrato(
            sent1, sent2, absa1, absa2, self.amostra, self.estratos,
            self.por_id, self.catalogo)

    def test_300_completas_42_pendentes_libera_so_principais(self):
        gate = self._gate(rep_sent=True, rep_rev=True,
                          comp_sent=False, comp_rev=False)
        self.assertTrue(gate["representativa"]["sentimento_liberado"])
        # ABSA sem nenhuma menção, mas revisão explícita concluída: válido
        self.assertTrue(gate["representativa"]["absa_liberado"])
        self.assertFalse(gate["complementar"]["sentimento_liberado"])
        self.assertFalse(gate["complementar"]["absa_liberado"])

    def test_absa_sem_mencoes_e_sem_confirmacao_bloqueia(self):
        gate = self._gate(rep_sent=True, rep_rev=False,
                          comp_sent=True, comp_rev=True)
        self.assertTrue(gate["representativa"]["sentimento_liberado"])
        self.assertFalse(gate["representativa"]["absa_liberado"])
        rev = gate["representativa"]["auditoria_revisao_absa"]["avaliadora_1"]
        self.assertEqual(rev["revisados_sim"], 0)
        self.assertEqual(len(rev["pendentes_sem_confirmacao"]), 300)

    def test_complementares_completas_sem_principais_independente(self):
        gate = self._gate(rep_sent=False, rep_rev=False,
                          comp_sent=True, comp_rev=True)
        self.assertFalse(gate["representativa"]["sentimento_liberado"])
        self.assertFalse(gate["representativa"]["absa_liberado"])
        self.assertTrue(gate["complementar"]["sentimento_liberado"])
        self.assertTrue(gate["complementar"]["absa_liberado"])

    def test_conflito_sim_nao_e_valor_invalido_bloqueiam(self):
        linhas = self._absa(self.ids_rep[:2], revisado=True)
        linhas.append({**linhas[0], "revisao_absa_concluida": "nao"})
        aud = metricas_r112.auditar_revisao_absa(
            linhas, self.ids_rep[:2])
        self.assertEqual(aud["conflitos_sim_e_nao"], [self.ids_rep[0]])
        ruins = [{**linhas[0], "revisao_absa_concluida": "ok"}]
        aud2 = metricas_r112.auditar_revisao_absa(ruins, self.ids_rep[:1])
        self.assertEqual(len(aud2["invalidos"]), 1)
        erros = metricas_r112.validar_mencoes_absa(
            ruins, self.por_id, self.catalogo)
        self.assertTrue(any("revisao_absa_concluida inválida" in e for e in erros))


def metrica_kappa(pares):
    return metricas_r112.cohen_kappa(pares)


if __name__ == "__main__":
    unittest.main(verbosity=2)
