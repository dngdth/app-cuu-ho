import { useEffect, useState } from 'react';
import { Alert, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, Stack, TextField, Typography } from '@mui/material';
import { dispatchApi, dispatchError } from '../../services/dispatchService';
import { statusLabels } from '../../utils/incidentFilters';
import { assignmentLabels } from '../../utils/dispatch';

export default function CaseDialog({ incident, onClose, onChanged, teamId, onDirections, canRoute }) {
  const [detail, setDetail] = useState(incident), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const [note, setNote] = useState(''), [distinct, setDistinct] = useState(false), [target, setTarget] = useState('');
  const [latitude, setLatitude] = useState(String(incident.coordinate?.coordinates?.[1] ?? ''));
  const [longitude, setLongitude] = useState(String(incident.coordinate?.coordinates?.[0] ?? ''));
  const [location, setLocation] = useState(incident.location || '');
  const [contact, setContact] = useState(incident.contact || '');
  const [routing, setRouting] = useState(false);
  useEffect(() => {
    let active = true;
    dispatchApi.details(incident.id).then((row) => { if (active) setDetail(row); }).catch((err) => { if (active) setError(dispatchError(err)); });
    return () => { active = false; };
  }, [incident.id]);
  const perform = async (action) => {
    if (note.trim().length < 3) { setError('Ghi rõ căn cứ xác minh hoặc lý do thao tác.'); return; }
    setBusy(true); setError('');
    try { await action(); await onChanged(); onClose(); }
    catch (err) { setError(dispatchError(err)); }
    finally { setBusy(false); }
  };
  const verify = () => perform(() => {
    if ((latitude === '') !== (longitude === '')) throw new Error('Cần nhập đủ kinh độ và vĩ độ.');
    return dispatchApi.verify(detail.id, { note, distinct, location: location || undefined, contact,
      coordinate: latitude === '' ? null : { type: 'Point', coordinates: [Number(longitude), Number(latitude)] } });
  });
  const directions = async () => {
    setRouting(true); setError('');
    try { await onDirections(detail); onClose(); }
    catch (err) { setError(dispatchError(err)); }
    finally { setRouting(false); }
  };
  return <Dialog open onClose={busy || routing ? undefined : onClose} fullWidth maxWidth="sm">
    <DialogTitle>Hồ sơ cứu hộ #{detail.id}</DialogTitle><DialogContent dividers><Stack spacing={2}>
      <Typography fontWeight={700}>{detail.title}</Typography>
      <Typography>{statusLabels[detail.status]} · Khẩn cấp: {detail.prediction?.urgency_label || detail.urgency_score || 'Chưa rõ'}</Typography>
      <Typography sx={{ whiteSpace: 'pre-wrap' }}>{detail.content}</Typography>
      <Typography>Liên hệ: {detail.contact || 'Chưa có'} · Số người: {detail.affected_people ?? 'Chưa rõ'}</Typography>
      <Typography>Địa chỉ: {detail.location || 'Chưa có địa chỉ'}</Typography>
      <Button variant="contained" color="secondary" disabled={busy || routing || !canRoute || !detail.coordinate || ['resolved', 'rejected'].includes(detail.status)} onClick={directions}>
        {routing ? 'Đang tìm đường…' : 'Đường đi'}
      </Button>
      {!canRoute && <Typography variant="caption">Bật vị trí trực tiếp của đội để tìm đường từ vị trí hiện tại.</Typography>}
      {!detail.coordinate && <Typography variant="caption">Cần bổ sung tọa độ địa điểm trước khi tìm đường.</Typography>}
      {detail.assignment && <Alert severity="info">Nhiệm vụ của đội #{detail.assignment.team_id}: {assignmentLabels[detail.assignment.status]}</Alert>}
      {detail.review_required && <Alert severity="warning">Có dấu hiệu trùng hồ sơ: {detail.possible_duplicates.join(', ')}. Đối chiếu người cần cứu, liên hệ và thời điểm trước khi gộp hoặc xác nhận riêng.</Alert>}
      {['unverified', 'pending'].includes(detail.status) && <>
        <TextField label="Địa chỉ xác minh" value={location} onChange={(e) => setLocation(e.target.value)} />
        <TextField label="Liên hệ xác minh" value={contact} onChange={(e) => setContact(e.target.value)} />
        <Stack direction="row" spacing={1}>
          <TextField label="Vĩ độ xác minh" type="number" inputProps={{ step: 'any' }} value={latitude} onChange={(e) => setLatitude(e.target.value)} />
          <TextField label="Kinh độ xác minh" type="number" inputProps={{ step: 'any' }} value={longitude} onChange={(e) => setLongitude(e.target.value)} />
        </Stack>
        {detail.review_required && <FormControlLabel control={<Checkbox checked={distinct} onChange={(e) => setDistinct(e.target.checked)} />} label="Đã đối chiếu: đây là trường hợp riêng cần hỗ trợ" />}
      </>}
      <Typography variant="subtitle2">Bài gửi liên quan ({detail.sources?.length ?? detail.submission_count})</Typography>
      {detail.sources?.map((source) => <Typography key={source.id} variant="body2" sx={{ p: 1, bgcolor: '#F1F5F9', whiteSpace: 'pre-wrap' }}>Bài #{source.id} · {source.payload.subject}: {source.payload.content}</Typography>)}
      <TextField required multiline label="Căn cứ xác minh / lý do thao tác" value={note} onChange={(e) => setNote(e.target.value)} />
      <Stack direction="row" spacing={1} alignItems="center"><TextField size="small" type="number" label="Mã hồ sơ gộp vào" value={target} onChange={(e) => setTarget(e.target.value)} />
        <Button disabled={busy || routing || !target || Number(target) === detail.id} onClick={() => perform(() => dispatchApi.merge(detail.id, { target_id: Number(target), note }))}>Gộp bài vào hồ sơ</Button></Stack>
      {error && <Alert severity="error">{error}</Alert>}
    </Stack></DialogContent><DialogActions sx={{ flexWrap: 'wrap' }}>
      <Button disabled={busy || routing} onClick={onClose}>Đóng</Button>
      {['unverified', 'pending'].includes(detail.status) && <Button disabled={busy || routing} onClick={verify}>Xác minh / lưu vị trí</Button>}
      {detail.status === 'pending' && !detail.review_required && <Button variant="contained" disabled={busy || routing || (detail.assignment && ['accepted', 'en_route', 'on_site'].includes(detail.assignment.status) && detail.assignment.team_id !== teamId)}
        onClick={() => perform(() => dispatchApi.claim(detail.id, note))}>Nhận xử lý</Button>}
    </DialogActions>
  </Dialog>;
}
