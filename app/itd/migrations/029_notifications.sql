-- Событийные уведомления создаются только в транзакции записи; чтение ничего не пишет.
CREATE TABLE notifications (
 id INTEGER PRIMARY KEY,
 user_id INTEGER NOT NULL,
 object_id INTEGER REFERENCES objects(id),
 project_id INTEGER REFERENCES projects(id),
 kind TEXT NOT NULL,
 text TEXT NOT NULL,
 link TEXT,
 dedupe_key TEXT NOT NULL,
 is_read INTEGER NOT NULL DEFAULT 0 CHECK(is_read IN (0,1)),
 created_at TEXT NOT NULL,
 UNIQUE(user_id, dedupe_key)
);

CREATE INDEX notifications_user ON notifications(user_id, is_read, id);
CREATE INDEX notifications_link ON notifications(link);
