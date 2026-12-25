'use strict';
// Встроенный просмотр не скачивает файл на диск: сервер отдаёт PDF,
// изображение, PDF из LibreOffice или безопасный HTML для DOCX/XLSX.
let previewCapabilities = null;
let previewCapabilitiesRequest = null;
let previewDialogWindow = null;
let previewObjectUrl = null;
let previewRequest = 0;

const previewPdfSuffixes = ['.pdf'];
const previewImageSuffixes = ['.png', '.jpg', '.jpeg', '.webp', '.gif'];
const previewTextSuffixes = ['.txt', '.csv', '.tsv', '.md', '.json', '.xml', '.html', '.htm',
 '.log', '.sql', '.ini', '.yaml', '.yml', '.py', '.js', '.css', '.conf', '.cfg', '.text'];

function previewSuffix(name) {
 return (String(name || '').toLowerCase().match(/\.[a-z0-9]+$/) || [''])[0];
}

function loadPreviewCapabilities() {
 if (previewCapabilitiesRequest) return previewCapabilitiesRequest;
 const controller = new AbortController();
 const timer = setTimeout(() => controller.abort(), 5000);
 previewCapabilitiesRequest = fetch('/api/preview/status', {
  headers: { 'X-ITD-Token': token },
  signal: controller.signal
 }).then(response => response.ok ? response.json() : null)
  .then(value => {
   previewCapabilities = value?.preview || null;
   return previewCapabilities;
  })
  .catch(() => {
   previewCapabilities = null;
   return null;
  })
  .finally(() => clearTimeout(timer));
 return previewCapabilitiesRequest;
}

function canPreviewFile(name) {
 if (typeof currentUser !== 'undefined' && currentUser?.role === 'viewer') return false;
 const suffix = previewSuffix(name);
 if (!suffix || previewPdfSuffixes.includes(suffix) || previewImageSuffixes.includes(suffix)
     || previewTextSuffixes.includes(suffix)) return true;
 // DOCX/XLSX имеют упрощённый HTML-просмотр без LibreOffice; старые .doc/.xls — только через него.
 if (['.docx', '.xlsx'].includes(suffix)) return true;
 if (['.doc', '.xls'].includes(suffix)) return Boolean(previewCapabilities?.office);
 // Остальные типы сервер проверит по содержимому: это может быть текст без расширения.
 return true;
}

function previewAttachment(id) {
 const file = (typeof pdata !== 'undefined' ? pdata?.attachments : [])?.find(item => item.id === Number(id));
 return file && canPreviewFile(file.original_name) ? file : null;
}

function previewRelease(id) {
 const release = (typeof pdata !== 'undefined' ? pdata?.releases : [])?.find(item => item.id === Number(id));
 if (!release) return null;
 const suffix = previewSuffix(release.path) || (release.kind === 'xlsx' ? '.xlsx' : '.docx');
 return canPreviewFile((release.title || 'Документ') + suffix) ? release : null;
}

function previewAttachmentButton(id, label = 'Открыть') {
 const file = previewAttachment(id);
 return file
  ? `<button type="button" class="secondary" data-preview-attachment="${Number(id)}" data-preview-name="${esc(file.original_name)}" aria-label="${esc(label + ': ' + file.original_name)}">${label}</button>`
  : '';
}

function previewRemarkButton(id, name, label = 'Открыть') {
 return canPreviewFile(name)
  ? `<button type="button" class="secondary" data-preview-remark="${Number(id)}" data-preview-name="${esc(name)}" aria-label="${esc(label + ': ' + name)}">${label}</button>`
  : '';
}


function releasePreviewObjectUrl() {
 if (previewObjectUrl) {
  URL.revokeObjectURL(previewObjectUrl);
  previewObjectUrl = null;
 }
}

function ensurePreviewDialog() {
 if (previewDialogWindow) return previewDialogWindow;
 const dialog = document.createElement('dialog');
 dialog.id = 'document-preview-dialog';
 dialog.className = 'workspace-dialog workspace-dialog--full';
 dialog.setAttribute('aria-labelledby', 'document-preview-title');
 dialog.innerHTML = `<div class="dialog-bar"><h2 id="document-preview-title" class="dialog-title" tabindex="-1">Просмотр документа</h2><div class="dialog-tools"><button class="secondary" type="button" data-dialog-close aria-label="Закрыть просмотр">✕</button></div></div><div class="dialog-content" id="document-preview-content"></div>`;
 document.body.append(dialog);
 previewDialogWindow = createWorkspaceDialog(dialog.id, {
  onClose: () => { previewRequest++; releasePreviewObjectUrl(); }
 });
 return previewDialogWindow;
}

function setupImageViewer() {
 const viewport = document.querySelector('[data-image-viewport]');
 const image = viewport?.querySelector('.document-preview-image');
 const output = document.querySelector('[data-image-zoom-value]');
 if (!viewport || !image || !output) return;
 const state = { scale: 1, fit: 1, x: 0, y: 0, drag: null };
 const apply = () => {
  image.style.transform = `translate(${state.x}px, ${state.y}px) scale(${state.scale})`;
  output.textContent = Math.round(state.scale * 100) + '%';
 };
 const fit = () => {
  const width = viewport.clientWidth || 1, height = viewport.clientHeight || 1;
  const naturalWidth = image.naturalWidth || width, naturalHeight = image.naturalHeight || height;
  state.fit = Math.min(width / naturalWidth, height / naturalHeight, 1);
  state.scale = state.fit;
  state.x = (width - naturalWidth * state.scale) / 2;
  state.y = (height - naturalHeight * state.scale) / 2;
  apply();
 };
 const actual = () => {
  const width = viewport.clientWidth || 1, height = viewport.clientHeight || 1;
  state.scale = 1;
  state.x = (width - (image.naturalWidth || width)) / 2;
  state.y = (height - (image.naturalHeight || height)) / 2;
  apply();
 };
 const zoom = (factor, cx = viewport.clientWidth / 2, cy = viewport.clientHeight / 2) => {
  const next = Math.min(8, Math.max(0.1, state.scale * factor));
  if (next === state.scale) return;
  const px = (cx - state.x) / state.scale;
  const py = (cy - state.y) / state.scale;
  state.scale = next;
  state.x = cx - px * state.scale;
  state.y = cy - py * state.scale;
  apply();
 };
 image.addEventListener('load', fit, { once: true });
 if (image.complete) fit();
 requestAnimationFrame(fit);
 viewport.addEventListener('wheel', event => {
  event.preventDefault();
  const rect = viewport.getBoundingClientRect();
  zoom(event.deltaY < 0 ? 1.15 : 1 / 1.15, event.clientX - rect.left, event.clientY - rect.top);
 }, { passive: false });
 viewport.addEventListener('pointerdown', event => {
  if (event.button !== 0) return;
  viewport.setPointerCapture(event.pointerId);
  viewport.classList.add('dragging');
  state.drag = { x: event.clientX - state.x, y: event.clientY - state.y };
 });
 viewport.addEventListener('pointermove', event => {
  if (!state.drag) return;
  state.x = event.clientX - state.drag.x;
  state.y = event.clientY - state.drag.y;
  apply();
 });
 const stop = () => { state.drag = null; viewport.classList.remove('dragging'); };
 viewport.addEventListener('pointerup', stop);
 viewport.addEventListener('pointercancel', stop);
 viewport.addEventListener('dblclick', () => state.scale > state.fit * 1.01 ? fit() : actual());
 viewport.addEventListener('keydown', event => {
  if (event.key === '+' || event.key === '=') { event.preventDefault(); zoom(1.15); }
  if (event.key === '-') { event.preventDefault(); zoom(1 / 1.15); }
  if (event.key === '0') { event.preventDefault(); fit(); }
  if (event.key === '1') { event.preventDefault(); actual(); }
 });
 document.querySelector('[data-image-zoom-in]')?.addEventListener('click', () => zoom(1.15));
 document.querySelector('[data-image-zoom-out]')?.addEventListener('click', () => zoom(1 / 1.15));
 document.querySelector('[data-image-fit]')?.addEventListener('click', fit);
 document.querySelector('[data-image-actual]')?.addEventListener('click', actual);
}

function previewQuery(target, raw = false) {
 const params = new URLSearchParams({ project_id: String(projectId) });
 if (target.remarkAttachmentId) params.set('remark_attachment_id', String(target.remarkAttachmentId));
 else if (target.attachmentId) params.set('attachment_id', String(target.attachmentId));
 else if (target.releaseId) params.set('release_id', String(target.releaseId));
 else throw Error('Документ не выбран.');
 if (raw) params.set('raw', '1');
 return params;
}

async function previewResponse(target, raw = false) {
 const response = await fetch('/api/preview?' + previewQuery(target, raw), {
  headers: { 'X-ITD-Token': token }
 });
 if (response.ok) return response;
 let message = 'Не удалось открыть документ.';
 try {
  const data = await response.json();
  message = data?.error?.message || data?.error || message;
 } catch (_) { /* Сервер мог ответить не JSON. */ }
 throw Error(message);
}

function beginPreview(title) {
 const request = ++previewRequest;
 const window = ensurePreviewDialog();
 const content = document.querySelector('#document-preview-content');
 window.open({ title });
 content.innerHTML = '<p class="small" role="status">Загрузка документа…</p>';
 releasePreviewObjectUrl();
 return { request, content };
}

async function openServerPreview(target) {
 const { request, content } = beginPreview(target.title);
 try {
  const response = await previewResponse(target);
  if (request !== previewRequest) return;
  const blob = await response.blob();
  if (request !== previewRequest) return;
  if (blob.type.startsWith('text/html')) {
   const html = await blob.text();
   if (request !== previewRequest) return;
   const doc = new DOMParser().parseFromString(html, 'text/html');
   content.innerHTML = `<div class="document-preview-html">${doc.body.innerHTML}</div>`;
   return;
  }
  previewObjectUrl = URL.createObjectURL(blob);
  if (blob.type === 'application/pdf') {
   content.innerHTML = `<iframe class="document-preview-frame" title="${esc(target.title)}" src="${previewObjectUrl}"></iframe>`;
  } else if (blob.type.startsWith('image/')) {
   content.innerHTML = `<div class="document-preview-image-viewport" data-image-viewport tabindex="0" aria-label="Изображение: ${esc(target.title)}"><img class="document-preview-image" alt="${esc(target.title)}" src="${previewObjectUrl}" draggable="false"></div><div class="document-preview-image-tools" role="toolbar" aria-label="Масштаб изображения"><button type="button" class="secondary" data-image-zoom-out aria-label="Уменьшить">−</button><output class="document-preview-zoom" data-image-zoom-value>100%</output><button type="button" class="secondary" data-image-zoom-in aria-label="Увеличить">+</button><button type="button" class="secondary" data-image-fit>Вписать</button><button type="button" class="secondary" data-image-actual>1:1</button></div>`;
   setupImageViewer();
  } else {
   throw Error('Этот формат нельзя показать в окне. Скачайте документ.');
  }
 } catch (error) {
  if (request !== previewRequest) return;
  releasePreviewObjectUrl();
  content.innerHTML = `<p role="alert">${esc(error.message || 'Не удалось открыть документ.')}</p>`;
 }
}

async function openDocxPreview(target) {
 const { request, content } = beginPreview(target.title);
 content.innerHTML = '<div class="document-preview-docx" data-docx-preview><p class="small" role="status">Загрузка документа…</p></div>';
 try {
  const response = await previewResponse(target, true);
  if (request !== previewRequest) return;
  const blob = await response.blob();
  if (request !== previewRequest) return;
  const host = content.querySelector('[data-docx-preview]');
  host.innerHTML = '';
  await Promise.race([
   window.docx.renderAsync(blob, host, null, {
   className: 'docx', inWrapper: true, breakPages: true,
   // Пустые колонтитулы бланков docx-preview рисует поверх текста страницы
   // (отрицательные поля и z-index у header/footer перекрывают нижние строки).
   // В ИТД-документах header/footer Parts пустые, поэтому не рендерим их.
   renderHeaders: false, renderFooters: false, renderFootnotes: true,
    ignoreWidth: false, ignoreHeight: false, useBase64URL: false, experimental: true
   }),
   new Promise((_, reject) => setTimeout(() => reject(new Error('timeout')), 20000))
  ]);
 } catch (_) {
  if (request !== previewRequest) return;
  return openServerPreview(target);
 }
}

function parseColor(value) {
 const match = String(value || '').match(/^rgba?\(([^)]+)\)$/i);
 if (!match) return null;
 const parts = match[1].split(/[, ]+/).filter(Boolean).map(Number);
 if (parts.length < 3 || parts.some(part => Number.isNaN(part))) return null;
 return [parts[0], parts[1], parts[2], parts.length > 3 ? parts[3] : 1];
}

function colorLuminance(color) {
 const channel = value => {
  const normalized = value / 255;
  return normalized <= .03928 ? normalized / 12.92 : ((normalized + .055) / 1.055) ** 2.4;
 };
 return .2126 * channel(color[0]) + .7152 * channel(color[1]) + .0722 * channel(color[2]);
}

function colorContrast(first, second) {
 const a = colorLuminance(first), b = colorLuminance(second);
 return (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
}

function effectiveBackground(element) {
 let node = element;
 while (node && node.nodeType === 1) {
  const color = parseColor(getComputedStyle(node).backgroundColor);
  if (color && color[3] >= .95) return color;
  node = node.parentElement;
 }
 return [255, 255, 255, 1];
}

function fixXlsxContrast(host) {
 for (const cell of host.querySelectorAll('td, th')) {
  const background = effectiveBackground(cell);
  for (const node of [cell, ...cell.querySelectorAll('span')]) {
   const foreground = parseColor(getComputedStyle(node).color);
   if (!foreground || foreground[3] < .5 || colorContrast(foreground, background) >= 3) continue;
   node.style.setProperty('color', colorLuminance(background) > .5 ? '#111' : '#fff', 'important');
  }
 }
}

function xlsxViewer() {
 return window.ITDXlsxViewer?.renderXlsx ? window.ITDXlsxViewer : null;
}

async function openXlsxPreview(target) {
 const { request, content } = beginPreview(target.title);
 content.innerHTML = '<div class="document-preview-xlsx" data-xlsx-preview></div>';
 try {
  const response = await previewResponse(target, true);
  if (request !== previewRequest) return;
  const blob = await response.blob();
  if (request !== previewRequest) return;
  const host = content.querySelector('[data-xlsx-preview]');
  await Promise.race([
   xlsxViewer().renderXlsx(blob, host, {
    initialSheetIndex: 0, frameRenderSize: 1000
   }),
   new Promise((_, reject) => setTimeout(() => reject(new Error('timeout')), 20000))
  ]);
  fixXlsxContrast(host);
  requestAnimationFrame(() => fixXlsxContrast(host));
  const contrastObserver = new MutationObserver(() => fixXlsxContrast(host));
  contrastObserver.observe(host, { childList: true, subtree: true });
 } catch (_) {
  if (request !== previewRequest) return;
  return openServerPreview(target);
 }
}

// CSV/TSV — табличный документ, поэтому показываем его общей таблицей проекта:
// поиск, фильтр, столбцы, сортировка и пагинация остаются такими же, как в разделах.
async function openCsvPreview(target) {
 const { request, content } = beginPreview(target.title);
 try {
  const response = await previewResponse(target, true);
  if (request !== previewRequest) return;
  const text = await response.text();
  if (request !== previewRequest) return;
  if (text.includes('\uFFFD')) throw Error('Кодировка CSV не распознана.');
  const parsed = window.Papa.parse(text, { skipEmptyLines: true });
  const rows = (parsed.data || []).filter(row => row.some(cell => String(cell ?? '').trim()));
  if (!rows.length) throw Error('CSV пуст.');
  const limited = rows.slice(0, 1000);
  const columns = Math.min(50, Math.max(...limited.map(row => row.length)));
  const cell = value => esc(value == null ? '' : String(value));
  const head = limited[0] || [];
  const body = limited.slice(1);
  const truncated = rows.length > 1000 || Math.max(...limited.map(row => row.length)) > 50;
  const limit = truncated ? '<p class="hint document-preview-csv-limit">В предпросмотре доступны первые 1000 строк данных и 50 столбцов.</p>' : '';
  if (!body.length) {
   content.innerHTML = `<div class="document-preview-csv">${limit}<p class="hint">В файле есть только заголовок, строк данных нет.</p></div>`;
   return;
  }
  const headers = Array.from({ length: columns }, (_, index) =>
   String(head[index] ?? '').trim() || `Столбец ${index + 1}`);
  const table = journalTable(headers, body.map(row =>
   Array.from({ length: columns }, (_, column) => cell(row[column]))));
  content.innerHTML = `<div class="document-preview-csv">${limit}${table}</div>`;
  const nativeTable = content.querySelector('table');
  nativeTable.setAttribute('data-table-standalone', '');
  nativeTable.dataset.tableKey = 'csv:' + [target.attachmentId, target.releaseId,
   target.remarkAttachmentId, target.name].filter(value => value != null && value !== '').join(':');
  // Тип колонки нужен общей таблице для сортировки и фильтра, но сами значения
  // CSV показываем как в файле: без округления чисел и перестановки дат.
  for (const header of nativeTable.tHead.rows[0].cells) {
   if (!header.hasAttribute('data-table-fill')) header.classList.add('table-' + tableColumnType(header.textContent));
  }
  enhanceDataTable(nativeTable);
 } catch (_) {
  if (request !== previewRequest) return;
  return openServerPreview(target);
 }
}

async function openPreview({ attachmentId = null, releaseId = null, remarkAttachmentId = null,
                             name = '', title = 'Просмотр документа' } = {}) {
 let resolvedName = name;
 if (!resolvedName && attachmentId && typeof pdata !== 'undefined') {
  resolvedName = pdata?.attachments?.find(file => file.id === Number(attachmentId))?.original_name || '';
 }
 if (!resolvedName && releaseId && typeof pdata !== 'undefined') {
  const release = pdata?.releases?.find(item => item.id === Number(releaseId));
  resolvedName = release ? (release.title || 'Документ') + (previewSuffix(release.path) || (release.kind === 'xlsx' ? '.xlsx' : '.docx')) : '';
 }
 const target = { attachmentId, releaseId, remarkAttachmentId, title, name: resolvedName };
 const suffix = previewSuffix(resolvedName);
 if (suffix === '.docx' && window.docx?.renderAsync) return openDocxPreview(target);
 if (suffix === '.xlsx' && xlsxViewer()?.renderXlsx) return openXlsxPreview(target);
 if ((suffix === '.csv' || suffix === '.tsv') && window.Papa?.parse) return openCsvPreview(target);
 return openServerPreview(target);
}

document.addEventListener('click', event => {
 const button = event.target.closest('[data-preview-attachment],[data-preview-release],[data-preview-remark]');
 if (!button) return;
 event.preventDefault();
 const attachmentId = button.dataset.previewAttachment ? Number(button.dataset.previewAttachment) : null;
 const releaseId = button.dataset.previewRelease ? Number(button.dataset.previewRelease) : null;
 const remarkAttachmentId = button.dataset.previewRemark ? Number(button.dataset.previewRemark) : null;
 action(() => openPreview({ attachmentId, releaseId, remarkAttachmentId,
  name: button.dataset.previewName || '' }));
});
