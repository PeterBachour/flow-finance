/* Run the actual inline script with a small DOM double. No rendering or network. */
'use strict';
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const html = fs.readFileSync(process.argv[2], 'utf8');
const data = html.match(/<script id="data" type="application\/json">(.+?)<\/script>/s)[1];
const source = html.match(/<script>(.+?)<\/script>/s)[1];
const actions = {}, handlers = {}, nodes = new Map();
function querySelector(key) {
  if (!nodes.has(key)) nodes.set(key, {
    innerHTML:'', textContent:'', open:false, style:{},
    elements:{sum:{value:''}},
    setAttribute(){}, focus(){}, querySelector, querySelectorAll:()=>[],
    addEventListener(name,fn){handlers[key+name]=fn;},
    close(){this.open=false;}, showModal(){this.open=true;},
  });
  return nodes.get(key);
}
querySelector('#data').textContent=data;
const location={hash:''};
const context=vm.createContext({
  location, setTimeout(){}, clearTimeout(){},
  document:{querySelector,querySelectorAll:()=>[],addEventListener(name,fn){actions[name]=fn;}},
  window:{addEventListener(name,fn){handlers[name]=fn;},scrollTo(){}},
});
const run=code=>vm.runInContext(code,context);
const click=action=>actions.click({target:{closest:()=>({dataset:{action}})}});
const submit=(id,elements)=>actions.submit({target:{id,elements},preventDefault(){}});
const go=name=>{location.hash='#'+name;handlers.hashchange();};
const content=key=>querySelector(key).innerHTML.replace(/\s/g,' ');
const cap=()=>run('view.extra');
const main=()=>content('#main');
const modal=()=>content('#sheet');
run(source);
assert.match(main(),/295 €/);
assert.match(main(),/2 autres sorties/);
assert.match(main(),/−150 €<\/strong><svg/);
assert.match(main(),/Avant crédit 640 € · Clôture 3 840 €/);
click('breakdown');
assert.match(modal(),/760 €/);
click('simulate');
click('pick-400');
assert.match(content('#impact'),/105 €/);
assert.match(content('#impact'),/195 €/);
assert.match(content('#impact'),/Réserve de 300 €/);
assert.doesNotMatch(content('#impact'),/Premier découvert/);
querySelector('#simulation').elements.sum.value='640,00';
run('impact()');
assert.doesNotMatch(content('#impact'),/Premier découvert/);
querySelector('#simulation').elements.sum.value='640,01';
run('impact()');
assert.match(content('#impact'),/Premier découvert après achat.*28 janv/);
assert.equal(cap(),29500);
click('close');
go('mouvements');
click('item-joint');
assert.match(modal(),/Marquer comme débité/);
click('toggle-joint');
assert.equal(cap(),29500);
assert.equal(run('view.balance'),220000);
click('past');
assert.match(main(),/Compte commun/);
click('toggle-joint');
assert.equal(run('view.balance'),340000);
go('comptes');
assert.match(main(),/Encore à transférer/);
click('add');
submit('expense',{type:{value:'living'}});
assert.equal(cap(),29500);
click('add');
submit('expense',{type:{value:'extra'}});
assert.equal(cap(),19500);
click('toggle-extra');
assert.equal(cap(),29500);
go('prevoir');
assert.match(main(),/Revenus attendus/);
click('toggle-income');
assert.equal(run('view.without'),379500);
assert.equal(run('view.closing'),379500);
go('accueil');
click('samples');
click('riskcase');
assert.match(main(),/découvert le 21 janv/);
assert.equal(cap(),0);
click('risk');
assert.match(modal(),/Minimum le 28/);
click('close');
click('stale');
assert.equal(cap(),undefined);
assert.doesNotMatch(main(),/id="cap"/);
click('balance');
submit('balance',{opening:{value:'340000'}});
assert.equal(cap(),29500);
click('gapcase');
assert.equal(cap(),undefined);
click('gap');
click('complete');
assert.equal(cap(),29500);
assert.equal(run("readCents('17,01')"),1701);
assert.equal(run("readCents('17.001')"),null);
assert.equal(run("readCents('-3')"),null);
assert.equal(run("readCents('1e2')"),null);
console.log('OK: offline actions, four tabs, simulated DOM');
