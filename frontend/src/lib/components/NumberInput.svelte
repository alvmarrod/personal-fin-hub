<script>
  import { numberFormat } from '$lib/preferences/numberFormat.svelte';
  import { normalizeNumberText } from '$lib/utils/numberInput.js';

  let { value = $bindable(''), placeholder = '', min, max, step, disabled = false, ...rest } = $props();
  let input;

  function setValue(next) {
    input.value = next;
    input.dispatchEvent(new Event('input', { bubbles: true }));
  }

  // A comma means a decimal separator in both conventions and a space means a
  // thousands separator. A native number input would drop the comma, so
  // "1234,56" would silently become 123456.
  function handleKeydown(event) {
    if (event.key !== ',' && event.key !== ' ') return;
    event.preventDefault();
    if (event.key === ',' && input.value && !input.value.endsWith('.')) setValue(`${input.value}.`);
  }

  function handlePaste(event) {
    const raw = event.clipboardData?.getData('text') ?? '';
    event.preventDefault();
    const normalized = normalizeNumberText(raw, numberFormat());
    if (normalized !== null) setValue(normalized);
  }
</script>

<input
  type="number"
  {placeholder}
  {min}
  {max}
  {step}
  {disabled}
  bind:this={input}
  bind:value
  class="number-input"
  title="Paste a value in your number format, or type it with a dot and no thousands separators."
  onkeydown={handleKeydown}
  onpaste={handlePaste}
  {...rest}
/>

<style>
  .number-input {
    width: 100%;
    padding: var(--space-2) var(--space-3);
    font-family: var(--font-mono);
    font-size: var(--font-size-sm);
    color: var(--color-text-primary);
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
    outline: none;
    transition: border-color var(--transition-fast), box-shadow var(--transition-fast);
    height: 40px;
    appearance: textfield;
    -moz-appearance: textfield;
  }

  .number-input::-webkit-outer-spin-button,
  .number-input::-webkit-inner-spin-button {
    -webkit-appearance: none;
    margin: 0;
  }

  .number-input:focus {
    border-color: var(--color-primary);
    box-shadow: 0 0 0 3px var(--color-primary-light);
  }

  .number-input:disabled {
    background: var(--color-surface-hover);
    color: var(--color-text-muted);
    cursor: not-allowed;
  }
</style>
