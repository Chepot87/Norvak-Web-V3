import { test, expect } from '@playwright/test';

const pages = ['index.html', 'work.html', 'services.html', 'about.html', 'contact.html'];
const widths = [320, 375, 412, 768, 1024, 1366, 1920, 2560];
const themes = ['neon', 'navy', 'light'];
const languages = ['en', 'es'];

// Never open external project pages or send actual inquiries during CI.
test.beforeEach(async ({ page, baseURL }) => {
  const origin = new URL(baseURL).origin;
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    return url.origin === origin || !['http:', 'https:'].includes(url.protocol)
      ? route.continue() : route.abort();
  });
});

async function openMenu(page) {
  const button = page.locator('.menu-toggle');
  if (await button.isVisible() && await button.getAttribute('aria-expanded') !== 'true') {
    await button.click();
  }
}

for (const width of widths) {
  for (const lang of languages) {
    for (const theme of themes) {
      for (const path of pages) {
        test(`layout ${path} ${width}px ${lang} ${theme}`, async ({ page }) => {
          await page.setViewportSize({ width, height: 900 });
          await page.addInitScript(({lang, theme}) => {
            localStorage.setItem('norvak-language', lang);
            localStorage.setItem('norvak-appearance', theme);
          }, {lang, theme});
          const errors = [];
          page.on('pageerror', error => errors.push(error.message));
          const response = await page.goto('/' + path);
          expect(response?.ok()).toBeTruthy();
          await expect(page.locator('html')).toHaveAttribute('lang', lang);
          await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
          await expect(page.locator('main h1')).toBeVisible();
          await page.evaluate(() => document.fonts.ready);
          const layout = await page.evaluate(() => {
            const root = document.documentElement;
            const heading = document.querySelector('main h1');
            const bounds = heading.getBoundingClientRect();
            const range = document.createRange();
            range.selectNodeContents(heading);
            const overflow = [...range.getClientRects()].filter(r => r.width > 0 && (r.left < -2 || r.right > innerWidth + 2)).map(r => ({ left: Math.round(r.left), right: Math.round(r.right) }));
            return { viewport: root.clientWidth, scroll: root.scrollWidth, heading: { left: bounds.left, right: bounds.right }, overflow };
          });
          expect.soft(layout.scroll, JSON.stringify(layout)).toBeLessThanOrEqual(layout.viewport + 1);
          expect.soft(layout.overflow, 'Heading text extends outside viewport').toEqual([]);
          expect.soft(errors, 'Uncaught JavaScript errors').toEqual([]);
          await expect(page.locator('footer')).toContainText('Simple. Effective. Beautiful.');
          if (path === 'index.html') {
            await expect(page.locator('.home-project-grid .project-card:visible')).toHaveCount(width <= 680 ? 4 : 6);
          }
          if (path === 'contact.html') {
            await expect(page.locator('#brief-form')).toBeVisible();
            await expect(page.locator('#brief-fields')).toHaveJSProperty('disabled', false);
            await expect(page.locator('#brief-form [name="name"]')).toBeEnabled();
          }
        });
      }
    }
  }
}

test('mobile menu, keyboard dismissal and navigation', async ({ page }) => {
  await page.setViewportSize({width: 375, height: 812});
  await page.goto('/');
  const toggle = page.locator('.menu-toggle');
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await toggle.click();
  await expect(page.locator('#main-nav')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await expect(toggle).toBeFocused();
  await toggle.click();
  await page.locator('#main-nav a[href="work.html"]').click();
  await expect(page).toHaveURL(/work\.html$/);
  await expect(page.locator('.menu-toggle')).toHaveAttribute('aria-expanded', 'false');
});

test('language and appearance survive navigation and reload', async ({ page }) => {
  await page.setViewportSize({width: 375, height: 812});
  await page.goto('/');
  await openMenu(page);
  await page.locator('[data-lang="es"]').click();
  await page.locator('.appearance-picker select').selectOption('light');
  await expect(page.locator('html')).toHaveAttribute('lang', 'es');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await page.locator('#main-nav a[href="services.html"]').click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'es');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await openMenu(page);
  await page.locator('[data-lang="en"]').click();
  await page.locator('.appearance-picker select').selectOption('navy');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'navy');
});

test('portfolio filters and experimental showcase', async ({ page }) => {
  await page.goto('/work.html');
  const cards = page.locator('.project-card[data-category]');
  const total = await cards.count();
  for (const category of ['business','tools','all']) {
    await page.locator(`[data-filter="${category}"]`).click();
    const expected = category === 'all' ? total : await page.locator(`[data-category="${category}"]`).count();
    await expect(page.locator('.project-card[data-category]:visible')).toHaveCount(expected);
    await expect(page.locator('#filter-status')).toHaveText(`${expected} projects`);
    await expect(page.locator('#creative-lab')).toBeVisible();
  }
});

test('contact prepares bilingual messages without sending', async ({ page }) => {
  await page.goto('/contact.html?service=05');
  await expect(page.locator('#service')).toHaveValue('05');
  await page.locator('#name').fill('QA Test');
  await page.locator('#email').fill('qa@example.invalid');
  await page.locator('#business').fill('Example & Co');
  await page.locator('#message').fill('Testing an example digital tool.');
  await page.locator('#brief-form button[type="submit"]').click();
  await expect(page.locator('#brief-result')).toBeVisible();
  await expect(page.locator('#brief-preview')).toHaveValue(/QA Test/);
  const whatsapp = await page.locator('#brief-whatsapp').getAttribute('href');
  expect(new URL(whatsapp).searchParams.get('text')).toContain('Example & Co');
  const email = await page.locator('#brief-email').getAttribute('href');
  expect(new URL(email).searchParams.get('body')).toContain('QA Test');
  await openMenu(page);
  await page.locator('[data-lang="es"]').click();
  await expect(page.locator('#brief-preview')).toHaveValue(/Nombre: QA Test/);
  await page.locator('#message').fill('Changed example inquiry.');
  await expect(page.locator('#brief-result')).toBeHidden();
  await expect(page).toHaveURL(/contact\.html\?service=05$/);
});

test('contact rejects whitespace-only names', async ({ page }) => {
  await page.goto('/contact.html');
  await page.locator('#name').fill('   ');
  await page.locator('#message').fill('This is a valid example message.');
  await page.locator('#brief-form button[type="submit"]').click();
  await expect(page.locator('#brief-result')).toBeHidden();
  expect(await page.locator('#name').evaluate(el => el.validity.customError)).toBe(true);
});

test('no JavaScript: navigation and direct contact remain available', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ javaScriptEnabled: false, baseURL });
  const origin = new URL(baseURL).origin;
  try {
    await context.route('**/*', route => {
      const url = new URL(route.request().url());
      return url.origin === origin || !['http:', 'https:'].includes(url.protocol)
        ? route.continue() : route.abort();
    });
    const page = await context.newPage();
    for (const width of [375, 1366]) {
      await page.setViewportSize({ width, height: 900 });
      await page.goto('/contact.html');
      await expect(page.locator('#brief-form')).toBeHidden();
      // A fieldset is a grouping element, not an individual interactive control.
      // Verify its native disabled property and effective disabled state of every control.
      await expect(page.locator('#brief-fields')).toHaveJSProperty('disabled', true);
      const controls = page.locator('#brief-fields input, #brief-fields select, #brief-fields textarea, #brief-fields button');
      expect(await controls.count()).toBeGreaterThan(0);
      for (const control of await controls.all()) await expect(control).toBeDisabled();
      expect(await page.locator('#brief-form').evaluate(form => [...new FormData(form)].length)).toBe(0);
      await expect(page.locator('#brief-fallback')).toBeVisible();
      await expect(page.locator('.contact-channel[href^="mailto:"]')).toBeVisible();
      await expect(page.locator('.contact-channel[href^="https://wa.me/"]')).toBeVisible();
      await expect(page.locator('#main-nav a[href="index.html"]')).toBeVisible();
    }
  } finally { await context.close(); }
});

test('all seven branded cover effects activate and honor reduced motion', async ({ page }) => {
  await page.goto('/work.html');
  const covers = page.locator('a.brand-cover');
  await expect(covers).toHaveCount(7);
  for (const cover of await covers.all()) {
    await cover.hover();
    await expect(cover.locator('.cover-lift')).toHaveCSS('opacity', '1');
    await cover.focus();
    await expect(cover.locator('.cover-lift')).toHaveCSS('opacity', '1');
  }
  await page.emulateMedia({ reducedMotion: 'reduce' });
  for (const cover of await covers.all()) {
    await cover.hover();
    await expect(cover.locator('.cover-lift')).toHaveCSS('transform', 'none');
    await expect(cover.locator('.cover-lift')).toHaveCSS('transition-duration', '0s');
  }
});


// Regression: the original light-mode badge and form-label readability defects.
function contrast(foreground, background) {
  const luminance = color => {
    const rgb = color.match(/[\d.]+/g).slice(0, 3).map(Number).map(v => {
      const s = v / 255;
      return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2];
  };
  const a = luminance(foreground), b = luminance(background);
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}
for (const width of [375, 1366]) {
  test(`light-mode contrast regression at ${width}px`, async ({ page }) => {
    await page.setViewportSize({width, height: 900});
    await page.addInitScript(() => localStorage.setItem('norvak-appearance', 'light'));
    for (const path of ['index.html', 'work.html']) {
      await page.goto('/' + path);
      await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
      const badges = page.locator('.project-kind:visible');
      expect(await badges.count()).toBeGreaterThan(0);
      for (const badge of await badges.all()) {
        const colors = await badge.evaluate(el => {
          const css = getComputedStyle(el);
          return { text: css.color, bg: css.backgroundColor };
        });
        expect(colors.bg).toBe('rgb(255, 255, 255)');
        expect(contrast(colors.text, colors.bg), path + ' project badge').toBeGreaterThanOrEqual(4.5);
      }
    }
    await page.goto('/contact.html');
    const labels = page.locator('#brief-fields label');
    expect(await labels.count()).toBeGreaterThan(0);
    for (const label of await labels.all()) {
      const colors = await label.evaluate(el => ({
        text: getComputedStyle(el).color,
        bg: getComputedStyle(el.closest('.brief-card')).backgroundColor,
      }));
      expect(colors.bg).toBe('rgb(255, 255, 255)');
      expect(contrast(colors.text, colors.bg), 'Contact label').toBeGreaterThanOrEqual(4.5);
    }
  });
}


// Founder artwork tag: contrast and caption clearance across all appearances.
for (const theme of themes) {
  for (const width of [320, 375, 1366]) {
    test(`founder artwork contrast and clearance ${width}px ${theme}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript(theme => localStorage.setItem('norvak-appearance', theme), theme);
      await page.goto('/about.html');
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
      const tag = page.locator('.founder-code');
      await expect(tag).toBeVisible();
      const colors = await tag.evaluate(el => {
        const css = getComputedStyle(el);
        return { text: css.color, bg: css.backgroundColor };
      });
      expect(contrast(colors.text, colors.bg)).toBeGreaterThanOrEqual(4.5);
      const bounds = await page.locator('.founder-graphic').evaluate(el => {
        const tag = el.querySelector('.founder-code').getBoundingClientRect();
        const caption = el.querySelector('p').getBoundingClientRect();
        const panel = el.getBoundingClientRect();
        return { tagBottom: tag.bottom, captionTop: caption.top,
          tagLeft: tag.left, tagRight: tag.right, panelLeft: panel.left, panelRight: panel.right };
      });
      expect(bounds.tagBottom).toBeLessThanOrEqual(bounds.captionTop);
      expect(bounds.tagLeft).toBeGreaterThanOrEqual(bounds.panelLeft);
      expect(bounds.tagRight).toBeLessThanOrEqual(bounds.panelRight);
    });
  }
}
