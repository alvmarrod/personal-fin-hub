<script>
  import { t } from '$lib/i18n/index.svelte';
  import StockAnalysisDetails from '../StockAnalysisDetails.svelte';
  import Modal from '../Modal.svelte';

  let {
    open = false,
    analysis = null,
    loading = false,
    error = '',
    syncing = false,
    onclose,
    onrefresh,
  } = $props();
</script>

<Modal {open} {onclose} title={t('analysis.detail.title')} size="xl">
  {#if loading}
    <p class="state">{t('analysis.detail.loading')}</p>
  {:else if error}
    <p class="state error-text">{error}</p>
  {:else if analysis}
    <StockAnalysisDetails {analysis} {syncing} {onrefresh} />
  {/if}
</Modal>

<style>
  .state {
    margin: 0;
    font-size: var(--font-size-sm);
    color: var(--color-text-muted);
  }
  .error-text {
    color: var(--color-danger);
  }
</style>
