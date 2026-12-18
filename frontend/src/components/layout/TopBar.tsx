import { useGetMeQuery } from "../../store/api/agentApi";
import "./layout.css";

export function TopBar() {
  const { data: me } = useGetMeQuery();

  return (
    <header className="topbar">
      <h1 className="page-title">Readings History</h1>
      <div className="user-profile">
        <span className="rep-badge">👤 {me?.name ?? "…"}</span>
      </div>
    </header>
  );
}
