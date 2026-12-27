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
    e.preventDefault();const button=form.querySelector("button");button.disabled=true;output.textContent="";
    try {await fn();} catch(err){output.textContent=err.message;} finally{button.disabled=false;}
  });
}
let expenseKey, planKey;
async function init(){
  const accounts=await request("/api/accounts"),categories=await request("/api/categories");
  options($("account"),accounts,"id","name");options($("balanceAccount"),accounts,"id","name");options($("expenseAccount"),accounts,"id","name");options($("planAccount"),accounts,"id","name");options($("editAccount"),accounts,"id","name");options($("editCategory"),categories,"name","name");options($("importAccount"),accounts,"id","name");options($("reviewCategory"),categories,"name","name");options($("category"),categories,"name","name");
  async function loadManual(){ $("manualId").replaceChildren(new Option("Aucune revue manuelle",""));$("manualDue").value="";$("manualEnded").checked=false;
    const rows=await request("/api/v7/manual-recurrence?account_id="+Number($("account").value));
    options($("manualId"),rows.map(r=>({...r,description:r.label+" · "+euros(r.amount_cents)+" · jour "+r.day_of_month})),"id","description");
  }
  $("account").addEventListener("change",()=>{loadManual().catch(err=>{$("result").textContent=err.message;});$("result").textContent="Recalcul requis.";$("reconciled").checked=false;$("calendar").checked=false;});
  await loadManual();
  protect($("balanceForm"),$("balanceSaved"),async()=>{
    const raw=$("balanceAmount").value.trim();const value=raw.startsWith("-")?-cents(raw.slice(1)):cents(raw);
    await request("/api/v7/balance",{account_id:Number($("balanceAccount").value),balance_cents:value,bank_date:$("balanceDate").value,bank_confirmed:$("bankConfirmed").checked});
    $("reconciled").checked=false;$("calendar").checked=false;$("result").textContent="Recalcul requis.";$("balanceSaved").textContent="Solde actualisé. Rapprochement et calendrier à confirmer.";$("balanceForm").reset();
  });
  protect($("review"),$("result"),async()=>{
    const r=await request("/api/v7/projection",{account_id:Number($("account").value),daily_cents:cents($("daily").value),covered_until:$("covered").value,reconciled:$("reconciled").checked,calendar_verified:$("calendar").checked,manual_id:$("manualId").value?Number($("manualId").value):null,manual_first_due:$("manualDue").value||null,manual_ended:$("manualEnded").checked});
    if (r.status!=="available") {$("result").textContent="Projection suspendue : "+r.status;return;}
    const v=r.v7;
    $("result").textContent=["Disponible hors budget : "+euros(v.extra_purchase_cents),"Reste avant vie courante : "+euros(v.remaining_cents),"Clôture conditionnelle : "+euros(v.month_end_cents),"Point bas : "+euros(v.low_cents)+" le "+v.low_on,"Hypothèses : crédits conditionnels, rapprochement et calendrier déclarés."+(r.assumptions.manual_recurrence_session_only?" Mensualité manuelle revue pour ce calcul uniquement.":"")].join("\n");
  });
  protect($("expense"),$("saved"),async()=>{
    expenseKey ||= crypto.randomUUID();
    await request("/api/v7/expenses",{account_id:Number($("expenseAccount").value),amount_cents:cents($("amount").value),booking_date:$("booking").value,label:$("label").value,category:$("category").value,request_id:expenseKey,posted_confirmed:$("posted").checked});
    expenseKey=undefined;$("expense").reset();$("reconciled").checked=false;$("calendar").checked=false;$("result").textContent="Recalcul requis.";$("saved").textContent="Dépense enregistrée. Solde observé inchangé.";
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
    planKey=undefined;$("plan").reset();$("calendar").checked=false;$("result").textContent="Recalcul requis.";$("planSaved").textContent="Flux programmé, aucun débit bancaire créé.";
  });
  $("plan").addEventListener("input",()=>{planKey=undefined;});
  let batch, review;
  function invalidate(){ $("reconciled").checked=false;$("calendar").checked=false;$("result").textContent="Recalcul requis."; }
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
    try{await request("/api/imports/bulk/"+id+"/commit",{});batch=undefined;$("importResult").textContent="Lot validé sur la copie.";invalidate();}
    catch(e){$("importResult").textContent=e.message; batch=undefined;}
  });
  $("loadInbox").addEventListener("click",async()=>{
    review=undefined;$("commitReview").disabled=true;$("pending").replaceChildren();
    try {const rows=await request("/api/imports/inbox?limit=100");
    for(const row of rows){const label=document.createElement("label"),box=document.createElement("input");box.type="checkbox";box.value=row.id;label.append(box,document.createTextNode(" "+row.booking_date+" · "+row.label+" · "+euros(row.amount_cents)));$("pending").append(label);}
    if(!rows.length)$("pending").textContent="Aucun mouvement en attente.";
    }catch(e){$("classifyResult").textContent=e.message;}
  });
  $("classify").addEventListener("input",()=>{review=undefined;$("commitReview").disabled=true;});
  protect($("classify"),$("classifyResult"),async()=>{
    review=undefined;$("commitReview").disabled=true;
    const payload={ids:[...$("pending").querySelectorAll("input:checked")].map(x=>Number(x.value)),category:$("reviewCategory").value,transaction_type:$("reviewType").value};
    const r=await request("/api/v7/review-selection",payload);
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
init().catch(err=>{$("result").textContent="Connexion locale nécessaire : "+err.message;});
if ("serviceWorker" in navigator && window.isSecureContext) navigator.serviceWorker.register("/v7/sw.js",{scope:"/v7/"}).catch(()=>{});
