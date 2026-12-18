/**
 * Quick-insert Markdown templates and cursor helpers for the private Cozy-Tech /studio writer.
 * Tailored for logging Travel / Expeditions, Engineering / DIY Projects, and :::gear-loadout kits.
 */

export const GEAR_LOADOUT_TEMPLATE = `:::gear-loadout{title="Field Kit Loadout" category="Expedition"}
- **Primary Item:** Model / spec — 450g
- **Secondary Layer:** Model / spec — 280g
- **Utility / Tool:** Model / spec — 120g
:::`;

export const TRAVEL_LOG_TEMPLATE = `## Route & Conditions

- **Location:** 
- **Distance / Elevation / Depth:** 
- **Weather / Conditions:** 

## Field Notes

Write your key observations, terrain notes, and highlights from today.

${GEAR_LOADOUT_TEMPLATE}
`;

export const PROJECT_LOG_TEMPLATE = `## Problem & Goal

Describe what you built, refactored, or tested and why.

## Architecture & Key Decisions

- **Stack / Components:** 
- **Trade-Offs:** 
- **Verification:** 

## Next Iteration

- [ ] Follow-up item or benchmark
`;

export const STUDIO_ICON_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
	{ value: 'tent', label: '△ Travel / Expedition' },
	{ value: 'cpu', label: '⌘ Engineering / Projects' },
	{ value: 'waves', label: '≈ Scuba / Water' },
	{ value: 'shield', label: '◈ Training / BJJ' },
	{ value: 'camera', label: '◎ Photography' },
	{ value: 'folder', label: '▤ General Archive' }
];

export function getLocalIsoDate(now: Date = new Date()): string {
	const year = now.getFullYear();
	const month = String(now.getMonth() + 1).padStart(2, '0');
	const day = String(now.getDate()).padStart(2, '0');
	return `${year}-${month}-${day}`;
}

export function insertSnippetAtCursor(
	source: string,
	snippet: string,
	selectionStart?: number,
	selectionEnd?: number
): { value: string; cursor: number } {
	const start =
		typeof selectionStart === 'number'
			? Math.max(0, Math.min(selectionStart, source.length))
			: source.length;
	const end =
		typeof selectionEnd === 'number'
			? Math.max(start, Math.min(selectionEnd, source.length))
			: start;

	const before = source.slice(0, start);
	const after = source.slice(end);
	const prefix = before.length === 0 || before.endsWith('\n\n') ? '' : before.endsWith('\n') ? '\n' : '\n\n';
	const suffix = after.length === 0 || after.startsWith('\n\n') ? '\n' : '\n\n';

	const inserted = `${prefix}${snippet.trim()}${suffix}`;
	const value = `${before}${inserted}${after}`;
	return { value, cursor: before.length + inserted.length };
}
