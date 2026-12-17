<script lang="ts">
	import type { WallpaperId } from './windowManager.svelte.ts';

	interface Props {
		wallpaper: WallpaperId;
	}

	let { wallpaper }: Props = $props();
</script>

<div class={['os-wallpaper', `os-wallpaper--${wallpaper}`]} aria-hidden="true">
	{#if wallpaper === 'diorama'}
		<svg
			class="os-wallpaper__svg"
			viewBox="0 0 1440 900"
			preserveAspectRatio="xMidYMax slice"
			xmlns="http://www.w3.org/2000/svg"
		>
			<!-- Subtle architectural horizon lines -->
			<g stroke="var(--color-border)" stroke-opacity="0.12" stroke-width="1">
				<line x1="0" y1="220" x2="1440" y2="220" stroke-dasharray="6 10" />
				<line x1="0" y1="360" x2="1440" y2="360" stroke-dasharray="6 10" />
				<line x1="240" y1="0" x2="240" y2="900" stroke-dasharray="4 12" />
				<line x1="1200" y1="0" x2="1200" y2="900" stroke-dasharray="4 12" />
			</g>

			<!-- Warm sun / moon disk -->
			<circle
				cx="1090"
				cy="230"
				r="74"
				fill="var(--color-accent)"
				fill-opacity="0.22"
				stroke="var(--color-border)"
				stroke-opacity="0.35"
				stroke-width="2"
			/>
			<circle cx="1090" cy="230" r="46" fill="var(--color-accent)" fill-opacity="0.3" />

			<!-- Distant mountain ridge -->
			<path
				d="M0 640 L180 480 L340 560 L540 420 L740 540 L960 400 L1180 515 L1340 455 L1440 520 L1440 900 L0 900 Z"
				fill="var(--color-accent-secondary)"
				fill-opacity="0.16"
				stroke="var(--color-border)"
				stroke-opacity="0.25"
				stroke-width="2"
			/>

			<!-- Closer pine foothills -->
			<path
				d="M0 730 L210 620 L420 690 L690 595 L920 675 L1190 580 L1440 650 L1440 900 L0 900 Z"
				fill="var(--color-accent-secondary)"
				fill-opacity="0.28"
				stroke="var(--color-border)"
				stroke-opacity="0.35"
				stroke-width="2"
			/>

			<!-- Minimalist Cozy-Tech pine silhouettes (left & right desk framing) -->
			<g fill="var(--color-accent-secondary)" fill-opacity="0.45" stroke="var(--color-border)" stroke-opacity="0.45" stroke-width="1.5">
				<polygon points="150,625 122,715 178,715" />
				<polygon points="196,650 172,725 220,725" />
				<polygon points="1245,590 1212,700 1278,700" />
				<polygon points="1298,625 1272,712 1324,712" />
			</g>

			<!-- Foreground calm meadow band -->
			<path
				d="M0 795 Q360 755 720 790 T1440 775 L1440 900 L0 900 Z"
				fill="var(--color-surface-elevated)"
				fill-opacity="0.72"
				stroke="var(--color-border)"
				stroke-opacity="0.3"
				stroke-width="2"
			/>
		</svg>
	{:else if wallpaper === 'kelp'}
		<svg
			class="os-wallpaper__svg"
			viewBox="0 0 1440 900"
			preserveAspectRatio="xMidYMax slice"
			xmlns="http://www.w3.org/2000/svg"
		>
			<path
				d="M0 360 Q240 290 480 360 T960 360 T1440 360 L1440 900 L0 900 Z"
				fill="var(--color-accent-secondary)"
				fill-opacity="0.14"
				stroke="var(--color-border)"
				stroke-opacity="0.2"
				stroke-width="2"
			/>
			<path
				d="M0 510 Q240 440 480 510 T960 510 T1440 510 L1440 900 L0 900 Z"
				fill="var(--color-accent-secondary)"
				fill-opacity="0.22"
				stroke="var(--color-border)"
				stroke-opacity="0.25"
				stroke-width="2"
			/>
			<path
				d="M0 670 Q240 605 480 670 T960 670 T1440 670 L1440 900 L0 900 Z"
				fill="var(--color-accent)"
				fill-opacity="0.14"
				stroke="var(--color-border)"
				stroke-opacity="0.25"
				stroke-width="2"
			/>
		</svg>
	{/if}
</div>

<style>
	.os-wallpaper {
		position: fixed;
		inset: 0;
		z-index: 0;
		pointer-events: none;
		overflow: hidden;
		background-color: var(--color-bg);
	}

	.os-wallpaper--blueprint {
		background-image:
			linear-gradient(to right, color-mix(in srgb, var(--color-border) 12%, transparent) 1px, transparent 1px),
			linear-gradient(to bottom, color-mix(in srgb, var(--color-border) 12%, transparent) 1px, transparent 1px),
			radial-gradient(color-mix(in srgb, var(--color-accent) 20%, transparent) 1.5px, transparent 1.5px);
		background-size:
			40px 40px,
			40px 40px,
			160px 160px;
	}

	.os-wallpaper--parchment {
		background-image: radial-gradient(
			color-mix(in srgb, var(--color-border) 10%, transparent) 1px,
			transparent 1px
		);
		background-size: 24px 24px;
	}

	.os-wallpaper__svg {
		display: block;
		width: 100%;
		height: 100%;
	}
</style>
