import { motion } from "framer-motion";
import { ArrowRight, CheckCircle2, LoaderCircle, Sparkles } from "./Icons";

export function PageHeader({ eyebrow, title, description, action }) {
  return (
    <div className="page-heading">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {action && <div className="page-heading-action">{action}</div>}
    </div>
  );
}

export function LoadingState({ label = "Loading your workspace…" }) {
  return <div className="loading-state"><LoaderCircle className="spin" size={20} /><span>{label}</span></div>;
}

export function EmptyState({ icon: Icon = Sparkles, title, detail, action }) {
  return (
    <div className="empty-state">
      <div className="empty-icon"><Icon size={21} /></div>
      <strong>{title}</strong>
      <p>{detail}</p>
      {action}
    </div>
  );
}

export function ErrorBanner({ message, onDismiss }) {
  if (!message) return null;
  return <div className="error-banner" role="alert"><span>{message}</span>{onDismiss && <button onClick={onDismiss} aria-label="Dismiss error">×</button>}</div>;
}

export function SuccessToast({ children }) {
  if (!children) return null;
  return <motion.div className="success-toast" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}><CheckCircle2 size={17} />{children}</motion.div>;
}

export function Button({ children, variant = "primary", loading, disabled, icon: Icon, ...props }) {
  return (
    <motion.button
      whileHover={{ y: disabled || loading ? 0 : -1 }}
      whileTap={{ scale: disabled || loading ? 1 : 0.98 }}
      className={`button button-${variant} ${props.className || ""}`}
      disabled={disabled || loading}
      {...props}
    >
      {loading ? <LoaderCircle size={16} className="spin" /> : Icon ? <Icon size={16} /> : null}
      {children}
    </motion.button>
  );
}

export function RedArrow() {
  return <span className="red-arrow"><ArrowRight size={17} /></span>;
}
