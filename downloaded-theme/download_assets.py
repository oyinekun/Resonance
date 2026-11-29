#!/usr/bin/env python3
"""
After running scrape_theme_auto.py, run this to download ALL assets:
CSS, JavaScript, images, fonts referenced in the rendered page.
"""
import asyncio
import os
import re
from urllib.parse import urljoin, urlparse
from playwright.async_api import async_playwright
import aiohttp
import aiofiles

ASSETS_DIR = '/Users/oluwaferanmi/Resonance/downloaded-theme/theme-assets'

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
    except Exception as e:
        print(f'  Failed: {url} - {e}')
    return False

async def main():
    # First, load the rendered HTML to find all asset URLs
    print('Loading rendered page to extract asset URLs...')
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            executable_path='/tmp/playwright-browsers/chromium-1223/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'
        )
        page = await browser.new_page()
        
        # Load the saved rendered HTML
        await page.goto('file:///Users/oluwaferanmi/Resonance/downloaded-theme/theme_preview_rendered.html', wait_until='networkidle')
        
        # Get all resource URLs from the page
        asset_urls = set()
        
        # CSS
        css_links = await page.eval_on_selector_all('link[rel="stylesheet"]', 'elements => elements.map(e => e.href)')
        asset_urls.update(css_links)
        
        # JS
        js_scripts = await page.eval_on_selector_all('script[src]', 'elements => elements.map(e => e.src)')
        asset_urls.update(js_scripts)
        
        # Images
        images = await page.eval_on_selector_all('img[src]', 'elements => elements.map(e => e.src)')
        asset_urls.update(images)
        
        # Background images in style attributes
        style_images = await page.eval_on_selector_all('[style]', '''
            elements => elements
                .map(e => e.style.backgroundImage)
                .filter(s => s && s.startsWith('url('))
                .map(s => s.slice(4, -1).replace(/["']/g, ''))
        ''')
        asset_urls.update(style_images)
        
        # Fonts
        font_links = await page.eval_on_selector_all('link[rel="preload"][as="font"], link[rel="font"]', 'elements => elements.map(e => e.href)')
        asset_urls.update(font_links)
        
        await browser.close()
        
        # Filter and normalize URLs
        base_url = 'https://preview.themeforest.net'
        filtered_urls = []
        for url in asset_urls:
            if not url or url.startswith('data:') or url.startswith('blob:'):
                continue
            # Make absolute
            if url.startswith('//'):
                url = 'https:' + url
            elif url.startswith('/'):
                url = urljoin(base_url, url)
            elif not url.startswith('http'):
                url = urljoin(base_url, url)
            filtered_urls.append(url)
        
        print(f'Found {len(filtered_urls)} unique assets to download')
        
        # Download all assets
        os.makedirs(ASSETS_DIR, exist_ok=True)
        
        connector = aiohttp.TCPConnector(limit=10)
        timeout = aiohttp.ClientTimeout(total=30)
        
        async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
            tasks = []
            for url in filtered_urls:
                # Create local path
                parsed = urlparse(url)
                path = parsed.path.lstrip('/')
                if not path:
                    path = 'index.html'
                local_path = os.path.join(ASSETS_DIR, path)
                
                tasks.append(download_asset(session, url, local_path))
            
            results = await asyncio.gather(*tasks, return_exceptions=True)
            success = sum(1 for r in results if r is True)
            print(f'\nDownloaded {success}/{len(filtered_urls)} assets to {ASSETS_DIR}')

if __name__ == '__main__':
    asyncio.run(main())