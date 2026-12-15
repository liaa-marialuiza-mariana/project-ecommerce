/* LIAA — graficos.js (R3): gráficos SVG nativos, sem dependência externa.
   Todos os dados vêm da API; nenhum valor é fixado aqui. Textos são
   inseridos com textContent (nunca HTML) via createElementNS. */
(function () {
  'use strict';

  var SVGNS = 'http://www.w3.org/2000/svg';

  function elemento(tag, attrs, texto) {
    var el = document.createElementNS(SVGNS, tag);
    Object.keys(attrs || {}).forEach(function (nome) {
      el.setAttribute(nome, attrs[nome]);
    });
    if (texto != null) el.textContent = texto;
    return el;
  }

  function formatar(valor) {
    return String(Math.round(Number(valor) || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  }

  function escalaMaxima(valores) {
    var max = Math.max.apply(null, valores.concat([0]));
    if (max <= 0) return 1;
    var ordem = Math.pow(10, Math.floor(Math.log10(max)));
    var resto = max / ordem;
    var fator = resto <= 1 ? 1 : resto <= 2 ? 2 : resto <= 5 ? 5 : 10;
    return fator * ordem;
  }

  function novoSvg(largura, altura) {
    var svg = elemento('svg', {
      viewBox: '0 0 ' + largura + ' ' + altura,
      role: 'img',
      'aria-hidden': 'false',
      class: 'grafico-svg',
    });
    return svg;
  }

  /* Barras horizontais: dados = [{rotulo, valor, cor}] */
  function barrasHorizontais(container, dados, opcoes) {
    opcoes = opcoes || {};
    container.textContent = '';
    var largura = 640, alturaBarra = 34, gap = 14, topo = 10;
    var altura = topo + dados.length * (alturaBarra + gap) + 26;
    var svg = novoSvg(largura, altura);
    var max = escalaMaxima(dados.map(function (d) { return d.valor; }));
    var x0 = 150, x1 = largura - 86, area = x1 - x0;

    for (var t = 0; t <= 4; t++) {
      var tv = max * t / 4, tx = x0 + area * t / 4;
      svg.appendChild(elemento('line', {
        x1: tx, y1: topo - 4, x2: tx, y2: altura - 24,
        class: 'grafico-grade',
      }));
      svg.appendChild(elemento('text', {
        x: tx, y: altura - 4, 'text-anchor': 'middle', class: 'grafico-rotulo',
      }, formatar(tv)));
    }
    dados.forEach(function (dado, i) {
      var y = topo + i * (alturaBarra + gap);
      var w = area * (Number(dado.valor) || 0) / max;
      svg.appendChild(elemento('text', {
        x: x0 - 12, y: y + alturaBarra / 2 + 5, 'text-anchor': 'end',
        class: 'grafico-rotulo-categoria',
      }, dado.rotulo));
      svg.appendChild(elemento('rect', {
        x: x0, y: y, width: Math.max(w, 0), height: alturaBarra,
        rx: 7, fill: dado.cor || '#38bdf8', class: 'grafico-barra',
      }));
      svg.appendChild(elemento('text', {
        x: x0 + w + 10, y: y + alturaBarra / 2 + 5, class: 'grafico-valor',
      }, formatar(dado.valor)));
    });
    container.appendChild(svg);
    return svg;
  }

  /* Barras verticais (colunas): dados = [{rotulo, valor, cor}] */
  function barrasVerticais(container, dados, opcoes) {
    opcoes = opcoes || {};
    container.textContent = '';
    var largura = 640, altura = 300, base = altura - 58, topo = 26;
    var svg = novoSvg(largura, altura);
    var max = escalaMaxima(dados.map(function (d) { return d.valor; }));
    var esquerda = 54, direita = largura - 24, area = direita - esquerda;
    var passo = area / Math.max(dados.length, 1);
    var larguraBarra = Math.min(64, passo * 0.58);

    for (var t = 0; t <= 4; t++) {
      var tv = max * t / 4, ty = base - (base - topo) * t / 4;
      svg.appendChild(elemento('line', {
        x1: esquerda, y1: ty, x2: direita, y2: ty, class: 'grafico-grade',
      }));
      svg.appendChild(elemento('text', {
        x: esquerda - 8, y: ty + 4, 'text-anchor': 'end', class: 'grafico-rotulo',
      }, formatar(tv)));
    }
    dados.forEach(function (dado, i) {
      var cx = esquerda + passo * i + passo / 2;
      var h = (base - topo) * (Number(dado.valor) || 0) / max;
      svg.appendChild(elemento('rect', {
        x: cx - larguraBarra / 2, y: base - h, width: larguraBarra, height: h,
        rx: 7, fill: dado.cor || '#38bdf8', class: 'grafico-barra',
      }));
      svg.appendChild(elemento('text', {
        x: cx, y: base - h - 8, 'text-anchor': 'middle', class: 'grafico-valor',
      }, formatar(dado.valor)));
      svg.appendChild(elemento('text', {
        x: cx, y: base + 22, 'text-anchor': 'middle', class: 'grafico-rotulo-categoria',
      }, dado.rotulo));
    });
    container.appendChild(svg);
    return svg;
  }

  /* Barra de proporção única (cobertura): segmentos = [{rotulo, valor, cor}] */
  function barraProporcao(container, segmentos, opcoes) {
    opcoes = opcoes || {};
    container.textContent = '';
    var total = segmentos.reduce(function (soma, s) { return soma + (Number(s.valor) || 0); }, 0);
    var largura = 640, altura = 128, x0 = 8, y = 18, h = 40, larguraTotal = largura - 16;
    var svg = novoSvg(largura, altura);
    var x = x0;
    segmentos.forEach(function (seg) {
      var w = total > 0 ? larguraTotal * (Number(seg.valor) || 0) / total : 0;
      svg.appendChild(elemento('rect', {
        x: x, y: y, width: w, height: h, fill: seg.cor || '#38bdf8',
        class: 'grafico-segmento',
      }));
      if (w > 54) {
        svg.appendChild(elemento('text', {
          x: x + w / 2, y: y + h / 2 + 6, 'text-anchor': 'middle',
          class: 'grafico-rotulo-segmento',
        }, total > 0 ? Math.round(100 * (Number(seg.valor) || 0) / total) + '%' : '0%'));
      }
      x += w;
    });
    svg.appendChild(elemento('rect', {
      x: x0, y: y, width: larguraTotal, height: h, rx: 10, fill: 'none',
      class: 'grafico-contorno',
    }));
    var legenda = document.createElement('div');
    legenda.className = 'grafico-legenda';
    segmentos.forEach(function (seg) {
      var item = document.createElement('span');
      item.className = 'grafico-legenda-item';
      var ponto = document.createElement('i');
      ponto.style.background = seg.cor || '#38bdf8';
      ponto.setAttribute('aria-hidden', 'true');
      item.appendChild(ponto);
      item.appendChild(document.createTextNode(
        seg.rotulo + ': ' + formatar(seg.valor) +
        (total > 0 ? ' (' + Math.round(100 * (Number(seg.valor) || 0) / total) + '%)' : '')));
      legenda.appendChild(item);
    });
    container.appendChild(svg);
    container.appendChild(legenda);
    return svg;
  }

  /* Barras horizontais empilhadas a 100%: linhas = [{rotulo, segmentos:
     [{rotulo, valor, cor}]}]. Rótulos das categorias na legenda. */
  function barrasEmpilhadas(container, linhas, opcoes) {
    opcoes = opcoes || {};
    container.textContent = '';
    var largura = 680, alturaBarra = 26, gap = 16, topo = 8;
    var altura = topo + linhas.length * (alturaBarra + gap) + 30;
    var svg = novoSvg(largura, altura);
    var x0 = 170, x1 = largura - 16, area = x1 - x0;
    linhas.forEach(function (linhaItem, i) {
      var y = topo + i * (alturaBarra + gap);
      var totalLinha = linhaItem.segmentos.reduce(function (soma, s) {
        return soma + (Number(s.valor) || 0);
      }, 0);
      svg.appendChild(elemento('text', {
        x: x0 - 12, y: y + alturaBarra / 2 + 5, 'text-anchor': 'end',
        class: 'grafico-rotulo-categoria',
      }, linhaItem.rotulo));
      var x = x0;
      linhaItem.segmentos.forEach(function (seg) {
        var w = totalLinha > 0 ? area * (Number(seg.valor) || 0) / totalLinha : 0;
        if (w > 0) {
          svg.appendChild(elemento('rect', {
            x: x, y: y, width: w, height: alturaBarra,
            fill: seg.cor || '#38bdf8', class: 'grafico-segmento',
          }));
          if (w > 46) {
            svg.appendChild(elemento('text', {
              x: x + w / 2, y: y + alturaBarra / 2 + 5, 'text-anchor': 'middle',
              class: 'grafico-rotulo-segmento',
            }, formatar(seg.valor)));
          }
          x += w;
        }
      });
      svg.appendChild(elemento('rect', {
        x: x0, y: y, width: area, height: alturaBarra, rx: 8, fill: 'none',
        class: 'grafico-contorno',
      }));
    });
    container.appendChild(svg);
    if (opcoes.legenda) {
      var legenda = document.createElement('div');
      legenda.className = 'grafico-legenda';
      opcoes.legenda.forEach(function (item) {
        var span = document.createElement('span');
        span.className = 'grafico-legenda-item';
        var ponto = document.createElement('i');
        ponto.style.background = item.cor || '#38bdf8';
        ponto.setAttribute('aria-hidden', 'true');
        span.appendChild(ponto);
        span.appendChild(document.createTextNode(item.rotulo));
        legenda.appendChild(span);
      });
      container.appendChild(legenda);
    }
    return svg;
  }

  window.LIAACharts = {
    barrasHorizontais: barrasHorizontais,
    barrasVerticais: barrasVerticais,
    barraProporcao: barraProporcao,
    barrasEmpilhadas: barrasEmpilhadas,
    formatar: formatar,
    escalaMaxima: escalaMaxima,
  };
})();
