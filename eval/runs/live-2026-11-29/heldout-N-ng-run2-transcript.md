# Đo live bộ giữ riêng — heldout-N-ng-run2 lần 2
Model `openai/gpt-6-luna` · analyst jev · kho `.local/chotot/chotot-2026-11-07-5k-r2/catalog.json` · bộ câu 304b9d8f19c81c36 · script 866b7215421b4d4c · 0.0012 USD · 34.6 s

## sc-01 (cách hiểu mức tiền) — ĐẠT
- **Khách 1**: phòng Gò Vấp giá phòng 3 triệu, điện nước tính riêng
  - `status=published mode=fast_path route=None calls=0 5742ms`
  - **Trợ lý**: Căn 1 hợp nhất về khu vực: ở Gò Vấp, rộng 24 m². Tổng tháng 3.840.000 ₫, cao hơn mức thuê tối đa 3.000.000 ₫ bạn nêu; tin chưa ghi tiền điện nước.

Căn 2 ở Gò Vấp, rộng 15 m²; tổng tháng 3.426.000 ₫, cao hơn mức 3.000.000 ₫.

Căn 3 ở Gò Vấp, rộng 25 m²; tổng tháng 3.872.000 ₫, cao hơn mức 3.000.000 ₫.

Khi xem, hỏi chủ nhà tiền điện nước tính riêng cụ thể thế nào.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Gò Vấp", "people": 1, "budget": 3000000, "budget_scope": "rent", "room_type": "room", "destination": null}`

## sc-02 (cách hiểu mức tiền) — ĐẠT
- **Khách 1**: tim phong Cau Giay tien nha 4 trieu chua gom dien nuoc
  - `status=needs_clarification mode=fast_path route=None calls=0 217ms`
  - **Trợ lý**: Bạn dự định ở mấy người?
  - Nút [people]: Ở 1 người (22 căn, từ 1.820.000 ₫) | Ở 2 người (21 căn, từ 1.820.000 ₫) | Ở 3 người (19 căn, từ 1.820.000 ₫)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Cầu Giấy", "people": null, "budget": 4000000, "budget_scope": "rent", "room_type": "room", "destination": null}`

## sc-03 (cách hiểu mức tiền) — ĐẠT
- **Khách 1**: Quận 7, mỗi tháng tất cả các khoản không quá 6 triệu
  - `status=needs_clarification mode=loop route=needs calls=3 9346ms`
  - **Trợ lý**: Mình đã ghi nhận khu vực Quận 7 và tổng chi phí mỗi tháng tối đa 6 triệu. Bạn dự định có bao nhiêu người ở?
  - Nút [people]: Ở 1 người (45 căn, từ 2.120.000 ₫) | Ở 2 người (42 căn, từ 2.120.000 ₫) | Ở 3 người (42 căn, từ 2.120.000 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận 7", "people": null, "budget": 6000000, "budget_scope": "total", "room_type": "room", "destination": null}`

## sc-04 (cách hiểu mức tiền) — ĐẠT
- **Khách 1**: phòng Long Biên tiền nhà cả điện nước tầm 3 triệu rưỡi
  - `status=published mode=fast_path route=None calls=0 4483ms`
  - **Trợ lý**: Căn 1 hợp nhất vì ở Long Biên, rộng 20 m² và tổng tháng 3.420.000 ₫, không vượt mức 3.500.000 ₫.

Căn 2 ở Long Biên, rộng 20 m²; tổng tháng 3.420.000 ₫, không vượt mức 3.500.000 ₫.

Căn 3 ở Long Biên, rộng 14 m²; tổng tháng 3.150.000 ₫, không vượt mức 3.500.000 ₫.

Khi xem, hỏi chủ nhà tiền điện và nước tính thế nào để biết tổng chi phí thực tế.
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Long Biên", "people": 1, "budget": 3500000, "budget_scope": "total", "room_type": "room", "destination": null}`

## pp-01 (số người) — ĐẠT
- **Khách 1**: phong Quan 10 cho 2 nguoi o, duoi 5tr
  - `status=needs_clarification mode=fast_path route=None calls=0 96ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (28 căn, từ 2.620.000 ₫) | Chỉ trần tiền THUÊ (43 căn, từ 2.620.000 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận 10", "people": 2, "budget": 5000000, "budget_scope": null, "room_type": null, "destination": null}`

## pp-02 (số người) — ĐẠT
- **Khách 1**: nhóm 4 bạn sinh viên cần phòng Thủ Đức, mỗi tháng tổng 8 triệu
  - `status=needs_clarification mode=fast_path route=None calls=0 261ms`
  - **Trợ lý**: Bạn muốn tìm loại chỗ ở nào?
  - Nút [room_type]: Phòng trọ (156 căn, từ 1.970.000 ₫) | Studio (4 căn, từ 5.020.000 ₫) | Căn hộ (40 căn, từ 3.786.700 ₫)
  - Ghi nhận: `{"city": "TP.HCM", "area": "TP. Thủ Đức", "people": 4, "budget": 8000000, "budget_scope": null, "room_type": null, "destination": null}`

## pp-03 (số người) — ĐẠT
- **Khách 1**: 2 vo chong tim phong Ha Dong tam 4 trieu
  - `status=needs_clarification mode=fast_path route=None calls=0 75ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (23 căn, từ 2.120.000 ₫) | Chỉ trần tiền THUÊ (55 căn, từ 2.120.000 ₫)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Hà Đông", "people": 2, "budget": 4000000, "budget_scope": null, "room_type": null, "destination": null}`

## mx-1 (câu viết tắt, lộn xộn) — ĐẠT
- **Khách 1**: p khép kín Ba Đình 3tr8 đổ lại 1ng
  - `status=needs_clarification mode=loop route=needs calls=3 9034ms`
  - **Trợ lý**: Mức tiền bạn nêu hiểu thế nào cho đúng?
  - Nút [budget_scope]: Trần TỔNG THÁNG (gồm phí) (7 căn, từ 2.220.000 ₫) | Chỉ trần tiền THUÊ (12 căn, từ 2.220.000 ₫)
  - Ghi nhận: `{"city": "Hà Nội", "area": "Quận Ba Đình", "people": 1, "budget": 3800000, "budget_scope": null, "room_type": "room", "destination": null}`

## mx-2 (câu viết tắt, lộn xộn) — ĐẠT
- **Khách 1**: cần gấp phòng Q.Tân Phú, 2ng, ~3tr5 all in
  - `status=published mode=fast_path route=None calls=0 5092ms`
  - **Trợ lý**: Căn 1 hợp nhất: ở Quận Tân Phú, tổng tháng 3.494.000 ₫, sát mức khoảng 3tr5 all in; diện tích 18 m². Tin chưa ghi sức chứa.

Căn 2: tổng tháng 2.310.000 ₫, diện tích 15 m²; tin ghi chỉ dành cho nữ.

Căn 3: tổng tháng 3.390.000 ₫, diện tích 15 m².

Khi xem Căn 1, hỏi chủ nhà có nhận 2 người không.
  - Ghi nhận: `{"city": "TP.HCM", "area": "Quận Tân Phú", "people": 2, "budget": 3500000, "budget_scope": "total", "room_type": "room", "destination": null}`
