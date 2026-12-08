// المرصد العام: نشرة الإشاعات الأسبوعية، خريطة الإشاعات، والمواسم (التحذير المبكر).
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { BulletinPage } from "./Bulletin";
import { RumorMap } from "./RumorMap";
import { Seasons } from "./Seasons";
import "../../styles/observatory.css";

export function Observatory() {
  const tabs = [
    { to: "bulletin", ar: "النشرة الأسبوعية" },
    { to: "map", ar: "خريطة الإشاعات" },
    { to: "seasons", ar: "المواسم" },
  ];
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <nav className="tabs" aria-label="المرصد العام">
        {tabs.map((t) => <NavLink key={t.to} to={`/observatory/${t.to}`} className={({ isActive }) => (isActive ? "on" : "")}>{t.ar}</NavLink>)}
      </nav>
      <Routes>
        <Route index element={<Navigate to="bulletin" replace />} />
        <Route path="bulletin/:id?" element={<BulletinPage />} />
        <Route path="map" element={<RumorMap />} />
        <Route path="seasons" element={<Seasons />} />
      </Routes>
    </div>
  );
}
