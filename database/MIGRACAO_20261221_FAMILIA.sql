-- ============================================================================
-- MIGRAÇÃO: Área de Família
-- Data: 2026-12-21
-- Banco: PostgreSQL (Neon/Supabase)
--
-- Cria a parte de Família, separada das finanças pessoais:
-- 1. familia_membros: pessoas da casa (nome e parentesco).
-- 2. familia_lancamentos: renda e despesas da família, opcionalmente
--    ligadas a um membro (quem recebeu ou quem pagou).
--
-- Execute no SQL Editor antes de publicar o backend atualizado.
-- O script é idempotente e não altera tabelas existentes.
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS familia_membros (
    id SERIAL PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    nome VARCHAR(80) NOT NULL,
    parentesco VARCHAR(40),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_familia_membros_usuario_nome
ON familia_membros (usuario_id, LOWER(TRIM(nome)));

CREATE TABLE IF NOT EXISTS familia_lancamentos (
    id SERIAL PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    membro_id INTEGER REFERENCES familia_membros(id) ON DELETE SET NULL,
    tipo VARCHAR(10) NOT NULL CHECK (tipo IN ('renda', 'despesa')),
    descricao VARCHAR(120) NOT NULL,
    valor NUMERIC(12, 2) NOT NULL CHECK (valor > 0),
    categoria VARCHAR(40) NOT NULL,
    data DATE NOT NULL,
    recorrente BOOLEAN NOT NULL DEFAULT FALSE,
    -- Lançamento de origem quando foi copiado por "repetir recorrentes".
    origem_id INTEGER REFERENCES familia_lancamentos(id) ON DELETE SET NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_familia_lancamentos_usuario_data
ON familia_lancamentos (usuario_id, data);

CREATE INDEX IF NOT EXISTS idx_familia_lancamentos_membro
ON familia_lancamentos (membro_id);

COMMIT;
