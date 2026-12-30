# B05 — Bộ nhớ đệm tài nguyên giới hạn dung lượng (LRU vs LFU Memory-Bounded Asset Cache)

> **Đề tài:** Thiết kế, cài đặt, trực quan hóa và đánh giá hiệu năng hai chiến lược loại bỏ cache **LRU** và **LFU** dưới ràng buộc **giới hạn bộ nhớ theo dung lượng (byte)**.

## Tổng quan

Các bài toán cache cơ bản thường giới hạn sức chứa theo *số lượng phần tử*. Tuy nhiên trong thực tế, tài nguyên (ảnh, texture, âm thanh, file web…) có kích thước khác nhau, nên bộ nhớ đệm cần kiểm soát theo **tổng dung lượng bộ nhớ tối đa (bytes/KB/MB)**.

Dự án này cài đặt và so sánh hai thuật toán thay thế cache theo giới hạn bộ nhớ:
- **LRU (Least Recently Used):** Loại bỏ (evict) các tài nguyên ít được truy cập gần đây nhất cho đến khi đủ bộ nhớ trống.
- **LFU (Least Frequently Used):** Loại bỏ các tài nguyên có tần suất truy cập thấp nhất (ưu tiên loại phần tử cũ hơn nếu cùng tần suất) cho đến khi đủ bộ nhớ trống.

Dự án bao gồm giao diện web trực quan hóa (`server.py` + `web/`), bộ kiểm thử tự động (`tests/`) và kịch bản đo hiệu năng (`benchmarks/`).

## Cấu trúc dữ liệu & Độ phức tạp

| Thuật toán | Cấu trúc dữ liệu sử dụng | `get(key)` | `put(key, asset)` | Bộ nhớ |
|---|---|---|---|---|
| **LRU** | Hash Map + Danh sách liên kết đôi (Doubly Linked List) | `O(1)` | `O(1)` trung bình (amortized)* | `O(N)` |
| **LFU** | Hash Map + Bảng tần suất (Frequency Map chứa Doubly Linked List) + biến `min_freq` | `O(1)` | `O(1)` trung bình (amortized)* | `O(N)` |

*\*Do giới hạn theo dung lượng byte, việc thêm 1 tài nguyên lớn có thể cần loại bỏ `k` tài nguyên nhỏ (`O(k)` trong trường hợp xấu nhất của 1 lệnh gọi, nhưng độ phức tạp trung bình là `O(1)` vì mỗi phần tử chỉ bị loại tối đa 1 lần).*  
*(Lưu ý: nếu LFU trong `src/` bạn dùng Min-Heap thì đổi thành `O(log N)` nhé.)*

### Các trường hợp biên (Edge Cases) đã xử lý
- Cập nhật lại một `key` đã tồn tại với kích thước tài nguyên mới khác kích thước cũ.
- Loại bỏ nhiều tài nguyên nhỏ liên tiếp để nhường chỗ cho một tài nguyên lớn hơn.
- Từ chối / bỏ qua tài nguyên có kích thước lớn hơn tổng dung lượng cache cho phép.
- Tài nguyên kích thước `0` byte và các mốc giới hạn vừa khít dung lượng tối đa.

## Cấu trúc thư mục

```text
B05/
├── src/          # Cài đặt lõi cho LRU và LFU cache giới hạn bộ nhớ
├── web/          # Giao diện web mô phỏng và trực quan hóa hoạt động cache
├── server.py     # Server nội bộ kết nối giao diện web/ với lõi src/
├── benchmarks/   # Các kịch bản tạo workload và đo so sánh hiệu năng LRU vs LFU
├── tests/        # Unit test kiểm tra tính đúng đắn và các trường hợp biên
└── README.md
```

## Hướng dẫn cài đặt và chạy

### Yêu cầu môi trường
- Python 3.10 trở lên *(ghi thêm thư viện nếu có, ví dụ `pip install ...`; nếu chỉ dùng thư viện chuẩn thì ghi "Không cần cài thêm thư viện ngoài")*.

### 1. Tải mã nguồn
```bash
git clone https://github.com/trannhuphu7-commits/B05.git
cd B05
```

### 2. Chạy giao diện Web trực quan hóa
```bash
python server.py
```
Sau đó mở trình duyệt và truy cập `http://localhost:[PORT]`.

### 3. Chạy kiểm thử (Tests)
```bash
python -m unittest discover -s tests
# hoặc: pytest
```
