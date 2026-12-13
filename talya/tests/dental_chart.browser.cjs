/* Local demo fixture JSON contains dentist, physician, and other test login accounts. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {base, playwright} = require('./browser_support.cjs');
const fixture = JSON.parse(fs.readFileSync(process.env.TALYA_DENTAL_DEMO));
const tab = '[data-fieldname="custom_talya_dental_tab"][role="tab"]';
const chart = '.talya-dental-chart';
const marker = `Demo restoration ${Date.now()}`;
const encounter = name => `${base}/desk/patient-encounter/${encodeURIComponent(name)}`;

async function signedIn(browser, account, width = 1280) {
  const context = await browser.newContext({viewport: {width, height: 900}});
  const page = await context.newPage();
  await page.goto(`${base}/login`);
  const status = await page.evaluate(async ({user, password}) => {
    const response = await fetch('/api/method/login', {method: 'POST', body: new URLSearchParams({usr: user, pwd: password})});
    return response.status;
  }, account);
  assert.equal(status, 200);
  return page;
}

async function openChart(page, name) {
  await page.goto(encounter(name));
  await page.locator(tab).waitFor({state: 'visible'});
  await page.locator(tab).click();
  await page.locator(chart).waitFor({state: 'visible'});
  return page.locator(chart);
}

async function api(page, method, params = {}, http = 'GET') {
  return page.evaluate(async ({method, params, http}) => {
    const headers = http === 'POST' ? {'X-Frappe-CSRF-Token': frappe.csrf_token} : {};
    const data = new URLSearchParams(params);
    const path = method.startsWith('/') ? method : `/api/method/talya.dental_chart.${method}`;
    const result = await fetch(http === 'GET' ? `${path}?${data}` : path,
      {method: http, headers, ...(http === 'POST' ? {body: data} : {})});
    return {status: result.status, body: await result.json()};
  }, {method, params, http});
}

async function setDeskLanguage(page, language) {
  await page.evaluate(language => frappe.db.set_value('User', frappe.session.user, 'language', language), language);
}

(async () => {
  const browser = await playwright.chromium.launch({args: ['--host-resolver-rules=MAP talya.localhost 127.0.0.1']});
  try {
    const page = await signedIn(browser, fixture.dentist);
    let pane = await openChart(page, fixture.current);
    assert.equal(await pane.locator('[data-tooth]').count(), 52);
    await pane.locator('[data-mode=permanent]').click();
    assert.equal(await pane.locator('[data-tooth]').count(), 32);
    await pane.locator('[data-mode=primary]').click();
    assert.equal(await pane.locator('[data-tooth]').count(), 20);
    await pane.locator('[data-mode=mixed]').click();
    await pane.locator('[data-tooth="11"]').click();
    const previous = pane.getByRole('region', {name: 'Previous visits'});
    await previous.getByText('Previous visit demo finding').waitFor();
    assert.equal(await previous.locator('[data-edit]').count(), 0);
    assert.equal(await previous.getByText('Restricted dentist demo finding').count(), 0);
    assert.equal(await previous.getByText('Future visit demo finding').count(), 0);
    await pane.locator('[data-tooth="51"]').click();
    await pane.getByRole('heading', {name: 'Tooth 51', exact: true}).waitFor();
    await pane.locator('[data-add]').click();
    await pane.locator('input[name=finding_or_procedure]').fill(marker);
    await pane.locator('select[name=surface]').selectOption('Mesial');
    await pane.locator('select[name=status]').selectOption('Planned');
    await pane.locator('textarea[name=notes]').fill('Mixed dentition demo notes');
    await pane.getByRole('button', {name: 'Save dental entry'}).click();
    await pane.getByText(marker).waitFor();
    assert.equal(await pane.locator('[data-tooth="51"]').getAttribute('data-charted'), 'true');

    pane = await openChart(page, fixture.current);
    await pane.locator('[data-tooth="51"]').click();
    const current = pane.getByRole('region', {name: 'Current encounter'});
    const record = current.locator('article').filter({hasText: marker});
    await record.getByText('Mixed dentition demo notes').waitFor();
    await record.locator('[data-edit]').click();
    await pane.locator('select[name=status]').selectOption('Completed');
    await pane.getByRole('button', {name: 'Save dental entry'}).click();
    await record.getByText('Completed', {exact: false}).waitFor();

    const read = await api(page, 'get_tooth', {encounter: fixture.current, tooth_code: '51'});
    const savedEntry = read.body.message.current.find(row => row.finding_or_procedure === marker);
    assert.equal(savedEntry.tooth_code,'51');
    assert.equal(savedEntry.surface, 'Mesial');
    assert.equal(savedEntry.status, 'Completed');
    assert.equal((await api(page, 'get_tooth', {encounter: fixture.current, tooth_code: '56'})).status, 417);
    assert.equal((await api(page, `/api/resource/Talya%20Dental%20Chart%20Entry/${savedEntry.name}`)).status, 403);
    assert.equal((await api(page, 'save_entry', {encounter: fixture.prior, entry: savedEntry.name,
      tooth_code: '51', finding_or_procedure:'Cross-encounter write', status:'Planned', modified:savedEntry.modified}, 'POST')).status, 403);

    const unauthorized = await signedIn(browser, fixture.physician);
    await unauthorized.goto(encounter(fixture.gp));
    await unauthorized.waitForFunction(name => window.cur_frm?.doc?.name === name, fixture.gp);
    assert.equal(await unauthorized.locator(tab).isVisible(), false);
    assert.equal((await api(unauthorized, 'get_tooth', {encounter:fixture.gp,tooth_code:'11'})).status, 403);
    assert.equal((await api(unauthorized, 'save_entry', {encounter:fixture.gp,tooth_code:'11',finding_or_procedure:'Blocked',status:'Planned'}, 'POST')).status, 403);

    const differentDentist = await signedIn(browser, fixture.other);
    await openChart(differentDentist, fixture.other_encounter);
    const otherContext = await api(differentDentist, 'get_chart_context', {encounter:fixture.current});
    assert.deepEqual(otherContext.body.message, {allowed:false});
    assert.equal((await api(differentDentist, 'get_tooth', {encounter:fixture.current,tooth_code:'51'})).status, 403);

    const originalLanguage = await page.evaluate(() => frappe.boot.lang);
    await setDeskLanguage(page, 'ar');
    try {
      const mobile = await signedIn(browser, fixture.dentist, 390);
      const arabic = await openChart(mobile, fixture.current);
      await arabic.getByRole('heading', {name:'مخطط الأسنان'}).waitFor();
      assert.equal(await mobile.locator('html').getAttribute('dir'), 'rtl');
      const orientation = await arabic.evaluate(el => {
        const labels = [...el.querySelectorAll('.talya-dental-orientation span')];
        const jaws = [...el.querySelectorAll('.talya-dental-jaw')].map(arch => [...arch.querySelectorAll('[data-tooth]')].map(t=>t.dataset.tooth));
        const scroll = el.querySelector('.talya-dental-scroll');
        return {labels: labels.map(label=>label.textContent), leftFirst: labels[0].offsetLeft < labels[1].offsetLeft,
          direction: getComputedStyle(scroll).direction, jaws, horizontalScroll:scroll.scrollWidth>scroll.clientWidth};
      });
      assert.deepEqual(orientation.labels,['يمين المريض','يسار المريض']);
      assert.ok(orientation.leftFirst && orientation.horizontalScroll);
      assert.equal(orientation.direction, 'ltr');
      assert.deepEqual(orientation.jaws.map(row=>[row[0], row.at(-1)]),[['18','28'],['48','38'],['55','65'],['85','75']]);
      await arabic.locator('[data-tooth="51"]').click();
      await arabic.getByRole('heading', {name:'السن 51', exact:true}).waitFor();
    } finally {
      await setDeskLanguage(page, originalLanguage);
    }
    console.log('Dental chart passed in Desk: mixed FDI, save/reload/edit, scoped history, permissions and mobile Arabic orientation.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
