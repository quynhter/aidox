// Presentation model for the task registry island.
// Values stay plain strings: React escapes them, the native card keeps its own escaping.
// Column types drive the shared table search, filters and sorting.

export const taskScopes=[['all','Все'],['mine','Мои'],['created','Поставленные мной']];

export const taskColumns=[
 {key:'title',label:'Задача'},
 {key:'object',label:'Объект / раздел'},
 {key:'assignee',label:'Исполнитель'},
 {key:'due_date',label:'Срок',type:'date'},
 {key:'priority',label:'Приоритет'},
 {key:'status',label:'Состояние'},
 {key:'overdue',label:'Просрочено'},
 {key:'action',label:'Действие',action:true},
];

export function displayTaskDate(value){
 if(!value)return '—';
 return /^\d{4}-\d{2}-\d{2}$/.test(value)?value.split('-').reverse().join('.'):String(value);
}

export function taskRow(item){
 return {
  title:item.title||'',
  object:[item.object_name,item.project_label].filter(Boolean).join(' · ')||'—',
  assignee:item.assignee_name||'Не назначен',
  due_date:displayTaskDate(item.due_date),
  priority:item.priority||'',
  status:item.status||'',
  overdue:item.overdue?'Да':'Нет',
  action:'',
 };
}

export function taskTableHeaders(){
 return taskColumns.map((column,index)=>({key:column.key,index,label:column.label,type:column.type||'text',action:!!column.action}));
}

export function taskCounters(data){
 const counters=data?.counters||{};
 return [['active','Активные'],['overdue','Просрочены'],['review','На проверке'],['done','Выполнены']]
  .map(([key,label])=>({key,label,value:Number(counters[key])||0}));
}

function csvCell(value){return '"'+String(value??'').replace(/^[=+\-@\t\r]/,"'$&").replaceAll('"','""')+'"';}

export function taskCsv(rows){
 const columns=taskColumns.filter(column=>!column.action);
 const lines=[columns.map(column=>csvCell(column.label))];
 for(const item of rows||[]){
  const row=taskRow(item);
  lines.push(columns.map(column=>csvCell(row[column.key])));
 }
 return '\ufeff'+lines.map(line=>line.join(';')).join('\r\n');
}
