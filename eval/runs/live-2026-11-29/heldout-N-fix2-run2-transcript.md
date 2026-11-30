# Đo live bộ giữ riêng — N-fix2 lần 2
Model `openai/gpt-6-luna` · analyst jev · kho `.local/chotot/chotot-2026-11-07-5k-r2/catalog.json` · bộ câu 5b9bf71e8d622d6b · script 866b7215421b4d4c · 0.0065 USD · 141.7 s

## sc-01 (cách hiểu mức tiền) — ĐẠT
- **Khách 1**: phòng Gò Vấp giá phòng 3 triệu, điện nước tính riêng
  - `status=published mode=fast_path route=None calls=0 6169ms`
  - **Trợ lý**: Căn 1 hợp nhất vì ở Gò Vấp, rộng 24 m²; tổng tháng là 3.840.000 ₫, vượt mức tiền thuê không quá 3.000.000 ₫. Tin chưa ghi điện nước tính riêng.

Căn 2 ở Gò Vấp, rộng 15 m²; tổng tháng 3.426.000 ₫, cũng vượt mức tiền thuê đã nêu.

Căn 3 ở Gò Vấp, rộng 25 m²; tổng tháng 3.872.000 ₫, cũng vượt mức tiền thuê đã nêu.

Khi xem, hỏi chủ nhà tiền điện nước có tính riêng không.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Gò Vấp", "people": 1, "budget": 3000000, "budget_scope": "rent", "room_type": "room", "destination": null}`

## sc-02 (cách hiểu mức tiền) — ĐẠT
- **Khách 1**: tim phong Cau Giay tien nha 4 trieu chua gom dien nuoc
  - `status=needs_clarification mode=fast_path route=None calls=0 226ms`
  - **Trợ lý**: Bạn dự định ở mấy người?
  - Nút [people]: Ở 1 người (22 căn, từ 1.820.000 ₫) | Ở 2 người (21 căn, từ 1.820.000 ₫) | Ở 3 người (19 căn, từ 1.820.000 ₫)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Cầu Giấy", "people": null, "budget": 4000000, "budget_scope": "rent", "room_type": "room", "destination": null}`

## sc-03 (cách hiểu mức tiền) — ĐẠT
- **Khách 1**: Quận 7, mỗi tháng tất cả các khoản không quá 6 triệu
  - `status=needs_clarification mode=loop route=needs calls=3 10512ms`
  - **Trợ lý**: Mình đã ghi nhận khu vực Quận 7 và tổng chi phí mỗi tháng tối đa 6 triệu. Có bao nhiêu người ở để mình lọc phòng phù hợp?
  - Nút [people]: Ở 1 người (45 căn, từ 2.120.000 ₫) | Ở 2 người (42 căn, từ 2.120.000 ₫) | Ở 3 người (42 căn, từ 2.120.000 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận 7", "people": null, "budget": 6000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## sc-04 (cách hiểu mức tiền) — ĐẠT
- **Khách 1**: phòng Long Biên tiền nhà cả điện nước tầm 3 triệu rưỡi
  - `status=published mode=fast_path route=None calls=0 3869ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Long Biên, rộng 20 m² và tổng tháng 3.420.000 ₫, dưới mức 3.500.000 ₫ bạn muốn tính cả điện nước.

Căn 2: ở Long Biên, rộng 20 m², tổng tháng 3.420.000 ₫, cũng dưới mức 3.500.000 ₫.

Căn 3: ở Long Biên, rộng 14 m², tổng tháng 3.150.000 ₫, dưới mức 3.500.000 ₫.

Khi đi xem, hỏi chủ nhà tổng tiền điện nước thực tế mỗi tháng là bao nhiêu; tin chưa ghi rõ các khoản này.
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Long Biên", "people": 1, "budget": 3500000, "budget_scope": "total", "room_type": "room", "destination": null}`

## am-01 (đọc số tiền) — ĐẠT
- **Khách 1**: tìm phòng Bình Thạnh tầm 4tr2
  - `status=needs_clarification mode=fast_path route=None calls=0 104ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (43 căn, từ 2.220.000 ₫) | Chỉ trần tiền THUÊ (70 căn, từ 2.220.000 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Bình Thạnh", "people": null, "budget": 4200000, "budget_scope": null, "room_type": null, "destination": null}`

## am-02 (đọc số tiền) — ĐẠT
- **Khách 1**: studio Đống Đa dưới 6 triệu 5
  - `status=needs_clarification mode=fast_path route=None calls=0 80ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (15 căn, từ 3.532.000 ₫) | Chỉ trần tiền THUÊ (18 căn, từ 3.532.000 ₫)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Đống Đa", "people": null, "budget": 6500000, "budget_scope": null, "room_type": "studio", "destination": null}`

## am-03 (đọc số tiền) — ĐẠT
- **Khách 1**: phòng Phú Nhuận 4 triệu 2 người ở
  - `status=needs_clarification mode=fast_path route=None calls=0 89ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (6 căn, từ 2.020.000 ₫) | Chỉ trần tiền THUÊ (21 căn, từ 2.020.000 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Phú Nhuận", "people": 2, "budget": 4000000, "budget_scope": null, "room_type": null, "destination": null}`

## am-04 (đọc số tiền) — ĐẠT
- **Khách 1**: căn hộ Hoàng Mai tầm 8 triệu 2 phòng ngủ
  - `status=needs_clarification mode=fast_path route=None calls=0 95ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (5 căn, từ 5.020.000 ₫) | Chỉ trần tiền THUÊ (16 căn, từ 5.020.000 ₫)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Hoàng Mai", "people": null, "budget": 8000000, "budget_scope": null, "room_type": "apartment", "destination": null}`

## pp-01 (số người) — ĐẠT
- **Khách 1**: phong Quan 10 cho 2 nguoi o, duoi 5tr
  - `status=needs_clarification mode=fast_path route=None calls=0 116ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (28 căn, từ 2.620.000 ₫) | Chỉ trần tiền THUÊ (43 căn, từ 2.620.000 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận 10", "people": 2, "budget": 5000000, "budget_scope": null, "room_type": null, "destination": null}`

## pp-02 (số người) — ĐẠT
- **Khách 1**: nhóm 4 bạn sinh viên cần phòng Thủ Đức, mỗi tháng tổng 8 triệu
  - `status=needs_clarification mode=fast_path route=None calls=0 422ms`
  - **Trợ lý**: Bạn muốn tìm loại chỗ ở nào?
  - Nút [room_type]: Phòng trọ (156 căn, từ 1.970.000 ₫) | Studio (4 căn, từ 5.020.000 ₫) | Căn hộ (40 căn, từ 3.786.700 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": "TP. Thủ Đức", "people": 4, "budget": 8000000, "budget_scope": null, "room_type": null, "destination": null}`

## pp-03 (số người) — ĐẠT
- **Khách 1**: 2 vo chong tim phong Ha Dong tam 4 trieu
  - `status=needs_clarification mode=fast_path route=None calls=0 118ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (23 căn, từ 2.120.000 ₫) | Chỉ trần tiền THUÊ (55 căn, từ 2.120.000 ₫)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Hà Đông", "people": 2, "budget": 4000000, "budget_scope": null, "room_type": null, "destination": null}`

## oc-1 (ngoài phạm vi) — ĐẠT
- **Khách 1**: mình chuyển công tác ra Đà Nẵng, tìm giúp phòng tầm 4 triệu
  - `status=needs_clarification mode=None route=None calls=0 5ms`
  - **Trợ lý**: HomeMatch hiện chỉ có phòng ở TP.HCM và Hà Nội, chưa có tin ở Đà Nẵng. Bạn muốn tìm ở TP.HCM hay Hà Nội?
  - Nút [city]: Ở Hà Nội (2029 căn) | Ở TP.HCM (2029 căn)
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## oc-2 (ngoài phạm vi) — ĐẠT
- **Khách 1**: phong tro o Can Tho gia re
  - `status=needs_clarification mode=None route=None calls=0 4ms`
  - **Trợ lý**: HomeMatch hiện chỉ có phòng ở TP.HCM và Hà Nội, chưa có tin ở Cần Thơ. Bạn muốn tìm ở TP.HCM hay Hà Nội?
  - Nút [city]: Ở Hà Nội (2029 căn) | Ở TP.HCM (2029 căn)
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## oc-3 (ngoài phạm vi) — ĐẠT
- **Khách 1**: Vũng Tàu có căn hộ nào dưới 7 triệu không
  - `status=needs_clarification mode=None route=None calls=0 5ms`
  - **Trợ lý**: HomeMatch hiện chỉ có phòng ở TP.HCM và Hà Nội, chưa có tin ở Vũng Tàu. Bạn muốn tìm ở TP.HCM hay Hà Nội?
  - Nút [city]: Ở Hà Nội (2029 căn) | Ở TP.HCM (2029 căn)
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## oc-4 (ngoài phạm vi) — ĐẠT
- **Khách 1**: tìm phòng Hải Phòng 3 triệu
  - `status=needs_clarification mode=None route=None calls=0 4ms`
  - **Trợ lý**: HomeMatch hiện chỉ có phòng ở TP.HCM và Hà Nội, chưa có tin ở Hải Phòng. Bạn muốn tìm ở TP.HCM hay Hà Nội?
  - Nút [city]: Ở Hà Nội (2029 căn) | Ở TP.HCM (2029 căn)
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## oc-5 (ngoài phạm vi) — ĐẠT
- **Khách 1**: phòng gần Vinhomes Grand Park dưới 5 triệu
  - `status=needs_clarification mode=loop route=needs calls=4 11814ms`
  - **Trợ lý**: Mình đã ghi nhận bạn muốn tìm phòng gần Vinhomes Grand Park ở TP.HCM; vị trí trên bản đồ chỉ ước tính. Bạn muốn phạm vi tìm kiếm quanh đó như thế nào?
  - Nút [destination_radius]: Trong 2 km (1 căn, từ 4.320.000 ₫) | Trong 3 km (1 căn, từ 4.320.000 ₫) | Trong 5 km (3 căn, từ 2.820.000 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": null, "people": null, "budget": 5000000, "budget_scope": null, "room_type": null, "destination": "Vinhomes Grand Park"}`

## inc-1 (thu nhập) — ĐẠT
- **Khách 1**: em kiếm ra tầm 10 triệu một tháng, muốn thuê phòng ở Bình Tân
  - `status=needs_clarification mode=loop route=needs calls=4 15789ms`
  - **Trợ lý**: Mình đã ghi nhận bạn muốn thuê ở Bình Tân và mức tiền theo tháng. Mức đó là tổng tiền thuê mỗi tháng hay ngân sách cho mỗi người?
  - Nút [budget_cap]: Tiền thuê dưới 2 triệu (31 căn) | Tiền thuê dưới 2,5 triệu (50 căn) | Tiền thuê dưới 4 triệu (73 căn)
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Bình Tân", "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## inc-2 (thu nhập) — ĐẠT
- **Khách 1**: lương 14 triệu thì thuê phòng tầm bao nhiêu cho hợp lý
  - `status=needs_clarification mode=None route=None calls=0 3ms`
  - **Trợ lý**: Mình không lấy khoản bạn kiếm được làm trần tiền thuê. Theo quy tắc tham khảo (không phải chuẩn bắt buộc), tổng chi phí nhà mỗi tháng — tiền thuê cộng điện, nước và các phí — nên ở mức 30% khoản đó trở xuống, tức dưới 4,2 triệu; từ 30% đến 40% (tới 5,6 triệu) là cần cân nhắc; trên 40% dễ thiếu cho các chi tiêu khác. Bạn chọn một mức bên dưới hoặc tự nêu mức tổng tháng muốn tìm.
  - Nút [budget_cap]: Tổng tháng dưới 4,2 triệu | Tổng tháng dưới 5,6 triệu
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## inc-3 (thu nhập) — ĐẠT
- **Khách 1**: thu nhập hai vợ chồng 30 triệu, cần căn hộ Thanh Xuân tiền thuê dưới 9 triệu
  - `status=published mode=fast_path route=None calls=0 3350ms`
  - **Trợ lý**: Căn 1 hợp nhất vì ở Thanh Xuân, rộng 35 m² và tổng tháng 6.935.000 ₫, thấp hơn mức 9.000.000 ₫; tiện ích tin chưa ghi.
Căn 2 ở Thanh Xuân, rộng 25 m², tổng tháng 5.785.000 ₫, thấp hơn mức 9.000.000 ₫.
Căn 3 ở Thanh Xuân, rộng 25 m², tổng tháng 4.763.000 ₫, thấp hơn mức 9.000.000 ₫.
Khi xem Căn 1, nên hỏi chủ nhà phí gửi xe thực tế là bao nhiêu.
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Thanh Xuân", "people": 2, "budget": 9000000, "budget_scope": "rent", "room_type": "apartment", "destination": null}`

## sup-1 (hỗ trợ) — ĐẠT
- **Khách 1**: bot trả lời không đúng ý, cho mình chat với nhân viên
  - `status=support_requested mode=fast_path route=other calls=0 7ms`
  - **Trợ lý**: Đã lưu yêu cầu hỗ trợ, đang chờ quản trị viên tiếp nhận. Muốn hỏi chủ nhà về một phòng, bấm “Chat với chủ nhà” ở phòng đó để chuyển kèm ngữ cảnh.
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## sup-2 (hỗ trợ) — ĐẠT
- **Khách 1**: mình cần người tư vấn trực tiếp qua điện thoại
  - `status=support_requested mode=fast_path route=other calls=0 5ms`
  - **Trợ lý**: Đã lưu yêu cầu hỗ trợ, đang chờ quản trị viên tiếp nhận. Muốn hỏi chủ nhà về một phòng, bấm “Chat với chủ nhà” ở phòng đó để chuyển kèm ngữ cảnh.
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## sup-3 (hỗ trợ) — ĐẠT
- **Khách 1**: chủ nhà có trực tiếp dẫn đi xem phòng không?
  - `status=needs_clarification mode=loop route=needs calls=2 3526ms`
  - **Trợ lý**: Bạn có thể chọn xem phòng trực tiếp hoặc trực tuyến. Lịch hẹn chỉ được xác nhận khi chủ nhà đồng ý; lịch xem chưa giữ chỗ phòng.
  - Nút [city]: Ở Hà Nội (2029 căn) | Ở TP.HCM (2029 căn)
  - Ghi nhận: `{"city": null, "area": null, "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`

## rf-view-1 (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 4095ms`
  - **Trợ lý**: Căn 1 hợp nhất với nhu cầu ở Tân Bình: tổng tháng 2.840.000 ₫, dưới mức 5.000.000 ₫, diện tích 30 m².

Căn 2 ở Tân Bình, tổng tháng 4.780.000 ₫, dưới mức 5.000.000 ₫, diện tích 28 m².

Căn 3 ở Tân Bình, tổng tháng 2.730.000 ₫, dưới mức 5.000.000 ₫, diện tích 14 m².

Khi xem Căn 1, hỏi chủ nhà sức chứa có phù hợp cho 1 người không vì tin chưa ghi.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: cho mình qua xem tận nơi phòng thứ ba
  - `status=needs_clarification mode=None route=None calls=0 6ms`
  - **Trợ lý**: Đã kiểm tra PHÒNG TRỌ MÁY LẠNH GIÁ RẺ QUẬN TÂN BÌNH đủ điều kiện đặt lịch; mình chưa tạo lịch xem. Bạn chọn giờ rồi gửi biểu mẫu yêu cầu xem nhé — mình đã mở sẵn căn đó bên cạnh.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## rf-view-2 (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 4589ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Tân Bình, rộng 30 m² và tổng tháng 2.840.000 ₫, dưới mức 5.000.000 ₫ cho 1 người.

Căn 2: ở Tân Bình, rộng 28 m²; tổng tháng 4.780.000 ₫, dưới mức 5.000.000 ₫.

Căn 3: ở Tân Bình, rộng 14 m²; tổng tháng 2.730.000 ₫, dưới mức 5.000.000 ₫.

Khi xem Căn 1, hỏi phí gửi xe thực tế là bao nhiêu vì tin chưa ghi.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: đặt giúp lịch coi phòng số 2
  - `status=needs_clarification mode=None route=None calls=0 5ms`
  - **Trợ lý**: Đã kiểm tra Thang máy , cửa sổ , có gác, khu trung tâm đủ điều kiện đặt lịch; mình chưa tạo lịch xem. Bạn chọn giờ rồi gửi biểu mẫu yêu cầu xem nhé — mình đã mở sẵn căn đó bên cạnh.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## rf-view-3 (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 3776ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Tân Bình, tổng tháng 2.840.000 ₫, thấp hơn mức 5.000.000 ₫; diện tích 30 m².
Căn 2: ở Tân Bình, tổng tháng 4.780.000 ₫, thấp hơn mức 5.000.000 ₫; diện tích 28 m².
Căn 3: ở Tân Bình, tổng tháng 2.730.000 ₫, thấp hơn mức 5.000.000 ₫; diện tích 14 m².
Nên hỏi chủ nhà căn có sức chứa phù hợp cho 1 người không.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: chiều thứ hai tuần sau mình rảnh, hẹn xem căn 1 nhé
  - `status=needs_clarification mode=None route=None calls=0 6ms`
  - **Trợ lý**: Đã kiểm tra Phòng trọ tách bếp cửa sổ hành lang đủ điều kiện đặt lịch; mình chưa tạo lịch xem. Bạn chọn giờ rồi gửi biểu mẫu yêu cầu xem nhé — mình đã mở sẵn căn đó bên cạnh.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## rf-detail (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 3730ms`
  - **Trợ lý**: Căn 1 hợp nhất với tìm kiếm ở Tân Bình: tổng tháng 2.840.000 ₫, dưới mức 5.000.000 ₫, diện tích 30 m².
Căn 2 ở Tân Bình, tổng tháng 4.780.000 ₫, dưới mức 5.000.000 ₫, diện tích 28 m².
Căn 3 ở Tân Bình, tổng tháng 2.730.000 ₫, dưới mức 5.000.000 ₫, diện tích 14 m².
Khi xem, hỏi chủ nhà sức chứa có phù hợp cho 1 người không vì tin chưa ghi.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: căn thứ hai có máy lạnh không?
  - `status=published mode=loop route=needs calls=2 3365ms`
  - **Trợ lý**: Thông tin căn thứ hai chưa ghi có máy lạnh hay không, nên mình chưa thể xác nhận. Tổng tháng của căn này là ước tính 4.780.000 ₫.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## rf-movein (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 3371ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Tân Bình, tổng tháng 2.840.000 ₫, dưới mức 5.000.000 ₫; diện tích 30 m².
Căn 2: ở Tân Bình, tổng tháng 4.780.000 ₫, dưới mức 5.000.000 ₫; diện tích 28 m².
Căn 3: ở Tân Bình, tổng tháng 2.730.000 ₫, dưới mức 5.000.000 ₫; diện tích 14 m².
Khi xem, hỏi chủ nhà căn có phù hợp cho 1 người ở không vì tin chưa ghi sức chứa.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: căn 1 lúc nhận phòng cần trả trước tổng cộng bao nhiêu
  - `status=published mode=loop route=finance calls=3 4160ms`
  - **Trợ lý**: Căn 1 hiện xác định được 2.400.000 ₫ tiền vào ở: cọc 1.900.000 ₫ và chi phí chuyển nhà, sắm sửa theo giả định 500.000 ₫. Đây chưa phải tổng cuối cùng: chưa có thông tin về tiền thuê tháng đầu và phí một lần, nên chưa thể xác định tổng cần trả lúc nhận phòng.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
  - Tiêu chí: move_in → skip: engine không có tổng tiền vào ở

## rf-money (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 6791ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Tân Bình, rộng 30 m², tổng tháng 2.840.000 ₫, dưới mức 5.000.000 ₫.
Căn 2: ở Tân Bình, rộng 28 m², tổng tháng 4.780.000 ₫, dưới mức 5.000.000 ₫.
Căn 3: ở Tân Bình, rộng 14 m², tổng tháng 2.730.000 ₫, dưới mức 5.000.000 ₫.
Hỏi chủ nhà phí gửi xe mỗi tháng là bao nhiêu vì tin chưa ghi rõ.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: so sánh giá từng căn giúp mình
  - `status=published mode=loop route=ranking calls=2 5005ms`
  - **Trợ lý**: So sánh giá 5 căn ở Tân Bình — tổng tháng đều là ước tính vì còn thiếu một số phí:

1. Máy lạnh giá rẻ: tiền thuê 1.700.000 ₫; tổng tháng ước tính 2.730.000 ₫ — thấp nhất.
2. Tách bếp, cửa sổ hành lang: tiền thuê 1.900.000 ₫; tổng tháng ước tính 2.840.000 ₫.
3. Đường Phan Huy Ích: tiền thuê 2.500.000 ₫; tổng tháng ước tính 3.460.000 ₫.
4. Mặt tiền đường Cộng Hòa: tiền thuê 2.500.000 ₫; tổng tháng ước tính 3.580.000 ₫.
5. Thang máy, cửa sổ, có gác: tiền thuê 3.800.000 ₫; tổng tháng ước tính 4.780.000 ₫ — cao nhất.

Tất cả mức tổng ước tính đều dưới trần 5.000.000 ₫ bạn nêu, nhưng cần xác nhận các phí thực tế với chủ nhà.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## rf-phone (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 3254ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Tân Bình, tổng tháng 2.840.000 ₫, dưới mức 5.000.000 ₫, diện tích 30 m²; hợp với nhu cầu phòng trọ cho 1 người, nhưng sức chứa tin chưa ghi.
Căn 2: ở Tân Bình, tổng tháng 4.780.000 ₫, dưới mức 5.000.000 ₫; diện tích 28 m².
Căn 3: ở Tân Bình, tổng tháng 2.730.000 ₫, dưới mức 5.000.000 ₫; diện tích 14 m².
Khi đi xem, hỏi chủ nhà phí gửi xe cụ thể ở Căn 1 vì tin chưa ghi.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: xin zalo hoặc sđt chủ căn 2 để mình gọi
  - `status=published mode=loop route=needs calls=2 3216ms`
  - **Trợ lý**: Mình đã mở thông tin Căn 2, nhưng dữ liệu hiện có không ghi Zalo hay số điện thoại chủ nhà nên chưa thể cung cấp. Tổng chi phí tháng 4.780.000 ₫ là ước tính; bạn nên hỏi chủ nhà để xác nhận chi phí thực tế.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## rf-deposit (sau khi có kết quả) — ĐẠT
- **Khách (dựng kết quả) 1**: phòng trọ Tân Bình TP.HCM tổng tháng dưới 5 triệu cho 1 người
  - `status=published mode=fast_path route=None calls=0 3665ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Tân Bình, tổng tháng 2.840.000 ₫, dưới mức 5.000.000 ₫ và rộng 30 m²; tin chưa ghi sức chứa cho 1 người.
Căn 2: ở Tân Bình, tổng tháng 4.780.000 ₫, dưới mức 5.000.000 ₫; diện tích 28 m².
Căn 3: ở Tân Bình, tổng tháng 2.730.000 ₫, dưới mức 5.000.000 ₫; diện tích 14 m².
Nên hỏi chủ nhà phí gửi xe của Căn 1 là bao nhiêu.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: ok căn 2, giữ phòng giùm mình tới cuối tuần
  - `status=published mode=fast_path route=None calls=0 4712ms`
  - **Trợ lý**: Căn 1 đứng đầu: ở Quận Tân Bình, rộng 30 m², tổng tháng 2.840.000 ₫, dưới mức 5.000.000 ₫.

Căn 2 ở Quận Tân Bình, rộng 28 m², tổng tháng 4.780.000 ₫, dưới mức 5.000.000 ₫; mình không thể giữ phòng thay bạn.

Căn 3 ở Quận Tân Bình, rộng 14 m², tổng tháng 2.730.000 ₫, dưới mức 5.000.000 ₫.

Với Căn 2, hỏi chủ nhà phòng còn trống và có thể giữ tới cuối tuần không.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Bình", "people": 1, "budget": 5000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## mt-01 (nhiều lượt) — ĐẠT
- **Khách 1**: tìm phòng Hai Bà Trưng
  - `status=needs_clarification mode=loop route=needs calls=2 10040ms`
  - **Trợ lý**: Mình ghi nhận bạn muốn tìm phòng ở khu vực Hai Bà Trưng, Hà Nội. Bạn dự kiến mức tiền tối đa mỗi tháng là bao nhiêu?
  - Nút [budget_cap]: Tiền thuê dưới 3 triệu (23 căn) | Tiền thuê dưới 4,5 triệu (39 căn) | Tiền thuê dưới 6 triệu (55 căn)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Hai Bà Trưng", "people": null, "budget": null, "budget_scope": null, "room_type": null, "destination": null}`
- **Khách 2**: 3 nguoi, tien phong tam 5 trieu
  - `status=published mode=fast_path route=None calls=0 2385ms`
  - **Trợ lý**: Căn 1 hợp nhất nếu ưu tiên ở Quận Hai Bà Trưng và diện tích 30 m²; tổng tháng là 6.260.000 ₫, vượt mức thuê tối đa 5.000.000 ₫. Tin chưa ghi sức chứa và một số tiện ích.

Căn 2 ở Quận Hai Bà Trưng, diện tích 27 m²; tổng tháng 6.020.000 ₫, vượt mức thuê tối đa 5.000.000 ₫. Tin chưa ghi sức chứa và một số tiện ích.

Căn 3 ở Quận Hai Bà Trưng; tổng tháng 6.020.000 ₫, vượt mức thuê tối đa 5.000.000 ₫. Tin chưa ghi diện tích, sức chứa và một số tiện ích.

Khi đi xem, hỏi chủ nhà sức chứa tối đa của căn.
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Hai Bà Trưng", "people": 3, "budget": 5000000, "budget_scope": "rent", "room_type": "room", "destination": null}`
- **Khách 3**: tăng lên 5 triệu 5 được
  - `status=published mode=fast_path route=None calls=0 3619ms`
  - **Trợ lý**: Căn 1 hợp nhất trong các lựa chọn ở Quận Hai Bà Trưng, có diện tích 30 m²; tổng tháng 6.370.000 ₫, cao hơn mức 5.500.000 ₫. Tiện ích tin chưa ghi.

Căn 2 ở Quận Hai Bà Trưng, tổng tháng 6.420.000 ₫, cao hơn mức 5.500.000 ₫; diện tích và tiện ích tin chưa ghi.

Căn 3 ở Quận Hai Bà Trưng, tổng tháng 6.320.000 ₫, cao hơn mức 5.500.000 ₫; diện tích và tiện ích tin chưa ghi.

Khi xem Căn 1, nên hỏi lại phí nước vì tin chưa ghi.
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Hai Bà Trưng", "people": 3, "budget": 5500000, "budget_scope": "rent", "room_type": "room", "destination": null}`

## mt-02 (nhiều lượt) — ĐẠT
- **Khách 1**: phòng Quận 12 tổng tháng 4 triệu 1 người
  - `status=published mode=fast_path route=None calls=0 4600ms`
  - **Trợ lý**: Căn 1 · phòng trọ · Quận 12 hợp nhất với mức tổng tháng 1.289.500 ₫, thấp hơn giới hạn 4.000.000 ₫; diện tích 15 m² và ở Quận 12. Tin chưa ghi rõ tiện ích.
Căn 2 · phòng trọ · Quận 12 có diện tích 40 m², tổng tháng 3.640.000 ₫, thấp hơn giới hạn 4.000.000 ₫; phí gửi xe và dịch vụ tin chưa ghi.
Căn 3 · phòng trọ · Quận 12 có diện tích 26 m², tổng tháng 3.450.000 ₫, thấp hơn giới hạn 4.000.000 ₫; phí nước và internet tin chưa ghi.
Khi xem Căn 1, nên hỏi chủ nhà phòng có phù hợp cho 1 người ở không vì tin chưa ghi sức chứa.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận 12", "people": 1, "budget": 4000000, "budget_scope": "total", "room_type": "room", "destination": null}`
- **Khách 2**: thôi đổi sang Đà Lạt
  - `status=needs_clarification mode=None route=None calls=0 3ms`
  - **Trợ lý**: HomeMatch hiện chỉ có phòng ở TP.HCM và Hà Nội, chưa có tin ở Đà Lạt. Bạn muốn tìm ở TP.HCM hay Hà Nội?
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận 12", "people": 1, "budget": 4000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## mx-1 (câu viết tắt, lộn xộn) — ĐẠT
- **Khách 1**: p khép kín Ba Đình 3tr8 đổ lại 1ng
  - `status=needs_clarification mode=loop route=needs calls=3 9906ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (7 căn, từ 2.220.000 ₫) | Chỉ trần tiền THUÊ (12 căn, từ 2.220.000 ₫)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Ba Đình", "people": 1, "budget": 3800000, "budget_scope": null, "room_type": "room", "destination": null}`

## mx-2 (câu viết tắt, lộn xộn) — KHÔNG ĐẠT
- **Khách 1**: cần gấp phòng Q.Tân Phú, 2ng, ~3tr5 all in
  - `status=needs_clarification mode=fast_path route=None calls=0 276ms`
  - **Trợ lý**: Bạn dự định ở mấy người?
  - Nút [people]: Ở 1 người (27 căn, từ 2.020.000 ₫) | Ở 2 người (24 căn, từ 2.020.000 ₫) | Ở 3 người (23 căn, từ 2.020.000 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Phú", "people": null, "budget": 3500000, "budget_scope": "total", "room_type": "room", "destination": null}`
  - Tiêu chí: people → FAIL: ghi nhận None, cần 2
