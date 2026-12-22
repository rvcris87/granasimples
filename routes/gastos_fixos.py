from flask import Blueprint, request, redirect, url_for, session, flash
import logging
import psycopg2
from decorators import login_required
from db import conectar
from datetime import date
import calendar
from utils import (
    MENSAGEM_NOME_BLOQUEADO_CONTA,
    descricao_bloqueada_na_conta,
    nomes_bloqueados_da_conta,
    normalizar_valor_br,
    parse_mes,
    redirecionar_dashboard,
    texto_tem_nome_bloqueado,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

gastos_fixos_bp = Blueprint("gastos_fixos", __name__)

@gastos_fixos_bp.route("/add_gasto_fixo", methods=["POST"])
@login_required
def add_gasto_fixo():
    usuario_id = session["usuario_id"]
    mes_dashboard = request.form.get("mes", "").strip()
    descricao = request.form.get("descricao", "").strip()
    valor = request.form.get("valor", "").strip()
    categoria_id = request.form.get("categoria_id", "").strip()
    dia_vencimento = request.form.get("dia_vencimento", "").strip()

    if not descricao or not valor or not dia_vencimento:
        return redirecionar_dashboard("Preencha os campos do gasto fixo.", "erro", mes_dashboard)

    try:
        valor = float(normalizar_valor_br(valor))
    except ValueError:
        return redirecionar_dashboard("Valor inválido.", "erro", mes_dashboard)

    if valor <= 0:
        return redirecionar_dashboard("O valor deve ser maior que zero.", "erro", mes_dashboard)

    try:
        dia_vencimento = int(dia_vencimento)
    except ValueError:
        return redirecionar_dashboard("Dia de vencimento inválido.", "erro", mes_dashboard)

    if dia_vencimento < 1 or dia_vencimento > 31:
        return redirecionar_dashboard("O dia de vencimento deve estar entre 1 e 31.", "erro", mes_dashboard)

    try:
        categoria_id = int(categoria_id) if categoria_id else None
    except ValueError:
        return redirecionar_dashboard("Categoria inválida.", "erro", mes_dashboard)

    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()

        cur.execute("""
            SELECT id
            FROM gastos_fixos
            WHERE usuario_id = %s
              AND LOWER(TRIM(descricao)) = LOWER(TRIM(%s))
              AND valor = %s
              AND dia_vencimento = %s
              AND ativo = TRUE
            LIMIT 1
        """, (usuario_id, descricao, valor, dia_vencimento))
        
        if cur.fetchone():
            return redirecionar_dashboard("Esse gasto fixo já existe.", "erro", mes_dashboard)

        if descricao_bloqueada_na_conta(usuario_id, descricao, cur):
            return redirecionar_dashboard(MENSAGEM_NOME_BLOQUEADO_CONTA, "erro", mes_dashboard)

        if categoria_id:
            cur.execute("""
                SELECT id, tipo
                FROM categorias
                WHERE id = %s AND usuario_id = %s
            """, (categoria_id, usuario_id))
            categoria = cur.fetchone()
            if not categoria:
                return redirecionar_dashboard("Categoria não encontrada.", "erro", mes_dashboard)
            if categoria["tipo"] != "saida":
                return redirecionar_dashboard("Gastos fixos devem usar uma categoria de saída.", "erro", mes_dashboard)

        cur.execute("""
            INSERT INTO gastos_fixos (usuario_id, descricao, valor, categoria_id, dia_vencimento, ativo)
            VALUES (%s, %s, %s, %s, %s, TRUE)
        """, (usuario_id, descricao, valor, categoria_id, dia_vencimento))

        conn.commit()
        return redirecionar_dashboard("Gasto fixo adicionado com sucesso.", "sucesso", mes_dashboard)

    except psycopg2.errors.UniqueViolation:
        if conn:
            conn.rollback()
        return redirecionar_dashboard("Esse gasto fixo já existe.", "erro", mes_dashboard)
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao adicionar gasto fixo para usuário {usuario_id}: {e}")
        return redirecionar_dashboard("Não foi possível salvar o gasto fixo. Tente novamente.", "erro", mes_dashboard)
    finally:
        if conn:
            conn.close()


@gastos_fixos_bp.route("/toggle_gasto_fixo/<int:gasto_id>", methods=["POST"])
@login_required
def toggle_gasto_fixo(gasto_id):
    usuario_id = session["usuario_id"]
    mes_dashboard = request.form.get("mes", "").strip()
    conn = None

    try:
        conn = conectar()
        cur = conn.cursor()

        cur.execute("""
            UPDATE gastos_fixos
            SET ativo = NOT ativo
            WHERE id = %s AND usuario_id = %s
        """, (gasto_id, usuario_id))
        conn.commit()

        if cur.rowcount == 0:
            flash("Gasto fixo não encontrado.", "erro")
        else:
            flash("Status do gasto fixo atualizado.", "sucesso")

    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao atualizar gasto fixo {gasto_id} para usuário {usuario_id}: {e}")
        flash("Não foi possível atualizar o gasto fixo. Tente novamente.", "erro")
    finally:
        if conn:
            conn.close()

    return redirect(url_for("dashboard.app_dashboard", mes=mes_dashboard) if mes_dashboard else url_for("dashboard.app_dashboard"))


@gastos_fixos_bp.route("/excluir_gasto_fixo/<int:gasto_id>", methods=["POST"])
@login_required
def excluir_gasto_fixo(gasto_id):
    usuario_id = session["usuario_id"]
    mes_dashboard = request.form.get("mes", "").strip()
    conn = None

    try:
        conn = conectar()
        cur = conn.cursor()

        cur.execute("""
            DELETE FROM gastos_fixos
            WHERE id = %s AND usuario_id = %s
        """, (gasto_id, usuario_id))
        conn.commit()

        if cur.rowcount == 0:
            flash("Gasto fixo não encontrado.", "erro")
        else:
            flash("Gasto fixo excluído com sucesso.", "sucesso")

    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao excluir gasto fixo {gasto_id} para usuário {usuario_id}: {e}")
        flash("Não foi possível excluir o gasto fixo. Tente novamente.", "erro")
    finally:
        if conn:
            conn.close()

    return redirect(url_for("dashboard.app_dashboard", mes=mes_dashboard) if mes_dashboard else url_for("dashboard.app_dashboard"))


@gastos_fixos_bp.route("/lancar_gastos_fixos_mes", methods=["POST"])
@login_required
def lancar_gastos_fixos_mes():
    usuario_id = session["usuario_id"]
    mes_referencia = request.form.get("mes", "").strip()

    try:
        parse_mes(mes_referencia)
    except ValueError:
        flash("Mês de lançamento inválido. Use o filtro do painel antes de lançar gastos fixos.", "erro")
        return redirect(url_for("dashboard.app_dashboard"))

    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()

        cur.execute("""
            SELECT id, descricao, valor, categoria_id, dia_vencimento
            FROM gastos_fixos
            WHERE usuario_id = %s AND ativo = TRUE
        """, (usuario_id,))
        gastos_fixos = cur.fetchall()
        nomes_bloqueados = nomes_bloqueados_da_conta(usuario_id, cur)

        lancados = 0
        ano, mes = map(int, mes_referencia.split("-"))
        ultimo_dia = calendar.monthrange(ano, mes)[1]

        for gasto in gastos_fixos:
            if texto_tem_nome_bloqueado(gasto["descricao"], nomes_bloqueados):
                continue

            cur.execute("""
                SELECT id
                FROM transacoes
                WHERE usuario_id = %s
                  AND gasto_fixo_id = %s
                  AND referencia_mes = %s
            """, (usuario_id, gasto["id"], mes_referencia))

            if cur.fetchone():
                continue

            dia = min(int(gasto["dia_vencimento"]), ultimo_dia)
            data_transacao = date(ano, mes, dia)

            cur.execute("""
                INSERT INTO transacoes
                    (usuario_id, descricao, valor, tipo, categoria_id, data, gasto_fixo_id, referencia_mes)
                VALUES (%s, %s, %s, 'saida', %s, %s, %s, %s)
            """, (
                usuario_id,
                gasto["descricao"],
                gasto["valor"],
                gasto["categoria_id"],
                data_transacao,
                gasto["id"],
                mes_referencia,
            ))
            lancados += 1

        conn.commit()

        if lancados:
            flash(f"{lancados} gasto(s) fixo(s) lançado(s) em {mes_referencia} com sucesso.", "sucesso")
        else:
            flash(f"Todos os gastos fixos já foram lançados em {mes_referencia}.", "aviso")

    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao lançar gastos fixos para usuário {usuario_id}: {e}")
        flash("Não foi possível lançar os gastos fixos. Tente novamente.", "erro")
    finally:
        if conn:
            conn.close()

    return redirect(url_for("dashboard.app_dashboard", mes=mes_referencia))
