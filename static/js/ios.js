/*
 * Detalhes de app de iOS:
 * - título grande que encolhe e vira uma barra fixa ao rolar;
 * - deslizar uma transação para a esquerda mostra "Apagar"
 *   (o toque em Apagar ainda pede confirmação antes de excluir);
 * - interruptor dos gastos fixos muda na hora, antes de a página recarregar.
 */
(function () {
    "use strict";

    function tituloQueEncolhe() {
        const barra = document.querySelector("[data-barra-compacta]");
        const titulo = document.querySelector(".topbar h1");
        if (!barra || !titulo) return;

        let agendado = false;
        const atualizar = () => {
            agendado = false;
            if (window.getComputedStyle(barra).display === "none") {
                titulo.style.opacity = "";
                barra.classList.remove("is-visivel");
                return;
            }
            const caixa = titulo.getBoundingClientRect();
            const alturaBarra = barra.offsetHeight || 44;
            // 0 com o título todo à vista, 1 quando ele some por baixo da barra.
            const progresso = Math.min(1, Math.max(0, (alturaBarra + 20 - caixa.bottom) / 20));
            titulo.style.opacity = String(1 - progresso);
            barra.classList.toggle("is-visivel", progresso >= 1);
        };
        const agendar = () => {
            if (agendado) return;
            agendado = true;
            window.requestAnimationFrame(atualizar);
        };
        window.addEventListener("scroll", agendar, { passive: true });
        window.addEventListener("resize", agendar);
        document.addEventListener("click", (e) => {
            if (e.target.closest("[data-section-link]")) setTimeout(agendar, 50);
        });
        atualizar();
    }

    function deslizarParaApagar() {
        const LARGURA = 160;
        let aberto = null;

        const fechar = (item) => {
            if (!item) return;
            item.classList.remove("is-aberto");
            const card = item.querySelector(".transacao-card");
            if (card) card.style.transform = "";
            if (aberto === item) aberto = null;
        };

        document.querySelectorAll("[data-deslize]").forEach((item) => {
            const card = item.querySelector(".transacao-card");
            if (!card) return;
            let inicioX = 0;
            let inicioY = 0;
            let base = 0;
            let arrastando = false;
            let decidido = false;

            card.addEventListener("touchstart", (e) => {
                if (e.touches.length !== 1 || item.classList.contains("is-editando")) {
                    decidido = true;
                    arrastando = false;
                    return;
                }
                if (aberto && aberto !== item) fechar(aberto);
                inicioX = e.touches[0].clientX;
                inicioY = e.touches[0].clientY;
                base = item.classList.contains("is-aberto") ? -LARGURA : 0;
                arrastando = false;
                decidido = false;
            }, { passive: true });

            card.addEventListener("touchmove", (e) => {
                const dx = e.touches[0].clientX - inicioX;
                const dy = e.touches[0].clientY - inicioY;
                if (!decidido) {
                    if (Math.abs(dx) < 8 && Math.abs(dy) < 8) return;
                    decidido = true;
                    arrastando = Math.abs(dx) > Math.abs(dy);
                    if (arrastando) item.classList.add("is-arrastando");
                }
                if (!arrastando) return;
                e.preventDefault();
                const x = Math.min(0, Math.max(-LARGURA * 1.4, base + dx));
                card.style.transform = `translateX(${x}px)`;
            }, { passive: false });

            const soltar = (e) => {
                if (!arrastando) return;
                item.classList.remove("is-arrastando");
                const dx = (e.changedTouches ? e.changedTouches[0].clientX : inicioX) - inicioX;
                const final = base + dx;
                if (final < -LARGURA / 2) {
                    item.classList.add("is-aberto");
                    card.style.transform = `translateX(${-LARGURA}px)`;
                    aberto = item;
                } else {
                    fechar(item);
                }
                arrastando = false;
            };
            card.addEventListener("touchend", soltar);
            card.addEventListener("touchcancel", soltar);

            // Com a linha aberta, um toque nela fecha em vez de abrir a edição.
            card.addEventListener("click", (e) => {
                if (item.classList.contains("is-aberto")) {
                    e.preventDefault();
                    e.stopPropagation();
                    fechar(item);
                }
            }, true);

            const apagar = item.querySelector(".deslize-apagar");
            if (apagar) {
                apagar.addEventListener("click", () => {
                    // A confirmação vem do formulário; se a pessoa cancelar, a linha volta.
                    setTimeout(() => {
                        if (!item.classList.contains("is-saindo")) fechar(item);
                    }, 0);
                });
            }
            const editar = item.querySelector("[data-deslize-editar]");
            if (editar) {
                editar.addEventListener("click", () => {
                    fechar(item);
                    const abrir = item.querySelector("[data-alternar-edicao]");
                    if (abrir && abrir.getAttribute("aria-expanded") !== "true") abrir.click();
                });
            }
        });

        document.addEventListener("touchstart", (e) => {
            if (aberto && !aberto.contains(e.target)) fechar(aberto);
        }, { passive: true });
    }

    function interruptores() {
        document.querySelectorAll("[data-switch]").forEach((botao) => {
            botao.addEventListener("click", () => {
                const ligado = botao.getAttribute("aria-checked") === "true";
                botao.setAttribute("aria-checked", ligado ? "false" : "true");
            });
        });
    }

    function edicaoDeTransacoes() {
        document.querySelectorAll("[data-alternar-edicao]").forEach((botao) => {
            const form = document.getElementById(botao.getAttribute("aria-controls"));
            if (!form) return;
            const item = botao.closest("[data-deslize]");
            const definir = (aberto) => {
                form.hidden = !aberto;
                botao.setAttribute("aria-expanded", aberto ? "true" : "false");
                if (item) item.classList.toggle("is-editando", aberto);
                if (aberto) {
                    const primeiro = form.querySelector("input:not([type=hidden]), select");
                    if (primeiro) primeiro.focus();
                }
            };
            botao.addEventListener("click", () => definir(form.hidden));
            // No celular os botões da linha ficam escondidos: tocar na linha abre a edição.
            const cartao = botao.closest(".transacao-card");
            if (cartao) {
                cartao.addEventListener("click", (e) => {
                    if (!window.matchMedia("(max-width: 600px)").matches) return;
                    if (e.target.closest("form, button, a, input, select, label")) return;
                    definir(form.hidden);
                });
            }
            const cancelar = form.querySelector("[data-cancelar-edicao]");
            if (cancelar) {
                cancelar.addEventListener("click", () => {
                    form.reset();
                    definir(false);
                    botao.focus();
                });
            }
            form.addEventListener("keydown", (e) => {
                if (e.key === "Escape") {
                    definir(false);
                    botao.focus();
                }
            });
        });
    }

    let iniciado = false;

    function iniciar() {
        if (iniciado) return;
        iniciado = true;
        tituloQueEncolhe();
        deslizarParaApagar();
        interruptores();
        edicaoDeTransacoes();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", iniciar);
    } else {
        iniciar();
    }
})();
