/* LIAA — qualidade.js (R5): consome GET /api/relatorio/qualidade e
   GET /api/avaliacoes (exemplos). Somente textContent; respostas antigas
   ignoradas via token + AbortController. Nenhum cálculo da Etapa 2 é
   refeito aqui — apenas exibição dos resultados já produzidos. */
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

  var ROTULOS_VALIDade = {
    texto_valido: 'Texto válido',
    texto_potencialmente_util: 'Potencialmente útil',
    texto_muito_curto: 'Texto muito curto',
    texto_vazio: 'Texto vazio',
    somente_emojis: 'Somente emojis',
  };
  var ROTULOS_IDIOMA = {
    pt: 'Português', es: 'Espanhol', nao_identificado: 'Não identificado',
  };
  var ROTULOS_PLATAFORMA = { amazon: 'Amazon', mercadolivre: 'Mercado Livre' };

  function rotulo(mapa, valor) {
    return mapa[valor] || (valor == null || valor === '' ? '—' : String(valor));
  }

  function falhar(mensagem) {
    var erro = $('qualidade-erro');
    erro.hidden = false;
    $('qualidade-erro-msg').textContent = mensagem;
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

  /* ===================== relatório de qualidade ===================== */
  function montarRelatorio(q) {
    var G = window.LIAACharts;
    var totais = q.totais || {};
    var limiares = q.limiares || {};
    var muitoCurto = limiares.muito_curto || {};
    var util = limiares.potencialmente_util || {};

    definir('q-total', fmt(totais.avaliacoes_processadas));
    definir('q-com-texto', fmt(totais.com_texto));
    definir('q-vazios', fmt(totais.comentarios_vazios));
    definir('q-curtos', fmt(totais.comentarios_curtos));
    definir('q-somente-emojis', fmt(totais.comentarios_somente_emojis));
    definir('q-com-emoji', fmt(totais.avaliacoes_com_emoji));
    definir('q-ocorrencias-emoji', fmt((q.emojis || {}).ocorrencias));
    definir('q-artefatos', fmt((q.artefatos || {}).registros_com_artefatos));
    definir('q-grupos-dup', fmt((q.duplicatas || {}).grupos));
    definir('q-registros-dup', fmt((q.duplicatas || {}).registros_em_grupos));
    definir('q-excedentes-dup', fmt((q.duplicatas || {}).registros_excedentes));
    definir('q-aptos', fmt(totais.aptos_para_analise));
    definir('q-validos', fmt(totais.comentarios_validos));
    definir('q-potencialmente-uteis', fmt(totais.comentarios_potencialmente_uteis));
    definir('q-nomes-curtos', fmt(totais.comentarios_curtos));
    definir('q-idioma-pt', fmt((q.idiomas || {}).pt));
    definir('q-idioma-nao-id', fmt((q.idiomas || {}).nao_identificado));
    definir('q-idioma-es', fmt((q.idiomas || {}).es));
    definir('q-criterio-dup', (q.duplicatas || {}).criterio || '—');
    definir('q-p-vazios', fmt(totais.comentarios_vazios));
    definir('q-p-curtos', fmt(totais.comentarios_curtos));
    definir('q-p-somente', fmt(totais.comentarios_somente_emojis));
    definir('q-p-emoji', fmt(totais.avaliacoes_com_emoji));
    definir('q-p-artefatos', fmt((q.artefatos || {}).registros_com_artefatos));
    definir('q-limiar-curto-2',
      'menos de ' + fmt(muitoCurto.palavras_menor_que) + ' palavra(s) e menos de ' +
      fmt(muitoCurto.letras_menor_que) + ' letra(s)');
    definir('q-limiar-curto',
      'menos de ' + fmt(muitoCurto.palavras_menor_que) + ' palavra(s) e menos de ' +
      fmt(muitoCurto.letras_menor_que) + ' letra(s)');
    definir('q-limiar-util',
      'pelo menos ' + fmt(util.palavras_minimo) + ' palavra(s) e ' +
      fmt(util.letras_minimo) + ' letra(s)');

    if (G) {
      G.barrasHorizontais($('grafico-qual-idiomas'), [
        { rotulo: 'Português', valor: num((q.idiomas || {}).pt), cor: '#38bdf8' },
        { rotulo: 'Não identificado', valor: num((q.idiomas || {}).nao_identificado), cor: '#ffc857' },
        { rotulo: 'Espanhol', valor: num((q.idiomas || {}).es), cor: '#8fa0cf' },
      ]);
      G.barraProporcao($('grafico-qual-texto'), [
        { rotulo: 'Com texto', valor: num(totais.com_texto), cor: '#38bdf8' },
        { rotulo: 'Sem texto', valor: num(totais.sem_texto), cor: '#ff7a90' },
      ]);
      var validade = q.validade || {};
      G.barrasHorizontais($('grafico-qual-validade'),
        Object.keys(ROTULOS_VALIDade).map(function (chave) {
          var cores = {
            texto_valido: '#4fe0b5', texto_potencialmente_util: '#38bdf8',
            texto_muito_curto: '#ffc857', texto_vazio: '#ff7a90',
            somente_emojis: '#8fa0cf',
          };
          return { rotulo: ROTULOS_VALIDade[chave], valor: num(validade[chave]), cor: cores[chave] };
        }));
      var porPlat = q.qualidade_por_plataforma || {};
      G.barrasHorizontais($('grafico-qual-plataforma'),
        Object.keys(porPlat).map(function (plat) {
          return {
            rotulo: ROTULOS_PLATAFORMA[plat] || plat,
            valor: num(porPlat[plat].aptos_para_analise),
            cor: plat === 'amazon' ? '#38bdf8' : '#818cf8',
          };
        }));
    }

    var corpoPlat = $('corpo-qual-plataforma');
    corpoPlat.textContent = '';
    Object.keys(porPlat).sort().forEach(function (plat) {
      var d = porPlat[plat];
      corpoPlat.appendChild(linhaTabela([
        ROTULOS_PLATAFORMA[plat] || plat,
        fmt(d.total), fmt(d.com_texto), fmt(d.comentarios_vazios),
        fmt(d.comentarios_curtos), fmt(d.aptos_para_analise),
        fmt(d.com_emoji), fmt(d.duplicados_suspeitos),
      ]));
    });

    var corpoEmoji = $('corpo-top-emojis');
    corpoEmoji.textContent = '';
    ((q.emojis || {}).top_emojis || []).forEach(function (item) {
      corpoEmoji.appendChild(linhaTabela([item.emoji, fmt(item.ocorrencias)]));
    });
    if (!corpoEmoji.children.length) {
      corpoEmoji.appendChild(linhaTabela(['Nenhum emoji registrado', '0']));
    }
  }

  /* ===================== exemplos via /api/avaliacoes ===================== */
  var estadoEx = { pagina: 1, token: 0, controlador: null };

  function montarExemplo(item) {
    var card = document.createElement('article');
    card.className = 'card exemplo-card';
    var titulo = document.createElement('h4');
    titulo.textContent = (item.produto_ref || '—') + ' · ' +
      rotulo(ROTULOS_PLATAFORMA, item.plataforma) + ' · nota ' +
      (item.nota == null ? '—' : item.nota);
    var texto = document.createElement('p');
    texto.className = 'exemplo-texto';
    texto.textContent = item.comentario_limpo
      ? item.comentario_limpo
      : '(sem texto — avaliação vazia preservada na base)';
    var meta = document.createElement('p');
    meta.className = 'grafico-nota';
    meta.textContent =
      'Validade: ' + rotulo(ROTULOS_VALIDade, item.validade_comentario) +
      ' · Idioma: ' + rotulo(ROTULOS_IDIOMA, item.idioma) +
      ' · Sentimento geral: ' + (item.sentimento_geral || '—') +
      ' · Apta: ' + (item.apto_para_analise ? 'sim' : 'não') +
      ' · ID: ' + (item.id_registro || '—');
    card.appendChild(titulo);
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
    [['ex-produto', 'produto'], ['ex-plataforma', 'plataforma'],
     ['ex-validade', 'validade'], ['ex-idioma', 'idioma'],
     ['ex-apto', 'apto']].forEach(function (par) {
      var valor = $(par[0]).value;
      if (valor) params.set(par[1], valor);
    });
    var lista = $('exemplos-lista');
    lista.textContent = 'Carregando exemplos…';
    $('exemplos-info').textContent = '';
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
            'Nenhum exemplo encontrado para os filtros atuais — limpe um filtro e tente novamente.';
        }
        dados.itens.forEach(function (item) {
          lista.appendChild(montarExemplo(item));
        });
        $('exemplos-info').textContent =
          dados.total + ' resultado(s) — página ' + dados.pagina + ' de ' +
          Math.max(dados.total_paginas, 1) + '.';
        $('ex-anterior').disabled = dados.pagina <= 1;
        $('ex-proxima').disabled = dados.pagina >= dados.total_paginas;
      })
      .catch(function (erro) {
        if (token !== estadoEx.token || (erro && erro.name === 'AbortError')) return;
        lista.textContent =
          'Não foi possível carregar os exemplos (/api/avaliacoes).';
      });
  }

  function popularProdutosExemplos() {
    fetch('/api/produtos', { headers: { Accept: 'application/json' } })
      .then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.json();
      })
      .then(function (dados) {
        var seletor = $('ex-produto');
        (dados.itens || []).forEach(function (produto) {
          var opcao = document.createElement('option');
          opcao.value = produto.produto_ref;
          opcao.textContent = produto.nome_logico || produto.produto_ref;
          seletor.appendChild(opcao);
        });
      })
      .catch(function () { /* filtros restantes continuam operando */ });
  }

  document.addEventListener('DOMContentLoaded', function () {
    fetch('/api/relatorio/qualidade', { headers: { Accept: 'application/json' } })
      .then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.json();
      })
      .then(montarRelatorio)
      .catch(function () {
        falhar('Não foi possível carregar o relatório de qualidade (/api/relatorio/qualidade). Verifique se o servidor local está em execução (python -X utf8 servidor.py). Nenhum valor é exibido como alternativa.');
      });

    popularProdutosExemplos();
    ['ex-produto', 'ex-plataforma', 'ex-validade', 'ex-idioma', 'ex-apto']
      .forEach(function (id) {
        $(id).addEventListener('change', function () {
          estadoEx.pagina = 1;
          carregarExemplos();
        });
      });
    $('ex-anterior').addEventListener('click', function () {
      if (estadoEx.pagina > 1) { estadoEx.pagina -= 1; carregarExemplos(); }
    });
    $('ex-proxima').addEventListener('click', function () {
      estadoEx.pagina += 1;
      carregarExemplos();
    });
    carregarExemplos();
  });
})();
