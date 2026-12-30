import { getContext, setContext } from 'svelte';

export interface OsShellContext {
	readonly isOsActive: boolean;
}

const OS_SHELL_CONTEXT_KEY = Symbol('digital-garden-os-shell');

export function setOsShellContext(ctx: OsShellContext): void {
	setContext(OS_SHELL_CONTEXT_KEY, ctx);
}

export function getOsShellContext(): OsShellContext | undefined {
	return getContext<OsShellContext | undefined>(OS_SHELL_CONTEXT_KEY);
}
