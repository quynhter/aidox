import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM} from '../dependencies.mjs';

const source=readFileSync(new URL('../../../app/itd/web_assets/journals.js',import.meta.url),'utf8');
const ui=readFileSync(new URL('../../../app/itd/web_assets/ui.js',import.meta.url),'utf8');
const helpers=source.slice(source.indexOf('function resourceQualityDocs('),source.indexOf('async function runIncomingOcr('));
const blockSource=source.slice(source.indexOf('function incomingBlock('),source.indexOf('function incomingEntryEditor('));
const typeFunction=ui.slice(ui.indexOf('function tableColumnType('),ui.indexOf('function addTableFiller('));

function fixture(){
 const dom=new JSDOM('<div id="content"><fieldset data-incoming-resource data-table-key="7"><select name="resource_id"><option value="47" selected>Ресурс</option></select><div data-quality-documents></div></fieldset></div>',{runScripts:'outside-only'});
 const w=dom.window;
 const captured=[];
 Object.assign(w,{
  pdata:{resource_attachments:[{resource_id:47,attachment_id:3}],
   attachments:[{id:3,title:'Инструкция по монтажу',doc_num:'№ 12',doc_date:'2026-01-15',date_end:'2026-12-31',quality_type:'manual',file_kind:'quality'}],
   journals:{incoming_document_types:{manual:'Руководство по эксплуатации'}}},
  esc:value=>value==null?'':value,
  displayTableDate:value=>value,
  sourceType:file=>file.file_kind||'other',
  journalTable:(headers,rows)=>'<div class="table-scroll"><table><thead><tr>'+headers.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.map(cells=>'<tr>'+cells.map(cell=>'<td>'+cell+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>',
  enhanceDataTable:table=>captured.push([...table.tHead.rows[0].cells].map(cell=>cell.className)),
 });
 w.eval(typeFunction+'\n'+helpers+'\nwindow.__quality={resourceQualityDocs,incomingDocumentTableHtml,refreshIncomingTable};');
 return {dom,w,captured};
}

test('document table of the resource is a full standalone table with search-ready markup and row actions',()=>{
 const {dom,w}=fixture();
 const html=w.__quality.incomingDocumentTableHtml(47,7);
 assert.match(html,/data-table-standalone/);
 assert.match(html,/data-table-key="incoming-quality-7"/);
 for(const header of ['Тип документа','Наименование','Номер документа','Начальная дата','Конечная дата','Действия'])assert.ok(html.includes('<th>'+header+'</th>'),header);
 assert.ok(html.includes('Руководство по эксплуатации'));
 assert.ok(html.includes('№ 12'));
 assert.ok(html.includes('2026-01-15'));
 assert.ok(html.includes('2026-12-31'));
 for(const action of ['data-doc-edit="3"','data-original="3"','data-doc-unlink="3"'])assert.ok(html.includes(action),action);
 assert.ok(html.includes('<button type="button" class="cell-open" data-doc-edit="3">Инструкция по монтажу</button>'),'Наименование открывает окно реквизиты документа');
 assert.ok(!html.includes('"3">Изменить'),'Кнопка «Изменить» убрана: её функцию выполняет клик по наименованию');
 const empty=w.__quality.incomingDocumentTableHtml(999,7);
 assert.ok(empty.includes('Документы качества ресурса не загружены'));
 assert.ok(!empty.includes('<table'));
 dom.window.close();
});

test('the incoming window container is not the legacy document-table marker that skips decoration',()=>{
 assert.ok(blockSource.includes('data-quality-documents'));
 assert.ok(!blockSource.includes('data-document-table'));
 assert.ok(ui.includes('[data-version-table],[data-document-table],.knowledge-text'));
});

test('refreshing the table assigns real column types before enhancement',()=>{
 const {dom,w,captured}=fixture();
 const block=dom.window.document.querySelector('[data-incoming-resource]');
 w.__quality.refreshIncomingTable(block);
 const container=block.querySelector('[data-quality-documents]');
 assert.match(container.innerHTML,/data-table-standalone/);
 assert.deepEqual(captured,[['table-text','table-text','table-text','table-date','table-date','table-text']]);
 dom.window.close();
});