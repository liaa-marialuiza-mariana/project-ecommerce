# -*- coding: utf-8 -*-
"""
Testes da Etapa 2 - limpeza e qualidade dos dados.

Execucao:
    python -X utf8 testes/test_limpeza.py
    python -X utf8 -m unittest discover -s testes -v

Os testes de unidade usam registros sinteticos. O teste de integracao le a
base bruta real e confere a preservacao dos 1.071 registros.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "processamento"))

import limpeza  # noqa: E402

BASE_BRUTA = RAIZ / "dados" / "dados_tratados" / "base_bruta_unificada.json"
BASE_TRATADA = RAIZ / "dados" / "dados_tratados" / "base_avaliacoes.json"
RELATORIO = RAIZ / "dados" / "dados_tratados" / "relatorio_qualidade.json"


def registro(identificador: str, comentario: str, nota: float = 5.0,
             produto: str = "iphone17-256",
             plataforma: str = "amazon") -> dict:
    return {
        "id_registro": identificador,
        "produto_ref": produto,
        "plataforma": plataforma,
        "nota": nota,
        "comentario_original": comentario,
        "origem": {"arquivo": "teste.json", "formato": "json", "indice": 1},
        "campos_originais": {"texto": comentario},
    }


class TestNormalizacao(unittest.TestCase):
    def test_nfkc(self):
        self.assertEqual(limpeza.normalizar_texto("\ufb01")[0], "fi")
        self.assertEqual(limpeza.normalizar_texto("ＡＢＣ")[0], "ABC")
        self.assertEqual(
            limpeza.normalizar_texto("２ ①")[0], "2 1"
        )
        # NFKC tambem decompoe simbolos de compatibilidade (documentado).
        self.assertEqual(limpeza.normalizar_texto("nº 1")[0], "no 1")

    def test_remove_invisiveis(self):
        entrada = "Pro\u200bduto\uFEFF bom\u00ad!"
        self.assertEqual(limpeza.normalizar_texto(entrada)[0], "Produto bom!")

    def test_preserva_zwj_de_emoji(self):
        familia = "👨\u200d👩\u200d👧"
        self.assertEqual(limpeza.normalizar_texto(familia)[0], familia)

    def test_espacos_e_quebras_de_linha(self):
        entrada = "  Muito   bom \r\n\r\n Chegou\t bem  "
        self.assertEqual(
            limpeza.normalizar_texto(entrada)[0], "Muito bom\nChegou bem"
        )

    def test_preserva_acentos_pontuacao_e_caixa(self):
        entrada = "Ótimo! Não? SIM, produto bom."
        self.assertEqual(limpeza.normalizar_texto(entrada)[0], entrada)


class TestArtefatos(unittest.TestCase):
    def test_remove_apenas_linhas_de_interface(self):
        entrada = (
            "Avaliação 5 de 5\n"
            "Ótimo produto, recomendo.\n"
            "Denunciar\n"
            "Ler mais"
        )
        limpo, artefatos = limpeza.normalizar_texto(entrada)
        self.assertEqual(limpo, "Ótimo produto, recomendo.")
        self.assertEqual(
            set(artefatos),
            {"avaliacao_x_de_5", "denunciar", "ler_mais"},
        )

    def test_nao_remove_palavras_reais(self):
        entrada = "A avaliação do produto é ótima. Vou ler mais sobre ele."
        limpo, artefatos = limpeza.normalizar_texto(entrada)
        self.assertEqual(limpo, entrada)
        self.assertEqual(artefatos, [])

    def test_texto_dominado_por_artefato(self):
        saida = limpeza.limpar_registros(
            [registro("a1", "Denunciar\nTop")]
        )[0]
        self.assertEqual(saida["comentario_limpo"], "Top")
        self.assertTrue(saida["teve_artefatos"])
        self.assertEqual(saida["validade_comentario"], "texto_com_artefatos")

    def test_artefato_nao_altera_original(self):
        original = "Avaliação 5 de 5\nMuito bom"
        saida = limpeza.limpar_registros([registro("a1", original)])[0]
        self.assertEqual(saida["comentario_original"], original)
        self.assertEqual(saida["comentario_limpo"], "Muito bom")

    def test_remove_bloco_player_video(self):
        entrada = (
            "O vídeo mostra o produto em uso."
            "O vídeo orienta você na configuração do produto."
            "O vídeo compara vários produtos."
            "O vídeo mostra o produto sendo desembalado."
            "Video Player is loading.Current Time 0:00/Duration 0:38"
            "Loaded: 7.90%0:00Stream Type LIVERemaining Time -0:38 "
            "1xChaptersdescriptions off, selectedLegendas desativadas, "
            "selecteddefault, selectedThis is a modal window.\n    "
            "Veio dentro do prazo, embalagem original, bem embalado. Indico."
        )
        limpo, artefatos = limpeza.normalizar_texto(entrada)
        self.assertEqual(
            limpo,
            "Veio dentro do prazo, embalagem original, bem embalado. Indico.",
        )
        self.assertEqual(artefatos, ["bloco_player_video"])

    def test_nao_remove_mencao_real_a_video(self):
        entrada = "O vídeo mostra o produto em uso, mas o meu chegou riscado."
        limpo, artefatos = limpeza.normalizar_texto(entrada)
        self.assertEqual(limpo, entrada)
        self.assertEqual(artefatos, [])

    def test_bloco_video_nao_impede_texto_util(self):
        bloco = (
            "O vídeo mostra o produto em uso."
            "O vídeo orienta você na configuração do produto."
            "O vídeo compara vários produtos."
            "O vídeo mostra o produto sendo desembalado."
            "Video Player is loading.Current Time 0:00/Duration 0:10"
            "Loaded: 30.03%0:00Stream Type LIVERemaining Time -0:10 "
            "1xChaptersdescriptions off, selectedLegendas desativadas, "
            "selecteddefault, selectedThis is a modal window."
        )
        texto = (
            "O produto chegou bem embalado e antes do prazo. A qualidade "
            "do acabamento é ótima, a bateria dura bastante e o som é "
            "muito bom. Recomendo a compra sem medo."
        )
        saida = limpeza.limpar_registros(
            [registro("a2", bloco + "\n    " + texto)]
        )[0]
        self.assertEqual(saida["comentario_limpo"], texto)
        self.assertEqual(saida["artefatos_removidos"], ["bloco_player_video"])
        self.assertEqual(
            saida["validade_comentario"], "texto_potencialmente_util"
        )


class TestEmojis(unittest.TestCase):
    def test_preserva_e_conta_emojis(self):
        saida = limpeza.limpar_registros(
            [registro("e1", "Amei😭😭 muito bom ❤️")]
        )[0]
        self.assertIn("😭", saida["comentario_limpo"])
        self.assertIn("❤️", saida["comentario_limpo"])
        self.assertTrue(saida["tem_emoji"])
        self.assertEqual(saida["qtd_emojis"], 3)
        self.assertEqual(saida["emojis"], ["😭", "❤"])

    def test_somente_emojis(self):
        saida = limpeza.limpar_registros(
            [registro("e2", "😍📱.")]
        )[0]
        self.assertEqual(saida["validade_comentario"], "somente_emojis")
        self.assertFalse(saida["apto_para_analise"])


class TestValidade(unittest.TestCase):
    def test_vazio(self):
        for texto in ("", "   \n\u200b\t"):
            saida = limpeza.limpar_registros(
                [registro("v1", texto)]
            )[0]
            self.assertEqual(saida["validade_comentario"], "texto_vazio")
            self.assertFalse(saida["apto_para_analise"])

    def test_muito_curto(self):
        for texto in ("Top", "Ok", "Amei", "-"):
            saida = limpeza.limpar_registros(
                [registro("c1", texto)]
            )[0]
            self.assertEqual(
                saida["validade_comentario"], "texto_muito_curto", texto
            )

    def test_valido(self):
        saida = limpeza.limpar_registros(
            [registro("v2", "Excelente produto, chegou antes do prazo.")]
        )[0]
        self.assertEqual(saida["validade_comentario"], "texto_valido")
        self.assertTrue(saida["apto_para_analise"])

    def test_potencialmente_util(self):
        texto = (
            "O produto chegou bem embalado e antes do prazo. A qualidade "
            "do acabamento é ótima, a bateria dura bastante e o som é "
            "muito bom. Recomendo a compra sem medo."
        )
        saida = limpeza.limpar_registros([registro("v3", texto)])[0]
        self.assertEqual(
            saida["validade_comentario"], "texto_potencialmente_util"
        )
        self.assertTrue(saida["apto_para_analise"])

    def test_classificacoes_pertencem_ao_dominio(self):
        textos = ["", "Top", "😍", "Denunciar\nOk", "Muito bom mesmo", "x" * 80]
        saida = limpeza.limpar_registros(
            [registro(f"d{i}", t) for i, t in enumerate(textos)]
        )
        for item in saida:
            self.assertIn(item["validade_comentario"], limpeza.CLASSIFICACOES)


class TestIdioma(unittest.TestCase):
    def test_portugues(self):
        texto = (
            "O produto chegou rápido e a qualidade é ótima. Não tenho do "
            "que reclamar, recomendo a compra."
        )
        self.assertEqual(limpeza.detectar_idioma(texto)[0], "pt")

    def test_espanhol(self):
        texto = (
            "Excelente producto, muy buena calidad. La batería dura mucho "
            "y llegó rápido; no se traba y lo recomiendo."
        )
        self.assertEqual(limpeza.detectar_idioma(texto)[0], "es")

    def test_indefinido_nao_inventa(self):
        for texto in ("", "Top", "Excelente", "Ok!"):
            self.assertEqual(
                limpeza.detectar_idioma(texto)[0], "nao_identificado", texto
            )


class TestDuplicatas(unittest.TestCase):
    def test_marca_duplicatas_sem_excluir(self):
        registros = [
            registro("d1", "Muito bom!", produto="iphone17-256"),
            registro("d2", "Muito bom!", produto="iphone17-256"),
            registro("d3", "Muito bom!", produto="jbl-tune-730bt"),
            registro("d4", "Muito bom!", nota=4.0, produto="iphone17-256"),
        ]
        saida = limpeza.limpar_registros(registros)
        self.assertEqual(len(saida), len(registros))
        marcados = [r for r in saida if r["duplicado_suspeito"]]
        self.assertEqual([r["id_registro"] for r in marcados], ["d1", "d2"])
        self.assertEqual(marcados[0]["grupo_duplicata"], marcados[1]["grupo_duplicata"])
        self.assertEqual(marcados[0]["duplicata_principal"], "d1")
        self.assertEqual(marcados[1]["duplicata_principal"], "d1")
        self.assertEqual(
            [r["duplicata_indice"] for r in marcados], [1, 2]
        )
        self.assertIsNone(saida[2]["grupo_duplicata"])
        self.assertIsNone(saida[3]["grupo_duplicata"])

    def test_duplicata_ignora_acentos_e_caixa(self):
        registros = [
            registro("d1", "Ótimo produto!"),
            registro("d2", "otimo produto"),
        ]
        saida = limpeza.limpar_registros(registros)
        self.assertTrue(all(r["duplicado_suspeito"] for r in saida))

    def test_texto_vazio_nao_e_duplicata(self):
        registros = [
            registro("d1", ""),
            registro("d2", ""),
            registro("d3", "   "),
        ]
        saida = limpeza.limpar_registros(registros)
        self.assertFalse(any(r["duplicado_suspeito"] for r in saida))


class TestBaseReal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entrada = limpeza.carregar_base(BASE_BRUTA)
        cls.saida = limpeza.limpar_registros(cls.entrada)
        cls.relatorio = limpeza.montar_relatorio(cls.saida)

    def test_total_preservado(self):
        self.assertEqual(len(self.entrada), 1071)
        self.assertEqual(len(self.saida), 1071)

    def test_ids_e_ordem_preservados(self):
        self.assertEqual(
            [r["id_registro"] for r in self.entrada],
            [r["id_registro"] for r in self.saida],
        )
        self.assertEqual(
            len({r["id_registro"] for r in self.saida}), 1071
        )

    def test_notas_preservadas(self):
        for origem, tratado in zip(self.entrada, self.saida):
            self.assertEqual(origem["nota"], tratado["nota"])

    def test_comentarios_originais_preservados(self):
        for origem, tratado in zip(self.entrada, self.saida):
            self.assertEqual(
                origem["comentario_original"],
                tratado["comentario_original"],
            )

    def test_produto_e_plataforma_preservados(self):
        for origem, tratado in zip(self.entrada, self.saida):
            self.assertEqual(origem["produto_ref"], tratado["produto_ref"])
            self.assertEqual(origem["plataforma"], tratado["plataforma"])

    def test_demais_campos_originais_preservados(self):
        for origem, tratado in zip(self.entrada, self.saida):
            for chave, valor in origem.items():
                self.assertEqual(tratado[chave], valor, chave)

    def test_nenhum_registro_excluido(self):
        self.assertEqual(
            {r["id_registro"] for r in self.entrada},
            {r["id_registro"] for r in self.saida},
        )

    def test_textos_vazios_tratados(self):
        vazios = [
            r for r in self.saida
            if not r["comentario_original"].strip()
        ]
        self.assertEqual(len(vazios), 78)
        for item in vazios:
            self.assertEqual(item["comentario_limpo"], "")
            self.assertEqual(item["validade_comentario"], "texto_vazio")
            self.assertFalse(item["apto_para_analise"])

    def test_relatorio_consistente(self):
        totais = self.relatorio["totais"]
        self.assertEqual(totais["avaliacoes_processadas"], 1071)
        self.assertEqual(
            sum(self.relatorio["validade"].values()), 1071
        )
        self.assertEqual(
            sum(self.relatorio["por_plataforma"].values()), 1071
        )
        self.assertEqual(
            sum(self.relatorio["por_produto"].values()), 1071
        )
        self.assertEqual(
            sum(self.relatorio["idiomas"].values()), 1071
        )

    def test_duplicatas_consistentes(self):
        duplicatas = self.relatorio["duplicatas"]
        self.assertEqual(
            duplicatas["registros_em_grupos"] - duplicatas["registros_excedentes"],
            duplicatas["grupos"],
        )
        self.assertEqual(
            sum(1 for r in self.saida if r["duplicado_suspeito"]),
            duplicatas["registros_em_grupos"],
        )

    def test_validacao_critica(self):
        hash_base = limpeza.sha256_arquivo(BASE_BRUTA)
        validacao = limpeza.validar(
            self.entrada, self.saida, hash_base, hash_base
        )
        self.assertTrue(
            validacao["todos_ok"],
            [c for c in validacao["checks"] if not c["ok"]],
        )

    def test_originais_e_backup_intactos(self):
        ok, detalhe = limpeza._verificar_originais()
        self.assertTrue(ok, detalhe)

    def test_arquivos_gerados(self):
        if not BASE_TRATADA.exists() or BASE_TRATADA.stat().st_size == 0:
            self.skipTest("base_avaliacoes.json ainda nao foi gerada")
        dados = json.loads(BASE_TRATADA.read_text(encoding="utf-8"))
        self.assertEqual(dados["total_registros"], 1071)
        self.assertEqual(len(dados["registros"]), 1071)
        self.assertEqual(
            [r["id_registro"] for r in dados["registros"]],
            [r["id_registro"] for r in self.entrada],
        )
        self.assertTrue(RELATORIO.exists())
        relatorio = json.loads(RELATORIO.read_text(encoding="utf-8"))
        self.assertEqual(
            relatorio["totais"]["avaliacoes_processadas"], 1071
        )
        self.assertTrue(relatorio["validacao"]["todos_ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
