import React,{useEffect,useLayoutEffect,useRef,useState} from 'react';
import {Banner,ClickableCard,Collapsible,DateInput,Dialog,EmptyState,List,ListItem,ProgressBar,Section,Skeleton,Toolbar} from '@astryxdesign/core';

// These slots retain business DOM, listeners, validation and native FormData.
export function NativeContent({nodes,version,className}){
 const ref=useRef(null);
 useLayoutEffect(()=>{if(ref.current)ref.current.append(...nodes);},[nodes,version]);
 return <div className={className} data-native-content="" ref={ref}/>;
}
export function createAdapters({mount,primitive,isReactOwned,flush}){
 const dates=new WeakMap(),cards=new WeakSet(),banners=new WeakMap(),dialogs=new WeakMap(),progresses=new WeakMap(),lists=new WeakMap(),empties=new WeakMap(),sections=new WeakMap(),toolbars=new WeakMap(),loadings=new WeakSet();
 function fieldLabel(input){return input.getAttribute('aria-label')||input.labels?.[0]?.querySelector('span')?.textContent||input.labels?.[0]?.textContent||input.placeholder||'Дата';}
 function unnestLabel(input){const owner=input.closest('label.field');if(!owner)return;const field=document.createElement('div');for(const a of owner.attributes)if(a.name!=='for')field.setAttribute(a.name,a.value);field.append(...owner.childNodes);owner.replaceWith(field);}
 function NativeDate({input}){
  const [value,setValue]=useState(input.value||undefined),[disabled,setDisabled]=useState(input.disabled),ref=useRef(null);
  useEffect(()=>{const sync=()=>{setValue(input.value||undefined);setDisabled(input.disabled);};const observer=new MutationObserver(sync);observer.observe(input,{attributes:true,attributeFilter:['disabled','value','readonly','min','max']});input.addEventListener('change',sync);input.addEventListener('smart-sync',sync);const focus=input.focus;input.focus=()=>ref.current?.focus();return()=>{observer.disconnect();input.removeEventListener('change',sync);input.removeEventListener('smart-sync',sync);input.focus=focus;};},[input]);
  return <DateInput ref={ref} label={input.getAttribute('aria-label')} isLabelHidden value={value} min={input.min||undefined} max={input.max||undefined} isDisabled={disabled||input.readOnly} size="md" width="100%" format={iso=>iso.split('-').reverse().join('.')} onChange={next=>{input.value=next||'';setValue(next);input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));}}/>;
 }
 function enhanceFields(){
  for(const input of document.querySelectorAll('input:not([type=hidden],[type=checkbox],[type=radio],[type=file]),textarea')){
   if(isReactOwned(input)||input.hidden)continue;
   if(input.type==='date'){
    input.setAttribute('aria-label',fieldLabel(input).trim());unnestLabel(input);input.hidden=true;input.tabIndex=-1;input.setAttribute('aria-hidden','true');const host=document.createElement('div');host.className='date-island';host._nativeInput=input;input.after(host);dates.set(input,host);mount(host,<NativeDate input={input}/>);continue;
   }
   const multiline=input.tagName==='TEXTAREA';
   if(!input.parentElement.classList.contains('itd-field-control')){
    const wrapper=document.createElement('div');wrapper.className='itd-field-control';input.before(wrapper);wrapper.append(input);primitive(wrapper,multiline?'textarea-wrapper':'input-wrapper');
   }
   primitive(input,multiline?'textarea':'input');
  }
 }
 function enhanceCards(){for(const source of document.querySelectorAll('button.object-tile,button.journal-task')){
  if(cards.has(source)||isReactOwned(source))continue;cards.add(source);const content=source.cloneNode(true);if(source.classList.contains('object-tile'))content.querySelector('.tile-icon')?.remove();source.hidden=true;const host=document.createElement('div');host.className='clickable-card-host';source.after(host);
  mount(host,<ClickableCard label={source.querySelector('strong')?.textContent||source.textContent.trim()} padding={4} variant="default" width="100%" onClick={()=>source.click()}><div className="clickable-card-content" dangerouslySetInnerHTML={{__html:content.innerHTML}}/></ClickableCard>);
 }}
 function enhanceDisclosures(){for(const source of document.querySelectorAll('details:not(.help-tip)')){
  if(isReactOwned(source)||source.closest('.astryx-data-view')||source.querySelector(':scope > summary button,:scope > summary input'))continue;
  const summary=source.querySelector(':scope > summary');if(!summary)continue;
  const nodes=[...source.childNodes].filter(node=>node!==summary),host=document.createElement('div');for(const attr of source.attributes)if(attr.name!=='open')host.setAttribute(attr.name,attr.value);host.dataset.disclosure='';host.classList.add('disclosure-adapter');let open=source.open;
  source.replaceWith(host);
  const render=()=>mount(host,<Collapsible trigger={summary.textContent.trim()} isOpen={open} onOpenChange={value=>{host.open=value;}} density={host.classList.contains('table-filter-disclosure')?'compact':'balanced'}><NativeContent nodes={nodes} className="workspace-stack"/></Collapsible>);
  Object.defineProperty(host,'open',{get:()=>open,set:value=>{open=Boolean(value);render();host.dispatchEvent(new Event('toggle'));}});render();
 }}
 function enhanceProgress(){
  for(const source of document.querySelectorAll('progress')){
   if(isReactOwned(source)||progresses.has(source))continue;
   const host=document.createElement('div');host.className='progress-island';source.after(host);source.hidden=true;
   const max=Number(source.getAttribute('max'))||100,value=Number(source.getAttribute('value'))||0;
   progresses.set(source,host);
   mount(host,<ProgressBar label={source.getAttribute('aria-label')||'Прогресс'} value={value} max={max} hasValueLabel variant={value>=max?'success':'accent'}/>);
  }
 }
 // Native action groups opt in with data-astryx-toolbar/data-label; Astryx owns the row,
 // the buttons keep their form owner and delegated handlers.
 function enhanceToolbars(){
  for(const source of document.querySelectorAll('[data-astryx-toolbar]')){
   if(isReactOwned(source)||toolbars.has(source))continue;
   const nodes=[...source.childNodes],label=source.getAttribute('data-label')||source.getAttribute('aria-label')||'Действия',host=document.createElement('div');host.className='toolbar-island';
   for(const attr of source.attributes)if(!['class','data-astryx-toolbar'].includes(attr.name))host.setAttribute(attr.name,attr.value);
   source.before(host);source.remove();toolbars.set(source,host);
   mount(host,<Toolbar label={label} startContent={<NativeContent nodes={nodes} className="toolbar-content"/>}/>);
  }
 }
 function enhanceSections(){
  for(const source of document.querySelectorAll('section[data-astryx-section]')){
   if(isReactOwned(source)||sections.has(source))continue;
   const nodes=[...source.childNodes],host=document.createElement('div');host.className='section-island';
   // Keep business attributes (hidden tab panels, data-account-panel) on the mount host.
   for(const attr of source.attributes)if(attr.name!=='class'&&attr.name!=='data-astryx-section')host.setAttribute(attr.name,attr.value);
   source.before(host);source.remove();sections.set(source,host);
   // Optional data-padding/data-dividers let native card sections use compact spacing.
   const padding=source.hasAttribute('data-padding')?Number(source.dataset.padding):undefined;
   const dividers=source.dataset.dividers?source.dataset.dividers.split(',').map(value=>value.trim()).filter(Boolean):undefined;
   mount(host,<Section variant={source.dataset.variant||'section'} padding={padding} dividers={dividers}><NativeContent nodes={nodes}/></Section>);
  }
 }
 function enhanceLists(){
  for(const source of document.querySelectorAll('ul.notifications-list')){
   if(isReactOwned(source)||lists.has(source))continue;
   const items=[...source.children].filter(li=>li.tagName==='LI');
   const host=document.createElement('div');host.className='list-island';source.after(host);source.hidden=true;lists.set(source,host);
   mount(host,<List hasDividers>{items.map((li,index)=>{const button=li.querySelector('button');return <ListItem key={index} label={button?.textContent||li.textContent} description={li.querySelector('small')?.textContent} onClick={button?()=>button.click():undefined}/>;})}</List>);
  }
 }
 function enhanceEmptyStates(){
  for(const source of document.querySelectorAll('[data-astryx-empty]')){
   if(isReactOwned(source)||empties.has(source))continue;
   const host=document.createElement('div');host.className='empty-island';source.after(host);source.hidden=true;empties.set(source,host);
   mount(host,<EmptyState title={source.dataset.title||'Пусто'} description={source.dataset.description||undefined} isCompact={source.hasAttribute('data-compact')}/>);
  }
 }
 // In-page transient placeholders keep their status text and get the same skeleton as setLoading.
 function enhanceLoading(){
  for(const source of document.querySelectorAll('[data-astryx-loading]')){
   if(isReactOwned(source)||loadings.has(source))continue;
   loadings.add(source);source.classList.add('loading-island');
   mount(source,<><Skeleton width="45%" height={24}/><Skeleton width="75%" height={16}/><Skeleton width="100%" height={80}/></>);
  }
 }
 function enhanceBanners(){for(const source of document.querySelectorAll('#notice,#editor-notice,.account-message')){
  const message=source.textContent.trim();let entry=banners.get(source);
  if(!entry){const host=document.createElement('div');host.className='banner-slot';source.after(host);source.hidden=true;entry={host};banners.set(source,entry);}
  if(entry.message===message)continue;entry.message=message;entry.host.hidden=!message;if(message)mount(entry.host,<Banner status={/ошиб|не удалось|недопуст|нельзя|не ответил/i.test(message)?'error':/сохран|обновлен|скопир/i.test(message)?'success':'info'} title={message} container="card"/>);
 }}
 function DialogBridge({source,open}){const nodes=useRef([source]),scroll=useRef(null),full=source.classList.contains('workspace-dialog--full');useLayoutEffect(()=>{if(open&&scroll.current){scroll.current.scrollTop=0;const content=source.querySelector('.dialog-content');if(content)content.scrollTop=0;}},[open]);return <Dialog className={'itd-dialog'+(full?' itd-dialog--full':'')} isOpen={open} onOpenChange={value=>{if(!value)source.dispatchEvent(new Event('cancel',{cancelable:true}));}} width={full?'100vw':source.classList.contains('workspace-dialog--wide')?1080:source.classList.contains('workspace-dialog--settings')?620:source.classList.contains('workspace-dialog--compact')?460:840} maxHeight={full?'100dvh':'90dvh'} padding={0} purpose="form" aria-labelledby={source.getAttribute('aria-labelledby')} aria-describedby={source.getAttribute('aria-describedby')||undefined}><div className="dialog-scroll-content" ref={scroll}><NativeContent nodes={nodes.current} version={open}/></div></Dialog>;}
 function openDialog(source){
  let entry=dialogs.get(source);if(!entry){const anchor=document.createComment('workspace dialog'),host=document.createElement('div');source.before(anchor,host);entry={anchor,host};dialogs.set(source,entry);source.classList.add('dialog-bridge-source');source.setAttribute('role','presentation');source.setAttribute('aria-modal','false');}
  source.setAttribute('open','');mount(entry.host,<DialogBridge source={source} open/>);flush();
 }
 function closeDialog(source){const entry=dialogs.get(source);if(!entry)return false;source.removeAttribute('open');entry.anchor.after(source);mount(entry.host,<DialogBridge source={source} open={false}/>);source.dispatchEvent(new Event('close'));return true;}
 function setLoading(active,target=document.getElementById('content')){
  if(!target)return;let host=target.previousElementSibling;if(!host?.classList.contains('loading-skeleton')){host=document.createElement('div');host.className='loading-skeleton';host.setAttribute('role','status');host.setAttribute('aria-label','Загрузка');target.before(host);}
  host.hidden=!active;target.setAttribute('aria-busy',String(active));if(active)mount(host,<><Skeleton width="45%" height={24}/><Skeleton width="75%" height={16}/><Skeleton width="100%" height={80}/></>);
 }
 return {enhance(){enhanceDisclosures();enhanceCards();enhanceFields();enhanceProgress();enhanceLoading();enhanceToolbars();enhanceSections();enhanceLists();enhanceEmptyStates();enhanceBanners();},openDialog,closeDialog,setLoading};
}
