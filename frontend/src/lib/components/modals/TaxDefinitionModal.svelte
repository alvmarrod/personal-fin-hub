<script>
  import Modal from '../Modal.svelte';
  import FormField from '../FormField.svelte';
  import TextInput from '../TextInput.svelte';
  import Button from '../Button.svelte';
  import { crud } from '../../api/analytics';
  import { t } from '$lib/i18n/index.svelte';
  import FormActions from '$lib/components/FormActions.svelte';
  import FormError from '$lib/components/FormError.svelte';
  import ModalForm from '$lib/components/ModalForm.svelte';

  let { open = false, definition = null, onclose, onsuccess } = $props();

  let submitting = $state(false);
  let error = $state('');

  let name = $state('');
  let slug = $state('');
  let slugTouched = $state(false);

  function slugify(value) {
    return value
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '_')
      .replace(/^_+|_+$/g, '');
  }

  function handleNameInput() {
    if (!slugTouched) {
      slug = slugify(name);
    }
  }

  $effect(() => {
    if (open) {
      name = definition ? definition.name : '';
      slug = definition ? definition.slug : '';
      slugTouched = Boolean(definition);
      error = '';
    }
  });

  async function handleSubmit() {
    if (!name.trim()) {
      error = t('taxDefinitions.validation.name');
      return;
    }
    const slugValue = slugify(slug);
    if (!slugValue) {
      error = t('taxDefinitions.validation.slug');
      return;
    }
    submitting = true;
    error = '';
    try {
      const payload = {
        slug: slugValue,
        name: name.trim(),
      };
      if (definition) {
        await crud.taxDefinitions.update(definition.id, payload);
      } else {
        await crud.taxDefinitions.create(payload);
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

<Modal {open} {onclose} title={definition ? t('taxDefinitions.editTitle') : t('taxDefinitions.addTitle')} size="md">
  <ModalForm>
    <FormField label={t('taxDefinitions.nameLabel')} required>
      <TextInput bind:value={name} oninput={handleNameInput} aria-label={t('taxDefinitions.nameLabel')} />
    </FormField>
    <FormField label={t('taxDefinitions.slugLabel')} required>
      <TextInput
        bind:value={slug}
        oninput={() => { slugTouched = true; }}
        aria-label={t('taxDefinitions.slugLabel')}
      />
      <p class="form-hint">{t('taxDefinitions.identityHint')}</p>
    </FormField>
    {#if error}
      <FormError message={error} />
    {/if}
    <FormActions>
      <Button variant="secondary" onclick={onclose} disabled={submitting}>{t('common.cancel')}</Button>
      <Button variant="primary" onclick={handleSubmit} disabled={submitting}>
        {submitting ? t('common.saving') : definition ? t('common.save') : t('common.create')}
      </Button>
    </FormActions>
  </ModalForm>
</Modal>

<style>
  .form-hint {
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
    margin: var(--space-1) 0 0 0;
  }
</style>
