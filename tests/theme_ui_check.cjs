const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
const base = process.env.ALL2_UI_URL || 'http://127.0.0.1:8765';

async function checkTheme(page, light) {
    await page.waitForFunction(expected =>
        getComputedStyle(document.body).backgroundColor === expected,
        light ? 'rgb(243, 243, 243)' : 'rgb(0, 0, 0)', {timeout: 5000});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
}

(async () => {
    const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH,
        args: ['--no-sandbox', '--disable-dev-shm-usage']});
    try {
        const context = await browser.newContext({reducedMotion: 'reduce'});
        const errors = [];
        context.on('page', page => page.on('pageerror', error => errors.push(error.message)));
        await context.route('**/*', r => r.request().url().startsWith(base + '/') ? r.continue() : r.abort());
        await context.addInitScript(() => {
            window.Plyr = class { on() {} };
            window.Telegram = { WebApp: { initData: 'fixture', colorScheme: 'dark',
                onEvent(name, cb) { if (name === 'themeChanged') window.themeChanged = cb; } } };
        });
        const library = await context.newPage();
        const player = await context.newPage();
        await player.setViewportSize({width: 360, height: 800});
        await library.goto(base + '/dashboard');
        await library.locator('.grp-card').first().waitFor();
        await player.goto(base + '/fixture/watch');
        const toggle = '.topbar .theme-btn:not(.sel-fab)';
        await checkTheme(library, false);
        const group = library.locator('#results > .grp-card').first();
        await group.locator(':scope > .grp-master .grp-title-button').click();
        const title = group.locator(':scope > .grp-openhead .grp-open-title');
        await title.waitFor();
        assert.equal(await title.evaluate(el => getComputedStyle(el).color), 'rgb(255, 64, 71)');
        await library.click(toggle);
        await checkTheme(player, true);
        assert.equal(await title.evaluate(el => getComputedStyle(el).color), 'rgb(207, 0, 23)');
        await player.click('#theme-btn');
        await checkTheme(library, false);

        await library.goto(base + '/actors');
        const category = library.locator('[data-filter=cat] .catalog-toggle');
        await category.press('Enter');
        assert.equal(await category.getAttribute('aria-expanded'), 'true');
        await library.keyboard.press('Tab');
        assert.ok(await library.locator('#dir_cat_menu .cdd-item:focus').count());
        await library.keyboard.press('Escape');
        assert.equal(await category.getAttribute('aria-expanded'), 'false');
        assert.ok(await category.evaluate(el => el === document.activeElement));

        await player.goto(base + '/miniapp');
        await player.locator('#results .fc').first().waitFor();
        await checkTheme(player, false);
        await library.click(toggle);
        await checkTheme(player, true);
        await library.click(toggle);
        await checkTheme(player, false);
        await player.evaluate(() => { Telegram.WebApp.colorScheme = 'light'; window.themeChanged(); });
        await checkTheme(player, true);

        // Blocked storage should not prevent loading cards or changing themes.
        await library.addInitScript(() => Object.defineProperty(window, 'localStorage', {
            get() { throw new DOMException('Denied', 'SecurityError'); }
        }));
        await library.goto(base + '/dashboard');
        await library.locator('.grp-card').first().waitFor();
        await library.click(toggle);
        await checkTheme(library, true);
        assert.deepEqual(errors, []);
        console.log('Theme sync, keyboard filters, Mini App and blocked storage OK');
    } finally {
        await browser.close();
    }
})().catch(error => { console.error(error); process.exitCode = 1; });
