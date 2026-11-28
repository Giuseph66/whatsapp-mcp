ALTER TABLE transcriptions ADD COLUMN origin TEXT NOT NULL DEFAULT 'manual' CHECK(origin IN ('manual','automatic'));
