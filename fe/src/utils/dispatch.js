export const assignmentLabels = { accepted: 'Đã nhận', en_route: 'Đang di chuyển', on_site: 'Đã đến', completed: 'Hoàn thành', partial: 'Còn người cần hỗ trợ', cancelled: 'Đã hủy' };
export const activeAssignment = (a) => ['accepted', 'en_route', 'on_site'].includes(a?.status);

export function mapCase(row) {
  const point = row.coordinate?.coordinates;
  return { ...row, longitude: point?.[0] ?? null, latitude: point?.[1] ?? null };
}

export function selectedRoadRoute(search, caseId) {
  const destination = search?.destinations?.find((point) => point.case_ids.includes(caseId));
  if (!search?.origin || !destination) return null;
  return { origin: { longitude: search.origin[0], latitude: search.origin[1] },
    destinations: [{ ...mapCase(destination.cases.find((c) => c.id === caseId)), route: destination.route }] };
}

export function freshPosition(team, time = Date.now()) {
  return !!team?.fresh && Number.isFinite(team.longitude) && Number.isFinite(team.latitude)
    && Number.isFinite(team.accuracy_m) && time - Date.parse(team.received_at) < 90000;
}
