"use strict";
const $ = id => document.getElementById(id);
const euros = n => new Intl.NumberFormat("fr-FR",{style:"currency",currency:"EUR"}).format(n/100);
function cents(s) {
  const match = /^(\d{1,9})(?:[,.](\d{1,2}))?$/.exec(s.trim());
  if (!match) throw Error("Montant invalide");
  return Number(match[1])*100 + Number((match[2]||"").padEnd(2,"0"));
}
async function request(path,body) {
  const opts = body === undefined ? {} : {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)};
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
let expenseKey;
async function init(){
  const accounts=await request("/api/accounts"),categories=await request("/api/categories");
  options($("account"),accounts,"id","name");options($("balanceAccount"),accounts,"id","name");options($("expenseAccount"),accounts,"id","name");options($("category"),categories,"name","name");
  protect($("balanceForm"),$("balanceSaved"),async()=>{
    const raw=$("balanceAmount").value.trim();const value=raw.startsWith("-")?-cents(raw.slice(1)):cents(raw);
    await request("/api/v7/balance",{account_id:Number($("balanceAccount").value),balance_cents:value,bank_date:$("balanceDate").value,bank_confirmed:$("bankConfirmed").checked});
    $("reconciled").checked=false;$("calendar").checked=false;$("result").textContent="Recalcul requis.";$("balanceSaved").textContent="Solde actualisé. Rapprochement et calendrier à confirmer.";$("balanceForm").reset();
  });
  protect($("review"),$("result"),async()=>{
    const r=await request("/api/v7/projection",{account_id:Number($("account").value),daily_cents:cents($("daily").value),covered_until:$("covered").value,reconciled:$("reconciled").checked,calendar_verified:$("calendar").checked});
    if (r.status!=="available") {$("result").textContent="Projection suspendue : "+r.status;return;}
    const v=r.v7;
    $("result").textContent=["Disponible hors budget : "+euros(v.extra_purchase_cents),"Reste avant vie courante : "+euros(v.remaining_cents),"Clôture conditionnelle : "+euros(v.month_end_cents),"Point bas : "+euros(v.low_cents)+" le "+v.low_on,"Hypothèses : crédits conditionnels, rapprochement et calendrier déclarés."].join("\n");
  });
  protect($("expense"),$("saved"),async()=>{
    expenseKey ||= crypto.randomUUID();
    await request("/api/v7/expenses",{account_id:Number($("expenseAccount").value),amount_cents:cents($("amount").value),booking_date:$("booking").value,label:$("label").value,category:$("category").value,request_id:expenseKey,posted_confirmed:$("posted").checked});
    expenseKey=undefined;$("expense").reset();$("reconciled").checked=false;$("calendar").checked=false;$("result").textContent="Recalcul requis.";$("saved").textContent="Dépense enregistrée. Solde observé inchangé.";
  });
  $("expense").addEventListener("input",()=>{expenseKey=undefined;});
}
init().catch(err=>{$("result").textContent=err.message;});
