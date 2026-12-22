// Figuras de traço nos estados vazios (biblioteca hairline, MIT, @lucasmarkes/hairline).
// Carrega só quando a página tem um estado vazio com figura; se a rede falhar,
// o estado vazio continua com texto e botão.
const alvos = document.querySelectorAll("[data-hairline]");

if (alvos.length) {
    import("https://cdn.jsdelivr.net/npm/@lucasmarkes/hairline@0.5.1/+esm")
        .then((hairline) => {
            alvos.forEach((alvo) => {
                const figura = hairline[alvo.dataset.hairline];
                if (typeof figura !== "function") return;
                figura(alvo, {
                    intensity: 0.4,
                    label: alvo.dataset.hairlineLabel || undefined
                });
            });
        })
        .catch(() => {});
}
