// Aviso "Instalar app" do GranaSimples.
// Android/Chrome: usa o pedido de instalação do próprio navegador.
// iPhone: mostra como adicionar à Tela de Início pelo Safari.
(function () {
  var CHAVE = "gs_instalar_dispensado_ate";
  var DIAS_SEM_MOSTRAR = 7;

  function jaInstalado() {
    return window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
  }

  function dispensadoRecentemente() {
    try {
      var ate = parseInt(localStorage.getItem(CHAVE) || "0", 10);
      return Date.now() < ate;
    } catch (e) { return false; }
  }

  function dispensar() {
    try {
      localStorage.setItem(CHAVE, String(Date.now() + DIAS_SEM_MOSTRAR * 24 * 60 * 60 * 1000));
    } catch (e) {}
  }

  function criarAviso(texto, comBotaoInstalar) {
    var aviso = document.createElement("div");
    aviso.className = "aviso-instalar";
    aviso.setAttribute("role", "dialog");
    aviso.setAttribute("aria-label", "Instalar o GranaSimples");
    aviso.innerHTML =
      '<img src="/static/icons/icon-192.png" alt="" class="aviso-instalar-icone">' +
      '<div class="aviso-instalar-texto"><strong>Instale o GranaSimples</strong><span></span></div>' +
      '<div class="aviso-instalar-acoes">' +
      (comBotaoInstalar ? '<button type="button" class="aviso-instalar-sim">Instalar</button>' : "") +
      '<button type="button" class="aviso-instalar-nao">' + (comBotaoInstalar ? "Agora não" : "Entendi") + "</button>" +
      "</div>";
    aviso.querySelector(".aviso-instalar-texto span").textContent = texto;
    document.body.appendChild(aviso);
    requestAnimationFrame(function () { aviso.classList.add("visivel"); });
    aviso.querySelector(".aviso-instalar-nao").addEventListener("click", function () {
      dispensar();
      fechar(aviso);
    });
    return aviso;
  }

  function fechar(aviso) {
    aviso.classList.remove("visivel");
    setTimeout(function () { aviso.remove(); }, 250);
  }

  if (jaInstalado() || dispensadoRecentemente()) return;

  // Só dentro do app (depois de entrar), nunca na página inicial nem nas
  // telas de entrar e criar conta. E só depois de a pessoa usar um pouco.
  var dentroDoApp = document.documentElement.dataset.paginaApp === "1" ||
    (document.body && document.body.classList.contains("dashboard-page"));
  if (!dentroDoApp) return;
  var ESPERA_MS = 20000;

  window.addEventListener("beforeinstallprompt", function (evento) {
    evento.preventDefault();
    var pedido = evento;
    setTimeout(function () {
      if (document.querySelector(".aviso-instalar")) return;
      var aviso = criarAviso("Abra direto da tela inicial, como um app.", true);
      aviso.querySelector(".aviso-instalar-sim").addEventListener("click", function () {
        fechar(aviso);
        pedido.prompt();
        pedido.userChoice.then(function (escolha) {
          if (escolha.outcome !== "accepted") dispensar();
        });
      });
    }, ESPERA_MS);
  });

  window.addEventListener("appinstalled", function () {
    var aviso = document.querySelector(".aviso-instalar");
    if (aviso) fechar(aviso);
  });

  var ua = window.navigator.userAgent || "";
  var ehIphone = /iphone|ipad|ipod/i.test(ua) && /safari/i.test(ua) && !/crios|fxios/i.test(ua);
  if (ehIphone) {
    window.addEventListener("load", function () {
      setTimeout(function () {
        criarAviso("No Safari, toque em Compartilhar e depois em Adicionar à Tela de Início.", false);
      }, ESPERA_MS);
    });
  }
})();
