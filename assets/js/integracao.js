/* LIAA — integracao.js (R4): consome GET /api/relatorio/integracao e
   GET /api/produtos. Textos inseridos somente via textContent. */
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

  function falhar(mensagem) {
    var erro = $('integracao-erro');
    erro.hidden = false;
    $('integracao-erro-msg').textContent = mensagem;
  }

  function linha(celulas) {
    var tr = document.createElement('tr');
    celulas.forEach(function (valor) {
      var td = document.createElement('td');
      td.textContent = valor == null || valor === '' ? '—' : String(valor);
      tr.appendChild(td);
    });
    return tr;
  }

  function montar(relatorio, produtos) {
    var G = window.LIAACharts;
    var entrada = relatorio.entrada || {};
    var saida = relatorio.saida || {};
    var totalAnuncios = (produtos || []).reduce(function (soma, p) {
      return soma + ((p.anuncios || []).length);
    }, 0) || num(saida.anuncios_catalogo);

    definir('int-arquivos', fmt(entrada.arquivos_json));
    definir('int-avaliacoes', fmt(entrada.registros_total));
    definir('int-produtos', fmt(saida.produtos_catalogo));
    definir('int-anuncios', fmt(totalAnuncios));
    definir('int-sem-correspondencia',
      fmt((relatorio.sem_correspondencia || {}).total));

    var porPlataforma = relatorio.por_plataforma || {};
    var porProduto = relatorio.por_produto || {};
    var nomesProdutos = {};
    (produtos || []).forEach(function (p) {
      nomesProdutos[p.produto_ref] = p.nome_logico || p.produto_ref;
    });

    if (G) {
      G.barrasHorizontais($('grafico-int-plataformas'), [
        { rotulo: 'Amazon', valor: num(porPlataforma.amazon), cor: '#38bdf8' },
        { rotulo: 'Mercado Livre', valor: num(porPlataforma.mercadolivre), cor: '#818cf8' },
      ]);
      G.barrasHorizontais($('grafico-int-produtos'),
        Object.keys(porProduto).sort().map(function (ref) {
          return {
            rotulo: nomesProdutos[ref] || ref,
            valor: num(porProduto[ref]),
            cor: '#38bdf8',
          };
        }));
    }

    var corpoArquivos = $('corpo-arquivos');
    corpoArquivos.textContent = '';
    (relatorio.por_arquivo || []).forEach(function (arq) {
      corpoArquivos.appendChild(linha([
        arq.arquivo,
        Object.keys(arq.por_plataforma || {}).join(', ') || '—',
        Object.keys(arq.por_produto || {}).map(function (ref) {
          return (nomesProdutos[ref] || ref) + ' (' + fmt(arq.por_produto[ref]) + ')';
        }).join(', ') || '—',
        fmt(arq.registros_lidos),
        fmt(arq.sem_correspondencia),
      ]));
    });

    var corpoProdutos = $('corpo-produtos');
    corpoProdutos.textContent = '';
    (produtos || []).forEach(function (p) {
      var plataformas = [];
      (p.anuncios || []).forEach(function (a) {
        if (a.plataforma && plataformas.indexOf(a.plataforma) < 0) {
          plataformas.push(a.plataforma);
        }
      });
      corpoProdutos.appendChild(linha([
        p.nome_logico || p.produto_ref,
        p.produto_ref,
        p.categoria || '—',
        fmt((p.anuncios || []).length),
        plataformas.join(', ') || '—',
        fmt(porProduto[p.produto_ref]),
      ]));
    });

    var corpoAusentes = $('corpo-campos-ausentes');
    corpoAusentes.textContent = '';
    Object.keys(relatorio.campos_ausentes || {}).sort().forEach(function (campo) {
      var qtd = num(relatorio.campos_ausentes[campo]);
      if (qtd > 0) {
        corpoAusentes.appendChild(linha([campo, fmt(qtd)]));
      }
    });
    if (!corpoAusentes.children.length) {
      corpoAusentes.appendChild(linha(['Nenhum campo ausente registrado', '0']));
    }

    var semCorresp = relatorio.sem_correspondencia || {};
    var lista = $('sem-correspondencia-lista');
    lista.textContent = '';
    if (!semCorresp.total) {
      lista.textContent =
        'Nenhum registro ficou sem correspondência: todos os arquivos lidos foram associados a um produto do catálogo.';
    } else {
      (semCorresp.registros || []).forEach(function (reg) {
        var item = document.createElement('li');
        item.textContent = String(reg.id_registro || reg.arquivo || JSON.stringify(reg));
        lista.appendChild(item);
      });
    }
  }

  document.addEventListener('DOMContentLoaded', function () {
    var relatorioPromise = fetch('/api/relatorio/integracao', {
      headers: { Accept: 'application/json' },
    }).then(function (resp) {
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      return resp.json();
    });
    var produtosPromise = fetch('/api/produtos', {
      headers: { Accept: 'application/json' },
    }).then(function (resp) {
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      return resp.json();
    }).then(function (dados) {
      return dados.itens || [];
    }).catch(function () { return null; });

    relatorioPromise.then(function (relatorio) {
      return produtosPromise.then(function (produtos) {
        montar(relatorio, produtos);
      });
    }).catch(function () {
      falhar('Não foi possível carregar o relatório de integração (/api/relatorio/integracao). Verifique se o servidor local está em execução (python -X utf8 servidor.py). Nenhum valor é exibido como alternativa.');
    });
  });
})();
