import React,{useEffect,useMemo,useRef,useState} from 'react';
import {AlertDialog,Button,Selector,TextInput,TextArea,SideNavItem,ChatMessageList,ChatMessage,ChatMessageBubble,ChatToolCalls,Markdown,ChatComposer} from '@astryxdesign/core';
import {createApiClient} from './api-v1.mjs';

function useApi(config){const latest=useRef(config);latest.current=config;return useMemo(()=>createApiClient({getToken:()=>latest.current?.getToken?.()||'',onSessionExpired:()=>latest.current?.onSessionExpired?.()}),[config?.userId,config?.workspaceId]);}
export function AssistantNavItem({config}){
  const api=useApi(config),[visible,setVisible]=useState(false);
  useEffect(()=>{let alive=true;const load=()=>{if(!config?.userId){setVisible(false);return;}api.json('/assistants').then(a=>{if(alive)setVisible(a.length>0);}).catch(()=>{if(alive)setVisible(false);});};load();document.addEventListener('itd:assistants-changed',load);return()=>{alive=false;document.removeEventListener('itd:assistants-changed',load);};},[api,config?.userId]);
  return visible?<SideNavItem label="Ассистент" title="Ассистент" icon="itd:assistant" data-assistant-open="" onClick={()=>document.dispatchEvent(new Event('itd:assistant-open'))}/>:null;
}

async function readSnapshots(response,onSnapshot,signal){
  if(!response.ok)throw Error('Чат недоступен');
  const reader=response.body.getReader(),decoder=new TextDecoder();let buffer='';
  try{while(!signal.aborted){const {value,done}=await reader.read();buffer+=decoder.decode(value||new Uint8Array(),{stream:!done});let split;while((split=buffer.indexOf('\n\n'))>=0){const frame=buffer.slice(0,split);buffer=buffer.slice(split+2);const data=frame.split('\n').find(l=>l.startsWith('data:'));if(data){const item=JSON.parse(data.slice(5));if(item.error)throw Error(item.error);onSnapshot(item);}}if(done)break;}}finally{reader.releaseLock();}
}

const statusLabels={running:'Формируется ответ',complete:'Сохранено',cancelled:'Отменено',interrupted:'Прервано',error:'Ответ не завершён'};
const missingResultLabels={cancelled:'Ответ отменён до получения результата',interrupted:'Ответ прерван до получения результата',error:'Ответ завершился ошибкой до получения результата'};

function ToolDetail({entry}){
  return <div className="assistant-tool-detail"><strong>Аргументы</strong><pre>{JSON.stringify(entry.call.arguments,null,2)}</pre>
    {entry.result&&<><strong>Результат</strong><pre>{JSON.stringify(entry.result,null,2)}</pre></>}</div>;
}

function toolCallItems(message){
  return message.tool_calls.map((entry,i)=>{
    const failed=Boolean(entry.result?.error);
    const status=entry.result?(failed?'error':'complete'):message.status==='running'?'running':'error';
    const errorMessage=failed?'Инструмент вернул ошибку':status==='error'?(missingResultLabels[message.status]||'Результат не сохранён'):undefined;
    return {key:String(i),name:entry.call.name,status,errorMessage,resultDetail:<ToolDetail entry={entry}/>};
  });
}

function PreviewLinks({calls}){
  const previews=calls.flatMap(({result})=>{
    const preview=result?.data;
    if(!preview?.dry_run||!preview.preview_id)return [];
    return <Button key={preview.preview_id} variant="secondary" label={'Предпросмотр: '+preview.title}
      onClick={event=>document.dispatchEvent(new CustomEvent('itd:write-preview-open',{
        detail:{projectId:preview.project_id,previewId:preview.preview_id,opener:event.currentTarget},
      }))}/>;
  });
  return previews.length?<div className="assistant-previews" role="group" aria-label="Предложения изменений">{previews}</div>:null;
}

function Message({message,editable}){
  return <ChatMessage sender={message.sender} name={message.sender==='user'?'Вы':'Ассистент'}><ChatMessageBubble>{message.sender==='assistant'
    ? <Markdown density="compact" headingLevelStart={3} isStreaming={message.status==='running'}>{message.text||'…'}</Markdown>
    : <><div className="assistant-text">{message.text}</div>{message.attachments?.map((file,index)=><details key={index} className="assistant-attachment"><summary>{file.name}</summary><pre className="assistant-text">{file.text}</pre></details>)}</>}</ChatMessageBubble>{editable&&<PreviewLinks calls={message.tool_calls}/>}
    {message.tool_calls.length>0&&<ChatToolCalls calls={toolCallItems(message)}/>}<small className={message.status==='error'?'assistant-status-error':undefined}>{statusLabels[message.status]}</small></ChatMessage>;
}

const blank={name:'',instruction:'',provider:'',model:'',allowed_tools:[],knowledge_bases:[],active:true,ocr_enabled:false,skill_path:'ai/skills/ai-technical-engineer/SKILL.md'};
function AssistantAdmin({api,onSaved}){
  const [model,setModel]=useState(null),[draft,setDraft]=useState(blank),[error,setError]=useState(''),[status,setStatus]=useState(''),[busy,setBusy]=useState(false),[confirmDelete,setConfirmDelete]=useState(false);
  const load=()=>api.json('/assistant/admin').then(setModel).catch(e=>setError(e.message));useEffect(()=>{load();},[api]);
  const field=(key,value)=>setDraft(d=>({...d,[key]:value}));
  async function save(){
    setBusy(true);setError('');setStatus('');
    try{
      const {skill_version,...data}=draft;
      const saved=await api.json('/assistant/config',data);
      setDraft(d=>({...d,id:saved.id}));
      await load();
      document.dispatchEvent(new Event('itd:assistants-changed'));
      onSaved();
      setStatus('Ассистент «'+draft.name+'» сохранён.');
    }catch(e){setError(e.message);}finally{setBusy(false);}
  }
  async function remove(){
    setBusy(true);setError('');setStatus('');
    try{
      const name=draft.name;
      await api.json('/assistant/config-delete',{id:draft.id});
      setConfirmDelete(false);setDraft({...blank});
      await load();
      document.dispatchEvent(new Event('itd:assistants-changed'));
      onSaved();
      setStatus('Ассистент «'+name+'» удалён.');
    }catch(e){setConfirmDelete(false);setError(e.message);}finally{setBusy(false);}
  }
  return <section aria-label="Настройка ассистентов" className="assistant-admin"><h3>Настройка ассистентов</h3><p>Выберите подключение и модель, задайте имя и инструкцию ассистента. Ключ хранится на сервере, после сохранения поле очищается. Подключение доступно сразу.</p>{model&&<><Selector label="Редактировать" value={String(draft.id||'new')} options={[{value:'new',label:'Новый ассистент'},...model.assistants.map(a=>({value:String(a.id),label:a.name}))]} onChange={v=>{setStatus('');setError('');setConfirmDelete(false);setDraft(v==='new'?{...blank}:{...model.assistants.find(a=>String(a.id)===v)});}}/><TextInput label="Название" value={draft.name} onChange={v=>field('name',v)}/>{model.providers.length?<Selector label="Провайдер" value={draft.provider} options={[...model.providers,...(draft.provider&&!model.providers.includes(draft.provider)?[draft.provider]:[])].map(v=>({value:v,label:v}))} onChange={v=>field('provider',v)}/>:<p role="status">Добавьте подключение на вкладке «Провайдеры».</p>}<TextInput label="Модель" value={draft.model} onChange={v=>field('model',v)}/><TextArea label="Инструкция" value={draft.instruction} onChange={v=>field('instruction',v)}/><p className="hint">Используется вся база знаний. Все инструменты подключены автоматически и работают в пределах прав пользователя.</p>{(model.skills?.length)?<Selector label="Навык" value={draft.skill_path} options={[...model.skills.map(f=>({value:'ai/skills/'+f+'/SKILL.md',label:f})),...(draft.skill_path&&!model.skills.some(f=>'ai/skills/'+f+'/SKILL.md'===draft.skill_path)?[{value:draft.skill_path,label:draft.skill_path}]:[])]} onChange={v=>field('skill_path',v)}/>:<TextInput label="Ссылка на навык" value={draft.skill_path} onChange={v=>field('skill_path',v)}/>}<p className="hint">Навык выбирается из папок каталога skills. Чат запоминает версию навыка при создании; после обновления навыков нужен новый чат.</p><Selector label="Доступность" value={draft.active?'true':'false'} options={[{value:'true',label:'Включён'},{value:'false',label:'Отключён'}]} onChange={v=>field('active',v==='true')}/><Selector label="Использовать для OCR" value={draft.ocr_enabled?'true':'false'} options={[{value:'true',label:'Да'},{value:'false',label:'Нет'}]} onChange={v=>field('ocr_enabled',v==='true')}/><p className="hint">Ассистент распознаёт реквизиты документов качества (номер, тип, наименование, начальная и конечная дата) при загрузке файла во входном контроле. Флаг доступен только одному ассистенту: сохранение с включённым OCR передаёт его этому ассистенту.</p><div className="assistant-thread-actions"><Button label="Сохранить ассистента" onClick={save} isDisabled={busy||!draft.name||!draft.model||!draft.provider}/>{draft.id&&<Button label="Удалить ассистента" variant="destructive" onClick={()=>setConfirmDelete(true)} isDisabled={busy}/>}</div>{status&&<p role="status">{status}</p>}</>}{error&&<p role="alert">{error}</p>}<AlertDialog isOpen={confirmDelete} onOpenChange={setConfirmDelete} title="Удалить ассистента?" description={'Ассистент «'+draft.name+'» и все его чаты будут удалены без возможности восстановления.'} cancelLabel="Отмена" actionLabel="Удалить" actionVariant="destructive" onAction={remove}/></section>;
}

export function AssistantSettings({config}){
  const api=useApi(config);
  return <AssistantAdmin api={api} onSaved={()=>{}}/>;
}

const fileFormats='.txt,.md,.csv,.tsv,.json,.pdf,.docx,.xlsx,.png,.jpg,.jpeg,.webp';
const emptyFiles=[];
function encodeFile(file){
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve({name:file.name,data:reader.result.split(',')[1]});
    reader.onerror=()=>reject(Error('Не удалось прочитать файл «'+file.name+'».'));
    reader.readAsDataURL(file);
  });
}

export function AssistantPanel({config}){
  const api=useApi(config),[open,setOpen]=useState(false),[assistants,setAssistants]=useState([]),[threads,setThreads]=useState([]),[aid,setAid]=useState(''),[tid,setTid]=useState(null),[history,setHistory]=useState(null),[drafts,setDrafts]=useState({}),[error,setError]=useState(''),[busy,setBusy]=useState(false),[revision,setRevision]=useState(0),[streamRetry,setStreamRetry]=useState(0),[renaming,setRenaming]=useState(null),[confirmDelete,setConfirmDelete]=useState(false);
  const scrollRef=useRef(null),nearBottom=useRef(true),closeRef=useRef(null),returnFocus=useRef(null),pending=useRef(null),latest=useRef(config),firstOpenRef=useRef(true);latest.current=config;
  const draftKey=String(tid||'new'),draft=drafts[draftKey]||'';
  const [fileDrafts,setFileDrafts]=useState({});
  const files=fileDrafts[draftKey]||emptyFiles,fileInput=useRef(null);
  function selectFiles(event){
    const selected=[...files,...event.target.files];
    event.target.value='';
    if(selected.length>4||selected.reduce((sum,f)=>sum+f.size,0)>16*1024*1024){
      setError('Можно прикрепить до четырёх файлов общим размером до 16 МиБ.');return;
    }
    setFileDrafts(d=>({...d,[draftKey]:selected}));setError('');
  }
  const setDraft=text=>setDrafts(d=>({...d,[draftKey]:text}));
  useEffect(()=>{const toggle=()=>setOpen(prev=>{if(!prev)returnFocus.current=document.activeElement;return!prev;});document.addEventListener('itd:assistant-open',toggle);return()=>document.removeEventListener('itd:assistant-open',toggle);},[]);
  const refresh=async()=>{const [a,t]=await Promise.all([api.json('/assistants'),api.json('/assistant/threads')]);setAssistants(a);setThreads(t);setAid(v=>a.some(item=>String(item.id)===v)?v:String(a[0]?.id||''));return{a,t};};
  useEffect(()=>{if(open){closeRef.current?.focus();refresh().then(({a,t})=>{if(!firstOpenRef.current)return;firstOpenRef.current=false;const saved=t.find(x=>a.some(item=>item.id===x.assistant_id)&&x.skill_current!==false);if(saved){setAid(String(saved.assistant_id));setTid(saved.id);setHistory(null);}}).catch(e=>setError(e.message));}},[open,api]);
  useEffect(()=>{if(!open)return;const focus=event=>{if(event.target.id==='login-dialog')closeRef.current?.focus();};document.addEventListener('close',focus,true);return()=>document.removeEventListener('close',focus,true);},[open]);
  useEffect(()=>{if(!open||!tid)return;let alive=true;api.json('/assistant/thread?thread_id='+tid).then(v=>{if(alive){setHistory(v);setAid(String(v.thread.assistant_id));}}).catch(e=>{if(alive)setError(e.message);});return()=>{alive=false;};},[tid,open,api,revision]);
  React.useLayoutEffect(()=>{if(nearBottom.current&&scrollRef.current)scrollRef.current.scrollTop=scrollRef.current.scrollHeight;},[history]);
  const running=history?.messages.find(m=>m.status==='running');
  useEffect(()=>{if(!open||!tid||!running)return;const controller=new AbortController();fetch('/api/v1/assistant/events?thread_id='+tid+'&message_id='+running.id,{headers:{'X-ITD-Token':latest.current.getToken()},signal:controller.signal}).then(async r=>{if(r.status===403)latest.current.onSessionExpired?.();await readSnapshots(r,m=>{const {thread_title,...message}=m;setHistory(h=>h?{...h,thread:typeof thread_title==='string'?{...h.thread,title:thread_title}:h.thread,messages:h.messages.map(old=>old.id===message.id?message:old)}:h);if(typeof thread_title==='string')setThreads(list=>list.map(t=>t.id===tid?{...t,title:thread_title}:t));},controller.signal);}).catch(()=>{if(!controller.signal.aborted)setError('Поток прерван. Повторите подключение или обновите чат.');});return()=>controller.abort();},[open,tid,running?.id,api,streamRetry]);
  function close(){setOpen(false);const target=returnFocus.current;if(window.matchMedia('(max-width:760px)').matches&&!target?.getClientRects().length)document.querySelector('[aria-label="Открыть навигацию"]')?.focus();else target?.focus();}
  function retryStream(){setError('');setStreamRetry(v=>v+1);}
  async function renameThread(){try{await api.json('/assistant/thread-title',{thread_id:tid,title:renaming});setRenaming(null);setError('');await refresh();setRevision(v=>v+1);}catch(e){setError(e.message);}}
  async function removeThread(){try{await api.json('/assistant/thread-delete',{thread_id:tid});setConfirmDelete(false);setTid(null);setHistory(null);setError('');await refresh();}catch(e){setError(e.message);}}
  function newChat(){if(busy||running)return;setTid(null);setHistory(null);setRenaming(null);setConfirmDelete(false);setError('');}
  async function send(text){
    if(busy||running)return;
    nearBottom.current=true;setBusy(true);setError('');
    let threadId=tid,created=null,removed=false;
    const originKey=draftKey;
    try{
      if(!threadId){
        if(!aid)throw Error('Выберите ассистента.');
        created=await api.json('/assistant/threads',{assistant_id:Number(aid),project_id:config.projectId||null,object_id:config.objectId||null});
        threadId=created.id;
        setThreads(list=>[created,...list.filter(item=>item.id!==created.id)]);
      }
      if(pending.current?.tid!==threadId||pending.current.text!==text||pending.current.files!==files){
        pending.current={tid:threadId,text,files,key:crypto.randomUUID()};
      }
      const attachments=await Promise.all(files.map(encodeFile));
      await api.json('/assistant/messages',{thread_id:threadId,text,attachments,request_key:pending.current.key});
      pending.current=null;
      setTid(threadId);
      setDrafts(d=>({...d,[originKey]:'',[String(threadId)]:''}));
      setFileDrafts(d=>({...d,[originKey]:emptyFiles,[String(threadId)]:emptyFiles}));
      setRevision(v=>v+1);
    }catch(e){
      if(created){
        try{await api.json('/assistant/thread-delete',{thread_id:created.id});removed=true;setThreads(list=>list.filter(item=>item.id!==created.id));}catch(_){}
      }
      if(removed){setTid(null);setHistory(null);}else if(created){setTid(threadId);}
      setDrafts(d=>({...d,[removed?'new':String(threadId||'new')]:text}));
      setError(e.message);
    }
    finally{setBusy(false);}
  }
  if(!open||!config?.userId)return null;
  const activeAssistant=assistants.find(a=>String(a.id)===aid),attached=Boolean(activeAssistant)&&(!history||history.thread.assistant_id===activeAssistant.id),stale=history?.thread.skill_current===false;
  const blocked=!assistants.length?'Доступных ассистентов нет.':history&&!attached?'Ассистент отключён или недоступен. Чат открыт только для чтения.':stale?'Навык этого чата обновлён. Создайте новый чат, чтобы продолжить.':!activeAssistant?'Выберите ассистента.':'';
  return <aside className="assistant-panel" aria-label="Ассистент" onKeyDown={e=>{if(e.key==='Escape'&&!e.defaultPrevented&&!e.target.closest?.('[role="listbox"],[role="menu"],[role="alertdialog"],[aria-expanded="true"]')){e.stopPropagation();close();}}}><header><h2>Ассистент</h2><Button ref={closeRef} label="Закрыть ассистента" variant="secondary" onClick={close}/></header><div className="assistant-panel-body" ref={scrollRef} onScroll={e=>{const n=e.currentTarget;nearBottom.current=n.scrollHeight-n.scrollTop-n.clientHeight<80;}}><p className="hint">{config.projectId?'Раздел'+(config.sectionCode?' '+config.sectionCode:'')+(config.projectLabel?' «'+config.projectLabel+'»':''):config.objectId?'Объект'+(config.objectName?' «'+config.objectName+'»':''):'Все объекты'}. Новый чат сохраняется после первого сообщения.</p><Selector label="Ассистент" value={aid} options={assistants.map(a=>({value:String(a.id),label:a.name}))} onChange={v=>{setAid(v);setTid(null);setHistory(null);}}/><Button label="Новый чат" onClick={newChat} isDisabled={busy||!aid}/>{threads.length>0?<Selector label="Сохранённые чаты" value={tid?String(tid):''} options={[{value:'',label:'Новый чат'},...threads.map(t=>({value:String(t.id),label:t.title+(t.skill_current===false?' (нужен новый чат)':'')}))]} onChange={v=>{if(!v){newChat();return;}setTid(Number(v));setHistory(null);setRenaming(null);setConfirmDelete(false);}}/>:<p className="hint">Сохранённых чатов пока нет.</p>}<div className="assistant-thread-actions"><Button variant="ghost" label="Обновить" onClick={()=>setRevision(v=>v+1)} isDisabled={!tid}/>{tid&&renaming===null&&<><Button variant="ghost" label="Переименовать" onClick={()=>setRenaming(history?.thread.title||'')} isDisabled={!history}/><Button variant="ghost" label="Удалить" onClick={()=>setConfirmDelete(true)} isDisabled={!history||Boolean(running)}/></>}</div>{renaming!==null&&<div className="assistant-rename"><TextInput label="Название чата" value={renaming} onChange={setRenaming}/><div className="assistant-thread-actions"><Button label="Сохранить название" onClick={renameThread} isDisabled={!renaming.trim()}/><Button variant="ghost" label="Отмена" onClick={()=>setRenaming(null)}/></div></div>}{!assistants.length&&<p>Доступных ассистентов нет.</p>}<ChatMessageList emptyState={<p>{tid?'Задайте первый вопрос ассистенту.':'Задайте первый вопрос. Чат сохранится после первого сообщения.'}</p>}>{history?.messages.map(m=><Message key={m.id} message={m} editable={config.role!=='viewer'}/>)}</ChatMessageList>{history&&<small>Навык: {history.thread.skill_path}. Версия навыка: {history.thread.skill_version.slice(0,12)}</small>}{error&&<div role="alert"><p>{error}</p>{running&&<Button variant="secondary" label="Повторить подключение" onClick={retryStream}/>}</div>}</div><div className="assistant-composer">{blocked&&<p className="hint" role="status">{blocked}</p>}<input ref={fileInput} type="file" hidden multiple accept={fileFormats} onChange={selectFiles}/>
    <ChatComposer footerActions={<Button label="Прикрепить файлы" variant="ghost" size="sm" onClick={()=>fileInput.current?.click()} isDisabled={!attached||busy||!!running}/>}
      drawer={files.length>0&&<ul aria-label="Вложения">{files.map((file,index)=><li key={index}>{file.name} <Button variant="ghost" size="sm" label="Убрать" aria-label={'Убрать '+file.name} isDisabled={busy} onClick={()=>setFileDrafts(d=>({...d,[draftKey]:files.filter((_,i)=>i!==index)}))}/></li>)}</ul>}
      sendButton={files.length>0&&!draft.trim()&&!running?<Button label="Отправить" isDisabled={!attached||busy} onClick={()=>send('')}/>:undefined}
      value={draft} onChange={setDraft} onSubmit={send} placeholder="Вопрос ассистенту…" isDisabled={Boolean(blocked)||!attached||busy} isStopShown={!!running} onStop={()=>api.json('/assistant/cancel',{thread_id:tid}).catch(e=>setError(e.message))}/></div><AlertDialog isOpen={confirmDelete} onOpenChange={setConfirmDelete} title="Удалить чат?" description="Сообщения этого чата будут удалены без возможности восстановления." cancelLabel="Отмена" actionLabel="Удалить" actionVariant="destructive" onAction={removeThread}/></aside>;
}
