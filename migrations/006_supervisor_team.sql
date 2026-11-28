-- Virtual Assistant diaktifkan kembali sebagai asisten pengawas bersama Zahra.
-- Pengawasan berbasis aturan lokal (tanpa Claude/kuota); hanya memperbarui data agen yang sudah ada.
UPDATE agents SET is_active = 1,
  title = 'Virtual Assistant — Asisten Pengawas',
  description = 'Bersama Zahra memantau proses dan hasil semua agen, meneruskan progres ke Owner, dan memastikan tidak ada API berbayar atau tagihan tanpa persetujuan Owner.',
  updated_at = CURRENT_TIMESTAMP
  WHERE name = 'Virtual Assistant';
UPDATE agents SET
  description = description || ' Memimpin pengawasan semua agen bersama Virtual Assistant, termasuk Penjaga Biaya.',
  updated_at = CURRENT_TIMESTAMP
  WHERE name = 'Zahra' AND description NOT LIKE '%Penjaga Biaya%';
