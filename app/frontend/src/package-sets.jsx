import React,{useMemo} from 'react';
import {Badge,Button,Card,EmptyState,Heading,ProgressBar,Section} from '@astryxdesign/core';
import {packageSetCard,packageSetList,packageSetPermissions} from './package-sets-model.mjs';

// The island is presentational. The native page keeps loading, the detail card,
// requirements, dialogs, rights and server calls; props carry data and existing commands in.
function PackageSetCard({item,role,onOpen,onActivate,onDelete}){
 const rights=packageSetPermissions(role,item);
 return <Card className="package-set-card" padding={4} data-package-set-card={item.id}>
  <div className="split">
   <Heading level={3} hasCapsize={false}>{item.name||'Комплект без названия'}</Heading>
   {item.isActive&&<Badge data-package-set-active={item.id} label="Активный" variant="success"/>}
  </div>
  <p className="small" data-package-set-responsible={item.id}>{item.responsible}</p>
  <ProgressBar label="Готовность комплекта" value={item.stats.percent} max={100} hasValueLabel variant={item.stats.percent>=100?'success':'accent'}/>
  <div className="package-set-counters" role="group" aria-label="Состояние требований комплекта">
   {item.counters.map(counter=><div key={counter.key} data-package-counter={counter.key}><strong>{counter.value}</strong><span>{counter.label}</span></div>)}
  </div>
  {item.stats.documents_total>0&&<p className="small" data-package-set-documents={item.id}>Документов вне перечня: {item.stats.documents_total}, готово {item.stats.documents_complete}.</p>}
  {item.stats.optional_total>0&&<p className="small" data-package-set-optional={item.id}>Необязательных требований: {item.stats.optional_total}{item.stats.optional_missing?` · отсутствует: ${item.stats.optional_missing}`:''}</p>}
  <div className="toolbar">
   <Button data-package-set-open={item.id} label="Открыть" onClick={()=>onOpen?.(item.id)}/>
   {rights.canActivate&&<Button data-package-set-activate={item.id} label="Сделать активным" variant="secondary" onClick={()=>onActivate?.(item.id)}/>}
   {rights.canDelete&&<Button data-package-set-delete={item.id} label="Удалить" variant="destructive" onClick={()=>onDelete?.(item.id)}/>}
  </div>
 </Card>;
}

export function PackageSets({data,role='viewer',workspaceId='',projectId='',onOpen,onNew,onExportMissing,onActivate,onDelete}){
 const canWrite=role!=='viewer';
 const sets=useMemo(()=>packageSetList(data).map(packageSetCard),[data]);
 return <div className="workspace-stack" data-package-sets-api="v1">
  <div className="toolbar">
   {canWrite&&<Button data-package-set-new="" label="Добавить комплект" onClick={()=>onNew?.()}/>}
   <Button data-package-csv="" label="Недостающие в CSV" variant="secondary" onClick={()=>onExportMissing?.()}/>
  </div>
  {sets.length
   ?<div className="package-set-grid" data-package-set-grid={workspaceId+':'+projectId}>{sets.map((item,index)=><PackageSetCard key={String(item.id??index)} item={item} role={role} onOpen={onOpen} onActivate={onActivate} onDelete={onDelete}/>)}</div>
   :<Section padding={4}><EmptyState headingLevel={2} title="Начните с комплекта"
     description="Комплект объединяет требования раздела к исполнительной документации. Активный комплект используется в «Проверке»."
     actions={canWrite?<Button data-package-set-new="" label="Добавить комплект" onClick={()=>onNew?.()}/>:undefined}/></Section>}
  <p className="hint">Готовность = закрытые обязательные требования + подписанные документы вне перечня; документ, закрывающий требование, считается один раз. Необязательные и неприменимые требования процент не уменьшают. Проверка читает только активный комплект.</p>
 </div>;
}
