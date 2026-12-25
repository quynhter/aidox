import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

// Регрессия: плагин сортировки Astryx оборачивает содержимое заголовка в триггер
// контекстного меню с position:relative, и ручка изменения ширины привязывается
// к обёртке вместо ячейки — полоса смещается внутрь столбца на внутренний отступ.
// Компенсация в workspace.css возвращает ручку к границе столбца; проверка
// сторожит и исходник, и собранную сборку.
test('ручка изменения ширины в обёртке контекстного меню компенсирована к границе столбца',async()=>{
 const source=await readFile(new URL('../../../app/frontend/src/workspace.css',import.meta.url),'utf8');
 const rule=source.match(/\.astryx-data-grid thead th>div>\[data-resize-handle\]\{([^}]*)\}/);
 assert.ok(rule,'в workspace.css должна быть компенсация ручки внутри обёртки заголовка');
 assert.match(rule[1],/inset-inline-end:calc\(-1\*var\(--spacing-3\)\)!important/,'компенсация равна отступу ячейки и перебивает стиль плагина');
 const built=await readFile(new URL('../../../app/itd/web_assets/design.css',import.meta.url),'utf8');
 assert.ok(built.includes('.astryx-data-grid thead th>div>[data-resize-handle]{inset-inline-end:calc(-1*var(--spacing-3))!important}'),'сборка design.css должна содержать компенсацию');
});