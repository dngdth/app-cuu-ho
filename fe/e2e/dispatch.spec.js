import { test, expect } from '@playwright/test';

test('citizen submits, rescuer shares GPS, sees road-ranked points and completes a canonical case', async ({ page, browser }) => {
  test.setTimeout(120000);
  await page.route('https://tile.openstreetmap.org/**', (route) => route.abort());
  await page.goto('/');
  await page.getByRole('button', { name: 'Đăng ký người dân', exact: true }).click();
  let dialog = page.getByRole('dialog');
  await dialog.getByLabel(/^Họ tên/).fill('E2E Citizen');
  await dialog.getByLabel(/^Email/).fill('citizen-dispatch@example.test');
  await dialog.getByLabel(/^Mật khẩu/).fill('Citizen-test-password-2026');
  await dialog.getByRole('button', { name: 'Đăng ký và đăng nhập' }).click();
  await expect(page.getByText('E2E Citizen · Người cần cứu hộ')).toBeVisible();
  await page.getByLabel(/^Nội dung cầu cứu/).fill('E2E gia đình cô Lan có 3 người cần cứu hộ');
  await page.getByLabel(/^Người \/ hộ gia đình cần cứu/).fill('E2E gia đình cô Lan');
  await page.getByLabel('Số điện thoại liên hệ', { exact: true }).fill('0901234567');
  await page.getByLabel('Địa chỉ cần cứu hộ', { exact: true }).fill('10/82 Đào Duy Anh, Phú Xuân, Thành phố Huế');
  await page.getByLabel('Số người cần hỗ trợ', { exact: true }).fill('3');
  await page.getByLabel('Vĩ độ nơi cần cứu', { exact: true }).fill('16.461');
  await page.getByLabel('Kinh độ nơi cần cứu', { exact: true }).fill('107.581');
  await page.getByRole('button', { name: 'Gửi và đánh giá yêu cầu', exact: true }).click();
  await expect(page.getByText(/Đã tiếp nhận vào hồ sơ/)).toBeVisible();
  const own = await (await page.request.get('/api/dispatch/mine')).json();
  expect(own).toHaveLength(1);
  const caseId = own[0].case_id;
  const rescueContext = await browser.newContext({ permissions: ['geolocation'], geolocation: { longitude: 107.58, latitude: 16.46, accuracy: 10 } });
  try {
    const rescue = await rescueContext.newPage();
    const directionCalls = [], searchCalls = [];
    rescue.on('request', (request) => {
      if (request.method() === 'POST' && /\/dispatch\/cases\/\d+\/route$/.test(request.url())) directionCalls.push(request.url());
      if (request.method() === 'POST' && /\/dispatch\/searches$/.test(request.url())) searchCalls.push(request.postDataJSON());
    });
    await rescue.route('https://tile.openstreetmap.org/**', (route) => route.abort());
    await rescue.goto('http://127.0.0.1:5174');
    await rescue.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    dialog = rescue.getByRole('dialog');
    await dialog.getByLabel(/^Email/).fill('rescuer@example.test');
    await dialog.getByLabel(/^Mật khẩu/).fill('E2E-only-password-2026');
    await dialog.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await expect(rescue.getByText('E2E Rescuer · Cứu hộ')).toBeVisible();
    const auth = await (await rescue.request.get('http://127.0.0.1:5174/api/auth/me')).json();
    const headers = { 'X-CSRF-Token': auth.csrf_token };
    for (let i = 2; i <= 4; i++) {
      const response = await rescue.request.post('http://127.0.0.1:5174/api/dispatch/submissions', { headers, data: {
        idempotency_key: `e2e-route-point-${i}`, content: `E2E điểm cứu hộ khác số ${i} có 3 người`, subject: `Hộ thử ${i}`,
        location: `Số ${i} Đào Duy Anh, Huế`, coordinate: { type: 'Point', coordinates: [107.58 + i * 0.005, 16.46 + i * 0.005] },
      } });
      expect(response.status()).toBe(201);
    }
    const outside = await rescue.request.post('http://127.0.0.1:5174/api/dispatch/submissions', { headers, data: {
      idempotency_key: 'e2e-other-province', content: 'E2E yêu cầu thuộc tỉnh khác cần hỗ trợ', subject: 'Hộ Đà Nẵng',
      location: 'Hải Châu, Đà Nẵng', coordinate: { type: 'Point', coordinates: [108.2, 16.05] },
    } });
    expect(outside.status()).toBe(201);
    const board = await (await rescue.request.get('http://127.0.0.1:5174/api/dispatch/board')).json();
    for (const row of board.cases.filter((r) => r.content?.startsWith('E2E'))) {
      expect((await rescue.request.post(`http://127.0.0.1:5174/api/dispatch/cases/${row.id}/verify`, { headers, data: { note: 'Đã đối chiếu hiện trường E2E', distinct: true } })).status()).toBe(200);
    }
    await rescue.getByRole('button', { name: 'Bật vị trí trực tiếp', exact: true }).click();
    await expect(rescue.getByRole('combobox', { name: /Phạm vi tỉnh\/thành/ })).toContainText('Huế');
    expect(searchCalls).toHaveLength(0);
    expect(directionCalls).toHaveLength(0);
    await rescue.getByRole('button', { name: 'Tìm 3 điểm gần nhất theo tuyến đường', exact: true }).click();
    // Include the original unverified demo case, not only the four verified ones.
    await expect(rescue.getByText(/kiểm tra 5\/5 địa điểm/)).toBeVisible({ timeout: 60000 });
    await expect(rescue.getByText(/km theo đường đi$/)).toHaveCount(3);
    const roadCards = rescue.getByText(/km theo đường đi$/);
    const distances = await roadCards.allTextContents();
    expect(distances).toHaveLength(3);
    // Keyboard activation also verifies that map marker buttons open the case.
    await rescue.locator(`button[data-case-id="${caseId}"]`).press('Enter');
    dialog = rescue.getByRole('dialog');
    await expect(dialog.getByText(/E2E gia đình cô Lan có 3 người/).first()).toBeVisible();
    expect(directionCalls).toHaveLength(0);
    await expect(rescue.locator('[title^="Điểm 1:"]')).toHaveCount(0);
    await dialog.getByRole('button', { name: 'Đường đi', exact: true }).click();
    await expect(dialog).not.toBeVisible();
    expect(directionCalls).toHaveLength(1);
    // The map uses Leaflet's Canvas renderer; route destinations still have DOM markers.
    await expect(rescue.locator('[title^="Điểm 1:"]')).toHaveCount(1);
    await expect(rescue.locator('.leaflet-overlay-pane canvas')).not.toHaveCount(0);
    await expect(rescue.getByText(`Đường đi đến hồ sơ #${caseId}`, { exact: true })).toBeVisible();
    await rescue.screenshot({ path: 'test-results/dispatch-route.png', fullPage: true });
    await rescue.setViewportSize({ width: 390, height: 844 });
    await expect(rescue.getByRole('region', { name: 'Bản đồ các yêu cầu cứu hộ' })).toBeVisible();
    expect(await rescue.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
    await rescue.screenshot({ path: 'test-results/dispatch-mobile.png', fullPage: true });
    await rescue.setViewportSize({ width: 1440, height: 1000 });
    await rescue.getByRole('button', { name: new RegExp(`^#${caseId} ·`) }).first().click();
    dialog = rescue.getByRole('dialog');
    expect(directionCalls).toHaveLength(1);
    await dialog.getByLabel(/^Căn cứ xác minh \/ lý do thao tác/).fill('Đội nhận nhiệm vụ cứu hộ E2E');
    await dialog.getByRole('button', { name: 'Nhận xử lý', exact: true }).click();
    await expect(rescue.getByText(`Nhiệm vụ của đội · Hồ sơ #${caseId}`)).toBeVisible({ timeout: 15000 });
    for (const action of ['Đang di chuyển', 'Đã đến', 'Hoàn thành']) {
      await rescue.getByRole('button', { name: action, exact: true }).click();
      dialog = rescue.getByRole('dialog');
      await dialog.getByLabel('Kết quả / lý do').fill(`E2E cập nhật ${action}`);
      if (action === 'Hoàn thành') await dialog.getByLabel('Số người đã hỗ trợ trong nhiệm vụ').fill('3');
      await dialog.getByRole('button', { name: 'Xác nhận cập nhật' }).click();
      await expect(dialog).not.toBeVisible();
    }
    await expect(page.getByText(/Đã giải quyết/)).toBeVisible({ timeout: 15000 });
    await rescue.getByRole('combobox', { name: /Phạm vi tỉnh\/thành/ }).click();
    await rescue.getByRole('option', { name: /^Đà Nẵng \(/ }).click();
    await expect(rescue.getByText('Có 1 địa điểm trong Đà Nẵng để so sánh.')).toBeVisible();
    expect(searchCalls).toHaveLength(1);
    await rescue.getByRole('button', { name: 'Tìm 3 điểm gần nhất theo tuyến đường', exact: true }).click();
    await expect(rescue.getByText(/kiểm tra 1\/1 địa điểm/)).toBeVisible({ timeout: 30000 });
    await expect(rescue.getByText(/km theo đường đi$/)).toHaveCount(1);
    await expect(rescue.getByText('Phạm vi: Đà Nẵng', { exact: true })).toBeVisible();
    await rescue.screenshot({ path: 'test-results/dispatch-workspace.png', fullPage: true });
  } finally { await rescueContext.close(); }
});
