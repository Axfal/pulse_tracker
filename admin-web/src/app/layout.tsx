import type { Metadata } from "next";
import localFont from "next/font/local";
import "./globals.css";

const jakarta = localFont({
  src: [
    { path: "../fonts/PlusJakartaSans-Regular.ttf", weight: "400", style: "normal" },
    { path: "../fonts/PlusJakartaSans-Medium.ttf", weight: "500", style: "normal" },
    { path: "../fonts/PlusJakartaSans-SemiBold.ttf", weight: "600", style: "normal" },
    { path: "../fonts/PlusJakartaSans-Bold.ttf", weight: "700", style: "normal" },
  ],
  variable: "--font-jakarta",
});

const mono = localFont({
  src: [
    { path: "../fonts/JetBrainsMono-Regular.ttf", weight: "400", style: "normal" },
    { path: "../fonts/JetBrainsMono-Medium.ttf", weight: "500", style: "normal" },
    { path: "../fonts/JetBrainsMono-SemiBold.ttf", weight: "600", style: "normal" },
  ],
  variable: "--font-mono",
});

export const metadata: Metadata = {
  title: "Pulse Tracker — Admin Control Panel",
  description:
    "Real-time team activity monitoring, user credentials, tracking policy, and desktop installer distribution.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={`${jakarta.variable} ${mono.variable}`}>
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
