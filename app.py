import os
from datetime import timedelta
from pathlib import Path
from flask import Flask, flash, redirect, render_template, request, send_from_directory, session, url_for
from dotenv import load_dotenv
from flask_wtf.csrf import CSRFProtect, CSRFError
from psycopg2 import OperationalError

from db import DatabaseConfigError
from utils import formatar_brl, formatar_mes_extenso, formatar_percentual, formatar_valor_input

from routes import (
    auth_bp,
    dashboard_bp,
    transacoes_bp,
    metas_bp,
    categorias_bp,
    gastos_fixos_bp,
    legal_bp,
    familia_bp,
)

base_dir = Path(__file__).resolve().parent
load_dotenv(dotenv_path=base_dir / ".env")

app = Flask(__name__)
secret_key = os.getenv("SECRET_KEY", "").strip()
debug_mode = os.getenv("FLASK_DEBUG", "False").lower() == "true"
is_production = os.getenv("FLASK_ENV", "").lower() == "production"

if is_production:
    debug_mode = False

if not secret_key:
    if is_production:
        raise RuntimeError("SECRET_KEY deve ser configurada em produção.")
    secret_key = "dev-only-granasimples-secret-key"

if is_production and secret_key == "granasimples_secret_key":
    raise RuntimeError("SECRET_KEY padrão não pode ser usada em produção.")

app.secret_key = secret_key
app.config["DEBUG"] = debug_mode

csrf = CSRFProtect(app)

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=2)
app.config["SESSION_COOKIE_SECURE"] = is_production
app.config["PROPAGATE_EXCEPTIONS"] = False

app.jinja_env.filters["brl"] = formatar_brl
app.jinja_env.filters["pct"] = formatar_percentual
app.jinja_env.filters["mes_extenso"] = formatar_mes_extenso
app.jinja_env.filters["valor_input"] = formatar_valor_input


@app.context_processor
def injetar_icones():
    """Caminho do arquivo com os ícones finos (Lucide), usado como <use href>."""
    return {"icones_url": url_for("static", filename="icons/icones.svg")}

app.register_blueprint(auth_bp)
app.register_blueprint(dashboard_bp)
app.register_blueprint(transacoes_bp)
app.register_blueprint(metas_bp)
app.register_blueprint(categorias_bp)
app.register_blueprint(gastos_fixos_bp)
app.register_blueprint(legal_bp)
app.register_blueprint(familia_bp)


# Contas da família só acessam a área de Família.
ENDPOINTS_CONTA_FAMILIA = {
    "static",
    "home",
    "manifest",
    "service_worker",
    "offline",
    "auth.logout",
    "auth.registrar_consentimento",
    "legal.privacidade",
    "legal.termos",
}


@app.before_request
def restringir_conta_familia():
    if session.get("tipo_conta") != "familia":
        return None
    endpoint = request.endpoint or ""
    if endpoint.startswith("familia.") or endpoint in ENDPOINTS_CONTA_FAMILIA:
        if endpoint in {"familia.add_conta", "familia.excluir_conta",
                        "familia.add_nome_bloqueado", "familia.excluir_nome_bloqueado"}:
            return redirect(url_for("familia.pagina"))
        return None
    return redirect(url_for("familia.pagina"))


@app.route("/")
def home():
    return render_template("landing.html")


# App instalável (PWA): manifest e service worker na raiz do site.
@app.route("/manifest.webmanifest")
def manifest():
    response = send_from_directory(app.static_folder, "manifest.webmanifest",
                                   mimetype="application/manifest+json")
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


@app.route("/sw.js")
def service_worker():
    response = send_from_directory(app.static_folder, "sw.js",
                                   mimetype="application/javascript")
    response.headers["Cache-Control"] = "no-cache"
    response.headers["Service-Worker-Allowed"] = "/"
    return response


@app.route("/offline")
def offline():
    return render_template("offline.html")


@app.after_request
def aplicar_headers_cache(response):
    if request.endpoint == "dashboard.app_dashboard":
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


@app.errorhandler(400)
def erro_400(e):
    return render_template("erro.html", codigo=400, titulo="Requisição inválida", mensagem="A solicitação não pôde ser processada."), 400


@app.errorhandler(403)
def erro_403(e):
    return render_template("erro.html", codigo=403, titulo="Acesso negado", mensagem="Você não tem permissão para acessar este recurso."), 403


@app.errorhandler(404)
def erro_404(e):
    return render_template("erro.html", codigo=404, titulo="Página não encontrada", mensagem="A página que você tentou acessar não existe."), 404


@app.errorhandler(500)
def erro_500(e):
    return render_template("erro.html", codigo=500, titulo="Erro interno", mensagem="Ocorreu um erro interno. Tente novamente em instantes."), 500

@app.errorhandler(OperationalError)
@app.errorhandler(DatabaseConfigError)
def erro_banco(e):
    app.logger.error("Falha de conexão com o banco: %s", e)
    return render_template(
        "erro.html",
        codigo=503,
        titulo="Banco indisponível",
        mensagem="Não foi possível conectar ao banco de dados agora. Tente novamente em alguns minutos."
    ), 503


@app.errorhandler(CSRFError)
def handle_csrf_error(e):
    if session.get("usuario_id"):
        flash("Sua sessão do formulário expirou. Recarregamos o painel; tente a ação novamente.", "erro")
        return redirect(url_for("dashboard.app_dashboard"))

    if request.endpoint in {"auth.login", "auth.register"}:
        return render_template(
            request.endpoint.split(".")[-1] + ".html",
            erro="Sua sessão expirou. Recarregue a página e tente novamente."
        ), 400

    return render_template(
        "erro.html",
        codigo=400,
        titulo="Sessão expirada",
        mensagem="Sua sessão expirou ou o formulário perdeu a validade. Recarregue a página e tente novamente."
    ), 400

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=debug_mode)
