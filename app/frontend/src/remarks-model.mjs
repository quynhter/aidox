// Presentation model for the remarks registry island.
// Values stay plain strings: React escapes them, the native card keeps its own escaping.
// Column types drive the shared table search, filters and sorting.

export const remarkColumns=[
 {key:'number',label:'Номер'},
 {key:'remark_date',label:'Дата',type:'date'},
 {key:'object',label:'Объект / раздел'},
 {key:'target',label:'Связанные записи'},
 {key:'description',label:'Описание'},
 {key:'responsible',label:'Ответственный'},
 {key:'due_date',label:'Срок устранения',type:'date'},
 {key:'overdue',label:'Просрочено'},
 {key:'status',label:'Статус'},
 {key:'action',label:'Действие',action:true},
];

export function displayRemarkDate(value){
 if(!value)return '—';
 return /^\d{4}-\d{2}-\d{2}$/.test(value)?value.split('-').reverse().join('.'):String(value);
}

export function remarkRow(item){
 return {
  number:item.number||'',
  remark_date:displayRemarkDate(item.remark_date),
  object:[item.object_name,item.project_label].filter(Boolean).join(' · ')||'—',
  target:item.target_label||'—',
  description:item.description??'',
  responsible:item.responsible_name||'—',
  due_date:displayRemarkDate(item.due_date),
  overdue:item.overdue?'Да':'Нет',
  status:item.status||'',
  action:'',
 };
}

export function remarkTableHeaders(){
 return remarkColumns.map((column,index)=>({key:column.key,index,label:column.label,type:column.type||'text',action:!!column.action}));
}

export function remarkCounters(data){
 const counters=data?.counters||{};
 return [['total','Всего замечаний'],['open','Открыто'],['overdue','Просрочено'],['closed','Закрыто']]
  .map(([key,label])=>({key,label,value:Number(counters[key])||0}));
}

function csvCell(value){return '"'+String(value??'').replace(/^[=+\-@\t\r]/,"'$&").replaceAll('"','""')+'"';}

export function remarkCsv(rows){
 const columns=remarkColumns.filter(column=>!column.action);
 const lines=[columns.map(column=>csvCell(column.label))];
 for(const item of rows||[]){
  const row=remarkRow(item);
  lines.push(columns.map(column=>csvCell(row[column.key])));
 }
 return '\ufeff'+lines.map(line=>line.join(';')).join('\r\n');
}
