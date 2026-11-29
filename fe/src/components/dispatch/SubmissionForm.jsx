import { useRef, useState } from 'react';
import { Alert, Button, Stack, TextField, Typography } from '@mui/material';
import { dispatchApi, dispatchError } from '../../services/dispatchService';

const empty = { content: '', subject: '', contact: '', location: '', affected_people: '', latitude: '', longitude: '', note: '' };

export default function SubmissionForm({ onSubmitted }) {
  const [form, setForm] = useState(empty), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const [episode, setEpisode] = useState('check'), [confirmation, setConfirmation] = useState(false), [saved, setSaved] = useState(null);
  const key = useRef(crypto.randomUUID());
  const edit = (field, value) => { setForm((v) => ({ ...v, [field]: value })); setSaved(null); key.current = crypto.randomUUID(); };
  const submit = async (event) => {
    event.preventDefault(); setBusy(true); setError('');
    try {
      const hasPoint = form.latitude !== '' || form.longitude !== '';
      if (hasPoint && (form.latitude === '' || form.longitude === '')) throw new Error('Cần nhập đủ kinh độ và vĩ độ.');
      const result = await dispatchApi.submit({ idempotency_key: key.current, content: form.content, subject: form.subject,
        contact: form.contact, location: form.location, affected_people: form.affected_people === '' ? null : Number(form.affected_people),
        coordinate: hasPoint ? { type: 'Point', coordinates: [Number(form.longitude), Number(form.latitude)] } : null,
        episode, note: form.note });
      setSaved(result); setConfirmation(false); setEpisode('check'); setForm(empty); key.current = crypto.randomUUID();
      await onSubmitted();
    } catch (err) {
      setError(dispatchError(err));
      if (err.response?.data?.detail?.code === 'episode_confirmation') setConfirmation(true);
    } finally { setBusy(false); }
  };
  return <Stack component="form" onSubmit={submit} spacing={1.5} sx={{ p: 2, bgcolor: 'white', borderRadius: 2, border: '1px solid #E2E8F0' }}>
    <Typography fontWeight={800}>Gửi yêu cầu cứu hộ</Typography>
    <TextField required multiline minRows={3} label="Nội dung cầu cứu" value={form.content} onChange={(e) => edit('content', e.target.value)} inputProps={{ maxLength: 20000 }} />
    <TextField required label="Người / hộ gia đình cần cứu" value={form.subject} onChange={(e) => edit('subject', e.target.value)} helperText="Ghi rõ người cần giúp, kể cả khi bạn đăng hộ." />
    <TextField label="Số điện thoại liên hệ" value={form.contact} onChange={(e) => edit('contact', e.target.value)} />
    <TextField label="Địa chỉ cần cứu hộ" value={form.location} onChange={(e) => edit('location', e.target.value)} helperText="Có thể để hệ thống tách từ bài viết; kiểm tra lại sau khi gửi." />
    <TextField label="Số người cần hỗ trợ" type="number" value={form.affected_people} onChange={(e) => edit('affected_people', e.target.value)} inputProps={{ min: 1, max: 100000 }} />
    <Stack direction="row" spacing={1}>
      <TextField label="Vĩ độ nơi cần cứu" type="number" value={form.latitude} onChange={(e) => edit('latitude', e.target.value)} inputProps={{ step: 'any', min: -90, max: 90 }} />
      <TextField label="Kinh độ nơi cần cứu" type="number" value={form.longitude} onChange={(e) => edit('longitude', e.target.value)} inputProps={{ step: 'any', min: -180, max: 180 }} />
    </Stack>
    <Button disabled={busy} onClick={() => {
      if (!navigator.geolocation) { setError('Thiết bị chưa hỗ trợ định vị.'); return; }
      navigator.geolocation.getCurrentPosition((position) => {
        setForm((v) => ({ ...v, latitude: String(position.coords.latitude), longitude: String(position.coords.longitude) }));
        key.current = crypto.randomUUID();
      }, () => setError('Chưa lấy được vị trí. Bạn có thể nhập tọa độ hoặc địa chỉ.'), { enableHighAccuracy: true, maximumAge: 0, timeout: 15000 });
    }}>Dùng vị trí của tôi cho nơi cần cứu</Button>
    <Typography variant="caption">Chỉ chọn vị trí của bạn khi người cần cứu đang ở cùng địa điểm.</Typography>
    {confirmation && <>
      <TextField select SelectProps={{ native: true }} label="Tình trạng bài gửi" value={episode} onChange={(e) => { setEpisode(e.target.value); key.current = crypto.randomUUID(); }}>
        <option value="check">Chọn cách tiếp nhận</option><option value="repost">Đăng lại cùng trường hợp cũ</option><option value="new">Tình huống mới phát sinh</option>
      </TextField>
      <TextField label="Mô tả tình huống mới / ghi chú" value={form.note} onChange={(e) => edit('note', e.target.value)} required={episode === 'new'} />
    </>}
    {error && <Alert severity="warning">{error}</Alert>}
    {saved && <Alert severity="success">Đã tiếp nhận vào hồ sơ #{saved.case_id}. {saved.review_required ? 'Cần đối chiếu dấu hiệu trùng.' : 'Bạn có thể theo dõi bên dưới.'}</Alert>}
    <Button type="submit" variant="contained" disabled={busy || (confirmation && episode === 'check')}>{busy ? 'Đang tách thông tin và đánh giá…' : 'Gửi và đánh giá yêu cầu'}</Button>
  </Stack>;
}
