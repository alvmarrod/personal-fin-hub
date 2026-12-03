import { api } from './client.js';

const base = (listId) => `/screener/lists/${listId}`;

export const screenerApi = {
  lists: () => api.get('/screener/lists'),
  createList: (name) => api.post('/screener/lists', { name }),
  renameList: (listId, name) => api.patch(`/screener/lists/${listId}`, { name }),
  deleteList: (listId) => api.del(`/screener/lists/${listId}`),
  symbols: (listId) => api.get(`${base(listId)}/symbols`),
  addSymbols: (listId, symbols) => api.post(`${base(listId)}/symbols`, { symbols }),
  removeSymbol: (listId, symbol) =>
    api.del(`${base(listId)}/symbols/${encodeURIComponent(symbol)}`),
  removeSymbols: (listId, symbols) => api.post(`${base(listId)}/symbols/remove`, { symbols }),
  rows: (listId) => api.get(base(listId)),
  detail: (listId, symbol) => api.get(`${base(listId)}/symbols/${encodeURIComponent(symbol)}`),
  startSync: (listId, full = false) =>
    api.post(`${base(listId)}/sync${full ? '?full=true' : ''}`, {}),
  status: (listId) => api.get(`${base(listId)}/sync`),
};
