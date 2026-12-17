/* Helper de teste (Node): executa as funções puras de dados-publicos.js
   sobre os JSONs exportados e grava os resultados para comparação com o
   backend Python (servidor._avaliacoes/_mencoes_absa/_api_recomendador).
   Uso: node testes/equivalencia_dados_publicos.js <dir_assets_data> <casos.json> <saida.json> */
const fs = require('fs');
const path = require('path');

const dir = process.argv[2];
const casos = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const dados = require(path.join(__dirname, '..', 'assets', 'js', 'dados-publicos.js'));

function ler(nome) {
  return JSON.parse(fs.readFileSync(path.join(dir, nome), 'utf8')).dados;
}

const avaliacoes = ler('avaliacoes.json').itens;
const mencoes = ler('mencoes_absa.json').itens;
const rec = ler('recomendador.json');

const saida = { perfis: [], avaliacoes: [], mencoes: [] };
(casos.perfis || []).forEach(function (perfil) {
  try {
    saida.perfis.push(dados.recomendarComDados(perfil, rec, mencoes));
  } catch (erro) {
    saida.perfis.push({ erro: String(erro && erro.message ? erro.message : erro) });
  }
});
(casos.avaliacoes || []).forEach(function (params) {
  try { saida.avaliacoes.push(dados.filtrarAvaliacoes(avaliacoes, params)); }
  catch (erro) { saida.avaliacoes.push({ erro: String(erro.message || erro) }); }
});
(casos.mencoes || []).forEach(function (params) {
  try { saida.mencoes.push(dados.filtrarMencoes(mencoes, params)); }
  catch (erro) { saida.mencoes.push({ erro: String(erro.message || erro) }); }
});

fs.writeFileSync(process.argv[4], JSON.stringify(saida), 'utf8');
