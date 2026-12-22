/*
 * Animações pequenas do GranaSimples:
 * - números dos cartões que giram até o valor certo;
 * - avisos empilhados no canto (toque ou passe o mouse para abrir a pilha);
 * - certinho que se desenha nos avisos de sucesso.
 * Quem pede menos movimento no aparelho vê tudo parado.
 */
(function () {
    "use strict";

    const reduzir = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    function numerosQueGiram() {
        if (reduzir) return;
        const alvos = document.querySelectorAll(".resumo-cards .finance-card strong");
        alvos.forEach((el, indice) => {
            if (el.dataset.odometro) return;
            const texto = el.textContent.trim();
            if (!/\d/.test(texto)) return;
            el.dataset.odometro = "1";

            const leitura = document.createElement("span");
            leitura.className = "sr-only";
            leitura.textContent = texto;

            const visual = document.createElement("span");
            visual.className = "odometro";
            visual.setAttribute("aria-hidden", "true");

            const fitas = [];
            for (const caractere of texto) {
                if (/\d/.test(caractere)) {
                    const casa = document.createElement("span");
                    casa.className = "odo-casa";
                    const fita = document.createElement("span");
                    fita.className = "odo-fita";
                    for (let volta = 0; volta < 2; volta += 1) {
                        for (let d = 0; d <= 9; d += 1) {
                            const n = document.createElement("span");
                            n.textContent = String(d);
                            fita.appendChild(n);
                        }
                    }
                    casa.appendChild(fita);
                    visual.appendChild(casa);
                    fitas.push({ fita, alvo: 10 + Number(caractere) });
                } else {
                    const sinal = document.createElement("span");
                    sinal.className = "odo-sinal";
                    sinal.textContent = caractere;
                    visual.appendChild(sinal);
                }
            }

            el.textContent = "";
            el.appendChild(leitura);
            el.appendChild(visual);

            // Da direita para a esquerda, como um contador de verdade.
            const total = fitas.length;
            fitas.forEach(({ fita, alvo }, i) => {
                fita.style.transitionDelay = `${indice * 60 + (total - 1 - i) * 45}ms`;
            });
            window.requestAnimationFrame(() => {
                window.requestAnimationFrame(() => {
                    fitas.forEach(({ fita, alvo }) => {
                        fita.style.transform = `translateY(calc(-1.1em * ${alvo}))`;
                    });
                });
            });
        });
    }

    function certinho() {
        const svgNS = "http://www.w3.org/2000/svg";
        const svg = document.createElementNS(svgNS, "svg");
        svg.setAttribute("class", "certinho");
        svg.setAttribute("viewBox", "0 0 24 24");
        svg.setAttribute("aria-hidden", "true");
        const circulo = document.createElementNS(svgNS, "circle");
        circulo.setAttribute("cx", "12");
        circulo.setAttribute("cy", "12");
        circulo.setAttribute("r", "10");
        circulo.setAttribute("pathLength", "1");
        const traco = document.createElementNS(svgNS, "path");
        traco.setAttribute("d", "M7.5 12.4l3.1 3.1 6-6.6");
        traco.setAttribute("pathLength", "1");
        svg.appendChild(circulo);
        svg.appendChild(traco);
        return svg;
    }

    function avisos() {
        document.querySelectorAll(".toast-container").forEach((pilha) => {
            pilha.querySelectorAll(".toast-sucesso").forEach((toast) => {
                if (!toast.querySelector(".certinho")) toast.prepend(certinho());
            });

            const reindexar = () => {
                const vivos = Array.from(pilha.querySelectorAll(".toast:not(.toast-esconder)"));
                let y = 0;
                vivos.forEach((toast, i) => {
                    toast.style.setProperty("--i", String(i));
                    toast.style.setProperty("--y", `${y}px`);
                    toast.classList.toggle("is-frente", i === 0);
                    y += toast.offsetHeight + 8;
                });
                const primeiro = vivos[0] ? vivos[0].offsetHeight : 0;
                pilha.style.setProperty("--n", String(vivos.length));
                pilha.style.setProperty("--altura-fechada", `${primeiro + Math.min(vivos.length - 1, 2) * 10}px`);
                pilha.style.setProperty("--altura-aberta", `${Math.max(0, y - 8)}px`);
                pilha.classList.toggle("is-pilha", vivos.length > 1);
                if (vivos.length <= 1) pilha.classList.remove("is-aberta");
            };

            pilha.addEventListener("animationend", (e) => {
                if (e.target.classList && e.target.classList.contains("toast-esconder")) {
                    e.target.remove();
                    reindexar();
                }
            });
            pilha.addEventListener("click", (e) => {
                if (e.target.closest(".toast-fechar")) {
                    setTimeout(reindexar, 0);
                    return;
                }
                if (pilha.classList.contains("is-pilha")) pilha.classList.toggle("is-aberta");
            });

            // Os avisos que somem sozinhos ganham a classe de saída pelo dashboard.js.
            new MutationObserver((registros) => {
                if (registros.some((r) => r.type === "childList" || (r.target !== pilha && r.target.classList.contains("toast")))) reindexar();
            }).observe(pilha, { subtree: true, attributes: true, attributeFilter: ["class"], childList: true });
            reindexar();
        });
    }

    let iniciado = false;
    function iniciar() {
        if (iniciado) return;
        iniciado = true;
        numerosQueGiram();
        avisos();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", iniciar);
    } else {
        iniciar();
    }
})();
