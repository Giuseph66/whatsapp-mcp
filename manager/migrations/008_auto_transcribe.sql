ALTER TABLE contact_profiles ADD COLUMN auto_transcribe INTEGER NOT NULL DEFAULT 0 CHECK(auto_transcribe IN (0,1));
ALTER TABLE contact_profiles ADD COLUMN auto_after_rowid INTEGER NOT NULL DEFAULT 0;
ALTER TABLE contact_profiles ADD COLUMN auto_since TEXT;
