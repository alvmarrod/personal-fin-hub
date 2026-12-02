<script>
  import { t } from '$lib/i18n/index.svelte';
  import { debtApi } from '$lib/api/debt.js';
  import { formatAmount, formatDate, formatMonthYear, maskAmount } from '$lib/utils/format.svelte';
  import ChartCard from '$lib/components/ChartCard.svelte';
  import StackedBarChart from '$lib/components/charts/StackedBarChart.svelte';

  let {
    principal = '',
    annualRate = '',
    startDate = '',
    termMonths = '',
    maturityDate = '',
    installmentMode = 'manual',
    installmentAmount = '',
    principalPerInstallment = '',
    dayCount = 'monthly',
    rateResetMode = 'recalculate_installment',
    currency = 'EUR',
  } = $props();

  let rows = $state([]);
  let loading = $state(false);
  let error = $state('');

  function numberOrNull(value) {
    return value === '' || value === null || value === undefined ? null : Number(value);
  }

  let ready = $derived(
    Number(principal) > 0 &&
      startDate &&
      !(installmentMode === 'manual' && !Number(installmentAmount)) &&
      !(installmentMode === 'equal_principal' && !Number(principalPerInstallment)),
  );

  let payload = $derived({
    principal: Number(principal),
    start_date: startDate,
    annual_rate: Number(annualRate || 0),
    term_months: numberOrNull(termMonths),
    maturity_date: maturityDate || null,
    installment_mode: installmentMode,
    installment_amount: numberOrNull(installmentAmount),
    principal_per_installment: numberOrNull(principalPerInstallment),
    day_count: dayCount,
    rate_reset_mode: rateResetMode,
  });

  let seq = 0;
  $effect(() => {
    const body = payload;
    if (!ready) {
      seq++;
      rows = [];
      error = '';
      loading = false;
      return;
    }
    const current = ++seq;
    loading = true;
    const timer = setTimeout(() => {
      debtApi
        .simulate(body)
        .then((data) => {
          if (current !== seq) return;
          rows = data ?? [];
          error = '';
        })
        .catch((e) => {
          if (current !== seq) return;
          rows = [];
          error = e?.message || t('debt.sim.loadFailed');
        })
        .finally(() => {
          if (current === seq) loading = false;
        });
    }, 350);
    return () => clearTimeout(timer);
  });

  function groupRows() {
    const monthly = rows.length <= 24;
    const buckets = new Map();
    for (const row of rows) {
      const key = monthly ? row.due_date.slice(0, 7) : row.due_date.slice(0, 4);
      let bucket = buckets.get(key);
      if (!bucket) {
        bucket = { principal: 0, interest: 0 };
        buckets.set(key, bucket);
      }
      bucket.principal += Number(row.principal_amount);
      bucket.interest += Number(row.interest_amount);
    }
    const entries = [...buckets.entries()];
    return {
      labels: entries.map(([key]) => (monthly ? formatMonthYear(`${key}-01`) : key)),
      principal: entries.map(([, bucket]) => bucket.principal),
      interest: entries.map(([, bucket]) => bucket.interest),
    };
  }

  function oneYearAfter(value) {
    if (!value) return '';
    const [year, month, day] = value.split('-').map(Number);
    return `${year + 1}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
  }

  function summarize() {
    if (rows.length === 0) return null;
    const target = Number(principal);
    const cutoff = oneYearAfter(startDate);
    let interest1y = 0;
    let principal1y = 0;
    let paidPrincipal = 0;
    let paidInterest = 0;
    let half = null;
    let full = null;
    for (const row of rows) {
      const principalPart = Number(row.principal_amount);
      const interestPart = Number(row.interest_amount);
      if (row.due_date <= cutoff) {
        principal1y += principalPart;
        interest1y += interestPart;
      }
      paidPrincipal += principalPart;
      paidInterest += interestPart;
      if (!half && paidPrincipal >= target / 2 - 0.005) half = { date: row.due_date, interest: paidInterest };
      if (!full && paidPrincipal >= target - 0.005) full = { date: row.due_date, interest: paidInterest };
    }
    return { interest1y, principal1y, half, full };
  }

  let chart = $derived(groupRows());
  let summary = $derived(summarize());

  function money(value) {
    return maskAmount(`${formatAmount(value)} ${currency}`, currency);
  }
</script>

<ChartCard title={t('debt.sim.title')}>
  {#if !ready}
    <p class="state">{t('debt.sim.incomplete')}</p>
  {:else if loading && rows.length === 0}
    <p class="state">{t('common.loading')}</p>
  {:else if error}
    <p class="state sim-error">{error}</p>
  {:else if rows.length === 0}
    <p class="state">{t('debt.sim.incomplete')}</p>
  {:else}
    <StackedBarChart
      labels={chart.labels}
      height={220}
      currencySymbol={`${currency} `}
      datasets={[
        { label: t('debt.sim.principal'), data: chart.principal, color: '#4263eb' },
        { label: t('debt.sim.interest'), data: chart.interest, color: '#f08c00' },
      ]}
    />
    {#if summary}
      <div class="predictions">
        <div class="prediction">
          <span class="pred-label">{t('debt.sim.afterOneYear')}</span>
          <span class="pred-main">
            {t('debt.sim.paidInterest')}: {money(summary.interest1y)}
          </span>
          <span class="pred-note">
            {t('debt.sim.paidPrincipal')}: {money(summary.principal1y)}
          </span>
        </div>
        <div class="prediction">
          <span class="pred-label">{t('debt.sim.halfPrincipal')}</span>
          {#if summary.half}
            <span class="pred-main">
              {t('debt.sim.eta')}: {formatDate(summary.half.date)}
            </span>
            <span class="pred-note">
              {t('debt.sim.paidInterest')}: {money(summary.half.interest)}
            </span>
          {:else}
            <span class="pred-main muted">{t('debt.sim.unreachable')}</span>
          {/if}
        </div>
        <div class="prediction">
          <span class="pred-label">{t('debt.sim.fullPrincipal')}</span>
          {#if summary.full}
            <span class="pred-main">
              {t('debt.sim.eta')}: {formatDate(summary.full.date)}
            </span>
            <span class="pred-note">
              {t('debt.sim.paidInterest')}: {money(summary.full.interest)}
            </span>
          {:else}
            <span class="pred-main muted">{t('debt.sim.unreachable')}</span>
          {/if}
        </div>
      </div>
    {/if}
  {/if}
</ChartCard>

<style>
  .state {
    margin: 0;
    font-size: var(--font-size-sm);
    color: var(--color-text-muted);
  }
  .sim-error {
    color: var(--color-danger);
  }
  .predictions {
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    margin-top: var(--space-4);
  }
  .prediction {
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding-top: var(--space-3);
    border-top: 1px solid var(--color-border);
  }
  .pred-label {
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .pred-main {
    font-size: var(--font-size-sm);
    font-weight: var(--font-weight-medium);
  }
  .pred-note {
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .muted {
    color: var(--color-text-muted);
    font-weight: normal;
  }
</style>
