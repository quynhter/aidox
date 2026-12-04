'use strict';
// Общий выбор привязки задачи и замечания: объект → раздел → комплект → вид
// записи → таблица с чекбоксами. Виджет хранит выбор в объекте на host-элементе,
// поэтому перерисовка вида не теряет отмеченные строки.

const BINDING_KINDS = [
 ['work', 'Работы'],
 ['document', 'Основные документы'],
 ['scheme', 'Исполнительные схемы'],
 ['specification', 'Спецификация'],
 ['incoming', 'Входной контроль'],
 ['fact', 'Факт монтажа'],
];
const bindingSetsCache = new Map();
let bindingSeq = 0;

function bindingObjects() {
 return (typeof meta !== 'undefined' && meta && meta.objects) || [];
}
function bindingProjects(objectId) {
 const projects = (typeof meta !== 'undefined' && meta && meta.projects) || [];
 return projects.filter(project => !objectId || Number(project.object_id) === Number(objectId));
}
function bindingProjectLabel(project) {
 return `${project.code} «${project.name}»`;
}
function bindingDefault() {
 return {
  mode: 'element',
  object_id: (typeof state !== 'undefined' && state.object?.id) || null,
  project_id: typeof projectId !== 'undefined' ? (projectId || null) : null,
  package_set_id: undefined,
  kind: 'work',
  selected: {},
  sets: [],
  rows: [],
 };
}
function bindingFromRecord(item) {
 const links = item?.binding?.links || [];
 const selected = {};
 for (const link of links) (selected[link.kind] = selected[link.kind] || new Set()).add(Number(link.record_id));
 const hasScope = Boolean(item?.binding?.object_id || item?.binding?.project_id || links.length);
 return {
  mode: hasScope ? 'element' : 'free',
  object_id: item?.binding?.object_id || null,
  project_id: item?.binding?.project_id || null,
  package_set_id: item?.binding?.package_set_id ?? undefined,
  kind: links.length ? links[0].kind : 'work',
  selected,
  sets: [],
  rows: [],
 };
}
function bindingSelectedIds(binding) {
 const result = [];
 for (const [kind, ids] of Object.entries(binding.selected || {})) for (const id of ids) result.push({ kind, record_id: Number(id) });
 return result;
}
function bindingPayload(container) {
 const binding = container?._binding;
 if (!binding || binding.mode === 'free') return { object_id: null, project_id: null, package_set_id: null, links: [] };
 bindingReadSelection(container, binding);
 return {
  object_id: binding.object_id || null,
  project_id: binding.project_id || null,
  package_set_id: binding.package_set_id === 0 ? null : (binding.package_set_id ?? null),
  links: bindingSelectedIds(binding),
 };
}
function bindingScopeHtml(binding) {
 const objects = bindingObjects();
 const projects = bindingProjects(binding.object_id);
 const sets = binding.sets || [];
 return `<div class="grid" data-binding-scope ${binding.mode === 'free' ? 'hidden' : ''}>
 <label class="field"><span>Объект</span><select data-binding-object><option value="">Выберите объект…</option>${objects.map(item => option(item.id, item.display_name || item.name, binding.object_id)).join('')}</select></label>
 <label class="field"><span>Раздел РД</span><select data-binding-project><option value="">Выберите раздел…</option>${projects.map(item => option(item.id, bindingProjectLabel(item), binding.project_id)).join('')}</select></label>
 <label class="field"><span>Комплект</span><select data-binding-set><option value="">Без комплекта</option>${sets.map(item => option(item.id, item.name, binding.package_set_id)).join('')}</select></label>
 <label class="field"><span>Вид записи</span><select data-binding-kind>${BINDING_KINDS.map(([value, label]) => option(value, label, binding.kind)).join('')}</select></label>
 </div>
 <div data-binding-table></div>`;
}
function bindingBlockHtml(binding) {
 return `<section data-binding-block aria-label="Связанный элемент">
 <label class="field"><span>Связанный элемент</span><select data-binding-mode>${option('element', 'Привязка к элементу', binding.mode)}${option('free', 'Свободная форма', binding.mode)}</select></label>
 <p class="hint">Свободная форма сохраняет только описание и общие поля, без объекта и записей.</p>
 ${bindingScopeHtml(binding)}
 </section>`;
}
function bindingRender(container, binding) {
 container._binding = binding;
 if (!container.dataset.bindingId) container.dataset.bindingId = 'binding-' + (++bindingSeq);
 container.innerHTML = bindingBlockHtml(binding);
 if (typeof decorateSelects === 'function') decorateSelects();
}
async function bindingLoadSets(binding) {
 if (!binding.project_id) { binding.sets = []; return; }
 const key = String(binding.project_id);
 if (bindingSetsCache.has(key)) {
  binding.sets = bindingSetsCache.get(key);
 } else {
  const data = await api('/api/binding-package-sets?project_id=' + binding.project_id);
  binding.sets = data.sets || [];
  bindingSetsCache.set(key, binding.sets);
 }
 if (binding.package_set_id === undefined) {
  const active = binding.sets.find(item => item.is_active) || binding.sets[0];
  binding.package_set_id = active ? active.id : null;
 }
}
async function bindingLoadRows(container, binding) {
 const table = container.querySelector('[data-binding-table]');
 if (!table) return;
 if (!binding.project_id) { table.innerHTML = '<p class="hint">Выберите объект и раздел.</p>'; return; }
 const params = new URLSearchParams({ project_id: binding.project_id, kind: binding.kind });
 if (binding.package_set_id !== null && binding.package_set_id !== undefined) params.set('package_set_id', binding.package_set_id);
 const data = await api('/api/binding-options?' + params.toString());
 binding.rows = data.rows || [];
 if (!binding.rows.length) {
  table.innerHTML = '<p class="hint">Записей этого вида в выбранном разделе нет.</p>';
  return;
 }
 table.innerHTML = journalTable(['Запись'], binding.rows.map(row => [esc(row.label)]),
                                { ids: binding.rows.map(row => row.id) });
 const nativeTable = table.querySelector('table');
 if (nativeTable) {
  nativeTable.setAttribute('data-table-standalone', '');
  nativeTable.dataset.tableKey = container.dataset.bindingId + ':' + binding.kind;
 }
 const selected = binding.selected[binding.kind] || new Set();
 table.querySelectorAll('[data-row-select]').forEach(box => {
  box.checked = selected.has(Number(box.dataset.rowSelect));
 });
 if (typeof decorateSelects === 'function') decorateSelects();
}
async function bindingRefresh(container, binding) {
 try {
  await bindingLoadSets(binding);
 } catch (error) {
  const table = container.querySelector('[data-binding-table]');
  if (table) table.innerHTML = `<p role="alert">${esc(error.message)}</p>`;
  return;
 }
 bindingRender(container, binding);
 await bindingLoadRows(container, binding);
}
async function bindingInit(container, binding) {
 if (!container) return;
 bindingRender(container, binding);
 if (binding.mode === 'element' && binding.project_id) await bindingRefresh(container, binding);
}
function bindingReadSelection(container, binding) {
 const selected = new Set();
 container.querySelectorAll('[data-binding-table] [data-row-select]:checked').forEach(box => {
  selected.add(Number(box.dataset.rowSelect));
 });
 binding.selected[binding.kind] = selected;
}
document.addEventListener('change', async event => {
 const control = event.target.closest('[data-binding-block] select, [data-binding-block] input[data-row-select]');
 const block = event.target.closest('[data-binding-block]');
 const host = block?.closest('[data-binding-host]');
 const binding = host?._binding;
 if (!control || !binding || !host) return;
 if (event.target.matches('[data-binding-table] [data-row-select]')) {
  bindingReadSelection(host, binding);
  return;
 }
 const name = control.dataset.bindingMode !== undefined ? 'mode'
  : control.dataset.bindingObject !== undefined ? 'object'
  : control.dataset.bindingProject !== undefined ? 'project'
  : control.dataset.bindingSet !== undefined ? 'set'
  : control.dataset.bindingKind !== undefined ? 'kind' : '';
 if (!name) return;
 if (name === 'mode') {
  bindingReadSelection(host, binding);
  binding.mode = control.value;
  if (binding.mode === 'element' && binding.project_id) { await bindingRefresh(host, binding); }
  else bindingRender(host, binding);
  return;
 }
 if (name === 'object') {
  bindingReadSelection(host, binding);
  binding.object_id = control.value ? Number(control.value) : null;
  binding.project_id = null;
  binding.package_set_id = undefined;
  binding.selected = {};
  binding.sets = [];
  bindingRender(host, binding);
  return;
 }
 if (name === 'project') {
  bindingReadSelection(host, binding);
  binding.project_id = control.value ? Number(control.value) : null;
  binding.package_set_id = undefined;
  binding.selected = {};
  await bindingRefresh(host, binding);
  return;
 }
 if (name === 'set') {
  bindingReadSelection(host, binding);
  binding.package_set_id = control.value === '' ? null : Number(control.value);
  bindingRender(host, binding);
  await bindingLoadRows(host, binding);
  return;
 }
 if (name === 'kind') {
  bindingReadSelection(host, binding);
  binding.kind = control.value;
  bindingRender(host, binding);
  await bindingLoadRows(host, binding);
 }
});
