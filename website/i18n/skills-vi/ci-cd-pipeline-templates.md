# Mẫu Pipeline CI/CD cho Kiểm thử Tự động (GitHub Actions, GitLab CI, Jenkins)

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Điều kiện Kích hoạt & Phạm vi

- **Điều kiện kích hoạt:** Sử dụng khi cấu hình GitHub Actions (`.github/workflows/*.yml`), GitLab CI/CD (`.gitlab-ci.yml`), hoặc Jenkins Declarative Pipelines (`Jenkinsfile`) để chia shard ma trận kiểm thử song song, chạy Katalon Runtime Engine (KRE), bộ kiểm thử tải JMeter, hoặc các cổng kiểm soát chất lượng (quality gates) của Synapse Hub.
- **Phạm vi kích hoạt:**
  - Các bộ kiểm thử tự động (Playwright, Cypress, Katalon, Pytest, Newman, JMeter).
  - Chia shard ma trận song song trên các runner và các giai đoạn thực thi.
  - Bảo mật chuỗi cung ứng (supply-chain security), ẩn secret, quản trị thời gian lưu trữ artifact và xác minh Định nghĩa Hoàn thành (DoD) của Quality Gate.

---

## 2. Mục tiêu Loại trừ & Ràng buộc Phạm vi

- **Những điều KHÔNG được làm:**
  - KHÔNG sử dụng các tag action có thể thay đổi chưa được ghim (`@v4`, `@main`) trong GitHub Actions hoặc tag container `:latest` trong GitLab CI; phải ghim cố định vào commit SHA 40 ký tự bất biến và phiên bản image cụ thể.
  - KHÔNG hardcode thông tin xác thực, token riêng tư hoặc license key trong định nghĩa pipeline; chỉ truyền vào thông qua kho lưu trữ secret của nền tảng (`${{ secrets.* }}`, `$KATALON_API_KEY`, Jenkins `credentials()`).
  - KHÔNG cấu hình lưu trữ artifact không giới hạn hoặc bỏ qua bước dọn dẹp sau khi build; giới hạn thời gian lưu trữ từ 7–14 ngày (`retention-days`, `expire_in`, `buildDiscarder`) và gọi `cleanWs()` trong Jenkins.
  - KHÔNG sử dụng Scripted Jenkins Pipeline (`node { ... }`) khi Declarative Pipeline (`pipeline { agent ... }`) đáp ứng được yêu cầu.
- **Ranh giới Skill liên quan:**
  - `verification-before-completion`: Bắt buộc thu thập bằng chứng DoD cục bộ/trong phiên làm việc trước khi tuyên bố hoàn thành.
  - `ci-cd-pipeline-templates` (skill này): Quản lý các mẫu workflow CI/CD thống nhất trên GitHub Actions, GitLab CI và Jenkins.

---

## 3. Quy trình Thực thi Theo Thứ tự

Chọn hồ sơ nền tảng CI mục tiêu, điều chỉnh mẫu từ `examples/` và tích hợp các cổng DoD của Hub vào giai đoạn xác minh:

### Hồ sơ A: GitHub Actions (`.github/workflows/*.yml`)

- Mẫu tham chiếu: [matrix_test_pipeline.yml](examples/matrix_test_pipeline.yml) và [jmeter_perf_pipeline.yml](examples/jmeter_perf_pipeline.yml).
- **Sinh Ma trận Tương thích Được Phê duyệt (ADR-0091):** Đối với ma trận CI Web/Mobile/Desktop đa hệ điều hành (`strategy.matrix.include` và các tag runner GitLab không phải Linux), hãy xuất các workflow đã ghim SHA từ baseline được phê duyệt hoặc ma trận sprint qua `agent-qa lab pairwise emit --matrix <approved.json> --baseline .synapse/compat_baseline.json --out-dir . --targets github,gitlab` thay vì viết thủ công các job ma trận chưa ghim.
- **Ghim Chuỗi cung ứng:** Ghim tất cả chỉ thị `uses:` vào commit SHA 40 ký tự kèm chú thích phiên bản.
- **Thực thi Đồng thời (Concurrency):** Hủy các lượt chạy PR cũ (`concurrency: { group: ${{ github.workflow }}-${{ github.ref }}, cancel-in-progress: true }`).
- **Chia Shard Playwright:** Chạy `npx playwright test --shard=${{ matrix.shard }} --reporter=list,html,junit` với `retention-days: 14` và `if-no-files-found: error`.

<!-- classification: illustrative -->
```yaml
# Supply chain security: pin actions to full 40-character commit SHAs
steps:
  - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4.2.2
  - uses: actions/setup-node@1d0ff469b7ec7b3cb9d8673fde0c81c44821de2a # v4.2.0
    with:
      node-version: 20
      cache: 'npm'
  - run: npm ci && npx playwright test --shard=${{ matrix.shard }} --reporter=list,html,junit
  - uses: actions/upload-artifact@b4b15b8c7c6ac21ea08fcf65892d2ee8f75cf882 # v4.4.3
    if: always()
    with:
      name: playwright-report-shard-${{ strategy.job-index }}
      path: playwright-report/
      if-no-files-found: error
      retention-days: 14
```

### Hồ sơ B: GitLab CI/CD (`.gitlab-ci.yml`)

- Mẫu tham chiếu: [sample_gitlab_ci.yml](examples/sample_gitlab_ci.yml) và [jmeter_gitlab_ci.yml](examples/jmeter_gitlab_ci.yml).
- **Mặc định Giới hạn & Bộ nhớ đệm:** Cấu hình `default.interruptible: true`, `timeout: 30m`, và `.npm-cache` gắn khóa theo `package-lock.json`.
- **Image Đã ghim & Thời hạn:** Ghim `mcr.microsoft.com/playwright:v1.49.0-noble` và `katalonstudio/katalon:9.7.3` (tuyệt đối không dùng `:latest`); thiết lập `artifacts.expire_in: 7 days` và `artifacts.reports.junit`.

<!-- classification: illustrative -->
```yaml
test:playwright:
  stage: test
  image: mcr.microsoft.com/playwright:v1.49.0-noble
  parallel: 4
  variables:
    PLAYWRIGHT_JUNIT_OUTPUT_NAME: test-results/junit-shard-${CI_NODE_INDEX}.xml
  script:
    - npm ci --cache .npm --prefer-offline
    - npx playwright test --shard=${CI_NODE_INDEX}/${CI_NODE_TOTAL} --reporter=list,junit
  artifacts:
    when: always
    expire_in: 7 days
    reports:
      junit: test-results/junit-shard-${CI_NODE_INDEX}.xml
```

### Hồ sơ C: Jenkins Declarative Pipeline (`Jenkinsfile`)

- Mẫu tham chiếu: [Jenkinsfile.example](examples/Jenkinsfile.example).
- **Tùy chọn Declarative:** Bắt buộc cấu hình `timeout(time: 45, unit: 'MINUTES')`, `buildDiscarder(logRotator(numToKeepStr: '15', artifactNumToKeepStr: '10'))`, và `disableConcurrentBuilds()`.
- **Xác minh Shard Sau Build & Vệ sinh Workspace:** Kiểm tra mọi shard Playwright bắt buộc đều xuất ra tệp JUnit XML (`COUNT -ne 2 -> exit 1`), chỉ cho phép kết quả Katalon trống khi `RUN_KATALON != 'true'`, lưu trữ báo cáo với `fingerprint: true`, và chạy `cleanWs deleteDirs: true, notFailBuild: true`.

<!-- classification: illustrative -->
```groovy
post {
    always {
        junit testResults: 'reports/playwright-shard-*.xml', allowEmptyResults: false
        archiveArtifacts artifacts: 'reports/playwright-shard-*.xml, playwright-report/**, Screenshots/FAILED_*.png', allowEmptyArchive: false, fingerprint: true
        cleanWs deleteDirs: true, notFailBuild: true
    }
}
```

### Giai đoạn Xác minh Hub (Tất cả Nền tảng CI)

Đối với bản checkout của Synapse Hub, thêm một job/stage xác minh CI bắt buộc chạy:
1. `python3 tools/core/verify_all.py --mode hub --tier impact`
2. `python3 tools/hub/skillspector.py --scan-skills --strict --format json`

Bảo toàn các mã thoát khác 0 (non-zero exit codes) và xuất các báo cáo đã tạo thành artifact của workflow (`when: always()` / `if: always()`) trước bất kỳ giai đoạn phát hành (release) nào.

---


### Tương đương Thực thi ở Chế độ Client (`ci-cd-pipeline-templates`)
- **Chế độ Dự án Client (`SYNAPSE_MODE=client`):** Các repository client mục tiêu trong `09-ci-and-devops` không đóng gói sẵn `./tools/`; hãy chạy các test runner gốc của dự án hoặc `npx @teevee98/synapse-hub` / `agent-qa verify` thay cho `tools/hub/skillspector.py`.

## 4. Điểm Xác minh & Định nghĩa Hoàn thành (DoD)

1. **Cú pháp & Schema:** Định nghĩa pipeline vượt qua kiểm tra lint YAML/Jenkinsfile của nền tảng.
2. **Chuỗi cung ứng & Secrets:** Toàn bộ GitHub Actions được ghim vào SHA 40 ký tự; toàn bộ container image được ghim vào phiên bản cụ thể; 0 secret bị hardcode.
3. **Tính toàn vẹn Shard & Báo cáo:** Mọi shard ma trận đều xác minh đã xuất JUnit XML và áp dụng giới hạn lưu trữ artifact (`<= 14` ngày).
4. **Tương đương Cổng Hub:** Giai đoạn xác minh CI thực thi `verify_all.py` và `skillspector.py --strict` mà không che giấu bất kỳ lỗi nào.

---

## 5. Giao thức Bàn giao

- **Sản phẩm bàn giao:** Các định nghĩa `.github/workflows/*.yml`, `.gitlab-ci.yml`, hoặc `Jenkinsfile` sẵn sàng cho production và các mẫu trong `examples/`.
- **Subagent tiếp theo:** test-runner / quality-gatekeeper
- **Định dạng đầu ra:** Đặc tả pipeline CI/CD hợp lệ, tuân thủ các chuẩn mực cơ sở về bảo mật và chia shard của doanh nghiệp.
