import type { Metadata } from "next";
import Link from "next/link";
import { Bricolage_Grotesque, Geist_Mono, Schibsted_Grotesk } from "next/font/google";
import "./globals.css";

const body = Schibsted_Grotesk({ variable: "--font-body", subsets: ["latin"] });
const heading = Bricolage_Grotesque({ variable: "--font-heading", subsets: ["latin"] });
const code = Geist_Mono({ variable: "--font-code", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "AgentBridge",
  description: "Find where an AI agent would help in your code, without changing it.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${body.variable} ${heading.variable} ${code.variable} h-full antialiased`}>
      {/* browser extensions such as Grammarly add attributes to <body> before React loads */}
      <body className="min-h-full" suppressHydrationWarning>
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:absolute focus:z-10 focus:m-2 focus:rounded-md focus:bg-surface focus:p-3"
        >
          Skip to content
        </a>
        <header className="bg-sky text-ink">
          <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 pt-2 sm:px-8">
            <Link href="/" className="flex min-h-14 items-center gap-2 font-display text-lg font-bold tracking-tight sm:text-xl">
              <svg
                viewBox="0 0 32 20"
                className="h-5 w-8 text-signal"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.4"
                strokeLinecap="round"
                aria-hidden="true"
              >
                <path d="M1.5 15.5h29M8 18.5V3M24 18.5V3M1.5 11C5 10.5 7 7.5 8 3c2 8 14 8 16 0 1 4.5 3 7.5 6.5 8" />
              </svg>
              AgentBridge
            </Link>
            <nav aria-label="Main" className="flex text-sm font-medium">
              <Link href="/" className="flex min-h-14 items-center px-2.5 whitespace-nowrap text-sky-muted sm:px-3 hover:text-ink">
                Projects
              </Link>
              <Link
                href="/label"
                className="-mr-2.5 sm:-mr-3 flex min-h-14 items-center px-2.5 whitespace-nowrap text-sky-muted sm:px-3 hover:text-ink"
              >
                <span className="sm:hidden">Label</span>
                <span className="hidden sm:inline">Label functions</span>
              </Link>
            </nav>
          </div>
        </header>
        <main id="main">{children}</main>
      </body>
    </html>
  );
}
