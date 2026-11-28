-- 005: Tugas rutin terjadwal (jam + hari), mode otomatis/manual. Aditif.
CREATE TABLE routines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    department_id INTEGER NOT NULL REFERENCES departments(id),
    agent_id INTEGER REFERENCES agents(id),
    priority TEXT NOT NULL DEFAULT 'medium'
        CHECK (priority IN ('low', 'medium', 'high', 'urgent')),
    difficulty TEXT NOT NULL DEFAULT 'medium' CHECK (difficulty IN ('low', 'medium', 'high')),
    start_time TEXT NOT NULL,                 -- 'HH:MM' waktu lokal
    days TEXT NOT NULL,                       -- daftar hari, 0=Senin ... 6=Minggu, mis. '0,2,4'
    mode TEXT NOT NULL DEFAULT 'manual' CHECK (mode IN ('auto', 'manual')),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    last_run_on TEXT,                         -- tanggal lokal terakhir dijalankan (cegah dobel)
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE tasks ADD COLUMN routine_id INTEGER REFERENCES routines(id);
CREATE INDEX idx_tasks_routine ON tasks(routine_id);
