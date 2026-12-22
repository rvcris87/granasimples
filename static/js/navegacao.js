// Barra de baixo no celular, painel "Mais" e painel de lançamento rápido.
document.addEventListener("DOMContentLoaded", () => {
    const SECOES_DA_BARRA = ["visao-geral", "transacoes", "metas"];
    const sheetMais = document.getElementById("sheet-mais");
    const sheetLancamento = document.getElementById("sheet-lancamento");
    const botaoMais = document.querySelector("[data-abrir-mais]");

    function abrir(dialogo) {
        if (!dialogo) return;
        if (typeof dialogo.showModal === "function") {
            if (!dialogo.open) dialogo.showModal();
        } else {
            dialogo.setAttribute("open", "");
        }
    }

    function fechar(dialogo) {
        if (!dialogo) return;
        if (typeof dialogo.close === "function") {
            dialogo.close();
        } else {
            dialogo.removeAttribute("open");
        }
    }

    // Fecha ao tocar fora do painel.
    document.querySelectorAll("dialog.sheet").forEach((dialogo) => {
        dialogo.addEventListener("click", (evento) => {
            if (evento.target === dialogo) fechar(dialogo);
        });
        dialogo.querySelectorAll("[data-fechar-sheet]").forEach((el) => {
            el.addEventListener("click", () => fechar(dialogo));
        });
    });

    botaoMais?.addEventListener("click", () => abrir(sheetMais));

    // "Mais" fica marcado quando a seção aberta está dentro dele.
    function marcarMais() {
        if (!botaoMais) return;
        const secao = window.location.hash.replace("#", "") || "visao-geral";
        const dentroDoMais = !SECOES_DA_BARRA.includes(secao);
        botaoMais.classList.toggle("ativo", dentroDoMais);
    }
    window.addEventListener("hashchange", marcarMais);
    marcarMais();

    // Painel de lançamento
    const form = document.querySelector("[data-lancamento-form]");
    if (!form || !sheetLancamento) return;

    const campoValor = form.querySelector("[data-lancamento-valor]");
    const campoData = form.querySelector('input[name="data"]');
    const radiosTipo = form.querySelectorAll('input[name="tipo"]');
    const radiosCategoria = form.querySelectorAll('input[name="categoria_id"]');
    const botoesData = form.querySelectorAll("[data-data-rapida]");
    const CHAVE_ULTIMA = "granasimples:ultima-categoria";

    function tipoAtual() {
        return form.querySelector('input[name="tipo"]:checked')?.value || "saida";
    }

    function lerUltimas() {
        try {
            return JSON.parse(localStorage.getItem(CHAVE_ULTIMA) || "{}");
        } catch (erro) {
            return {};
        }
    }

    function filtrarCategorias() {
        const tipo = tipoAtual();
        let marcadaEscondida = false;
        radiosCategoria.forEach((radio) => {
            if (!radio.dataset.tipo) return;
            const esconder = radio.dataset.tipo !== tipo;
            const rotulo = form.querySelector(`label[for="${radio.id}"]`);
            radio.disabled = esconder;
            if (rotulo) rotulo.hidden = esconder;
            if (esconder && radio.checked) marcadaEscondida = true;
        });
        const ultima = lerUltimas()[tipo];
        const radioUltima = ultima ? form.querySelector(`#lanc-cat-${CSS.escape(String(ultima))}`) : null;
        if (radioUltima && !radioUltima.disabled) {
            radioUltima.checked = true;
        } else if (marcadaEscondida) {
            form.querySelector("#lanc-cat-nenhuma").checked = true;
        }
    }

    function dataLocal(diasAtras) {
        const d = new Date();
        d.setDate(d.getDate() - diasAtras);
        const mes = String(d.getMonth() + 1).padStart(2, "0");
        const dia = String(d.getDate()).padStart(2, "0");
        return `${d.getFullYear()}-${mes}-${dia}`;
    }

    function marcarDataRapida() {
        botoesData.forEach((botao) => {
            const igual = campoData.value === dataLocal(Number(botao.dataset.dataRapida));
            botao.setAttribute("aria-pressed", String(igual));
        });
    }

    botoesData.forEach((botao) => {
        botao.addEventListener("click", () => {
            campoData.value = dataLocal(Number(botao.dataset.dataRapida));
            marcarDataRapida();
        });
    });
    campoData?.addEventListener("change", marcarDataRapida);
    radiosTipo.forEach((radio) => radio.addEventListener("change", filtrarCategorias));

    form.addEventListener("submit", () => {
        const escolhida = form.querySelector('input[name="categoria_id"]:checked');
        if (escolhida && escolhida.value) {
            const ultimas = lerUltimas();
            ultimas[tipoAtual()] = escolhida.value;
            try {
                localStorage.setItem(CHAVE_ULTIMA, JSON.stringify(ultimas));
            } catch (erro) {
                // Sem armazenamento local: só não lembra a categoria.
            }
        }
    });

    document.querySelectorAll("[data-abrir-lancamento]").forEach((gatilho) => {
        gatilho.addEventListener("click", (evento) => {
            evento.preventDefault();
            fechar(sheetMais);
            filtrarCategorias();
            marcarDataRapida();
            abrir(sheetLancamento);
            window.setTimeout(() => campoValor?.focus(), 60);
        });
    });

    filtrarCategorias();
    marcarDataRapida();
});
