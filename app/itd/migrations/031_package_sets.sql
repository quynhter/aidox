-- Именованные комплекты ИД: набор требований раздела и связи с документами.
-- Существующая плоская матрица переносится в набор «Комплект ИД» без потери
-- состояний; прежние цели становятся связями требования (0..N на требование).
CREATE TABLE package_sets (
 id INTEGER PRIMARY KEY,
 project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 name TEXT NOT NULL CHECK(length(trim(name)) > 0),
 responsible TEXT,
 note TEXT,
 is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)),
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);

CREATE INDEX package_sets_project ON package_sets(project_id, is_active);

INSERT INTO package_sets (project_id, name, responsible, note, is_active, created_at, updated_at)
SELECT DISTINCT project_id, 'Комплект ИД', NULL, NULL, 1,
       strftime('%Y-%m-%dT%H:%M:%fZ','now'), strftime('%Y-%m-%dT%H:%M:%fZ','now')
FROM package_requirements;

CREATE TABLE package_requirements_new (
 id INTEGER PRIMARY KEY,
 set_id INTEGER NOT NULL REFERENCES package_sets(id) ON DELETE CASCADE,
 project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 title TEXT NOT NULL,
 work_scope TEXT NOT NULL,
 basis TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('act','attachment','scheme','xlsx')),
 act_type TEXT REFERENCES document_types(code),
 attachment_type TEXT CHECK(attachment_type IS NULL OR attachment_type IN ('order','certificate','passport','rd','scheme','other')),
 state TEXT NOT NULL DEFAULT 'required' CHECK(state IN ('required','not_applicable')),
 reason TEXT,
 is_required INTEGER NOT NULL DEFAULT 1 CHECK(is_required IN (0,1)),
 sort_order INTEGER NOT NULL DEFAULT 0,
 CHECK(state!='not_applicable' OR length(trim(reason))>0)
);

INSERT INTO package_requirements_new
 (id, set_id, project_id, title, work_scope, basis, kind, act_type, attachment_type,
  state, reason, is_required, sort_order)
SELECT r.id, s.id, r.project_id, r.title, r.work_scope, r.basis, r.kind, r.act_type,
       r.attachment_type, r.state, r.reason, 1, r.id
FROM package_requirements r
JOIN package_sets s ON s.project_id=r.project_id AND s.name='Комплект ИД';

CREATE TABLE package_requirement_links (
 id INTEGER PRIMARY KEY,
 requirement_id INTEGER NOT NULL REFERENCES package_requirements_new(id) ON DELETE CASCADE,
 kind TEXT NOT NULL CHECK(kind IN ('act','attachment','scheme','xlsx')),
 act_id INTEGER REFERENCES acts(id) ON DELETE CASCADE,
 attachment_id INTEGER REFERENCES attachments(id) ON DELETE CASCADE,
 scheme_id INTEGER REFERENCES schemes(id) ON DELETE CASCADE,
 release_id INTEGER REFERENCES releases(id) ON DELETE CASCADE,
 CHECK ((kind='act' AND act_id IS NOT NULL AND attachment_id IS NULL AND scheme_id IS NULL AND release_id IS NULL)
     OR (kind='attachment' AND attachment_id IS NOT NULL AND act_id IS NULL AND scheme_id IS NULL AND release_id IS NULL)
     OR (kind='scheme' AND scheme_id IS NOT NULL AND act_id IS NULL AND attachment_id IS NULL AND release_id IS NULL)
     OR (kind='xlsx' AND release_id IS NOT NULL AND act_id IS NULL AND attachment_id IS NULL AND scheme_id IS NULL))
);

INSERT INTO package_requirement_links (requirement_id, kind, act_id)
SELECT id, 'act', act_id FROM package_requirements WHERE act_id IS NOT NULL;
INSERT INTO package_requirement_links (requirement_id, kind, attachment_id)
SELECT id, 'attachment', attachment_id FROM package_requirements WHERE attachment_id IS NOT NULL;
INSERT INTO package_requirement_links (requirement_id, kind, scheme_id)
SELECT id, 'scheme', scheme_id FROM package_requirements WHERE scheme_id IS NOT NULL;
INSERT INTO package_requirement_links (requirement_id, kind, release_id)
SELECT id, 'xlsx', release_id FROM package_requirements WHERE release_id IS NOT NULL;

DROP TABLE package_requirements;
ALTER TABLE package_requirements_new RENAME TO package_requirements;

CREATE INDEX package_requirements_project ON package_requirements(project_id);
CREATE INDEX package_requirements_set ON package_requirements(set_id, sort_order, id);
CREATE INDEX package_requirement_links_requirement ON package_requirement_links(requirement_id);
