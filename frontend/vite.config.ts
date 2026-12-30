import adapter from '@sveltejs/adapter-cloudflare';
import { sveltekit } from '@sveltejs/kit/vite';
import { vitePreprocess } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vitest/config';

export default defineConfig({
	plugins: [
		sveltekit({
			preprocess: vitePreprocess(),
			adapter: adapter({
				worker: true,
				persistState: true,
				remoteBindings: false
			}),
			csp: {
				mode: 'hash',
				directives: {
					'default-src': ['self'],
					'script-src': ['self', 'sha256-4eYhNzLRSQi3q5gyYyi09hosVnGuJPSnhd3o413I7Dc='],
					'style-src': ['self', 'unsafe-inline', 'https://fonts.googleapis.com'],
					'font-src': ['self', 'https://fonts.gstatic.com', 'data:'],
					'img-src': ['self', 'https:', 'http://localhost:*', 'http://127.0.0.1:*', 'data:', 'blob:'],
					'connect-src': ['self', 'https:', 'http://localhost:*', 'http://127.0.0.1:*'],
					'object-src': ['none'],
					'base-uri': ['self'],
					'form-action': ['self'],
					'frame-ancestors': ['none']
				}
			}
		})
	],
	test: {
		environment: 'node',
		include: ['src/**/*.{test,spec}.{js,ts}']
	}
});
