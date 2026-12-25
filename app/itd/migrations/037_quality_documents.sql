-- Реквизиты документов качества ресурсов: подтип документа и конечная дата действия.
-- Начальной датой считается существующая doc_date («Дата документа»); конечная дата добавляется отдельно.
-- Список подтипов повторяет DOCUMENT_TYPES входного контроля (app/itd/incoming.py).
ALTER TABLE attachments ADD COLUMN quality_type TEXT CHECK (quality_type IS NULL OR quality_type IN (
    'passport',
    'conformity_certificate',
    'exemption_letter',
    'quality_certificate',
    'conformity_declaration',
    'state_registration',
    'fire_certificate',
    'manual',
    'safety_data_sheet',
    'origin_certificate',
    'incoming_report',
    'other'
));
ALTER TABLE attachments ADD COLUMN date_end TEXT;

-- Перенос выбранного типа документа из записей входного контроля в реквизиты вложений:
-- тип хранился в work_fields.incoming_document_type записи и теперь принадлежит документу.
UPDATE attachments
   SET quality_type = (SELECT json_extract(e.work_fields, '$.incoming_document_type')
                         FROM workspace_entries e
                        WHERE e.kind = 'incoming' AND e.attachment_id = attachments.id
                        LIMIT 1)
 WHERE quality_type IS NULL
   AND EXISTS (SELECT 1
                  FROM workspace_entries e
                 WHERE e.kind = 'incoming'
                   AND e.attachment_id = attachments.id
                   AND json_extract(e.work_fields, '$.incoming_document_type') IS NOT NULL);