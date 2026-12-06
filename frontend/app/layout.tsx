import "./globals.css";
import Navbar from "../components/Navbar";

export const metadata = {
  title: "OpsGenie-Lite · Explainable AIOps",
  description: "Multi-agent AIOps observability, ML anomaly detection, and safe remediation.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-slate-950 text-slate-100">
        <Navbar />
        {children}
      </body>
    </html>
  );
}
