-- Caixinhas que só acompanham um valor (ex.: dinheiro de outra pessoa) e não
-- devem ser descontadas do "Saldo disponível".
ALTER TABLE public.metas ADD COLUMN IF NOT EXISTS fora_do_saldo BOOLEAN NOT NULL DEFAULT FALSE;
