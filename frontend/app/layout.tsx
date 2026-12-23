import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: "Twiggy Genie · Dinner, sorted.",
  description:
    "A conversational food-ordering demo with transparent tools and explicit order confirmation.",
};
export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
