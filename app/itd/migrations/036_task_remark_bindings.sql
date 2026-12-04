-- Новая привязка задач и замечаний: объект → раздел → комплект →
-- работы/документы/схемы/спецификация/входной контроль/факт монтажа.
-- Свободная форма не имеет объекта, поэтому object_id становится необязательным.
-- Легаси-поля (act_id, target_release_id, attachment_id, remark_id, delivery_id)
-- сохраняются только для системных связей (передача, задача по замечанию),
-- в карточке они больше не редактируются.
--
-- Родительские таблицы пересоздаются через *_new: переименование старой таблицы
-- переписало бы FK дочерних таблиц на временное имя и удалило бы их каскадом.
PRAGMA defer_foreign_keys=ON;

-- Триггеры ссылаются на пересоздаваемые таблицы; снимаем их до перестройки
-- и создаём заново после неё, иначе SQLite не даёт переименовать таблицу.
DROP TRIGGER IF EXISTS tasks_unlink_act_update;
DROP TRIGGER IF EXISTS tasks_unlink_release_update;
DROP TRIGGER IF EXISTS tasks_unlink_attachment_update;
DROP TRIGGER IF EXISTS tasks_unlink_remark_update;
DROP TRIGGER IF EXISTS tasks_unlink_act_delete;
DROP TRIGGER IF EXISTS tasks_unlink_release_delete;
DROP TRIGGER IF EXISTS tasks_unlink_attachment_delete;
DROP TRIGGER IF EXISTS tasks_unlink_remark_delete;

-- 1. remarks: необязательный объект и комплект.
CREATE TABLE remarks_new (
 id INTEGER PRIMARY KEY,
 object_id INTEGER REFERENCES objects(id),
 project_id INTEGER REFERENCES projects(id),
 package_set_id INTEGER REFERENCES package_sets(id) ON DELETE SET NULL,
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

INSERT INTO remarks_new (id, object_id, project_id, act_id, target_release_id, attachment_id,
                         delivery_id, number, remark_date, description, responsible_name,
                         responsible_user_id, due_date, status, closed_at, author_user_id,
                         author_name, resolution, resolution_source, resolution_date,
                         resolution_release_id, legacy_delivery_remark_id, created_at,
                         updated_at, revision)
SELECT id, object_id, project_id, act_id, target_release_id, attachment_id,
       delivery_id, number, remark_date, description, responsible_name,
       responsible_user_id, due_date, status, closed_at, author_user_id,
       author_name, resolution, resolution_source, resolution_date,
       resolution_release_id, legacy_delivery_remark_id, created_at,
       updated_at, revision
FROM remarks;

ALTER TABLE remark_comments RENAME TO remark_comments_old;

CREATE TABLE remark_comments (
 id INTEGER PRIMARY KEY,
 remark_id INTEGER NOT NULL REFERENCES remarks_new(id) ON DELETE CASCADE,
 text TEXT NOT NULL CHECK(length(trim(text)) > 0),
 author_user_id INTEGER,
 author_name TEXT NOT NULL,
 created_at TEXT NOT NULL
);

INSERT INTO remark_comments SELECT * FROM remark_comments_old;
DROP TABLE remark_comments_old;

ALTER TABLE remark_attachments RENAME TO remark_attachments_old;

CREATE TABLE remark_attachments (
 remark_id INTEGER NOT NULL REFERENCES remarks_new(id) ON DELETE CASCADE,
 attachment_id INTEGER NOT NULL REFERENCES attachments(id) ON DELETE CASCADE,
 PRIMARY KEY(remark_id, attachment_id)
);

INSERT INTO remark_attachments SELECT * FROM remark_attachments_old;
DROP TABLE remark_attachments_old;

ALTER TABLE remark_history RENAME TO remark_history_old;

CREATE TABLE remark_history (
 id INTEGER PRIMARY KEY,
 remark_id INTEGER NOT NULL REFERENCES remarks_new(id) ON DELETE CASCADE,
 created_at TEXT NOT NULL,
 author_user_id INTEGER,
 author_name TEXT NOT NULL,
 action TEXT NOT NULL,
 status_from TEXT,
 status_to TEXT,
 comment TEXT
);

INSERT INTO remark_history SELECT * FROM remark_history_old;
DROP TABLE remark_history_old;

DROP TABLE remarks;
ALTER TABLE remarks_new RENAME TO remarks;

CREATE INDEX remarks_object_status_due ON remarks(object_id, status, due_date);
CREATE INDEX remarks_project ON remarks(project_id);
CREATE INDEX remarks_delivery ON remarks(delivery_id);
CREATE INDEX remarks_due ON remarks(due_date);
CREATE INDEX remarks_package_set ON remarks(package_set_id);

-- 2. tasks: необязательный объект и комплект.
CREATE TABLE tasks_new (
 id INTEGER PRIMARY KEY,
 object_id INTEGER REFERENCES objects(id),
 project_id INTEGER REFERENCES projects(id),
 package_set_id INTEGER REFERENCES package_sets(id) ON DELETE SET NULL,
 title TEXT NOT NULL CHECK(length(trim(title)) > 0),
 description TEXT NOT NULL DEFAULT '',
 assignee_user_id INTEGER,
 assignee_name TEXT,
 creator_user_id INTEGER,
 creator_name TEXT NOT NULL,
 due_date TEXT,
 priority TEXT NOT NULL DEFAULT 'Обычный'
   CHECK(priority IN ('Низкий','Обычный','Высокий','Срочный')),
 status TEXT NOT NULL DEFAULT 'Новая'
   CHECK(status IN ('Новая','В работе','На проверке','Выполнена','Отменена')),
 act_id INTEGER REFERENCES acts(id),
 target_release_id INTEGER REFERENCES releases(id),
 attachment_id INTEGER REFERENCES attachments(id),
 remark_id INTEGER REFERENCES remarks(id),
 version INTEGER NOT NULL DEFAULT 1,
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 CHECK ((act_id IS NOT NULL) + (target_release_id IS NOT NULL)
      + (attachment_id IS NOT NULL) + (remark_id IS NOT NULL) <= 1)
);

INSERT INTO tasks_new (id, object_id, project_id, title, description, assignee_user_id,
                       assignee_name, creator_user_id, creator_name, due_date, priority,
                       status, act_id, target_release_id, attachment_id, remark_id, version,
                       created_at, updated_at)
SELECT id, object_id, project_id, title, description, assignee_user_id,
       assignee_name, creator_user_id, creator_name, due_date, priority,
       status, act_id, target_release_id, attachment_id, remark_id, version,
       created_at, updated_at
FROM tasks;

ALTER TABLE task_comments RENAME TO task_comments_old;

CREATE TABLE task_comments (
 id INTEGER PRIMARY KEY,
 task_id INTEGER NOT NULL REFERENCES tasks_new(id) ON DELETE CASCADE,
 text TEXT NOT NULL CHECK(length(trim(text)) > 0),
 author_user_id INTEGER,
 author_name TEXT NOT NULL,
 created_at TEXT NOT NULL
);

INSERT INTO task_comments SELECT * FROM task_comments_old;
DROP TABLE task_comments_old;

ALTER TABLE task_history RENAME TO task_history_old;

CREATE TABLE task_history (
 id INTEGER PRIMARY KEY,
 task_id INTEGER NOT NULL REFERENCES tasks_new(id) ON DELETE CASCADE,
 created_at TEXT NOT NULL,
 actor_user_id INTEGER,
 actor_name TEXT NOT NULL,
 event TEXT NOT NULL,
 before_value TEXT,
 after_value TEXT,
 reason TEXT
);

INSERT INTO task_history SELECT * FROM task_history_old;
DROP TABLE task_history_old;

DROP TABLE tasks;
ALTER TABLE tasks_new RENAME TO tasks;

CREATE INDEX tasks_object_status_due ON tasks(object_id, status, due_date);
CREATE INDEX tasks_assignee_status ON tasks(assignee_user_id, status);
CREATE INDEX tasks_creator ON tasks(creator_user_id);
CREATE INDEX tasks_remark ON tasks(remark_id);
CREATE INDEX tasks_act ON tasks(act_id);
CREATE INDEX tasks_release ON tasks(target_release_id);
CREATE INDEX tasks_attachment ON tasks(attachment_id);
CREATE INDEX tasks_package_set ON tasks(package_set_id);

CREATE TRIGGER tasks_unlink_act_update
AFTER UPDATE OF act_id ON tasks
WHEN OLD.act_id IS NOT NULL AND NEW.act_id IS NULL
 AND EXISTS(SELECT 1 FROM acts WHERE id=OLD.act_id)
BEGIN
 INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                           before_value, after_value, reason)
 VALUES (NEW.id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
         'Документ', NULL, 'Связанный документ удалён или перенесён');
 UPDATE tasks SET version=version+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id=NEW.id;
END;

CREATE TRIGGER tasks_unlink_release_update
AFTER UPDATE OF target_release_id ON tasks
WHEN OLD.target_release_id IS NOT NULL AND NEW.target_release_id IS NULL
 AND EXISTS(SELECT 1 FROM releases WHERE id=OLD.target_release_id)
BEGIN
 INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                           before_value, after_value, reason)
 VALUES (NEW.id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
         'Выпуск', NULL, 'Связанный выпуск удалён или перенесён');
 UPDATE tasks SET version=version+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id=NEW.id;
END;

CREATE TRIGGER tasks_unlink_attachment_update
AFTER UPDATE OF attachment_id ON tasks
WHEN OLD.attachment_id IS NOT NULL AND NEW.attachment_id IS NULL
 AND EXISTS(SELECT 1 FROM attachments WHERE id=OLD.attachment_id)
BEGIN
 INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                           before_value, after_value, reason)
 VALUES (NEW.id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
         'Вложение', NULL, 'Связанное вложение удалено или перенесено');
 UPDATE tasks SET version=version+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id=NEW.id;
END;

CREATE TRIGGER tasks_unlink_remark_update
AFTER UPDATE OF remark_id ON tasks
WHEN OLD.remark_id IS NOT NULL AND NEW.remark_id IS NULL
 AND EXISTS(SELECT 1 FROM remarks WHERE id=OLD.remark_id)
BEGIN
 INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                           before_value, after_value, reason)
 VALUES (NEW.id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
         'Замечание', NULL, 'Связанное замечание удалено или перенесено');
 UPDATE tasks SET version=version+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id=NEW.id;
END;

CREATE TRIGGER tasks_unlink_remark_delete
AFTER DELETE ON remarks
BEGIN
 INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                           before_value, after_value, reason)
 SELECT id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Замечание', NULL, 'Связанное замечание удалено'
 FROM tasks WHERE remark_id=OLD.id;
 UPDATE tasks SET remark_id=NULL, version=version+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE remark_id=OLD.id;
END;

CREATE TRIGGER tasks_unlink_act_delete
AFTER DELETE ON acts
BEGIN
 INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                           before_value, after_value, reason)
 SELECT id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Документ', NULL, 'Связанный документ удалён'
 FROM tasks WHERE act_id=OLD.id;
 UPDATE tasks SET act_id=NULL, version=version+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE act_id=OLD.id;
END;

CREATE TRIGGER tasks_unlink_release_delete
AFTER DELETE ON releases
BEGIN
 INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                           before_value, after_value, reason)
 SELECT id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Выпуск', NULL, 'Связанный выпуск удалён'
 FROM tasks WHERE target_release_id=OLD.id;
 UPDATE tasks SET target_release_id=NULL, version=version+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE target_release_id=OLD.id;
END;

CREATE TRIGGER tasks_unlink_attachment_delete
AFTER DELETE ON attachments
BEGIN
 INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                           before_value, after_value, reason)
 SELECT id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Вложение', NULL, 'Связанное вложение удалено'
 FROM tasks WHERE attachment_id=OLD.id;
 UPDATE tasks SET attachment_id=NULL, version=version+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE attachment_id=OLD.id;
END;

-- 3. Связи с выбранными записями: многие-ко-многим по видам.
CREATE TABLE task_links (
 id INTEGER PRIMARY KEY,
 task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 kind TEXT NOT NULL CHECK(kind IN ('work','document','scheme','specification','incoming','fact')),
 record_id INTEGER NOT NULL CHECK(record_id > 0),
 UNIQUE(task_id, kind, record_id)
);

CREATE INDEX task_links_task ON task_links(task_id, kind);
CREATE INDEX task_links_record ON task_links(kind, record_id);

CREATE TABLE remark_links (
 id INTEGER PRIMARY KEY,
 remark_id INTEGER NOT NULL REFERENCES remarks(id) ON DELETE CASCADE,
 kind TEXT NOT NULL CHECK(kind IN ('work','document','scheme','specification','incoming','fact')),
 record_id INTEGER NOT NULL CHECK(record_id > 0),
 UNIQUE(remark_id, kind, record_id)
);

CREATE INDEX remark_links_remark ON remark_links(remark_id, kind);
CREATE INDEX remark_links_record ON remark_links(kind, record_id);

-- 4. Перенос прежней единственной связи с документом.
INSERT OR IGNORE INTO task_links (task_id, kind, record_id)
SELECT id, 'document', act_id FROM tasks WHERE act_id IS NOT NULL;

INSERT OR IGNORE INTO remark_links (remark_id, kind, record_id)
SELECT id, 'document', act_id FROM remarks WHERE act_id IS NOT NULL;

-- 5. Удаление записи снимает связи задач и замечаний.
CREATE TRIGGER binding_unlink_works
AFTER DELETE ON workspace_entries
BEGIN
 INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                           before_value, after_value, reason)
 SELECT task_id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Запись', NULL, 'Связанная запись удалена'
 FROM task_links WHERE kind='work' AND record_id=OLD.id;
 UPDATE tasks SET version=version+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id IN (SELECT task_id FROM task_links WHERE kind='work' AND record_id=OLD.id);
 INSERT INTO remark_history (remark_id, created_at, author_user_id, author_name, action, comment)
 SELECT remark_id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Связанная запись удалена'
 FROM remark_links WHERE kind='work' AND record_id=OLD.id;
 UPDATE remarks SET revision=revision+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id IN (SELECT remark_id FROM remark_links WHERE kind='work' AND record_id=OLD.id);
 DELETE FROM task_links WHERE kind='work' AND record_id=OLD.id;
 DELETE FROM remark_links WHERE kind='work' AND record_id=OLD.id;
END;

CREATE TRIGGER binding_unlink_documents
AFTER DELETE ON acts
BEGIN
 INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                           before_value, after_value, reason)
 SELECT task_id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Запись', NULL, 'Связанная запись удалена'
 FROM task_links WHERE kind='document' AND record_id=OLD.id;
 UPDATE tasks SET version=version+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id IN (SELECT task_id FROM task_links WHERE kind='document' AND record_id=OLD.id);
 INSERT INTO remark_history (remark_id, created_at, author_user_id, author_name, action, comment)
 SELECT remark_id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Связанная запись удалена'
 FROM remark_links WHERE kind='document' AND record_id=OLD.id;
 UPDATE remarks SET revision=revision+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id IN (SELECT remark_id FROM remark_links WHERE kind='document' AND record_id=OLD.id);
 DELETE FROM task_links WHERE kind='document' AND record_id=OLD.id;
 DELETE FROM remark_links WHERE kind='document' AND record_id=OLD.id;
END;

CREATE TRIGGER binding_unlink_schemes
AFTER DELETE ON schemes
BEGIN
 INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                           before_value, after_value, reason)
 SELECT task_id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Запись', NULL, 'Связанная запись удалена'
 FROM task_links WHERE kind='scheme' AND record_id=OLD.id;
 UPDATE tasks SET version=version+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id IN (SELECT task_id FROM task_links WHERE kind='scheme' AND record_id=OLD.id);
 INSERT INTO remark_history (remark_id, created_at, author_user_id, author_name, action, comment)
 SELECT remark_id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Связанная запись удалена'
 FROM remark_links WHERE kind='scheme' AND record_id=OLD.id;
 UPDATE remarks SET revision=revision+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id IN (SELECT remark_id FROM remark_links WHERE kind='scheme' AND record_id=OLD.id);
 DELETE FROM task_links WHERE kind='scheme' AND record_id=OLD.id;
 DELETE FROM remark_links WHERE kind='scheme' AND record_id=OLD.id;
END;

CREATE TRIGGER binding_unlink_specification
AFTER DELETE ON resources
BEGIN
 INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                           before_value, after_value, reason)
 SELECT task_id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Запись', NULL, 'Связанная запись удалена'
 FROM task_links WHERE kind='specification' AND record_id=OLD.id;
 UPDATE tasks SET version=version+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id IN (SELECT task_id FROM task_links WHERE kind='specification' AND record_id=OLD.id);
 INSERT INTO remark_history (remark_id, created_at, author_user_id, author_name, action, comment)
 SELECT remark_id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Связанная запись удалена'
 FROM remark_links WHERE kind='specification' AND record_id=OLD.id;
 UPDATE remarks SET revision=revision+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id IN (SELECT remark_id FROM remark_links WHERE kind='specification' AND record_id=OLD.id);
 DELETE FROM task_links WHERE kind='specification' AND record_id=OLD.id;
 DELETE FROM remark_links WHERE kind='specification' AND record_id=OLD.id;
END;

CREATE TRIGGER binding_unlink_incoming
AFTER DELETE ON supplies
BEGIN
 INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                           before_value, after_value, reason)
 SELECT task_id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Запись', NULL, 'Связанная запись удалена'
 FROM task_links WHERE kind='incoming' AND record_id=OLD.id;
 UPDATE tasks SET version=version+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id IN (SELECT task_id FROM task_links WHERE kind='incoming' AND record_id=OLD.id);
 INSERT INTO remark_history (remark_id, created_at, author_user_id, author_name, action, comment)
 SELECT remark_id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Связанная запись удалена'
 FROM remark_links WHERE kind='incoming' AND record_id=OLD.id;
 UPDATE remarks SET revision=revision+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id IN (SELECT remark_id FROM remark_links WHERE kind='incoming' AND record_id=OLD.id);
 DELETE FROM task_links WHERE kind='incoming' AND record_id=OLD.id;
 DELETE FROM remark_links WHERE kind='incoming' AND record_id=OLD.id;
END;

CREATE TRIGGER binding_unlink_facts
AFTER DELETE ON work_facts
BEGIN
 INSERT INTO task_history (task_id, created_at, actor_user_id, actor_name, event,
                           before_value, after_value, reason)
 SELECT task_id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Запись', NULL, 'Связанная запись удалена'
 FROM task_links WHERE kind='fact' AND record_id=OLD.id;
 UPDATE tasks SET version=version+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id IN (SELECT task_id FROM task_links WHERE kind='fact' AND record_id=OLD.id);
 INSERT INTO remark_history (remark_id, created_at, author_user_id, author_name, action, comment)
 SELECT remark_id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), NULL, 'Система', 'Снята связь',
        'Связанная запись удалена'
 FROM remark_links WHERE kind='fact' AND record_id=OLD.id;
 UPDATE remarks SET revision=revision+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id IN (SELECT remark_id FROM remark_links WHERE kind='fact' AND record_id=OLD.id);
 DELETE FROM task_links WHERE kind='fact' AND record_id=OLD.id;
 DELETE FROM remark_links WHERE kind='fact' AND record_id=OLD.id;
END;
