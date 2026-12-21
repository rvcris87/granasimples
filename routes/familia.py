"""
Área de Família: membros da casa, renda e despesas familiares.

Os dados ficam em tabelas próprias (familia_membros e familia_lancamentos)
e não se misturam com as transações pessoais do usuário.
Toda consulta e alteração é filtrada por usuario_id (proteção contra IDOR)
e todo formulário passa pelo CSRFProtect global do app.
"""

import calendar
import logging
from datetime import datetime

import psycopg2
from flask import Blueprint, flash, redirect, request, session, url_for

from db import conectar
from decorators import login_required
from utils import (
    adicionar_meses,
    categoria_familia_valida,
    intervalo_mes,
    normalizar_texto,
    parse_mes,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

familia_bp = Blueprint("familia", __name__, url_prefix="/familia")

LIMITE_NOME = 80
LIMITE_PARENTESCO = 40
LIMITE_DESCRICAO = 120
VALOR_MAXIMO = 9_999_999_999.99


def voltar_familia(mensagem=None, categoria="sucesso", mes=None):
    if mensagem:
        flash(mensagem, categoria)
    mes = mes or request.form.get("mes", "").strip()
    try:
        parse_mes(mes)
    except ValueError:
        mes = None
    if mes:
        return redirect(url_for("dashboard.app_dashboard", mes=mes, _anchor="familia"))
    return redirect(url_for("dashboard.app_dashboard", _anchor="familia"))


@familia_bp.route("/membros", methods=["POST"])
@login_required
def add_membro():
    usuario_id = session["usuario_id"]
    nome = normalizar_texto(request.form.get("nome", ""))
    parentesco = normalizar_texto(request.form.get("parentesco", "")) or None

    if len(nome) < 2:
        return voltar_familia("Informe o nome do membro da família.", "erro")
    if len(nome) > LIMITE_NOME:
        return voltar_familia(f"O nome pode ter no máximo {LIMITE_NOME} caracteres.", "erro")
    if parentesco and len(parentesco) > LIMITE_PARENTESCO:
        return voltar_familia(f"O parentesco pode ter no máximo {LIMITE_PARENTESCO} caracteres.", "erro")

    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO familia_membros (usuario_id, nome, parentesco)
            VALUES (%s, %s, %s)
        """, (usuario_id, nome, parentesco))
        conn.commit()
        return voltar_familia(f"{nome} foi adicionado(a) à família.")
    except psycopg2.errors.UniqueViolation:
        if conn:
            conn.rollback()
        return voltar_familia("Já existe um membro com esse nome.", "erro")
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao adicionar membro da família para usuário {usuario_id}: {e}")
        return voltar_familia("Não foi possível salvar o membro. Tente novamente.", "erro")
    finally:
        if conn:
            conn.close()


@familia_bp.route("/membros/<int:membro_id>/excluir", methods=["POST"])
@login_required
def excluir_membro(membro_id):
    usuario_id = session["usuario_id"]
    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()
        # Os lançamentos do membro continuam, só perdem o vínculo (ON DELETE SET NULL).
        cur.execute("""
            DELETE FROM familia_membros
            WHERE id = %s AND usuario_id = %s
        """, (membro_id, usuario_id))
        conn.commit()

        if cur.rowcount == 0:
            return voltar_familia("Membro não encontrado.", "erro")
        return voltar_familia("Membro removido. Os lançamentos dele foram mantidos como da família.")
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao excluir membro {membro_id} para usuário {usuario_id}: {e}")
        return voltar_familia("Não foi possível remover o membro. Tente novamente.", "erro")
    finally:
        if conn:
            conn.close()


@familia_bp.route("/lancamentos", methods=["POST"])
@login_required
def add_lancamento():
    usuario_id = session["usuario_id"]
    tipo = request.form.get("tipo", "").strip()
    descricao = normalizar_texto(request.form.get("descricao", ""))
    valor = request.form.get("valor", "").strip().replace(",", ".")
    categoria = request.form.get("categoria", "").strip()
    membro_id = request.form.get("membro_id", "").strip()
    data_texto = request.form.get("data", "").strip()
    recorrente = request.form.get("recorrente") == "on"

    if tipo not in ("renda", "despesa"):
        return voltar_familia("Escolha se é renda ou despesa.", "erro")
    if not descricao:
        return voltar_familia("Informe a descrição do lançamento.", "erro")
    if len(descricao) > LIMITE_DESCRICAO:
        return voltar_familia(f"A descrição pode ter no máximo {LIMITE_DESCRICAO} caracteres.", "erro")
    if not categoria_familia_valida(tipo, categoria):
        return voltar_familia("Escolha uma categoria válida para esse tipo.", "erro")

    try:
        valor = round(float(valor), 2)
    except ValueError:
        return voltar_familia("Valor inválido.", "erro")
    if valor <= 0 or valor > VALOR_MAXIMO:
        return voltar_familia("O valor deve ser maior que zero.", "erro")

    try:
        data_lancamento = datetime.strptime(data_texto, "%Y-%m-%d").date()
    except ValueError:
        return voltar_familia("Data inválida.", "erro")

    try:
        membro_id = int(membro_id) if membro_id else None
    except ValueError:
        return voltar_familia("Membro inválido.", "erro")

    mes_lancamento = data_lancamento.strftime("%Y-%m")

    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()

        if membro_id is not None:
            cur.execute("""
                SELECT id FROM familia_membros
                WHERE id = %s AND usuario_id = %s
            """, (membro_id, usuario_id))
            if not cur.fetchone():
                return voltar_familia("Membro não encontrado.", "erro")

        cur.execute("""
            INSERT INTO familia_lancamentos
                (usuario_id, membro_id, tipo, descricao, valor, categoria, data, recorrente)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (usuario_id, membro_id, tipo, descricao, valor, categoria, data_lancamento, recorrente))
        conn.commit()

        rotulo = "Renda" if tipo == "renda" else "Despesa"
        return voltar_familia(f"{rotulo} da família registrada.", mes=mes_lancamento)
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao adicionar lançamento da família para usuário {usuario_id}: {e}")
        return voltar_familia("Não foi possível salvar o lançamento. Tente novamente.", "erro")
    finally:
        if conn:
            conn.close()


@familia_bp.route("/lancamentos/<int:lancamento_id>/excluir", methods=["POST"])
@login_required
def excluir_lancamento(lancamento_id):
    usuario_id = session["usuario_id"]
    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()
        cur.execute("""
            DELETE FROM familia_lancamentos
            WHERE id = %s AND usuario_id = %s
        """, (lancamento_id, usuario_id))
        conn.commit()

        if cur.rowcount == 0:
            return voltar_familia("Lançamento não encontrado.", "erro")
        return voltar_familia("Lançamento excluído.")
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao excluir lançamento {lancamento_id} para usuário {usuario_id}: {e}")
        return voltar_familia("Não foi possível excluir o lançamento. Tente novamente.", "erro")
    finally:
        if conn:
            conn.close()


@familia_bp.route("/repetir-recorrentes", methods=["POST"])
@login_required
def repetir_recorrentes():
    """Copia para o mês escolhido os lançamentos recorrentes do mês anterior."""
    usuario_id = session["usuario_id"]
    mes = request.form.get("mes", "").strip()

    try:
        inicio, fim = intervalo_mes(mes)
    except ValueError:
        return voltar_familia("Mês inválido. Use o filtro do painel antes de repetir.", "erro")

    inicio_anterior = adicionar_meses(inicio, -1)
    ultimo_dia = calendar.monthrange(inicio.year, inicio.month)[1]

    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO familia_lancamentos
                (usuario_id, membro_id, tipo, descricao, valor, categoria, data, recorrente, origem_id)
            SELECT
                a.usuario_id,
                a.membro_id,
                a.tipo,
                a.descricao,
                a.valor,
                a.categoria,
                make_date(%s, %s, LEAST(EXTRACT(DAY FROM a.data)::int, %s)),
                TRUE,
                COALESCE(a.origem_id, a.id)
            FROM familia_lancamentos a
            WHERE a.usuario_id = %s
              AND a.recorrente = TRUE
              AND a.data >= %s
              AND a.data < %s
              AND NOT EXISTS (
                  SELECT 1
                  FROM familia_lancamentos b
                  WHERE b.usuario_id = a.usuario_id
                    AND b.data >= %s
                    AND b.data < %s
                    AND COALESCE(b.origem_id, b.id) = COALESCE(a.origem_id, a.id)
              )
        """, (
            inicio.year, inicio.month, ultimo_dia,
            usuario_id, inicio_anterior, inicio,
            inicio, fim,
        ))
        copiados = cur.rowcount
        conn.commit()

        if copiados:
            return voltar_familia(f"{copiados} lançamento(s) recorrente(s) repetido(s) em {mes}.", mes=mes)
        return voltar_familia(f"Os recorrentes do mês anterior já estão em {mes}.", "aviso", mes=mes)
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao repetir recorrentes da família para usuário {usuario_id}: {e}")
        return voltar_familia("Não foi possível repetir os recorrentes. Tente novamente.", "erro", mes=mes)
    finally:
        if conn:
            conn.close()
