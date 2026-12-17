/* LIAA — dados-publicos.js: camada centralizada de acesso aos dados
   estáticos exportados para o GitHub Pages (assets/data/*.json, gerados
   por processamento/exportar_dados_publicos.py a partir das projeções do
   servidor.py). Caminhos RELATIVOS à página: funcionam na raiz local e
   sob o prefixo /project-ecommerce/ do GitHub Pages.

   getAvaliacoes/getMencoesAbsa reproduzem no cliente filtros e paginação
   idênticos aos de servidor._avaliacoes/_mencoes_absa sobre os itens já
   projetados/exportados. recomendar() executa, em JavaScript, um porte
   fiel do algoritmo de recomendador/recomendacao.py sobre os agregados e
   evidências validadas exportados — equivalência validada por testes
   automatizados (Python × Node) em testes/test_exportacao_github_pages.py.
   O servidor Python continua disponível localmente com os mesmos dados. */
(function (global) {
  'use strict';

  var cache = {};

  function caminhoArquivo(nome) {
    var base = (typeof document !== 'undefined' && document.baseURI)
      ? document.baseURI : '';
    return base ? new URL('assets/data/' + nome, base).href
      : 'assets/data/' + nome;
  }

  function carregarJSON(nome) {
    if (cache[nome]) return cache[nome];
    var promessa = fetch(caminhoArquivo(nome), { headers: { Accept: 'application/json' } })
      .then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.json();
      })
      .then(function (envelope) {
        if (!envelope || typeof envelope !== 'object' || !('dados' in envelope)) {
          throw new Error('formato inesperado em ' + nome);
        }
        return envelope.dados;
      })
      .catch(function (erro) {
        delete cache[nome];
        throw new Error(
          'Não foi possível carregar os dados estáticos do projeto (' + nome +
          '). Verifique se a exportação foi publicada (assets/data/' + nome + '). ' +
          '(' + (erro && erro.message ? erro.message : 'erro desconhecido') + ')');
      });
    cache[nome] = promessa;
    return promessa;
  }

  function semAcento(texto) {
    return String(texto == null ? '' : texto).normalize('NFD')
      .replace(/[̀-ͯ]/g, '');
  }
  function normBusca(texto) {
    return semAcento(texto).toLowerCase().split(/\s+/).filter(Boolean).join(' ');
  }
  function parametrosDe(params) {
    if (!params) return {};
    if (typeof URLSearchParams !== 'undefined' && params instanceof URLSearchParams) {
      var obj = {};
      params.forEach(function (v, k) { obj[k] = v; });
      return obj;
    }
    return params;
  }
  function envelope(itens, pagina, porPagina) {
    var total = itens.length;
    var inicio = (pagina - 1) * porPagina;
    return {
      pagina: pagina, por_pagina: porPagina, total: total,
      total_paginas: total ? Math.ceil(total / porPagina) : 0,
      itens: itens.slice(inicio, inicio + porPagina),
    };
  }
  function paginacao(p) {
    var pagina = parseInt(p.pagina || '1', 10);
    var porPagina = parseInt(p.por_pagina || '25', 10);
    if (!Number.isFinite(pagina) || pagina < 1) throw new Error('pagina deve ser >= 1');
    if (!Number.isFinite(porPagina) || porPagina < 1 || porPagina > 50) {
      throw new Error('por_pagina deve estar entre 1 e 50');
    }
    return [pagina, porPagina];
  }

  var PLATAFORMAS = { amazon: 1, mercadolivre: 1 };
  var SENTIMENTOS = { positivo: 1, negativo: 1, neutro: 1, indeterminado: 1 };
  var VALIDADES = {
    texto_valido: 1, texto_potencialmente_util: 1, texto_muito_curto: 1,
    texto_vazio: 1, somente_emojis: 1,
  };
  var IDIOMAS = { pt: 1, es: 1, nao_identificado: 1 };
  var TIPOS = { explicita: 1, implicita: 1 };

  function filtrarAvaliacoes(itens, params) {
    var p = parametrosDe(params);
    var pag = paginacao(p);
    var nota = null;
    if (p.nota != null && p.nota !== '') {
      if (!/^[1-5](\.0)?$/.test(String(p.nota))) throw new Error('nota inválida (use 1 a 5)');
      nota = parseFloat(p.nota);
    }
    var apto = null;
    if (p.apto != null && p.apto !== '') {
      if (p.apto !== 'true' && p.apto !== 'false') throw new Error('apto deve ser true ou false');
      apto = p.apto === 'true';
    }
    var termo = normBusca(p.busca || '');
    var filtradas = itens.filter(function (r) {
      if (p.produto && r.produto_ref !== p.produto) return false;
      if (p.plataforma && r.plataforma !== p.plataforma) return false;
      if (nota !== null && r.nota !== nota) return false;
      if (p.validade && r.validade_comentario !== p.validade) return false;
      if (p.idioma && r.idioma !== p.idioma) return false;
      if (apto !== null && Boolean(r.apto_para_analise) !== apto) return false;
      if (p.sentimento && r.sentimento_geral !== p.sentimento) return false;
      if (termo && normBusca(r.comentario_limpo || '').indexOf(termo) < 0) return false;
      return true;
    });
    return envelope(filtradas, pag[0], pag[1]);
  }

  function filtrarMencoes(itens, params) {
    var p = parametrosDe(params);
    var pag = paginacao(p);
    var termo = normBusca(p.busca || '');
    var filtradas = itens.filter(function (item) {
      if (p.produto && item.produto_ref !== p.produto) return false;
      if (p.plataforma && item.plataforma !== p.plataforma) return false;
      if (p.aspecto && item.aspecto_canonico !== p.aspecto) return false;
      if (p.sentimento && item.sentimento !== p.sentimento) return false;
      if (p.tipo_mencao && item.tipo_mencao !== p.tipo_mencao) return false;
      if (termo && normBusca(item.trecho_evidencia || '').indexOf(termo) < 0) return false;
      return true;
    });
    return envelope(filtradas, pag[0], pag[1]);
  }

  /* ===================== recomendador (porte fiel) ===================== */
  function r6(x) { return Math.round(Number(x) * 1e6) / 1e6; }

  function normalizarAspecto(nome, aliases) {
    if (typeof nome !== 'string' || !nome.trim()) {
      throw new Error('aspecto invalido: ' + JSON.stringify(nome));
    }
    var base = semAcento(nome.trim().toLowerCase())
      .replace(/-/g, ' ').replace(/_/g, ' ')
      .split(/\s+/).filter(Boolean).join('_');
    return (aliases && aliases[base]) || base;
  }

  function validarPerfil(texto, rec) {
    var bruto = {};
    var validos = {};
    (rec.aspectos_validos || []).forEach(function (a) { validos[a] = true; });
    if (!String(texto).trim()) {
      throw new Error('perfil vazio: informe ao menos uma prioridade (ex.: camera=0.6)');
    }
    String(texto).split(',').forEach(function (parteBruta) {
      var parte = parteBruta.trim();
      if (!parte) return;
      var idx = parte.indexOf('=');
      if (idx < 0) throw new Error("item de perfil invalido (esperado aspecto=peso): '" + parte + "'");
      var canonico = normalizarAspecto(parte.slice(0, idx), rec.aliases_aspecto);
      if (canonico in bruto) throw new Error('aspecto duplicado no perfil: ' + canonico);
      bruto[canonico] = parte.slice(idx + 1).trim();
    });
    var pesos = {};
    Object.keys(bruto).forEach(function (canonico) {
      if (!(canonico in validos)) {
        throw new Error("aspecto inexistente: '" + canonico + "'; validos: " +
          (rec.aspectos_validos || []).slice().sort().join(', '));
      }
      var peso = Number(bruto[canonico]);
      if (!Number.isFinite(peso)) {
        throw new Error("peso nao numerico para '" + canonico + "': '" + bruto[canonico] + "'");
      }
      if (peso < 0) throw new Error("peso negativo para '" + canonico + "': " + peso);
      if (peso === 0) return;
      pesos[canonico] = peso;
    });
    var chaves = Object.keys(pesos).sort();
    if (!chaves.length) throw new Error('perfil vazio: nenhum peso positivo informado');
    var soma = chaves.reduce(function (acc, c) { return acc + pesos[c]; }, 0);
    var normalizado = {};
    chaves.forEach(function (c) { normalizado[c] = pesos[c] / soma; });
    return normalizado;
  }

  function nivelEvidencia(n, cfg) {
    if (n <= cfg.evidencia_insuficiente_max) return 'insuficiente';
    if (n <= cfg.evidencia_baixo_max) return 'baixo';
    if (n <= cfg.evidencia_medio_max) return 'medio';
    return 'alto';
  }

  function recomendarComDados(perfilTexto, rec, mencoesItens) {
    var cfg = rec.config;
    var perfil = validarPerfil(perfilTexto, rec);
    var declarados = rec.aspectos_por_produto || {};
    var agregados = rec.agregacao_por_produto || {};
    var catalogo = rec.catalogo || {};
    var evidenciasPorProduto = rec.evidencias_validadas || {};
    var mencoes = mencoesItens || [];

    function agregadoPadrao() {
      return {
        n_pos: 0, n_neg: 0, n_neutro_com_evidencia: 0, n_sem_opiniao: 0,
        n_indeterminado: 0, total_mencoes: 0, n_evidencias_polaridade: 0,
        polaridade_bruta: null, polaridade_ajustada: null,
        cobertura_aspecto: null, nivel_evidencia: nivelEvidencia(0, cfg),
        confiabilidade_evidencia: 0,
      };
    }

    var produtos = Array.from(new Set(
      Object.keys(agregados).concat(Object.keys(catalogo)))).sort();
    var fichas = {}, interinos = {};

    produtos.forEach(function (produto) {
      var info = catalogo[produto] || {};
      var categoria = info.categoria || 'desconhecida';
      var aspectos = agregados[produto] || {};
      var declaradosProd = declarados[produto];

      var detalhe = {}, naoAplicaveis = [], semPolaridade = [], comPolaridade = [];
      var numerador = 0, denominador = 0, cobertura = 0;
      var coberturaNum = 0, pesoAplicavel = 0;
      var polPorAspecto = {}, idsConsiderados = {};

      Object.keys(perfil).sort().forEach(function (canonico) {
        var peso = perfil[canonico];
        var aplicavel = !declaradosProd || declaradosProd.indexOf(canonico) >= 0;
        var agg = aspectos[canonico] || agregadoPadrao();
        var polaridade = agg.polaridade_ajustada;
        var situacao;
        if (!aplicavel) { situacao = 'nao_aplicavel'; naoAplicaveis.push(canonico); }
        else if (polaridade == null) {
          situacao = agg.total_mencoes === 0 ? 'sem_mencoes' : 'sem_polaridade';
          semPolaridade.push(canonico);
        } else { situacao = 'com_polaridade'; comPolaridade.push(canonico); }
        detalhe[canonico] = {
          peso: r6(peso), aplicavel: aplicavel, situacao: situacao,
          n_pos: agg.n_pos, n_neg: agg.n_neg,
          n_neutro_com_evidencia: agg.n_neutro_com_evidencia,
          n_sem_opiniao: agg.n_sem_opiniao, n_indeterminado: agg.n_indeterminado,
          polaridade_bruta: agg.polaridade_bruta,
          polaridade_ajustada: polaridade,
          cobertura_aspecto: agg.cobertura_aspecto,
          nivel_evidencia: agg.nivel_evidencia,
          confiabilidade_evidencia: agg.confiabilidade_evidencia,
        };
        if (aplicavel) pesoAplicavel += peso;
        if (polaridade == null || !aplicavel) return;
        cobertura += peso; coberturaNum += peso;
        polPorAspecto[canonico] = Number(polaridade);
        numerador += peso * agg.confiabilidade_evidencia * polaridade;
        denominador += peso * agg.confiabilidade_evidencia;
        mencoes.forEach(function (m) {
          if (m.produto_ref === produto && m.aspecto_canonico === canonico &&
              (m.sentimento === 'positivo' || m.sentimento === 'negativo') &&
              m.id_registro) idsConsiderados[m.id_registro] = true;
        });
      });

      var coberturaAplicaveis = pesoAplicavel > 0
        ? r6(coberturaNum / pesoAplicavel) : null;
      var perfilIncompativel = pesoAplicavel === 0;
      var score = denominador > 0 ? r6(numerador / denominador) : null;
      if (score !== null) score = Math.max(-1, Math.min(1, score));

      var nEvid = 0;
      Object.keys(detalhe).forEach(function (a) {
        if (detalhe[a].aplicavel) nEvid += detalhe[a].n_pos + detalhe[a].n_neg;
      });
      var suficiente = !perfilIncompativel && coberturaAplicaveis !== null &&
        coberturaAplicaveis >= cfg.limiar_cobertura_prioridades &&
        nEvid > cfg.evidencia_insuficiente_max;
      var nivelGeral = nivelEvidencia(nEvid, cfg);

      var favoraveis = [], desfavoraveis = [];
      Object.keys(perfil).sort().forEach(function (canonico) {
        var d = detalhe[canonico];
        if (!d.aplicavel || d.polaridade_ajustada == null || d.polaridade_ajustada === 0) return;
        var sentimento = d.polaridade_ajustada > 0 ? 'positivo' : 'negativo';
        var pacote = (((evidenciasPorProduto[produto] || {})[canonico] || {})[sentimento]) || { evidencias: [], qtd_evidencias_rejeitadas: 0 };
        var item = {
          aspecto: canonico, polaridade_ajustada: d.polaridade_ajustada,
          n_pos: d.n_pos, n_neg: d.n_neg, nivel_evidencia: d.nivel_evidencia,
          evidencia_validada: (pacote.evidencias || []).length > 0,
          qtd_evidencias_rejeitadas: pacote.qtd_evidencias_rejeitadas || 0,
          evidencias: pacote.evidencias || [],
        };
        (sentimento === 'positivo' ? favoraveis : desfavoraveis).push(item);
      });

      var justificativa;
      if (perfilIncompativel) {
        justificativa = 'Nenhuma prioridade do perfil e aplicavel a este produto (' +
          naoAplicaveis.join(', ') +
          '): perfil incompativel com a categoria; o produto nao e penalizado nem recomendado.';
      } else if (score === null || !suficiente) {
        justificativa = 'Cobertura das prioridades APLICAVEIS ' +
          (coberturaAplicaveis || 0).toFixed(2) + ' abaixo do limiar ' +
          cfg.limiar_cobertura_prioridades.toFixed(2) +
          ' (ou sem polaridade): dados insuficientes para recomendar este produto neste perfil. ' +
          'Aspectos nao aplicaveis (excluidos, sem penalidade): ' +
          (naoAplicaveis.join(', ') || 'nenhum') +
          '; aplicaveis sem polaridade: ' + (semPolaridade.join(', ') || 'nenhum') + '.';
      } else {
        var favTxt = favoraveis.map(function (f) { return f.aspecto; }).join(', ')
          || 'nenhum aspecto prioritario positivo';
        var desfTxt = desfavoraveis.map(function (f) { return f.aspecto; }).join(', ')
          || 'nenhum aspecto prioritario negativo';
        justificativa = 'Score ' + score.toFixed(3) +
          ' (pontuacao relativa do metodo: media ponderada das polaridades ajustadas das prioridades ' +
          'aplicaveis, k=' + String(cfg.k_encolhimento) +
          '; NAO e probabilidade de satisfacao) com cobertura aplicavel ' +
          (coberturaAplicaveis).toFixed(2) +
          '; aspectos favoraveis: ' + favTxt + '; desfavoraveis: ' + desfTxt +
          '; nivel de evidencia das prioridades: ' + nivelGeral + ' (' + nEvid +
          ' mencoes com polaridade).';
      }

      interinos[produto] = { polPorAspecto: polPorAspecto };
      fichas[produto] = {
        produto_ref: produto,
        nome: info.nome_logico || info.nome || produto,
        categoria: categoria,
        status: perfilIncompativel ? 'perfil_incompativel'
          : (suficiente && score !== null ? 'elegivel' : 'dados_insuficientes'),
        rank_na_categoria: null,
        score_principal: score,
        cobertura_prioridades: r6(cobertura),
        cobertura_prioridades_aplicaveis: coberturaAplicaveis,
        peso_total_aplicavel: r6(pesoAplicavel),
        aspectos_nao_aplicaveis: naoAplicaveis,
        aspectos_aplicaveis_sem_polaridade: semPolaridade,
        aspectos_aplicaveis_com_polaridade: comPolaridade,
        similaridade_cosseno: null,
        cosseno_detalhe: { dimensao: 0, aspectos: [], motivo: null },
        nivel_evidencia: nivelGeral,
        qtd_avaliacoes_consideradas: Object.keys(idsConsiderados).length,
        qtd_evidencias_prioridades: nEvid,
        detalhe_prioridades: detalhe,
        aspectos_favoraveis: favoraveis,
        aspectos_desfavoraveis: desfavoraveis,
        justificativa: justificativa,
      };
    });

    /* cosseno sobre dimensões comuns da categoria (como no Python) */
    var porCategoriaMembros = {};
    Object.keys(fichas).sort().forEach(function (p) {
      (porCategoriaMembros[fichas[p].categoria] =
        porCategoriaMembros[fichas[p].categoria] || []).push(p);
    });
    Object.keys(porCategoriaMembros).forEach(function (categoria) {
      var membros = porCategoriaMembros[categoria];
      var conjuntos = membros
        .map(function (p) { return Object.keys(interinos[p].polPorAspecto); })
        .filter(function (c) { return c.length; });
      var comum = conjuntos.length
        ? conjuntos.reduce(function (acc, c) {
            return acc.filter(function (a) { return c.indexOf(a) >= 0; });
          }, conjuntos[0].slice()).sort() : [];
      membros.forEach(function (produto) {
        var ficha = fichas[produto];
        if (comum.length < 2) {
          ficha.cosseno_detalhe = {
            dimensao: comum.length, aspectos: comum,
            motivo: comum.length ? 'dimensao_comum_insuficiente_menor_que_2'
              : 'sem_aspectos_comuns_com_polaridade',
          };
          return;
        }
        function l2(v) {
          var norma = Math.sqrt(v.reduce(function (a, x) { return a + x * x; }, 0));
          return norma === 0 ? null : v.map(function (x) { return x / norma; });
        }
        var pol = interinos[produto].polPorAspecto;
        var vp = l2(comum.map(function (a) { return pol[a]; }));
        var vu = l2(comum.map(function (a) { return Number(perfil[a]); }));
        var valor = (vp && vu)
          ? r6(vp.reduce(function (acc, x, i) { return acc + x * vu[i]; }, 0)) : null;
        ficha.similaridade_cosseno = valor;
        ficha.cosseno_detalhe = {
          dimensao: comum.length, aspectos: comum,
          motivo: valor !== null ? null : 'vetor_produto_de_norma_zero',
        };
      });
    });

    var porCategoria = {};
    Object.keys(porCategoriaMembros).sort().forEach(function (categoria) {
      var membros = porCategoriaMembros[categoria].map(function (p) { return fichas[p]; });
      var unico = membros.length === 1;
      var elegiveis = membros.filter(function (f) { return f.status === 'elegivel'; });
      elegiveis.sort(function (a, b) {
        var sa = -(a.score_principal || 0), sb = -(b.score_principal || 0);
        if (sa !== sb) return sa - sb;
        var ca = -(a.similaridade_cosseno != null ? a.similaridade_cosseno : -Infinity);
        var cb = -(b.similaridade_cosseno != null ? b.similaridade_cosseno : -Infinity);
        if (ca !== cb) return ca - cb;
        if (a.qtd_evidencias_prioridades !== b.qtd_evidencias_prioridades) {
          return b.qtd_evidencias_prioridades - a.qtd_evidencias_prioridades;
        }
        return a.produto_ref < b.produto_ref ? -1 : 1;
      });
      var ranking = [], recomendacao = null;
      if (!unico) {
        ranking = elegiveis.map(function (f) { return f.produto_ref; });
        elegiveis.forEach(function (f, i) { f.rank_na_categoria = i + 1; });
        recomendacao = ranking.length ? ranking[0] : null;
      }
      porCategoria[categoria] = {
        produto_unico: unico,
        ranking: ranking,
        recomendacao: recomendacao,
        produtos_insuficientes: membros.filter(function (f) {
          return f.status === 'dados_insuficientes';
        }).map(function (f) { return f.produto_ref; }).sort(),
        produtos_perfil_incompativel: membros.filter(function (f) {
          return f.status === 'perfil_incompativel';
        }).map(function (f) { return f.produto_ref; }).sort(),
        observacao: unico
          ? 'Categoria com um unico produto: ficha de analise, sem ranking.'
          : 'Ranking somente entre elegiveis (cobertura aplicavel >= limiar e score nao nulo); insuficientes nao sao os piores produtos e perfis incompativeis nao sao penalizados.',
        produtos: membros,
      };
    });

    var parametros = rec.parametros || {};
    return {
      perfil_normalizado: perfil,
      interpretacao_score: parametros.interpretacao_score,
      parametros: {
        k_encolhimento: parametros.k_encolhimento,
        limiar_cobertura_prioridades: parametros.limiar_cobertura_prioridades,
        formula_polaridade_ajustada: parametros.formula_polaridade_ajustada,
        formula_score: parametros.formula_score,
        nota_cosseno: parametros.nota_cosseno,
      },
      por_categoria: porCategoria,
    };
  }

  var api = {
    carregarJSON: carregarJSON,
    getResumo: function () { return carregarJSON('resumo.json'); },
    getProdutos: function () { return carregarJSON('produtos.json'); },
    getRelatorio: function (nome) { return carregarJSON('relatorio_' + nome + '.json'); },
    getAvaliacoes: function (params) {
      return carregarJSON('avaliacoes.json').then(function (dados) {
        return filtrarAvaliacoes(dados.itens || [], params);
      });
    },
    getMencoesAbsa: function (params) {
      return carregarJSON('mencoes_absa.json').then(function (dados) {
        return filtrarMencoes(dados.itens || [], params);
      });
    },
    recomendar: function (perfilTexto) {
      return Promise.all([carregarJSON('recomendador.json'),
        carregarJSON('mencoes_absa.json')]).then(function (pares) {
        return recomendarComDados(perfilTexto, pares[0], pares[1].itens || []);
      });
    },
    /* funções puras exportadas para testes de equivalência (Node) */
    filtrarAvaliacoes: filtrarAvaliacoes,
    filtrarMencoes: filtrarMencoes,
    recomendarComDados: recomendarComDados,
    validarPerfil: validarPerfil,
    normBusca: normBusca,
  };

  global.DadosPublicos = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
