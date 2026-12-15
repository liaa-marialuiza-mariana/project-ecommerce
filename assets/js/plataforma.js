/* Plataforma LIAA — R1: navegação lateral compartilhada (progressivo).
   Marca a página ativa pela URL e controla o menu em telas pequenas.
   Sem JavaScript, a navegação continua visível no desktop e é forçada
   visível no mobile via <noscript> nas páginas. */
(function () {
  'use strict';

  var paginaAtual = (window.location.pathname.split('/').pop() || 'index.html').toLowerCase();
  if (paginaAtual === '') paginaAtual = 'index.html';

  document.querySelectorAll('.lista-menu a').forEach(function (link) {
    var href = (link.getAttribute('href') || '').split('/').pop().toLowerCase();
    var ativa = href === paginaAtual;
    link.classList.toggle('ativa', ativa);
    if (ativa) {
      link.setAttribute('aria-current', 'page');
    } else {
      link.removeAttribute('aria-current');
    }
  });

  var botao = document.querySelector('.menu-btn-plataforma');
  if (!botao) return;

  function fecharMenu() {
    document.body.classList.remove('nav-aberta');
    botao.setAttribute('aria-expanded', 'false');
    botao.textContent = 'Abrir menu';
  }

  botao.addEventListener('click', function () {
    var aberta = document.body.classList.toggle('nav-aberta');
    botao.setAttribute('aria-expanded', aberta ? 'true' : 'false');
    botao.textContent = aberta ? 'Fechar menu' : 'Abrir menu';
  });

  document.querySelectorAll('.lista-menu a').forEach(function (link) {
    link.addEventListener('click', function () {
      if (window.innerWidth <= 860) fecharMenu();
    });
  });

  document.addEventListener('keydown', function (evento) {
    if (evento.key === 'Escape' && document.body.classList.contains('nav-aberta')) {
      fecharMenu();
      botao.focus();
    }
  });

  window.addEventListener('resize', function () {
    if (window.innerWidth > 860) fecharMenu();
  });
})();
