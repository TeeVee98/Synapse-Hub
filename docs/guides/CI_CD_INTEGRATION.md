# Hướng dẫn tích hợp CI/CD

[🇻🇳 Tiếng Việt](CI_CD_INTEGRATION.md) | [🇬🇧 English Edition](CI_CD_INTEGRATION.en.md)

Tài liệu này hướng dẫn cách đưa các cổng kiểm định chất lượng của Synapse Hub (`verify_all.py`, `infer_linter`, bộ micro-mutation và kiểm tra Clean POM) trực tiếp vào đường ống CI/CD của dự án test mà không phụ thuộc vào môi trường máy cá nhân.

---

## 1. GitHub Action (chú thích dòng trên PR và báo cáo SARIF)

Thêm bước sau vào `.github/workflows/synapse_qa.yml` để chạy 11 cổng kiểm định, gắn chú thích trực tiếp lên dòng lỗi trên PR và tải báo cáo SARIF v2.1.0 lên GitHub Security:

```yaml
name: Synapse QA Quality Gates

on:
  push:
    branches: [ main ]
  pull_request:
    branches: [ main ]

permissions:
  contents: read
  security-events: write
  pull-requests: write

jobs:
  quality-gate:
    name: 11 Cổng Kiểm Định DoD & SARIF
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Run Synapse Hub Checks
        uses: TeeVee98/Synapse-Hub@v10.5.0
        with:
          mode: target
          pr-annotations: both
          pr-comment: "true"
          upload-sarif: "true"
          sarif-file: reports/synapse_quality.sarif
```

## 2. Tích hợp nhanh qua NPX

Do `synapse-hub` đã phát hành trên NPM Registry và GitHub Packages, pipeline CI không cần clone repo Hub về máy.

### Đường ống GitHub Actions (`.github/workflows/synapse_qa.yml`)

```yaml
name: Synapse QA Quality Gate

on:
  push:
    branches: [ main, develop, master ]
  pull_request:
    branches: [ main, develop, master ]

jobs:
  quality-gate:
    name: Kiểm Định 11 Cổng Chất Lượng DoD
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

      - name: Chạy Kiểm Định 11 Cổng Chất Lượng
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

### 2.1 Xác Minh Standalone Binaries & Gói Phát Hành GitHub Release (SLSA Provenance)

Mọi bản phát hành gắn tag (`v*`) đều ký chứng thực OIDC SLSA v1 (`actions/attest`) cho cả 3 tệp binary độc lập (`synapse-linux-x64`, `synapse-macos-arm64`, `synapse-windows-x64.exe`), các gói nén phát hành (`.tar.gz`, `.zip`) và tệp SBOM (`synapse_hub_sbom.spdx.json`). Kiểm tra chứng thực trước khi chạy tệp tải về:

```sh
# Xác minh standalone binary do build_binaries.yml ký
gh attestation verify ./synapse-linux-x64 \
  --repo TeeVee98/Synapse-Hub \
  --signer-workflow TeeVee98/Synapse-Hub/.github/workflows/build_binaries.yml \
  --source-ref "refs/tags/$HUB_TAG" \
  --predicate-type https://slsa.dev/provenance/v1 \
  --deny-self-hosted-runners

# Xác minh gói phát hành hoặc SPDX SBOM do release.yml ký
gh attestation verify ./synapse_hub_sbom.spdx.json \
  --repo TeeVee98/Synapse-Hub \
  --signer-workflow TeeVee98/Synapse-Hub/.github/workflows/release.yml \
  --source-ref "refs/tags/$HUB_TAG" \
  --predicate-type https://slsa.dev/provenance/v1 \
  --deny-self-hosted-runners
```

### 2.2 Tự Động Làm Mới Lockfile Đa Nền Tảng & Vá CVE Hàng Tuần

Workflow `.github/workflows/lockfile_cve_refresh.yml` chạy định kỳ 03:00 UTC thứ Hai hàng tuần (hỗ trợ chạy thử thủ công `workflow_dispatch` với `dry_run: true`):

- Cài đặt `uv` theo chế độ hermetic qua `--require-hashes --only-binary=:all: -r .github/release-tools/uv.lock` trong job chỉ đọc (`persist-credentials: false`).
- Làm mới `requirements.lock` và `.github/release-tools/pyinstaller.lock` đa nền tảng (Linux, macOS, Windows; Python 3.10–3.12), kiểm định offline bằng `tools/lint/lockfile_hash_auditor.py --check`, quét `pip-audit` trước/sau và chạy quality gates + unit tests.
- Mở hoặc cập nhật 1 PR gom duy nhất trên nhánh `chore/lockfile-cve-refresh` (tự gắn nhãn `security` khi có CVE được vá) qua job publish tách biệt có kiểm tra SHA-256 patch và allowlist cứng đúng 2 tệp lockfile.
- Đính kèm bảng rà soát các gói `apt-get` đang pin trong `Dockerfile` vào nội dung PR để đội ngũ kiểm tra thủ công định kỳ mà không làm vỡ tương thích ABI của Chromium/Bookworm.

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
| `npx @teevee98/synapse-hub verify` | `scripts/run-verified-release.sh "$HUB_TAG" "$HUB_DIGEST" verify` | Chạy đủ 11 Cổng Chất Lượng DoD | Trả về `0` nếu toàn bộ PASS. Báo lỗi khác 0 nếu có cổng FAIL. |
| `npx @teevee98/synapse-hub lint` | `scripts/run-verified-release.sh "$HUB_TAG" "$HUB_DIGEST" lint` | Quét lỗi tĩnh AST và test pass ảo | Fail ngay nếu có test 0 câu assert hoặc try-catch nuốt lỗi. |
| `npx @teevee98/synapse-hub mutate --min-score 80` | `scripts/run-verified-release.sh "$HUB_TAG" "$HUB_DIGEST" mutate --min-score 80` | Kiểm tra độ nhạy của các câu assert bằng Micro-Mutation | Fail nếu điểm diệt đột biến của test < 80%. |
| `npx @teevee98/synapse-hub analyze` | `scripts/run-verified-release.sh "$HUB_TAG" "$HUB_DIGEST" analyze` | Báo cáo kiểm toán sức khỏe dự án 5-trong-1 | Xuất điểm đánh giá và file báo cáo JSON/Markdown cho team. |
