<script>
  import Modal from '../Modal.svelte';
  import FormField from '../FormField.svelte';
  import TextInput from '../TextInput.svelte';
  import Select from '../Select.svelte';
  import Button from '../Button.svelte';
  import { crud } from '../../api/analytics';
  import { t, locale } from '$lib/i18n/index.svelte';
  import { countryOptions } from '$lib/utils/countries.js';
  import FormActions from '$lib/components/FormActions.svelte';
  import FormError from '$lib/components/FormError.svelte';
  import ModalForm from '$lib/components/ModalForm.svelte';

  let { open = false, liability = null, prefill = null, onclose, onsuccess } = $props();

  let submitting = $state(false);
  let error = $state('');
  let definitions = $state([]);
  let liabilities = $state([]);

  let rulesetKey = $state('spain');
  let definitionId = $state('');
  let countryCode = $state('');
  let yearStart = $state('');
  let rate = $state('');

  const rulesetOptions = ['spain', 'japan', 'default', 'latest', 'none'].map((key) => ({
    value: key,
    label: t(`fiscalRules.rule.${key}`),
  }));

  let definitionOptions = $derived(
    definitions.map((d) => ({ value: String(d.id), label: d.name })),
  );
  let countryOptionsList = $derived([
    { value: '', label: t('tax.notSet') },
    ...countryOptions(locale()),
  ]);

  async function loadCatalog() {
    const [defs, liabs] = await Promise.all([
      crud.taxDefinitions.getList(),
      crud.taxLiabilities.getList(),
    ]);
    definitions = defs;
    liabilities = liabs;
  }

  $effect(() => {
    if (!open) return;
    loadCatalog().catch(() => {});
    const source = liability || prefill;
    rulesetKey = source?.ruleset_key || 'spain';
    definitionId = source?.tax_definition_id != null ? String(source.tax_definition_id) : '';
    countryCode = source?.country_code || '';
    yearStart = source?.year_start != null ? String(source.year_start) : '';
    rate = source?.rate != null ? String(source.rate) : '';
    error = '';
  });

  function existingLiability() {
    return liabilities.find(
      (l) =>
        l.ruleset_key === rulesetKey &&
        String(l.tax_definition_id) === String(parseInt(definitionId, 10)) &&
        (l.country_code || '') === (countryCode || '') &&
        (l.year_start ?? 0) === (yearStart ? parseInt(yearStart, 10) : 0),
    );
  }

  async function handleSubmit() {
    if (!definitionId) {
      error = t('taxLiabilities.validation.definition');
      return;
    }
    const parsedRate = rate.trim() === '' ? null : parseFloat(rate);
    if (parsedRate != null && (isNaN(parsedRate) || parsedRate < 0 || parsedRate > 1)) {
      error = t('taxLiabilities.validation.rateRange');
      return;
    }
    submitting = true;
    error = '';
    try {
      if (!liability && prefill) {
        const existing = existingLiability();
        if (existing) {
          onsuccess?.();
          onclose?.();
          return;
        }
      }
      const payload = {
        ruleset_key: rulesetKey,
        tax_definition_id: parseInt(definitionId, 10),
        country_code: countryCode || null,
        year_start: yearStart ? parseInt(yearStart, 10) : null,
        rate: parsedRate,
      };
      if (liability) {
        await crud.taxLiabilities.update(liability.id, payload);
      } else {
        await crud.taxLiabilities.create(payload);
      }
      onsuccess?.();
      onclose?.();
    } catch (e) {
      error = e.message || t('modals.createFailed');
    } finally {
      submitting = false;
    }
  }
</script>

<Modal
  {open}
  {onclose}
  title={liability ? t('taxLiabilities.editTitle') : t('taxLiabilities.addTitle')}
  size="md"
>
  <ModalForm>
    <div class="form-row">
      <FormField label={t('taxLiabilities.rulesetLabel')} required>
        <Select bind:value={rulesetKey} options={rulesetOptions} aria-label={t('taxLiabilities.rulesetLabel')} />
      </FormField>
      <FormField label={t('taxLiabilities.definitionLabel')} required>
        <Select
          bind:value={definitionId}
          options={definitionOptions}
          placeholder={t('taxLiabilities.definitionPlaceholder')}
          aria-label={t('taxLiabilities.definitionLabel')}
        />
      </FormField>
    </div>
    <div class="form-row">
      <FormField label={t('taxLiabilities.countryLabel')}>
        <Select
          bind:value={countryCode}
          options={countryOptionsList}
          aria-label={t('taxLiabilities.countryLabel')}
        />
      </FormField>
      <FormField label={t('taxLiabilities.yearStart')}>
        <TextInput bind:value={yearStart} type="number" min="2000" placeholder={t('taxBases.allYears')} aria-label={t('taxLiabilities.yearStart')} />
      </FormField>
    </div>
    <FormField label={t('taxLiabilities.rateLabel')}>
      <TextInput bind:value={rate} type="number" step="0.0001" min="0" max="1" placeholder="e.g. 0.002" aria-label={t('taxLiabilities.rateLabel')} />
      <p class="form-hint">{t('taxLiabilities.rateHint')}</p>
    </FormField>
    {#if error}
      <FormError message={error} />
    {/if}
    <FormActions>
      <Button variant="secondary" onclick={onclose} disabled={submitting}>{t('common.cancel')}</Button>
      <Button variant="primary" onclick={handleSubmit} disabled={submitting}>
        {submitting ? t('common.saving') : liability ? t('common.save') : t('common.create')}
      </Button>
    </FormActions>
  </ModalForm>
</Modal>

<style>
  .form-row {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: var(--space-4);
  }

  .form-hint {
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
    margin: var(--space-1) 0 0 0;
  }
</style>
