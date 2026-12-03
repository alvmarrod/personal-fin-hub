import { api } from './client.js';

const base = (universe) => `/screener/universes/${encodeURIComponent(universe)}`;

export const screenerApi = {
  universes: () => api.get('/screener/universes'),
  rows: (universe) => api.get(base(universe)),
  detail: (universe, symbol) => api.get(`${base(universe)}/symbols/${encodeURIComponent(symbol)}`),
  importSymbols: (universe, symbols, replace = false) =>
    api.post(`${base(universe)}/symbols`, { symbols, replace }),
  removeUniverse: (universe) => api.del(base(universe)),
  startSync: (universe, full = false) => api.post(`${base(universe)}/sync${full ? '?full=true' : ''}`, {}),
  status: (universe) => api.get(`${base(universe)}/sync`),
};
