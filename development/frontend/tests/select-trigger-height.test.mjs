import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

// Регрессия: legacy-слой style.css требует min-height:44px для всех кнопок в формах
// аккаунта (`.account-form button` и родственные). Обычным кнопкам неслойный CSS
// возвращает единую высоту 36 px правилом `.astryx-button,button[data-primitive^="button-"]`,
// но у триггера Astryx Selector нет ни своего класса, ни data-primitive — и требование
// растягивало рамку выпадающего списка до 60 px («Готовый провайдер», «Протокол»,
// «Пользователь», «Роль»), пока соседние поля остаются 36 px. Компенсация в workspace.css
// возвращает триггеру естественную высоту внутри острова; проверка сторожит и исходник,
// и собранную сборку.
test('триггер выпадающего списка не растягивается legacy-требованием высоты кнопок',async()=>{
 const source=await readFile(new URL('../../../app/frontend/src/workspace.css',import.meta.url),'utf8');
 const rule=source.match(/\.select-island button\{([^}]*)\}/);
 assert.ok(rule,'в workspace.css должна быть компенсация высоты триггера селекта');
 assert.match(rule[1],/height:auto;min-height:0/,'триггер получает естественную высоту и перебивает слой legacy');
 const built=await readFile(new URL('../../../app/itd/web_assets/design.css',import.meta.url),'utf8');
 assert.ok(built.includes('.select-island button{height:auto;min-height:0}'),'сборка design.css должна содержать компенсацию');
});
