import { api } from './client.js';

export const retirementApi = {
  simulate: (body) => api.post('/retirement/simulate', body),
  scenarios: () => api.get('/retirement/scenarios'),
  createScenario: (body) => api.post('/retirement/scenarios', body),
  updateScenario: (id, body) => api.put(`/retirement/scenarios/${id}`, body),
  removeScenario: (id) => api.del(`/retirement/scenarios/${id}`),
};
