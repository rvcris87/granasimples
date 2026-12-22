// Gráfico "Saldo ao longo do tempo": curva suave com área em degradê, etiqueta
// do último valor, linha tracejada com ponto e data ao passar o dedo ou o mouse,
// cabeçalho que mostra o valor do dia marcado e botões de período.
// Desenhado em SVG, sem biblioteca. Estilo baseado no exemplo que a Cris mandou.
(() => {
    const NS = "http://www.w3.org/2000/svg";
    const DIA_MS = 86_400_000;
    const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
    const PERIODOS = [
        { rotulo: "1S", dias: 7, nome: "Última semana", frase: "na última semana" },
        { rotulo: "1M", dias: 30, nome: "Último mês", frase: "no último mês" },
        { rotulo: "3M", dias: 90, nome: "Últimos 3 meses", frase: "nos últimos 3 meses" },
        { rotulo: "6M", dias: 180, nome: "Últimos 6 meses", frase: "nos últimos 6 meses" },
        { rotulo: "1A", dias: 365, nome: "Último ano", frase: "no último ano" },
        { rotulo: "MÁX", dias: null, nome: "Todo o histórico", frase: "em todo o histórico" }
    ];
    const MOEDA = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
    const EIXO = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 0, maximumFractionDigits: 0 });
    const EIXO_COMPACTO = new Intl.NumberFormat("pt-BR", { notation: "compact", maximumFractionDigits: 1 });
    const reduzirMovimento = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    // Moeda com o menos tipográfico: − R$ 50,00
    function moeda(valor) {
        const texto = MOEDA.format(Math.abs(valor)).replace(/\u00a0/g, " ");
        return valor < 0 ? `\u2212 ${texto}` : texto;
    }

    function moedaComSinal(valor) {
        if (valor > 0) return `+ ${moeda(valor)}`;
        return moeda(valor);
    }

    function percentual(valor) {
        if (!Number.isFinite(valor)) return "";
        const sinal = valor > 0 ? "+" : valor < 0 ? "\u2212" : "";
        return `${sinal}${Math.abs(valor).toFixed(1).replace(".", ",")}%`;
    }

    function eixo(valor, compacto = Math.abs(valor) >= 10_000) {
        const formato = compacto ? EIXO_COMPACTO : EIXO;
        const texto = formato.format(Math.abs(valor));
        return valor < 0 ? `\u2212${texto}` : texto;
    }

    function dataCurta(t) {
        const d = new Date(t);
        return `${d.getUTCDate()} ${MESES[d.getUTCMonth()]}`;
    }

    function dataLonga(t) {
        const d = new Date(t);
        return `${d.getUTCDate()} ${MESES[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
    }

    // Até "alvo" marcas redondas entre min e max.
    function marcas(min, max, alvo = 3) {
        if (!Number.isFinite(min) || !Number.isFinite(max)) return [0];
        if (max === min) {
            const folga = Math.max(Math.abs(max) * 0.1, 10);
            min -= folga;
            max += folga;
        }
        const bruto = (max - min) / alvo;
        const grandeza = Math.pow(10, Math.floor(Math.log10(bruto)));
        const norma = bruto / grandeza;
        const passo = (norma >= 7.5 ? 10 : norma >= 3.5 ? 5 : norma >= 2.25 ? 2.5 : norma >= 1.5 ? 2 : 1) * grandeza;
        const lista = [];
        for (let v = Math.floor(min / passo) * passo; v <= max + passo * 0.001; v += passo) {
            lista.push(Math.round(v / passo) * passo);
        }
        if (lista[lista.length - 1] < max) lista.push(lista[lista.length - 1] + passo);
        return lista;
    }

    // Curva suave que passa pelos pontos sem criar picos entre eles (cúbica monotônica).
    function curvaMonotonica(p) {
        const n = p.length;
        if (!n) return "";
        if (n === 1) return `M${p[0].x},${p[0].y}`;
        const dx = [];
        const inclinacao = [];
        for (let i = 0; i < n - 1; i += 1) {
            dx[i] = p[i + 1].x - p[i].x;
            inclinacao[i] = dx[i] === 0 ? 0 : (p[i + 1].y - p[i].y) / dx[i];
        }
        const tangente = new Array(n);
        tangente[0] = inclinacao[0];
        tangente[n - 1] = inclinacao[n - 2];
        for (let i = 1; i < n - 1; i += 1) {
            if (inclinacao[i - 1] * inclinacao[i] <= 0) {
                tangente[i] = 0;
            } else {
                const w1 = 2 * dx[i] + dx[i - 1];
                const w2 = dx[i] + 2 * dx[i - 1];
                tangente[i] = (w1 + w2) / (w1 / inclinacao[i - 1] + w2 / inclinacao[i]);
            }
        }
        let d = `M${p[0].x.toFixed(2)},${p[0].y.toFixed(2)}`;
        for (let i = 0; i < n - 1; i += 1) {
            const c1x = p[i].x + dx[i] / 3;
            const c1y = p[i].y + (tangente[i] * dx[i]) / 3;
            const c2x = p[i + 1].x - dx[i] / 3;
            const c2y = p[i + 1].y - (tangente[i + 1] * dx[i]) / 3;
            d += `C${c1x.toFixed(2)},${c1y.toFixed(2)} ${c2x.toFixed(2)},${c2y.toFixed(2)} ${p[i + 1].x.toFixed(2)},${p[i + 1].y.toFixed(2)}`;
        }
        return d;
    }

    function el(tag, atributos = {}, pai) {
        const no = document.createElementNS(NS, tag);
        Object.entries(atributos).forEach(([chave, valor]) => no.setAttribute(chave, valor));
        if (pai) pai.appendChild(no);
        return no;
    }

    function iniciar(raiz) {
        let serie = [];
        try {
            serie = JSON.parse(raiz.dataset.serie || "[]")
                .map(([dia, valor]) => ({ t: Date.parse(`${dia}T00:00:00Z`), v: Number(valor) }))
                .filter((p) => Number.isFinite(p.t) && Number.isFinite(p.v));
        } catch (erro) {
            serie = [];
        }

        const area = raiz.querySelector("[data-grafico-area]");
        const cabValor = raiz.querySelector("[data-grafico-valor]");
        const cabVariacao = raiz.querySelector("[data-grafico-variacao]");
        const cabData = raiz.querySelector("[data-grafico-data]");
        const seletor = raiz.querySelector("[data-grafico-periodos]");
        const resumo = raiz.querySelector("[data-grafico-resumo]");

        if (serie.length < 2) {
            raiz.classList.add("is-vazio");
            return;
        }

        // Período inicial: o menor que já tem dados bastantes para uma curva.
        const totalDias = Math.round((serie[serie.length - 1].t - serie[0].t) / DIA_MS) + 1;
        let periodo = PERIODOS.find((p) => p.rotulo === (raiz.dataset.periodo || "3M")) || PERIODOS[2];
        if (periodo.dias && totalDias < Math.min(periodo.dias, 30)) periodo = PERIODOS[5];

        let pontos = [];
        let marcado = null;
        let largura = 0;
        const altura = raiz.classList.contains("is-compacto") ? 180 : 220;
        const margem = { cima: 12, direita: 64, baixo: 28, esquerda: 4 };
        let svg;
        let refs = {};

        // Botões de período
        const botoes = PERIODOS.map((p) => {
            const botao = document.createElement("button");
            botao.type = "button";
            botao.className = "periodo-tab";
            botao.setAttribute("role", "tab");
            botao.textContent = p.rotulo;
            botao.setAttribute("aria-label", p.nome);
            botao.addEventListener("click", () => trocarPeriodo(p, true));
            seletor.appendChild(botao);
            return botao;
        });
        const trilho = document.createElement("span");
        trilho.className = "periodo-thumb";
        trilho.setAttribute("aria-hidden", "true");
        seletor.prepend(trilho);

        seletor.addEventListener("keydown", (evento) => {
            const atual = PERIODOS.indexOf(periodo);
            let novo = null;
            if (evento.key === "ArrowRight") novo = Math.min(PERIODOS.length - 1, atual + 1);
            if (evento.key === "ArrowLeft") novo = Math.max(0, atual - 1);
            if (evento.key === "Home") novo = 0;
            if (evento.key === "End") novo = PERIODOS.length - 1;
            if (novo === null) return;
            evento.preventDefault();
            trocarPeriodo(PERIODOS[novo], true);
            botoes[novo].focus();
        });

        function moverTrilho() {
            const ativo = botoes[PERIODOS.indexOf(periodo)];
            if (!ativo) return;
            trilho.style.width = `${ativo.offsetWidth}px`;
            trilho.style.transform = `translateX(${ativo.offsetLeft - 2}px)`;
        }

        function recorte() {
            if (!periodo.dias) return serie;
            const limite = serie[serie.length - 1].t - (periodo.dias - 1) * DIA_MS;
            const parte = serie.filter((p) => p.t >= limite);
            return parte.length >= 2 ? parte : serie.slice(-2);
        }

        function atualizarCabecalho() {
            const inicio = pontos[0];
            const dia = marcado === null ? pontos[pontos.length - 1] : pontos[marcado];
            const diferenca = dia.v - inicio.v;
            const pct = inicio.v !== 0 ? (diferenca / Math.abs(inicio.v)) * 100 : NaN;
            cabValor.textContent = moeda(dia.v);
            cabVariacao.textContent = `${moedaComSinal(diferenca)}${Number.isFinite(pct) ? ` (${percentual(pct)})` : ""}`;
            cabVariacao.classList.toggle("entrada", diferenca > 0);
            cabVariacao.classList.toggle("saida", diferenca < 0);
            cabData.textContent = marcado === null
                ? `${periodo.frase}, até ${dataCurta(dia.t)}`
                : `em ${dataLonga(dia.t)}, desde ${dataCurta(inicio.t)}`;
        }

        function desenhar(animar) {
            largura = area.clientWidth;
            if (!largura) return;
            area.replaceChildren();

            const parte = recorte();
            const valores = parte.map((p) => p.v);
            const ticks = marcas(Math.min(...valores), Math.max(...valores));
            const yMin = ticks[0];
            const yMax = ticks[ticks.length - 1];
            const compacto = Math.max(...ticks.map((v) => Math.abs(v))) >= 10_000;
            const x0 = margem.esquerda;
            const x1 = largura - margem.direita;
            const y0 = margem.cima;
            const y1 = altura - margem.baixo;
            const escalaX = (t) => x0 + ((t - parte[0].t) / Math.max(1, parte[parte.length - 1].t - parte[0].t)) * (x1 - x0);
            const escalaY = (v) => y1 - ((v - yMin) / Math.max(1e-9, yMax - yMin)) * (y1 - y0);
            pontos = parte.map((p) => ({ ...p, x: escalaX(p.t), y: escalaY(p.v) }));

            const sobe = pontos[pontos.length - 1].v >= pontos[0].v;
            raiz.dataset.direcao = sobe ? "sobe" : "desce";

            svg = el("svg", {
                class: "grafico-svg",
                viewBox: `0 0 ${largura} ${altura}`,
                width: largura,
                height: altura,
                tabindex: "0",
                role: "img",
                "aria-label": `Saldo ${periodo.frase}: começou em ${moeda(pontos[0].v)} e está em ${moeda(pontos[pontos.length - 1].v)}`
            }, area);

            const defs = el("defs", {}, svg);
            const idGradiente = `grad-${raiz.id || "saldo"}`;
            const gradiente = el("linearGradient", { id: idGradiente, x1: "0", y1: "0", x2: "0", y2: "1" }, defs);
            el("stop", { offset: "0%", "stop-color": "currentColor", "stop-opacity": "0.24" }, gradiente);
            el("stop", { offset: "100%", "stop-color": "currentColor", "stop-opacity": "0" }, gradiente);

            // Grade e eixo dos valores
            const grade = el("g", { class: "grafico-grade" }, svg);
            ticks.forEach((v) => {
                const y = escalaY(v);
                el("line", { x1: x0, x2: x1, y1: y, y2: y }, grade);
                const rotulo = el("text", { x: x1 + 8, y: y + 4, class: "grafico-eixo" }, grade);
                rotulo.textContent = eixo(v, compacto);
            });

            // Datas no eixo de baixo
            const datas = el("g", { class: "grafico-datas" }, svg);
            const quantas = largura < 420 ? 3 : 5;
            const indicesDatas = [];
            for (let i = 0; i < quantas; i += 1) {
                indicesDatas.push(Math.round((i / (quantas - 1)) * (pontos.length - 1)));
            }
            const rotulosDatas = [...new Set(indicesDatas)].map((i) => {
                const p = pontos[i];
                const ancora = i === 0 ? "start" : i === pontos.length - 1 ? "end" : "middle";
                const texto = el("text", { x: p.x, y: altura - 8, "text-anchor": ancora, class: "grafico-eixo" }, datas);
                texto.textContent = dataCurta(p.t);
                return { texto, x: p.x };
            });

            // Área e curva
            const caminho = curvaMonotonica(pontos);
            const fundo = `${caminho}L${pontos[pontos.length - 1].x.toFixed(2)},${y1}L${pontos[0].x.toFixed(2)},${y1}Z`;
            const desenho = el("g", { class: "grafico-curva" }, svg);
            const areaPreenchida = el("path", { d: fundo, fill: `url(#${idGradiente})`, class: "grafico-area" }, desenho);
            const linha = el("path", { d: caminho, class: "grafico-linha", pathLength: "1" }, desenho);

            // Último valor: linha tracejada e etiqueta
            const ultimo = pontos[pontos.length - 1];
            el("line", { x1: x0, x2: x1, y1: ultimo.y, y2: ultimo.y, class: "grafico-ultimo-linha" }, svg);
            const etiqueta = el("g", { class: "grafico-etiqueta", transform: `translate(${x1 + 4},${ultimo.y})` }, svg);
            const textoEtiqueta = eixo(ultimo.v);
            const larguraEtiqueta = Math.max(40, textoEtiqueta.length * 7.4 + 12);
            el("rect", { x: 0, y: -10, width: larguraEtiqueta, height: 20, rx: 6 }, etiqueta);
            const t = el("text", { x: larguraEtiqueta / 2, y: 4, "text-anchor": "middle" }, etiqueta);
            t.textContent = textoEtiqueta;

            // Marcação do dia
            const mira = el("g", { class: "grafico-mira", visibility: "hidden" }, svg);
            const miraLinha = el("line", { y1: y0, y2: y1 }, mira);
            const miraPonto = el("circle", { r: 4.5 }, mira);
            const miraDataFundo = el("rect", { y: altura - 22, height: 20, rx: 6, class: "grafico-mira-data" }, mira);
            const miraDataTexto = el("text", { y: altura - 8, "text-anchor": "middle", class: "grafico-mira-texto" }, mira);

            refs = { mira, miraLinha, miraPonto, miraDataFundo, miraDataTexto, rotulosDatas, x0, x1 };

            if (animar && !reduzirMovimento()) {
                linha.classList.add("anima-desenho");
                areaPreenchida.classList.add("anima-surgir");
            }

            ligarInteracao();
            atualizarCabecalho();
            if (resumo) {
                resumo.textContent = `${pontos.length} dias, de ${dataLonga(pontos[0].t)} a ${dataLonga(ultimo.t)}.`;
            }
        }

        function marcar(indice) {
            marcado = indice;
            const { mira, miraLinha, miraPonto, miraDataFundo, miraDataTexto, rotulosDatas, x0, x1 } = refs;
            if (indice === null) {
                mira.setAttribute("visibility", "hidden");
                rotulosDatas.forEach(({ texto }) => texto.removeAttribute("visibility"));
                atualizarCabecalho();
                return;
            }
            const p = pontos[indice];
            mira.setAttribute("visibility", "visible");
            miraLinha.setAttribute("x1", p.x);
            miraLinha.setAttribute("x2", p.x);
            miraPonto.setAttribute("cx", p.x);
            miraPonto.setAttribute("cy", p.y);
            const texto = dataCurta(p.t);
            const larguraData = texto.length * 7 + 16;
            const xData = Math.min(Math.max(p.x, x0 + larguraData / 2), x1 - larguraData / 2);
            miraDataFundo.setAttribute("x", xData - larguraData / 2);
            miraDataFundo.setAttribute("width", larguraData);
            miraDataTexto.setAttribute("x", xData);
            miraDataTexto.textContent = texto;
            // Esconde as datas do eixo que a etiqueta do dia cobriria.
            rotulosDatas.forEach(({ texto: rotulo, x }) => {
                const cobre = Math.abs(x - xData) < larguraData / 2 + 28;
                if (cobre) rotulo.setAttribute("visibility", "hidden");
                else rotulo.removeAttribute("visibility");
            });
            atualizarCabecalho();
        }

        function indicePorX(clienteX) {
            const caixa = svg.getBoundingClientRect();
            const x = ((clienteX - caixa.left) / caixa.width) * largura;
            let melhor = 0;
            let distancia = Infinity;
            pontos.forEach((p, i) => {
                const d = Math.abs(p.x - x);
                if (d < distancia) {
                    distancia = d;
                    melhor = i;
                }
            });
            return melhor;
        }

        function ligarInteracao() {
            svg.addEventListener("pointermove", (evento) => marcar(indicePorX(evento.clientX)));
            svg.addEventListener("pointerdown", (evento) => marcar(indicePorX(evento.clientX)));
            svg.addEventListener("pointerleave", () => marcar(null));
            svg.addEventListener("pointercancel", () => marcar(null));
            svg.addEventListener("pointerup", (evento) => {
                if (evento.pointerType !== "mouse") marcar(null);
            });
            svg.addEventListener("keydown", (evento) => {
                const ultimoIndice = pontos.length - 1;
                let novo = null;
                if (evento.key === "ArrowLeft") novo = Math.max(0, (marcado ?? ultimoIndice) - 1);
                if (evento.key === "ArrowRight") novo = Math.min(ultimoIndice, (marcado ?? ultimoIndice) + 1);
                if (evento.key === "Home") novo = 0;
                if (evento.key === "End") novo = ultimoIndice;
                if (evento.key === "Escape" && marcado !== null) {
                    evento.preventDefault();
                    marcar(null);
                    return;
                }
                if (novo === null) return;
                evento.preventDefault();
                marcar(novo);
            });
            svg.addEventListener("blur", () => marcar(null));
        }

        function trocarPeriodo(novo, animar) {
            periodo = novo;
            marcado = null;
            botoes.forEach((botao, i) => {
                const ativo = PERIODOS[i] === periodo;
                botao.setAttribute("aria-selected", String(ativo));
                botao.tabIndex = ativo ? 0 : -1;
            });
            moverTrilho();
            desenhar(animar);
        }

        const observador = new ResizeObserver(() => {
            if (area.clientWidth && Math.abs(area.clientWidth - largura) > 1) {
                desenhar(false);
                moverTrilho();
            }
        });
        observador.observe(area);
        trocarPeriodo(periodo, true);
    }

    function iniciarTodos() {
        document.querySelectorAll("[data-grafico-saldo]").forEach(iniciar);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", iniciarTodos);
    } else {
        iniciarTodos();
    }
})();
