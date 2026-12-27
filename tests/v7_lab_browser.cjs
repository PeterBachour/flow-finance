/* Run against a standalone SYNTHETIC seeded lab on 127.0.0.1:8013.
 * Optional test dependency: playwright and a local Chromium executable.
 */
const {chromium}=require("playwright");
const assert=require("node:assert/strict");

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE||undefined,headless:true,args:["--no-sandbox"]});
  try {
    const errors=[];
    console.log("Starting mobile browser test")
    const page=await browser.newPage({viewport:{width:393,height:852},isMobile:true,hasTouch:true});
    page.on("pageerror",e=>errors.push(String(e)));
    page.setDefaultTimeout(10000);
    const port=Number(process.env.FLOW_TEST_LAB_PORT || 8013);
    assert(Number.isInteger(port)&&port>0&&port<65536);
    await page.goto("http://127.0.0.1:"+port+"/v7/");
    await page.locator("#account option").first().waitFor({state:"attached"});
    assert.equal(await page.locator("#account option").first().textContent(),"Synthetic");
    const now=new Date();
    const day=new Intl.DateTimeFormat("sv-SE",{timeZone:"Europe/Paris"}).format(now);
    const end=new Date(now.getTime()+60*86400000).toISOString().slice(0,10);
    await page.locator("#daily").fill("10");await page.locator("#covered").fill(end);
    await page.locator("#reconciled").check();await page.locator("#calendar").check();
    await page.locator("#review button").click();
    await page.locator("#result").filter({hasText:"Disponible hors budget"}).waitFor();
    await page.locator("#balanceAmount").fill("995");await page.locator("#balanceDate").fill(day);
    await page.locator("#bankConfirmed").check();await page.locator("#balanceForm button").click();
    await page.locator("#balanceSaved").filter({hasText:"actualisé"}).waitFor();
    await page.locator("#amount").fill("5");await page.locator("#label").fill("Synthetic navigateur");
    await page.locator("#category").selectOption("Alimentation");await page.locator("#booking").fill(day);
    await page.locator("#posted").check();await page.locator("#expense button").click();
    await page.locator("#saved").filter({hasText:"enregistrée"}).waitFor();
    await page.locator("#loadExpenses").click();
    await page.locator("#editExpense option").first().waitFor({state:"attached"});
    await page.locator("#openExpense").click();
    await page.locator("#correction").waitFor();
    await page.locator("#editLabel").fill("Synthetic corrigé");
    await page.locator("#editConfirmed").check();
    await page.locator("#correction button").click();
    await page.locator("#editResult").filter({hasText:"corrigée"}).waitFor();
    await page.locator("#planAmount").fill("-20");await page.locator("#planLabel").fill("Synthetic épargne");
    await page.locator("#planDate").fill(end);await page.locator("#planKind").selectOption("saving");
    await page.locator("#planConfirmed").check();await page.locator("#plan button").click();
    await page.locator("#planSaved").filter({hasText:"programmé"}).waitFor();
    await page.locator("#documents").setInputFiles({name:"synthetic.csv",mimeType:"text/csv",buffer:Buffer.from("Date;Libelle;Montant\n01/12/2026;ZXY_TEST_A;-12,34\n02/12/2026;ZXY_TEST_B;-15,23\n")});
    await page.locator("#importForm button").click();
    await page.locator("#importResult").filter({hasText:"ready"}).waitFor();
    await page.locator("#commitImport").click();
    await page.locator("#importResult").filter({hasText:"Lot validé"}).waitFor();
    await page.locator("#loadInbox").click();
    await page.locator("#pending input").first().waitFor();
    assert.equal(await page.locator("#pending input").count(),2);
    for(const box of await page.locator("#pending input").all())await box.check();
    await page.locator("#reviewCategory").selectOption("Alimentation");await page.getByRole("button",{name:"Prévisualiser la sélection"}).click();
    await page.locator("#classifyResult").filter({hasText:"Nouvelle catégorie"}).waitFor();
    await page.locator("#commitReview").click();
    await page.locator("#classifyResult").filter({hasText:"2 mouvements validés"}).waitFor();
    await page.locator("#scenarioStart").fill("2027-01");await page.locator("#scenarioOpening").fill("1000");
    await page.locator("#addFlow").click();
    const row=page.locator("#scenarioFlows fieldset");
    await row.locator('[data-key="label"]').fill("Loyer fictif");await row.locator('[data-key="kind"]').selectOption("rent");
    await row.locator('[data-key="amount"]').fill("-200");await row.locator('[data-key="end"]').fill("2027-03");
    await page.locator("#scenario button").last().click();
    await page.locator("#scenarioResult").filter({hasText:"Clôture conditionnelle"}).waitFor();
    assert.equal(await page.locator("#scenarioTable tbody tr").count(),36);
    await page.locator("#baseline").click();
    await row.locator('[data-key="end"]').fill("2027-02");await page.locator("#scenario button").last().click();
    await page.locator("#comparison").filter({hasText:"Écart de clôture"}).waitFor();
    for(const width of [320,375,393,430,768,1280]){
      await page.setViewportSize({width,height:852});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),"overflow at "+width);
    }
    const sw=await page.evaluate(async()=> {
      const registrations=await navigator.serviceWorker.getRegistrations();
      const names=await caches.keys();
      const requests=[];for(const name of names)for(const req of await (await caches.open(name)).keys())requests.push(new URL(req.url).pathname);
      return {registered:registrations.some(r=>r.scope.endsWith("/v7/")),requests};
    });
    assert(sw.registered,"V7 worker is not registered");
    assert(!sw.requests.some(path=>path.startsWith("/api/")),"API response cached");
    assert.deepEqual(errors,[]);
    console.log("PASS: mobile Chromium, operational paths including correction, 36-month comparison, six responsive widths, PWA no API caches");
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exit(1);});
