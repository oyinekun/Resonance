/**
 * Fox Demo Plugin — the only script, deferred, no dependencies.
 *
 * The markup is already in the page; this file does four things and nothing
 * else: move the trigger into the theme's own bar if one was named, open and
 * close the panel, give each visible tile its `src` the first time it is
 * needed, and filter the grid. Everything it costs happens after the page has
 * loaded, and the image work happens after a click.
 *
 * The panel does not cover the page and does not lock its scroll, so it is not
 * modal and there is no focus trap in here: Escape closes it, a click outside
 * closes it, and Tab walks out of it the way it walks out of any other menu.
 */
( function () {
	'use strict';

	var root = document.getElementById( 'ct-demo-panel' );
	if ( ! root ) {
		return;
	}

	var trigger = root.querySelector( '.ctdp__trigger' );
	var sheet   = root.querySelector( '.ctdp__sheet' );
	var grid    = root.querySelector( '.ctdp__grid' );
	var imgs    = [].slice.call( root.querySelectorAll( 'img[data-ctdp-src]' ) );
	var tiles   = [].slice.call( root.querySelectorAll( '.ctdp__i' ) );
	var io      = null;

	// Drop the button into the theme's bar, so it looks like it belongs to the
	// theme rather than to us. No mount, or a mount that is not there: the
	// button keeps its place in the corner stack.
	// A bar that is hidden -- and a theme's demo bar usually is, on a phone --
	// counts as not being there: the button is worth more in the corner than
	// invisible.
	var mount = root.getAttribute( 'data-mount' );
	if ( mount ) {
		var host = document.querySelector( mount );
		var open_to_it = host && 'none' !== window.getComputedStyle( host ).display;

		if ( open_to_it ) {
			host.appendChild( trigger );
			root.classList.remove( 'ctdp--floating' );
		} else {
			root.classList.add( 'ctdp--floating' );
		}
	}

	/**
	 * Give a tile its picture. Called for tiles near the viewport, never before.
	 *
	 * A thumbnail that is not there takes the picture out of the tile rather
	 * than leaving a broken-image icon in it: the tile falls back to the
	 * initial the stylesheet draws underneath, which is what a demo nobody has
	 * shot yet should look like.
	 */
	function show( img ) {
		var src = img.getAttribute( 'data-ctdp-src' );
		if ( ! src ) {
			return;
		}

		img.removeAttribute( 'data-ctdp-src' );
		img.addEventListener( 'error', function () {
			img.remove();
		}, { once: true } );
		img.src = src;
	}

	/**
	 * Watch the grid rather than the window: the tiles scroll inside the panel,
	 * and `loading="lazy"` alone is not reliable in a scroll container. Without
	 * IntersectionObserver every picture loads on open, which is the old
	 * behaviour and still only happens after a click.
	 */
	function watch() {
		if ( io || ! imgs.length ) {
			return;
		}

		if ( ! ( 'IntersectionObserver' in window ) ) {
			imgs.forEach( show );
			return;
		}

		io = new IntersectionObserver( function ( entries ) {
			entries.forEach( function ( e ) {
				if ( e.isIntersecting ) {
					show( e.target );
					io.unobserve( e.target );
				}
			} );
		}, { root: grid, rootMargin: '400px 0px' } );

		imgs.forEach( function ( img ) {
			io.observe( img );
		} );
	}

	/**
	 * Hovering the button is a good guess that it is about to be clicked, so
	 * the first row is fetched then — early enough to feel instant, late enough
	 * that a visitor who never goes near it pays nothing.
	 */
	function warm() {
		imgs.slice( 0, 6 ).forEach( show );
	}

	function show_panel( on ) {
		sheet.hidden = ! on;
		trigger.setAttribute( 'aria-expanded', on ? 'true' : 'false' );

		if ( on ) {
			watch();
		}
	}

	trigger.addEventListener( 'click', function ( e ) {
		e.preventDefault();
		show_panel( sheet.hidden );
	} );
	trigger.addEventListener( 'pointerenter', warm, { once: true } );
	trigger.addEventListener( 'focus', warm, { once: true } );

	document.addEventListener( 'keydown', function ( e ) {
		if ( 'Escape' === e.key && ! sheet.hidden ) {
			show_panel( false );
			trigger.focus();
		}
	} );

	// The trigger can have been moved out of the root into a theme's bar, so
	// both are asked, not just the root.
	document.addEventListener( 'click', function ( e ) {
		if ( ! sheet.hidden && ! root.contains( e.target ) && ! trigger.contains( e.target ) ) {
			show_panel( false );
		}
	} );

	// ----------------------------------------------------------- filtering

	var cat = '';

	function filter() {
		var shown = 0;

		tiles.forEach( function ( t ) {
			var ok = ! cat || t.getAttribute( 'data-cat' ) === cat;
			t.classList.toggle( 'is-off', ! ok );
			if ( ok ) {
				shown++;
			}
		} );

		var empty = grid.querySelector( '.ctdp__empty' );
		if ( ! shown && ! empty ) {
			empty = document.createElement( 'p' );
			empty.className = 'ctdp__empty';
			empty.textContent = 'No demo matches that.';
			grid.appendChild( empty );
		} else if ( empty ) {
			empty.hidden = shown > 0;
		}
	}

	[].slice.call( root.querySelectorAll( '.ctdp__cat' ) ).forEach( function ( b ) {
		b.addEventListener( 'click', function () {
			root.querySelectorAll( '.ctdp__cat' ).forEach( function ( o ) {
				o.classList.remove( 'is-on' );
			} );
			b.classList.add( 'is-on' );
			cat = b.getAttribute( 'data-cat' );
			filter();
		} );
	} );

	// `?ctdp=open` opens the panel on load. It is here for the screenshot API
	// and for anyone testing a change without a hand on the mouse; `?ctdp=off`,
	// handled in PHP, is its opposite and never renders the panel at all.
	if ( -1 !== window.location.search.indexOf( 'ctdp=open' ) ) {
		show_panel( true );
	}
} )();
