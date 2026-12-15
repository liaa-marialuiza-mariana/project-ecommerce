/* LIAA — recomendacao.js (R8): configura o perfil na interface e chama
   GET /api/recomendador, que executa o módulo Python existente sem que
   nenhuma lógica de recomendação seja duplicada em JavaScript.
   A normalização exibida é apenas pré-visualização; o servidor recalcula
   e valida tudo com `validar_perfil`/`recomendar` reais. */
(function () {
  'use strict';

  function $(id) { return document.getElementById(id); }

  var DESCRICOES = {
    camera: 'Qualidade de fotos, vídeos e zoom',
    bateria: 'Duração, autonomia e carregamento',
    desempenho: 'Velocidade, fluidez e travamentos',
    tela: 'Tela, brilho e resolução',
    design: 'Aparência, formato e acabamento',
    preco: 'Preço, custo-benefício e valor',
    armazenamento: 'Espaço e memória de armazenamento',
    sistema: 'Sistema operacional e atualizações',
    audio: 'Áudio e alto-falantes do aparelho',
    conectividade: 'Bluetooth, Wi-Fi, sinal e conexões',
    aquecimento: 'Aquecimento durante o uso',
    construcao: 'Materiais, resistência e montagem',
    qualidade_som: 'Qualidade sonora e graves no fone',
    conforto: 'Conforto e encaixe no ouvido/cabeça',
    microfone: 'Microfone e chamadas',
    isolamento: 'Isolamento de ruído externo (ANC)',
    teclado: 'Teclado e digitação',
    touchpad: 'Touchpad/trackpad',
    ram: 'Memória RAM',
    temperatura: 'Temperatura e ventilação',
  };

  var estado = { token: 0, controlador: null, ultimoResultado: null };

  function formatar(valor, casas) {
    if (valor == null || !Number.isFinite(Number(valor))) return '—';
    return (100 * Number(valor)).toFixed(casas == null ? 1 : casas)
      .replace('.', ',') + '%';
  }

  function numero(valor) {
    var n = Number(valor);
    return Number.isFinite(n) ? n : null;
  }

  function rotuloAspecto(canonico, rotulos) {
    if (rotulos && rotulos[canonico]) return rotulos[canonico];
    return canonico.replace(/_/g, ' ');
  }

  /* ===================== perfil configurável ===================== */
  function atualizarPrevia() {
    var soma = 0;
    var linhas = document.querySelectorAll('.perfil-linha');
    linhas.forEach(function (linha) {
      if (linha.querySelector('input[type="checkbox"]').checked) {
        soma += Number(linha.querySelector('input[type="range"]').value) || 0;
      }
    });
    linhas.forEach(function (linha) {
      var ligado = linha.querySelector('input[type="checkbox"]').checked;
      var peso = Number(linha.querySelector('input[type="range"]').value) || 0;
      var previa = linha.querySelector('.peso-normalizado');
      previa.textContent = !ligado
        ? 'desativado'
        : (soma > 0 ? formatar(peso / soma * 1, 1).replace('%', '% do perfil') : '—');
      linha.querySelectorAll('input').forEach(function (input) {
        if (input.type !== 'checkbox') input.disabled = !ligado;
      });
    });
    var aviso = $('perfil-aviso');
    aviso.textContent = soma > 0
      ? 'Pesos relativos serão normalizados pelo servidor (soma 1).'
      : 'Ative ao menos um aspecto com peso maior que zero.';
  }

  function montarControles(aspectos, rotulos) {
    var container = $('perfil-aspectos');
    container.textContent = '';
    aspectos.forEach(function (canonico) {
      var linha = document.createElement('div');
      linha.className = 'perfil-linha';
      linha.dataset.aspecto = canonico;

      var chk = document.createElement('input');
      chk.type = 'checkbox';
      chk.id = 'perfil-ativar-' + canonico;
      if (canonico === 'camera' || canonico === 'bateria') chk.checked = true;

      var rotulo = document.createElement('label');
      rotulo.htmlFor = chk.id;
      rotulo.className = 'perfil-nome';
      rotulo.textContent = rotuloAspecto(canonico, rotulos);

      var faixa = document.createElement('input');
      faixa.type = 'range';
      faixa.min = '0';
      faixa.max = '100';
      faixa.value = canonico === 'camera' ? '60' : canonico === 'bateria' ? '40' : '50';
      faixa.setAttribute('aria-label', 'Peso de ' + rotuloAspecto(canonico, rotulos));

      var numero = document.createElement('input');
      numero.type = 'number';
      numero.min = '0';
      numero.max = '100';
      numero.value = faixa.value;
      numero.setAttribute('aria-label', 'Peso numérico de ' + rotuloAspecto(canonico, rotulos));
      numero.className = 'peso-numero';

      faixa.addEventListener('input', function () {
        numero.value = faixa.value;
        atualizarPrevia();
      });
      numero.addEventListener('input', function () {
        var valor = Math.max(0, Math.min(100, Number(numero.value) || 0));
        faixa.value = String(valor);
        atualizarPrevia();
      });
      chk.addEventListener('change', atualizarPrevia);

      var desc = document.createElement('p');
      desc.className = 'grafico-nota perfil-desc';
      desc.textContent = DESCRICOES[canonico] || 'Opiniões dos consumidores sobre este aspecto.';

      var previa = document.createElement('span');
      previa.className = 'peso-normalizado';

      linha.appendChild(chk);
      linha.appendChild(rotulo);
      linha.appendChild(faixa);
      linha.appendChild(numero);
      linha.appendChild(desc);
      linha.appendChild(previa);
      container.appendChild(linha);
    });
    atualizarPrevia();
  }

  function restaurarPadrao() {
    document.querySelectorAll('.perfil-linha').forEach(function (linha) {
      var aspecto = linha.dataset.aspecto;
      var chk = linha.querySelector('input[type="checkbox"]');
      var faixa = linha.querySelector('input[type="range"]');
      var numero = linha.querySelector('.peso-numero');
      chk.checked = aspecto === 'camera' || aspecto === 'bateria';
      faixa.value = aspecto === 'camera' ? '60' : aspecto === 'bateria' ? '40' : '50';
      numero.value = faixa.value;
    });
    atualizarPrevia();
  }

  function perfilSelecionado() {
    var partes = [];
    document.querySelectorAll('.perfil-linha').forEach(function (linha) {
      if (!linha.querySelector('input[type="checkbox"]').checked) return;
      var peso = Number(linha.querySelector('input[type="range"]').value) || 0;
      if (peso > 0) partes.push(linha.dataset.aspecto + '=' + peso);
    });
    return partes.join(',');
  }

  /* ===================== renderização dos resultados ===================== */
  function elemento(tag, classe, texto) {
    var el = document.createElement(tag);
    if (classe) el.className = classe;
    if (texto != null) el.textContent = texto;
    return el;
  }

  function barraScore(score) {
    var wrap = elemento('div', 'score-barra');
    var preenchimento = elemento('div', 'score-preenchimento');
    var pct = score == null ? 0 : Math.max(0, Math.min(100, (Number(score) + 1) / 2 * 100));
    preenchimento.style.width = pct + '%';
    wrap.appendChild(preenchimento);
    return wrap;
  }

  function cartaoEvidencia(item, aspecto) {
    var card = elemento('article', 'card evidencia-card');
    var cabeca = elemento('div', 'evidencia-cabeca');
    cabeca.appendChild(elemento('h4', null, aspecto));
    var selo = elemento('span', 'chip chip-sentimento chip-' +
      (item.sentimento === 'negativo' ? 'negativo' : 'positivo'),
      item.sentimento);
    cabeca.appendChild(selo);
    card.appendChild(cabeca);
    var trecho = elemento('blockquote', 'evidencia-trecho',
      item.trecho ? '“' + item.trecho + '”' : '(trecho indisponível na projeção)');
    card.appendChild(trecho);
    var meta = elemento('p', 'grafico-nota',
      'Avaliação: ' + (item.id_registro || '—') +
      (item.termos_evidencia && item.termos_evidencia.length
        ? ' · Termos: ' + item.termos_evidencia.join(', ')
        : ''));
    card.appendChild(meta);
    return card;
  }

  function cartaoProduto(ficha, categoria) {
    var card = elemento('article', 'card produto-card');
    var titulo = elemento('h3', null,
      (ficha.rank_na_categoria ? '#' + ficha.rank_na_categoria + ' · ' : '') +
      (ficha.nome || ficha.produto_ref));
    card.appendChild(titulo);
    card.appendChild(elemento('p', 'grafico-nota',
      'Referência: ' + ficha.produto_ref + ' · Categoria: ' + categoria +
      ' · Status: ' + ficha.status));
    if (ficha.score_principal != null) {
      card.appendChild(elemento('div', 'kpi-valor produto-score',
        Number(ficha.score_principal).toFixed(3).replace('.', ',')));
      card.appendChild(barraScore(ficha.score_principal));
    }
    var resumo = elemento('p', 'grafico-nota',
      'Cobertura aplicável: ' +
        (ficha.cobertura_prioridades_aplicaveis == null
          ? '—' : formatar(ficha.cobertura_prioridades_aplicaveis)) +
      ' · Evidências nas prioridades: ' + (ficha.qtd_evidencias_prioridades || 0) +
      ' · Nível de evidência: ' + (ficha.nivel_evidencia || '—') +
      (ficha.similaridade_cosseno != null
        ? ' · Cosseno (desempate): ' + Number(ficha.similaridade_cosseno).toFixed(3).replace('.', ',')
        : ' · Cosseno: não calculado (' +
          (((ficha.cosseno_detalhe || {}).motivo) || 'dimensões comuns insuficientes') + ')'));
    card.appendChild(resumo);

    /* Detalhe por aspecto prioritário */
    var tabelaWrap = elemento('div', 'tabela-responsiva');
    var tabela = elemento('table', 'tabela');
    var thead = document.createElement('thead');
    var trHead = document.createElement('tr');
    ['Aspecto', 'Peso', 'Polaridade ajustada', 'Pos/Neg', 'Confiabilidade', 'Situação']
      .forEach(function (nome) {
        var th = document.createElement('th');
        th.scope = 'col';
        th.textContent = nome;
        trHead.appendChild(th);
      });
    thead.appendChild(trHead);
    tabela.appendChild(thead);
    var corpo = document.createElement('tbody');
    Object.keys(ficha.detalhe_prioridades || {}).sort().forEach(function (aspecto) {
      var d = ficha.detalhe_prioridades[aspecto];
      var tr = document.createElement('tr');
      [
        aspecto,
        d.peso == null ? '—' : formatar(d.peso),
        d.polaridade_ajustada == null ? '— (sem polaridade)' : String(d.polaridade_ajustada),
        (d.n_pos || 0) + '/' + (d.n_neg || 0),
        d.confiabilidade_evidencia == null ? '—' : formatar(d.confiabilidade_evidencia),
        d.situacao || (d.aplicavel ? 'sem polaridade' : 'não aplicável'),
      ].forEach(function (valor) {
        var td = document.createElement('td');
        td.textContent = String(valor);
        tr.appendChild(td);
      });
      corpo.appendChild(tr);
    });
    tabela.appendChild(corpo);
    tabelaWrap.appendChild(tabela);
    card.appendChild(tabelaWrap);

    /* Evidências validadas (favoráveis e desfavoráveis) */
    ['aspectos_favoraveis', 'aspectos_desfavoraveis'].forEach(function (chave) {
      (ficha[chave] || []).forEach(function (itemAspecto) {
        var rotuloGrupo = elemento('h4', null,
          (chave === 'aspectos_favoraveis' ? 'Favorável: ' : 'Desfavorável: ') +
          itemAspecto.aspecto + ' — ' +
          (itemAspecto.evidencia_validada
            ? 'evidências validadas'
            : 'sem evidência validada para exibição') +
          (itemAspecto.qtd_evidencias_rejeitadas
            ? ' (' + itemAspecto.qtd_evidencias_rejeitadas + ' rejeitada(s) pela validação, não usadas)'
            : ''));
        card.appendChild(rotuloGrupo);
        (itemAspecto.evidencias || []).forEach(function (ev) {
          card.appendChild(cartaoEvidencia(ev, itemAspecto.aspecto));
        });
        if (!(itemAspecto.evidencias || []).length) {
          card.appendChild(elemento('p', 'grafico-nota',
            'Nenhuma evidência validada disponível para justificar este aspecto.'));
        }
      });
    });

    if (ficha.aspectos_nao_aplicaveis && ficha.aspectos_nao_aplicaveis.length) {
      card.appendChild(elemento('p', 'grafico-nota',
        'Aspectos não aplicáveis a este produto (sem penalidade): ' +
        ficha.aspectos_nao_aplicaveis.join(', ') + '.'));
    }
    if (ficha.aspectos_aplicaveis_sem_polaridade &&
        ficha.aspectos_aplicaveis_sem_polaridade.length) {
      card.appendChild(elemento('p', 'grafico-nota',
        'Aspectos aplicáveis sem evidência de polaridade: ' +
        ficha.aspectos_aplicaveis_sem_polaridade.join(', ') + '.'));
    }
    card.appendChild(elemento('p', 'justificativa-produto', ficha.justificativa || ''));
    return card;
  }

  function renderizar(resultado) {
    estado.ultimoResultado = resultado;
    var container = $('resultados-recomendacao');
    container.textContent = '';
    $('recomendacao-erro').hidden = true;
    var perfilTxt = Object.keys(resultado.perfil_normalizado || {})
      .map(function (a) { return a + '=' + formatar(resultado.perfil_normalizado[a]); })
      .join(' · ');
    $('perfil-aplicado').textContent = 'Perfil normalizado aplicado: ' + perfilTxt;

    var filtroCategoria = $('rec-categoria').value;
    var algumElegivel = false;
    Object.keys(resultado.por_categoria || {}).sort().forEach(function (categoria) {
      if (filtroCategoria && filtroCategoria !== categoria) return;
      var grupo = resultado.por_categoria[categoria];
      var secao = elemento('section', 'categoria-bloco');
      secao.appendChild(elemento('h3', null,
        categoria + (grupo.produto_unico ? ' — produto único (apenas ficha, sem ranking)' : '')));
      if (grupo.recomendacao) {
        algumElegivel = true;
        secao.appendChild(elemento('p', 'grafico-nota',
          'Produto recomendado nesta categoria: ' + grupo.recomendacao +
          ' (maior score entre os elegíveis; o cosseno atua apenas como desempate).'));
      }
      var elegiveis = (grupo.produtos || []).filter(function (f) {
        return f.status === 'elegivel';
      });
      var inelegiveis = (grupo.produtos || []).filter(function (f) {
        return f.status !== 'elegivel';
      });
      if (elegiveis.length) {
        secao.appendChild(elemento('h4', null, 'Produtos elegíveis'));
        elegiveis.forEach(function (ficha) {
          secao.appendChild(cartaoProduto(ficha, categoria));
        });
      }
      if (inelegiveis.length) {
        secao.appendChild(elemento('h4', null,
          'Produtos não elegíveis neste perfil (não são os “piores” — faltam critérios)'));
        inelegiveis.forEach(function (ficha) {
          secao.appendChild(cartaoProduto(ficha, categoria));
        });
      }
      container.appendChild(secao);
    });
    var aviso = $('nenhum-elegivel');
    aviso.hidden = algumElegivel || !!filtroCategoria;
    if (!filtroCategoria && !algumElegivel) {
      aviso.hidden = false;
    }
  }

  function executar() {
    var perfil = perfilSelecionado();
    var erroEl = $('recomendacao-erro');
    if (!perfil) {
      erroEl.hidden = false;
      $('recomendacao-erro-msg').textContent =
        'Ative ao menos um aspecto com peso maior que zero antes de executar.';
      return;
    }
    var token = ++estado.token;
    if (estado.controlador) estado.controlador.abort();
    if (window.AbortController) estado.controlador = new AbortController();
    var botao = $('btn-executar');
    botao.disabled = true;
    botao.textContent = 'Calculando…';
    $('resultados-recomendacao').textContent = 'Calculando com o módulo Python existente…';
    $('perfil-aplicado').textContent = '';
    var opcoes = { headers: { Accept: 'application/json' } };
    if (estado.controlador) opcoes.signal = estado.controlador.signal;
    fetch('/api/recomendador?perfil=' + encodeURIComponent(perfil), opcoes)
      .then(function (resp) {
        return resp.json().then(function (dados) {
          if (!resp.ok) {
            var msg = (dados && dados.erro) || ('HTTP ' + resp.status);
            throw new Error(msg);
          }
          return dados;
        });
      })
      .then(function (dados) {
        if (token !== estado.token) return;
        renderizar(dados);
      })
      .catch(function (erro) {
        if (token !== estado.token || (erro && erro.name === 'AbortError')) return;
        erroEl.hidden = false;
        $('recomendacao-erro-msg').textContent =
          'Não foi possível concluir a recomendação: ' +
          (erro && erro.message ? erro.message : 'erro desconhecido') +
          ' Verifique o perfil e tente novamente.';
        $('resultados-recomendacao').textContent = '';
      })
      .then(function () {
        botao.disabled = false;
        botao.textContent = 'Executar recomendação';
      });
  }

  function popularCategorias() {
    var seletor = $('rec-categoria');
    ['smartphone', 'fone_de_ouvido', 'notebook'].forEach(function (cat) {
      var opcao = document.createElement('option');
      opcao.value = cat;
      opcao.textContent = cat;
      seletor.appendChild(opcao);
    });
    seletor.addEventListener('change', function () {
      if (estado.ultimoResultado) renderizar(estado.ultimoResultado);
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    popularCategorias();
    fetch('/api/relatorio/absa', { headers: { Accept: 'application/json' } })
      .then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.json();
      })
      .then(function (rel) {
        var parametros = rel.parametros || {};
        var declarados = {};
        Object.values(parametros.aspectos_por_produto || {}).forEach(function (itens) {
          (itens || []).forEach(function (nome) { declarados[nome] = true; });
        });
        var rotulos = {};
        Object.keys(rel.por_aspecto || {}).forEach(function (nome) {
          rotulos[nome] = rel.por_aspecto[nome].rotulo || nome;
          declarados[nome] = true;
        });
        montarControles(Object.keys(declarados).sort(), rotulos);
      })
      .catch(function () {
        $('perfil-aspectos').textContent =
          'Não foi possível carregar a lista de aspectos (/api/relatorio/absa). Verifique se o servidor local está em execução.';
      });
    $('btn-executar').addEventListener('click', executar);
    $('btn-restaurar').addEventListener('click', restaurarPadrao);
  });
})();
