"""Envio de email por SMTP (Gmail, Brevo ou outro), configurado por variáveis de ambiente."""
import os
import smtplib
import ssl
from email.message import EmailMessage


class EmailNaoConfigurado(Exception):
    pass


def email_configurado():
    return all(os.getenv(v, "").strip() for v in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"))


def enviar_email(destinatario, assunto, texto):
    if not email_configurado():
        raise EmailNaoConfigurado("SMTP_HOST, SMTP_USER e SMTP_PASSWORD não estão configurados.")

    host = os.getenv("SMTP_HOST").strip()
    porta = int(os.getenv("SMTP_PORT", "587").strip() or 587)
    usuario = os.getenv("SMTP_USER").strip()
    senha = os.getenv("SMTP_PASSWORD")
    remetente = os.getenv("SMTP_FROM", "").strip() or usuario

    msg = EmailMessage()
    msg["Subject"] = assunto
    msg["From"] = f"GranaSimples <{remetente}>"
    msg["To"] = destinatario
    msg.set_content(texto)

    contexto = ssl.create_default_context()
    if porta == 465:
        with smtplib.SMTP_SSL(host, porta, context=contexto, timeout=10) as smtp:
            smtp.login(usuario, senha)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(host, porta, timeout=10) as smtp:
            smtp.starttls(context=contexto)
            smtp.login(usuario, senha)
            smtp.send_message(msg)
