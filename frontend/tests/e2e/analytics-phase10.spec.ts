import {readFile} from 'node:fs/promises';
import {unzipSync,strFromU8} from 'fflate';
import {test,expect,type Page} from '@playwright/test';
test('anonymous analytics redirects',async({page})=>{await page.goto('/dashboard/analytics');await expect(page).toHaveURL(/\/login$/);});

for(const role of ['OWNER','ADMIN','MANAGER','CASHIER','WAITER','KITCHEN'])test(`${role} analytics authorization`,async({page})=>{
 test.setTimeout(120000);
 const email=process.env[`PHASE93_AUTH_${role}_EMAIL`],password=process.env[`PHASE93_AUTH_${role}_PASSWORD`];
 const rid=process.env[role==='OWNER'?'PHASE95_BROWSER_RESTAURANT':'PHASE95_BROWSER_RBAC_RESTAURANT'];
 if(!email||!password||!rid)throw Error('Missing live browser fixture');
 await page.goto('/login');await page.getByLabel('Email address').fill(email);await page.getByLabel('Password',{exact:true}).fill(password);await page.getByRole('button',{name:'Sign in'}).click();await expect(page).toHaveURL(/\/dashboard$/,{timeout:30000});
 await page.goto('/dashboard/analytics');const select=page.getByRole('combobox',{name:'Restaurant',exact:true});
 await expect.poll(async()=>select.locator('option').evaluateAll(o=>o.map(x=>(x as HTMLOptionElement).value)),{timeout:30000}).toContain(rid);await select.selectOption(rid);
 if(['OWNER','ADMIN','MANAGER'].includes(role)){await expect(page.getByRole('status')).toHaveText(role.toLowerCase(),{timeout:30000});await expect(page.getByText('Timezone:',{exact:false})).toBeVisible();}else{await expect(page.getByRole('alert').filter({hasText:'Analytics access denied'})).toContainText('Analytics access denied',{timeout:30000});await expect(page.getByText('Timezone:',{exact:false})).toHaveCount(0);}
});

async function ownerWorkspace(page:Page){
 const email=process.env.PHASE93_AUTH_OWNER_EMAIL,password=process.env.PHASE93_AUTH_OWNER_PASSWORD,rid=process.env.PHASE95_BROWSER_RESTAURANT;
 if(!email||!password||!rid)throw Error('Missing owner fixture');
 await page.goto('/login');await page.getByLabel('Email address').fill(email);await page.getByLabel('Password',{exact:true}).fill(password);await page.getByRole('button',{name:'Sign in'}).click();await expect(page).toHaveURL(/\/dashboard$/,{timeout:30000});
 await page.goto('/dashboard/analytics');const select=page.getByRole('combobox',{name:'Restaurant',exact:true});await expect.poll(async()=>select.locator('option').evaluateAll(o=>o.map(x=>(x as HTMLOptionElement).value)),{timeout:30000}).toContain(rid);await select.selectOption(rid);await expect(page.getByRole('status')).toHaveText('owner',{timeout:30000});
}
for(const width of [390,768,1440])test(`analytics viewport ${width}`,async({page})=>{test.setTimeout(120000);await page.setViewportSize({width,height:900});await ownerWorkspace(page);await expect(page.getByRole('heading',{name:'Analytics & reports'})).toBeVisible();expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width+1);});
test('live analytics CSV Excel PDF downloads',async({page})=>{test.setTimeout(180000);await ownerWorkspace(page);const reportSelect=page.getByRole('combobox',{name:'Report',exact:true});await reportSelect.selectOption('sales',{timeout:30000});await expect(reportSelect).toHaveValue('sales');await expect(page.getByText('Timezone:',{exact:false})).toBeVisible({timeout:30000});await expect(page.getByRole('button',{name:'Download Excel'})).toBeEnabled({timeout:30000});for(const [name,extension] of [['Export CSV (all currencies)','csv'],['Download Excel','xlsx'],['Download PDF','pdf']]){const pending=page.waitForEvent('download',{timeout:60000});await page.getByRole('button',{name,exact:true}).click();const download=await pending;expect(download.suggestedFilename()).toBe('sales.'+extension);const file=await download.path();if(!file)throw Error('Download missing');const bytes=await readFile(file);if(extension==='xlsx'){const parts=unzipSync(bytes);expect(strFromU8(parts['xl/worksheets/sheet1.xml'])).toContain('sales');}else if(extension==='pdf'){expect(bytes.subarray(0,5).toString()).toBe('%PDF-');}else{expect(bytes.length).toBeGreaterThan(0);expect(bytes.toString()).not.toContain('<html');}}});
