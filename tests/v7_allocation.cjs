const assert=require("node:assert/strict");
const vm=require("node:vm");
const source=require("node:fs").readFileSync("app/static/v7-lab.js","utf8");
const split=vm.runInNewContext(source.slice(0,source.indexOf("let expenseKey"))+"\nallocateSalary");
const rows=[{name:"Commun",target:120000,balance:110000},{name:"Livret",target:30000,balance:0}];
for(const [cap,salary,first,second] of [[29500,320000,10000,19500],[50000,15000,10000,5000],[0,99000,0,0],[10001,12000,10000,1],[50000,60000,10000,30000]]){
 const p=split(cap,salary,rows);
 assert.equal(p.transfers[0].amount,first);
 assert.equal(p.transfers[1].amount,second);
 assert.equal(p.transfers[1].missing,30000-second);
 assert.equal(p.remaining,cap-first-second);
}
assert.equal(split(1000,1000,[{name:"X",target:500,balance:700}]).total,0);
assert.equal(split(1000,1000,[{name:"X",target:500,balance:-200}]).total,700);
assert.throws(()=>split(1,1,[...rows,{...rows[0],name:" COMMUN "}]));
assert.throws(()=>split(1,0,rows));
assert.throws(()=>split(undefined,10,rows));
assert.throws(()=>split(1,1,[]));
console.log("11 cas de répartition validés");
const destination=vm.runInNewContext(source.slice(0,source.indexOf("let expenseKey"))+"\ndestination");
const day="2027-01-03";
const account={id:2,is_active:1,currency:"EUR",current_balance_cents:-1,balance_as_of:day};
assert.equal(destination([account],2,1,day).current_balance_cents,-1);
for(const diff of [{is_active:0},{currency:"USD"},{balance_as_of:null},{balance_as_of:"2027-01-02"},{balance_as_of:"2027-01-04"},{current_balance_cents:null}]){
  assert.throws(()=>destination([{...account,...diff}],2,1,day));
}
assert.throws(()=>destination([account],2,2,day));
assert.throws(()=>destination([],2,1,day));
console.log("9 cas de destination validés");
