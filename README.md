# B05 — Bộ Đệm Ảnh & Tài Nguyên Trò Chơi Dưới Mức Trần Bộ Nhớ (LRU vs LFU)

> **Đề tài DSA:** Thiết kế, cài đặt từ đầu, trực quan hóa và đánh giá hiệu năng hai chiến lược loại bỏ cache **LRU** và **LFU** dưới ràng buộc **trần bộ nhớ cứng theo dung lượng (`16 MB`, `Byte-based`)** bằng **Python 3 thuần thư viện chuẩn** (không cần cài thêm thư viện ngoài).

## Tổng quan

Các bài toán cache cơ bản thường giới hạn sức chứa theo *số lượng phần tử*. Trong thực tế, ảnh/texture trong game và thư viện phương tiện có kích thước khác nhau (`128 KB – 3 MB`) và chi phí tải từ kho chậm khác nhau (`18 – 170 ms`), nên bộ nhớ đệm phải kiểm soát chặt theo **tổng dung lượng byte tối đa (`<= 16 MB`)**.

Dự án tự cài đặt **100% hai cấu trúc dữ liệu nền tảng** (không dùng `dict`, `OrderedDict` hay `lru_cache` thay thế trong lõi cache) để so sánh công bằng hai trường phái loại bỏ đối lập:
- **LRU (Least Recently Used):** Loại bỏ tài nguyên ít được truy cập gần đây nhất cho tới khi đủ chỗ trống.
- **LFU (Least Frequently Used):** Loại bỏ tài nguyên có tần suất truy cập thấp nhất (phá hòa theo **LRU** trong cùng thùng tần suất) cho tới khi đủ chỗ trống.

Toàn bộ lõi thuật toán (`src/`) tách biệt hoàn toàn với giao diện web trực quan hóa (`server.py` + `web/index.html` — **0% logic cache trong JS**).

## Cấu trúc dữ liệu & Độ phức tạp

| Chính sách | Cấu trúc dữ liệu tự cài trong `src/ds/` | `access(asset)` khi `HIT` | `access(asset)` khi `MISS` | Không gian |
| :--- | :--- | :---: | :---: | :---: |
| **LRU** | `ChainingHashTable` + `DoublyLinkedList` (`HEAD`/`TAIL` giả) | `O(1)` TB / `O(n)*` xấu nhất | `O(1)` khấu hao (`O(k)` 1 bước) | `O(N)` |
| **LFU** | 2 `ChainingHashTable` (`key_table`, `freq_table`) + thùng `DoublyLinkedList` + `_min_freq` | `O(1)` TB / `O(n)*` xấu nhất | `O(1)` khấu hao† (`O(k)` 1 bước) | `O(N)` |

- **`ChainingHashTable`:** Hàm băm đa thức (khóa chuỗi) & nhân Knuth (khóa số nguyên `freq`), xử lý đụng độ bằng **Separate Chaining** (xóa khi `evict` sạch, không sinh *tombstone*), khởi đầu **`17` ngăn** và tự mở rộng **`rehash` lên số nguyên tố mới** khi `load_factor > 0.75`.
- *`(*)`: Trường hợp xấu nhất `O(n)` chỉ xảy ra khi đụng độ toàn bộ khóa vào 1 bucket hoặc đúng bước thực hiện `rehash`.*
- *Khấu hao `O(1)`:* Một tài nguyên lớn đi vào có thể loại liên tiếp `k` tài nguyên nhỏ (`O(k)` cho 1 bước lẻ), nhưng mỗi phần tử chèn vào chỉ bị loại tối đa 1 lần → trung bình qua `M` bước vẫn là `O(1)`. Độ trễ từng pha chậm được theo dõi trung thực qua chỉ số **`p95 Latency`**.
- *`(†)`: Khi đuổi dây chuyền làm cạn thùng `_min_freq`, `LFUCache` tăng dần `_min_freq += 1` tới thùng không rỗng kế tiếp (`<= _max_freq`).*

### Các trường hợp biên (Edge Cases) & 3 Bất biến đã kiểm chứng
- **Gọi lặp lại cùng một `asset_id` đang có sẵn:** Trả về `HIT` liên tiếp, không tạo bản sao trùng trong `Hash Table` hay `Doubly Linked List`.
- **Đuổi dây chuyền nhiều tài nguyên nhỏ (`Byte-based`):** Vòng lặp `while` loại liên tiếp các mục kém ưu tiên cho tới khi `current_bytes + size_bytes <= max_bytes`.
- **Cache Bypass (`size_bytes > max_bytes`):** Tài nguyên quá lớn (ví dụ `20 MB` khi trần `16 MB`) vẫn tính `MISS` và cộng `load_cost_ms`, nhưng **không chèn** vào cache và **không đuổi** ảnh cũ.
- **Mốc biên `0` byte & `== max_bytes`:** Được xử lý an toàn và kiểm thử tự động trong `tests/test_core.py`.
- **3 Bất biến (`verify_invariants`):** `(1)` `0 <= current_bytes <= max_bytes` và khớp tổng `size_bytes`; `(2)` đồng bộ 1–1 giữa `Hash Table` và `Doubly Linked List` (không node mồ côi, không sót thùng rỗng ở `LFU`); `(3)` `hits + misses == total_requests`.

## Kết quả Benchmark (`10.000` bước / kịch bản, trần `16 MB`, `Seed = 42`)

Mô phỏng **200 tài nguyên** (4 cảnh: `Forest`, `Desert`, `City`, `Dungeon`, cỡ `128 KB – 3 MB`). Mọi dòng đều đạt **`Peak = 16.00 MB`** và **`Bất biến = OK`**:

| Kịch bản | Chính sách | Hit Rate (%) | Total Load Cost (ms) | Evictions | p95 Latency (µs) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Mục yêu thích lặp lại (80/20)** | LRU | 43.17% | 403,629.1 | 5,670 | 6.000 |
| **Mục yêu thích lặp lại (80/20)** | **LFU** | **62.79%** | **272,734.5** | **3,703** | 9.900 |
| **Chuyển cảnh đột ngột** | **LRU** | **99.53%** | **2,941.5** | **30** | **1.900** |
| **Chuyển cảnh đột ngột** | LFU | 53.74% | 312,715.2 | 4,609 | 14.300 |
| **Cuộn tuần tự** | LRU | 0.00% | 721,705.0 | 9,983 | 6.500 |
| **Cuộn tuần tự** | LFU | 0.00% | 721,705.0 | 9,983 | 20.700 |
| **Ngẫu nhiên** | LRU | 7.34% | 667,570.7 | 9,254 | 8.200 |
| **Ngẫu nhiên** | LFU | 9.90% | 663,533.1 | 8,988 | 11.800 |
| **Bùng phát (Bursty)** | **LRU** | **53.82%** | **330,184.5** | **4,607** | **4.600** |
| **Bùng phát (Bursty)** | LFU | 28.11% | 548,878.1 | 7,165 | 18.100 |

> *Dữ liệu đầy đủ kèm phép quét trần bộ nhớ `8 MB / 16 MB / 32 MB` xem tại [`benchmarks/results/summary.csv`](benchmarks/results/summary.csv) (hoặc chạy `python benchmarks/run_benchmarks.py` để xuất thêm bản Markdown `benchmarks/results/summary.md`).*

## Cấu trúc thư mục

```text
B05/
├── src/
│   ├── ds/
│   │   ├── hash_table.py          # ChainingHashTable tự cài (Separate Chaining + rehash)
│   │   └── doubly_linked_list.py  # DoublyLinkedList có nút giả HEAD/TAIL
│   ├── policies/
│   │   ├── base.py                # Asset, AccessEvent, CachePolicy & 5 chỉ số
│   │   ├── lru_cache.py           # Chính sách LRU (1 Hash Table + 1 DLL)
│   │   └── lfu_cache.py           # Chính sách LFU (2 Hash Table + thùng DLL theo freq)
│   └── sim/
│       ├── workloads.py           # 200 ảnh (4 cảnh), 5 kịch bản & 2 preset Mini 3 đơn vị
│       └── runner.py              # Chạy song song LRU & LFU trên cùng trace, đo p95 µs
├── tests/
│   └── test_core.py               # 11 unit test (CTDL, ví dụ tr.49–50, biên, fuzz 500 bước)
├── benchmarks/
│   ├── run_benchmarks.py          # Benchmark 10.000 bước không GUI
│   └── results/                   # Kết quả summary.csv & summary.md
├── web/
│   └── index.html                 # Giao diện web 4 vùng (0% logic cache trong JS)
├── server.py                      # HTTP server cục bộ nối web/ với lõi Python
└── README.md
```

## Hướng dẫn cài đặt và chạy

### Yêu cầu môi trường
- **Python 3.10 trở lên** (chỉ dùng thư viện chuẩn, **không cần cài thêm thư viện ngoài**).

### 1. Tải mã nguồn
```bash
git clone https://github.com/trannhuphu7-commits/B05.git
cd B05
```

### 2. Chạy giao diện Web trực quan hóa
```bash
python server.py
```
Sau đó mở trình duyệt và truy cập **`http://127.0.0.1:8000`** *(không mở trực tiếp bằng Live Server vì cần lõi Python xử lý API)*.

### 3. Chạy kiểm thử tự động (Unit Tests)
```bash
python -m unittest discover -s tests -v
```
Kết quả mong đợi: **`Ran 11 tests ... OK`** (kiểm tra 2 CTDL, đúng ví dụ Hình 20 tr. 49 & tr. 50, đuổi dây chuyền `16 MB`, `Cache Bypass`, fuzz 500 bước kiểm tra 3 bất biến).

### 4. Chạy Benchmark 10.000 bước (không GUI)
```bash
python benchmarks/run_benchmarks.py
```
Lệnh này đo song song `LRU` vs `LFU` ở `16 MB` (5 kịch bản) cùng phép quét trần `8 / 16 / 32 MB`, rồi cập nhật `benchmarks/results/summary.csv` và `benchmarks/results/summary.md`.
