import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, LinearProgress, MenuItem, Stack, TextField, Typography } from '@mui/material';
import AccountPanel from '../components/sidebar/AccountPanel';
import SubmissionForm from '../components/dispatch/SubmissionForm';
import CaseDialog from '../components/dispatch/CaseDialog';
import MapComponent from '../components/map/MapComponent';
import { useAuthStore } from '../store/authStore';
import { canOperate } from '../utils/access';
import { statusLabels } from '../utils/incidentFilters';
import { activeAssignment, assignmentLabels, freshPosition, mapCase } from '../utils/dispatch';
import { dispatchApi, dispatchError } from '../services/dispatchService';
import { useTeamLocation } from '../hooks/useTeamLocation';

export default function DispatchWorkspace() {
  const user = useAuthStore((s) => s.user), rescuer = canOperate(user);
  const [board, setBoard] = useState(null), [mine, setMine] = useState([]), [error, setError] = useState('');
  const [search, setSearch] = useState(null), [searchId, setSearchId] = useState(null), [searching, setSearching] = useState(false);
  const [selected, setSelected] = useState(null), [dialog, setDialog] = useState(null), [showForm, setShowForm] = useState(false);
  const [directRoute, setDirectRoute] = useState(null);
  const [scopeId, setScopeId] = useState(''), [scopeSource, setScopeSource] = useState('');
  const [scopeBusy, setScopeBusy] = useState(false), [scopeError, setScopeError] = useState('');
  const [assignment, setAssignment] = useState(null), [nextStatus, setNextStatus] = useState(''), [note, setNote] = useState(''), [assisted, setAssisted] = useState('');
  const [updating, setUpdating] = useState(false);
  const mounted = useRef(true), loading = useRef(false), searchBusy = useRef(false);
  const scopeChoice = useRef(''), scopeGeneration = useRef(0), detectionAttempted = useRef(new Set()), detecting = useRef(false);
  const routeRequest = useRef(null);
  const location = useTeamLocation(useCallback((team) => setBoard((old) => old ? { ...old, team } : { team, cases: [], assignments: [] }), []));
  const load = useCallback(async () => {
    if (!user || loading.current) return;
    loading.current = true;
    try {
      const [own, data] = await Promise.all([dispatchApi.mine(), rescuer ? dispatchApi.board() : Promise.resolve(null)]);
      if (mounted.current) { setMine(own); if (data) setBoard(data); }
    } catch (err) { if (mounted.current) setError(dispatchError(err)); }
    finally { loading.current = false; }
  }, [user, rescuer]);
  useEffect(() => {
    mounted.current = true;
    load();
    const timer = setInterval(load, 5000);
    return () => { mounted.current = false; clearInterval(timer); routeRequest.current?.abort(); };
  }, [load]);
  const find = useCallback(async () => {
    if (searchBusy.current || !scopeId) return;
    const requestedScope = scopeId;
    searchBusy.current = true; setSearching(true); setError('');
    try {
      const job = await dispatchApi.search(Number(scopeId));
      if (mounted.current && requestedScope === scopeChoice.current) { setSearchId(job.id); setSearch(null); }
      else dispatchApi.cancelSearch(job.id).catch(() => {});
    }
    catch (err) { if (mounted.current) setError(dispatchError(err)); }
    finally { searchBusy.current = false; if (mounted.current) setSearching(false); }
  }, [scopeId]);
  const changeScope = useCallback((id, source = 'manual') => {
    const value = String(id);
    scopeChoice.current = value; scopeGeneration.current++;
    setScopeId(value); setScopeSource(source); setScopeError('');
    if (searchId) dispatchApi.cancelSearch(searchId).catch(() => {});
    setSearchId(null); setSearch(null); setSelected(null); setDialog(null); setDirectRoute(null);
    routeRequest.current?.abort();
  }, [searchId]);
  const detectScope = useCallback(async (refresh = false) => {
    if (detecting.current) return;
    const generation = scopeGeneration.current;
    detecting.current = true; setScopeBusy(true); setScopeError('');
    try {
      const found = await dispatchApi.detectScope(refresh);
      if (mounted.current && generation === scopeGeneration.current && (!scopeChoice.current || refresh)) changeScope(found.id, 'gps');
    } catch (err) { if (mounted.current && generation === scopeGeneration.current) setScopeError(dispatchError(err)); }
    finally { detecting.current = false; if (mounted.current) setScopeBusy(false); }
  }, [changeScope]);
  useEffect(() => {
    if (!searchId) return;
    let active = true, busy = false;
    const poll = async () => {
      if (busy) return;
      busy = true;
      try {
        const data = await dispatchApi.searchResult(searchId);
        if (active) setSearch(data);
      } catch (err) { if (active) setError(dispatchError(err)); }
      finally { busy = false; }
    };
    poll(); const timer = setInterval(poll, 3000);
    return () => { active = false; clearInterval(timer); };
  }, [searchId]);
  useEffect(() => {
    if (!rescuer || !freshPosition(board?.team) || board.team.accuracy_m > 250 || !board.regions?.length || scopeChoice.current || detectionAttempted.current.has(board.team.id)) return;
    detectionAttempted.current.add(board.team.id);
    detectScope();
  }, [board?.team, board?.regions, rescuer, detectScope]);
  const allRows = useMemo(() => (board?.cases || []).map(mapCase), [board?.cases]);
  const rows = useMemo(() => allRows.filter((row) => !scopeId || row.scope_region_id === Number(scopeId)
    || (row.assignment?.team_id === board?.team.id && activeAssignment(row.assignment))), [allRows, scopeId, board?.team.id]);
  const chosen = allRows.find((c) => c.id === selected) || null;
  const route = useMemo(() => directRoute?.case.id === selected ? {
    origin: { longitude: directRoute.origin[0], latitude: directRoute.origin[1] },
    destinations: [{ ...mapCase(directRoute.case), route: directRoute.route }],
  } : null, [selected, directRoute]);
  const updated = async () => { setError(''); await load(); };
  const advance = async () => {
    if (updating) return;
    setUpdating(true);
    try {
      await dispatchApi.updateAssignment(assignment.id, { status: nextStatus, note, assisted_people: Number(assisted || 0) });
      setAssignment(null); await updated();
    } catch (err) { setError(dispatchError(err)); }
    finally { setUpdating(false); }
  };
  const open = useCallback((row) => {
    routeRequest.current?.abort();
    setSelected(row.id); setDialog(row); setDirectRoute(null);
  }, []);
  const showDirections = useCallback(async (row) => {
    routeRequest.current?.abort();
    const controller = new AbortController(); routeRequest.current = controller;
    setDirectRoute(null);
    const value = await dispatchApi.route(row.id, controller.signal);
    if (controller.signal.aborted || !mounted.current) throw new Error('Đã dừng tìm tuyến đường.');
    setSelected(value.case.id); setDirectRoute(value);
  }, []);
  const currentTask = board?.assignments.find(activeAssignment);
  const livePosition = freshPosition(board?.team);
  const longitude = board?.team.longitude, latitude = board?.team.latitude, accuracy = board?.team.accuracy_m;
  const currentPoint = useMemo(() => livePosition ? { longitude, latitude, accuracy_m: accuracy } : null, [livePosition, longitude, latitude, accuracy]);
  const selectedScope = board?.regions?.find((r) => r.id === Number(scopeId));
  return <Box sx={{ display: 'flex', flexDirection: { xs: 'column', md: 'row' }, height: '100dvh', overflow: 'hidden', bgcolor: '#F1F5F9' }}>
    <Stack spacing={2} sx={{ width: { xs: '100%', md: 430 }, flexShrink: 0, p: 2, maxHeight: { xs: rescuer ? '52dvh' : '100dvh', md: '100dvh' }, overflowY: 'auto' }}>
      <Box><Typography variant="h5" fontWeight={900}>Kết nối cứu hộ</Typography><Typography variant="body2" color="text.secondary">Tiếp nhận · Xác minh · Cứu hộ</Typography></Box>
      <AccountPanel />
      {!user && <Alert severity="info">Người dân đăng ký để gửi và theo dõi yêu cầu. Tài khoản cứu hộ được quản trị cấp.</Alert>}
      {error && <Alert severity="warning" onClose={() => setError('')}>{error}</Alert>}
      {user && <>
        {rescuer && <Stack spacing={1} sx={{ p: 2, bgcolor: 'white', borderRadius: 2 }}>
          <Typography fontWeight={800}>{board?.team.name || 'Đội cứu hộ'}</Typography>
          <Stack direction="row" flexWrap="wrap"><Button variant={location.sharing ? 'outlined' : 'contained'} onClick={() => location.sharing ? location.stop() : location.start()}>{location.sharing ? 'Dừng chia sẻ vị trí' : 'Bật vị trí trực tiếp'}</Button>
            {!location.sharing && <Button onClick={() => location.start(true)}>Thay thiết bị vị trí</Button>}</Stack>
          {board?.team.received_at && <Typography variant="caption">{board.team.latitude?.toFixed(6)}, {board.team.longitude?.toFixed(6)} · sai số {Math.round(board.team.accuracy_m)} m · cập nhật {new Date(board.team.received_at).toLocaleTimeString('vi-VN')}{!currentPoint ? ' · Vị trí đã cũ' : ''}</Typography>}
          {location.error && <Alert severity="warning">{location.error}</Alert>}
          <Typography variant="caption">Chia sẻ vị trí khi đang mở ứng dụng. Mỗi đội dùng một thiết bị làm nguồn vị trí.</Typography>
          <TextField select label="Phạm vi tỉnh/thành" value={scopeId} onChange={(e) => changeScope(e.target.value)}>
            <MenuItem value="">Chọn tỉnh/thành</MenuItem>
            {(board?.regions || []).map((region) => <MenuItem key={region.id} value={String(region.id)}>{region.name} ({region.point_count} địa điểm)</MenuItem>)}
          </TextField>
          <Typography variant="caption">{scopeSource === 'gps' ? 'Phạm vi được nhận diện từ GPS. Có thể đổi thủ công.' : 'Chỉ so sánh tuyến trong tỉnh/thành đã chọn.'}</Typography>
          <Button disabled={scopeBusy || !currentPoint} onClick={() => detectScope(true)}>{scopeBusy ? 'Đang nhận diện tỉnh…' : 'Xác định tỉnh theo GPS'}</Button>
          {scopeError && <Alert severity="info">{scopeError}</Alert>}
          {selectedScope && <Typography variant="body2">Có {selectedScope.point_count} địa điểm trong {selectedScope.name} để so sánh.</Typography>}
          {!!board?.unknown_region_cases && <Typography variant="caption">{board.unknown_region_cases} hồ sơ có tọa độ chưa rõ tỉnh/thành, cần đối chiếu trước khi đưa vào phạm vi.</Typography>}
          <Button disabled={searching || !currentPoint || !scopeId || !selectedScope?.point_count} onClick={find}>Tìm 3 điểm gần nhất theo tuyến đường</Button>
          <Typography variant="caption">Chỉ tìm khi bấm nút; cập nhật GPS và mở hồ sơ không tự gọi tìm đường.</Typography>
        </Stack>}
        {rescuer && search && <Stack spacing={1} sx={{ p: 2, bgcolor: 'white', borderRadius: 2 }}>
          <Typography fontWeight={800}>Gần nhất theo km tuyến đường</Typography>
          <Typography fontWeight={700}>Phạm vi: {search.region_name}</Typography>
          <Typography variant="caption">So sánh yêu cầu có tọa độ chưa kết thúc, gồm cả bài chưa xác minh. Loại hồ sơ nghi trùng hoặc đã có đội xử lý.</Typography>
          <Typography variant="caption">Tính từ vị trí lúc {search.measured_at ? new Date(search.measured_at).toLocaleTimeString('vi-VN') : 'bắt đầu tìm'} · kiểm tra {search.progress}/{search.total} địa điểm</Typography>
          {['queued', 'running'].includes(search.status) && <LinearProgress variant={search.total ? 'determinate' : 'indeterminate'} value={search.total ? search.progress / search.total * 100 : 0} />}
          {!search.complete && <Alert severity="info">{search.error || 'Kết quả tạm thời; đang tính hoặc có điểm chưa tìm được tuyến. Chưa thể khẳng định đủ ba điểm gần nhất.'}</Alert>}
          {search.destinations.map((point, index) => <Stack key={point.case_ids.join(',')} spacing={0.5} sx={{ p: 1, border: '1px solid #CBD5E1', borderRadius: 1 }}>
            <Typography fontWeight={700}>{index + 1}. {(point.route.distance_m / 1000).toLocaleString('vi-VN', { maximumFractionDigits: 2 })} km theo đường đi</Typography>
            <Typography variant="caption">{point.cases[0].location} · {point.cases.length} trường hợp</Typography>
            {point.cases.map((row) => <Box key={row.id}>
              <Chip size="small" color={row.status === 'unverified' ? 'warning' : 'default'} label={statusLabels[row.status]} />
              <Button size="small" onClick={() => open(mapCase(row))}>#{row.id} · {row.title}</Button>
            </Box>)}
          </Stack>)}
          {search.complete && !search.destinations.length && <Typography>Không có địa điểm đủ điều kiện đang chờ cứu hộ.</Typography>}
          {!!search.unrouted.length && <Typography variant="caption">{search.unrouted.length} địa điểm không tìm được tuyến; chưa đưa vào xếp hạng.</Typography>}
          <Typography variant="caption">Tuyến đường bộ tham khảo; chưa phản ánh ngập hoặc đường bị chặn.</Typography>
        </Stack>}
        {currentTask && <Stack spacing={1} sx={{ p: 2, bgcolor: '#DBEAFE', borderRadius: 2 }}>
          <Typography fontWeight={800}>Nhiệm vụ của đội · Hồ sơ #{currentTask.case_id}</Typography>
          <Typography>{assignmentLabels[currentTask.status]}</Typography>
          <Button onClick={() => { const row = allRows.find((r) => r.id === currentTask.case_id); if (row) open(row); }}>Xem hồ sơ nhiệm vụ</Button>
          <Stack direction="row" flexWrap="wrap">{(currentTask.status === 'accepted' ? ['en_route', 'cancelled'] : currentTask.status === 'en_route' ? ['on_site', 'cancelled'] : ['completed', 'partial', 'cancelled']).map((status) =>
            <Button key={status} onClick={() => { setAssignment(currentTask); setNextStatus(status); setNote(''); setAssisted(''); }}>{assignmentLabels[status]}</Button>)}</Stack>
        </Stack>}
        {rescuer && <Button onClick={() => setShowForm((v) => !v)}>{showForm ? 'Đóng form nhập hộ' : 'Nhập yêu cầu thay người dân'}</Button>}
        {(!rescuer || showForm) && <SubmissionForm onSubmitted={updated} />}
        <Typography fontWeight={800}>Yêu cầu tôi đã gửi ({mine.length})</Typography>
        {mine.map((row) => <Box key={row.id} sx={{ p: 1.5, bgcolor: 'white', borderRadius: 2 }}>
          <Typography fontWeight={700}>Hồ sơ #{row.case_id} · {row.payload.subject}</Typography>
          <Typography variant="body2">{row.location || 'Cần bổ sung địa chỉ'} · {statusLabels[row.status]}</Typography>
          <Typography variant="body2">Khẩn cấp: {row.prediction.urgency_label || row.urgency_score || 'Chưa rõ'}</Typography>
          {row.review_required && <Chip size="small" label="Đang đối chiếu nghi trùng" color="warning" />}
          {row.updates.map((u, i) => <Typography variant="caption" display="block" key={i}>{assignmentLabels[u.status]}{u.assisted_people ? ` · Đã hỗ trợ ${u.assisted_people} người` : ''}</Typography>)}
        </Box>)}
        {rescuer && <><Typography fontWeight={800}>Hồ sơ đang cần hỗ trợ ({rows.length})</Typography>
          {rows.map((row) => <Box key={row.id} sx={{ p: 1.5, bgcolor: 'white', borderRadius: 2 }}>
            <Typography fontWeight={700}>#{row.id} · {row.title}</Typography><Typography variant="body2">{row.location || 'Chưa có địa chỉ'}</Typography>
            <Typography variant="caption">{statusLabels[row.status]} · Khẩn cấp {row.prediction?.urgency_label || row.urgency_score || 'chưa rõ'}</Typography>
            {row.review_required && <Chip label="Nghi trùng · cần đối chiếu" color="warning" size="small" />}
            <Button fullWidth onClick={() => open(row)}>Thông tin / xử lý</Button>
          </Box>)}</>}
      </>}
    </Stack>
    <Box sx={{ flex: 1, minHeight: 0, height: { xs: '48dvh', md: '100dvh' }, position: 'relative', display: { xs: !rescuer && user ? 'none' : 'block', md: 'block' } }}>
      {rescuer ? <MapComponent incidents={rows} onMarkerClick={open} selectedIncident={chosen} route={route} currentPosition={currentPoint} focusKey={scopeId || 'all'} />
        : <Box sx={{ p: { xs: 3, md: 8 }, maxWidth: 800 }}><Typography variant="h3" fontWeight={900}>Mỗi lời cầu cứu được theo dõi đến cùng.</Typography>
          <Typography sx={{ mt: 3 }}>Gửi nội dung, xác nhận địa điểm cần giúp và theo dõi kết quả xử lý trong tài khoản của bạn. Nhiều bài đăng cùng một trường hợp được liên kết vào hồ sơ chung.</Typography></Box>}
      {route && <Stack spacing={0.5} sx={{ position: 'absolute', top: 12, left: 12, right: 60, zIndex: 700, maxWidth: 360, bgcolor: 'white', borderRadius: 2, p: 1.5, boxShadow: 2 }}>
        <Typography fontWeight={800}>Đường đi đến hồ sơ #{directRoute.case.id}</Typography>
        <Typography>{(directRoute.route.distance_m / 1000).toLocaleString('vi-VN', { maximumFractionDigits: 2 })} km theo tuyến ngắn nhất · khoảng {Math.ceil(directRoute.route.duration_s / 60)} phút</Typography>
        <Typography variant="caption">Tính từ vị trí đội lúc {directRoute.measured_at ? new Date(directRoute.measured_at).toLocaleTimeString('vi-VN') : 'bấm tìm đường'}.</Typography>
        <Button size="small" onClick={() => setDirectRoute(null)}>Xóa đường</Button>
      </Stack>}
    </Box>
    {dialog && <CaseDialog key={dialog.id} incident={dialog} teamId={board?.team.id} onClose={() => setDialog(null)} onChanged={updated}
      onDirections={showDirections} canRoute={!!currentPoint && accuracy <= 250} />}
    <Dialog open={!!assignment} onClose={() => setAssignment(null)} fullWidth maxWidth="xs"><DialogTitle>{assignmentLabels[nextStatus]}</DialogTitle>
      <DialogContent><Stack spacing={2} mt={1}>
        <TextField required multiline label="Kết quả / lý do" value={note} onChange={(e) => setNote(e.target.value)} />
        {['completed', 'partial'].includes(nextStatus) && <TextField required type="number" label="Số người đã hỗ trợ trong nhiệm vụ" value={assisted} onChange={(e) => setAssisted(e.target.value)} inputProps={{ min: 1 }} />}
        {error && <Alert severity="warning">{error}</Alert>}
      </Stack></DialogContent><DialogActions><Button disabled={updating} onClick={() => setAssignment(null)}>Đóng</Button><Button disabled={updating || note.trim().length < 3} onClick={advance}>Xác nhận cập nhật</Button></DialogActions>
    </Dialog>
  </Box>;
}
