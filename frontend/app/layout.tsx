import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import TeacherSession from "./teacher-session";
import "./globals.css";

const inter = localFont({
  src: "./fonts/inter-latin.woff2",
  weight: "400 750",
  display: "swap",
  variable: "--font-inter",
});

export const metadata: Metadata = {
  title: "MarkWise",
  description: "Upload exam papers, review marks, and download student reports.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: "#ffffff",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en" className={inter.variable}><body><TeacherSession>{children}</TeacherSession></body></html>;
}
