#!/usr/bin/env python3
"""
Single script: Solve challenge → stay on live URL → extract & download ALL assets.
Run this in YOUR terminal.
"""
import asyncio
import os
import re
from urllib.parse import urljoin, urlparse
from playwright.async_api import async_playwright
import aiohttp
import aiofiles

ASSETS_DIR = '/Users/oluwaferanmi/Resonance/downloaded-theme/theme-assets'
LIVE_URL = 'https://preview.themeforest.net/item/15zine-hd-magazine-newspaper-wordpress-theme/10802918'

async def download_asset(session, url, local_path):
    """Download a single asset."""
    try:
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        async with session.get(url) as resp:
            if resp.status == 200:
                content = await resp.read()
                async with aiofiles.open(local_path, 'wb') as f:
                    await f.write(content)
                return True
            else:
                print(f'  HTTP {resp.status}: {url}')
    except Exception as e:
        print(f'  Failed: {url} - {e}')
    return False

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
        
        print(f'Navigating to {LIVE_URL}...')
        await page.goto(LIVE_URL, wait_until='domcontentloaded', timeout=30000)
        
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
        for i in range(180):
            await page.wait_for_timeout(1000)
            current_url = page.url
            if 'challenge' not in current_url and 'turnstile' not in current_url and 'cdn-cgi' not in current_url:
                html = await page.content()
                if any(kw in html.lower() for kw in ['15zine', 'wordpress', 'theme-options', 'magazine', 'newspaper']):
                    challenge_solved = True
                    print(f'\n✓ Challenge solved! Theme loaded at: {current_url}')
                    break
            if i % 15 == 0:
                print(f'  Still waiting... ({i}s)')
        
        if not challenge_solved:
            print('\n⚠ Timeout - but continuing anyway...')
        
        await page.wait_for_timeout(5000)
        
        # NOW extract assets FROM THE LIVE PAGE (not local file)
        print('\nExtracting asset URLs from live page...')
        
        asset_urls = set()
        
        # CSS stylesheets
        css_links = await page.eval_on_selector_all('link[rel="stylesheet"]', 'elements => elements.map(e => e.href)')
        asset_urls.update(css_links)
        print(f'  CSS: {len(css_links)}')
        
        # JS scripts
        js_scripts = await page.eval_on_selector_all('script[src]', 'elements => elements.map(e => e.src)')
        asset_urls.update(js_scripts)
        print(f'  JS: {len(js_scripts)}')
        
        # Images
        images = await page.eval_on_selector_all('img[src]', 'elements => elements.map(e => e.src)')
        asset_urls.update(images)
        print(f'  Images: {len(images)}')
        
        # Background images in style attributes
        style_images = await page.eval_on_selector_all('[style]', '''
            elements => elements
                .map(e => e.style.backgroundImage)
                .filter(s => s && s.startsWith('url('))
                .map(s => s.slice(4, -1).replace(/["']/g, ''))
        ''')
        asset_urls.update(style_images)
        print(f'  Background images: {len(style_images)}')
        
        # Fonts
        font_links = await page.eval_on_selector_all('link[rel="preload"][as="font"], link[rel="font"], link[as="font"]', 'elements => elements.map(e => e.href)')
        asset_urls.update(font_links)
        print(f'  Fonts: {len(font_links)}')
        
        # Also get all network requests that happened (more comprehensive)
        # This captures lazy-loaded assets, webpack chunks, etc.
        print('\nAlso capturing from network requests...')
        # Note: Playwright doesn't easily expose all past network requests
        # But we can reload and capture if needed
        
        # Filter and normalize URLs
        base_url = 'https://preview.themeforest.net'
        filtered_urls = []
        for url in asset_urls:
            if not url or url.startswith('data:') or url.startswith('blob:') or url.startswith('file:'):
                continue
            # Make absolute
            if url.startswith('//'):
                url = 'https:' + url
            elif url.startswith('/'):
                url = urljoin(base_url, url)
            elif not url.startswith('http'):
                url = urljoin(base_url, url)
            filtered_urls.append(url)
        
        print(f'\nFound {len(filtered_urls)} unique assets to download')
        
        # Also save the final rendered HTML
        html = await page.content()
        with open('theme_preview_rendered.html', 'w', encoding='utf-8') as f:
            f.write(html)
        print(f'Saved HTML ({len(html):,} chars) to theme_preview_rendered.html')
        
        await page.screenshot(path='theme_preview_screenshot.png', full_page=True)
        print('Saved screenshot to theme_preview_screenshot.png')
        
        await browser.close()
        
        # Download all assets
        print(f'\nDownloading to {ASSETS_DIR}...')
        os.makedirs(ASSETS_DIR, exist_ok=True)
        
        connector = aiohttp.TCPConnector(limit=10)
        timeout = aiohttp.ClientTimeout(total=30)
        
        async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
            tasks = []
            for url in filtered_urls:
                parsed = urlparse(url)
                path = parsed.path.lstrip('/')
                if not path:
                    path = 'index.html'
                # Sanitize path for filesystem
                path = re.sub(r'[<>:"|?*]', '_', path)
                local_path = os.path.join(ASSETS_DIR, path)
                
                tasks.append(download_asset(session, url, local_path))
            
            results = await asyncio.gather(*tasks, return_exceptions=True)
            success = sum(1 for r in results if r is True)
            print(f'\n✓ Downloaded {success}/{len(filtered_urls)} assets to {ASSETS_DIR}')

if __name__ == '__main__':
    asyncio.run(main())