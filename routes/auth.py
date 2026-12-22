import hashlib
import os
import secrets
from flask import Blueprint, flash, render_template, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash
import logging
import psycopg2

from db import conectar
from email_envio import email_configurado, enviar_email
from decorators import is_safe_url, login_required
from utils import (
    email_valido,
    senha_valida,
    nome_valido,
    verificar_bloqueio,
    registrar_tentativa,
    resetar_tentativas,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    erro = None
    email = ""

    if "usuario_id" in session:
        if session.get("tipo_conta") == "familia":
            return redirect(url_for("familia.pagina"))
        return redirect(url_for("dashboard.app_dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        senha = request.form.get("senha", "")

        if not email_valido(email):
            erro = "Digite um e-mail válido."
            return render_template("login.html", erro=erro, email=email)

        if verificar_bloqueio(email):
            erro = "Muitas tentativas. Tente novamente em alguns minutos."
            return render_template("login.html", erro=erro, email=email)

        conn = None
        try:
            conn = conectar()
            cur = conn.cursor()

            try:
                cur.execute("""
                    SELECT id, nome, senha, tipo_conta
                    FROM usuarios
                    WHERE email = %s
                """, (email,))
            except psycopg2.errors.UndefinedColumn:
                # Banco ainda sem a migração da família separada.
                conn.rollback()
                cur.execute("""
                    SELECT id, nome, senha, 'pessoal' AS tipo_conta
                    FROM usuarios
                    WHERE email = %s
                """, (email,))
            usuario = cur.fetchone()

            if usuario and check_password_hash(usuario["senha"], senha):
                resetar_tentativas(email)

                session.clear()
                session.permanent = True
                session["usuario_id"] = usuario["id"]
                session["usuario_nome"] = usuario["nome"]
                session["tipo_conta"] = usuario["tipo_conta"] or "pessoal"

                if session["tipo_conta"] == "familia":
                    return redirect(url_for("familia.pagina"))

                next_url = request.args.get("next") or request.form.get("next")
                if next_url and is_safe_url(next_url):
                    return redirect(next_url)
                return redirect(url_for("dashboard.app_dashboard"))
            else:
                registrar_tentativa(email)
                erro = "E-mail ou senha inválidos."

        except Exception as e:
            logger.exception(f"Erro ao fazer login: {e}")
            erro = "Não foi possível processar o login. Tente novamente."
        finally:
            if conn:
                conn.close()

    return render_template("login.html", erro=erro, email=email)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    erro = None
    nome = ""
    email = ""

    if "usuario_id" in session:
        return redirect(url_for("dashboard.app_dashboard"))

    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        email = request.form.get("email", "").strip().lower()
        senha = request.form.get("senha", "")
        confirmar_senha = request.form.get("confirmar_senha", "")

        if not nome_valido(nome):
            erro = "O nome deve ter pelo menos 2 caracteres."
            return render_template("register.html", erro=erro, nome=nome, email=email)

        if not email_valido(email):
            erro = "Digite um e-mail válido."
            return render_template("register.html", erro=erro, nome=nome, email=email)

        if not senha_valida(senha):
            erro = "A senha deve ter pelo menos 8 caracteres."
            return render_template("register.html", erro=erro, nome=nome, email=email)

        if senha != confirmar_senha:
            erro = "As senhas não conferem."
            return render_template("register.html", erro=erro, nome=nome, email=email)

        if not request.form.get("aceitar_termos"):
            erro = "Você precisa aceitar os Termos de Uso e a Política de Privacidade para criar uma conta."
            return render_template("register.html", erro=erro, nome=nome, email=email)

        conn = None
        try:
            conn = conectar()
            cur = conn.cursor()

            cur.execute("""
                SELECT id
                FROM usuarios
                WHERE email = %s
            """, (email,))
            usuario_existente = cur.fetchone()

            if usuario_existente:
                erro = "Esse email já está cadastrado."
                return render_template("register.html", erro=erro, nome=nome, email=email)

            senha_hash = generate_password_hash(senha)

            cur.execute("""
                INSERT INTO usuarios (nome, email, senha, consentimento_termos_em)
                VALUES (%s, %s, %s, NOW())
            """, (nome, email, senha_hash))

            conn.commit()

            cur.execute("""
                SELECT id, nome
                FROM usuarios
                WHERE email = %s
            """, (email,))
            usuario = cur.fetchone()

            session.clear()
            session.permanent = True
            session["usuario_id"] = usuario["id"]
            session["usuario_nome"] = usuario["nome"]
            session["tipo_conta"] = "pessoal"

            return redirect(url_for("dashboard.app_dashboard"))

        except Exception as e:
            if conn:
                conn.rollback()
            logger.exception(f"Erro ao registrar usuário: {e}")
            erro = "Não foi possível criar a conta. Tente novamente."
            return render_template("register.html", erro=erro, nome=nome, email=email)
        finally:
            if conn:
                conn.close()

    return render_template("register.html", erro=erro, nome=nome, email=email)


def _buscar_redefinicao(cur, token):
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    cur.execute("""
        SELECT r.id, r.usuario_id, u.email
        FROM senha_redefinicoes r
        JOIN usuarios u ON u.id = r.usuario_id
        WHERE r.token_hash = %s
          AND r.usado_em IS NULL
          AND r.expira_em > NOW()
    """, (token_hash,))
    return cur.fetchone()


@auth_bp.route("/redefinir-senha/<token>", methods=["GET", "POST"])
def redefinir_senha(token):
    if len(token) < 32 or len(token) > 128:
        return render_template("redefinir_senha.html", valido=False), 404

    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()
        redefinicao = _buscar_redefinicao(cur, token)

        if not redefinicao:
            return render_template("redefinir_senha.html", valido=False), 404

        if request.method == "GET":
            return render_template("redefinir_senha.html", valido=True)

        senha = request.form.get("senha", "")
        confirmar_senha = request.form.get("confirmar_senha", "")

        if not senha_valida(senha):
            return render_template("redefinir_senha.html", valido=True,
                                   erro="A senha deve ter pelo menos 8 caracteres.")
        if senha != confirmar_senha:
            return render_template("redefinir_senha.html", valido=True,
                                   erro="As senhas não conferem.")

        cur.execute("UPDATE usuarios SET senha = %s WHERE id = %s",
                    (generate_password_hash(senha), redefinicao["usuario_id"]))
        # Um link usado invalida todos os outros da mesma conta.
        cur.execute("""
            UPDATE senha_redefinicoes SET usado_em = NOW()
            WHERE usuario_id = %s AND usado_em IS NULL
        """, (redefinicao["usuario_id"],))
        cur.execute("DELETE FROM login_tentativas WHERE email = %s", (redefinicao["email"],))
        conn.commit()

        session.clear()
        flash("Senha alterada. Entre com a nova senha.", "sucesso")
        return redirect(url_for("auth.login"))
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao redefinir senha: {e}")
        if request.method != "POST":
            raise
        return render_template("redefinir_senha.html", valido=True,
                               erro="Não foi possível salvar a senha. Tente novamente.")
    finally:
        if conn:
            conn.close()


LINKS_POR_HORA = 3


@auth_bp.route("/esqueci-senha", methods=["GET", "POST"])
def esqueci_senha():
    if request.method == "GET":
        return render_template("esqueci_senha.html")

    email = request.form.get("email", "").strip().lower()
    if not email_valido(email):
        return render_template("esqueci_senha.html", erro="Digite um e-mail válido.", email=email)

    if not email_configurado():
        logger.error("Esqueci a senha: envio de email não configurado (SMTP_*).")
        return render_template(
            "esqueci_senha.html",
            erro="O envio de e-mail ainda não está ativado. Tente de novo mais tarde.",
            email=email,
        )

    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()
        cur.execute("SELECT id, nome FROM usuarios WHERE email = %s", (email,))
        usuario = cur.fetchone()

        # A resposta é a mesma com ou sem conta, para não revelar quem está cadastrado.
        if usuario:
            cur.execute("""
                SELECT COUNT(*) AS total
                FROM senha_redefinicoes
                WHERE usuario_id = %s AND created_at > NOW() - INTERVAL '1 hour'
            """, (usuario["id"],))
            if cur.fetchone()["total"] < LINKS_POR_HORA:
                token = secrets.token_urlsafe(32)
                token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
                cur.execute("""
                    INSERT INTO senha_redefinicoes (usuario_id, token_hash, expira_em)
                    VALUES (%s, %s, NOW() + INTERVAL '1 hour')
                """, (usuario["id"], token_hash))
                conn.commit()

                base = os.getenv("APP_URL", "https://granasimples.vercel.app").rstrip("/")
                link = f"{base}{url_for('auth.redefinir_senha', token=token)}"
                primeiro_nome = (usuario["nome"] or "").split(" ")[0] or "Olá"
                texto = (
                    f"Oi, {primeiro_nome}!\n\n"
                    "Alguém pediu para criar uma senha nova na sua conta do GranaSimples.\n"
                    "Se foi você, abra o link abaixo. Ele vale por 1 hora e funciona uma vez só:\n\n"
                    f"{link}\n\n"
                    "Se não foi você, é só ignorar este e-mail. Sua senha continua a mesma.\n\n"
                    "GranaSimples"
                )
                try:
                    enviar_email(email, "Crie uma senha nova no GranaSimples", texto)
                except Exception as e:
                    logger.exception(f"Erro ao enviar email de nova senha: {e}")
                    return render_template(
                        "esqueci_senha.html",
                        erro="Não conseguimos enviar o e-mail agora. Tente de novo em alguns minutos.",
                        email=email,
                    )
            else:
                logger.info("Esqueci a senha: limite de links por hora atingido.")

        return render_template("esqueci_senha.html", enviado=True)
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro no esqueci a senha: {e}")
        return render_template(
            "esqueci_senha.html",
            erro="Não foi possível processar agora. Tente de novo em alguns minutos.",
            email=email,
        )
    finally:
        if conn:
            conn.close()


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    return redirect(url_for("home"))


@auth_bp.route("/exportar-dados", methods=["GET"])
@login_required
def exportar_dados():
    import decimal
    import datetime
    import json
    from flask import Response

    usuario_id = session["usuario_id"]
    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()

        def serialize_data(val):
            if isinstance(val, (datetime.datetime, datetime.date)):
                return val.isoformat()
            if isinstance(val, decimal.Decimal):
                return float(val)
            return val

        def format_rows(rows):
            return [{k: serialize_data(v) for k, v in row.items()} for row in rows]

        cur.execute("""
            SELECT id, nome, email, created_at, consentimento_termos_em
            FROM usuarios
            WHERE id = %s
        """, (usuario_id,))
        usuario_info = cur.fetchone()

        if not usuario_info:
            return "Usuário não encontrado.", 404

        export_data = {
            "perfil": {k: serialize_data(v) for k, v in usuario_info.items()},
            "exportado_em": datetime.datetime.now().isoformat(),
            "dados": {}
        }

        cur.execute("""
            SELECT id, nome, tipo
            FROM categorias
            WHERE usuario_id = %s
            ORDER BY nome
        """, (usuario_id,))
        export_data["dados"]["categorias"] = format_rows(cur.fetchall())

        cur.execute("""
            SELECT id, descricao, valor, tipo, data, categoria_id, meta_id, gasto_fixo_id
            FROM transacoes
            WHERE usuario_id = %s
            ORDER BY data DESC
        """, (usuario_id,))
        export_data["dados"]["transacoes"] = format_rows(cur.fetchall())

        cur.execute("""
            SELECT id, titulo, valor_meta, valor_atual, arquivada_em, created_at, ativo
            FROM metas
            WHERE usuario_id = %s
            ORDER BY created_at DESC
        """, (usuario_id,))
        export_data["dados"]["metas"] = format_rows(cur.fetchall())

        cur.execute("""
            SELECT id, meta_id, tipo, valor, observacao, criado_em
            FROM meta_movimentacoes
            WHERE usuario_id = %s
            ORDER BY criado_em DESC
        """, (usuario_id,))
        export_data["dados"]["meta_movimentacoes"] = format_rows(cur.fetchall())

        cur.execute("""
            SELECT id, descricao, valor, dia_vencimento, ativo, created_at
            FROM gastos_fixos
            WHERE usuario_id = %s
            ORDER BY dia_vencimento
        """, (usuario_id,))
        export_data["dados"]["gastos_fixos"] = format_rows(cur.fetchall())

        try:
            # Só a família de que a pessoa é dona.
            cur.execute("SELECT id FROM familias WHERE dono_usuario_id = %s", (usuario_id,))
            familia = cur.fetchone()
            familia_id = familia["id"] if familia else None

            cur.execute("""
                SELECT id, nome, parentesco, created_at
                FROM familia_membros
                WHERE familia_id = %s
                ORDER BY nome
            """, (familia_id,))
            export_data["dados"]["familia_membros"] = format_rows(cur.fetchall())

            cur.execute("""
                SELECT id, membro_id, tipo, descricao, valor, categoria, data, recorrente, created_at
                FROM familia_lancamentos
                WHERE familia_id = %s
                ORDER BY data DESC
            """, (familia_id,))
            export_data["dados"]["familia_lancamentos"] = format_rows(cur.fetchall())
        except psycopg2.Error:
            # Tabelas da área de Família ainda não criadas neste banco.
            conn.rollback()

        json_data = json.dumps(export_data, indent=2, ensure_ascii=False)
        filename = f"granasimples_dados_usuario_{usuario_id}.json"

        return Response(
            json_data,
            mimetype="application/json",
            headers={"Content-disposition": f"attachment; filename={filename}"}
        )

    except Exception as e:
        logger.exception(f"Erro ao exportar dados do usuário {usuario_id}: {e}")
        return "Não foi possível exportar seus dados. Tente novamente mais tarde.", 500
    finally:
        if conn:
            conn.close()


@auth_bp.route("/registrar-consentimento", methods=["POST"])
@login_required
def registrar_consentimento():
    usuario_id = session["usuario_id"]
    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()
        cur.execute("""
            UPDATE usuarios
            SET consentimento_termos_em = NOW()
            WHERE id = %s
        """, (usuario_id,))
        conn.commit()
    except Exception as e:
        logger.exception(f"Erro ao registrar consentimento do usuário {usuario_id}: {e}")
        return "Não foi possível salvar o consentimento. Tente novamente.", 500
    finally:
        if conn:
            conn.close()

    if session.get("tipo_conta") == "familia":
        return redirect(url_for("familia.pagina"))
    return redirect(url_for("dashboard.app_dashboard"))


# ---------------------------------------------------------------------------
# Minha conta: mudar nome, trocar senha e excluir a conta (Configurações).
# ---------------------------------------------------------------------------

def _voltar_configuracoes():
    return redirect(url_for("dashboard.app_dashboard") + "#configuracoes")


@auth_bp.route("/conta/nome", methods=["POST"])
@login_required
def alterar_nome():
    nome = request.form.get("nome", "").strip()
    if not nome_valido(nome) or len(nome) > 80:
        flash("Digite um nome com 2 a 80 letras.", "erro")
        return _voltar_configuracoes()

    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()
        cur.execute("UPDATE usuarios SET nome = %s WHERE id = %s", (nome, session["usuario_id"]))
        conn.commit()
        session["usuario_nome"] = nome
        flash("Nome atualizado.", "sucesso")
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao mudar o nome: {e}")
        flash("Não foi possível salvar o nome. Tente de novo.", "erro")
    finally:
        if conn:
            conn.close()
    return _voltar_configuracoes()


@auth_bp.route("/conta/senha", methods=["POST"])
@login_required
def trocar_senha():
    senha_atual = request.form.get("senha_atual", "")
    nova = request.form.get("nova_senha", "")
    confirmar = request.form.get("confirmar_senha", "")

    if not senha_valida(nova):
        flash("A senha nova precisa ter pelo menos 8 caracteres.", "erro")
        return _voltar_configuracoes()
    if nova != confirmar:
        flash("As duas senhas novas não são iguais.", "erro")
        return _voltar_configuracoes()

    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()
        cur.execute("SELECT senha FROM usuarios WHERE id = %s", (session["usuario_id"],))
        usuario = cur.fetchone()
        if not usuario or not check_password_hash(usuario["senha"], senha_atual):
            flash("A senha atual não confere.", "erro")
            return _voltar_configuracoes()

        cur.execute("UPDATE usuarios SET senha = %s WHERE id = %s",
                    (generate_password_hash(nova), session["usuario_id"]))
        # Links de "esqueci a senha" que ainda estavam abertos deixam de valer.
        cur.execute("""
            UPDATE senha_redefinicoes SET usado_em = NOW()
            WHERE usuario_id = %s AND usado_em IS NULL
        """, (session["usuario_id"],))
        conn.commit()
        flash("Senha trocada.", "sucesso")
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao trocar a senha: {e}")
        flash("Não foi possível trocar a senha. Tente de novo.", "erro")
    finally:
        if conn:
            conn.close()
    return _voltar_configuracoes()


@auth_bp.route("/conta/excluir", methods=["POST"])
@login_required
def excluir_conta():
    senha = request.form.get("senha", "")
    usuario_id = session["usuario_id"]

    conn = None
    try:
        conn = conectar()
        cur = conn.cursor()
        cur.execute("SELECT email, senha FROM usuarios WHERE id = %s", (usuario_id,))
        usuario = cur.fetchone()
        if not usuario or not check_password_hash(usuario["senha"], senha):
            flash("A senha não confere. Nada foi apagado.", "erro")
            return _voltar_configuracoes()

        # Apagar a dona da área de Família apagaria também a conta da família
        # (o banco remove em cascata). Por isso, aqui a exclusão para.
        try:
            cur.execute("SELECT id FROM familias WHERE dono_usuario_id = %s", (usuario_id,))
            if cur.fetchone():
                flash("Esta conta é dona da área de Família. Para não apagar a conta da família junto, "
                      "a exclusão não pode ser feita por aqui. Nada foi apagado.", "erro")
                return _voltar_configuracoes()
        except psycopg2.Error:
            conn.rollback()

        # Ordem pensada nas ligações entre as tabelas.
        for tabela in ("pluggy_importacoes", "meta_movimentacoes", "transacoes",
                       "gastos_fixos", "metas", "categorias"):
            cur.execute("SAVEPOINT antes_tabela")
            try:
                cur.execute(f"DELETE FROM {tabela} WHERE usuario_id = %s", (usuario_id,))
            except psycopg2.errors.UndefinedTable:
                cur.execute("ROLLBACK TO SAVEPOINT antes_tabela")
        cur.execute("DELETE FROM login_tentativas WHERE email = %s", (usuario["email"],))
        cur.execute("DELETE FROM usuarios WHERE id = %s", (usuario_id,))
        conn.commit()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.exception(f"Erro ao excluir a conta {usuario_id}: {e}")
        flash("Não foi possível excluir a conta. Nada foi apagado. Tente de novo.", "erro")
        return _voltar_configuracoes()
    finally:
        if conn:
            conn.close()

    session.clear()
    flash("Sua conta e seus dados foram apagados.", "sucesso")
    return redirect(url_for("auth.login"))
