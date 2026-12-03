<script>
  import { onMount, onDestroy } from 'svelte';
  import { t } from '$lib/i18n/index.svelte';
  import { screenerApi } from '$lib/api/screener.js';
  import { formatAmount, formatDate, formatPercent, maskAmount } from '$lib/utils/format.svelte';
  import {
    DEFAULT_COLUMNS,
    SCREENER_FIELDS,
    SCREENER_STATE_V2_COLUMNS,
    SCREENER_STATE_VERSION,
    applyFilters,
    bandFor,
    buildSortLayer,
    computeBands,
    sortLabelKey,
    sortRows,
  } from '$lib/utils/screening.js';
  import PageHeader from '$lib/components/PageHeader.svelte';
  import Button from '$lib/components/Button.svelte';
  import LoadingSpinner from '$lib/components/LoadingSpinner.svelte';
  import EmptyState from '$lib/components/EmptyState.svelte';
  import StockAnalysisDetails from '$lib/components/StockAnalysisDetails.svelte';
  import { CRITERION_KEYS, TREND_METRICS } from '$lib/utils/analysisKeys.js';

  const SYMBOL_RE = /^[A-Z0-9^][A-Z0-9._\-=^]{0,19}$/;
  const RECOMMENDATIONS = ['strong_buy', 'buy', 'hold', 'none', 'sell', 'strong_sell'];
  const TREND_OPTIONS = ['growing', 'stable', 'mixed', 'deteriorating', 'insufficient'];
  const REC_KEYS = {
    strong_buy: 'screener.rec.strongBuy',
    buy: 'screener.rec.buy',
    hold: 'screener.rec.hold',
    sell: 'screener.rec.sell',
    strong_sell: 'screener.rec.strongSell',
    none: 'screener.rec.none',
    outperform: 'screener.rec.buy',
    underperform: 'screener.rec.sell',
  };
  const fieldMap = Object.fromEntries(SCREENER_FIELDS.map((field) => [field.key, field]));

  let universes = $state([]);
  let universe = $state('');
  let data = $state(null);
  let loading = $state(true);
  let error = $state('');
  let importOpen = $state(false);
  let importName = $state('');
  let importText = $state('');
  let importReplace = $state(false);
  let importing = $state(false);
  let importError = $state('');
  let quickTicker = $state('');
  let quickAdding = $state(false);
  let quickMessage = $state('');
  let quickError = $state(false);
  let syncStatus = $state(null);
  let syncError = $state('');
  let pollTimer = null;
  let stateReady = $state(false);

  let filters = $state({ text: '', ranges: {}, categories: {}, quality: { criteria: {}, trend: '' } });
  let sortLayers = $state([]);
  let visible = $state([...DEFAULT_COLUMNS]);
  let showFilters = $state(false);
  let showQualityFilters = $state(false);
  let showSort = $state(false);
  let showColumns = $state(false);
  let sortField = $state('margin_of_safety_pct');
  let sortMode = $state('value-desc');

  let expanded = $state({});
  let details = $state({});
  let detailLoading = $state({});
  let detailErrors = $state({});

  let rows = $derived(data?.rows ?? []);
  let bands = $derived(computeBands(rows));
  let filtered = $derived(applyFilters(rows, filters));
  let sorted = $derived(sortRows(filtered, sortLayers, fieldMap, bands));
  let columns = $derived(SCREENER_FIELDS.filter((field) => visible.includes(field.key)));
  let sectors = $derived(
    [...new Set(rows.map((row) => row.sector).filter(Boolean))].sort((a, b) => a.localeCompare(b)),
  );
  let syncing = $derived(syncStatus?.running ?? false);
  let qualityActive = $derived(
    Object.values(filters.quality?.criteria ?? {}).some((value) => value && value !== 'any') ||
      Boolean(filters.quality?.trend),
  );
  let hasFilters = $derived(
    filters.text.trim() !== '' ||
      Object.values(filters.ranges).some((range) => range.min !== '' || range.max !== '') ||
      Object.values(filters.categories).some(Boolean) ||
      Object.values(filters.quality?.criteria ?? {}).some((value) => value && value !== 'any') ||
      Boolean(filters.quality?.trend),
  );

  $effect(() => {
    if (!stateReady || !universe) return;
    try {
      localStorage.setItem(
        `screener:${universe}`,
        JSON.stringify({ version: SCREENER_STATE_VERSION, filters, sortLayers, visible }),
      );
    } catch {
      // Private mode or a full storage quota: the screen still works.
    }
  });

  onMount(async () => {
    await loadUniverses();
    loading = false;
  });

  onDestroy(stopPolling);

  function message(e) {
    return typeof e?.message === 'string' ? e.message : t('screener.loadFailed');
  }

  async function loadUniverses() {
    try {
      universes = await screenerApi.universes();
      if (!universes.length) {
        universe = '';
        data = null;
        return;
      }
      if (!universe || !universes.some((item) => item.universe === universe)) {
        await selectUniverse(universes[0].universe);
      }
    } catch (e) {
      error = message(e);
    }
  }

  function loadState(name) {
    stateReady = false;
    filters = { text: '', ranges: {}, categories: {}, quality: { criteria: {}, trend: '' } };
    sortLayers = [];
    visible = [...DEFAULT_COLUMNS];
    try {
      const raw = localStorage.getItem(`screener:${name}`);
      if (!raw) return;
      const saved = JSON.parse(raw);
      if (saved.filters && typeof saved.filters === 'object') {
        filters = {
          text: saved.filters.text ?? '',
          ranges: saved.filters.ranges ?? {},
          categories: saved.filters.categories ?? {},
          quality: {
            criteria: saved.filters.quality?.criteria ?? {},
            trend: saved.filters.quality?.trend ?? '',
          },
        };
      }
      if (Array.isArray(saved.sortLayers)) sortLayers = saved.sortLayers;
      if (Array.isArray(saved.visible) && saved.visible.length) {
        visible =
          saved.version === SCREENER_STATE_VERSION
            ? saved.visible
            : [...new Set([...SCREENER_STATE_V2_COLUMNS, ...saved.visible])];
      }
    } catch {
      // Ignore a malformed saved screen.
    }
  }

  async function selectUniverse(name) {
    stopPolling();
    universe = name;
    quickTicker = '';
    quickAdding = false;
    quickMessage = '';
    quickError = false;
    expanded = {};
    details = {};
    detailLoading = {};
    detailErrors = {};
    loadState(name);
    data = null;
    error = '';
    syncError = '';
    loading = true;
    try {
      data = await screenerApi.rows(name);
      syncStatus = await screenerApi.status(name).catch(() => null);
      if (syncStatus?.running) startPolling();
    } catch (e) {
      error = message(e);
    } finally {
      loading = false;
      stateReady = true;
    }
  }

  async function loadRows() {
    if (!universe) return;
    try {
      data = await screenerApi.rows(universe);
    } catch (e) {
      error = message(e);
    }
  }

  async function refresh() {
    if (!universe || syncing) return;
    syncError = '';
    try {
      syncStatus = await screenerApi.startSync(universe);
      startPolling();
    } catch (e) {
      syncError = message(e);
    }
  }

  function startPolling() {
    stopPolling();
    pollTimer = setInterval(async () => {
      const current = universe;
      try {
        const status = await screenerApi.status(current);
        if (current !== universe) return;
        syncStatus = status;
        if (!status.running) {
          stopPolling();
          expanded = {};
          details = {};
          detailLoading = {};
          detailErrors = {};
          await loadRows();
          await loadUniverses();
        }
      } catch {
        stopPolling();
      }
    }, 3000);
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  async function submitImport() {
    const name = importName.trim() || universe || 'My universe';
    if (!importText.trim()) return;
    importing = true;
    importError = '';
    try {
      await screenerApi.importSymbols(name, importText, importReplace);
      importOpen = false;
      importText = '';
      importName = '';
      importReplace = false;
      await loadUniverses();
      await selectUniverse(name);
    } catch (e) {
      importError = message(e);
    } finally {
      importing = false;
    }
  }

  async function removeUniverse() {
    if (!universe || !window.confirm(t('screener.deleteConfirm'))) return;
    try {
      await screenerApi.removeUniverse(universe);
      universe = '';
      data = null;
      await loadUniverses();
    } catch (e) {
      error = message(e);
    }
  }

  async function addTicker() {
    if (!universe || syncing) return;
    const symbol = quickTicker.trim().toUpperCase();
    if (!SYMBOL_RE.test(symbol)) {
      quickMessage = t('screener.addTickerInvalid');
      quickError = true;
      return;
    }
    quickAdding = true;
    quickMessage = '';
    quickError = false;
    try {
      const result = await screenerApi.importSymbols(universe, symbol, false);
      if (!result.added) {
        quickMessage = t('screener.addTickerExists');
        quickError = true;
        return;
      }
      quickTicker = '';
      await loadRows();
      await refresh();
    } catch (e) {
      quickMessage = message(e);
      quickError = true;
    } finally {
      quickAdding = false;
    }
  }

  async function toggleDetail(row) {
    const symbol = row.market_code;
    if (expanded[symbol]) {
      const next = { ...expanded };
      delete next[symbol];
      expanded = next;
      return;
    }
    expanded = { ...expanded, [symbol]: true };
    if (details[symbol] || detailLoading[symbol]) return;
    detailLoading = { ...detailLoading, [symbol]: true };
    detailErrors = { ...detailErrors, [symbol]: '' };
    try {
      const analysis = await screenerApi.detail(universe, symbol);
      details = { ...details, [symbol]: analysis };
    } catch (e) {
      detailErrors = { ...detailErrors, [symbol]: message(e) };
    } finally {
      detailLoading = { ...detailLoading, [symbol]: false };
    }
  }

  function recommendationLabel(value) {
    return value ? t(REC_KEYS[value] ?? value) : '—';
  }

  function trendLabel(value) {
    return value ? t(`analysis.trend.${value}`) : '—';
  }

  function money(value, currency) {
    const code = currency ?? '';
    return maskAmount(`${formatAmount(value)} ${code}`.trim(), code);
  }

  function compactNumber(value) {
    const absolute = Math.abs(value);
    for (const [size, suffix] of [
      [1e12, 'T'],
      [1e9, 'B'],
      [1e6, 'M'],
      [1e3, 'K'],
    ]) {
      if (absolute >= size) return `${formatAmount(value / size)}${suffix}`;
    }
    return formatAmount(value);
  }

  function formatCell(field, row) {
    if (field.format === 'recommendation') return recommendationLabel(row[field.key]);
    if (field.format === 'trend') return trendLabel(row[field.key]);
    const value = row[field.key];
    if (value == null) return '—';
    switch (field.format) {
      case 'pct':
        return formatPercent(value, { sign: field.sign });
      case 'money':
        return money(value, row.currency);
      case 'marketCap':
        return `${compactNumber(value)}${row.currency ? ` ${row.currency}` : ''}`;
      case 'score':
        return `${value}/${row.checklist_max ?? 8}`;
      case 'text':
        return value;
      default:
        return formatAmount(value);
    }
  }

  function cellClass(field, row) {
    if (field.format === 'recommendation' || field.format === 'trend') return '';
    const band = bandFor(field, row[field.key], bands[field.key] ?? []);
    return band ? `band-${band}` : '';
  }

  function badgeClass(field, row) {
    const band = bandFor(field, row[field.key], bands[field.key] ?? []);
    if (band === 'green') return 'verdict-good';
    if (band === 'yellow') return 'verdict-warn';
    if (band === 'red') return 'verdict-bad';
    return 'verdict-muted';
  }

  function alignClass(field) {
    return ['pct', 'number', 'money', 'marketCap', 'score'].includes(field.format) ? 'num' : '';
  }

  function rangeFor(key) {
    return filters.ranges[key] ?? { min: '', max: '' };
  }

  function setText(value) {
    filters = { ...filters, text: value };
  }

  function setRange(key, part, value) {
    filters = {
      ...filters,
      ranges: { ...filters.ranges, [key]: { ...rangeFor(key), [part]: value } },
    };
  }

  function setCategory(key, value) {
    filters = { ...filters, categories: { ...filters.categories, [key]: value } };
  }

  function clearFilters() {
    filters = { text: '', ranges: {}, categories: {}, quality: { criteria: {}, trend: '' } };
  }

  function setCriterion(key, value) {
    filters = {
      ...filters,
      quality: { ...filters.quality, criteria: { ...filters.quality.criteria, [key]: value } },
    };
  }

  function setQualityTrend(value) {
    filters = { ...filters, quality: { ...filters.quality, trend: value } };
  }

  function sortKeyFor(field) {
    if (field.key === 'quality') return 'checklist_score';
    if (field.key === 'trends') return 'trend';
    return field.key;
  }

  function setSort(fieldKey) {
    const isCategory = fieldMap[fieldKey]?.band === 'category';
    const mode = isCategory ? 'category' : 'value';
    const existing = sortLayers.find((layer) => layer.field === fieldKey && layer.mode === mode);
    const defaultDir = fieldMap[fieldKey]?.format === 'text' && !isCategory ? 'asc' : 'desc';
    const dir = existing ? (existing.dir === 'asc' ? 'desc' : 'asc') : defaultDir;
    sortLayers = [
      { field: fieldKey, mode, dir },
      ...sortLayers.filter((layer) => !(layer.field === fieldKey && layer.mode === mode)),
    ];
  }

  function sortIndicator(fieldKey) {
    const layer = sortLayers.find((item) => item.field === fieldKey);
    if (!layer) return '';
    return layer.dir === 'asc' ? '▲' : '▼';
  }

  function setSortField(value) {
    sortField = value;
    sortMode = fieldMap[value]?.band === 'category' ? 'category-best' : 'value-desc';
  }

  function addSort() {
    const layer = buildSortLayer(fieldMap[sortField], sortMode);
    if (layer) sortLayers = [...sortLayers, layer];
  }

  function removeSort(index) {
    sortLayers = sortLayers.filter((_, position) => position !== index);
  }

  function moveSort(index, delta) {
    const target = index + delta;
    if (target < 0 || target >= sortLayers.length) return;
    const next = [...sortLayers];
    [next[index], next[target]] = [next[target], next[index]];
    sortLayers = next;
  }

  function sortLabel(layer) {
    return t(sortLabelKey(layer));
  }

  function toggleColumn(key) {
    visible = visible.includes(key) ? visible.filter((item) => item !== key) : [...visible, key];
  }

  function bandTitle(field) {
    if (field.band === 'sign') return t('screener.band.sign');
    if (field.band !== 'cluster') return '';
    const cuts = bands[field.key] ?? [];
    const formatCut = field.format === 'pct' ? (cut) => formatPercent(cut) : (cut) => formatAmount(cut);
    return cuts.length
      ? t('screener.band.cuts', { cuts: cuts.map(formatCut).join(' · ') })
      : '';
  }

  function headerTitle(field) {
    const parts = [];
    if (field.shortLabelKey) parts.push(t(field.labelKey));
    if (field.hintKey) parts.push(t(field.hintKey));
    const band = bandTitle(field);
    if (band) parts.push(band);
    return parts.join(' · ');
  }

  function criterionLabel(key) {
    return t(CRITERION_KEYS[key] ?? key);
  }

  function criterionValue(criterion) {
    if (criterion.unit === 'pct') {
      if (criterion.key === 'growth') {
        return `${formatPercent(criterion.value)} / ${formatPercent(criterion.secondary)}`;
      }
      return formatPercent(criterion.value);
    }
    return formatAmount(criterion.value);
  }

  function criterionState(criterion) {
    if (criterion.passed == null) return t('analysis.criterion.unknown');
    return criterion.passed ? t('analysis.criterion.pass') : t('analysis.criterion.fail');
  }

  function criterionTooltip(criterion) {
    return `${criterionLabel(criterion.key)}: ${criterionValue(criterion)} · ${criterionState(criterion)}`;
  }

  function checklistTextClass(value) {
    if (value === 'strong' || value === 'good') return 'quality-good';
    if (value === 'fair') return 'quality-warn';
    if (value === 'weak') return 'quality-bad';
    return 'quality-muted';
  }

  function trendTextClass(value) {
    if (value === 'growing' || value === 'improving') return 'quality-good';
    if (value === 'declining' || value === 'deteriorating') return 'quality-bad';
    if (value === 'stable' || value === 'mixed' || value === 'volatile') return 'quality-warn';
    return 'quality-muted';
  }

  function trendBarClass(value) {
    if (value === 'growing' || value === 'improving') return 'good';
    if (value === 'declining' || value === 'deteriorating') return 'bad';
    if (value === 'stable' || value === 'mixed' || value === 'volatile') return 'warn';
    return 'muted';
  }

</script>

<PageHeader title={t('screener.pageTitle')} subtitle={t('screener.pageSubtitle')} />

{#if importOpen}
  <section class="tool-panel import-panel">
    <h3>{t('screener.importTitle')}</h3>
    <label class="field">
      <span>{t('screener.importName')}</span>
      <input value={importName} placeholder="S&P 500" oninput={(event) => (importName = event.target.value)} />
    </label>
    <label class="field">
      <span>{t('screener.importHint')}</span>
      <textarea
        rows="6"
        placeholder={t('screener.importPlaceholder')}
        value={importText}
        oninput={(event) => (importText = event.target.value)}
      ></textarea>
    </label>
    <label class="check">
      <input type="checkbox" checked={importReplace} onchange={(event) => (importReplace = event.target.checked)} />
      {t('screener.importReplace')}
    </label>
    {#if importError}<p class="error-message">{importError}</p>{/if}
    <div class="panel-actions">
      <Button size="sm" onclick={submitImport} disabled={importing || !importText.trim()}>
        {importing ? t('screener.syncing') : t('screener.importSubmit')}
      </Button>
      <Button variant="secondary" size="sm" onclick={() => (importOpen = false)}>
        {t('screener.importCancel')}
      </Button>
      {#if universe}
        <Button variant="danger" size="sm" onclick={removeUniverse}>{t('screener.deleteUniverse')}</Button>
      {/if}
    </div>
  </section>
{/if}

{#if loading}
  <LoadingSpinner message={t('screener.loading')} />
{:else if error}
  <div class="error-card">
    <p class="error-message">{error}</p>
    <Button variant="secondary" size="sm" onclick={() => selectUniverse(universe)}>{t('common.retry')}</Button>
  </div>
{:else if !universes.length}
  <EmptyState title={t('screener.noUniverses')} message={t('screener.noUniversesMsg')} />
  <div class="empty-action">
    <Button variant="primary" size="sm" onclick={() => (importOpen = true)}>{t('screener.import')}</Button>
  </div>
{:else}
  <section class="universe-block">
    <header class="universe-head">
      <div class="universe-id">
        <span class="eyebrow">{t('screener.universe')}</span>
        <h2>{universe}</h2>
        <p class="universe-meta">
          {t('screener.rowsCount', { shown: sorted.length, total: rows.length })}
          {#if data?.as_of}<span> · {t('screener.lastSync', { date: formatDate(data.as_of) })}</span>{/if}
          {#if syncing}<span> · {t('screener.syncing')} {syncStatus.done}/{syncStatus.total}</span>{/if}
        </p>
      </div>
      <div class="universe-actions">
        <label class="switch">
          <span>{t('screener.switchUniverse')}</span>
          <select
            class="universe-select"
            value={universe}
            onchange={(event) => selectUniverse(event.target.value)}
          >
            {#each universes as item (item.universe)}
              <option value={item.universe}>{item.universe}</option>
            {/each}
          </select>
        </label>
        <div class="quick-add">
          <input
            type="text"
            aria-label={t('screener.addTicker')}
            placeholder={t('screener.addTickerPlaceholder')}
            value={quickTicker}
            disabled={syncing || quickAdding}
            oninput={(event) => (quickTicker = event.target.value)}
            onkeydown={(event) => {
              if (event.key === 'Enter') addTicker();
            }}
          />
          <Button
            size="sm"
            onclick={addTicker}
            disabled={syncing || quickAdding || !quickTicker.trim()}
          >
            {quickAdding ? '…' : t('screener.addTickerAction')}
          </Button>
        </div>
        <Button variant="secondary" size="sm" onclick={() => (importOpen = !importOpen)}>
          {t('screener.import')}
        </Button>
        <Button variant="primary" size="sm" onclick={refresh} disabled={syncing}>
          {syncing ? t('screener.syncing') : t('screener.sync')}
        </Button>
      </div>
    </header>
    {#if quickMessage}<p class="quick-message" class:error={quickError}>{quickMessage}</p>{/if}
    {#if syncError}<p class="sync-message error-message">{syncError}</p>{/if}
    <div class="universe-body">
      {#if rows.length}
        <div class="toolbar">
    <input
      class="search"
      type="search"
      placeholder={t('screener.search')}
      value={filters.text}
      oninput={(event) => setText(event.target.value)}
    />
    <Button variant="secondary" size="sm" onclick={() => (showFilters = !showFilters)}>
      {t('screener.filters')}{hasFilters ? ' •' : ''}
    </Button>
    {#if hasFilters}
      <Button variant="secondary" size="sm" onclick={clearFilters}>{t('screener.clearFilters')}</Button>
    {/if}
    <Button variant="secondary" size="sm" onclick={() => (showQualityFilters = !showQualityFilters)}>
      {t('screener.qualityFilters')}{qualityActive ? ' •' : ''}
    </Button>
    <Button variant="secondary" size="sm" onclick={() => (showSort = !showSort)}>
      {t('screener.sort')}{sortLayers.length ? ` (${sortLayers.length})` : ''}
    </Button>
    <Button variant="secondary" size="sm" onclick={() => (showColumns = !showColumns)}>
      {t('screener.columns')}
    </Button>
        </div>

        {#if showSort}
    <section class="tool-panel">
      <div class="sort-list">
        {#each sortLayers as layer, index (index)}
          <div class="sort-row">
            <span class="sort-field">{t(fieldMap[layer.field]?.labelKey ?? layer.field)}</span>
            <span class="sort-dir">{sortLabel(layer)}</span>
            <button type="button" class="icon-btn" onclick={() => moveSort(index, -1)} disabled={index === 0}>↑</button>
            <button
              type="button"
              class="icon-btn"
              onclick={() => moveSort(index, 1)}
              disabled={index === sortLayers.length - 1}
            >↓</button>
            <button type="button" class="icon-btn" onclick={() => removeSort(index)}>✕</button>
          </div>
        {/each}
        {#if !sortLayers.length}<p class="muted">{t('screener.sortHint')}</p>{/if}
      </div>
      <div class="sort-add">
        <select
          value={sortField}
          aria-label={t('screener.sortField')}
          onchange={(event) => setSortField(event.target.value)}
        >
          {#each SCREENER_FIELDS.filter((field) => field.band !== 'none') as field (field.key)}
            <option value={field.key}>{t(field.labelKey)}</option>
          {/each}
        </select>
        {#if fieldMap[sortField]?.band === 'category'}
          <select bind:value={sortMode} aria-label={t('screener.sortMode')}>
            <option value="category-best">{t('screener.sort.categoryAsc')}</option>
            <option value="category-worst">{t('screener.sort.categoryDesc')}</option>
          </select>
        {:else}
          <select bind:value={sortMode} aria-label={t('screener.sortMode')}>
            <option value="value-desc">{t('screener.sort.valueDesc')}</option>
            <option value="value-asc">{t('screener.sort.valueAsc')}</option>
            {#if fieldMap[sortField]?.band === 'cluster'}
              <option value="band-green">{t('screener.sort.bandGreen')}</option>
              <option value="band-red">{t('screener.sort.bandRed')}</option>
            {/if}
          </select>
        {/if}
        <Button size="sm" onclick={addSort}>{t('screener.addSort')}</Button>
      </div>
    </section>
  {/if}

  {#if showQualityFilters}
    <section class="tool-panel quality-panel">
      <h3>{t('screener.qualityFilters')}</h3>
      <div class="quality-grid">
        {#each Object.entries(CRITERION_KEYS) as [key, labelKey] (key)}
          <label class="quality-filter">
            <span>{t(labelKey)}</span>
            <select
              value={filters.quality.criteria[key] ?? 'any'}
              onchange={(event) => setCriterion(key, event.target.value)}
            >
              <option value="any">{t('screener.any')}</option>
              <option value="pass">{t('analysis.criterion.pass')}</option>
              <option value="fail">{t('analysis.criterion.fail')}</option>
            </select>
          </label>
        {/each}
        <label class="quality-filter">
          <span>{t('analysis.table.trend')}</span>
          <select
            value={filters.quality.trend}
            onchange={(event) => setQualityTrend(event.target.value)}
          >
            <option value="">{t('screener.any')}</option>
            {#each TREND_OPTIONS as value (value)}
              <option value={value}>{trendLabel(value)}</option>
            {/each}
          </select>
        </label>
      </div>
    </section>
  {/if}

  {#if showColumns}
    <section class="tool-panel columns-panel">
      {#each SCREENER_FIELDS as field (field.key)}
        <label class="check">
          <input
            type="checkbox"
            checked={visible.includes(field.key)}
            onchange={() => toggleColumn(field.key)}
          />
          {t(field.labelKey)}
        </label>
      {/each}
    </section>
  {/if}

  <div class="table-wrap">
    <table class="data-table">
      <thead>
        <tr>
          <th class="asset-head">{t('analysis.table.asset')}</th>
          {#each columns as field (field.key)}
            <th class={alignClass(field)} title={headerTitle(field)}>
              <button type="button" class="th-sort" onclick={() => setSort(sortKeyFor(field))}>
                {t(field.shortLabelKey ?? field.labelKey)}<span class="arrow">{sortIndicator(sortKeyFor(field))}</span>
              </button>
            </th>
          {/each}
        </tr>
        {#if showFilters}
          <tr class="filter-row">
            <th>
              <input
                type="search"
                placeholder={t('screener.search')}
                value={filters.text}
                oninput={(event) => setText(event.target.value)}
              />
              <select
                aria-label={t('screener.column.sector')}
                value={filters.categories.sector ?? ''}
                onchange={(event) => setCategory('sector', event.target.value)}
              >
                <option value="">{t('screener.all')}</option>
                {#each sectors as sector (sector)}
                  <option value={sector}>{sector}</option>
                {/each}
              </select>
            </th>
            {#each columns as field (field.key)}
              <th class={alignClass(field)}>
                {#if field.format === 'quality' || field.format === 'trends'}
                  <span class="filter-empty">—</span>
                {:else if field.format === 'recommendation'}
                  <select value={filters.categories[field.key] ?? ''} onchange={(event) => setCategory(field.key, event.target.value)}>
                    <option value="">{t('screener.all')}</option>
                    {#each RECOMMENDATIONS as value (value)}
                      <option value={value}>{recommendationLabel(value)}</option>
                    {/each}
                  </select>
                {:else if field.format === 'trend'}
                  <select value={filters.categories[field.key] ?? ''} onchange={(event) => setCategory(field.key, event.target.value)}>
                    <option value="">{t('screener.all')}</option>
                    {#each TREND_OPTIONS as value (value)}
                      <option value={value}>{trendLabel(value)}</option>
                    {/each}
                  </select>
                {:else}
                  <div class="range">
                    <input
                      type="number"
                      placeholder={t('screener.min')}
                      value={rangeFor(field.key).min}
                      oninput={(event) => setRange(field.key, 'min', event.target.value)}
                    />
                    <input
                      type="number"
                      placeholder={t('screener.max')}
                      value={rangeFor(field.key).max}
                      oninput={(event) => setRange(field.key, 'max', event.target.value)}
                    />
                  </div>
                {/if}
              </th>
            {/each}
          </tr>
        {/if}
      </thead>
      <tbody>
        {#each sorted as row (row.market_code)}
          <tr class="row" onclick={() => toggleDetail(row)}>
            <td class="asset">
              <div class="asset-wrap">
                <button
                  type="button"
                  class="expand-btn"
                  aria-label={t(expanded[row.market_code] ? 'screener.collapse' : 'screener.expand')}
                  onclick={(event) => {
                    event.stopPropagation();
                    toggleDetail(row);
                  }}
                >
                  {expanded[row.market_code] ? '▾' : '▸'}
                </button>
                <div class="asset-info">
                  <span class="name">{row.market_code}</span>
                  <span class="desc">{row.name}</span>
                  {#if row.sector}<span class="sector">{row.sector}</span>{/if}
                  {#if row.stale}<span class="badge verdict-warn">{t('analysis.stale')}</span>{/if}
                </div>
              </div>
            </td>
            {#each columns as field (field.key)}
              <td class="{alignClass(field)} {cellClass(field, row)}">
                {#if field.format === 'quality'}
                  <div class="quality-compact">
                    <div class="quality-dots">
                      {#each row.criteria ?? [] as criterion (criterion.key)}
                        <span
                          class="quality-dot {criterion.passed === true ? 'pass' : criterion.passed === false ? 'fail' : 'unknown'}"
                          title={criterionTooltip(criterion)}
                        ></span>
                      {/each}
                    </div>
                    <span class="quality-summary">
                      {row.checklist_score != null && row.checklist_max ? `${row.checklist_score}/${row.checklist_max}` : '—'}
                      <span class={checklistTextClass(row.checklist_verdict)}>
                        {row.checklist_verdict ? t(`analysis.verdict.${row.checklist_verdict}`) : ''}
                      </span>
                    </span>
                  </div>
                {:else if field.format === 'trends'}
                  <div class="trends-compact">
                    <div class="trend-bars">
                      {#each TREND_METRICS as metric (metric.key)}
                        {@const verdict = row.trend_metrics?.[metric.key]}
                        <span
                          class="trend-bar {trendBarClass(verdict)}"
                          title={`${t(metric.labelKey)}: ${trendLabel(verdict)}`}
                        ></span>
                      {/each}
                    </div>
                    <span class="trends-verdict {trendTextClass(row.trend)}">{trendLabel(row.trend)}</span>
                  </div>
                {:else if field.format === 'recommendation' || field.format === 'trend'}
                  <span class="badge {badgeClass(field, row)}">{formatCell(field, row)}</span>
                {:else}
                  {formatCell(field, row)}
                {/if}
              </td>
            {/each}
          </tr>
          {#if expanded[row.market_code]}
            <tr class="detail-row">
              <td colspan={columns.length + 1}>
                {#if detailLoading[row.market_code]}
                  <p class="detail-state">{t('analysis.detail.loading')}</p>
                {:else if detailErrors[row.market_code]}
                  <p class="detail-state error-text">{detailErrors[row.market_code]}</p>
                {:else if details[row.market_code]}
                  <div class="detail-panel">
                    <StockAnalysisDetails
                      analysis={details[row.market_code]}
                      syncing={syncing}
                      onrefresh={refresh}
                    />
                  </div>
                {/if}
              </td>
            </tr>
          {/if}
        {/each}
      </tbody>
        </table>
      </div>
      {:else}
        <EmptyState title={t('screener.noRows')} message={t('screener.noRowsMsg')} />
      {/if}
    </div>
  </section>
{/if}


<style>
  .universe-block {
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    background: var(--color-surface);
  }
  .universe-head {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: var(--space-3);
    padding: var(--space-4);
    border-bottom: 1px solid var(--color-border);
  }
  .universe-id h2 {
    margin: 0;
    font-size: var(--font-size-lg);
  }
  .eyebrow {
    display: block;
    margin-bottom: var(--space-1);
    font-size: var(--font-size-xs);
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--color-text-muted);
  }
  .universe-meta {
    margin: var(--space-1) 0 0;
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .universe-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: var(--space-2);
  }
  .switch {
    display: flex;
    flex-direction: column;
    gap: var(--space-1);
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .universe-select {
    max-width: 220px;
  }
  .quick-add {
    display: flex;
    gap: var(--space-1);
  }
  .quick-add input {
    width: 150px;
  }
  .quick-message {
    margin: 0;
    padding: var(--space-2) var(--space-4) 0;
    font-size: var(--font-size-xs);
    color: var(--color-text-secondary);
  }
  .quick-message.error {
    color: var(--color-danger);
  }
  .universe-body {
    padding: var(--space-3) var(--space-4) var(--space-4);
  }
  .universe-block > .sync-message {
    margin: var(--space-3) var(--space-4) 0;
  }
  .empty-action {
    margin-top: var(--space-3);
    text-align: center;
  }
  .tool-panel {
    margin-bottom: var(--space-3);
    padding: var(--space-3) var(--space-4);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    background: var(--color-surface);
  }
  .import-panel h3 {
    margin: 0 0 var(--space-3);
    font-size: var(--font-size-sm);
  }
  .field {
    display: flex;
    flex-direction: column;
    gap: var(--space-1);
    margin-bottom: var(--space-3);
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .field textarea {
    font-family: var(--font-mono);
  }
  .check {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    margin-right: var(--space-3);
    font-size: var(--font-size-sm);
  }
  .panel-actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
    margin-top: var(--space-2);
  }
  .toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2);
    margin-bottom: var(--space-3);
  }
  .search {
    min-width: 260px;
    flex: 1;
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
  .error-card {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    padding: var(--space-4);
    border: 1px solid var(--color-danger);
    border-radius: var(--radius-md);
  }
  .error-message {
    margin: 0;
    color: var(--color-danger);
  }
  .muted {
    margin: 0 0 var(--space-2);
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .sort-list {
    margin-bottom: var(--space-3);
  }
  .sort-row {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-1) 0;
    font-size: var(--font-size-sm);
  }
  .sort-field {
    min-width: 180px;
    font-weight: var(--font-weight-medium);
  }
  .sort-dir {
    min-width: 110px;
    color: var(--color-text-muted);
    font-size: var(--font-size-xs);
  }
  .sort-add {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
  }
  .icon-btn {
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    background: var(--color-surface);
    padding: 0 var(--space-2);
    cursor: pointer;
  }
  .icon-btn:disabled {
    opacity: 0.35;
    cursor: default;
  }
  .columns-panel {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
    gap: var(--space-2);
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
    padding: var(--space-2);
    border-bottom: 1px solid var(--color-border);
    text-align: left;
    white-space: nowrap;
  }
  :global(.data-table th) {
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
    background: var(--color-surface-alt);
    vertical-align: bottom;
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
  .expand-btn {
    border: none;
    background: none;
    padding: 0;
    color: var(--color-primary);
    font-size: var(--font-size-sm);
    cursor: pointer;
  }
  .asset-head,
  .asset {
    position: sticky;
    left: 0;
    z-index: 1;
    background: var(--color-surface);
  }
  .asset-head {
    background: var(--color-surface-alt);
  }
  .asset-wrap {
    display: flex;
    align-items: flex-start;
    gap: var(--space-1);
  }
  .asset-info {
    display: flex;
    flex-direction: column;
    gap: 1px;
  }
  .sector {
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .quality-compact,
  .trends-compact {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 2px;
  }
  .quality-dots {
    display: grid;
    grid-template-columns: repeat(4, 7px);
    gap: 2px;
  }
  .quality-summary {
    font-size: var(--font-size-xs);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  .quality-summary > span {
    margin-left: 2px;
  }
  .quality-good {
    color: var(--color-success);
  }
  .quality-bad {
    color: var(--color-danger);
  }
  .quality-warn {
    color: var(--color-warning);
  }
  .quality-muted {
    color: var(--color-text-muted);
  }
  .trends-verdict {
    font-size: var(--font-size-xs);
    white-space: nowrap;
  }
  .quality-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--color-border);
  }
  .quality-dot.pass {
    background: var(--color-success);
  }
  .quality-dot.fail {
    background: var(--color-danger);
  }
  .quality-dot.unknown {
    background: var(--color-border);
  }
  .trend-bars {
    display: flex;
    align-items: flex-end;
    gap: 2px;
    height: 16px;
  }
  .trend-bar {
    width: 5px;
    height: 12px;
    border-radius: 2px;
    background: var(--color-border);
  }
  .trend-bar.good {
    background: var(--color-success);
  }
  .trend-bar.warn {
    background: var(--color-warning);
  }
  .trend-bar.bad {
    background: var(--color-danger);
  }
  .trend-bar.muted {
    background: var(--color-border);
  }
  .detail-row td {
    padding: 0;
    white-space: normal;
    background: var(--color-surface-alt);
  }
  .detail-panel {
    padding: var(--space-4);
    background: var(--color-surface);
  }
  .detail-state {
    margin: 0;
    padding: var(--space-4);
    font-size: var(--font-size-sm);
    color: var(--color-text-muted);
  }
  .error-text {
    color: var(--color-danger);
  }
  .filter-empty {
    color: var(--color-text-muted);
  }
  .quality-panel h3 {
    margin: 0 0 var(--space-3);
    font-size: var(--font-size-sm);
  }
  .quality-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(170px, 1fr));
    gap: var(--space-3);
  }
  .quality-filter {
    display: flex;
    flex-direction: column;
    gap: var(--space-1);
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .name {
    display: block;
    font-weight: var(--font-weight-medium);
  }
  .desc {
    display: block;
    max-width: 190px;
    overflow: hidden;
    text-overflow: ellipsis;
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .badge {
    padding: 2px var(--space-2);
    border-radius: var(--radius-sm);
    font-size: var(--font-size-xs);
  }
  .verdict-good {
    background: var(--color-success-bg);
    color: var(--color-success);
  }
  .verdict-bad {
    background: var(--color-danger-bg);
    color: var(--color-danger);
  }
  .verdict-warn {
    background: var(--color-warning-bg);
    color: var(--color-warning);
  }
  .verdict-muted {
    background: var(--color-surface-alt);
    color: var(--color-text-muted);
  }
  .band-green {
    background: var(--color-success-bg);
  }
  .band-yellow {
    background: var(--color-warning-bg);
  }
  .band-red {
    background: var(--color-danger-bg);
  }
  .th-sort {
    display: inline-flex;
    align-items: center;
    gap: var(--space-1);
    border: none;
    background: none;
    padding: 0;
    font: inherit;
    color: inherit;
    cursor: pointer;
  }
  .arrow {
    color: var(--color-primary);
  }
  .filter-row input,
  .filter-row select {
    width: 100%;
    min-width: 70px;
    font-size: var(--font-size-xs);
  }
  .range {
    display: flex;
    gap: var(--space-1);
  }
</style>
