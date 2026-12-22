import { readFileSync } from 'node:fs';
import { createRawSnippet } from 'svelte';
import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import CozyCard from './CozyCard.svelte';
import CozyImage from './CozyImage.svelte';
import {
	buildCloudflareImageUrl,
	buildCloudflareSrcSet,
	buildOpenGraphImageUrl,
	formatCameraMetadata
} from './media.ts';

describe('Cloudflare Image Transformations & EXIF helpers', () => {
	it('builds /cdn-cgi/image transform URLs for remote HTTPS assets and bypasses local URLs', () => {
		expect(
			buildCloudflareImageUrl('https://media.example.com/media/2026/12/kelp.webp', {
				width: 800,
				fit: 'scale-down'
			})
		).toBe(
			'https://media.example.com/cdn-cgi/image/width=800,fit=scale-down,format=auto,quality=85/media/2026/12/kelp.webp'
		);

		expect(buildCloudflareImageUrl('http://localhost:8000/static/test.jpg', { width: 800 })).toBe(
			'http://localhost:8000/static/test.jpg'
		);
		expect(
			buildCloudflareImageUrl(
				'https://media.example.com/cdn-cgi/image/width=400/media/2026/12/kelp.webp',
				{ width: 800 }
			)
		).toBe('https://media.example.com/cdn-cgi/image/width=400/media/2026/12/kelp.webp');
	});

	it('generates capped responsive srcset and 1200x630 OpenGraph image URLs', () => {
		const srcSet = buildCloudflareSrcSet(
			'https://media.example.com/media/2026/12/kelp.webp',
			[480, 800, 1200, 1600],
			1000
		);
		expect(srcSet).toContain('width=480,fit=scale-down,format=auto,quality=85');
		expect(srcSet).toContain('width=800,fit=scale-down,format=auto,quality=85');
		expect(srcSet).toContain('width=1000,fit=scale-down,format=auto,quality=85');
		expect(srcSet).not.toContain('width=1600');

		expect(buildOpenGraphImageUrl('https://media.example.com/media/2026/12/kelp.webp')).toBe(
			'https://media.example.com/cdn-cgi/image/width=1200,height=630,fit=cover,format=jpeg,quality=85/media/2026/12/kelp.webp'
		);
		expect(buildOpenGraphImageUrl(null)).toBeNull();
	});

	it('formats allowlisted camera exposure metadata cleanly', () => {
		expect(
			formatCameraMetadata({
				make: 'Fujifilm',
				model: 'X-T5',
				focal_length_mm: 35,
				aperture_f: 2,
				shutter_speed: '1/500',
				iso: 200
			})
		).toBe('Fujifilm X-T5 · 35mm · f/2 · 1/500 · ISO 200');
		expect(formatCameraMetadata(null)).toBeNull();
	});
});

describe('CozyImage, CozyCard, and Cozy-Tech CSS guardrails', () => {
	it('SSR-renders CozyImage with Zero-CLS aspect-ratio, BlurHash canvas, Cloudflare srcset, and EXIF caption', () => {
		const rendered = render(CozyImage, {
			props: {
				src: 'https://media.example.com/media/2026/12/reef.webp',
				alt: 'Monterey kelp canopy',
				width: 1920,
				height: 1280,
				blurhash: 'LEHV6nWB2yk8pyo0adR*.7kCMdnj',
				caption: 'Point Lobos morning swell',
				cameraMetadata: {
					make: 'Fujifilm',
					model: 'X-T5',
					focal_length_mm: 35,
					aperture_f: 2,
					shutter_speed: '1/500',
					iso: 200
				}
			}
		});

		expect(rendered.body).toContain('aspect-ratio: 1920 / 1280');
		expect(rendered.body).toContain('<canvas');
		expect(rendered.body).toContain('width="1920"');
		expect(rendered.body).toContain('height="1280"');
		expect(rendered.body).toContain('/cdn-cgi/image/');
		expect(rendered.body).toContain('Point Lobos morning swell');
		expect(rendered.body).toContain('Fujifilm X-T5 · 35mm · f/2 · 1/500 · ISO 200');
	});

	it('SSR-renders CozyCard as both static article and interactive link', () => {
		const snippet = createRawSnippet(() => ({
			render: () => '<h2>Field Log</h2>'
		}));

		const articleCard = render(CozyCard, {
			props: { children: snippet }
		});
		expect(articleCard.body).toContain('<article');
		expect(articleCard.body).toContain('Field Log');

		const linkCard = render(CozyCard, {
			props: { href: '/posts/monterey-dive', children: snippet }
		});
		expect(linkCard.body).toContain('<a');
		expect(linkCard.body).toContain('href="/posts/monterey-dive"');
		expect(linkCard.body).toContain('cozy-card--link');
	});

	it('never uses pure #000000 or stark #ffffff in app.css palette definitions', () => {
		const css = readFileSync(new URL('../../app.css', import.meta.url), 'utf-8');
		const cssWithoutComments = css.replace(/\/\*[\s\S]*?\*\//g, '');
		expect(cssWithoutComments.toLowerCase()).not.toContain('#000000');
		expect(cssWithoutComments.toLowerCase()).not.toContain('#ffffff');
		expect(cssWithoutComments).toContain("--color-bg: #f4efe6");
		expect(cssWithoutComments).toContain("--color-bg: #171a18");

		const favicon = readFileSync(new URL('../../../static/favicon.svg', import.meta.url), 'utf-8');
		expect(favicon.toLowerCase()).not.toContain('#000000');
		expect(favicon.toLowerCase()).not.toContain('#ffffff');
		expect(favicon).toContain('#f4efe6');
	});
});
