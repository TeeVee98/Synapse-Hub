# Hướng Dẫn Tích Hợp CI/CD — Synapse-Hub Enterprise QA

[🇻🇳 Tiếng Việt](CI_CD_INTEGRATION.md) | [🇬🇧 English Edition](CI_CD_INTEGRATION.en.md)

Tài liệu này hướng dẫn cách đưa các cổng kiểm định chất lượng của Synapse Hub (`verify_all.py`, `infer_linter`, bộ micro-mutation và kiểm tra Clean POM) trực tiếp vào đường ống CI/CD của dự án test mà không phụ thuộc vào môi trường máy cá nhân.

---

## 1. Tích Hợp Chạy Ngay Qua Lệnh NPX (Khuyên Dùng)

Do `synapse-hub` được phát hành sẵn trên NPM Registry và GitHub Packages, pipeline CI của dự án không cần clone repo Hub về máy. Lệnh `npx` sẽ tự động tải và kích hoạt CLI tức thì.

### Đường Ống GitHub Actions (`.github/workflows/synapse_qa.yml`)

```yaml
name: Synapse QA Quality Gate

on:
  push:
    branches: [ main, develop, master ]
  pull_request:
    branches: [ main, develop, master ]

jobs:
  quality-gate:
    name: Kiểm Định 10 Cổng Chất Lượng DoD
    runs-on: ubuntu-latest
    steps:
      - name: Checkout Mã Nguồn Dự Án
        uses: actions/checkout@v4

      - name: Cài Đặt Node.js & Python
        uses: actions/setup-node@v4
        with:
          node-version: 20
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'

      - name: Chạy Kiểm Định 10 Cổng Chất Lượng
        run: npx @teevee98/synapse-hub verify
```

### Đường Ống GitLab CI (`.gitlab-ci.yml`)

```yaml
synapse-qa-gate:
  stage: test
  image: node:20-bookworm
  before_script:
    - apt-get update && apt-get install -y python3 python3-pip
  script:
    - npx @teevee98/synapse-hub verify
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
```

---

## 2. Chạy bản phát hành Docker đã xác minh

Dùng Docker Compose v2, GitHub CLI đã đăng nhập và một bản mã nguồn Hub đáng tin cậy. Đặt `HUB_TAG` và `HUB_DIGEST` thành tag phát hành và digest đầy đủ có tiền tố `sha256:`. Trước khi chạy image, script kiểm tra kho GitHub, workflow ký, tag và chứng thực nguồn gốc bản dựng. Với image riêng tư, đăng nhập Docker vào GHCR bằng tài khoản có quyền đọc.

Tạo thư mục báo cáo riêng bên ngoài cây mã nguồn. Cấp cho UID 10001 quyền ghi vào thư mục đó và quyền đọc đầu vào. Trên Linux hỗ trợ ACL, sau khi tạo thư mục báo cáo, có thể cấp quyền bằng `setfacl -m u:10001:rwx "$SYNAPSE_REPORTS_DIR"`.

```sh
export SYNAPSE_TARGET_DIR=/absolute/path/to/project
export SYNAPSE_REPORTS_DIR=/absolute/path/to/hub-reports
mkdir -p "$SYNAPSE_REPORTS_DIR"
scripts/run-verified-release.sh "$HUB_TAG" "$HUB_DIGEST" verify
```

Cả năm dịch vụ sao chép đầu vào chỉ đọc vào vùng làm việc tạm 768 MiB. Chỉ các tệp trong `reports/` được giữ lại trên máy chủ. Mỗi dịch vụ chạy ngoại tuyến với hai CPU, 2 GiB RAM, tối đa 256 tiến trình và thời hạn 30 phút.

Với GitLab CI và Jenkins, cài Docker và GitHub CLI trên runner. Đặt `HUB_CHECKOUT` thành đường dẫn đến bản mã Hub đáng tin cậy và cấp một thư mục `SYNAPSE_REPORTS_DIR` riêng cho từng job.

```yaml
# GitLab CI
hub-verify:
  script:
    - export SYNAPSE_TARGET_DIR="$CI_PROJECT_DIR"
    - '"$HUB_CHECKOUT/scripts/run-verified-release.sh" "$HUB_TAG" "$HUB_DIGEST" verify'
```

```groovy
// Jenkins
stage('Verify') {
    steps {
        sh 'export SYNAPSE_TARGET_DIR="$WORKSPACE"; "$HUB_CHECKOUT/scripts/run-verified-release.sh" "$HUB_TAG" "$HUB_DIGEST" verify'
    }
}
```

Khi phát triển cục bộ, chạy các lệnh sau từ thư mục Hub với cùng cấu hình đầu vào và thư mục báo cáo.

```sh
docker compose build verify
docker compose run --rm verify
docker compose run --rm lint
docker compose run --rm shell
```

## 3. Tích Hợp Dạng Git Submodule (Dành Cho Mạng Nội Bộ / Không Có Internet)

Nếu hệ thống mạng nội bộ công ty bị chặn truy cập ra ngoài internet hoặc NPM registry công khai, bạn có thể gắn `Synapse-Hub` như một Git Submodule bên trong repo của dự án test:

```bash
# Thêm submodule vào thư mục dự án test
git submodule add https://github.com/TeeVee98/Synapse-Hub.git .synapse-hub
```

Trong file cấu hình pipeline CI:
```bash
git submodule update --init --recursive
python .synapse-hub/tools/core/verify_all.py
```

---

## 4. Cài Đặt Trực Tiếp Bằng Pip Từ Git

Với các runner CI đã có sẵn môi trường Python 3.10+, bạn có thể cài đặt `synapse-hub` trực tiếp từ Git repository:

```bash
pip install git+https://github.com/TeeVee98/Synapse-Hub.git
agent-qa verify
```

---

## 5. Các Lệnh Thường Dùng Trên CI

| Lệnh NPX | Lệnh Docker Container | Mục Đích | Điều Kiện Vượt Qua / Mã Thoát |
| :--- | :--- | :--- | :--- |
| `npx @teevee98/synapse-hub verify` | `scripts/run-verified-release.sh "$HUB_TAG" "$HUB_DIGEST" verify` | Chạy toàn diện 10 Cổng Chất Lượng DoD | Trả về `0` nếu toàn bộ PASS; báo lỗi khác 0 nếu có bất kỳ cổng nào FAIL. |
| `npx @teevee98/synapse-hub lint` | `scripts/run-verified-release.sh "$HUB_TAG" "$HUB_DIGEST" lint` | Bắt lỗi tĩnh Meta Infer-style và test pass ảo | Fail ngay nếu có test 0 câu assert hoặc try-catch nuốt lỗi. |
| `npx @teevee98/synapse-hub mutate --min-score 80` | `scripts/run-verified-release.sh "$HUB_TAG" "$HUB_DIGEST" mutate --min-score 80` | Kiểm tra độ nhạy của các câu assert bằng Micro-Mutation | Fail nếu điểm diệt đột biến của test < 80%. |
| `npx @teevee98/synapse-hub analyze` | `scripts/run-verified-release.sh "$HUB_TAG" "$HUB_DIGEST" analyze` | Báo cáo kiểm toán sức khỏe dự án 5-trong-1 | Xuất điểm đánh giá và file báo cáo JSON/Markdown cho team. |
