<script>
  import { onMount } from 'svelte';
  import { t } from '$lib/i18n/index.svelte';
  import { screenerApi } from '$lib/api/screener.js';
  import { formatAmount, formatPercent, maskAmount } from '$lib/utils/format.svelte';
  import { createTableSort } from '$lib/utils/tableSort.svelte.js';
  import PageHeader from '$lib/components/PageHeader.svelte';
  import Button from '$lib/components/Button.svelte';
  import TextInput from '$lib/components/TextInput.svelte';
  import Select from '$lib/components/Select.svelte';
  import LoadingSpinner from '$lib/components/LoadingSpinner.svelte';
  import EmptyState from '$lib/components/EmptyState.svelte';
  import SortableTh from '$lib/components/SortableTh.svelte';
  import StockAnalysisModal from '$lib/components/modals/StockAnalysisModal.svelte';

  const TYPE_VALUES = ['STOCK', 'ETF', 'ETC', 'FUND', 'INDEX FUND', 'CURRENCY', 'CRYPTO', 'OTHER'];
  const TYPE_KEYS = {
    STOCK: 'assetType.STOCK',
    ETF: 'assetType.ETF',
    ETC: 'assetType.ETC',
    FUND: 'assetType.FUND',
    'INDEX FUND': 'assetType.INDEX_FUND',
    CURRENCY: 'assetType.CURRENCY',
    CRYPTO: 'assetType.CRYPTO',
    OTHER: 'assetType.OTHER',
  };

  let loading = $state(true);
  let error = $state(null);
  let data = $state(null);
  let syncing = $state(false);
  let syncMessage = $state('');

  let search = $state('');
  let typeFilter = $state('all');
  let heldOnly = $state(false);
  let analysedOnly = $state(false);
  let verdictFilter = $state('all');

  let detailOpen = $state(false);
  let detail = $state(null);
  let detailLoading = $state(false);
  let detailError = $state('');
  let detailSyncing = $state(false);

  let items = $derived(data?.items ?? []);
  let counts = $derived(data?.counts ?? { total: 0, stocks: 0, analysed: 0, stale: 0 });

  let typeOptions = $derived([
    { value: 'all', label: t('screener.type.all') },
    ...TYPE_VALUES.map((value) => ({ value, label: t(TYPE_KEYS[value]) })),
  ]);

  let verdictOptions = $derived([
    { value: 'all', label: t('screener.verdict.all') },
    { value: 'strong', label: t('screener.verdict.strong') },
    { value: 'good', label: t('screener.verdict.good') },
    { value: 'fair', label: t('screener.verdict.fair') },
    { value: 'weak', label: t('screener.verdict.weak') },
    { value: 'insufficient', label: t('screener.verdict.insufficient') },
    { value: 'not_analysed', label: t('screener.verdict.notAnalysed') },
    { value: 'not_fetched', label: t('screener.verdict.notFetched') },
  ]);

  const COLUMNS = [
    { key: 'market_code', labelKey: 'screener.table.asset', align: 'left' },
    { key: 'asset_type', labelKey: 'screener.table.type', align: 'left' },
    { key: 'held', labelKey: 'screener.table.held', align: 'left', accessor: (item) => (item.held ? 1 : 0) },
    { key: 'price', labelKey: 'screener.table.price', align: 'right', numeric: true },
    { key: 'fair_value', labelKey: 'screener.table.fairValue', align: 'right', numeric: true },
    { key: 'margin_of_safety_pct', labelKey: 'screener.table.margin', align: 'right', numeric: true },
    { key: 'pe', labelKey: 'screener.table.pe', align: 'right', numeric: true },
    { key: 'roe_pct', labelKey: 'screener.table.roe', align: 'right', numeric: true },
    { key: 'checklist_score', labelKey: 'screener.table.score', align: 'right', numeric: true },
    { key: 'trend', labelKey: 'screener.table.trend', align: 'left' },
    { key: 'checklist_verdict', labelKey: 'screener.table.verdict', align: 'left' },
  ];

  const tableSorter = createTableSort(COLUMNS, { initialKey: 'checklist_score', initialDir: 'desc' });

  function verdictFor(item) {
    if (item.asset_type !== 'STOCK') return 'not_analysed';
    if (!item.has_fundamentals) return 'not_fetched';
    return item.checklist_verdict ?? 'insufficient';
  }

  function verdictLabel(item) {
    const value = verdictFor(item);
    if (value === 'not_analysed') return t('screener.verdict.notAnalysed');
    if (value === 'not_fetched') return t('screener.verdict.notFetched');
    return t(`screener.verdict.${value}`);
  }

  function verdictClass(item) {
    const value = verdictFor(item);
    if (value === 'strong' || value === 'good') return 'verdict-good';
    if (value === 'weak') return 'verdict-bad';
    if (value === 'fair') return 'verdict-warn';
    return 'verdict-muted';
  }

  function trendLabel(value) {
    return t(`screener.trend.${value ?? 'insufficient'}`);
  }

  function trendClass(value) {
    if (value === 'growing' || value === 'improving') return 'trend-good';
    if (value === 'declining' || value === 'deteriorating') return 'trend-bad';
    if (value === 'volatile') return 'trend-warn';
    if (value === 'stable') return 'trend-neutral';
    return 'trend-muted';
  }

  function typeLabel(value) {
    return value ? t(TYPE_KEYS[value] ?? value) : '—';
  }

  function money(value, currency) {
    if (value == null) return '—';
    const code = currency ?? '';
    return maskAmount(`${formatAmount(value)} ${code}`.trim(), code);
  }

  function priceText(item) {
    return money(item.price, item.currency);
  }

  function fairText(item) {
    return money(item.fair_value, item.currency);
  }

  function marginText(item) {
    return item.margin_of_safety_pct == null ? '—' : formatPercent(item.margin_of_safety_pct, { sign: true });
  }

  function ratioText(value) {
    return value == null ? '—' : formatAmount(value);
  }

  function roeText(item) {
    return item.roe_pct == null ? '—' : formatPercent(item.roe_pct);
  }

  function scoreText(item) {
    if (item.checklist_score == null || item.checklist_max == null) return '—';
    return `${item.checklist_score}/${item.checklist_max}`;
  }

  let filtered = $derived.by(() => {
    const query = search.trim().toLowerCase();
    return items.filter((item) => {
      if (query && !`${item.ticker ?? ''} ${item.name ?? ''}`.toLowerCase().includes(query)) return false;
      if (typeFilter !== 'all' && item.asset_type !== typeFilter) return false;
      if (heldOnly && !item.held) return false;
      if (analysedOnly && !item.has_fundamentals) return false;
      if (verdictFilter !== 'all' && verdictFor(item) !== verdictFilter) return false;
      return true;
    });
  });

  let sorted = $derived(tableSorter.sorted(filtered));

  let averageScore = $derived.by(() => {
    const scored = items.filter((item) => item.checklist_score != null && item.checklist_max);
    if (!scored.length) return '—';
    const ratio = scored.reduce((total, item) => total + item.checklist_score / item.checklist_max, 0) / scored.length;
    return `${(ratio * 8).toFixed(1)} / 8`;
  });

  let belowFair = $derived(items.filter((item) => (item.margin_of_safety_pct ?? 0) > 0).length);

  async function load() {
    loading = true;
    error = null;
    try {
      data = await screenerApi.list();
    } catch (e) {
      error = typeof e?.message === 'string' ? e.message : t('screener.loadFailed');
    } finally {
      loading = false;
    }
  }

  onMount(load);

  function syncSummary(result) {
    if (result.busy) return t('screener.refreshBusy');
    if (result.circuit_open) return t('screener.circuitOpen');
    return t('screener.refreshSummary', {
      synced: result.synced ?? 0,
      skipped: result.skipped ?? 0,
      failed: result.errors?.length ?? 0,
    });
  }

  async function refresh() {
    if (syncing) return;
    syncing = true;
    syncMessage = '';
    try {
      const result = await screenerApi.sync({ maxAgeHours: 168 });
      syncMessage = syncSummary(result);
      await load();
    } catch (e) {
      error = typeof e?.message === 'string' ? e.message : t('screener.loadFailed');
    } finally {
      syncing = false;
    }
  }

  async function openDetail(item) {
    detailOpen = true;
    detail = null;
    detailError = '';
    detailLoading = true;
    try {
      detail = await screenerApi.detail(item.market_code);
    } catch (e) {
      detailError = typeof e?.message === 'string' ? e.message : t('screener.detail.failed');
    } finally {
      detailLoading = false;
    }
  }

  async function refreshDetail() {
    if (!detail || detailSyncing) return;
    detailSyncing = true;
    try {
      const result = await screenerApi.sync({ marketCode: detail.market_code, full: true });
      syncMessage = syncSummary(result);
      detail = await screenerApi.detail(detail.market_code);
      await load();
    } catch (e) {
      detailError = typeof e?.message === 'string' ? e.message : t('screener.detail.failed');
    } finally {
      detailSyncing = false;
    }
  }
</script>

<PageHeader title={t('screener.title')} subtitle={t('screener.subtitle')}>
  {#snippet actions()}
    <span class="currency-note">{t('screener.nativeCurrency')}</span>
    <Button variant="primary" size="sm" onclick={refresh} disabled={syncing}>
      {syncing ? t('screener.refreshing') : t('screener.refresh')}
    </Button>
  {/snippet}
</PageHeader>

{#if syncMessage}
  <p class="sync-message">{syncMessage}</p>
{/if}

{#if loading}
  <LoadingSpinner message={t('screener.loading')} />
{:else if error}
  <div class="error-card">
    <p class="error-message">{error}</p>
    <Button variant="secondary" size="sm" onclick={load}>{t('common.retry')}</Button>
  </div>
{:else if counts.total === 0}
  <EmptyState title={t('screener.emptyTitle')} message={t('screener.emptyMsg')} />
  <div class="empty-action">
    <a class="link-btn" href="/market-assets">{t('screener.openMarketAssets')}</a>
  </div>
{:else}
  <div class="summary">
    <div class="summary-card">
      <span class="summary-label">{t('screener.summary.assets')}</span>
      <strong>{counts.total}</strong>
    </div>
    <div class="summary-card">
      <span class="summary-label">{t('screener.summary.analysed')}</span>
      <strong>{counts.analysed}</strong>
    </div>
    <div class="summary-card">
      <span class="summary-label">{t('screener.summary.belowFair')}</span>
      <strong>{belowFair}</strong>
    </div>
    <div class="summary-card">
      <span class="summary-label">{t('screener.summary.avgScore')}</span>
      <strong>{averageScore}</strong>
    </div>
  </div>

  <div class="filter-bar">
    <div class="filter-search">
      <TextInput bind:value={search} placeholder={t('screener.search')} />
    </div>
    <Select value={typeFilter} options={typeOptions} onchange={(e) => (typeFilter = e.target.value)} />
    <label class="check">
      <input type="checkbox" bind:checked={heldOnly} />
      {t('screener.heldOnly')}
    </label>
    <label class="check">
      <input type="checkbox" bind:checked={analysedOnly} />
      {t('screener.analysedOnly')}
    </label>
    <Select value={verdictFilter} options={verdictOptions} onchange={(e) => (verdictFilter = e.target.value)} />
  </div>

  {#if sorted.length === 0}
    <p class="state">{t('screener.noResults')}</p>
  {:else}
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            {#each COLUMNS as col (col.key)}
              <SortableTh {col} sorter={tableSorter} />
            {/each}
          </tr>
        </thead>
        <tbody>
          {#each sorted as item (item.market_code)}
            <tr class="row" onclick={() => openDetail(item)}>
              <td>
                <span class="name">{item.ticker || item.market_code}</span>
                <span class="desc">{item.name}</span>
                {#if item.stale}<span class="badge verdict-warn">{t('screener.stale')}</span>{/if}
              </td>
              <td><span class="badge type-badge">{typeLabel(item.asset_type)}</span></td>
              <td>{item.held ? t('screener.held') : '—'}</td>
              <td class="num">{priceText(item)}</td>
              <td class="num">{fairText(item)}</td>
              <td class="num">{marginText(item)}</td>
              <td class="num">{ratioText(item.pe)}</td>
              <td class="num">{roeText(item)}</td>
              <td class="num">{scoreText(item)}</td>
              <td><span class="badge {trendClass(item.trend)}">{item.trend ? trendLabel(item.trend) : '—'}</span></td>
              <td><span class="badge {verdictClass(item)}">{verdictLabel(item)}</span></td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  {/if}
{/if}

<StockAnalysisModal
  open={detailOpen}
  analysis={detail}
  loading={detailLoading}
  error={detailError}
  syncing={detailSyncing}
  onclose={() => { detailOpen = false; detail = null; }}
  onrefresh={refreshDetail}
/>

<style>
  .currency-note {
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .sync-message {
    margin: 0 0 var(--space-3);
    padding: var(--space-2) var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface-alt);
    font-size: var(--font-size-sm);
    color: var(--color-text-secondary);
  }
  .summary {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: var(--space-3);
    margin-bottom: var(--space-4);
  }
  .summary-card {
    display: flex;
    flex-direction: column;
    gap: var(--space-1);
    padding: var(--space-3) var(--space-4);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    background: var(--color-surface);
    box-shadow: var(--shadow-sm);
  }
  .summary-label {
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .summary-card strong {
    font-size: var(--font-size-xl);
  }
  .filter-bar {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    flex-wrap: wrap;
    margin-bottom: var(--space-3);
  }
  .filter-search {
    min-width: 240px;
    flex: 1;
  }
  .check {
    display: flex;
    align-items: center;
    gap: var(--space-1);
    font-size: var(--font-size-sm);
    color: var(--color-text-secondary);
  }
  .table-wrap {
    overflow-x: auto;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
  }
  .data-table {
    width: 100%;
    border-collapse: collapse;
    font-size: var(--font-size-sm);
  }
  :global(.data-table th),
  .data-table td {
    padding: var(--space-2) var(--space-3);
    border-bottom: 1px solid var(--color-border);
    text-align: left;
    white-space: nowrap;
  }
  :global(.data-table th) {
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
    background: var(--color-surface-alt);
  }
  .data-table tr:last-child td {
    border-bottom: none;
  }
  .row {
    cursor: pointer;
  }
  .row:hover {
    background: var(--color-surface-hover);
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .name {
    display: block;
    font-weight: var(--font-weight-medium);
  }
  .desc {
    display: block;
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .badge {
    padding: 2px var(--space-2);
    border-radius: var(--radius-sm);
    font-size: var(--font-size-xs);
  }
  .type-badge {
    background: var(--color-surface-alt);
    color: var(--color-text-secondary);
  }
  .verdict-good,
  .trend-good {
    background: var(--color-success-bg);
    color: var(--color-success);
  }
  .verdict-bad,
  .trend-bad {
    background: var(--color-danger-bg);
    color: var(--color-danger);
  }
  .verdict-warn,
  .trend-warn {
    background: var(--color-warning-bg);
    color: var(--color-warning);
  }
  .verdict-muted,
  .trend-muted {
    background: var(--color-surface-alt);
    color: var(--color-text-muted);
  }
  .trend-neutral {
    background: var(--color-primary-bg);
    color: var(--color-primary);
  }
  .state {
    margin: 0;
    color: var(--color-text-muted);
    font-size: var(--font-size-sm);
  }
  .error-card {
    padding: var(--space-4);
    border: 1px solid var(--color-danger);
    border-radius: var(--radius-md);
    display: flex;
    align-items: center;
    gap: var(--space-3);
  }
  .error-message {
    margin: 0;
    color: var(--color-danger);
  }
  .empty-action {
    margin-top: var(--space-3);
    text-align: center;
  }
  .link-btn {
    color: var(--color-primary);
    font-size: var(--font-size-sm);
  }
  @media (max-width: 900px) {
    .summary {
      grid-template-columns: 1fr 1fr;
    }
  }
</style>
