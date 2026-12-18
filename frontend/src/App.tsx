import { AppShell } from "./components/layout/AppShell";
import { ChatWidget } from "./components/chat/ChatWidget";
import { Toast } from "./components/common/Toast";
import { HistoryPage } from "./pages/HistoryPage";

export default function App() {
  return (
    <AppShell>
      <HistoryPage />
      {/* Floating assistant: a button bottom-right that opens a small chat window */}
      <ChatWidget />
      <Toast />
    </AppShell>
  );
}
