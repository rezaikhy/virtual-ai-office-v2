-- 002: Tingkat kesulitan tugas -> level model Claude yang ditetapkan (Haiku/Sonnet/Opus).
-- Aditif: kolom baru dengan nilai bawaan, data lama tetap valid.
ALTER TABLE tasks ADD COLUMN difficulty TEXT NOT NULL DEFAULT 'medium'
    CHECK (difficulty IN ('low', 'medium', 'high'));
