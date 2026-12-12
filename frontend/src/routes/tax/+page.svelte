<script>
  import { onMount } from 'svelte';
  import { analytics, currenciesApi, crud } from '$lib/api/analytics.js';
  import { t, locale } from '$lib/i18n/index.svelte';
  import { displayCurrency, setDisplayCurrency, currencySymbol, getSymbolFor } from '$lib/preferences/currency.svelte';
  import { formatAmount, formatDate, maskAmount } from '$lib/utils/format.svelte';
  import { countryLabel } from '$lib/utils/countries.js';
  import { countryColors, countrySplit, rulesetCountry } from '$lib/utils/taxView.js';
  import { LoadingSpinner, EmptyState } from '$lib/components/index.js';
  import ChartCard from '$lib/components/ChartCard.svelte';
  import StackedBarChart from '$lib/components/charts/StackedBarChart.svelte';
  import Select from '$lib/components/Select.svelte';
  import Button from '$lib/components/Button.svelte';
  import EditTransactionModal from '$lib/components/modals/EditTransactionModal.svelte';
  import TutorialOverlay from '$lib/tutorial/TutorialOverlay.svelte';
  import ReplayButton from '$lib/tutorial/replay/ReplayButton.svelte';
  import * as tutorialStore from '$lib/tutorial/TutorialStore.svelte';
  import { tax as taxTutorial } from '$lib/tutorial/definitions/index';
  import taxMock from '$lib/tutorial/mocks/tax';
  import PageHeader from '$lib/components/PageHeader.svelte';

  tutorialStore.registerMock('tax', taxMock);

  let loading = $state(true);
  let error = $state(null);
  let taxable = $state(null);
  let currencyCodes = $state([]);

  let _displayCurrency = $derived(displayCurrency());
  let _currencySymbol = $derived(currencySymbol());

  let ruleset = $state('');
  let expandedYear = $state(null);
  let expandedItem = $state(null);

  let editModalOpen = $state(false);
  let editingTransaction = $state(null);

  const rulesetOptions = ['spain', 'japan', 'default', 'latest', 'none'].map((key) => ({
    value: key,
    label: t(`fiscalRules.rule.${key}`),
  }));

  async function loadAll() {
    loading = true;
    error = null;
    try {
      taxable = await analytics.taxablePnlExtended(_displayCurrency, locale(), ruleset);
    } catch (e) {
      error = e.message || t('common.errorPrefix', { resource: 'tax data' });
    } finally {
      loading = false;
    }
  }

  function formatMoney(val, symbol = '') {
    if (val == null) return '-';
    return maskAmount(`${symbol}${formatAmount(val)}`, symbol);
  }

  function toggleYear(year) {
    expandedYear = expandedYear === year ? null : year;
  }

  function toggleItem(transactionId) {
    expandedItem = expandedItem === transactionId ? null : transactionId;
  }

  const chartData = $derived.by(() => {
    if (!taxable) return null;
    const years = taxable.fiscal_years;
    const colors = countryColors(years, taxable.ruleset);
    const computedCountry = rulesetCountry(taxable.ruleset);
    const datasets = [
      {
        label: computedCountry
          ? `${t('tax.reconciliation.computed')} · ${countryLabel(computedCountry, locale())}`
          : t('tax.reconciliation.computed'),
        data: years.map((y) => y.total_tax_owed ?? 0),
        color: computedCountry ? colors.get(computedCountry) : colors.get(null),
        stack: 'computed',
      },
    ];
    const confirmedCodes = new Set();
    for (const year of years) {
      for (const entry of year.confirmed_by_country ?? []) confirmedCodes.add(entry.country_code ?? null);
    }
    if (confirmedCodes.size === 0) {
      datasets.push({
        label: t('tax.reconciliation.confirmed'),
        data: years.map((y) => y.total_confirmed ?? 0),
        color: colors.get(null),
        stack: 'confirmed',
      });
    } else {
      const sorted = [...confirmedCodes].sort((a, b) => (a ?? 'zz').localeCompare(b ?? 'zz'));
      for (const code of sorted) {
        datasets.push({
          label: `${t('tax.reconciliation.confirmed')} · ${code ? countryLabel(code, locale()) : t('tax.notSet')}`,
          data: years.map(
            (y) => (y.confirmed_by_country ?? []).find((entry) => (entry.country_code ?? null) === code)?.total ?? 0,
          ),
          color: colors.get(code) ?? colors.get(null),
          stack: 'confirmed',
        });
      }
    }
    return { labels: years.map((y) => String(y.fiscal_year)), datasets };
  });

  function taxCategoryKey(cat) {
    return cat === 'capital_gains' ? 'capitalGains' : cat;
  }

  async function handleEditItem(item) {
    try {
      editingTransaction = await crud.transactions.getOne(item.transaction_id);
      editModalOpen = true;
    } catch (e) {
      error = e.message || t('common.errorPrefix', { resource: t('tax.title') });
    }
  }

  onMount(async () => {
    try {
      currencyCodes = await currenciesApi.getList();
    } catch (_) {}
    await loadAll();
  });

  let _tutWasOn = $state(tutorialStore.isActiveFor('tax'));
  $effect(() => {
    const on = tutorialStore.isActiveFor('tax');
    if (on && !_tutWasOn) loadAll();
    _tutWasOn = on;
  });
</script>

<PageHeader title={t('tax.title')}>
  <ReplayButton page="tax" />
  {#snippet actions()}
    <Select
      value={ruleset}
      placeholder={t('tax.ruleset')}
      options={rulesetOptions}
      onchange={(e) => { ruleset = e.target.value; loadAll(); }}
    />
    <Select
      value={_displayCurrency}
      options={currencyCodes.map(c => ({ value: c, label: c }))}
      onchange={(e) => { setDisplayCurrency(e.target.value); loadAll(); }}
    />
  {/snippet}
</PageHeader>

{#if loading}
  <LoadingSpinner message={t('tax.loading')} />
{:else if error}
  <div class="error-card">
    <p class="error-message">{error}</p>
    <Button variant="secondary" size="sm" onclick={loadAll}>{t('common.retry')}</Button>
  </div>
{:else if !taxable || taxable.fiscal_years.length === 0}
  <EmptyState title={t('tax.emptyTitle')} message={t('tax.emptyMsg')} />
{:else}
  {#if chartData}
    <div class="reconciliation">
      <ChartCard title={t('tax.reconciliationTitle')}>
        <StackedBarChart
          labels={chartData.labels}
          stacked={true}
          currencySymbol={_currencySymbol}
          datasets={chartData.datasets}
        />
      </ChartCard>
    </div>
  {/if}

  {#if taxable.rate_fallbacks?.length > 0}
    <div class="rate-warning">
      <div class="rate-warning-icon">⚠</div>
      <div class="rate-warning-content">
        <strong>{t('tax.rateFallbackTitle')}</strong>
        <p>{t('tax.rateFallbackMsg')}</p>
      </div>
    </div>
  {/if}

  <div class="table-wrap">
    <table class="data-table">
      <thead>
        <tr>
          <th>{t('tax.fiscalYear')}</th>
          <th class="num">{t('tax.realizedGains')}</th>
          <th class="num">{t('tax.dividends')}</th>
          <th class="num">{t('tax.total')}</th>
          <th class="num">{t('tax.taxOwed')}</th>
          <th class="num">{t('tax.sells')}</th>
          <th class="num">{t('tax.dividendCount')}</th>
        </tr>
      </thead>
      <tbody>
        {#each taxable.fiscal_years as year (year.fiscal_year)}
          <tr class="year-row" class:expanded={expandedYear === year.fiscal_year}>
            <td class="cell-name">
              <button class="expand-btn" onclick={() => toggleYear(year.fiscal_year)}>
                <span class="expand-icon">{expandedYear === year.fiscal_year ? '▼' : '▶'}</span>
                {year.fiscal_year}
              </button>
            </td>
            <td class="num {year.realized_gains_taxable >= 0 ? 'positive' : 'negative'}">
              {formatMoney(year.realized_gains_taxable, _currencySymbol)}
            </td>
            <td class="num {year.dividends_taxable >= 0 ? 'positive' : 'negative'}">
              {formatMoney(year.dividends_taxable, _currencySymbol)}
            </td>
            <td class="num {year.total_taxable >= 0 ? 'positive' : 'negative'}">
              {formatMoney(year.total_taxable, _currencySymbol)}
            </td>
            <td class="num">
              {#if year.tax_owed && typeof year.tax_owed === 'object'}
                {#each Object.entries(year.tax_owed) as [cat, amt]}
                  <div class="tax-cat-row">
                    <span class="tax-cat-label">{t(`tax.items.category.${taxCategoryKey(cat)}`)}</span>
                    <span>{formatMoney(amt, _currencySymbol)}</span>
                  </div>
                {/each}
              {:else}
                {formatMoney(year.tax_owed, _currencySymbol)}
              {/if}
            </td>
            <td class="num">{year.num_sells}</td>
            <td class="num">{year.num_dividends}</td>
          </tr>
          {#if expandedYear === year.fiscal_year && year.items?.length > 0}
            {@const split = countrySplit(year, ruleset)}
            <tr class="items-row">
              <td colspan="7">
                {#if split.length > 0}
                  <div class="country-split">
                    <h4>{t('tax.byCountry')}</h4>
                    <table class="taxes-table">
                      <thead>
                        <tr>
                          <th>{t('tax.taxes.country')}</th>
                          <th class="num">{t('tax.taxes.computed')}</th>
                          <th class="num">{t('tax.taxes.confirmed')}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {#each split as row (row.country_code ?? 'unset')}
                          <tr>
                            <td>{row.country_code ? countryLabel(row.country_code, locale()) : t('tax.notSet')}</td>
                            <td class="num">{row.computed == null ? '—' : formatMoney(row.computed, _currencySymbol)}</td>
                            <td class="num">{row.confirmed ? formatMoney(row.confirmed, _currencySymbol) : '—'}</td>
                          </tr>
                        {/each}
                      </tbody>
                    </table>
                    <p class="field-hint">{t('tax.byCountryHint')}</p>
                  </div>
                {/if}
                <div class="items-table-wrap">
                  <table class="items-table">
                    <thead>
                      <tr>
                        <th>{t('tax.items.date')}</th>
                        <th>{t('tax.items.taxRuleset')}</th>
                        <th>{t('tax.items.asset')}</th>
                        <th>{t('tax.items.category')}</th>
                        <th class="num">{t('tax.items.nativeAmount')}</th>
                        <th class="num">{t('tax.items.displayAmount', { currency: _currencySymbol })}</th>
                        <th>{t('tax.items.taxExemption')}</th>
                        <th class="num">{t('tax.items.taxableAmount')}</th>
                        <th class="num">{t('tax.items.taxOwed')}</th>
                        <th class="num">{t('tax.items.taxes')}</th>
                        <th>{t('common.actions')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {#each year.items as item (item.transaction_id)}
                        <tr class="item-row" class:expanded={expandedItem === item.transaction_id}>
                          <td>{formatDate(item.date)}</td>
                          <td>{item.fiscal_rule ? t(`fiscalRules.rule.${item.fiscal_rule}`) : '—'}</td>
                          <td>{item.ticker || item.market_code || item.name || `#${item.transaction_id}`}</td>
                          <td>{t(`tax.items.category.${taxCategoryKey(item.category)}`)}</td>
                          <td class="num">{maskAmount(`${getSymbolFor(item.currency)}${formatAmount(item.native_amount, item.currency)}`, getSymbolFor(item.currency))}</td>
                          <td class="num">{maskAmount(`${_currencySymbol}${formatAmount(item.display_amount, _displayCurrency)}`, _currencySymbol)}</td>
                          <td>{item.tax_policy || '—'}</td>
                          <td class="num">{maskAmount(`${_currencySymbol}${formatAmount(item.taxable_amount, _displayCurrency)}`, _currencySymbol)}</td>
                          <td class="num">{formatMoney(item.tax_owed, _currencySymbol)}</td>
                          <td class="num">
                            {#if item.taxes?.length > 0}
                              <button class="expand-btn" onclick={() => toggleItem(item.transaction_id)}>
                                <span class="expand-icon">{expandedItem === item.transaction_id ? '▼' : '▶'}</span>
                                {t('tax.items.taxCount', { count: item.taxes.length })}
                              </button>
                            {:else}
                              —
                            {/if}
                          </td>
                          <td>
                            <button
                              class="icon-btn"
                              title={t('common.edit')}
                              aria-label={t('transactions.editAria')}
                              onclick={() => handleEditItem(item)}
                            >
                              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                                <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"></path>
                                <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"></path>
                              </svg>
                            </button>
                          </td>
                        </tr>
                        {#if expandedItem === item.transaction_id && item.taxes?.length > 0}
                          <tr class="taxes-row">
                            <td colspan="11">
                              <table class="taxes-table">
                                <thead>
                                  <tr>
                                    <th>{t('tax.taxes.name')}</th>
                                    <th>{t('tax.taxes.country')}</th>
                                    <th class="num">{t('tax.taxes.computed')}</th>
                                    <th class="num">{t('tax.taxes.confirmed')}</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {#each item.taxes as line (line.tax_definition_id)}
                                    <tr>
                                      <td>{line.name}</td>
                                      <td>{line.country_code ? countryLabel(line.country_code, locale()) : '—'}</td>
                                      <td class="num">{formatMoney(line.computed, _currencySymbol)}</td>
                                      <td class="num">{line.confirmed == null ? '—' : formatMoney(line.confirmed, _currencySymbol)}</td>
                                    </tr>
                                  {/each}
                                </tbody>
                              </table>
                            </td>
                          </tr>
                        {/if}
                      {/each}
                    </tbody>
                  </table>
                </div>
              </td>
            </tr>
          {/if}
        {/each}
      </tbody>
      <tfoot>
        <tr>
          <td class="cell-name">{t('tax.totalTaxable')}</td>
          <td></td>
          <td></td>
          <td class="num">{formatMoney(taxable.total_taxable, _currencySymbol)}</td>
          <td class="num">{formatMoney(taxable.total_tax_owed, _currencySymbol)}</td>
          <td></td>
          <td></td>
        </tr>
      </tfoot>
    </table>
  </div>
{/if}

<TutorialOverlay definition={taxTutorial} page="tax" onfinish={loadAll} />

<EditTransactionModal
  open={editModalOpen}
  transaction={editingTransaction}
  onclose={() => { editModalOpen = false; editingTransaction = null; }}
  onsuccess={() => { editModalOpen = false; editingTransaction = null; loadAll(); }}
/>

<style>

  .rate-warning {
    display: flex;
    align-items: flex-start;
    gap: var(--space-3);
    background: var(--color-warning-bg, #fff3cd);
    border: 1px solid var(--color-warning-border, #ffc107);
    border-radius: var(--radius-md);
    padding: var(--space-4);
    margin-bottom: var(--space-6);
  }

  .rate-warning-icon {
    font-size: var(--font-size-xl);
    color: var(--color-warning, #856404);
    flex-shrink: 0;
  }

  .rate-warning-content {
    flex: 1;
    font-size: var(--font-size-sm);
    color: var(--color-text-primary);
  }

  .rate-warning-content strong {
    display: block;
    margin-bottom: var(--space-1);
    color: var(--color-warning, #856404);
  }

  .rate-warning-content p {
    margin: 0;
  }

  .table-wrap {
    overflow-x: auto;
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-sm);
  }

  .data-table {
    width: 100%;
    border-collapse: collapse;
    font-size: var(--font-size-sm);
  }

  .data-table th,
  .data-table td {
    padding: var(--space-3) var(--space-4);
    border-bottom: 1px solid var(--color-border);
    text-align: left;
  }

  .data-table th {
    font-weight: var(--font-weight-semibold);
    color: var(--color-text-secondary);
    background: var(--color-surface-alt);
    white-space: nowrap;
  }

  .data-table th.num,
  .data-table td.num {
    text-align: right;
  }

  .data-table tfoot td {
    font-weight: var(--font-weight-semibold);
    border-top: 2px solid var(--color-border);
  }

  .num {
    font-family: var(--font-mono);
    font-size: var(--font-size-xs);
  }

  .positive {
    color: var(--color-success);
  }

  .negative {
    color: var(--color-danger);
  }

  .cell-name {
    font-weight: var(--font-weight-medium);
  }

  .expand-btn {
    background: none;
    border: none;
    cursor: pointer;
    font: inherit;
    color: inherit;
    padding: 0;
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
  }

  .expand-icon {
    font-size: 10px;
    color: var(--color-text-muted);
    width: 12px;
    text-align: center;
  }

  .items-row td {
    padding: 0 !important;
    border-bottom: 1px solid var(--color-border);
  }

  .country-split {
    margin-bottom: var(--space-4);
  }

  .country-split h4 {
    margin: 0 0 var(--space-2);
    font-size: var(--font-size-sm);
  }

  .field-hint {
    color: var(--color-text-secondary);
    font-size: var(--font-size-xs);
    margin: var(--space-2) 0 0;
  }

  .items-table-wrap {
    padding: 0 var(--space-4) var(--space-4);
    background: var(--color-surface-alt);
  }

  .items-table {
    width: 100%;
    border-collapse: separate;
    border-spacing: var(--space-4) 0;
    font-size: var(--font-size-xs);
  }

  .items-table th,
  .items-table td {
    padding: var(--space-2) var(--space-3);
    border-bottom: 1px solid var(--color-border);
    text-align: left;
  }

  .items-table th {
    font-weight: var(--font-weight-semibold);
    color: var(--color-text-secondary);
    background: var(--color-surface-alt);
  }

  .items-table th.num,
  .items-table td.num {
    text-align: right;
  }

  .taxes-row td {
    padding: 0 !important;
    border-bottom: 1px solid var(--color-border);
  }

  .taxes-table {
    width: 100%;
    border-collapse: collapse;
    font-size: var(--font-size-xs);
    background: var(--color-surface);
  }

  .taxes-table th,
  .taxes-table td {
    padding: var(--space-2) var(--space-3) var(--space-2) var(--space-8);
    border-bottom: 1px solid var(--color-border);
    text-align: left;
  }

  .taxes-table th {
    font-weight: var(--font-weight-semibold);
    color: var(--color-text-secondary);
  }

  .taxes-table th.num,
  .taxes-table td.num {
    text-align: right;
  }

  .icon-btn {
    background: none;
    border: none;
    cursor: pointer;
    padding: var(--space-1);
    color: var(--color-text-secondary);
    border-radius: var(--radius-sm);
    transition: background 0.2s ease, color 0.2s ease;
  }

  .icon-btn:hover {
    background: var(--color-surface);
    color: var(--color-text-primary);
  }

  .error-card {
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    padding: var(--space-6);
    text-align: center;
  }

  .error-message {
    color: var(--color-danger);
    font-size: var(--font-size-sm);
    margin-bottom: var(--space-3);
  }

  .tax-cat-row {
    display: flex;
    justify-content: space-between;
    gap: var(--space-2);
    font-size: var(--font-size-xs);
    line-height: 1.4;
  }

  .tax-cat-label {
    color: var(--color-text-muted);
    font-size: var(--font-size-2xs);
  }
</style>
