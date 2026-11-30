import React,{useMemo} from 'react';
import {Badge,Button,Heading,Section} from '@astryxdesign/core';
import {BrowseTable} from './astryx-tables.jsx';
import {saveFile as defaultSaveFile} from './api-v1.mjs';
import {remarkCounters,remarkCsv,remarkRow,remarkTableHeaders} from './remarks-model.mjs';

// The island is presentational. The native page keeps loading, the card, dialogs,
// deletion, rights and server calls; props carry data and existing commands in.
export function Remarks({data,role='viewer',workspaceId='',projectId='',filterOverdue=false,onOpen,onNew,onExport,onResetFilter,saveFile=defaultSaveFile}){
 const canWrite=role!=='viewer',counters=useMemo(()=>remarkCounters(data),[data]),headers=useMemo(remarkTableHeaders,[]);
 const remarks=data?.remarks||[];
 const rows=useMemo(()=>remarks.map(item=>{
  const values=remarkRow(item);
  const number=<Button data-open-remark={item.id} label={values.number||'Открыть'} variant="ghost" onClick={()=>onOpen?.(item.id)}/>;
  const cells=headers.map(column=>{
   if(column.action)return {text:'',content:<Button data-open-remark={item.id} label="Открыть" aria-label={'Открыть замечание '+(values.number||'')} variant="secondary" onClick={()=>onOpen?.(item.id)}/>};
   if(column.key==='number')return {text:values.number,content:number};
   if(column.key==='overdue'&&item.overdue)return {text:values.overdue,content:<Badge label="Да" variant="warning"/>};
   return {text:values[column.key],content:values[column.key]};
  });
  return {_key:String(item.id),_source:item,...values,_cells:cells,
   _search:headers.map(column=>values[column.key]).join(' ').toLocaleLowerCase('ru').replaceAll('ё','е')};
 }),[remarks,headers,onOpen]);
 const snapshot={key:'remarks:'+workspaceId+':'+projectId+':'+role,title:'Реестр замечаний',headers,hasGroups:false,selectable:false,rows,
  exportRows:items=>saveFile({blob:new Blob([remarkCsv(items)],{type:'text/csv;charset=utf-8'}),filename:'Замечания.csv'}),syncChoices:()=>{}};
 return <div className="workspace-stack" data-remarks-api="v1">
  {filterOverdue&&<p className="filter-note" role="status">Показаны только просроченные замечания. <Button label="Сбросить" variant="ghost" onClick={()=>onResetFilter?.()}/></p>}
  <div className="toolbar">{canWrite&&<Button label="Добавить замечание" onClick={()=>onNew?.()}/>}<Button label="Экспорт CSV" variant="secondary" onClick={()=>onExport?.()}/></div>
  <div className="summary-grid remark-counters">{counters.map(counter=><div key={counter.key} data-remark-counter={counter.key}><strong>{counter.value}</strong><span>{counter.label}</span></div>)}</div>
  <Section padding={4}>
   <Heading level={2} hasCapsize={false}>Реестр замечаний</Heading>
   <BrowseTable key={snapshot.key} snapshot={snapshot}/>
   <p className="hint">Счётчики относятся ко всем замечаниям выборки; поиск и «Фильтр» сужают только список. Просрочка считается по сроку устранения и закрывающему статусу.</p>
  </Section>
 </div>;
}
