import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import GearLoadout from './GearLoadout.svelte';
import {
	formatWeight,
	parseMarkdownDocument,
	parseWeightToGrams,
	renderMarkdownToSanitizedHtml,
	sanitizeHtml,
	sanitizeHtmlEdgeFallback
} from './parser.ts';

describe('weight parsing and formatting helpers', () => {
	it('converts metric and imperial units into grams', () => {
		expect(parseWeightToGrams('190 g')).toBe(190);
		expect(parseWeightToGrams('3.2 kg')).toBe(3200);
		expect(parseWeightToGrams('4 oz')).toBe(113);
		expect(parseWeightToGrams('1.5 lb')).toBe(680);
		expect(parseWeightToGrams('no weight here')).toBeNull();
	});

	it('formats metric and imperial weights cleanly', () => {
		expect(formatWeight(190, 'metric')).toBe('190 g');
		expect(formatWeight(3200, 'metric')).toBe('3.2 kg');
		expect(formatWeight(113, 'imperial')).toBe('4 oz');
		expect(formatWeight(907, 'imperial')).toBe('2 lb');
	});
});

describe('XSS sanitization and runtime Markdown AST pipeline', () => {
	it('strips scripts, iframes, SVGs, event handlers, and javascript: URIs via DOMPurify and edge fallback', async () => {
		const maliciousMarkdown = [
			'# Safe Heading',
			'',
			'<script>alert("xss")</script>',
			'',
			'<img src="x" onerror="alert(1)" />',
			'',
			'[Bad Link](javascript:alert(1)) and [Good Link](https://example.com/dive)',
			'',
			'```python',
			'print("hello garden")',
			'```'
		].join('\n');

		const doc = await parseMarkdownDocument(maliciousMarkdown);
		expect(doc.blocks).toHaveLength(1);
		expect(doc.blocks[0].type).toBe('html');

		const html = doc.blocks[0].type === 'html' ? doc.blocks[0].html : '';
		expect(html).toContain('<h1>Safe Heading</h1>');
		expect(html).toContain('https://example.com/dive');
		expect(html).toContain('language-python');
		expect(html).not.toContain('<script');
		expect(html).not.toContain('onerror');
		expect(html).not.toContain('javascript:');

		const dirtyHtml =
			'<a href="javascript:alert(1)" onclick="pwn()">click</a><svg onload="pwn()"></svg><iframe src="https://evil.test"></iframe>';
		expect(await sanitizeHtml(dirtyHtml)).toBe('<a>click</a>');
		expect(sanitizeHtmlEdgeFallback(dirtyHtml)).toBe('<a>click</a>');
	});

	it('parses :::gear-loadout directives into structured blocks interleaved with sanitized HTML', async () => {
		const markdown = [
			'Visibility at Point Lobos was crisp.',
			'',
			':::gear-loadout{title="Cold-Water Scuba Rig" category="scuba"}',
			'Tested in 11C Pacific swell.',
			'',
			'- Drysuit: Santi E.Lite+ | 3.2 kg | exposure',
			'- Regulator: Apeks XTX50 | 1.1 kg | breathing',
			'- Shearwater Perdix 2 (190 g) [telemetry]',
			'- Backup Spool — 4 oz',
			':::',
			'',
			'Post-dive espresso at the breakwater.'
		].join('\n');

		const doc = await parseMarkdownDocument(markdown);
		expect(doc.loadouts).toHaveLength(1);
		expect(doc.blocks).toHaveLength(3);
		expect(doc.blocks[0].type).toBe('html');
		expect(doc.blocks[1].type).toBe('gear-loadout');
		expect(doc.blocks[2].type).toBe('html');

		const loadout = doc.loadouts[0];
		expect(loadout.title).toBe('Cold-Water Scuba Rig');
		expect(loadout.category).toBe('scuba');
		expect(loadout.notes).toEqual(['Tested in 11C Pacific swell.']);
		expect(loadout.items).toHaveLength(4);
		expect(loadout.items[0]).toMatchObject({
			name: 'Drysuit',
			detail: 'Santi E.Lite+',
			weightGrams: 3200,
			categoryBadge: 'exposure'
		});
		expect(loadout.items[2]).toMatchObject({
			name: 'Shearwater Perdix 2',
			detail: null,
			weightGrams: 190,
			categoryBadge: 'telemetry'
		});
		expect(loadout.items[3]).toMatchObject({
			name: 'Backup Spool',
			weightGrams: 113,
			categoryBadge: null
		});
		expect(loadout.totalWeightGrams).toBe(3200 + 1100 + 190 + 113);
	});

	it('supports bracket label titles and escapes HTML inside renderMarkdownToSanitizedHtml', async () => {
		const markdown = [
			':::gear-loadout[Alpine Bivouac Kit]',
			'- Shelter: <script>alert(1)</script> Tarp | 420 g | sleep',
			':::'
		].join('\n');

		const html = await renderMarkdownToSanitizedHtml(markdown);
		expect(html).toContain('Alpine Bivouac Kit');
		expect(html).toContain('420 g');
		expect(html).not.toContain('<script>');
	});

	it('SSR-renders GearLoadout.svelte with title, badges, items, and formatted total weight', async () => {
		const { loadouts } = await parseMarkdownDocument(
			[
				':::gear-loadout{title="RAV4 Car Camping Kitchen" category="car-camping-rav4"}',
				'- Stove: Snow Peak Home & Camp | 1.4 kg | cooking',
				'- Kettle: GSI Halulite | 180 g | coffee',
				':::'
			].join('\n')
		);

		const rendered = render(GearLoadout, {
			props: { loadout: loadouts[0] }
		});
		expect(rendered.body).toContain('RAV4 Car Camping Kitchen');
		expect(rendered.body).toContain('car-camping-rav4');
		expect(rendered.body).toContain('Snow Peak Home &amp; Camp');
		expect(rendered.body).toContain('1.58 kg');
		expect(rendered.body).toContain('2/2 packed');
	});

	it('preserves quoted > arrows and query-string & without double escaping while neutralizing nested tags and DOM clobbering', () => {
		const linkHtml =
			'<a href="https://example.com/search?q=sqlite&amp;mode=wal" title="A &amp; B -&gt; C">Docs</a>';
		expect(sanitizeHtmlEdgeFallback(linkHtml)).toBe(
			'<a href="https://example.com/search?q=sqlite&amp;mode=wal" title="A &amp; B -&gt; C">Docs</a>'
		);

		const rawGtTitle = '<a href="https://example.com" title="a -> b">link</a>';
		expect(sanitizeHtmlEdgeFallback(rawGtTitle)).toBe(
			'<a href="https://example.com" title="a -&gt; b">link</a>'
		);

		const altArrow = '<p><img src="https://media.example.com/a.webp" alt="2 -> 3 transition" /></p>';
		expect(sanitizeHtmlEdgeFallback(altArrow)).toBe(
			'<p><img src="https://media.example.com/a.webp" alt="2 -&gt; 3 transition" /></p>'
		);

		const nestedStyle = '<sty<style></style>le>body{display:none}</sty<style></style>le><p>Safe</p>';
		expect(sanitizeHtmlEdgeFallback(nestedStyle)).toBe('<p>Safe</p>');

		const clobber = '<a id="location" href="https://example.com">x</a>';
		expect(sanitizeHtmlEdgeFallback(clobber)).toBe(
			'<a id="user-content-location" href="https://example.com">x</a>'
		);
	});
});
