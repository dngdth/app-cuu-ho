// src/App.jsx
import CssBaseline from '@mui/material/CssBaseline';
import { ThemeProvider } from '@mui/material/styles';
import HomePage from './pages/HomePage';
import DispatchWorkspace from './pages/DispatchWorkspace';
import { useAuthStore } from './store/authStore';
import { useEffect, useState } from 'react';
import { Button } from '@mui/material';
import theme from './theme';

function App() {
  const user = useAuthStore((s) => s.user), restore = useAuthStore((s) => s.restore);
  const [field, setField] = useState(true);
  useEffect(() => { restore(); }, [restore]);
  const legacy = ['admin', 'operator', 'viewer'].includes(user?.role);
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      {legacy && (!field || user.role === 'viewer') ? <HomePage /> : <DispatchWorkspace key={user?.id || 'guest'} />}
      {legacy && user.role !== 'viewer' && <Button variant="contained" sx={{ position: 'fixed', bottom: 12, right: 12, zIndex: 1300 }} onClick={() => setField((v) => !v)}>
        {field ? 'Dữ liệu và quản trị' : 'Bảng cứu hộ trực tiếp'}
      </Button>}
    </ThemeProvider>
  );
}

export default App;
