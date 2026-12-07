import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Layout } from "./components/Layout";
import { useAuth } from "./lib/auth";
import { Admin, SettingsPage } from "./pages/Admin";
import { Audit, Emails } from "./pages/Comms";
import { Catalogue } from "./pages/Catalogue";
import { CustomerPage, Customers } from "./pages/Customers";
import { DDDashboard, DDDetail } from "./pages/DD";
import { ChangePassword, Login } from "./pages/Login";
import { PublicFeedback } from "./pages/PublicFeedback";
import { Reports } from "./pages/Reports";
import { StartVisit } from "./pages/StartVisit";
import { Today } from "./pages/Today";
import { VisitPage } from "./pages/Visit";
import { Visits } from "./pages/Visits";
import { Drafts } from "./pages/Drafts";
import { ReviewIssue } from "./pages/ReviewIssue";

function NotFound() {
  return <div className="empty big"><h2>Page not found</h2><p className="muted">Check the address, or use the menu.</p></div>;
}

export default function App() {
  const { me, ready, can } = useAuth();
  const loc = useLocation();
  // The customer's feedback page is public: no sign-in, no staff navigation.
  if (loc.pathname.startsWith("/feedback/")) {
    return <Routes><Route path="/feedback/:token" element={<PublicFeedback />} /></Routes>;
  }
  if (!ready) return <div className="empty big"><p className="muted">Loading…</p></div>;
  if (!me) return <Login />;
  if (me.must_change_password) return <ChangePassword forced />;
  const home = can("studio.view") ? <Today /> : <Navigate to="/dd" replace />;
  return (
    <Layout>
      <Routes>
        <Route path="/" element={home} />
        <Route path="/new-visit" element={<StartVisit />} />
        <Route path="/visits" element={<Visits />} />
        <Route path="/drafts" element={<Drafts />} />
        <Route path="/visit/:id" element={<VisitPage />} />
        <Route path="/visit/:id/review" element={<ReviewIssue />} />
        <Route path="/customers" element={<Customers />} />
        <Route path="/customers/:id" element={<CustomerPage />} />
        <Route path="/catalogue" element={<Catalogue />} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/emails" element={<Emails />} />
        <Route path="/audit" element={<Audit />} />
        <Route path="/admin" element={<Admin />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/dd" element={<DDDashboard />} />
        <Route path="/dd/:id" element={<DDDetail />} />
        <Route path="/account" element={<ChangePassword />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Layout>
  );
}
