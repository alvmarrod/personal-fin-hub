<script>
  import { t } from '$lib/i18n/index.svelte';
  import { formatAmount, formatDate, formatPercent, maskAmount } from '$lib/utils/format.svelte';
  import Modal from '../Modal.svelte';
  import Button from '../Button.svelte';
  import Sparkline from '../Sparkline.svelte';

  let {
    open = false,
    analysis = null,
    loading = false,
    error = '',
    syncing = false,
    onclose,
    onrefresh,
  } = $props();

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

  const CRITERION_KEYS = {
    roe: 'analysis.criterion.roe',
    roic: 'analysis.criterion.roic',
    debt_to_equity: 'analysis.criterion.debtToEquity',
    profit_margin: 'analysis.criterion.profitMargin',
    free_cashflow: 'analysis.criterion.fcf',
    growth: 'analysis.criterion.growth',
    margin_of_safety: 'analysis.criterion.marginOfSafety',
    forward_pe: 'analysis.criterion.forwardPe',
  };

  const TREND_ROWS = [
    { key: 'revenue', labelKey: 'analysis.trend.revenue', unit: 'amount' },
    { key: 'net_income', labelKey: 'analysis.trend.netIncome', unit: 'amount' },
    { key: 'free_cashflow', labelKey: 'analysis.trend.fcf', unit: 'amount' },
    { key: 'net_margin', labelKey: 'analysis.trend.netMargin', unit: 'pct' },
    { key: 'roe', labelKey: 'analysis.trend.roe', unit: 'pct' },
  ];

  const SOURCE_KEYS = {
    trailing_eps: 'analysis.source.trailingEps',
    pe_implied: 'analysis.source.peImplied',
    '5y_net_income_cagr': 'analysis.source.netIncomeCagr',
    '5y_eps_cagr': 'analysis.source.epsCagr',
    earnings_growth: 'analysis.source.earningsGrowth',
  };

  const WARNING_KEYS = {
    eps_pe_mismatch: 'analysis.warning.epsPeMismatch',
    growth_normalized: 'analysis.warning.growthNormalized',
    growth_unavailable: 'analysis.warning.growthUnavailable',
    growth_non_positive: 'analysis.warning.growthNonPositive',
    eps_unavailable: 'analysis.warning.epsUnavailable',
    fair_value_outlier: 'analysis.warning.fairValueOutlier',
  };

  let currency = $derived(analysis?.currency ?? '');

  function typeLabel(value) {
    return value ? t(TYPE_KEYS[value] ?? value) : '—';
  }

  function compact(value) {
    if (value == null) return '—';
    const abs = Math.abs(value);
    if (abs >= 1_000_000_000) return `${(value / 1_000_000_000).toFixed(2)}B`;
    if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
    if (abs >= 1_000) return `${(value / 1_000).toFixed(2)}K`;
    return formatAmount(value);
  }

  function money(value) {
    return maskAmount(`${compact(value)} ${currency}`.trim(), currency);
  }

  function price(value) {
    return maskAmount(`${formatAmount(value)} ${currency}`.trim(), currency);
  }

  function pct(value, sign = false) {
    return value == null ? '—' : formatPercent(value, { sign });
  }

  function ratio(value) {
    return value == null ? '—' : formatAmount(value);
  }

  function criterionLabel(key) {
    return t(CRITERION_KEYS[key] ?? key);
  }

  function criterionValue(criterion) {
    if (criterion.unit === 'pct') {
      if (criterion.key === 'growth') {
        return `${pct(criterion.value)} / ${pct(criterion.secondary)}`;
      }
      return pct(criterion.value);
    }
    if (criterion.unit === 'amount') return money(criterion.value);
    return ratio(criterion.value);
  }

  function criterionState(criterion) {
    if (criterion.passed == null) return t('analysis.criterion.unknown');
    return criterion.passed ? t('analysis.criterion.pass') : t('analysis.criterion.fail');
  }

  function sourceLabel(value) {
    return value ? t(SOURCE_KEYS[value] ?? value) : '—';
  }

  function warningLabel(value) {
    return t(WARNING_KEYS[value] ?? value);
  }

  function changeText(metric) {
    if (metric.unit === 'pct') {
      if (metric.change_pp == null) return '—';
      const sign = metric.change_pp > 0 ? '+' : '';
      return `${sign}${formatAmount(metric.change_pp)} pp`;
    }
    if (metric.change_pct == null) return '—';
    return formatPercent(metric.change_pct, { sign: true });
  }

  function fy(year) {
    return `FY${String(year).slice(0, 4)}`;
  }

  function trendLabel(value) {
    return t(`analysis.trend.${value ?? 'insufficient'}`);
  }

  function trendClass(value) {
    if (value === 'growing' || value === 'improving') return 'trend-good';
    if (value === 'declining' || value === 'deteriorating') return 'trend-bad';
    if (value === 'volatile' || value === 'mixed') return 'trend-warn';
    if (value === 'stable') return 'trend-neutral';
    return 'trend-muted';
  }

  function trendColor(value) {
    if (value === 'growing' || value === 'improving') return '#2f9e44';
    if (value === 'declining' || value === 'deteriorating') return '#e03131';
    if (value === 'volatile' || value === 'mixed') return '#f08c00';
    if (value === 'stable') return '#4263eb';
    return '#adb5bd';
  }

  function verdictClass(value) {
    if (value === 'strong') return 'verdict-strong';
    if (value === 'good') return 'verdict-good';
    if (value === 'fair') return 'verdict-fair';
    if (value === 'weak') return 'verdict-weak';
    return 'verdict-muted';
  }
</script>

<Modal {open} {onclose} title={t('analysis.detail.title')} size="xl">
  {#if loading}
    <p class="state">{t('analysis.detail.loading')}</p>
  {:else if error}
    <p class="state error-text">{error}</p>
  {:else if analysis}
    <div class="detail">
      <div class="detail-head">
        <div class="identity">
          <h3>{analysis.long_name || analysis.name || analysis.market_code}</h3>
          <p class="meta">
            {analysis.ticker || analysis.market_code} · {typeLabel(analysis.asset_type)} · {analysis.currency} ·
            {analysis.held ? t('analysis.held') : t('analysis.watched')}
          </p>
          {#if analysis.sector || analysis.industry}
            <p class="meta">{[analysis.sector, analysis.industry].filter(Boolean).join(' · ')}</p>
          {/if}
        </div>
        <div class="headline">
          <div>
            <span class="label">{t('analysis.detail.price')}</span>
            <strong>{price(analysis.price)}</strong>
          </div>
          <div>
            <span class="label">{t('analysis.detail.fairValue')}</span>
            <strong>{price(analysis.fair_value)}</strong>
          </div>
          <div>
            <span class="label">{t('analysis.detail.margin')}</span>
            <strong class:positive={analysis.margin_of_safety_pct != null && analysis.margin_of_safety_pct > 0}>
              {pct(analysis.margin_of_safety_pct, true)}
            </strong>
          </div>
        </div>
      </div>

      {#if !analysis.has_fundamentals}
        <p class="state">{t('analysis.detail.noFundamentals')}</p>
      {:else}
        {#if analysis.fundamentals}
          <section>
            <h4>{t('analysis.detail.fundamentals')}</h4>
            <div class="fundamentals">
              <div><span class="label">{t('analysis.field.marketCap')}</span><span class="value">{money(analysis.fundamentals.market_cap)}</span></div>
              <div><span class="label">{t('analysis.field.pe')}</span><span class="value">{ratio(analysis.fundamentals.pe)}</span></div>
              <div><span class="label">{t('analysis.field.forwardPe')}</span><span class="value">{ratio(analysis.fundamentals.forward_pe)}</span></div>
              <div><span class="label">{t('analysis.field.pb')}</span><span class="value">{ratio(analysis.fundamentals.pb)}</span></div>
              <div><span class="label">{t('analysis.field.peg')}</span><span class="value">{ratio(analysis.fundamentals.peg)}</span></div>
              <div><span class="label">{t('analysis.field.operatingMargin')}</span><span class="value">{pct(analysis.fundamentals.operating_margin_pct)}</span></div>
              <div><span class="label">{t('analysis.field.risk')}</span><span class="value">{ratio(analysis.fundamentals.overall_risk)}</span></div>
              <div><span class="label">{t('analysis.field.priceGrowth1y')}</span><span class="value">{pct(analysis.price_growth_1y_pct, true)}</span></div>
              <div><span class="label">{t('analysis.field.roe')}</span><span class="value">{pct(analysis.fundamentals.roe_pct)}</span></div>
              <div><span class="label">{t('analysis.field.roic')}</span><span class="value">{pct(analysis.fundamentals.roic_pct)}</span></div>
              <div><span class="label">{t('analysis.field.debtToEquity')}</span><span class="value">{pct(analysis.fundamentals.debt_to_equity_pct)}</span></div>
              <div><span class="label">{t('analysis.field.netMargin')}</span><span class="value">{pct(analysis.fundamentals.profit_margin_pct)}</span></div>
              <div><span class="label">{t('analysis.field.revenueGrowth')}</span><span class="value">{pct(analysis.fundamentals.revenue_growth_pct)}</span></div>
              <div><span class="label">{t('analysis.field.earningsGrowth')}</span><span class="value">{pct(analysis.fundamentals.earnings_growth_pct)}</span></div>
              <div><span class="label">{t('analysis.field.fcf')}</span><span class="value">{money(analysis.fundamentals.free_cashflow)}</span></div>
              <div><span class="label">{t('analysis.field.dividendYield')}</span><span class="value">{pct(analysis.fundamentals.dividend_yield_pct)}</span></div>
              <div><span class="label">{t('analysis.field.payout')}</span><span class="value">{pct(analysis.fundamentals.payout_ratio_pct)}</span></div>
              <div><span class="label">{t('analysis.field.beta')}</span><span class="value">{ratio(analysis.fundamentals.beta)}</span></div>
              <div>
                <span class="label">{t('analysis.field.week52')}</span>
                <span class="value">{price(analysis.fundamentals.week52_low)} – {price(analysis.fundamentals.week52_high)}</span>
              </div>
              <div><span class="label">{t('analysis.field.analystTarget')}</span><span class="value">{price(analysis.fundamentals.analyst_target)}</span></div>
              <div><span class="label">{t('analysis.field.targetUpside')}</span><span class="value">{pct(analysis.fundamentals.target_upside_pct, true)}</span></div>
              <div><span class="label">{t('analysis.field.recommendation')}</span><span class="value">{analysis.fundamentals.recommendation || '—'}</span></div>
            </div>
          </section>
        {/if}

        <section>
          <h4>{t('analysis.detail.fairValueTitle')}</h4>
          <p class="formula">{t('analysis.detail.fairValueFormula')}</p>
          <p class="formula-note">{t('analysis.detail.fairValueHeuristic')}</p>
          <div class="fundamentals">
            <div>
              <span class="label">{t('analysis.detail.fairValueEps')}</span>
              <span class="value">{ratio(analysis.fair_value_eps)}</span>
              <span class="source">{sourceLabel(analysis.fair_value_eps_source)}</span>
            </div>
            <div>
              <span class="label">{t('analysis.detail.fairValueGrowth')}</span>
              <span class="value">{pct(analysis.fair_value_growth_pct)}</span>
              <span class="source">{sourceLabel(analysis.fair_value_growth_source)}</span>
            </div>
            {#if analysis.fair_value_growth_raw_pct != null && analysis.fair_value_growth_raw_pct !== analysis.fair_value_growth_pct}
              <div>
                <span class="label">{t('analysis.detail.growthRaw')}</span>
                <span class="value">{pct(analysis.fair_value_growth_raw_pct)}</span>
              </div>
            {/if}
          </div>
          {#if analysis.fair_value_warnings?.length}
            <div class="fair-warnings">
              {#each analysis.fair_value_warnings as warning (warning)}
                <p class="fair-warning">{warningLabel(warning)}</p>
              {/each}
            </div>
          {/if}
        </section>

        <section>
          <h4>{t('analysis.detail.checklist')}</h4>
          <div class="checklist">
            {#each analysis.criteria as criterion (criterion.key)}
              <div class="criterion" class:pass={criterion.passed === true} class:fail={criterion.passed === false}>
                <span class="criterion-label">{criterionLabel(criterion.key)}</span>
                <span class="criterion-value">{criterionValue(criterion)}</span>
                <span class="criterion-state">{criterionState(criterion)}</span>
              </div>
            {/each}
          </div>
          {#if analysis.checklist_score != null && analysis.checklist_max}
            <p class="score">
              {t('analysis.detail.score', { score: analysis.checklist_score, max: analysis.checklist_max })}
              {#if analysis.checklist_verdict} · {t(`analysis.verdict.${analysis.checklist_verdict}`)}{/if}
            </p>
          {/if}
        </section>

        {#if analysis.trends}
          <section>
            <h4>{t('analysis.detail.trends')}</h4>
            <div class="table-wrap">
              <table class="trend-table">
                <thead>
                  <tr>
                    <th>{t('analysis.trend.metric')}</th>
                    {#each analysis.trends.years as year (year)}
                      <th class="num">{fy(year)}</th>
                    {/each}
                    <th class="num">{t('analysis.trend.change')}</th>
                    <th>{t('analysis.table.trend')}</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {#each TREND_ROWS as row (row.key)}
                    {@const metric = analysis.trends.metrics[row.key]}
                    {#if metric}
                      <tr>
                        <td>{t(row.labelKey)}</td>
                        {#each metric.values as value, index (index)}
                          <td class="num">{row.unit === 'pct' ? pct(value) : money(value)}</td>
                        {/each}
                        <td class="num">{changeText(metric)}</td>
                        <td><span class="badge {trendClass(metric.verdict)}">{trendLabel(metric.verdict)}</span></td>
                        <td><Sparkline values={metric.values} color={trendColor(metric.verdict)} /></td>
                      </tr>
                    {/if}
                  {/each}
                </tbody>
              </table>
            </div>
            <p class="overall">
              {t('analysis.detail.overallTrend', { trend: trendLabel(analysis.trends.overall) })}
            </p>
          </section>
        {/if}
      {/if}

      <div class="detail-footer">
        <span class="meta">{t('analysis.fetchedAt', { date: formatDate(analysis.fetched_at) })}</span>
        {#if analysis.price_as_of}
          <span class="meta">{t('analysis.priceAsOf', { date: formatDate(analysis.price_as_of) })}</span>
        {/if}
        <Button variant="secondary" size="sm" onclick={onrefresh} disabled={syncing}>
          {syncing ? t('analysis.refreshing') : t('analysis.detail.refresh')}
        </Button>
      </div>
      <p class="disclaimer">{t('analysis.detail.disclaimer')}</p>
    </div>
  {/if}
</Modal>

<style>
  .detail {
    display: flex;
    flex-direction: column;
    gap: var(--space-4);
  }
  .detail-head {
    display: flex;
    justify-content: space-between;
    gap: var(--space-4);
    flex-wrap: wrap;
  }
  .identity h3 {
    margin: 0 0 var(--space-1);
    font-size: var(--font-size-lg);
  }
  .meta {
    margin: 0;
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .headline {
    display: flex;
    gap: var(--space-4);
    flex-wrap: wrap;
  }
  .headline > div {
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .label {
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .value {
    font-size: var(--font-size-sm);
  }
  .positive {
    color: var(--color-success);
  }
  section h4 {
    margin: 0 0 var(--space-2);
    font-size: var(--font-size-sm);
    font-weight: var(--font-weight-semibold);
  }
  .fundamentals {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    gap: var(--space-2) var(--space-4);
  }
  .fundamentals > div {
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: var(--space-2);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
  }
  .formula {
    margin: 0 0 var(--space-2);
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
    font-family: var(--font-mono);
  }
  .formula-note {
    margin: 0 0 var(--space-2);
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .source {
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .fair-warnings {
    display: flex;
    flex-direction: column;
    gap: var(--space-1);
    margin-top: var(--space-2);
  }
  .fair-warning {
    margin: 0;
    padding: var(--space-2) var(--space-3);
    border: 1px solid var(--color-warning);
    border-radius: var(--radius-md);
    background: var(--color-warning-bg);
    font-size: var(--font-size-xs);
  }
  .checklist {
    display: flex;
    flex-direction: column;
  }
  .criterion {
    display: grid;
    grid-template-columns: 1fr auto auto;
    gap: var(--space-3);
    align-items: center;
    padding: var(--space-2) var(--space-3);
    border-bottom: 1px solid var(--color-border);
    font-size: var(--font-size-sm);
  }
  .criterion:last-child {
    border-bottom: none;
  }
  .criterion.pass {
    background: var(--color-success-bg);
  }
  .criterion.fail {
    background: var(--color-danger-bg);
  }
  .criterion-label {
    color: var(--color-text-primary);
  }
  .criterion-value {
    font-variant-numeric: tabular-nums;
  }
  .criterion-state {
    font-size: var(--font-size-xs);
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }
  .score {
    margin: var(--space-2) 0 0;
    font-weight: var(--font-weight-semibold);
  }
  .table-wrap {
    overflow-x: auto;
  }
  .trend-table {
    width: 100%;
    border-collapse: collapse;
    font-size: var(--font-size-xs);
  }
  .trend-table th,
  .trend-table td {
    padding: var(--space-1) var(--space-2);
    border-bottom: 1px solid var(--color-border);
    text-align: left;
    white-space: nowrap;
  }
  .trend-table th {
    color: var(--color-text-muted);
    font-weight: var(--font-weight-medium);
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .overall {
    margin: var(--space-2) 0 0;
    font-size: var(--font-size-sm);
  }
  .badge {
    padding: 1px var(--space-2);
    border-radius: var(--radius-sm);
    font-size: var(--font-size-xs);
  }
  .trend-good,
  .verdict-strong,
  .verdict-good {
    background: var(--color-success-bg);
    color: var(--color-success);
  }
  .trend-bad,
  .verdict-weak {
    background: var(--color-danger-bg);
    color: var(--color-danger);
  }
  .trend-warn,
  .verdict-fair {
    background: var(--color-warning-bg);
    color: var(--color-warning);
  }
  .trend-neutral,
  .verdict-muted {
    background: var(--color-surface-alt);
    color: var(--color-text-muted);
  }
  .detail-footer {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    flex-wrap: wrap;
    padding-top: var(--space-3);
    border-top: 1px solid var(--color-border);
  }
  .detail-footer .meta {
    margin-right: auto;
  }
  .disclaimer {
    margin: 0;
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .state {
    margin: 0;
    font-size: var(--font-size-sm);
    color: var(--color-text-muted);
  }
  .error-text {
    color: var(--color-danger);
  }
</style>
