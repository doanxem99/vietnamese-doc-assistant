import Link from "next/link";

export const dynamic = "force-dynamic";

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
          Trợ lý tài liệu xử lý tài liệu và bảng tính bạn tải lên để trả lời câu
          hỏi có trích dẫn. Trang này nêu rõ nơi dữ liệu được lưu và nhà cung
          cấp mô hình nào nhận nội dung của bạn.
        </p>

        <section className="mt-5 rounded-md border border-line bg-surface p-4">
          <h3 className="text-sm font-semibold text-ink">
            Dữ liệu được lưu ở đâu?
          </h3>
          <ul className="mt-2 list-disc space-y-2 pl-5 text-sm leading-relaxed text-ink">
            <li>
              Tệp gốc, bản sao đã làm sạch và mã trích dẫn được lưu trên ổ đĩa
              của máy chủ ứng dụng, trong Docker volume{" "}
              <code>/data/uploads</code>.
            </li>
            <li>
              Biểu đồ và tệp đầu ra từ <code>run_python</code> được lưu trên
              cùng máy chủ trong Docker volume <code>/data/artifacts</code>.
            </li>
            <li>
              Cơ sở dữ liệu PostgreSQL với phần mở rộng <code>pgvector</code>{" "}
              lưu tài khoản, không gian làm việc, tệp, đoạn văn, embedding, hội
              thoại, phản hồi và nhật ký chạy.
            </li>
          </ul>
        </section>

        <section className="mt-4 rounded-md border border-line bg-surface p-4">
          <h3 className="text-sm font-semibold text-ink">
            Mô hình nào nhận nội dung?
          </h3>
          <p className="mt-2 max-w-prose text-sm leading-relaxed text-ink">
            Ứng dụng dùng nhà cung cấp OpenCode Go qua{" "}
            <code>OPENCODE_BASE_URL</code> ({providerBaseUrl}). Câu hỏi, đoạn
            tài liệu tìm được và kết quả mã Python cần thiết được gửi tới mô
            hình trò chuyện mạnh <code>LLM_MODEL</code> ({chatModel}) cho câu
            hỏi phức tạp hoặc mô hình rẻ hơn <code>CHEAP_LLM_MODEL</code> (
            {cheapModel}) cho câu hỏi đơn giản; câu hỏi và nội dung tài liệu
            được gửi tới mô hình embedding <code>EMBEDDING_MODEL</code> (
            {embeddingModel}). Không có nhà cung cấp mô hình nào khác được cấu
            hình trong ứng dụng này.
          </p>
        </section>

        <section className="mt-4 rounded-md border border-line bg-surface p-4">
          <h3 className="text-sm font-semibold text-ink">
            Cookie và xóa dữ liệu
          </h3>
          <ul className="mt-2 list-disc space-y-2 pl-5 text-sm leading-relaxed text-ink">
            <li>
              Cookie phiên đăng nhập chỉ dùng để nhận diện tài khoản của bạn;
              cookie được đặt <code>HttpOnly</code> và không chứa mật khẩu.
            </li>
            <li>
              Nút <strong>Xóa toàn bộ dữ liệu</strong> trong trang Tài khoản xóa
              tài khoản, các không gian làm việc, tệp, đoạn văn, embedding, hội
              thoại, phản hồi, nhật ký chạy và tệp đầu ra của bạn khỏi cơ sở dữ
              liệu và ổ đĩa.
            </li>
            <li>
              Không tải tài liệu thật của khách hàng lên hệ thống thử nghiệm; dữ
              liệu mẫu trong kho mã là dữ liệu tổng hợp. Trước khi dùng cho
              doanh nghiệp thật, hãy kiểm tra yêu cầu pháp luật Việt Nam về bảo
              vệ dữ liệu cá nhân.
            </li>
          </ul>
        </section>
      </article>
    </main>
  );
}
