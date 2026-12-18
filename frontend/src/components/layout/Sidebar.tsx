import { useDispatch, useSelector } from "react-redux";
import type { RootState } from "../../store/store";
import { setCurrentPage, type PageView } from "../../store/slices/uiSlice";
import "./layout.css";

const NAV: Array<{ id: PageView; label: string; icon: string }> = [
  { id: "history", label: "Readings History", icon: "📊" },
];

export function Sidebar() {
  const dispatch = useDispatch();
  const page = useSelector((s: RootState) => s.ui.currentPage);

  return (
    <aside className="sidebar">
      <div className="logo-container">
        <div className="logo-text">
          <div className="logo-icon" />
          Text to Farm
        </div>
      </div>
      <nav className="nav-links">
        {NAV.map((item) => (
          <button
            key={item.id}
            className={`nav-link ${page === item.id ? "active" : ""}`}
            onClick={() => dispatch(setCurrentPage(item.id))}
            title={item.label}
          >
            <span>{item.icon}</span>
            <span className="nav-label">{item.label}</span>
          </button>
        ))}
      </nav>
      <div className="sidebar-footer">
        <p>DO &amp; Temperature · v0.1</p>
      </div>
    </aside>
  );
}
