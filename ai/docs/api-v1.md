# HTTP API v1 — этап 2

Один FastAPI/Uvicorn-сервер для команды, один выбранный сервером контекст БД.
Ни имя инструмента, ни тело обычного запроса не выбирают другую БД. Единственная
база задаётся при запуске сервера (`--db`); API не переключает её.

Новый префикс `/api/v1/`; старые пути сохранены на время переноса разделов.
Оба набора вызывают одни сервисы и проверяют роли на сервере. Новые разделы
используют только v1; прежние адреса удаляются после проверки и согласования.
Статические файлы сохраняют прежние пути. CLI web и его флаги не изменены.

## Ошибки и вход

Заголовок X-ITD-Token содержит токен сеанса. Он не передаётся в URL и не логируется.
Код входа передаётся только в JSON POST login; код и токены в хранилище — SHA-256.
Сеансы находятся в `<стартовая БД>.accounts.sqlite3`, переживают перезапуск,
имеют абсолютный срок 8 часов и простой 30 минут, максимум 10 сеансов на человека.
При смене роли, удалении и ротации кода выполняется отзыв.
Самостоятельная история схемы аккаунтов — account_schema_migrations, версия 1.
Обычный GET не мигрирует и не меняет режим деловой БД. WAL включается initialize
или подготовкой сервера; перед переходом DELETE→WAL предусмотрен SQLite backup.

У v1 ошибка имеет вид `{"error":{"code":"invalid_input","message":"…"}}`.
Дополнительно могут возвращаться fields, journal_dates, session_expired.
Основные коды: forbidden, session_expired, invalid_input, body_too_large,
not_found, internal_error. Старый API сохраняет строковый error для совместимости.
JSON должен быть объектом; ограничение тела 48 МБ, превышение — 413.
Host сверяется с адресом принявшего соединение; чужой Origin отклоняется.
Ответы no-store, CSP, nosniff и no-referrer, загрузки с UTF-8 filename*.

## Соответствие маршрутов

Н — наблюдатель, Р — редактор/администратор, А — администратор.
Все не публичные операции требуют действующего сеанса.

| Метод | Прежний путь | Путь v1 | Минимальная роль |
|---|---|---|---|
| GET | `/api/account` | `/api/v1/account` | Н (свой профиль) |
| GET | `/api/admin` | `/api/v1/admin` | А |
| GET | `/api/assignees` | `/api/v1/assignees` | Р (только id, имя, роль) |
| GET | `/api/bootstrap` | `/api/v1/bootstrap` | Н |
| GET | `/api/configuration` | `/api/v1/configuration` | Р |
| GET | `/api/context` | `/api/v1/context` | Н |
| GET | `/api/download` | `/api/v1/download` | Р |
| GET | `/api/knowledge` | `/api/v1/knowledge` | Н |
| GET | `/api/notifications` | `/api/v1/notifications` | Н (свои) |
| GET | `/api/original` | `/api/v1/original` | Р |
| GET | `/api/package` | `/api/v1/package` | Р |
| GET | `/api/package-set` | `/api/v1/package-set` | Н |
| GET | `/api/package-set-targets` | `/api/v1/package-set-targets` | Н |
| GET | `/api/package-set/csv` | `/api/v1/package-set/csv` | Н |
| GET | `/api/overview` | `/api/v1/overview` | Н |
| GET | `/api/package-sets` | `/api/v1/package-sets` | Н |
| GET | `/api/project` | `/api/v1/project` | Н |
| GET | `/api/remark` | `/api/v1/remark` | Н |
| GET | `/api/remark-csv` | `/api/v1/remark-csv` | Н |
| GET | `/api/remark-file` | `/api/v1/remark-file` | Н |
| GET | `/api/remark-statuses` | `/api/v1/remark-statuses` | Н |
| GET | `/api/remarks` | `/api/v1/remarks` | Н |
| GET | `/api/status` | `/api/v1/status` | Н |
| GET | `/api/task` | `/api/v1/task` | Н |
| GET | `/api/task-csv` | `/api/v1/task-csv` | Н |
| GET | `/api/binding-options` | `/api/v1/binding-options` | Н |
| GET | `/api/binding-package-sets` | `/api/v1/binding-package-sets` | Н |
| GET | `/api/tasks` | `/api/v1/tasks` | Н |
| GET | `/api/workspace` | `/api/v1/workspace` | Н |
| POST | `/api/account/profile` | `/api/v1/account/profile` | Н (свой профиль) |
| POST | `/api/account/rotate` | `/api/v1/account/rotate` | Н (свой профиль) |
| POST | `/api/act` | `/api/v1/act` | Р |
| POST | `/api/action` | `/api/v1/action` | Н только context; прочие действия Р |
| POST | `/api/activate` | `/api/v1/activate` | Р |
| POST | `/api/admin/create` | `/api/v1/admin/create` | А |
| POST | `/api/admin/delete` | `/api/v1/admin/delete` | А |
| POST | `/api/admin/role` | `/api/v1/admin/role` | А |
| POST | `/api/admin/rotate` | `/api/v1/admin/rotate` | А |
| POST | `/api/configuration/preview` | `/api/v1/configuration/preview` | Р |
| POST | `/api/entry` | `/api/v1/entry` | Р |
| POST | `/api/fact` | `/api/v1/fact` | Р |
| POST | `/api/fact-status` | `/api/v1/fact-status` | Р |
| POST | `/api/files/apply` | `/api/v1/files/apply` | Р |
| POST | `/api/files/plan` | `/api/v1/files/plan` | Р |
| POST | `/api/files/recover` | `/api/v1/files/recover` | Р |
| POST | `/api/generate` | `/api/v1/generate` | Р |
| POST | `/api/incoming-day` | `/api/v1/incoming-day` | Р |
| POST | `/api/login` | `/api/v1/login` | Публичный вход |
| POST | `/api/logout` | `/api/v1/logout` | Н (свой профиль) |
| POST | `/api/notification-read` | `/api/v1/notification-read` | Н (свои) |
| POST | `/api/ojr-title` | `/api/v1/ojr-title` | Р |
| POST | `/api/quality` | `/api/v1/quality` | Р |
| POST | `/api/registry/export` | `/api/v1/registry/export` | Р |
| POST | `/api/resource-import/commit` | `/api/v1/resource-import/commit` | Р |
| POST | `/api/resource-import/preview` | `/api/v1/resource-import/preview` | Р |
| POST | `/api/resource-import/stage` | `/api/v1/resource-import/stage` | Р |
| POST | `/api/review` | `/api/v1/review` | Р |
| POST | `/api/save` | `/api/v1/save` | Р |
| POST | `/api/statement` | `/api/v1/statement` | Р |
| POST | `/api/upload` | `/api/v1/upload` | Р |
| POST | `/api/versions/create` | `/api/v1/versions/create` | Р |
| POST | `/api/versions/delete` | `/api/v1/versions/delete` | Р |
| POST | `/api/versions/ensure` | `/api/v1/versions/ensure` | Р |
| POST | `/api/versions/list` | `/api/v1/versions/list` | Р |
| POST | `/api/versions/regenerate` | `/api/v1/versions/regenerate` | Р |
| POST | `/api/versions/save` | `/api/v1/versions/save` | Р |
| POST | `/api/work-fact` | `/api/v1/work-fact` | Р |

Новые маршруты: GET `/api/v1/events` — авторизованный SSE; GET
`/api/v1/openapi.json` — авторизованная спецификация. SSE отправляет workspace
с ревизией и workspace_id, комментарии heartbeat; после отзыва сеанса —
session-expired и завершение. Ожидание клиента не держит транзакцию или lock БД.
Токен нужен в заголовке: EventSource без авторизационного заголовка не подходит,
используйте потоковый fetch с AbortController. Это поток состояния, не LLM-чат.

## Замечания и уведомления

Запись выполняется действиями `POST /api/v1/action`: `remark-create`, `remark-update`,
`remark-status`, `remark-comment`, `remark-file`, `remark-delete`, `remark-status-add`.
Удаление и словарь статусов требуют администратора; наблюдателю запись запрещена.
Правка и смена статуса передают ожидаемую `expected` (revision); устаревшая ревизия
даёт 409 с кодом `conflict`. Замечание может быть свободной формой без объекта;
иначе `object_id`, `project_id`, `package_set_id` и `links` (вид + запись) проверяются
на принадлежность. Легаси-поле `delivery_id` остаётся только для замечаний сдачи.

`GET /api/v1/remarks` принимает `object_id`, `project_id`, `status`, `overdue=1`, `q`
и `limit` (до 500) и возвращает `remarks`, `counters` и `statuses`. `GET /api/v1/remark`
возвращает карточку с комментариями, вложениями, историей и `capabilities`.
`GET /api/v1/remark-csv` выгружает те же колонки с `;`, BOM и защитой от формул;
скачивание пишется в `<база>.audit.sqlite3`, без успешного аудита файл не выдаётся.
`GET /api/v1/remark-file` отдаёт вложение только при совпадении SHA-256.

Замечания сдачи хранятся в том же `remarks` с `delivery_id`; действия `remark-add`
и `remark-resolve` работают с этим реестром. Таблица `delivery_remarks` перенесена
миграцией 032 и удалена миграцией 033. Открытые замечания сдачи блокируют
переход передачи к `corrected`/`accepted`; закрытие требует основание, дату не
раньше события и финальный выпуск. В `workflow-context` замечания сдачи приходят
из `remarks` с признаком `closing`.

Уведомления создаются в транзакции записи и дедуплицируются по `(user_id, dedupe_key)`.
`GET /api/v1/notifications` отдаёт только уведомления текущего пользователя;
`POST /api/v1/notification-read` отмечает прочитанными свои записи (`ids` или все).
Просмотр ничего не пишет; сроковые показатели считаются запросом в счётчиках.

## Задачи

Запись выполняется действиями `POST /api/v1/action`: `task-create`, `task-update`,
`task-transition`, `task-comment`. Создавать и комментировать может редактор;
изменять карточку — автор или администратор; переходы `start`/`submit` — исполнитель,
`accept`/`return`/`cancel` — автор или администратор, `claim` — редактор при пустом
исполнителе. Все изменения и переходы требуют `expected` (version) и при расхождении
возвращают 409 `conflict`. Возврат на доработку требует причину.

`GET /api/v1/tasks` принимает `scope=mine|created`, `status`, `priority`, `object_id`,
`project_id`, `q`, `sort=due|updated|title|priority`, `page` и `limit` (до 100) и
возвращает `tasks`, `counters` (active, overdue, review, done), `total`, `statuses`
и `priorities`. `GET /api/v1/task` возвращает карточку с комментариями, историей, привязкой
(`binding`) и `capabilities` (доступные переходы). `GET /api/v1/binding-options`
принимает `project_id`, `kind` и необязательный `package_set_id` и отдаёт строки
вида (`work`, `document`, `scheme`, `specification`, `incoming`, `fact`) с готовой
подписью; `GET /api/v1/binding-package-sets` — комплекты раздела для выбора.
`GET /api/v1/task-csv` выгружает те же колонки с `;`, BOM и защитой от формул;
скачивание пишется в `<база>.audit.sqlite3`, без успешного аудита файл не выдаётся.

Задача и замечание хранят объект, раздел, комплект и список связей в
`task_links`/`remark_links`; связей одного вида может быть несколько. Задача и
замечание без объекта — свободная форма. При удалении записи триггеры снимают
связи; прямой `DELETE` и общее удаление дают один и тот же результат.

## Комплекты ИД

`GET /api/v1/package-sets?project_id=` возвращает наборы раздела с процентом
готовности и счётчиками; `GET /api/v1/package-set?id=` — карточку набора с
требованиями, связями и статистикой. Процент считается по единицам:
обязательное требование или активный акт вне перечня; акт, закрывающий
требование, входит в ту же единицу и второй раз не считается. Необязательные
и неприменимые требования процент не уменьшают. В `stats` есть
`documents_total`, `documents_complete`, `units_total`, `units_complete` и
`percent`. `GET /api/v1/package-set-targets?project_id=`
отдаёт акты, вложения, схемы и выпуски раздела для выбора связи.
`GET /api/v1/package-set/csv` выгружает недостающие позиции (`;`, BOM, защита от
формул) и пишет `package-set-csv` в `<база>.audit.sqlite3`; без аудита файл не
выдаётся. Все чтения доступны наблюдателю.

Запись выполняется действиями `POST /api/v1/action`: `package-set-add`,
`package-set-update`, `package-set-activate`, `package-set-delete`,
`requirement-add`, `requirement-set`, `requirement-delete`,
`requirement-link-add`, `requirement-link-remove`. Менять требования и связи
может редактор; удалять набор — администратор. Набор без требований удаляется,
набор с требованиями требует сначала удалить или перенести их.

Одно требование имеет 0..N связей. Состояние считается по лучшей: окончательный
акт/выпуск — `complete`, черновик или невыбранный выпуск — `in_work`, отсутствие
связи — `missing`, неактивный документ — `inactive`, несоответствие формы/типа/
раздела — `binding_mismatch`, основание неприменимости — `not_applicable`.
Активный набор один на раздел; проверка (`project-check`) читает его и сообщает
`requirements_not_configured`, `set_empty` или `requirement_missing`.

## Сводка обзора

`GET /api/v1/overview?object_id=` возвращает одним чтением показатели объекта:
открытые и просроченные замечания, активные/просроченные задачи текущего
пользователя, задачи на проверке и состояние комплектов (`total`, `not_ready`,
`missing`). Счётчики используют те же правила, что списки и `tasks.summary`.
Планового срока документа в модели нет, поэтому документные сроковые показатели
не вычисляются; ограничение возвращается в `limitations`. Чтение ничего не пишет
и доступно наблюдателю.

## Экспорт

POST registry/export — явная запись/выпуск DOCX. GET download выдаёт проверенный
зарегистрированный файл; GET package собирает выбранные выпуски и связанные
приложения без повторной генерации. Имена выпущенных файлов в ZIP совпадают
с именами на диске. GET не меняет деловую БД и audit_events. Обязательный аудит
ZIP записывается в отдельный read_events; при ошибке аудита ZIP не выдаётся.
После таймаута POST результат неизвестен: сначала прочитайте состояние,
не повторяйте выпуск автоматически. Новый frontend-клиент этого не делает.

Проверки: development/tests/test_http_api.py (ASGI), test_read_boundaries.py и
старые тесты запуска (реальные локальные сокеты). Все fixtures временные.
