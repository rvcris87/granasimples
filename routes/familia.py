"""
Área de Família: um espaço separado das finanças pessoais.

- A família pertence a uma conta pessoal (a dona), que vê tudo no próprio painel.
- Contas do tipo "familia" entram só na página /familia e nunca veem as
  finanças pessoais da dona (o bloqueio fica em app.py, antes de cada rota).
- Toda consulta e alteração é filtrada por familia_id (proteção contra IDOR)
  e todo formulário passa pelo CSRFProtect global do app.
- Nomes bloqueados nunca entram nos lançamentos nem nos membros da família.
"""

import calendar
import logging
from datetime import date, datetime

import psycopg2
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import generate_password_hash

from db import conectar
from decorators import login_required
from utils import (
    CATEGORIAS_FAMILIA,
    adicionar_meses,
    buscar_nomes_bloqueados,
    calcular_dados_familia,
    categoria_familia_valida,
    dados_familia_vazios,
    email_valido,
    intervalo_mes,
    nome_valido,
    normalizar_nome,
    normalizar_texto,
    normalizar_valor_br,
    obter_contexto_familia,
    parse_mes,
    senha_valida,
    texto_tem_nome_bloqueado,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

familia_bp = Blueprint("familia", __name__, url_prefix="/familia")

LIMITE_NOME = 80
LIMITE_PARENTESCO = 40
LIMITE_DESCRICAO = 120
LIMITE_NOME_BLOQUEADO = 120
VALOR_MAXIMO = 9_999_999_999.99

MENSAGEM_BLOQUEIO = "Esse lançamento não pode entrar nas finanças da família."


def conta_da_familia():
    return session.get("tipo_conta") == "familia"


def voltar_familia(mensagem=None, categoria="sucesso", mes=None):
    if mensagem:
        flash(mensagem, categoria)
    mes = mes or request.form.get("mes", "").strip()
    try:
        parse_mes(mes)
    except ValueError:
        mes = None

    if conta_da_familia():
        if mes:
            return redirect(url_for("familia.pagina", mes=mes))
        return redirect(url_for("familia.pagina"))

    if mes:
        return redirect(url_for("dashboard.app_dashboard", mes=mes, _anchor="familia"))
    return redirect(url_for("dashboard.app_dashboard", _anchor="familia"))


def exigir_dona(contexto):
    return contexto is not None and contexto["dono"]


@familia_bp.route("", methods=["GET"])
@login_required
def pagina():
    """Página só da família, usada pelas contas da família."""
    if not conta_da_familia():
        mes = request.args.get("mes", "").strip()
        if mes:
            return redirect(url_for("dashboard.app_dashboard", mes=mes, _anchor="familia"))
        return redirect(url_for("dashboard.app_dashboard", _anchor="familia"))

    usuario_id = session["usuario_id"]
    mes = request.args.get("mes", "").strip() or date.today().strftime("%Y-%m")
    try:
        parse_mes(mes)
    except ValueError:
        return render_template(
            "erro.html",
            codigo=400,
            titulo="Filtro inválido",
            mensagem="O filtro de mês fornecido é inválido. Use o seletor de mês."
        ), 400

    conn = None
    try:
        conn = conectar()
        conn.autocommit = True
        cur = conn.cursor()
        contexto = obter_contexto_familia(usuario_id, cur)
        if not contexto or not contexto["familia_id"] or contexto["dono"]:
            session.clear()
            return redirect(url_for("auth.login"))
        familia = calcular_dados_familia(contexto["familia_id"], mes, conn=conn)
    except Exception as e:
        logger.exception(f"Erro ao carregar página da família para usuário {usuario_id}: {e}")
        familia = dados_familia_vazios(disponivel=False)
    finally:
        if conn:
            conn.close()

    return render_template(
        "familia.html",
        nome=session.get("usuario_nome", "Família"),
        familia=familia,
        familia_dono=False,
        familia_contas=[],
        familia_nomes_bloqueados=[],
        categorias_familia=CATEGORIAS_FAMILIA,
        mes=mes,
        mes_referencia=mes,
        data_hoje=date.today().isoformat(),
    )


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
        contexto = obter_contexto_familia(usuario_id, cur, criar=True)
        familia_id = contexto["familia_id"]

        bloqueados = [b["nome_normalizado"] for b in buscar_nomes_bloqueados(familia_id, cur)]
        if texto_tem_nome_bloqueado(f"{nome} {parentesco or ''}", bloqueados):
            conn.rollback()
            return voltar_familia("Esse nome não pode entrar nas finanças da família.", "erro")

        cur.execute("""
            INSERT INTO familia_membros (familia_id, usuario_id, nome, parentesco)
            VALUES (%s, %s, %s, %s)
        """, (familia_id, usuario_id, nome, parentesco))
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
        contexto = obter_contexto_familia(usuario_id, cur)
        if not contexto or not contexto["familia_id"]:
            return voltar_familia("Membro não encontrado.", "erro")

        # Os lançamentos do membro continuam, só perdem o vínculo (ON DELETE SET NULL).
        cur.execute("""
            DELETE FROM familia_membros
            WHERE id = %s AND familia_id = %s
        """, (membro_id, contexto["familia_id"]))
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
        valor = round(float(normalizar_valor_br(valor)), 2)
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
        contexto = obter_contexto_familia(usuario_id, cur, criar=True)
        familia_id = contexto["familia_id"]

        bloqueados = [b["nome_normalizado"] for b in buscar_nomes_bloqueados(familia_id, cur)]
        if texto_tem_nome_bloqueado(descricao, bloqueados):
            conn.rollback()
            if contexto["dono"]:
                return voltar_familia(MENSAGEM_BLOQUEIO + " Registre nas suas finanças pessoais.", "erro")
            return voltar_familia(MENSAGEM_BLOQUEIO, "erro")

        if membro_id is not None:
            cur.execute("""
                SELECT id FROM familia_membros
                WHERE id = %s AND familia_id = %s
            """, (membro_id, familia_id))
            if not cur.fetchone():
                conn.rollback()
                return voltar_familia("Membro não encontrado.", "erro")

        cur.execute("""
            INSERT INTO familia_lancamentos
                (familia_id, usuario_id, membro_id, tipo, descricao, valor, categoria, data, recorrente)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (familia_id, usuario_id, membro_id, tipo, descricao, valor, categoria, data_lancamento, recorrente))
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
        contexto = obter_contexto_familia(usuario_id, cur)
        if not contexto or not contexto["familia_id"]:
            return voltar_familia("Lançamento não encontrado.", "erro")

        cur.execute("""
            DELETE FROM familia_lancamentos
            WHERE id = %s AND familia_id = %s
        """, (lancamento_id, contexto["familia_id"]))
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
        contexto = obter_contexto_familia(usuario_id, cur)
        if not contexto or not contexto["familia_id"]:
            return voltar_familia(f"Os recorrentes do mês anterior já estão em {mes}.", "aviso", mes=mes)

        cur.execute("""
            INSERT INTO familia_lancamentos
                (familia_id, usuario_id, membro_id, tipo, descricao, valor, categoria, data, recorrente, origem_id)
            SELECT
                a.familia_id,
                %s,
                a.membro_id,
                a.tipo,
                a.descricao,
                a.valor,
                a.categoria,
                make_date(%s, %s, LEAST(EXTRACT(DAY FROM a.data)::int, %s)),
                TRUE,
                COALESCE(a.origem_id, a.id)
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
        """, (
            usuario_id,
            inicio.year, inicio.month, ultimo_dia,
            contexto["familia_id"], inicio_anterior, inicio,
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


# ---------------------------------------------------------------------------
# Só a dona da família: acessos da família e nomes bloqueados.
# ---------------------------------------------------------------------------

@familia_bp.route("/contas", methods=["POST"])
@login_required
def add_conta():
    usuario_id = session["usuario_id"]
    nome = normalizar_texto(request.form.get("nome", ""))
    email = request.form.get("email", "").strip().lower()
    senha = request.form.get("senha", "")
    confirmar_senha = request.form.get("confirmar_senha", "")

    if not nome_valido(nome) or len(nome) > LIMITE_NOME:
        return voltar_familia("Informe um nome de 2 a 80 caracteres para o acesso.", "erro")
    if not email_valido(email):
        return voltar_familia("Digite um e-mail válido para o acesso da família.", "erro")
    if not senha_valida(senha):
        return voltar_familia("A senha do acesso da família deve ter pelo menos 8 caracteres.", "erro")
    if senha != confirmar_senha:
        return voltar_familia("As senhas do acesso da família não conferem.", "erro")

    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()
        contexto = obter_contexto_familia(usuario_id, cur, criar=True)
        if not exigir_dona(contexto):
            conn.rollback()
            return voltar_familia("Só a dona da família pode criar acessos.", "erro")

        cur.execute("SELECT id FROM usuarios WHERE email = %s", (email,))
        if cur.fetchone():
            conn.rollback()
            return voltar_familia("Esse email já tem uma conta no GranaSimples.", "erro")

        cur.execute("""
            INSERT INTO usuarios (nome, email, senha, tipo_conta, familia_id)
            VALUES (%s, %s, %s, 'familia', %s)
        """, (nome, email, generate_password_hash(senha), contexto["familia_id"]))
        conn.commit()
        return voltar_familia(f"Acesso da família criado para {email}.")
    except psycopg2.errors.UniqueViolation:
        if conn:
            conn.rollback()
        return voltar_familia("Esse email já tem uma conta no GranaSimples.", "erro")
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao criar acesso da família para usuário {usuario_id}: {e}")
        return voltar_familia("Não foi possível criar o acesso. Tente novamente.", "erro")
    finally:
        if conn:
            conn.close()


@familia_bp.route("/contas/<int:conta_id>/excluir", methods=["POST"])
@login_required
def excluir_conta(conta_id):
    usuario_id = session["usuario_id"]
    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()
        contexto = obter_contexto_familia(usuario_id, cur)
        if not exigir_dona(contexto) or not contexto["familia_id"]:
            return voltar_familia("Acesso não encontrado.", "erro")

        # Os lançamentos feitos por esse acesso continuam na família.
        cur.execute("""
            DELETE FROM usuarios
            WHERE id = %s AND familia_id = %s AND tipo_conta = 'familia'
        """, (conta_id, contexto["familia_id"]))
        conn.commit()

        if cur.rowcount == 0:
            return voltar_familia("Acesso não encontrado.", "erro")
        return voltar_familia("Acesso da família removido. Os lançamentos continuam na família.")
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao remover acesso {conta_id} da família do usuário {usuario_id}: {e}")
        return voltar_familia("Não foi possível remover o acesso. Tente novamente.", "erro")
    finally:
        if conn:
            conn.close()


@familia_bp.route("/nomes-bloqueados", methods=["POST"])
@login_required
def add_nome_bloqueado():
    usuario_id = session["usuario_id"]
    nome = normalizar_texto(request.form.get("nome", ""))
    nome_normalizado = normalizar_nome(nome)

    if len(nome_normalizado) < 3:
        return voltar_familia("Informe o nome que nunca pode entrar na família.", "erro")
    if len(nome) > LIMITE_NOME_BLOQUEADO:
        return voltar_familia(f"O nome pode ter no máximo {LIMITE_NOME_BLOQUEADO} caracteres.", "erro")

    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()
        contexto = obter_contexto_familia(usuario_id, cur, criar=True)
        if not exigir_dona(contexto):
            conn.rollback()
            return voltar_familia("Só a dona da família pode mudar essa lista.", "erro")

        cur.execute("""
            INSERT INTO familia_nomes_bloqueados (familia_id, nome, nome_normalizado)
            VALUES (%s, %s, %s)
            ON CONFLICT (familia_id, nome_normalizado) DO NOTHING
        """, (contexto["familia_id"], nome, nome_normalizado))
        conn.commit()
        return voltar_familia("Nome bloqueado: ele não entra mais nas finanças da família.")
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao bloquear nome na família do usuário {usuario_id}: {e}")
        return voltar_familia("Não foi possível salvar o nome. Tente novamente.", "erro")
    finally:
        if conn:
            conn.close()


@familia_bp.route("/nomes-bloqueados/<int:bloqueio_id>/excluir", methods=["POST"])
@login_required
def excluir_nome_bloqueado(bloqueio_id):
    usuario_id = session["usuario_id"]
    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()
        contexto = obter_contexto_familia(usuario_id, cur)
        if not exigir_dona(contexto) or not contexto["familia_id"]:
            return voltar_familia("Nome não encontrado.", "erro")

        cur.execute("""
            DELETE FROM familia_nomes_bloqueados
            WHERE id = %s AND familia_id = %s
        """, (bloqueio_id, contexto["familia_id"]))
        conn.commit()

        if cur.rowcount == 0:
            return voltar_familia("Nome não encontrado.", "erro")
        return voltar_familia("Nome removido da lista de bloqueio.")
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao remover nome bloqueado {bloqueio_id} do usuário {usuario_id}: {e}")
        return voltar_familia("Não foi possível remover o nome. Tente novamente.", "erro")
    finally:
        if conn:
            conn.close()
