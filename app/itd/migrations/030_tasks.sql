-- Задачи: поручения по объекту со статусами, приоритетом, исполнителем и связью.
-- Исполнитель и автор — пользователи отдельной БД accounts, поэтому без FK:
-- хранится id и снимок имени. Связь с целью снимается при её удалении, а факт
-- снятия и версия фиксируются триггерами независимо от пути удаления.
CREATE TABLE tasks (
 id INTEGER PRIMARY KEY,
 object_id INTEGER NOT NULL REFERENCES objects(id),
 project_id INTEGER REFERENCES projects(id),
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

CREATE INDEX tasks_object_status_due ON tasks(object_id, status, due_date);
CREATE INDEX tasks_assignee_status ON tasks(assignee_user_id, status);
CREATE INDEX tasks_creator ON tasks(creator_user_id);
CREATE INDEX tasks_remark ON tasks(remark_id);
CREATE INDEX tasks_act ON tasks(act_id);
CREATE INDEX tasks_release ON tasks(target_release_id);
CREATE INDEX tasks_attachment ON tasks(attachment_id);

CREATE TABLE task_comments (
 id INTEGER PRIMARY KEY,
 task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 text TEXT NOT NULL CHECK(length(trim(text)) > 0),
 author_user_id INTEGER,
 author_name TEXT NOT NULL,
 created_at TEXT NOT NULL
);

CREATE INDEX task_comments_task ON task_comments(task_id, id);

CREATE TABLE task_history (
 id INTEGER PRIMARY KEY,
 task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 created_at TEXT NOT NULL,
 actor_user_id INTEGER,
 actor_name TEXT NOT NULL,
 event TEXT NOT NULL,
 before_value TEXT,
 after_value TEXT,
 reason TEXT
);

CREATE INDEX task_history_task ON task_history(task_id, id);

-- Снятие связи при явной очистке поля (в том числе из общего удаления).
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

-- Прямое удаление цели без предварительной очистки поля.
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
