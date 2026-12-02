import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {JSDOM} from '../dependencies.mjs';
const source=await readFile(new URL('../../../app/itd/web_assets/ui.js',import.meta.url),'utf8');
const helpers=source.slice(source.indexOf('const fieldErrors'),source.indexOf('function updateDatabaseStatus('));

test('required fields show inline messages instead of a bullet summary',()=>{
 const dom=new JSDOM(`<html><body><form id="form">
  <label class="field"><span>Наименование *</span><input name="name" required></label>
  <label class="field"><span>Почта</span><input name="email" type="email" required value="bad"></label>
  <label class="field"><span>Комментарий</span><textarea name="note" required></textarea></label>
  <label class="choice"><input name="agree" type="checkbox" required>Согласен</label>
 </form></body></html>`,{runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window,d=w.document;
 w.eval(`${helpers}\nwindow.validateInputs=validateInputs;window.clearInvalid=clearInvalid;`);
 const form=d.getElementById('form');
 const [name,email,note,agree]=[...form.querySelectorAll('input,textarea')];
 assert.equal(w.validateInputs(form),false);
 assert.equal(d.activeElement,name);
 assert.equal(form.querySelectorAll('.field-error').length,4);
 assert.deepEqual([...form.querySelectorAll('.field-error')].map(node=>node.textContent),[
  'Обязательное поле','Укажите корректный адрес электронной почты','Обязательное поле','Обязательное поле']);
 assert.ok(!form.textContent.includes('•'),'Validation messages must not contain bullet separators');
 for(const control of [name,email,note,agree])assert.equal(control.getAttribute('aria-invalid'),'true');
 assert.match(name.getAttribute('aria-describedby'),/^field-error-\d+$/);
 name.value='Объект';name.dispatchEvent(new w.Event('input',{bubbles:true}));
 w.clearInvalid(name);
 assert.equal(name.hasAttribute('aria-invalid'),false);
 assert.equal(name.hasAttribute('aria-describedby'),false);
 assert.equal(name.closest('.field').querySelector('.field-error'),null);
 assert.equal(form.querySelectorAll('.field-error').length,3);
 dom.window.close();
});
