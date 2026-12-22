-- Nomes que nunca podem entrar nas transações de uma conta.
-- O nome em si fica só no banco, nunca no código. Pode rodar mais de uma vez.

CREATE TABLE IF NOT EXISTS conta_nomes_bloqueados (
    id SERIAL PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    nome TEXT NOT NULL,
    nome_normalizado TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (usuario_id, nome_normalizado)
);
