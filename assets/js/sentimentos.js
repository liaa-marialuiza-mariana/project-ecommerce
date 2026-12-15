/* LIAA — sentimentos.js (R7): consome /api/relatorio/sentimentos e
   /api/avaliacoes. Nenhum número fixo: tudo vem da API. Somente textContent.
   As métricas exibidas são concordância com as notas (rótulos fracos),
   explicitamente não acurácia contra sentimentos humanos validados. */
(function () {
  'use strict';

  function $(id) { return document.getElementById(id); }
  function num(valor) {
    var n = Number(valor);
    return Number.isFinite(n) ? n : 0;
  }
  function fmt(valor) {
    return window.LIAACharts
      ? window.LIAACharts.formatar(valor)
      : String(Math.round(Number(valor) || 0));
  }
  function pct(valor, casas) {
    if (valor == null || !Number.isFinite(Number(valor))) return '—';
    return (100 * Number(valor)).toFixed(casas == null ? 2 : casas)
      .replace('.', ',') + '%';
  }
  function definir(id, texto) {
    var el = $(id);
    if (el) el.textContent = texto;
  }

  var ORDEM = ['positivo', 'negativo', 'neutro', 'indeterminado'];
  var ROTULOS = {
    positivo: 'Positivo', negativo: 'Negativo', neutro: 'Neutro',
    indeterminado: 'Indeterminado',
  };
  var CORES = {
    positivo: '#4fe0b5', negativo: '#ff7a90', neutro: '#8fa0cf',
    indeterminado: '#ffc857',
  };
  var ROTULOS_PLATAFORMA = { amazon: 'Amazon', mercadolivre: 'Mercado Livre' };

  function falhar(mensagem) {
    var erro = $('sentimentos-erro');
    erro.hidden = false;
    $('sentimentos-erro-msg').textContent = mensagem;
  }

  function linhaTabela(celulas, classes) {
    var tr = document.createElement('tr');
    celulas.forEach(function (valor, indice) {
      var td = document.createElement('td');
      td.textContent = valor == null || valor === '' ? '—' : String(valor);
      if (classes && classes[indice]) td.className = classes[indice];
      tr.appendChild(td);
    });
    return tr;
  }

  function segmentosDe(distribuicao) {
    return ORDEM.map(function (s) {
      return { rotulo: ROTULOS[s], valor: num((distribuicao || {})[s]), cor: CORES[s] };
    });
  }

  /* ===================== relatório de sentimentos ===================== */
  function montarRelatorio(rel) {
    var G = window.LIAACharts;
    var dist = rel.distribuicao || {};
    var total = num(rel.total_registros);
    var comp = rel.comparacao_estrelas || {};
    var parametros = rel.parametros || {};

    definir('sent-total', fmt(total));
    ORDEM.forEach(function (s) {
      definir('sent-' + s, fmt(dist[s]));
      var pctEl = $('sent-' + s + '-pct');
      if (pctEl && total > 0) {
        pctEl.textContent =
          (100 * num(dist[s]) / total).toFixed(1).replace('.', ',') + '% do total';
      }
    });
    definir('sent-acuracia', pct(comp.acuracia_referencia_estrelas));
    definir('sent-macro-f1', pct(comp.macro_f1));
    definir('sent-balanced', pct(comp.balanced_accuracy));
    definir('sent-kappa', pct(comp.cohen_kappa));
    definir('sent-n-pares', fmt(comp.n_pares));
    definir('sent-observacao', comp.observacao || '');
    definir('sent-limiar', Number(parametros.limiar_polaridade || 0).toFixed(2).replace('.', ','));
    definir('sent-janela-negacao', fmt(parametros.janela_negacao_palavras));
    definir('sent-fator-negacao', String(parametros.fator_negacao).replace('.', ','));
    definir('sent-total-lexico', fmt(parametros.total_termos_lexico));
    definir('sent-total-emojis', fmt(parametros.total_emojis_mapeados));
    definir('sent-ind-negacao', fmt((rel.indicadores || {}).com_negacao));
    definir('sent-ind-intensificador', fmt((rel.indicadores || {}).com_intensificador));
    definir('sent-ind-atenuador', fmt((rel.indicadores || {}).com_atenuador));
    definir('sent-ind-emoji', fmt((rel.indicadores || {}).com_emoji_considerado));

    if (G) {
      G.barrasHorizontais($('grafico-sent-geral'), ORDEM.map(function (s) {
        var parte = total > 0
          ? ' (' + (100 * num(dist[s]) / total).toFixed(1).replace('.', ',') + '%)'
          : '';
        return { rotulo: ROTULOS[s] + parte, valor: num(dist[s]), cor: CORES[s] };
      }));

      var nomesProdutos = window.__nomesProdutos || {};
      G.barrasEmpilhadas($('grafico-sent-produto'),
        Object.keys(rel.por_produto || {}).sort().map(function (ref) {
          return {
            rotulo: nomesProdutos[ref] || ref,
            segmentos: segmentosDe((rel.por_produto[ref] || {}).distribuicao),
          };
        }),
        {
          legenda: ORDEM.map(function (s) {
            return { rotulo: ROTULOS[s], cor: CORES[s] };
          }),
        });
      G.barrasEmpilhadas($('grafico-sent-plataforma'),
        Object.keys(rel.por_plataforma || {}).sort().map(function (plat) {
          return {
            rotulo: ROTULOS_PLATAFORMA[plat] || plat,
            segmentos: segmentosDe((rel.por_plataforma[plat] || {}).distribuicao),
          };
        }),
        {
          legenda: ORDEM.map(function (s) {
            return { rotulo: ROTULOS[s], cor: CORES[s] };
          }),
        });
      var porNota = rel.por_nota || {};
      G.barrasEmpilhadas($('grafico-sent-nota'),
        Object.keys(porNota).sort().map(function (nota) {
          var entrada = porNota[nota] || {};
          return {
            rotulo: 'Nota ' + nota,
            segmentos: segmentosDe(entrada.distribuicao || entrada),
          };
        }),
        {
          legenda: ORDEM.map(function (s) {
            return { rotulo: ROTULOS[s], cor: CORES[s] };
          }),
        });
    }

    /* Matriz de confusão: linhas = tendência das estrelas (referência),
       colunas = sentimento previsto pelo classificador. */
    var matriz = comp.matriz_confusao || {};
    var labels = matriz.labels || [];
    var valores = matriz.valores || [];
    var cabeca = $('matriz-cabeca');
    cabeca.textContent = '';
    var trHead = document.createElement('tr');
    trHead.appendChild(document.createElement('th'));
    labels.forEach(function (label) {
      var th = document.createElement('th');
      th.scope = 'col';
      th.textContent = ROTULOS[label] || label;
      trHead.appendChild(th);
    });
    var thTotal = document.createElement('th');
    thTotal.scope = 'col';
    thTotal.textContent = 'Total ref.';
    trHead.appendChild(thTotal);
    cabeca.appendChild(trHead);

    var corpoMatriz = $('corpo-matriz');
    corpoMatriz.textContent = '';
    var totaisColuna = labels.map(function () { return 0; });
    labels.forEach(function (labelLinha, i) {
      var linha = valores[i] || [];
      var tr = document.createElement('tr');
      var th = document.createElement('th');
      th.scope = 'row';
      th.textContent = ROTULOS[labelLinha] || labelLinha;
      tr.appendChild(th);
      var somaLinha = 0;
      linha.forEach(function (valor, j) {
        somaLinha += num(valor);
        totaisColuna[j] += num(valor);
        var td = document.createElement('td');
        td.textContent = fmt(valor);
        if (i === j) td.className = 'matriz-diag';
        tr.appendChild(td);
      });
      var tdTotal = document.createElement('td');
      tdTotal.className = 'matriz-total';
      tdTotal.textContent = fmt(somaLinha);
      tr.appendChild(tdTotal);
      corpoMatriz.appendChild(tr);
    });
    var trTotais = document.createElement('tr');
    trTotais.className = 'matriz-rodape';
    var thTotais = document.createElement('th');
    thTotais.scope = 'row';
    thTotais.textContent = 'Total previsto';
    trTotais.appendChild(thTotais);
    totaisColuna.forEach(function (totalCol) {
      var td = document.createElement('td');
      td.textContent = fmt(totalCol);
      trTotais.appendChild(td);
    });
    var tdGeral = document.createElement('td');
    tdGeral.textContent = fmt(totaisColuna.reduce(function (a, b) { return a + b; }, 0));
    trTotais.appendChild(tdGeral);
    corpoMatriz.appendChild(trTotais);

    var corpoMetricas = $('corpo-metricas');
    corpoMetricas.textContent = '';
    (comp.por_classe || []).forEach(function (linhaMetrica) {
      corpoMetricas.appendChild(linhaTabela([
        ROTULOS[linhaMetrica.classe] || linhaMetrica.classe,
        pct(linhaMetrica.precision, 1),
        pct(linhaMetrica.recall, 1),
        pct(linhaMetrica.f1, 1),
        fmt(linhaMetrica.suporte),
      ]));
    });
  }

  /* ===================== explorador de classificações ===================== */
  var estadoEx = { pagina: 1, token: 0, controlador: null };

  function montarCartao(item) {
    var card = document.createElement('article');
    card.className = 'card evidencia-card';
    var cabeca = document.createElement('div');
    cabeca.className = 'evidencia-cabeca';
    var titulo = document.createElement('h4');
    titulo.textContent = (item.produto_ref || '—') + ' · ' +
      (ROTULOS_PLATAFORMA[item.plataforma] || item.plataforma || '—');
    var selo = document.createElement('span');
    selo.className = 'chip chip-sentimento chip-' + (item.sentimento_geral || 'neutro');
    selo.textContent = ROTULOS[item.sentimento_geral] || item.sentimento_geral || '—';
    cabeca.appendChild(titulo);
    cabeca.appendChild(selo);
    var texto = document.createElement('blockquote');
    texto.className = 'evidencia-trecho';
    texto.textContent = item.comentario_limpo
      ? '“' + item.comentario_limpo + '”'
      : '(sem texto — avaliação vazia preservada na base)';
    var meta = document.createElement('p');
    meta.className = 'grafico-nota';
    meta.textContent =
      'Nota: ' + (item.nota == null ? '—' : item.nota) +
      ' · Idioma: ' + (item.idioma || '—') +
      ' · Apta: ' + (item.apto_para_analise ? 'sim' : 'não') +
      ' · Score: ' + (item.score_sentimento == null ? '—' : item.score_sentimento) +
      ' · Confiança: ' + (item.confianca_sentimento == null ? '—' : item.confianca_sentimento) +
      ' · ID: ' + (item.id_registro || '—');
    card.appendChild(cabeca);
    card.appendChild(texto);
    card.appendChild(meta);
    return card;
  }

  function carregarExemplos() {
    var token = ++estadoEx.token;
    if (estadoEx.controlador) estadoEx.controlador.abort();
    if (window.AbortController) estadoEx.controlador = new AbortController();
    var params = new URLSearchParams({
      pagina: String(estadoEx.pagina), por_pagina: '10',
    });
    [['exs-produto', 'produto'], ['exs-plataforma', 'plataforma'],
     ['exs-nota', 'nota'], ['exs-sentimento', 'sentimento'],
     ['exs-idioma', 'idioma'], ['exs-apto', 'apto']].forEach(function (par) {
      var valor = $(par[0]).value;
      if (valor) params.set(par[1], valor);
    });
    var busca = $('exs-busca').value.trim();
    if (busca) params.set('busca', busca);
    var lista = $('exemplos-sent-lista');
    lista.textContent = 'Carregando classificações…';
    $('exemplos-sent-info').textContent = '';
    var opcoes = { headers: { Accept: 'application/json' } };
    if (estadoEx.controlador) opcoes.signal = estadoEx.controlador.signal;
    fetch('/api/avaliacoes?' + params.toString(), opcoes)
      .then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.json();
      })
      .then(function (dados) {
        if (token !== estadoEx.token) return;
        lista.textContent = '';
        if (!dados.itens.length) {
          lista.textContent =
            'Nenhuma classificação encontrada para os filtros atuais — limpe um filtro e tente novamente.';
        }
        dados.itens.forEach(function (item) {
          lista.appendChild(montarCartao(item));
        });
        $('exemplos-sent-info').textContent =
          dados.total + ' resultado(s) — página ' + dados.pagina + ' de ' +
          Math.max(dados.total_paginas, 1) + '.';
        $('exs-anterior').disabled = dados.pagina <= 1;
        $('exs-proxima').disabled = dados.pagina >= dados.total_paginas;
      })
      .catch(function (erro) {
        if (token !== estadoEx.token || (erro && erro.name === 'AbortError')) return;
        lista.textContent =
          'Não foi possível carregar as classificações (/api/avaliacoes).';
      });
  }

  function aplicarPreset(sentimento, nota) {
    $('exs-sentimento').value = sentimento || '';
    $('exs-nota').value = nota || '';
    estadoEx.pagina = 1;
    carregarExemplos();
  }

  function popularProdutos() {
    return fetch('/api/produtos', { headers: { Accept: 'application/json' } })
      .then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.json();
      })
      .then(function (dados) {
        window.__nomesProdutos = {};
        var seletor = $('exs-produto');
        (dados.itens || []).forEach(function (produto) {
          window.__nomesProdutos[produto.produto_ref] =
            produto.nome_logico || produto.produto_ref;
          var opcao = document.createElement('option');
          opcao.value = produto.produto_ref;
          opcao.textContent = produto.nome_logico || produto.produto_ref;
          seletor.appendChild(opcao);
        });
      })
      .catch(function () { /* relatório não depende do catálogo */ });
  }

  document.addEventListener('DOMContentLoaded', function () {
    var relPromise = fetch('/api/relatorio/sentimentos', {
      headers: { Accept: 'application/json' },
    }).then(function (resp) {
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      return resp.json();
    });
    popularProdutos().then(function () {
      return relPromise;
    }).then(montarRelatorio).catch(function () {
      falhar('Não foi possível carregar o relatório de sentimentos (/api/relatorio/sentimentos). Verifique se o servidor local está em execução (python -X utf8 servidor.py). Nenhum valor é exibido como alternativa.');
    });

    var debounce = null;
    $('exs-busca').addEventListener('input', function () {
      clearTimeout(debounce);
      debounce = setTimeout(function () {
        estadoEx.pagina = 1;
        carregarExemplos();
      }, 300);
    });
    ['exs-produto', 'exs-plataforma', 'exs-nota', 'exs-sentimento',
     'exs-idioma', 'exs-apto'].forEach(function (id) {
      $(id).addEventListener('change', function () {
        estadoEx.pagina = 1;
        carregarExemplos();
      });
    });
    document.querySelectorAll('[data-preset-sentimento]').forEach(function (botao) {
      botao.addEventListener('click', function () {
        aplicarPreset(botao.getAttribute('data-preset-sentimento'),
                      botao.getAttribute('data-preset-nota') || '');
      });
    });
    $('exs-anterior').addEventListener('click', function () {
      if (estadoEx.pagina > 1) { estadoEx.pagina -= 1; carregarExemplos(); }
    });
    $('exs-proxima').addEventListener('click', function () {
      estadoEx.pagina += 1;
      carregarExemplos();
    });
    carregarExemplos();
  });
})();
