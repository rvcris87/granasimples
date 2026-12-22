(function () {
    const storageKey = "granasimples-theme";

    function getInitialTheme() {
        const savedTheme = localStorage.getItem(storageKey);
        if (savedTheme === "light" || savedTheme === "dark") return savedTheme;
        // O tema claro é o padrão; o escuro fica a um toque, em Mais.
        return "light";
    }

    function applyTheme(theme) {
        document.documentElement.dataset.theme = theme;
        document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
            const nextLabel = theme === "dark" ? "Ativar tema claro" : "Ativar tema escuro";
            button.setAttribute("aria-label", nextLabel);
            button.setAttribute("title", nextLabel);
        });
        // Em Configurações, o botão do tema que está ligado aparece marcado.
        document.querySelectorAll("[data-tema-escolher]").forEach((botao) => {
            botao.setAttribute("aria-pressed", botao.dataset.temaEscolher === theme ? "true" : "false");
        });
    }

    applyTheme(getInitialTheme());

    window.GranaTheme = {
        get current() {
            return document.documentElement.dataset.theme || getInitialTheme();
        },
        toggle() {
            const nextTheme = this.current === "dark" ? "light" : "dark";
            localStorage.setItem(storageKey, nextTheme);
            applyTheme(nextTheme);
            window.dispatchEvent(new CustomEvent("grana-theme-change", { detail: { theme: nextTheme } }));
        }
    };

    // A cor nova se espalha em círculo a partir do botão tocado.
    function trocarComEfeito(botao) {
        const reduzir = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        if (!document.startViewTransition || reduzir || !botao) {
            window.GranaTheme.toggle();
            return;
        }
        const caixa = botao.getBoundingClientRect();
        const x = caixa.left + caixa.width / 2;
        const y = caixa.top + caixa.height / 2;
        const raio = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));
        const transicao = document.startViewTransition(() => window.GranaTheme.toggle());
        transicao.ready.then(() => {
            document.documentElement.animate(
                { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${raio}px at ${x}px ${y}px)`] },
                { duration: 560, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)", pseudoElement: "::view-transition-new(root)" }
            );
        }).catch(() => {});
    }

    document.addEventListener("DOMContentLoaded", () => {
        applyTheme(window.GranaTheme.current);
        document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
            button.addEventListener("click", (evento) => trocarComEfeito(evento.currentTarget));
        });

        document.querySelectorAll("[data-tema-escolher]").forEach((botao) => {
            botao.addEventListener("click", (evento) => {
                if (botao.dataset.temaEscolher !== window.GranaTheme.current) trocarComEfeito(evento.currentTarget);
            });
        });

        // Escolher o mês já mostra o mês; o botão fica só para quem está sem JavaScript.
        document.querySelectorAll("[data-mes-automatico]").forEach((form) => {
            const campo = form.querySelector('input[type="month"]');
            const botao = form.querySelector("[data-mes-botao]");
            if (!campo) return;
            if (botao) botao.hidden = true;
            campo.addEventListener("change", () => {
                if (campo.value) form.submit();
            });
        });

        const mobileToggle = document.querySelector("[data-mobile-nav-toggle]");
        const nav = document.querySelector("[data-mobile-nav]");
        if (mobileToggle && nav) {
            const usarIcone = mobileToggle.querySelector("use");
            const atualizar = (isOpen) => {
                mobileToggle.setAttribute("aria-expanded", String(isOpen));
                mobileToggle.setAttribute("aria-label", isOpen ? "Fechar menu" : "Abrir menu");
                if (usarIcone) {
                    const href = usarIcone.getAttribute("href") || "";
                    usarIcone.setAttribute("href", href.replace(/#(menu|x)$/, isOpen ? "#x" : "#menu"));
                }
            };
            mobileToggle.addEventListener("click", () => atualizar(nav.classList.toggle("is-open")));
            nav.querySelectorAll("a").forEach((link) => {
                link.addEventListener("click", () => {
                    nav.classList.remove("is-open");
                    atualizar(false);
                });
            });
        }
    });
})();
