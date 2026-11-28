-- 004: Roster agen dari Owner, departemen Investment Intelligence & QA / Review, dan chat agen.
-- Agen lama dengan peran yang sama diganti nama (riwayat tugas tetap menempel);
-- agen yang tidak ada di roster baru dinonaktifkan, tidak dihapus.

INSERT OR IGNORE INTO departments (slug, name, kind, color, description) VALUES
 ('investment', 'Investment Intelligence', 'department', 'teal',
  'Riset pasar, analisis aset dan risiko, serta rekomendasi investasi. Tidak mengeksekusi transaksi.'),
 ('qa', 'QA / Review', 'department', 'slate',
  'Pemeriksaan kualitas, akurasi, dan kelayakan hasil kerja sebelum diserahkan kepada Owner.');

UPDATE agents SET title = 'AI Manager / Chief of Staff',
  description = 'Mengatur seluruh operasional, menerima instruksi Owner, membagi tugas, mengoordinasikan departemen, memantau progres, dan melaporkan hasil kepada Owner.',
  updated_at = CURRENT_TIMESTAMP
  WHERE name = 'Zahra';
UPDATE agents SET name = 'Raka', title = 'Data Analyst',
  description = 'Mengolah data, menganalisis performa, dan menyusun laporan serta insight.',
  updated_at = CURRENT_TIMESTAMP
  WHERE name = 'Data Analyst';
UPDATE agents SET name = 'Maya', title = 'Content Producer',
  description = 'Membuat artikel, caption, copywriting, dan materi konten.',
  updated_at = CURRENT_TIMESTAMP
  WHERE name = 'Content Creator';
UPDATE agents SET name = 'Reno', title = 'Full-Stack Developer',
  description = 'Mengembangkan fitur frontend dan backend.',
  updated_at = CURRENT_TIMESTAMP
  WHERE name = 'Software Engineer';
UPDATE agents SET title = 'QA / Reviewer',
  description = 'Memeriksa kualitas, akurasi, dan kelayakan hasil pekerjaan sebelum diserahkan kepada Owner.',
  department_id = (SELECT id FROM departments WHERE slug = 'qa'),
  updated_at = CURRENT_TIMESTAMP
  WHERE name = 'Anton';
UPDATE agents SET is_active = 0,
  description = description || ' (Tidak ada di roster terbaru; dinonaktifkan, riwayat dipertahankan.)',
  updated_at = CURRENT_TIMESTAMP
  WHERE name IN ('Virtual Assistant', 'Document Specialist') AND is_active = 1;

-- Agen baru (dilewati bila nama sudah ada).
WITH roster(name, title, description, slug) AS (VALUES
 ('Deny', 'Data Department Lead', 'Memimpin analisis dan pengolahan data serta mengoordinasikan pekerjaan tim Data.', 'data'),
 ('Dina', 'Data Support', 'Membersihkan, memvalidasi, dan menyiapkan data untuk kebutuhan analisis.', 'data'),
 ('Zul', 'Content Department Lead', 'Mengatur strategi, pembagian tugas, dan kualitas produksi konten.', 'content'),
 ('Naya', 'Content Strategist', 'Menyusun strategi, ide, dan kalender konten.', 'content'),
 ('Sonya', 'Creative Specialist', 'Mengembangkan konsep visual dan materi kreatif.', 'content'),
 ('Fatma', 'Research Lead', 'Memimpin riset dan mengoordinasikan hasil penelitian.', 'research'),
 ('Tom', 'Investment Intelligence', 'Melakukan riset pasar, analisis aset, risiko, dan menyusun rekomendasi investasi. Tidak berwenang mengeksekusi transaksi.', 'investment'),
 ('Reza', 'Finance & Budget Controller', 'Mengawasi keuangan, anggaran, pengeluaran, dan laporan finansial.', 'finance'),
 ('Rina', 'Finance Operations & Bookkeeping', 'Mencatat transaksi, mengelola pembukuan, dan menyusun laporan keuangan.', 'finance'),
 ('Fara', 'Finance Analytics & Budget Control', 'Menganalisis anggaran, biaya operasional, biaya AI, dan realisasi keuangan.', 'finance'),
 ('Arya', 'Software Department Lead', 'Memimpin pengembangan aplikasi dan mengoordinasikan tim Software.', 'software'),
 ('Luna', 'Frontend Developer', 'Mengembangkan UI, UX, dan komponen antarmuka.', 'software'),
 ('Vino', 'Backend Developer', 'Mengembangkan backend, API, dan integrasi database.', 'software'),
 ('Dara', 'UI/UX Designer', 'Merancang pengalaman dan antarmuka aplikasi.', 'software'),
 ('Sena', 'Database Engineer', 'Mengelola struktur, relasi, dan performa database.', 'software'),
 ('Rio', 'Automation Engineer', 'Membuat workflow dan otomatisasi.', 'software'),
 ('Niko', 'Integration Specialist', 'Mengembangkan integrasi API dan layanan eksternal.', 'software'),
 ('Denis', 'Software Maintenance & Bug Fix', 'Menangani pemeliharaan, debugging, dan perbaikan bug.', 'software'),
 ('Kira', 'Software Tester', 'Menguji fitur, menemukan error, dan memvalidasi hasil pengembangan.', 'software')
)
INSERT INTO agents (name, title, description, department_id)
SELECT r.name, r.title, r.description, d.id
FROM roster r JOIN departments d ON d.slug = r.slug
WHERE NOT EXISTS (SELECT 1 FROM agents a WHERE a.name = r.name);

-- Percakapan Owner dengan agen (balasan dibuat lewat Claude Code CLI akun langganan).
CREATE TABLE agent_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id INTEGER NOT NULL REFERENCES agents(id),
    user_id INTEGER REFERENCES users(id),
    role TEXT NOT NULL CHECK (role IN ('user', 'agent')),
    content TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'done' CHECK (status IN ('pending', 'done', 'failed')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_agent_messages_agent ON agent_messages(agent_id, id);
