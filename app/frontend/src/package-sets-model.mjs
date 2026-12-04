// Presentation model for the package sets island.
// Values stay plain strings: React escapes them, the native detail card keeps its own escaping.
// The island never talks to the API; stats come from /api/package-sets unchanged.

export const packageSetCounterLabels = [
 ['complete','Готово'],
 ['in_work','В работе'],
 ['missing','Не закрыто'],
 ['not_applicable','Не применяется'],
];

function count(value){
 const number=Number(value);
 return Number.isFinite(number)&&number>0?Math.floor(number):0;
}

function percent(value){
 const number=Number(value);
 if(!Number.isFinite(number))return 0;
 return Math.min(100,Math.max(0,Math.round(number)));
}

export function packageSetStats(item){
 const stats=item?.stats||{};
 return {
  total:count(stats.total),
  complete:count(stats.complete),
  in_work:count(stats.in_work),
  missing:count(stats.missing),
  not_applicable:count(stats.not_applicable),
  optional_total:count(stats.optional_total),
  optional_missing:count(stats.optional_missing),
  documents_total:count(stats.documents_total),
  documents_complete:count(stats.documents_complete),
  units_total:count(stats.units_total),
  units_complete:count(stats.units_complete),
  percent:percent(stats.percent),
 };
}

export function packageSetCounters(item){
 const stats=packageSetStats(item);
 return packageSetCounterLabels.map(([key,label])=>({key,label,value:stats[key]}));
}

export function packageSetCard(item){
 const stats=packageSetStats(item);
 return {
  id:item?.id??null,
  name:String(item?.name??''),
  responsible:item?.responsible?String(item.responsible):'Ответственный не указан',
  isActive:Boolean(item?.is_active),
  requirementsCount:count(item?.requirements_count),
  stats,
  counters:packageSetCounters(item),
 };
}

export function packageSetList(data){
 return Array.isArray(data?.sets)?data.sets:[];
}

// Rights mirror the native page: viewers read, editors change, admin deletes.
// The server still checks every action; the island only hides unavailable commands.
export function packageSetPermissions(role='viewer',item){
 const canWrite=role!=='viewer';
 return {
  canWrite,
  canCreate:canWrite,
  canOpen:true,
  canActivate:canWrite&&!(item?.isActive??item?.is_active),
  canDelete:role==='admin',
 };
}
