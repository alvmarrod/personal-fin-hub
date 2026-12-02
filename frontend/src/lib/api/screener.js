import { api } from './client.js';

export const screenerApi = {
  list: () => api.get('/market/screener'),
  detail: (marketCode) => api.get(`/market/screener/${encodeURIComponent(marketCode)}`),
  sync: (params = {}) => {
    const query = new URLSearchParams();
    if (params.full) query.set('full', 'true');
    if (params.pace != null) query.set('pace', String(params.pace));
    if (params.maxAgeHours != null) query.set('max_age_hours', String(params.maxAgeHours));
    if (params.marketCode) query.set('market_code', params.marketCode);
    const suffix = query.toString();
    return api.post(`/market/sync-fundamentals${suffix ? `?${suffix}` : ''}`, {});
  },
};
