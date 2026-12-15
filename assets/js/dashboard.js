/* LIAA — dashboard.js (R3): consome GET /api/resumo (R2) e preenche o painel
   geral do index.html. Nenhum indicador é fixo no código: tudo vem da API.
   Em caso de falha, exibe mensagem honesta — sem dados fictícios de reserva. */
(function () {
  'use strict';

  function $(id) { return document.getElementById(id); }

  function numero(valor) {
    var n = Number(valor);
    return Number.isFinite(n) ? n : null;
  }

  function definirTexto(id, texto) {
    var el = $(id);
    if (el) el.textContent = texto;
  }

  function falhar(mensagem) {
    var erro = $('dashboard-erro');
    if (erro) {
      erro.hidden = false;
      var msg = $('dashboard-erro-msg');
      if (msg) msg.textContent = mensagem;
    }
    document.querySelectorAll('#painel-geral .grafico').forEach(function (el) {
      el.textContent = 'Gráfico indisponível (falha ao carregar os dados).';
    });
  }

  function montar(dados) {
    var G = window.LIAACharts;
    if (!G) throw new Error('módulo de gráficos indisponível');
    var total = numero(dados.total_avaliacoes);
    var porPlataforma = dados.por_plataforma || {};
    var amazon = numero(porPlataforma.amazon);
    var mercado = numero(porPlataforma.mercadolivre);
    var notas = dados.distribuicao_notas || {};
    var sentimentos = dados.sentimentos || {};
    var cobertura = (dados.absa || {}).cobertura || {};
    if (total == null || amazon == null || mercado == null) {
      throw new Error('resposta da API incompleta');
    }

    definirTexto('kpi-total-avaliacoes', G.formatar(total));
    definirTexto('kpi-produtos', G.formatar(dados.total_produtos));
    definirTexto('kpi-anuncios', G.formatar(dados.total_anuncios));
    definirTexto('kpi-plataformas',
      G.formatar(amazon) + ' Amazon · ' + G.formatar(mercado) + ' Mercado Livre');
    definirTexto('kpi-aptos', G.formatar((dados.qualidade || {}).aptos_para_analise));
    definirTexto('kpi-mencoes', G.formatar(cobertura.total_mencoes));
    definirTexto('kpi-cobertura', G.formatar(cobertura.registros_com_algum_aspecto));

    G.barrasHorizontais($('grafico-plataformas'), [
      { rotulo: 'Amazon', valor: amazon, cor: '#38bdf8' },
      { rotulo: 'Mercado Livre', valor: mercado, cor: '#818cf8' },
    ]);

    G.barrasVerticais($('grafico-notas'), ['1', '2', '3', '4', '5'].map(function (n) {
      return { rotulo: n + ' ★', valor: numero(notas[n]) || 0, cor: '#38bdf8' };
    }));

    G.barrasHorizontais($('grafico-sentimentos'), [
      { rotulo: 'Positivo', valor: numero(sentimentos.positivo) || 0, cor: '#4fe0b5' },
      { rotulo: 'Negativo', valor: numero(sentimentos.negativo) || 0, cor: '#ff7a90' },
      { rotulo: 'Neutro', valor: numero(sentimentos.neutro) || 0, cor: '#8fa0cf' },
      { rotulo: 'Indeterminado', valor: numero(sentimentos.indeterminado) || 0, cor: '#ffc857' },
    ]);

    G.barraProporcao($('grafico-cobertura-absa'), [
      {
        rotulo: 'Com aspectos identificados',
        valor: numero(cobertura.registros_com_algum_aspecto) || 0,
        cor: '#38bdf8',
      },
      {
        rotulo: 'Sem aspectos identificados',
        valor: numero(cobertura.registros_sem_aspecto) || 0,
        cor: '#2b3a5c',
      },
    ]);
  }

  document.addEventListener('DOMContentLoaded', function () {
    if (!window.fetch) {
      falhar('Seu navegador não suporta a consulta aos dados. Sirva a plataforma com python -X utf8 servidor.py e recarregue a página.');
      return;
    }
    fetch('/api/resumo', { headers: { Accept: 'application/json' } })
      .then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.json();
      })
      .then(montar)
      .catch(function () {
        falhar('Não foi possível carregar os indicadores reais da API (/api/resumo). Inicie o servidor local com python -X utf8 servidor.py — nenhum valor é exibido como alternativa.');
      });
  });
})();
