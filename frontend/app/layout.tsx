import type { Metadata } from "next";
import type { ReactNode } from "react";
import Shell from "@/components/Shell";
import { OptimaProvider } from "@/hooks/useOptima";
import "./globals.css";

export const metadata: Metadata = {
  title: "OPTIMA: Enterprise Process Optimizer",
  description: "Process mining, bottleneck analysis, prediction and optimisation for operational event logs.",
  icons: { icon: "/icon.svg" },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en"><body className="font-sans antialiased"><OptimaProvider><Shell>{children}</Shell></OptimaProvider></body></html>;
}
