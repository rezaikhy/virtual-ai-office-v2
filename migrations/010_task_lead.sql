-- Team Lead divisi mengawasi tugas yang diteruskan Zahra; pekerjaan tiap tahap dikerjakan anggota sesuai jabatan.
ALTER TABLE tasks ADD COLUMN lead_id INTEGER REFERENCES agents(id);
-- Tugas lama dari Zahra yang dipegang langsung oleh Lead: Lead jadi pengawasnya.
UPDATE tasks SET lead_id = agent_id
WHERE coordinator_id IS NOT NULL AND agent_id IN (SELECT id FROM agents WHERE title LIKE '%Lead%');
