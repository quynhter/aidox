-- Документы принадлежат комплекту ИТД, а не только разделу.
-- Файлы разделов РД, участников и ресурсов остаются общими для раздела.
-- Для каждого раздела без комплекта создаётся «Основной комплект», чтобы
-- всегда был ровно один активный комплект; прежние акты и схемы переносятся
-- в активный комплект своего раздела.
ALTER TABLE acts ADD COLUMN package_set_id INTEGER REFERENCES package_sets(id) ON DELETE SET NULL;
ALTER TABLE schemes ADD COLUMN package_set_id INTEGER REFERENCES package_sets(id) ON DELETE SET NULL;

INSERT INTO package_sets (project_id, name, responsible, note, is_active, created_at, updated_at)
SELECT p.id, 'Основной комплект', NULL, NULL, 1,
       strftime('%Y-%m-%dT%H:%M:%fZ','now'), strftime('%Y-%m-%dT%H:%M:%fZ','now')
FROM projects p
WHERE NOT EXISTS (SELECT 1 FROM package_sets s WHERE s.project_id=p.id);

UPDATE package_sets SET is_active=1
WHERE id IN (SELECT MIN(id) FROM package_sets GROUP BY project_id)
  AND project_id NOT IN (SELECT project_id FROM package_sets WHERE is_active=1);

UPDATE acts SET package_set_id=(
  SELECT s.id FROM package_sets s WHERE s.project_id=acts.project_id
  ORDER BY s.is_active DESC, s.id LIMIT 1)
WHERE package_set_id IS NULL;

UPDATE schemes SET package_set_id=(
  SELECT s.id FROM package_sets s WHERE s.project_id=schemes.project_id
  ORDER BY s.is_active DESC, s.id LIMIT 1)
WHERE package_set_id IS NULL;

CREATE INDEX acts_package_set ON acts(package_set_id, id);
CREATE INDEX schemes_package_set ON schemes(package_set_id, id);

-- Передачи комплекта: дата, получатель и основание. Несколько на комплект.
CREATE TABLE package_set_deliveries (
 id INTEGER PRIMARY KEY,
 set_id INTEGER NOT NULL REFERENCES package_sets(id) ON DELETE CASCADE,
 transfer_date TEXT NOT NULL,
 recipient TEXT NOT NULL CHECK(length(trim(recipient)) BETWEEN 1 AND 200),
 basis TEXT,
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);

CREATE INDEX package_set_deliveries_set ON package_set_deliveries(set_id, transfer_date, id);
