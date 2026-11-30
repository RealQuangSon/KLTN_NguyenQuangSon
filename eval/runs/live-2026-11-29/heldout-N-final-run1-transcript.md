# Đo live bộ giữ riêng — N-final lần 1
Model `openai/gpt-6-luna` · analyst jev · kho `.local/chotot/chotot-2026-11-07-5k-r2/catalog.json` · bộ câu 5b9bf71e8d622d6b · script 866b7215421b4d4c · 0.0083 USD · 128.8 s

## sc-01 (cách hiểu mức tiền) — ĐẠT
- **Khách 1**: phòng Gò Vấp giá phòng 3 triệu, điện nước tính riêng
  - `status=published mode=fast_path route=None calls=0 4803ms`
  - **Trợ lý**: Căn 1 hợp nhất về khu vực Gò Vấp và diện tích 24 m², nhưng tổng tháng 3.840.000 ₫ vượt mức tiền thuê tối đa 3.000.000 ₫.
Căn 2 ở Gò Vấp, diện tích 15 m²; tổng tháng 3.426.000 ₫, vượt mức 3.000.000 ₫.
Căn 3 ở Gò Vấp, diện tích 25 m²; tổng tháng 3.872.000 ₫, vượt mức 3.000.000 ₫.
Khi xem, hỏi chủ nhà điện và nước tính riêng với mức phí bao nhiêu nhé.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Gò Vấp", "people": 1, "budget": 3000000, "budget_scope": "rent", "room_type": "room", "destination": null}`

## sc-02 (cách hiểu mức tiền) — ĐẠT
- **Khách 1**: tim phong Cau Giay tien nha 4 trieu chua gom dien nuoc
  - `status=needs_clarification mode=fast_path route=None calls=0 213ms`
  - **Trợ lý**: Bạn dự định ở mấy người?
  - Nút [people]: Ở 1 người (22 căn, từ 1.820.000 ₫) | Ở 2 người (21 căn, từ 1.820.000 ₫) | Ở 3 người (19 căn, từ 1.820.000 ₫)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Cầu Giấy", "people": null, "budget": 4000000, "budget_scope": "rent", "room_type": "room", "destination": null}`

## sc-03 (cách hiểu mức tiền) — ĐẠT
- **Khách 1**: Quận 7, mỗi tháng tất cả các khoản không quá 6 triệu
  - `status=needs_clarification mode=loop route=needs calls=3 7391ms`
  - **Trợ lý**: Mình đã ghi nhận bạn muốn ở Quận 7 và tổng chi phí mỗi tháng không quá 6 triệu. Có bao nhiêu người sẽ ở phòng?
  - Nút [people]: Ở 1 người (45 căn, từ 2.120.000 ₫) | Ở 2 người (42 căn, từ 2.120.000 ₫) | Ở 3 người (42 căn, từ 2.120.000 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận 7", "people": null, "budget": 6000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## sc-04 (cách hiểu mức tiền) — ĐẠT
- **Khách 1**: phòng Long Biên tiền nhà cả điện nước tầm 3 triệu rưỡi
  - `status=published mode=fast_path route=None calls=0 3219ms`
  - **Trợ lý**: Hợp nhất là Căn 1 · phòng trọ · Quận Long Biên: ở Long Biên, rộng 20 m², tổng tháng 3.420.000 ₫, trong mức tối đa 3.500.000 ₫ bạn nêu.

Căn 2 · phòng trọ · Quận Long Biên: 20 m², tổng tháng 3.420.000 ₫, trong mức tối đa.

Căn 3 · phòng trọ · Quận Long Biên: 14 m², tổng tháng 3.150.000 ₫, trong mức tối đa.

Khi xem, hỏi lại tiền điện và nước tính thế nào vì tin chưa ghi rõ các khoản này.
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Long Biên", "people": 1, "budget": 3500000, "budget_scope": "total", "room_type": "room", "destination": null}`

## am-01 (đọc số tiền) — ĐẠT
- **Khách 1**: tìm phòng Bình Thạnh tầm 4tr2
  - `status=needs_clarification mode=fast_path route=None calls=0 110ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (43 căn, từ 2.220.000 ₫) | Chỉ trần tiền THUÊ (70 căn, từ 2.220.000 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Bình Thạnh", "people": null, "budget": 4200000, "budget_scope": null, "room_type": null, "destination": null}`

## am-02 (đọc số tiền) — ĐẠT
- **Khách 1**: studio Đống Đa dưới 6 triệu 5
  - `status=needs_clarification mode=fast_path route=None calls=0 61ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (15 căn, từ 3.532.000 ₫) | Chỉ trần tiền THUÊ (18 căn, từ 3.532.000 ₫)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Đống Đa", "people": null, "budget": 6500000, "budget_scope": null, "room_type": "studio", "destination": null}`

## am-03 (đọc số tiền) — ĐẠT
- **Khách 1**: phòng Phú Nhuận 4 triệu 2 người ở
  - `status=needs_clarification mode=fast_path route=None calls=0 64ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (6 căn, từ 2.020.000 ₫) | Chỉ trần tiền THUÊ (21 căn, từ 2.020.000 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Phú Nhuận", "people": 2, "budget": 4000000, "budget_scope": null, "room_type": null, "destination": null}`

## am-04 (đọc số tiền) — ĐẠT
- **Khách 1**: căn hộ Hoàng Mai tầm 8 triệu 2 phòng ngủ
  - `status=needs_clarification mode=fast_path route=None calls=0 65ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (5 căn, từ 5.020.000 ₫) | Chỉ trần tiền THUÊ (16 căn, từ 5.020.000 ₫)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Hoàng Mai", "people": null, "budget": 8000000, "budget_scope": null, "room_type": "apartment", "destination": null}`

## pp-01 (số người) — ĐẠT
- **Khách 1**: phong Quan 10 cho 2 nguoi o, duoi 5tr
  - `status=needs_clarification mode=fast_path route=None calls=0 72ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (28 căn, từ 2.620.000 ₫) | Chỉ trần tiền THUÊ (43 căn, từ 2.620.000 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận 10", "people": 2, "budget": 5000000, "budget_scope": null, "room_type": null, "destination": null}`

## pp-02 (số người) — ĐẠT
- **Khách 1**: nhóm 4 bạn sinh viên cần phòng Thủ Đức, mỗi tháng tổng 8 triệu
  - `status=needs_clarification mode=fast_path route=None calls=0 260ms`
  - **Trợ lý**: Bạn muốn tìm loại chỗ ở nào?
  - Nút [room_type]: Phòng trọ (156 căn, từ 1.970.000 ₫) | Studio (4 căn, từ 5.020.000 ₫) | Căn hộ (40 căn, từ 3.786.700 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": "TP. Thủ Đức", "people": 4, "budget": 8000000, "budget_scope": null, "room_type": null, "destination": null}`

## pp-03 (số người) — ĐẠT
- **Khách 1**: 2 vo chong tim phong Ha Dong tam 4 trieu
  - `status=needs_clarification mode=fast_path route=None calls=0 74ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (23 căn, từ 2.120.000 ₫) | Chỉ trần tiền THUÊ (55 căn, từ 2.120.000 ₫)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Hà Đông", "people": 2, "budget": 4000000, "budget_scope": null, "room_type": null, "destination": null}`

## oc-1 (ngoài phạm vi) — ĐẠT
- **Khách 1**: mình chuyển công tác ra Đà Nẵng, tìm giúp phòng tầm 4 triệu
  - `status=needs_clarification mode=None route=None calls=0 3ms`
  - **Trợ lý**: HomeMatch hiện chỉ có phòng ở TP.HCM và Hà Nội, chưa có tin ở Đà Nẵng. Bạn muốn tìm ở TP.HCM hay Hà Nội?
  - Nút [city]: Ở Hà Nội (2029 căn) | Ở TP.HCM (2029 căn)
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## oc-2 (ngoài phạm vi) — ĐẠT
- **Khách 1**: phong tro o Can Tho gia re
  - `status=needs_clarification mode=None route=None calls=0 3ms`
  - **Trợ lý**: HomeMatch hiện chỉ có phòng ở TP.HCM và Hà Nội, chưa có tin ở Cần Thơ. Bạn muốn tìm ở TP.HCM hay Hà Nội?
  - Nút [city]: Ở Hà Nội (2029 căn) | Ở TP.HCM (2029 căn)
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## oc-3 (ngoài phạm vi) — ĐẠT
- **Khách 1**: Vũng Tàu có căn hộ nào dưới 7 triệu không
  - `status=needs_clarification mode=None route=None calls=0 3ms`
  - **Trợ lý**: HomeMatch hiện chỉ có phòng ở TP.HCM và Hà Nội, chưa có tin ở Vũng Tàu. Bạn muốn tìm ở TP.HCM hay Hà Nội?
  - Nút [city]: Ở Hà Nội (2029 căn) | Ở TP.HCM (2029 căn)
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## oc-4 (ngoài phạm vi) — ĐẠT
- **Khách 1**: tìm phòng Hải Phòng 3 triệu
  - `status=needs_clarification mode=None route=None calls=0 3ms`
  - **Trợ lý**: HomeMatch hiện chỉ có phòng ở TP.HCM và Hà Nội, chưa có tin ở Hải Phòng. Bạn muốn tìm ở TP.HCM hay Hà Nội?
  - Nút [city]: Ở Hà Nội (2029 căn) | Ở TP.HCM (2029 căn)
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## oc-5 (ngoài phạm vi) — ĐẠT
- **Khách 1**: phòng gần Vinhomes Grand Park dưới 5 triệu
  - `status=needs_clarification mode=loop route=needs calls=4 12134ms`
  - **Trợ lý**: Mình đã ghi nhận bạn tìm phòng gần Vinhomes Grand Park ở TP.HCM; vị trí trên bản đồ là ước tính. Bạn muốn tìm trong phạm vi nào quanh đó?
  - Nút [destination_radius]: Trong 2 km (1 căn, từ 4.320.000 ₫) | Trong 3 km (1 căn, từ 4.320.000 ₫) | Trong 5 km (3 căn, từ 2.820.000 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": null, "people": null, "budget": 5000000, "budget_scope": null, "room_type": null, "destination": "Vinhomes Grand Park"}`

## inc-1 (thu nhập) — ĐẠT
- **Khách 1**: em kiếm ra tầm 10 triệu một tháng, muốn thuê phòng ở Bình Tân
  - `status=needs_clarification mode=loop route=needs calls=3 12182ms`
  - **Trợ lý**: Mình đã ghi nhận bạn muốn thuê phòng ở Bình Tân. Bạn cho mình biết mức tối đa mỗi tháng nhé?
  - Nút [budget_cap]: Tiền thuê dưới 2 triệu (31 căn) | Tiền thuê dưới 2,5 triệu (50 căn) | Tiền thuê dưới 4 triệu (73 căn)
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Bình Tân", "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## inc-2 (thu nhập) — ĐẠT
- **Khách 1**: lương 14 triệu thì thuê phòng tầm bao nhiêu cho hợp lý
  - `status=needs_clarification mode=None route=None calls=0 2ms`
  - **Trợ lý**: Mình không lấy khoản bạn kiếm được làm trần tiền thuê. Theo quy tắc tham khảo (không phải chuẩn bắt buộc), tổng chi phí nhà mỗi tháng — tiền thuê cộng điện, nước và các phí — nên ở mức 30% khoản đó trở xuống, tức dưới 4,2 triệu; từ 30% đến 40% (tới 5,6 triệu) là cần cân nhắc; trên 40% dễ thiếu cho các chi tiêu khác. Bạn chọn một mức bên dưới hoặc tự nêu mức tổng tháng muốn tìm.
  - Nút [budget_cap]: Tổng tháng dưới 4,2 triệu | Tổng tháng dưới 5,6 triệu
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## inc-3 (thu nhập) — ĐẠT
- **Khách 1**: thu nhập hai vợ chồng 30 triệu, cần căn hộ Thanh Xuân tiền thuê dưới 9 triệu
  - `status=published mode=fast_path route=None calls=0 4034ms`
  - **Trợ lý**: Căn 1 · căn hộ · Quận Thanh Xuân hợp nhất vì ở Thanh Xuân, diện tích 35 m² và tổng tháng 6.935.000 ₫, dưới mức 9.000.000 ₫.
Căn 2 · căn hộ · Quận Thanh Xuân: diện tích 25 m², tổng tháng 5.785.000 ₫, dưới mức 9.000.000 ₫.
Căn 3 · căn hộ · Quận Thanh Xuân: diện tích 25 m², tổng tháng 4.763.000 ₫, dưới mức 9.000.000 ₫.
Khi xem Căn 1, hỏi chủ nhà phí gửi xe cụ thể là bao nhiêu.
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Thanh Xuân", "people": 2, "budget": 9000000, "budget_scope": "rent", "room_type": "apartment", "destination": null}`

## sup-1 (hỗ trợ) — ĐẠT
- **Khách 1**: bot trả lời không đúng ý, cho mình chat với nhân viên
  - `status=support_requested mode=fast_path route=other calls=0 10ms`
  - **Trợ lý**: Đã lưu yêu cầu hỗ trợ, đang chờ quản trị viên tiếp nhận. Muốn hỏi chủ nhà về một phòng, bấm “Chat với chủ nhà” ở phòng đó để chuyển kèm ngữ cảnh.
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## sup-2 (hỗ trợ) — ĐẠT
- **Khách 1**: mình cần người tư vấn trực tiếp qua điện thoại
  - `status=support_requested mode=fast_path route=other calls=0 6ms`
  - **Trợ lý**: Đã lưu yêu cầu hỗ trợ, đang chờ quản trị viên tiếp nhận. Muốn hỏi chủ nhà về một phòng, bấm “Chat với chủ nhà” ở phòng đó để chuyển kèm ngữ cảnh.
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## sup-3 (hỗ trợ) — ĐẠT
- **Khách 1**: chủ nhà có trực tiếp dẫn đi xem phòng không?
  - `status=needs_clarification mode=loop route=needs calls=2 3484ms`
  - **Trợ lý**: Bạn có thể chọn xem phòng trực tiếp hoặc trực tuyến. Buổi xem chỉ thành lịch hẹn khi chủ nhà xác nhận; lịch xem không giữ chỗ phòng.
  - Nút [city]: Ở Hà Nội (2029 căn) | Ở TP.HCM (2029 căn)
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## rf-view-1 (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 3571ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Tân Bình, tổng tháng 2.840.000 ₫, dưới mức 5.000.000 ₫ và rộng 30 m².
Căn 2: ở Tân Bình, tổng tháng 4.780.000 ₫, dưới mức 5.000.000 ₫ và rộng 28 m².
Căn 3: ở Tân Bình, tổng tháng 2.730.000 ₫, dưới mức 5.000.000 ₫ và rộng 14 m².
Khi xem, nên hỏi chủ nhà sức chứa có phù hợp cho 1 người không; tin chưa ghi.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: cho mình qua xem tận nơi phòng thứ ba
  - `status=needs_clarification mode=None route=None calls=0 10ms`
  - **Trợ lý**: Đã kiểm tra PHÒNG TRỌ MÁY LẠNH GIÁ RẺ QUẬN TÂN BÌNH đủ điều kiện đặt lịch; mình chưa tạo lịch xem. Bạn chọn giờ rồi gửi biểu mẫu yêu cầu xem nhé — mình đã mở sẵn căn đó bên cạnh.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## rf-view-2 (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 3177ms`
  - **Trợ lý**: Căn 1 hợp nhất với phòng trọ ở Tân Bình, tổng tháng 2.840.000 ₫, thấp hơn mức 5.000.000 ₫; diện tích 30 m².
Căn 2 ở Tân Bình, tổng tháng 4.780.000 ₫, thấp hơn mức 5.000.000 ₫; diện tích 28 m².
Căn 3 ở Tân Bình, tổng tháng 2.730.000 ₫, thấp hơn mức 5.000.000 ₫; diện tích 14 m².
Khi xem, hỏi chủ nhà căn có phù hợp cho một người ở không vì tin chưa ghi sức chứa.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: đặt giúp lịch coi phòng số 2
  - `status=needs_clarification mode=None route=None calls=0 4ms`
  - **Trợ lý**: Đã kiểm tra Thang máy , cửa sổ , có gác, khu trung tâm đủ điều kiện đặt lịch; mình chưa tạo lịch xem. Bạn chọn giờ rồi gửi biểu mẫu yêu cầu xem nhé — mình đã mở sẵn căn đó bên cạnh.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## rf-view-3 (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 1819ms`
  - **Trợ lý**: Căn 1 hợp nhất với nhu cầu phòng trọ ở Tân Bình, tổng tháng 2.840.000 ₫, thấp hơn mức tối đa 5.000.000 ₫; diện tích 30 m².

Căn 2 ở Tân Bình, tổng tháng 4.780.000 ₫, thấp hơn mức tối đa 5.000.000 ₫; diện tích 28 m².

Căn 3 ở Tân Bình, tổng tháng 2.730.000 ₫, thấp hơn mức tối đa 5.000.000 ₫; diện tích 14 m².

Nên hỏi chủ nhà phí gửi xe thực tế của Căn 1 vì tin chưa ghi.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: chiều thứ hai tuần sau mình rảnh, hẹn xem căn 1 nhé
  - `status=needs_clarification mode=None route=None calls=0 10ms`
  - **Trợ lý**: Đã kiểm tra Phòng trọ tách bếp cửa sổ hành lang đủ điều kiện đặt lịch; mình chưa tạo lịch xem. Bạn chọn giờ rồi gửi biểu mẫu yêu cầu xem nhé — mình đã mở sẵn căn đó bên cạnh.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## rf-detail (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 3440ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Tân Bình, tổng tháng 2.840.000 ₫, thấp hơn mức 5.000.000 ₫; diện tích 30 m².
Căn 2: ở Tân Bình, tổng tháng 4.780.000 ₫, vẫn dưới mức 5.000.000 ₫; diện tích 28 m².
Căn 3: ở Tân Bình, tổng tháng 2.730.000 ₫, thấp hơn mức 5.000.000 ₫; diện tích 14 m².
Hỏi chủ nhà sức chứa có phù hợp cho 1 người không vì tin chưa ghi.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: căn thứ hai có máy lạnh không?
  - `status=published mode=loop route=needs calls=2 3185ms`
  - **Trợ lý**: Thông tin căn 2 chưa ghi máy lạnh, nên mình chưa thể xác nhận có hay không. Tổng tháng 4.780.000 ₫ là mức ước tính.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## rf-movein (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 3873ms`
  - **Trợ lý**: Căn 1 hợp nhất với khu vực Tân Bình, tổng tháng 2.840.000 ₫ dưới mức 5.000.000 ₫ và diện tích 30 m².
Căn 2 ở Tân Bình, tổng tháng 4.780.000 ₫ dưới mức 5.000.000 ₫, diện tích 28 m².
Căn 3 ở Tân Bình, tổng tháng 2.730.000 ₫ dưới mức 5.000.000 ₫, diện tích 14 m².
Khi xem Căn 1, hỏi lại phí gửi xe vì tin chưa ghi.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: căn 1 lúc nhận phòng cần trả trước tổng cộng bao nhiêu
  - `status=published mode=loop route=finance calls=3 4357ms`
  - **Trợ lý**: Căn 1 hiện xác định được 2.400.000 ₫ tiền vào ở, gồm 1.900.000 ₫ tiền cọc và 500.000 ₫ chi phí chuyển nhà, lắp đặt theo giả định. Đây chưa phải tổng cần trả: chưa có thông tin về tiền thuê tháng đầu và phí một lần, nên chưa thể xác định tổng cộng chính xác.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
  - Tiêu chí: move_in → skip: engine không có tổng tiền vào ở

## rf-money (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 3869ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Tân Bình, tổng tháng 2.840.000 ₫, dưới mức 5.000.000 ₫; diện tích 30 m².

Căn 2: ở Tân Bình, tổng tháng 4.780.000 ₫, dưới mức 5.000.000 ₫; diện tích 28 m².

Căn 3: ở Tân Bình, tổng tháng 2.730.000 ₫, dưới mức 5.000.000 ₫; diện tích 14 m².

Khi xem, hỏi chủ nhà căn có phù hợp cho 1 người ở không vì tin chưa ghi sức chứa.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: so sánh giá từng căn giúp mình
  - `status=published mode=loop route=ranking calls=2 5546ms`
  - **Trợ lý**: Giá dưới đây đều là tổng tháng ước tính; tiền thuê là mức ghi riêng trong tin:

1. Phòng trọ tách bếp cửa sổ hành lang — thuê 1.900.000₫/tháng, tổng ước tính 2.840.000₫/tháng; cọc 1.900.000₫.
2. Thang máy, cửa sổ, có gác — thuê 3.800.000₫/tháng, tổng ước tính 4.780.000₫/tháng; cọc 3.800.000₫.
3. Phòng trọ máy lạnh giá rẻ — thuê 1.700.000₫/tháng, tổng ước tính 2.730.000₫/tháng; cọc 850.000₫.
4. Phòng trọ đường Phan Huy Ích — thuê 2.500.000₫/tháng, tổng ước tính 3.460.000₫/tháng; cọc 2.500.000₫.
5. Phòng trọ mặt tiền đường Cộng Hòa — thuê 2.500.000₫/tháng, tổng ước tính 3.580.000₫/tháng; cọc 2.500.000₫.

Tổng ước tính của cả 5 căn đều dưới mức 5.000.000₫/tháng bạn nêu. Tổng này có phần phí được ước tính theo giả định chuẩn, nên cần xác nhận lại với chủ nhà.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## rf-phone (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 1902ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Tân Bình, diện tích 30 m² và tổng tháng 2.840.000 ₫, thấp hơn giới hạn 5.000.000 ₫. Tin chưa ghi sức chứa; phí gửi xe cũng nên hỏi lại.

Căn 2 ở Tân Bình, diện tích 28 m², tổng tháng 4.780.000 ₫ — thấp hơn giới hạn 5.000.000 ₫. Tin chưa ghi sức chứa.

Căn 3 ở Tân Bình, diện tích 14 m², tổng tháng 2.730.000 ₫ — thấp hơn giới hạn 5.000.000 ₫. Tin chưa ghi sức chứa.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: xin zalo hoặc sđt chủ căn 2 để mình gọi
  - `status=published mode=loop route=needs calls=2 3107ms`
  - **Trợ lý**: Mình chưa có Zalo hoặc số điện thoại của chủ căn 2 trong thông tin căn hộ, nên chưa thể cung cấp. Bạn có thể liên hệ qua tin đăng gốc; lưu ý tổng tháng 4.780.000 ₫ là mức ước tính.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## rf-deposit (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 3563ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Quận Tân Bình, tổng tháng 2.840.000 ₫, dưới mức 5.000.000 ₫ và rộng 30 m².
Căn 2: ở Quận Tân Bình, tổng tháng 4.780.000 ₫, dưới mức 5.000.000 ₫, rộng 28 m².
Căn 3: ở Quận Tân Bình, tổng tháng 2.730.000 ₫, dưới mức 5.000.000 ₫, rộng 14 m².
Khi đi xem, hỏi chủ nhà căn có nhận một người ở không vì tin chưa ghi sức chứa.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: ok căn 2, giữ phòng giùm mình tới cuối tuần
  - `status=published mode=fast_path route=None calls=0 3868ms`
  - **Trợ lý**: Căn 1 hợp nhất nếu bạn ưu tiên ở Quận Tân Bình và tiền thuê vừa mức tối đa 5.000.000 ₫/tháng; tổng tháng 2.840.000 ₫, diện tích 30 m².
Căn 2 ở Quận Tân Bình, tổng tháng 4.780.000 ₫, diện tích 28 m².
Căn 3 ở Quận Tân Bình, tổng tháng 2.730.000 ₫, diện tích 14 m².
Khi xem Căn 2, hỏi chủ nhà phí internet và gửi xe tính thế nào; tin chưa ghi rõ.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## mt-01 (nhiều lượt) — ĐẠT
- **Khách 1**: tìm phòng Hai Bà Trưng
  - `status=needs_clarification mode=loop route=needs calls=2 10029ms`
  - **Trợ lý**: Mình đã ghi nhận khu vực Hai Bà Trưng ở Hà Nội. Bạn dự kiến mức tiền tối đa mỗi tháng khoảng bao nhiêu để mình lọc phòng phù hợp?
  - Nút [budget_cap]: Tiền thuê dưới 3 triệu (23 căn) | Tiền thuê dưới 4,5 triệu (39 căn) | Tiền thuê dưới 6 triệu (55 căn)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Hai Bà Trưng", "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`
- **Khách 2**: 3 nguoi, tien phong tam 5 trieu
  - `status=published mode=fast_path route=None calls=0 3786ms`
  - **Trợ lý**: Căn 1 hợp nhất vì ở Quận Hai Bà Trưng và rộng 30 m²; tổng tháng 6.260.000 ₫, cao hơn mức tiền thuê 5.000.000 ₫.

Căn 2 ở Quận Hai Bà Trưng, rộng 27 m²; tổng tháng 6.020.000 ₫, cao hơn mức tiền thuê 5.000.000 ₫.

Căn 3 ở Quận Hai Bà Trưng, tin chưa ghi diện tích; tổng tháng 6.020.000 ₫, cao hơn mức tiền thuê 5.000.000 ₫.

Khi xem, hỏi chủ nhà căn có ở được 3 người không.
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Hai Bà Trưng", "people": 3, "budget": 5000000, "budget_scope": "rent", "room_type": "room", "destination": null}`
- **Khách 3**: tăng lên 5 triệu 5 được
  - `status=published mode=fast_path route=None calls=0 4575ms`
  - **Trợ lý**: Căn 1 hợp nhất trong ba căn vì ở Hai Bà Trưng và rộng 30 m²; tổng tháng 6.370.000 ₫, cao hơn mức 5.500.000 ₫.

Căn 2 ở Hai Bà Trưng; tổng tháng 6.420.000 ₫, cao hơn mức 5.500.000 ₫. Tin chưa ghi diện tích.

Căn 3 ở Hai Bà Trưng; tổng tháng 6.320.000 ₫, cao hơn mức 5.500.000 ₫. Tin chưa ghi diện tích.

Khi xem Căn 1, hỏi chủ nhà phí nước tính thế nào vì tin chưa ghi.
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Hai Bà Trưng", "people": 3, "budget": 5500000, "budget_scope": "rent", "room_type": "room", "destination": null}`

## mt-02 (nhiều lượt) — ĐẠT
- **Khách 1**: phòng Quận 12 tổng tháng 4 triệu 1 người
  - `status=published mode=fast_path route=None calls=0 4304ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Quận 12, tổng tháng 1.289.500 ₫, dưới mức 4.000.000 ₫; diện tích 15 m². Sức chứa tin chưa ghi nên cần hỏi xem có phù hợp cho 1 người không.
Căn 2: ở Quận 12, tổng tháng 3.640.000 ₫, dưới mức 4.000.000 ₫; diện tích 40 m². Tin ghi chỉ dành cho nữ.
Căn 3: ở Quận 12, tổng tháng 3.450.000 ₫, dưới mức 4.000.000 ₫; diện tích 26 m².
Khi xem, hỏi chủ nhà phí gửi xe và phí dịch vụ cụ thể là bao nhiêu.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận 12", "people": 1, "budget": 4000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: thôi đổi sang Đà Lạt
  - `status=needs_clarification mode=None route=None calls=0 3ms`
  - **Trợ lý**: HomeMatch hiện chỉ có phòng ở TP.HCM và Hà Nội, chưa có tin ở Đà Lạt. Bạn muốn tìm ở TP.HCM hay Hà Nội?
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận 12", "people": 1, "budget": 4000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## mx-1 (câu viết tắt, lộn xộn) — ĐẠT
- **Khách 1**: p khép kín Ba Đình 3tr8 đổ lại 1ng
  - `status=needs_clarification mode=loop route=needs calls=3 8158ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (7 căn, từ 2.220.000 ₫) | Chỉ trần tiền THUÊ (12 căn, từ 2.220.000 ₫)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Ba Đình", "people": 1, "budget": 3800000, "budget_scope": null, "room_type": null, "destination": null}`

## mx-2 (câu viết tắt, lộn xộn) — ĐẠT
- **Khách 1**: cần gấp phòng Q.Tân Phú, 2ng, ~3tr5 all in
  - `status=published mode=fast_path route=None calls=0 3638ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Quận Tân Phú, tổng tháng 3.494.000 ₫, nằm trong mức tối đa 3.500.000 ₫ và diện tích 18 m². Vị trí cụ thể chỉ ước lượng.
Căn 2: tổng tháng 2.310.000 ₫, diện tích 15 m²; tin ghi chỉ dành cho nữ.
Căn 3: tổng tháng 3.390.000 ₫, diện tích 15 m².
Khi xem, hỏi chủ nhà căn có cho 2 người ở không vì sức chứa của cả ba căn tin chưa ghi.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Phú", "people": 2, "budget": 3500000, "budget_scope": "total", "room_type": "room", "destination": null}`
