document.addEventListener("DOMContentLoaded", () => {
    // No computador o cursor já começa no primeiro campo.
    // No celular não, para o teclado não abrir sozinho e cobrir a tela.
    const primeiroCampo = document.querySelector("[data-foco-inicial]");
    if (primeiroCampo && window.matchMedia("(min-width: 900px) and (hover: hover)").matches) {
        primeiroCampo.focus();
    }

    document.querySelectorAll(".password-toggle").forEach((botao) => {
        botao.addEventListener("click", () => {
            const campo = botao.parentElement.querySelector("input");
            const mostrar = campo.type === "password";

            campo.type = mostrar ? "text" : "password";
            botao.textContent = mostrar ? "Ocultar" : "Mostrar";
            botao.setAttribute("aria-label", mostrar ? "Ocultar senha" : "Mostrar senha");
        });
    });

    // Avisos: todos têm botão de fechar e somem sozinhos.
    // Erros ficam um pouco mais na tela, para dar tempo de ler.
    document.querySelectorAll(".toast").forEach((toast) => {
        const fecharAviso = () => {
            if (toast.classList.contains("toast-esconder")) return;
            toast.classList.add("toast-esconder");
            setTimeout(() => toast.remove(), 320);
        };

        const fechar = document.createElement("button");
        fechar.type = "button";
        fechar.className = "toast-fechar";
        fechar.setAttribute("aria-label", "Fechar aviso");
        fechar.textContent = "\u00d7";
        fechar.addEventListener("click", fecharAviso);
        toast.appendChild(fechar);

        const tempo = toast.classList.contains("toast-erro") ? 6000 : 4000;
        let timer = setTimeout(fecharAviso, tempo);
        toast.addEventListener("mouseenter", () => clearTimeout(timer));
        toast.addEventListener("mouseleave", () => { timer = setTimeout(fecharAviso, 2000); });
    });
});
