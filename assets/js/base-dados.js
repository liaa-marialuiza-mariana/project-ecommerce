/* LIAA — base-dados.js (R4): explorador de avaliações via GET /api/avaliacoes.
   Renderização exclusivamente com textContent/createElement (os comentários
   são dados não confiáveis). Respostas antigas são ignoradas via token de
   requisição + AbortController ao trocar filtros/página rapidamente. */
(function () {
  'use strict';

  function $(id) { return document.getElementById(id); }

  var estado = {
    pagina: 1,
    porPagina: 25,
    token: 0,
    controlador: null,
    itensPorId: {},
  };

  var ROTULOS = {
    plataforma: { amazon: 'Amazon', mercadolivre: 'Mercado Livre' },
    validade: {
      texto_valido: 'Texto válido',
      texto_potencialmente_util: 'Potencialmente útil',
      texto_muito_curto: 'Texto muito curto',
      texto_vazio: 'Texto vazio',
      somente_emojis: 'Somente emojis',
    },
    idioma: { pt: 'Português', es: 'Espanhol', nao_identificado: 'Não identificado' },
    sentimento: {
      positivo: 'Positivo', negativo: 'Negativo',
      neutro: 'Neutro', indeterminado: 'Indeterminado',
    },
  };

  function rotulo(grupo, valor) {
    if (valor == null || valor === '') return '—';
    var mapa = ROTULOS[grupo] || {};
    return mapa[valor] || String(valor);
  }

  function texto(valor) {
    return valor == null || valor === '' ? '—' : String(valor);
  }

  function limparCorpoTabela(mensagem) {
    var corpo = $('corpo-tabela');
    corpo.textContent = '';
    if (mensagem) {
      var tr = document.createElement('tr');
      var td = document.createElement('td');
      td.colSpan = 10;
      td.className = 'estado-vazio';
      td.textContent = mensagem;
      tr.appendChild(td);
      corpo.appendChild(tr);
    }
  }

  function mostrarErro(mensagem) {
    var erro = $('explorador-erro');
    erro.hidden = false;
    $('explorador-erro-msg').textContent = mensagem;
    $('resultados-info').textContent = 'Não foi possível carregar os resultados.';
    $('btn-anterior').disabled = true;
    $('btn-proxima').disabled = true;
  }

  function parametrosAtuais() {
    var params = new URLSearchParams();
    params.set('pagina', String(estado.pagina));
    params.set('por_pagina', String(estado.porPagina));
    var mapa = [
      ['filtro-produto', 'produto'],
      ['filtro-plataforma', 'plataforma'],
      ['filtro-nota', 'nota'],
      ['filtro-sentimento', 'sentimento'],
      ['filtro-validade', 'validade'],
      ['filtro-idioma', 'idioma'],
      ['filtro-apto', 'apto'],
    ];
    mapa.forEach(function (par) {
      var valor = $(par[0]).value;
      if (valor) params.set(par[1], valor);
    });
    var busca = $('busca-input').value.trim();
    if (busca) params.set('busca', busca);
    return params;
  }

  function mostrarDetalhe(item) {
    $('detalhe-avaliacao').hidden = false;
    $('det-id').textContent = texto(item.id_registro);
    $('det-produto').textContent = texto(item.produto_ref);
    $('det-plataforma').textContent = rotulo('plataforma', item.plataforma);
    $('det-nota').textContent = item.nota == null ? '—' : String(item.nota) + ' ★';
    $('det-validade').textContent = rotulo('validade', item.validade_comentario);
    $('det-idioma').textContent = rotulo('idioma', item.idioma);
    $('det-apto').textContent = item.apto_para_analise ? 'Sim' : 'Não';
    $('det-sentimento').textContent =
      rotulo('sentimento', item.sentimento_geral) +
      ' (score ' + (item.score_sentimento == null ? '—' : item.score_sentimento) +
      ', confiança ' + (item.confianca_sentimento == null ? '—' : item.confianca_sentimento) + ')';
    $('det-aspectos').textContent =
      String(item.n_aspectos || 0) + ' aspecto(s) identificado(s) — a lista de evidências por aspecto fica na página ABSA.';
    $('det-comentario').textContent = texto(item.comentario_limpo);
    var titulo = $('detalhe-titulo');
    titulo.focus({ preventScroll: false });
  }

  function renderizar(dados) {
    $('explorador-erro').hidden = true;
    estado.itensPorId = {};
    var corpo = $('corpo-tabela');
    corpo.textContent = '';
    dados.itens.forEach(function (item) {
      estado.itensPorId[item.id_registro] = item;
      var tr = document.createElement('tr');
      var valores = [
        item.id_registro,
        item.produto_ref,
        rotulo('plataforma', item.plataforma),
        item.nota == null ? '—' : String(item.nota) + ' ★',
        item.comentario_limpo || '—',
        rotulo('validade', item.validade_comentario),
        rotulo('idioma', item.idioma),
        rotulo('sentimento', item.sentimento_geral),
        String(item.n_aspectos || 0),
      ];
      valores.forEach(function (valor, indice) {
        var td = document.createElement('td');
        td.textContent = texto(valor);
        if (indice === 4) td.className = 'comentario-celula';
        if (indice === 0) td.className = 'id-celula';
        tr.appendChild(td);
      });
      var tdAcao = document.createElement('td');
      var botao = document.createElement('button');
      botao.type = 'button';
      botao.className = 'btn btn-discreto btn-detalhe';
      botao.textContent = 'Detalhar';
      botao.setAttribute('aria-label', 'Detalhar avaliação ' + item.id_registro);
      botao.addEventListener('click', function () { mostrarDetalhe(item); });
      tdAcao.appendChild(botao);
      tr.appendChild(tdAcao);
      corpo.appendChild(tr);
    });
    if (!dados.itens.length) limparCorpoTabela('Nenhum resultado encontrado para os filtros atuais.');
    $('resultados-info').textContent =
      dados.total + ' resultado(s) — página ' + dados.pagina +
      ' de ' + Math.max(dados.total_paginas, 1) + '.';
    $('pagina-info').textContent = 'Página ' + dados.pagina + ' de ' + Math.max(dados.total_paginas, 1);
    $('btn-anterior').disabled = dados.pagina <= 1;
    $('btn-proxima').disabled = dados.pagina >= dados.total_paginas;
  }

  function carregar() {
    var token = ++estado.token;
    if (estado.controlador) estado.controlador.abort();
    if (window.AbortController) estado.controlador = new AbortController();
    $('explorador-erro').hidden = true;
    $('resultados-info').textContent = 'Carregando avaliações…';
    var opcoes = { headers: { Accept: 'application/json' } };
    if (estado.controlador) opcoes.signal = estado.controlador.signal;
    fetch('/api/avaliacoes?' + parametrosAtuais().toString(), opcoes)
      .then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.json();
      })
      .then(function (dados) {
        if (token !== estado.token) return;  // resposta antiga: ignorar
        renderizar(dados);
      })
      .catch(function (erro) {
        if (token !== estado.token || (erro && erro.name === 'AbortError')) return;
        limparCorpoTabela('Erro ao carregar os resultados.');
        mostrarErro('Não foi possível carregar as avaliações da API (/api/avaliacoes). Verifique se o servidor local está em execução (python -X utf8 servidor.py).');
      });
  }

  function recarregarDaPrimeira() {
    estado.pagina = 1;
    $('detalhe-avaliacao').hidden = true;
    carregar();
  }

  function popularProdutos() {
    fetch('/api/produtos', { headers: { Accept: 'application/json' } })
      .then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.json();
      })
      .then(function (dados) {
        var seletor = $('filtro-produto');
        (dados.itens || []).forEach(function (produto) {
          var opcao = document.createElement('option');
          opcao.value = produto.produto_ref;
          opcao.textContent = produto.nome_logico || produto.produto_ref;
          seletor.appendChild(opcao);
        });
      })
      .catch(function () {
        // Sem produtos, os demais filtros continuam operando.
      });
  }

  document.addEventListener('DOMContentLoaded', function () {
    popularProdutos();
    var debounce = null;
    $('busca-input').addEventListener('input', function () {
      clearTimeout(debounce);
      debounce = setTimeout(recarregarDaPrimeira, 300);
    });
    $('btn-limpar-busca').addEventListener('click', function () {
      $('busca-input').value = '';
      recarregarDaPrimeira();
      $('busca-input').focus();
    });
    ['filtro-produto', 'filtro-plataforma', 'filtro-nota', 'filtro-sentimento',
     'filtro-validade', 'filtro-idioma', 'filtro-apto'].forEach(function (id) {
      $(id).addEventListener('change', recarregarDaPrimeira);
    });
    $('filtro-por-pagina').addEventListener('change', function () {
      estado.porPagina = Number($('filtro-por-pagina').value) || 25;
      recarregarDaPrimeira();
    });
    $('btn-limpar-filtros').addEventListener('click', function () {
      $('busca-input').value = '';
      ['filtro-produto', 'filtro-plataforma', 'filtro-nota', 'filtro-sentimento',
       'filtro-validade', 'filtro-idioma', 'filtro-apto'].forEach(function (id) {
        $(id).value = '';
      });
      recarregarDaPrimeira();
    });
    $('btn-anterior').addEventListener('click', function () {
      if (estado.pagina > 1) { estado.pagina -= 1; carregar(); }
    });
    $('btn-proxima').addEventListener('click', function () {
      estado.pagina += 1;
      carregar();
    });
    carregar();
  });
})();
