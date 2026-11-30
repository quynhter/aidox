-- Сведение замечаний сдачи с единым реестром.
-- Строки переносятся со сквозным номером и ссылкой на старую запись.
-- Таблица delivery_remarks пока остаётся в схеме как legacy и кодом не читается.
CREATE TEMP TABLE legacy_delivery_remarks AS
SELECT dr.id AS legacy_id, d.id AS delivery_id, d.project_id, p.object_id,
       dr.description, dr.source, dr.status,
       dr.resolution, dr.resolution_source, dr.resolution_date, dr.resolution_release_id,
       COALESCE(
         (SELECT e.event_date FROM delivery_events e
           WHERE e.delivery_id=dr.delivery_id AND e.status='remarks'
           ORDER BY e.revision LIMIT 1),
         (SELECT e.event_date FROM delivery_events e
           WHERE e.delivery_id=dr.delivery_id ORDER BY e.revision DESC LIMIT 1),
         date('now','localtime')) AS remark_date
FROM delivery_remarks dr
JOIN deliveries d ON d.id=dr.delivery_id
JOIN projects p ON p.id=d.project_id;

CREATE TEMP TABLE legacy_delivery_numbered AS
SELECT *, CAST(substr(remark_date,1,4) AS INTEGER) AS year,
       ROW_NUMBER() OVER (PARTITION BY substr(remark_date,1,4)
                          ORDER BY delivery_id, legacy_id) AS rn
FROM legacy_delivery_remarks;

INSERT INTO remarks
 (object_id, project_id, act_id, target_release_id, attachment_id, delivery_id,
  number, remark_date, description, responsible_name, responsible_user_id, due_date,
  status, closed_at, author_user_id, author_name,
  resolution, resolution_source, resolution_date, resolution_release_id,
  legacy_delivery_remark_id, created_at, updated_at, revision)
SELECT l.object_id, l.project_id, NULL, NULL, NULL, l.delivery_id,
       'ЗМ-'||l.year||'-'||printf('%03d',
         COALESCE((SELECT c.last_number FROM remark_counters c WHERE c.year=l.year),0) + l.rn),
       l.remark_date, l.description, NULL, NULL, NULL,
       CASE l.status WHEN 'resolved' THEN 'Устранено' ELSE 'Новое' END,
       CASE WHEN l.status='resolved' THEN COALESCE(l.resolution_date, l.remark_date) END,
       NULL, 'Перенос замечаний сдачи',
       l.resolution, l.resolution_source, l.resolution_date, l.resolution_release_id,
       l.legacy_id, strftime('%Y-%m-%dT%H:%M:%fZ','now'), strftime('%Y-%m-%dT%H:%M:%fZ','now'), 1
FROM legacy_delivery_numbered l;

INSERT INTO remark_history
 (remark_id, created_at, author_user_id, author_name, action, status_from, status_to, comment)
SELECT r.id, r.created_at, NULL, 'Перенос замечаний сдачи', 'Перенесено', NULL, r.status,
       (SELECT l.source FROM legacy_delivery_remarks l WHERE l.legacy_id=r.legacy_delivery_remark_id)
FROM remarks r
WHERE r.legacy_delivery_remark_id IS NOT NULL;

UPDATE remark_counters SET last_number = (
  SELECT COALESCE(MAX(CAST(substr(number,9) AS INTEGER)),0)
  FROM remarks WHERE substr(number,4,4)=CAST(remark_counters.year AS TEXT)
) WHERE year IN (SELECT DISTINCT year FROM legacy_delivery_numbered);

DROP TABLE legacy_delivery_numbered;
DROP TABLE legacy_delivery_remarks;
