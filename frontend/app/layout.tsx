import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Answer Sheet Reader | MarkWise",
  description: "Review English handwriting from CBSE exam scans, page by page.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
