<script>
  import { onMount, tick } from 'svelte';
  import { page } from '$app/stores';
  import { t } from '$lib/i18n/index.svelte';
  import { api } from '$lib/api/client.js';
  import { APP_VERSION } from '$lib/version.js';
  import * as tutorialStore from '$lib/tutorial/TutorialStore.svelte';

  let { open = $bindable(false) } = $props();

  let backendVersion = $state(null);

  const STORAGE_KEY = 'sidebar_collapsed_v1';

  const GROUPS = [
    {
      id: 'activity',
      labelKey: 'sidebar.activity',
      items: [
        { href: '/transactions', labelKey: 'sidebar.transactions', icon: 'list' },
        { href: '/transfers/new', labelKey: 'sidebar.transfer', icon: 'transfer' },
      ],
    },
    {
      id: 'tracking',
      labelKey: 'sidebar.tracking',
      items: [
        { href: '/income', labelKey: 'sidebar.income', icon: 'income' },
        { href: '/debt', labelKey: 'sidebar.debt', icon: 'debt' },
      ],
    },
    {
      id: 'investments',
      labelKey: 'sidebar.investments',
      items: [
        { href: '/portfolio-assets', labelKey: 'sidebar.portfolioAssets', icon: 'portfolio' },
        { href: '/dividends', labelKey: 'sidebar.dividends', icon: 'dividend' },
        { href: '/performance', labelKey: 'sidebar.performance', icon: 'performance' },
        { href: '/strategy', labelKey: 'sidebar.strategy', icon: 'strategy' },
        { href: '/asset-analysis', labelKey: 'sidebar.assetAnalysis', icon: 'screener' },
        { href: '/screener', labelKey: 'sidebar.screener', icon: 'screener' },
      ],
    },
    {
      id: 'analysis',
      labelKey: 'sidebar.analysis',
      items: [
        { href: '/investment-market-cycle', labelKey: 'sidebar.marketCycle', icon: 'cycle' },
        { href: '/retirement', labelKey: 'sidebar.retirement', icon: 'retirement' },
        { href: '/tax', labelKey: 'sidebar.tax', icon: 'tax' },
        { href: '/cash-flow', labelKey: 'sidebar.cashFlow', icon: 'cashflow' },
      ],
    },
    {
      id: 'setup',
      labelKey: 'sidebar.setup',
      items: [
        { href: '/entities', labelKey: 'sidebar.entities', icon: 'building' },
        { href: '/market-assets', labelKey: 'sidebar.marketAssets', icon: 'market' },
        { href: '/currencies', labelKey: 'sidebar.currencies', icon: 'currency' },
        { href: '/schedules', labelKey: 'sidebar.schedules', icon: 'schedule' },
        { href: '/balance-snapshots', labelKey: 'sidebar.balances', icon: 'wallet' },
        { href: '/fiscal-exemptions', labelKey: 'sidebar.fiscalExemptions', icon: 'fiscal' },
      ],
    },
    {
      id: 'system',
      labelKey: 'sidebar.system',
      items: [
        { href: '/backups', labelKey: 'sidebar.backups', icon: 'backup' },
        { href: '/settings', labelKey: 'sidebar.settings', icon: 'settings' },
      ],
    },
  ];

  function normalise(path) {
    return (path || '/').replace(/\/+$/, '') || '/';
  }

  function matches(href, path) {
    return href === '/' ? path === '/' : path === href || path.startsWith(`${href}/`);
  }

  function groupForPath(path) {
    let group = '';
    let length = -1;
    for (const section of GROUPS) {
      for (const item of section.items) {
        if (matches(item.href, path) && item.href.length > length) {
          group = section.id;
          length = item.href.length;
        }
      }
    }
    return group;
  }

  function loadCollapsed() {
    if (typeof localStorage === 'undefined') return null;
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? new Set(parsed) : null;
    } catch {
      return null;
    }
  }

  function persist(set) {
    if (typeof localStorage === 'undefined') return;
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify([...set]));
    } catch {
      // Ignore storage failures; the menu still works for this session.
    }
  }

  function initialCollapsed(path) {
    const stored = loadCollapsed();
    const set = stored ?? new Set(GROUPS.map((group) => group.id));
    const active = groupForPath(path);
    if (active) set.delete(active);
    return set;
  }

  let currentPath = $derived(normalise($page.url.pathname));
  let activeGroup = $derived(groupForPath(currentPath));
  let collapsed = $state(initialCollapsed(normalise($page.url.pathname)));
  let tutorialActive = $derived(tutorialStore.isActive());
  let targetPath = $derived(tutorialStore.sidebarTargetPath());
  let targetGroup = $derived(tutorialActive && targetPath ? groupForPath(targetPath) : '');
  let targetPathValue = $derived(targetPath);

  function isOpen(id) {
    if (targetGroup) return id === targetGroup;
    return !collapsed.has(id);
  }

  function toggle(id) {
    if (targetGroup) return;
    const next = new Set(collapsed);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    collapsed = next;
    persist(next);
  }

  onMount(async () => {
    try {
      const resp = await api.get('/version');
      backendVersion = resp?.version ?? null;
    } catch {
      backendVersion = null;
    }
  });

  $effect(() => {
    if (targetGroup) return;
    if (!activeGroup || !collapsed.has(activeGroup)) return;
    const next = new Set(collapsed);
    next.delete(activeGroup);
    collapsed = next;
    persist(next);
  });

  $effect(() => {
    if (!targetGroup || !targetPathValue) return;
    tick().then(() => {
      const link = document.querySelector(`.sidebar-nav a[href="${targetPathValue}"]`);
      link?.scrollIntoView?.({ block: 'nearest' });
    });
  });
</script>

{#snippet navIcon(icon)}
{#if icon === 'chart'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <line x1="18" y1="20" x2="18" y2="10"></line>
              <line x1="12" y1="20" x2="12" y2="4"></line>
              <line x1="6" y1="20" x2="6" y2="14"></line>
            </svg>
          {:else if icon === 'income'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <circle cx="12" cy="12" r="9"></circle>
              <path d="M12 7v10M9 10l3-3 3 3M9 14l3 3 3-3"></path>
            </svg>
          {:else if icon === 'building'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <rect x="4" y="2" width="16" height="20" rx="2" ry="2"></rect>
              <line x1="9" y1="6" x2="9" y2="6.01"></line>
              <line x1="15" y1="6" x2="15" y2="6.01"></line>
              <line x1="9" y1="10" x2="9" y2="10.01"></line>
              <line x1="15" y1="10" x2="15" y2="10.01"></line>
              <line x1="9" y1="14" x2="9" y2="14.01"></line>
              <line x1="15" y1="14" x2="15" y2="14.01"></line>
              <line x1="9" y1="18" x2="15" y2="18"></line>
            </svg>
          {:else if icon === 'currency'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <ellipse cx="12" cy="12" rx="7" ry="9"></ellipse>
              <line x1="8" y1="10" x2="16" y2="10"></line>
              <line x1="8" y1="14" x2="16" y2="14"></line>
            </svg>
          {:else if icon === 'list'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <line x1="8" y1="6" x2="21" y2="6"></line>
              <line x1="8" y1="12" x2="21" y2="12"></line>
              <line x1="8" y1="18" x2="21" y2="18"></line>
              <line x1="3" y1="6" x2="3.01" y2="6"></line>
              <line x1="3" y1="12" x2="3.01" y2="12"></line>
              <line x1="3" y1="18" x2="3.01" y2="18"></line>
            </svg>
          {:else if icon === 'wallet'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 12V7H5a2 2 0 0 1 0-4h14v4"></path>
              <path d="M3 5v14a2 2 0 0 0 2 2h16v-5"></path>
              <path d="M18 12a2 2 0 0 0 0 4h4v-4Z"></path>
            </svg>
          {:else if icon === 'transfer'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M7 16V4m0 0L3 8m4-4l4 4M17 8v12m0 0l4-4m-4 4l-4-4"></path>
            </svg>
          {:else if icon === 'dividend'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <circle cx="12" cy="12" r="10"></circle>
              <path d="M16 8h-6a2 2 0 1 0 0 4h4a2 2 0 1 1 0 4H8M12 18V6"></path>
            </svg>
          {:else if icon === 'cashflow'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"></path>
            </svg>
          {:else if icon === 'tax'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M19 5L5 19"></path>
              <circle cx="6.5" cy="6.5" r="2.5"></circle>
              <circle cx="17.5" cy="17.5" r="2.5"></circle>
            </svg>
          {:else if icon === 'performance'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <polyline points="22 7 13.5 15.5 8.5 10.5 2 17"></polyline>
              <polyline points="16 7 22 7 22 13"></polyline>
            </svg>
          {:else if icon === 'cycle'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 12a9 9 0 1 1-2.64-6.36"></path>
              <polyline points="21 3 21 9 15 9"></polyline>
            </svg>
          {:else if icon === 'market'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <rect x="2" y="7" width="20" height="14" rx="2" ry="2"></rect>
              <path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"></path>
            </svg>
          {:else if icon === 'portfolio'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"></path>
            </svg>
          {:else if icon === 'schedule'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect>
              <line x1="16" y1="2" x2="16" y2="6"></line>
              <line x1="8" y1="2" x2="8" y2="6"></line>
              <line x1="3" y1="10" x2="21" y2="10"></line>
            </svg>
          {:else if icon === 'fiscal'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
              <polyline points="14 2 14 8 20 8"></polyline>
              <line x1="16" y1="13" x2="8" y2="13"></line>
              <line x1="16" y1="17" x2="8" y2="17"></line>
            </svg>
          {:else if icon === 'debt'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 3v18"></path>
              <path d="M6 7h12"></path>
              <path d="M8 7l-4 7a4 4 0 0 0 8 0z"></path>
              <path d="M16 7l-4 7a4 4 0 0 0 8 0z"></path>
            </svg>
          {:else if icon === 'strategy'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <circle cx="12" cy="12" r="8"></circle>
              <circle cx="12" cy="12" r="3"></circle>
              <line x1="12" y1="2" x2="12" y2="5"></line>
              <line x1="12" y1="19" x2="12" y2="22"></line>
              <line x1="2" y1="12" x2="5" y2="12"></line>
              <line x1="19" y1="12" x2="22" y2="12"></line>
            </svg>
          {:else if icon === 'retirement'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <circle cx="12" cy="12" r="4"></circle>
              <path d="M12 2v2"></path>
              <path d="M12 20v2"></path>
              <path d="M2 12h2"></path>
              <path d="M20 12h2"></path>
              <path d="M4.9 4.9l1.4 1.4"></path>
              <path d="M17.7 17.7l1.4 1.4"></path>
              <path d="M19.1 4.9l-1.4 1.4"></path>
              <path d="M6.3 17.7l-1.4 1.4"></path>
            </svg>
          {:else if icon === 'screener'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <circle cx="10" cy="10" r="6"></circle>
              <line x1="14.5" y1="14.5" x2="21" y2="21"></line>
              <path d="M7 11l2-2 2 1 2-3"></path>
            </svg>
          {:else if icon === 'backup'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <ellipse cx="12" cy="5" rx="9" ry="3"></ellipse>
              <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"></path>
              <path d="M3 12c0 1.66 4 3 9 3s9-1.34 9-3"></path>
            </svg>
          {:else if icon === 'settings'}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <circle cx="12" cy="12" r="3"></circle>
              <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"></path>
            </svg>
          {/if}
{/snippet}

<aside class="sidebar" class:open>
  <div class="sidebar-brand">
    <span class="sidebar-logo">⟁</span>
    <span class="sidebar-title">Fin Hub</span>
  </div>

  <nav class="sidebar-nav">
    <a href="/" class="nav-item" data-current={currentPath === '/' ? '' : undefined}>
      <span class="nav-icon">{@render navIcon('chart')}</span>
      <span class="nav-label">{t('sidebar.dashboard')}</span>
    </a>

    {#each GROUPS as section (section.id)}
      <button
        class="nav-header"
        class:has-active={!isOpen(section.id) && activeGroup === section.id}
        aria-expanded={isOpen(section.id)}
        aria-controls={`nav-group-${section.id}`}
        onclick={() => toggle(section.id)}
      >
        <span>{t(section.labelKey)}</span>
        <svg
          class="chevron"
          class:open={isOpen(section.id)}
          width="14"
          height="14"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <polyline points="6 9 12 15 18 9"></polyline>
        </svg>
      </button>
      <div
        id={`nav-group-${section.id}`}
        class="nav-group"
        hidden={!isOpen(section.id)}
      >
        {#each section.items as item (item.href)}
          <a
            href={item.href}
            class="nav-item"
            data-current={currentPath.startsWith(item.href) && item.href !== '/' ? '' : currentPath === item.href ? '' : undefined}
          >
            <span class="nav-icon">{@render navIcon(item.icon)}</span>
            <span class="nav-label">{t(item.labelKey)}</span>
          </a>
        {/each}
      </div>
    {/each}
  </nav>

  <div class="sidebar-versions">
    <span>{t('sidebar.versionFrontend', { version: APP_VERSION })}</span>
    <span>{t('sidebar.versionBackend', { version: backendVersion ?? '—' })}</span>
  </div>
</aside>

<style>
  .sidebar {
    position: fixed;
    top: 0;
    left: 0;
    bottom: 0;
    width: var(--sidebar-width);
    background: var(--sidebar-bg);
    color: var(--sidebar-text);
    display: flex;
    flex-direction: column;
    z-index: var(--z-sidebar);
    transition: transform var(--transition-base);
    overflow-y: auto;
  }

  .sidebar-brand {
    display: flex;
    align-items: center;
    gap: 0.6vw;
    padding: 0.6rem 1vw;
    border-bottom: 1px solid rgba(255, 255, 255, 0.1);
    flex-shrink: 0;
  }

  .sidebar-logo {
    font-size: var(--font-size-xl);
    line-height: 1;
  }

  .sidebar-title {
    font-size: var(--font-size-base);
    font-weight: var(--font-weight-semibold);
    color: var(--sidebar-text-active);
    white-space: nowrap;
  }

  .sidebar-nav {
    flex: 1;
    padding: 0.4rem 0.6vw;
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
  }

  .nav-item {
    display: flex;
    align-items: center;
    gap: 0.6vw;
    padding: 0.35rem 0.6vw;
    border-radius: var(--radius-md);
    color: var(--sidebar-text);
    text-decoration: none;
    font-size: 0.8rem;
    font-weight: var(--font-weight-medium);
    transition: background var(--transition-fast), color var(--transition-fast);
  }

  .nav-item:hover {
    background: var(--sidebar-hover-bg);
    color: var(--sidebar-text-active);
    text-decoration: none;
  }

  .nav-item[data-current] {
    background: var(--sidebar-active-bg);
    color: var(--sidebar-text-active);
  }

  .nav-icon {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 18px;
    height: 18px;
    flex-shrink: 0;
  }

  .nav-label {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .nav-group {
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
  }

  .nav-group[hidden] {
    display: none;
  }

  .nav-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.4rem;
    width: 100%;
    border: none;
    background: none;
    font-family: inherit;
    font-size: 0.7rem;
    font-weight: var(--font-weight-semibold);
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: rgba(255, 255, 255, 0.35);
    padding: 0.5rem 0.6vw 0.15rem;
    cursor: pointer;
    text-align: left;
    transition: color var(--transition-fast);
  }

  .nav-header:hover,
  .nav-header.has-active {
    color: var(--sidebar-text-active);
  }

  .chevron {
    flex-shrink: 0;
    opacity: 0.5;
    transition: transform var(--transition-fast);
  }

  .chevron.open {
    transform: rotate(180deg);
  }

  .sidebar-versions {
    flex-shrink: 0;
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
    padding: 0.6rem 1vw;
    font-size: 0.65rem;
    color: rgba(255, 255, 255, 0.3);
    border-top: 1px solid rgba(255, 255, 255, 0.1);
  }

  @media (max-width: 900px) {
    .sidebar {
      transform: translateX(-100%);
    }

    .sidebar.open {
      transform: translateX(0);
    }
  }
</style>
