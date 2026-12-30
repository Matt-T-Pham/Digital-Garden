/**
 * Runtime Markdown AST parser & strict HTML sanitizer powered by the unified ecosystem
 * (remark-parse, remark-directive, remark-rehype, rehype-stringify) and isomorphic-dompurify.
 *
 * Defense-in-depth across both Node/Browser and Cloudflare Workers (`workerd`):
 * 1. `remark-rehype` runs with `allowDangerousHtml: false` (raw HTML in Markdown is discarded).
 * 2. `rehypeStrictSanitize` enforces the strict tag, attribute, and URI allowlist directly on
 *    the HAST AST before serialization (deterministic and zero-DOM in Cloudflare Workers).
 * 3. `isomorphic-dompurify` runs whenever a DOM/Node environment supports it, safely guarded
 *    against `isomorphic-dompurify/dist/browser.mjs` throwing when evaluated in headless `workerd`.
 */

import rehypeStringify from 'rehype-stringify';
import remarkDirective from 'remark-directive';
import remarkParse from 'remark-parse';
import remarkRehype from 'remark-rehype';
import { unified } from 'unified';

export type WeightUnitSystem = 'metric' | 'imperial';

export interface GearLoadoutItem {
	id: string;
	name: string;
	detail: string | null;
	weightGrams: number | null;
	categoryBadge: string | null;
}

export interface GearLoadoutData {
	id: string;
	title: string;
	category: string | null;
	notes: string[];
	items: GearLoadoutItem[];
	totalWeightGrams: number;
}

export type MarkdownBlock =
	| { type: 'html'; html: string }
	| { type: 'gear-loadout'; loadout: GearLoadoutData };

export interface ParsedMarkdownDocument {
	blocks: MarkdownBlock[];
	loadouts: GearLoadoutData[];
}

interface AstNode {
	type: string;
	name?: string;
	tagName?: string;
	value?: string;
	url?: string;
	alt?: string;
	attributes?: Record<string, string | null | undefined>;
	properties?: Record<string, unknown>;
	data?: Record<string, unknown>;
	children?: AstNode[];
}

interface RootNode extends AstNode {
	type: 'root';
	children: AstNode[];
}

interface DomPurifyLike {
	isSupported?: boolean;
	sanitize?: (dirty: string, config?: Record<string, unknown>) => string;
}

const GRAMS_PER_OUNCE = 28.349523125;
const GRAMS_PER_POUND = 453.59237;

const WEIGHT_RE = /\b(\d+(?:\.\d+)?)\s*(kg|kilograms?|g|grams?|lbs?|pounds?|oz|ounces?)\b/i;

const STRICT_ALLOWED_TAGS: string[] = [
	'a',
	'abbr',
	'blockquote',
	'br',
	'code',
	'dd',
	'del',
	'dl',
	'dt',
	'em',
	'figcaption',
	'figure',
	'h1',
	'h2',
	'h3',
	'h4',
	'h5',
	'h6',
	'hr',
	'img',
	'kbd',
	'li',
	'mark',
	'ol',
	'p',
	'pre',
	'section',
	'small',
	'span',
	'strong',
	'sub',
	'sup',
	'table',
	'tbody',
	'td',
	'th',
	'thead',
	'tr',
	'ul'
];

const STRICT_ALLOWED_TAGS_SET = new Set(STRICT_ALLOWED_TAGS);

const STRICT_ALLOWED_ATTR: string[] = [
	'alt',
	'class',
	'decoding',
	'height',
	'href',
	'id',
	'loading',
	'rel',
	'src',
	'title',
	'width'
];

const STRICT_ALLOWED_ATTR_SET = new Set(STRICT_ALLOWED_ATTR);
const STRICT_URI_REGEXP = /^(?:(?:https?|mailto):|\/(?!\/)|#)/i;
const FORBIDDEN_CONTAINER_TAGS = new Set([
	'script',
	'style',
	'iframe',
	'object',
	'embed',
	'svg',
	'math',
	'form',
	'textarea',
	'template'
]);

const DOMPURIFY_CONFIG = {
	ALLOWED_TAGS: STRICT_ALLOWED_TAGS,
	ALLOWED_ATTR: STRICT_ALLOWED_ATTR,
	ALLOW_DATA_ATTR: false,
	ALLOW_ARIA_ATTR: false,
	ALLOWED_URI_REGEXP: STRICT_URI_REGEXP,
	FORBID_TAGS: ['script', 'style', 'iframe', 'object', 'embed', 'svg', 'math', 'form'],
	FORBID_ATTR: ['style', 'onerror', 'onload', 'onclick', 'onmouseover']
};

let domPurifyPromise: Promise<DomPurifyLike | null> | null = null;

function isCloudflareWorkerd(): boolean {
	const g = globalThis as Record<string, unknown>;
	return typeof g.WebSocketPair === 'function' && typeof g.document === 'undefined';
}

function canLoadDomPurify(): boolean {
	if (isCloudflareWorkerd()) {
		return false;
	}
	if (typeof window !== 'undefined' && typeof document !== 'undefined') {
		return true;
	}
	const proc = (globalThis as { process?: { versions?: { node?: string } } }).process;
	return Boolean(proc?.versions?.node);
}

async function getDomPurify(): Promise<DomPurifyLike | null> {
	if (!canLoadDomPurify()) {
		return null;
	}
	if (!domPurifyPromise) {
		domPurifyPromise = import('isomorphic-dompurify')
			.then((mod) => {
				const candidate = (mod.default ?? mod) as DomPurifyLike;
				if (candidate?.isSupported && typeof candidate.sanitize === 'function') {
					return candidate;
				}
				return null;
			})
			.catch(() => null);
	}
	return domPurifyPromise;
}

const NAMED_HTML_ENTITIES: Record<string, string> = {
	amp: '&',
	lt: '<',
	gt: '>',
	quot: '"',
	apos: "'"
};

function decodeHtmlEntities(value: string): string {
	return value.replace(/&(#x[0-9a-fA-F]+|#\d+|amp|lt|gt|quot|apos);/gi, (match, entity: string) => {
		const lower = entity.toLowerCase();
		if (lower in NAMED_HTML_ENTITIES) {
			return NAMED_HTML_ENTITIES[lower];
		}
		if (lower.startsWith('#x')) {
			const code = Number.parseInt(lower.slice(2), 16);
			return Number.isFinite(code) && code >= 0 && code <= 0x10ffff ? String.fromCodePoint(code) : match;
		}
		if (lower.startsWith('#')) {
			const code = Number.parseInt(lower.slice(1), 10);
			return Number.isFinite(code) && code >= 0 && code <= 0x10ffff ? String.fromCodePoint(code) : match;
		}
		return match;
	});
}

function sanitizeSafeId(raw: string): string | null {
	const cleaned = raw
		.trim()
		.replace(/[^a-zA-Z0-9_-]+/g, '-')
		.replace(/^-+|-+$/g, '');
	if (!cleaned) {
		return null;
	}
	return cleaned.startsWith('user-content-') ? cleaned : `user-content-${cleaned}`;
}

function sanitizeHastProperties(properties: Record<string, unknown> | undefined): Record<string, unknown> {
	if (!properties) {
		return {};
	}
	const clean: Record<string, unknown> = {};
	for (const [rawKey, value] of Object.entries(properties)) {
		const attrName = rawKey === 'className' ? 'class' : rawKey.toLowerCase();
		if (!STRICT_ALLOWED_ATTR_SET.has(attrName)) {
			continue;
		}
		if (attrName === 'id') {
			const safeId = sanitizeSafeId(String(value ?? ''));
			if (safeId) {
				clean[rawKey] = safeId;
			}
			continue;
		}
		if (attrName === 'href' || attrName === 'src') {
			const uri = String(value ?? '').trim();
			if (!STRICT_URI_REGEXP.test(uri)) {
				continue;
			}
			clean[rawKey] = uri;
			continue;
		}
		clean[rawKey] = value;
	}
	return clean;
}

function sanitizeHastNode(node: AstNode): AstNode[] {
	if (node.type === 'text') {
		return [node];
	}
	if (node.type === 'raw' || node.type === 'comment') {
		return [];
	}
	if (node.type === 'element') {
		const tag = (node.tagName ?? '').toLowerCase();
		if (FORBIDDEN_CONTAINER_TAGS.has(tag)) {
			return [];
		}
		const cleanChildren = (node.children ?? []).flatMap(sanitizeHastNode);
		if (!STRICT_ALLOWED_TAGS_SET.has(tag)) {
			return cleanChildren;
		}
		return [
			{
				...node,
				tagName: tag,
				properties: sanitizeHastProperties(node.properties),
				children: cleanChildren
			}
		];
	}
	if (Array.isArray(node.children)) {
		return [{ ...node, children: node.children.flatMap(sanitizeHastNode) }];
	}
	return [node];
}

function rehypeStrictSanitize() {
	return (tree: RootNode) => {
		tree.children = (tree.children ?? []).flatMap(sanitizeHastNode);
	};
}

function findTagEnd(input: string, startIndex: number): number {
	let quote: '"' | "'" | null = null;
	for (let i = startIndex + 1; i < input.length; i += 1) {
		const ch = input[i];
		if (quote) {
			if (ch === quote) {
				quote = null;
			}
			continue;
		}
		if (ch === '"' || ch === "'") {
			quote = ch;
		} else if (ch === '>') {
			return i;
		}
	}
	return -1;
}

function sanitizeTagAttributes(rawAttrs: string): string {
	const safeAttrs: string[] = [];
	const attrRe = /([a-zA-Z_:][a-zA-Z0-9_.:-]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?/g;
	let match: RegExpExecArray | null;
	while ((match = attrRe.exec(rawAttrs)) !== null) {
		const attrName = match[1].toLowerCase();
		if (!STRICT_ALLOWED_ATTR_SET.has(attrName)) {
			continue;
		}
		const decodedVal = decodeHtmlEntities(match[2] ?? match[3] ?? match[4] ?? '');
		if (attrName === 'id') {
			const safeId = sanitizeSafeId(decodedVal);
			if (!safeId) {
				continue;
			}
			safeAttrs.push(`id="${escapeHtmlText(safeId)}"`);
			continue;
		}
		if (attrName === 'href' || attrName === 'src') {
			if (!STRICT_URI_REGEXP.test(decodedVal.trim())) {
				continue;
			}
		}
		safeAttrs.push(`${attrName}="${escapeHtmlText(decodedVal)}"`);
	}
	return safeAttrs.length > 0 ? ` ${safeAttrs.join(' ')}` : '';
}

function findUnquotedLtBefore(input: string, startIndex: number, endIndex: number): number {
	let quote: '"' | "'" | null = null;
	for (let i = startIndex + 1; i < endIndex; i += 1) {
		const ch = input[i];
		if (quote) {
			if (ch === quote) {
				quote = null;
			}
			continue;
		}
		if (ch === '"' || ch === "'") {
			quote = ch;
		} else if (ch === '<') {
			return i;
		}
	}
	return -1;
}

function sanitizeHtmlEdgePass(input: string, escapeNestedLt: boolean): string {
	let out = '';
	let i = 0;
	const forbiddenStack: string[] = [];

	while (i < input.length) {
		const lt = input.indexOf('<', i);
		if (lt === -1) {
			if (forbiddenStack.length === 0) {
				out += input.slice(i);
			}
			break;
		}

		if (forbiddenStack.length === 0 && lt > i) {
			out += input.slice(i, lt);
		}

		if (input.startsWith('<!--', lt)) {
			const commentEnd = input.indexOf('-->', lt + 4);
			i = commentEnd === -1 ? input.length : commentEnd + 3;
			continue;
		}

		const gt = findTagEnd(input, lt);
		if (gt === -1) {
			if (forbiddenStack.length === 0) {
				out += '&lt;' + input.slice(lt + 1);
			}
			break;
		}

		const nestedLt = findUnquotedLtBefore(input, lt, gt);
		if (nestedLt !== -1) {
			if (forbiddenStack.length === 0) {
				const prefix = input.slice(lt + 1, nestedLt);
				out += escapeNestedLt ? `&lt;${prefix}` : `<${prefix}`;
			}
			i = nestedLt;
			continue;
		}

		const token = input.slice(lt + 1, gt);
		const tagMatch = /^(\/?)\s*([a-zA-Z][a-zA-Z0-9-]*)([\s\S]*)$/.exec(token);
		if (!tagMatch) {
			if (forbiddenStack.length === 0) {
				out += '&lt;' + token + '&gt;';
			}
			i = gt + 1;
			continue;
		}

		const isClosing = tagMatch[1] === '/';
		const tag = tagMatch[2].toLowerCase();
		let rest = tagMatch[3] ?? '';
		const isSelfClosing = !isClosing && /\/\s*$/.test(rest);
		if (isSelfClosing) {
			rest = rest.replace(/\/\s*$/, '');
		}

		if (FORBIDDEN_CONTAINER_TAGS.has(tag)) {
			if (isClosing) {
				const idx = forbiddenStack.lastIndexOf(tag);
				if (idx !== -1) {
					forbiddenStack.splice(idx, forbiddenStack.length - idx);
				}
			} else if (!isSelfClosing) {
				forbiddenStack.push(tag);
			}
			i = gt + 1;
			continue;
		}

		if (forbiddenStack.length > 0) {
			i = gt + 1;
			continue;
		}

		if (!STRICT_ALLOWED_TAGS_SET.has(tag)) {
			i = gt + 1;
			continue;
		}

		if (isClosing) {
			out += `</${tag}>`;
		} else {
			const attrStr = sanitizeTagAttributes(rest);
			out += isSelfClosing ? `<${tag}${attrStr} />` : `<${tag}${attrStr}>`;
		}

		i = gt + 1;
	}

	return out;
}

/**
 * Deterministic zero-DOM fallback sanitizer used only in headless edge runtimes (`workerd`)
 * where `isomorphic-dompurify` cannot initialize a browser/jsdom `document`.
 */
export function sanitizeHtmlEdgeFallback(rawHtml: string): string {
	let current = rawHtml;
	for (let pass = 0; pass < 5; pass += 1) {
		const next = sanitizeHtmlEdgePass(current, false);
		if (next === current) {
			break;
		}
		current = next;
	}
	return sanitizeHtmlEdgePass(current, true).trim();
}

const markdownParser = unified().use(remarkParse).use(remarkDirective);
const hastCompiler = unified()
	.use(remarkRehype, { allowDangerousHtml: false })
	.use(rehypeStrictSanitize)
	.use(rehypeStringify);

export async function sanitizeHtml(rawHtml: string): Promise<string> {
	const purifier = await getDomPurify();
	if (purifier?.sanitize) {
		return purifier.sanitize(rawHtml, DOMPURIFY_CONFIG).trim();
	}
	return sanitizeHtmlEdgeFallback(rawHtml);
}

export function parseWeightToGrams(raw: string): number | null {
	const match = WEIGHT_RE.exec(raw);
	if (!match) {
		return null;
	}
	const amount = Number.parseFloat(match[1]);
	if (!Number.isFinite(amount) || amount < 0) {
		return null;
	}
	const unit = match[2].toLowerCase();
	if (unit === 'kg' || unit.startsWith('kilogram')) {
		return Math.round(amount * 1000);
	}
	if (unit === 'g' || unit.startsWith('gram')) {
		return Math.round(amount);
	}
	if (unit === 'oz' || unit.startsWith('ounce')) {
		return Math.round(amount * GRAMS_PER_OUNCE);
	}
	if (unit.startsWith('lb') || unit.startsWith('pound')) {
		return Math.round(amount * GRAMS_PER_POUND);
	}
	return null;
}

export function formatWeight(grams: number, unitSystem: WeightUnitSystem = 'metric'): string {
	const safeGrams = Math.max(0, Math.round(grams));
	if (unitSystem === 'imperial') {
		if (safeGrams >= GRAMS_PER_POUND) {
			const pounds = safeGrams / GRAMS_PER_POUND;
			return `${pounds.toFixed(2).replace(/\.?0+$/, '')} lb`;
		}
		const ounces = safeGrams / GRAMS_PER_OUNCE;
		return `${ounces.toFixed(1).replace(/\.0$/, '')} oz`;
	}
	if (safeGrams >= 1000) {
		const kg = safeGrams / 1000;
		return `${kg.toFixed(2).replace(/\.?0+$/, '')} kg`;
	}
	return `${safeGrams} g`;
}

function extractPlainText(node: AstNode): string {
	if (typeof node.value === 'string') {
		return node.value;
	}
	if (node.type === 'image' && typeof node.alt === 'string') {
		return node.alt;
	}
	if (node.type === 'break') {
		return ' ';
	}
	if (!Array.isArray(node.children)) {
		return '';
	}
	return node.children.map(extractPlainText).join('');
}

function normalizeWhitespace(value: string): string {
	return value.replace(/\s+/g, ' ').trim();
}

function slugifyId(value: string, fallback: string): string {
	const slug = value
		.toLowerCase()
		.replace(/[^a-z0-9]+/g, '-')
		.replace(/^-+|-+$/g, '');
	return slug || fallback;
}

function parseGearListItem(rawText: string, index: number): GearLoadoutItem {
	const normalized = normalizeWhitespace(rawText);
	let mainSegment = normalized;
	let weightGrams: number | null = null;
	let categoryBadge: string | null = null;

	if (normalized.includes('|')) {
		const parts = normalized
			.split('|')
			.map((part) => part.trim())
			.filter((part) => part.length > 0);
		mainSegment = parts[0] ?? normalized;
		for (const segment of parts.slice(1)) {
			const parsedWeight = parseWeightToGrams(segment);
			if (weightGrams === null && parsedWeight !== null) {
				weightGrams = parsedWeight;
			} else if (categoryBadge === null) {
				categoryBadge = segment.replace(/^\[|\]$/g, '').trim() || null;
			}
		}
	} else {
		const badgeMatch = /\[([^\]]+)\]/.exec(mainSegment);
		if (badgeMatch) {
			categoryBadge = badgeMatch[1].trim() || null;
			mainSegment = mainSegment.replace(badgeMatch[0], '').trim();
		}

		const parenWeightMatch = /\(([^)]+)\)/.exec(mainSegment);
		if (parenWeightMatch) {
			const parsed = parseWeightToGrams(parenWeightMatch[1]);
			if (parsed !== null) {
				weightGrams = parsed;
				mainSegment = mainSegment.replace(parenWeightMatch[0], '').trim();
			}
		}

		if (weightGrams === null) {
			const dashSplit = mainSegment.split(/\s+[—–-]\s+/);
			if (dashSplit.length >= 2) {
				const tail = dashSplit[dashSplit.length - 1];
				const parsed = parseWeightToGrams(tail);
				if (parsed !== null) {
					weightGrams = parsed;
					mainSegment = dashSplit.slice(0, -1).join(' — ').trim();
				}
			}
		}
	}

	let name = mainSegment;
	let detail: string | null = null;
	const colonIndex = mainSegment.indexOf(':');
	if (colonIndex > 0 && colonIndex < mainSegment.length - 1) {
		const left = mainSegment.slice(0, colonIndex).trim();
		const right = mainSegment.slice(colonIndex + 1).trim();
		if (left.length > 0 && right.length > 0) {
			name = left;
			detail = right;
		}
	}

	const cleanName = normalizeWhitespace(name) || `Gear Item ${index + 1}`;
	return {
		id: `${slugifyId(cleanName, 'item')}-${index + 1}`,
		name: cleanName,
		detail: detail ? normalizeWhitespace(detail) : null,
		weightGrams,
		categoryBadge
	};
}

function parseGearLoadoutDirective(node: AstNode, directiveIndex: number): GearLoadoutData {
	const attrs = node.attributes ?? {};
	let labelTitle = '';
	const notes: string[] = [];
	const items: GearLoadoutItem[] = [];

	for (const child of node.children ?? []) {
		if (child.data && child.data.directiveLabel === true) {
			labelTitle = normalizeWhitespace(extractPlainText(child));
			continue;
		}
		if (child.type === 'list' && Array.isArray(child.children)) {
			for (const listItem of child.children) {
				const text = normalizeWhitespace(extractPlainText(listItem));
				if (text.length > 0) {
					items.push(parseGearListItem(text, items.length));
				}
			}
			continue;
		}
		const noteText = normalizeWhitespace(extractPlainText(child));
		if (noteText.length > 0) {
			notes.push(noteText);
		}
	}

	const title =
		(typeof attrs.title === 'string' && attrs.title.trim()) ||
		labelTitle ||
		'Gear Loadout';
	const category =
		typeof attrs.category === 'string' && attrs.category.trim().length > 0
			? attrs.category.trim()
			: null;

	const totalWeightGrams = items.reduce((sum, item) => sum + (item.weightGrams ?? 0), 0);

	return {
		id: `${slugifyId(title, 'gear-loadout')}-${directiveIndex + 1}`,
		title,
		category,
		notes,
		items,
		totalWeightGrams
	};
}

async function compileNodesToSanitizedHtml(nodes: AstNode[]): Promise<string> {
	if (nodes.length === 0) {
		return '';
	}
	const fragmentRoot: RootNode = {
		type: 'root',
		children: nodes
	};
	const hastTree = hastCompiler.runSync(fragmentRoot as never);
	const rawHtml = hastCompiler.stringify(hastTree as never);
	return sanitizeHtml(String(rawHtml));
}

function escapeHtmlText(value: string): string {
	return value
		.replaceAll('&', '&amp;')
		.replaceAll('<', '&lt;')
		.replaceAll('>', '&gt;')
		.replaceAll('"', '&quot;')
		.replaceAll("'", '&#39;');
}

async function renderGearLoadoutFallbackHtml(loadout: GearLoadoutData): Promise<string> {
	const heading = escapeHtmlText(loadout.title);
	const categoryBadge = loadout.category
		? ` <span class="gear-loadout-category">${escapeHtmlText(loadout.category)}</span>`
		: '';
	const notesHtml = loadout.notes
		.map((note) => `<p class="gear-loadout-note">${escapeHtmlText(note)}</p>`)
		.join('');
	const itemsHtml = loadout.items
		.map((item) => {
			const detailPart = item.detail ? `: ${escapeHtmlText(item.detail)}` : '';
			const weightPart =
				item.weightGrams !== null
					? ` <span class="gear-loadout-weight">(${escapeHtmlText(formatWeight(item.weightGrams, 'metric'))})</span>`
					: '';
			const badgePart = item.categoryBadge
				? ` <span class="gear-loadout-badge">${escapeHtmlText(item.categoryBadge)}</span>`
				: '';
			return `<li><strong>${escapeHtmlText(item.name)}</strong>${detailPart}${weightPart}${badgePart}</li>`;
		})
		.join('');
	const totalHtml =
		loadout.totalWeightGrams > 0
			? `<p class="gear-loadout-total">Total weight: ${escapeHtmlText(formatWeight(loadout.totalWeightGrams, 'metric'))}</p>`
			: '';

	return sanitizeHtml(
		`<section class="gear-loadout"><h3>${heading}${categoryBadge}</h3>${notesHtml}<ul>${itemsHtml}</ul>${totalHtml}</section>`
	);
}

/**
 * Parse raw Markdown into interleaved sanitized HTML blocks and structured `:::gear-loadout`
 * directive payloads for interactive Svelte 5 rendering.
 */
export async function parseMarkdownDocument(markdown: string): Promise<ParsedMarkdownDocument> {
	const tree = markdownParser.parse(markdown || '') as unknown as RootNode;
	const blocks: MarkdownBlock[] = [];
	const loadouts: GearLoadoutData[] = [];
	let pendingHtmlNodes: AstNode[] = [];

	const flushHtmlNodes = async () => {
		if (pendingHtmlNodes.length === 0) {
			return;
		}
		const html = await compileNodesToSanitizedHtml(pendingHtmlNodes);
		pendingHtmlNodes = [];
		if (html.length > 0) {
			blocks.push({ type: 'html', html });
		}
	};

	for (const node of tree.children ?? []) {
		if (node.type === 'containerDirective' && node.name === 'gear-loadout') {
			await flushHtmlNodes();
			const loadout = parseGearLoadoutDirective(node, loadouts.length);
			loadouts.push(loadout);
			blocks.push({ type: 'gear-loadout', loadout });
		} else {
			pendingHtmlNodes.push(node);
		}
	}

	await flushHtmlNodes();
	return { blocks, loadouts };
}

/**
 * Compile Markdown (including semantic fallback markup for `:::gear-loadout`) into a single
 * strictly sanitized HTML string suitable for RSS/Atom feeds or static HTML previews.
 */
export async function renderMarkdownToSanitizedHtml(markdown: string): Promise<string> {
	const { blocks } = await parseMarkdownDocument(markdown);
	const renderedBlocks = await Promise.all(
		blocks.map((block) =>
			block.type === 'html' ? Promise.resolve(block.html) : renderGearLoadoutFallbackHtml(block.loadout)
		)
	);
	return sanitizeHtml(renderedBlocks.join('\n'));
}
