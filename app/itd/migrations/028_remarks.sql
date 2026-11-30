-- Единый реестр замечаний: номер, словарь статусов, комментарии, вложения и история.
-- delivery_remarks не изменяется: прежние замечания сдачи продолжают работать до этапа 5.
CREATE TABLE remark_statuses (
 name TEXT PRIMARY KEY,
 sort_order INTEGER NOT NULL DEFAULT 0,
 closing INTEGER NOT NULL DEFAULT 0 CHECK(closing IN (0,1))
);

INSERT INTO remark_statuses (name, sort_order, closing) VALUES
 ('Новое', 10, 0),
 ('В работе', 20, 0),
 ('Устранено', 30, 1),
 ('Закрыто', 40, 1),
 ('Отклонено', 50, 1);

CREATE TABLE remarks (
 id INTEGER PRIMARY KEY,
 object_id INTEGER NOT NULL REFERENCES objects(id),
 project_id INTEGER REFERENCES projects(id),
 act_id INTEGER REFERENCES acts(id),
 target_release_id INTEGER REFERENCES releases(id),
 attachment_id INTEGER REFERENCES attachments(id),
 delivery_id INTEGER REFERENCES deliveries(id),
 number TEXT NOT NULL,
 remark_date TEXT NOT NULL,
 description TEXT NOT NULL CHECK(length(trim(description)) > 0),
 responsible_name TEXT,
 responsible_user_id INTEGER,
 due_date TEXT,
 status TEXT NOT NULL REFERENCES remark_statuses(name),
 closed_at TEXT,
 author_user_id INTEGER,
 author_name TEXT NOT NULL,
 resolution TEXT,
 resolution_source TEXT,
 resolution_date TEXT,
 resolution_release_id INTEGER REFERENCES releases(id),
 legacy_delivery_remark_id INTEGER,
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 revision INTEGER NOT NULL DEFAULT 1,
 UNIQUE(number),
 CHECK ((act_id IS NOT NULL) + (target_release_id IS NOT NULL)
      + (attachment_id IS NOT NULL) + (delivery_id IS NOT NULL) <= 1)
);

CREATE INDEX remarks_object_status_due ON remarks(object_id, status, due_date);
CREATE INDEX remarks_project ON remarks(project_id);
CREATE INDEX remarks_delivery ON remarks(delivery_id);
CREATE INDEX remarks_due ON remarks(due_date);

CREATE TABLE remark_counters (
 year INTEGER PRIMARY KEY,
 last_number INTEGER NOT NULL CHECK(last_number >= 0)
);

CREATE TABLE remark_comments (
 id INTEGER PRIMARY KEY,
 remark_id INTEGER NOT NULL REFERENCES remarks(id) ON DELETE CASCADE,
 text TEXT NOT NULL CHECK(length(trim(text)) > 0),
 author_user_id INTEGER,
 author_name TEXT NOT NULL,
 created_at TEXT NOT NULL
);

CREATE INDEX remark_comments_remark ON remark_comments(remark_id, id);

CREATE TABLE remark_attachments (
 remark_id INTEGER NOT NULL REFERENCES remarks(id) ON DELETE CASCADE,
 attachment_id INTEGER NOT NULL REFERENCES attachments(id) ON DELETE CASCADE,
 PRIMARY KEY(remark_id, attachment_id)
);

CREATE TABLE remark_history (
 id INTEGER PRIMARY KEY,
 remark_id INTEGER NOT NULL REFERENCES remarks(id) ON DELETE CASCADE,
 created_at TEXT NOT NULL,
 author_user_id INTEGER,
 author_name TEXT NOT NULL,
 action TEXT NOT NULL,
 status_from TEXT,
 status_to TEXT,
 comment TEXT
);

CREATE INDEX remark_history_remark ON remark_history(remark_id, id);
