# -*- coding: utf-8 -*-
"""Testes da Etapa 5 - sistema de recomendacao inteligente.

Cobre os 16 itens obrigatorios: polaridades, encolhimento (k=5), mencoes sem
opinio/neutras com evidencia, aspectos sem dados, validacao de pesos, perfil
vazio, cobertura insuficiente, comparacao por categoria, reutilizacao do
cosseno legado, determinismo, rastreabilidade, integridade de ids, poucos
dados, ausencia de avaliacoes e consistencia do ranking.

Nenhum teste obriga um produto especifico a vencer na base real: os cenarios
de ranking usam registros sinteticos com desfecho controlado; na base real
valem apenas invariantes estruturais.

Uso:
    python -X utf8 testes/test_recomendacao.py
    python -X utf8 -m unittest discover -s testes -v
"""
from __future__ import annotations

import copy
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "recomendador"))

import recomendacao as rec  # noqa: E402

BASE_ABSA = RAIZ / "dados" / "dados_tratados" / "base_absa.json"


def entrada(aspecto, sentimento, termos=(), trecho="trecho sintetico", qtd=None):
    evidencias = [
        {"termo": t, "categoria": ("positivo" if sentimento == "positivo"
                                   else "negativo" if sentimento == "negativo"
                                   else "neutro"),
         "peso_aplicado": 1.0, "negado": False}
        for t in termos
    ]
    return {
        "aspecto": aspecto, "aspecto_canonico": aspecto,
        "trecho_evidencia": trecho, "sentimento": sentimento, "score": 0.0,
        "confianca": 0.5, "tipo_mencao": "explicita", "metodo": "sintetico",
        "justificativa": "sintetico", "misto": False,
        "qtd_evidencias": len(evidencias) if qtd is None else qtd,
        "ocorrencias": 1, "ocorrencias_explicitas": 1,
        "ocorrencias_implicitas": 0, "evidencias": evidencias,
    }


def registro(id_, produto, entradas):
    return {"id_registro": id_, "produto_ref": produto,
            "comentario_limpo": " ".join(e["trecho_evidencia"] for e in entradas),
            "analise_aspectos": entradas}


CATALOGO_SINTETICO = {
    "tel-a": {"nome_logico": "Tel A", "categoria": "smartphone"},
    "tel-b": {"nome_logico": "Tel B", "categoria": "smartphone"},
    "fone-a": {"nome_logico": "Fone A", "categoria": "fone_de_ouvido"},
}


def registros_produto(produto, aspecto, sentimento, n, prefixo, termos=("bom",)):
    return [registro(f"{prefixo}-{i}", produto,
                     [entrada(aspecto, sentimento, termos,
                              trecho=f"trecho {prefixo} {i} {aspecto}")])
            for i in range(n)]


class TestPolaridades(unittest.TestCase):
    def test_calculo_polaridades(self):  # item 1
        r = rec.calcular_polaridades(8, 2)
        self.assertAlmostEqual(r["polaridade_bruta"], 0.6)
        self.assertAlmostEqual(r["polaridade_ajustada"], 6 / 15)
        r2 = rec.calcular_polaridades(0, 3)
        self.assertAlmostEqual(r2["polaridade_bruta"], -1.0)

    def test_encolhimento_k5(self):  # item 2
        cfg = rec.ConfigRecomendacao(k_encolhimento=5.0)
        r = rec.calcular_polaridades(1, 0, cfg)
        self.assertAlmostEqual(r["polaridade_bruta"], 1.0)
        self.assertAlmostEqual(r["polaridade_ajustada"], 1 / 6, places=6)
        self.assertLess(abs(r["polaridade_ajustada"]), abs(r["polaridade_bruta"]))
        r_muito = rec.calcular_polaridades(100, 0, cfg)
        self.assertGreater(r_muito["polaridade_ajustada"], r["polaridade_ajustada"])

    def test_sem_pos_neg_e_null(self):  # itens 1/5 (base do calculo)
        r = rec.calcular_polaridades(0, 0)
        self.assertIsNone(r["polaridade_bruta"])
        self.assertIsNone(r["polaridade_ajustada"])


class TestClassesDeMencao(unittest.TestCase):
    def test_sem_opiniao_nao_e_negativa_nem_neutra_com_evidencia(self):  # item 3
        regs = [registro("S1", "tel-a",
                         [entrada("camera", "neutro", (), qtd=0)])]
        asp = rec.agregar_aspectos(regs)["tel-a"]["camera"]
        self.assertEqual(asp["n_sem_opiniao"], 1)
        self.assertEqual(asp["n_neg"], 0)
        self.assertEqual(asp["n_neutro_com_evidencia"], 0)
        self.assertIsNone(asp["polaridade_ajustada"])
        self.assertEqual(asp["cobertura_aspecto"], 0.0)

    def test_neutro_com_evidencia_separado(self):  # item 4
        regs = [
            registro("N1", "tel-a", [entrada("camera", "neutro", ("ok",))]),
            registro("N2", "tel-a", [entrada("camera", "positivo", ("otima",))]),
            registro("N3", "tel-a", [entrada("camera", "indeterminado", (), qtd=0)]),
        ]
        asp = rec.agregar_aspectos(regs)["tel-a"]["camera"]
        self.assertEqual(asp["n_neutro_com_evidencia"], 1)
        self.assertEqual(asp["n_pos"], 1)
        self.assertEqual(asp["n_indeterminado"], 1)
        # neutro com evidencia nao entra no denominador da polaridade
        self.assertAlmostEqual(asp["polaridade_bruta"], 1.0)
        self.assertEqual(asp["nivel_evidencia"], "insuficiente")

    def test_niveis_evidencia(self):  # item 14 (suporte)
        cfg = rec.CONFIG_PADRAO
        self.assertEqual(rec.nivel_evidencia(0, cfg), "insuficiente")
        self.assertEqual(rec.nivel_evidencia(2, cfg), "insuficiente")
        self.assertEqual(rec.nivel_evidencia(3, cfg), "baixo")
        self.assertEqual(rec.nivel_evidencia(9, cfg), "baixo")
        self.assertEqual(rec.nivel_evidencia(10, cfg), "medio")
        self.assertEqual(rec.nivel_evidencia(29, cfg), "medio")
        self.assertEqual(rec.nivel_evidencia(30, cfg), "alto")


class TestPerfil(unittest.TestCase):
    def test_validacao_pesos(self):  # item 6
        regs = registros_produto("tel-a", "camera", "positivo", 1, "V")
        with self.assertRaises(ValueError):
            rec.validar_perfil({"camera": -0.5}, registros=regs)
        with self.assertRaises(ValueError):
            rec.validar_perfil({"aspecto_que_nao_existe": 1.0}, registros=regs)
        with self.assertRaises(ValueError):
            rec.validar_perfil("camera=abc", registros=regs)
        with self.assertRaises(ValueError):
            rec.validar_perfil("camera=1,câmera=1", registros=regs)  # duplicado
        normalizado = rec.validar_perfil("camera=2,bateria=1", registros=regs)
        self.assertAlmostEqual(sum(normalizado.values()), 1.0)
        self.assertAlmostEqual(normalizado["camera"], 2 / 3)

    def test_perfil_vazio(self):  # item 7
        regs = registros_produto("tel-a", "camera", "positivo", 1, "V")
        for vazio in ("", "   ", {}, {"camera": 0}, None):
            with self.assertRaises(ValueError, msg=repr(vazio)):
                rec.validar_perfil(vazio, registros=regs)  # type: ignore[arg-type]


class TestRecomendacaoSintetica(unittest.TestCase):
    def test_aspecto_sem_dados_mascarado(self):  # item 5
        regs = (registros_produto("tel-a", "bateria", "positivo", 10, "A")
                + registros_produto("tel-b", "bateria", "positivo", 10, "B"))
        resultado = rec.recomendar(regs, CATALOGO_SINTETICO,
                                   {"camera": 0.6, "bateria": 0.4})
        for grupo in resultado["por_categoria"].values():
            for ficha in grupo["produtos"]:
                self.assertIn("camera", ficha["aspectos_mascarados"])
                self.assertIsNone(
                    ficha["detalhe_prioridades"]["camera"]["polaridade_ajustada"])

    def test_cobertura_insuficiente_fora_do_ranking(self):  # item 8
        regs = (registros_produto("tel-a", "bateria", "negativo", 10, "A", ("ruim",))
                + registros_produto("tel-b", "camera", "positivo", 10, "B")
                + registros_produto("tel-b", "bateria", "positivo", 10, "B2"))
        resultado = rec.recomendar(regs, CATALOGO_SINTETICO,
                                   {"camera": 0.6, "bateria": 0.4})
        grupo = resultado["por_categoria"]["smartphone"]
        # tel-a cobre so 0.4 das prioridades: insuficiente, nao ultimo colocado
        self.assertEqual(grupo["produtos_insuficientes"], ["tel-a"])
        self.assertEqual(grupo["ranking"], ["tel-b"])
        self.assertNotIn("tel-a", grupo["ranking"])

    def test_comparacao_por_categoria(self):  # item 9
        regs = (registros_produto("tel-a", "camera", "positivo", 10, "A")
                + registros_produto("tel-b", "camera", "positivo", 30, "B")
                + registros_produto("fone-a", "camera", "positivo", 30, "F"))
        resultado = rec.recomendar(regs, CATALOGO_SINTETICO, {"camera": 1.0})
        fone = resultado["por_categoria"]["fone_de_ouvido"]
        self.assertTrue(fone["produto_unico"])
        self.assertEqual(fone["ranking"], [])  # sem disputa inventada
        self.assertIsNone(fone["recomendacao"])
        tel = resultado["por_categoria"]["smartphone"]
        self.assertEqual(set(tel["ranking"]), {"tel-a", "tel-b"})
        self.assertNotIn("fone-a", tel["ranking"])

    def test_poucos_dados(self):  # item 14
        regs = registros_produto("tel-a", "camera", "positivo", 1, "P")
        agg = rec.agregar_aspectos(regs)["tel-a"]["camera"]
        self.assertEqual(agg["nivel_evidencia"], "insuficiente")
        self.assertAlmostEqual(agg["polaridade_ajustada"], 1 / 6, places=6)
        resultado = rec.recomendar(regs, CATALOGO_SINTETICO, {"camera": 1.0})
        ficha = resultado["por_categoria"]["smartphone"]["produtos"][0]
        self.assertEqual(ficha["niveis_evidencia_por_aspecto"]["camera"],
                         "insuficiente")

    def test_ausencia_de_avaliacoes(self):  # item 15
        resultado = rec.recomendar([], CATALOGO_SINTETICO, {"camera": 0.6, "bateria": 0.4})
        for grupo in resultado["por_categoria"].values():
            self.assertEqual(grupo["ranking"], [])
            self.assertIsNone(grupo["recomendacao"])
            for ficha in grupo["produtos"]:
                self.assertIsNone(ficha["score_principal"])
                self.assertEqual(ficha["status"], "dados_insuficientes")
                self.assertEqual(ficha["qtd_avaliacoes_consideradas"], 0)

    def test_consistencia_ranking(self):  # item 16
        regs = (registros_produto("tel-a", "camera", "positivo", 30, "A")
                + registros_produto("tel-a", "bateria", "negativo", 30, "A2", ("ruim",))
                + registros_produto("tel-b", "camera", "positivo", 30, "B")
                + registros_produto("tel-b", "bateria", "positivo", 30, "B2"))
        resultado = rec.recomendar(regs, CATALOGO_SINTETICO,
                                   {"camera": 0.5, "bateria": 0.5})
        grupo = resultado["por_categoria"]["smartphone"]
        fichas = {f["produto_ref"]: f for f in grupo["produtos"]}
        scores_ranking = [fichas[r]["score_principal"] for r in grupo["ranking"]]
        self.assertEqual(scores_ranking, sorted(scores_ranking, reverse=True))
        for posicao, ref in enumerate(grupo["ranking"], start=1):
            self.assertEqual(fichas[ref]["rank_na_categoria"], posicao)
        self.assertTrue(all(-1.0 <= s <= 1.0 for s in scores_ranking))
        self.assertEqual(grupo["recomendacao"], grupo["ranking"][0])

    def test_determinismo_sintetico(self):  # item 11
        regs = (registros_produto("tel-a", "camera", "positivo", 5, "A")
                + registros_produto("tel-b", "camera", "negativo", 5, "B", ("ruim",)))
        r1 = rec.recomendar(copy.deepcopy(regs), CATALOGO_SINTETICO, {"camera": 1.0})
        r2 = rec.recomendar(copy.deepcopy(regs), CATALOGO_SINTETICO, {"camera": 1.0})
        self.assertEqual(r1, r2)


class TestCossenoLegado(unittest.TestCase):
    def test_reutilizacao_real_do_legado(self):  # item 10
        modulo = rec.carregar_modulo_legado()
        self.assertEqual(Path(modulo.__file__).resolve(),
                         rec.CAMINHO_LEGADO.resolve())
        regs = (registros_produto("tel-a", "camera", "positivo", 10, "A")
                + registros_produto("tel-a", "bateria", "positivo", 10, "A2")
                + registros_produto("tel-b", "camera", "positivo", 10, "B")
                + registros_produto("tel-b", "bateria", "negativo", 10, "B2", ("ruim",)))
        funcao_real = rec.obter_funcao_cosseno_legado()
        with mock.patch.object(rec, "obter_funcao_cosseno_legado",
                               wraps=lambda: funcao_real) as espiao:
            resultado = rec.recomendar(regs, CATALOGO_SINTETICO,
                                       {"camera": 0.6, "bateria": 0.4})
            self.assertGreaterEqual(espiao.call_count, 2)  # 1 por produto elegivel
        # Confere um cosseno contra chamada direta ao legado (mascarado/renorm.)
        import numpy as np

        ficha = {f["produto_ref"]: f
                 for f in resultado["por_categoria"]["smartphone"]["produtos"]}["tel-a"]
        vetor_p = [ficha["detalhe_prioridades"][a]["polaridade_ajustada"]
                   for a in ("bateria", "camera")]
        vetor_u = [0.4, 0.6]
        direto = funcao_real(np.array([vetor_p], dtype=float),
                             np.array(vetor_u, dtype=float))
        self.assertAlmostEqual(ficha["similaridade_cosseno"],
                               float(direto.iloc[0]["Score"]), places=5)

    def test_cosseno_vetor_zero_e_none(self):  # item 10 (suporte)
        self.assertIsNone(rec.similaridade_cosseno_legada([0.0, 0.0], [1.0, 1.0]))


class TestRevisaoTecnica(unittest.TestCase):
    """Problemas da auditoria: cosseno degenerado, evidencias fracas,
    compatibilidade de aspectos e elegibilidade."""

    DECLARADO_FONE = {
        "tel-a": ["camera", "bateria"],
        "tel-b": ["camera", "bateria"],
        "fone-a": ["bateria", "conforto"],
    }

    def test_cosseno_unidimensional_nao_e_um(self):  # auditoria item 1
        regs = registros_produto("fone-a", "bateria", "positivo", 10, "F")
        resultado = rec.recomendar(regs, CATALOGO_SINTETICO,
                                   {"camera": 0.6, "bateria": 0.4},
                                   aspectos_declarados_por_produto=self.DECLARADO_FONE)
        ficha = resultado["por_categoria"]["fone_de_ouvido"]["produtos"][0]
        self.assertIsNone(ficha["similaridade_cosseno"])  # nao 1.0 artificial
        self.assertIn("dimensao", ficha["cosseno_detalhe"]["motivo"] or "")
        # camera nao aplicavel: sem penalidade; bateria cobre o aplicavel
        self.assertEqual(ficha["aspectos_nao_aplicaveis"], ["camera"])
        self.assertEqual(ficha["cobertura_prioridades"], 0.4)  # total (transparencia)
        self.assertEqual(ficha["cobertura_prioridades_aplicaveis"], 1.0)
        self.assertEqual(ficha["status"], "elegivel")

    def test_perfil_incompativel_sem_penalidade(self):  # auditoria item 3
        regs = registros_produto("fone-a", "conforto", "positivo", 10, "F")
        resultado = rec.recomendar(
            regs, CATALOGO_SINTETICO, {"camera": 1.0},
            aspectos_declarados_por_produto={"fone-a": ["conforto"]})
        grupo = resultado["por_categoria"]["fone_de_ouvido"]
        ficha = grupo["produtos"][0]
        self.assertEqual(ficha["status"], "perfil_incompativel")
        self.assertIsNone(ficha["score_principal"])
        self.assertEqual(grupo["produtos_perfil_incompativel"], ["fone-a"])
        self.assertEqual(grupo["produtos_insuficientes"], [])
        self.assertNotIn("fone-a", grupo["ranking"])

    def test_aplicavel_sem_evidencias_diferente_de_nao_aplicavel(self):  # item 3
        regs = (registros_produto("tel-a", "bateria", "positivo", 10, "A")
                + registros_produto("tel-b", "camera", "positivo", 10, "B")
                + registros_produto("tel-b", "bateria", "positivo", 10, "B2"))
        resultado = rec.recomendar(regs, CATALOGO_SINTETICO,
                                   {"camera": 0.6, "bateria": 0.4},
                                   aspectos_declarados_por_produto=self.DECLARADO_FONE)
        fichas = {f["produto_ref"]: f
                  for f in resultado["por_categoria"]["smartphone"]["produtos"]}
        tel_a = fichas["tel-a"]
        self.assertEqual(tel_a["aspectos_nao_aplicaveis"], [])
        self.assertEqual(tel_a["detalhe_prioridades"]["camera"]["situacao"],
                         "sem_mencoes")
        self.assertIn("camera", tel_a["aspectos_aplicaveis_sem_polaridade"])
        self.assertEqual(tel_a["cobertura_prioridades_aplicaveis"], 0.4)
        self.assertEqual(tel_a["status"], "dados_insuficientes")

    def test_poucas_evidencias_nao_elegivel(self):  # auditoria itens 4/5
        regs = (registros_produto("tel-a", "camera", "positivo", 2, "A")
                + registros_produto("tel-b", "camera", "positivo", 30, "B"))
        resultado = rec.recomendar(regs, CATALOGO_SINTETICO, {"camera": 1.0})
        grupo = resultado["por_categoria"]["smartphone"]
        self.assertEqual(grupo["produtos_insuficientes"], ["tel-a"])
        self.assertEqual(grupo["ranking"], ["tel-b"])

    def test_sem_opiniao_nao_vira_negativo_nem_score(self):  # auditoria item 4
        regs = [registro(f"S-{i}", "tel-a",
                         [entrada("camera", "neutro", (), qtd=0,
                                  trecho="a camera chegou hoje aqui")])
                for i in range(5)]
        resultado = rec.recomendar(regs, CATALOGO_SINTETICO, {"camera": 1.0})
        ficha = resultado["por_categoria"]["smartphone"]["produtos"][0]
        self.assertIsNone(ficha["score_principal"])
        self.assertEqual(ficha["status"], "dados_insuficientes")
        self.assertEqual(ficha["detalhe_prioridades"]["camera"]["situacao"],
                         "sem_polaridade")

    def test_evidencia_fraca_rejeitada_e_sinalizada(self):  # auditoria item 2
        regs = [registro("FRACA-1", "tel-a",
                         [entrada("camera", "positivo", ("otima",),
                                  trecho="camera otima")]),
                registro("TRUNC-1", "tel-a",
                         [entrada("camera", "positivo", ("otima", "demais"),
                                  trecho="a camera e otima demais...")])]
        regs += registros_produto("tel-a", "camera", "positivo", 8, "BOA")
        # registra o trecho longo/validavel com o mesmo molde dos demais
        regs[8] = registro("BOA-LONGA", "tel-a",
                           [entrada("camera", "positivo", ("otima",),
                                    trecho="a camera e otima demais mesmo")])
        resultado = rec.recomendar(regs, CATALOGO_SINTETICO, {"camera": 1.0})
        ficha = resultado["por_categoria"]["smartphone"]["produtos"][0]
        item = ficha["aspectos_favoraveis"][0]
        self.assertTrue(item["evidencia_validada"])
        self.assertTrue(all(ev["id_registro"] != "FRACA-1"
                            for ev in item["evidencias"]))
        self.assertTrue(all(ev["id_registro"] != "TRUNC-1"
                            for ev in item["evidencias"]))
        rejeitados = {ev["id_registro"]: ev for ev in item["evidencias_rejeitadas"]}
        self.assertIn("trecho_curto_sem_contexto",
                      rejeitados.get("FRACA-1", {}).get("motivos_rejeicao", []))
        self.assertIn("trecho_truncado",
                      rejeitados.get("TRUNC-1", {}).get("motivos_rejeicao", []))
        for ev in item["evidencias_rejeitadas"]:
            self.assertFalse(ev["utilizada_como_justificativa"])

    def test_sem_evidencia_valida_item_sem_prova(self):  # auditoria item 2
        regs = [registro(f"FR-{i}", "tel-a",
                         [entrada("camera", "positivo", ("otima",),
                                  trecho="camera otima")])
                for i in range(6)]
        resultado = rec.recomendar(regs, CATALOGO_SINTETICO, {"camera": 1.0})
        ficha = resultado["por_categoria"]["smartphone"]["produtos"][0]
        item = ficha["aspectos_favoraveis"][0]
        self.assertEqual(item["evidencias"], [])
        self.assertFalse(item["evidencia_validada"])
        self.assertGreaterEqual(item["qtd_evidencias_rejeitadas"], 1)

    def test_cosseno_ignora_magnitude(self):  # auditoria item 1
        regs = (registros_produto("tel-a", "camera", "positivo", 9, "A")
                + registros_produto("tel-a", "bateria", "positivo", 9, "A2")
                + registros_produto("tel-b", "camera", "positivo", 99, "B")
                + registros_produto("tel-b", "bateria", "positivo", 99, "B2"))
        resultado = rec.recomendar(regs, CATALOGO_SINTETICO,
                                   {"camera": 0.5, "bateria": 0.5})
        fichas = {f["produto_ref"]: f
                  for f in resultado["por_categoria"]["smartphone"]["produtos"]}
        # mesmas proporcoes entre aspectos => mesmo cosseno, scores distintos
        self.assertAlmostEqual(fichas["tel-a"]["similaridade_cosseno"],
                               fichas["tel-b"]["similaridade_cosseno"], places=5)
        self.assertLess(fichas["tel-a"]["score_principal"],
                        fichas["tel-b"]["score_principal"])
        self.assertEqual(resultado["por_categoria"]["smartphone"]["recomendacao"],
                         "tel-b")  # score decide, cosseno nao substitui

    def test_empate_ranking_deterministico(self):  # auditoria item 5
        regs = (registros_produto("tel-b", "camera", "positivo", 5, "B")
                + registros_produto("tel-a", "camera", "positivo", 5, "A"))
        r1 = rec.recomendar(copy.deepcopy(regs), CATALOGO_SINTETICO, {"camera": 1.0})
        r2 = rec.recomendar(copy.deepcopy(regs), CATALOGO_SINTETICO, {"camera": 1.0})
        self.assertEqual(r1, r2)
        self.assertEqual(r1["por_categoria"]["smartphone"]["ranking"],
                         ["tel-a", "tel-b"])  # desempate alfabetico estavel

    def test_score_declarado_nao_probabilidade(self):  # auditoria item 4
        regs = registros_produto("tel-a", "camera", "positivo", 5, "A")
        resultado = rec.recomendar(regs, CATALOGO_SINTETICO, {"camera": 1.0})
        texto = resultado["parametros"]["interpretacao_score"]
        self.assertIn("NAO e probabilidade", texto)
        self.assertIn("elegivel", resultado["parametros"]["criterios_elegibilidade"])


class TestBaseReal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registros = rec.carregar_registros(BASE_ABSA)
        cls.catalogo = rec.carregar_catalogo()
        cls.resultado = rec.recomendar(
            cls.registros, cls.catalogo, {"camera": 0.6, "bateria": 0.4})

    def test_determinismo_base_real(self):  # item 11
        outro = rec.recomendar(copy.deepcopy(self.registros), self.catalogo,
                               {"camera": 0.6, "bateria": 0.4})
        self.assertEqual(self.resultado, outro)

    def test_rastreabilidade_e_integridade(self):  # itens 12 e 13
        por_id = {r["id_registro"]: r for r in self.registros}
        trechos_validos = {
            (r["id_registro"], e["aspecto_canonico"], e["trecho_evidencia"])
            for r in self.registros for e in (r.get("analise_aspectos") or [])
        }
        total_evidencias = 0
        for grupo in self.resultado["por_categoria"].values():
            for ficha in grupo["produtos"]:
                for chave in ("aspectos_favoraveis", "aspectos_desfavoraveis"):
                    for item in ficha[chave]:
                        self.assertLessEqual(len(item["evidencias"]), 2)
                        for ev in item["evidencias"]:
                            total_evidencias += 1
                            self.assertIn(ev["id_registro"], por_id)  # item 13
                            self.assertEqual(
                                por_id[ev["id_registro"]]["produto_ref"],
                                ficha["produto_ref"])  # item 13
                            self.assertIn(  # item 12: verificavel no ABSA
                                (ev["id_registro"], item["aspecto"], ev["trecho"]),
                                trechos_validos)
        self.assertGreater(total_evidencias, 0)

    def test_evidencias_reais_validadas_e_cosseno_por_dimensao(self):  # revisao
        por_par = {}
        for r in self.registros:
            for e in (r.get("analise_aspectos") or []):
                por_par[(r["id_registro"], e["aspecto_canonico"],
                         e["trecho_evidencia"])] = (r, e)
        for grupo in self.resultado["por_categoria"].values():
            for ficha in grupo["produtos"]:
                # fone/notebook: so bateria aplicavel com polaridade -> cosseno null
                if ficha["categoria"] != "smartphone":
                    self.assertIsNone(ficha["similaridade_cosseno"])
                for chave in ("aspectos_favoraveis", "aspectos_desfavoraveis"):
                    for item in ficha[chave]:
                        for ev in item["evidencias"]:
                            registro_e, entrada_e = por_par[
                                (ev["id_registro"], item["aspecto"], ev["trecho"])]
                            self.assertEqual(
                                rec.validar_evidencia(registro_e, entrada_e), [])
                        for ev in item["evidencias_rejeitadas"]:
                            self.assertFalse(ev["utilizada_como_justificativa"])
                            self.assertTrue(ev["motivos_rejeicao"])

    def test_agregacao_base_real_coerente(self):  # itens 1-5 (integracao)
        agg = self.resultado["agregacao_por_produto"]
        self.assertEqual(set(agg), set(self.catalogo))
        for aspectos in agg.values():
            for item in aspectos.values():
                soma = (item["n_pos"] + item["n_neg"]
                        + item["n_neutro_com_evidencia"] + item["n_sem_opiniao"]
                        + item["n_indeterminado"])
                self.assertEqual(soma, item["total_mencoes"])
                if item["n_pos"] + item["n_neg"] == 0:
                    self.assertIsNone(item["polaridade_ajustada"])
                else:
                    self.assertIsNotNone(item["polaridade_ajustada"])
                    self.assertLessEqual(abs(item["polaridade_ajustada"]),
                                         abs(item["polaridade_bruta"]) + 1e-9)

    def test_categorias_base_real(self):  # itens 9/16 (invariantes)
        por_categoria = self.resultado["por_categoria"]
        self.assertEqual(set(por_categoria), {"smartphone", "fone_de_ouvido", "notebook"})
        for categoria, grupo in por_categoria.items():
            membros = {f["produto_ref"] for f in grupo["produtos"]}
            self.assertTrue(set(grupo["ranking"]) <= membros)
            self.assertTrue(set(grupo["produtos_insuficientes"]) <= membros)
            self.assertFalse(set(grupo["ranking"])
                             & set(grupo["produtos_insuficientes"]))
            if len(membros) == 1:
                self.assertEqual(grupo["ranking"], [])

    def test_cli_json_sem_gravar_relatorio(self):  # item 11/CLI (suporte)
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            codigo = rec.main(["--perfil", "camera=0.6,bateria=0.4",
                               "--json", "--sem-relatorio"])
        self.assertEqual(codigo, 0)
        dados = json.loads(buffer.getvalue())
        self.assertEqual(dados["perfil_normalizado"],
                         {"bateria": 0.4, "camera": 0.6})


if __name__ == "__main__":
    unittest.main(verbosity=2)
