import React,{useMemo} from 'react';
import {Badge,Button,Heading,Section} from '@astryxdesign/core';
import {BrowseTable} from './astryx-tables.jsx';
import {saveFile as defaultSaveFile} from './api-v1.mjs';
import {taskCounters,taskCsv,taskRow,taskScopes,taskTableHeaders} from './tasks-model.mjs';

// The island is presentational. The native page keeps loading, the card, dialogs,
// transitions, rights and server calls; props carry data and existing commands in.
export function Tasks({data,role='viewer',workspaceId='',projectId='',scope='all',filterOverdue=false,onOpen,onNew,onExport,onScope,onOverdue,onResetFilter,saveFile=defaultSaveFile}){
 const canWrite=role!=='viewer',counters=useMemo(()=>taskCounters(data),[data]),headers=useMemo(taskTableHeaders,[]);
 const tasks=data?.tasks||[];
 const rows=useMemo(()=>tasks.map(item=>{
  const values=taskRow(item);
  const number=<Button data-open-task={item.id} label={values.title||'Открыть'} variant="ghost" onClick={()=>onOpen?.(item.id)}/>;
  const cells=headers.map(column=>{
   if(column.action)return {text:'',content:<Button data-open-task={item.id} label="Открыть" aria-label={'Открыть задачу '+(values.title||'')} variant="secondary" onClick={()=>onOpen?.(item.id)}/>};
   if(column.key==='title')return {text:values.title,content:number};
   if(column.key==='overdue'&&item.overdue)return {text:values.overdue,content:<Badge label="Да" variant="warning"/>};
   return {text:values[column.key],content:values[column.key]};
  });
  return {_key:String(item.id),_source:item,...values,_cells:cells,
   _search:headers.map(column=>values[column.key]).join(' ').toLocaleLowerCase('ru').replaceAll('ё','е')};
 }),[tasks,headers,onOpen]);
 const snapshot={key:'tasks:'+workspaceId+':'+projectId+':'+role,title:'Реестр задач',headers,hasGroups:false,selectable:false,rows,
  exportRows:items=>saveFile({blob:new Blob([taskCsv(items)],{type:'text/csv;charset=utf-8'}),filename:'Задачи.csv'}),syncChoices:()=>{}};
 return <div className="workspace-stack" data-tasks-api="v1">
  {filterOverdue&&<p className="filter-note" role="status">Показаны только просроченные задачи. <Button label="Сбросить" variant="ghost" onClick={()=>onResetFilter?.()}/></p>}
  <div className="toolbar task-scope-toolbar">
   {taskScopes.map(([value,label])=><Button key={value} data-task-scope={value} label={label} aria-pressed={scope===value} variant={scope===value?'primary':'secondary'} onClick={()=>onScope?.(value)}/>)}
   <Button data-task-overdue="" label="Просроченные" aria-pressed={filterOverdue} variant={filterOverdue?'primary':'secondary'} onClick={()=>onOverdue?.()}/>
   {canWrite&&<Button data-task-new="" label="Добавить задачу" onClick={()=>onNew?.()}/>}
   <Button data-task-export="" label="Экспорт CSV" variant="secondary" onClick={()=>onExport?.()}/>
  </div>
  <div className="summary-grid remark-counters">{counters.map(counter=><div key={counter.key} data-task-counter={counter.key}><strong>{counter.value}</strong><span>{counter.label}</span></div>)}</div>
  <Section padding={4}>
   <Heading level={2} hasCapsize={false}>Реестр задач</Heading>
   <BrowseTable key={snapshot.key} snapshot={snapshot}/>
   <p className="hint">Счётчики относятся к выбранному набору; поиск и «Фильтр» сужают только список. Просрочка считается по сроку и незавершённому состоянию.</p>
  </Section>
 </div>;
}
