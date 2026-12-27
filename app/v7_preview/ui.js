'use strict';
const $ = selector => document.querySelector(selector);
const {events,initial,cases,snapshot} = JSON.parse($('#data').textContent);
const main = $('#main'), sheet = $('#sheet');
const icons = {
  home:'M3 10 12 3l9 7v10a1 1 0 0 1-1 1h-5V14H9v7H4a1 1 0 0 1-1-1Z',
  moves:'M4 8h16l-4-4M20 16H4l4 4', up:'M6 18 18 6M7 6h11v11',
  trend:'M3 18 9 11l4 4 8-10M14 5h7v7',
  bank:'M3 9h18L12 3 3 9Zm3 3v6m6-6v6m6-6v6M3 21h18',
  plus:'M5 12h14M12 5v14', close:'M6 6l12 12M18 6 6 18',
  right:'m9 6 6 6-6 6', arrow:'M4 12h16m-6-6 6 6-6 6', check:'m4 12 5 5L20 6',
  edit:'M15 5l4 4M4 20l5-1L21 7 17 3 5 15Z',
  joint:'M9 12a4 4 0 1 0 0-8 4 4 0 1 0 0 8Zm-7 8v-1a7 5 0 0 1 14 0v1m0-16a4 4 0 0 1 0 8m2 3q4 1 4 5',
  second:'M3 5h18v14H3ZM3 10h18M6 15h4', housing:'M4 21V8l8-5 8 5v13H4Zm5 0v-8h6v8',
  safety:'M12 2 4 5v6q0 7 8 11 8-4 8-11V5Zm-4 10 3 3 5-6',
  project:'M12 21V11M4 21h16M12 16Q2 16 3 7q9 0 9 9Zm0-4Q12 2 21 3q1 9-9 9Z',
  tax:'M5 3h14v18l-3-2-4 2-4-2-3 2ZM9 8h6m-6 5h4',
  phone:'M6 2h12v20H6Zm5 16h2', income:'M18 6 6 18M6 7v11h11',
  bag:'M4 7h16l1 14H3ZM8 9V6a4 4 0 0 1 8 0v3',
  info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v5m0-9v.5',
  calendar:'M4 6h16v15H4ZM8 3v5m8-5v5M4 11h16',
  warn:'M12 3 2 21h20ZM12 10v4m0 3v.2',
};
function icon(name, size=21) {
  return `<svg width="${size}" height="${size}" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[name]}"/></svg>`;
}
const screens = [['accueil','Accueil','home'],['mouvements','Mouvements','moves'],
                 ['prevoir','Prévoir','trend'],['comptes','Comptes','bank']];
const fresh = () => ({opening:340000, paid:[], living:0, extra:0, quality:'ready'});
let state=fresh(), view=initial, tab='upcoming', page, timer, busy=false, trigger;
const money = v => ((v===0?0:v)/100).toLocaleString('fr-FR',{style:'currency',currency:'EUR',
  minimumFractionDigits:v%100?2:0,maximumFractionDigits:2}).replace('-', '−');
const localView=snapshot?.private===true;
const dayLabel = n => localView?snapshot.dates[n-1]:snapshot?(n===1?'J0':'J+'+(n-1)):(n===1?'1er':n)+' janv.';
const monthEnd = snapshot?'Fin du mois':'Fin janvier';
const horizon = () => dayLabel(1)+' au '+dayLabel(view.curve.length);
const monthLabel = () => snapshot?'Fin du mois · '+dayLabel(view.monthDays):'Fin janvier estimée';
const kind = {transfer:'Virement',saving:'Épargne',commitment:'Charge',salary:'Revenu',variable:'Vie courante',extra:'Hors budget'};
const pending = () => events.filter(([id])=>!state.paid.includes(id));
const total = rows => rows.reduce((v,r)=>v+r[4],0);
const amount = v => `<strong class="money ${v>0?'positive':''}">${v>0?'+':''}${money(v)}</strong>`;
const button = (action,text,cls='primary') => `<button class="${cls}" data-action="${action}">${text}</button>`;
const line = (label,value,cls='') => `<div class="line ${cls}"><span>${label}</span><strong>${value}</strong></div>`;
const isBlocked = () => view.status!=='available';
const title = text => localView?
  `<div class="heading"><h1>${text}</h1><span>Lecture seule</span></div>
   <div class="masked">Solde saisi le ${snapshot.asOf} · Prévision jusqu'au ${dayLabel(view.curve.length)}
   <br>Échéances vérifiées manuellement. Revenus conditionnels.</div>` : snapshot?
  `<div class="heading"><h1>${text}</h1><span>Lecture seule</span></div>
   <div class="masked">Données fictives · ${dayLabel(1)} à ${dayLabel(view.curve.length)} · Clôture à ${dayLabel(view.monthDays)}<br>Les montants transformés ne reflètent pas ton compte.
   ${snapshot.stale?'<br>Solde de la copie périmé. Observation simulée.':''}
   ${snapshot.reviewed?'<br>Échéance manuelle revue pour cet essai.':''}</div>` : `<div class="heading"><h1>${text}</h1><span>${icon('calendar',17)}1er janvier 2027</span></div>`;
if(snapshot){
  document.body.classList.add('readonly');
  $('.tools').innerHTML=localView?button('lock','Fermer la vue','soft'):
    button('source',icon('info',17)+'Copie fictive','soft');
}else{
  $('#setup').innerHTML=icon('edit');
$('#examples').innerHTML='<i></i>Démo'+icon('right',14);
}
$('#nav').innerHTML=screens.map(([key,label,id],i)=>
  (!snapshot&&i===2?'<button class="add" data-action="add" aria-label="Ajouter une dépense">'+icon('plus',24)+'</button>':'')+
  `<a href="#${key}">${icon(id)}<span>${label}</span></a>`).join('');

function notice(text) {
  clearTimeout(timer);
  $('#feedback').textContent=text;
  timer=setTimeout(()=>$('#feedback').textContent='',3200);
}
function blocked() {
  const stale=view.status==='stale_balance';
  return `<section class="card locked"><span class="badge warning">${icon('warn',17)}À vérifier</span>
    <h2>Calcul en attente</h2><p>${stale?
    'Le dernier solde date du 12 décembre. Actualise-le pour recalculer le plafond et la prévision.':
    "Le calendrier de janvier est incomplet. Vérifie les échéances du mois avant de simuler un achat."}</p>
    ${button(stale?'balance':'gap',stale?'Actualiser le solde':'Vérifier le calendrier')}</section>`;
}
function hero() {
  const waves=Array.from({length:26},(_,i)=>`<path d="M${-25+i*7} 290 C${160+i*5} ${60-i*5} ${230+i*6} ${365-i*5} 500 ${-5-i*7}"/>`).join('');
  return `<section class="hero"><svg aria-hidden="true" viewBox="0 0 480 255" preserveAspectRatio="none">${waves}</svg>
    <div class="hero-label">${icon('bag',19)}${snapshot&&!localView?'Plafond fictif':'Disponible pour un achat'}</div>
    <div class="big${view.extra>=10000000?' long':''}" id="cap">${money(view.extra)}</div>
    <p>${view.margin<0?"Il manque "+money(-view.margin)+" pour préserver ta réserve sans revenu futur.":"Après les sorties prévues, hors revenus à venir."}</p>
    <div class="actions">${button('simulate',icon('up',18)+'Tester un achat','white')}
    ${button('breakdown','Voir le calcul'+icon('right',16),'plain')}</div></section>`;
}
function balanceCard() {
  return `<section class="card account"><span class="tile blue">${icon('bank')}</span>
  <div><small>${snapshot&&!localView?'Compte simulé':'Compte courant'}</small><strong>${view.status==='stale_balance'?'Solde à vérifier':money(view.balance??state.opening)}</strong></div>
  ${snapshot?button('source','Origine','soft'):button('balance',icon('edit',17)+'Actualiser','soft')}</section>`;
}
function risk() {
  if(isBlocked())return '';
  if(view.overdraft)return button('risk',icon('warn')+'<span>Risque de découvert le '+dayLabel(view.overdraft)+'</span>'+icon('right',16),'risk');
  if(view.below)return button('risk',icon('info')+'<span>Réserve entamée dès le '+dayLabel(view.below)+'</span>'+icon('right',16),'risk');
  return '';
}
function listRow(row, done=false) {
  const [id,label,type,day,v]=row;
  return `<button class="row" data-action="item-${id}">
    <span class="tile ${type}">${icon(done?'check':icons[id]?id:'bag')}</span>
    <span class="descriptor"><b>${label}</b><small>${done?'1er janv.':dayLabel(day)} · ${snapshot?row[5]+(row[6]?' · retard':''):kind[type]}</small></span>
    ${amount(v)}${icon('right',16)}</button>`;
}
const rows = (items,done=false) => items.map(e=>listRow(e,done)).join('') || '<p class="empty">Aucun mouvement dans cette liste.</p>';
function extras() {
  return [['living','Dépense courante','variable',1,-state.living],['extra','Achat supplémentaire','extra',1,-state.extra]].filter(e=>e[4]);
}
function upcoming(){
  const due=pending().filter(e=>e[4]<0);
  const rest=due.slice(5);
  const more=rest.length?`<details><summary>
    <span>${rest.length===1?'1 autre sortie':rest.length+' autres sorties'}</span>
    <strong>${money(total(rest))}</strong>${icon('right',16)}
    </summary>${rows(rest)}</details>`:'';
  return `<section class="card upcoming"><div class="paneltitle"><h2>Prochaines sorties</h2>
  <a href="#mouvements" data-action="all">Tout voir ${icon('arrow',15)}</a></div>
  ${rows(due.slice(0,5))}${more}
  <div class="foot"><span>${snapshot?'Sorties sur la période':state.quality==='gap'?'Sorties connues':'À payer en janvier'}</span><strong>${money(-total(due)||0)}</strong></div></section>`;
}
function reading(day){
  const before=view.before[day-1], close=view.curve[day-1];
  return dayLabel(day)+' · '+(close!==before?'Avant crédit '+money(before)+' · ':'')+'Clôture '+money(close);
}
function chart(){
  const count=view.curve.length;
  const ticks=snapshot?[0,1,2,3,4].map(i=>1+Math.round(i*(count-1)/4)):[1,8,15,22,31];
  const W=600, H=172, vals=[...view.curve,...view.before,0,view.reserve],
    max=Math.max(...vals), min=Math.min(...vals), x=i=>8+i*(W-16)/(count-1),
    y=v=>10+(max-v)*(H-20)/Math.max(1,max-min);
  let d='M'+x(0)+' '+y(view.before[0]);
  for(let i=0;i<count;i++)d+=' L'+x(i)+' '+y(view.before[i])+' V'+y(view.curve[i]);
  const lx=x(view.lowDay-1),ly=y(view.low);
  return `<section class="card chart"><div class="paneltitle"><h2>Trajectoire du solde</h2>
      ${button('forecast',icon('info',19)+'<span class="sr">Comprendre la trajectoire</span>','icon')}</div>
    <div class="stats"><div><small>${monthLabel()}</small><strong id="closing">${money(view.closing)}</strong></div>
    <div><small>Point bas · ${dayLabel(view.lowDay)}</small><strong class="${view.low<0?'negative':''}">${money(view.low)}</strong></div></div>
    <small class="assumption">${snapshot?'Entrées conditionnelles':pending().some(e=>e[0]==='income')?"Si le salaire arrive le 28 janvier":"Salaire déjà crédité"} · ${snapshot?money(snapshot.dayBudget):'15 €'} par jour</small>
    <div class="plot">
      <svg viewBox="0 0 600 172" preserveAspectRatio="none" aria-hidden="true">
        <defs><linearGradient id="wash" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#7162fa" stop-opacity=".29"/><stop offset="1" stop-color="#7162fa" stop-opacity=".02"/></linearGradient></defs>
        ${[20,78,136].map(a=>'<path stroke="#eaeaf2" stroke-dasharray="4 5" d="M8 '+a+'H592"/>').join('')}
        <path d="${d} V172 H8 Z" fill="url(#wash)"/>
        <path d="M8 ${y(view.reserve)}H592" stroke="#958dba" stroke-dasharray="5 5"/>
        <path d="${d}" stroke="#5949db" stroke-width="2.6" vector-effect="non-scaling-stroke" fill="none" stroke-linejoin="round" stroke-linecap="round"/>
      </svg>
      <span class="dot" style="left:${lx/6}%;top:${ly/H*100}%"></span>
      <input type="range" min="1" max="${count}" value="${view.lowDay}" aria-label="Consulter le solde par jour" aria-valuetext="${reading(view.lowDay)}"/>
    </div>
    <div class="axis">${ticks.map(n=>'<span>'+dayLabel(n)+'</span>').join('')}</div>
    <div id="reading"><span class="dash"></span>Réserve de ${money(view.reserve)}<span class="separator">·</span> Glisse sur la courbe</div>
    </section>`;
}
function home(){
  return title("Vue d'ensemble")+`<div class="layout"><div class="stack">${isBlocked()?blocked():hero()+risk()+chart()}</div>
    <div class="stack">${balanceCard()+upcoming()}</div></div>`;
}

function movements(){
  if(snapshot)return title('Mouvements')+`<section class="card narrow">
    <h2>Flux prévus · ${events.length}</h2><p>Les opérations passées sont déjà dans le solde de départ. Le budget quotidien est affiché séparément.</p>
    ${rows(events)}</section>`;
  const done=tab==='past', list=done?[...extras(),...events.filter(e=>state.paid.includes(e[0]))]:pending();
  return title('Mouvements')+`<section class="card narrow">
    <div class="switch">${button('upcoming','À venir · '+pending().length,done?'':'active')}
    ${button('past','Passés · '+(state.paid.length+extras().length),done?'active':'')}</div>
    ${rows(list,done)}</section>`;
}
function plan(){
  return title('Prévoir')+(isBlocked()?blocked():risk()+`<div class="layout"><div class="stack">${chart()}
    <section class="card"><h2>Tester une dépense</h2><p>Vérifie son effet sur la réserve et le point bas du mois.</p>
    ${button('simulate','Tester un achat '+icon('arrow',17))}</section></div>
    <div class="stack"><section class="card"><h2>${snapshot?monthLabel():"Scénario de janvier"}</h2>
    ${line(snapshot&&!localView?'Solde fictif à J0':'Solde actuel',money(view.balance))+line('Débits à venir',money(-view.monthDue))+line('Vie courante',money(-view.monthLiving))}
    ${line('Sans revenu futur',money(view.without),'strong')+line('Entrées attendues',money(view.closing-view.without))}
    ${line('Clôture estimée',money(view.closing),'total')}
    <p>Les revenus à venir restent incertains. Ils sont exclus du plafond d'achat.</p></section>
    <section class="card"><h2>${snapshot?'Entrées du mois':'Revenus attendus'}</h2>${rows(pending().filter(e=>e[4]>0&&e[3]<=view.monthDays))}</section></div></div>`);
}
function accounts(){
  const transfers=events.filter(e=>e[4]<0&&['transfer','saving','investment'].includes(e[2]));
  return title('Comptes')+`<div class="layout"><div class="stack">${balanceCard()}
    ${isBlocked()?blocked():`<section class="card"><h2>Sur le compte payeur</h2>${line('Reste avant vie courante',money(view.remaining))}
    ${line('Moyenne quotidienne',money(view.daily))+line('Réserve protégée',money(view.reserve))}
    ${button('breakdown','Voir le calcul '+icon('right',17),'soft')}</section>`}</div>
    <section class="card"><h2>Virements et épargne</h2>
    <p>${snapshot?'Sorties réservées sur toute la période. Les comptes destinataires sont exclus.':'Confirme un départ du compte courant pour retirer la réservation correspondante.'}</p>
    ${transfers.map(e=>listRow(e,state.paid.includes(e[0]))).join('')}
    ${line('Encore à transférer',money(-total(transfers.filter(e=>!state.paid.includes(e[0])))||0),'total')}</section></div>`;
}
function paint(){
  const hash=location.hash.slice(1);
  page=screens.some(r=>r[0]===hash)?hash:'accueil';
  document.querySelectorAll('nav a').forEach(a=>{
    if(a.hash==='#'+page)a.setAttribute('aria-current','page');
    else a.removeAttribute('aria-current');
  });
  main.innerHTML=({accueil:home,mouvements:movements,prevoir:plan,comptes:accounts})[page]();
  document.title='Flow · '+screens.find(r=>r[0]===page)[1]+(localView?' · Lecture privée':snapshot?' · Copie fictive':' · Démo V7');
}
function navigate(){
  if(sheet.open)sheet.close();
  paint();window.scrollTo(0,0);main.focus({preventScroll:true});
}
window.addEventListener('hashchange',navigate);
function show(label,body) {
  if(!sheet.open)trigger=document.activeElement;
  sheet.innerHTML=`<div class="sheethead"><h2 id="modal-title">${label}</h2>
  ${button('close',icon('close')+'<span class="sr">Fermer</span>','icon')}</div>
  ${body}<div id="error" role="alert"></div>`;
  if(!sheet.open)sheet.showModal();
  const field=sheet.querySelector('input,select');
  // Keep the presets visible on touch devices until the user asks for the keyboard.
  const touch=typeof matchMedia==='function'&&matchMedia('(pointer:coarse)').matches;
  const target=(!touch&&field)||sheet.querySelector('button');
  target.focus({preventScroll:true});
  if(target===field&&field?.select)field.select();
  sheet.scrollTop=0;
}
sheet.addEventListener('close',()=>{
  if(trigger?.isConnected)trigger.focus({preventScroll:true});
  else main.focus({preventScroll:true});
});
sheet.addEventListener('click',e=>{
  if(e.target!==sheet)return;
  const r=sheet.getBoundingClientRect();
  if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)sheet.close();
});
function breakdown(){
  if(isBlocked())return;
  show('Calcul du plafond',`<p>${localView?'Compte suivi · Du '+horizon():snapshot?'Compte simulé · Du '+horizon():'Compte courant · Du 1er au 31 janvier inclus'}</p>
  ${line(snapshot&&!localView?'Solde fictif à J0':'Solde observé',money(view.balance))}
  ${(snapshot?['commitment','transfer','saving','investment']:['commitment','transfer','saving']).map(type=>line(({commitment:'Charges à venir',transfer:'Virements',saving:'Épargne',investment:'Investissements'})[type],money(total(pending().filter(e=>e[2]===type&&e[4]<0))))).join('')}
  ${line('Réserve protégée',money(-view.reserve))}
  ${line('Reste avant vie courante',money(view.remaining),'strong')}
  ${line('Vie courante restante',money(-view.living))}
  ${line('Disponible pour un achat',money(view.extra),'total')}
  <p>Budget de ${snapshot?money(snapshot.dayBudget):'15 €'} par jour, diminué des dépenses courantes déjà saisies aujourd'hui. Les revenus à venir sont exclus.</p>
  ${view.margin<0?line('Manque à couvrir',money(-view.margin),'negative'):''}
  ${button('simulate','Tester un achat')}`);
}
function readCents(text,allowMinus=false){
  const m=/^(-?)([0-9]{1,6})(?:[,.]([0-9]{1,2}))?$/.exec(text.trim());
  if(!m||(!allowMinus&&m[1]))return null;
  return (m[1]?-1:1)*(Number(m[2])*100+Number((m[3]||'').padEnd(2,'0')));
}
function field(name,label,value=''){
  return `<label class="field">${label}<span><input name="${name}" inputmode="decimal" placeholder="0,00" autocomplete="off" maxlength="10" value="${value}" required> €</span></label>`;
}
function simulate(){
  if(isBlocked())return;
  show('Tester un achat',`<p>Simulation sans enregistrement. L'achat serait débité ${snapshot&&!localView?'à J0':"aujourd'hui"}.</p>
    <form id="simulation">${field('sum',"Montant de l'achat")}<div class="choices">
    ${[50,100,200,400].map(v=>'<button type="button" class="soft" data-action="pick-'+v+'">'+v+' €</button>').join('')}</div>
    <div id="impact" aria-live="polite"></div><button class="primary">Terminer</button></form>`);
}
function impact(){
  const v=readCents($('#simulation').elements.sum.value);
  const target=$('#impact');
  if(v===null||v<=0){target.textContent='Saisis un montant positif avec deux décimales au maximum.';return;}
  const slack=view.margin-v;
  const firstNegative=view.before.findIndex(balance=>balance<v);
  const warning=firstNegative<0?'':line('Premier découvert après achat',dayLabel(firstNegative+1),'negative');
  target.innerHTML=`<div class="result ${slack<0?'short':''}">${slack<0?'Manque pour protéger la réserve':'Marge après achat'}<strong>${money(Math.abs(slack))}</strong>
    Réserve de ${money(view.reserve)} · Hors revenus futurs</div>
  ${line(monthEnd+' sans revenu futur',money(view.without-v))+line(monthEnd+' estimée',money(view.closing-v))}
  ${line('Point bas le '+dayLabel(view.lowDay),money(view.low-v),view.low<v?'negative':'')+warning}`;
}
function editBalance(){
  const choices=cases?`<label class="field">Solde initial fictif<select name="opening">
    ${[340000,260000].map(v=>'<option value="'+v+'" '+(v===state.opening?'selected':'')+'>'+money(v)+'</option>').join('')}</select></label>`:
    field('opening','Solde initial fictif',String(state.opening/100).replace('.',','));
  show('Actualiser le solde',`<p>Solde fictif du 1er janvier avant les opérations de la démo. Les débits et crédits confirmés seront appliqués une seule fois.</p>
    <form id="balance">${choices}<button class="primary">Confirmer le solde</button></form>`);
}
function addExpense(){
  if(isBlocked()){show('Données à vérifier',blocked());return;}
  const preset=cases?'<p>La démo hors ligne propose deux dépenses fictives. Chaque choix remplace la saisie de la même catégorie.</p>':
    '<p>Saisis le total fictif du jour pour cette catégorie. La nouvelle valeur remplace la précédente.</p>';
  const labels=cases?['Vie courante · 10 €','Hors budget · 100 €']:['Vie courante','Hors budget'];
  show('Ajouter une dépense',preset+`<form id="expense">
    <label class="field">Catégorie<select name="type"><option value="living">${labels[0]}</option><option value="extra">${labels[1]}</option></select></label>
    ${cases?'':field('sum','Montant fictif')}
    <p>La vie courante utilise d'abord les 15 € déjà prévus pour aujourd'hui.</p>
    <button class="primary">Enregistrer dans la démo</button></form>`);
}
function openItem(id){
  const event=[...events,...extras()].find(r=>r[0]===id);
  if(!event)return;
  const [,label,type,day,v]=event, entry=['living','extra'].includes(id), done=state.paid.includes(id)||entry;
  if(snapshot){
    show(label,`<p>${event[5]} · ${dayLabel(day)}${event[6]?' · échéance passée encore due':''}</p>
      <div class="detail">${amount(v)}</div><p>${v>0?'Entrée conditionnelle exclue du plafond.':'Sortie réservée une seule fois.'}
      ${day>view.monthDays?'Après la clôture du mois, dans la période de calcul.':'Incluse dans la prévision du mois.'}</p>`);
    return;
  }
  const credit=v>0, verb=credit?'crédité':'débité';
  const info=done?"Annuler rétablit l'état précédent dans la démo.":credit?
    "La confirmation ajoute ce revenu au solde et retire la prévision correspondante.":
    "La confirmation retire cette réservation et déduit son montant du compte courant une seule fois.";
  show(label,`<p>${kind[type]} · ${done?'1er janv.':dayLabel(day)} 2027</p>
    <div class="detail">${amount(v)}</div><p>${info}</p>
    ${isBlocked()?blocked():button('toggle-'+id,done?(entry?'Retirer la dépense':'Annuler la confirmation'):'Marquer comme '+verb)}`);
}
async function update(next,msg) {
  if(snapshot||busy)return;
  busy=true;
  const controls=[...sheet.querySelectorAll('button')];controls.forEach(b=>b.disabled=true);
  try {
    let result;
    if(cases){
      const mask=events.reduce((a,e,i)=>a+(next.paid.includes(e[0])?2**i:0),0);
      result=cases[next.quality==='ready'?[next.opening,next.living,next.extra,mask].join('/'):next.quality];
    }else{
      const response=await fetch('/scenario',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(next),cache:'no-store',signal:AbortSignal.timeout(8000)});
      if(!response.ok)throw Error();
      result=await response.json();
    }
    if(!result||!['available','stale_balance','incomplete_calendar'].includes(result.status))throw Error();
    state=next;view=result;sheet.close();paint();notice(msg);
  }catch{
    const message="Calcul impossible. L'état précédent est conservé. Réessaie.";
    if(sheet.open)$('#error').textContent=message;
    else notice(message);
  }finally{busy=false;controls.forEach(b=>b.disabled=false);}
}
function settings(){
  show('Scénarios de démonstration',`<p>Janvier 2027 · Données fictives. Changer de scénario réinitialise la session.</p>
    <div class="sample-list">
    ${[['normal','Mois standard','Échéances et salaire prévu'],['riskcase','Risque de découvert','Un creux avant le salaire'],
       ['stale','Solde ancien','Plafond bloqué'],['gapcase','Calendrier incomplet','Échéances à vérifier']].map(([key,title,text])=>
       button(key,'<span><b>'+title+'</b><small>'+text+'</small></span>'+icon('right'),'sample')).join('')}</div>
    <p>Version 7 en test · Aucun accès bancaire. Fermer ou recharger la page efface les changements.</p>`);
}
function toggle(id){
  if(isBlocked())return;
  if(['living','extra'].includes(id))return update({...state,[id]:0},'Dépense retirée');
  const done=state.paid.includes(id);
  const paid=done?state.paid.filter(v=>v!==id):[...state.paid,id];
  return update({...state,paid},done?'Confirmation annulée':'Solde et prévision actualisés');
}
document.addEventListener('click',e=>{
  const el=e.target.closest('[data-action]');if(!el||busy)return;
  const a=el.dataset.action;
  if(snapshot&&a.startsWith('toggle-'))return;
  if(localView&&a==='lock')return lockView();
  if(a.startsWith('item-'))return openItem(a.slice(5));
  if(a.startsWith('toggle-'))return toggle(a.slice(7));
  if(a.startsWith('pick-')){$('#simulation').elements.sum.value=a.slice(5);impact();return;}
  if(snapshot&&!['source','close','all','simulate','breakdown','risk','forecast'].includes(a))return;
  switch(a){
    case 'source':
      if(localView){
        show('Estimation privée',`<p>Solde comptabilisé saisi le ${snapshot.asOf}. Le solde enregistré dans la copie est écarté.</p>
          <p>Les échéances de la sauvegarde et le rapprochement ont été vérifiés dans le terminal. ${snapshot.reviewed?'La récurrence manuelle a été revue pour cette session.':''}</p>
          <p>Les débits passent avant les crédits. La clôture porte sur le ${dayLabel(view.monthDays)} et le plafond couvre toute la période jusqu'au ${dayLabel(view.curve.length)}. Le budget quotidien est de ${money(snapshot.dayBudget)}.</p>
          <p>Aucune synchronisation bancaire. Cette vue se ferme après cinq minutes ou en quittant la page.</p>`);
        break;
      }
      show('Copie en lecture seule',`<p>Simulation technique uniquement. Aucun montant ne permet de décider combien dépenser.</p>
        <p>Les montants ont été remplacés et les dates sont relatives. J0 désigne le début du test. Le rapprochement et la couverture sont supposés pour cet essai.</p>
        <p>La clôture du mois à ${dayLabel(view.monthDays)} et le minimum jusqu'à ${dayLabel(view.curve.length)} peuvent porter sur deux mois différents. Les débits précèdent les crédits du jour.</p>
        <p>Aucun accès à la banque depuis cette page. Aucun changement de la copie ou de Flow.</p>`);
      break;
    case 'close':sheet.close();break;
    case 'all':tab='upcoming';break;
    case 'upcoming':case 'past':tab=a;paint();break;
    case 'samples':settings();break;
    case 'normal':case 'riskcase':case 'stale':case 'gapcase':
      tab='upcoming';
      update({...fresh(),opening:a==='riskcase'?260000:340000,
        quality:a==='stale'?'stale':a==='gapcase'?'gap':'ready'},'');break;
    case 'add':addExpense();break;
    case 'balance':editBalance();break;
    case 'simulate':simulate();break;
    case 'breakdown':breakdown();break;
    case 'gap':show('Calendrier de janvier',"<p>Dans cet exemple, les échéances après le 1er janvier restent à vérifier. Simule la confirmation du calendrier complet de janvier.</p>"+button('complete','Confirmer le calendrier fictif'));break;
    case 'complete':update({...state,quality:'ready'},'Calendrier fictif confirmé');break;
    case 'risk':case 'forecast':
      show('Trajectoire du solde',line('Fin de mois estimée',money(view.closing))+line('Sans entrée future',money(view.without))+
        line('Minimum le '+dayLabel(view.lowDay),money(view.low),'strong')+
        (view.below?line('Réserve entamée dès le',dayLabel(view.below)):'')+
        (view.overdraft?line('Premier découvert',dayLabel(view.overdraft),'negative'):'')+
        "<p>Le point bas tient compte des débits avant les crédits du même jour. La réserve est un seuil à protéger. La courbe représente les soldes successifs du scénario.</p>"+button('simulate','Tester un achat'));break;
  }
});
document.addEventListener('input',e=>{
  if(e.target.closest('#simulation'))impact();
  if(e.target.type==='range'&&!isBlocked()){
    const day=Number(e.target.value), v=view.curve[day-1];
    const label=reading(day);
    e.target.setAttribute('aria-valuetext',label);
    $('#reading').textContent=label;
    const dot=$('.dot'),max=Math.max(...view.curve,...view.before,0,view.reserve),min=Math.min(...view.curve,...view.before,0);
    dot.style.left=(8+(day-1)*584/(view.curve.length-1))/6+'%';dot.style.top=(10+(max-v)*152/Math.max(1,max-min))/1.72+'%';
  }
});
document.addEventListener('submit',e=>{
  e.preventDefault();
  const form=e.target;
  if(form.id==='simulation'){
    const value=readCents(form.elements.sum.value);
    if(value===null||value<=0){impact();return;}
    sheet.close();return;
  }
  if(snapshot)return;
  const balance=form.id==='balance';
  const type=balance?'opening':form.elements.type.value;
  const value=cases?(balance?Number(form.elements.opening.value):type==='extra'?10000:1000):
    readCents(form.elements[balance?'opening':'sum'].value,balance);
  if(value===null||(!balance&&value<=0)){
    $('#error').textContent='Montant invalide. Saisis au plus six chiffres et deux décimales.';return;
  }
  update({...state,[type]:value,quality:balance&&state.quality==='stale'?'ready':state.quality},
    balance?'Solde fictif actualisé':'Dépense enregistrée');
});
function lockView(){
  if(!localView)return;
  document.body.textContent='Vue privée fermée. Relance le contrôle depuis le terminal pour la rouvrir.';
  document.title='Flow · Vue fermée';
}
if(localView){
  window.addEventListener('pagehide',lockView);
  document.addEventListener('visibilitychange',()=>{if(document.hidden)lockView();});
  setTimeout(lockView,300000);
}
paint();
