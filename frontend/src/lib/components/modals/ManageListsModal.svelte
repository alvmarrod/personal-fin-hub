<script>
  import { t } from '$lib/i18n/index.svelte';
  import { screenerApi } from '$lib/api/screener.js';
  import Modal from '../Modal.svelte';
  import Button from '../Button.svelte';
  import LoadingSpinner from '../LoadingSpinner.svelte';

  let { open = false, selectedListId = null, onclose, onchanged } = $props();

  let lists = $state([]);
  let activeId = $state(null);
  let symbols = $state([]);
  let loading = $state(false);
  let symbolsLoading = $state(false);
  let error = $state('');
  let actionError = $state('');
  let busy = $state(false);
  let newName = $state('');
  let renameName = $state('');
  let search = $state('');
  let selected = $state({});
  let bulkText = $state('');

  let activeList = $derived(lists.find((list) => list.id === activeId) ?? null);
  let filtered = $derived(
    symbols.filter((symbol) => {
      const query = search.trim().toLowerCase();
      if (!query) return true;
      return (
        symbol.symbol.toLowerCase().includes(query) ||
        (symbol.name ?? '').toLowerCase().includes(query) ||
        (symbol.sector ?? '').toLowerCase().includes(query)
      );
    }),
  );
  let selectedCount = $derived(Object.values(selected).filter(Boolean).length);

  $effect(() => {
    if (open) loadLists();
  });

  function message(e) {
    return typeof e?.message === 'string' ? e.message : t('screener.loadFailed');
  }

  async function loadLists() {
    loading = true;
    error = '';
    try {
      lists = await screenerApi.lists();
      if (activeId == null || !lists.some((list) => list.id === activeId)) {
        activeId =
          lists.find((list) => list.id === selectedListId)?.id ?? lists[0]?.id ?? null;
      }
      if (activeId != null) await loadSymbols(activeId);
      else symbols = [];
    } catch (e) {
      error = message(e);
    } finally {
      loading = false;
    }
  }

  async function loadSymbols(id) {
    symbolsLoading = true;
    actionError = '';
    selected = {};
    try {
      const response = await screenerApi.symbols(id);
      symbols = response.symbols;
      renameName = lists.find((list) => list.id === id)?.name ?? '';
    } catch (e) {
      actionError = message(e);
    } finally {
      symbolsLoading = false;
    }
  }

  async function selectList(id) {
    activeId = id;
    search = '';
    await loadSymbols(id);
  }

  async function createList() {
    const name = newName.trim();
    if (!name) return;
    busy = true;
    actionError = '';
    try {
      const list = await screenerApi.createList(name);
      newName = '';
      await loadLists();
      activeId = list.id;
      await loadSymbols(list.id);
      await onchanged?.();
    } catch (e) {
      actionError = message(e);
    } finally {
      busy = false;
    }
  }

  async function renameList() {
    if (activeId == null) return;
    const name = renameName.trim();
    if (!name) return;
    busy = true;
    actionError = '';
    try {
      await screenerApi.renameList(activeId, name);
      await loadLists();
      await onchanged?.();
    } catch (e) {
      actionError = message(e);
    } finally {
      busy = false;
    }
  }

  async function deleteList() {
    if (activeId == null || !window.confirm(t('screener.deleteListConfirm'))) return;
    busy = true;
    actionError = '';
    try {
      await screenerApi.deleteList(activeId);
      activeId = null;
      await loadLists();
      await onchanged?.();
    } catch (e) {
      actionError = message(e);
    } finally {
      busy = false;
    }
  }

  async function addTickers() {
    if (activeId == null || !bulkText.trim()) return;
    busy = true;
    actionError = '';
    try {
      await screenerApi.addSymbols(activeId, bulkText);
      bulkText = '';
      await loadSymbols(activeId);
      await loadLists();
      await onchanged?.();
    } catch (e) {
      actionError = message(e);
    } finally {
      busy = false;
    }
  }

  async function removeSelected() {
    if (activeId == null) return;
    const toRemove = Object.keys(selected).filter((symbol) => selected[symbol]);
    if (!toRemove.length) return;
    busy = true;
    actionError = '';
    try {
      await screenerApi.removeSymbols(activeId, toRemove);
      await loadSymbols(activeId);
      await loadLists();
      await onchanged?.();
    } catch (e) {
      actionError = message(e);
    } finally {
      busy = false;
    }
  }

  async function removeOne(symbol) {
    if (activeId == null) return;
    busy = true;
    actionError = '';
    try {
      await screenerApi.removeSymbol(activeId, symbol);
      await loadSymbols(activeId);
      await loadLists();
      await onchanged?.();
    } catch (e) {
      actionError = message(e);
    } finally {
      busy = false;
    }
  }

  function toggle(symbol) {
    selected = { ...selected, [symbol]: !selected[symbol] };
  }

  function selectAll() {
    selected = Object.fromEntries(filtered.map((symbol) => [symbol.symbol, true]));
  }

  function clearSelection() {
    selected = {};
  }
</script>

<Modal {open} {onclose} title={t('screener.manageLists')} size="xl">
  {#if loading}
    <LoadingSpinner message={t('screener.loading')} />
  {:else if error}
    <p class="state error-text">{error}</p>
  {:else}
    <div class="manager">
      <aside class="lists-pane">
        <h3>{t('screener.lists')}</h3>
        <div class="list-items">
          {#each lists as list (list.id)}
            <button
              type="button"
              class="list-btn"
              class:active={list.id === activeId}
              onclick={() => selectList(list.id)}
            >
              <span>{list.name}</span>
              <span>{list.total}</span>
            </button>
          {/each}
        </div>
        <div class="new-list">
          <input
            placeholder={t('screener.newListPlaceholder')}
            value={newName}
            oninput={(event) => (newName = event.target.value)}
            onkeydown={(event) => {
              if (event.key === 'Enter') createList();
            }}
          />
          <Button size="sm" onclick={createList} disabled={busy || !newName.trim()}>
            {t('screener.newList')}
          </Button>
        </div>
      </aside>

      <section class="tickers-pane">
        {#if !activeList}
          <p class="state">{t('screener.noListsMsg')}</p>
        {:else}
          <header class="pane-header">
            <h3>{activeList.name}</h3>
            <div class="rename">
              <input
                value={renameName}
                oninput={(event) => (renameName = event.target.value)}
                onkeydown={(event) => {
                  if (event.key === 'Enter') renameList();
                }}
              />
              <Button
                size="sm"
                onclick={renameList}
                disabled={busy || !renameName.trim() || renameName.trim() === activeList.name}
              >
                {t('screener.renameList')}
              </Button>
            </div>
            <Button variant="danger" size="sm" onclick={deleteList} disabled={busy}>
              {t('screener.deleteList')}
            </Button>
          </header>

          <div class="ticker-toolbar">
            <input
              type="search"
              placeholder={t('screener.searchTickers')}
              value={search}
              oninput={(event) => (search = event.target.value)}
            />
            <Button size="sm" variant="secondary" onclick={selectAll}>
              {t('screener.selectAll')}
            </Button>
            <Button size="sm" variant="secondary" onclick={clearSelection} disabled={!selectedCount}>
              {t('screener.clearSelection')}
            </Button>
            <Button size="sm" variant="danger" onclick={removeSelected} disabled={busy || !selectedCount}>
              {t('screener.removeSelected')} ({selectedCount})
            </Button>
          </div>

          {#if symbolsLoading}
            <LoadingSpinner message={t('screener.loading')} />
          {:else if !symbols.length}
            <p class="state">{t('screener.listEmpty')}</p>
          {:else}
            <ul class="ticker-list">
              {#each filtered as symbol (symbol.symbol)}
                <li class="ticker-row">
                  <label>
                    <input
                      type="checkbox"
                      checked={selected[symbol.symbol] ?? false}
                      onchange={() => toggle(symbol.symbol)}
                    />
                    <span class="symbol">{symbol.symbol}</span>
                    <span class="name">{symbol.name ?? ''}</span>
                    <span class="meta">
                      {symbol.sector ?? ''}
                      {#if !symbol.has_analysis} · {t('screener.notSynced')}{/if}
                      {#if symbol.stale} · {t('analysis.stale')}{/if}
                    </span>
                  </label>
                  <button
                    type="button"
                    class="remove-btn"
                    aria-label={t('screener.removeTicker')}
                    onclick={() => removeOne(symbol.symbol)}
                    disabled={busy}
                  >
                    ×
                  </button>
                </li>
              {/each}
            </ul>
          {/if}

          <div class="bulk-add">
            <label for="bulk-tickers">{t('screener.addTickersHint')}</label>
            <textarea
              id="bulk-tickers"
              rows="4"
              placeholder="AAPL&#10;MSFT&#10;NVDA"
              value={bulkText}
              oninput={(event) => (bulkText = event.target.value)}
            ></textarea>
            <Button
              size="sm"
              onclick={addTickers}
              disabled={busy || !bulkText.trim()}
            >
              {t('screener.addTickers')}
            </Button>
          </div>
        {/if}

        {#if actionError}<p class="state error-text">{actionError}</p>{/if}
      </section>
    </div>
  {/if}
</Modal>

<style>
  .manager {
    display: grid;
    grid-template-columns: 220px 1fr;
    gap: var(--space-4);
    min-height: 420px;
  }
  .lists-pane {
    border-right: 1px solid var(--color-border);
    padding-right: var(--space-3);
  }
  .lists-pane h3,
  .tickers-pane h3 {
    margin: 0 0 var(--space-2);
    font-size: var(--font-size-sm);
  }
  .list-items {
    display: flex;
    flex-direction: column;
    gap: 2px;
    max-height: 340px;
    overflow-y: auto;
    margin-bottom: var(--space-3);
  }
  .list-btn {
    display: flex;
    justify-content: space-between;
    gap: var(--space-2);
    padding: var(--space-2);
    border: 1px solid transparent;
    border-radius: var(--radius-sm);
    background: none;
    font-size: var(--font-size-sm);
    text-align: left;
    cursor: pointer;
  }
  .list-btn:hover {
    background: var(--color-surface-hover);
  }
  .list-btn.active {
    border-color: var(--color-primary);
    background: var(--color-primary-bg);
  }
  .new-list,
  .rename,
  .ticker-toolbar,
  .bulk-add {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
    align-items: flex-end;
  }
  .new-list input,
  .rename input {
    flex: 1;
    min-width: 120px;
  }
  .tickers-pane {
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    min-width: 0;
  }
  .pane-header {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: var(--space-2);
  }
  .pane-header h3 {
    margin: 0;
    margin-right: auto;
  }
  .ticker-toolbar input {
    flex: 1;
    min-width: 160px;
  }
  .ticker-list {
    list-style: none;
    margin: 0;
    padding: 0;
    max-height: 300px;
    overflow-y: auto;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
  }
  .ticker-row {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-2) var(--space-3);
    border-bottom: 1px solid var(--color-border);
    font-size: var(--font-size-sm);
  }
  .ticker-row:last-child {
    border-bottom: none;
  }
  .ticker-row label {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    flex: 1;
    min-width: 0;
  }
  .symbol {
    font-weight: var(--font-weight-medium);
  }
  .name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--color-text-secondary);
  }
  .meta {
    margin-left: auto;
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
    white-space: nowrap;
  }
  .remove-btn {
    border: none;
    background: none;
    color: var(--color-danger);
    font-size: var(--font-size-lg);
    line-height: 1;
    cursor: pointer;
  }
  .bulk-add {
    flex-direction: column;
    align-items: stretch;
  }
  .bulk-add label {
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .bulk-add textarea {
    width: 100%;
    font-family: var(--font-mono);
  }
  .state {
    margin: 0;
    font-size: var(--font-size-sm);
    color: var(--color-text-muted);
  }
  .error-text {
    color: var(--color-danger);
  }
  @media (max-width: 760px) {
    .manager {
      grid-template-columns: 1fr;
    }
    .lists-pane {
      border-right: none;
      border-bottom: 1px solid var(--color-border);
      padding-right: 0;
      padding-bottom: var(--space-3);
    }
  }
</style>
