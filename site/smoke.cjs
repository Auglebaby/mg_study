// Optional browser regression, separate from the standard-library Pages build.
const { chromium } = require(process.env.PLAYWRIGHT_PATH || 'playwright');
const assert = require('node:assert/strict');
const base = new URL(process.argv[2] || 'http://localhost:8080/');
assert(base.pathname.endsWith('/'), 'Include the trailing slash in the site URL');

async function exercise(browser, viewport) {
  const page = await browser.newPage({ viewport, reducedMotion: 'reduce' });
  const failures = [];
  page.setDefaultTimeout(5000);
  page.on('pageerror', error => failures.push(error.message));
  page.on('console', message => {
    if (message.type() === 'error') failures.push(message.text());
  });
  page.on('requestfailed', request => failures.push(request.url()));
  page.on('response', response => {
    if (response.status() !== 200) failures.push(response.status() + ' ' + response.url());
  });
  await page.route('**/*', route => {
    if (route.request().url().startsWith(base.href)) return route.continue();
    failures.push('Outside site path ' + route.request().url());
    return route.abort();
  });
  const find = selector => page.locator(selector);
  const click = selector => find(selector).first().click();
  const count = async (selector, n) => assert.equal(await find(selector).count(), n, selector);
  const role = name => click('[data-role=' + name + ']');
  async function layout() {
    assert(await page.evaluate(() =>
      [document.documentElement, ...document.querySelectorAll('dialog[open]')]
        .every(el => el.scrollWidth <= el.clientWidth)), 'Horizontal overflow: ' + page.url());
  }

  await page.goto(base.href);
  await layout();
  await find('.plates').scrollIntoViewIfNeeded();
  await page.waitForFunction(() => [...document.images].every(img => img.complete && img.naturalWidth));
  await click('.plates button');
  await count('dialog[open]', 1);
  await page.keyboard.press('Escape');
  await count('.plates button:focus', 1);

  await page.goto(new URL('arch/', base).href);
  await layout();
  await click('.gateway button');
  assert.match(await find('#detail').innerText(), /Gateway/);
  await click('a[href="#dify"]');
  await find('#groups button').first().waitFor();
  await click('.node button');
  await layout();
  await click('a[href="#chains"]');
  await click('#next');
  await layout();

  await page.goto(new URL('demo/', base).href);
  await layout();
  await count('.timeline li', 6);
  const auth = '[data-object=authorization]';
  await click(auth);
  await layout();
  await count('[name=visible_scopes]', 9);
  await click('[value=fees]');
  await click('dialog .solid');
  await page.keyboard.press('Escape');
  await count(auth + ':focus', 1);
  await role('guardian');
  await count('[data-scope=fees]', 1);
  await count(auth, 0);
  await click('[data-object=documents]');
  await count('dialog .solid', 0);
  await page.keyboard.press('Escape');

  await role('student');
  await click(auth);
  await click('[value=fees]');
  await click('[name=can_confirm_documents]');
  await click('dialog .solid');
  await count('dialog .panel', 2);
  await click('dialog .solid');
  await role('guardian');
  await count('[data-scope=fees]', 0);
  await click('[data-object=documents]');
  await count('dialog .solid', 1);
  await page.keyboard.press('Escape');

  await role('employee');
  await find('select').selectOption('1');
  for (const name of ['employee', 'team_leader', 'manager', 'employee']) {
    await role(name);
    const text = await find('#workspace').textContent();
    assert.equal(await find('select').inputValue(), '1');
    assert(text.includes('waiting_api'));
    assert.equal(text.includes('心理关怀预警'), name !== 'employee');
    assert.equal(text.includes('业务高危预警'), name !== 'employee');
    assert.equal(text.includes('服务质量指标'), name === 'manager');
    await layout();
  }
  await role('student');
  await count('select', 0);
  await page.close();
  assert.deepEqual(failures, []);
  console.log(viewport.width + ' × ' + viewport.height + ' passed');
}

async function run() {
  const browser = await chromium.launch();
  try {
    await exercise(browser, { width: 1440, height: 900 });
    await exercise(browser, { width: 390, height: 844 });
  } finally {
    await browser.close();
  }
}

run().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
