-- Delegasi Zahra + alur bertahap (Riset -> Produksi -> Posting -> Analisa) + izin riset web.
-- Kolom baru saja (aditif); tugas lama tidak berubah perilakunya (semua NULL/0).
ALTER TABLE tasks ADD COLUMN stage TEXT
    CHECK (stage IS NULL OR stage IN ('riset', 'produksi', 'posting', 'analisa'));
ALTER TABLE tasks ADD COLUMN web_research INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tasks ADD COLUMN coordinator_id INTEGER REFERENCES agents(id);
ALTER TABLE tasks ADD COLUMN checked_at TEXT;
