-- Единое дерево storage: физический путь каждого файла хранится в таблицах.
ALTER TABLE files ADD COLUMN path TEXT;
ALTER TABLE removed_storage_files ADD COLUMN path TEXT;
DROP TRIGGER IF EXISTS release_storage_file;
CREATE TRIGGER release_storage_file AFTER DELETE ON files
BEGIN
    INSERT OR IGNORE INTO removed_storage_files(id,sha256,path) VALUES(OLD.id,OLD.sha256,OLD.path);
END;