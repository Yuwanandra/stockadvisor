import type { Metadata } from "next";
import "@fontsource/young-serif/400.css";
import "@fontsource-variable/public-sans";
import "./globals.css";

export const metadata: Metadata = { title: "StockAdvisor", description: "A private, local-first portfolio assessor with explained charts and AI second opinions." };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
