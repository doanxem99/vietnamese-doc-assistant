import Link from "next/link";

export const dynamic = "force-dynamic";

const BACKUP_RETENTION_DAYS = "14";

export default function PrivacyPage() {
  const providerBaseUrl =
    process.env.OPENCODE_BASE_URL?.trim() || "https://opencode.ai/inference/go";
  const chatModel = process.env.LLM_MODEL?.trim() || "deepseek-v4.1-flash";
  const cheapModel = process.env.CHEAP_LLM_MODEL?.trim() || "hy4-flash";
  const embeddingModel =
    process.env.EMBEDDING_MODEL?.trim() || "text-embedding-3-small";

  return (
    <main className="min-h-screen bg-bg px-4 py-6">
      <article className="mx-auto w-full max-w-2xl">
        <header className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 border-b border-line pb-3">
          <h1 className="text-base font-semibold text-ink">Trợ lý tài liệu</h1>
          <nav
            aria-label="Điều hướng"
            className="flex gap-3 text-xs font-medium"
          >
            <Link
              href="/login"
              className="inline-flex min-h-8 items-center text-accent-strong underline underline-offset-2 hover:text-ink"
            >
              Đăng nhập
            </Link>
            <Link
              href="/"
              className="inline-flex min-h-8 items-center text-accent-strong underline underline-offset-2 hover:text-ink"
            >
              Trang làm việc
            </Link>
          </nav>
        </header>

        <h2 className="mt-4 text-lg font-semibold text-ink">
          Chính sách dữ liệu và quyền riêng tư
        </h2>
        <p className="mt-2 max-w-prose text-sm leading-relaxed text-ink">
          Trang này giải thích bằng ngôn ngữ đơn giản những dữ liệu bạn đưa vào
          ứng dụng, ai nhận được nội dung đó và dữ liệu được giữ trong bao lâu.
        </p>

        <section className="mt-5 rounded-md border border-line bg-surface p-4">
          <h3 className="text-sm font-semibold text-ink">
            Ứng dụng lưu những gì?
          </h3>
          <ul className="mt-2 max-w-prose list-disc space-y-2 pl-5 text-sm leading-relaxed text-ink">
            <li>
              Tệp bạn tải lên như hợp đồng, bảng giá, hóa đơn và bảng tính, cùng
              bản sao đã làm sạch nếu bạn đồng ý làm sạch bảng tính.
            </li>
            <li>
              Câu hỏi, câu trả lời, lịch sử trò chuyện, phản hồi và mã cùng kết
              quả tính toán.
            </li>
            <li>Biểu đồ và tệp đầu ra do phần tính toán tạo ra.</li>
            <li>
              Email đăng nhập và trạng thái phiên làm việc. Mật khẩu chỉ được
              lưu dưới dạng đã băm, không lưu mật khẩu gốc.
            </li>
          </ul>
        </section>

        <section className="mt-4 rounded-md border border-line bg-surface p-4">
          <h3 className="text-sm font-semibold text-ink">
            Ai nhận nội dung của bạn?
          </h3>
          <p className="mt-2 max-w-prose text-sm leading-relaxed text-ink">
            Để soạn câu trả lời và tìm đúng đoạn tài liệu, nội dung câu hỏi, các
            đoạn tài liệu tìm được và kết quả tính toán cần thiết được gửi tới
            nhà cung cấp AI bên ngoài là OpenCode Go. Khi tải tệp lên, nội dung
            tệp cũng được gửi tới OpenCode Go để tạo chỉ mục tìm kiếm. Không có
            nhà cung cấp nào khác được cấu hình trong ứng dụng này.
          </p>
        </section>

        <section className="mt-4 rounded-md border border-line bg-surface p-4">
          <h3 className="text-sm font-semibold text-ink">
            Dữ liệu được giữ bao lâu?
          </h3>
          <ul className="mt-2 max-w-prose list-disc space-y-2 pl-5 text-sm leading-relaxed text-ink">
            <li>
              Tệp, lịch sử trò chuyện và kết quả tính toán được giữ cho tới khi
              bạn xóa tệp, xóa không gian làm việc hoặc xóa tài khoản. Cookie
              đăng nhập hết hạn sau 7 ngày.
            </li>
            <li>
              Khi bạn xóa tài khoản, dữ liệu trực tiếp của bạn được xóa khỏi cơ
              sở dữ liệu và ổ đĩa ngay lập tức. Bản sao lưu tự động trên máy chủ
              vẫn giữ bản sao cơ sở dữ liệu và tệp đã tải lên tối đa 14 ngày
              theo chính sách lưu trữ. Sau 14 ngày, các bản sao lưu cũ bị xóa
              theo cùng thời hạn.
            </li>
            <li>
              Nếu quản trị viên khôi phục một bản sao lưu, tài khoản đã xóa có
              thể xuất hiện lại; hãy xóa lại tài khoản đó sau khi khôi phục.
            </li>
            <li>
              Bản sao lưu nằm trên máy chủ của ứng dụng; quản trị viên có thể
              sao chép chúng sang máy khác để dự phòng.
            </li>
            <li>
              Không tải tài liệu thật của khách hàng lên hệ thống thử nghiệm; dữ
              liệu mẫu trong kho mã là dữ liệu tổng hợp. Trước khi dùng cho
              doanh nghiệp thật, hãy kiểm tra yêu cầu pháp luật Việt Nam về bảo
              vệ dữ liệu cá nhân.
            </li>
          </ul>
        </section>

        <section className="mt-4 rounded-md border border-line bg-surface p-4">
          <h3 className="text-sm font-semibold text-ink">
            Cookie và nút xóa dữ liệu
          </h3>
          <ul className="mt-2 max-w-prose list-disc space-y-2 pl-5 text-sm leading-relaxed text-ink">
            <li>
              Cookie phiên đăng nhập chỉ dùng để nhận diện tài khoản của bạn;
              cookie được đặt <code>HttpOnly</code>, không chứa mật khẩu và hết
              hạn sau 7 ngày.
            </li>
            <li>
              Nút <strong>Xóa toàn bộ dữ liệu</strong> trong trang Tài khoản xóa
              tài khoản, các không gian làm việc, tệp, đoạn văn, embedding, hội
              thoại, phản hồi, nhật ký chạy và tệp đầu ra của bạn khỏi cơ sở dữ
              liệu và ổ đĩa. Bản sao lưu tự động được giữ tối đa 14 ngày như nêu
              trên.
            </li>
          </ul>
        </section>

        <section className="mt-4 rounded-md border border-line bg-surface p-4">
          <h3 className="text-sm font-semibold text-ink">
            Chi tiết kỹ thuật cho quản trị viên
          </h3>
          <ul className="mt-2 max-w-prose list-disc space-y-2 pl-5 text-xs leading-relaxed text-muted">
            <li>
              Tệp gốc, bản sao đã làm sạch và mã trích dẫn nằm trên ổ đĩa máy
              chủ trong Docker volume <code>/data/uploads</code>; biểu đồ và tệp
              đầu ra từ <code>run_python</code> nằm trong{" "}
              <code>/data/artifacts</code>.
            </li>
            <li>
              PostgreSQL với phần mở rộng <code>pgvector</code> lưu tài khoản,
              không gian làm việc, tệp, đoạn văn, embedding, hội thoại, phản hồi
              và nhật ký chạy.
            </li>
            <li>
              Bản sao lưu hằng ngày nằm trong <code>BACKUP_DIR</code>: bản dump
              PostgreSQL định dạng custom và một tệp nén dữ liệu chứa{" "}
              <code>uploads</code> cùng <code>artifacts</code>. Cả hai được giữ
              theo <code>BACKUP_RETENTION_DAYS</code> (mặc định{" "}
              {BACKUP_RETENTION_DAYS} ngày). Sau khi khôi phục bản sao lưu, xóa
              lại tài khoản đã xóa nếu cần.
            </li>
            <li>
              Ứng dụng dùng OpenCode Go qua <code>OPENCODE_BASE_URL</code> (
              {providerBaseUrl}). Câu hỏi, đoạn tài liệu tìm được và kết quả mã
              Python cần thiết được gửi tới mô hình <code>LLM_MODEL</code> (
              {chatModel}) cho câu hỏi phức tạp hoặc{" "}
              <code>CHEAP_LLM_MODEL</code> ({cheapModel}) cho câu hỏi đơn giản;
              câu hỏi và nội dung tài liệu được gửi tới mô hình embedding{" "}
              <code>EMBEDDING_MODEL</code> ({embeddingModel}).
            </li>
          </ul>
        </section>
      </article>
    </main>
  );
}
