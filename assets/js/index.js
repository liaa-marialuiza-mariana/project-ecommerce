    (function () {
      'use strict';
      var $ = function (s, r) { return (r || document).querySelector(s) };
      var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)) };
      var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e }
      function plural(n, s, p) { return n + ' ' + (n === 1 ? s : p) }

      /* ============ barra de leitura, menu e destaque do link atual ============ */
      var bar = $('#bar');
      function onScroll() {
        var h = document.documentElement, max = h.scrollHeight - h.clientHeight;
        bar.style.transform = 'scaleX(' + (max > 0 ? Math.min(1, h.scrollTop / max) : 0) + ')';
      }
      window.addEventListener('scroll', onScroll, { passive: true }); onScroll();

      var menuBtn = $('#menuBtn'), nav = $('#nav');
      menuBtn.addEventListener('click', function () {
        var open = nav.classList.toggle('open');
        menuBtn.setAttribute('aria-expanded', open);
        menuBtn.setAttribute('aria-label', open ? 'Fechar menu' : 'Abrir menu');
      });
      $$('a', nav).forEach(function (a) { a.addEventListener('click', function () { nav.classList.remove('open'); menuBtn.setAttribute('aria-expanded', 'false') }) });

      var links = $$('.nav a[href^="#"]');
      if ('IntersectionObserver' in window) {
        var spy = new IntersectionObserver(function (es) {
          es.forEach(function (e) {
            if (e.isIntersecting) { links.forEach(function (a) { a.setAttribute('aria-current', a.getAttribute('href') === '#' + e.target.id) }) }
          });
        }, { rootMargin: '-40% 0px -55% 0px' });
        links.forEach(function (a) { var s = $(a.getAttribute('href')); if (s) spy.observe(s) });
      }

      /* ============ abas acessíveis ============ */
      function tabs(list, onSelect) {
        var items = $$('[role=tab]', list);
        function select(i, focus) {
          items.forEach(function (t, j) { var on = i === j; t.setAttribute('aria-selected', on); t.tabIndex = on ? 0 : -1 });
          if (focus) items[i].focus();
          onSelect(i, items[i]);
        }
        items.forEach(function (t, i) {
          t.addEventListener('click', function () { select(i) });
          t.addEventListener('keydown', function (e) {
            var k = e.key, n = null;
            if (k === 'ArrowRight' || k === 'ArrowDown') n = (i + 1) % items.length;
            else if (k === 'ArrowLeft' || k === 'ArrowUp') n = (i - 1 + items.length) % items.length;
            else if (k === 'Home') n = 0; else if (k === 'End') n = items.length - 1;
            if (n !== null) { e.preventDefault(); select(n, true) }
          });
        });
        select(0);
        return select;
      }

      /* ============ DEMONSTRAÇÃO: aspectos em uma avaliação ============ */
      var norm = function (s) { return s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '') };
      var set = function (a) { var o = {}; a.split(' ').forEach(function (w) { o[w] = 1 }); return o };
      var ASPECTS = {
        preco: { label: 'Preço', kw: set('preco caro cara barato barata custo valor promocao desconto compensa pagar pagou pago') },
        desempenho: { label: 'Desempenho', kw: set('desempenho performance processador velocidade jogos jogo trava travando travamento esquenta aquece lento lenta fluido fluida fluidez memoria') },
        bateria: { label: 'Bateria', kw: set('bateria carga carrega carregamento autonomia descarrega') },
        design: { label: 'Design', kw: set('design tela visual bonito bonita lindo linda cor cores acabamento bordas leve pesado tamanho material') }
      };
      var ORDER = ['preco', 'desempenho', 'bateria', 'design'];
      var POS = set('bom boa otimo otima excelente rapido rapida fluido fluida bonito bonita lindo linda perfeito perfeita recomendo adorei amei maravilhoso maravilhosa melhor incrivel barato barata leve top satisfeito satisfeita compensa');
      var NEG = set('ruim pessimo pessima lento lenta caro cara trava travando fraco fraca decepcionou decepcionante horrivel esquenta aquece descarrega problema defeito fragil pesado');
      var NEGATORS = set('nao nunca nem jamais');
      var PHRASES = [['vale a pena', 1], ['vale cada centavo', 1], ['dura o dia todo', 1], ['dura bastante', 1], ['bom custo', 1],
      ['nao compensa', -1], ['nao vale', -1], ['descarrega rapido', -1], ['acaba rapido', -1], ['nao dura', -1], ['caro demais', -1], ['nao recomendo', -1]];

      function analyzeSeg(raw) {
        var n = norm(raw);
        if (/\b(chegou|frete|embalagem|correios)\b/.test(n)) return null;
        var toks = n.match(/[a-z0-9]+/g) || [];
        var aspects = ORDER.filter(function (k) { return toks.some(function (t) { return ASPECTS[k].kw[t] }) });
        if (!aspects.length) return null;
        var t = ' ' + toks.join(' ') + ' ', s = 0;
        PHRASES.forEach(function (p) { var q = ' ' + p[0] + ' '; if (t.indexOf(q) > -1) { s += p[1]; t = t.replace(q, ' ') } });
        var w = t.trim().split(/\s+/);
        w.forEach(function (x, i) {
          var v = POS[x] ? 1 : NEG[x] ? -1 : 0; if (!v) return;
          var neg = w.slice(Math.max(0, i - 2), i).some(function (y) { return NEGATORS[y] });
          s += neg ? -v : v;
        });
        return { aspects: aspects, score: s };
      }
      function splitText(text) {
        var re = /[.!?;,\n]+|\s+(?:mas|porém|porem|e)\s+/gi, parts = [], last = 0, m;
        while ((m = re.exec(text))) {
          if (m.index > last) parts.push({ t: text.slice(last, m.index), seg: true });
          parts.push({ t: m[0], seg: false }); last = m.index + m[0].length;
        }
        if (last < text.length) parts.push({ t: text.slice(last), seg: true });
        return parts;
      }
      var STATE = { pos: 'Positivo', neg: 'Negativo', mix: 'Misto', neu: 'Neutro', none: 'Não citado' };
      function analyze(text) {
        var parts = splitText(text), acc = {};
        ORDER.forEach(function (k) { acc[k] = { sum: 0, hasPos: false, hasNeg: false, ev: '', n: 0 } });
        parts.forEach(function (p) {
          if (!p.seg) return;
          var r = analyzeSeg(p.t); p.r = r;
          if (!r) return;
          r.aspects.forEach(function (k) {
            var a = acc[k]; a.n++; a.sum += r.score;
            if (r.score > 0) a.hasPos = true; if (r.score < 0) a.hasNeg = true;
            if (!a.ev) a.ev = p.t.trim();
          });
        });
        ORDER.forEach(function (k) {
          var a = acc[k];
          a.state = !a.n ? 'none' : a.sum > 0 ? 'pos' : a.sum < 0 ? 'neg' : (a.hasPos && a.hasNeg) ? 'mix' : 'neu';
        });
        return { parts: parts, acc: acc };
      }
      var reviewEl = $('#review'), aspectsEl = $('#aspects'), readingEl = $('#reading'), txt = $('#txt');
      function render(text) {
        var res = analyze(text);
        reviewEl.textContent = '';
        var idx = 0;
        res.parts.forEach(function (p) {
          if (!p.seg || !p.r) { reviewEl.appendChild(document.createTextNode(p.t)); return }
          var lead = p.t.match(/^\s*/)[0], trail = p.t.match(/\s*$/)[0], core = p.t.trim();
          if (lead) reviewEl.appendChild(document.createTextNode(lead));
          var m = el('span', 'mk', core);
          m.setAttribute('data-s', p.r.score > 0 ? 'pos' : p.r.score < 0 ? 'neg' : 'neu');
          m.style.setProperty('--i', idx++);
          m.appendChild(el('sup', null, p.r.aspects.map(function (k) { return ASPECTS[k].label.toLowerCase() }).join(' e ')));
          reviewEl.appendChild(m);
          if (trail) reviewEl.appendChild(document.createTextNode(trail));
        });
        if (!text.trim()) reviewEl.textContent = 'Escreva uma avaliação abaixo para ver os aspectos.';
        reviewEl.classList.remove('run'); void reviewEl.offsetWidth; if (!reduce) reviewEl.classList.add('run');

        aspectsEl.textContent = '';
        var pos = 0, neg = 0, cited = 0;
        ORDER.forEach(function (k) {
          var a = res.acc[k], d = el('div', 'asp'); d.setAttribute('data-s', a.state);
          d.appendChild(el('b', null, ASPECTS[k].label));
          d.appendChild(el('strong', null, STATE[a.state]));
          d.appendChild(el('small', null, a.ev ? '“' + a.ev + '”' : 'Sem menção nesta avaliação.'));
          aspectsEl.appendChild(d);
          if (a.n) cited++;
          if (a.state === 'pos') pos++; if (a.state === 'neg') neg++;
        });
        var msg;
        if (!cited) msg = 'Nenhum dos quatro aspectos foi reconhecido. Cite preço, desempenho, bateria ou design.';
        else if (pos && neg) msg = 'Na mesma avaliação: ' + plural(pos, 'aspecto positivo', 'aspectos positivos') + ' e ' + plural(neg, 'negativo', 'negativos') + '. Uma nota geral esconderia essa diferença.';
        else if (neg) msg = plural(neg, 'aspecto negativo', 'aspectos negativos') + ' e nenhum positivo.';
        else if (pos) msg = plural(pos, 'aspecto positivo', 'aspectos positivos') + ' e nenhum negativo.';
        else msg = 'Os aspectos aparecem, mas sem opinião clara.';
        readingEl.textContent = msg;
      }
      var SAMPLES = [
        { n: 'Elogia e critica', t: 'O desempenho é excelente e a tela é linda, mas a bateria não dura nem um dia inteiro. Achei caro pelo que entrega.' },
        { n: 'Quase tudo bom', t: 'Chegou rápido e o preço estava ótimo. Bateria dura bastante, design bonito, só esquenta um pouco em jogos.' },
        { n: 'Reclamação', t: 'Não recomendo. Trava toda hora, a bateria descarrega rápido e o preço não compensa.' }
      ];
      var samplesEl = $('#samples');
      SAMPLES.forEach(function (s, i) {
        var b = el('button', 'chip', s.n); b.type = 'button'; b.setAttribute('aria-pressed', i === 0);
        b.addEventListener('click', function () {
          $$('.chip', samplesEl).forEach(function (c) { c.setAttribute('aria-pressed', 'false') });
          b.setAttribute('aria-pressed', 'true'); txt.value = s.t; render(s.t);
        });
        samplesEl.appendChild(b);
      });
      txt.value = SAMPLES[0].t; render(txt.value);
      var tmr;
      txt.addEventListener('input', function () {
        $$('.chip', samplesEl).forEach(function (c) { c.setAttribute('aria-pressed', 'false') });
        clearTimeout(tmr); tmr = setTimeout(function () { render(txt.value) }, 260);
      });

      /* ============ PIPELINE (Etapas 0–5) ============ */
      var STAGES = [
        {
          id: 'Etapa 0', name: 'Segurança e preservação', sub: 'Backup e hashes dos originais',
          lead: 'Protege os dados coletados antes de qualquer processamento.',
          inp: 'Arquivos JSON originais da Amazon e do Mercado Livre.',
          what: 'Cópia byte a byte em backup e manifesto SHA-256; nenhuma etapa seguinte sobrescreve a entrada.',
          out: 'Backup verificado e manifesto de integridade.',
          chk: 'Verificação de hashes e contagens (8 arquivos, 1.071 avaliações).'
        },
        {
          id: 'Etapa 1', name: 'Integração', sub: 'Catálogo e base unificada',
          lead: 'Consolida as duas lojas em uma base única e rastreável.',
          inp: 'Arquivos originais verificados e o catálogo de produtos.',
          what: 'Padroniza campos e associa cada avaliação ao produto lógico correspondente, preservando o registro original.',
          out: 'Base bruta unificada e relatório de integração.',
          chk: 'Correspondência de anúncios, campos ausentes e registros sem correspondência.'
        },
        {
          id: 'Etapa 2', name: 'Limpeza e qualidade', sub: 'Textos tratados e aptidão',
          lead: 'Prepara os textos e classifica a qualidade de cada comentário.',
          inp: 'Base bruta unificada.',
          what: 'Normaliza textos, remove artefatos de interface, classifica validade/idioma e sinaliza duplicatas — sem excluir registros.',
          out: 'Base tratada e relatório de qualidade (avaliações aptas marcadas).',
          chk: 'Limiares de validade, idiomas, emojis, artefatos e duplicatas suspeitas.'
        },
        {
          id: 'Etapa 3', name: 'Análise de sentimentos', sub: 'Classificação da avaliação inteira',
          lead: 'Classifica cada comentário por método lexical determinístico.',
          inp: 'Textos tratados da Etapa 2.',
          what: 'Léxico PT-BR com negação, intensificadores, atenuadores, adversativas e emojis; score com encolhimento.',
          out: 'Positivo, negativo, neutro ou indeterminado por avaliação.',
          chk: 'Concordância com as estrelas como referência fraca (não é validação humana).'
        },
        {
          id: 'Etapa 4', name: 'Análise por aspectos (ABSA)', sub: 'Sentimento associado a cada aspecto',
          lead: 'Identifica o que os consumidores dizem sobre cada característica do produto.',
          inp: 'Avaliações classificadas na Etapa 3.',
          what: 'Localiza menções a aspectos e atribui evidências de polaridade a no máximo um aspecto, com trecho rastreável.',
          out: 'Polaridade por aspecto, menções explícitas/implícitas e evidências.',
          chk: 'Cobertura de aspectos e concordância descritiva com o sentimento geral (sem rótulos humanos por aspecto).'
        },
        {
          id: 'Etapa 5', name: 'Recomendação personalizada', sub: 'Produtos alinhados às preferências',
          lead: 'Utiliza as evidências por aspecto para ordenar produtos conforme o perfil declarado.',
          inp: 'Evidências ABSA e o perfil de prioridades do usuário.',
          what: 'Polaridades ajustadas por evidência, cobertura aplicável, elegibilidade por categoria e cosseno apenas como desempate.',
          out: 'Ranking elegível, fichas e justificativas com evidências literais validadas.',
          chk: 'Critérios de elegibilidade e validação das evidências exibidas.'
        }
      ];
      var stepsEl = $('#steps'), panel = $('#stepPanel'), fill = $('#stepFill');
      STAGES.forEach(function (s, i) {
        var b = el('button', 'step'); b.type = 'button'; b.id = 'st' + i; b.setAttribute('role', 'tab'); b.setAttribute('aria-controls', 'stepPanel');
        b.innerHTML = '<span class="dot">' + s.id + '</span><span><b></b><span class="sub"></span></span>';
        $('b', b).textContent = s.name; $('.sub', b).textContent = s.sub;
        stepsEl.appendChild(b);
      });
      tabs(stepsEl, function (i, tab) {
        var s = STAGES[i];
        $$('.step', stepsEl).forEach(function (t, j) { t.classList.toggle('past', j < i) });
        fill.style.setProperty('--p', STAGES.length > 1 ? i / (STAGES.length - 1) : 0);
        panel.setAttribute('aria-labelledby', tab.id);
        panel.innerHTML = '<div class="swap"><h3></h3><p class="lead-p"></p></div><dl class="facts swap">' +
          '<div class="fact"><dt>Entrada</dt><dd>' + s.inp + '</dd></div>' +
          '<div class="fact"><dt>O que acontece</dt><dd>' + s.what + '</dd></div>' +
          '<div class="fact"><dt>Saída</dt><dd>' + s.out + '</dd></div>' +
          '<div class="fact"><dt>Como medimos</dt><dd>' + s.chk + '</dd></div></dl>';
        $('h3', panel).textContent = s.id + '. ' + s.name;
        $('.lead-p', panel).textContent = s.lead;
      });

      /* O cronograma foi removido conforme o escopo atual do projeto. */

      /* ============ GLOSSÁRIO ============ */
      var GLOSS = [
        { g: 'c', t: 'ABSA', full: 'Análise de sentimento por aspecto', d: 'Em vez de classificar uma avaliação inteira como positiva ou negativa, identifica cada aspecto citado (preço, bateria…) e o sentimento de cada um.', p: 'É a Etapa 4 do pipeline (sobre a base da Etapa 3).' },
        { g: 'c', t: 'TF-IDF', full: 'Peso de palavras em textos', d: 'Dá mais peso a palavras que aparecem muito em um texto e pouco no conjunto todo. Serve para achar os termos que caracterizam um produto e para medir a semelhança entre textos.', p: 'Não é usado no pipeline atual (lexical); mantido no glossário apenas como referência conceitual.' },
        { g: 'c', t: 'NDCG', full: 'Qualidade de um ranking', d: 'Nota de 0 a 1 que premia colocar os itens mais relevantes nas primeiras posições. 1 é o ranking ideal.', p: 'Não é calculado no pipeline atual; o recomendador (Etapa 5) usa score por polaridades ajustadas e cosseno apenas como desempate.' },
        { g: 'c', t: 'κ de Cohen', full: 'Concordância entre anotadores', d: 'Mede o quanto duas pessoas concordam ao classificar os mesmos itens, descontando a concordância que aconteceria por acaso.', p: 'Valida a amostra anotada do ABSA.' },
        { g: 'c', t: 'Scraper', full: 'Coletor automático de páginas', d: 'Programa que abre páginas da web e extrai dados delas sem ninguém copiar à mão.', p: 'O nosso lê nota, texto e data, em ritmo lento, e para se aparecer captcha.' },
        { g: 'c', t: 'Casamento de produtos', full: 'Descobrir que dois anúncios são o mesmo item', d: 'Anúncios de lojas diferentes têm códigos e nomes diferentes. O casamento liga os que se referem ao mesmo produto.', p: 'Liga o ASIN da Amazon ao código MLB do Mercado Livre.' },
        { g: 'f', t: 'Selenium', full: 'Controla um navegador de verdade', d: 'Abre o Chrome por código: carrega a página, clica em botões e rola a tela, como uma pessoa faria.', p: 'Navega até as avaliações de cada loja.' },
        { g: 'f', t: 'BeautifulSoup', full: 'Lê o HTML de uma página', d: 'Biblioteca Python que encontra partes específicas do código da página, como a nota, o texto e a data de uma avaliação.', p: 'Extrai os campos que o Selenium carregou.' },
        { g: 'f', t: 'pandas', full: 'Tabelas em Python', d: 'Biblioteca para trabalhar com dados em tabelas (DataFrames): limpar, juntar, agregar e calcular métricas.', p: 'Apoia a organização e o processamento das avaliações.' }
      ];
      var gl = $('#gloss'), gcount = $('#gcount'), gempty = $('#gempty'), gq = $('#q'), gsel = 'all';
      GLOSS.forEach(function (x) {
        var d = el('details', 'card'); d.setAttribute('data-g', x.g); d.setAttribute('data-k', norm(x.t + ' ' + x.full + ' ' + x.d));
        var sm = el('summary');
        sm.appendChild(el('span', 'item-title', x.t));
        sm.appendChild(el('span', 'tag', x.full));
        var b = el('div', 'body');
        b.appendChild(el('p', null, x.d));
        var pp = el('p', 'proj'); pp.appendChild(el('b', null, 'No projeto: ')); pp.appendChild(document.createTextNode(x.p)); b.appendChild(pp);
        d.appendChild(sm); d.appendChild(b); gl.appendChild(d);
      });
      function filterGloss() {
        var q = norm(gq.value.trim()), shown = 0;
        $$('details', gl).forEach(function (d) {
          var ok = (gsel === 'all' || d.getAttribute('data-g') === gsel) && (!q || d.getAttribute('data-k').indexOf(q) > -1);
          d.hidden = !ok; if (ok) shown++;
        });
        gempty.hidden = shown > 0;
        gcount.textContent = plural(shown, 'termo', 'termos');
      }
      gq.addEventListener('input', filterGloss);
      $$('#gfilters .chip').forEach(function (b) {
        b.addEventListener('click', function () {
          $$('#gfilters .chip').forEach(function (c) { c.setAttribute('aria-pressed', c === b) });
          gsel = b.getAttribute('data-g'); filterGloss();
        });
      });
      filterGloss();

      /* ============ RODAR O COLETOR ============ */
      var RUN = [
        { t: 'Instalar', s: 'Dependências do projeto', p: 'Instale as bibliotecas listadas no arquivo de requisitos.', c: 'pip install -r requirements.txt' },
        { t: 'Entrar nas lojas', s: 'Login manual, uma vez', p: 'O Chrome abre. Entre você mesmo na Amazon e no Mercado Livre e volte ao terminal. A sessão fica salva no perfil.', c: 'python coleta_avaliacoes.py --login' },
        { t: 'Listar os produtos', s: 'Arquivo produtos.txt', p: 'Uma linha por produto, no formato rótulo | link. O mesmo rótulo nas duas lojas liga o par. Pode colar o link como veio, com rastreamento e tudo.', c: '# rótulo | link\niphone17-256 | https://www.mercadolivre.com.br/p/MLB1055308917\niphone17-256 | https://www.amazon.com.br/dp/B0GQW2J4SK' },
        { t: 'Coletar', s: 'Gera os CSVs', p: 'Na primeira vez use --debug para salvar o HTML das páginas. Se os seletores quebrarem, é nele que você descobre o que mudou. Rodar de novo não repete linhas.', c: 'python coleta_avaliacoes.py --debug\npython coleta_avaliacoes.py' },
        { t: 'Conferir', s: 'Qualidade e amostra manual', p: 'O resumo mostra quantas avaliações vieram sem nota, texto ou data. A amostra sorteia avaliações para você conferir a nota à mão e medir a concordância.', c: 'python coleta_avaliacoes.py --resumo\npython coleta_avaliacoes.py --amostra 10' }
      ];
      var rt = $('#runTabs'), rp = $('#runPanel');
      RUN.forEach(function (r, i) {
        var b = el('button', null); b.type = 'button'; b.id = 'rt' + i; b.setAttribute('role', 'tab'); b.setAttribute('aria-controls', 'runPanel');
        b.appendChild(el('b', null, (i + 1) + '. ' + r.t)); b.appendChild(el('span', null, r.s)); rt.appendChild(b);
      });
      tabs(rt, function (i, tab) {
        var r = RUN[i];
        rp.setAttribute('aria-labelledby', tab.id);
        rp.textContent = '';
        rp.appendChild(el('p', null, r.p));
        var box = el('div', 'code'), pre = el('pre'), code = el('code');
        r.c.split('\n').forEach(function (line, k) {
          if (k) code.appendChild(document.createTextNode('\n'));
          if (line.charAt(0) === '#') code.appendChild(el('span', 'cm', line)); else code.appendChild(document.createTextNode(line));
        });
        pre.appendChild(code);
        var cp = el('button', 'copy', 'Copiar'); cp.type = 'button';
        cp.addEventListener('click', function () {
          var text = r.c.split('\n').filter(function (l) { return l.charAt(0) !== '#' }).join('\n');
          function ok() { cp.textContent = 'Copiado'; setTimeout(function () { cp.textContent = 'Copiar' }, 1600) }
          if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(text).then(ok, function () { fallback(text, ok) }) } else fallback(text, ok);
        });
        box.appendChild(pre); box.appendChild(cp); rp.appendChild(box);
      });
      function fallback(text, ok) {
        var t = document.createElement('textarea'); t.value = text; t.style.position = 'fixed'; t.style.opacity = '0';
        document.body.appendChild(t); t.select(); try { document.execCommand('copy'); ok() } catch (e) { } document.body.removeChild(t);
      }


      /* R3: nós/arestas do pipeline real (Etapas 0–5). Cada nó liga à página
         do módulo correspondente; o rótulo da aresta diz o que flui nela. */
      var FXN = [
        { id: 'amazon', t: 'Amazon', sub: 'Avaliações e notas', kind: 'source', c: '1', r: '1', pagina: 'base-dados.html', paginaRotulo: 'Base de dados' },
        { id: 'mercado', t: 'Mercado Livre', sub: 'Avaliações e notas', kind: 'source', c: '1', r: '3', pagina: 'base-dados.html', paginaRotulo: 'Base de dados' },
        { id: 'seguranca', t: 'Etapa 0 · Segurança', sub: 'Backup e hashes SHA-256', kind: 'stage', c: '2', r: '2', pagina: 'metodologia.html', paginaRotulo: 'Metodologia e arquitetura' },
        { id: 'integracao', t: 'Etapa 1 · Integração', sub: 'Catálogo e base unificada', kind: 'stage', c: '3', r: '2', pagina: 'integracao.html', paginaRotulo: 'Integração' },
        { id: 'limpeza', t: 'Etapa 2 · Limpeza', sub: 'Qualidade dos textos', kind: 'stage', c: '4', r: '2', pagina: 'qualidade.html', paginaRotulo: 'Qualidade dos dados' },
        { id: 'sentimentos', t: 'Etapa 3 · Sentimentos', sub: 'Classificação da avaliação', kind: 'stage', c: '5', r: '2', pagina: 'sentimentos.html', paginaRotulo: 'Análise de sentimentos' },
        { id: 'absa', t: 'Etapa 4 · ABSA', sub: 'Sentimento por aspecto', kind: 'stage', c: '6', r: '2', pagina: 'absa.html', paginaRotulo: 'Análise ABSA' },
        { id: 'recomendacao', t: 'Etapa 5 · Recomendação', sub: 'Perfil, pesos e ranking', kind: 'stage', c: '7', r: '2', pagina: 'recomendacao.html', paginaRotulo: 'Recomendador' },
        { id: 'rel', t: 'Recomendações', sub: 'Produtos e evidências', kind: 'result', c: '8', r: '2', pagina: 'recomendacao.html', paginaRotulo: 'Recomendador' }
      ];
      var FXE = [
        ['amazon', 'seguranca', 'originais'],
        ['mercado', 'seguranca', 'originais'],
        ['seguranca', 'integracao', 'verificados'],
        ['integracao', 'limpeza', 'base unificada'],
        ['limpeza', 'sentimentos', 'base tratada'],
        ['sentimentos', 'absa', 'base sentimentos'],
        ['absa', 'recomendacao', 'evidências ABSA'],
        ['recomendacao', 'rel', 'ranking']
      ];
      var fx = $('#fx'), fxl = $('#fxLines'), fxi = $('#fxInfo'), fxn = {}, fxCur = null;
      FXN.forEach(function (n) {
        var b = el('button', 'fx-n'); b.type = 'button'; b.setAttribute('data-kind', n.kind); b.setAttribute('aria-pressed', 'false');
        b.style.gridColumn = n.c; b.style.gridRow = n.r;
        b.appendChild(el('b', null, n.t)); b.appendChild(el('small', null, n.sub));
        b.addEventListener('click', function () { fxPick(n.id) });
        fx.appendChild(b); fxn[n.id] = b;
      });
      function fxFacts(rows) {
        var dl = el('dl', 'facts');
        rows.forEach(function (r) { var f = el('div', 'fact'); f.appendChild(el('dt', null, r[0])); f.appendChild(el('dd', null, r[1])); dl.appendChild(f) });
        return dl;
      }
      function fxPick(id) {
        fxCur = id;
        var vizinhos = {};
        FXE.forEach(function (e) {
          if (e[0] === id) vizinhos[e[1]] = 1;
          if (e[1] === id) vizinhos[e[0]] = 1;
        });
        Object.keys(fxn).forEach(function (k) {
          fxn[k].setAttribute('aria-pressed', k === id);
          fxn[k].classList.toggle('fx-vizinho', k === id || !!vizinhos[k]);
        });
        var n = FXN.filter(function (x) { return x.id === id })[0];
        var details = {
          amazon: { lead: 'Uma das duas fontes de avaliações do projeto.', rows: [['Entrada', 'Páginas de produtos e avaliações da Amazon.'], ['Dados utilizados', 'Nota, texto da avaliação, data e identificador do produto, quando disponíveis.'], ['Destino', 'Arquivos originais preservados pela Etapa 0 e integrados na Etapa 1.']] },
          mercado: { lead: 'A segunda fonte permite ampliar e cruzar a visão sobre os produtos.', rows: [['Entrada', 'Páginas de produtos e avaliações do Mercado Livre.'], ['Dados utilizados', 'Nota, texto da avaliação, data e identificador do anúncio, quando disponíveis.'], ['Destino', 'Arquivos originais preservados pela Etapa 0 e integrados na Etapa 1.']] },
          seguranca: { lead: 'Etapa 0: protege os dados originais antes de qualquer processamento.', rows: [['Entrada', 'Arquivos JSON originais das duas plataformas.'], ['O que acontece', 'Cópia byte a byte em backup e registro de hashes SHA-256 em manifesto de integridade; os originais nunca são escritos.'], ['Saída', 'Backup verificado e manifesto; divergências são detectadas por hash.']] },
          integracao: { lead: 'Etapa 1: consolida as duas lojas em uma base única e rastreável.', rows: [['Entrada', 'Arquivos originais verificados e o catálogo de produtos lógicos.'], ['O que acontece', 'Padronização de campos, correspondência de anúncios ao mesmo produto lógico e preservação do registro original de cada avaliação.'], ['Saída', 'Base bruta unificada e relatório de integração.']] },
          limpeza: { lead: 'Etapa 2: prepara os textos e classifica a qualidade de cada comentário.', rows: [['Entrada', 'Base bruta unificada.'], ['O que acontece', 'Normalização dos textos, remoção de artefatos de interface, classificação de validade e sinalização de possíveis duplicatas — sem excluir registros.'], ['Saída', 'Base de avaliações tratada e relatório de qualidade.']] },
          sentimentos: { lead: 'Etapa 3: classifica cada avaliação inteira por método lexical determinístico.', rows: [['Entrada', 'Textos tratados da Etapa 2.'], ['O que acontece', 'Léxico em português brasileiro com negação, intensificadores, atenuadores e emojis; score em [-1, 1] e confiança heurística.'], ['Saída', 'Classificação positivo/negativo/neutro/indeterminado por avaliação.']] },
          absa: { lead: 'Etapa 4: identifica a opinião sobre cada característica do produto.', rows: [['Entrada', 'Avaliações classificadas na Etapa 3.'], ['O que acontece', 'Menções a aspectos são localizadas e evidências de polaridade atribuídas a no máximo um aspecto; opiniões sobre entrega/vendedor não viram aspecto do produto.'], ['Saída', 'Polaridade por aspecto com trecho de evidência rastreável ao registro.']] },
          recomendacao: { lead: 'Etapa 5: transforma evidências por aspecto em recomendação personalizada.', rows: [['Entrada', 'Evidências ABSA e o perfil de prioridades declarado pelo usuário.'], ['O que acontece', 'Polaridades ajustadas por evidência, cobertura de aspectos aplicáveis e ranking somente dentro da mesma categoria; cosseno legado apenas como desempate.'], ['Saída', 'Ranking elegível, fichas de produto e justificativas com evidências literais validadas.']] },
          rel: { lead: 'A saída final do pipeline é uma recomendação explicável por aspectos.', rows: [['Entrada', 'Produtos analisados e preferências do usuário.'], ['Processamento', 'Comparabilidade por categoria, elegibilidade por cobertura/evidência e ausência tratada como ausência (nunca como sentimento negativo).'], ['Saída', 'Produtos recomendados com score do método, aspectos favoráveis/desfavoráveis e citações verificáveis.']] }
        };
        var d = details[id];
        fxi.textContent = '';
        fxi.appendChild(el('h3', null, n.t));
        fxi.appendChild(el('p', null, d.lead));
        fxi.appendChild(fxFacts(d.rows));
        if (n.pagina) {
          var linkPagina = el('a', 'fx-link', 'Ver página do módulo: ' + n.paginaRotulo + ' →');
          linkPagina.href = n.pagina;
          fxi.appendChild(linkPagina);
        }
        fxDraw();
      }
      function fxDraw() {
        var base = fx.getBoundingClientRect(), vert = getComputedStyle(fx).gridTemplateColumns.split(' ').length === 1;
        fxl.setAttribute('viewBox', '0 0 ' + base.width + ' ' + base.height);
        var defs = '<defs><marker id="fx-seta" viewBox="0 0 8 8" refX="7" refY="4"' +
          ' markerWidth="7" markerHeight="7" orient="auto-start-reverse">' +
          '<path d="M0,0 L8,4 L0,8 z" fill="#38bdf8"/></marker></defs>';
        fxl.innerHTML = defs + FXE.map(function (e, indiceAresta) {
          var A = fxn[e[0]].getBoundingClientRect(), B = fxn[e[1]].getBoundingClientRect(), d, m, rotuloX, rotuloY;
          if (vert) {
            var x1 = A.left + A.width / 2 - base.left, y1 = A.bottom - base.top, x2 = B.left + B.width / 2 - base.left, y2 = B.top - base.top; m = (y1 + y2) / 2;
            d = 'M' + x1 + ' ' + y1 + 'C' + x1 + ' ' + m + ' ' + x2 + ' ' + m + ' ' + x2 + ' ' + y2;
            rotuloX = (x1 + x2) / 2; rotuloY = m;
          } else {
            var a1 = A.right - base.left, b1 = A.top + A.height / 2 - base.top, a2 = B.left - base.left, b2 = B.top + B.height / 2 - base.top; m = (a1 + a2) / 2;
            d = 'M' + a1 + ' ' + b1 + 'C' + m + ' ' + b1 + ' ' + m + ' ' + b2 + ' ' + a2 + ' ' + b2;
            rotuloX = (a1 + a2) / 2; rotuloY = (b1 + b2) / 2 - 8;
          }
          var caminho = '<path d="' + d + '" marker-end="url(#fx-seta)"' +
            (fxCur && (e[0] === fxCur || e[1] === fxCur) ? ' class="on"' : '') + '/>';
          var rotulo = indiceAresta < 2 && e[2]
            ? '<text class="fx-edge-label" x="' + rotuloX + '" y="' + rotuloY +
              '" text-anchor="middle">' + e[2] + '</text>'
            : '';
          return caminho + rotulo;
        }).join('');
      }
      window.addEventListener('resize', fxDraw);
      if ('ResizeObserver' in window) new ResizeObserver(fxDraw).observe(fx);
      if (document.fonts && document.fonts.ready) document.fonts.ready.then(fxDraw);
      fxPick('integracao');

      /* mapa das fontes */
      var FXG = [
        { t: 'Fontes principais', p: 'As avaliações são coletadas nas duas plataformas para alimentar a mesma análise.', to: 'Alimentam a Etapa 0 (preservação) e a Etapa 1 (integração)', s: [['Amazon Brasil', 'Avaliações, notas e identificadores dos produtos, quando disponíveis.'], ['Mercado Livre', 'Avaliações, notas e identificadores dos anúncios, quando disponíveis.']] },
        { t: 'Fontes alternativas', p: 'Podem ser consideradas como alternativa caso a coleta principal tenha bloqueios ou volume insuficiente, desde que sejam compatíveis com os objetivos da pesquisa.', to: 'Alternativa para a coleta', s: [['Olist', 'Base de avaliações de e-commerce brasileiro.'], ['B2W-Reviews01', 'Base de avaliações em português de varejo online.']] }
      ];
      var fm = $('#fxMap');
      FXG.forEach(function (g) {
        var c = el('article', 'fx-grp'); c.appendChild(el('h3', null, g.t)); c.appendChild(el('p', null, g.p)); c.appendChild(el('span', 'to', g.to));
        g.s.forEach(function (s) { var d = el('div', 'fx-src'); d.appendChild(el('b', null, s[0])); d.appendChild(el('span', null, s[1])); c.appendChild(d) });
        fm.appendChild(c);
      });
    })();
  
