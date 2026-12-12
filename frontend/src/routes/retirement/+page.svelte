<script>
  import { onMount } from 'svelte';
  import { t } from '$lib/i18n/index.svelte';
  import { retirementApi } from '$lib/api/retirement.js';
  import { currencySymbol } from '$lib/preferences/currency.svelte';
  import { formatAmount, maskAmount } from '$lib/utils/format.svelte';
  import PageHeader from '$lib/components/PageHeader.svelte';
  import Button from '$lib/components/Button.svelte';
  import Card from '$lib/components/Card.svelte';
  import FormField from '$lib/components/FormField.svelte';
  import NumberInput from '$lib/components/NumberInput.svelte';
  import MetricCard from '$lib/components/MetricCard.svelte';
  import ChartCard from '$lib/components/ChartCard.svelte';
  import LineChart from '$lib/components/charts/LineChart.svelte';
  import ConfirmDeleteModal from '$lib/components/modals/ConfirmDeleteModal.svelte';
  import RetirementScenarioModal from '$lib/components/modals/RetirementScenarioModal.svelte';

  const MODES = [
    { value: 'income_from_capital', labelKey: 'retirement.mode.incomeFromCapital' },
    { value: 'capital_for_income', labelKey: 'retirement.mode.capitalForIncome' },
    { value: 'save_to_capital', labelKey: 'retirement.mode.saveToCapital' },
    { value: 'save_to_income', labelKey: 'retirement.mode.saveToIncome' },
  ];

  const WARNING_KEYS = {
    savings_already_cover_target: 'retirement.warning.savingsCoverTarget',
    contribution_exceeds_income: 'retirement.warning.contributionExceedsIncome',
  };

  let mode = $state('save_to_income');
  let currentAge = $state('');
  let retirementAge = $state('');
  let lifeExpectancy = $state('');
  let currentSavings = $state('');
  let capitalAtRetirement = $state('');
  let targetMonthlyIncome = $state('');
  let annualReturn = $state('5');

  let result = $state(null);
  let loading = $state(false);
  let error = $state('');
  let retryTick = $state(0);

  let scenarios = $state([]);
  let loadedScenario = $state(null);
  let saveOpen = $state(false);
  let saving = $state(false);
  let saveError = $state('');
  let deleteOpen = $state(false);
  let deleting = $state(null);

  let symbol = $derived(currencySymbol());

  function numberOrNull(value) {
    return value === '' || value === null || value === undefined ? null : Number(value);
  }

  function modeLabel(value) {
    const found = MODES.find((item) => item.value === value);
    return found ? t(found.labelKey) : value;
  }

  function warningText(value) {
    return t(WARNING_KEYS[value] ?? value);
  }

  let ready = $derived.by(() => {
    const age = Number(retirementAge);
    const rate = Number(annualReturn);
    if (retirementAge === '' || !Number.isFinite(age) || age < 1 || age > 120) return false;
    if (annualReturn === '' || !Number.isFinite(rate) || rate < -20 || rate > 30) return false;

    if (mode === 'income_from_capital') {
      return Number(capitalAtRetirement) > 0 && lifeExpectancy !== '' && Number(lifeExpectancy) > age;
    }
    if (mode === 'capital_for_income') {
      return Number(targetMonthlyIncome) > 0 && lifeExpectancy !== '' && Number(lifeExpectancy) > age;
    }
    if (mode === 'save_to_capital') {
      return (
        currentAge !== '' &&
        Number(currentAge) >= 0 &&
        Number(currentAge) < age &&
        Number(currentSavings || 0) >= 0 &&
        Number(capitalAtRetirement) > 0
      );
    }
    return (
      currentAge !== '' &&
      Number(currentAge) >= 0 &&
      Number(currentAge) < age &&
      lifeExpectancy !== '' &&
      Number(lifeExpectancy) > age &&
      Number(currentSavings || 0) >= 0 &&
      Number(targetMonthlyIncome) > 0
    );
  });

  let payload = $derived({
    mode,
    current_age: numberOrNull(currentAge),
    retirement_age: numberOrNull(retirementAge),
    life_expectancy: numberOrNull(lifeExpectancy),
    current_savings: currentSavings === '' ? 0 : Number(currentSavings),
    capital_at_retirement: numberOrNull(capitalAtRetirement),
    target_monthly_income: numberOrNull(targetMonthlyIncome),
    annual_return: numberOrNull(annualReturn),
  });

  let seq = 0;
  $effect(() => {
    void retryTick;
    const body = payload;
    if (!ready) {
      seq++;
      result = null;
      error = '';
      loading = false;
      return;
    }
    const current = ++seq;
    loading = true;
    const timer = setTimeout(() => {
      retirementApi
        .simulate(body)
        .then((data) => {
          if (current !== seq) return;
          result = data;
          error = '';
        })
        .catch((e) => {
          if (current !== seq) return;
          result = null;
          error = typeof e?.message === 'string' ? e.message : t('retirement.loadFailed');
        })
        .finally(() => {
          if (current === seq) loading = false;
        });
    }, 350);
    return () => clearTimeout(timer);
  });

  let headline = $derived.by(() => {
    if (!result) return null;
    if (result.mode === 'income_from_capital') {
      return { label: t('retirement.monthlyIncome'), value: result.monthly_income };
    }
    if (result.mode === 'capital_for_income') {
      return { label: t('retirement.capitalRequired'), value: result.capital_at_retirement };
    }
    return { label: t('retirement.monthlyContribution'), value: result.monthly_contribution };
  });

  let secondary = $derived.by(() => {
    if (!result) return [];
    const items = [];
    if (result.mode !== 'capital_for_income' && result.capital_at_retirement != null) {
      items.push({ label: t('retirement.capitalAtRetirement'), value: result.capital_at_retirement });
    }
    if (result.mode === 'save_to_income' && result.monthly_income != null) {
      items.push({ label: t('retirement.monthlyIncome'), value: result.monthly_income });
    }
    if (result.total_contributions > 0) {
      items.push({ label: t('retirement.totalContributed'), value: result.total_contributions });
    }
    if (result.total_withdrawals > 0) {
      items.push({ label: t('retirement.totalWithdrawn'), value: result.total_withdrawals });
    }
    items.push({ label: t('retirement.totalGrowth'), value: result.total_growth });
    return items;
  });

  let chart = $derived.by(() => {
    if (!result?.schedule?.length) return null;
    const rows = result.schedule;
    const step = rows.length > 48 ? Math.ceil(rows.length / 48) : 1;
    const sampled = [];
    for (let index = 0; index < rows.length; index += step) sampled.push(rows[index]);
    if (sampled[sampled.length - 1] !== rows[rows.length - 1]) sampled.push(rows[rows.length - 1]);

    const hasRetirement = rows.some((row) => row.phase === 'retirement');
    const labels = sampled.map((row) => String(Math.round(row.age * 10) / 10));
    const accumulation = sampled.map((row) => (row.phase === 'accumulation' ? row.balance : null));
    const retirement = sampled.map((row) =>
      row.phase === 'retirement' || (hasRetirement && row.phase === 'accumulation' && row.age >= result.retirement_age)
        ? row.balance
        : null,
    );
    const datasets = [];
    if (accumulation.some((value) => value !== null)) {
      datasets.push({ label: t('retirement.phase.accumulation'), data: accumulation, color: '#4263eb' });
    }
    if (retirement.some((value) => value !== null)) {
      datasets.push({ label: t('retirement.phase.retirement'), data: retirement, color: '#f08c00' });
    }
    return { labels, datasets };
  });

  function scenarioSummary(scenario) {
    if (scenario.mode === 'capital_for_income' || scenario.mode === 'save_to_income') {
      const amount = maskAmount(`${formatAmount(scenario.target_monthly_income)} ${symbol}`, symbol);
      return t('retirement.saved.monthly', { amount });
    }
    if (scenario.capital_at_retirement) {
      return maskAmount(`${formatAmount(scenario.capital_at_retirement)} ${symbol}`, symbol);
    }
    return '';
  }

  async function loadScenarios() {
    try {
      scenarios = (await retirementApi.scenarios()) ?? [];
    } catch {
      scenarios = [];
    }
  }

  onMount(loadScenarios);

  function reset() {
    loadedScenario = null;
    currentAge = '';
    retirementAge = '';
    lifeExpectancy = '';
    currentSavings = '';
    capitalAtRetirement = '';
    targetMonthlyIncome = '';
    annualReturn = '5';
    result = null;
    error = '';
  }

  function loadScenario(scenario) {
    loadedScenario = scenario;
    mode = scenario.mode;
    currentAge = scenario.current_age != null ? String(scenario.current_age) : '';
    retirementAge = String(scenario.retirement_age);
    lifeExpectancy = scenario.life_expectancy != null ? String(scenario.life_expectancy) : '';
    currentSavings = scenario.current_savings != null ? String(scenario.current_savings) : '';
    capitalAtRetirement = scenario.capital_at_retirement != null ? String(scenario.capital_at_retirement) : '';
    targetMonthlyIncome = scenario.target_monthly_income != null ? String(scenario.target_monthly_income) : '';
    annualReturn = String(scenario.annual_return);
  }

  function openSave() {
    saveError = '';
    saveOpen = true;
  }

  async function saveScenario(name) {
    saving = true;
    saveError = '';
    const body = { name, ...payload };
    try {
      const saved = loadedScenario
        ? await retirementApi.updateScenario(loadedScenario.id, body)
        : await retirementApi.createScenario(body);
      loadedScenario = saved;
      saveOpen = false;
      await loadScenarios();
    } catch (e) {
      saveError = typeof e?.message === 'string' ? e.message : t('retirement.saved.saveFailed');
    } finally {
      saving = false;
    }
  }

  function openDelete(scenario) {
    deleting = scenario;
    deleteOpen = true;
  }

  async function confirmDelete() {
    if (!deleting) return;
    await retirementApi.removeScenario(deleting.id);
    if (loadedScenario?.id === deleting.id) loadedScenario = null;
    deleteOpen = false;
    deleting = null;
    await loadScenarios();
  }
</script>

<PageHeader title={t('retirement.title')} subtitle={t('retirement.subtitle')}>
  {#snippet actions()}
    <span class="currency-badge">{symbol}</span>
  {/snippet}
</PageHeader>

<div class="mode-tabs">
  {#each MODES as item (item.value)}
    <button class="tab" class:active={mode === item.value} onclick={() => (mode = item.value)}>
      {t(item.labelKey)}
    </button>
  {/each}
</div>

<div class="layout">
  <Card>
    <div class="form">
      {#if mode === 'save_to_capital' || mode === 'save_to_income'}
        <FormField label={t('retirement.currentAge')} required>
          <NumberInput bind:value={currentAge} min="0" max="119" step="1" placeholder="e.g. 40" aria-label={t('retirement.currentAge')} />
        </FormField>
      {/if}
      <FormField label={t('retirement.retirementAge')} required>
        <NumberInput bind:value={retirementAge} min="1" max="120" step="1" placeholder="e.g. 65" aria-label={t('retirement.retirementAge')} />
      </FormField>
      {#if mode === 'income_from_capital' || mode === 'capital_for_income' || mode === 'save_to_income'}
        <FormField label={t('retirement.lifeExpectancy')} required>
          <NumberInput bind:value={lifeExpectancy} min="1" max="120" step="1" placeholder="e.g. 85" aria-label={t('retirement.lifeExpectancy')} />
        </FormField>
      {/if}
      {#if mode === 'save_to_capital' || mode === 'save_to_income'}
        <FormField label={t('retirement.currentSavings')}>
          <NumberInput bind:value={currentSavings} min="0" step="0.01" placeholder="e.g. 50000" aria-label={t('retirement.currentSavings')} />
        </FormField>
      {/if}
      {#if mode === 'income_from_capital' || mode === 'save_to_capital'}
        <FormField label={t('retirement.capitalAtRetirement')} required>
          <NumberInput bind:value={capitalAtRetirement} min="0" step="0.01" placeholder="e.g. 500000" aria-label={t('retirement.capitalAtRetirement')} />
        </FormField>
      {/if}
      {#if mode === 'capital_for_income' || mode === 'save_to_income'}
        <FormField label={t('retirement.monthlyIncome')} required>
          <NumberInput bind:value={targetMonthlyIncome} min="0" step="0.01" placeholder="e.g. 2500" aria-label={t('retirement.monthlyIncome')} />
        </FormField>
      {/if}
      <FormField label={t('retirement.annualReturn')} required>
        <NumberInput bind:value={annualReturn} min="-20" max="30" step="0.1" placeholder="e.g. 5" aria-label={t('retirement.annualReturn')} />
      </FormField>

      <div class="form-actions">
        <Button variant="secondary" size="sm" onclick={reset}>{t('retirement.reset')}</Button>
        <Button variant="primary" size="sm" onclick={openSave} disabled={!ready || saving}>
          {loadedScenario ? t('retirement.saved.update') : t('retirement.saveScenario')}
        </Button>
      </div>
    </div>
  </Card>

  <div class="results">
    {#if !ready}
      <Card>
        <p class="state">{t('retirement.incomplete')}</p>
      </Card>
    {:else if error}
      <Card>
        <p class="state error-text">{error}</p>
        <Button variant="secondary" size="sm" onclick={() => retryTick++}>{t('common.retry')}</Button>
      </Card>
    {:else if !result}
      <Card>
        <p class="state">{t('retirement.loading')}</p>
      </Card>
    {:else}
      <div class="metrics">
        <MetricCard label={headline.label} value={headline.value} currencySymbol={symbol} />
        {#each secondary as item (item.label)}
          <MetricCard label={item.label} value={item.value} currencySymbol={symbol} compact />
        {/each}
      </div>

      {#if chart && chart.datasets.length}
        <ChartCard title={t('retirement.chartTitle')}>
          <LineChart labels={chart.labels} datasets={chart.datasets} currencySymbol={symbol} height={280} />
        </ChartCard>
      {/if}

      {#if result.warnings?.length}
        <div class="warnings">
          {#each result.warnings as warning (warning)}
            <p class="warning">{warningText(warning)}</p>
          {/each}
        </div>
      {/if}
    {/if}
  </div>
</div>

<div class="saved-section">
  <Card>
    <h2 class="saved-title">{t('retirement.saved.title')}</h2>
    {#if scenarios.length === 0}
      <p class="state">{t('retirement.saved.empty')}</p>
    {:else}
      <div class="saved-list">
        {#each scenarios as scenario (scenario.id)}
          <div class="saved-row" class:active={loadedScenario?.id === scenario.id}>
            <div class="saved-main">
              <span class="saved-name">{scenario.name}</span>
              <span class="saved-meta">
                {modeLabel(scenario.mode)} · {t('retirement.saved.retireAt', { age: scenario.retirement_age })}
                {#if scenarioSummary(scenario)} · {scenarioSummary(scenario)}{/if}
              </span>
            </div>
            <div class="saved-actions">
              <button class="link-btn" onclick={() => loadScenario(scenario)}>{t('retirement.saved.load')}</button>
              <button class="link-btn danger" onclick={() => openDelete(scenario)}>{t('retirement.saved.delete')}</button>
            </div>
          </div>
        {/each}
      </div>
    {/if}
  </Card>
</div>

<RetirementScenarioModal
  open={saveOpen}
  initialName={loadedScenario?.name ?? ''}
  updating={loadedScenario != null}
  saving={saving}
  error={saveError}
  onclose={() => { saveOpen = false; saveError = ''; }}
  onsave={saveScenario}
/>
<ConfirmDeleteModal
  open={deleteOpen}
  title={t('retirement.saved.deleteTitle')}
  message={t('retirement.saved.deleteMessage')}
  entityName={deleting?.name ?? ''}
  onclose={() => { deleteOpen = false; deleting = null; }}
  onconfirm={confirmDelete}
/>

<style>
  .currency-badge {
    padding: var(--space-1) var(--space-3);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    background: var(--color-surface);
    font-size: var(--font-size-sm);
    color: var(--color-text-secondary);
  }
  .mode-tabs {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
    margin-bottom: var(--space-4);
  }
  .tab {
    padding: var(--space-2) var(--space-3);
    border: 1px solid var(--color-border);
    background: var(--color-surface);
    color: var(--color-text-secondary);
    border-radius: var(--radius-md);
    font-size: var(--font-size-sm);
    cursor: pointer;
  }
  .tab.active {
    border-color: var(--color-primary);
    background: var(--color-primary-bg);
    color: var(--color-primary);
  }
  .layout {
    display: grid;
    grid-template-columns: minmax(0, 340px) minmax(0, 1fr);
    gap: var(--space-5);
    align-items: start;
  }
  .form {
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
  }
  .form-actions {
    display: flex;
    justify-content: space-between;
    gap: var(--space-3);
    margin-top: var(--space-2);
  }
  .results {
    display: flex;
    flex-direction: column;
    gap: var(--space-4);
    min-width: 0;
  }
  .metrics {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: var(--space-3);
  }
  .state {
    margin: 0;
    font-size: var(--font-size-sm);
    color: var(--color-text-muted);
  }
  .error-text {
    color: var(--color-danger);
    margin-bottom: var(--space-3);
  }
  .warnings {
    display: flex;
    flex-direction: column;
    gap: var(--space-2);
  }
  .warning {
    margin: 0;
    padding: var(--space-3) var(--space-4);
    border: 1px solid var(--color-warning);
    border-radius: var(--radius-md);
    background: var(--color-warning-bg);
    font-size: var(--font-size-sm);
  }
  .saved-section {
    margin-top: var(--space-5);
  }
  .saved-title {
    margin: 0 0 var(--space-3);
    font-size: var(--font-size-lg);
  }
  .saved-list {
    display: flex;
    flex-direction: column;
  }
  .saved-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
    padding: var(--space-3) 0;
    border-bottom: 1px solid var(--color-border);
  }
  .saved-row:last-child {
    border-bottom: none;
  }
  .saved-row.active .saved-name {
    color: var(--color-primary);
  }
  .saved-main {
    min-width: 0;
  }
  .saved-name {
    display: block;
    font-weight: var(--font-weight-medium);
  }
  .saved-meta {
    display: block;
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .saved-actions {
    display: flex;
    gap: var(--space-2);
    flex-shrink: 0;
  }
  .link-btn {
    background: none;
    border: none;
    color: var(--color-primary);
    font-size: var(--font-size-xs);
    cursor: pointer;
    padding: var(--space-1);
  }
  .link-btn:hover {
    text-decoration: underline;
  }
  .link-btn.danger {
    color: var(--color-danger);
  }
  @media (max-width: 900px) {
    .layout {
      grid-template-columns: 1fr;
    }
  }
</style>
