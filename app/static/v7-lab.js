"use strict";
const $ = id => document.getElementById(id);
const euros = n => new Intl.NumberFormat("fr-FR",{style:"currency",currency:"EUR"}).format(n/100);
function cents(s) {
  const match = /^(\d{1,9})(?:[,.](\d{1,2}))?$/.exec(s.trim());
  if (!match) throw Error("Montant invalide");
  return Number(match[1])*100 + Number((match[2]||"").padEnd(2,"0"));
}
async function request(path,body,method="POST") {
  const opts = body === undefined ? {} : body instanceof FormData ? {method:"POST",body} : {method,headers:{"Content-Type":"application/json"},body:JSON.stringify(body)};
  const res = await fetch(path,{...opts,cache:"no-store"});
  const data = await res.json();
  if (!res.ok) throw Error(typeof data.detail==="string"?data.detail:"Saisie à vérifier");
  return data;
}
function options(select, rows, value, label) {
  for (const row of rows) {const option=document.createElement("option");option.value=row[value];option.textContent=row[label];select.append(option);}
}
function protect(form, output, fn) {
  form.addEventListener("submit",async e=>{
    e.preventDefault();const button=e.submitter||form.querySelector('button:not([type="button"])');button.disabled=true;output.textContent="";
    try {await fn();} catch(err){output.textContent=err.message;} finally{button.disabled=false;}
  });
}
function allocateSalary(cap, salary, rows) {
  if(!Number.isSafeInteger(cap)||cap<0||!Number.isSafeInteger(salary)||salary<=0||!rows.length)
    throw Error("Vérifie le plafond, le salaire crédité et les destinations.");
  const seen=new Set();
  let left=Math.min(cap,salary);
  const transfers=rows.map(({name,target,balance})=>{
    const key=name.trim().toLowerCase().replace(/\s+/g," ");
    if(!key||seen.has(key))throw Error("Chaque destination doit avoir un nom unique.");
    seen.add(key);
    const need=Math.max(0,target-balance);
    const amount=Math.min(left,need);
    left-=amount;
    return {name,amount,missing:need-amount};
  });
  const total=Math.min(cap,salary)-left;
  return {transfers,total,remaining:cap-total};
}
function destination(accounts,id,payer,day){
  const row=accounts.find(a=>a.id===id);
  if(!row||row.id===payer||row.is_active!==1||row.currency!=="EUR")
    throw Error("Destination indisponible ou identique au compte payeur.");
  if(!day||row.balance_as_of!==day||!Number.isSafeInteger(row.current_balance_cents))
    throw Error("Actualise le solde de cette destination à la date du jour.");
  return row;
}
function parisDay(){
  return new Intl.DateTimeFormat("sv-SE",{timeZone:"Europe/Paris"}).format(new Date());
}
function initAllocation(project,accounts){
  const form=$("allocation"), output=$("allocationResult"), list=$("destinations");
  let generation=0;
  function clear(){
    generation++;
    output.textContent="";
    $("allocationConfirmed").checked=false;
  }
  function add(){
    const row=$("destinationTemplate").content.firstElementChild.cloneNode(true);
    const select=row.querySelector("select"), info=row.querySelector("output");
    const [name,target,balance,incoming]=row.querySelectorAll("input");
    options(select,accounts.filter(a=>a.currency==="EUR"&&a.is_active===1&&a.id!==Number($("account").value)),"id","name");
    let sequence=0;
    select.onchange=async()=>{
      const current=++sequence;
      clear();
      const linked=!!select.value;
      row.loaded=null;
      name.readOnly=balance.readOnly=linked;
      name.value=balance.value=info.textContent="";
      incoming.value="0";
      if(!linked)return;
      info.textContent="Lecture du solde…";
      try{
        const fresh=await request("/api/accounts");
        if(sequence!==current)return;
        const a=destination(fresh,Number(select.value),Number($("account").value),parisDay());
        row.loaded=a;
        name.value=a.name;
        balance.value=(a.current_balance_cents/100).toFixed(2).replace(".",",");
        info.textContent="Solde Flow du "+a.balance_as_of;
      }catch(err){if(sequence===current)info.textContent=err.message;}
    };
    row.querySelector("button").onclick=()=>{row.remove();clear();};
    list.append(row);clear();
  }
  $("account").addEventListener("change",()=>{list.replaceChildren();add();});
  $("addDestination").onclick=add;
  add();
  document.addEventListener("input",e=>{
    if(e.target!==$("allocationConfirmed")&&(form.contains(e.target)||$("review").contains(e.target)))clear();
  });
  document.addEventListener("submit",e=>{if(e.target!==form)clear();},true);
  new MutationObserver(clear).observe($("result"),{childList:true});
  window.addEventListener("pagehide",clear);
  form.onsubmit=async e=>{
    e.preventDefault();
    const version=++generation;
    output.textContent="";
    try{
      if(!$("allocationConfirmed").checked||!$("review").reportValidity())
        throw Error("Complète la projection et vérifie les virements déjà prévus.");
      const salary=cents($("salaryPaid").value);
      const payer=Number($("account").value);
      const linked=list.querySelector("select")&&Array.from(list.querySelectorAll("select")).some(s=>s.value);
      const r=await project();
      if(version!==generation)return;
      if(r.status!=="available")throw Error("Projection suspendue. Vérifie le calendrier et le solde.");
      const fresh=linked?await request("/api/accounts"):[];
      if(version!==generation)return;
      const used=new Set();
      const rows=Array.from(list.children,row=>{
        const [name,target,balance,incoming]=row.querySelectorAll("input");
        const id=Number(row.querySelector("select").value);
        let value;
        if(id){
          const a=destination(fresh,id,payer,r.as_of);
          if(used.has(id))throw Error("Même compte sélectionné deux fois.");
          used.add(id);
          if(!row.loaded||row.loaded.id!==id||row.loaded.name!==a.name||
             row.loaded.balance_as_of!==a.balance_as_of||row.loaded.current_balance_cents!==a.current_balance_cents){
            $("allocationConfirmed").checked=false;
            throw Error("Solde ou compte modifié. Sélectionne à nouveau la destination.");
          }
          value=a.current_balance_cents;
        }else value=signedCents(balance.value);
        return {name:name.value.trim(),target:cents(target.value),balance:value+cents(incoming.value)};
      });
      const plan=allocateSalary(r.v7.extra_purchase_cents,salary,rows);
      output.textContent=["Plafond avant virements  "+euros(r.v7.extra_purchase_cents),
        ...plan.transfers.map(t=>t.name+"  "+euros(t.amount)+(t.missing?" · manque "+euros(t.missing):"")),
        "Total supplémentaire  "+euros(plan.total),"Disponible après simulation  "+euros(plan.remaining),
        "Simulation uniquement. Aucun virement enregistré."].join("\n");
    }catch(err){if(version===generation)output.textContent=err.message;}
  };
}
let expenseKey, planKey;
async function init(){
  const sectionIds=["situation","calendrier","actions","controle"];
  document.querySelectorAll("main>section").forEach((section,index)=>{if(index<sectionIds.length)section.id=sectionIds[index];});
  const accounts=await request("/api/accounts"),categories=await request("/api/categories");
  protect($("createAccount"),$("accountResult"),async()=>{
    const name=$("accountName").value.trim();
    if(!name)throw Error("Indiquez le nom du compte.");
    await request("/api/accounts",{name,kind:$("accountKind").value});
    location.reload();
  });
  if(!accounts.length){
    $("newAccount").open=true;
    document.querySelectorAll("main>section, .quicknav").forEach(el=>el.style.display="none");
    return;
  }
  const eligible=accounts.filter(a=>a.kind==="checking"&&a.currency==="EUR");
  if(eligible.length&&!accounts.some(a=>a.include_in_safe_to_spend)){
    options($("scopeAccount"),eligible,"id","name");
    $("scopeForm").hidden=false;
    protect($("scopeForm"),$("scopeMessage"),async()=>{
      await request("/api/v7/projection-account",{account_id:Number($("scopeAccount").value),confirmed:$("scopeConfirmed").checked});
      location.reload();
    });
  }
  options($("dashboardAccount"),accounts.filter(a=>a.currency==="EUR"&&a.is_active===1),"id","name");
  options($("calendarAccount"),accounts.filter(a=>a.currency==="EUR"&&a.is_active===1),"id","name");
  $("loadCalendar").onclick=async()=>{const out=$("calendarResult");out.textContent="Chargement…";try{const d=await request("/api/v7/calendar?account_id="+Number($("calendarAccount").value));out.textContent=d.events.length?d.events.map(e=>e.event_date+" · "+euros(e.amount_cents)+" · "+e.label+" ("+e.source+")").join("\n"):"Aucune échéance connue.";}catch(e){out.textContent=e.message;}};
  $("loadDashboard").onclick=async()=>{
    const out=$("dashboardResult"); out.textContent="Chargement…";
    try { const d=await request("/api/v7/dashboard?account_id="+Number($("dashboardAccount").value));
      out.textContent=["Solde observé : "+euros(d.balance_cents),
        "Date du solde : "+(d.account.balance_as_of||"à confirmer"),
        "Sorties prévues sur 31 jours : "+euros(d.planned.reduce((s,r)=>s+Math.max(0,-r.amount_cents),0)),
        "Récurrences validées : "+euros(d.recurring_monthly_cents),d.explanation].join("\n");
    } catch(e) { out.textContent=e.message; }
  };
  options($("account"),accounts,"id","name");options($("balanceAccount"),accounts,"id","name");options($("expenseAccount"),accounts,"id","name");options($("planAccount"),accounts,"id","name");options($("editAccount"),accounts,"id","name");options($("editCategory"),categories,"name","name");options($("importAccount"),accounts,"id","name");options($("reviewCategory"),categories,"name","name");options($("category"),categories,"name","name");
  async function loadManual(){ $("manualId").replaceChildren(new Option("Aucune revue manuelle",""));$("manualDue").value="";$("manualEnded").checked=false;
    const rows=await request("/api/v7/manual-recurrence?account_id="+Number($("account").value));
    options($("manualId"),rows.map(r=>({...r,description:r.label+" · "+euros(r.amount_cents)+" · jour "+r.day_of_month})),"id","description");
  }
  $("account").addEventListener("change",()=>{loadManual().catch(err=>{$("result").textContent=err.message;});$("result").textContent="Recalcul requis.";$("reconciled").checked=false;$("calendar").checked=false;});
  if ($("account").value) await loadManual().catch(err=>{$("result").textContent=err.message;});
  protect($("balanceForm"),$("balanceSaved"),async()=>{
    const raw=$("balanceAmount").value.trim();const value=raw.startsWith("-")?-cents(raw.slice(1)):cents(raw);
    await request("/api/v7/balance",{account_id:Number($("balanceAccount").value),balance_cents:value,bank_date:$("balanceDate").value,bank_confirmed:$("bankConfirmed").checked});
    invalidate();$("balanceSaved").textContent="Solde actualisé. Rapprochement et calendrier à confirmer.";$("balanceForm").reset();
  });
  const project=()=>request("/api/v7/projection",{account_id:Number($("account").value),daily_cents:cents($("daily").value),covered_until:$("covered").value,reconciled:$("reconciled").checked,calendar_verified:$("calendar").checked,manual_id:$("manualId").value?Number($("manualId").value):null,manual_first_due:$("manualDue").value||null,manual_ended:$("manualEnded").checked});
  initAllocation(project,accounts);
  $("review").addEventListener("input",()=>{$("result").textContent="Recalcul requis.";});
  window.addEventListener("pageshow",event=>{if(event.persisted)invalidate();});
  protect($("review"),$("result"),async()=>{
    const r=await project();
    if (r.status!=="available") {$("result").textContent="Projection suspendue : "+r.status;return;}
    const v=r.v7;
    $("result").textContent=["Disponible hors budget : "+euros(v.extra_purchase_cents),"Reste avant vie courante : "+euros(v.remaining_cents),"Clôture conditionnelle : "+euros(v.month_end_cents),"Point bas : "+euros(v.low_cents)+" le "+v.low_on,"Hypothèses : crédits conditionnels, rapprochement et calendrier déclarés."+(r.assumptions.manual_recurrence_session_only?" Mensualité manuelle revue pour ce calcul uniquement.":"")].join("\n");
  });
  protect($("expense"),$("saved"),async()=>{
    expenseKey ||= crypto.randomUUID();
    await request("/api/v7/expenses",{account_id:Number($("expenseAccount").value),amount_cents:cents($("amount").value),booking_date:$("booking").value,label:$("label").value,category:$("category").value,request_id:expenseKey,posted_confirmed:$("posted").checked});
    expenseKey=undefined;$("expense").reset();invalidate();$("saved").textContent="Dépense enregistrée. Solde observé inchangé.";
  });
  $("expense").addEventListener("input",()=>{expenseKey=undefined;});
  let editState;
  function resetEdit(){editState=undefined;$("correction").hidden=true;}
  $("editAccount").addEventListener("change",()=>{resetEdit();$("editExpense").replaceChildren();});
  $("editExpense").addEventListener("change",resetEdit);
  $("loadExpenses").addEventListener("click",async()=>{
    resetEdit();$("editExpense").replaceChildren();
    try{const rows=await request("/api/v7/expenses?account_id="+Number($("editAccount").value));
      options($("editExpense"),rows.map(r=>({...r,description:r.booking_date+" · "+r.label+" · "+euros(r.amount_cents)})),"id","description");
      $("editResult").textContent=rows.length?"Choisis une dépense.":"Aucune dépense manuelle.";
    }catch(e){$("editResult").textContent=e.message;}
  });
  $("openExpense").addEventListener("click",async()=>{
    resetEdit();if(!$("editExpense").value)return;
    try{const r=await request("/api/v7/expenses/"+Number($("editExpense").value));editState=r;
      $("editAmount").value=(-r.row.amount_cents/100).toFixed(2);$("editLabel").value=r.row.label;$("editDate").value=r.row.booking_date;$("editCategory").value=r.row.category;$("editConfirmed").checked=false;$("correction").hidden=false;
    } catch(e){$("editResult").textContent=e.message;}
  });
  protect($("correction"),$("editResult"),async()=>{
    if(!editState)throw Error("Recharger la dépense.");
    await request("/api/v7/expenses/"+editState.row.id,{amount_cents:cents($("editAmount").value),label:$("editLabel").value,booking_date:$("editDate").value,category:$("editCategory").value,confirmed:$("editConfirmed").checked,revision:editState.revision},"PATCH");
    resetEdit();invalidate();$("editResult").textContent="Dépense corrigée ; solde observé inchangé.";
  });
  protect($("plan"),$("planSaved"),async()=>{
    const raw=$("planAmount").value.trim();const value=raw.startsWith("-")?-cents(raw.slice(1)):cents(raw);planKey ||= crypto.randomUUID();
    await request("/api/v7/plans",{account_id:Number($("planAccount").value),amount_cents:value,due_date:$("planDate").value,label:$("planLabel").value,kind:$("planKind").value,request_id:planKey,confirmed:$("planConfirmed").checked});
    planKey=undefined;$("plan").reset();invalidate();$("planSaved").textContent="Flux programmé, aucun débit bancaire créé.";
  });
  $("plan").addEventListener("input",()=>{planKey=undefined;});
  let batch, review;
  options($("debitAccount"),accounts.filter(a=>a.currency==="EUR"&&a.is_active===1),"id","name");
  let debitVersion=0;
  $("debitAccount").onchange=()=>{debitVersion++;$("debitReport").replaceChildren();};
  $("checkDebits").onclick=async()=>{
    const version=++debitVersion, report=$("debitReport");
    const messages={incomplete:"Relevés vérifiés incomplets",ambiguous:"Plusieurs correspondances ou règle à vérifier",
      changed:"Montant différent",missing:"Débit non retrouvé",possibly_stopped:"Deux absences, vérifier si le contrat continue",
      unplanned:"Trois mois consécutifs sans règle récurrente, vérifier le planning"};
    report.textContent="Analyse en cours…";
    try{
      const data=await request("/api/v7/debit-review?account_id="+Number($("debitAccount").value));
      if(version!==debitVersion)return;
      report.textContent=data.monthly_rules+" règle(s) mensuelle(s) retenue(s) · "+data.matched+" concordance(s) · "+data.alerts.length+" point(s) à vérifier";
      for(const row of data.alerts){
        const line=document.createElement("p");
        line.textContent=[messages[row.status],row.label,row.due,row.expected!=null?"prévu "+euros(row.expected):"",
          row.actual!=null?"observé "+euros(row.actual):""].filter(Boolean).join(" · ");
        report.append(line);
      }
    }catch(error){if(version===debitVersion)report.textContent=error.message;}
  };
  let pairGeneration=0;
  async function loadPairs(){
    const generation=++pairGeneration;
    const list=$("pairs");
    list.replaceChildren();
    try{
      const data=await request("/api/v7/transfer-pairs");
      if(generation!==pairGeneration)return;
      $("pairStatus").textContent=data.pairs.length+" paire(s) proposée(s) · "+data.ambiguous_rows+" écriture(s) ambiguë(s) laissée(s) en revue.";
      for(const pair of data.pairs){
        const box=document.createElement("fieldset");
        for(const row of [pair.debit,pair.credit]){
          const line=document.createElement("p");
          line.textContent=[row.account,row.booking_date,euros(row.amount_cents),row.label].join(" · ");
          box.append(line);
        }
        const confirm=document.createElement("button");
        confirm.type="button";
        confirm.textContent="Confirmer ce virement interne";
        confirm.onclick=async()=>{
          confirm.disabled=true;
          try{
            await request("/api/v7/transfer-pairs",{revision:pair.revision,confirmed:true});
            invalidate();
            $("loadInbox").click();
            await loadPairs();
          }catch(err){list.replaceChildren();$("pairStatus").textContent=err.message;}
        };
        box.append(confirm);
        list.append(box);
      }
    }catch(err){if(generation!==pairGeneration)return;$("pairStatus").textContent=err.message;}
  }
  $("loadPairs").onclick=loadPairs;
  function invalidate(){ $("dashboardResult").textContent="Actualisation requise."; $("calendarResult").textContent="Actualisation requise."; $("reconciled").checked=false;$("calendar").checked=false;$("result").textContent="Recalcul requis."; }
  $("importForm").addEventListener("input",()=>{batch=undefined;$("commitImport").disabled=true;});
  protect($("importForm"),$("importResult"),async()=>{
    batch=undefined;$("commitImport").disabled=true;
    const fd=new FormData();fd.append("account_id",$("importAccount").value);
    for(const f of $("documents").files)fd.append("files",f);
    const r=await request("/api/imports/bulk/analyze",fd);
    $("importResult").textContent=r.documents.map(d=>d.filename+" : "+d.status+(d.warning?" · "+d.warning:"")).join("\n");
    if (r.preflight?.can_commit && r.documents.some(d=>d.status==="ready")){batch=r.batch_id;$("commitImport").disabled=false;} else $("importResult").textContent+="\nLot à vérifier avant validation.";
  });
  $("commitImport").addEventListener("click",async()=>{
    if(!batch)return;const id=batch;$("commitImport").disabled=true;
    try{await request("/api/imports/bulk/"+id+"/commit",{});batch=undefined;$("importResult").textContent="Lot validé.";invalidate();}
    catch(e){$("importResult").textContent=e.message; batch=undefined;}
  });
  let inboxVersion=0,selectionVersion=0;
  $("loadInbox").addEventListener("click",async()=>{
    const version=++inboxVersion;
    selectionVersion++;
    const suggestions=$("suggestions");
    suggestions.replaceChildren();
    review=undefined;$("commitReview").disabled=true;$("pending").replaceChildren();
    try {const rows=await request("/api/imports/inbox?limit=100");
    if(version!==inboxVersion)return;
    for(const row of rows){const label=document.createElement("label"),box=document.createElement("input");box.type="checkbox";box.value=row.id;box.dataset.group=(row.label||"").trim().toLocaleLowerCase()+"|"+row.amount_cents;label.append(box,document.createTextNode(" "+row.booking_date+" · "+row.label+" · "+euros(row.amount_cents)));$("pending").append(label);}
    if(!rows.length){$("pending").textContent="Aucun mouvement en attente.";return;}
    const selectAll=document.createElement("button");selectAll.type="button";selectAll.textContent="Sélectionner les mouvements affichés";
    selectAll.onclick=()=>$("pending").querySelectorAll("input").forEach(input=>{input.checked=true;});
    $("pending").prepend(selectAll);
    try{
      const hints=await request("/api/v7/review-suggestions",{ids:rows.map(r=>Number(r.id))});
      if(version!==inboxVersion)return;
      const groups=new Map();
      for(const hint of hints){
        if(!groups.has(hint.category))groups.set(hint.category,new Set());
        groups.get(hint.category).add(hint.id);
        const box=$("pending").querySelector('input[value="'+hint.id+'"]');
        if(box)box.parentElement.append(document.createTextNode(" · "+hint.category+" ? ("+hint.days+" jours validés)"));
      }
      if(groups.size)suggestions.textContent="Suggestions par libellé et compte. Chaque bouton remplace la sélection.";
      const byGroup=new Map();
      for(const row of rows){const key=(row.label||"").trim().toLocaleLowerCase()+"|"+row.amount_cents;if(!byGroup.has(key))byGroup.set(key,[]);byGroup.get(key).push(row);}
      for(const group of byGroup.values())if(group.length>1){
        const button=document.createElement("button");button.type="button";button.textContent="Sélectionner le groupe "+group[0].label+" ("+group.length+")";
        button.onclick=()=>{$("pending").querySelectorAll("input").forEach(input=>input.checked=group.some(row=>String(row.id)===input.value));$('classifyResult').textContent="Vérifie le groupe puis prévisualise la sélection.";};suggestions.append(button);
      }
      for(const [category,ids] of groups){
        const button=document.createElement("button");
        button.type="button";
        button.textContent="Sélectionner "+category+" ("+ids.size+")";
        button.onclick=()=>{
          for(const input of $("pending").querySelectorAll("input"))input.checked=ids.has(Number(input.value));
          $("reviewCategory").value=category;
          $("reviewType").value="expense";
          $("classify").dispatchEvent(new Event("input"));
          $("classifyResult").textContent="Vérifie les lignes puis prévisualise la sélection.";
        };
        suggestions.append(button);
      }
    }catch{if(version===inboxVersion)suggestions.textContent="Suggestions indisponibles. Classement manuel possible.";}
    }catch(e){$("classifyResult").textContent=e.message;}
  });
  $("classify").addEventListener("input",()=>{selectionVersion++;review=undefined;$("commitReview").disabled=true;});
  protect($("classify"),$("classifyResult"),async()=>{
    review=undefined;$("commitReview").disabled=true;
    const payload={ids:[...$("pending").querySelectorAll("input:checked")].map(x=>Number(x.value)),category:$("reviewCategory").value,transaction_type:$("reviewType").value};
    const version=++selectionVersion;
    const r=await request("/api/v7/review-selection",payload);
    if(version!==selectionVersion)return;
    review={...payload,fingerprint:r.fingerprint};
    $("classifyResult").textContent=r.rows.map(x=>x.booking_date+" · "+x.label+" · "+euros(x.amount_cents)).join("\n")+"\nNouvelle catégorie : "+payload.category;
    $("commitReview").disabled=false;
  });
  $("commitReview").addEventListener("click",async()=>{
    if(!review)return;const payload=review;review=undefined;$("commitReview").disabled=true;
    try{const r=await request("/api/v7/review-selection",payload);$("classifyResult").textContent=r.count+" mouvements validés.";invalidate();$("loadInbox").click();}
    catch(e){$("classifyResult").textContent=e.message;}
  });
}
function signedCents(value){const raw=value.trim();return raw.startsWith("-")?-cents(raw.slice(1)):cents(raw);}
const kindLabels={salary:"Salaire",replacement:"Revenu de remplacement",exceptional:"Entrée exceptionnelle",refund:"Remboursement",fixed:"Charges",living:"Vie courante",rent:"Loyer",mortgage:"Crédit immo",purchase:"Achat / mensualité",saving:"Épargne",investment:"Investissement",transfer:"Virement"};
let scenarioCurrent, scenarioBaseline;
$("addFlow").addEventListener("click",()=>{
  const fieldset=document.createElement("fieldset");
  const legend=document.createElement("legend");legend.textContent="Phase mensuelle";fieldset.append(legend);
  const fields={};
  for(const [key,text,type] of [["label","Libellé","text"],["kind","Nature","select"],["amount","Montant signé (€)","text"],["start","Début inclus","month"],["end","Fin incluse","month"]]){
    const label=document.createElement("label");label.textContent=text;
    const input=document.createElement(type==="select"?"select":"input");
    input.dataset.key=key;input.required=true;
    if(type==="select")for(const [v,t] of Object.entries(kindLabels))input.append(new Option(t,v));
    else input.type=type;
    if (key==="amount")input.inputMode="decimal";
    if (key==="start"||key==="end")input.value=$("scenarioStart").value;
    label.append(input);fieldset.append(label);fields[key]=input;
  }
  const remove=document.createElement("button");remove.type="button";remove.textContent="Supprimer cette phase";remove.addEventListener("click",()=>fieldset.remove());fieldset.append(remove);
  $("scenarioFlows").append(fieldset);
});
protect($("scenario"),$("scenarioResult"),async()=>{
  const flows=[...$("scenarioFlows").querySelectorAll("fieldset")].map((row,i)=>{
    const get=key=>row.querySelector('[data-key="'+key+'"]').value;
    return {id:String(i+1),label:get("label"),kind:get("kind"),amount_cents:signedCents(get("amount")),start:get("start")+"-01",end:get("end")+"-01"};
  });
  const result=await request("/api/v7/scenarios/monthly",{start:$("scenarioStart").value+"-01",months:Number($("scenarioMonths").value),opening_cents:signedCents($("scenarioOpening").value),reserve_cents:cents($("scenarioReserve").value),flows});
  scenarioCurrent=result;$("baseline").disabled=false;
  $("scenarioResult").textContent="Clôture conditionnelle : "+euros(result.closing_cents)+" · enveloppe basse prudente : "+euros(result.minimum_before_credits_cents)+" ("+result.minimum_month.slice(0,7)+"). Premier risque avant crédits : "+(result.first_overdraft_month||"aucun")+". Hypothèse prudente : débits avant crédits dans chaque mois.";
  const body=$("scenarioTable").querySelector("tbody");body.replaceChildren();
  for(const point of result.points){const tr=document.createElement("tr");for(const value of [point.month.slice(0,7),euros(point.income_cents),euros(point.outflows_cents),euros(point.closing_cents),euros(point.before_credits_cents)]){const td=document.createElement("td");td.textContent=value;tr.append(td);}body.append(tr);}
  if(scenarioBaseline){const same=result.points.length===scenarioBaseline.points.length&&result.points[0].month===scenarioBaseline.points[0].month;
    $("comparison").textContent=same?"Écart de clôture avec la référence : "+euros(result.closing_cents-scenarioBaseline.closing_cents):"La référence a un autre horizon ; comparaison désactivée.";}
});
$("baseline").addEventListener("click",()=>{scenarioBaseline=scenarioCurrent;$("comparison").textContent="Référence conservée dans cette page seulement. Modifie les phases pour comparer.";});
init().catch(err=>{$("result").textContent="Connexion à Flow nécessaire : "+err.message;});
if ("serviceWorker" in navigator && window.isSecureContext) {
  const lab = document.documentElement.dataset.lab === "true";
  navigator.serviceWorker.register(lab ? "/v7/sw.js" : "/sw.js",
    {scope:lab ? "/v7/" : "/", updateViaCache:"none"}).catch(()=>{});
}
