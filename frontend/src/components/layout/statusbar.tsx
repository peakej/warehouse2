import type { AuthUser } from "@/features/auth/auth-adapter";
import { t } from "@/lib/labels";

export interface StatusbarProps {
  user: AuthUser | null;
}

function stamp(): string {
  const now = new Date();
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}`;
}

export function Statusbar({ user }: StatusbarProps) {
  return (
    <footer className="statusbar">
      <div className="statusbar-inner">
        <span className="dot" aria-hidden="true" />
        <span>{t("layout.online", "Online")}</span>
        <span aria-hidden="true">·</span>
        <span>{t("layout.warehouse-2", "Warehouse 2")}</span>
        <span aria-hidden="true">·</span>
        <span>{t("common.gbp", "GBP")}</span>
        <span aria-hidden="true">·</span>
        <span>{stamp()}</span>
        <span aria-hidden="true">·</span>
        <span>
          {user ? `${user.login} (${user.role})` : t("layout.no-session", "No session")}
        </span>
        <span aria-hidden="true">·</span>
        <span className="status-tag">{t("layout.version-0-1-0", "Version 0.1.0")}</span>
      </div>
    </footer>
  );
}
