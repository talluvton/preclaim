import type { Metadata } from "next";
import { Heebo } from "next/font/google";
import "./globals.css";

const heebo = Heebo({
  variable: "--font-heebo",
  subsets: ["hebrew", "latin"],
});

export const metadata: Metadata = {
  title: "הכנת כתב תביעה",
  description: "הכנת טיוטת כתב תביעה לבית משפט לתביעות קטנות",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="he" dir="rtl" className={`${heebo.variable} h-full antialiased`}>
      <body className="h-full bg-slate-50 font-sans text-slate-900">{children}</body>
    </html>
  );
}
