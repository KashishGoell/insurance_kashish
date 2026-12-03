import { useTheme } from "../../lib/theme";

const FEATS = [
  ["⚡", "Instant quotes"],
  ["🛡", "Auto · Home · Health · Life"],
  ["✦", "AI assistant 24/7"],
  ["💳", "Pay & claim online"],
];

export function AuthHero({ title, subtitle }: { title: string; subtitle: string }) {
  const [theme, toggle] = useTheme();
  return (
    <div className="auth-hero">
      <div className="row gap" style={{ justifyContent: "space-between" }}>
        <div className="brand brand-lg" style={{ marginBottom: 0 }}>
          <span className="brand-mark float" aria-hidden="true">◆</span> InsureCo
        </div>
        <button className="icon-btn glass" onClick={toggle} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}>
          {theme === "dark" ? "☀" : "☾"}
        </button>
      </div>
      <h1>
        {title.split("|")[0]}
        <span className="grad-text">{title.split("|")[1] ?? ""}</span>
      </h1>
      <p>{subtitle}</p>
      <div className="auth-feats">
        {FEATS.map(([icon, text]) => (
          <div key={text} className="auth-feat glass">
            <span aria-hidden="true">{icon}</span>
            <span>{text}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
