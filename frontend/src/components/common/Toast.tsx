import { useEffect } from "react";
import { useDispatch, useSelector } from "react-redux";
import type { RootState } from "../../store/store";
import { hideToast } from "../../store/slices/uiSlice";

export function Toast() {
  const dispatch = useDispatch();
  const toast = useSelector((s: RootState) => s.ui.toast);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => dispatch(hideToast()), 2800);
    return () => clearTimeout(t);
  }, [toast, dispatch]);

  if (!toast) return null;
  const icon = toast.kind === "success" ? "✅" : toast.kind === "error" ? "⚠️" : "ℹ️";
  return (
    <div className={`toast ${toast.kind}`} role="status">
      {icon} {toast.text}
    </div>
  );
}
