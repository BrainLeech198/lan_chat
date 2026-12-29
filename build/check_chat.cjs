const { chromium } = require('playwright');

async function check() {
  const browser = await chromium.launch({channel: 'chrome'});
  try {
    const a = await browser.newPage();
    const b = await browser.newPage();
    await a.route('**/api/me', route => route.abort(), {times: 1});
    await a.route('**/api/history', route => route.fulfill({status: 500}));
    for (const [page, name] of [[a, '甲'], [b, '乙']]) {
      page.setDefaultTimeout(12000);
      await page.goto(process.argv[2]);
      await page.fill('#nickname', name);
      await page.click('#nickname-form button');
      await page.waitForSelector('#connection.connected');
    }
    for (const [sender, receiver, text] of [[a,b,'hello'], [b,a,'收到']]) {
      await sender.fill('#text', text);
      await sender.click('#composer button[type=submit]');
      await receiver.locator('#messages').getByText(text, {exact:true}).waitFor();
    }
    await b.reload();
    await b.waitForSelector('#connection.connected');
    await b.locator('#messages').getByText('hello', {exact:true}).waitFor();
    console.log('Browser chat OK');
  } finally {
    await browser.close();
  }
}
check().catch(error => {console.error(error); process.exitCode = 1;});
