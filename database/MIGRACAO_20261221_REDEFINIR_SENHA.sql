-- Redefinição de senha por link de uso único e correção do limite de tentativas.
-- Pode rodar mais de uma vez.

CREATE TABLE IF NOT EXISTS senha_redefinicoes (
    id SERIAL PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    expira_em TIMESTAMPTZ NOT NULL,
    usado_em TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_senha_redefinicoes_usuario ON senha_redefinicoes(usuario_id);

-- O registro de tentativas usa ON CONFLICT (email), que precisa de email único.
DELETE FROM login_tentativas a
USING login_tentativas b
WHERE a.email = b.email AND a.id < b.id;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'uq_login_tentativas_email'
    ) THEN
        ALTER TABLE login_tentativas ADD CONSTRAINT uq_login_tentativas_email UNIQUE (email);
    END IF;
END $$;
