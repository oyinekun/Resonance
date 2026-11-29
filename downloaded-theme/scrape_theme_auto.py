#!/usr/bin/env python3
"""
Run this in YOUR terminal. It auto-detects when the challenge is solved.
"""
import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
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
        print('ACTION REQUIRED IN BROWSER WINDOW:')
        print('1. Click the Turnstile checkbox')
        print('2. Complete any image challenge')
        print('3. Wait for redirect to actual theme')
        print('4. Script will auto-detect and continue...')
        print('='*70)
        print('')
        
        # Auto-wait for challenge to complete (max 3 minutes)
        print('Waiting for challenge to complete...')
        challenge_solved = False
        for i in range(180):  # 3 minutes
            await page.wait_for_timeout(1000)
            current_url = page.url
            # Check if we're past the challenge
            if 'challenge' not in current_url and 'turnstile' not in current_url and 'cdn-cgi' not in current_url:
                # Also check page content
                html = await page.content()
                if any(kw in html.lower() for kw in ['15zine', 'wordpress', 'theme-options', 'magazine', 'newspaper']):
                    challenge_solved = True
                    print(f'\n✓ Challenge solved! Theme loaded at: {current_url}')
                    break
            if i % 15 == 0:
                print(f'  Still waiting... ({i}s)')
        
        if not challenge_solved:
            print('\n⚠ Timeout - but continuing anyway...')
        
        await page.wait_for_timeout(3000)
        
        # Save the fully rendered HTML
        html = await page.content()
        with open('theme_preview_rendered.html', 'w', encoding='utf-8') as f:
            f.write(html)
        print(f'Saved HTML ({len(html):,} chars) to theme_preview_rendered.html')
        
        await page.screenshot(path='theme_preview_screenshot.png', full_page=True)
        print('Saved screenshot to theme_preview_screenshot.png')
        
        # Verify content
        if any(keyword in html.lower() for keyword in ['15zine', 'wordpress theme', 'magazine', 'newspaper', 'theme-options']):
            print('✓ SUCCESS: Got actual theme content!')
        else:
            print('⚠ WARNING: Content may still be challenge page')
            print(f'  Page title: {await page.title()}')
        
        print('\nNext step: Extract and download all assets (CSS, JS, images)')
        await browser.close()

if __name__ == '__main__':
    asyncio.run(main())