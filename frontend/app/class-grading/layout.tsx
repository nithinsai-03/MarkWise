import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = {
  title: "Class grading | MarkWise",
  description: "Group student answer sheets and review draft marks for a class exam.",
};

export default function ClassGradingLayout({ children }: { children: ReactNode }) {
  return children;
}
