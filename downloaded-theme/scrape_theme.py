#!/usr/bin/env python3
"""
Run this on YOUR LOCAL MACHINE where you can see the browser window.
This will open a visible Chrome window - you solve the Turnstile challenge manually,
then it saves the fully rendered theme HTML.
"""
import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        # Headful = visible browser window
        # Use the Playwright-installed Chrome
        browser = await p.chromium.launch(
            headless=False,
            executable_path='/tmp/playwright-browsers/chromium-1223/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'
        )
        context = await browser.new_context(
            user_agent='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            viewport={'width': 1920, 'height': 1080}
        )
        page = await context.new_page()
        
        url = 'https://preview.themeforest.net/item/15zine-hd-magazine-newspaper-wordpress-theme/10802918'
        print(f'Navigating to {url}...')
        await page.goto(url, wait_until='domcontentloaded', timeout=30000)
        
        print('')
        print('='*70)
        print('MANUAL ACTION REQUIRED IN THE BROWSER WINDOW:')
        print('1. You will see a "Just a moment..." page with a Turnstile checkbox')
        print('2. Click the checkbox - it may ask you to select images')
        print('3. Wait for the green checkmark ✓')
        print('4. The page will redirect to the ACTUAL THEME PREVIEW')
        print('5. Once you see the theme (not the challenge), press Enter HERE')
        print('='*70)
        print('')
        
        input('Press Enter AFTER the theme loads in the browser...')
        
        await page.wait_for_timeout(3000)
        
        # Save the fully rendered HTML
        html = await page.content()
        with open('theme_preview_rendered.html', 'w', encoding='utf-8') as f:
            f.write(html)
        print(f'Saved HTML ({len(html):,} chars) to theme_preview_rendered.html')
        
        await page.screenshot(path='theme_preview_screenshot.png', full_page=True)
        print('Saved screenshot to theme_preview_screenshot.png')
        
        # Verify we got actual theme content
        if any(keyword in html.lower() for keyword in ['15zine', 'wordpress theme', 'magazine', 'newspaper', 'theme-options']):
            print('✓ SUCCESS: Got actual theme content!')
        else:
            print('⚠ WARNING: Still appears to be challenge page')
        
        await browser.close()

if __name__ == '__main__':
    asyncio.run(main())