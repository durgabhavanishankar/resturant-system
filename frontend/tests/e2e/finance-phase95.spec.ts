import {test,expect,type Page} from '@playwright/test';
import {readFile} from 'node:fs/promises';
const ownerRid=process.env.PHASE95_BROWSER_RESTAURANT||'';
const rbacRid=process.env.PHASE95_BROWSER_RBAC_RESTAURANT||'';

function restaurantFor(role:string):string {
 const id=role==='OWNER'?ownerRid:rbacRid;
 if(!id)throw Error(`Missing browser restaurant fixture for ${role}`);
 return id;
}
async function login(page:Page,role='OWNER'){
 const email=process.env[`PHASE93_AUTH_${role}_EMAIL`];
 const password=process.env[`PHASE93_AUTH_${role}_PASSWORD`];
 if(!email||!password)throw Error(`Missing dedicated browser credentials for ${role}`);
 restaurantFor(role);
 await page.goto('/login');
 await page.getByLabel('Email address').fill(email);
 await page.getByLabel('Password',{exact:true}).fill(password);
 await page.getByRole('button',{name:'Sign in'}).click();
 await expect(page).toHaveURL(/\/dashboard$/, {timeout:30000});
}
async function workspace(page:Page,role='OWNER'){
 const rid=restaurantFor(role);
 await login(page,role);
 await page.goto('/dashboard/payments');
 await expect(page.getByRole('heading',{name:'Payments & reconciliation'})).toBeVisible();
 const restaurant = page.getByRole('combobox', {
  name: 'Restaurant',
  exact: true,
});

await expect(restaurant).toBeVisible({
  timeout: 30000,
});

await expect.poll(
  async () => restaurant.locator('option').evaluateAll(
    options => options.map(
      option => (option as HTMLOptionElement).value
    )
  ),
  {
    timeout: 30000,
    message: 'Configured restaurant must be available to the authenticated user',
  }
).toContain(rid);

await restaurant.selectOption({ value: rid });

await expect(restaurant).toHaveValue(rid);
}
async function tab(page:Page,name:string){
 await page.getByRole('button',{name,exact:true}).click();
 await expect(page.getByRole('heading',{name,exact:true})).toBeVisible();
}
async function ready(page:Page,role='OWNER'){
 await workspace(page,role);
 await expect(page.getByRole('status').filter({hasText:new RegExp(`^${role.toLowerCase()}$`)})).toBeVisible({timeout:30000});
}
test.describe.configure({timeout:90000});
test('anonymous financial route redirects',async({page})=>{
 await page.goto('/dashboard/payments');await expect(page).toHaveURL(/\/login$/);
});
test('owner navigation persistence and logout',async({page})=>{
 await login(page);await page.getByRole('link',{name:'Payments',exact:true}).click();
 await expect(page).toHaveURL(/\/dashboard\/payments$/);await page.reload();
 await expect(page.getByRole('heading',{name:'Payments & reconciliation'})).toBeVisible();
 await page.getByRole('button',{name:'Sign out'}).click();await expect(page).toHaveURL(/\/login$/);
});
for(const role of ['OWNER','ADMIN','MANAGER','CASHIER'])test(`${role} financial access`,async({page})=>{
 await ready(page,role);await expect(page.getByRole('button',{name:'collections',exact:true})).toBeVisible();
 await tab(page,'reconciliation');
 if(role==='CASHIER')await expect(page.getByRole('button',{name:'Export transaction CSV'})).toHaveCount(0);
 else await expect(page.getByRole('button',{name:'Export transaction CSV'})).toBeVisible();
});
for(const role of ['WAITER','KITCHEN'])test(`${role} financial access denied`,async({page})=>{
 await workspace(page,role);await expect(page.getByRole('alert').filter({hasText:'Financial access denied'})).toBeVisible();
 await expect(page.getByRole('button',{name:'collections',exact:true})).toHaveCount(0);
});
test('live reconciliation reports and CSV',async({page})=>{
 await ready(page);await tab(page,'reconciliation');
 for(const report of ['daily','methods','staff','invoices','transactions','summary']){
 const response=page.waitForResponse(r=>r.url().includes(`/payments/reconciliation/${report}?`)&&r.request().method()==='GET');
 await page.getByRole('combobox',{name:'Report',exact:true}).selectOption(report);expect((await response).status()).toBe(200);
 }
 const download=page.waitForEvent('download');await page.getByRole('button',{name:'Export transaction CSV'}).click();
 const file=await download;expect(file.suggestedFilename()).toBe('reconciliation.csv');
 const path=await file.path();expect((await readFile(path,'utf8')).split(/\r?\n/)[0]).toContain('invoice_number');
});
test('live history and receipt PDF',async({page})=>{
 await ready(page);const response=page.waitForResponse(r=>r.url().includes('/payments/transactions?')&&r.request().method()==='GET');
 await tab(page,'transactions');expect((await response).status()).toBe(200);
 const row=page.getByRole('row').filter({has:page.getByRole('button',{name:'Select',exact:true})}).first();
 const paymentId=(await row.getByRole('cell').first().innerText()).trim();
 expect(paymentId).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i);

 const refundableResponse=page.waitForResponse(r=>
  new URL(r.url()).pathname.endsWith(`/payments/transactions/${paymentId}/refundable`) &&
  r.request().method()==='GET',
  {timeout:30000}
 );

 const refundsResponse=page.waitForResponse(r=>
  new URL(r.url()).pathname.endsWith(`/payments/transactions/${paymentId}/refunds`) &&
  r.request().method()==='GET',
  {timeout:30000}
 );

 const [refundable,refunds]=await Promise.all([
  refundableResponse,
  refundsResponse,
  row.getByRole('button',{name:'Select',exact:true}).click()
 ]);

 expect(refundable.status(),'Refundable balance API').toBe(200);
 expect(refunds.status(),'Payment refund history API').toBe(200);
 await expect(page.getByRole('heading',{name:'Selected payment'})).toBeVisible();
 const download=page.waitForEvent('download');await page.getByRole('button',{name:'Download receipt'}).click();
 const file=await download;expect((await readFile(await file.path())).subarray(0,5).toString()).toBe('%PDF-');
});
for(const width of [390,768,1440])test(`financial viewport ${width}`,async({page})=>{
 await page.setViewportSize({width,height:900});await ready(page);
 await expect(page.getByRole('combobox',{name:'Restaurant',exact:true})).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
});
