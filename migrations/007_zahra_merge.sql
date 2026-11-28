-- Virtual Assistant digabung ke Zahra: Zahra satu-satunya pengawas & Penjaga Biaya.
-- Riwayat VA dipertahankan; tugas & tugas rutin aktif milik VA dialihkan ke Zahra.
UPDATE tasks SET agent_id = (SELECT id FROM agents WHERE name = 'Zahra'), updated_at = CURRENT_TIMESTAMP
  WHERE agent_id = (SELECT id FROM agents WHERE name = 'Virtual Assistant')
    AND status IN ('queued', 'in_progress', 'waiting_approval')
    AND EXISTS (SELECT 1 FROM agents WHERE name = 'Zahra');
UPDATE routines SET agent_id = (SELECT id FROM agents WHERE name = 'Zahra'), updated_at = CURRENT_TIMESTAMP
  WHERE agent_id = (SELECT id FROM agents WHERE name = 'Virtual Assistant')
    AND EXISTS (SELECT 1 FROM agents WHERE name = 'Zahra');
UPDATE agents SET is_active = 0, title = 'Virtual Assistant',
  description = 'Digabung ke Zahra (AI Manager); riwayat dipertahankan.',
  updated_at = CURRENT_TIMESTAMP
  WHERE name = 'Virtual Assistant';
UPDATE agents SET
  description = 'Mengatur seluruh operasional, menerima instruksi Owner, membagi tugas, mengoordinasikan departemen, '
    || 'mengawal proses dan hasil semua agen, meneruskan progres kepada Owner, mengurus administrasi tugas '
    || '(peran Virtual Assistant), dan menjadi Penjaga Biaya paling ketat: tidak ada API berbayar atau tagihan '
    || 'apa pun selain akun Claude Pro Owner tanpa persetujuan Owner.',
  updated_at = CURRENT_TIMESTAMP
  WHERE name = 'Zahra';
