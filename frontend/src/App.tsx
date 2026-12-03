import { Navigate, Route, Routes } from "react-router-dom";
import { homeFor, useAuth } from "./auth/AuthContext";
import { RequireRole } from "./auth/RequireRole";
import { Layout, type NavItem } from "./components/Layout";
import { AdminOverview } from "./pages/admin/Overview";
import { AdminPolicies } from "./pages/admin/AdminPolicies";
import { AdminProducts } from "./pages/admin/Products";
import { AgentAudit } from "./pages/admin/AgentAudit";
import { ClaimsQueue } from "./pages/admin/ClaimsQueue";
import { Copilot } from "./pages/admin/Copilot";
import { Customers } from "./pages/admin/Customers";
import { Login } from "./pages/auth/Login";
import { Register } from "./pages/auth/Register";
import { Assistant } from "./pages/client/Assistant";
import { Billing } from "./pages/client/Billing";
import { ClaimDetail, MyClaims, NewClaim } from "./pages/client/Claims";
import { ClientDashboard } from "./pages/client/Dashboard";
import { MyPolicies, PolicyDetail } from "./pages/client/Policies";
import { QuoteWizard } from "./pages/client/QuoteWizard";

const CLIENT_NAV: NavItem[] = [
  { to: "/app", label: "Dashboard", icon: "⌂", end: true },
  { to: "/app/quote", label: "Get a quote", icon: "✚" },
  { to: "/app/policies", label: "My policies", icon: "▤" },
  { to: "/app/claims", label: "Claims", icon: "✎" },
  { to: "/app/billing", label: "Billing", icon: "$" },
  { to: "/app/assistant", label: "Assistant", icon: "✦" },
];

const ADMIN_NAV: NavItem[] = [
  { to: "/admin", label: "Overview", icon: "⌂", end: true },
  { to: "/admin/claims", label: "Claims queue", icon: "✎" },
  { to: "/admin/policies", label: "Policies", icon: "▤" },
  { to: "/admin/products", label: "Products", icon: "◫" },
  { to: "/admin/customers", label: "Customers", icon: "☺" },
  { to: "/admin/copilot", label: "Copilot", icon: "✦" },
  { to: "/admin/audit", label: "Agent audit", icon: "⧗" },
];

function Home() {
  const { user } = useAuth();
  return <Navigate to={user ? homeFor(user) : "/login"} replace />;
}

export function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />

      <Route
        path="/app"
        element={
          <RequireRole role="client">
            <Layout nav={CLIENT_NAV} portal="Customer" />
          </RequireRole>
        }
      >
        <Route index element={<ClientDashboard />} />
        <Route path="quote" element={<QuoteWizard />} />
        <Route path="policies" element={<MyPolicies />} />
        <Route path="policies/:id" element={<PolicyDetail />} />
        <Route path="claims" element={<MyClaims />} />
        <Route path="claims/new" element={<NewClaim />} />
        <Route path="claims/:id" element={<ClaimDetail />} />
        <Route path="billing" element={<Billing />} />
        <Route path="assistant" element={<Assistant />} />
      </Route>

      <Route
        path="/admin"
        element={
          <RequireRole role="admin">
            <Layout nav={ADMIN_NAV} portal="Admin" />
          </RequireRole>
        }
      >
        <Route index element={<AdminOverview />} />
        <Route path="claims" element={<ClaimsQueue />} />
        <Route path="policies" element={<AdminPolicies />} />
        <Route path="products" element={<AdminProducts />} />
        <Route path="customers" element={<Customers />} />
        <Route path="copilot" element={<Copilot />} />
        <Route path="audit" element={<AgentAudit />} />
      </Route>

      <Route path="*" element={<Home />} />
    </Routes>
  );
}