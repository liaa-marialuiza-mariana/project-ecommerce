/* LIAA — absa.js (R6): consome /api/relatorio/absa, /api/produtos e
   /api/mencoes-absa. Nenhum número fixo: tudo vem da API. Contadores de
   mistos/sem-opinião são derivados varrendo as menções reais paginadas.
   Renderização somente com textContent. */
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
  function definir(id, texto) {
    var el = $(id);
    if (el) el.textContent = texto;
  }

  var CORES_SENTIMENTO = {
    positivo: '#4fe0b5', negativo: '#ff7a90', neutro: '#8fa0cf',
    indeterminado: '#ffc857',
  };
  var ROTULOS_SENTIMENTO = {
    positivo: 'Positivo', negativo: 'Negativo', neutro: 'Neutro',
    indeterminado: 'Indeterminado',
  };
  var ROTULOS_PLATAFORMA = { amazon: 'Amazon', mercadolivre: 'Mercado Livre' };

  function falhar(mensagem) {
    var erro = $('absa-erro');
    erro.hidden = false;
    $('absa-erro-msg').textContent = mensagem;
  }

  function linhaTabela(celulas) {
    var tr = document.createElement('tr');
    celulas.forEach(function (valor) {
      var td = document.createElement('td');
      td.textContent = valor == null || valor === '' ? '—' : String(valor);
      tr.appendChild(td);
    });
    return tr;
  }

  function aspectosOrdenados(porAspecto) {
    return Object.keys(porAspecto || {}).sort(function (a, b) {
      return num(porAspecto[b].mencoes) - num(porAspecto[a].mencoes);
    });
  }

  /* ===================== comparador de produtos ===================== */
  var produtosPorRef = {};

  function desenharComparacao(ref) {
    var dadosProduto = (window.__relatorioAbsa || {}).por_produto || {};
    var info = dadosProduto[ref];
    var container = $('grafico-absa-produto');
    var corpo = $('corpo-absa-produto');
    if (!info || !window.LIAACharts) {
      container.textContent = 'Dados indisponíveis para o produto selecionado.';
      corpo.textContent = '';
      return;
    }
    definir('absa-produto-nome',
      (produtosPorRef[ref] || {}).nome_logico || ref);
    definir('absa-produto-resumo',
      fmt(info.total_mencoes) + ' menções em ' + fmt(info.registros_com_aspectos) +
      ' avaliações com aspectos (cobertura ' +
      Math.round(100 * (Number(info.cobertura) || 0)) + '% do produto).');
    var nomes = aspectosOrdenados(info.aspectos);
    window.LIAACharts.barrasHorizontais(container, nomes.slice(0, 10).map(function (nome) {
      return {
        rotulo: info.aspectos[nome].rotulo || nome,
        valor: num(info.aspectos[nome].mencoes),
        cor: '#38bdf8',
      };
    }));
    corpo.textContent = '';
    nomes.forEach(function (nome) {
      var asp = info.aspectos[nome];
      var dist = asp.distribuicao || {};
      corpo.appendChild(linhaTabela([
        asp.rotulo || nome,
        fmt(asp.mencoes),
        fmt(asp.registros),
        fmt(dist.positivo), fmt(dist.negativo), fmt(dist.neutro),
        fmt(dist.indeterminado),
      ]));
    });
  }

  /* ===================== derivação mistos/sem-opinião =====================
     O relatório não agrega essas duas contagens; elas são derivadas das
     menções reais servidas por /api/mencoes-absa (paginação de 50). */
  function derivarContagensMencoes() {
    var mistos = 0, semOpiniao = 0, vistos = 0, buscados = 0;
    function pagina(p) {
      return fetch('/api/mencoes-absa?pagina=' + p + '&por_pagina=50', {
        headers: { Accept: 'application/json' },
      }).then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.json();
      });
    }
    function proxima(dados) {
      (dados.itens || []).forEach(function (item) {
        vistos += 1;
        if (item.misto) mistos += 1;
        if (!item.qtd_evidencias || item.qtd_evidencias === 0) {
          semOpiniao += 1;  // neutras sem opinião + indeterminadas sem evidência
        }
      });
      buscados += (dados.itens || []).length;
      if (buscados < dados.total && dados.itens.length) {
        return pagina(dados.pagina + 1).then(proxima);
      }
      definir('absa-mistos', fmt(mistos));
      definir('absa-sem-opiniao', fmt(semOpiniao));
      return null;
    }
    return pagina(1).then(proxima);
  }

  /* ===================== relatório ABSA ===================== */
  function montarRelatorio(rel) {
    window.__relatorioAbsa = rel;
    var G = window.LIAACharts;
    var cobertura = rel.cobertura || {};
    var dist = rel.distribuicao || {};
    var taxa = cobertura.taxa_cobertura != null
      ? (100 * Number(cobertura.taxa_cobertura)).toFixed(2).replace('.', ',') + '%'
      : '—';

    definir('absa-total', fmt(rel.total_registros));
    definir('absa-com-aspectos', fmt(cobertura.registros_com_algum_aspecto));
    definir('absa-cobertura', taxa);
    definir('absa-mencoes', fmt(cobertura.total_mencoes));
    definir('absa-distintos', fmt(cobertura.aspectos_distintos));
    definir('absa-impl-ocorrencias', fmt((rel.tipos_mencao || {}).implicita));
    definir('absa-impl-entradas',
      fmt((rel.entradas_por_tipo_mencao || {}).implicita));
    definir('absa-pos', fmt(dist.positivo));
    definir('absa-neg', fmt(dist.negativo));
    definir('absa-neu', fmt(dist.neutro));
    definir('absa-indet', fmt(dist.indeterminado));

    var comparacao = rel.comparacao_sentimento_geral || {};
    definir('absa-concordancia',
      comparacao.taxa_concordancia != null
        ? (100 * Number(comparacao.taxa_concordancia)).toFixed(1).replace('.', ',') + '%'
        : '—');
    definir('absa-aviso-concordancia', comparacao.aviso || '');

    var listaLim = $('absa-limitacoes');
    listaLim.textContent = '';
    (rel.limitacoes || []).forEach(function (item) {
      var li = document.createElement('li');
      li.textContent = String(item);
      listaLim.appendChild(li);
    });

    var nomes = aspectosOrdenados(rel.por_aspecto || {});
    var totalMencoes = num(cobertura.total_mencoes) || 1;
    if (G) {
      G.barrasHorizontais($('grafico-absa-distribuicao'),
        ['positivo', 'negativo', 'neutro', 'indeterminado'].map(function (s) {
          return { rotulo: ROTULOS_SENTIMENTO[s], valor: num(dist[s]), cor: CORES_SENTIMENTO[s] };
        }));
      G.barrasHorizontais($('grafico-absa-frequencia'), nomes.slice(0, 12).map(function (nome) {
        return {
          rotulo: (rel.por_aspecto[nome].rotulo || nome),
          valor: num(rel.por_aspecto[nome].mencoes),
          cor: '#38bdf8',
        };
      }));
      G.barrasEmpilhadas($('grafico-absa-polaridade'),
        nomes.slice(0, 8).map(function (nome) {
          var d = rel.por_aspecto[nome].distribuicao || {};
          return {
            rotulo: rel.por_aspecto[nome].rotulo || nome,
            segmentos: ['positivo', 'negativo', 'neutro', 'indeterminado'].map(function (s) {
              return { rotulo: ROTULOS_SENTIMENTO[s], valor: num(d[s]), cor: CORES_SENTIMENTO[s] };
            }),
          };
        }),
        {
          legenda: ['positivo', 'negativo', 'neutro', 'indeterminado'].map(function (s) {
            return { rotulo: ROTULOS_SENTIMENTO[s], cor: CORES_SENTIMENTO[s] };
          }),
        });
    }

    var corpo = $('corpo-aspectos-geral');
    corpo.textContent = '';
    nomes.forEach(function (nome) {
      var asp = rel.por_aspecto[nome];
      var d = asp.distribuicao || {};
      var participacao = (100 * num(asp.mencoes) / totalMencoes)
        .toFixed(1).replace('.', ',') + '%';
      corpo.appendChild(linhaTabela([
        asp.rotulo || nome, fmt(asp.mencoes), participacao,
        fmt(d.positivo), fmt(d.negativo), fmt(d.neutro), fmt(d.indeterminado),
      ]));
    });

    var seletor = $('comparar-produto');
    if (seletor.options.length <= 1) {
      Object.keys(produtosPorRef).sort().forEach(function (ref) {
        var opcao = document.createElement('option');
        opcao.value = ref;
        opcao.textContent = produtosPorRef[ref].nome_logico || ref;
        seletor.appendChild(opcao);
      });
    }
    if (Object.keys(produtosPorRef).length) {
      seletor.value = Object.keys(produtosPorRef).sort()[0];
      desenharComparacao(seletor.value);
    }
    derivarContagensMencoes().catch(function () {
      definir('absa-mistos', '—');
      definir('absa-sem-opiniao', '—');
    });
  }

  /* ===================== explorador de evidências ===================== */
  var estadoEv = { pagina: 1, token: 0, controlador: null };

  function montarMencao(item) {
    var card = document.createElement('article');
    card.className = 'card evidencia-card';
    var cabeca = document.createElement('div');
    cabeca.className = 'evidencia-cabeca';
    var titulo = document.createElement('h4');
    titulo.textContent = item.aspecto || item.aspecto_canonico || '—';
    var selo = document.createElement('span');
    selo.className = 'chip chip-sentimento chip-' + (item.sentimento || 'neutro');
    selo.textContent = ROTULOS_SENTIMENTO[item.sentimento] || item.sentimento || '—';
    cabeca.appendChild(titulo);
    cabeca.appendChild(selo);
    if (item.tipo_mencao === 'implicita') {
      var impl = document.createElement('span');
      impl.className = 'chip';
      impl.textContent = 'Ocorrência implícita';
      cabeca.appendChild(impl);
    }
    if (item.misto) {
      var misto = document.createElement('span');
      misto.className = 'chip chip-misto';
      misto.textContent = 'Sentimento misto neste aspecto';
      cabeca.appendChild(misto);
    }
    var trecho = document.createElement('blockquote');
    trecho.className = 'evidencia-trecho';
    trecho.textContent = item.trecho_evidencia
      ? '“' + item.trecho_evidencia + '”'
      : '(trecho não disponível na projeção)';
    var meta = document.createElement('p');
    meta.className = 'grafico-nota';
    meta.textContent =
      'Produto: ' + (item.produto_ref || '—') +
      ' · Plataforma: ' + rotulo(ROTULOS_PLATAFORMA, item.plataforma) +
      ' · Avaliação: ' + (item.id_registro || '—') +
      ' · Score ABSA: ' + (item.score == null ? '—' : item.score) +
      (item.termos_evidencia && item.termos_evidencia.length
        ? ' · Termos: ' + item.termos_evidencia.join(', ')
        : '');
    card.appendChild(cabeca);
    card.appendChild(trecho);
    card.appendChild(meta);
    return card;
  }

  function carregarEvidencias() {
    var token = ++estadoEv.token;
    if (estadoEv.controlador) estadoEv.controlador.abort();
    if (window.AbortController) estadoEv.controlador = new AbortController();
    var params = new URLSearchParams({
      pagina: String(estadoEv.pagina), por_pagina: '10',
    });
    [['ev-produto', 'produto'], ['ev-plataforma', 'plataforma'],
     ['ev-aspecto', 'aspecto'], ['ev-sentimento', 'sentimento'],
     ['ev-tipo', 'tipo_mencao']].forEach(function (par) {
      var valor = $(par[0]).value;
      if (valor) params.set(par[1], valor);
    });
    var lista = $('evidencias-lista');
    lista.textContent = 'Carregando evidências…';
    $('evidencias-info').textContent = '';
    var opcoes = { headers: { Accept: 'application/json' } };
    if (estadoEv.controlador) opcoes.signal = estadoEv.controlador.signal;
    fetch('/api/mencoes-absa?' + params.toString(), opcoes)
      .then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.json();
      })
      .then(function (dados) {
        if (token !== estadoEv.token) return;
        lista.textContent = '';
        if (!dados.itens.length) {
          lista.textContent =
            'Nenhuma evidência encontrada para os filtros atuais — limpe um filtro e tente novamente.';
        }
        dados.itens.forEach(function (item) {
          lista.appendChild(montarMencao(item));
        });
        $('evidencias-info').textContent =
          dados.total + ' menção(ões) — página ' + dados.pagina + ' de ' +
          Math.max(dados.total_paginas, 1) + '.';
        $('ev-anterior').disabled = dados.pagina <= 1;
        $('ev-proxima').disabled = dados.pagina >= dados.total_paginas;
      })
      .catch(function (erro) {
        if (token !== estadoEv.token || (erro && erro.name === 'AbortError')) return;
        lista.textContent =
          'Não foi possível carregar as evidências (/api/mencoes-absa).';
      });
  }

  function popularFiltros(produtos) {
    var selProduto = $('ev-produto');
    var selComparar = $('comparar-produto');
    produtos.forEach(function (p) {
      produtosPorRef[p.produto_ref] = p;
      [selProduto, selComparar].forEach(function (seletor) {
        var opcao = document.createElement('option');
        opcao.value = p.produto_ref;
        opcao.textContent = p.nome_logico || p.produto_ref;
        seletor.appendChild(opcao);
      });
      var selAspectoProduto = $('ev-produto');
      void selAspectoProduto;
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    var relPromise = fetch('/api/relatorio/absa', {
      headers: { Accept: 'application/json' },
    }).then(function (resp) {
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      return resp.json();
    });
    var prodPromise = fetch('/api/produtos', {
      headers: { Accept: 'application/json' },
    }).then(function (resp) {
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      return resp.json();
    }).then(function (dados) { return dados.itens || []; })
      .catch(function () { return []; });

    prodPromise.then(function (produtos) {
      popularFiltros(produtos);
      var selAspecto = $('ev-aspecto');
      return relPromise.then(function (rel) {
        Object.keys(rel.por_aspecto || {}).sort().forEach(function (nome) {
          var opcao = document.createElement('option');
          opcao.value = nome;
          opcao.textContent = rel.por_aspecto[nome].rotulo || nome;
          selAspecto.appendChild(opcao);
        });
        montarRelatorio(rel);
      });
    }).catch(function () {
      falhar('Não foi possível carregar o relatório ABSA (/api/relatorio/absa). Verifique se o servidor local está em execução (python -X utf8 servidor.py). Nenhum valor é exibido como alternativa.');
    });

    ['ev-produto', 'ev-plataforma', 'ev-aspecto', 'ev-sentimento', 'ev-tipo']
      .forEach(function (id) {
        $(id).addEventListener('change', function () {
          estadoEv.pagina = 1;
          carregarEvidencias();
        });
      });
    $('ev-anterior').addEventListener('click', function () {
      if (estadoEv.pagina > 1) { estadoEv.pagina -= 1; carregarEvidencias(); }
    });
    $('ev-proxima').addEventListener('click', function () {
      estadoEv.pagina += 1;
      carregarEvidencias();
    });
    $('comparar-produto').addEventListener('change', function () {
      desenharComparacao($('comparar-produto').value);
    });
    carregarEvidencias();
  });
})();
