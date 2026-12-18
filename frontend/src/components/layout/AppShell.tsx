import type { ReactNode } from "react";
import { Sidebar } from "./Sidebar";
import { TopBar } from "./TopBar";
import "./layout.css";

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <div className="app-container">
      <Sidebar />
      <div style={{ flexGrow: 1, minWidth: 0 }}>
        <TopBar />
        <main className="main-content scrollable">{children}</main>
      </div>
    </div>
  );
}
