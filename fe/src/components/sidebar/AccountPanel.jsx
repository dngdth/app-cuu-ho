import { useEffect, useState } from 'react';
import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useAuthStore } from '../../store/authStore';
import axiosClient from '../../api/axiosClient';

const roles = { citizen: 'Người cần cứu hộ', rescuer: 'Cứu hộ', viewer: 'Chỉ xem', operator: 'Vận hành', admin: 'Quản trị' };
const message = (err) => typeof err.response?.data?.detail === 'string' ? err.response.data.detail : 'Không thực hiện được. Kiểm tra thông tin và kết nối.';

export default function AccountPanel() {
  const user = useAuthStore((s) => s.user);
  const restore = useAuthStore((s) => s.restore);
  const login = useAuthStore((s) => s.login);
  const logout = useAuthStore((s) => s.logout);
  const [open, setOpen] = useState(false), [manage, setManage] = useState(false);
  const [email, setEmail] = useState(''), [password, setPassword] = useState('');
  const [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const [registering, setRegistering] = useState(false), [name, setName] = useState('');
  const [teams, setTeams] = useState([]), [membership, setMembership] = useState({ user_id: '', team_id: '' });
  const [users, setUsers] = useState([]);
  const [form, setForm] = useState({ name: '', email: '', password: '', role: 'operator' });
  useEffect(() => { restore(); }, [restore]);
  const signIn = async (event) => {
    event.preventDefault(); setBusy(true); setError('');
    try {
      if (registering) await axiosClient.post('/auth/register', { name, email, password });
      await login(email, password); setPassword(''); setOpen(false);
    }
    catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  };
  const loadUsers = async () => {
    setError('');
    try { const [accounts, groups] = await Promise.all([axiosClient.get('/auth/users'), axiosClient.get('/dispatch/teams')]); setUsers(accounts); setTeams(groups); setManage(true); }
    catch (err) { setError(message(err)); }
  };
  const create = async () => {
    setBusy(true); setError('');
    try { await axiosClient.post('/auth/users', form); setForm({ name: '', email: '', password: '', role: 'operator' }); await loadUsers(); }
    catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  };
  const toggle = async (row) => {
    try { await axiosClient.patch(`/auth/users/${row.id}/access`, { active: !row.active }); await loadUsers(); }
    catch (err) { setError(message(err)); }
  };
  return <Box sx={{ mb: 2, p: 2, bgcolor: '#F1F5F9', borderRadius: 2 }}>
    {user ? <Stack spacing={1}><Typography variant="body2">{user.name} · {roles[user.role]}</Typography>
      <Stack direction="row"><Button onClick={async () => { try { await logout(); } catch (err) { setError(message(err)); } }}>Đăng xuất</Button>
        {user.role === 'admin' && <Button onClick={loadUsers}>Tài khoản</Button>}</Stack></Stack>
      : <><Typography variant="body2">Đăng nhập để gửi yêu cầu hoặc xử lý cứu hộ.</Typography>
        <Button onClick={() => { setError(''); setRegistering(false); setOpen(true); }}>Đăng nhập</Button>
        <Button onClick={() => { setError(''); setRegistering(true); setOpen(true); }}>Đăng ký người dân</Button></>}
    {error && !open && !manage && <Alert severity="error">{error}</Alert>}
    <Dialog open={open} onClose={busy ? undefined : () => setOpen(false)} fullWidth maxWidth="xs">
      <Box component="form" onSubmit={signIn}><DialogTitle>{registering ? 'Đăng ký người cần cứu hộ' : 'Đăng nhập'}</DialogTitle><DialogContent><Stack spacing={2} mt={1}>
        {registering && <TextField required label="Họ tên" value={name} onChange={(e) => setName(e.target.value)} />}
        <TextField autoFocus required label="Email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} />
        <TextField required label={registering ? 'Mật khẩu (ít nhất 12 ký tự)' : 'Mật khẩu'} type="password" autoComplete={registering ? 'new-password' : 'current-password'} value={password} onChange={(e) => setPassword(e.target.value)} inputProps={{ minLength: registering ? 12 : 1 }} />
        {error && <Alert severity="error">{error}</Alert>}
      </Stack></DialogContent><DialogActions><Button disabled={busy} onClick={() => setOpen(false)}>Đóng</Button>
        <Button type="submit" variant="contained" disabled={busy}>{busy ? 'Đang xử lý…' : registering ? 'Đăng ký và đăng nhập' : 'Đăng nhập'}</Button></DialogActions></Box>
    </Dialog>
    <Dialog open={manage} onClose={() => setManage(false)} fullWidth maxWidth="sm"><DialogTitle>Quản lý tài khoản</DialogTitle>
      <DialogContent><Stack spacing={2}>
        {users.map((row) => <Stack key={row.id} direction="row" justifyContent="space-between" alignItems="center">
          <Typography variant="body2">{row.name} · {row.email} · {roles[row.role]}{!row.active ? ' · Đã khóa' : ''}</Typography>
          <Button disabled={row.id === user?.id} onClick={() => toggle(row)}>{row.active ? 'Khóa' : 'Mở khóa'}</Button></Stack>)}
        <Typography fontWeight={700}>Tạo tài khoản</Typography>
        {['name', 'email', 'password'].map((key) => <TextField key={key} label={{ name: 'Tên', email: 'Email', password: 'Mật khẩu (ít nhất 12 ký tự)' }[key]}
          type={key === 'password' ? 'password' : 'text'} value={form[key]} onChange={(e) => setForm((old) => ({ ...old, [key]: e.target.value }))} />)}
        <TextField select label="Quyền" value={form.role} onChange={(e) => setForm((old) => ({ ...old, role: e.target.value }))}>
          {Object.entries(roles).map(([key, label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}
        </TextField>{error && <Alert severity="error">{error}</Alert>}
        <Typography fontWeight={700}>Ghép thành viên vào đội</Typography>
        <Typography variant="caption">Đội được tạo khi tài khoản cứu hộ mở bảng cứu hộ lần đầu. Chọn một đội để các thành viên cùng theo dõi nhiệm vụ.</Typography>
        <TextField select label="Thành viên" value={membership.user_id} onChange={(e) => setMembership((v) => ({ ...v, user_id: e.target.value }))}>
          {users.filter((u) => ['rescuer', 'operator', 'admin'].includes(u.role)).map((u) => <MenuItem key={u.id} value={u.id}>{u.name}</MenuItem>)}
        </TextField>
        <TextField select label="Đội" value={membership.team_id} onChange={(e) => setMembership((v) => ({ ...v, team_id: e.target.value }))}>
          {teams.map((t) => <MenuItem key={t.id} value={t.id}>{t.name}</MenuItem>)}
        </TextField>
        <Button disabled={!membership.user_id || !membership.team_id} onClick={async () => {
          try { await axiosClient.post('/dispatch/teams/membership', membership); await loadUsers(); }
          catch (err) { setError(message(err)); }
        }}>Lưu thành viên đội</Button>
      </Stack></DialogContent><DialogActions><Button onClick={() => setManage(false)}>Đóng</Button>
        <Button disabled={busy || !form.email || !form.name || form.password.length < 12} onClick={create}>Tạo tài khoản</Button></DialogActions>
    </Dialog>
  </Box>;
}
