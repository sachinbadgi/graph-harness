import React, { useEffect, useState } from "react";
import { apiFetch } from "./api";
import AuthBar from "./components/AuthBar";
import KgExplorerTab from "./components/KgExplorerTab";
import DravyagunaTab from "./components/DravyagunaTab";
import ChikitsaAdvisorTab from "./components/ChikitsaAdvisorTab";
import SanskritCurationTab from "./components/SanskritCurationTab";

const TABS = [
  { id: "kg", label: "KG Explorer" },
  { id: "dravyaguna", label: "Dravyaguna & Formulations" },
  { id: "chikitsa", label: "Nidana–Chikitsa Advisor" },
  { id: "sanskrit", label: "Sanskrit Ingestion & Curation" },
];

export default function App() {
  const [activeTab, setActiveTab] = useState("kg");
  const [user, setUser] = useState({ authenticated: false, username: null, role: null });

  useEffect(() => {
    let mounted = true;
    apiFetch("/api/auth/me")
      .then((data) => {
        if (mounted && data) {
          setUser(data);
        }
      })
      .catch(() => {
        // Ignore initial auth check error when backend is offline
      });
    return () => {
      mounted = false;
    };
  }, []);

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1>Ayurveda Knowledge Graph Workbench</h1>
          <p className="subtitle">
            Botanical &amp; Clinical Reasoning • RGVV Pharmacology • Sanskrit Provenance
          </p>
        </div>
        <AuthBar user={user} onUserChange={setUser} />
      </header>

      <nav className="tab-nav" role="tablist" aria-label="Ayurveda Workbench Modules">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            id={`tab-${tab.id}`}
            type="button"
            role="tab"
            className="tab-btn"
            aria-selected={activeTab === tab.id}
            aria-controls={`panel-${tab.id}`}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </nav>

      <main
        id={`panel-${activeTab}`}
        role="tabpanel"
        aria-labelledby={`tab-${activeTab}`}
      >
        {activeTab === "kg" && <KgExplorerTab />}
        {activeTab === "dravyaguna" && <DravyagunaTab />}
        {activeTab === "chikitsa" && <ChikitsaAdvisorTab />}
        {activeTab === "sanskrit" && <SanskritCurationTab user={user} />}
      </main>
    </div>
  );
}
