## Mẫu pipeline CI/CD cho kiểm thử tự động

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Cấu hình GitHub Actions (`.github/workflows/*.yml`), GitLab CI/CD (`.gitlab-ci.yml`) hoặc Jenkins Declarative Pipeline (`Jenkinsfile`) để chạy song song nhiều shard Playwright, Katalon KRE, JMeter và gắn các cổng chất lượng Synapse Hub vào pipeline.
- **Phạm vi:** Các bộ test Playwright, Cypress, Katalon, Pytest, Newman, JMeter cùng chính sách bảo mật supply-chain, che secret và lưu giữ artifact có thời hạn.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không dùng tag mềm dễ thay đổi (`@v4`, `@main`) trong GitHub Actions hay tag `:latest` cho Docker image; luôn khóa cứng bằng commit SHA 40 ký tự và phiên bản image cụ thể.
  - Không viết cứng mật khẩu, token hay license key trong file pipeline; chỉ nạp qua kho secret của nền tảng (`${{ secrets.* }}`, `$KATALON_API_KEY`, Jenkins `credentials()`).
  - Không lưu artifact vô thời hạn hoặc bỏ qua bước dọn workspace; giới hạn lưu giữ `7–14` ngày (`retention-days`, `expire_in`, `buildDiscarder`) và gọi `cleanWs()` trên Jenkins.
  - Không dùng Jenkins Scripted Pipeline (`node { ... }`) khi Declarative Pipeline (`pipeline { agent ... }`) đã đáp ứng tốt.
- **Phân tách với kỹ năng lân cận:** `verification-before-completion` kiểm soát bằng chứng chạy lệnh ở phiên cục bộ; kỹ năng này cung cấp cấu hình CI/CD chuẩn cho GitHub Actions, GitLab CI và Jenkins.

### 3. Quy trình thực thi

#### Cấu hình A: GitHub Actions (`.github/workflows/*.yml`)

- Khóa mọi `uses:` bằng commit SHA 40 ký tự kèm comment phiên bản.
- Hủy các lượt chạy cũ trên cùng PR bằng `concurrency: { cancel-in-progress: true }`.
- Chia shard Playwright (`--shard=${{ matrix.shard }}`), xuất báo cáo HTML/JUnit và giữ artifact tối đa 14 ngày với `if-no-files-found: error`.

```yaml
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

#### Cấu hình B: GitLab CI/CD (`.gitlab-ci.yml`)

- Bật `default.interruptible: true`, đặt `timeout: 30m` và cache `.npm-cache` theo `package-lock.json`.
- Khóa phiên bản image cụ thể (ví dụ `mcr.microsoft.com/playwright:v1.49.0-noble`), không dùng `:latest`, và đặt `expire_in: 7 days`.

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

#### Cấu hình C: Jenkins Declarative Pipeline (`Jenkinsfile`)

- Khai báo `timeout(time: 45, unit: 'MINUTES')`, `buildDiscarder(...)` và `disableConcurrentBuilds()`.
- Kiểm tra đủ file JUnit XML từ tất cả shard bắt buộc (`allowEmptyResults: false`), lưu artifact kèm `fingerprint: true` và dọn sạch workspace bằng `cleanWs`.

```groovy
post {
    always {
        junit testResults: 'reports/playwright-shard-*.xml', allowEmptyResults: false
        archiveArtifacts artifacts: 'reports/playwright-shard-*.xml, playwright-report/**, Screenshots/FAILED_*.png', allowEmptyArchive: false, fingerprint: true
        cleanWs deleteDirs: true, notFailBuild: true
    }
}
```

#### Bước cổng kiểm định Synapse Hub (áp dụng cho mọi nền tảng CI)

Trên checkout của Synapse Hub, thêm stage kiểm định bắt buộc chạy:
1. `python3 tools/core/verify_all.py --mode hub --tier impact`
2. `python3 tools/core/skillspector.py --scan-skills --strict --format json`

> **Chế độ Client (`SYNAPSE_MODE=client`):** Trên repo dự án khách hàng, dùng `npx @teevee98/synapse-hub verify` hoặc GitHub Action `TeeVee98/Synapse-Hub@v5` thay cho `./tools/`.

### 4. Tiêu chí nghiệm thu (DoD)

1. File cấu hình pipeline hợp lệ cú pháp YAML / Jenkinsfile.
2. 100% GitHub Actions khóa SHA 40 ký tự, container image khóa phiên bản cụ thể, 0 secret viết cứng.
3. Mọi shard đều kiểm chứng có file JUnit XML và giới hạn thời gian lưu artifact `<= 14` ngày.
4. Cổng kiểm định giữ nguyên mã lỗi khác 0 khi fail, không nuốt lỗi.

### 5. Bàn giao

- **Đầu ra:** File `.github/workflows/*.yml`, `.gitlab-ci.yml` hoặc `Jenkinsfile` sẵn sàng dùng trong production.
- **Bước tiếp theo:** `test-runner` / `quality-gatekeeper`.
