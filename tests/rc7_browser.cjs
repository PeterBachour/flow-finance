/* End-to-end smoke test. Run with a disposable DB and a random loopback port. */
const {chromium} = require("playwright");
const {spawn} = require("node:child_process");
const {randomUUID} = require("node:crypto");
const {mkdtempSync} = require("node:fs");
const {tmpdir} = require("node:os");
const {join} = require("node:path");
const assert = require("node:assert/strict");
const password = randomUUID();
const dir = mkdtempSync(join(tmpdir(), "flow-rc-"));
const server = spawn(process.env.PYTHON || "python", ["-u","-c",`
import os, socket, uvicorn
s = socket.socket()
s.bind(('127.0.0.1', 0))
os.environ['FLOW_ORIGIN'] = 'http://127.0.0.1:' + str(s.getsockname()[1])
print(os.environ['FLOW_ORIGIN'])
uvicorn.Server(uvicorn.Config('app.main:app', access_log=False)).run(sockets=[s])
`], {env:{...process.env,FLOW_DB_PATH:join(dir,"test.sqlite"),FLOW_PASSWORD:password},
    stdio:["ignore","pipe","pipe"]});

(async()=>{
  let browser;
  try {
    let origin;
    server.stdout.on("data", data=>{origin=String(data).trim();});
    await new Promise((resolve,reject)=>{
      server.on("error", reject);
      server.on("exit", code=>reject(Error("server exited "+code)));
      server.stderr.on("data", data=>{
        if(String(data).includes("Application startup complete")) resolve();
        else process.stderr.write(data);
      });
    });
    assert.match(origin,/^http:\/\/127\.0\.0\.1:\d+$/);
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,headless:true});
    const page=await browser.newPage({viewport:{width:393,height:852},isMobile:true,hasTouch:true,
      httpCredentials:{username:"flow",password,origin}});
    const errors=[];
    page.on("pageerror", e=>{console.error(e.message);errors.push(String(e));});
    page.on("response", r=>{if(r.status()>=400)console.error(r.status(),r.url());});
    page.setDefaultTimeout(9000);
    page.on("response", async r=>{
      if(r.url().endsWith("/projection")) console.log((await r.json()).status);
    });
    await page.goto(origin+"/");
    await page.fill("#accountName","Synthetic");
    await Promise.all([page.waitForEvent("load"),page.click("#createAccount button")]);
    await page.locator("#account option").first().waitFor({state:"attached"});
    await page.check("#scopeConfirmed");
    await Promise.all([page.waitForEvent("load"),page.click("#scopeForm button")]);
    await page.locator("#account option").first().waitFor({state:"attached"});
    await page.fill("#daily","10");
    await page.fill("#covered",new Date(Date.now()+60*86400000).toISOString().slice(0,10));
    await page.check("#reconciled");
    await page.check("#calendar");
    await page.click("#review button");
    await page.locator("#result").filter({hasText:"suspendue"}).waitFor();
    await page.fill("#balanceAmount","1000");
    await page.fill("#balanceDate",new Intl.DateTimeFormat("sv-SE",{timeZone:"Europe/Paris"}).format(new Date()));
    await page.check("#bankConfirmed");
    await page.click("#balanceForm button");
    await page.locator("#balanceSaved").filter({hasText:"actualisé"}).waitFor();
    await page.check("#reconciled");
    await page.check("#calendar");
    await page.click("#review button");
    await page.locator("#result").filter({hasText:"Disponible hors budget"}).waitFor();
    await page.waitForFunction(()=>navigator.serviceWorker.controller);
    const keys=await page.evaluate(async()=>Promise.all((await caches.keys()).map(async k=>
      (await (await caches.open(k)).keys()).map(r=>new URL(r.url).pathname))));
    assert(keys.flat().includes("/"));
    assert(!keys.flat().some(p=>p.startsWith("/api/")));
    await page.click('a[href="/legacy/"]');
    await page.waitForSelector("#app");
    await page.click('a[href="/"]');
    await page.waitForSelector("#review");
    assert.deepEqual(errors,[]);
    console.log("OK mobile, account, blocked and confirmed projection, SW cache, legacy");
  } finally {
    if(browser) await browser.close();
    server.kill();
  }
})().catch(err=>{console.error(err);process.exitCode=1;});
