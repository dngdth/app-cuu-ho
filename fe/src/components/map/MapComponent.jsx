import { useEffect, useRef, useState } from 'react';
import { Alert, Box, CircularProgress, Typography } from '@mui/material';
import 'leaflet/dist/leaflet.css';
import CustomMarker from './CustomMarker';
import { routeColors } from '../../utils/nearbyRoutes';

const TILE_URL = import.meta.env.VITE_MAP_TILE_URL || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const ATTRIBUTION = import.meta.env.VITE_MAP_ATTRIBUTION || '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>';

export default function MapComponent({ incidents, onMarkerClick, selectedIncident, route, currentPosition, focusKey = 'all' }) {
  const container = useRef(null);
  const fitted = useRef(null);
  const located = useRef(false);
  const [context, setContext] = useState(null);
  const [error, setError] = useState('');
  const [tileError, setTileError] = useState(false);
  const selectedLatitude = selectedIncident?.latitude, selectedLongitude = selectedIncident?.longitude;
  const routeSignature = route ? JSON.stringify(route) : null;

  useEffect(() => {
    if (!context || !currentPosition) return;
    const layer = context.library.featureGroup().addTo(context.map);
    context.library.circleMarker([currentPosition.latitude, currentPosition.longitude], {
      pane: 'team-location', radius: 9, color: 'white', weight: 3, fillColor: '#2563EB', fillOpacity: 1,
    }).bindTooltip('Vị trí hiện tại của đội', { permanent: true }).addTo(layer);
    context.library.circle([currentPosition.latitude, currentPosition.longitude], { pane: 'team-location', radius: currentPosition.accuracy_m || 0, weight: 1, fillOpacity: 0.08 }).addTo(layer);
    if (!located.current) {
      context.map.setView([currentPosition.latitude, currentPosition.longitude], 14, { animate: false });
      located.current = true;
    }
    return () => layer.remove();
  }, [context, currentPosition]);

  useEffect(() => {
    let cancelled = false, map, observer;
    import('leaflet').then((module) => {
      if (cancelled || !container.current) return;
      const L = module.default;
      map = L.map(container.current, { center: [16, 106.5], zoom: 5, zoomControl: false, preferCanvas: true });
      map.createPane('team-location').style.zIndex = '650';
      L.control.zoom({ position: 'topright' }).addTo(map);
      L.control.scale({ imperial: false, position: 'bottomleft' }).addTo(map);
      L.tileLayer(TILE_URL, { attribution: ATTRIBUTION, maxZoom: 19, updateWhenIdle: true }).addTo(map)
        .on('tileerror', () => { if (!cancelled) setTileError(true); });
      observer = new ResizeObserver(() => map.invalidateSize({ pan: false }));
      observer.observe(container.current);
      setContext({ map, library: L });
    }).catch(() => { if (!cancelled) setError('Chưa tải được bản đồ. Hãy tải lại trang.'); });
    return () => { cancelled = true; observer?.disconnect(); map?.remove(); };
  }, []);

  useEffect(() => {
    if (!context || fitted.current === focusKey) return;
    const valid = incidents.filter((item) => Number.isFinite(item.latitude) && Number.isFinite(item.longitude));
    if (!valid.length) return;
    context.map.fitBounds(valid.map((item) => [item.latitude, item.longitude]), { padding: [50, 50], maxZoom: 14, animate: false });
    fitted.current = focusKey;
  }, [context, incidents, focusKey]);

  useEffect(() => {
    if (context && Number.isFinite(selectedLatitude) && Number.isFinite(selectedLongitude))
      context.map.setView([selectedLatitude, selectedLongitude], 16, { animate: false });
  }, [context, selectedLatitude, selectedLongitude]);

  useEffect(() => {
    if (!context || !routeSignature) return;
    const displayedRoute = JSON.parse(routeSignature);
    const L = context.library;
    const layer = L.featureGroup().addTo(context.map);
    L.circleMarker([displayedRoute.origin.latitude, displayedRoute.origin.longitude], {
      radius: 9, color: 'white', weight: 3, fillColor: '#0F172A', fillOpacity: 1,
    }).bindTooltip('Vị trí xuất phát', { permanent: true, direction: 'top' }).addTo(layer);
    displayedRoute.destinations.forEach((destination, index) => {
      const color = routeColors[index];
      if (destination.route?.geometry) L.geoJSON(destination.route.geometry,
        { style: { color, weight: 5, opacity: 0.8 } }).addTo(layer);
      const label = document.createElement('span');
      label.textContent = String(index + 1);
      Object.assign(label.style, { display: 'grid', placeItems: 'center', width: '28px', height: '28px',
        background: color, color: 'white', borderRadius: '50%', border: '2px solid white', fontWeight: '700', boxShadow: '0 2px 6px #0005' });
      const icon = L.divIcon({ html: label, className: '', iconSize: [28, 28], iconAnchor: [14, 14] });
      const tooltip = document.createElement('span');
      tooltip.textContent = destination.title;
      L.marker([destination.latitude, destination.longitude], { icon, title: `Điểm ${index + 1}: ${destination.title}`, zIndexOffset: 2000 })
        .bindTooltip(tooltip).addTo(layer);
    });
    context.map.fitBounds(layer.getBounds(), { padding: [50, 50], maxZoom: 16, animate: false });
    return () => layer.remove();
  }, [context, routeSignature]);

  return <Box sx={{ height: '100%', width: '100%', position: 'relative', bgcolor: '#E8F0EB' }}>
    <Box ref={container} sx={{ height: '100%', width: '100%', zIndex: 0 }} role="region" aria-label="Bản đồ các yêu cầu cứu hộ" />
    {!context && !error && <Box sx={{ position: 'absolute', inset: 0, display: 'grid', placeContent: 'center', gap: 2 }}>
      <CircularProgress /><Typography>Đang tải bản đồ OpenStreetMap…</Typography>
    </Box>}
    {(error || tileError) && <Alert severity="warning" sx={{ position: 'absolute', top: 90, left: 20, right: 60, zIndex: 1 }}>
      {error || 'Chưa tải được một số ô nền bản đồ. Vị trí lưu sẵn và danh sách yêu cầu vẫn dùng được.'}
    </Alert>}
    {context && incidents.filter((item) => Number.isFinite(item.latitude) && Number.isFinite(item.longitude)).map((incident) =>
      <CustomMarker key={incident.id} incident={incident} context={context} onClick={onMarkerClick} isSelected={selectedIncident?.id === incident.id} />)}
  </Box>;
}
