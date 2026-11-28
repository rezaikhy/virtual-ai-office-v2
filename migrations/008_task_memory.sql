-- Memori ringkas per tugas + status tunda saat batas sesi Claude habis.
-- Tabel baru saja (aditif); data lama tidak diubah.
CREATE TABLE IF NOT EXISTS task_memory (
    task_id INTEGER PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    notes TEXT NOT NULL DEFAULT '',
    paused_at TEXT,
    resume_after TEXT,
    pause_reason TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_task_memory_resume ON task_memory(resume_after);
