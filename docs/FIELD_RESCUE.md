# Luồng người dân và cứu hộ trực tiếp

## Sử dụng

1. Người dân chọn **Đăng ký người dân** ở trang đầu. Tài khoản tự đăng ký luôn có quyền `citizen`.
2. Quản trị đăng nhập, mở **Tài khoản**, tạo tài khoản quyền **Cứu hộ** (`rescuer`). Mỗi tài khoản cứu hộ được tạo một đội khi mở bảng cứu hộ lần đầu. Quản trị có thể ghép nhiều thành viên vào cùng đội trong quản lý tài khoản; các đội phải không có nhiệm vụ đang hoạt động khi đổi thành viên.
3. Người dân gửi nội dung và người/hộ gia đình cần cứu. Có thể bổ sung điện thoại, địa chỉ, số người và tọa độ. Vị trí điện thoại chỉ được dùng làm địa điểm cần cứu khi người gửi chủ động chọn nút tương ứng. Hồ sơ có tách thông tin local và dự đoán từ ba model hiện có.
4. Cứu hộ mở **Thông tin / xử lý**, kiểm tra bài nguồn, địa chỉ, liên hệ và dấu hiệu trùng. Chọn gộp vào hồ sơ đã có hoặc xác nhận đây là trường hợp riêng; ghi căn cứ. Xác minh đưa hồ sơ sang `pending`.
5. Bật **Vị trí trực tiếp**, cấp quyền vị trí trên điện thoại. Khi triển khai ngoài localhost cần HTTPS. Một đội sử dụng một thiết bị chia sẻ vị trí; **Thay thiết bị vị trí** vô hiệu nguồn cũ. Ứng dụng hiển thị thời gian/sai số, đánh dấu cũ sau 90 giây, từ chối xếp hạng nếu sai số vượt 250 m. GPS gửi tối đa mỗi 5 giây, lấy lại mẫu mỗi 20 giây khi đang mở ứng dụng. Trình duyệt/điện thoại có thể dừng cập nhật khi chạy nền; chưa cam kết theo dõi khi khóa màn hình.
6. Chọn **Phạm vi tỉnh/thành** rồi bấm **Tìm 3 điểm gần nhất theo tuyến đường**. Khi có GPS mới, ứng dụng thử nhận diện tỉnh một lần bằng Geoapify Reverse Geocoding; có thể chọn lại thủ công hoặc bấm **Xác định tỉnh theo GPS**. Giao diện hiển thị số địa điểm có tọa độ đủ điều kiện trong tỉnh trước khi tìm. Nếu nhận diện thất bại hoặc chưa chọn tỉnh, hệ thống không tự tìm trên toàn quốc. Cần `GEOAPIFY_API_KEY` và `GEOCODING_ENABLED=true`. Worker tính tuyến `drive`, `type=short`, đơn vị mét, cho **toàn bộ địa điểm đủ điều kiện trong tỉnh đã chọn tại lúc bắt đầu**; xếp ba điểm theo độ dài tuyến, không theo thời gian hay đường chim bay. Các trường hợp ở đúng cùng tọa độ nằm trong một thẻ địa điểm, vẫn giữ hồ sơ riêng.
7. Bấm điểm trên bản đồ hoặc thẻ hồ sơ để mở thông tin. Bấm **Đường đi** để tìm tuyến ngắn nhất từ vị trí hiện tại của đội, sau đó bản đồ vẽ tuyến và hiển thị km/thời gian dự kiến. Mở hồ sơ không gọi tìm đường, không yêu cầu ghi căn cứ chỉ để xem tuyến. Nếu đã hết quota hoặc thiếu tọa độ/GPS, hiển thị lỗi rõ và không vẽ đoạn thẳng thay thế. Tuyến là đường bộ; chưa phản ánh đường bị ngập/chặn hay đường đi của xuồng.
8. Nhận xử lý → đang di chuyển → đã đến → hoàn thành. Khi hỗ trợ một phần, chọn **Còn người cần hỗ trợ**, ghi số người và nhu cầu còn lại; hồ sơ trở về chờ xử lý. Số người đã hỗ trợ là số của nhiệm vụ hiện tại. Hồ sơ có số người đã biết chỉ được hoàn thành khi tổng kết quả các nhiệm vụ đạt số đó.

Quản trị/vận hành mặc định mở bảng cứu hộ; nút **Dữ liệu và quản trị** mở màn hình dữ liệu cũ, nút **Bảng cứu hộ trực tiếp** quay về luồng mới. Khách chưa đăng nhập và người dân không truy cập API chứa toàn bộ nội dung/liên hệ của các hộ khác. Người dân chỉ thấy bài do chính họ gửi và kết quả xử lý của hồ sơ liên quan.

## Hồ sơ chung và chống xử lý lại

- `rescue_request` tiếp tục là hồ sơ chính. `rescue_case` thêm thông tin nhận diện, dấu hiệu nghi trùng và liên kết gộp.
- `case_submission` giữ từng bài gốc, người gửi, thời gian và mã gửi duy nhất. Gửi lại đúng mã/nội dung trả cùng kết quả; dùng mã cũ cho nội dung khác bị từ chối.
- Chỉ liên kết tự động khi cùng người/hộ được nêu tên, cùng một số điện thoại đã chuẩn hóa và cùng địa chỉ chuẩn hóa, đồng thời hồ sơ không còn nghi trùng. Địa chỉ/số điện thoại hoặc vị trí gần nhau riêng lẻ chỉ tạo cờ đối chiếu; không tự xóa hay kết luận cùng hộ.
- Hồ sơ đã kết thúc gặp bài mới khớp danh tính yêu cầu người gửi xác nhận **đăng lại** hoặc **tình huống mới**. Đăng lại giữ kết quả đã hoàn tất; tình huống mới cần ghi chú và xác minh riêng.
- Gộp giữ bài gốc và lịch sử. Mọi bài được liên kết đọc trạng thái từ hồ sơ chính; hồ sơ đã gộp không xuất hiện như điểm chờ mới. Quản trị có thể sửa gộp nhầm bằng `POST /dispatch/cases/{source_id}/unmerge` với `{"note":"căn cứ tách lại"}`. Hồ sơ tách lại cần được đối chiếu trước khi nhận việc.
- Nhận việc khóa hồ sơ/đội trong giao dịch; unique index PostgreSQL chặn nhiều nhiệm vụ hoạt động cho một hồ sơ hoặc một đội. Thành viên đội khác không cập nhật nhiệm vụ này. Thay đổi trạng thái qua màn hình cũ cũng bị chặn khi đang có nhiệm vụ.

## Cập nhật và hạn mức

Vị trí đội cập nhật từ GPS khi mở ứng dụng. Danh sách hồ sơ và kết quả người dân được tải lại mỗi 5 giây; tiến độ tìm tuyến mỗi 3 giây. Chưa triển khai push nền.

Tìm tuyến chạy bằng `processing_job.kind=routes`, giữ tiến độ/retry và cache/quota PostgreSQL hiện có. Lọc tỉnh ngay trong bước lấy ứng viên trước khi gọi Routing API. Tỉnh của hồ sơ lấy theo region gốc (bao gồm phường/xã con), hoặc tên tỉnh rõ trong địa chỉ khi thiếu region; hồ sơ chưa rõ tỉnh được đếm riêng và không tự đưa vào một tỉnh. Chuẩn hóa các tên cũ đang được dự án hỗ trợ: Thừa Thiên Huế → Huế, Quảng Nam → Đà Nẵng. Danh mục vẫn giữ tên nguồn lịch sử khác; chưa có dữ liệu polygon ranh giới địa phương để tự kiểm chứng tỉnh của từng tọa độ.

So sánh các hồ sơ có tọa độ đang chờ hỗ trợ trong tỉnh đã chọn, gồm cả chưa xác minh; loại hồ sơ nghi trùng, đã gộp, đã kết thúc hoặc đang có đội xử lý. Bài chưa xác minh được gắn nhãn rõ và cần đối chiếu trước khi nhận việc. Worker xử lý điểm gần về địa lý trước để có kết quả tạm thời sớm, nhưng xếp hạng cuối cùng luôn theo `distance_m` của tuyến đường.

GPS tiếp tục cập nhật trực tiếp, nhưng chỉ tìm/xếp hạng khi người dùng bấm nút; không tự tìm lần đầu hoặc định kỳ. Tra tỉnh theo GPS dùng ngân sách **geocoding**, không dùng ngân sách **routing**; kết quả tỉnh được cache theo đội tối đa 10 phút khi cách điểm đã tra dưới 1 km. Cần đối chiếu/chọn lại thủ công khi gần ranh giới hoặc tên tỉnh chưa khớp dữ liệu nguồn.

Bấm tìm lại trong 60 giây chỉ dùng lại lượt gần nhất nếu vẫn cùng đội, cùng tỉnh, điểm xuất phát cách nhau dưới 50 m và tập địa điểm không đổi. Đổi tỉnh hủy lượt đang chạy ở tỉnh cũ; các tác vụ cũ không có phạm vi tỉnh bị hủy trước khi gọi routing. Kết quả ghi rõ tỉnh và vị trí/thời điểm xuất phát của lượt tính. Nút **Đường đi** luôn lấy vị trí đội mới nhất ở backend; cache tuyến hiện có được dùng lại nếu đầu vào trùng.

Nếu còn đang tính, có điểm không có tuyến, xuất hiện địa điểm mới chưa được tính hoặc chạm quota, kết quả được ghi là **tạm thời/chưa đầy đủ**. Không dùng đoạn thẳng làm tuyến thay thế, không khẳng định đã tìm đủ ba điểm gần nhất khi chưa so sánh đủ. Có thể tìm lại sau khi cấu hình/hạn mức được xử lý. Hồ sơ vừa bị đội khác nhận hoặc hoàn tất được loại khỏi kết quả khi tải lại.

Giới hạn mặc định hiện tại là 50 lượt routing/ngày và 1.000/tháng; cần cân đối khi có nhiều điểm. API key ở backend, không đặt trong `VITE_*`.

## Database và kiểm thử

Migration thêm: `20261128_dispatch`, sau `20261122_operations`. Chỉ thêm năm bảng và các index; không chạy lại migration reset cũ. Cơ chế `create_all` hiện có khi khởi động cũng tạo được các bảng mới. Hồ sơ cũ được thêm metadata khi mở bảng cứu hộ, không thay nội dung/dự đoán lịch sử.

```powershell
uv run python -m pytest test/test_dispatch_scope.py test/test_dispatch.py test/test_dispatch_concurrency.py -q
cd fe
npm run lint
npm test
cd ..
uv run python scripts/run_e2e.py
```

Backend tests dùng schema tạm; bài tranh chấp nhận việc dùng hai kết nối PostgreSQL riêng. E2E dùng tài khoản/schema riêng, GPS Playwright và tuyến đường mô phỏng có đoạn rẽ; không xác nhận Geoapify hay GPS điện thoại ngoài thực tế. `E2E_ROUTE_FIXTURE` chỉ được đọc trong server kiểm thử `test/e2e_server.py`, không có hiệu lực trên `main.py`.
