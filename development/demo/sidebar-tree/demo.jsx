import React,{useState} from 'react';
import {createRoot} from 'react-dom/client';
import {Theme} from '@astryxdesign/core/theme';
import {neutralTheme} from '@astryxdesign/theme-neutral/built';
import {InternationalizationProvider} from '@astryxdesign/core/i18n';
import {AppShell,TopNav,TopNavHeading,SideNav,SideNavItem,SideNavSection,Button,TabList,Tab,Badge} from '@astryxdesign/core';
import ru from '@astryxdesign/core/locales/ru-RU.json';
import {navIcon} from '../../../app/frontend/src/icons.jsx';

import '@astryxdesign/core/reset.css';
import '@astryxdesign/core/astryx.css';
import '@astryxdesign/theme-neutral/theme.css';
import './styles.css';

const SECTIONS=[
 {id:'eom',code:'ЭОМ',name:'Электроснабжение и электрооборудование'},
 {id:'ar',code:'АР',name:'Архитектурные решения'},
 {id:'vk',code:'ВК',name:'Водоснабжение и водоотведение'},
 {id:'ov',code:'ОВ',name:'Отопление, вентиляция и кондиционирование'},
 {id:'ss',code:'СС',name:'Системы связи и сигнализации'},
];

const VIEWS={
 overview:{title:'Обзор',text:'Сводка по объекту: сроки, готовность комплектов и ближайшие действия.'},
 object:{title:'Объект',text:'Реквизиты объекта, разрешительная документация и сроки работ.'},
 rd:{title:'Разделы РД',text:'Перечень разделов рабочей документации и файлы, по которым ведётся ИД.'},
 participants:{title:'Участники',text:'Организации, их роли и уполномоченные представители.'},
 resources:{title:'Ресурсы',text:'Материалы, изделия и оборудование, применяемые на объекте.'},
 registry:{title:'Реестр ИД',text:'Исполнительная документация: акты, схемы и приложения, собранные в комплекты.'},
 schemes:{title:'Схемы',text:'Исполнительные схемы и их привязка к разделам и работам.'},
 templates:{title:'Шаблоны',text:'Формы документов и правила их заполнения для выбранного комплекта.'},
 check:{title:'Проверка',text:'Проверка комплектности, подписей и нормативных оснований перед сдачей.'},
 'package-sets':{title:'Комплекты',text:'Сформированные комплекты ИД и передачи документов.'},
 journal:{title:'ЖВК',text:'Журнал входного контроля: поступившие материалы и результаты проверки.'},
 ojr:{title:'ОЖР',text:'Общий журнал работ: разделы, записи и подписи.'},
 documents:{title:'Основные документы',text:'Основные документы раздела и их состояние.'},
 delivery:{title:'Сдача',text:'Передача документов и замечания.'},
 cable:{title:'Журнал сварочных работ',text:'Сварочные работы, стыки и результаты контроля.'},
 incoming:{title:'Журнал входного контроля',text:'Поступившие материалы и результаты входного контроля.'},
 work:{title:'Работы',text:'Выполненные работы, объёмы и основания.'},
 tasks:{title:'Задачи',text:'Очередь действий по объекту, включая просроченные.'},
 remarks:{title:'Замечания',text:'Замечания участников строительства и сроки их устранения.'},
 assistant:{title:'Помощник',text:'Диалог с ассистентом в контексте выбранного объекта и раздела.'},
};

const FLAT=[
 ['overview','Обзор','home'],
 ['object','Объект','building'],
 ['rd','Разделы','file'],
 ['participants','Участники','user'],
 ['resources','Ресурсы','bricks'],
 ['registry','Исполнительная документация','list'],
 ['ojr','Журналы','journal'],
 ['tasks','Задачи','check'],
 ['remarks','Замечания','alert'],
];

const DOC_VIEWS=[['package-sets','Комплекты'],['registry','Реестр документации'],['documents','Основные документы'],['delivery','Сдача'],['schemes','Схемы'],['templates','Шаблоны документов']];
const JOURNAL_VIEWS=[['ojr','Общий журнал'],['journal','Входной контроль'],['cable','Прокладка кабеля']];

const NOTES={
 flat:'Сейчас в приложении так: плоский список из девяти пунктов. Документация, журналы и разделы РД живут в одном ряду, иерархии нет.',
 groups:'Вариант «Группы»: «Разделы РД» — одна кнопка, а редкие пункты убраны в сворачиваемые «Документация» и «Журналы». Журналы названы полностью: «Общий журнал», «Входной контроль», «Прокладка кабеля».',
};

function BadgeCount({value,variant}){return <Badge label={value} variant={variant}/>;}

function App(){
 const [variant,setVariant]=useState('groups');
 const [mode,setMode]=useState('light');
 const [selection,setSelection]=useState({view:'overview',section:null});
 const select=(view,section=null)=>setSelection({view,section});
 const section=SECTIONS.find(item=>item.id===selection.section);
 const meta=VIEWS[selection.view]||VIEWS.overview;
 const is=(view,sectionId=null)=>selection.view===view&&(sectionId?selection.section===sectionId:!selection.section);
 const isFlat=(key)=>key==='registry'?['registry','schemes','templates','check','package-sets'].includes(selection.view):key==='ojr'?['journal','cable','incoming','work'].includes(selection.view):selection.view===key;

 const rail=<SideNav key={variant} className="demo-nav" aria-label="Рабочее пространство" collapsible resizable={{defaultWidth:244,minWidth:176,maxWidth:340,autoSaveId:'itd.demo.nav'}} footer={<div className="demo-nav-footer">Демо · статические данные</div>}>
  {variant==='flat'&&<>
   <SideNavSection title="Объект">
    {FLAT.map(([key,label,icon])=><SideNavItem key={key} label={label} title={label} icon={navIcon(icon)} isSelected={isFlat(key)} onClick={()=>select(key)}/>)}
   </SideNavSection>
   <SideNavSection title="Инструменты">
    <SideNavItem label="Помощник" icon={navIcon('assistant')} isSelected={is('assistant')} onClick={()=>select('assistant')}/>
   </SideNavSection>
  </>}
  {variant==='groups'&&<>
   <SideNavSection title="Объект">
    <SideNavItem label="Обзор" icon={navIcon('home')} isSelected={is('overview')} onClick={()=>select('overview')}/>
    <SideNavItem label="Объект" icon={navIcon('building')} isSelected={is('object')} onClick={()=>select('object')}/>
    <SideNavItem label="Разделы РД" icon={navIcon('file')} isSelected={is('rd')} onClick={()=>select('rd')}/>
    <SideNavItem label="Участники" icon={navIcon('user')} isSelected={is('participants')} onClick={()=>select('participants')}/>
    <SideNavItem label="Ресурсы" icon={navIcon('bricks')} isSelected={is('resources')} onClick={()=>select('resources')}/>
   </SideNavSection>
   <SideNavSection title="Работа">
    <SideNavItem label="Документация" title="Исполнительная документация" icon={navIcon('list')} collapsible={{defaultIsCollapsed:true}}>
     {DOC_VIEWS.map(([view,label])=><SideNavItem key={view} label={label} isSelected={is(view)} onClick={()=>select(view)}/>)}
    </SideNavItem>
    <SideNavItem label="Журналы" icon={navIcon('journal')} collapsible={{defaultIsCollapsed:true}}>
     {JOURNAL_VIEWS.map(([view,label])=><SideNavItem key={view} label={label} isSelected={is(view)} onClick={()=>select(view)}/>)}
    </SideNavItem>
    <SideNavItem label="Задачи" icon={navIcon('check')} endContent={<BadgeCount value="3" variant="warning"/>} isSelected={is('tasks')} onClick={()=>select('tasks')}/>
    <SideNavItem label="Замечания" icon={navIcon('alert')} endContent={<BadgeCount value="2" variant="error"/>} isSelected={is('remarks')} onClick={()=>select('remarks')}/>
   </SideNavSection>
   <SideNavSection title="Инструменты">
    <SideNavItem label="Помощник" icon={navIcon('assistant')} isSelected={is('assistant')} onClick={()=>select('assistant')}/>
   </SideNavSection>
  </>}
 </SideNav>;

 return <Theme theme={neutralTheme} mode={mode}>
  <div className="demo-app">
   <AppShell variant="section" contentPadding={0} mobileNav={{breakpoint:'md'}}
    topNav={<TopNav label="Демонстрация меню" heading={<TopNavHeading heading="АСУПС · демо меню"/>}
     centerContent={<TabList value={variant} onChange={setVariant} size="sm" aria-label="Вариант меню">
      <Tab value="flat" label="Сейчас"/>
      <Tab value="groups" label="Группы"/>
     </TabList>}
     endContent={<div className="demo-header-actions"><Button label={mode==='dark'?'Светлая тема':'Тёмная тема'} variant="ghost" onClick={()=>setMode(mode==='dark'?'light':'dark')}/></div>}/>}
    sideNav={rail}>
    <div className="demo-content">
     <p className="demo-kicker">Демонстрация · вне рабочей базы · ничего не сохраняется</p>
     <h1>{section?`${section.code} · ${meta.title}`:meta.title}</h1>
     <p className="demo-crumb">{section?`Объект / Разделы РД / ${section.code} / ${meta.title}`:`Рабочее пространство / ${meta.title}`}</p>
     <p className="demo-lead">{meta.text}</p>
     {section&&<p className="demo-section-name">Раздел: {section.code} «{section.name}»</p>}

     <div className="demo-callout"><strong>Что показано.</strong> {NOTES[variant]}</div>

     <div className="demo-card">
      <h2>На что посмотреть</h2>
      <ul>
       <li>Раскройте «Документацию» и «Журналы» — вложенные строки идут с отступом.</li>
       <li>Сверните рейл кнопкой в его шапке: у пунктов с детьми появится флайаут.</li>
       <li>Потяните правый край рейла — он изменяет ширину и запоминает её.</li>
       <li>Сузьте окно меньше 768 px — меню станет выдвижной панелью.</li>
       <li>Нажмите пункт меню — заголовок и хлебные крошки справа обновятся.</li>
      </ul>
     </div>

     <div className="demo-card demo-card--muted">
      <h2>Контекст решения</h2>
      <p>Группы построены на штатных <code>SideNavItem</code> с <code>children</code> и <code>collapsible</code>: без самописных компонентов, с клавиатурой, выделением и мобильным drawer. Данные здесь статические; приложение использует настоящие разделы и права.</p>
     </div>

     <p className="demo-foot">Astryx 0.7.15 · тема Neutral · пример не подключён к маршрутам и БД приложения</p>
    </div>
   </AppShell>
  </div>
 </Theme>;
}

createRoot(document.getElementById('root')).render(<InternationalizationProvider locale="ru-RU" messages={{'ru-RU':ru}}><App/></InternationalizationProvider>);
