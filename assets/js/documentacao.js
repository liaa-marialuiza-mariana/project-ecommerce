/* LIAA — documentacao.js (R9): botão "Copiar" nos blocos de código das
   páginas de Metodologia/Documentação. Sem dependências; clipboard com
   fallback para execCommand, como no Index. */
(function () {
  'use strict';

  document.querySelectorAll('pre.bloco-codigo').forEach(function (pre) {
    var botao = document.createElement('button');
    botao.type = 'button';
    botao.className = 'btn btn-discreto btn-copiar-codigo';
    botao.textContent = 'Copiar';
    botao.setAttribute('aria-label', 'Copiar bloco de código');
    pre.parentNode.insertBefore(botao, pre);
    botao.addEventListener('click', function () {
      var texto = pre.textContent;
      function ok() {
        botao.textContent = 'Copiado';
        setTimeout(function () { botao.textContent = 'Copiar'; }, 1600);
      }
      function fallback() {
        var area = document.createElement('textarea');
        area.value = texto;
        area.style.position = 'fixed';
        area.style.opacity = '0';
        document.body.appendChild(area);
        area.select();
        try { document.execCommand('copy'); ok(); } catch (e) { /* sem suporte */ }
        document.body.removeChild(area);
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(texto).then(ok, fallback);
      } else {
        fallback();
      }
    });
  });
})();
