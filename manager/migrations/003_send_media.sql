ALTER TABLE send_requests ADD COLUMN media_path TEXT;
ALTER TABLE send_requests ADD COLUMN media_name TEXT;
ALTER TABLE send_requests ADD COLUMN media_sha256 TEXT;
ALTER TABLE send_requests ADD COLUMN media_kind TEXT;
