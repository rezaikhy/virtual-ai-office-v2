-- 001: Kantor virtual — departemen, agen, tugas, notifikasi, pengaturan pengguna.
-- Hanya aditif: tidak ada tabel/kolom lama yang dihapus atau diubah tipenya.

CREATE TABLE departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'department'
        CHECK (kind IN ('department', 'facility')),
    description TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT 'blue',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE agents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    department_id INTEGER NOT NULL REFERENCES departments(id),
    user_id INTEGER UNIQUE REFERENCES users(id),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    department_id INTEGER NOT NULL REFERENCES departments(id),
    agent_id INTEGER REFERENCES agents(id),
    priority TEXT NOT NULL DEFAULT 'medium'
        CHECK (priority IN ('low', 'medium', 'high', 'urgent')),
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'in_progress', 'waiting_approval', 'done', 'failed')),
    progress INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
    deadline TEXT,
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    started_at TEXT,
    finished_at TEXT
);
CREATE INDEX idx_tasks_status ON tasks(status);
CREATE INDEX idx_tasks_department ON tasks(department_id);
CREATE INDEX idx_tasks_agent ON tasks(agent_id);

CREATE TABLE notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL CHECK (kind IN ('task', 'approval', 'activity')),
    title TEXT NOT NULL,
    link TEXT NOT NULL DEFAULT '',
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_notifications_user ON notifications(user_id, is_read);

CREATE TABLE user_settings (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    theme TEXT NOT NULL DEFAULT 'light' CHECK (theme IN ('light', 'dark')),
    refresh_seconds INTEGER NOT NULL DEFAULT 60 CHECK (refresh_seconds IN (0, 30, 60, 300))
);

-- Persetujuan: kaitkan ke tugas, catat pengaju dan catatan keputusan (kolom baru, nullable).
ALTER TABLE approvals ADD COLUMN task_id INTEGER REFERENCES tasks(id);
ALTER TABLE approvals ADD COLUMN requested_by INTEGER REFERENCES users(id);
ALTER TABLE approvals ADD COLUMN decision_note TEXT;

CREATE INDEX idx_audit_entity ON audit_log(entity_type, entity_id);

-- Ruangan kantor (struktur tetap aplikasi).
INSERT INTO departments (slug, name, kind, color, description) VALUES
 ('data', 'Data', 'department', 'blue', 'Analisis data, pengolahan dataset, dan pelaporan angka.'),
 ('content', 'Content', 'department', 'violet', 'Penulisan konten, media sosial, dan komunikasi.'),
 ('research', 'Research', 'department', 'orange', 'Riset pasar, kompetitor, dan pengumpulan informasi.'),
 ('finance', 'Finance', 'department', 'green', 'Anggaran, laporan keuangan, dan pengeluaran.'),
 ('software', 'Software', 'department', 'rose', 'Pengembangan dan pengujian aplikasi.'),
 ('freelance', 'Freelance / Career', 'department', 'cyan', 'Proyek lepas, lowongan, dan pengembangan karier.'),
 ('meeting', 'Ruang Meeting', 'facility', 'indigo', 'Tempat membahas permintaan yang menunggu keputusan Owner.'),
 ('opportunity', 'Opportunity', 'department', 'purple', 'Peluang bisnis, kemitraan, dan tender.'),
 ('manager', 'Manager', 'department', 'pink', 'Koordinasi tim dan administrasi kantor.'),
 ('lounge', 'Lounge', 'facility', 'amber', 'Agen yang sedang tidak memiliki tugas berjalan.');

-- Daftar agen yang sebelumnya tertulis langsung di halaman lama, dipindahkan ke database.
INSERT INTO agents (name, title, description, department_id) VALUES
 ('Zahra', 'AI Manager', 'Koordinator tugas dan sekretaris eksekutif.', (SELECT id FROM departments WHERE slug='manager')),
 ('Anton', 'QA Reviewer', 'Pengujian dan peninjauan kualitas.', (SELECT id FROM departments WHERE slug='software')),
 ('Software Engineer', 'Software Engineer', 'Pengembangan aplikasi.', (SELECT id FROM departments WHERE slug='software')),
 ('Data Analyst', 'Data Analyst', 'Analisis data dan laporan.', (SELECT id FROM departments WHERE slug='data')),
 ('Research Analyst', 'Research Analyst', 'Riset dan pengumpulan informasi.', (SELECT id FROM departments WHERE slug='research')),
 ('Virtual Assistant', 'Virtual Assistant', 'Administrasi dan pengelolaan tugas.', (SELECT id FROM departments WHERE slug='manager')),
 ('Content Creator', 'Content Creator', 'Konten dan komunikasi.', (SELECT id FROM departments WHERE slug='content')),
 ('Document Specialist', 'Document Specialist', 'Dokumen dan format laporan.', (SELECT id FROM departments WHERE slug='content'));
