import { NavLink } from "react-router-dom";
import { motion } from "framer-motion";
import {
  BarChart3, Bell, BrainCircuit, BriefcaseBusiness, Clapperboard,
  LayoutDashboard, MessageCircle, Settings, Sparkles, X
} from "./Icons";

const links = [
  { to: "/app", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/app/assistant", label: "AI assistant", icon: MessageCircle },
  { to: "/app/studio", label: "Content studio", icon: Clapperboard },
  { to: "/app/memory", label: "Brand memory", icon: BrainCircuit },
  { to: "/app/analytics", label: "Analytics", icon: BarChart3 },
  { to: "/app/campaigns", label: "Campaigns", icon: BriefcaseBusiness },
];

export default function Sidebar({ mobileOpen, closeMobile, user }) {
  return (
    <>
      {mobileOpen && <button className="mobile-backdrop" onClick={closeMobile} aria-label="Close navigation" />}
      <motion.aside
        className={`sidebar ${mobileOpen ? "sidebar-open" : ""}`}
        initial={false}
        animate={{ x: mobileOpen ? 0 : 0 }}
      >
        <div className="brand-lockup">
          <div className="brand-mark"><Sparkles size={17} strokeWidth={2.2} /></div>
          <div className="brand-name">creator<span>pilot</span><small>AI</small></div>
          <button className="icon-btn sidebar-close" onClick={closeMobile} aria-label="Close menu"><X size={18} /></button>
        </div>
        <div className="workspace-switcher">
          <div className="workspace-avatar">{(user?.name || "C").slice(0, 1).toUpperCase()}</div>
          <div className="workspace-copy"><strong>{user?.name || "Your workspace"}</strong><span>Creator workspace</span></div>
          <span className="workspace-dots">•••</span>
        </div>
        <div className="nav-label">WORKSPACE</div>
        <nav className="side-nav">
          {links.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} onClick={closeMobile} className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
              <Icon size={18} strokeWidth={1.8} /><span>{label}</span>
              {label === "AI assistant" && <span className="nav-live-dot" />}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="nav-label">PREFERENCES</div>
          <NavLink to="/app/brand" onClick={closeMobile} className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
            <Sparkles size={18} strokeWidth={1.8} /><span>Brand profile</span>
          </NavLink>
          <NavLink to="/app/notifications" onClick={closeMobile} className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
            <Bell size={18} strokeWidth={1.8} /><span>Notifications</span>
          </NavLink>
          <NavLink to="/app/settings" onClick={closeMobile} className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
            <Settings size={18} strokeWidth={1.8} /><span>Settings</span>
          </NavLink>
          <div className="sidebar-help">
            <div className="help-icon"><Sparkles size={16} /></div>
            <strong>Make every post count.</strong>
            <span>Your next great idea is a click away.</span>
            <NavLink to="/app/studio">Open content studio <span aria-hidden>↗</span></NavLink>
          </div>
          <div className="sidebar-footer"><span className="status-indicator" /> All systems operational <span>v1.0</span></div>
        </div>
      </motion.aside>
    </>
  );
}
