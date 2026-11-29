import { useCallback, useEffect, useRef, useState } from 'react';
import { dispatchApi, dispatchError } from '../services/dispatchService';

export function useTeamLocation(onPosition) {
  const [sharing, setSharing] = useState(false), [error, setError] = useState('');
  const watch = useRef(null), token = useRef(null), generation = useRef(0), lastSent = useRef(0), sending = useRef(false);
  const heartbeat = useRef(null);
  const onPositionRef = useRef(onPosition);
  useEffect(() => { onPositionRef.current = onPosition; }, [onPosition]);
  const stop = useCallback(() => {
    generation.current++;
    if (watch.current !== null) navigator.geolocation?.clearWatch(watch.current);
    clearInterval(heartbeat.current);
    watch.current = null;
    const old = token.current;
    token.current = null;
    if (old) dispatchApi.stopTracking(old).catch(() => {});
    setSharing(false);
  }, []);
  useEffect(() => () => {
    generation.current++;
    if (watch.current !== null) navigator.geolocation?.clearWatch(watch.current);
    clearInterval(heartbeat.current);
    const old = token.current;
    token.current = null;
    if (old) dispatchApi.stopTracking(old).catch(() => {});
  }, []);
  const start = useCallback(async (replace = false) => {
    setError('');
    if (!navigator.geolocation) { setError('Thiết bị chưa hỗ trợ định vị.'); return; }
    if (!window.isSecureContext) { setError('Mở ứng dụng bằng HTTPS để chia sẻ vị trí trên điện thoại.'); return; }
    stop();
    const current = generation.current;
    try {
      const result = await dispatchApi.startTracking(replace);
      if (current !== generation.current) { dispatchApi.stopTracking(result.tracking_token).catch(() => {}); return; }
      token.current = result.tracking_token;
      lastSent.current = 0;
      setSharing(true);
      const onSample = async (sample) => {
        if (current !== generation.current || sending.current || Date.now() - lastSent.current < 5000) return;
        sending.current = true;
        try {
          const team = await dispatchApi.position({ tracking_token: token.current, longitude: sample.coords.longitude,
            latitude: sample.coords.latitude, accuracy_m: sample.coords.accuracy, measured_at: new Date(sample.timestamp).toISOString() });
          if (current === generation.current) { lastSent.current = Date.now(); onPositionRef.current(team); setError(''); }
        } catch (err) {
          if (current === generation.current) {
            setError(dispatchError(err));
            if ([401, 403, 409].includes(err.response?.status)) stop();
          }
        } finally { sending.current = false; }
      };
      const onError = (err) => {
        if (current !== generation.current) return;
        setError(err.code === 1 ? 'Bạn chưa cho phép truy cập vị trí.' : 'Chưa nhận được vị trí mới. Kiểm tra GPS và kết nối.');
        if (err.code === 1) stop();
      };
      const options = { enableHighAccuracy: true, maximumAge: 0, timeout: 20000 };
      watch.current = navigator.geolocation.watchPosition(onSample, onError, options);
      heartbeat.current = setInterval(() => navigator.geolocation.getCurrentPosition(onSample, onError, options), 20000);
    } catch (err) { if (current === generation.current) setError(dispatchError(err)); }
  }, [stop]);
  return { sharing, error, start, stop };
}
