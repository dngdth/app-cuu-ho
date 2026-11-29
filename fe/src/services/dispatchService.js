import axiosClient from '../api/axiosClient';

export const dispatchApi = {
  board: () => axiosClient.get('/dispatch/board'),
  mine: () => axiosClient.get('/dispatch/mine'),
  submit: (data) => axiosClient.post('/dispatch/submissions', data, { timeout: 120000 }),
  details: (id) => axiosClient.get(`/dispatch/cases/${id}`),
  route: (id, signal) => axiosClient.post(`/dispatch/cases/${id}/route`, {}, { timeout: 20000, signal }),
  verify: (id, data) => axiosClient.post(`/dispatch/cases/${id}/verify`, data),
  merge: (id, data) => axiosClient.post(`/dispatch/cases/${id}/merge`, data),
  claim: (id, note) => axiosClient.post(`/dispatch/cases/${id}/claim`, { note }),
  updateAssignment: (id, data) => axiosClient.patch(`/dispatch/assignments/${id}`, data),
  startTracking: (replace = false) => axiosClient.post('/dispatch/tracking/start', { replace }),
  position: (data) => axiosClient.post('/dispatch/tracking/position', data),
  stopTracking: (tracking_token) => axiosClient.post('/dispatch/tracking/stop', { tracking_token }),
  detectScope: (refresh = false) => axiosClient.post('/dispatch/scope/detect', { refresh }, { timeout: 20000 }),
  search: (region_id) => axiosClient.post('/dispatch/searches', { region_id }),
  cancelSearch: (id) => axiosClient.post(`/dispatch/searches/${id}/cancel`),
  searchResult: (id) => axiosClient.get(`/dispatch/searches/${id}`),
};

export const dispatchError = (error) => {
  const detail = error.response?.data?.detail;
  if (Array.isArray(detail)) return detail.map((e) => `${e.loc.at(-1)}: ${e.msg}`).join('; ');
  return typeof detail === 'string' ? detail : detail?.message || error.message || 'Không thực hiện được thao tác.';
};
