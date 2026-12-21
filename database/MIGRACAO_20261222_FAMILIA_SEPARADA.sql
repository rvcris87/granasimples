-- ============================================================================
-- MIGRAÇÃO: Família separada, com login próprio
-- Data: 2026-12-22
-- Banco: PostgreSQL (Neon/Supabase)
--
-- 1. familias: o espaço da família, com uma dona (a conta pessoal que criou).
-- 2. usuarios.tipo_conta / usuarios.familia_id: contas "familia" só enxergam
--    a área de Família e nunca as finanças pessoais da dona.
-- 3. familia_membros / familia_lancamentos passam a pertencer à família
--    (familia_id). usuario_id continua guardando quem registrou.
-- 4. familia_nomes_bloqueados: nomes que nunca podem entrar na família.
--
-- Rode depois de MIGRACAO_20261221_FAMILIA.sql. Idempotente e sem apagar dados.
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS familias (
    id SERIAL PRIMARY KEY,
    dono_usuario_id INTEGER NOT NULL UNIQUE REFERENCES usuarios(id) ON DELETE CASCADE,
    nome VARCHAR(80) NOT NULL DEFAULT 'Minha família',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE usuarios
ADD COLUMN IF NOT EXISTS tipo_conta VARCHAR(10) NOT NULL DEFAULT 'pessoal';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'usuarios_tipo_conta_check'
    ) THEN
        ALTER TABLE usuarios
        ADD CONSTRAINT usuarios_tipo_conta_check CHECK (tipo_conta IN ('pessoal', 'familia'));
    END IF;
END $$;

ALTER TABLE usuarios
ADD COLUMN IF NOT EXISTS familia_id INTEGER REFERENCES familias(id) ON DELETE CASCADE;

-- Conta da família sempre aponta para uma família.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'usuarios_conta_familia_check'
    ) THEN
        ALTER TABLE usuarios
        ADD CONSTRAINT usuarios_conta_familia_check
        CHECK (tipo_conta = 'pessoal' OR familia_id IS NOT NULL);
    END IF;
END $$;

-- Cria a família de quem já tem dados de família.
INSERT INTO familias (dono_usuario_id)
SELECT DISTINCT usuario_id FROM familia_membros
UNION
SELECT DISTINCT usuario_id FROM familia_lancamentos
ON CONFLICT (dono_usuario_id) DO NOTHING;

ALTER TABLE familia_membros
ADD COLUMN IF NOT EXISTS familia_id INTEGER REFERENCES familias(id) ON DELETE CASCADE;

ALTER TABLE familia_lancamentos
ADD COLUMN IF NOT EXISTS familia_id INTEGER REFERENCES familias(id) ON DELETE CASCADE;

UPDATE familia_membros m
SET familia_id = f.id
FROM familias f
WHERE m.familia_id IS NULL AND f.dono_usuario_id = m.usuario_id;

UPDATE familia_lancamentos l
SET familia_id = f.id
FROM familias f
WHERE l.familia_id IS NULL AND f.dono_usuario_id = l.usuario_id;

ALTER TABLE familia_membros ALTER COLUMN familia_id SET NOT NULL;
ALTER TABLE familia_lancamentos ALTER COLUMN familia_id SET NOT NULL;

-- Quem registrou pode ser uma conta da família que depois foi removida.
ALTER TABLE familia_membros ALTER COLUMN usuario_id DROP NOT NULL;
ALTER TABLE familia_lancamentos ALTER COLUMN usuario_id DROP NOT NULL;
ALTER TABLE familia_membros DROP CONSTRAINT IF EXISTS familia_membros_usuario_id_fkey;
ALTER TABLE familia_membros
ADD CONSTRAINT familia_membros_usuario_id_fkey
FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE SET NULL;
ALTER TABLE familia_lancamentos DROP CONSTRAINT IF EXISTS familia_lancamentos_usuario_id_fkey;
ALTER TABLE familia_lancamentos
ADD CONSTRAINT familia_lancamentos_usuario_id_fkey
FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE SET NULL;

DROP INDEX IF EXISTS uq_familia_membros_usuario_nome;
CREATE UNIQUE INDEX IF NOT EXISTS uq_familia_membros_familia_nome
ON familia_membros (familia_id, LOWER(TRIM(nome)));

DROP INDEX IF EXISTS idx_familia_lancamentos_usuario_data;
CREATE INDEX IF NOT EXISTS idx_familia_lancamentos_familia_data
ON familia_lancamentos (familia_id, data);

CREATE TABLE IF NOT EXISTS familia_nomes_bloqueados (
    id SERIAL PRIMARY KEY,
    familia_id INTEGER NOT NULL REFERENCES familias(id) ON DELETE CASCADE,
    nome VARCHAR(120) NOT NULL,
    nome_normalizado VARCHAR(120) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (familia_id, nome_normalizado)
);

COMMIT;
