import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "Trợ lý tài liệu",
  description:
    "Hỏi đáp tài liệu và bảng tính có trích dẫn cho doanh nghiệp nhỏ",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="vi">
      <body>{children}</body>
    </html>
  );
}
