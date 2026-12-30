import re
import logging
from datetime import date, datetime, timedelta
import calendar
from flask import flash, redirect, url_for
from db import conectar

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def redirecionar_dashboard(mensagem, categoria, mes=None):
    flash(mensagem, categoria)
    if mes:
        return redirect(url_for("dashboard.app_dashboard", mes=mes))
    return redirect(url_for("dashboard.app_dashboard"))


def normalizar_texto(texto):
    return " ".join(texto.split())


def parse_mes(mes):
    if not re.match(r"^\d{4}-\d{2}$", mes):
        raise ValueError("Mês inválido.")
    return datetime.strptime(mes, "%Y-%m").date().replace(day=1)


def adicionar_meses(data_base, quantidade):
    mes_total = data_base.month - 1 + quantidade
    ano = data_base.year + mes_total // 12
    mes = mes_total % 12 + 1
    dia = min(data_base.day, calendar.monthrange(ano, mes)[1])
    return date(ano, mes, dia)


def intervalo_mes(mes):
    inicio = parse_mes(mes)
    fim = adicionar_meses(inicio, 1)
    return inicio, fim


def meses_reais(quantidade, incluir_atual=True, referencia=None):
    hoje = (referencia or date.today()).replace(day=1)
    deslocamento_final = 0 if incluir_atual else -1
    primeiro_deslocamento = deslocamento_final - quantidade + 1
    return [adicionar_meses(hoje, deslocamento) for deslocamento in range(primeiro_deslocamento, deslocamento_final + 1)]


def formatar_label_mes(data_mes):
    nomes_meses = [
        "jan", "fev", "mar", "abr", "mai", "jun",
        "jul", "ago", "set", "out", "nov", "dez"
    ]
    return f"{nomes_meses[data_mes.month - 1]}/{str(data_mes.year)[-2:]}"


def email_valido(email):
    padrao = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    return re.match(padrao, email) is not None


def senha_valida(senha):
    return len(senha) >= 8


def nome_valido(nome):
    return len(nome.strip()) >= 2


def verificar_bloqueio(email):
    conn = conectar()
    cur = conn.cursor()

    cur.execute("""
        SELECT tentativas, bloqueado_ate
        FROM login_tentativas
        WHERE email = %s
    """, (email,))

    dados = cur.fetchone()
    conn.close()

    if dados and dados["bloqueado_ate"]:
        if datetime.now() < dados["bloqueado_ate"]:
            return True

    return False


def registrar_tentativa(email):
    """
    Registra tentativa de login falhada. Usa UPSERT para evitar race condition.
    Após 5 tentativas, bloqueia por 15 minutos.
    """
    conn = conectar()
    cur = conn.cursor()

    try:
        # UPSERT: INSERT or UPDATE em uma única operação
        # Incrementa tentativas, e se >= 5, define bloqueio
        bloqueio = datetime.now() + timedelta(minutes=15)
        
        cur.execute("""
            INSERT INTO login_tentativas (email, tentativas, bloqueado_ate)
            VALUES (%s, 1, NULL)
            ON CONFLICT (email) DO UPDATE
            SET tentativas = login_tentativas.tentativas + 1,
                bloqueado_ate = CASE 
                    WHEN login_tentativas.tentativas + 1 >= 5 THEN %s
                    ELSE login_tentativas.bloqueado_ate
                END
        """, (email, bloqueio))

        conn.commit()
    except Exception as e:
        conn.rollback()
        logger.exception(f"Erro ao registrar tentativa de login para {email}: {e}")
    finally:
        conn.close()


def resetar_tentativas(email):
    conn = conectar()
    cur = conn.cursor()

    cur.execute("""
        DELETE FROM login_tentativas
        WHERE email = %s
    """, (email,))

    conn.commit()
    conn.close()


def calcular_dados_dashboard(usuario_id, mes="", conn=None):
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()

    filtro_mes = ""
    params = [usuario_id]

    if mes:
        inicio_mes, fim_mes = intervalo_mes(mes)
        filtro_mes = " AND t.data >= %s AND t.data < %s"
        params.extend([inicio_mes, fim_mes])

    # transações
    cur.execute(f"""
        SELECT
            t.id,
            t.descricao,
            t.valor,
            t.tipo,
            t.data,
            t.categoria_id,
            c.nome AS categoria_nome
        FROM transacoes t
        LEFT JOIN categorias c
          ON t.categoria_id = c.id
         AND c.usuario_id = t.usuario_id
        WHERE t.usuario_id = %s
          AND t.meta_id IS NULL
        {filtro_mes}
        ORDER BY t.data DESC, t.id DESC
    """, params)
    transacoes = cur.fetchall()
    
    # totais
    cur.execute(f"""
        SELECT
            COALESCE(SUM(CASE WHEN tipo = 'entrada' THEN valor ELSE 0 END), 0) AS total_entradas,
            COALESCE(SUM(CASE WHEN tipo = 'saida' THEN valor ELSE 0 END), 0) AS total_saidas
        FROM transacoes t
        WHERE t.usuario_id = %s
          AND t.meta_id IS NULL
        {filtro_mes}
    """, params)
    totais = cur.fetchone()

    total_entradas = float(totais["total_entradas"] or 0)
    total_saidas = float(totais["total_saidas"] or 0)
    saldo = total_entradas - total_saidas
    
    # metas
    cur.execute("""
        SELECT id, titulo, valor_meta, valor_atual, COALESCE(fora_do_saldo, FALSE) AS fora_do_saldo
        FROM metas
        WHERE usuario_id = %s
          AND COALESCE(ativo, TRUE) = TRUE
        ORDER BY id DESC
    """, (usuario_id,))
    metas = cur.fetchall()

    # gráfico por categoria REAL
    cur.execute(f"""
        SELECT
            COALESCE(c.id::text, 'sem-categoria') AS categoria_chave,
            COALESCE(c.nome, 'Sem categoria') AS categoria_nome,
            COALESCE(SUM(t.valor), 0) AS total
        FROM transacoes t
        LEFT JOIN categorias c
          ON t.categoria_id = c.id
         AND c.usuario_id = t.usuario_id
        WHERE t.usuario_id = %s
          AND t.meta_id IS NULL
          AND t.tipo = 'saida'
          {filtro_mes}
        GROUP BY COALESCE(c.id::text, 'sem-categoria'), COALESCE(c.nome, 'Sem categoria')
        ORDER BY total DESC
    """, params)
    dados_categorias = cur.fetchall()

    limite_categorias = 8
    categorias_principais = dados_categorias[:limite_categorias]
    categorias_restantes = dados_categorias[limite_categorias:]

    categorias_labels = [linha["categoria_nome"] for linha in categorias_principais]
    categorias_valores = [float(linha["total"]) for linha in categorias_principais]

    if categorias_restantes:
        categorias_labels.append("Outras")
        categorias_valores.append(float(sum(linha["total"] or 0 for linha in categorias_restantes)))
    
    # ==== INTELIGÊNCIA DO DASHBOARD ====
    comparacao_percentual = 0
    mensagem_comparacao = ""
    maior_categoria = ""
    maior_valor = 0.0
    alertas = []

    # 1. Comparação com mês anterior
    if mes:
        inicio_mes, _ = intervalo_mes(mes)
        inicio_mes_anterior = adicionar_meses(inicio_mes, -1)
        fim_mes_anterior = inicio_mes
        
        # Buscar totais do mês anterior
        cur.execute("""
            SELECT
                COALESCE(SUM(CASE WHEN tipo = 'saida' THEN valor ELSE 0 END), 0) AS saidas_anterior
            FROM transacoes t
            WHERE t.usuario_id = %s
              AND t.meta_id IS NULL
              AND t.data >= %s
              AND t.data < %s
        """, (usuario_id, inicio_mes_anterior, fim_mes_anterior))
        anterior = cur.fetchone()
        saidas_anterior = float(anterior["saidas_anterior"] or 0)
        
        # Calcular variação percentual
        if saidas_anterior > 0:
            comparacao_percentual = ((total_saidas - saidas_anterior) / saidas_anterior) * 100
        elif total_saidas > 0 and saidas_anterior == 0:
            comparacao_percentual = 100
        else:
            comparacao_percentual = 0
        
        # Gerar mensagem de comparação
        if saidas_anterior > 0:
            if comparacao_percentual > 0:
                mensagem_comparacao = f"Você gastou {abs(comparacao_percentual):.0f}% a mais que no mês passado."
            elif comparacao_percentual < 0:
                mensagem_comparacao = f"Você reduziu seus gastos em {abs(comparacao_percentual):.0f}% em relação ao mês passado."
            else:
                mensagem_comparacao = "Seus gastos foram iguais aos do mês passado."
        elif total_saidas > 0 and saidas_anterior == 0:
            mensagem_comparacao = "Você teve gastos neste mês, e no mês anterior não houve nenhum."
    
    # 2. Maior categoria de gasto
    if dados_categorias:
        maior_categoria = dados_categorias[0]["categoria_nome"]
        maior_valor = float(dados_categorias[0]["total"])
    
    # 3. Alertas
    if total_saidas > total_entradas and total_entradas > 0:
        alertas.append("Suas saídas estão maiores que suas entradas.")
    # A alta de gastos já aparece na comparação com o mês passado, e o mês
    # vazio já aparece nos insights. Não repetimos aqui.

    # Manter insights existentes para compatibilidade
    insights = []
    
    if total_entradas == 0 and total_saidas == 0:
        insights.append("Você ainda não registrou movimentações neste período.")
    else:
        if saldo > 0:
            insights.append("Seu saldo está positivo neste período.")
        elif saldo < 0 and not alertas:
            insights.append("Suas saídas estão maiores que suas entradas.")
        elif saldo == 0:
            insights.append("Seu saldo está zerado neste período.")

        # A maior categoria já aparece no quadro "Maior gasto".

    if fechar_conn:
        conn.close()

    return {
        "transacoes": transacoes,
        "metas": metas,
        "total_entradas": total_entradas,
        "total_saidas": total_saidas,
        "saldo": saldo,
        "categorias_labels": categorias_labels,
        "categorias_valores": categorias_valores,
        "insights": insights,
        "comparacao_percentual": comparacao_percentual,
        "mensagem_comparacao": mensagem_comparacao,
        "maior_categoria": maior_categoria,
        "maior_valor": maior_valor,
        "alertas": alertas
    }


def obter_inteligencia_financeira(usuario_id, mes_referencia=None, conn=None):
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()

    inicio_mes_atual = parse_mes(mes_referencia) if mes_referencia else date.today().replace(day=1)
    fim_mes_atual = adicionar_meses(inicio_mes_atual, 1)
    inicio_mes_anterior = adicionar_meses(inicio_mes_atual, -1)
    fim_mes_anterior = inicio_mes_atual

    cur.execute("""
        SELECT
            COALESCE(SUM(CASE
                WHEN t.data >= %s AND t.data < %s THEN t.valor
                ELSE 0
            END), 0) AS total_atual,
            COALESCE(SUM(CASE
                WHEN t.data >= %s AND t.data < %s THEN t.valor
                ELSE 0
            END), 0) AS total_anterior,
            COUNT(CASE
                WHEN t.data >= %s AND t.data < %s THEN 1
            END) AS qtd_atual,
            COUNT(CASE
                WHEN t.data >= %s AND t.data < %s THEN 1
            END) AS qtd_anterior
        FROM transacoes t
        LEFT JOIN categorias c
          ON t.categoria_id = c.id
         AND c.usuario_id = t.usuario_id
        WHERE t.usuario_id = %s
          AND t.meta_id IS NULL
          AND t.tipo = 'saida'
          AND t.data >= %s
          AND t.data < %s
    """, (
        inicio_mes_atual, fim_mes_atual,
        inicio_mes_anterior, fim_mes_anterior,
        inicio_mes_atual, fim_mes_atual,
        inicio_mes_anterior, fim_mes_anterior,
        usuario_id,
        inicio_mes_anterior, fim_mes_atual
    ))
    totais = cur.fetchone() or {}

    total_atual = float(totais.get("total_atual") or 0)
    total_anterior = float(totais.get("total_anterior") or 0)
    qtd_atual = int(totais.get("qtd_atual") or 0)
    qtd_anterior = int(totais.get("qtd_anterior") or 0)

    cur.execute("""
        SELECT
            COALESCE(c.nome, 'Sem categoria') AS categoria_nome,
            COALESCE(SUM(t.valor), 0) AS total
        FROM transacoes t
        LEFT JOIN categorias c
          ON t.categoria_id = c.id
         AND c.usuario_id = t.usuario_id
        WHERE t.usuario_id = %s
          AND t.meta_id IS NULL
          AND t.tipo = 'saida'
          AND t.data >= %s
          AND t.data < %s
        GROUP BY COALESCE(c.nome, 'Sem categoria')
        ORDER BY total DESC
        LIMIT 1
    """, (usuario_id, inicio_mes_atual, fim_mes_atual))
    categoria = cur.fetchone()

    maior_categoria = categoria["categoria_nome"] if categoria else ""
    valor_maior_categoria = float(categoria["total"] or 0) if categoria else 0.0
    diferenca_valor = total_atual - total_anterior
    diferenca_percentual = 0.0
    status_comparacao = "neutro"

    if total_anterior > 0:
        diferenca_percentual = (diferenca_valor / total_anterior) * 100
        if diferenca_percentual > 0:
            status_comparacao = "negativo"
            alerta_gastos = f"Você gastou {abs(diferenca_percentual):.0f}% a mais que no mês anterior."
        elif diferenca_percentual < 0:
            status_comparacao = "positivo"
            alerta_gastos = f"Você reduziu seus gastos em {abs(diferenca_percentual):.0f}%."
        else:
            alerta_gastos = "Seus gastos ficaram iguais aos do mês anterior."
    elif total_atual > 0:
        status_comparacao = "neutro"
        alerta_gastos = "Você teve gastos neste mês, mas no mês anterior não houve gastos para comparar."
    elif qtd_atual == 0 and qtd_anterior == 0:
        status_comparacao = "neutro"
        alerta_gastos = "Ainda não há transações suficientes para comparar os meses."
    else:
        status_comparacao = "positivo"
        alerta_gastos = "Neste mês ainda não há gastos registrados. Bom momento para planejar antes de gastar."

    if fechar_conn:
        conn.close()

    return {
        "total_gastos_mes_atual": total_atual,
        "total_gastos_mes_anterior": total_anterior,
        "diferenca_valor": diferenca_valor,
        "diferenca_percentual": diferenca_percentual,
        "maior_categoria": maior_categoria,
        "valor_maior_categoria": valor_maior_categoria,
        "alerta_gastos": alerta_gastos,
        "status_comparacao": status_comparacao
    }


def buscar_categorias(usuario_id, tipo=None, incluir_sistema=False, conn=None):
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()

    query = """
        SELECT id, nome, tipo
        FROM categorias
        WHERE usuario_id = %s
    """
    params = [usuario_id]

    if tipo:
        query += " AND tipo = %s"
        params.append(tipo)

    if not incluir_sistema:
        query += """
            AND nome NOT ILIKE %s
            AND nome NOT ILIKE %s
        """
        params.extend(["Meta entrada:%", "Meta saída:%"])

    if tipo:
        query += " ORDER BY nome ASC"
    else:
        query += " ORDER BY tipo ASC, nome ASC"

    cur.execute(query, params)

    categorias = cur.fetchall()
    if fechar_conn:
        conn.close()

    return categorias


def buscar_uso_categorias(usuario_id, conn=None):
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()

    cur.execute("""
        SELECT
            c.id,
            COALESCE(t.total_transacoes, 0) AS total_transacoes,
            COALESCE(gf.total_gastos_fixos, 0) AS total_gastos_fixos
        FROM categorias c
        LEFT JOIN (
            SELECT categoria_id, COUNT(*) AS total_transacoes
            FROM transacoes
            WHERE usuario_id = %s
              AND categoria_id IS NOT NULL
            GROUP BY categoria_id
        ) t ON t.categoria_id = c.id
        LEFT JOIN (
            SELECT categoria_id, COUNT(*) AS total_gastos_fixos
            FROM gastos_fixos
            WHERE usuario_id = %s
              AND categoria_id IS NOT NULL
            GROUP BY categoria_id
        ) gf ON gf.categoria_id = c.id
        WHERE c.usuario_id = %s
    """, (usuario_id, usuario_id, usuario_id))

    dados = {}
    for linha in cur.fetchall():
        total_transacoes = int(linha["total_transacoes"] or 0)
        total_gastos_fixos = int(linha["total_gastos_fixos"] or 0)
        total_uso = total_transacoes + total_gastos_fixos
        dados[int(linha["id"])] = {
            "transacoes": total_transacoes,
            "gastos_fixos": total_gastos_fixos,
            "total": total_uso,
            "em_uso": total_uso > 0
        }

    if fechar_conn:
        conn.close()

    return dados


def buscar_movimentacoes_metas(usuario_id, limite_por_meta=5, conn=None):
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()

    try:
        cur.execute("""
            SELECT
                mm.meta_id,
                mm.tipo,
                mm.valor,
                mm.observacao,
                mm.criado_em,
                ROW_NUMBER() OVER (
                    PARTITION BY mm.meta_id
                    ORDER BY mm.criado_em DESC, mm.id DESC
                ) AS ordem
            FROM meta_movimentacoes mm
            WHERE mm.usuario_id = %s
        """, (usuario_id,))
    except Exception as e:
        logger.warning(
            "Nao foi possivel carregar historico de metas para usuario %s. "
            "A tabela meta_movimentacoes pode nao existir ainda. Erro: %s",
            usuario_id,
            e
        )
        if fechar_conn:
            conn.close()
        return {}

    historico = {}
    for linha in cur.fetchall():
        ordem = int(linha["ordem"] or 0)
        if ordem > limite_por_meta:
            continue
        meta_id = int(linha["meta_id"])
        historico.setdefault(meta_id, []).append({
            "tipo": linha["tipo"],
            "valor": float(linha["valor"] or 0),
            "observacao": linha["observacao"] or "",
            "criado_em": linha["criado_em"]
        })

    if fechar_conn:
        conn.close()

    return historico


# ===== NOVAS FUNCIONALIDADES =====

def calcular_tendencia_6_meses(usuario_id, mes_referencia=None, conn=None):
    """
    Calcula tendência financeira dos 6 meses até o mês de referência
    Retorna: labels, entradas, saidas, saldo
    """
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()

    referencia = parse_mes(mes_referencia) if mes_referencia else date.today().replace(day=1)
    meses = meses_reais(6, incluir_atual=True, referencia=referencia)
    labels = [formatar_label_mes(mes) for mes in meses]
    inicio_periodo = meses[0]
    fim_periodo = adicionar_meses(meses[-1], 1)

    cur.execute("""
        SELECT
            DATE_TRUNC('month', data)::date AS mes,
            COALESCE(SUM(CASE WHEN tipo = 'entrada' THEN valor ELSE 0 END), 0) AS total_entradas,
            COALESCE(SUM(CASE WHEN tipo = 'saida' THEN valor ELSE 0 END), 0) AS total_saidas
        FROM transacoes
        WHERE usuario_id = %s
          AND meta_id IS NULL
          AND data >= %s
          AND data < %s
        GROUP BY DATE_TRUNC('month', data)::date
    """, (usuario_id, inicio_periodo, fim_periodo))

    totais_por_mes = {
        linha["mes"]: {
            "entradas": float(linha["total_entradas"] or 0),
            "saidas": float(linha["total_saidas"] or 0)
        }
        for linha in cur.fetchall()
    }

    tendencia_entradas = []
    tendencia_saidas = []
    tendencia_saldo = []

    for mes_data in meses:
        totais = totais_por_mes.get(mes_data, {"entradas": 0.0, "saidas": 0.0})
        entradas = totais["entradas"]
        saidas = totais["saidas"]
        tendencia_entradas.append(entradas)
        tendencia_saidas.append(saidas)
        tendencia_saldo.append(entradas - saidas)

    if fechar_conn:
        conn.close()

    return {
        "labels": labels,
        "entradas": tendencia_entradas,
        "saidas": tendencia_saidas,
        "saldo": tendencia_saldo
    }


def calcular_previsao_gastos(usuario_id, mes_referencia=None, conn=None):
    """
    Calcula previsão de gastos baseada em média móvel (últimos 3 meses)
    """
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()

    referencia = parse_mes(mes_referencia) if mes_referencia else date.today().replace(day=1)
    meses = meses_reais(3, incluir_atual=False, referencia=referencia)

    gastos = []

    for mes_data in meses:
        inicio_mes = mes_data
        fim_mes = adicionar_meses(inicio_mes, 1)
        cur.execute("""
            SELECT COALESCE(SUM(valor), 0) AS total
            FROM transacoes
            WHERE usuario_id = %s
              AND meta_id IS NULL
              AND tipo = 'saida'
              AND data >= %s
              AND data < %s
        """, (usuario_id, inicio_mes, fim_mes))
        
        resultado = cur.fetchone()
        gasto = float(resultado["total"] or 0)
        gastos.append(gasto)

    if fechar_conn:
        conn.close()

    # Calcular média
    hoje_atual = date.today().replace(day=1)
    if gastos and sum(gastos) > 0:
        media_previsao = sum(gastos) / len(gastos)
        if referencia == hoje_atual:
            label = "Previsão de gastos"
            mensagem = f"Com base nos últimos 3 meses, sua previsão para o próximo período é {formatar_brl(media_previsao)}."
        elif referencia < hoje_atual:
            label = "Estimativa para este período"
            mensagem = f"Com base nos 3 meses anteriores, o gasto esperado para este mês era {formatar_brl(media_previsao)}."
        else:
            label = "Estimativa para o período selecionado"
            mensagem = f"Com base nos 3 meses anteriores ao selecionado, a estimativa para o período selecionado é {formatar_brl(media_previsao)}."
    else:
        media_previsao = 0
        if referencia == hoje_atual:
            label = "Previsão de gastos"
            mensagem = "Dados insuficientes para gerar previsão de gastos."
        elif referencia < hoje_atual:
            label = "Estimativa para este período"
            mensagem = "Dados insuficientes para gerar a estimativa de gastos esperada."
        else:
            label = "Estimativa para o período selecionado"
            mensagem = "Dados insuficientes para gerar a estimativa para o período selecionado."

    return {
        "valor": media_previsao,
        "label": label,
        "mensagem": mensagem
    }


def calcular_alertas_metas(usuario_id, conn=None):
    """
    Retorna alertas de progresso das metas ativas.
    """
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()

    alertas_metas = []

    # Buscar todas as metas
    cur.execute("""
        SELECT id, titulo, valor_meta, valor_atual
        FROM metas
        WHERE usuario_id = %s
          AND COALESCE(ativo, TRUE) = TRUE
    """, (usuario_id,))
    metas = cur.fetchall()

    for meta in metas:
        meta_id = meta["id"]
        titulo = meta["titulo"]
        valor_meta = float(meta["valor_meta"] or 0)
        valor_atual = float(meta["valor_atual"] or 0)

        # Calcular percentual
        if valor_meta > 0:
            percentual = (valor_atual / valor_meta) * 100
        else:
            percentual = 0

        # Gerar alertas
        if valor_atual > valor_meta:
            excesso = valor_atual - valor_meta
            alertas_metas.append({
                "tipo": "erro",
                "mensagem": f"Você ultrapassou a meta de {titulo} em {formatar_brl(excesso)}"
            })
        elif percentual >= 80:
            alertas_metas.append({
                "tipo": "aviso",
                "mensagem": f"Você já usou {percentual:.0f}% da meta de {titulo}"
            })

    if fechar_conn:
        conn.close()

    return alertas_metas


def buscar_gastos_fixos(usuario_id, mes_referencia=None, conn=None):
    """
    Busca todos os gastos fixos do usuário ordenados por dia de vencimento
    """
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()
    mes_consulta = parse_mes(mes_referencia).strftime("%Y-%m") if mes_referencia else date.today().strftime("%Y-%m")

    cur.execute("""
        SELECT
            gf.id,
            gf.descricao,
            gf.valor,
            gf.categoria_id,
            gf.dia_vencimento,
            gf.ativo,
            c.nome AS categoria_nome,
            EXISTS (
                SELECT 1
                FROM transacoes t
                WHERE t.usuario_id = gf.usuario_id
                  AND t.gasto_fixo_id = gf.id
                  AND t.referencia_mes = %s
            ) AS lancado_mes
        FROM gastos_fixos gf
        LEFT JOIN categorias c
          ON gf.categoria_id = c.id
         AND c.usuario_id = gf.usuario_id
        WHERE gf.usuario_id = %s
        ORDER BY gf.dia_vencimento ASC
    """, (mes_consulta, usuario_id))

    gastos_fixos = cur.fetchall()
    if fechar_conn:
        conn.close()

    return gastos_fixos


def calcular_insights_gastos_fixos(usuario_id, total_saidas, conn=None):
    """
    Calcula insights sobre gastos fixos do usuário.
    Retorna: {
        total_gastos_fixos: float,
        percentual_gastos_fixos: float ou 0,
        maior_categoria_gasto_fixo: str,
        mensagem_gastos_fixos: str,
        alertas_gastos_fixos: list
    }
    """
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()
    
    # 1. Buscar total de gastos fixos ATIVOS
    cur.execute("""
        SELECT
            COALESCE(SUM(valor), 0) AS total_gastos_fixos,
            COUNT(*) AS quantidade
        FROM gastos_fixos
        WHERE usuario_id = %s AND ativo = TRUE
    """, (usuario_id,))
    resultado = cur.fetchone()
    
    total_gastos_fixos = float(resultado["total_gastos_fixos"] or 0)
    quantidade_gastos_fixos = int(resultado["quantidade"] or 0)
    
    # 2. Calcular percentual em relação às saídas
    percentual_gastos_fixos = 0
    if total_saidas > 0:
        percentual_gastos_fixos = (total_gastos_fixos / total_saidas) * 100
    
    # 3. Identifi car maior categoria de gasto fixo
    cur.execute("""
        SELECT
            COALESCE(c.nome, 'Sem categoria') AS categoria_nome,
            COALESCE(SUM(gf.valor), 0) AS total
        FROM gastos_fixos gf
        LEFT JOIN categorias c
          ON gf.categoria_id = c.id
         AND c.usuario_id = gf.usuario_id
        WHERE gf.usuario_id = %s AND gf.ativo = TRUE
        GROUP BY c.id, c.nome
        ORDER BY total DESC
        LIMIT 1
    """, (usuario_id,))
    maior_cat = cur.fetchone()
    
    maior_categoria_gasto_fixo = maior_cat["categoria_nome"] if maior_cat else ""
    
    # 4. Gerar mensagens e alertas
    mensagem_gastos_fixos = ""
    alertas_gastos_fixos = []
    
    if quantidade_gastos_fixos == 0:
        mensagem_gastos_fixos = "Você não tem gastos fixos registrados."
    else:
        mensagem_gastos_fixos = f"Seus gastos fixos totalizam {formatar_brl(total_gastos_fixos)}/mês"
        
        if percentual_gastos_fixos > 0:
            mensagem_gastos_fixos += f" ({percentual_gastos_fixos:.1f}% das suas saídas)"
        
        if maior_categoria_gasto_fixo:
            mensagem_gastos_fixos += f". A maior parte está em {maior_categoria_gasto_fixo}."
        else:
            mensagem_gastos_fixos += "."
        
        # AlertasOkay
        if percentual_gastos_fixos > 60:
            alertas_gastos_fixos.append(f"Seus gastos fixos comprometem {percentual_gastos_fixos:.0f}% das suas saídas.")
        elif percentual_gastos_fixos > 40:
            alertas_gastos_fixos.append(f"Seus gastos fixos representam {percentual_gastos_fixos:.0f}% das suas saídas.")
    
    if fechar_conn:
        conn.close()
    
    return {
        "total_gastos_fixos": total_gastos_fixos,
        "quantidade_gastos_fixos": quantidade_gastos_fixos,
        "percentual_gastos_fixos": percentual_gastos_fixos,
        "maior_categoria_gasto_fixo": maior_categoria_gasto_fixo,
        "mensagem_gastos_fixos": mensagem_gastos_fixos,
        "alertas_gastos_fixos": alertas_gastos_fixos
    }


def verificar_lancamentos_pendentes(usuario_id, mes_referencia=None, conn=None):
    """
    Verifica se existem gastos fixos não lançados no mês consultado.
    Retorna: {
        possui_pendentes: bool,
        quantidade: int,
        mensagem: str
    }
    """
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()
    
    mes_consulta = parse_mes(mes_referencia).strftime("%Y-%m") if mes_referencia else date.today().strftime("%Y-%m")
    
    # Buscar gastos fixos ativos não lançados no mês
    cur.execute("""
        SELECT COUNT(*) AS quantidade
        FROM gastos_fixos gf
        WHERE gf.usuario_id = %s
          AND gf.ativo = TRUE
          AND NOT EXISTS (
              SELECT 1 FROM transacoes t
              WHERE t.usuario_id = gf.usuario_id
                AND t.gasto_fixo_id = gf.id
                AND t.referencia_mes = %s
          )
    """, (usuario_id, mes_consulta))
    
    resultado = cur.fetchone()
    quantidade = int(resultado["quantidade"] or 0)
    
    if fechar_conn:
        conn.close()
    
    possui_pendentes = quantidade > 0
    mensagem = f"Você tem {quantidade} gasto(s) fixo(s) não lançado(s) no mês selecionado" if possui_pendentes else ""
    
    return {
        "possui_pendentes": possui_pendentes,
        "quantidade": quantidade,
        "mensagem": mensagem
    }


def calcular_saldo_global(usuario_id, conn=None):
    """
    Calcula saldo acumulado historico, excluindo transacoes vinculadas a metas
    para evitar dupla contagem com meta_movimentacoes.

    Formula:
        saldo_global = total_entradas_reais - total_saidas_reais
        (meta_id IS NULL em ambos os lados)
    """
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()

    cur.execute("""
        SELECT
            COALESCE(SUM(CASE WHEN tipo = 'entrada' THEN valor ELSE 0 END), 0) AS total_entradas_global,
            COALESCE(SUM(CASE WHEN tipo = 'saida'   THEN valor ELSE 0 END), 0) AS total_saidas_global
        FROM transacoes
        WHERE usuario_id = %s
          AND meta_id IS NULL
    """, (usuario_id,))

    resultado = cur.fetchone()

    if fechar_conn:
        conn.close()

    total_entradas_global = float(resultado["total_entradas_global"] or 0)
    total_saidas_global   = float(resultado["total_saidas_global"]   or 0)
    saldo_global          = total_entradas_global - total_saidas_global

    return {
        "total_entradas_global": total_entradas_global,
        "total_saidas_global":   total_saidas_global,
        "saldo_global":          saldo_global,
    }


def buscar_transacoes_recentes(usuario_id, limite=20, conn=None):
    """
    Retorna as ultimas N transacoes do usuario sem filtro de mes,
    excluindo movimentacoes vinculadas a metas.
    Usado quando nenhum mes esta selecionado.
    """
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()

    cur.execute("""
        SELECT
            t.id,
            t.descricao,
            t.valor,
            t.tipo,
            t.data,
            t.categoria_id,
            c.nome AS categoria_nome
        FROM transacoes t
        LEFT JOIN categorias c
          ON t.categoria_id = c.id
         AND c.usuario_id = t.usuario_id
        WHERE t.usuario_id = %s
          AND t.meta_id IS NULL
        ORDER BY t.data DESC, t.id DESC
        LIMIT %s
    """, (usuario_id, limite))

    transacoes = cur.fetchall()

    if fechar_conn:
        conn.close()

    return transacoes


# ============================================================================
# ÁREA DE FAMÍLIA
# Renda e despesas da família, separadas das finanças pessoais do usuário.
# ============================================================================

CATEGORIAS_FAMILIA = {
    "despesa": [
        "Moradia",
        "Mercado",
        "Contas da casa",
        "Saúde",
        "Educação",
        "Transporte",
        "Filhos",
        "Lazer",
        "Outros",
    ],
    "renda": [
        "Salário",
        "Benefício ou pensão",
        "Renda extra",
        "Ajuda de familiar",
        "Outros",
    ],
}


def categoria_familia_valida(tipo, categoria):
    return categoria in CATEGORIAS_FAMILIA.get(tipo, [])


def dados_familia_vazios(disponivel=False):
    return {
        "disponivel": disponivel,
        "membros": [],
        "lancamentos": [],
        "total_renda": 0.0,
        "total_despesas": 0.0,
        "saldo": 0.0,
        "percentual_comprometido": 0.0,
        "categorias_labels": [],
        "categorias_valores": [],
        "por_membro": [],
        "despesas_mes_anterior": 0.0,
        "variacao_despesas": None,
        "recorrentes_pendentes": 0,
    }


def calcular_dados_familia(familia_id, mes, conn=None):
    """
    Resumo da família no mês: renda, despesas, saldo, despesas por categoria,
    contribuição de cada membro (com a parte proporcional à renda) e
    recorrentes do mês anterior que ainda não foram repetidos.

    Toda consulta é filtrada por familia_id.
    """
    inicio, fim = intervalo_mes(mes)
    inicio_anterior = adicionar_meses(inicio, -1)

    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()

    try:
        cur.execute("""
            SELECT id, nome, parentesco
            FROM familia_membros
            WHERE familia_id = %s
            ORDER BY LOWER(nome)
        """, (familia_id,))
        membros = cur.fetchall()

        cur.execute("""
            SELECT
                l.id,
                l.tipo,
                l.descricao,
                l.valor,
                l.categoria,
                l.data,
                l.recorrente,
                l.membro_id,
                m.nome AS membro_nome
            FROM familia_lancamentos l
            LEFT JOIN familia_membros m
              ON m.id = l.membro_id
             AND m.familia_id = l.familia_id
            WHERE l.familia_id = %s
              AND l.data >= %s
              AND l.data < %s
            ORDER BY l.data DESC, l.id DESC
        """, (familia_id, inicio, fim))
        lancamentos = cur.fetchall()

        cur.execute("""
            SELECT COALESCE(SUM(valor), 0) AS total
            FROM familia_lancamentos
            WHERE familia_id = %s
              AND tipo = 'despesa'
              AND data >= %s
              AND data < %s
        """, (familia_id, inicio_anterior, inicio))
        despesas_mes_anterior = float(cur.fetchone()["total"] or 0)

        cur.execute("""
            SELECT COUNT(*) AS quantidade
            FROM familia_lancamentos a
            WHERE a.familia_id = %s
              AND a.recorrente = TRUE
              AND a.data >= %s
              AND a.data < %s
              AND NOT EXISTS (
                  SELECT 1
                  FROM familia_lancamentos b
                  WHERE b.familia_id = a.familia_id
                    AND b.data >= %s
                    AND b.data < %s
                    AND COALESCE(b.origem_id, b.id) = COALESCE(a.origem_id, a.id)
              )
        """, (familia_id, inicio_anterior, inicio, inicio, fim))
        recorrentes_pendentes = int(cur.fetchone()["quantidade"] or 0)
    finally:
        if fechar_conn:
            conn.close()

    total_renda = sum((float(l["valor"] or 0) for l in lancamentos if l["tipo"] == "renda"), 0.0)
    total_despesas = sum((float(l["valor"] or 0) for l in lancamentos if l["tipo"] == "despesa"), 0.0)
    saldo = total_renda - total_despesas
    percentual_comprometido = (total_despesas / total_renda * 100) if total_renda > 0 else 0.0

    despesas_por_categoria = {}
    for l in lancamentos:
        if l["tipo"] == "despesa":
            despesas_por_categoria[l["categoria"]] = despesas_por_categoria.get(l["categoria"], 0.0) + float(l["valor"] or 0)
    categorias_ordenadas = sorted(despesas_por_categoria.items(), key=lambda item: item[1], reverse=True)

    # Contribuição por membro. Lançamentos sem membro entram em "Família (geral)".
    contribuicoes = {}
    ordem = []
    for membro in membros:
        contribuicoes[membro["id"]] = {
            "membro_id": membro["id"],
            "nome": membro["nome"],
            "parentesco": membro["parentesco"],
            "renda": 0.0,
            "despesas_pagas": 0.0,
        }
        ordem.append(membro["id"])

    for l in lancamentos:
        chave = l["membro_id"] if l["membro_id"] in contribuicoes else None
        if chave is None and None not in contribuicoes:
            contribuicoes[None] = {
                "membro_id": None,
                "nome": "Família (geral)",
                "parentesco": None,
                "renda": 0.0,
                "despesas_pagas": 0.0,
            }
            ordem.append(None)
        campo = "renda" if l["tipo"] == "renda" else "despesas_pagas"
        contribuicoes[chave][campo] += float(l["valor"] or 0)

    por_membro = []
    for chave in ordem:
        item = contribuicoes[chave]
        if total_renda > 0:
            item["percentual_renda"] = item["renda"] / total_renda * 100
            # Parte justa: fatia das despesas proporcional à renda de cada um.
            # Não se aplica a "Família (geral)", que não é uma pessoa.
            item["parte_justa"] = (
                total_despesas * item["renda"] / total_renda
                if chave is not None else None
            )
        else:
            item["percentual_renda"] = 0.0
            item["parte_justa"] = None
        item["diferenca"] = (
            item["despesas_pagas"] - item["parte_justa"]
            if item["parte_justa"] is not None else None
        )
        por_membro.append(item)

    variacao_despesas = None
    if despesas_mes_anterior > 0:
        variacao_despesas = (total_despesas - despesas_mes_anterior) / despesas_mes_anterior * 100

    return {
        "disponivel": True,
        "membros": membros,
        "lancamentos": lancamentos,
        "total_renda": total_renda,
        "total_despesas": total_despesas,
        "saldo": saldo,
        "percentual_comprometido": percentual_comprometido,
        "categorias_labels": [nome for nome, _ in categorias_ordenadas],
        "categorias_valores": [round(valor, 2) for _, valor in categorias_ordenadas],
        "por_membro": por_membro,
        "despesas_mes_anterior": despesas_mes_anterior,
        "variacao_despesas": variacao_despesas,
        "recorrentes_pendentes": recorrentes_pendentes,
    }


def normalizar_nome(texto):
    """Minúsculas, sem acentos e com espaços simples, para comparar nomes."""
    import unicodedata
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^a-z0-9 ]", " ", texto.lower())
    return " ".join(texto.split())


def variantes_nome_bloqueado(nome_normalizado):
    """
    Formas de um nome bloqueado que contam como o nome: o nome completo e,
    quando ele tem dois ou mais nomes, os dois primeiros juntos
    (extratos de Pix costumam cortar o nome).
    """
    partes = nome_normalizado.split()
    variantes = {nome_normalizado}
    if len(partes) >= 2:
        variantes.add(" ".join(partes[:2]))
    return variantes


def texto_tem_nome_bloqueado(texto, nomes_normalizados):
    alvo = f" {normalizar_nome(texto)} "
    for nome in nomes_normalizados:
        for variante in variantes_nome_bloqueado(nome):
            if variante and f" {variante} " in alvo:
                return True
    return False


def obter_contexto_familia(usuario_id, cur, criar=False):
    """
    Devolve {"familia_id", "dono", "tipo_conta"} do usuário logado.
    Conta pessoal: a família de que ela é dona (criada se criar=True).
    Conta da família: a família ligada à conta. Nunca é dona.
    """
    cur.execute("""
        SELECT tipo_conta, familia_id
        FROM usuarios
        WHERE id = %s
    """, (usuario_id,))
    usuario = cur.fetchone()
    if not usuario:
        return None

    if usuario["tipo_conta"] == "familia":
        return {"familia_id": usuario["familia_id"], "dono": False, "tipo_conta": "familia"}

    cur.execute("SELECT id FROM familias WHERE dono_usuario_id = %s", (usuario_id,))
    familia = cur.fetchone()
    if not familia and criar:
        cur.execute("""
            INSERT INTO familias (dono_usuario_id)
            VALUES (%s)
            ON CONFLICT (dono_usuario_id) DO UPDATE SET dono_usuario_id = EXCLUDED.dono_usuario_id
            RETURNING id
        """, (usuario_id,))
        familia = cur.fetchone()
    return {
        "familia_id": familia["id"] if familia else None,
        "dono": True,
        "tipo_conta": "pessoal",
    }


def buscar_nomes_bloqueados(familia_id, cur):
    cur.execute("""
        SELECT id, nome, nome_normalizado
        FROM familia_nomes_bloqueados
        WHERE familia_id = %s
        ORDER BY nome
    """, (familia_id,))
    return cur.fetchall()


def nomes_bloqueados_da_conta(usuario_id, cur):
    """Nomes normalizados que não podem entrar nas transações desta conta."""
    try:
        cur.execute("""
            SELECT nome_normalizado
            FROM conta_nomes_bloqueados
            WHERE usuario_id = %s
        """, (usuario_id,))
    except Exception:
        # Banco ainda sem a migração: nenhum nome bloqueado.
        cur.connection.rollback()
        return []
    return [linha["nome_normalizado"] for linha in cur.fetchall()]


def descricao_bloqueada_na_conta(usuario_id, descricao, cur):
    return texto_tem_nome_bloqueado(descricao, nomes_bloqueados_da_conta(usuario_id, cur))


MENSAGEM_NOME_BLOQUEADO_CONTA = "Esse lançamento não pode entrar nesta conta."


def buscar_contas_familia(familia_id, cur):
    cur.execute("""
        SELECT id, nome, email, created_at
        FROM usuarios
        WHERE familia_id = %s AND tipo_conta = 'familia'
        ORDER BY nome
    """, (familia_id,))
    return cur.fetchall()


# --- Formato brasileiro de valores -------------------------------------------

_MESES_PT = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]


def normalizar_valor_br(texto):
    """Converte '1.234,56', '1234,56' ou '1234.56' para '1234.56'.

    Devolve a string pronta para float()/Decimal(), sem validar o número.
    """
    if texto is None:
        return ""
    valor = str(texto).strip().replace("R$", "").replace(" ", "").replace("\u00a0", "")
    if "," in valor:
        # Vírgula é o decimal: pontos são separador de milhar.
        valor = valor.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", valor):
        # Só pontos em grupos de 3 (ex.: 1.234): separador de milhar.
        valor = valor.replace(".", "")
    return valor


def formatar_brl(valor, sinal=False):
    """Formata como moeda brasileira: R$ 1.234,56.

    Com sinal=True, positivos ganham '+' e negativos '−' antes do R$.
    """
    try:
        numero = float(valor or 0)
    except (TypeError, ValueError):
        numero = 0.0
    texto = f"{abs(numero):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if numero < 0:
        return f"\u2212 R$\u00a0{texto}"
    if sinal and numero > 0:
        return f"+ R$\u00a0{texto}"
    return f"R$\u00a0{texto}"


def formatar_percentual(valor, casas=1):
    try:
        numero = float(valor or 0)
    except (TypeError, ValueError):
        numero = 0.0
    return f"{numero:.{casas}f}".replace(".", ",") + "%"


def formatar_mes_extenso(mes):
    """'2026-12' -> 'Dezembro de 2026'. Vazio devolve o mês atual."""
    try:
        ano, numero = (int(p) for p in str(mes).split("-")[:2])
    except (TypeError, ValueError):
        hoje = date.today()
        ano, numero = hoje.year, hoje.month
    if not 1 <= numero <= 12:
        hoje = date.today()
        ano, numero = hoje.year, hoje.month
    return f"{_MESES_PT[numero - 1].capitalize()} de {ano}"


def formatar_valor_input(valor):
    """Valor para preencher um campo de formulário: 1234.5 -> '1234,50'."""
    try:
        return f"{float(valor or 0):.2f}".replace(".", ",")
    except (TypeError, ValueError):
        return ""


def calcular_serie_saldo_diario(usuario_id, conn=None, hoje=None):
    """
    Saldo acumulado dia a dia, do primeiro lançamento até hoje, para o gráfico
    "Saldo ao longo do tempo". Usa a mesma regra de calcular_saldo_global
    (transações ligadas a metas ficam de fora). Dias sem lançamento repetem o
    saldo do dia anterior.

    Retorna uma lista de pares ["AAAA-MM-DD", saldo].
    """
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()

    try:
        cur.execute("""
            SELECT
                data,
                COALESCE(SUM(CASE WHEN tipo = 'entrada' THEN valor ELSE -valor END), 0) AS liquido
            FROM transacoes
            WHERE usuario_id = %s
              AND meta_id IS NULL
            GROUP BY data
            ORDER BY data
        """, (usuario_id,))
        linhas = cur.fetchall()
    finally:
        if fechar_conn:
            conn.close()

    if not linhas:
        return []

    liquido_por_dia = {}
    for linha in linhas:
        dia = linha["data"]
        if isinstance(dia, datetime):
            dia = dia.date()
        liquido_por_dia[dia] = liquido_por_dia.get(dia, 0.0) + float(linha["liquido"] or 0)

    hoje = hoje or date.today()
    inicio = min(liquido_por_dia)
    fim = max(hoje, max(liquido_por_dia))

    serie = []
    saldo = 0.0
    dia = inicio
    while dia <= fim:
        saldo += liquido_por_dia.get(dia, 0.0)
        serie.append([dia.isoformat(), round(saldo, 2)])
        dia += timedelta(days=1)
    return serie


def calcular_gastos_por_categoria(usuario_id, mes, conn=None):
    """Tabela "Para onde foi o dinheiro": quanto saiu em cada categoria.

    Devolve duas visões das saídas (sem movimentações de metas):
    - "mes": o mês escolhido, com os lançamentos de cada categoria;
    - "ano": o ano inteiro desse mês, com o total de cada mês por categoria.
    Cada linha traz nome, total, quantidade de lançamentos e % do total.
    """
    fechar_conn = conn is None
    conn = conn or conectar()
    cur = conn.cursor()

    inicio_mes, fim_mes = intervalo_mes(mes)
    ano = inicio_mes.year

    try:
        cur.execute("""
            SELECT
                COALESCE(c.id, 0) AS categoria_id,
                COALESCE(c.nome, 'Sem categoria') AS categoria_nome,
                EXTRACT(MONTH FROM t.data)::int AS mes_numero,
                COUNT(*) AS quantidade,
                COALESCE(SUM(t.valor), 0) AS total
            FROM transacoes t
            LEFT JOIN categorias c
              ON t.categoria_id = c.id
             AND c.usuario_id = t.usuario_id
            WHERE t.usuario_id = %s
              AND t.meta_id IS NULL
              AND t.tipo = 'saida'
              AND t.data >= %s
              AND t.data < %s
            GROUP BY 1, 2, 3
        """, (usuario_id, date(ano, 1, 1), date(ano + 1, 1, 1)))
        linhas_ano = cur.fetchall()

        cur.execute("""
            SELECT
                COALESCE(t.categoria_id, 0) AS categoria_id,
                t.descricao,
                t.data,
                t.valor
            FROM transacoes t
            LEFT JOIN categorias c
              ON t.categoria_id = c.id
             AND c.usuario_id = t.usuario_id
            WHERE t.usuario_id = %s
              AND t.meta_id IS NULL
              AND t.tipo = 'saida'
              AND t.data >= %s
              AND t.data < %s
            ORDER BY t.valor DESC, t.data DESC, t.id DESC
        """, (usuario_id, inicio_mes, fim_mes))
        lancamentos_mes = cur.fetchall()
    finally:
        if fechar_conn:
            conn.close()

    lancamentos_por_categoria = {}
    for item in lancamentos_mes:
        lancamentos_por_categoria.setdefault(int(item["categoria_id"]), []).append({
            "descricao": item["descricao"] or "Sem descrição",
            "data": item["data"],
            "valor": float(item["valor"] or 0),
        })

    visao_mes = {}
    visao_ano = {}
    for linha in linhas_ano:
        chave = int(linha["categoria_id"])
        total = float(linha["total"] or 0)
        quantidade = int(linha["quantidade"] or 0)

        anual = visao_ano.setdefault(chave, {
            "nome": linha["categoria_nome"],
            "total": 0.0,
            "quantidade": 0,
            "meses": [0.0] * 12,
        })
        anual["total"] += total
        anual["quantidade"] += quantidade
        anual["meses"][int(linha["mes_numero"]) - 1] += total

        if int(linha["mes_numero"]) == inicio_mes.month:
            mensal = visao_mes.setdefault(chave, {
                "nome": linha["categoria_nome"],
                "total": 0.0,
                "quantidade": 0,
                "lancamentos": lancamentos_por_categoria.get(chave, []),
            })
            mensal["total"] += total
            mensal["quantidade"] += quantidade

    def montar(visao):
        linhas = sorted(visao.values(), key=lambda l: (-l["total"], l["nome"].lower()))
        total = sum(l["total"] for l in linhas)
        maior = linhas[0]["total"] if linhas else 0
        for l in linhas:
            l["percentual"] = (l["total"] / total * 100) if total else 0
            l["largura"] = (l["total"] / maior * 100) if maior else 0
        return {
            "linhas": linhas,
            "total": total,
            "quantidade": sum(l["quantidade"] for l in linhas),
        }

    resultado_ano = montar(visao_ano)
    for l in resultado_ano["linhas"]:
        l["meses"] = [
            {"nome": _MESES_PT[i].capitalize(), "valor": valor}
            for i, valor in enumerate(l["meses"])
            if valor
        ]

    return {
        "mes_nome": formatar_mes_extenso(mes),
        "ano": ano,
        "mes": montar(visao_mes),
        "ano_dados": resultado_ano,
    }
