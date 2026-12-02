<script>
  import { t } from '$lib/i18n/index.svelte';
  import Modal from '../Modal.svelte';
  import Button from '../Button.svelte';
  import FormField from '../FormField.svelte';
  import TextInput from '../TextInput.svelte';
  import FormActions from '$lib/components/FormActions.svelte';
  import FormError from '$lib/components/FormError.svelte';
  import ModalForm from '$lib/components/ModalForm.svelte';

  let { open = false, onclose, onsave, initialName = '', updating = false, saving = false, error = '' } = $props();

  let name = $state('');

  $effect(() => {
    if (open) name = initialName;
  });

  function submit() {
    const value = name.trim();
    if (!value) return;
    onsave?.(value);
  }
</script>

<Modal {open} {onclose} title={updating ? t('retirement.saved.updateTitle') : t('retirement.saved.saveTitle')} size="sm">
  <ModalForm>
    <FormField label={t('retirement.saved.nameLabel')} required>
      <TextInput bind:value={name} maxlength="80" aria-label={t('retirement.saved.nameLabel')} />
    </FormField>
    <FormError message={error} />
    <FormActions>
      <Button variant="secondary" onclick={onclose} disabled={saving}>{t('common.cancel')}</Button>
      <Button variant="primary" onclick={submit} disabled={saving || !name.trim()}>
        {saving ? t('common.saving') : t('common.save')}
      </Button>
    </FormActions>
  </ModalForm>
</Modal>
